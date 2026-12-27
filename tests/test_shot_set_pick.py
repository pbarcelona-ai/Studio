"""Step 18's Set list: one shot, or a whole scene, plays in another Step 13 set than its scene heading names."""
import json

import pytest

import shot_list
from studio_app import breakdown_routes, keyframe_context, shot_compiler, shot_continuity_audit
from studio_app.api import Request
from studio_app.common import PlanError

PIC = b"\x89PNG" + b"x" * 300
SHOT = {"type": "MS", "lens_mm": 35, "height": "eye", "movement": "static", "seconds": 4, "action": "Dust drifts in the light."}


@pytest.fixture
def pd(tmp_path, monkeypatch):
    (tmp_path / "assets/sets").mkdir(parents=True)
    (tmp_path / "shots").mkdir()
    for n in ("living_room", "living_room_2", "kitchen1"):
        (tmp_path / f"assets/sets/{n}.png").write_bytes(PIC + n.encode())
    (tmp_path / "sets_custom.json").write_text(json.dumps({
        "living room": {"name": "LIVING ROOM", "description": "a blue sofa under a wide window"},
        "living room 2": {"name": "LIVING ROOM 2", "description": "a black chandelier over white chairs"}}))
    shots = [shot_list.clean_shot(SHOT, n) for n in (1, 2, 3)]
    (tmp_path / "shots/shotlist.json").write_text(json.dumps(
        {"scenes": [{"id": "S001", "heading": "INT. LIVING ROOM - DAY", "shots": shots}]}))
    monkeypatch.setattr(breakdown_routes, "_book", lambda *a: tmp_path)
    monkeypatch.setattr(breakdown_routes, "_sl_view", lambda d: {})
    monkeypatch.setattr(breakdown_routes.conflicts, "check", lambda *a, **k: None)
    return tmp_path


def _edit(**body):
    return breakdown_routes._sl_edit(Request(body={"project": "demo", "scene": "S001", **body}))


def _data(pd):
    return json.loads((pd / "shots/shotlist.json").read_text(encoding="utf-8"))


def _picks(pd):
    return [s.get("set_name", "") for s in _data(pd)["scenes"][0]["shots"]]


def test_one_shot_then_the_whole_scene_then_back(pd):
    _edit(n=2, action="edit", fields={"set_name": "living room 2"})
    assert _picks(pd) == ["", "living room 2", ""]
    _edit(n=1, action="scene_set", set_name="kitchen1")
    assert _picks(pd) == ["kitchen1"] * 3
    _edit(n=1, action="scene_set", set_name="")
    assert _picks(pd) == ["", "", ""]
    with pytest.raises(PlanError, match="no picture"):
        _edit(n=1, action="edit", fields={"set_name": "attic"})


def test_the_picture_and_the_words_are_the_picked_sets(pd):
    ctx = keyframe_context.load_keyframe_project_context("demo", pd)
    for key, png in (("living room 2", "living_room_2.png"), ("kitchen1", "kitchen1.png"), ("gone", "living_room.png")):
        sh = {**SHOT, "n": 1, "set_name": key}
        info = keyframe_context.build_shot_keyframe_info(sh, "S001", "INT. LIVING ROOM - DAY", ctx)
        plan = shot_compiler.plan_for(pd, "demo", {"id": "S001", "heading": "INT. LIVING ROOM - DAY"}, sh, ctx=ctx, resolved=[])
        assert info["set_ref_url"].endswith("/" + png)
        name = "living room" if key == "gone" else key
        assert f"in the {name} from image" in plan["prompt"]
        assert info["set_name"] == ("" if key == "gone" else key)
    assert keyframe_context.shot_heading(ctx, "INT. LIVING ROOM - DAY", {"set_name": "kitchen1"}) == "INT. KITCHEN1 - DAY"


def test_a_picture_from_another_set_lends_nothing(pd):
    kf = pd / "keyframes"
    kf.mkdir()
    for n in (1, 2):
        (kf / f"S001-0{n}.png").write_bytes(PIC)

    def refs():
        ctx = keyframe_context.load_keyframe_project_context("demo", pd)
        got = keyframe_context.collect_render_references(ctx, "S001-03", "Dust drifts.", _data(pd), kf, {}, anchor_shot_id="S001-01")
        return [p.name for p in got["ref_imgs"]]
    assert "S001-02.png" in refs() or "S001-01.png" in refs()
    _edit(n=3, action="edit", fields={"set_name": "living room 2"})
    assert refs() == ["living_room_2.png"]
    _edit(n=2, action="edit", fields={"set_name": "living room 2"})
    assert "S001-02.png" in refs() and "S001-01.png" not in refs()


def test_each_shot_is_checked_against_its_own_set(pd):
    _edit(n=2, action="edit", fields={"set_name": "living room 2"})
    sc = _data(pd)["scenes"][0]
    parts = shot_continuity_audit.scenes_by_set(sc)
    assert [[s["n"] for s in p["shots"]] for p in parts] == [[1, 3], [2]] and parts[1]["set_name"] == "living room 2"
    assert parts[1]["shots"][0] is sc["shots"][1]
