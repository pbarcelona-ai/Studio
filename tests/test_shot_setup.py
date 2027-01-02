"""Step 18's Shot setup (shot_setup.py): places in the measured room, the camera, the moment, the views, the prompt check,
its routes (shot_setup_routes.py) and Blender's render of a shot (blender_room.render_extra)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import set3d  # noqa: E402
import shot_setup  # noqa: E402

SET = "LIVING ROOM"
LAYOUT = {"room": {"w": "5 m", "d": "4 m", "h": "2.6 m"},
          "openings": [{"kind": "window", "wall": "back", "from_left": "3 m", "width": "1.2 m", "height": "1.2 m"}],
          "items": [{"name": "sofa", "from_left": "0.5 m", "from_back": "1.5 m", "faces": "back",
                     "size": {"w": "2 m", "d": "0.9 m", "h": "0.85 m"}},
                    {"name": "coffee table", "from_left": "1 m", "from_back": "0.5 m",
                     "size": {"w": "1 m", "d": "0.5 m", "h": "0.45 m"}}]}


@pytest.fixture(autouse=True)
def _no_web(monkeypatch):
    monkeypatch.setenv("STUDIO_SIZE_LOOKUP", "0")


@pytest.fixture()
def pd(tmp_path):
    set3d.save(tmp_path, SET, LAYOUT)
    return tmp_path


def _fig(x=0.0, y=0.0, h=1.2, faces="front", pose="stand", z0=0.0):
    shown = h * (shot_setup.SEATED if pose == "sit" else 1.0)
    return {"x": x, "y": y, "z0": z0, "h": h, "shown_h": shown, "size": {"w": 0.32, "d": 0.18, "h": h}, "pose": pose,
            "faces": faces}


# ---- places --------------------------------------------------------------------------------------------------------------

def test_a_character_who_sits_on_a_piece_is_put_on_it(pd):
    got = shot_setup.guess_places(pd, SET, [("KID", "character")], ["KID sits on the sofa, reading."])["KID"]
    assert (got["on"], got["pose"], got["faces"], got["guessed"]) == ("sofa", "sit", "back", True)
    # the sofa's middle: 0.5 m + 1 m from the left wall, 1.5 m + 0.45 m from the back wall (less 0.1 m to its seat)
    assert got["from_left"] == pytest.approx(1.5) and got["from_back"] == pytest.approx(1.95 + 0.1)


def test_seated_with_no_seat_named_takes_the_nearest_seat_and_a_window_is_stood_before(pd):
    got = shot_setup.guess_places(pd, SET, [("KID", "character")], ["Kid is seated, looking down."])["KID"]
    assert got["on"] == "sofa" and got["pose"] == "sit"
    by = shot_setup.guess_places(pd, SET, [("MUM", "character")], ["MUM stands by the window."])["MUM"]
    # the window's middle is 3.6 m along the back wall; she stands 0.6 m inside the room from it
    assert by["from_left"] == pytest.approx(3.6) and by["from_back"] == pytest.approx(0.6) and by["pose"] == "stand"


def test_the_rest_are_spread_side_by_side_in_the_middle(pd):
    got = shot_setup.guess_places(pd, SET, [("A", "character"), ("B", "character")], ["They talk."])
    assert got["A"]["from_left"] < got["B"]["from_left"]
    assert got["A"]["from_back"] == got["B"]["from_back"] == pytest.approx(4 * 0.55)


def test_a_place_must_be_exact_and_in_the_room(pd):
    room = set3d.room_of(pd, SET)["room"]
    pieces = shot_setup.furniture(pd, SET)
    ok = shot_setup.validate_place({"from_left": "2 m", "from_back": "150 cm", "faces": "left", "pose": "sit", "on": "sofa",
                                    "holds": "a  toy rocket"}, room, "KID", pieces)
    assert ok == {"from_left": 2.0, "from_back": 1.5, "faces": "left", "pose": "sit", "on": "sofa", "holds": "a toy rocket",
                  "guessed": False}
    for bad, why in (({"from_left": "about 2 m", "from_back": "1 m"}, "exact|length"), ({"from_left": "6 m", "from_back": "1 m"}, "outside"),
                     ({"from_left": "1 m", "from_back": "1 m", "pose": "flying"}, "standing"),
                     ({"from_left": "1 m", "from_back": "1 m", "on": "piano"}, "not in the room")):
        with pytest.raises(ValueError, match=why):
            shot_setup.validate_place(bad, room, "KID", pieces)


def test_a_figure_on_a_sofa_sits_at_its_seat(pd):
    f = shot_setup.figure_points(pd, SET, "sofa-sitter", "prop", {"from_left": 1.5, "from_back": 2.0, "on": "sofa", "pose": "sit"})
    assert f["z0"] == pytest.approx(0.45)
    f = shot_setup.figure_points(pd, SET, "cup", "prop", {"from_left": 1.5, "from_back": 0.75, "on": "coffee table", "pose": "stand"})
    assert f["z0"] == pytest.approx(0.45)          # on the table's top


# ---- the camera ----------------------------------------------------------------------------------------------------------

def test_a_point_is_projected_as_blender_sees_it():
    cam = {"pos": [0.0, -2.0, 1.5], "tgt": [0.0, 0.0, 1.5], "lens": 36.0}
    u, v, z = shot_setup.project(cam, (0.0, 0.0, 1.5))
    assert (u, v, z) == (pytest.approx(0.5), pytest.approx(0.5), pytest.approx(2.0))
    u, v, _ = shot_setup.project(cam, (1.0, 0.0, 1.5))          # 36 mm on a 36 mm sensor: 1 m at 2 m is half the width
    assert u == pytest.approx(1.0)
    _u, v, _ = shot_setup.project(cam, (0.0, 0.0, 2.0))
    assert v < 0.5                                              # up is up
    assert math.isnan(shot_setup.project(cam, (0.0, -3.0, 1.5))[0])     # behind the camera


def test_aimed_with_a_framing_the_camera_fits_that_much_of_the_figure_and_faces_it(pd):
    figs = {"KID": _fig(0.0, 0.5, 1.2, faces="front")}
    cam = shot_setup.camera(pd, SET, {"base": "wide", "aim": "KID", "framing": "MCU"}, figs)
    assert cam["pos"][1] < 0.5                                  # in front of him: he faces the front wall
    top = shot_setup.project(cam, (0.0, 0.5, 1.2))[1]
    low = shot_setup.project(cam, (0.0, 0.5, 1.2 - 1.2 * shot_setup.FRAMING["MCU"]))[1]
    assert top == pytest.approx(0.05, abs=0.03) and low == pytest.approx(1.05, abs=0.03)
    back = shot_setup.camera(pd, SET, {"base": "wide", "aim": "KID", "framing": "MCU"}, {"KID": _fig(0.0, 0.5, faces="back")})
    assert back["pos"][1] > 0.5                                 # facing the back wall: the camera is on that side


def test_the_camera_moves_stay_in_the_room_and_say_what_they_did(pd):
    figs = {"KID": _fig(0.0, 0.0, 1.2)}
    base = shot_setup.camera(pd, SET, {"base": "wide", "aim": "KID", "framing": "FS"}, figs)
    turned = shot_setup.camera(pd, SET, {"base": "wide", "aim": "KID", "framing": "FS", "turn": 90}, figs)
    assert turned["tgt"] == pytest.approx(base["tgt"]) and turned["pos"] != pytest.approx(base["pos"])
    assert "turned 90° right" in turned["label"]
    far = shot_setup.camera(pd, SET, {"base": "wide", "aim": "KID", "framing": "FS", "closer": -20, "up": 5}, figs)
    assert -2.5 < far["pos"][0] < 2.5 and -2.0 < far["pos"][1] < 2.0 and far["pos"][2] <= 2.6
    wide = shot_setup.camera(pd, SET, {"base": "wide", "aim": "", "framing": "WS", "zoom": 0.5}, figs)
    assert "lens wider" in wide["label"]


def test_the_shot_lists_words_pick_the_camera():
    places = {"KID": {}}
    assert shot_setup.guess_camera({"type": "MCU"}, ["KID"], places)["base"] == "wide"
    assert shot_setup.guess_camera({"type": "MCU", "angle": "reverse"}, ["KID"], places)["base"] == "reverse"
    assert shot_setup.guess_camera({"type": "OTS"}, ["KID"], places)["base"] == "ots"
    top = shot_setup.guess_camera({"type": "WS", "angle": "overhead"}, ["KID"], places)
    assert top["base"] == "top_down" and top["aim"] == "" and top["guessed"] is True


def test_a_camera_must_be_one_of_the_rooms(pd):
    places = shot_setup.camera_places(pd, SET)
    ok = shot_setup.validate_camera({"base": "corner", "aim": "KID", "framing": "cu", "turn": "400", "zoom": 9}, places, ["KID"])
    assert ok == {"base": "corner", "aim": "KID", "framing": "CU", "turn": 180.0, "closer": 0.0, "up": 0.0, "zoom": 4.0,
                  "guessed": False}
    for bad, why in (({"base": "roof"}, "camera places"), ({"base": "wide", "aim": "NOBODY"}, "no place"),
                     ({"base": "wide", "framing": "huge"}, "framing"), ({"base": "wide", "turn": "left"}, "not a number")):
        with pytest.raises(ValueError, match=why):
            shot_setup.validate_camera(bad, places, ["KID"])


# ---- moments, views, the prompt ------------------------------------------------------------------------------------------

def test_a_still_holds_one_moment_each_and_the_first_is_the_shots_start():
    sh = {"composition": "Medium close-up of Kid, framing him from the waist up.",
          "action": "Kid is seated, initially looking down. Kid lifts his head from his hands. Then he stares at the window."}
    assert shot_setup.moment_choices(sh, "KID", True) == ["Kid is seated looking down.", "Kid lifts his head from his hands.",
                                                          "He stares at the window."]
    assert shot_setup.moment_sentence("KID", "He stares at the window") == "KID stares at the window."
    assert shot_setup.moment_sentence("KID", "Looking up") == "KID: Looking up."
    two = {"action": "Kid laughs. Mum smiles back."}
    assert shot_setup.moment_choices(two, "MUM", False) == ["Mum smiles back."]


def test_the_view_follows_where_the_character_faces_and_the_camera():
    cam = {"pos": [0.0, -2.0, 1.0], "tgt": [0.0, 0.0, 1.0], "lens": 35}
    fig = _fig(0.0, 0.0)
    assert shot_setup.auto_view(cam, fig, "front", "MS") == "front"
    assert shot_setup.auto_view(cam, fig, "front", "MCU") == "face_crop"
    assert shot_setup.auto_view(cam, fig, "left", "MS") == "profile"
    assert shot_setup.auto_view(cam, fig, "back", "MS") == "back"
    assert shot_setup.auto_view(cam, fig, "camera", "MS") == "front"


def test_the_views_offered_are_the_scenes_outfit_only(tmp_path):
    t = tmp_path / "assets" / "turnarounds"
    t.mkdir(parents=True)
    # Step 12: the first outfit's front has no outfit in its name; the views turned from it have _outfit1
    for f in ("kid_front.png", "kid_outfit1_three_quarter.png", "kid_outfit1_back.png", "kid_outfit2_profile.png"):
        (t / f).write_bytes(b"x" * 200)
    for tag in ("_outfit1", ""):
        assert shot_setup.view_picture(tmp_path, "KID", "front", tag).name == "kid_front.png"
        assert shot_setup.view_picture(tmp_path, "KID", "back", tag).name == "kid_outfit1_back.png"
    assert shot_setup.view_picture(tmp_path, "KID", "front", "_outfit2") is None       # not the first outfit's clothes
    assert shot_setup.view_picture(tmp_path, "KID", "profile", "_outfit2").name == "kid_outfit2_profile.png"
    assert shot_setup.view_picture(tmp_path, "KID", "front", "_outfit3").name == "kid_front.png"    # no pictures of its own
    assert shot_setup._outfit_tag(t / "kid_outfit1_back_three_quarter.png", "KID") == "_outfit1"
    from studio_app import shot_compiler
    # the keyframe plan takes the same pictures: the front asked for, not the first outfit's three-quarter view
    for outfit in ("outfit1", ""):
        assert shot_compiler.turnaround_view(tmp_path, "KID", {"type": "MS", "turn_views": {"KID": "front"}}, outfit)[0].name == "kid_front.png"
        assert shot_compiler.turnaround_view(tmp_path, "KID", {"type": "MS", "turn_views": {"KID": "back"}}, outfit)[0].name == "kid_outfit1_back.png"
    assert shot_compiler.turnaround_view(tmp_path, "KID", {"type": "CU"}, "outfit1")[0].name == "kid_front.png"
    assert shot_compiler.turnaround_view(tmp_path, "KID", {"type": "MS", "turn_views": {"KID": "profile"}}, "outfit2")[0].name == "kid_outfit2_profile.png"


def test_the_prompt_check_says_what_to_change():
    text = ("Image 1 is KID (a boy). KID from image 1, exactly as in image 1. Kid is seated, then stands up. KID has messy brown "
            "hair. The box is about 2 m wide. Light: warm. Light: warm. MUM waves.")
    got = [x["text"] for x in shot_setup.lint(text, ["KID"], ["KID", "MUM"])]
    assert any("More than one moment" in x for x in got)
    assert any("described in words" in x and "messy brown hair" in x for x in got)
    assert any("not exact" in x for x in got)
    assert any(x.startswith("Said 2 times") for x in got)
    assert any("MUM has no Step 12 picture" in x for x in got)
    assert shot_setup.lint("Image 1 is KID. KID from image 1, exactly as in image 1. KID sits.", ["KID"], ["KID"]) == []


# ---- the guide's pieces ------------------------------------------------------------------------------------------------

def test_a_figure_is_pasted_at_the_height_the_camera_gives(tmp_path):
    from PIL import Image

    from studio_app import size_guide
    Image.new("RGB", (400, 200), (200, 200, 200)).save(tmp_path / "set.png")
    cut = Image.new("RGBA", (50, 100), (0, 0, 0, 0))
    cut.paste((255, 0, 0, 255), (10, 0, 40, 100))
    cut.save(tmp_path / "cut.png")
    done = size_guide.compose(tmp_path / "set.png", [{"name": "KID", "picture": tmp_path / "cut.png", "height_m": 1.2, "x": 0.5,
                                                       "y": 0.9, "share": 0.5, "pose": "stand"}], {}, tmp_path / "g.png")
    box = done["figures"][0]["box"]
    assert box[3] - box[1] == pytest.approx(0.5, abs=0.01) and box[3] == pytest.approx(0.9)


def test_placed_figures_are_where_the_camera_sees_them():
    res = {"cam": {"pos": [0.0, -3.0, 1.0], "tgt": [0.0, 0.0, 1.0], "lens": 30.0}, "figs": {"KID": _fig(0.0, 0.0, 1.2)},
           "places": {"KID": {"kind": "character"}}}
    p = shot_setup.placed(res)[0]
    assert p["x"] == pytest.approx(0.5) and 0.5 < p["y"] < 1.0 and p["box"][1] < 0.5
    res["figs"]["KID"] = _fig(0.0, -5.0)                          # behind the camera: not in the picture
    assert shot_setup.placed(res) == []


# ---- the routes ----------------------------------------------------------------------------------------------------------

def _route(tmp_path, monkeypatch, res):
    from studio_app import shot_setup_routes as sr
    monkeypatch.setattr(sr, "_pd", lambda _s: tmp_path)
    monkeypatch.setattr(shot_setup, "resolved", lambda *a, **k: res)
    monkeypatch.setattr(shot_setup, "state", lambda pd, slug, shot: {"shot_id": shot})
    sr._WORK.clear()
    return sr


def test_the_route_saves_places_for_the_scene_and_a_camera_for_the_shot(pd, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    res = {"why": "", "set": SET, "scene": "S001", "cast": ["KID"], "places": {"KID": {"kind": "character"}},
           "views": {"KID": {"options": ["front"]}}}
    sr = _route(pd, monkeypatch, res)
    call = lambda **b: sr._shot_setup(Request(body=dict(project="p", shot="S001-02", **b)))     # noqa: E731
    got = call(action="places_save", places={"KID": {"from_left": "2 m", "from_back": "1 m", "pose": "stand"}})
    assert "every shot of S001" in got["note"]
    assert shot_setup.load(pd)["scenes"]["S001"]["places"]["KID"]["from_left"] == 2.0
    with pytest.raises(PlanError, match="not in this shot"):
        call(action="places_save", places={"MUM": {"from_left": "1 m", "from_back": "1 m"}})
    call(action="camera_save", camera={"base": "corner", "aim": "KID", "framing": "CU"})
    assert shot_setup.load(pd)["shots"]["S001-02"]["camera"]["base"] == "corner"
    with pytest.raises(PlanError, match="camera places"):
        call(action="camera_save", camera={"base": "roof"})
    call(action="moment_save", moments={"KID": "  KID waves.  "})
    call(action="views_save", views={"KID": "front"})
    with pytest.raises(PlanError, match="no side picture"):
        call(action="views_save", views={"KID": "profile"})
    call(action="model_save", model="qwen_edit")
    saved = shot_setup.load(pd)["shots"]["S001-02"]
    assert (saved["moments"], saved["views"], saved["model"]) == ({"KID": "KID waves."}, {"KID": "front"}, "qwen_edit")
    with pytest.raises(PlanError, match="no keyframe"):
        call(action="keep")


def test_keep_locks_the_keyframe_and_draw_again_asked_for_unlocks_it(pd, monkeypatch):
    from studio_app import keyframe_store
    from studio_app.api import Request
    sr = _route(pd, monkeypatch, {"why": "", "set": SET, "scene": "S001", "cast": [], "places": {}, "views": {}})
    (pd / "keyframes").mkdir(exist_ok=True)
    (pd / "keyframes" / "S001-02.png").write_bytes(b"png")
    call = lambda **b: sr._shot_setup(Request(body=dict(project="p", shot="S001-02", **b)))     # noqa: E731
    assert "locked" in call(action="keep")["note"]
    assert "S001-02" in keyframe_store.load(pd)["locked"] and shot_setup._locked(pd, "S001-02")
    drawn = []
    monkeypatch.setattr(sr, "_draw", lambda slug, pd_, shot, fresh, now: drawn.append((shot, fresh)))
    call(action="draw", fresh=True, unkeep=True)
    for _ in range(100):
        if not sr._busy("p", "S001-02"):
            break
        __import__("time").sleep(0.02)
    assert drawn == [("S001-02", True)]
    assert "S001-02" not in keyframe_store.load(pd).get("locked", [])
    assert shot_setup.load(pd)["shots"]["S001-02"]["kept"] is None


def test_a_shot_whose_set_has_no_room_is_refused_with_the_reason(tmp_path, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    sr = _route(tmp_path, monkeypatch, {"why": "This shot's set has no 3D room yet.", "set": ""})
    with pytest.raises(PlanError, match="no 3D room"):
        sr._shot_setup(Request(body={"project": "p", "shot": "S001-02", "action": "preview"}))


# ---- Blender ------------------------------------------------------------------------------------------------------------

def test_blender_renders_the_shot_with_and_without_its_figures(pd):
    import numpy as np
    from PIL import Image

    from local_runners import blender_room, blender_runner
    if blender_runner.find_blender_executable() is None:
        pytest.skip("Blender is not installed")
    res = {"shot_id": "S001-02", "set": SET, "figs": {"KID": _fig(0.5, 0.0, 1.2)}, "places": {"KID": {"kind": "character"}},
           "cam": {"pos": [0.5, -1.8, 1.0], "tgt": [0.5, 0.0, 0.8], "lens": 30.0, "label": "test"}}
    got = shot_setup.preview(pd, "p", res)
    shot = np.asarray(Image.open(got["preview"]).convert("RGB")).astype(int)
    red = (shot[..., 0] > 150) & (shot[..., 1] < 110) & (shot[..., 2] < 110)
    assert red.mean() > 0.02                                    # the figure's block, in its colour
    assert got["depth"].is_file() and got["facing"].is_file()
    assert (shot_setup.shot_folder(pd, "S001-02") / "plan_base.png").is_file()
    assert not (set3d.folder(pd, SET) / "shot.blend").exists()  # the room's own files are left alone
    del blender_room


# ---- the warnings and the checks -----------------------------------------------------------------------------------------

def test_a_wide_camera_aimed_at_someone_turns_to_them(pd):
    figs = {"KID": _fig(1.8, 1.5, 1.2)}
    plain = shot_setup.camera(pd, SET, {"base": "wide", "aim": "", "framing": "WS"}, figs)
    aimed = shot_setup.camera(pd, SET, {"base": "wide", "aim": "KID", "framing": "WS"}, figs)
    assert aimed["pos"] == pytest.approx(plain["pos"]) and aimed["lens"] == pytest.approx(plain["lens"])
    assert shot_setup.project(aimed, (1.8, 1.5, 0.6))[0] == pytest.approx(0.5, abs=1e-3) and "turned to KID" in aimed["label"]


def test_the_shot_lists_close_camera_does_not_cut_off_the_head(pd):
    fig = _fig(0.0, 0.5, 1.2, faces="front", pose="sit")
    for framing in ("CU", "MCU", "MS", "FS"):
        setup = {"base": "wide", "aim": "KID", "framing": framing}
        res = {"why": "", "camera": setup, "figs": {"KID": fig}, "places": {"KID": {"kind": "character"}},
               "cam": shot_setup.camera(pd, SET, setup, {"KID": fig})}
        assert shot_setup.frame_warnings(res) == [], framing


def _res(figs, framing="WS", aim=""):
    return {"why": "", "camera": {"framing": framing, "aim": aim}, "cam": {"pos": [0.0, -3.0, 1.0], "tgt": [0.0, 0.0, 1.0], "lens": 30.0},
            "figs": figs, "places": {n: {"kind": "character"} for n in figs}}


def test_someone_the_camera_cuts_off_is_warned():
    assert shot_setup.frame_warnings(_res({"KID": _fig(0.0, 0.0, 1.2)})) == []
    side = shot_setup.frame_warnings(_res({"KID": _fig(1.9, 0.0, 1.2)}))
    assert side[0]["kind"] == "frame" and "cut off at the right" in side[0]["text"]
    assert "outside the picture" in shot_setup.frame_warnings(_res({"KID": _fig(6.0, 0.0, 1.2)}))[0]["text"]
    assert "behind the camera" in shot_setup.frame_warnings(_res({"KID": _fig(0.0, -5.0, 1.2)}))[0]["text"]
    # a closer framing only needs the head: the body may go out at the bottom
    near = _res({"KID": _fig(0.0, -2.0, 1.2)}, framing="MCU", aim="KID")
    near["cam"] = {"pos": [0.0, -3.0, 1.08], "tgt": [0.0, -2.0, 1.08], "lens": 50.0}
    assert shot_setup.frame_warnings(near) == []
    assert shot_setup.blocking(None, near) == ""
    assert "KID" in shot_setup.blocking(None, _res({"KID": _fig(1.9, 0.0, 1.2)}))


def test_an_empty_3d_room_is_warned(pd):
    assert shot_setup.room_warnings(pd, SET) == []
    set3d.save(pd, "BEDROOM", {"room": LAYOUT["room"]})
    assert "no doors, windows or furniture" in shot_setup.room_warnings(pd, "BEDROOM")[0]["text"]
    set3d.save(pd, "HALL", {"room": LAYOUT["room"], "openings": LAYOUT["openings"]})
    assert "no furniture" in shot_setup.room_warnings(pd, "HALL")[0]["text"]


def test_a_picked_view_that_is_not_the_cameras_is_warned():
    res = {"views": {"KID": {"view": "three_quarter_left", "auto": "front", "user": True},
                     "MUM": {"view": "front", "auto": "front", "user": True}}}
    got = shot_setup.view_warnings(res)
    assert [w["name"] for w in got] == ["KID"] and "three-quarter (other side) picture" in got[0]["text"]


def test_the_count_check_finds_a_character_twice_and_an_extra_animal(monkeypatch):
    from studio_app import cast_check
    seen = [{"kind": "person", "what": "boy", "where": 30, "pose": "standing", "looks": "grey t-shirt"},
            {"kind": "animal", "what": "cat", "where": 28, "pose": "sitting", "looks": "light brown"},
            {"kind": "person", "what": "boy", "where": 64, "pose": "sitting", "looks": "brown t-shirt"},
            {"kind": "animal", "what": "dog", "where": 70, "pose": "sitting", "looks": "black"}]
    monkeypatch.setattr(shot_setup, "_listing", lambda *a: seen)
    monkeypatch.setattr(cast_check, "describe", lambda *a, **k: None)
    monkeypatch.setattr(cast_check, "expected", lambda pd, names: [{"name": "SAM", "kind": "person", "nouns": {"boy"}},
                                                                   {"name": "REX", "kind": "animal", "nouns": {"dog"}}])
    monkeypatch.setattr(shot_setup, "placed", lambda res: [{"name": "SAM", "role": "character", "x": 0.65},
                                                           {"name": "REX", "role": "character", "x": 0.72}])
    got = shot_setup.count_check(None, Path("k.png"), {"cast": ["SAM", "REX"], "figs": {}}, ("b", "m"))
    assert not got["passed"] and "SAM is in the picture twice" in got["why"] and "extra cat" in got["why"]
    assert got["remove"] == ["the boy standing at the left (grey t-shirt)", "the cat sitting at the left (light brown)"]
    monkeypatch.setattr(shot_setup, "_listing", lambda *a: [seen[2], seen[3]])
    assert shot_setup.count_check(None, Path("k.png"), {"cast": ["SAM", "REX"], "figs": {}}, ("b", "m"))["passed"]


def test_fix_takes_out_the_extras_and_never_moves_or_adds_anyone(monkeypatch):
    from studio_app import crowd_passes
    from studio_app import shot_setup_routes as sr
    checks = [{"check": "count", "passed": False, "remove": ["the cat sitting at the left (light brown)"]},
              {"check": "identity", "name": "SAM", "passed": False, "there": False, "why": "SAM is not at the spot"},
              {"check": "identity", "name": "REX", "passed": False, "there": True, "differs": "brown, not black",
               "why": "REX does not look like their picture"}]
    faults = sr.fix_faults(checks)
    assert faults == ["remove the cat sitting at the left (light brown)", "make REX look exactly as in image 2 (now: brown, not black)"]
    assert sr.fix_faults([checks[1]]) == []
    monkeypatch.setattr(crowd_passes, "what_of", lambda pd, n: {"SAM": "the boy", "REX": "the dog"}[n])
    text = crowd_passes.fix_prompt(None, ["SAM", "REX"], faults)
    assert "remove the cat sitting at the left (light brown), filling the space with the set behind it" in text
    assert "make the dog look exactly as in image 2" in text and "add " not in text


def test_the_guide_and_the_draw_wait_while_someone_is_cut_off(pd, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    res = {**_res({"KID": _fig(1.9, 0.0, 1.2)}), "set": SET, "scene": "S001", "cast": ["KID"], "views": {}}
    sr = _route(pd, monkeypatch, res)
    made = []
    monkeypatch.setattr(shot_setup, "make_guide", lambda *a, **k: made.append(1))
    monkeypatch.setattr(sr, "_draw", lambda *a: made.append(2))
    call = lambda **b: sr._shot_setup(Request(body=dict(project="p", shot="S001-02", **b)))     # noqa: E731
    for action in ("guide", "draw"):
        with pytest.raises(PlanError, match="cut off at the right"):
            call(action=action)
    call(action="guide", anyway=True)
    for _ in range(100):
        if not sr._busy("p", "S001-02"):
            break
        __import__("time").sleep(0.02)
    assert made == [1]


def test_the_draw_waits_while_another_tool_works_on_the_keyframe(pd, monkeypatch):
    import threading
    from studio_app import keyframe_busy
    from studio_app.api import Request
    from studio_app.common import PlanError
    sr = _route(pd, monkeypatch, {**_res({"KID": _fig(0.0, 0.0, 1.2)}), "set": SET, "scene": "S001", "cast": ["KID"], "views": {}})
    call = lambda **b: sr._shot_setup(Request(body=dict(project="p", shot="S001-02", **b)))     # noqa: E731
    held, go = threading.Event(), threading.Event()

    def other():
        with keyframe_busy.hold("p", "S001-02", "Render Angle"):
            held.set()
            go.wait(5)
    t = threading.Thread(target=other)
    t.start()
    held.wait(5)
    try:
        for action in ("draw", "fix", "check"):
            with pytest.raises(PlanError, match=r"being worked on \(Render Angle\)"):
                call(action=action)
    finally:
        go.set()
        t.join(5)


def test_checks_of_a_picture_that_was_replaced_are_not_shown(pd, monkeypatch):
    (pd / "keyframes").mkdir(exist_ok=True)
    png = pd / "keyframes" / "S001-02.png"
    png.write_bytes(b"first picture")
    looked = shot_setup._file_digest(png)
    shot_setup.update(pd, lambda d: d["shots"].setdefault("S001-02", {}).update(
        checks=[{"name": "KID", "check": "identity", "passed": True}], checks_for=looked))
    monkeypatch.setattr(shot_setup, "resolved", lambda *a, **k: {"why": "no room", "shot": {}, "scene": "S001", "set": "",
                                                                 "cast": [], "props": [], "model": "klein",
                                                                 "set_picture": {"id": "", "label": "", "by": "", "options": []}})
    monkeypatch.setattr(shot_setup, "compiled", lambda *a, **k: {"pictures": []})
    monkeypatch.setattr(shot_setup, "_with_urls", lambda slug, pd_, comp: comp)
    monkeypatch.setattr(shot_setup, "_url", lambda slug, pd_, p: "u")
    kf = shot_setup.state(pd, "p", "S001-02")["keyframe"]
    assert kf["checks"] and not kf["changed"]
    png.write_bytes(b"a picture another tool made")
    kf = shot_setup.state(pd, "p", "S001-02")["keyframe"]
    assert kf["checks"] == [] and kf["changed"]


def test_a_person_listed_as_a_toy_is_counted_as_a_person(monkeypatch):
    from studio_app import cast_check
    seen = [{"kind": "toy", "what": "boy", "where": 40, "pose": "standing", "looks": "brown t-shirt"},
            {"kind": "person", "what": "boy", "where": 60, "pose": "lying", "looks": "blue jeans"}]
    monkeypatch.setattr(shot_setup, "_listing", lambda *a: [dict(f) for f in seen])
    monkeypatch.setattr(cast_check, "describe", lambda *a, **k: None)
    monkeypatch.setattr(cast_check, "expected", lambda pd, names: [{"name": "SAM", "kind": "person", "nouns": {"boy"}}])
    monkeypatch.setattr(shot_setup, "placed", lambda res: [{"name": "SAM", "role": "character", "x": 0.4}])
    got = shot_setup.count_check(None, Path("k.png"), {"cast": ["SAM"], "figs": {}}, ("b", "m"))
    assert "SAM is in the picture twice" in got["why"] and got["remove"] == ["the boy lying at the middle (blue jeans)"]
    # a toy that is not named as a person stays a toy; when the cast has nobody of that kind it is extra
    monkeypatch.setattr(shot_setup, "_listing", lambda *a: [{"kind": "toy", "what": "teddy bear", "where": 80, "pose": "", "looks": ""},
                                                            dict(seen[1])])
    got = shot_setup.count_check(None, Path("k.png"), {"cast": ["SAM"], "figs": {}}, ("b", "m"))
    assert "1 toy is in the picture but none should be" in got["why"]


# ---- pose pictures -------------------------------------------------------------------------------------------------------

def _front(pd, name="sam"):
    from PIL import Image
    t = pd / "assets" / "turnarounds"
    t.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (300, 900), (200, 30, 30)).save(t / f"{name}_front.png")


def test_the_pose_a_place_needs():
    assert shot_setup.pose_key({"pose": "stand"}) == ""
    assert shot_setup.pose_key({"pose": "sit"}) == "sit_floor" and shot_setup.pose_key({"pose": "sit", "on": "sofa"}) == "sit_chair"
    assert shot_setup.pose_key({"pose": "lie_side"}) == "lie_side"
    assert shot_setup.pose_key({"pose": "lie"}) == "lie_back"                 # saved before lying was split


def test_a_pose_picture_is_drawn_checked_and_used_only_once_kept(pd, monkeypatch):
    from PIL import Image
    from studio_app import crowd_passes
    _front(pd)
    drawn = []

    def fake_edit(base, refs, text, out, seed):
        drawn.append((Image.open(base).size, refs[0].name, text, Image.open(base).convert("RGB").getpixel((512, 512))))
        Image.new("RGB", Image.open(base).size, (30, 200, 30)).save(out)
    monkeypatch.setattr(crowd_passes, "edit_ready", lambda m: True)
    monkeypatch.setattr(crowd_passes, "qwen_edit", fake_edit)
    monkeypatch.setattr(shot_setup, "_pose_check", lambda png, front, words: {"ran": True, "passed": True, "why": ""})
    rec = shot_setup.make_pose(pd, "SAM", "sit_floor")
    assert drawn[0][0] == (1024, 1024) and drawn[0][1] == "sam_front.png" and "sitting cross-legged on the floor" in drawn[0][2]
    assert drawn[0][3] == (200, 30, 30)                          # the character itself is in image 1, not an empty backdrop
    assert rec["check"]["passed"] and rec["kept"] is None
    assert not list((pd / "assets" / "turnarounds" / "poses").glob("*.canvas.png"))
    doc = shot_setup.load(pd)
    assert shot_setup.pose_picture(pd, doc, "SAM", "sit_floor") is None          # not kept yet: not used
    res = {"cast": ["SAM"], "places": {"SAM": {"kind": "character", "pose": "sit"}}, "views": {}}
    assert shot_setup.pose_warnings(pd, res)[0]["pose"] == "sit_floor"
    shot_setup.keep_pose(pd, "SAM", "sit_floor")
    assert shot_setup.pose_picture(pd, shot_setup.load(pd), "SAM", "sit_floor").name == "sam_outfit1_sit_floor.png"
    assert shot_setup.pose_warnings(pd, res) == []
    # drawn again: the new picture is not the kept one until it is kept
    shot_setup.make_pose(pd, "SAM", "sit_floor", seed=1)
    Image.new("RGB", (1024, 1024), (1, 2, 3)).save(pd / "assets" / "turnarounds" / "poses" / "sam_outfit1_sit_floor.png")
    assert shot_setup.pose_picture(pd, shot_setup.load(pd), "SAM", "sit_floor") is None
    # lying: a wide picture; Studio on its own keeps one that passed its check
    rec = shot_setup.make_pose(pd, "SAM", "lie_side", keep_if_passed=True)
    assert drawn[-1][0] == (1344, 768) and rec["kept"]
    with pytest.raises(ValueError, match="no Step 12 front picture"):
        shot_setup.make_pose(pd, "NOBODY", "lie_back")
    # a draw that fails its check is drawn again, up to three times
    results = iter([False, False, True])
    monkeypatch.setattr(shot_setup, "_pose_check", lambda png, front, words: {"ran": True, "passed": next(results), "why": "x"})
    n = len(drawn)
    rec = shot_setup.make_pose(pd, "SAM", "sit_chair")
    assert len(drawn) - n == 3 and rec["check"]["passed"] and rec["check"]["tries"] == 3
    monkeypatch.setattr(shot_setup, "_pose_check", lambda png, front, words: {"ran": True, "passed": False, "why": "x"})
    n = len(drawn)
    assert not shot_setup.make_pose(pd, "SAM", "sit_chair")["check"]["passed"] and len(drawn) - n == 3


def test_the_guide_pastes_a_kept_pose_picture_whole_from_the_floor(pd, monkeypatch):
    from PIL import Image
    from studio_app import size_guide
    _front(pd)
    poses = pd / "assets" / "turnarounds" / "poses"
    poses.mkdir(parents=True)
    Image.new("RGB", (1024, 1024), (9, 9, 9)).save(poses / "sam_outfit1_sit_floor.png")
    shot_setup.keep_pose(pd, "SAM", "sit_floor")
    fig = _fig(0.0, 0.0, 1.2, pose="sit")
    res = {"shot_id": "S001-01", "set": SET, "cast": ["SAM"], "figs": {"SAM": fig}, "views": {},
           "places": {"SAM": {"kind": "character", "pose": "sit"}},
           "cam": {"pos": [0.0, -3.0, 1.0], "tgt": [0.0, 0.0, 0.5], "lens": 30.0}}
    got = {}
    monkeypatch.setattr(shot_setup, "fresh", lambda *a: True)
    monkeypatch.setattr(shot_setup, "_mark", lambda *a, **k: None)
    monkeypatch.setattr(size_guide, "_cut", lambda pd_, png: png)
    monkeypatch.setattr(size_guide, "compose", lambda plate, figs, scale, out: got.setdefault("figs", figs) and {"figures": []})
    shot_setup.make_guide(pd, "p", res)
    f = got["figs"][0]
    assert f["picture"].name == "sam_outfit1_sit_floor.png" and f["pose"] == "stand"
    top = shot_setup.project(res["cam"], (0.0, 0.0, 1.2 * shot_setup.SEATED))[1]
    bottom = shot_setup.project(res["cam"], (0.0, 0.0, 0.0))[1]
    assert f["y"] == pytest.approx(bottom) and f["share"] == pytest.approx(bottom - top)


def test_the_route_makes_and_keeps_a_pose_picture(pd, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    res = {**_res({"SAM": _fig(0.0, 0.0, 1.2, pose="sit")}), "set": SET, "scene": "S001", "cast": ["SAM"], "views": {}}
    res["places"]["SAM"]["pose"] = "sit"
    sr = _route(pd, monkeypatch, res)
    made = []
    monkeypatch.setattr(shot_setup, "make_pose", lambda pd_, name, key, outfit: made.append((name, key)))
    call = lambda **b: sr._shot_setup(Request(body=dict(project="p", shot="S001-02", **b)))     # noqa: E731
    call(action="pose_make", name="SAM")
    for _ in range(100):
        if not sr._busy("p", "S001-02"):
            break
        __import__("time").sleep(0.02)
    assert made == [("SAM", "sit_floor")]
    with pytest.raises(PlanError, match="no sitting on the floor picture yet"):
        call(action="pose_keep", name="SAM")
    with pytest.raises(PlanError, match="not in this shot"):
        call(action="pose_make", name="MUM")


def test_bending_crouching_and_an_animal_eating_are_guessed_from_the_shot_list(pd, monkeypatch):
    monkeypatch.setattr(shot_setup, "_is_animal", lambda pd_, name: name == "REX")
    g = lambda name, text: shot_setup.guess_places(pd, SET, [(name, "character")], [text])[name]["pose"]   # noqa: E731
    assert g("KID", "KID bends over to pick up the ball.") == "bend"
    assert g("KID", "KID crouches by the coffee table.") == "crouch"
    assert g("KID", "KID squats down, then kneels.") == "sit"                    # kneeling is still sitting
    assert g("REX", "REX eats from his bowl.") == "head_down"
    assert g("REX", "REX sniffs the rug.") == "head_down"
    assert g("REX", "REX crouches, ready to pounce.") == "sit"                  # an animal crouching is drawn sitting
    assert g("KID", "KID eats a sandwich.") == "stand"                          # a person eating keeps the head up


def test_each_kind_gets_only_its_own_poses(pd):
    room = set3d.room_of(pd, SET)["room"]
    pieces = shot_setup.furniture(pd, SET)
    at = {"from_left": "1 m", "from_back": "1 m"}
    assert shot_setup.validate_place({**at, "pose": "bend"}, room, "KID", pieces, False)["pose"] == "bend"
    assert shot_setup.validate_place({**at, "pose": "head_down"}, room, "REX", pieces, True)["pose"] == "head_down"
    with pytest.raises(ValueError, match="head down is for animals"):
        shot_setup.validate_place({**at, "pose": "head_down"}, room, "KID", pieces, False)
    with pytest.raises(ValueError, match="is an animal"):
        shot_setup.validate_place({**at, "pose": "crouch"}, room, "REX", pieces, True)


def test_a_bent_or_crouching_figure_is_lower_and_needs_its_own_picture(pd):
    for pose, share in (("bend", shot_setup.BENT), ("crouch", shot_setup.CROUCHED), ("head_down", shot_setup.HEAD_DOWN)):
        f = shot_setup.figure_points(pd, SET, "box", "prop", {"from_left": 1.0, "from_back": 1.0, "pose": pose})
        assert f["shown_h"] == pytest.approx(f["h"] * share)
        assert shot_setup.pose_key({"pose": pose}) == pose
        res = {"cast": ["KID"], "places": {"KID": {"kind": "character", "pose": pose}}, "views": {}}
        assert shot_setup.pose_warnings(pd, res)[0]["text"].startswith(f"KID is {shot_setup.POSE_PICS[pose]} but")


def test_bending_is_drawn_side_on_and_a_person_is_never_drawn_head_down(pd, monkeypatch):
    from PIL import Image
    from studio_app import crowd_passes
    _front(pd)
    drawn = []
    monkeypatch.setattr(crowd_passes, "edit_ready", lambda m: True)
    monkeypatch.setattr(crowd_passes, "qwen_edit", lambda base, refs, text, out, seed: (
        drawn.append((Image.open(base).size, text)), Image.new("RGB", (8, 8)).save(out)))
    monkeypatch.setattr(shot_setup, "_pose_check", lambda png, front, words: {"ran": True, "passed": True, "why": ""})
    shot_setup.make_pose(pd, "SAM", "bend")
    assert drawn[-1][0] == (1344, 768) and "bending forward at the waist" in drawn[-1][1]
    shot_setup.make_pose(pd, "SAM", "crouch")
    assert drawn[-1][0] == (1024, 1024) and "knees deeply bent" in drawn[-1][1]
    with pytest.raises(ValueError, match="a person is not drawn eating with the head down"):
        shot_setup.make_pose(pd, "SAM", "head_down")


def test_the_guide_cuts_a_standing_picture_to_the_poses_height_when_it_has_none(tmp_path):
    from PIL import Image
    from studio_app import size_guide
    plate = tmp_path / "plate.png"
    Image.new("RGB", (400, 400), (90, 90, 90)).save(plate)
    fig = tmp_path / "fig.png"
    Image.new("RGBA", (50, 200), (200, 0, 0, 255)).save(fig)
    for pose, keep in (("stand", 1.0), ("bend", 0.75), ("crouch", 0.6), ("head_down", 0.8)):
        got = size_guide.compose(plate, [{"name": "A", "picture": fig, "height_m": 1.0, "x": 0.5, "y": 0.9, "share": 0.5,
                                          "pose": pose}], {}, tmp_path / f"{pose}.png")
        top, bottom = got["figures"][0]["box"][1], got["figures"][0]["box"][3]
        assert bottom - top == pytest.approx(0.5 * keep, abs=0.01)


def test_the_keyframe_prompt_says_how_the_shots_lens_draws():
    fig = {"KID": _fig(0.0, 0.0, 1.2)}
    res = lambda lens, framing="WS", pos=(0.0, -3.0, 1.2), aim="KID": {"figs": fig, "camera": {"framing": framing, "aim": aim},  # noqa: E731
                                                                       "cam": {"pos": list(pos), "lens": lens}}
    assert shot_setup.lens_phrase(res(18)) == ("Shot on a 18 mm ultra-wide-angle lens: strongly stretched perspective, near "
                                               "things look much bigger than far ones; everything in sharp focus from front to back.")
    assert "24 mm wide-angle lens" in shot_setup.lens_phrase(res(24))
    assert "35 mm lens: natural perspective" in shot_setup.lens_phrase(res(35))
    assert "50 mm standard lens: little distortion" in shot_setup.lens_phrase(res(50)) and "sharp focus" in shot_setup.lens_phrase(res(50))
    assert "softly out of focus" in shot_setup.lens_phrase(res(50, pos=(0.0, -1.5, 1.2)))       # near and long
    assert "softly out of focus" in shot_setup.lens_phrase(res(28, "CU"))                          # a close-up
    assert "85 mm telephoto lens" in shot_setup.lens_phrase(res(85))
    assert shot_setup.lens_phrase({"cam": {}}) == ""
    full = {"cast": [], "moments": {}, "places": {}, "views": {}, **res(24)}
    assert shot_setup.changes_for(full)["lens"].startswith("Shot on a 24 mm")
    src = shot_setup.sources("Shot on a 24 mm wide-angle lens: deep perspective.", {**full, "moments": {}, "places": {}})
    assert src[0]["source"] == "3D camera (its lens)"


def test_lying_on_the_side_the_back_or_the_stomach():
    """2027-01-01: lying is on the side, the back or the stomach; each has its own height, guess words and pose picture."""
    lie = shot_setup._lie_of
    assert lie("sam lies on his back, face up", False) == "lie_back" and lie("rex sleeps belly up", True) == "lie_back"
    assert lie("sam lies on his stomach reading", False) == "lie_front" and lie("she lies face down", False) == "lie_front"
    assert lie("rex lies on his side by the fire", True) == "lie_side" and lie("the cat is curled up", True) == "lie_side"
    assert lie("sam lies on the rug", False) == "lie_back" and lie("rex lies on the rug", True) == "lie_front"   # as before
    for poses in (shot_setup.PERSON_POSES, shot_setup.ANIMAL_POSES):
        assert set(shot_setup.LIE_POSES) <= set(poses) and "lie" not in poses
    # how much of the standing height shows: a person flat, an animal on its belly with its head up
    assert shot_setup.pose_height("lie_back") == 0.15 and shot_setup.pose_height("lie_side") == 0.25
    assert shot_setup.pose_height("lie_front", animal=True) == 0.55 and shot_setup.pose_height("lie_side", animal=True) == 0.35
    assert shot_setup.norm_pose("lie") == "lie_back" and shot_setup.norm_pose("lie", animal=True) == "lie_front"
    assert shot_setup.norm_pose("sit") == "sit"
    # a place saved with the old "lie" is still accepted, as the pose it was drawn in
    room = {"w": 4.0, "d": 4.0}
    assert shot_setup.validate_place({"from_left": 1, "from_back": 1, "pose": "lie"}, room, "SAM", [], animal=False)["pose"] == "lie_back"
    assert shot_setup.validate_place({"from_left": 1, "from_back": 1, "pose": "lie"}, room, "REX", [], animal=True)["pose"] == "lie_front"
    # each way of lying has its own words and drawing, for people and animals
    for key in shot_setup.LIE_POSES:
        assert key in shot_setup.POSE_PICS and key in shot_setup._WIDE_POSES
        assert ("person", key) in shot_setup._POSE_DRAW and ("animal", key) in shot_setup._POSE_DRAW
    assert "stomach" in shot_setup._POSE_DRAW[("person", "lie_front")] and "belly up" in shot_setup._POSE_DRAW[("animal", "lie_back")]
    # a person lying down is as long on the floor as they are tall; an animal keeps its own length
    person = {"pose": "lie_back", "size": {"w": 0.4, "d": 0.25, "h": 1.2}}
    dog = {"pose": "lie_side", "size": {"w": 0.3, "d": 0.8, "h": 0.6, "animal": True}}
    assert shot_setup._footprint(person) == (0.4, 1.2) and shot_setup._footprint(dog) == (0.3, 0.8)
    js = (Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "shot_setup.js").read_text(encoding="utf-8")
    assert 'lie_side: "Lying on the side"' in js and 'lie_front: "Lying on the stomach"' in js


def test_a_lying_picture_made_before_the_split_is_still_used(pd, monkeypatch):
    """A pose picture kept as "lie" before lying was split is the person on the back (an animal on its belly): it is
    still found for that pose, not for the other two, until that pose is drawn again."""
    from PIL import Image
    d = pd / "assets" / "turnarounds" / "poses"
    d.mkdir(parents=True, exist_ok=True)
    old = d / "sam_outfit1_lie.png"
    Image.new("RGB", (64, 32), (9, 9, 9)).save(old)
    shot_setup.update(pd, lambda doc: doc.setdefault("poses", {}).setdefault("SAM", {}).update(
        {"_outfit1:lie": {"file": old.name, "kept": shot_setup._file_digest(old)}}))
    monkeypatch.setattr(shot_setup, "_is_animal", lambda pd_, name: False)
    doc = shot_setup.load(pd)
    assert shot_setup.pose_picture(pd, doc, "SAM", "lie_back") == old
    assert shot_setup.pose_picture(pd, doc, "SAM", "lie_side") is None and shot_setup.pose_picture(pd, doc, "SAM", "lie_front") is None
    monkeypatch.setattr(shot_setup, "_is_animal", lambda pd_, name: True)
    assert shot_setup.pose_picture(pd, doc, "SAM", "lie_front") == old and shot_setup.pose_picture(pd, doc, "SAM", "lie_back") is None
    # drawn again on the back: the new picture is the one used once kept, the old one is left alone
    monkeypatch.setattr(shot_setup, "_is_animal", lambda pd_, name: False)
    new = d / "sam_outfit1_lie_back.png"
    Image.new("RGB", (64, 32), (1, 1, 1)).save(new)
    assert shot_setup.pose_picture(pd, shot_setup.load(pd), "SAM", "lie_back") is None
    shot_setup.keep_pose(pd, "SAM", "lie_back")
    assert shot_setup.pose_picture(pd, shot_setup.load(pd), "SAM", "lie_back") == new and old.is_file()


def test_the_kitchen_helpers_have_a_chair_to_sit_on():
    """2027-01-01: the Kitchen helpers have a chair, at a chair's standard size, and a character sits on its seat."""
    chair = next(h for h in shot_setup.set3d.HELPERS["Kitchen"] if h["name"] == "kitchen chair")
    assert (chair["w"], chair["d"], chair["h"]) == (0.45, 0.50, 0.90)
    assert shot_setup._seat({"name": "kitchen chair", "top": 0.90}) == shot_setup.SEATS["chair"]


def test_the_living_room_helpers_have_a_cabinet_and_a_buffet():
    """2027-01-01: the Living room helpers have a cabinet, a buffet and a foot stool at their standard sizes."""
    got = {h["name"]: (h["w"], h["d"], h["h"]) for h in shot_setup.set3d.HELPERS["Living room"]}
    assert got["living room cabinet"] == (1.00, 0.40, 1.80) and got["living room buffet"] == (1.60, 0.45, 0.85)
    assert got["living room foot stool"] == (0.45, 0.35, 0.40)
    assert shot_setup._seat({"name": "living room foot stool", "top": 0.40}) == 0.40      # sat on its top


def test_a_closet_bench_and_a_shower_stool_to_sit_on():
    """2027-01-01: the Bedroom helpers have a closet bench, the Bathroom ones a shower stool; a character sits on each."""
    H = shot_setup.set3d.HELPERS
    bench = next(h for h in H["Bedroom"] if h["name"] == "closet bench")
    stool = next(h for h in H["Bathroom"] if h["name"] == "shower stool")
    assert (bench["w"], bench["d"], bench["h"]) == (1.00, 0.40, 0.45) and (stool["w"], stool["d"], stool["h"]) == (0.35, 0.35, 0.45)
    assert shot_setup._seat({"name": "closet bench", "top": 0.45}) == shot_setup.SEATS["bench"]
    assert shot_setup._seat({"name": "shower stool", "top": 0.45}) == 0.45                  # sat on its top


def test_a_towel_rack_on_the_wall_and_a_fireplace():
    """2027-01-01: the Bathroom helpers have a towel rack on the wall (its bottom 1.00 above the floor), the Living room
    ones a fireplace."""
    H = shot_setup.set3d.HELPERS
    rack = next(h for h in H["Bathroom"] if h["name"] == "bathroom towel rack")
    fire = next(h for h in H["Living room"] if h["name"] == "living room fireplace")
    assert (rack["w"], rack["d"], rack["h"], rack["above"]) == (0.60, 0.15, 0.50, 1.00)
    assert (fire["w"], fire["d"], fire["h"]) == (1.50, 0.40, 1.20) and "above" not in fire
