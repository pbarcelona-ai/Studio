"""Clips, level 3: what happens in one (clip_watch.py, Step 19), and who says the line and whether the mouth matches it
(clip_watch.py and lip_check.py, Step 20). The model's answers are those qwen3.8:27b gave for real clips."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studio_app import clip_watch, engines, film_qa, lip_check, lipsync_router, picture_qa, routes_post

HERE = [{"name": "Nora", "told": "a nine-year-old girl", "card": ""}, {"name": "Gus", "told": "a big man of sixty", "card": ""}]
CALM = {"first_picture": "", "last_picture": "", "happens": "The man lifts the paper.", "things_at_start": [], "things_at_end": [], "appears_from_nothing": [], "vanishes": [],
        "turns_into_something_else": [], "who_moves_the_mouth": "nobody"}
IMPOSSIBLE = {"why": "", "answer": "impossible"}


@pytest.fixture()
def model(monkeypatch):
    m = type("M", (), {"answers": [], "asked": []})()

    def chat(text, shape, image="", most=900, timeout=0.0, **more):
        m.asked.append((text, image, more))
        a = m.answers.pop(0) if m.answers else None
        return (a, "stand-in") if a is not None else None
    monkeypatch.setattr(picture_qa, "_chat", chat)
    monkeypatch.setattr(clip_watch, "pictures", lambda mp4, many=12, width=640: ["x"] * many)
    return m


@pytest.fixture()
def clip(tmp_path):
    f = tmp_path / "videos" / "S001-01.mp4"
    f.parent.mkdir()
    f.write_bytes(b"clip")
    return f


def test_a_kite_that_comes_from_nowhere_is_an_error_and_the_next_try_is_told(tmp_path, clip, model):
    model.answers = [{**CALM, "appears_from_nothing": ["a red kite"]}, IMPOSSIBLE]
    got = clip_watch.faults(tmp_path, clip)
    assert [(f["received"], f["level"]) for f in got] == [("a red kite appears out of nowhere", "error")]
    assert got[0]["fix"] == "Nothing new appears during the shot."


def test_an_insect_that_flies_off_is_a_note(tmp_path, clip, model):
    model.answers = [{**CALM, "vanishes": ["a mosquito"]}, {"why": "It flew away.", "answer": "explained"}]
    assert [f["level"] for f in clip_watch.faults(tmp_path, clip)] == ["note"]


def test_an_answer_that_is_missing_half_way_is_not_a_pass(tmp_path, clip, model):
    model.answers = [{**CALM, "vanishes": ["a kite"]}]
    assert clip_watch.faults(tmp_path, clip) is None
    model.answers = [IMPOSSIBLE]
    assert [f["level"] for f in clip_watch.faults(tmp_path, clip)] == ["error"]                 # it goes on from what was answered


def test_a_list_that_says_none_is_empty(tmp_path, clip, model):
    model.answers = [{**CALM, "vanishes": ["None.", " "], "appears_from_nothing": ["nothing"]}]
    assert clip_watch.faults(tmp_path, clip) == []


def test_a_clip_is_watched_once_and_not_at_all_without_a_model(tmp_path, clip, model):
    assert clip_watch.faults(tmp_path, clip) is None                                       # nobody answered: not checked
    model.answers = [CALM]
    assert clip_watch.faults(tmp_path, clip) == []
    n = len(model.asked)
    assert clip_watch.faults(tmp_path, clip, look=False) == [] and len(model.asked) == n
    clip.write_bytes(b"another clip")
    assert clip_watch.faults(tmp_path, clip, look=False) is None                           # a new clip was not watched yet


def people(nora, gus):
    return {"people": [{"name": "Nora", "where": nora[0], "mouth": nora[1]}, {"name": "Gus", "where": gus[0], "mouth": gus[1]}]}


@pytest.mark.parametrize("answer,side", [
    (people(("left", "hidden"), ("right", "seen")), "right"), (people(("left", "seen"), ("moves", "seen")), "unsure"),
    (people(("left", "seen"), ("right", "hidden")), "away"), (people(("right", "seen"), ("right", "seen")), "unsure"), ({"people": []}, "unsure")])
def test_where_the_speaker_is(tmp_path, clip, model, answer, side):
    model.answers = [answer]
    assert clip_watch.side_of(tmp_path, clip, "Gus", HERE) == side


@pytest.mark.parametrize("text,who", [("The man (right side)", "Gus"), ("the_man (right side)", "Gus"), ("nobody", "nobody"), ("No one talks.", "nobody"), ("The girl and the man", "unsure"), ("a face", "unsure"),
                                      ("The young girl on the left", "Nora")])
def test_who_talks_is_read_from_what_was_seen(tmp_path, clip, model, text, who):
    model.answers = [{**CALM, "who_moves_the_mouth": text}]
    assert clip_watch.who_talks(tmp_path, clip, HERE) == who


def test_what_becomes_another_thing_needs_no_second_look(tmp_path, clip, model):
    model.answers = [{**CALM, "turns_into_something_else": ["the kite"]}]
    assert [f["level"] for f in clip_watch.faults(tmp_path, clip)] == ["error"] and len(model.asked) == 1


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_pictures_are_of_the_whole_clip(tmp_path):
    f = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=d=3:s=128x72:r=24", str(f)], check=True)
    assert len(clip_watch.pictures(f)) == 12 and len(clip_watch.pictures(f, 4)) == 4
    assert clip_watch.pictures(f, 2)[0] != clip_watch.pictures(f, 2)[-1]
    f.write_bytes(b"not a film")
    assert clip_watch.pictures(f) == []


# ---------------------------------------------------------------- the lip-sync score
def face(score, offset=0, x=0.5, size=200, frames=130):
    return {"score": score, "offset": offset, "x": x, "size": size, "frames": frames, "distance": 7.0}


@pytest.mark.parametrize("faces,side,live,said", [
    ([face(6.7)], "", True, []),                                                                # in time
    ([face(6.4, 10)], "", True, ["the line comes 0.4 s too late"]),
    ([face(6.4, -10)], "", False, ["the line comes 0.4 s too early"]),
    ([face(0.9, x=0.3), face(5.0, x=0.7)], "left", True, ["the one on the right moves the mouth to it"]),
    ([face(0.9, x=0.3), face(5.0, x=0.7)], "right", True, []),
    ([face(0.8)], "", True, ["a mouth that does not match it (score 0.8; a match has 3 or more)"]),
    ([face(0.8)], "", False, None),                                                             # a drawn face: it says nothing
    ([face(1.7)], "", True, None), ([face(0.8, frames=80)], "", True, None), ([face(6.0, frames=30)], "", True, None), ([face(6.0, size=60)], "", True, None), ([], "", True, None), (None, "", True, None)])
def test_what_a_score_says(faces, side, live, said):
    got = lip_check.faults(faces, 5.2, "Nora", side, live)
    assert (None if got is None else [f["received"] for f in got]) == said


def test_a_short_line_is_not_judged():
    assert lip_check.faults([face(5.0)], 2.0, "Nora", "", True) is None


def test_only_live_action_faces_are_known():
    assert lip_check.knows("live_action") and lip_check.knows("realistic") and not lip_check.knows("pixar_3d") and not lip_check.knows("")


def test_a_clip_is_scored_once_per_line(tmp_path, clip, monkeypatch):
    wav, asked = tmp_path / "a.wav", []
    wav.write_bytes(b"x")
    monkeypatch.setattr(lipsync_router, "media_seconds", lambda p: 3.0)
    assert lip_check.scores(tmp_path, [(clip, wav)]) == [None]                                  # not installed
    monkeypatch.setattr(engines, "ready", lambda e: True)
    monkeypatch.setattr(engines, "measure", lambda e, items: asked.append(items) or [{"ok": True, "faces": [face(5.0)]}])
    for _ in range(2):
        assert lip_check.scores(tmp_path, [(clip, wav)])[0][0]["score"] == 5.0
    assert len(asked) == 1 and asked[0][0]["seconds"] == 3.0


# ---------------------------------------------------------------- before the lip-sync: who speaks
@pytest.fixture()
def shot(tmp_path, clip, monkeypatch):
    monkeypatch.setattr(lipsync_router, "plan", lambda slug, pd, pairs: {"shots": [{"shot_id": p["shot_id"], "action": "sync"} for p in pairs]})
    monkeypatch.setattr(film_qa, "people", lambda pd, names: HERE)
    seen = {"side": "unsure"}
    monkeypatch.setattr(clip_watch, "side_of", lambda *a, **k: seen["side"])

    def find(two=True, body=None, **pair):
        p = {"shot_id": "S001-01", "video": clip, "speaker": "Nora", "characters": ["Nora", "Gus"], "is_two_shot": two, "speaker_side": "", **pair}
        routes_post._find_speakers(tmp_path, [p], body or {})
        return p
    return seen, find


def test_two_people_and_nobody_knows_who_speaks_is_not_synced(shot):
    seen, find = shot
    p = find()
    assert p["stop"][0] == "failed" and p["stop"][-1].startswith("choose where Nora is")
    assert "stop" not in find(two=False) and "stop" not in find(speaker_side="left") and "stop" not in find(body={"speaker_side": "full"})
    seen["side"] = "right"
    assert find(speaker_side="left")["speaker_side"] == "right"                                 # what is seen goes before what the shot list says
    seen["side"] = "away"
    assert find()["stop"][0] == "skipped"


def test_your_choice_goes_first(shot, tmp_path):
    seen, find = shot
    seen["side"] = "right"
    pp = tmp_path / "postprod_v2.json"
    pp.write_text(json.dumps({"polish": {"speaker_targets": {"S001-01": {"side": "left"}}}}), encoding="utf-8")
    p = find()
    assert "stop" not in p and p["speaker_side"] == ""                                          # the saved side is read where the picture is cut
    pp.write_text(json.dumps({"polish": {"speaker_targets": {"S001-01": {"side": "none"}}}}), encoding="utf-8")
    assert find()["stop"][0] == "skipped" and find(two=False)["stop"][0] == "skipped"


def test_step_20_says_who_talks_and_what_was_not_checked(tmp_path, clip, monkeypatch):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"x")
    one = {"shot_id": "S001-01", "video": clip, "wavs": [wav], "speaker": "Nora", "characters": ["Nora", "Gus"], "is_two_shot": True, "speaker_side": ""}
    monkeypatch.setattr(routes_post, "_speaking_shot_pairs", lambda pd: [one])
    monkeypatch.setattr(lipsync_router, "media_seconds", lambda p: 3.0)
    monkeypatch.setattr(film_qa, "people", lambda pd, names: HERE)
    monkeypatch.setattr(clip_watch, "side_of", lambda *a, **k: "left")
    monkeypatch.setattr(clip_watch, "who_talks", lambda *a, **k: "Gus")
    got = list(film_qa._speaking(Path(tmp_path), {"look": True}, {"S001-01"}))
    assert [(x["id"], x["received"]) for x in got] == [("lips:S001-01", "Gus talks")]
    monkeypatch.setattr(clip_watch, "who_talks", lambda *a, **k: "nobody")
    got = list(film_qa._speaking(Path(tmp_path), {"look": True}, {"S001-01"}))
    assert [x["level"] for x in got] == ["note"] and "S001-01" in got[0]["text"] and "Not checked" in got[0]["text"]
    assert list(film_qa._speaking(Path(tmp_path), {}, set())) == []


def test_a_clip_made_again_is_no_longer_lip_synced(tmp_path, monkeypatch):
    from studio_app import routes_post
    from studio_app.api import Request
    kept = tmp_path / "videos" / "pre_lipsync" / "S001-01.mp4"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"the first clip")
    monkeypatch.setattr(routes_post, "pdir", lambda *_a: tmp_path)

    def fails(*_a):
        raise ValueError("no card")
    monkeypatch.setattr(routes_post, "_render_clip", fails)
    with pytest.raises(ValueError):
        routes_post._v2_video_render(Request(query={}, body={"project": "x", "id": "S001-01"}))
    assert kept.is_file()                                       # nothing was made: the clip that is there is still the synced one
    monkeypatch.setattr(routes_post, "_render_clip", lambda *_a: {"status": "ok"})
    routes_post._v2_video_render(Request(query={}, body={"project": "x", "id": "S001-01"}))
    assert not kept.exists() and (kept.parent / "earlier" / "S001-01.mp4").read_bytes() == b"the first clip"


def test_a_scorer_that_stops_is_not_checked(tmp_path, clip, monkeypatch):
    from studio_app.common import PlanError
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"x")
    monkeypatch.setattr(lip_check.engines, "ready", lambda *_a: True)

    def stops(*_a, **_k):
        raise PlanError("out of memory")
    monkeypatch.setattr(lip_check.engines, "measure", stops)
    assert lip_check.scores(tmp_path, [(clip, wav)]) == [None]
