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
    for f in ("kid_front.png", "kid_outfit1_three_quarter.png", "kid_outfit1_back.png"):
        (t / f).write_bytes(b"x" * 200)
    assert shot_setup.view_picture(tmp_path, "KID", "front", "_outfit1") is None      # not the other clothes' front
    assert shot_setup.view_picture(tmp_path, "KID", "back", "_outfit1").name == "kid_outfit1_back.png"
    assert shot_setup.view_picture(tmp_path, "KID", "front", "").name == "kid_front.png"
    assert shot_setup._outfit_tag(t / "kid_outfit1_back_three_quarter.png", "KID") == "_outfit1"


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
