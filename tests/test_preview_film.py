"""The film without clips (preview_film.py): the keyframes at the real timing with the voices and the music, and never a clip."""
from __future__ import annotations

import array
import json
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

import edl
import film_settings
import step_layout
import step_lock
from studio_app import dialogue_record, film_assembly, preview_film, render_jobs, routes_post
from studio_app.api import Request, dispatch
from tests.test_film_items import film, real, wait  # noqa: F401
from tests.test_film_qa import put, sound_film  # noqa: F401


def look():
    code, out = dispatch("GET", "/api/v2_preview", Request(query={"project": ["demo"]}, body={}))
    assert code == 200, out
    return out


def post(ok=True, **body):
    code, out = dispatch("POST", "/api/v2_preview", Request(query={}, body={"project": "demo", **body}))
    assert (code < 400) is ok, out
    return out


def voice(p: Path, seconds: float, level=9000):
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(array.array("h", ([level] * 24 + [-level] * 24) * int(seconds * 1000)).tobytes())


@pytest.fixture()
def ready(film):  # noqa: F811
    """Three shots of 2 seconds; the lines of the first and the third are recorded, there is no music."""
    pd, _ = film
    for d in ("score", "foley"):
        shutil.rmtree(real(pd, f"audio/{d}"), ignore_errors=True)
    rec = {}
    for lid, shot in (("S001-01", "S001-01"), ("S002-01", "S002-01")):
        voice(real(pd, f"audio/dialogue/{lid}.wav"), 1.0)
        rec[lid] = {"shot": shot, "text": "x", "speaker": "x"}
    put(dialogue_record._path(step_layout.project_path(pd)), rec)
    return pd


def loud(p: Path, at: float) -> bool:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-t", "0.2", "-i", str(p), "-ac", "1", "-f", "s16le", "-"], stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    return max((abs(v) for v in array.array("h", raw[: len(raw) // 2 * 2])), default=0) > 1000


def test_the_whole_film_from_keyframes_at_the_real_timing(ready, monkeypatch):
    monkeypatch.setattr(routes_post, "_v2_video_render", lambda *_a: pytest.fail("a clip was made"))
    seen = []
    whole = film_assembly.assemble
    monkeypatch.setattr(film_assembly, "assemble", lambda r, timeline, *a, **k: seen.extend(timeline) or whole(r, timeline, *a, **k))
    clips = {f: f.read_bytes() for f in real(ready, "videos").glob("*.mp4")}
    voice(real(ready, "audio/dialogue/S002-01.wav"), 2.5)                    # longer than its shot of 2 seconds
    v = look()
    assert [(s["shot"], s["start"], s["seconds"]) for s in v["shots"]] == [("S001-01", 0, 2), ("S001-02", 2, 2), ("S002-01", 4, 2.85)] and v["url"] == ""
    rec = wait(post(action="make"))
    assert rec["status"] == "done", rec
    assert clips and [p.suffix for p, _s in seen] == [".png"] * 3 and {f: f.read_bytes() for f in clips} == clips
    f = preview_film._file(ready)
    assert film_assembly.frames_in(f) == round(6.85 * 24)
    assert [loud(f, t) for t in (0.3, 1.4, 3.0, 4.3, 6.3)] == [True, False, False, True, True]      # each line at its own shot
    v = look()
    assert v["current"] is True and v["url"] and rec["result"]["voices"] == 2
    assert routes_post._film_cut(ready)[0]["path"].suffix == ".mp4"          # the finished film still takes the clips


def test_a_new_length_is_kept_and_previewed_without_a_clip(ready):
    wait(post(action="make"))
    out = post(action="lengths", lengths={"S001-02": "3.5", "S001-01": "2"})
    assert out["changed"] == ["S001-02"] and out["total"] == 7.5 and out["current"] is False and out["url"]
    assert routes_post._shotlist_seconds(ready)["S001-02"] == 3.5
    wait(post(action="make"))
    assert look()["current"] is True and film_assembly.frames_in(preview_film._file(ready)) == 180


@pytest.mark.parametrize("lengths", [{"S001-02": "0.2"}, {"S001-02": "nan"}, {"S001-02": "31"}, {"S001-02": None}, {"S009-01": "3"}])
def test_a_wrong_length_changes_nothing(ready, lengths):
    f = real(ready, "shots/shotlist.json")
    before = f.read_bytes()
    post(ok=False, action="lengths", lengths={"S001-01": "3", **lengths})
    assert f.read_bytes() == before


def test_a_locked_shot_list_keeps_its_lengths_and_can_be_previewed(ready):
    step_lock.lock(ready, 14)
    assert look()["locked"] is True
    assert "locked" in str(post(ok=False, action="lengths", lengths={"S001-02": "3"}))
    assert wait(post(action="make"))["status"] == "done"


def test_a_shot_without_a_keyframe_is_a_card_and_a_line_without_a_voice_is_told(ready):
    real(ready, "keyframes/S001-02.png").unlink()
    real(ready, "audio/dialogue/S002-01.wav").unlink()
    rec = wait(post(action="make"))
    assert rec["result"]["no_picture"] == ["S001-02"]
    s = {x["shot"]: x for x in look()["shots"]}
    assert s["S001-02"]["picture"] is False and s["S002-01"]["silent"] is True and s["S001-01"]["silent"] is False


def test_the_timeline_editors_cut_is_followed(ready):
    edl.assemble(ready)
    ids = [v["id"] for v in edl.cut(edl.load(ready))["tracks"]["video"]]
    edl.apply(ready, "trim", {"id": ids[1], "seconds": 4})
    edl.apply(ready, "move", {"id": ids[2], "to": 0})
    s = look()["shots"]
    assert [(x["shot"], x["seconds"], x["own_length"]) for x in s] == [("S002-01", 2, False), ("S001-01", 2, False), ("S001-02", 4, True)]


def test_the_music_is_in_it_unless_the_user_said_no(ready):
    assert preview_film._mix(ready)["use_score"] is True                     # "none" by default is nobody's choice
    put(Path(ready) / "demo.pstudio", {"name": "demo"})
    assert preview_film._mix(ready)["use_score"] is True
    film_settings.put(ready, "make_film.music", "none", by="user")
    assert preview_film._mix(ready)["use_score"] is False


def test_a_new_voice_or_picture_makes_the_preview_old_and_a_stop_keeps_it(ready, monkeypatch):
    wait(post(action="make"))
    was = preview_film._file(ready).read_bytes()
    voice(real(ready, "audio/dialogue/S001-01.wav"), 1.2)
    assert look()["current"] is False

    def stopped(*_a, **_k):
        raise render_jobs.Cancelled("stop")
    monkeypatch.setattr(film_assembly, "assemble", stopped)
    assert wait(post(action="make"))["status"] != "done"
    assert preview_film._file(ready).read_bytes() == was and getattr(routes_post._PREVIEW, "cut", None) is None
    post(ok=False, action="else")


def test_a_preview_that_is_being_watched_does_not_stop_the_next_one(ready):
    wait(post(action="make"))
    first = preview_film._file(ready)
    with first.open("rb") as playing:                                        # as Studio holds it for a paused player
        playing.read(10)
        assert wait(post(action="make"))["status"] == "done"
        second = preview_film._file(ready)
        assert second != first and look()["url"].split("?")[0].endswith(second.name)
    wait(post(action="make"))
    assert not first.exists() and not second.exists() and len(list(second.parent.glob("preview_film_*.mp4"))) == 1


def test_the_window():
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("node or jsdom is not installed")
    r = subprocess.run(["node", "previewfilm.js"], cwd=js, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    d = json.loads(r.stdout.strip().splitlines()[-1])
    assert d["buttons"] == 2 and d["open"] is True and d["film"] is True and d["make"] == "Make the preview" and d["bold"] == 0
    assert d["off"] == [False, False, True] and "2.35 s: its line needs it" in d["notes"][0] and d["notes"][1] == "no keyframe yet" and "timeline editor" in d["notes"][2]
    assert d["keep"] == "Keep the 1 new length and preview" and d["after"] == "Preview again"
    assert d["sent"] == [{"project": "demo", "action": "lengths", "lengths": {"S001-02": "3"}}, {"project": "demo", "action": "make"}]
    assert "No clip was made" in d["said"] and "S001-02" in d["said"] and d["src"] == "/film.mp4?v=1" and d["old"] is True and d["at"] > 2.3
