"""Tests for Step 18 keyframe live sync (cast_removed/sets_deleted) and the forward auto-cascade."""
from __future__ import annotations

import pytest

import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import keyframe_context, step_numbers, upstream_policy, workflow_sync  # noqa: E402


def _seed_kf_project(tmp_path: Path) -> Path:
    pd = tmp_path / "kf_demo"
    (pd / "shots").mkdir(parents=True)
    (pd / "keyframes").mkdir(parents=True)
    (pd / "keyframes" / "S001-01.png").write_bytes(b"png-bytes" * 30)

    (pd / "kf_demo.json").write_text(
        json.dumps(
            {
                "characters": [
                    {"name": "Tommy", "token": "8-year-old boy in red shirt"},
                    {"name": "Ghost Extra", "token": "deleted background extra"},
                ],
                "locations": [
                    {"name": "Deleted Attic", "token": "dusty attic with broken mirror"},
                    {"name": "Kitchen", "token": "sunny kitchen with oak table"},
                ],
                "props": [{"name": "Blue Mug", "token": "ceramic blue mug"}],
            }
        ),
        encoding="utf-8",
    )
    (pd / "cast_removed.json").write_text(json.dumps({"removed": ["ghost extra"]}), encoding="utf-8")
    (pd / "sets_deleted.json").write_text(json.dumps({"deleted": ["deleted attic"]}), encoding="utf-8")
    (pd / "sets_custom.json").write_text(
        json.dumps(
            {
                "Deleted Attic": {"description": "should not appear", "lighting": "dim"},
                "Kitchen": {"description": "bright farmhouse kitchen with oak island", "lighting": "morning sun"},
            }
        ),
        encoding="utf-8",
    )
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "id": "S001",
                        "heading": "INT. KITCHEN - MORNING",
                        "shots": [
                            {
                                "n": 1,
                                "type": "MS",
                                "lens_mm": 35,
                                "composition": "Tommy stands by the island",
                                "action": "Tommy picks up the Blue Mug",
                                "lighting": "morning sun",
                                "characters": ["Tommy"],
                                "props": ["Blue Mug"],
                            },
                            {
                                "n": 2,
                                "type": "CU",
                                "lens_mm": 50,
                                "composition": "Tommy smiles",
                                "action": "Tommy sips tea",
                                "lighting": "warm",
                                "characters": ["Tommy"],
                                "props": [],
                            },
                            {
                                "n": 3,
                                "type": "WS",
                                "lens_mm": 24,
                                "composition": "Wide shot of kitchen",
                                "action": "Tommy waves",
                                "lighting": "bright",
                                "characters": ["Tommy"],
                                "props": [],
                            },
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return pd


def test_keyframe_context_filters_cast_removed_and_sets_deleted(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    with (
        patch("character_tokens.list_characters", return_value=[{"name": "Tommy"}, {"name": "Ghost Extra"}]),
        patch("character_tokens.load_character", side_effect=lambda _s, n: {"name": n, "visual_token": f"dossier:{n}"}),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)

    assert "tommy" in ctx["cast_profiles"]
    assert "ghost extra" not in ctx["cast_profiles"]
    assert "deleted attic" not in ctx["locations"]
    assert "kitchen" in ctx["locations"]
    assert "bright farmhouse kitchen with oak island" in ctx["locations"]["kitchen"]["token"]


def test_sync_unlocked_prompts_respects_locked_and_user_edited(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    (pd / "keyframes_v2.json").write_text(
        json.dumps(
            {
                "prompts": {
                    "S001-01": "stale auto prompt",
                    "S001-02": "my custom user prompt",
                    "S001-03": "locked prompt",
                },
                "locked": ["S001-03"],
                "user_edited": ["S001-02"],
            }
        ),
        encoding="utf-8",
    )

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        res_auto = keyframe_context.sync_unlocked_prompts("kf_demo", pd, overwrite_user_edited=False)
        assert res_auto["updated"] == 1
        assert res_auto["skipped_locked"] == 1
        assert res_auto["skipped_user_edited"] == 1

        doc = json.loads((pd / "keyframes_v2.json").read_text(encoding="utf-8"))
        assert "bright farmhouse kitchen with oak island" in doc["prompts"]["S001-01"]
        assert doc["prompts"]["S001-02"] == "my custom user prompt"
        assert doc["prompts"]["S001-03"] == "locked prompt"

        res_force = keyframe_context.sync_unlocked_prompts("kf_demo", pd, overwrite_user_edited=True)
        assert res_force["updated"] == 2
        assert res_force["skipped_locked"] == 1
        doc2 = json.loads((pd / "keyframes_v2.json").read_text(encoding="utf-8"))
        assert "bright farmhouse kitchen with oak island" in doc2["prompts"]["S001-02"]
        assert doc2["prompts"]["S001-03"] == "locked prompt"


def test_auto_cascade_sync_flows_forward_and_refreshes_keyframes(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    (pd / "keyframes_v2.json").write_text(json.dumps({"prompts": {"S001-01": "old prompt"}}), encoding="utf-8")

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        # Approving the Cast (Step 11) updates the Shot List (13) and Keyframes (18), never the Continuity Book (08)
        with upstream_policy.approving(step_numbers.CAST):
            res = workflow_sync.auto_cascade_sync(pd, "kf_demo", step_numbers.CAST, force=False)

    assert res["status"] == "ok"
    assert step_numbers.CONTINUITY not in res["synced_steps"]
    assert step_numbers.SHOTS in res["downstream_steps"]
    assert step_numbers.KEYFRAMES in res["downstream_steps"]
    assert res["keyframes_updated"] == 3
    doc = json.loads((pd / "keyframes_v2.json").read_text(encoding="utf-8"))
    assert "bright farmhouse kitchen with oak island" in doc["prompts"]["S001-01"]
    queue = workflow_sync.load_queue(pd)
    assert str(step_numbers.KEYFRAMES) in (queue.get("step_versions") or {})


def test_empty_room_first_shot_locks_init_image_to_static_set_plate(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    (pd / "assets" / "sets").mkdir(parents=True)
    set_plate = pd / "assets" / "sets" / "kitchen.png"
    set_plate.write_bytes(b"SETPLATE" * 50)
    sl_data = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    sl_data["scenes"][0]["shots"][0]["characters"] = []

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        refs = keyframe_context.collect_render_references(
            ctx,
            "S001-01",
            "Wide establishing shot of empty kitchen",
            sl_data,
            pd / "keyframes",
            {},
        )

    assert refs["init_image"] == set_plate
    assert refs["init_strength"] == 0.35


def test_keyframe_prompt_is_succinct_no_camera_movement_and_uses_the_picked_set_view(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    (pd / "assets" / "sets").mkdir(parents=True)
    main_plate = pd / "assets" / "sets" / "kitchen.png"
    main_plate.write_bytes(b"MAIN" * 50)
    angle_plate = pd / "assets" / "sets" / "kitchen__view_corner.png"
    angle_plate.write_bytes(b"ANGLE" * 50)

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        shot = {
            "n": 2,
            "type": "MS",
            "lens_mm": 40,
            "height": "eye",
            "angle": "slight three-quarter",
            "movement": "truck",
            "composition": (
                "cinematic 3D animated film still, MS shot (40mm lens, truck camera movement). "
                "LOCKED LOCATION (INT. KITCHEN - MORNING): Huge off-camera room inventory. "
                "The camera frames the oak island and blue mug."
            ),
            "blocking": "Camera passes the island",
            "action": "Stillness",
            "lighting": "Morning sun",
            "characters": [],
            "props": ["Blue Mug"],
        }
        info = keyframe_context.build_shot_keyframe_info(shot, "S001", "INT. KITCHEN - MORNING", ctx)
        p = info["default_prompt"]
        assert "camera movement" not in p.lower()
        assert "Huge off-camera room inventory" not in p
        assert "the kitchen from image 1" in p                                     # the set plate by its role
        assert "Set: Kitchen (match attached reference)" in info["legacy_prompt"]
        assert "The camera frames the oak island and blue mug" in p

        sl_data = {"scenes": [{"id": "S001", "heading": "INT. KITCHEN - MORNING", "shots": [shot]}]}
        refs = keyframe_context.collect_render_references(ctx, "S001-02", p, sl_data, pd / "keyframes", {})
        assert main_plate in refs["ref_imgs"] and angle_plate not in refs["ref_imgs"]       # never a view nobody asked for
        (pd / "sets_views.json").write_text(json.dumps({"sets": {"kitchen": {"name": "Kitchen", "views": [
            {"id": "corner", "label": "Corner", "converted_image": "assets/sets/kitchen__view_corner.png"}]}}}), encoding="utf-8")
        ctx.pop("_set_view_options", None)
        shot["set_view"] = "kitchen/corner"
        refs = keyframe_context.collect_render_references(ctx, "S001-02", p, sl_data, pd / "keyframes", {})
        assert angle_plate in refs["ref_imgs"] and main_plate not in refs["ref_imgs"]
        assert "TV stand" not in refs["continuity_prefix"]


def test_succinct_image_prompt_deduplicates_and_strips_camera_motion() -> None:
    from studio_app import routes_post

    raw = (
        "3d animated style, MS shot (40mm, truck camera movement). "
        "Tommy holds a blue mug. "
        "Tommy holds a blue mug. "
        + ("Extra filler word " * 40)
    )
    out = routes_post._succinct_image_prompt(raw)
    assert "camera movement" not in out.lower()
    assert out.count("Tommy holds a blue mug.") == 1
    assert out.count("Extra filler word") == 40


def test_sync_beats_from_screenplay_populates_act_beat_names_and_descriptions(tmp_path: Path) -> None:
    import adaptation

    pd = tmp_path / "beats_demo"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "screenplay" / "scene-S001.json").write_text(
        json.dumps(
            {
                "id": "S001",
                "heading": "INT. KITCHEN - MORNING",
                "elements": [{"type": "action", "text": "Tommy pours cereal into a bowl."}],
            }
        ),
        encoding="utf-8",
    )
    res = adaptation.sync_beats_from_screenplay(pd)
    assert res["synced"] is True
    beats_doc = json.loads((pd / "readin" / "beats.json").read_text(encoding="utf-8"))
    act0 = beats_doc["acts"][0]
    beat0 = act0["beats"][0]
    assert beat0["n"] == 1
    assert "S001" in beat0["name"]
    assert "Tommy pours cereal" in beat0["description"]


def test_v2_keyframes_computes_cumulative_movie_timeline_timecodes(tmp_path: Path) -> None:
    from studio_app import routes_get
    from studio_app.api import Request

    pd = _seed_kf_project(tmp_path)
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "id": "S001",
                        "heading": "INT. KITCHEN - MORNING",
                        "shots": [
                            {"n": 1, "type": "WS", "seconds": 3.5},
                            {"n": 2, "type": "MS", "seconds": 5.0},
                        ],
                    },
                    {
                        "id": "S002",
                        "heading": "EXT. YARD - DAY",
                        "shots": [
                            {"n": 1, "type": "CU", "seconds": 4.0},
                        ],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    with (
        patch.object(routes_get, "pdir", return_value=pd),
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        res = routes_get._v2_keyframes(Request(query={"project": "kf_demo"}))

    s1, s2 = res["scenes"]
    assert s1["timeline_start"] == 0.0
    assert s1["timeline_end"] == 8.5
    assert s1["shots"][0]["timeline_range"] == "00:00.0 – 00:03.5"
    assert s1["shots"][1]["timeline_range"] == "00:03.5 – 00:08.5"
    assert s2["timeline_start"] == 8.5
    assert s2["timeline_end"] == 12.5
    assert s2["shots"][0]["timeline_range"] == "00:08.5 – 00:12.5"


def test_deleting_duplicate_the_living_room_does_not_hide_active_living_room_set(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    (pd / "assets" / "sets").mkdir(parents=True)
    lr_png = pd / "assets" / "sets" / "living_room.png"
    lr_png.write_bytes(b"LIVINGROOM" * 50)
    (pd / "sets_deleted.json").write_text(json.dumps({"deleted": ["the living room"]}), encoding="utf-8")
    (pd / "sets_custom.json").write_text(
        json.dumps({"living room": {"description": "warm living room with gray sofa", "lighting": "overcast"}}),
        encoding="utf-8",
    )

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        loc_tok, set_img, _names = keyframe_context.match_location_context(ctx, "INT. LIVING ROOM - DAY")

    assert "gray sofa" in loc_tok
    assert set_img == lr_png


def test_animal_and_empty_shots_keep_subjects_first_and_strip_human_skin_boilerplate(tmp_path: Path) -> None:
    pd = _seed_kf_project(tmp_path)
    (pd / "global_params.json").write_text(
        json.dumps(
            {
                "look": "pixar_3d",
                "positives": "3D CGI film still, subsurface-scattered skin, groomed hair strands, woven fabric shaders, warm light",
            }
        ),
        encoding="utf-8",
    )
    (pd / "kf_demo.json").write_text(
        json.dumps(
            {
                "characters": [{"name": "The Fox", "token": "red fox with white-tipped brush tail"}],
                "locations": [{"name": "Meadow", "token": "Sentence one tall golden grass. Sentence two trees. Sentence three extra far ridge."}],
                "props": [],
            }
        ),
        encoding="utf-8",
    )

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        shot = {
            "n": 2,
            "type": "WS",
            "lens_mm": 35,
            "composition": "The Fox sprints across the field",
            "action": "Panther chases behind",
            "lighting": "Golden hour",
            "characters": ["The Fox"],
            "props": [],
        }
        info = keyframe_context.build_shot_keyframe_info(shot, "S001", "EXT. MEADOW - DAY", ctx)

    p = info["default_prompt"]                  # the compiled prompt (shot_compiler)
    assert "subsurface-scattered skin" not in p
    assert "groomed hair strands" not in p
    assert "woven fabric shaders" not in p
    assert "The Fox" in p and "meadow" in p.lower()
    legacy = info["legacy_prompt"]              # the old builder (prompt_mode "legacy") keeps its own order
    assert legacy.index("Characters: The Fox") < legacy.index("Set (Meadow):")
    assert "Sentence three extra far ridge" in legacy         # the whole set text


def test_empty_pov_shot_says_nobody_is_in_frame(tmp_path: Path) -> None:
    """A POV shot with no characters named the fox ("Fox's POV") and the model drew the fox staring at camera."""
    pd = _seed_kf_project(tmp_path)
    (pd / "kf_demo.json").write_text(
        json.dumps({"characters": [{"name": "The Fox", "token": "red fox"}],
                    "locations": [{"name": "Meadow", "token": "tall golden grass"}], "props": []}),
        encoding="utf-8",
    )
    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        pov = {"n": 2, "type": "POV", "lens_mm": 50, "composition": "Fox's POV across the open field to the stone.",
               "characters": [], "props": []}
        info = keyframe_context.build_shot_keyframe_info(pov, "S001", "EXT. MEADOW - DAY", ctx)
        with_fox = dict(pov, characters=["The Fox"])
        info_fox = keyframe_context.build_shot_keyframe_info(with_fox, "S001", "EXT. MEADOW - DAY", ctx)

    assert info["default_prompt"].startswith("EMPTY FRAME:")
    assert not info_fox["default_prompt"].startswith("EMPTY FRAME:")


def test_shadow_only_cast_is_not_drawn_in_full(tmp_path: Path) -> None:
    """'BLACK PANTHER (shadow only)' got the panther's description + turnaround and the model drew the panther."""
    pd = _seed_kf_project(tmp_path)
    (pd / "kf_demo.json").write_text(
        json.dumps({"characters": [{"name": "The Fox", "token": "red fox"}, {"name": "Panther", "token": "black panther"}],
                    "locations": [{"name": "Meadow", "token": "tall golden grass"}], "props": []}),
        encoding="utf-8",
    )
    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        ctx = keyframe_context.load_keyframe_project_context("kf_demo", pd)
        shot = {"n": 1, "type": "MS", "lens_mm": 50, "composition": "The fox runs; the panther's shadow closes in.",
                "characters": ["The Fox", "Panther (shadow only)"], "props": []}
        info = keyframe_context.build_shot_keyframe_info(shot, "S001", "EXT. MEADOW - DAY", ctx)
        refs = keyframe_context.collect_render_references(
            ctx, "S001-01", info["default_prompt"], {"scenes": [{"id": "S001", "heading": "EXT. MEADOW - DAY", "shots": [shot]}]},
            pd / "keyframes", {},
        )

    assert info["characters"] == ["The Fox"]
    assert "Panther is NOT in frame: only its shadow" in info["default_prompt"]
    assert "black panther" not in info["default_prompt"]  # no full description of the unseen panther
    assert refs["resolved_characters"] == ["The Fox"]
    assert keyframe_context.offscreen_shot_characters({"characters": ["MOM (O.S.)", "DAD"]}) == [("MOM", "o.s.")]
