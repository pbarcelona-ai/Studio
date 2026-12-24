"""#3 / #19: a keyframe or clip that failed its checks is listed for the user until it is made again or accepted, and
Make Full Film stops before animating it."""
import json
import os
import time

import pytest

from studio_app import attention, autopilot_run


def _kf(book, sid, passed, problems=()):
    k = book / "keyframes"
    k.mkdir(exist_ok=True)
    (k / f"{sid}.png").write_bytes(b"png")
    (k / f"{sid}.render.json").write_text(json.dumps({"cast_check": {"ran": True, "passed": passed, "problems": list(problems)}}))


def test_failed_keyframes_are_listed_until_accepted(book, server):
    _kf(book, "S001-01", True)
    _kf(book, "S004-07", False, ["TOMMY looks like a grown man"])
    assert attention.keyframes(book) == [{"id": "S004-07", "problems": ["TOMMY looks like a grown man"]}]
    status, out = server.api("POST", "/api/v2_attention_accept", {"project": "demo", "id": "S004-07"})
    assert status == 200 and out["keyframes"] == []
    time.sleep(0.01)
    os.utime(book / "keyframes" / "S004-07.png", (time.time() + 5, time.time() + 5))     # made again: checked again
    assert [x["id"] for x in attention.keyframes(book)] == ["S004-07"]


def test_failed_clips_are_listed(book):
    (book / "videos").mkdir(exist_ok=True)
    (book / "videos" / "S002-01.mp4").write_bytes(b"mp4")
    attention.record_clip(book, "S002-01", ["a second Judah"])
    assert attention.clips(book) == [{"id": "S002-01", "problems": ["a second Judah"]}]
    attention.record_clip(book, "S002-01", [])
    assert attention.clips(book) == []


def test_the_run_stops_before_video(monkeypatch):
    monkeypatch.setattr(autopilot_run, "_quiet", lambda *a, **k: {"keyframes": [{"id": "S004-07", "problems": ["a policeman"]}]})
    monkeypatch.setattr(autopilot_run, "_say", lambda *a, **k: None)
    with pytest.raises(autopilot_run.StepFailed, match="Stopped before video"):
        autopilot_run._stop_on_attention("demo", "keyframes", "Step 18", "video")
    monkeypatch.setattr(autopilot_run, "_quiet", lambda *a, **k: {"keyframes": []})
    autopilot_run._stop_on_attention("demo", "keyframes", "Step 18", "video")


def test_a_keyframe_that_was_not_checked_is_listed(book):
    """The picture checker was down: the check did not run, and the picture is the user's to look at. A check turned
    off on purpose (STUDIO_CAST_CHECK=0) is not listed."""
    k = book / "keyframes"
    k.mkdir(exist_ok=True)
    for sid, qa in (("S003-05", {"ran": False, "passed": True}), ("S003-06", {"ran": False, "off": True, "passed": True})):
        (k / f"{sid}.png").write_bytes(b"png")
        (k / f"{sid}.render.json").write_text(json.dumps({"cast_check": qa}))
    assert attention.keyframes(book) == [{"id": "S003-05", "problems": [attention.UNCHECKED]}]


def test_a_clip_that_was_not_checked_is_listed(book):
    (book / "videos").mkdir(exist_ok=True)
    (book / "videos" / "S002-01.mp4").write_bytes(b"mp4")
    attention.record_clip(book, "S002-01", [], ran=False)
    assert [c["id"] for c in attention.clips(book)] == ["S002-01"]
    assert "clip checker" in attention.clips(book)[0]["problems"][0]


def test_the_run_pauses_for_shots_that_could_not_be_made(monkeypatch):
    """A keyframe that failed to render stops the run too, and the user is told to press Continue autopilot."""
    said = []
    monkeypatch.setattr(autopilot_run, "_quiet", lambda *a, **k: {"keyframes": []})
    monkeypatch.setattr(autopilot_run, "_say", said.append)
    with pytest.raises(autopilot_run.StepFailed, match="need you in Step 18.*Continue autopilot"):
        autopilot_run._stop_on_attention("demo", "keyframes", "Step 18", "video", ["S005-12"])
    assert any("S005-12: could not be made" in s for s in said)
