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


def _suggested(rep, name):
    """The new description an audit offers for a character (it saves none)."""
    return next(i for i in rep["issues"] if i["target"] == f"character:{name}" and i["options"][0]["replacement_text"]
                != i["current_text"])["options"][0]["replacement_text"]


def _offered(rep, fname):
    """The corrected prompt an audit offers for a prop's or set's prompt file."""
    return next(i for i in rep["issues"] if i["field"] == fname and i.get("options"))["options"][0]["replacement_text"]


def test_step13_story_cast_and_heading(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl["scenes"][0]["heading"] = "INT. DINING ROOM - DAY"
    _w(pd / "shots" / "shotlist.json", sl)
    rep = ss.audit(pd, "noir", 14)
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "screenplay scene is" in msgs
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    assert "SEDAN OCCUPANT" in sl["scenes"][0]["shots"][1]["characters"]  # named in the action: added


def test_step6_heading_and_dialogue_that_is_a_direction(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "screenplay" / "scene-S002.json", {"scene": "S002", "heading": "int. room 409", "elements": [
        {"type": "dialogue", "character": "CLARA", "text": "A fading bruise circles her wrist."},
        {"type": "action", "text": "We see Clara at the window."}]})
    rep = ss.audit(pd, "noir", 8)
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
    rep = ss.audit(pd, "noir", 9)
    book = json.loads(bookkit.continuity_file(pd).read_text(encoding="utf-8"))
    assert book["characters"][0]["voice"] == "male"
    assert "Core motivation" in book["characters"][0]["token"]                # suggested, never saved by the audit
    new = _suggested(rep, "Jack Marlowe")
    assert "Core motivation" not in new and "trench coat" in new and "woman" not in new
    assert book["scene_log"][0]["location"] == "HOTEL ASTORIA" and book["scene_log"][0]["time"] == "MIDNIGHT"
    assert rep["fixes"] == 2                                               # the voice and the scene log
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "landmark" in msgs                                              # a location locks 2-3 landmarks


def test_step12_set_is_an_empty_plate(tmp_path, monkeypatch):
    from studio_app import step_files
    pd = _project(tmp_path, monkeypatch)
    folder = step_files.folder(pd, 13, "prompts", create=True)
    (folder / "HOTEL ASTORIA.txt").write_text("A hotel entrance under red neon at midnight. Jack waits by the door. "
                                              "Wet pavement reflects the sign.", encoding="utf-8")
    saved = (folder / "HOTEL ASTORIA.txt").read_text(encoding="utf-8")
    text = _offered(ss.audit(pd, "noir", 13), "HOTEL ASTORIA.txt")
    assert (folder / "HOTEL ASTORIA.txt").read_text(encoding="utf-8") == saved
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
    ss.audit(pd, "noir", 7)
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


# ------------------------------------------------------------------- story_flow_requirements.md (story_standards.py)
def test_step3_logline_uses_a_descriptor_not_a_name(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "production.json", {"target_minutes": 12, "aspect": "16:9"})
    _w(pd / "readin" / "coverage.json", {
        "logline": "When a client is murdered, Jack Marlowe must find the killer before Jack loses his license.",
        "logline_descriptor": "a burned-out detective",
        "synopsis": "Jack took the case. He went to the hotel. He found the key.",
        "characters": [{"name": "Jack Marlowe", "role": "protagonist"}], "key_events": ["murder"],
        "verdict": "Consider", "coverage_notes": {"premise": "x"}})
    rep = ss.audit(pd, "noir", 5)
    cov = json.loads((pd / "readin" / "coverage.json").read_text(encoding="utf-8"))
    assert "Jack" not in cov["logline"] and "a burned-out detective must" in cov["logline"]
    assert "the detective loses" in cov["logline"]
    assert cov["format"] == "short" and cov["page_count"] == 12          # header: 1 page = 1 minute
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "past tense" in msgs and "writer" in msgs and "plot & pacing" in msgs


def test_step5_template_beats_and_overview(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "readin" / "coverage.json", {"title": "Noir", "genre": "crime", "logline": "When x, y must z."})
    _w(pd / "readin" / "beats.json", {"acts": [
        {"share": 0.25, "beats": [{"name": "Opening image", "description": "Rain."}]},
        {"share": 0.5, "beats": [{"name": "Midpoint", "description": "And then he finds the key."}]},
        {"share": 0.25, "beats": [{"name": "Climax", "description": "But the gun is empty."}]}]})
    rep = ss.audit(pd, "noir", 7)
    d = json.loads((pd / "readin" / "beats.json").read_text(encoding="utf-8"))
    assert d["overview"]["title"] == "Noir" and d["overview"]["logline"]
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "Inciting Incident" in msgs and "and then" in msgs and "want" in msgs


def test_step6_thoughts_tense_and_caps(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "screenplay" / "scene-S003.json", {"scene": "S003", "heading": "INT. OFFICE - NIGHT", "elements": [
        {"type": "action", "text": "Jack remembers the war."},
        {"type": "action", "text": "Jack walked to the window."},
        {"type": "dialogue", "character": "Jack", "text": "Not tonight."}]})
    rep = ss.audit(pd, "noir", 8)
    doc = json.loads((pd / "screenplay" / "scene-S003.json").read_text(encoding="utf-8"))
    assert doc["elements"][2]["character"] == "JACK"
    msgs = " | ".join(i["issue"] for i in rep["issues"])
    assert "cannot film" in msgs and "past tense" in msgs


def test_step7_adds_ai_artifact_negatives(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "global_params.json", {"positives": "film noir", "negatives": "blurry"})
    ss.audit(pd, "noir", 2)
    neg = json.loads((pd / "global_params.json").read_text(encoding="utf-8"))["negatives"]
    assert neg.startswith("blurry") and "morphing objects" in neg and "extra fingers" in neg


def test_step9_backdrop_depth_and_prop_tiers(tmp_path, monkeypatch):
    from studio_app import step_files
    pd = _project(tmp_path, monkeypatch)
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl["scenes"][0]["shots"][1].update(props=["brass key"], action="Jack picks up the key.")
    _w(pd / "shots" / "shotlist.json", sl)
    _w(pd / "props_backdrops.json", {"items": [{"name": "brass key", "kind": "prop"},
                                               {"name": "city skyline", "kind": "backdrop"}]})
    folder = step_files.folder(pd, 10, "prompts", create=True)
    (folder / "city skyline.txt").write_text("A rain-soaked city skyline at night under neon glow, empty of people.",
                                             encoding="utf-8")
    rep = ss.audit(pd, "noir", 10)
    assert "midground" in _offered(rep, "city skyline.txt")
    assert "midground" not in (folder / "city skyline.txt").read_text(encoding="utf-8")
    items = json.loads((pd / "props_backdrops.json").read_text(encoding="utf-8"))["items"]
    assert items[0]["tier"] == "hero"                                      # Jack picks up the key: handled on screen


def test_step12_set_gets_lens_and_depth_and_light_flag(tmp_path, monkeypatch):
    from studio_app import step_files
    pd = _project(tmp_path, monkeypatch)
    folder = step_files.folder(pd, 13, "prompts", create=True)
    (folder / "OFFICE.txt").write_text("A cramped detective office with a desk and a window. Empty, no people.",
                                       encoding="utf-8")
    rep = ss.audit(pd, "noir", 13)
    text = _offered(rep, "OFFICE.txt")
    assert "35mm" in text and "midground" in text
    assert "light source" in " | ".join(i["issue"] for i in rep["issues"])


def test_step13_density_and_coverage(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl["scenes"][0]["shots"][0].update(characters=["Jack Marlowe", "Clara", "Sedan Occupant"],
                                       props=["key", "gun", "hat"], action="Jack drops the key, the gun and the hat.")
    _w(pd / "shots" / "shotlist.json", sl)
    msgs = " | ".join(i["issue"] for i in ss.audit(pd, "noir", 14, auto_apply=False)["issues"])
    assert "more than 2 characters in frame in S001-01 (3)" in msgs
    assert "more than 2 interactive props in S001-01 (3)" in msgs


def test_step18_adds_size_aspect_lighting_and_flags_repeats(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "production.json", {"aspect": "16:9"})
    out, why = ss.keyframe_fix("Jack stands under the sign at the HOTEL ASTORIA.", names=NAMES, cast=["Jack Marlowe"],
                               scene_people=["JACK MARLOWE"], place="HOTEL ASTORIA", set_token="", size="LS",
                               aspect="16:9", lighting="red neon from the left")
    assert "Framing: LS shot." in out and "Frame: 16:9." in out and "Lighting: red neon from the left." in out
    meta = {"prompts": {"S001-01": "Jack stands under the sign. LS shot, 16:9, neon light.",
                        "S001-02": "Jack stands under the sign. LS shot, 16:9, neon light."}, "locked": ["S001-01",
                                                                                                     "S001-02"]}
    keyframe_store.save(pd, meta, ["S001-01", "S001-02"])
    msgs = " | ".join(i["issue"] for i in ss.audit(pd, "noir", 18)["issues"])
    assert "repeats the keyframe before it" in msgs


def test_step19_one_camera_move(tmp_path, monkeypatch):
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "video_prompts.json", {"S001-01": {"prompt": "Slow push-in, then pan left and tilt up as Jack turns."}})
    msgs = " | ".join(i["issue"] for i in ss.audit(pd, "noir", 19)["issues"])
    assert "camera moves" in msgs


def test_generators_carry_the_standards():
    import continuity_book
    import read_it_in
    import shot_list
    import story_standards
    assert story_standards.brief(9)[:40] in continuity_book.PROMPT
    assert "15-25 word" in continuity_book.PROMPT_CHARS
    assert story_standards.brief(8) in read_it_in.ReadItIn.SCREEN_RULES
    assert "COVERAGE STANDARD" in shot_list.SCENE_PROMPT
    continuity_book.PROMPT.format(voices="male", material="x")          # still a valid format template
    assert story_standards.scope_for(1.0)["label"] == "micro-short"


def test_step6_format_fix_keeps_the_approval(tmp_path, monkeypatch):
    import screenplay
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "screenplay" / "scene-S004.json", {"scene": "S004", "heading": "int. bar - night", "elements": [
        {"type": "dialogue", "character": "Jack", "text": "Whiskey."}]})
    doc = json.loads((pd / "screenplay" / "scene-S004.json").read_text(encoding="utf-8"))
    _w(pd / "screenplay" / "approval.json", {"scene_ids": ["S004"], "hashes": {"S004": screenplay.content_hash(doc)}})
    ss.audit(pd, "noir", 8)
    doc = json.loads((pd / "screenplay" / "scene-S004.json").read_text(encoding="utf-8"))
    ap = json.loads((pd / "screenplay" / "approval.json").read_text(encoding="utf-8"))
    assert doc["heading"] == "INT. BAR - NIGHT" and doc["elements"][0]["character"] == "JACK"
    assert ap["hashes"]["S004"] == screenplay.content_hash(doc)          # still approved


def test_beats_sync_from_screenplay_keeps_the_overview(tmp_path, monkeypatch):
    import adaptation
    pd = _project(tmp_path, monkeypatch)
    _w(pd / "readin" / "beats.json", {"overview": {"theme": "truth costs", "want": "the killer"}, "acts": []})
    assert adaptation.sync_beats_from_screenplay(pd)["synced"]
    d = json.loads((pd / "readin" / "beats.json").read_text(encoding="utf-8"))
    assert d["overview"] == {"theme": "truth costs", "want": "the killer"} and d["acts"]


def test_negated_look_items_are_dropped():
    """Lighthouse re-run: "no hat, no gloves, no accessories" in the keeper's look drew a hat."""
    from studio_app.step_standards import drop_negated_items as d
    assert d("THE KEEPER, mid-fifties, navy wool overcoat, black work boots, no hat, no gloves, no accessories.") == \
        "THE KEEPER, mid-fifties, navy wool overcoat, black work boots."
    assert d("Grey suit, no tie; black shoes.") == "Grey suit; black shoes."
    assert d("A tall woman with no makeup and red hair.") == "A tall woman with no makeup and red hair."


def test_step8_asks_for_missing_clothes_and_names_a_creature(tmp_path, monkeypatch):
    """Fox short run 3: the girl's look gave no clothes (a blue top, then a brown dress), and the fox's look ("Its
    white fur carries a soft warm amber glow") never said fox (one shot drew a red fox)."""
    import bookkit
    pd = _project(tmp_path, monkeypatch)
    _w(bookkit.continuity_file(pd), {"characters": [
        {"name": "The Girl", "voice": "child", "token": "THE GIRL, seven, waist-high to an adult; short chestnut-brown hair"},
        {"name": "The White Fox", "voice": "female", "token": "Its white fur carries a soft warm amber glow."}],
        "locations": [{"name": "FOREST", "token": "FOREST, NIGHT"}]})
    rep = ss.audit(pd, "anime", 9)
    girl, fox = json.loads(bookkit.continuity_file(pd).read_text(encoding="utf-8"))["characters"]
    assert girl["token"].endswith("short chestnut-brown hair") and fox["token"].startswith("Its white fur")
    asked = next(i for i in rep["issues"] if i["target"] == "character:The Girl")
    assert "never says what they wear" in asked["issue"] and "solid" not in asked["options"][0]["replacement_text"]
    assert _suggested(rep, "The White Fox").startswith("White Fox: Its white fur")


def test_step8_moments_out_and_boots_are_no_outfit(tmp_path, monkeypatch):
    import re
    """Fox short run 4: the girl's look was "Snow sprays from her white boots in small puffs. THE GIRL, ten or eleven.
    Her boots crunch; …; short chestnut-brown hair" — a moment and a sound, and boots read as an outfit, so she wore a
    t-shirt and shorts in the snow."""
    import bookkit
    pd = _project(tmp_path, monkeypatch)
    _w(bookkit.continuity_file(pd), {"characters": [
        {"name": "The Girl", "voice": "child", "token": "Snow sprays from her white boots in small puffs. THE GIRL, ten "
                                                         "or eleven. Her boots crunch; waist-high to an adult; short "
                                                         "chestnut-brown hair"}],
        "locations": [{"name": "FOREST", "token": "FOREST, NIGHT"}]})
    rep = ss.audit(pd, "anime", 9)
    tok = _suggested(rep, "The Girl")
    assert "sprays" not in tok and "crunch" not in tok and "chestnut-brown hair" in tok
    assert not re.search(r"\b(?:coat|jacket|sweater|sweatshirt|shirt)\b", tok), tok      # none is made up: she is asked for
    assert any("what they wear" in i["issue"] for i in rep["issues"])


JUDAH = ("a large black dog, large, sturdy, shiny black fur, dark eyes, black nose, solid blue bandana, the viewscreen "
         "filling with rusty red canyons and dust, paws on the console")
MOM = ("a woman in her thirties, dark, tied back hair, dark eyes, wearing solid beige cardigan, solid white blouse, "
       "solid gray trousers, solid black flats, wiping her hands on a solid blue towel")


def test_a_cast_look_has_no_action_and_nothing_behind_the_character():
    import continuity_book as cb
    assert cb.cast_clutter(JUDAH) == [("the viewscreen filling with rusty red canyons and dust", "scenery"),
                                      ("paws on the console", "action")]
    assert cb.strip_cast_clutter(JUDAH) == ("a large black dog, large, sturdy, shiny black fur, dark eyes, black nose, "
                                            "solid blue bandana")
    assert cb.strip_cast_clutter(MOM).endswith("solid gray trousers, solid black flats")
    # a garment named after an activity or a place, colours named after scenery, and the prompt's own staging stay
    kept = ("A runner in solid red running shoes and grey house slippers, sky-blue shirt, forest green cap. Neutral A-pose, "
            "arms slightly away from the body, on a plain white background, two feet planted on a seamless studio floor. "
            "no background clutter, no held props. Negative: room, furniture, holding props")
    assert cb.cast_clutter(kept) == [] and cb.strip_cast_clutter(kept) == kept
    # the old stage rule no longer takes a face or shoulder pads (and all that followed) for an action
    doll = "a floppy rag doll, simple stitched face, solid red yarn, solid blue sailor hat"
    assert cb.sanitize_character_token(doll) == doll
    assert cb.sanitize_character_token("a goalie in black shoulder pads, solid red jersey").endswith("solid red jersey")
    assert cb.sanitize_character_token(JUDAH).endswith("solid blue bandana")


def test_step8_takes_actions_and_scenery_out_of_the_look(tmp_path, monkeypatch):
    import bookkit
    pd = _project(tmp_path, monkeypatch)
    _w(bookkit.continuity_file(pd), {"characters": [{"name": "Judah", "voice": "male", "token": JUDAH}]})
    rep = ss.audit(pd, "noir", 9)
    assert json.loads(bookkit.continuity_file(pd).read_text(encoding="utf-8"))["characters"][0]["token"] == JUDAH
    tok = _suggested(rep, "Judah")
    assert "viewscreen" not in tok and "console" not in tok and "solid blue bandana" in tok
    assert any("action taken out (paws on the console)" in i["issue"] and not i["fixed"] for i in rep["issues"])


def test_step11_outfits_and_turnaround_prompts_are_still_and_on_nothing(tmp_path, monkeypatch):
    from studio_app import step_home, turnaround_sheet
    pd = _project(tmp_path, monkeypatch)
    ws = step_home.data_file(pd, "wardrobe_states.json")
    _w(ws, {"Mom": [{"scenes": "S001", "wardrobe": "solid beige cardigan, wiping her hands on a towel, in the kitchen"}]})
    rep = ss.audit(pd, "noir", 12)
    assert "towel" in json.loads(ws.read_text(encoding="utf-8"))["Mom"][0]["wardrobe"]        # suggested, not saved
    it = next(i for i in rep["issues"] if i["target"] == "outfit:Mom:1")
    assert it["options"][0]["replacement_text"] == "solid beige cardigan" and "Mom (outfit 1)" in it["issue"]
    from studio_app import early_prompt_audit
    assert early_prompt_audit.resolve_audit_decision(pd, "noir", step_num=12, target=it["target"], field=it["field"],
                                                     issue_text=it["issue"], replacement_text="solid beige cardigan",
                                                     record_sync=False)["ok"]
    assert json.loads(ws.read_text(encoding="utf-8"))["Mom"][0]["wardrobe"] == "solid beige cardigan"
    # the turnaround is drawn from a still look, whatever the description says
    assert "towel" not in turnaround_sheet.sanitize_turnaround_subject(MOM)
    assert "console" not in turnaround_sheet.sanitize_turnaround_subject(JUDAH)
    rep = ss.audit(pd, "noir", 12, auto_apply=False)                      # nothing left to fix
    assert not any("outfit" in i["issue"] for i in rep["issues"])
