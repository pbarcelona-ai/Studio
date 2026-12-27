"""Every character has its own id; two are linked only by hand, and then each scene uses the form it names (cast_ids.py)."""
import json
from types import SimpleNamespace

import pytest

import cast_ids
import character_identity as ci
import shot_list
from studio_app import character_links, keyframe_context
from studio_app.common import PlanError

HOME = {"block": {"characters": ["SAM"]}, "elements": [{"type": "action", "text": "SAM sits. REX lies beside him."}]}
SHIP = {"block": {"characters": ["CAPTAIN SAM"]},
        "elements": [{"type": "action", "text": "CAPTAIN SAM salutes FIRST OFFICER REX."}]}
LINKS = {"rex": ["FIRST OFFICER REX"], "first officer rex": ["REX"], "sam": ["CAPTAIN SAM"], "captain sam": ["SAM"]}


@pytest.fixture
def pd(tmp_path):
    p = tmp_path / "demo"
    cards = p / "steps" / "11_cast" / "characters"
    cards.mkdir(parents=True)
    for n in ("CAPTAIN SAM", "FIRST OFFICER REX", "REX", "SAM"):
        (cards / f"{n.lower().replace(' ', '_')}.json").write_text(json.dumps({"name": n}), encoding="utf-8")
    (cards / "character_index.json").write_text(json.dumps({"characters": []}), encoding="utf-8")
    return p


def test_each_character_has_its_own_id_and_nothing_is_linked(pd):
    rows = cast_ids.table(pd)
    assert {r["name"]: r["id"] for r in rows} == {"CAPTAIN SAM": "char_captain_sam", "FIRST OFFICER REX": "char_first_officer_rex",
                                                  "REX": "char_rex", "SAM": "char_sam"}
    assert all(r["link"] == "" for r in rows) and cast_ids.links(pd) == {}
    assert not list(pd.rglob(cast_ids.FILE))                                   # reading writes nothing


def test_the_books_id_is_the_characters_id(pd, monkeypatch):
    monkeypatch.setattr(cast_ids.continuity_book, "load", lambda _pd: {"characters": [{"name": "Rex", "id": "char_dog"}]})
    ids = {r["name"]: r["id"] for r in cast_ids.table(pd)}
    assert ids["Rex"] == "char_dog" and "REX" not in ids and ids["SAM"] == "char_sam"


def test_a_link_is_set_by_hand_works_both_ways_and_can_be_taken_away(pd):
    cast_ids.set_link(pd, "FIRST OFFICER REX", "rex")
    assert cast_ids.links(pd) == {"first officer rex": ["REX"], "rex": ["FIRST OFFICER REX"]}
    cast_ids.set_link(pd, "REX", "FIRST OFFICER REX")                          # the same pair the other way: still one link
    assert len(json.loads(next(pd.rglob(cast_ids.FILE)).read_text(encoding="utf-8"))["links"]) == 1
    cast_ids.set_link(pd, "REX", "")
    assert cast_ids.links(pd) == {}
    for a, b in (("REX", "REX"), ("REX", "Nobody"), ("Nobody", "REX")):
        with pytest.raises(ValueError):
            cast_ids.set_link(pd, a, b)


def test_a_damaged_links_file_is_no_links(pd):
    cast_ids.set_link(pd, "REX", "SAM")
    f = next(pd.rglob(cast_ids.FILE))
    for text in ("{", "[]", '{"links": [1], "ids": "x"}', '{"links": {"char_gone": "char_rex"}}'):
        f.write_text(text, encoding="utf-8")
        assert cast_ids.links(pd) == {} and len(cast_ids.table(pd)) == 4


def _shot(*names, **more):
    return {"characters": list(names), "action": f"{names[-1]} sits up.", "framing": {names[-1]: "back only"}, **more}


def test_a_linked_character_takes_the_form_of_the_scene():
    home, ship, swaps = _shot("SAM", "FIRST OFFICER REX"), _shot("CAPTAIN SAM", "REX"), []
    assert shot_list.keep_scene_cast([home], HOME, LINKS, swaps) == []
    assert home["characters"] == ["SAM", "REX"] and home["action"] == "REX sits up." and home["framing"] == {"REX": "back only"}
    assert shot_list.keep_scene_cast([ship], SHIP, LINKS, swaps) == []
    assert ship["characters"] == ["CAPTAIN SAM", "FIRST OFFICER REX"]
    assert swaps == [{"from": "FIRST OFFICER REX", "to": "REX"}, {"from": "REX", "to": "FIRST OFFICER REX"}]


def test_without_a_link_the_two_stay_separate():
    sh, swaps = _shot("SAM", "FIRST OFFICER REX"), []
    assert shot_list.keep_scene_cast([sh], HOME, {}, swaps) == ["FIRST OFFICER REX"]
    assert sh["characters"] == ["SAM"] and swaps == []


def test_a_scene_with_both_forms_keeps_what_the_shot_says_and_strangers_still_go():
    both = {"block": {"characters": ["SAM", "CAPTAIN SAM"]}, "elements": [{"type": "action", "text": "SAM becomes CAPTAIN SAM."}]}
    sh = _shot("SAM", "CAPTAIN SAM")
    assert shot_list.keep_scene_cast([sh], both, LINKS) == [] and sh["characters"] == ["SAM", "CAPTAIN SAM"]
    assert shot_list.keep_scene_cast([_shot("CAPTAIN SAM", "MOM")], SHIP, LINKS) == ["MOM"]
    twice = _shot("REX", "FIRST OFFICER REX")                                   # both named, one in the scene: once
    shot_list.keep_scene_cast([twice], HOME, LINKS)
    assert twice["characters"] == ["REX"]


def test_the_keyframe_card_says_what_was_changed_or_left_out(pd, monkeypatch):
    monkeypatch.setattr(shot_list, "scene_by_id", lambda _pd, _sid: HOME)
    ctx = {"pd": pd, "known_names": ["SAM", "REX", "FIRST OFFICER REX"], "character_links": {}}
    original = _shot("SAM", "FIRST OFFICER REX")
    sh, notes = keyframe_context.scene_forms(original, "S001", ctx)
    assert sh["characters"] == ["SAM", "FIRST OFFICER REX"] and "left out" in notes[0] and "link the two in Step 11" in notes[0]
    sh, notes = keyframe_context.scene_forms(original, "S001", {**ctx, "character_links": LINKS})
    assert sh["characters"] == ["SAM", "REX"] and notes == ["FIRST OFFICER REX is REX in this scene, so REX is used."]
    assert original["characters"] == ["SAM", "FIRST OFFICER REX"]               # the saved shot is not touched


def test_the_routes(pd, monkeypatch):
    monkeypatch.setattr(character_links, "project_dir", lambda slug, _kind: pd if slug == "demo" else pd / "none")
    def post(**b):
        return character_links._link(SimpleNamespace(body={"project": "demo", **b}))
    rows = post(character="FIRST OFFICER REX", target="REX")["characters"]
    assert {r["name"]: r["link"] for r in rows}["FIRST OFFICER REX"] == "REX"
    assert character_links._links(SimpleNamespace(q=lambda _n: "demo"))["characters"] == rows
    with pytest.raises(PlanError):
        post(character="REX", target="REX")
    with pytest.raises(PlanError):
        character_links._links(SimpleNamespace(q=lambda _n: "other"))


@pytest.mark.parametrize("words,other,want", [
    ("Identical to REX except for a solid blue vest", "REX", True), ("a black dog that looks like Rex", "REX", True),
    ("looks exactly like the REX", "REX", True), ("identical to REX JUNIOR but older", "REX", False),
    ("identical to REX JUNIOR but older", "REX JUNIOR", True), ("a black dog who likes REX", "REX", False),
    ("looks like Rexford", "REX", False), ("", "REX", False)])
def test_the_cards_own_words_say_who_a_character_looks_like(words, other, want):
    assert ci.said_to_look_like(words, other, ["REX", "REX JUNIOR", "SAM"]) is want


def test_a_linked_officer_stays_an_officer_on_the_ship(pd, monkeypatch):
    """"Rex" inside "First Officer Rex" once turned the linked crew back into their home clothes on the bridge."""
    monkeypatch.setattr(shot_list, "scene_by_id", lambda _pd, sid: SHIP if sid == "S002" else HOME)
    names = ["SAM", "REX", "CAPTAIN SAM", "FIRST OFFICER REX"]
    ctx = {"pd": pd, "known_names": names, "identity_overrides": {}, "character_links": LINKS,
           "cast_profiles": {n.lower(): {"name": n, "token": n} for n in names}}
    sh = {"characters": ["CAPTAIN SAM", "FIRST OFFICER REX"], "action": "Captain Sam looks at Rex. Rex barks."}
    assert keyframe_context.resolve_shot_characters(sh, "S002", "INT. STARSHIP BRIDGE", ctx) == ["CAPTAIN SAM", "FIRST OFFICER REX"]
    assert keyframe_context.resolve_shot_characters(sh, "S001", "INT. LIVING ROOM", ctx) == ["SAM", "REX"]


def test_the_users_own_pick_of_characters_stays_and_can_be_undone(pd, monkeypatch):
    monkeypatch.setattr(shot_list, "scene_by_id", lambda _pd, _sid: HOME)
    sh = {"characters": ["SAM", "FIRST OFFICER REX", "MOM (O.S.)"], "action": "Sam pats First Officer Rex.", "framing": {"SAM": "hands only"}}
    mine = shot_list.set_cast(sh, ["REX", "CAPTAIN SAM", "ZOG"])
    assert mine["characters"] == ["CAPTAIN SAM", "REX", "MOM (O.S.)", "ZOG"]               # in the shot's order; the voice stays
    assert mine["action"] == "CAPTAIN SAM pats REX." and sh["characters"][0] == "SAM"
    assert shot_list.keep_scene_cast([mine], HOME, LINKS) == [] and "ZOG" in mine["characters"]
    names = ["SAM", "REX", "CAPTAIN SAM", "FIRST OFFICER REX", "ZOG"]
    ctx = {"pd": pd, "known_names": names, "identity_overrides": {}, "character_links": LINKS,
           "cast_profiles": {n.lower(): {"name": n, "token": n} for n in names}}
    assert keyframe_context.scene_forms(mine, "S001", ctx) == (mine, [])
    assert keyframe_context.resolve_shot_characters(mine, "S001", "INT. STARSHIP BRIDGE", ctx) == ["CAPTAIN SAM", "REX", "ZOG"]
    back = shot_list.set_cast(shot_list.set_cast(mine, ["REX"]), None)                     # picked twice, then undone
    assert back["characters"] == sh["characters"] and "cast_by_user" not in back and "cast_auto" not in back


def test_a_pick_is_saved_with_the_shot(pd):
    shot = {"type": "MS", "lens_mm": 35, "height": "eye", "movement": "static", "seconds": 4, "action": "Rex is off-screen. Sam waits.",
            "characters": ["SAM"]}
    (pd / "shots").mkdir(exist_ok=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "shots": [shot_list.clean_shot(shot, 1)]}]}))
    out = shot_list.edit_shot(pd, "S001", 1, {"cast": ["SAM", "REX"]})
    assert out["characters"] == ["SAM", "REX"] and out["cast_by_user"] is True             # its words say off-screen: the user wins
    assert shot_list.edit_shot(pd, "S001", 1, {"seconds": 5})["characters"] == ["SAM", "REX"]
    assert shot_list.edit_shot(pd, "S001", 1, {"cast": []})["characters"] == []            # nobody
    assert shot_list.edit_shot(pd, "S001", 1, {"cast": None})["characters"] == ["SAM"]
    with pytest.raises(shot_list.ShotListError):
        shot_list.edit_shot(pd, "S001", 1, {"cast": "REX"})


def test_a_title_is_not_said_twice():
    sh = {"characters": ["REX"], "action": "First Officer Rex sits. Rex barks."}
    shot_list._use_form(sh, "REX", "FIRST OFFICER REX")
    assert sh["action"] == "FIRST OFFICER REX sits. FIRST OFFICER REX barks."
