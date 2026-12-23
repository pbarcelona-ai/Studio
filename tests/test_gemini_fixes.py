"""The verified items of the Gemini assessment (2026-12-22): pictures (B1, B4-B6, B9), voices (C3), settings (D2/D3)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]

import step_layout  # noqa: E402
from studio_app import pipeline_engines, props_backdrops, shot_compiler, step_standards  # noqa: E402


def test_rain_stays_outside_an_indoor_room():
    """B1: the dry-room guard was only in the old keyframe builder; the compiled one sent the rain streaks as written."""
    p = shot_compiler.dry_interior("Tommy at the window with rain streaks running down its panes.", "INT. LIVING ROOM - DAY")
    assert "rain streaks" not in p and p.endswith("the room, its floor and its people are dry.")
    assert shot_compiler.dry_interior("Rain falls on the road.", "EXT. ROAD - DAY") == "Rain falls on the road."
    assert shot_compiler.dry_interior("Rain on the roof.", "INT./EXT. CAR - NIGHT") == "Rain on the roof."
    assert shot_compiler.dry_interior("Tommy sits.", "INT. LIVING ROOM - DAY") == "Tommy sits."


def test_a_prop_picture_is_matched_by_whole_words():
    """B4: "ring" took the ring's picture for "rings", "ball" for "ballroom"."""
    assert shot_compiler._same_words("red ball", "the red ball")
    assert shot_compiler._same_words("the red ball", "red ball")
    assert not shot_compiler._same_words("ring", "saturn rings")
    assert not shot_compiler._same_words("ball", "ballroom")


def test_window_glass_planet_rings_likenesses_and_wardrobe_are_not_props():
    """B5: Tommy and Judah got Glass, Rings and Ball props from the viewscreen, Saturn and "the sun, a golden ball"."""
    text = ("Tommy presses his nose against the viewscreen glass. Saturn and its rings fill the view. The sun, a golden "
            "ball, rises. Judah wears a helmet. Tommy finds a ring in the box. Mom pours a glass of milk. Tommy tips his hat.")
    assert [n for n, _s in props_backdrops.extract_hero_props([("S1", text)])] == ["Ring", "Box", "Glass"]


def test_the_style_phrase_keeps_the_look_not_just_eight_words(tmp_path):
    """B6: "polished theatrical 3D CGI animated film still" was all a keyframe was told of the look."""
    root = step_layout.project_path(tmp_path)
    root.mkdir(parents=True, exist_ok=True)
    (root / "global_params.json").write_text(json.dumps({"positives": (
        "16-bit pixel art, crisp hard pixel edges, limited 32-colour palette, dithered shading, flat side lighting "
        "photographed on 35mm, chunky outlines, parallax layers, retro console sprite proportions, no anti-aliasing")}))
    phrase = shot_compiler.style_phrase(tmp_path)
    assert phrase.startswith("16-bit pixel art, crisp hard pixel edges, limited 32-colour palette, dithered shading")
    assert "flat side lighting" in phrase and "35mm" not in phrase
    assert len(phrase.split()) <= shot_compiler.STYLE_WORDS


def test_pixel_art_is_resized_pixel_by_pixel(tmp_path):
    """B9: the upscale's last resize was always Lanczos, which blurred a pixel-art film's grid."""
    gp = step_layout.project_path(tmp_path) / "global_params.json"
    gp.parent.mkdir(parents=True, exist_ok=True)
    gp.write_text(json.dumps({"look": "pixel_art_16bit"}))
    assert pipeline_engines.scale_flags(tmp_path) == "neighbor"
    gp.write_text(json.dumps({"look": "pixar_3d"}))
    assert pipeline_engines.scale_flags(tmp_path) == "lanczos"


def test_a_boy_with_the_childs_voice_is_still_a_boy():
    """C3: the book's "child" voice is Kokoro's af_sky, and who_speaks took its "f" for a girl: Tommy spoke as a woman."""
    assert pipeline_engines.who_speaks("child, a 5-year-old boy", "af_sky") == ("man", "child")
    assert pipeline_engines.who_speaks("a boy who loves his mother", "af_sky") == ("man", "child")
    assert pipeline_engines.who_speaks("a girl and her brother", "am_puck") == ("woman", "child")
    assert pipeline_engines.who_speaks("", "af_bella") == ("woman", "adult")
    taken: dict = {}
    assert pipeline_engines.qwen_voice_cast("child, a 5-year-old boy", "af_sky", taken, "TOMMY") == "Dylan"


def test_the_page_casts_children_by_age_and_never_falls_back_to_claude():
    """C3 (page) and D3: a young voice comes from a child's pool; unticking the local writer never picks Claude."""
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert "const boyPool" in js and "const girlPool" in js and "if (isFemale && isYoung)" in js
    models = (ROOT / "web" / "static" / "js" / "models.js").read_text(encoding="utf-8")
    assert 'let engineBeforeLocal = "";' in models and 'engineBeforeLocal = "claude"' not in models


def test_the_minimax_engines_are_known():
    """D2: a Step 19 pick of MiniMax H3 (Pika H3 Flex) was flagged as an engine Studio does not know."""
    assert {"pika_h3_flex", "pika_h3_flex_turbo", "ltx25_uncensored"} <= step_standards.KNOWN_ENGINES


def test_the_make_full_film_window_starts_with_no_music():
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert '<option value="none" selected>No background music</option>' in js
    assert '<option value="drama" selected>' not in js
