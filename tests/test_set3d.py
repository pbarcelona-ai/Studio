"""Step 13's 3D sets: the room layout (set3d.py), its routes (set3d_routes.py) and Blender's build (blender_room.py)."""
from __future__ import annotations

import io
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import set3d  # noqa: E402
import sizes_table  # noqa: E402

SET = "INT. LIVING ROOM - NIGHT"
ROOM = {"room": {"w": "5 m", "d": "4 m", "h": "2.6 m"}}


@pytest.fixture(autouse=True)
def _no_web(monkeypatch):
    monkeypatch.setenv("STUDIO_SIZE_LOOKUP", "0")


def _save(pd: Path, **more) -> dict:
    return set3d.save(pd, SET, dict(ROOM, **more))["layout"]


# ---- the layout --------------------------------------------------------------------------------------------------------

def test_a_room_is_kept_in_metres_in_the_shared_format(tmp_path):
    lay = set3d.save(tmp_path, SET, {"room": {"w": "16 ft 5 in", "d": "400 cm", "h": "2.6"}})["layout"]
    assert lay["room"] == {"w": pytest.approx(5.0038, abs=1e-4), "d": 4.0, "h": 2.6}
    assert (lay["units"], lay["up"], lay["front"], lay["format"]) == ("m", "+z", "-y", set3d.FORMAT)
    assert set3d.load(tmp_path, SET)["room"]["d"] == 4.0


@pytest.mark.parametrize("room", [{"w": "about 5 m", "d": "4 m", "h": "2.6 m"}, {"w": "5 m", "d": "", "h": "2.6 m"},
                                  {"w": "5 m", "d": "4 m", "h": "3 km"}])
def test_a_room_needs_three_exact_sizes(tmp_path, room):
    with pytest.raises(ValueError):
        set3d.save(tmp_path, SET, {"room": room})


def test_the_room_size_goes_to_the_sizes_table(tmp_path):
    note = set3d.save(tmp_path, SET, ROOM)["note"]
    assert "LIVING ROOM" in note
    assert set3d.room_from_sizes(tmp_path, SET) == {"w": 5.0, "d": 4.0, "h": 2.6}
    sizes_table.set_row(tmp_path, "LIVING ROOM", {"typed": {"w": "6 m"}})     # the table's room starts the panel
    assert set3d.room_from_sizes(tmp_path, SET)["w"] == 6.0


def test_the_set_name_is_read_as_a_place():
    assert set3d.place_name("INT. KITCHEN - NIGHT") == "KITCHEN"
    assert set3d.place_name("EXT./INT. CAR - MOVING") == "CAR - MOVING"
    assert set3d.place_name("The Burrow") == "The Burrow"


def test_doors_and_windows_must_fit_their_wall(tmp_path):
    ok = {"kind": "door", "wall": "left", "from_left": "0.5 m", "width": "0.9 m", "height": "2.1 m"}
    lay = _save(tmp_path, openings=[ok, {"kind": "window", "wall": "back", "from_left": "3 m", "width": "1.2 m", "height": "1.2 m"}])
    assert lay["openings"][0]["sill"] == 0.0 and lay["openings"][1]["sill"] == 0.9      # a window's usual sill
    for bad in (dict(ok, from_left="3.5 m"), dict(ok, height="3 m"), dict(ok, wall="ceiling"), dict(ok, width="wide")):
        with pytest.raises(ValueError):
            _save(tmp_path, openings=[bad])
    with pytest.raises(ValueError, match="overlap"):
        _save(tmp_path, openings=[ok, dict(ok, from_left="1 m")])


def test_furniture_takes_the_sizes_table_and_must_fit(tmp_path):
    sizes_table.add_item(tmp_path, "the sofa", "furniture", "a three-seat sofa")
    lay = _save(tmp_path, items=[{"name": "the sofa", "from_left": "1 m", "from_back": "0"}])
    size, src = set3d.item_size(tmp_path, lay["items"][0])
    assert src == "sizes" and size["w"] > 1.5
    with pytest.raises(ValueError, match="does not fit"):
        _save(tmp_path, items=[{"name": "the sofa", "from_left": "4 m", "from_back": "0"}])
    lay = _save(tmp_path, items=[{"name": "the sofa", "from_left": "0", "from_back": "0", "size": {"w": "2 m", "d": "0.9 m", "h": "0.8 m"}}])
    assert set3d.item_size(tmp_path, lay["items"][0]) == ({"w": 2.0, "d": 0.9, "h": 0.8}, "layout")


def test_against_the_wall_is_zero_in_any_unit(tmp_path):
    lay = _save(tmp_path, items=[{"name": "the box", "kind": "prop", "from_left": "0 ft", "from_back": "",
                                  "size": {"w": "0.5 m", "d": "0.5 m", "h": "0.5 m"}}])
    assert lay["items"][0]["from_left"] == 0.0 and lay["items"][0]["from_back"] == 0.0


# ---- what Blender builds ---------------------------------------------------------------------------------------------

def _bounds(b):
    (x, y, zc), (sx, sy, sz) = b["at"], b["size"]
    return x - sx / 2, x + sx / 2, y - sy / 2, y + sy / 2, zc - sz / 2, zc + sz / 2


def test_the_walls_leave_the_openings_open_and_the_inside_exact(tmp_path):
    lay = _save(tmp_path, openings=[{"kind": "door", "wall": "back", "from_left": "1 m", "width": "1 m", "height": "2 m"}])
    walls = [b for b in set3d.boxes(tmp_path, lay) if b["name"] == "Wall_back"]
    for b in walls:
        x0, x1, y0, y1, z0, z1 = _bounds(b)
        assert y0 == pytest.approx(2.0)                    # the wall's inside face is the room's back, 2 m from the middle
        door_x = (-2.5 + 1.0, -2.5 + 2.0)
        assert not (x0 < door_x[1] - 1e-6 and x1 > door_x[0] + 1e-6 and z0 < 2.0 - 1e-6)    # nothing in the doorway
    assert any(_bounds(b)[4] == pytest.approx(2.0) for b in walls)                          # the wall above the door


def test_a_piece_of_furniture_stands_where_it_was_measured(tmp_path):
    lay = _save(tmp_path, items=[{"name": "the desk", "from_left": "1 m", "from_back": "0.5 m", "faces": "right",
                                  "size": {"w": "1.6 m", "d": "0.8 m", "h": "0.75 m"}}])
    desk = next(b for b in set3d.boxes(tmp_path, lay) if b["name"] == "the desk")
    assert desk["turn"] == 90
    # turned, it is 0.8 m across x and 1.6 m across y: its left edge 1 m from the left wall, its back 0.5 m from the back
    assert desk["at"] == [pytest.approx(-2.5 + 1 + 0.4), pytest.approx(2 - 0.5 - 0.8), pytest.approx(0.375)]


def test_the_cameras_stand_inside_the_room():
    room = {"w": 5.0, "d": 4.0, "h": 2.6}
    for key, (pos, tgt, lens, label) in set3d.angles(room).items():
        assert 14 <= lens <= 35 and label
        if key != "top_down":
            assert abs(pos[0]) < 2.5 and abs(pos[1]) < 2.0 and 0 < pos[2] < 2.6
    assert set3d.angles(room)["top_down"][0][2] > 2.6


def test_a_model_is_scaled_by_its_units_or_its_width():
    raw = {"w": 600.0, "d": 450.0, "h": 270.0}
    assert set3d.scale_of(".obj", raw, "cm") == 0.01
    assert set3d.scale_of(".glb", raw, "own") == 1.0
    assert set3d.scale_of(".obj", raw, "", "6 m") == pytest.approx(0.01)
    with pytest.raises(ValueError):
        set3d.scale_of(".obj", raw, "own")                 # an OBJ does not say its units
    with pytest.raises(ValueError):
        set3d.scale_of(".svg", raw, "m")                   # a plan needs its real width
    assert set3d.guess_unit(".obj", raw) == "cm" and set3d.guess_unit(".obj", {"w": 5, "d": 4, "h": 3}) == "m"


def test_an_imported_model_becomes_the_room(tmp_path):
    lay = set3d.set_model(tmp_path, SET, "shell.obj", {"w": 600.0, "d": 450.0, "h": 270.0}, unit="cm")["layout"]
    assert lay["room"] == {"w": 6.0, "d": 4.5, "h": 2.7} and lay["model"]["scale"] == 0.01
    assert [b["name"] for b in set3d.boxes(tmp_path, lay)] == []          # no walls of our own over the model
    plan = set3d.set_model(tmp_path, "PLAN", "plan.svg", {"w": 0.135, "d": 0.107, "h": 0.0}, width="8 m", height="2.5 m")["layout"]
    assert plan["room"]["w"] == 8.0 and plan["room"]["h"] == 2.5


@pytest.mark.parametrize("name", ["house.dxf", "house.ifc", "house.exe", "x"])
def test_files_studio_cannot_read_are_refused(name):
    with pytest.raises(ValueError):
        set3d.safe_file(name)


def test_two_sets_never_share_a_folder(tmp_path):
    assert set3d.folder(tmp_path, "Kitchen!") != set3d.folder(tmp_path, "Kitchen?")


# ---- the routes ------------------------------------------------------------------------------------------------------

def _route(tmp_path, monkeypatch):
    from studio_app import set3d_routes as sr
    monkeypatch.setattr(sr, "_pd", lambda _s: tmp_path)
    sr._WORK.clear()
    return sr


def test_the_route_saves_builds_in_the_background_and_says_why_it_failed(tmp_path, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    sr = _route(tmp_path, monkeypatch)
    call = lambda **b: sr._set3d(Request(body=dict(project="p", name=SET, **b)))     # noqa: E731
    with pytest.raises(PlanError, match="size first"):
        call(action="build")
    got = call(action="save", **ROOM)
    assert got["layout"]["room"]["w"] == 5.0 and "Sizes table" in got["note"]
    gate = threading.Event()

    def slow(slug, pd, name):
        gate.wait(5)
        raise RuntimeError("Blender is not installed")
    monkeypatch.setattr(sr, "_build", slow)
    assert call(action="build")["working"] is True
    with pytest.raises(PlanError, match="already"):
        call(action="build")
    gate.set()
    for _ in range(100):
        if not call()["working"]:
            break
        threading.Event().wait(0.05)
    assert "not installed" in call()["work_error"]
    with pytest.raises(PlanError, match="exact"):
        call(action="save", room={"w": "about 5 m", "d": "4 m", "h": "2.6 m"})
    with pytest.raises(PlanError):
        call(action="explode")


def test_an_upload_lands_in_the_sets_import_folder(tmp_path, monkeypatch):
    from studio_app.common import PlanError
    sr = _route(tmp_path, monkeypatch)
    got = sr.import_file("p", SET, "my room.obj", io.BytesIO(b"v 0 0 0\n"), 8)
    assert got["file"] == "my room.obj" and (set3d.import_dir(tmp_path, SET) / "my room.obj").read_bytes() == b"v 0 0 0\n"
    with pytest.raises(PlanError, match="stopped"):
        sr.import_file("p", SET, "short.obj", io.BytesIO(b"v"), 8)
    assert not (set3d.import_dir(tmp_path, SET) / "short.obj").exists()
    with pytest.raises(PlanError):
        sr.import_file("p", SET, "../../evil.py", io.BytesIO(b"x"), 1)


def test_clear_takes_the_layout_away(tmp_path, monkeypatch):
    from studio_app.api import Request
    sr = _route(tmp_path, monkeypatch)
    sr._set3d(Request(body=dict(project="p", name=SET, action="save", **ROOM)))
    got = sr._set3d(Request(body=dict(project="p", name=SET, action="clear")))
    assert got["layout"] == {} and not set3d.folder(tmp_path, SET).exists()


# ---- Blender (skipped when it is not installed) ----------------------------------------------------------------------

def test_blender_builds_the_room_and_step_13s_angles(tmp_path):
    from local_runners import blender_room, blender_runner
    if blender_runner.find_blender_executable() is None:
        pytest.skip("Blender is not installed")
    _save(tmp_path, openings=[{"kind": "window", "wall": "back", "from_left": "1 m", "width": "1 m", "height": "1 m"}],
          items=[{"name": "the table", "from_left": "2 m", "from_back": "1.5 m", "size": {"w": "1 m", "d": "1 m", "h": "0.75 m"}}])
    st = blender_room.build(tmp_path, "p", SET)
    assert st["built"]["plan"] and st["built"]["view"] and st["built"]["glb"] and not st["built"]["stale"]
    res = blender_runner.render_set_multi_angle(tmp_path, "p", SET, angles=("wide", "top_down"), width=320, height=180)
    assert res["views_rendered"] == 2 and "room layout" in res["built"]


def test_blender_builds_a_vaulted_ceiling_and_a_fireplace_with_its_opening(tmp_path):
    from local_runners import blender_room, blender_runner
    if blender_runner.find_blender_executable() is None:
        pytest.skip("Blender is not installed")
    _save(tmp_path, ceiling={"shape": "vaulted", "peak": "4 m", "ridge": "front_back"},
          items=[{"name": "living room fireplace", "from_left": "1.5 m", "from_back": "0", "size": {"w": "1.5 m", "d": "0.4 m", "h": "1.2 m"}}])
    st = blender_room.build(tmp_path, "p", SET)
    assert st["built"]["plan"] and st["built"]["view"] and st["built"]["glb"] and not st["built"]["stale"]


# ---- a vaulted ceiling and a fireplace's opening ---------------------------------------------------------------------

def test_a_vaulted_ceiling_rises_from_the_walls_to_its_ridge(tmp_path):
    lay = _save(tmp_path, ceiling={"shape": "vaulted", "peak": "13 ft", "ridge": "left_right"})
    assert lay["ceiling"] == {"shape": "vaulted", "peak": pytest.approx(3.9624), "ridge": "left_right"}
    parts = {b["name"]: b for b in set3d.boxes(tmp_path, lay)}
    assert "Ceiling" not in parts and parts["Ceiling_front"]["cutaway"] and parts["Ceiling_back"]["cutaway"]
    assert not parts["Gable_left"].get("cutaway") and parts["Gable_right"]["mat"] == "wall"
    top = max(v[2] for v in parts["Ceiling_front"]["mesh"]["verts"])
    assert top == pytest.approx(3.9624 + 0.1, abs=1e-3)
    # the slope meets the wall's inner face at the wall's height
    slope = [v for v in parts["Ceiling_back"]["mesh"]["verts"][:4]]
    eave, ridge = min(slope, key=lambda v: v[2]), max(slope, key=lambda v: v[2])
    at_wall = eave[2] + (ridge[2] - eave[2]) * (eave[1] - 2.0) / (eave[1] - ridge[1])
    assert at_wall == pytest.approx(2.6, abs=1e-3)
    assert set3d.load(tmp_path, SET)["ceiling"]["ridge"] == "left_right"
    assert "ceiling" not in _save(tmp_path, ceiling={"shape": "flat", "peak": "5 m"})


def test_a_vaulted_ceiling_refuses_a_ridge_below_the_walls(tmp_path):
    with pytest.raises(ValueError, match="higher than the walls"):
        _save(tmp_path, ceiling={"shape": "vaulted", "peak": "2.6 m"})
    with pytest.raises(ValueError, match="height at the ridge"):
        _save(tmp_path, ceiling={"shape": "vaulted", "peak": "about 4 m"})
    with pytest.raises(ValueError, match="ridge runs"):
        _save(tmp_path, ceiling={"shape": "vaulted", "peak": "4 m", "ridge": "diagonal"})


def test_under_a_vaulted_ceiling_tall_furniture_fits_by_the_ridge_only(tmp_path):
    vault = {"shape": "vaulted", "peak": "4 m", "ridge": "front_back"}
    tall = {"w": "0.5 m", "d": "0.5 m", "h": "3 m"}
    lay = _save(tmp_path, ceiling=vault, items=[{"name": "the tree", "kind": "prop", "from_left": "2.25 m", "from_back": "1 m", "size": tall}])
    assert lay["items"][0]["size"]["h"] == 3.0
    with pytest.raises(ValueError, match="where the ceiling is"):
        _save(tmp_path, ceiling=vault, items=[{"name": "the tree", "kind": "prop", "from_left": "0", "from_back": "1 m", "size": tall}])


def test_a_fireplace_has_an_opening_in_the_side_it_faces(tmp_path):
    lay = _save(tmp_path, items=[{"name": "living room fireplace", "from_left": "1 m", "from_back": "0", "faces": "front",
                                  "size": {"w": "1.5 m", "d": "0.4 m", "h": "1.2 m"}},
                                 {"name": "the sofa", "from_left": "1 m", "from_back": "2 m", "size": {"w": "2 m", "d": "0.9 m", "h": "0.8 m"}}])
    parts = {b["name"]: b for b in set3d.boxes(tmp_path, lay)}
    assert parts["living room fireplace"]["hole"] == {"w": 0.825, "h": 0.66, "d": 0.28, "above": 0.12}
    assert "hole" not in parts["the sofa"]
    assert set3d.firebox("fireplace screen", {"w": 1, "d": 1, "h": 1}) is None


# ---- Blender's window with an SVG ------------------------------------------------------------------------------------

def _no_window(monkeypatch):
    """Record what would be started instead of opening Blender's window."""
    import json
    import subprocess
    from local_runners import blender_runner
    started = []

    class P:
        pid = 4242

    def popen(argv, **kw):
        started.append({"argv": argv, "job": json.loads(argv[-1]) if argv[-2] == "--" else {}})
        return P()
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(blender_runner, "find_blender_executable", lambda: Path("blender.exe"))
    return started


def test_an_svg_opens_in_blender_at_its_true_size(tmp_path, monkeypatch):
    from local_runners import blender_room
    started = _no_window(monkeypatch)
    svg = tmp_path / "plan.svg"
    svg.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    got = blender_room.open_svg(svg, width="29 ft 6 in", height="2.6 m")
    job = started[0]["job"]
    assert got["pid"] == 4242 and job["width"] == pytest.approx(8.9916) and job["height"] == 2.6
    assert job["svg"] == str(svg.resolve()) and job["blend"].endswith("plan.blend") and job["wall_t"] == set3d.WALL_T
    assert started[0]["argv"][1] == "--python"                       # the window, not --background
    with pytest.raises(ValueError):
        blender_room.open_svg(svg, width="about 9 m")
    with pytest.raises(ValueError):
        blender_room.open_svg(tmp_path / "plan.dxf")


def test_room_layout_opens_a_plan_or_the_built_set(tmp_path, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    from local_runners import blender_runner
    sr = _route(tmp_path, monkeypatch)
    started = _no_window(monkeypatch)
    call = lambda **b: sr._set3d(Request(body=dict(project="p", name=SET, action="open", **b)))     # noqa: E731
    d = set3d.import_dir(tmp_path, SET)
    d.mkdir(parents=True)
    (d / "plan.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    got = call(file="plan.svg", width="9 m", height="2.6 m")
    assert got["opened"]["blend"].endswith("plan.blend") and started[-1]["job"]["width"] == 9.0
    with pytest.raises(PlanError, match="not an SVG"):
        call(file="other.svg")
    with pytest.raises(PlanError, match="Build the set first"):
        call()
    (set3d.folder(tmp_path, SET) / "room.blend").write_bytes(b"BLENDER")
    monkeypatch.setattr(blender_runner, "launch_blender_live", lambda blend: {"ok": True, "blend": str(blend)})
    assert call()["opened"]["blend"].endswith("room.blend")


# ---- an open-plan room -------------------------------------------------------------------------------------------------

OPEN = {"room": {"w": "10 m", "d": "6 m", "h": "2.8 m"}, "area": {"from_left": "5 m", "from_back": "0", "w": "5 m", "d": "6 m"},
        "items": [{"name": "the sofa", "from_left": "6 m", "from_back": "3 m", "size": {"w": "2 m", "d": "0.9 m", "h": "0.85 m"}}]}
KITCHEN_AREA = {"from_left": "0", "from_back": "0", "w": "5 m", "d": "6 m"}


def test_an_open_plan_room_is_one_room_with_an_area_for_each_set(tmp_path):
    set3d.save(tmp_path, "LIVING ROOM", OPEN)
    got = set3d.save(tmp_path, "KITCHEN", {"part_of": "LIVING ROOM", "area": KITCHEN_AREA, "room": {"w": "ignored"}})
    assert got["layout"]["part_of"] == "LIVING ROOM" and "room" not in got["layout"] and "part of" in got["note"]
    sp = set3d.space(tmp_path, "KITCHEN")
    assert sp["host"] == "LIVING ROOM" and sp["layout"]["room"]["w"] == 10.0 and sp["area"]["w"] == 5.0
    assert set(sp["parts"]) == {"LIVING ROOM", "KITCHEN"} and set3d.has_build(tmp_path, "KITCHEN")
    assert set3d.space(tmp_path, "LIVING ROOM")["parts"]["KITCHEN"]["w"] == 5.0
    assert set3d.area_box(sp["layout"]["room"], sp["area"]) == (-5.0, 0.0, -3.0, 3.0)
    for k, (pos, tgt, _lens, _label) in set3d.angles(sp["layout"]["room"], sp["area"]).items():
        if k != "top_down":                                   # the kitchen's cameras stand in the kitchen's half
            assert -5.0 < pos[0] < 0.0 and -3.0 < pos[1] < 3.0, k
    st = set3d.state(tmp_path, "p", "KITCHEN")["shared"]
    assert st["part_of"] == "LIVING ROOM" and st["room"]["w"] == 10.0 and st["in_room"] == ["LIVING ROOM"]
    host = set3d.state(tmp_path, "p", "LIVING ROOM")["shared"]
    assert host["parts"] == ["KITCHEN"] and host["others"] == []


def test_an_open_plan_room_refuses_what_cannot_be(tmp_path):
    set3d.save(tmp_path, "LIVING ROOM", OPEN)
    with pytest.raises(ValueError, match="its own room"):
        set3d.save(tmp_path, "LIVING ROOM", {"part_of": "LIVING ROOM", "area": KITCHEN_AREA})
    with pytest.raises(ValueError, match="no room of its own"):
        set3d.save(tmp_path, "KITCHEN", {"part_of": "NOWHERE", "area": KITCHEN_AREA})
    with pytest.raises(ValueError, match="does not fit"):
        set3d.save(tmp_path, "KITCHEN", {"part_of": "LIVING ROOM", "area": dict(KITCHEN_AREA, w="11 m")})
    with pytest.raises(ValueError, match="exact"):
        set3d.save(tmp_path, "KITCHEN", {"part_of": "LIVING ROOM", "area": dict(KITCHEN_AREA, d="about 6 m")})
    set3d.save(tmp_path, "KITCHEN", {"part_of": "LIVING ROOM", "area": KITCHEN_AREA})
    with pytest.raises(ValueError, match="no room of its own"):           # a part of a part
        set3d.save(tmp_path, "DINING ROOM", {"part_of": "KITCHEN", "area": KITCHEN_AREA})
    set3d.save(tmp_path, "OTHER", OPEN)
    with pytest.raises(ValueError, match="KITCHEN is part of this set's room"):    # its parts would lose their room
        set3d.save(tmp_path, "LIVING ROOM", {"part_of": "OTHER", "area": KITCHEN_AREA})
    with pytest.raises(ValueError, match="import the model"):
        set3d.set_model(tmp_path, "KITCHEN", "room.obj", {"w": 1, "d": 1, "h": 1}, "m")
    set3d.clear(tmp_path, "LIVING ROOM")                     # the room gone: the part says so and builds nothing
    assert set3d.space(tmp_path, "KITCHEN")["missing"] == "LIVING ROOM" and not set3d.has_build(tmp_path, "KITCHEN")


def test_the_route_keeps_the_open_plan_room_whole(tmp_path, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    sr = _route(tmp_path, monkeypatch)
    call = lambda name, **b: sr._set3d(Request(body=dict(project="p", name=name, **b)))     # noqa: E731
    call("LIVING ROOM", action="save", **OPEN)
    got = call("KITCHEN", action="save", part_of="LIVING ROOM", area=KITCHEN_AREA)
    assert got["shared"]["part_of"] == "LIVING ROOM" and got["match"]["points"]
    with pytest.raises(PlanError, match="KITCHEN is part of this set's room"):
        call("LIVING ROOM", action="clear")
    (set3d.import_dir(tmp_path, "KITCHEN")).mkdir(parents=True)
    (set3d.import_dir(tmp_path, "KITCHEN") / "a.obj").write_text("v 0 0 0\n")
    with pytest.raises(PlanError, match="LIVING ROOM's Room layout"):
        call("KITCHEN", action="measure", file="a.obj")
    with pytest.raises(PlanError, match="Build the set first"):
        call("KITCHEN", action="open")
    call("KITCHEN", action="save", part_of="", **ROOM)       # its own room again
    assert call("LIVING ROOM", action="clear")["layout"] == {}


def test_blender_builds_the_open_plan_room_once_and_outlines_the_areas(tmp_path):
    from PIL import Image
    from local_runners import blender_room, blender_runner
    if blender_runner.find_blender_executable() is None:
        pytest.skip("Blender is not installed")
    set3d.save(tmp_path, "LIVING ROOM", OPEN)
    set3d.save(tmp_path, "KITCHEN", {"part_of": "LIVING ROOM", "area": KITCHEN_AREA})
    st = blender_room.build(tmp_path, "p", "KITCHEN")
    assert (set3d.folder(tmp_path, "LIVING ROOM") / "room.glb").is_file() and not (set3d.folder(tmp_path, "KITCHEN") / "room.glb").exists()
    assert st["built"]["plan"] and st["built"]["view"] and st["built"]["glb"] and not st["built"]["stale"]
    import numpy as np
    px = np.asarray(Image.open(set3d.folder(tmp_path, "KITCHEN") / "plan.png").convert("RGB")).astype(int)
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    assert ((r > 200) & (g < 90) & (b < 70)).sum() > 500      # the kitchen's area, red
    assert ((b > 190) & (r < 70)).sum() > 300                 # the living room's, blue
    res = blender_runner.render_set_multi_angle(tmp_path, "p", "KITCHEN", angles=("wide",), width=320, height=180)
    assert res["views_rendered"] == 1


# ---- furniture helpers and pieces above the floor ----------------------------------------------------------------------

def test_the_helpers_give_common_furniture_at_exact_sizes(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "settings" / "paths.json"))
    hs = set3d.helpers()
    assert {"Bedroom", "Kitchen", "Dining", "Living room", "Office", "Bathroom", "Lamps and lights"} <= set(hs) and "Mine" not in hs
    for group in hs.values():
        for h in group:
            assert h["kind"] in set3d.FURNITURE_KINDS and all(isinstance(h[a], float) and h[a] > 0 for a in "wdh"), h
    assert next(h for h in hs["Kitchen"] if h["name"] == "wall cabinets")["above"] == 1.45
    set3d.keep_helper({"name": "bunk bed", "kind": "furniture", "size": {"w": "3 ft", "d": "2 m", "h": "1.6 m"}, "above": "0"})
    set3d.keep_helper({"name": "Bunk Bed", "kind": "furniture", "size": {"w": "1 m", "d": "2 m", "h": "1.6 m"}})   # replaces it
    mine = set3d.helpers()["Mine"]
    assert mine == [{"name": "Bunk Bed", "kind": "furniture", "w": 1.0, "d": 2.0, "h": 1.6}]
    assert (tmp_path / "settings" / set3d.HELPERS_FILE).is_file()
    with pytest.raises(ValueError, match="exact"):
        set3d.keep_helper({"name": "shelf", "size": {"w": "about 1 m", "d": "0.3 m", "h": "0.03 m"}})
    with pytest.raises(ValueError, match="name"):
        set3d.keep_helper({"name": " ", "size": {"w": "1 m", "d": "1 m", "h": "1 m"}})
    set3d.drop_helper("bunk bed")
    assert "Mine" not in set3d.helpers()


def test_a_piece_can_stand_above_the_floor(tmp_path):
    lay = _save(tmp_path, items=[{"name": "wall cabinets", "from_left": "0", "from_back": "0", "above": "1.45 m",
                                  "size": {"w": "2 m", "d": "0.35 m", "h": "0.7 m"}},
                                 {"name": "the table", "from_left": "2 m", "from_back": "1 m", "above": "0",
                                  "size": {"w": "1 m", "d": "1 m", "h": "0.75 m"}}])
    assert lay["items"][0]["above"] == 1.45 and "above" not in lay["items"][1]
    cab = next(b for b in set3d.boxes(tmp_path, lay) if b["name"] == "wall cabinets")
    assert cab["at"][2] == pytest.approx(1.45 + 0.35)
    with pytest.raises(ValueError, match="reaches 2.7 m up"):
        _save(tmp_path, items=[{"name": "high shelf", "from_left": "0", "from_back": "0", "above": "2.2 m",
                                "size": {"w": "1 m", "d": "0.3 m", "h": "0.5 m"}}])
    import set3d_finish
    known = set3d_finish.points(tmp_path, SET)
    words = {w: xyz for w, xyz in known.values()}
    assert words["wall cabinets: bottom, front-left corner"][2] == pytest.approx(1.45)
    assert words["wall cabinets: top, back-left corner"][2] == pytest.approx(2.15)
    assert words["the table: floor, front-left corner"][2] == 0.0


def test_the_route_keeps_and_drops_helpers(tmp_path, monkeypatch):
    from studio_app.api import Request
    from studio_app.common import PlanError
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "settings" / "paths.json"))
    sr = _route(tmp_path, monkeypatch)
    call = lambda **b: sr._set3d(Request(body=dict(project="p", name=SET, **b)))     # noqa: E731
    got = call(action="helper_keep", item={"name": "piano", "kind": "furniture", "size": {"w": "1.5 m", "d": "0.6 m", "h": "1.2 m"}})
    assert "Mine" in got["note"] and got["helpers"]["Mine"][0]["name"] == "piano"
    with pytest.raises(PlanError, match="piano .width.: type a length"):        # an empty size is not kept
        call(action="helper_keep", item={"name": "piano", "size": {"w": "", "d": "0.6 m", "h": "1.2 m"}})
    assert "Mine" not in call(action="helper_drop", helper="piano")["helpers"]
