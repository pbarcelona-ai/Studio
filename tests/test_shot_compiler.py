"""Compiled Step 18 keyframes (shot_compiler), the one-canvas turnaround splitter, Step 10 record IDs and the
Windows-exclusive Studio port."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import keyframe_context, props_backdrops, shot_compiler, turnaround_sheet  # noqa: E402


def _project(tmp_path: Path) -> Path:
    pd = tmp_path / "kf_demo"
    for d in ("shots", "assets/turnarounds", "assets/sets", "keyframes"):
        (pd / d).mkdir(parents=True, exist_ok=True)
    (pd / "global_params.json").write_text(json.dumps(
        {"positives": "cinematic live-action film still photographed on 35mm anamorphic cinema camera, film grain"}),
        encoding="utf-8")
    book = {
        "characters": [{"name": "The Garden Robot", "id": "char_garden_robot", "token": "a small rusted robot",
                        "record": {"kind": "machine", "who": "a small rusted garden robot", "build": "squat",
                                   "face": "one round lens", "limbs": "two arms, two legs", "moves": "two short legs"}}],
        "locations": [{"name": "ROOFTOP", "token": "rooftop, golden hour; low parapet wall"}],
        "props": [{"name": "The Sunflower", "id": "prop_sunflower", "token": "single sunflower in a grey pot"}],
    }
    (pd / "kf_demo.json").write_text(json.dumps(book), encoding="utf-8")
    shots = {"scenes": [{"id": "S001", "heading": "EXT. ROOFTOP - LATE AFTERNOON", "shots": [
        {"n": 1, "type": "WS", "angle": "low", "composition": "MS shot (24mm lens). The robot left of centre.",
         "blocking": "The robot stands left of centre.", "action": "Nothing moves. The robot lifts its arm, then waves.",
         "end": "The robot stands with its arm raised.", "lighting": "Low amber sun from the right. Cool fill.",
         "characters": ["The Garden Robot", "The Sunflower"], "props": []},
        {"n": 2, "type": "POV", "composition": "Robot's POV across the roof.", "characters": [], "props": []},
        {"n": 3, "type": "MS", "angle": "from behind", "action": "[NEEDS HUMAN DECISION - treads?] The robot waits.",
         "characters": ["The Garden Robot", "The Panther (shadow only)"], "props": []},
    ]}]}
    (pd / "shots" / "shotlist.json").write_text(json.dumps(shots), encoding="utf-8")
    return pd


def _png(p: Path) -> Path:
    p.write_bytes(b"PNG" * 100)
    return p


def _plan(pd: Path, sid: str, changes: dict | None = None) -> dict:
    with patch("character_tokens.list_characters", return_value=[]), \
         patch("character_tokens.load_character", return_value=None), \
         patch("continuity_book.load", return_value=json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        return shot_compiler.plan_shot(pd, "kf_demo", sid, ctx=ctx, changes=changes)


def test_compiled_prompt_binds_pictures_by_role_and_never_redescribes(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    _png(pd / "assets" / "turnarounds" / "the_garden_robot_front.png")
    _png(pd / "assets" / "sets" / "rooftop.png")
    plan = _plan(pd, "S001-01")
    p = plan["prompt"]
    assert [r["role"] for r in plan["roles"]] == ["character", "set"]          # the cast first, then the set
    assert p.startswith("Image 1 is The Garden Robot")
    assert "The Garden Robot from image 1, exactly as in image 1, in full view, with exactly two arms and two legs." in p
    assert "rooftop from image 2" in p
    assert "squat" not in p and "one round lens" not in p                       # a picture, so no description
    assert "24mm" not in p and "35mm" not in p and "anamorphic" not in p        # no camera jargon
    assert "Nothing moves" not in p and "then waves" not in p                   # one still moment
    assert "The Sunflower" in p and plan["cast"] == ["The Garden Robot"]        # a book prop is never a figure
    assert "appears once, with no other people" in p
    assert p.endswith("Style: cinematic live-action film still, film grain.")      # the look whole, its camera jargon out (B6)


def test_compiled_prompt_cases_empty_shadow_back_view_and_notes(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    _png(pd / "assets" / "turnarounds" / "the_garden_robot_front.png")
    back = _png(pd / "assets" / "turnarounds" / "the_garden_robot_back.png")
    assert _plan(pd, "S001-02")["prompt"].startswith("EMPTY FRAME:")
    plan = _plan(pd, "S001-03")
    assert plan["refs"][0] == back                                              # seen from behind: the back view
    assert "The Panther is NOT in frame: only its shadow" in plan["prompt"]
    assert "NEEDS HUMAN DECISION" not in plan["prompt"] and "treads" not in plan["prompt"]


def test_character_without_picture_gets_its_record_words(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    p = _plan(pd, "S001-01")["prompt"]
    assert "The Garden Robot: a small rusted garden robot" in p


def test_end_keyframe_starts_from_the_start_picture(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    front = _png(pd / "assets" / "turnarounds" / "the_garden_robot_front.png")
    start = _png(pd / "keyframes" / "S001-01.png")
    with patch("character_tokens.list_characters", return_value=[]), \
         patch("character_tokens.load_character", return_value=None), \
         patch("continuity_book.load", return_value=json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))):
        end = shot_compiler.plan_end(pd, "kf_demo", "S001-01", start)
    assert end["refs"][:2] == [start, front]
    assert "The robot stands with its arm raised." in end["prompt"]            # the shot list's end state
    assert "same camera position" in end["prompt"]


def _canvas(path: Path, spans: list[tuple[int, int]], w: int = 1000, h: int = 400, shadow: bool = False) -> Path:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (w, h), (200, 200, 200))
    d = ImageDraw.Draw(im)
    for a, b in spans:
        d.rectangle((a, 40, b, h - 60), fill=(90, 70, 60))
    if shadow:                                         # a floor shadow joining every figure
        d.rectangle((spans[0][0], h - 50, spans[-1][1], h - 30), fill=(120, 120, 120))
    im.save(path)
    return path


def test_split_views_finds_each_figure_and_ignores_floor_shadows(tmp_path: Path) -> None:
    spans = [(40, 200), (300, 420), (520, 640), (760, 950)]
    got = turnaround_sheet.split_views(_canvas(tmp_path / "a.png", spans, shadow=True), 4)
    assert len(got) == 4
    assert all(abs(g[0] - s[0]) <= 2 and abs(g[1] - s[1]) <= 2 for g, s in zip(got, spans))
    assert len(turnaround_sheet.split_views(_canvas(tmp_path / "b.png", spans[:3]), 4)) == 3   # 3 drawn: 3 found
    crops = turnaround_sheet.crop_views(tmp_path / "a.png", got)
    assert len(crops) == 4 and all(c.size[1] == 400 for c in crops)            # the shared ground line stays


def test_pose_sheet_for_anything_but_a_person() -> None:
    assert "Pose sheet" in turnaround_sheet.expression_sheet_prompt("The Robot", "machine")
    assert "Pose sheet" in turnaround_sheet.expression_sheet_prompt("The Fox", "animal")
    assert "Expression sheet" in turnaround_sheet.expression_sheet_prompt("June", "person")
    assert turnaround_sheet.expression_sheet_count("machine") == 3
    assert turnaround_sheet.expression_sheet_count("person") == 4
    assert "facing the camera" in turnaround_sheet.one_canvas_prompt("The Robot", "machine")


def test_props_and_backdrops_get_record_ids() -> None:
    items = props_backdrops.assign_record_ids([
        {"name": "The Sunflower", "kind": "prop"}, {"name": "Clay Pot", "kind": "prop", "record_id": "prop_clay_pot"},
        {"name": "Storm Sky", "kind": "backdrop", "record_id": "prop_storm_sky"}, {"name": "Sunflower", "kind": "prop"}])
    assert [i["record_id"] for i in items] == ["prop_sunflower", "prop_clay_pot", "bg_storm_sky", "prop_sunflower_2"]


def test_second_studio_never_shares_the_port() -> None:
    from studio_app.server import make_server

    first = make_server([0])
    try:
        port = first.server_port
        second = make_server([port, 0])
        try:
            assert second.server_port != port
        finally:
            second.server_close()
    finally:
        first.server_close()


def test_a_book_prop_the_builder_resolved_as_cast_stays_a_prop(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    _png(pd / "assets" / "turnarounds" / "the_garden_robot_front.png")
    book = json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))
    sc, sh = shot_compiler._shot(pd, "S001-01")
    with patch("character_tokens.list_characters", return_value=[]), \
         patch("character_tokens.load_character", return_value=None), \
         patch("continuity_book.load", return_value=book):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        plan = shot_compiler.plan_for(pd, "kf_demo", sc, sh, ctx=ctx, resolved=[
            {"name": "The Garden Robot", "ref_path": "", "look": ""}, {"name": "The Sunflower", "ref_path": "", "look": ""}])
    assert plan["cast"] == ["The Garden Robot"] and "The Sunflower" in plan["props"]
    assert "The Sunflower: single sunflower in a grey pot." in plan["prompt"]       # its book words, not a figure


def test_a_sentence_repeated_across_the_shot_fields_is_said_once(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sh = sl["scenes"][0]["shots"][0]
    sh["composition"] = sh["blocking"] = sh["action"] = "The robot stands left of centre."
    (pd / "shots" / "shotlist.json").write_text(json.dumps(sl), encoding="utf-8")
    assert _plan(pd, "S001-01")["prompt"].count("stands left of centre") == 1


def test_the_end_keyframe_keeps_everything_else_in_place(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    _png(pd / "assets" / "turnarounds" / "the_garden_robot_front.png")
    start = _png(pd / "keyframes" / "S001-01.png")
    with patch("character_tokens.list_characters", return_value=[]), \
         patch("character_tokens.load_character", return_value=None), \
         patch("continuity_book.load", return_value=json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))):
        end = shot_compiler.plan_end(pd, "kf_demo", "S001-01", start)
    assert "Everything else stays exactly where image 1 has it, including The Sunflower." in end["prompt"]


def test_step09_scan_skips_body_parts_sizes_and_sounds() -> None:
    text = ("A thin amber sliver in a narrow slot on the chest reads three percent. The light on its chest drops. "
            "A dim coin-sized disc. A single sharp questioning note, then another. A hairline crack splits the chest plate. "
            "The power bar on the chest drops.")
    assert props_backdrops.extract_hero_props([("S1", text)]) == []
    real = props_backdrops.extract_hero_props([("S1", "He opens the sea chest. She reads the folded note. "
                                                       "He flips a gold coin.")])
    assert [n for n, _s in real] == ["Chest", "Note", "Gold Coin"]


def test_book_props_take_the_picture_slots_first(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    _png(pd / "assets" / "turnarounds" / "the_garden_robot_front.png")
    _png(pd / "assets" / "sets" / "rooftop.png")
    leaf, flower = _png(tmp_path / "leaf.png"), _png(tmp_path / "sunflower.png")
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl["scenes"][0]["shots"][0]["props"] = ["dried leaf"]
    (pd / "shots" / "shotlist.json").write_text(json.dumps(sl), encoding="utf-8")
    sc, sh = shot_compiler._shot(pd, "S001-01")
    with patch("character_tokens.list_characters", return_value=[]), \
         patch("character_tokens.load_character", return_value=None), \
         patch("continuity_book.load", return_value=json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        ctx["prop_images"] = {"dried leaf": {"path": str(leaf)}, "the sunflower": {"path": str(flower)}}
        plan = shot_compiler.plan_for(pd, "kf_demo", sc, sh, ctx=ctx)
    assert [r["name"] for r in plan["roles"]] == ["The Garden Robot", "ROOFTOP", "The Sunflower", "dried leaf"]


def test_an_end_picture_that_repeats_the_start_is_measured_as_unchanged(tmp_path: Path) -> None:
    from PIL import Image, ImageDraw

    a = tmp_path / "a.png"
    Image.new("RGB", (512, 288), (120, 120, 120)).save(a)
    b = tmp_path / "b.png"
    im = Image.new("RGB", (512, 288), (122, 121, 119))             # a tone shift only
    im.save(b)
    assert shot_compiler.changed_share(a, b) < shot_compiler.END_MIN_CHANGE
    ImageDraw.Draw(im).rectangle((0, 0, 200, 120), fill=(250, 250, 250))  # a real change
    im.save(b)
    assert shot_compiler.changed_share(a, b) > shot_compiler.END_MIN_CHANGE


def test_a_viewscreen_shot_shows_its_planet_in_the_one_set(tmp_path: Path) -> None:
    """#6: what fills the screen is the subject (its Step 10 picture first), and the set is the one locked set even
    when the shot's text names it another way."""
    pd = _project(tmp_path)
    _png(pd / "assets" / "sets" / "rooftop.png")
    saturn = _png(tmp_path / "saturn.png")
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl["scenes"][0]["shots"][1]["composition"] = "POV through the giant viewscreen in the Saturn reveal set: Saturn fills it."
    (pd / "shots" / "shotlist.json").write_text(json.dumps(sl), encoding="utf-8")
    sc, sh = shot_compiler._shot(pd, "S001-02")
    with patch("character_tokens.list_characters", return_value=[]), \
         patch("character_tokens.load_character", return_value=None), \
         patch("continuity_book.load", return_value=json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        ctx["prop_images"] = {"saturn": {"path": str(saturn)}}
        plan = shot_compiler.plan_for(pd, "kf_demo", sc, sh, ctx=ctx)
    assert [r["name"] for r in plan["roles"]] == ["ROOFTOP", "saturn"]
    assert "is filled by saturn from image 2" in plan["prompt"] and "subject of this shot" in plan["prompt"]
    assert "reveal set" not in plan["prompt"] and "the one rooftop of the film" in plan["prompt"]


def test_a_stage_or_an_object_set_is_not_taken_for_another_set() -> None:
    for keep in ("She bows on the stage.", "A pawn in the chess set.", "He reaches into the tea set."):
        assert shot_compiler._OTHER_SET_RE.sub("", keep) == keep
    assert "reveal set" not in shot_compiler._OTHER_SET_RE.sub("", "Saturn fills it, in the Saturn reveal set.")


def test_a_screen_is_the_subject_only_when_the_shot_looks_through_it() -> None:
    """A window named as part of the room is not a screen: the toybox in that shot was drawn "filling the window"."""
    assert shot_compiler._screen_sentences(
        "Sam dashes to the toybox. The armchair, rug and rain-streaked windows give the room's geography.", "MS") == ("", "")
    assert shot_compiler._screen_sentences("Saturn fills the viewscreen. Sam gasps.", "WS") == \
        ("viewscreen", "Saturn fills the viewscreen.")
    assert shot_compiler._screen_sentences("Through the porthole, the Moon looms.", "MS")[0] == "porthole"
    assert shot_compiler._screen_sentences("The garden.", "POV")[0] == "view"


def test_every_cast_member_of_the_shot_is_in_it_and_not_also_a_prop(tmp_path: Path) -> None:
    """Five in a shot: three by their pictures, the rest by their look in words (left out, the model drew the mother
    twice); a cast member listed with the props too is not also a bare prop line."""
    pd = _project(tmp_path)
    book = json.loads((pd / "kf_demo.json").read_text(encoding="utf-8"))
    for n, who in (("Sam", "a ten-year-old boy"), ("Mom", "a woman in her thirties"), ("Max", "a tin soldier action figure"),
                   ("Dot", "a floppy rag doll")):
        book["characters"].append({"name": n, "token": who, "record": {"kind": "person", "who": who}})
    (pd / "kf_demo.json").write_text(json.dumps(book), encoding="utf-8")
    shots = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    shots["scenes"][0]["shots"][0]["characters"] = ["Sam", "Mom", "The Garden Robot", "Max", "Dot"]
    shots["scenes"][0]["shots"][0]["props"] = ["Max", "Dot"]
    (pd / "shots" / "shotlist.json").write_text(json.dumps(shots), encoding="utf-8")
    p = _plan(pd, "S001-01")["prompt"]
    assert "Max: a tin soldier action figure" in p and "Dot: a floppy rag doll" in p
    assert "Sam and Mom and The Garden Robot and Max and Dot appear once each" in p
    assert "Max." not in p and "Dot." not in p


def test_a_character_put_on_a_side_and_placed_again_is_placed_once():
    """A dog on the boy's right in one sentence and lying at his side in another was drawn twice."""
    from studio_app import shot_compiler
    comp, block, act = shot_compiler.placed_once(
        ["Medium shot on the rug.", "Rex is to Sam's right. Sam kneels beside Rex; Rex lies on the rug.", "Rex barks."],
        ["Sam", "Rex"])
    assert comp == "Medium shot on the rug." and block == "Sam kneels beside Rex; Rex lies on the rug." and act == "Rex barks."
    # placed nowhere else: the side is kept
    assert shot_compiler.placed_once(["Rex sits at frame left.", "Sam waves."], ["Sam", "Rex"]) == ["Rex sits at frame left.", "Sam waves."]


def test_a_group_is_its_members_and_an_over_the_shoulder_figure_is_seen_from_behind():
    """"The crew leans left" drew extra crewmen; the mother drawn "in full view" in her own over-the-shoulder shot
    came out twice."""
    from studio_app import shot_compiler
    assert shot_compiler.name_groups("The crew leans left. All characters face the screen.", ["Sam", "Rex", "Max"]) \
        == "Sam, Rex and Max leans left. Sam, Rex and Max face the screen."
    assert shot_compiler.name_groups("The crew cheers.", ["Sam"]) == "The crew cheers."
    ots = {"type": "Over-the-shoulder shot", "composition": "Over-the-shoulder from behind Mom's right shoulder, looking at Sam."}
    assert shot_compiler.from_behind(ots, "Mom") and not shot_compiler.from_behind(ots, "Sam")
    soft = {"type": "OTS", "composition": "Mom's head and shoulder are soft in the foreground screen-left."}
    assert shot_compiler.from_behind(soft, "Mom")
    assert not shot_compiler.from_behind({"type": "Medium shot", "composition": "behind Mom, the window"}, "Mom")


def test_the_scenes_acting_notes_are_the_expression_of_a_shot_without_one(tmp_path, monkeypatch):
    """The shot writer's "performance" for a scene was only shown on the page."""
    from studio_app import shot_compiler
    seen = {}

    def stop(*a, **k):
        raise RuntimeError("enough")
    from studio_app import keyframe_context
    monkeypatch.setattr(keyframe_context, "offscreen_shot_characters", lambda sh: seen.setdefault("sh", sh) and stop())
    sc = {"id": "S001", "heading": "INT. ROOM - DAY", "breakdown": {"performance": "Sam is quietly thrilled"}, "shots": []}
    sh = {"n": 1, "characters": [], "action": "Sam looks up."}
    try:
        shot_compiler.plan_for(tmp_path, "t", sc, sh, ctx={"pd": tmp_path})
    except RuntimeError:
        pass
    assert seen["sh"]["expression"] == "Sam is quietly thrilled" and "expression" not in sh   # the shot list is not changed


def test_a_prop_with_no_picture_and_no_words_is_a_sentence(tmp_path: Path) -> None:
    """A prop with nothing but its name went in as a stray fragment ("patterned area rug.")."""
    pd = _project(tmp_path)
    shots = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    shots["scenes"][0]["shots"][0]["props"] = ["patterned area rug"]
    (pd / "shots" / "shotlist.json").write_text(json.dumps(shots), encoding="utf-8")
    p = _plan(pd, "S001-01")["prompt"]
    assert "A patterned area rug is in the shot." in p and " patterned area rug." not in p


def test_shot_setups_lens_sentence_follows_the_framing_line(tmp_path: Path) -> None:
    pd = _project(tmp_path)
    lens = "Shot on a 24 mm wide-angle lens: deep perspective; everything in sharp focus from front to back."
    p = _plan(pd, "S001-01", {"lens": lens})["prompt"]
    assert lens in p
    assert "mm wide-angle" not in _plan(pd, "S001-01")["prompt"]              # a shot not laid out has none
