"""A set's camera angles are made from its own picture, and each shot uses the one it needs (studio_app/set_views.py)."""
import json
from types import SimpleNamespace

import pytest

import shot_list
from studio_app import keyframe_context, routes_post, set_views, shot_compiler
from studio_app.common import PlanError

PIC = b"\x89PNG" + b"x" * 300


@pytest.fixture
def pd(tmp_path, monkeypatch):
    sets = tmp_path / "assets" / "sets"
    sets.mkdir(parents=True)
    (sets / "den.png").write_bytes(PIC)
    drawn = []

    def draw(prompt, out, aspect, *, ref_images, angle_move, seed):
        drawn.append((ref_images[0].name, angle_move))
        out.write_bytes(PIC + out.name.encode())
        return "comfyui:angles"
    monkeypatch.setattr(routes_post, "_try_comfyui_image", draw)
    return SimpleNamespace(path=tmp_path, drawn=drawn, plate=sets / "den.png")


def _ctx(pd):
    return {"pd": pd.path, "set_images": {keyframe_context._norm_key("den"): pd.plate}}


def test_a_far_angle_is_made_from_the_near_one_and_listed(pd):
    set_views.make(pd.path, "Den", "angle_far_left")
    assert [d[0] for d in pd.drawn] == ["den.png", "den__view_angle_left.png"]
    set_views.make(pd.path, "Den", "angle_far_left")                                       # the near one is there already
    assert len(pd.drawn) == 3
    views = json.loads((pd.path / "sets_views.json").read_text(encoding="utf-8"))["sets"]["den"]["views"]
    assert [v["id"] for v in views] == ["main", "angle_left", "angle_far_left"]
    assert [o["id"] for o in set_views.options(_ctx(pd), pd.plate)] == ["den/angle_left", "den/angle_far_left"]


def test_a_failed_drawing_keeps_the_old_view(pd, monkeypatch):
    monkeypatch.setattr("local_runners.comfyui_lifecycle.lost_the_card", lambda *a, **k: False)      # not the real one
    monkeypatch.setattr("local_runners.comfyui_lifecycle.is_comfyui_reachable", lambda *a, **k: False)
    set_views.make(pd.path, "Den", "angle_top")
    old = (pd.path / "assets/sets/den__view_angle_top.png").read_bytes()
    monkeypatch.setattr(routes_post, "_try_comfyui_image", lambda *a, **k: "")
    with pytest.raises(PlanError, match="ComfyUI"):
        set_views.make(pd.path, "Den", "angle_top")
    assert (pd.path / "assets/sets/den__view_angle_top.png").read_bytes() == old
    with pytest.raises(PlanError, match="no picture yet"):
        set_views.make(pd.path, "Attic", "angle_top")
    with pytest.raises(PlanError):
        set_views.make(pd.path, "Den", "../x")


def test_the_shot_picks_its_view(pd):
    for a in ("angle_left", "angle_top"):
        set_views.make(pd.path, "Den", a)
    see = lambda **sh: set_views.for_shot(_ctx(pd), pd.plate, sh)  # noqa: E731
    assert see(height="eye", angle="straight", composition="Sam stands frame left")["by"] == "main"
    assert see(height="overhead")["path"].name == "den__view_angle_top.png"
    assert see(angle="from the left")["id"] == "den/angle_left"
    assert see(height="low")["by"] == "main"                                              # that view is not made
    assert see(height="overhead", set_view="main")["path"] == pd.plate                    # the user's pick wins
    both = see(set_view="den/angle_left", set_view_end="den/angle_top")
    assert both["by"] == "user" and both["end"]["path"].name == "den__view_angle_top.png"
    assert see(set_view="den/angle_left", set_view_end="den/angle_left")["end"] is None
    assert see(set_view="den/gone")["path"] == pd.plate                                   # a removed view: the main one


def test_a_view_of_an_older_picture_or_a_blender_room_is_never_chosen_by_itself(pd):
    set_views.make(pd.path, "Den", "angle_top")
    pd.plate.write_bytes(PIC + b"new")
    doc = routes_post._load_sets_views_doc(pd.path)
    (pd.path / "assets/sets/den__view_blender_corner.png").write_bytes(PIC)
    doc["sets"]["den"]["views"].append({"id": "blender_corner", "label": "3D Corner", "source": "blender_3d",
                                        "converted_image": "assets/sets/den__view_blender_corner.png"})
    routes_post._save_sets_views_doc(pd.path, doc)
    ctx = _ctx(pd)
    assert set_views.for_shot(ctx, pd.plate, {"height": "overhead"})["path"] == pd.plate
    assert ["older picture" in o["label"] for o in set_views.options(ctx, pd.plate)] == [True, False]
    assert set_views.for_shot(ctx, pd.plate, {"set_view": "den/blender_corner"})["by"] == "user"


def test_the_pick_is_kept_with_the_shot():
    shot = {"type": "MS", "lens_mm": 35, "height": "eye", "movement": "pan", "seconds": 4, "action": "Sam waits.",
            "set_view": "den/angle_left", "set_view_end": ""}
    out = shot_list.clean_shot(shot, 1)
    assert out["set_view"] == "den/angle_left" and "set_view_end" not in out


def test_the_end_picture_is_a_shot_from_where_the_camera_ends(pd, monkeypatch):
    base = {"shot": {"end": "Sam looks up."}, "roles": [], "cast": ["SAM"], "scene_id": "S001", "style": "",
            "end_view": {"id": "den/angle_top", "label": "x", "path": pd.plate}}
    asked, says = [], [1]

    def plan(_pd, _slug, _sid, *, ctx=None, changes=None):
        asked.append(changes)
        return {"prompt": changes.get("action", "as it begins") and "the end" if says else "x", "changes": changes} if changes else base
    monkeypatch.setattr(shot_compiler, "plan_shot", plan)
    monkeypatch.setattr(shot_compiler, "_png", lambda p: p)
    assert shot_compiler.plan_end(pd.path, "demo", "S001-01", pd.plate)["prompt"] == "the end"
    assert asked[1]["set_view"] == "den/angle_top" and asked[1]["set_view_end"] == "" and asked[1]["action"] == "Sam looks up."
    says.clear()                                                    # its end sentence was taken out: the pose it begins with
    assert "action" not in shot_compiler.plan_end(pd.path, "demo", "S001-01", pd.plate)["changes"]
    base["end_view"] = None
    assert "same camera position" in shot_compiler.plan_end(pd.path, "demo", "S001-01", pd.plate)["prompt"]


def test_a_shots_words_are_never_cut_for_their_length():
    long = " ".join(f"Sam puts block number {i} on the tower." for i in range(60))
    shot = {"type": "MS", "lens_mm": 35, "height": "eye", "movement": "static", "seconds": 4, "action": long, "composition": long}
    out = shot_list.clean_shot(shot, 1)
    assert out["action"] == long and out["composition"] == long
    assert shot_compiler._sentences(long) == long


def test_every_picture_of_the_room_is_offered(pd):
    set_views.make(pd.path, "Den", "angle_top")
    sets = pd.path / "assets" / "sets"
    # another set of the same room, its angles and a Blender view no record lists; another room is not offered
    for f in ("den_2.png", "den_2__view_angle_left.png", "den_2__view_blender_ots.png", "the_den__view_angle_low.png",
              "den__view_blender_reverse.png", "kitchen.png", "kitchen__view_angle_left.png"):
        (sets / f).write_bytes(PIC)
    (sets / "den_2__view_angle_close.png").write_bytes(b"tiny")             # not a finished picture
    got = set_views.options(_ctx(pd), pd.plate)
    assert [(o["id"], o["label"]) for o in got] == [
        ("den/angle_top", "From above"),
        ("file/den__view_blender_reverse.png", "3D room: reverse"),
        ("file/den_2.png", "Main view (DEN 2)"),
        ("file/den_2__view_angle_left.png", "Camera 45° left (DEN 2)"),
        ("file/den_2__view_blender_ots.png", "3D room: over the shoulder (DEN 2)")]
    assert not any(o["auto"] for o in got[1:])                              # the user's to pick, never Studio's
    picked = set_views.for_shot(_ctx(pd), pd.plate, {"set_view": "file/den_2__view_angle_left.png", "height": "overhead"})
    assert picked["by"] == "user" and picked["path"].name == "den_2__view_angle_left.png"
