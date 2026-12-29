"""Cast records (scripts/cast_records.py) and the cast check (scripts/studio_app/cast_check.py): one record per
character, set and prop, the look text built from its fields, and a picture check that compares a vision model's
description with those records."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cast_records as cr  # noqa: E402


def test_clean_field_keeps_only_what_a_camera_sees():
    assert cr.clean_field("short brown hair; her boots crunch") == "short brown hair"
    assert cr.clean_field("a weathered face. Serves as the story's agent of change") == "a weathered face"
    assert cr.clean_field("navy wool coat, no hat") == "navy wool coat"
    assert cr.clean_field("A motor whir, small and strained") == ""
    assert cr.clean_field("Snow sprays from her white boots") == ""


def test_compile_token_is_built_from_fields_in_order():
    rec = {"kind": "person", "who": "a man in his mid fifties", "build": "tall, lean", "hair": "Short grey hair",
           "face": "deep-set eyes", "outfit": "solid dark navy wool overcoat", "features": ""}
    assert cr.compile_token(rec) == ("a man in his mid fifties, tall, lean, short grey hair, deep-set eyes, wearing "
                                     "solid dark navy wool overcoat")
    fox = {"kind": "animal", "who": "a small white fox", "build": "compact", "hair": "short white fur",
           "face": "dark eyes", "outfit": "", "features": ""}
    assert cr.compile_token(fox) == "a small white fox, compact, short white fur, dark eyes"
    assert cr.short_identity(fox).startswith("a small white fox, short white fur")


def test_missing_fields_depend_on_kind():
    assert cr.missing({"kind": "person", "who": "a man"}) == ["build", "hair", "face", "outfit"]
    # a machine or creature also says how it moves and how many limbs it has: never left to the picture model
    assert cr.missing({"kind": "machine", "who": "a robot", "build": "squat", "face": "one lens"}) == ["moves", "limbs"]
    assert cr.missing({"kind": "machine", "who": "a robot", "build": "squat", "face": "one lens",
                       "moves": "two short legs", "limbs": "two arms, two legs"}) == []


def test_find_matches_names_aliases_and_framing_notes():
    cast = [{"name": "The Garden Robot", "aliases": ["ROBOT UNIT 7"]}, {"name": "The Girl"}]
    assert cr.find(cast, "THE GIRL (hand only)")["name"] == "The Girl"
    assert cr.find(cast, "ROBOT")["name"] == "The Garden Robot"
    assert cr.find(cast, "robot unit 7")["name"] == "The Garden Robot"
    assert cr.find(cast, "The Grandfather") is None


def test_name_colour_goes_before_the_noun():
    assert cr.with_colours("a small fox", "The White Fox") == "a small white fox"
    assert cr.with_colours("a small white fox", "The White Fox") == "a small white fox"


def test_apply_without_the_writer_gives_every_entry_an_id_and_a_clean_look():
    book = {"characters": [
        {"name": "The Girl", "voice": "child", "token": "Snow sprays from her white boots in small puffs. THE GIRL, ten "
                                                        "or eleven. Her boots crunch; short chestnut-brown hair"},
        {"name": "The White Fox", "voice": "narrator", "token": "A small fox whose fur glows with a soft white light. "
                                                                "Serves as the story's single external agent of change."}],
        "locations": [{"name": "SNOWY FOREST", "token": "SNOWY FOREST, NIGHT",
                       "description": "Bare black branches. THE GIRL stands at the drift."}],
        "props": [{"name": "The Sunflower", "token": "a tall yellow flower in a cracked planter"}]}
    cr.apply(book, {}, ask=None)
    girl, fox = book["characters"]
    assert girl["id"] == "char_girl" and fox["id"] == "char_white_fox"
    assert book["locations"][0]["id"] == "set_snowy_forest" and book["props"][0]["id"] == "prop_sunflower"
    assert girl["token"].startswith("a girl") and "chestnut-brown hair" in girl["token"]
    assert "crunch" not in girl["token"] and "sprays" not in girl["token"]
    assert "wearing" not in girl["token"]                   # the story gives no clothes: none are made up
    assert "white fox" in fox["token"] and "agent of change" not in fox["token"]
    assert "GIRL" not in book["locations"][0]["token"]      # the set holds no one
    assert book["props"][0]["token"].lower().startswith("the sunflower")


def test_apply_uses_the_writers_fields():
    book = {"characters": [{"name": "The Keeper", "voice": "male", "token": "THE KEEPER, mid-fifties"}]}

    def ask(prompt, check):
        d = {"characters": [{"name": "The Keeper", "kind": "person", "who": "a man in his mid fifties",
                             "build": "tall, lean", "hair": "short grey hair", "face": "deep-set eyes",
                             "outfit": "solid dark navy wool overcoat", "features": "no hat"}]}
        check(d)
        return d
    made_up = json.loads(json.dumps(book))
    cr.apply(made_up, {}, ask=ask)                   # the script names no hair and no clothes: the writer's are not kept
    assert made_up["characters"][0]["token"] == "a man in his mid fifties, tall, lean, deep-set eyes"
    cr.apply(book, {"the keeper": "THE KEEPER, mid-fifties, short grey hair, navy wool overcoat"}, ask=ask)
    k = book["characters"][0]
    assert k["record"]["source"] == "writer"
    assert k["token"] == ("a man in his mid fifties, tall, lean, short grey hair, deep-set eyes, wearing solid dark "
                          "navy wool overcoat")                # "no hat" never reaches the picture


def test_a_hand_written_look_is_kept_and_a_field_edit_rebuilds_it():
    e = {"name": "Jack", "token": "my own words", "manual": True}
    book = {"characters": [e]}
    cr.apply(book, {}, ask=None)
    assert e["token"] == "my own words"
    cr.set_field(e, "hair", "short black hair")
    assert "manual" not in e and "short black hair" in e["token"]


# ---------------------------------------------------------------------------------------------------- the check
def _want(name, kind, who, hair=""):
    from studio_app import cast_check as cc
    import re
    return {"name": name, "kind": kind, "who": who, "nouns": set(re.findall(r"[a-z]+", who.lower())),
            "colours": {c for c in re.findall(r"[a-z]+", who.lower()) if c in cc._COLOURS} if kind != "person" else set(),
            "hair": cc._hair_colours(hair)}


def _fig(kind, what, colour="", hair=""):
    return {"kind": kind, "what": what, "colour": colour, "hair": hair}


def test_check_finds_wrong_colour_extra_people_and_missing_cast():
    from studio_app import cast_check as cc
    want = [_want("THE GIRL", "person", "a ten-year-old girl", "short chestnut-brown hair"),
            _want("WHITE FOX", "animal", "a small white fox")]
    ok = {"figures": [_fig("person", "girl", "navy", "brown"), _fig("animal", "fox", "white")]}
    assert cc.compare(ok, want) == []
    red = {"figures": [_fig("person", "girl", "navy", "brown"), _fig("animal", "fox", "orange")]}
    assert cc.compare(red, want) == ["WHITE FOX is orange, not white"]
    gone = {"figures": [_fig("animal", "fox", "white")]}
    assert cc.compare(gone, want) == ["THE GIRL is not in the picture"]
    assert cc.compare(gone, want, part_shot=True) == []       # an insert of the fox's paw is fine
    extra = {"figures": [_fig("person", "girl", "navy", "brown"), _fig("person", "girl", "red", "red"),
                         _fig("animal", "fox", "white")]}
    assert cc.compare(extra, want) == ["1 extra person in the picture"]
    blonde = {"figures": [_fig("person", "woman", "navy", "blonde"), _fig("animal", "fox", "white")]}
    probs = cc.compare(blonde, want)
    assert "THE GIRL has blonde hair, not brown" in probs and any("adult" in p for p in probs)


def test_check_empty_set_and_robot_drawn_as_person():
    from studio_app import cast_check as cc
    crowd = {"figures": [_fig("person", "man")] * 3}
    assert cc.compare(crowd, []) == ["an empty shot has 3 man in it"]
    assert cc.compare({"figures": []}, []) == []
    robot = [_want("The Garden Robot", "robot", "a small rusted garden robot")]
    assert cc.compare({"figures": [_fig("person", "man")]}, robot)[0] == "The Garden Robot is drawn as a person, not a robot"
    # a flock of crows in the sky beside the cast's fox is no fault
    fox = [_want("WHITE FOX", "animal", "a white fox")]
    assert cc.compare({"figures": [_fig("animal", "fox", "white"), _fig("animal", "crow", "black")]}, fox) == []


def test_check_reads_a_reply_cut_off_in_a_crowd(monkeypatch, tmp_path):
    import io
    import json as _json

    from PIL import Image
    from studio_app import cast_check as cc
    png = tmp_path / "x.png"
    import os
    Image.frombytes("RGB", (64, 64), os.urandom(64 * 64 * 3)).save(png)     # over the 100-byte floor of a real picture
    monkeypatch.setattr(cc, "_vision", lambda: ("http://x", "m"))
    cut = '{"figures": [' + ", ".join(['{"kind": "person", "what": "man", "colour": "brown", "hair": "black"}'] * 4) + ', {"kind": "pe'

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(cc.urllib.request, "urlopen", lambda *a, **k: R(_json.dumps({"message": {"content": cut}}).encode()))
    d = cc.describe(png)
    assert d is not None and len(d["figures"]) == 4


def test_shot_list_keeps_motion_kinds_and_moves_framing_out_of_names():
    import shot_list
    sh = shot_list.clean_shot({"type": "CU", "lens_mm": 50, "seconds": 4, "action": "Her hand reaches out.",
                               "characters": ["THE GIRL (hand only)", "PANTHER (shadow only)"],
                               "motion": ["hold", "teleport", "Walk"]}, 1)
    assert sh["characters"][0] == "THE GIRL" and sh["framing"] == {"THE GIRL": "hand only"}
    assert "PANTHER (shadow only)" in sh["characters"]          # a not-seen note stays with the name
    assert sh["motion"] == ["hold", "walk"]


def test_motion_kinds_pick_the_physics_not_the_words():
    from studio_app import video_prompt_audit as v
    r = v.audit_video_prompt("He pauses. Crows wheel overhead and rain runs down the glass.", characters=["Tom"],
                             duration=5, motion_kinds=["liquid"])
    assert r["physics"] == ["liquid"]
    assert v.audit_video_prompt("He stands.", characters=["Tom"], duration=4, motion_kinds=["still"])["physics"] == []


def test_outfit_changes_run_scene_by_scene():
    rec = {"outfit": "brown t-shirt", "outfits": [{"scenes": "S007", "outfit": "maroon shirt"},
                                                  {"scenes": "S010-S011", "outfit": "space suit"}]}
    assert [cr.outfit_for(rec, f"S{n:03d}") for n in (1, 6, 7, 9, 10, 11, 12)] == [
        "brown t-shirt", "brown t-shirt", "maroon shirt", "maroon shirt", "space suit", "space suit", "brown t-shirt"]
    rows = cr.wardrobe_states({"characters": [{"name": "Tommy", "record": rec}]})["tommy"]
    assert rows[0] == {"wardrobe": "brown t-shirt", "scenes": "S001-S006,S012-S9999", "location": "", "source": "record"}
    assert [r["scenes"] for r in rows[1:]] == ["S007-S009", "S010-S011"]
    assert cr.clean_outfits([{"scenes": "7", "outfit": "a maroon shirt"}, {"scenes": "", "outfit": "x"},
                             {"scenes": "S3", "outfit": "she frowns"}]) == [{"scenes": "S007", "outfit": "a maroon shirt"}]


def test_writer_fills_outfit_changes():
    book = {"characters": [{"name": "Tommy", "voice": "male", "token": "TOMMY"}]}

    def ask(prompt, check):
        assert "[S007]" in prompt
        d = {"characters": [{"name": "Tommy", "kind": "person", "who": "a five-year-old boy", "build": "small",
                             "hair": "messy brown hair", "face": "round face", "outfit": "solid brown t-shirt, jeans",
                             "features": "", "outfits": [{"scenes": "S007", "outfit": "solid maroon shirt, black trousers"}]}]}
        check(d)
        return d
    cr.apply(book, {"tommy": "[S001] Tommy sits.\n[S007] Tommy becomes the Captain."}, ask=ask)
    assert cr.outfit_for(book["characters"][0]["record"], "S008") == "solid maroon shirt, black trousers"


def test_the_writer_is_started_and_required(monkeypatch):
    import bookkit
    from local_runners import ollama_lifecycle
    monkeypatch.setenv("STUDIO_RECORDS_LLM", "1")
    started = []
    monkeypatch.setattr(bookkit, "default_local_model", lambda: "qwen" if started else "")
    monkeypatch.setattr(ollama_lifecycle, "ensure_ollama_started",
                        lambda **k: started.append(k) or {"status": "started"})
    assert cr.default_ask() is not None and started and started[0]["wait_ready_s"] > 0
    started.clear()
    monkeypatch.setattr(bookkit, "default_local_model", lambda: "")
    monkeypatch.setattr(ollama_lifecycle, "ensure_ollama_started", lambda **k: {"status": "not_installed"})
    import pytest
    with pytest.raises(cr.WriterUnavailable):
        cr.default_ask()


def test_a_writer_that_never_answers_stops_step_08():
    import pytest

    def ask(prompt, check):
        raise RuntimeError("no JSON")
    with pytest.raises(cr.WriterUnavailable):
        cr.apply({"characters": [{"name": "Jack", "token": "x"}]}, {}, ask=ask)


def test_keeper_is_not_the_storm_drawn_as_a_person():
    """Lighthouse short S002-01: one man (the keeper) and a creature-like storm in the cast. The man is the keeper,
    not the storm misdrawn; the keeper is in the picture."""
    from studio_app import cast_check as cc
    want = [_want("The Lighthouse Keeper", "person", "a man in his fifties", "short grey hair"),
            _want("THE STORM", "creature", "a vast black storm")]
    probs = cc.compare({"figures": [_fig("person", "man", "dark", "grey")]}, want)
    assert not any("drawn as a person" in p or "not in the picture" in p and "Keeper" in p for p in probs)


def test_weather_is_a_story_element_not_cast():
    import continuity_book as cb
    assert cb.story_element_kind("The Storm") == "element"
    assert cb.story_element_kind("The Lighthouse Keeper") == ""


def test_hair_words_say_hair_and_brackets_close():
    tok = cr.compile_token({"kind": "person", "who": "a man in his fifties", "hair": "short, grey, thinning",
                            "outfit": "dark oilskin coat"})
    assert "short, grey, thinning hair" in tok
    assert cr.clean_field("LIGHTHOUSE, BASE LEVEL, STORM (", kind="location").count("(") == 0


def test_shot_list_motion_labels_need_the_shot_words():
    from studio_app import video_prompt_audit as vpa
    climb = "Both palms push off the rail. Left foot finds the next tread, grips it, holds."
    out = vpa.audit_video_prompt(climb, characters=["THE KEEPER"], motion_text=climb,
                                 motion_kinds=["walk", "liquid", "animal"])
    assert "animal" not in out["physics"] and "walk" in out["physics"]
    beam = "The beam swings out in a powerful arc. The fishing boat lurches past the rocks."
    out = vpa.audit_video_prompt(beam, characters=["THE STORM"], motion_text=beam,
                                 motion_kinds=["liquid", "vehicle", "fly"])
    kinds = out["physics"]
    assert "fly" not in kinds and "vehicle" in kinds


def test_check_expects_only_cast_members(monkeypatch, tmp_path):
    import continuity_book
    from studio_app import cast_check as cc
    keeper = {"name": "The Lighthouse Keeper", "record": {"kind": "person", "who": "a man in his fifties",
                                                          "hair": "grey hair", "outfit": "oilskin coat"}}
    monkeypatch.setattr(continuity_book, "load", lambda pd: {"characters": [keeper]})
    got = cc.expected(tmp_path, ["THE KEEPER", "THE STORM"])
    assert [w["name"] for w in got] == ["THE KEEPER"]


def test_clip_prompts_name_only_cast_members():
    cast = [{"name": "The Lighthouse Keeper", "aliases": ["THE KEEPER"]}]
    assert cr.cast_only(cast, ["THE KEEPER", "THE STORM", "The Lighthouse Keeper (O.S.)"]) == [
        "THE KEEPER", "The Lighthouse Keeper (O.S.)"]
    assert cr.cast_only([], ["THE STORM"]) == ["THE STORM"]


def test_story_lenses_stay_and_birds_get_no_paws():
    """Robot short: "single optical lens" lost its "lens" (camera jargon), and Wan gave the robot binocular eyes;
    seven crows got the four-legged gait."""
    from studio_app import routes_post as rp
    from studio_app import video_prompt_audit as vpa
    out = rp._sanitize_wan2gp_motion_prompt("The robot has a single optical lens. A Fresnel lens. Shot on a 35mm lens.")
    assert "single optical lens" in out and "Fresnel lens" in out and "35mm" not in out
    crows = "Seven crows drop in a ragged V, wings beating hard."
    phys = vpa.audit_video_prompt(crows, characters=["The Garden Robot"], motion_text=crows,
                                  motion_kinds=["fly", "animal"])["physics"]
    assert "animal" not in phys and "fly" in phys
    lock = vpa.audit_video_prompt("x", characters=["The Garden Robot"], motion_text="x")["prompt"]
    assert "everything else in the start picture stays where it is" in lock


def test_design_hold_names_a_one_lens_head_and_rules_out_two_eyes():
    import cast_records
    hold = cast_records.design_hold({"kind": "machine", "face": "a head with one amber sensor disc",
                                     "moves": "two flat metal boots"})
    assert "only one amber sensor disc (never two eyes)" in hold and "head, eyes" not in hold
    assert cast_records.design_hold({"kind": "person", "face": "brown eyes"}) == ""


def test_clip_check_follows_only_the_cast_through_the_clip(tmp_path, monkeypatch):
    from studio_app import cast_check

    want = [{"name": "The Robot", "kind": "robot", "who": "robot", "nouns": {"robot"}, "colours": set(), "hair": set()}]
    monkeypatch.setattr(cast_check, "expected", lambda pd, names: want)
    monkeypatch.setattr(cast_check, "_frames", lambda mp4, out, count=3: [tmp_path / "a", tmp_path / "b", tmp_path / "c"])
    monkeypatch.setattr(cast_check, "compare", lambda d, w, part_shot=False, look="", said="": [])
    robot = {"kind": "robot", "what": "robot", "colour": "grey", "hair": ""}
    crow = {"kind": "animal", "what": "crow", "colour": "black", "hair": ""}
    frames = iter([{"figures": [robot, crow], "model": "m"}, {"figures": [robot, crow, crow, crow], "model": "m"},
                   {"figures": [robot], "model": "m"}])
    monkeypatch.setattr(cast_check, "_describe_sure", lambda f, w: next(frames))
    assert cast_check.check_clip(tmp_path, tmp_path / "x.mp4", ["The Robot"])["passed"] is True   # crows come and go
    frames = iter([{"figures": [robot], "model": "m"}, {"figures": [robot, robot], "model": "m"},
                   {"figures": [robot], "model": "m"}])
    res = cast_check.check_clip(tmp_path, tmp_path / "x.mp4", ["The Robot"])
    assert res["passed"] is False and "cast changes" in res["problems"][0]                     # a second robot


def test_the_cast_check_follows_the_look():
    """#3/#20: no colour faults in a black-and-white look; a toy cast member is a toy, not an extra person; in a toy
    look the toys are the cast."""
    from studio_app import cast_check

    fox = {"name": "FOX", "kind": "animal", "who": "red fox", "nouns": {"fox"}, "colours": {"red"}, "hair": set()}
    grey_fox = {"figures": [{"kind": "animal", "what": "fox", "colour": "grey", "hair": ""}]}
    assert cast_check.compare(grey_fox, [fox]) == ["FOX is grey, not red"]
    assert cast_check.compare(grey_fox, [fox], look="noir") == []
    tommy = {"name": "TOMMY", "kind": "person", "who": "boy", "nouns": {"boy"}, "colours": set(), "hair": set()}
    kibble = {"name": "KIBBLE", "kind": "toy", "who": "toy", "nouns": {"toy"}, "colours": set(), "hair": set()}
    boy = {"kind": "person", "what": "boy", "colour": "brown", "hair": "brown"}
    assert cast_check.compare({"figures": [boy, {"kind": "toy", "what": "action figure", "colour": "", "hair": ""}]}, [tommy, kibble]) == []
    assert cast_check.compare({"figures": [boy, {"kind": "person", "what": "small man", "colour": "", "hair": ""}]}, [tommy, kibble]) == []
    assert cast_check.compare({"figures": [boy, {"kind": "toy", "what": "doll", "colour": "", "hair": ""}]}, [tommy], look="toy_bricks") \
        == ["1 extra person in the picture"]


# ---------------------------------------------------------------------------------------- toys, bare looks and forms
def test_a_toy_is_a_toy_not_a_person():
    assert cr.kind_of("Dot", "a floppy rag doll with yarn hair") == "toy"
    assert cr.toy_kind({"kind": "person", "who": "a tin soldier action figure 15 cm tall"})["kind"] == "toy"
    assert cr.toy_kind({"kind": "person", "who": "a man in his fifties"})["kind"] == "person"
    assert cr.toy_kind({"kind": "animal", "who": "a stuffed bear"})["kind"] == "animal"      # only person / creature


def test_an_animal_dressed_only_for_a_stretch_has_a_bare_look_first():
    book = {"characters": [{"name": "Rex", "record": {"kind": "animal", "who": "a large black dog", "outfit": "",
                                                      "outfits": [{"scenes": "S004-S009", "outfit": "a blue vest"}]}}]}
    rows = cr.wardrobe_states(book)["rex"]
    assert [r["wardrobe"] for r in rows] == [cr.NO_OUTFIT, "a blue vest"]
    assert rows[0]["scenes"] == "S001-S003,S010-S9999" and rows[1]["scenes"] == "S004-S009"


_SCENES = [
    ("S001", "INT. LIVING ROOM - MORNING", "Sam pulls out MAX, a tin soldier action figure, and DOT, a floppy rag doll."),
    ("S002", "INT. KITCHEN - MORNING", "Sam runs in holding Max and Dot."),
    ("S003", "INT. SPACESHIP - SPACE", "Max stretches his arms, suddenly a real crew member with real muscles. Dot blinks."),
    ("S004", "INT. SPACESHIP - SPACE", "MAX, a tall man in a red uniform, salutes. DOT, a rag-bodied figure, steers."),
    ("S005", "INT. LIVING ROOM - DAY", "Sam sits on the rug. Max lies beside him."),
]


def test_a_change_of_form_is_found_in_the_screenplay():
    """A toy that is a real man in the imagined scenes: from the scene the change is written, with the plainest
    introduction as its look, until the story is back in a place from before it."""
    assert cr.detect_forms(_SCENES, "Max", "toy") == [
        {"scenes": "S003-S004", "kind": "person", "look": "a tall man in a red uniform"}]
    assert cr.detect_forms(_SCENES, "Dot", "toy") == []                  # a rag-bodied figure is still a toy
    assert cr.detect_forms(_SCENES, "Sam", "person") == []


def test_the_check_expects_a_breed_as_its_animal(tmp_path):
    from unittest.mock import patch
    from studio_app import cast_check as cc
    book = {"characters": [{"name": "Rex", "record": {"kind": "animal", "who": "a large black labrador"}}]}
    with patch("continuity_book.load", return_value=book):
        want = cc.expected(tmp_path, ["Rex"])
    assert cc.compare({"figures": [{"kind": "animal", "what": "dog", "colour": "black", "hair": ""}]}, want) == []


def test_a_name_that_is_a_cast_member_is_nobodys_alias():
    """"Max" beside "Human Max" (two characters, like two Johns): "Max" links to nobody."""
    import character_identity as ci
    links = ci.auto_alias_links(["Sam", "Max", "Human Max"])
    assert "max" not in links
    assert ci.auto_alias_links(["Arthur Penn", "Clara Penn"]) == {"arthur": "Arthur Penn", "clara": "Clara Penn"}


def test_dark_hair_is_black_or_brown():
    """A woman with "dark hair pulled back", drawn with dark brown hair, was stopped as "brown hair, not black"."""
    from studio_app import cast_check
    assert cast_check._hair_colours("dark hair pulled back") == {"black", "brown"}
    assert cast_check._hair_colours("messy brown hair") == {"brown"}
    assert cast_check._hair_colours("raven hair") == {"black"}


def test_an_outfit_put_on_later_is_not_worn_before():
    """A dog's vest, put on when the adventure starts (scene 2), was his only look: he wore it at home in scene 1."""
    import cast_records as cr
    rex = {"kind": "animal", "who": "a large black dog", "outfit": "blue vest with a shiny badge",
           "features": "shiny black coat, shiny badge on vest", "outfits": []}
    ev = "[S001] Rex lies on the rug, tail thumping.\n[S002] Rex sports a blue vest with a shiny badge.\n[S003] Rex's blue vest glints."
    got = cr.late_outfit(rex, ev)
    assert got["outfit"] == "" and got["outfits"] == [{"scenes": "S002", "outfit": "blue vest with a shiny badge"}]
    assert got["features"] == "shiny black coat"
    rows = cr.wardrobe_states({"characters": [{"name": "Rex", "record": got}]})["rex"]
    assert [(r["wardrobe"], r["scenes"]) for r in rows] == [(cr.NO_OUTFIT, "S001"), ("blue vest with a shiny badge", "S002-S9999")]
    assert cr.late_outfit(rex, "[S001] Rex in his blue vest.\n[S002] Rex runs.") is rex          # worn from the start
    assert cr.late_outfit({**rex, "kind": "person"}, ev)["outfit"] == rex["outfit"]              # a person: the writer's


def test_a_chosen_look_reaches_the_record_and_stays():
    """The look chosen at the appearance check went into the description only: the cast check and the keyframes read
    the record, and a Step 09 rebuild wrote the description from the record again."""
    import cast_records as cr
    ent = {"name": "Sam", "token": "a boy, black hair", "record": {"kind": "person", "who": "a five-year-old boy",
           "build": "small, slight", "hair": "black hair", "face": "a round face", "outfit": "red hoodie", "features": ""}}
    cr.resolve_look(ent, "a five-year-old boy with messy brown hair, wearing a green t-shirt, no hat")
    assert ent["record"]["hair"] == "messy brown hair" and "green t-shirt" in ent["record"]["outfit"]
    assert ent["record"]["build"] == "small, slight" and ent["record"]["face"] == "a round face"   # not said: kept
    assert ent["manual"] and ent["token"].endswith("no hat") and ent["record"]["source"] == "user"
    book = {"characters": [ent]}
    cr.apply(book, {}, None)
    assert book["characters"][0]["token"].endswith("no hat")                                         # kept by apply


# ---------------------------------------------------------------- an animal's colour, as people name it
_FOX = {"name": "Red Fox", "kind": "animal", "who": "a small red fox", "nouns": {"a", "small", "red", "fox"}, "colours": {"red"}, "hair": set()}
_PANTHER = {"name": "Black Panther", "kind": "animal", "who": "a black panther", "nouns": {"a", "black", "panther"}, "colours": {"black"}, "hair": set()}


def _seen(*figs):
    return {"figures": [{"kind": "animal", "what": w, "colour": c, "hair": ""} for w, c in figs]}


def test_a_red_fox_is_orange():
    """17 of the 28 good keyframes of a film were failed for it, and each was drawn three times."""
    from studio_app import cast_check
    for colour in ("orange", "reddish brown", "brown", "red", "copper"):
        assert cast_check.compare(_seen(("fox", colour)), [_FOX]) == []
    assert cast_check.compare(_seen(("fox", "grey")), [_FOX]) == ["Red Fox is grey, not red"]
    parrot = {**_FOX, "name": "Polly", "who": "a red parrot", "nouns": {"red", "parrot"}}
    assert cast_check.compare(_seen(("parrot", "brown")), [parrot]) == ["Polly is brown, not red"]


def test_two_animals_are_each_held_against_their_own_figure():
    from studio_app import cast_check
    for figs in ((("panther", "black"), ("fox", "orange")), (("fox", "orange"), ("panther", "black"))):
        assert cast_check.compare(_seen(*figs), [_FOX, _PANTHER]) == []
    assert cast_check.compare(_seen(("fox", "orange"), ("panther", "white")), [_FOX, _PANTHER]) == ["Black Panther is white, not black"]
    assert cast_check.compare(_seen(("bear", "brown"), ("fox", "orange")), [_FOX, _PANTHER]) == ["Black Panther is drawn as a bear"]
    assert cast_check.compare(_seen(("cat", "black"), ("fox", "orange")), [_FOX, _PANTHER]) == []      # its colour: the word is a slip


def test_an_earlier_wrong_colour_is_judged_again_without_a_new_look(monkeypatch, tmp_path):
    from studio_app import cast_check
    monkeypatch.setattr(cast_check, "expected", lambda pd, names: [_FOX])
    monkeypatch.setattr(cast_check, "project_look", lambda pd: "")
    old = {"problems": ["Red Fox is orange, not red"], **_seen(("fox", "orange"))}
    assert cast_check.still_wrong(tmp_path, old, ["Red Fox"]) == []
    grey = {"problems": ["Red Fox is grey, not red"], **_seen(("fox", "grey"))}
    assert cast_check.still_wrong(tmp_path, grey, ["Red Fox"]) == grey["problems"]
    other = {"problems": ["1 extra person", "Red Fox is orange, not red"], **_seen(("fox", "orange"))}
    assert cast_check.still_wrong(tmp_path, other, ["Red Fox"]) == ["1 extra person"]
    assert cast_check.still_wrong(tmp_path, {"problems": ["Red Fox is orange, not red"]}, []) == ["Red Fox is orange, not red"]      # not known what was seen
