"""Step 18 Blender shot layouts (studio_app.shot_layout + blender_runner.render_layouts) and their use in the compiled
keyframe: sizes from the book, places and poses from the shot's words, one Blender run per batch, the layout as the
last reference picture."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from local_runners import blender_runner  # noqa: E402
from studio_app import shot_layout  # noqa: E402

BOOK = {
    "characters": [{"name": "The Robot", "record": {"kind": "machine", "who": "a small rusted garden robot",
                                                    "build": "small, squat, matte grey-brown metal chassis"}},
                   {"name": "Mara", "record": {"kind": "person", "who": "a woman in her thirties", "build": "tall"}}],
    "locations": [{"name": "ROOFTOP", "token": "flat urban rooftop, low parapet"}],
    "props": [{"name": "The Sunflower", "token": "single dried sunflower in overturned pot"},
              {"name": "The Crows", "token": "two crows on rooftop edge, black"}],
}


def _plan(shot: dict, cast: list[str], props: list[str], heading: str = "EXT. ROOFTOP - DUSK") -> dict:
    return {"shot": shot, "cast": cast, "props": props, "roles": [], "heading": heading, "set": "rooftop",
            "shot_id": "S001-01", "scene_id": "S001"}


def _spec(shot: dict, cast: list[str], props: list[str], **kw) -> dict:
    with patch("continuity_book.load", return_value=BOOK):
        return shot_layout.layout_spec(Path("."), _plan(shot, cast, props, **kw))


def _item(spec: dict, name: str) -> dict:
    return next(it for it in spec["items"] if it["name"] == name)


def test_sizes_come_from_the_book_not_a_default_person() -> None:
    spec = _spec({"type": "WS", "lens_mm": 24, "blocking": "The Robot stands centre. Mara stands right."},
                 ["The Robot", "Mara"], ["The Sunflower", "The Crows"])
    robot, mara = _item(spec, "The Robot"), _item(spec, "Mara")
    assert robot["height_m"] == 0.9 and robot["kind"] == "machine"         # "small, squat" machine, not a 1.68 m adult
    assert mara["height_m"] == 1.85                                         # "tall"
    sun, crows = _item(spec, "The Sunflower"), _item(spec, "The Crows")
    assert sun["shape"] == "plant" and sun["role"] == "prop"                # a prop, never a figure
    assert crows["shape"] == "bird" and crows["count"] == 2                 # "two crows"


def test_places_and_poses_from_the_shot_words() -> None:
    spec = _spec({"type": "MS", "lens_mm": 50, "height": "ground",
                  "composition": "The Robot occupies the left third, seated. The Sunflower stands at the right edge, "
                                 "its heavy head drooping.",
                  "blocking": "The Crows are out of focus in the far background."},
                 ["The Robot"], ["The Sunflower", "The Crows"])
    robot, sun, crows = _item(spec, "The Robot"), _item(spec, "The Sunflower"), _item(spec, "The Crows")
    assert robot["sx"] == -0.5 and robot["pose"] == "sit"
    assert sun["sx"] == 0.8 and sun["pose"] == "droop"
    assert crows["depth"] == "far"
    assert spec["camera"]["height_m"] == 0.12 and spec["camera"]["lens_mm"] == 50.0
    assert spec["edge_wall"] is True and spec["exterior"] is True


def test_relative_place_on_the_rooftop_edge_and_tiny_props() -> None:
    spec = _spec({"type": "WS", "blocking": "The Robot sits idle at left. The Sunflower stands to its right. "
                                            "The Crows are stationary on the left edge."},
                 ["The Robot"], ["The Sunflower", "The Crows", "dried leaf", "overturned pot (Sunflower container)"])
    assert _item(spec, "The Sunflower")["sx"] == round(-0.5 + 0.45, 2)
    assert _item(spec, "The Crows")["depth"] == "far"                       # "on the left edge" of the roof
    assert all(it["name"] != "dried leaf" for it in spec["items"])          # too small to lay out
    pot = _item(spec, "overturned pot (Sunflower container)")
    assert pot["shape"] == "cyl" and pot["height_m"] == 0.35                # a pot, not a second sunflower


def test_camera_frames_the_main_figure_by_shot_size() -> None:
    wide = _spec({"type": "WS", "lens_mm": 35}, ["The Robot"], [])
    close = _spec({"type": "MCU", "lens_mm": 35}, ["The Robot"], [])
    assert close["camera"]["distance_m"] < wide["camera"]["distance_m"]
    # "filling roughly half the frame height" overrides the shot size
    half = _spec({"type": "MS", "lens_mm": 50, "composition": "The Robot fills roughly half the frame height."},
                 ["The Robot"], [])
    assert abs(half["camera"]["distance_m"] - 0.9 / (0.5 * 20.25 / 50)) < 0.01


def test_spec_key_and_cache(tmp_path: Path) -> None:
    spec = _spec({"type": "WS"}, ["The Robot"], [])
    png, _dep, meta = shot_layout.layout_paths(tmp_path, "S001-01")
    assert shot_layout.cached_layout(tmp_path, "S001-01", spec) is None
    png.parent.mkdir(parents=True)
    png.write_bytes(b"x" * 200)
    meta.write_text(json.dumps({"key": shot_layout.spec_key(spec)}), encoding="utf-8")
    assert shot_layout.cached_layout(tmp_path, "S001-01", spec) == png
    changed = {**spec, "camera": {**spec["camera"], "lens_mm": 85.0}}
    assert shot_layout.cached_layout(tmp_path, "S001-01", changed) is None   # the shot changed: laid out again


def test_ensure_layouts_without_blender_draws_without_them(tmp_path: Path) -> None:
    spec = _spec({"type": "WS"}, ["The Robot"], [])
    with patch.object(blender_runner, "find_blender_executable", return_value=None):
        assert shot_layout.ensure_layouts(tmp_path, {"S001-01": spec}) == {}


def test_one_blender_run_for_the_batch(tmp_path: Path) -> None:
    specs = {sid: {**_spec({"type": "WS"}, ["The Robot"], []), "shot_id": sid} for sid in ("S001-01", "S001-02")}
    runs: list[list[str]] = []

    def fake_run(argv, **kw):
        if argv[0] != "blender.exe":                        # the Studio's own update check, from another test's server
            raise OSError("not in this test")
        runs.append(argv)
        jobs = json.loads(Path(argv[-1]).read_text(encoding="utf-8"))
        for j in jobs[:1]:                                  # the second shot fails in Blender
            Path(j["png"]).write_bytes(b"x" * 200)
        return subprocess.CompletedProcess(argv, 0, stdout=f"LAYOUT_OK {jobs[0]['shot_id']}\nLAYOUT_FAIL S001-02\n",
                                           stderr="")

    with patch.object(blender_runner, "find_blender_executable", return_value=Path("blender.exe")), \
         patch.object(blender_runner.subprocess, "run", side_effect=fake_run):
        done = shot_layout.ensure_layouts(tmp_path, specs)
        assert len(runs) == 1 and "--background" in runs[0]
        assert set(done) == {"S001-01"}
        meta = json.loads(shot_layout.layout_paths(tmp_path, "S001-01")[2].read_text(encoding="utf-8"))
        assert meta["key"] == shot_layout.spec_key(specs["S001-01"])
        # the next batch renders only what is missing
        shot_layout.ensure_layouts(tmp_path, specs)
        assert len(runs) == 2 and Path(runs[1][-1]).name.startswith("_layout_jobs_")
    assert not list(shot_layout.layout_paths(tmp_path, "x")[0].parent.glob("_layout_job*"))   # manifest cleaned up


def test_words_that_are_not_places_or_things() -> None:
    assert shot_layout.prop_size("The Lantern", "you can see it glow") == (0.4, "box")      # "can" is no tin can
    assert shot_layout.set_pieces("broken glass everywhere, a tin can", set())[0]["name"] == "tin can"
    spec = _spec({"type": "WS", "blocking": "The Robot stands right of frame."}, ["The Robot"], [])
    assert _item(spec, "The Robot")["sx"] == 0.5                                            # the frame's right


def test_layout_label_names_places_only() -> None:
    lab = shot_layout.layout_label(5, 2)
    assert lab.startswith("Image 5 is a grey 3D blocking sketch")
    assert "draw nothing of its look" in lab
    assert "every landmark in it and its light come from image 2" in lab        # the set keeps its planters
    assert "landmark" not in shot_layout.layout_label(3)                        # no set picture: nothing to name


def test_ref_limit_lets_one_keyframe_carry_five_pictures() -> None:
    from studio_app import routes_post as rp

    assert rp._ref_cap() == 4
    with rp._ref_limit(5):
        assert rp._ref_cap() == 5
    assert rp._ref_cap() == 4


def test_compiled_keyframe_sends_the_layout_as_the_last_picture(tmp_path: Path, monkeypatch) -> None:
    """The render route lays the shot out and sends it as picture N+1, named as a sketch for places only; with
    use_blender_layout false (or no Blender) the picture list is the plan's alone."""
    from studio_app import routes_post as rp
    from studio_app import keyframe_context, keyframe_store, shot_compiler

    refs = [tmp_path / "robot.png", tmp_path / "roof.png"]
    for p in refs:
        p.write_bytes(b"x" * 200)
    lay = tmp_path / "S001-01.png"
    lay.write_bytes(b"x" * 200)
    plan = {"prompt": "Image 1 is The Robot. Image 2 is the rooftop set, empty. Wide shot.", "refs": refs,
            "roles": [{"image": 1, "role": "character", "name": "The Robot", "path": str(refs[0]),
                       "label": "Image 1 is The Robot."},
                      {"image": 2, "role": "set", "name": "rooftop", "path": str(refs[1]),
                       "label": "Image 2 is the rooftop set, empty."}],
            "cast": ["The Robot"], "props": [], "set": "rooftop", "scene_id": "S001", "shot": {"type": "WS"},
            "heading": "EXT. ROOFTOP", "shot_id": "S001-01"}
    sent: list[tuple[str, list[str], int]] = []

    def fake_draw(text, out, **kw):
        sent.append((text, [p.name for p in kw["ref_images"]], rp._ref_cap()))
        out.write_bytes(b"x" * 200)
        return "sd_cli:flux2-klein-4b"

    monkeypatch.setattr(keyframe_context, "load_keyframe_project_context", lambda *_a, **_k: {})
    monkeypatch.setattr(keyframe_context, "compute_scene_seed", lambda *_a: 7)
    monkeypatch.setattr(shot_compiler, "plan_shot", lambda *_a, **_k: dict(plan, refs=list(refs)))
    monkeypatch.setattr(shot_compiler, "plan_end", lambda *_a, **_k: None)
    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_draw)
    monkeypatch.setattr(rp, "_cast_checked_picture", lambda *_a, **_k: {"ran": False})
    monkeypatch.setattr(rp, "_shot_entry", lambda *_a: {})
    monkeypatch.setattr(rp, "_shot_layout_picture", lambda *_a: lay)
    monkeypatch.setattr(rp, "_is_monochrome_project", lambda *_a: False)
    monkeypatch.setattr(keyframe_store, "record_render", lambda *_a, **_k: None)

    class Req:
        def __init__(self, body):
            self.body = body

    out = tmp_path / "kf.png"
    res = rp._render_compiled_keyframe(Req({"use_blender_layout": True}), "t", tmp_path, "S001-01", plan["prompt"],
                                       out, "/file/t/keyframes/S001-01.png", [])
    text, names, cap = sent[-1]
    assert names == ["robot.png", "roof.png", "S001-01.png"] and cap == 4      # 3 pictures: the cap stays 4
    assert "Image 2 is the rooftop set, empty. Image 3 is a grey 3D blocking sketch" in text
    assert "come from image 2, never from image 3" in text
    assert res["layout_url"].endswith("/assets/previs/layouts/S001-01.png")
    rp._render_compiled_keyframe(Req({"use_blender_layout": False}), "t", tmp_path, "S001-01", plan["prompt"],
                                 out, "/file/t/keyframes/S001-01.png", [])
    assert sent[-1][1] == ["robot.png", "roof.png"] and "blocking sketch" not in sent[-1][0]


def test_layout_and_end_picture_only_where_they_help(tmp_path: Path, monkeypatch) -> None:
    """Gemini B2/B3: with no choice made for the render, the grey layout sketch stays out for FLUX.2 Klein 4B and when
    three pictures are already sent; the end keyframe is drawn only when Step 19 is Wan2GP (the one engine that uses it),
    and a stale one is removed."""
    import json as _json
    from studio_app import routes_post as rp
    from studio_app import keyframe_context, keyframe_store, shot_compiler

    refs = [tmp_path / "robot.png", tmp_path / "roof.png"]
    for p in refs:
        p.write_bytes(b"x" * 200)
    lay = tmp_path / "S001-01.png"
    lay.write_bytes(b"x" * 200)
    plan = {"prompt": "Image 1 is The Robot. Wide shot.", "refs": refs,
            "roles": [{"image": 1, "role": "character", "name": "The Robot", "label": "Image 1 is The Robot."}],
            "cast": ["The Robot"], "props": [], "set": "rooftop", "scene_id": "S001", "shot": {"type": "WS"},
            "heading": "EXT. ROOFTOP", "shot_id": "S001-01"}
    sent: list[list[str]] = []
    ends: list[int] = []

    def fake_draw(text, out, **kw):
        sent.append([p.name for p in kw["ref_images"]])
        out.write_bytes(b"x" * 200)
        return "sd_cli:flux2-klein-9b"

    monkeypatch.setenv("STUDIO_SHOT_LAYOUTS", "1")
    monkeypatch.setattr(keyframe_context, "load_keyframe_project_context", lambda *_a, **_k: {})
    monkeypatch.setattr(keyframe_context, "compute_scene_seed", lambda *_a: 7)
    monkeypatch.setattr(shot_compiler, "plan_shot", lambda *_a, **_k: dict(plan, refs=list(refs)))
    monkeypatch.setattr(shot_compiler, "plan_end", lambda *_a, **_k: ends.append(1))
    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_draw)
    monkeypatch.setattr(rp, "_cast_checked_picture", lambda *_a, **_k: {"ran": False})
    monkeypatch.setattr(rp, "_shot_entry", lambda *_a: {})
    monkeypatch.setattr(rp, "_shot_layout_picture", lambda *_a: lay)
    monkeypatch.setattr(keyframe_store, "record_render", lambda *_a, **_k: None)

    class Req:
        def __init__(self, body):
            self.body = body

    out = tmp_path / "kf.png"
    stale = tmp_path / "S001-01.end.png"
    stale.write_bytes(b"x" * 200)
    picks = tmp_path / "step_models.json"

    def render(**body):
        rp._render_compiled_keyframe(Req(body), "t", tmp_path, "S001-01", plan["prompt"], out, "/file/t/kf.png", [])
        return sent[-1]

    picks.write_text(_json.dumps({"18": "flux2-klein-9b", "19": "ltx25"}), encoding="utf-8")
    assert render() == ["robot.png", "roof.png", "S001-01.png"]               # Klein 9B, two pictures: the sketch helps
    assert ends == [] and not stale.exists()                                   # LTX: no end picture, the old one gone
    picks.write_text(_json.dumps({"18": "flux2-klein-4b", "19": "wan2gp"}), encoding="utf-8")
    assert render() == ["robot.png", "roof.png"]                               # Klein 4B copies the grey blocks
    assert ends == [1]                                                         # Wan2GP animates to the end picture
    refs.append(tmp_path / "set.png")
    refs[-1].write_bytes(b"x" * 200)
    assert render(engine="flux2-klein-9b") == ["robot.png", "roof.png", "set.png"]   # three pictures already
    assert render(engine="flux2-klein-9b", use_blender_layout=True)[-1] == "S001-01.png"   # asked for: it goes in


def test_set_landmarks_stand_behind_the_action() -> None:
    book = {**BOOK, "locations": [{"name": "ROOFTOP", "token": "flat urban rooftop; three empty planters in a row, "
                                                               "overturned pots, dead tomato vines"}]}
    with patch("continuity_book.load", return_value=book):
        spec = shot_layout.layout_spec(Path("."), _plan({"type": "WS"}, ["The Robot"], ["The Sunflower"]))
    pieces = [it for it in spec["items"] if it["role"] == "set"]
    planter = next(it for it in pieces if it["name"] == "planter")
    assert planter["count"] == 3 and planter["depth"] == "back" and planter["shape"] == "box"
    assert any(it["name"] == "pot" for it in pieces)
    assert not any(it["shape"] in ("plant", "bird") for it in pieces)       # vines and birds are not set pieces
    assert shot_layout.set_pieces("a bare white room", set()) == []
