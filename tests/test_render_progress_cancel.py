"""Step progress and Cancel for long local renders (Wan2GP video): the job system, the Wan2GP step parser, the routes."""
from __future__ import annotations

import threading
import time

import pytest

from studio_app import render_jobs, routes_post
from studio_app.api import Request

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00"
       b"\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x8b\x88\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


def _wait(jid: str, states=("done", "error", "cancelled"), timeout=10.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        rec = render_jobs.get_render_job(jid)
        if rec and rec["status"] in states:
            return rec
        time.sleep(0.02)
    raise AssertionError(f"job {jid} did not reach {states}: {render_jobs.get_render_job(jid)}")


# --- the job system --------------------------------------------------------------------------------------------------

def test_a_job_reports_progress_and_can_be_cancelled_mid_run():
    stopped = threading.Event()

    def work():
        render_jobs.set_canceller(stopped.set)                  # what a runner's cancel() does: stop its process
        render_jobs.report({"phase": "generating", "step": 3, "total": 8, "label": "Denoising", "timing": "22s / 1m 05s",
                            "progress": 0.4, "message": "[3/8] Denoising"})
        if not stopped.wait(10):
            raise AssertionError("never cancelled")
        raise RuntimeError("Wan2GP run was cancelled")           # the runner's own error after the kill
    job = render_jobs.submit_render_job("t", work)
    jid = job["job_id"]
    assert job["cancel_url"] == "/api/v2_render_job_cancel"
    for _ in range(200):
        prog = (render_jobs.get_render_job(jid) or {}).get("progress") or {}
        if prog.get("step") == 3:
            break
        time.sleep(0.02)
    assert prog["total"] == 8 and prog["label"] == "Denoising" and prog["timing"] == "22s / 1m 05s"
    assert render_jobs.cancel_render_job(jid) is True
    rec = _wait(jid)
    assert rec["status"] == "cancelled" and rec["error"] == "Cancelled"
    assert render_jobs.cancel_render_job(jid) is False             # already finished


def test_a_job_cancelled_while_queued_never_starts(monkeypatch):
    gate, ran = threading.Event(), []
    blockers = [render_jobs.submit_render_job("block", lambda: (gate.wait(10), {})[1]) for _ in range(2)]   # fill both workers
    queued = render_jobs.submit_render_job("queued", lambda: ran.append(1) or {})
    assert render_jobs.cancel_render_job(queued["job_id"]) is True
    gate.set()
    assert _wait(queued["job_id"])["status"] == "cancelled" and not ran
    for b in blockers:
        _wait(b["job_id"])


def test_outside_a_job_the_helpers_do_nothing():
    render_jobs.report(phase="x")
    render_jobs.set_canceller(lambda: None)
    render_jobs.check_cancelled()
    assert render_jobs.current_job_id() is None and render_jobs.is_cancelled() is False


# --- the Wan2GP step parser -----------------------------------------------------------------------------------------

def test_wan2gp_step_lines_give_step_label_and_timing():
    from local_runners.wan2gp_runner import Wan2GPProgressParser
    p = Wan2GPProgressParser()
    evs = p.feed("Hooked to model 'vae' (WanVAE_)\n"                 # printed while loading: not "decoding"
                 "  [3/3] Loading - Weights Loaded Transformer Model\n"
                 "  [2/8] Denoising | Phase 1/2 High Noise | 19.2s / 1m 03s\r"
                 "  [6/8] Denoising | Phase 2/2 Low Noise | 48.7s / 1m 03s\n"
                 "  [8/8] VAE Decoding | 1m 03s / 1m 03s\n")
    assert [e["phase"] for e in evs] == ["loading", "generating", "generating", "decoding"]
    den = evs[1]
    assert (den["step"], den["total"], den["label"], den["timing"]) == (2, 8, "Denoising · Phase 1/2 High Noise", "19.2s / 1m 03s")
    assert evs[1]["progress"] < evs[2]["progress"] < evs[3]["progress"] < 0.99
    assert evs[0]["progress"] <= 0.15                              # loading stays in the loading band


# --- the routes -------------------------------------------------------------------------------------------------------

class _FakeWan:
    """A Wan2GP that reports two steps, then waits until cancel() (as the real one runs until its process is killed)."""

    instances: list["_FakeWan"] = []

    def __init__(self, *a, **k):
        self.stopped = threading.Event()
        _FakeWan.instances.append(self)

    def is_installed(self):
        return True

    def i2v_model_id(self, *, standard=False):
        return "wan2gp:wan22-i2v"

    def cancel(self):
        self.stopped.set()

    def run(self, spec, on_progress=None):
        for step in (1, 2):
            on_progress({"phase": "generating", "step": step, "total": 8, "label": "Denoising · Phase 1/2 High Noise",
                         "timing": f"{step * 7}.0s / 1m 00s", "progress": 0.25 + 0.07 * step})
        if not self.stopped.wait(10):
            raise AssertionError("never cancelled")
        raise RuntimeError("Wan2GP run was cancelled")


class _NoWanDiffusers:
    def __init__(self, *a, **k):
        pass

    def is_installed(self):
        return False


def _video_setup(monkeypatch, tmp_path, wan_cls):
    def fake_picture(prompt, out_png, **kw):
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(PNG)
        return "fake-klein"
    monkeypatch.setattr(routes_post, "ROOT", tmp_path)
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake_picture)
    import local_runners.wan2gp_runner as wr
    import local_runners.wan_diffusers_runner as wd
    monkeypatch.setattr(wr, "Wan2GPRunner", wan_cls)
    monkeypatch.setattr(wd, "WanDiffusersRunner", _NoWanDiffusers)
    import studio_app.gpus as gpus
    monkeypatch.setattr(gpus, "gpu_profile", lambda: {"tier": "full_48g", "vram_gb": 24.0})


def test_generate_video_shows_wan2gp_steps_and_cancel_stops_it_without_an_animatic(monkeypatch, tmp_path):
    _FakeWan.instances.clear()
    _video_setup(monkeypatch, tmp_path, _FakeWan)
    job = routes_post._v2_single_prompt_render(Request(query={}, body={"set": "probe", "mode": "video", "prompt": "a fox runs",
                                                                       "async": True}))
    jid = job["job_id"]
    for _ in range(300):
        prog = (render_jobs.get_render_job(jid) or {}).get("progress") or {}
        if prog.get("step") == 2:
            break
        time.sleep(0.02)
    assert prog["label"] == "Denoising · Phase 1/2 High Noise" and prog["timing"] == "14.0s / 1m 00s"
    assert routes_post._v2_render_job_cancel(Request(query={}, body={"id": jid}))["cancelled"] is True
    rec = _wait(jid)
    assert rec["status"] == "cancelled", rec
    assert _FakeWan.instances[0].stopped.is_set()                  # the runner's cancel() was called
    vids = list((tmp_path / "projects" / "prompts" / "probe" / "videos").glob("*.mp4"))
    assert vids == [], "a cancelled render must not be replaced by the still-picture animatic"


def test_when_wan_fails_the_clip_says_it_is_only_an_animatic(monkeypatch, tmp_path):
    class Broken(_FakeWan):
        def run(self, spec, on_progress=None):
            raise RuntimeError("Wan2GP failed (exit 1): AttributeError: function 'vmm_work_reset' not found")
    _video_setup(monkeypatch, tmp_path, Broken)
    import post_tools
    if not post_tools._ffmpeg_bin():
        pytest.skip("ffmpeg not available")
    res = routes_post._v2_single_prompt_render(Request(query={}, body={"set": "probe", "mode": "video", "prompt": "a fox runs"}))
    assert res["model"] == "local_i2v_animatic"
    assert any("Wan did not make this clip" in w and "vmm_work_reset" in w for w in res["warnings"]), res["warnings"]


def test_the_cancel_route_refuses_unknown_jobs():
    from studio_app.api import HttpError
    with pytest.raises(HttpError):
        routes_post._v2_render_job_cancel(Request(query={}, body={"id": "rj_doesnotexist"}))


def test_the_pages_follow_the_job_and_offer_cancel():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "web"
    core = (web / "static" / "js" / "core.js").read_text(encoding="utf-8")
    prompts = (web / "static" / "js" / "prompts.js").read_text(encoding="utf-8")
    v2 = (web / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    html = (web / "index.html").read_text(encoding="utf-8")
    assert "async function runRenderJob(" in core and "/api/v2_render_job_cancel" in core
    assert 'runRenderJob("/api/v2_single_prompt_render"' in prompts and 'id="bPRefCancel"' in html
    assert "runV2ClipWithProgress(" in v2
    run = (web / "static" / "js" / "film_run.js").read_text(encoding="utf-8")       # Make Full Film: Pause and Stop in its window
    assert '{ action: "stop" }' in run and '{ action: "pause" }' in run


# --- Wan 2.2 Lightning (4 steps) is used when its files are present ----------------------------------------------------

def test_lightning_is_picked_only_when_both_files_are_complete(tmp_path):
    from local_runners.wan2gp_runner import WAN2GP_CATALOG, Wan2GPRunner
    (tmp_path / "wgp.py").write_text("")
    runner = Wan2GPRunner(install_dir=tmp_path)
    assert runner.i2v_model_id() == "wan2gp:wan22-i2v"                       # not downloaded
    ckpts = tmp_path / "ckpts"
    ckpts.mkdir()
    files = WAN2GP_CATALOG["wan2gp:wan22-i2v-lightning"]["files"]
    for f in files:
        with open(ckpts / f, "wb") as fh:                                     # sparse 2 GB files
            fh.seek(2 << 30)
            fh.write(b"\0")
    assert runner.i2v_model_id() == "wan2gp:wan22-i2v-lightning"
    assert runner.i2v_model_id(standard=True) == "wan2gp:wan22-i2v"
    (ckpts / files[1]).write_bytes(b"cut short")                              # a broken download
    assert runner.i2v_model_id() == "wan2gp:wan22-i2v"
    s = runner._build_settings({"model_id": "wan2gp:wan22-i2v-lightning", "prompt": "p", "image_start": "a.png",
                                "duration_seconds": 2})
    assert s["model_type"] == "i2v_2_2_Enhanced_Lightning_v2" and s["video_length"] == 33


def test_step18_standard_engine_asks_for_the_30_step_model():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "scripts" / "studio_app" / "routes_post.py").read_text(encoding="utf-8")
    assert 'wan_standard = engine == "wan2gp_standard"' in src and "wgp.i2v_model_id(standard=wan_standard)" in src
    html = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert 'value="wan2gp_standard"' in html
