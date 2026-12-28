"""Step 19: the Studio makes every clip of a film in one background job (clip_batch.py), not a loop in the page."""
from __future__ import annotations

import threading
import time

import pytest

from studio_app import api, clip_batch, render_jobs, routes_get, routes_post
from studio_app.api import Request


def _shots(*rows):
    return {"scenes": [{"shots": [dict(zip(("id", "has_image", "has_video", "clip_source"), r)) for r in rows]}]}


@pytest.fixture
def film(monkeypatch):
    """S001-01 has its clip, S001-02 and S002-01 have a keyframe, S002-02 is made from text, S002-03 has nothing yet."""
    monkeypatch.setattr(routes_get, "_v2_keyframes", lambda r: _shots(
        ("S001-01", True, True, "keyframe"), ("S001-02", True, False, "keyframe"), ("S002-01", True, False, "keyframe"),
        ("S002-02", False, False, "text"), ("S002-03", False, False, "keyframe")))
    made: list[dict] = []

    def render(r: Request):
        made.append(dict(r.body))
        if r.body["id"] == "S002-01":
            raise RuntimeError("Wan2GP ran out of memory")
        return {"status": "ok", "fallback_reason": "no video model" if r.body["id"] == "S002-02" else ""}

    monkeypatch.setattr(routes_post, "_v2_video_render", render)
    return made


def test_every_missing_clip_is_made_and_one_failure_does_not_stop_the_rest(film) -> None:
    res = clip_batch.render_all("demo", "wan22")
    assert [b["id"] for b in film] == ["S001-02", "S002-01", "S002-02"]          # not the one with a clip, nor the one with no keyframe
    assert all(b["engine"] == "auto" and b["text_model"] == "wan22" and b["project"] == "demo" for b in film)
    assert res["done"] == ["S001-02", "S002-02"] and res["skipped"] == 1 and res["total"] == 3
    assert res["failed"] == [{"id": "S002-01", "error": "Wan2GP ran out of memory"}]
    assert res["fallbacks"] == [{"id": "S002-02", "reason": "no video model"}]


def test_a_faulty_clip_is_made_again_with_a_new_random_start(film) -> None:
    clip_batch.render_all("demo")
    assert not any("fresh_seed" in b for b in film)
    film.clear()
    clip_batch.render_all("demo", fresh=True)
    assert film and all(b["fresh_seed"] is True for b in film)


def _wait(jid: str, s: float = 10) -> dict:
    end = time.time() + s
    while time.time() < end:
        rec = render_jobs.get_render_job(jid) or {}
        if rec.get("status") in ("done", "error", "cancelled"):
            return rec
        time.sleep(0.02)
    raise AssertionError("the job did not finish")


def test_the_route_runs_in_the_background_and_only_once_per_project(monkeypatch) -> None:
    monkeypatch.setattr(routes_get, "_v2_keyframes", lambda r: _shots(("S001-01", True, False, ""), ("S001-02", True, False, "")))
    go, labels = threading.Event(), []

    def render(r: Request):
        go.wait(5)
        labels.append((render_jobs.get_render_job(render_jobs.current_job_id()) or {}).get("label"))
        return {"status": "ok"}

    monkeypatch.setattr(routes_post, "_v2_video_render", render)
    code, first = api.dispatch("POST", "/api/v2_video_render_all", Request(body={"project": "demo", "async": True}))
    assert code == 200 and first["poll_url"].endswith(first["job_id"])
    _, again = api.dispatch("POST", "/api/v2_video_render_all", Request(body={"project": "demo", "async": True}))
    assert again["job_id"] == first["job_id"] and again["already_running"]           # never two runs making the same clips
    go.set()
    rec = _wait(first["job_id"])
    assert rec["status"] == "done" and rec["result"]["done"] == ["S001-01", "S001-02"]
    assert labels == ["Clip 1 of 2 (S001-01)", "Clip 2 of 2 (S001-02)"] and rec["label"] == "Made 2 of 2 clips"
    _, later = api.dispatch("POST", "/api/v2_video_render_all", Request(body={"project": "demo", "async": True}))
    assert later["job_id"] != first["job_id"]                                     # a finished run does not block the next one
    _wait(later["job_id"])


def test_stop_ends_the_run_between_clips(monkeypatch) -> None:
    monkeypatch.setattr(routes_get, "_v2_keyframes", lambda r: _shots(*[(f"S001-0{i}", True, False, "") for i in range(1, 6)]))
    made: list[str] = []

    def render(r: Request):
        made.append(r.body["id"])
        render_jobs.cancel_render_job(render_jobs.current_job_id())           # Stop pressed while the first clip is made
        return {"status": "ok"}

    monkeypatch.setattr(routes_post, "_v2_video_render", render)
    _, job = api.dispatch("POST", "/api/v2_video_render_all", Request(body={"project": "stopme", "async": True}))
    assert _wait(job["job_id"])["status"] == "cancelled" and made == ["S001-01"]


def test_a_clip_stopped_part_way_is_not_counted_as_failed(monkeypatch) -> None:
    monkeypatch.setattr(routes_get, "_v2_keyframes", lambda r: _shots(("S001-01", True, False, ""), ("S001-02", True, False, "")))

    def render(r: Request):
        render_jobs.cancel_render_job(render_jobs.current_job_id())
        raise RuntimeError("Wan2GP was stopped")                               # what a runner says when its process is killed

    monkeypatch.setattr(routes_post, "_v2_video_render", render)
    _, job = api.dispatch("POST", "/api/v2_video_render_all", Request(body={"project": "stopme2", "async": True}))
    assert _wait(job["job_id"])["status"] == "cancelled"


def test_make_full_film_makes_the_clips_with_the_bar_naming_each(film) -> None:
    rec = render_jobs.submit_render_job("t", lambda: clip_batch.render_all("demo", stage=(85, 88)))
    end = time.time() + 10
    while (render_jobs.get_render_job(rec["job_id"]) or {}).get("status") not in ("done", "error") and time.time() < end:
        time.sleep(0.02)
    done = render_jobs.get_render_job(rec["job_id"])
    assert done["status"] == "done" and "  Animating S002-02 (3/3)…" in done["log"]
    assert done["stage"] == {"pct": 87, "text": "Step 19: clip 3 of 3 (S002-02)"}
    assert done["label"] == "t"                                                 # the run keeps its own name
