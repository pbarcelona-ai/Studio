"""Step 12 3D sets: each set is built from its own name and description, and its plates land on its card."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from local_runners import blender_runner, blender_sets  # noqa: E402

FIELD = "vast flat open meadow of tall golden grass, late-afternoon sky, a low distant treeline, no animals, no people"
BURROW = "narrow fox burrow under a flat gray stone slab, dirt walls and roots, the flat stone forming the ceiling"


@pytest.mark.parametrize("name,text,kind", [
    ("OPEN FIELD", "", "outdoor"), ("the burrow", BURROW, "tunnel"), ("INT. BURROW - CONTINUOUS", "", "tunnel"),
    ("Kitchen", "a window over the garden and the street", "room"), ("EXT. HOUSE - DAY", "", "outdoor"),
    ("Living Room", "sofa and a round wooden table", "room"), ("INT. LIGHTHOUSE - NIGHT", "the sea outside", "room"),
    ("Saturn Cockpit", "seats", "room"), ("Somewhere", "a snowy forest", "outdoor"), ("Somewhere", "", "room"),
])
def test_the_kind_of_place(name, text, kind):
    assert blender_sets.set_kind(name, text) == kind


def test_two_sets_are_not_built_alike_and_say_what_was_built():
    f = blender_runner._infer_room_features("the open field", FIELD, [], plate=True)
    b = blender_runner._infer_room_features("the burrow", BURROW, [], plate=True)
    assert f["ground"] == "grass" and f["gold"] and f["treeline"] and f["light"] == "sunset" and not f["stone"]
    assert b["stone_ceiling"] and b["roots"] and b["narrow"]
    assert "golden grass" in blender_sets.describe(f) and "stone ceiling" in blender_sets.describe(b)
    angles = [blender_sets.angles_for(x, blender_runner.SET_ANGLES) for x in (f, b, {})]
    assert all(set(a) == set(blender_runner.SET_ANGLES) for a in angles) and angles[0]["wide"] != angles[1]["wide"]
    assert angles[2] == blender_runner.SET_ANGLES


def test_what_is_ruled_out_is_not_built():
    f = blender_sets.set_features("a field", "bare dirt field, no trees, without any fences")
    assert not f["trees"] and not f["fence"]


def test_a_moonlit_field_is_not_the_moon():
    for name, text, space in (("a field", "moonlit meadow, full moon above", False), ("the clearing", "an open space in the woods", False),
                              ("The Workspace", "a desk", False), ("The Moon", "grey dust", True), ("Titan Shore", "", True),
                              ("Saturn Cockpit", "seats", True)):
        assert blender_runner._infer_room_features(name, text, [])["is_space"] is space, name


def test_previs_keeps_the_grass_below_the_cast():
    assert blender_runner._infer_room_features("EXT. OPEN FIELD - DAY", FIELD, [])["grass_h"] <= 0.12
    low = blender_runner._infer_room_features("EXT. FIELD", "a dip in the field with a flat stone", [])
    assert low["stone"] and low["flush"] and not low["dip"]          # the cast stands at ground height
    assert blender_runner._infer_room_features("INT. BURROW", BURROW, [])["narrow"] is False


def test_room_colours_and_furniture():
    r = blender_sets.room_features("small office, pale green walls, floor of grey stone, desk and bookshelves")
    assert r["has_desk"] and r["has_shelves"] and not r["has_rug"]
    assert r["wall_rgb"] == blender_sets._COLOURS["green"] and r["floor_rgb"] == blender_sets._COLOURS["grey"]


def test_plates_become_views_of_the_sets_card(tmp_path):
    sv = tmp_path / "sets_views.json"
    sv.write_text(json.dumps({"sets": {"the burrow": {"name": "the burrow", "views": [
        {"id": "main", "converted_image": "a.png"}, {"id": "blender_wide", "label": "x", "converted_image": "styled.png"}]}},
        "the burrow": {"name": "the burrow", "views": [{"id": "blender_wide"}]}}), encoding="utf-8")
    blender_runner._register_set_views(tmp_path, "the burrow", [
        {"angle": a, "label": a, "rel": f"assets/sets/blender_3d/the_burrow_{a}.png"} for a in ("wide", "ots")])
    doc = json.loads(sv.read_text(encoding="utf-8"))
    assert list(doc) == ["sets"]                                     # the misplaced copy is gone
    views = {v["id"]: v for v in doc["sets"]["the burrow"]["views"]}
    assert list(views) == ["main", "blender_wide", "blender_ots"] and views["main"]["converted_image"] == "a.png"
    assert views["blender_wide"]["converted_image"] == "styled.png"
    assert views["blender_ots"]["ref_image"].endswith("the_burrow_ots.png")


def test_a_set_is_found_by_name_however_it_is_spelled(tmp_path, monkeypatch):
    import continuity_book
    from studio_app import routes_post

    (tmp_path / "sets_custom.json").write_text(json.dumps(
        {"the open field": {"name": "the open field", "description": "golden", "lighting": "dusk"}}), encoding="utf-8")
    monkeypatch.setattr(continuity_book, "load", lambda pd: {"locations": [{"name": "OPEN FIELD", "token": "book text"},
                                                                          {"name": "BURROW", "token": "dirt"}]})
    assert routes_post._set_text(tmp_path, "The Open Field") == ("golden", "dusk")
    assert routes_post._set_text(tmp_path, "open field") == ("book text", "")
    assert routes_post._set_text(tmp_path, "the burrow") == ("dirt", "")
    assert routes_post._set_text(tmp_path, "Living Room") == ("", "")


@pytest.mark.parametrize("name,token,kind,height", [
    ("GRASSHOPPER", "", "insect", 0.12), ("Hopper", "small green grasshopper, long hind legs", "insect", 0.12),
    ("BLACK PANTHER", "Adult black panther, far bigger and longer than the red fox, amber eyes", "quadruped", 1.05),
    ("RED FOX", "Lone adult red fox, much smaller than the panther, white chest", "dog", 0.62),
    ("MOM", "woman in her thirties, swats flies", "adult", 1.68), ("Mia", "girl, seven, bee on her shirt", "child", 1.07),
    ("Ted", "a stuffed bear", "toy", 0.30), ("ANTHONY", "tall man", "adult", 1.68),
])
def test_previs_draws_each_character_as_what_it_is(name, token, kind, height):
    spec = blender_runner._classify_character_spec(name, token)
    assert (spec["kind"], spec["height_m"]) == (kind, height)


def test_step_18_lays_out_an_insect_low_without_a_record():
    from studio_app import shot_layout

    assert shot_layout.figure_height({}, "GRASSHOPPER. ") == (0.12, "quadruped")
    assert shot_layout.figure_height({"kind": "person", "who": "a tall man"}, "") == (1.85, "biped")


def test_previs_tints_an_animal_by_its_main_colour():
    tint = {n: blender_runner._classify_character_spec(n, t)["color"] for n, t in (
        ("RED FOX", "red fox, white chest"), ("BLACK PANTHER", "black panther, bigger than the red fox"), ("GRASSHOPPER", ""))}
    assert tint["RED FOX"][0] > 0.7 > tint["RED FOX"][1] and max(tint["BLACK PANTHER"]) < 0.2
    assert tint["GRASSHOPPER"][1] == max(tint["GRASSHOPPER"])


@pytest.mark.skipif(blender_runner.find_blender_executable() is None, reason="Portable Blender not installed")
def test_blender_draws_a_field_and_a_burrow_differently(tmp_path):
    from PIL import Image, ImageChops, ImageStat

    pics = []
    for name, text in (("the open field", FIELD), ("the burrow", BURROW)):
        res = blender_runner.render_set_multi_angle(tmp_path, "t", name, description=text, angles=("wide",), width=240, height=136)
        pics.append(Image.open(res["views"][0]["path"]).convert("RGB"))
    assert sum(ImageStat.Stat(ImageChops.difference(*pics)).mean) / 3 > 20
