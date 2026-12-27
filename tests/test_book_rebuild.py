"""Rebuilding the continuity book: everyone who speaks is in it under their own name, and the user's own looks stay."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cast_records  # noqa: E402
import continuity_book as cb  # noqa: E402

LOOK = "a full-grown adult man, short dark hair, wearing solid green fatigues, solid black boots"


def _film(root: Path) -> Path:
    pd = root / "projects" / "books" / "toyfilm"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "readin").mkdir()
    els = [{"type": "action", "text": "A cardboard ship in a living room."}]
    els += [{"type": "dialogue", "character": n, "text": "Hello."}
            for n in ("KIBBLE", "SECURITY OFFICER KIBBLE", "PILOT BITS", "MOM")]
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps({"id": "S001", "heading": "INT. LIVING ROOM - DAY", "elements": els}))
    return pd


def _answer(prompt, roles, step, validate):
    d = {"title": "T", "setting": "a home", "music_theme": "piano",
         "characters": [{"name": n, "token": f"{n.title()}, a toy figure, brown eyes", "voice": "male",
                         "personality": dict.fromkeys(("temperament", "motivation", "speech", "mannerisms", "movement"), "calm")}
                        for n in ("KIBBLE", "MOM")],
         "locations": [{"name": "the living room", "token": "a bay window, a wooden floor"}], "props": []}
    validate(d)
    return d


def _names(book):
    return sorted(c["name"].lower() for c in book["characters"])


def test_the_ai_build_adds_the_speakers_it_left_out(fake_root):
    book = cb.write(_film(fake_root), _answer)
    assert _names(book) == ["kibble", "mom", "pilot bits", "security officer kibble"]


def test_both_builds_keep_a_look_written_by_hand(fake_root):
    pd = _film(fake_root)
    cb.bootstrap_from_readin(pd)
    f = cb.continuity_file(pd)
    book = json.loads(f.read_text(encoding="utf-8"))
    who = next(c for c in book["characters"] if c["name"].lower() == "security officer kibble")
    who.update(token=LOOK, manual=True)
    book["title"] = "My title"
    f.write_text(json.dumps(book), encoding="utf-8")
    for build in (lambda: cb.bootstrap_from_readin(pd), lambda: cb.write(pd, _answer)):
        after = {c["name"].lower(): c for c in build()["characters"]}
        assert after["security officer kibble"]["token"] == LOOK and after["security officer kibble"]["manual"] is True
        assert "kibble" in after and after["kibble"]["token"] != LOOK
    assert cb.bootstrap_from_readin(pd)["title"]


def test_a_removed_character_stays_out(fake_root):
    pd = _film(fake_root)
    from studio_app import step_home
    f = step_home.data_file(pd, "cast_removed.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"removed": ["PILOT BITS"]}))
    assert "pilot bits" not in _names(cb.write(pd, _answer))


def test_fatigues_are_worn():
    rec = cast_records.fallback_character("KIBBLE", "KIBBLE, a man, wearing solid green fatigues and solid black boots", "male", "", "")
    assert "fatigues" in rec["outfit"]


def test_gestures_and_repeats_are_not_looks_and_nothing_is_cut():
    assert cast_records.clean_field("wiping her hands") == ""
    assert cast_records.clean_field("solid white 'C' on chest, presses his hands against the viewscreen") == "solid white 'C' on chest"
    assert cast_records.clean_field("chasing his tail, brown eyes") == "brown eyes"
    assert cast_records.clean_field("hair reaching her waist") == "hair reaching her waist"
    long = ", ".join(f"solid blue ribbon {i}" for i in range(30))
    assert cast_records.clean_field(long) == long
    token = cast_records.compile_token({"kind": "animal", "who": "a black dog", "outfit": "solid red collar", "features": "solid red collar"})
    assert token.count("solid red collar") == 1
