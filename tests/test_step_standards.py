"""Each step's auditor holds the step to its craft standard and to the story (scripts/studio_app/step_standards.py)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import step_layout  # noqa: E402
from studio_app import early_prompt_audit, keyframe_store, step_standards as ss  # noqa: E402

NAMES = ["JACK MARLOWE", "CLARA", "SEDAN OCCUPANT"]


def _w(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")


def _project(tmp_path: Path, monkeypatch):
    root = tmp_path / "noir"
    root.mkdir()
    pd = step_layout.project_path(root)
    monkeypatch.setattr(ss, "_names", lambda _pd, _slug: list(NAMES))
    _w(pd / "screenplay" / "scene-S001.json", {"scene": "S001", "heading": "EXT. HOTEL ASTORIA - MIDNIGHT", "elements": [
        {"type": "action", "text": "JACK MARLOWE stands under the sign. Across the street the SEDAN OCCUPANT waits."},
        {"type": "dialogue", "character": "JACK", "text": "Room 409. Let's finish this."}]})
    _w(pd / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. HOTEL ASTORIA - MIDNIGHT", "shots": [
        {"n": 1, "type": "LS", "angle": "low", "seconds": 3, "characters": ["Jack Marlowe"],
         "action": "Jack stands under the sign."},
        {"n": 2, "type": "CU", "angle": "eye", "seconds": 2, "characters": ["Jack Marlowe"],
         "action": "Jack looks at the key while the Sedan Occupant watches."}]}]})
    return pd


def test_visual_only_drops_dossier_notes():
    tok = ("A weary 1940s detective in a fedora. Core motivation: to finish this. Internal flaw/fear: none. "
           "Speech pattern: clipped. Arc trajectory, no further change is shown.")
    assert ss.visual_only(tok) == "A weary 1940s detective in a fedora."


def test_normalize_heading_master_scene_format():
    assert ss.normalize_heading("int. kitchen – day") == "INT. KITCHEN - DAY"
    assert ss.normalize_heading("Ext hotel astoria", "night") == "EXT. HOTEL ASTORIA - NIGHT"
    assert ss.normalize_heading("int/ext car: dusk") == "INT./EXT. CAR - DUSK"
    assert ss.place_of("EXT. HOTEL ASTORIA - MIDNIGHT") == "HOTEL ASTORIA"


def test_named_matches_first_name_but_not_a_title():
    assert ss._named("JACK MARLOWE", "JACK pockets the key")
    assert ss._named("CAPTAIN TOMMY", "Tommy waves")
    assert not ss._named("CAPTAIN TOMMY", "the captain's chair")


def test_keyframe_fix_set_cast_story_and_one_moment():
    text = ("Jack stands under the sign. Core motivation: to finish this. Clara waves from a window. "
            "Jack walks to the doors, then pushes them open.")
    out, why = ss.keyframe_fix(text, names=NAMES, cast=["Jack Marlowe", "Sedan Occupant"],
                               scene_people=["JACK MARLOWE", "SEDAN OCCUPANT"], place="HOTEL ASTORIA",
                               set_token="Wet pavement under red neon.")
    assert "Core motivation" not in out and "Clara" not in out          # dossier note, character not in the scene
    assert "then" not in out.lower()                                     # one discrete moment
    assert "Sedan Occupant" in out and "Set (HOTEL ASTORIA): Wet pavement under red neon." in out
    assert len(why) >= 4


def test_step18_fixes_built_prompts_and_only_offers_fixes_for_yours(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    meta = {"prompts": {"S001-01": "Jack stands under the sign. Speech pattern: clipped. The rain is heavy tonight.",
                        "S001-02": "Jack looks down at the brass key in his glove. Speech pattern: clipped words."},
            "user_edited": ["S001-02"]}
    keyframe_store.save(pd, meta, ["S001-01", "S001-02"])
    rep = ss.audit(pd, "noir", 18)
    after = keyframe_store.load(pd)
    fixed = after["prompts"]["S001-01"]
    assert "Speech pattern" not in fixed and "HOTEL ASTORIA" in fixed
    assert "S001-01" not in after.get("user_edited", [])                 # an audit fix is not your edit
    assert "Speech pattern" in after["prompts"]["S001-02"]               # yours: never rewritten
    dec = [i for i in rep["issues"] if i.get("needs_user_decision")]
    assert dec and dec[0]["field"] == "S001-02.txt" and dec[0]["options"][0]["replacement_text"]
    assert rep["fixes"] >= 1


def test_step13_story_cast_and_heading(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl["scenes"][0]["heading"] = "INT. DINING ROOM - DAY"
    _w(pd / "shots" / "shotlist.json", sl)
    rep = ss.audit(pd, "noir", 13)
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "screenplay scene is" in msgs
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    assert "SEDAN OCCUPANT" in sl["scenes"][0]["shots"][1]["characters"]  # named in the action: added


def test_step6_heading_and_dialogue_that_is_a_direction(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "screenplay" / "scene-S002.json", {"scene": "S002", "heading": "int. room 409", "elements": [
        {"type": "dialogue", "character": "CLARA", "text": "A fading bruise circles her wrist."},
        {"type": "action", "text": "We see Clara at the window."}]})
    rep = ss.audit(pd, "noir", 6)
    doc = json.loads((pd / "screenplay" / "scene-S002.json").read_text(encoding="utf-8"))
    assert doc["heading"] == "INT. ROOM 409"
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "no time of day" in msgs and "reads as a stage direction" in msgs and "camera direction" in msgs


def test_step8_token_and_voice_follow_the_story(tmp_path, monkeypatch):
    import bookkit
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "readin" / "coverage.json", {"characters": [{"name": "Jack Marlowe",
                                                          "description": "He is tired. His coat is wet."}]})
    _w(bookkit.continuity_file(pd), {"characters": [{"name": "Jack Marlowe", "voice": "female",
        "token": "A weary detective in a charcoal trench coat and fedora. Core motivation: to finish this."}],
        "locations": [{"name": "HOTEL ASTORIA", "token": "HOTEL ASTORIA, MIDNIGHT"}]})
    rep = ss.audit(pd, "noir", 8)
    book = json.loads(bookkit.continuity_file(pd).read_text(encoding="utf-8"))
    assert book["characters"][0]["voice"] == "male"
    assert "Core motivation" not in book["characters"][0]["token"]
    assert rep["fixes"] == 2


def test_step12_set_is_an_empty_plate(tmp_path, monkeypatch):
    from studio_app import step_files
    pd = _project(tmp_path, monkeypatch)
    folder = step_files.folder(pd, 12, "prompts", create=True)
    (folder / "HOTEL ASTORIA.txt").write_text("A hotel entrance under red neon at midnight. Jack waits by the door. "
                                              "Wet pavement reflects the sign.", encoding="utf-8")
    ss.audit(pd, "noir", 12)
    text = (folder / "HOTEL ASTORIA.txt").read_text(encoding="utf-8")
    assert "Jack" not in text and "no people" in text.lower()


def test_step22_mix_meets_loudness_and_dialogue_standard(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "postprod_v2.json", {"mix": {"dialogue_db": 0, "score_db": -2, "foley_db": -3, "ducking": False,
                                         "lufs": -5}})
    rep = ss.audit(pd, "noir", 22)
    mix = json.loads((pd / "postprod_v2.json").read_text(encoding="utf-8"))["mix"]
    assert mix == {"dialogue_db": 0, "score_db": -6, "foley_db": -3, "ducking": True, "lufs": -14}
    assert rep["fixes"] == 3


def test_step5_act_shares_scaled_to_100(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "readin" / "beats.json", {"acts": [{"share": 0.3}, {"share": 0.6}, {"share": 0.3}]})
    ss.audit(pd, "noir", 5)
    acts = json.loads((pd / "readin" / "beats.json").read_text(encoding="utf-8"))["acts"]
    assert abs(sum(a["share"] for a in acts) - 1.0) < 0.01


def test_no_auto_apply_changes_nothing(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "postprod_v2.json", {"mix": {"dialogue_db": 0, "score_db": -2, "ducking": False, "lufs": -5}})
    rep = ss.audit(pd, "noir", 22, auto_apply=False)
    assert json.loads((pd / "postprod_v2.json").read_text(encoding="utf-8"))["mix"]["lufs"] == -5
    assert rep["fixes"] == 0 and len(rep["issues"]) == 3


def test_every_step_has_an_auditor_and_audit_step_runs_it(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    for step in range(1, 24):
        assert "error" not in ss.audit(pd, "noir", step, auto_apply=False), step
    monkeypatch.setattr(early_prompt_audit, "add_prompt_review", lambda *a, **k: None)
    rep = early_prompt_audit.audit_step(pd, "noir", 16, use_llm=False)
    assert rep["standards"]["step"] == 16
