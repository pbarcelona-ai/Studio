"""Step 13's 3D set matched to the set's picture and drawn in its look (set3d_finish.py, the Room layout's routes)."""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import set3d  # noqa: E402
import set3d_finish as F  # noqa: E402

SET = "INT. KITCHEN - DAY"
ROOM = {"room": {"w": "6 m", "d": "5 m", "h": "2.8 m"},
        "openings": [{"kind": "window", "wall": "right", "from_left": "0.6 m", "width": "1.2 m", "height": "1.3 m"}],
        "items": [{"name": "the island", "from_left": "1.6 m", "from_back": "2 m", "size": {"w": "2.6 m", "d": "1 m", "h": "0.92 m"}},
                  {"name": "the fridge", "kind": "machine", "from_left": "4.6 m", "from_back": "0",
                   "size": {"w": "0.9 m", "d": "0.7 m", "h": "2 m"}}]}
SIZE = (1792, 1024)
CAM = ([-2.0, -2.0, 1.6], [1.2, 2.5, 0.9], 24.0)          # Blender: position, what it looks at, lens over a 36 mm sensor


@pytest.fixture(autouse=True)
def _no_web(monkeypatch):
    monkeypatch.setenv("STUDIO_SIZE_LOOKUP", "0")


def _picture(pd: Path, colour=(120, 110, 100)) -> Path:
    from PIL import Image
    from studio_app import routes_post
    p = pd / "assets" / "sets" / f"{routes_post._safe_set_slug(SET)}.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", SIZE, colour).save(p)
    return p


def _clicks(known, cam=CAM, size=SIZE):
    """Where a camera sees each known point: the clicks a careful user would make."""
    pos, tgt, lens = (np.array(cam[0]), np.array(cam[1]), cam[2])
    z = (tgt - pos) / np.linalg.norm(tgt - pos)
    x = np.cross(z, [0, 0, 1])
    x /= np.linalg.norm(x)
    r = np.vstack([x, np.cross(z, x), z])
    f = lens / 36 * size[0]
    out = []
    for k, (_w, xyz) in known.items():
        c = r @ (np.array(xyz) - pos)
        if c[2] > 0:
            u, v = f * c[0] / c[2] + size[0] / 2, f * c[1] / c[2] + size[1] / 2
            if 20 < u < size[0] - 20 and 20 < v < size[1] - 20:
                out.append({"corner": k, "x": u / size[0], "y": v / size[1]})
    return out


def test_the_points_to_click_are_where_the_layout_puts_them(tmp_path):
    set3d.save(tmp_path, SET, ROOM)
    known = F.points(tmp_path, SET)
    assert known["back_left_floor"][1] == (-3.0, 2.5, 0.0) and known["front_right_ceiling"][1] == (3.0, -2.5, 2.8)
    island = {k: v for k, v in known.items() if "the island" in v[0]}
    assert island and {v[1] for v in island.values()} >= {(-1.4, 0.5, 0.92), (1.2, -0.5, 0.92), (-1.4, -0.5, 0.0)}
    window = {v[0]: v[1] for v in known.values() if v[0].startswith("Window")}
    # the right wall's left end, seen from inside facing it, is at its back: 0.6 m from there, 0.9 m (sill) up
    assert window["Window 1 on the right wall: bottom left corner (facing that wall)"] == (3.0, 1.9, 0.9)
    assert F.points(tmp_path, "no such set") == {}


def test_the_camera_is_found_from_the_clicks(tmp_path):
    set3d.save(tmp_path, SET, ROOM)
    known = F.points(tmp_path, SET)
    clicks = _clicks(known)
    assert len(clicks) >= 6
    room = set3d.load(tmp_path, SET)["room"]
    got = F.solve(known, clicks[:5], SIZE, room)
    assert got["pos"] == pytest.approx(CAM[0], abs=0.01) and got["lens"] == pytest.approx(CAM[2], abs=0.05)
    assert got["error_px"] < 1.0
    fwd = -np.array(got["rot_matrix"])[:, 2]                     # it looks where the camera looked
    want = np.array(CAM[1]) - np.array(CAM[0])
    assert fwd @ (want / np.linalg.norm(want)) == pytest.approx(1.0, abs=1e-4)


def test_clicks_that_cannot_be_one_camera_are_refused(tmp_path):
    set3d.save(tmp_path, SET, ROOM)
    known = F.points(tmp_path, SET)
    room = set3d.load(tmp_path, SET)["room"]
    clicks = _clicks(known)[:5]
    with pytest.raises(ValueError, match="at least 4"):
        F.solve(known, clicks[:3], SIZE, room)
    with pytest.raises(ValueError, match="not in this set"):
        F.solve(known, clicks[:4] + [{"corner": "it99_top_back_left", "x": 0.5, "y": 0.5}], SIZE, room)
    mixed = [dict(c) for c in clicks]
    mixed[0]["corner"], mixed[3]["corner"] = mixed[3]["corner"], mixed[0]["corner"]
    with pytest.raises(ValueError, match="check which point"):
        F.solve(known, mixed, SIZE, room)
    row = [{"corner": k, "x": 0.1 * i, "y": 0.5} for i, k in enumerate(("back_left_floor", "back_right_floor"), 1)]
    with pytest.raises(ValueError):
        F.solve(known, row + [{"corner": "back_left_floor", "x": 0.3, "y": 0.5}], SIZE, room)
    with pytest.raises(ValueError, match="outside"):
        F.solve(known, clicks[:4] + [{"corner": "front_left_floor", "x": 1.4, "y": 0.5}], SIZE, room)


def test_the_fit_is_kept_until_the_picture_or_the_layout_changes(tmp_path):
    set3d.save(tmp_path, SET, ROOM)
    with pytest.raises(ValueError, match="no picture"):
        F.save_fit(tmp_path, SET, [])
    pic = _picture(tmp_path)
    clicks = _clicks(F.points(tmp_path, SET))[:6]
    fit = F.save_fit(tmp_path, SET, clicks)
    assert fit["camera"]["lens"] == pytest.approx(24.0, abs=0.05) and F.fit_ok(tmp_path, SET)
    assert json.loads((set3d.folder(tmp_path, SET) / F.FIT).read_text())["picture"] == pic.name
    used_item = any(c["corner"].startswith("it") for c in clicks)
    moved = json.loads(json.dumps(ROOM))
    moved["items"][1]["from_left"] = "4.5 m"                      # the fridge moves
    set3d.save(tmp_path, SET, moved)
    assert bool(F.fit_ok(tmp_path, SET)) is not used_item
    set3d.save(tmp_path, SET, ROOM)
    assert F.fit_ok(tmp_path, SET)
    _picture(tmp_path, colour=(10, 20, 30))                       # a new picture of the set
    assert not F.fit_ok(tmp_path, SET)
    st = F.state(tmp_path, "p", SET)
    assert st["fit"]["stale"] and st["picture"] and len(st["points"]) == len(F.points(tmp_path, SET))
    F.clear_fit(tmp_path, SET)
    assert F.state(tmp_path, "p", SET)["fit"] == {}


def test_the_moves_from_the_fitted_camera_stay_in_the_room(tmp_path):
    set3d.save(tmp_path, SET, ROOM)
    _picture(tmp_path)
    F.save_fit(tmp_path, SET, _clicks(F.points(tmp_path, SET))[:6])
    cams = F.cameras(tmp_path, SET)
    assert {"wide", "reverse", "corner", "ots", "top_down", "fit_left", "fit_right", "fit_closer"} <= set(cams)
    pos = np.array(CAM[0])
    look = np.array(CAM[1]) - pos
    right = np.cross(look, [0, 0, 1])                            # the camera's right, seen from above
    assert (np.array(cams["fit_left"]["pos"]) - pos) @ right < 0 < (np.array(cams["fit_right"]["pos"]) - pos) @ right
    assert (np.array(cams["fit_closer"]["pos"]) - pos) @ look > 0
    for k in ("fit_left", "fit_right", "fit_closer"):
        x, y, z = cams[k]["pos"]
        assert abs(x) < 3.0 and abs(y) < 2.5 and 0 < z < 2.8


def test_the_views_are_drawn_from_the_guides_and_listed_on_the_card(tmp_path, monkeypatch):
    from PIL import Image
    from local_runners import blender_room
    from studio_app import routes_post
    set3d.save(tmp_path, SET, ROOM)
    with pytest.raises(ValueError, match="no picture"):
        F.finish(tmp_path, "p", SET, draw=lambda *a: None)
    look = _picture(tmp_path)

    def fake_build(pd, slug, name, cams=(), **kw):                # Blender's guides, without Blender
        for c in cams:
            for k in ("out", "depth_out", "facing_out"):
                if c.get(k):
                    im = Image.new("RGB", tuple(c["size"]), (40, 40, 40))
                    im.paste((200, 200, 200), (100, 100, 300, 300))
                    im.save(c[k])
    monkeypatch.setattr(blender_room, "build", fake_build)
    asked, said = [], []

    def fake_draw(base, refs, prompt, out, seed):
        asked.append((Path(base).name, [Path(r).name for r in refs], prompt))
        Image.new("RGB", (64, 36), (1, 2, 3)).save(out)
    done = F.finish(tmp_path, "p", SET, ["wide", "corner", "nowhere"], progress=said.append, draw=fake_draw)
    assert [d["key"] for d in done] == ["wide", "corner"]
    assert asked[0][0] == "wide_lines.png" and asked[0][1] == ["wide_depth.png", look.name] and "image 3" in asked[0][2]
    assert any("Drawing view 2 of 2" in s for s in said)
    views = {v["id"]: v for v in routes_post._load_sets_views_doc(tmp_path)["sets"][SET.lower()]["views"]}
    assert views["blender_wide"]["converted_image"].endswith("_wide_drawn.png") and views["blender_wide"]["ref_image"].endswith("_wide.png")
    assert (tmp_path / views["blender_corner"]["converted_image"]).is_file()
    drawn = F.state(tmp_path, "p", SET)["drawn"]
    assert {d["id"] for d in drawn} == {"blender_wide", "blender_corner"} and not any(d["old"] for d in drawn)
    _picture(tmp_path, colour=(9, 9, 9))
    assert all(d["old"] for d in F.state(tmp_path, "p", SET)["drawn"])


def test_the_route_fits_the_camera_and_draws_in_the_background(tmp_path, monkeypatch):
    from studio_app import set3d_routes as sr
    from studio_app.api import Request
    from studio_app.common import PlanError
    monkeypatch.setattr(sr, "_pd", lambda _s: tmp_path)
    sr._WORK.clear()
    call = lambda **b: sr._set3d(Request(body=dict(project="p", name=SET, **b)))     # noqa: E731
    call(action="save", **ROOM)
    with pytest.raises(PlanError, match="no picture"):
        call(action="finish")
    _picture(tmp_path)
    assert call()["match"]["points"]
    with pytest.raises(PlanError, match="at least 4"):
        call(action="fit", points=[])
    gate = threading.Event()
    monkeypatch.setattr(F, "check", lambda pd, slug, name: gate.wait(5))
    got = call(action="fit", points=_clicks(F.points(tmp_path, SET))[:6])
    assert got["working"] and got["work_what"] == "fit" and got["match"]["fit"]["camera"]["lens"] == pytest.approx(24.0, abs=0.05)
    gate.set()
    for _ in range(100):
        if not call()["working"]:
            break
        threading.Event().wait(0.05)

    def slow(pd, slug, name, keys, progress):
        progress("Drawing view 1 of 8: Wide Establishing")
        gate2.wait(5)
        raise RuntimeError("ComfyUI with Qwen-Image-Edit 2509 is not running")
    gate2 = threading.Event()
    monkeypatch.setattr(F, "finish", slow)
    call(action="finish")
    assert call()["work_now"].startswith("Drawing view 1")
    with pytest.raises(PlanError, match="wait"):                 # the camera is not changed under the drawing
        call(action="fit", points=_clicks(F.points(tmp_path, SET))[:5])
    gate2.set()
    for _ in range(100):
        if not call()["working"]:
            break
        threading.Event().wait(0.05)
    assert "not running" in call()["work_error"]
    with pytest.raises(PlanError):
        call(action="finish", keys="wide")
    assert call(action="fit_clear")["match"]["fit"] == {}


def test_blender_draws_the_guides_from_a_fitted_camera(tmp_path):
    """The edges of the 3D room, seen from the camera fitted to a picture taken by that camera, lie on the picture's."""
    import cv2
    from local_runners import blender_room, blender_runner
    from studio_app import routes_post
    if blender_runner.find_blender_executable() is None:
        pytest.skip("Blender is not installed")
    set3d.save(tmp_path, SET, ROOM)
    pic = tmp_path / "assets" / "sets" / f"{routes_post._safe_set_slug(SET)}.png"
    pic.parent.mkdir(parents=True, exist_ok=True)
    blender_room.build(tmp_path, "p", SET, [{"pos": CAM[0], "tgt": CAM[1], "lens": CAM[2], "size": list(SIZE), "out": str(pic),
                                             "depth_out": str(tmp_path / "d.png"), "facing_out": str(tmp_path / "f.png")}])
    d = cv2.imread(str(tmp_path / "d.png"), cv2.IMREAD_GRAYSCALE)
    assert d.shape == (SIZE[1], SIZE[0]) and d.max() > 200 > d.min()          # near white, far dark
    F.save_fit(tmp_path, SET, _clicks(F.points(tmp_path, SET))[:6])
    chk = F.check(tmp_path, "p", SET)
    got = cv2.imread(str(chk))
    red = (got[:, :, 2] > 200) & (got[:, :, 1] < 80)
    ours = F.set3d.folder(tmp_path, SET) / "guides" / "own_lines.png"
    F.lines(tmp_path / "f.png", tmp_path / "d.png", ours)
    truth = cv2.dilate(cv2.imread(str(ours), cv2.IMREAD_GRAYSCALE), np.ones((7, 7), np.uint8)) > 0
    assert red.sum() > 2000 and (red & truth).sum() / red.sum() > 0.97      # the fitted edges lie on the true ones


def test_a_view_into_another_area_of_an_open_room_takes_that_sets_picture(tmp_path, monkeypatch):
    from PIL import Image
    from local_runners import blender_room
    from studio_app import routes_post
    open_room = {"room": {"w": "10 m", "d": "6 m", "h": "2.8 m"}, "area": {"from_left": "5 m", "from_back": "0", "w": "5 m", "d": "6 m"}}
    set3d.save(tmp_path, "LIVING ROOM", open_room)
    set3d.save(tmp_path, "KITCHEN", {"part_of": "LIVING ROOM", "area": {"from_left": "0", "from_back": "0", "w": "5 m", "d": "6 m"}})

    def pic(name, colour):
        p = tmp_path / "assets" / "sets" / f"{routes_post._safe_set_slug(name)}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 36), colour).save(p)
        return p
    kitchen = pic("KITCHEN", (200, 0, 0))
    into_living = {"pos": [-2.0, 0.0, 1.5], "tgt": [4.0, 0.0, 1.2]}
    at_kitchen = {"pos": [-1.0, 0.0, 1.5], "tgt": [-4.5, 0.0, 1.2]}
    assert F.look_of(tmp_path, "KITCHEN", into_living) == ("KITCHEN", kitchen)          # the living room has no picture
    living = pic("LIVING ROOM", (0, 0, 200))
    assert F.look_of(tmp_path, "KITCHEN", into_living) == ("LIVING ROOM", living)
    assert F.look_of(tmp_path, "KITCHEN", at_kitchen) == ("KITCHEN", kitchen)
    assert F.look_of(tmp_path, "KITCHEN", {"pos": [-2.5, 0.0, 9.0], "tgt": [-2.5, 0.0, 0.0]})[0] == "KITCHEN"   # from above

    def fake_build(pd, slug, name, cams=(), **kw):
        for c in cams:
            for k in ("out", "depth_out", "facing_out"):
                if c.get(k):
                    Image.new("RGB", tuple(c["size"]), (90, 90, 90)).save(c[k])
    monkeypatch.setattr(blender_room, "build", fake_build)
    looks = {}
    places = F.cameras(tmp_path, "KITCHEN")
    into = places["into_living_room"]                     # from the kitchen's far side, across into the living room
    assert into["label"] == "Looking into LIVING ROOM" and into["pos"][0] < -4 and into["tgt"][:2] == [2.5, 0.0]
    assert "into_kitchen" in F.cameras(tmp_path, "LIVING ROOM")
    F.finish(tmp_path, "p", "KITCHEN", ["wide", "into_living_room"], draw=lambda base, refs, prompt, out, seed: (
        looks.__setitem__(Path(base).name, Path(refs[1]).name), Image.new("RGB", (8, 8)).save(out)))
    assert looks == {"wide_lines.png": kitchen.name, "into_living_room_lines.png": living.name}
    st = F.state(tmp_path, "p", "KITCHEN")
    assert not any(d["old"] for d in st["drawn"]) and {d["look_from"] for d in st["drawn"]} == {"", "LIVING ROOM"}
    pic("LIVING ROOM", (0, 200, 0))                       # only the view drawn with the living room's picture is old now
    old = {d["id"]: d["old"] for d in F.state(tmp_path, "p", "KITCHEN")["drawn"]}
    assert old == {"blender_wide": False, "blender_into_living_room": True}
