"""Make Full Film runs in the Studio (autopilot_run.py), step by step as the page did, so a sleeping tab cannot pause it."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from studio_app import api, autopilot_run, clip_batch, render_jobs
from studio_app.api import Request

CFG = {"look": "pixar3d", "lengthMin": 0, "voiceEngine": "kokoro", "visualEngine": "local", "dialect": "en-us", "scoreMood": "warm", "kfLimit": 2}


class Studio:
    """The routes the run calls, answered from a small film; every call is recorded."""

    def __init__(self, **kw):
        self.calls: list[tuple[str, str, dict]] = []
        self.fail: dict[str, str] = kw.pop("fail", {})
        self.job_lines = kw.pop("job_lines", ["Writing scene 1", "Done"])
        self.job_exit = kw.pop("job_exit", 0)
        self.has_screenplay = kw.pop("has_screenplay", False)
        self.studio_job_polls = 0

    def __call__(self, method, path, req):
        body = dict(req.body or {})
        self.calls.append((method, path, body))
        if path in self.fail:
            return 400, {"error": self.fail[path]}
        if path == "/api/log":
            self.studio_job_polls += 1
            running = self.studio_job_polls < 3
            return 200, {"lines": self.job_lines if self.studio_job_polls == 1 else [], "next": len(self.job_lines), "running": running,
                         "queued": 0, "exit_code": None if running else self.job_exit}
        return 200, {
            "/api/chapters": {"chapters": [{"words": 14500}, {"words": 14500}]},
            "/api/screenplay": {"scenes": [1, 2]} if self.has_screenplay else {},
            "/api/continuity_book": {"book": {"characters": ["Tommy"], "locations": [
                {"name": "Living Room", "description": "a cosy room"}, "Kitchen", {"name": "living room"}, "Bridge"]}},
            "/api/v2_sets_hidden": {"set_images": {"kitchen": "x.png"}, "deleted": ["bridge"]},
            "/api/v2_turnarounds": {"characters": [
                {"name": "Tommy", "desc": "a boy", "outfits": [{"id": "pj", "wardrobe": "pyjamas", "views": {"front": {"has_image": False}}}]},
                {"name": "Judah", "outfits": [{"id": "default", "views": {"front": {"has_image": True}}}]}]},
            "/api/shot_list": {"list": {"scenes": [1]}},
            "/api/v2_keyframes": {"scenes": [
                {"id": "S001", "shots": [{"id": "S001-01", "has_image": True}, {"id": "S001-02", "prompt": "p2"}]},
                {"id": "S002", "shots": [{"id": "S002-01", "prompt": "p3"}, {"id": "S002-02", "clip_source": "text"}]},
                {"id": "S003", "shots": [{"id": "S003-01", "prompt": "p4"}]}]},
            "/api/v2_dialogue": {"lines": [{"id": "S001-L1", "scene": "S001"}, {"id": "S002-L1", "scene": "S002", "has_audio": True},
                                           {"id": "S003-L1", "scene": "S003"}]},
            "/api/v2_lipsync_run": {"synced": [{"shot_id": "S001-01"}], "skipped": []},
        }.get(path, {"status": "ok"})

    def paths(self, method=None):
        return [p for m, p, _ in self.calls if method is None or m == method]

    def bodies(self, path):
        return [b for _, p, b in self.calls if p == path]


@pytest.fixture
def studio(monkeypatch):
    s = Studio()
    monkeypatch.setattr(autopilot_run, "dispatch", s)
    monkeypatch.setattr(autopilot_run.time, "sleep", lambda _s: None)
    clips: list[str] = []
    monkeypatch.setattr(clip_batch, "render_all", lambda slug, text_model="", stage=None: clips.append(text_model) or
                        {"done": ["S001-01"], "failed": [], "fallbacks": [], "skipped": 0, "total": 1})
    s.clips = clips
    return s


def test_every_step_runs_in_order_with_the_requests_of_the_page(studio) -> None:
    res = autopilot_run.run("demo", CFG, {"positives": "soft light"}, {"engine": "local", "claude_model": "qwen"}, "wan22")
    assert res["status"] == "ok"
    posts = studio.paths("POST")
    order = ["/api/global_params", "/api/read_it_in", "/api/continuity_approve", "/api/v2_turnaround_render", "/api/v2_set_render",
             "/api/shot_list_approve", "/api/redo_audio", "/api/v2_dialogue_render", "/api/v2_sound_design_render", "/api/v2_keyframe_render",
             "/api/v2_lipsync_run", "/api/v2_audio_mix_render", "/api/v2_export_make"]
    assert [p for p in posts if p in order] == sorted([p for p in posts if p in order], key=order.index)
    # Step 07: 29,000 words read in about 200 minutes, filmed at 70%: 140 minutes, and the look's recipe
    assert studio.bodies("/api/global_params") == [{"project": "demo", "look": "pixar3d", "positives": "soft light", "target_minutes": 140.0}]
    assert studio.bodies("/api/read_it_in") == [{"project": "demo", "engine": "local", "claude_model": "qwen", "minutes": 140.0}]
    # Step 11: only the character without a front view, with its first outfit
    assert studio.bodies("/api/v2_turnaround_render") == [{"project": "demo", "character": "Tommy", "outfit_id": "pj", "view": "front",
                                                           "desc": "a boy", "wardrobe": "pyjamas", "look": "pixar3d", "engine": "local"}]
    # Step 12: not the kitchen (it has a plate), not the bridge (deleted), the living room once
    assert [b["name"] for b in studio.bodies("/api/v2_set_render")] == ["Living Room"]
    # Steps 15-16: only the scenes of the shots drawn now (kfLimit 2: S001-02 and S002-01, with S001-01 and S002-02 ready)
    assert [ln["id"] for b in studio.bodies("/api/v2_dialogue_render") for ln in b["lines"]] == ["S001-L1"]
    # Step 18: two keyframes, not the drawn one and not the one made from text
    assert [b["id"] for b in studio.bodies("/api/v2_keyframe_render")] == ["S001-02", "S002-01"]
    assert studio.clips == ["wan22"]


def test_a_failure_the_page_ignored_is_noted_and_one_it_stopped_on_stops_the_run(studio) -> None:
    studio.fail = {"/api/v2_turnaround_render": "no GPU", "/api/v2_keyframe_render": "bad prompt"}
    with _job():
        autopilot_run.run("demo", CFG)
        log = render_jobs.get_render_job(render_jobs.current_job_id())["log"]
    assert any("Step 11 turnaround step note: no GPU" in ln for ln in log)
    assert sum("failed (bad prompt) — continuing queue" in ln for ln in log) == 2
    studio.fail, studio.calls = {"/api/v2_audio_mix_render": "ffmpeg is missing"}, []
    with pytest.raises(autopilot_run.StepFailed, match="ffmpeg is missing"):
        autopilot_run.run("demo", CFG)
    assert "/api/v2_export_make" not in studio.paths()


def test_a_studio_job_that_failed_stops_the_run(studio) -> None:
    studio.job_lines, studio.job_exit = ["Read it in stopped: the writer did not answer"], 1
    with pytest.raises(autopilot_run.StepFailed, match="the writer did not answer"):
        autopilot_run.run("demo", CFG)
    assert "/api/continuity_bootstrap" not in studio.paths() and "/api/continuity_approve" not in studio.paths()


def test_a_film_with_a_screenplay_does_not_write_it_again(studio) -> None:
    studio.has_screenplay = True
    autopilot_run.run("demo", CFG)
    assert "/api/read_it_in" not in studio.paths()


class _job:
    """Run the code inside a render job's context, as the real run is."""

    def __enter__(self):
        self.rec = render_jobs.submit_render_job("t", lambda: {})
        time.sleep(0.05)
        self.token = render_jobs._CURRENT.set(self.rec["job_id"])
        with render_jobs._LOCK:
            render_jobs._JOBS[self.rec["job_id"]]["status"] = "running"
        return self

    def __exit__(self, *a):
        render_jobs._CURRENT.reset(self.token)


def _wait(jid: str) -> dict:
    end = time.time() + 10
    while time.time() < end:
        rec = render_jobs.get_render_job(jid) or {}
        if rec.get("status") in ("done", "error", "cancelled"):
            return rec
        time.sleep(0.02)
    raise AssertionError("the run did not end")


def test_the_route_starts_one_run_per_project_and_stop_ends_it_between_steps(studio, monkeypatch) -> None:
    import threading

    go, there = threading.Event(), threading.Event()
    real = studio.__call__

    def slow(method, path, req):
        if path == "/api/global_params":
            there.set()
            go.wait(5)
        return real(method, path, req)

    monkeypatch.setattr(autopilot_run, "dispatch", slow)
    code, job = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "runonce", "cfg": CFG}))
    assert code == 200 and job["poll_url"].endswith(job["job_id"])
    _, again = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "runonce", "cfg": CFG}))
    assert again["job_id"] == job["job_id"] and again["already_running"]
    _, st = api.dispatch("GET", "/api/v2_autopilot_run", Request(query={"project": ["runonce"]}))
    assert st["running"] and st["job_id"] == job["job_id"]
    assert there.wait(5)                                                          # it is at Step 07
    render_jobs.cancel_render_job(job["job_id"])
    go.set()
    rec = _wait(job["job_id"])
    assert rec["status"] == "cancelled" and "/api/read_it_in" not in studio.paths()
    assert rec["log"][-1].startswith("✓ Stopped cleanly") and rec["stage"]["pct"] == -1
    _, st = api.dispatch("GET", "/api/v2_autopilot_run", Request(query={"project": ["runonce"]}))
    assert not st["running"]


def test_a_finished_run_shows_its_stages_and_log(studio) -> None:
    _, job = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "logme", "cfg": CFG}))
    rec = _wait(job["job_id"])
    assert rec["status"] == "done" and rec["stage"] == {"pct": 100, "text": "🎉 Full Film Complete! Opening Cinema Premiere (Step 23)…"}
    assert "▸ Step 02: Reading book & splitting chapters…" in rec["log"] and "  ✓ Master audio mixed." in rec["log"]


def test_the_page_only_starts_and_shows_the_run() -> None:
    js = Path(__file__).resolve().parents[1].joinpath("web", "static", "js", "studio_v2.js").read_text(encoding="utf-8")
    auto = js[js.index("async function launchV2AutopilotFilm"):]
    auto = auto[:auto.index("SCROLL POSITION PRESERVATION")]
    assert '"/api/v2_autopilot_run"' in auto and "rec.log" in auto
    for per_item in ("/api/v2_keyframe_render", "/api/v2_video_render", "/api/v2_turnaround_render", "/api/v2_set_render", "/api/v2_dialogue_render"):
        assert per_item not in auto, per_item
