"""Tests for Step 12 (shot_list.py) live upstream sync and cache invalidation."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import shot_list  # noqa: E402


def _seed_project(tmp_path: Path) -> Path:
    pdir = tmp_path / "demo_book"
    (pdir / "adaptation").mkdir(parents=True)
    (pdir / "screenplay").mkdir(parents=True)
    (pdir / "readin").mkdir(parents=True)

    (pdir / "production.json").write_text(json.dumps({"aspect": "16:9", "rating": "PG", "target_minutes": 1}), encoding="utf-8")
    (pdir / "demo_book.json").write_text(
        json.dumps(
            {
                "characters": [
                    {
                        "name": "Tommy",
                        "token": "stale book token",
                        "voice": "alto",
                        "personality": {"tone": "curious"},
                    },
                    {
                        "name": "Ghost Extra",
                        "token": "should be removed",
                        "voice": "tenor",
                        "personality": {"tone": "quiet"},
                    },
                ],
                "locations": [
                    {"name": "Old Porch", "token": "weathered wooden porch"},
                    {"name": "Kitchen", "token": "warm tiled kitchen"},
                ],
                "props": [{"name": "Red Mug", "token": "chipped ceramic mug"}],
            }
        ),
        encoding="utf-8",
    )
    (pdir / "adaptation" / "adaptation.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "id": "S001",
                        "seconds": 12,
                        "location": "Kitchen",
                        "time_of_day": "MORNING",
                        "characters": ["Tommy"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (pdir / "screenplay" / "scene-S001.json").write_text(
        json.dumps(
            {
                "id": "S001",
                "heading": "INT. KITCHEN - MORNING",
                "edited": False,
                "elements": [{"type": "action", "text": "Tommy reaches for the mug."}],
            }
        ),
        encoding="utf-8",
    )
    (pdir / "readin" / "screenplay.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "heading": "INT. OLD PORCH - NIGHT",
                        "block": {
                            "characters": ["Tommy", "Ghost Extra"],
                            "location": "Old Porch",
                            "time_of_day": "NIGHT",
                            "wardrobe": {"Tommy": "stale pajamas from readin"},
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return pdir


def test_scenes_of_strips_stale_wardrobe_even_when_unedited(tmp_path: Path) -> None:
    pdir = _seed_project(tmp_path)
    scenes = shot_list.scenes_of(pdir)
    assert len(scenes) == 1
    blk = scenes[0]["block"]
    assert "wardrobe" not in blk
    assert blk["location"] == "Kitchen"
    assert blk["characters"] == ["Tommy"]
    assert blk["time_of_day"] == "MORNING"


def test_live_continuity_book_syncs_step08_cast_step07_props_and_step11_deletions(tmp_path: Path) -> None:
    pdir = _seed_project(tmp_path)
    (pdir / "cast_removed.json").write_text(json.dumps({"removed": ["ghost extra"]}), encoding="utf-8")
    (pdir / "sets_deleted.json").write_text(json.dumps({"deleted": ["old porch"]}), encoding="utf-8")
    (pdir / "props_backdrops.json").write_text(
        json.dumps(
            {
                "items": [
                    {"name": "Red Mug", "kind": "prop", "prompt": "glossy crimson ceramic mug with gold rim"},
                    {"name": "Brass Key", "kind": "prop", "prompt": "antique skeleton key"},
                    {"name": "Starfield", "kind": "backdrop", "prompt": "deep cobalt night sky"},
                ]
            }
        ),
        encoding="utf-8",
    )

    fake_chars = [{"name": "Tommy"}, {"name": "Maya"}, {"name": "Ghost Extra"}]
    fake_dossiers = {
        "Tommy": {"name": "Tommy", "visual_token": "8-year-old boy in navy hoodie"},
        "Maya": {"name": "Maya", "description": "tall woman with silver braid"},
    }

    with (
        patch("character_tokens.list_characters", return_value=fake_chars),
        patch("character_tokens.load_character", side_effect=lambda _slug, n: fake_dossiers.get(n)),
    ):
        raw_book = json.loads((pdir / "demo_book.json").read_text(encoding="utf-8"))
        live = shot_list.live_continuity_book(pdir, raw_book)

    names = [c["name"] for c in live["characters"]]
    assert names == ["Tommy", "Maya"]
    assert live["characters"][0]["token"] == "8-year-old boy in navy hoodie"
    assert live["characters"][1]["token"] == "tall woman with silver braid"

    loc_names = [loc["name"] for loc in live["locations"]]
    assert "Old Porch" not in loc_names
    assert "Kitchen" in loc_names
    assert "Starfield" in loc_names

    props_map = {p["name"]: p["token"] for p in live["props"]}
    assert props_map["Red Mug"] == "glossy crimson ceramic mug with gold rim"
    assert props_map["Brass Key"] == "antique skeleton key"


def test_scene_set_and_props_context_filters_deleted_sets_and_includes_live_props(tmp_path: Path) -> None:
    pdir = _seed_project(tmp_path)
    (pdir / "sets_custom.json").write_text(
        json.dumps(
            {
                "Old Porch": {"description": "deleted porch set", "lighting": "moonlight"},
                "Kitchen": {"description": "sunlit farmhouse kitchen with oak island", "lighting": "warm morning"},
            }
        ),
        encoding="utf-8",
    )
    (pdir / "sets_deleted.json").write_text(json.dumps({"deleted": ["old porch"]}), encoding="utf-8")
    (pdir / "props_backdrops.json").write_text(
        json.dumps({"items": [{"name": "Brass Key", "kind": "prop", "prompt": "antique skeleton key"}]}),
        encoding="utf-8",
    )

    book = json.loads((pdir / "demo_book.json").read_text(encoding="utf-8"))
    ctx = shot_list.scene_set_and_props_context(
        pdir,
        {"id": "S001", "heading": "INT. KITCHEN - MORNING", "block": {"location": "Kitchen"}},
        book,
    )
    assert "sunlit farmhouse kitchen with oak island" in ctx
    assert "Brass Key: antique skeleton key" in ctx
    assert "deleted porch set" not in ctx


def test_scene_key_invalidates_on_seconds_rules_and_wardrobe() -> None:
    sc = {"heading": "INT. KITCHEN - MORNING", "elements": [], "block": {"location": "Kitchen"}, "seconds": 12}
    book = {"characters": [{"name": "Tommy", "token": "boy"}]}
    k1 = shot_list.scene_key(sc, book, "set-a", rules="Aspect ratio 16:9.", wardrobe_context="")
    k2 = shot_list.scene_key({**sc, "seconds": 24}, book, "set-a", rules="Aspect ratio 16:9.", wardrobe_context="")
    k3 = shot_list.scene_key(sc, book, "set-a", rules="Aspect ratio 9:16.", wardrobe_context="")
    k4 = shot_list.scene_key(sc, book, "set-a", rules="Aspect ratio 16:9.", wardrobe_context="yellow raincoat")
    assert len({k1, k2, k3, k4}) == 4


def test_write_uses_live_wardrobe_and_force_rebuilds_cache(tmp_path: Path) -> None:
    pdir = _seed_project(tmp_path)
    (pdir / "wardrobe_states.json").write_text(
        json.dumps({"Tommy": [{"scenes": "S001", "location": "Kitchen", "wardrobe": "bright yellow raincoat"}]}),
        encoding="utf-8",
    )

    prompts_seen: list[str] = []

    def fake_ask(prompt: str, _roles, label: str, _check):
        if label.startswith("shot list: scene"):
            prompts_seen.append(prompt)
            return {
                "breakdown": {"intent": "a", "emotional_beat": "b", "blocking": "c", "performance": "d"},
                "shots": [
                    {
                        "type": "MS",
                        "lens_mm": 35,
                        "height": "eye",
                        "angle": "straight",
                        "movement": "static",
                        "composition": "Tommy at table",
                        "lighting": "warm",
                        "blocking": "stands",
                        "action": "reaches",
                        "expression": "curious",
                        "dialogue": "",
                        "sound": "room tone",
                        "seconds": 12,
                        "transition": "cut",
                        "priority": 1,
                        "characters": ["Tommy"],
                        "props": ["Red Mug"],
                        "source": "ai",
                    }
                ],
            }
        return {"issues": []}

    with (
        patch("character_tokens.list_characters", return_value=[]),
        patch("character_tokens.load_character", return_value=None),
    ):
        shot_list.write(pdir, fake_ask, say=lambda _m: None, force=False)
        assert len(prompts_seen) == 1
        assert "bright yellow raincoat" in prompts_seen[0]

        # Cached run should not re-call ask for scene
        shot_list.write(pdir, fake_ask, say=lambda _m: None, force=False)
        assert len(prompts_seen) == 1

        # force=True (Sync & Rebuild) must bypass cache and re-call ask
        shot_list.write(pdir, fake_ask, say=lambda _m: None, force=True)
        assert len(prompts_seen) == 2
