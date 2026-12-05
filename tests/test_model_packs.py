"""Unit tests for scripts/local_runners/model_packs.py and bundled apps/packs."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from local_runners import model_packs  # noqa: E402


def test_token_validation_and_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HF_TOKEN", raising=False)

    assert model_packs.looks_like_token("hf_" + "a" * 26) is False
    assert model_packs.looks_like_token("hf_" + "a" * 27) is True

    valid_tok = "hf_" + "k" * 30
    saved_path = model_packs.save_token(valid_tok)
    assert saved_path.is_file()
    assert model_packs.get_token() == (valid_tok, "studio")

    model_packs.forget_token()
    assert model_packs.get_token() == ("", "")


def test_bundled_packs_catalog_loads_cleanly() -> None:
    catalog = model_packs.load_pack_catalog(_ROOT / "packs")
    assert "core" in catalog
    assert "image" in catalog
    assert "video-ltx25" in catalog
    assert catalog["core"]["download_gb"] == 0

    smoke = json.loads((_ROOT / "apps" / "smoke" / "app.json").read_text(encoding="utf-8"))
    assert smoke["min_vram_gb"] == 0
    assert "mac_metal" in smoke["platforms"]
    assert "win_cuda" in smoke["platforms"]


# --- Streaming download, resume, stale lock (the POST /api/packs/video-wan/download hang) -------------------------------

import http.server  # noqa: E402
import os  # noqa: E402
import threading  # noqa: E402


class _FakeHub:
    """A local stand-in for huggingface.co: serves PAYLOAD with Range support; cut_at drops the first answer there."""

    def __init__(self, payload: bytes, cut_at: int | None = None) -> None:
        self.payload, self.cut_at, self.ranges = payload, cut_at, []
        hub = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a):  # quiet
                pass

            def do_GET(self):
                start = 0
                rng = self.headers.get("Range")
                hub.ranges.append(rng)
                if rng:
                    start = int(rng.split("=")[1].split("-")[0])
                body = hub.payload[start:]
                self.send_response(206 if rng else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if hub.cut_at is not None and not rng:
                    self.wfile.write(body[:hub.cut_at])            # then hang up: a dropped connection
                    hub.cut_at = None
                    self.close_connection = True
                    return
                self.wfile.write(body)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def close(self) -> None:
        self.srv.shutdown()


def test_a_dropped_download_resumes_from_its_part_file(tmp_path, monkeypatch):
    """Files were read whole into memory (resp.read() of a 16 GB file) and a dropped connection lost everything."""
    payload = os.urandom(3 * 1024 * 1024 + 123)
    hub = _FakeHub(payload, cut_at=1024 * 1024)
    monkeypatch.setenv("HF_ENDPOINT", hub.url)
    monkeypatch.setattr(model_packs, "_CHUNK", 64 * 1024)
    monkeypatch.setattr(model_packs.time, "sleep", lambda _s: None)
    seen = []
    try:
        dest = tmp_path / "vae" / "w.bin"
        model_packs._download_single_file("org/repo", "w.bin", dest, token="", gated=False, on_bytes=lambda d, t: seen.append((d, t)))
    finally:
        hub.close()
    assert dest.read_bytes() == payload
    assert hub.ranges[0] is None and hub.ranges[1] == f"bytes={1024 * 1024}-"      # the second try resumed
    assert not model_packs._part_path(dest).exists()
    assert seen[-1] == (len(payload), len(payload))


def test_download_packs_records_progress_and_clears_the_job(tmp_path, monkeypatch):
    payload = os.urandom(200_000)
    hub = _FakeHub(payload)
    monkeypatch.setenv("HF_ENDPOINT", hub.url)
    monkeypatch.setattr(model_packs, "get_token", lambda: ("", ""))
    writes = []
    real_write = model_packs._write_downloads_file
    monkeypatch.setattr(model_packs, "_write_downloads_file", lambda m, s: (writes.append(json.loads(json.dumps(s))), real_write(m, s)))
    pack = {"pack": "p1", "models": [{"repo": "org/r", "file": "a.bin", "dir": "vae", "name": "a.bin", "gb": 0.0002}]}
    try:
        res = model_packs.download_packs([pack], models_dir=tmp_path)
    finally:
        hub.close()
    assert res["ok"] and res["downloaded"] == ["vae/a.bin"]
    jobs = [w["job"] for w in writes if w.get("job")]
    assert jobs and jobs[0]["packs"] == ["p1"] and jobs[0]["file"] == "vae/a.bin" and jobs[0]["pid"] == os.getpid()
    assert model_packs.downloads_status(tmp_path)["job"] is None


def test_a_lock_left_by_a_closed_studio_is_taken_over(tmp_path):
    """Closing Studio mid-download left .download.lock.active behind, and every later download timed out on it."""
    dead = 4_000_000_000 % 2**31            # no such process
    assert not model_packs._pid_alive(dead)
    assert model_packs._pid_alive(os.getpid())
    (tmp_path / ".download.lock.active").write_text(f"{dead}\n", encoding="ascii")
    with model_packs._download_lock(tmp_path, timeout=1.0):
        pass
    (tmp_path / ".download.lock.active").write_text(f"{os.getpid()}\n", encoding="ascii")   # a live owner is waited for
    with pytest.raises(TimeoutError):
        with model_packs._download_lock(tmp_path, timeout=0.3):
            pass


def test_a_job_of_a_closed_studio_is_not_shown_as_running(tmp_path):
    (tmp_path / ".downloads.json").write_text(json.dumps({"job": {"packs": ["video-wan"], "pid": 2_000_000_000}, "failed": {}}), encoding="utf-8")
    assert model_packs.downloads_status(tmp_path)["job"] is None


def test_the_download_route_answers_at_once_and_runs_one_download_at_a_time(tmp_path, monkeypatch):
    """POST /api/packs/video-wan/download downloaded 24.9 GB inside the request, so the page waited for hours."""
    from studio_app import apps_routes
    from studio_app.api import Request
    monkeypatch.setenv("STUDIO_MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(model_packs, "get_token", lambda: ("", ""))
    gate, started = threading.Event(), threading.Event()

    def slow(packs, **_kw):
        started.set()
        gate.wait(10)
        return {"ok": True, "downloaded": [], "failed": {}}

    monkeypatch.setattr(model_packs, "download_packs", slow)
    pack_id = next(p for p, d in model_packs.load_pack_catalog(apps_routes._packs_root()).items()
                   if d.get("models") and not d.get("needs_hf_token") and not any(m.get("gated") for m in d["models"]))
    import time as _t
    t0 = _t.monotonic()
    first = apps_routes._download_pack(Request(query={}, body={}, params={"pack_id": pack_id}))
    assert _t.monotonic() - t0 < 2.0 and first["started"] is True
    assert started.wait(5)
    second = apps_routes._download_pack(Request(query={}, body={}, params={"pack_id": pack_id}))
    assert second["started"] is False and "already running" in second["message"]
    gate.set()
    apps_routes._PACK_DL_THREAD[0].join(5)
    assert not apps_routes._PACK_DL_THREAD[0].is_alive()


def test_a_half_updated_wan2gp_gets_a_clear_message(tmp_path, monkeypatch):
    """Wan2GP's code was updated but its prebuilt mmgp library was not: "function 'vmm_work_reset' not found"."""
    from local_runners import wan2gp_runner as wr
    inst = tmp_path / "Wan2GP"
    (inst / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")).mkdir(parents=True)
    (inst / "wgp.py").write_text("", encoding="utf-8")
    (inst / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")).write_text("", encoding="utf-8")
    tb = (b"Traceback (most recent call last):\n  File \"ctypes\\__init__.py\", line 397, in __getitem__\n"
          b"AttributeError: function 'vmm_work_reset' not found. Did you mean: 'vmm_mark_reset'?\n")

    class FakeProc:
        def __init__(self, *_a, **_k):
            import io
            self.stdout = io.BytesIO(tb)

        def wait(self):
            return 1

    monkeypatch.setattr(wr.subprocess, "Popen", FakeProc)
    monkeypatch.setattr(wr, "acquire_media_lease", lambda **_k: None)
    with pytest.raises(RuntimeError) as ei:
        wr.Wan2GPRunner(install_dir=inst).run({"model": "wan21-t2v-1.3b", "prompt": "x", "output_dir": str(tmp_path / "out")})
    msg = str(ei.value)
    assert "half-updated" in msg and "vmm_work_reset" in msg and "git checkout origin/main -- mmgp/allocator" in msg
