"""#3 / #19: a keyframe or clip that failed its checks is listed for the user until it is made again or accepted, and
Make Full Film stops before animating it."""
import json
import os
import time
from pathlib import Path


from studio_app import attention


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


def test_step_18_is_not_passed_while_a_keyframe_needs_the_user():
    """The run stops there, before the clips (test_film_run.py has the whole run)."""
    from studio_app import film_checks
    bad = [{"id": "S004-07", "problems": ["a policeman"]}]

    def ask(path):
        return {"keyframes": bad} if "attention" in path else {"scenes": [{"id": "S004", "shots": [{"id": "S004-07", "has_image": True}]}]}
    want = {"shots": list, "score": "", "foley": ""}
    assert film_checks.check("18", "demo", Path(), ask, want) == [{"id": "keyframe:S004-07", "text": "S004-07: a policeman"}]
    bad.clear()
    assert film_checks.check("18", "demo", Path(), ask, want) == []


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
