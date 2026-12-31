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
