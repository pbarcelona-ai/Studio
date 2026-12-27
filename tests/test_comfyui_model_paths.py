"""Studio tells ComfyUI where its downloaded models are (comfyui_lifecycle.write_model_paths), so a new install works."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from local_runners import comfyui_lifecycle as lc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _root(tmp_path: Path) -> Path:
    (tmp_path / "packs").mkdir()
    (tmp_path / "packs" / "a.json").write_text(json.dumps({"models": [
        {"dir": "detection", "file": "x"}, {"dir": "vae", "file": "y"}, {"dir": "../evil: x", "file": "z"}]}), encoding="utf-8")
    (tmp_path / "packs" / "broken.json").write_text("{", encoding="utf-8")
    return tmp_path


def test_every_real_pack_folder_is_mapped() -> None:
    folders = lc.model_folders(ROOT)
    for pack in (ROOT / "packs").glob("*.json"):
        for m in json.loads(pack.read_text(encoding="utf-8")).get("models") or []:
            assert m["dir"] in folders, (pack.name, m["dir"])
    assert "latent_upscale_models" in folders and "sd_cli" in folders["clip"] and "sd_cli" in folders["unet_gguf"]


def test_written_file(tmp_path: Path) -> None:
    root = _root(tmp_path)
    out = lc.write_model_paths(root)
    assert out == root / lc.MODEL_PATHS_FILE
    text = out.read_text(encoding="utf-8")
    assert f"base_path: {(root / 'models').as_posix()}/" in text
    assert "    detection: |\n        detection/\n" in text
    assert "evil" not in text                                  # only plain folder names are written
    assert text.count("    vae: |") == 1
    stamp = out.stat().st_mtime_ns
    assert lc.write_model_paths(root) == out and out.stat().st_mtime_ns == stamp   # unchanged: not rewritten


def test_start_passes_the_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("local_runners.comfyui_lifecycle.lost_the_card", lambda *a, **k: False)   # not the real one running here
    root = _root(tmp_path)
    comfy = root / ".local_ai" / "ComfyUI"
    comfy.mkdir(parents=True)
    (comfy / "main.py").write_text("", encoding="utf-8")
    seen: dict = {}

    class Proc:
        pid = 1

        def poll(self):
            return None

    def popen(cmd, **kw):
        seen["cmd"] = cmd
        return Proc()

    monkeypatch.setenv("STUDIO_AUTOSTART_COMFYUI", "1")
    monkeypatch.setattr(lc, "is_comfyui_reachable", lambda *a, **k: False)
    monkeypatch.setattr(lc, "_resolve_comfyui_python", lambda r: Path(sys.executable))
    monkeypatch.setattr(lc.subprocess, "Popen", popen)
    monkeypatch.setattr(lc, "_MANAGED_PROC", None)
    monkeypatch.setattr(lc, "_MANAGED_LOG_HANDLE", None)
    monkeypatch.setattr(lc, "_ATEXIT_REGISTERED", True)
    try:
        res = lc.ensure_comfyui_started(root=root, base_url="http://127.0.0.1:8188")
    finally:
        if lc._MANAGED_LOG_HANDLE is not None:
            lc._MANAGED_LOG_HANDLE.close()
    assert res["status"] == "started"
    i = seen["cmd"].index("--extra-model-paths-config")
    assert seen["cmd"][i + 1] == str(root / lc.MODEL_PATHS_FILE)
