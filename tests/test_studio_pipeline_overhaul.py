from __future__ import annotations

import io
import json
import sys
import wave
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)


# ---------------------------------------------------------------------------
# 1. Local-only default engine, VRAM-aware Ollama selection, FLUX.2 9B ranking
# ---------------------------------------------------------------------------


def test_local_only_default_engine_and_vram_selection(monkeypatch):
    import urllib.request
    import bookkit
    from studio_app import steps

    monkeypatch.delenv("STUDIO_ALLOW_CLOUD_AI", raising=False)
    monkeypatch.delenv("STUDIO_DEFAULT_ENGINE", raising=False)
    monkeypatch.delenv("STUDIO_LOCAL_MODEL", raising=False)
    assert steps.default_engine() == "local"
    assert bookkit.strict_local_only() is True

    # Simulate a 24 GB GPU with both a 36 GB model (over budget) and a 17 GB model (fits <= 90%)
    payload = json.dumps({
        "models": [
            {"name": "qwen4:latest", "size": 36 * (1024**3)},
            {"name": "qwen3.8:27b", "size": 17 * (1024**3)},
        ]
    }).encode("utf-8")

    class FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return payload

    with mock.patch.object(bookkit, "_local_vram_gb", return_value=24.0), mock.patch.object(
        urllib.request, "urlopen", return_value=FakeResp()
    ):
        picked = bookkit.default_local_model()
        assert picked == "qwen3.8:27b"


def test_flux2_klein_9b_ranked_above_4b(tmp_path):
    from local_runners import sd_cli_runner

    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    # Create dummy weights for both 4b and 9b
    (models_dir / "flux-2-klein-4b-Q8_0.gguf").write_bytes(b"0")
    (models_dir / "flux-2-klein-9b-Q8_0.gguf").write_bytes(b"0")
    (models_dir / "Qwen3-4B-Instruct-2507-UD-Q4_K_XL.gguf").write_bytes(b"0")
    (models_dir / "Qwen3-8B-UD-Q4_K_XL.gguf").write_bytes(b"0")
    (models_dir / "flux2_ae.safetensors").write_bytes(b"0")

    runner = sd_cli_runner.SdCliRunner(models_dir=models_dir)
    ready = runner.ready_models()
    assert "flux2-klein-9b" in ready
    assert "flux2-klein-4b" in ready
    assert ready.index("flux2-klein-9b") < ready.index("flux2-klein-4b")


# ---------------------------------------------------------------------------
# 2. Universal Input Classifier & Closed-World Script Lock
# ---------------------------------------------------------------------------


def test_universal_input_classifier_and_newline_preservation(tmp_path):
    import sources

    script = "INT. BRIDGE - DAY\n\nTOMMY\n(whispering)\nLook at Saturn!\n\nJUDAH\nAmazing!\n"
    assert sources.looks_like_screenplay(script) is True
    assert sources.classify_input_mode(script) == "locked_script"
    assert sources.classify_input_mode("A dog finds a red ball in the park.") == "one_line_prompt"

    # parse_fountain handles CHARACTER: dialogue as well as standard Fountain cues
    colon_script = "INT. ROOM - DAY\n\nTOMMY: Hello there!\nJUDAH: Hi Tommy!\n"
    parsed = sources.parse_fountain(colon_script)
    elems = [el for sc in parsed for el in sc.get("elements") or []]
    assert any(el.get("type") == "dialogue" and "Hello there!" in (el.get("text") or "") for el in elems)


def test_read_it_in_strict_short_and_closed_world_shot_lock(tmp_path):
    import read_it_in
    import shot_list

    # >= 120 words should NOT be expanded by development()
    long_prose = " ".join(["word"] * 130)
    calls = []

    def fake_ask(prompt, role, tag, check=None):
        calls.append(tag)
        if "coverage" in tag:
            return {"title": "Shuttle", "logline": "A shuttle test", "tone": "warm", "characters": [], "themes": []}
        return {}

    r = read_it_in.ReadItIn(tmp_path, fake_ask, say=lambda *a: None)
    r.stamp = "test-stamp"
    r.settings = {**r.settings, "faithfulness": "strict", "target_minutes": 3.0}
    assert r.development({"text": long_prose, "thin": True}, {"length": "too_short"}) is None
    assert calls == []

    # run_existing preserves parentheticals & silent cast without AI critique rewrites
    sp_text = "INT. SHUTTLE - DAY\n\nTOMMY\n(grinning)\nReady!\n\nJUDAH waves.\n"
    import sources
    parsed_sp = sources.parse_fountain(sp_text)
    res = r.run_existing({"title": "Shuttle", "text": sp_text, "pieces": [], "scripts": [{"name": "s01.fountain", "scenes": parsed_sp}]})
    assert res.get("scenes", 0) >= 1
    sp_doc = json.loads((r.dir / "screenplay.json").read_text(encoding="utf-8"))
    elems = sp_doc[0].get("elements") if isinstance(sp_doc, list) else (sp_doc.get("scenes") or [{}])[0].get("elements") or []
    assert any(
        "grinning" in (e.get("note") or "")
        or (e.get("type") == "parenthetical" and "grinning" in (e.get("text") or ""))
        for e in elems
    )
    assert not any("critique" in c or "revise" in c for c in calls)

    # _enforce_closed_world_scene strips invented characters and aligns dialogue verbatim
    scene_sp = {
        "heading": "INT. SHUTTLE - DAY",
        "elements": [
            {"type": "dialogue", "character": "TOMMY", "text": "Look at Saturn!"},
        ],
    }
    shots = [
        {"characters": ["TOMMY", "INVENTED_ALIEN"], "dialogue": [{"who": "TOMMY", "line": "Paraphrased line!"}]},
    ]
    book = {"characters": [{"name": "TOMMY"}, {"name": "JUDAH"}]}
    locked = shot_list._enforce_closed_world_scene(shots, scene_sp, book)
    assert locked[0]["characters"] == ["TOMMY"]
    dlg = locked[0].get("dialogue")
    if isinstance(dlg, list):
        assert dlg[0]["line"] == "Look at Saturn!"
    else:
        assert "Look at Saturn!" in str(dlg)


# ---------------------------------------------------------------------------
# 3. Background Music Disabled by Default & Foley Enabled
# ---------------------------------------------------------------------------


def test_score_none_ignores_stale_score_master_and_mixes_cleanly(tmp_path):
    from studio_app import routes_post

    pd = tmp_path / "proj"
    (pd / "audio" / "score").mkdir(parents=True)
    # Write a real 1-second 48kHz stereo non-zero WAV for stale score_master.wav
    stale_score = pd / "audio" / "score" / "score_master.wav"
    with wave.open(str(stale_score), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(48000)
        wf.writeframes(b"\x00\x40" * 48000)

    (pd / "sound_design_v2.json").write_text(
        json.dumps({"score": {"enabled": False, "mood": "none"}}), encoding="utf-8"
    )
    out_wav = pd / "audio" / "master.wav"

    n_frames = routes_post._mix_stems_to_wav(pd, [], out_wav)
    assert n_frames > 0
    # Because score is disabled and there's no foley/dialogue, output must be pure silence (all zero bytes)
    with wave.open(str(out_wav), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    assert all(b == 0 for b in raw[:4000])


# ---------------------------------------------------------------------------
# 4. Child/Gender Voice Casting & Sync
# ---------------------------------------------------------------------------


def test_child_boy_cast_to_male_voice_and_sync():
    import character_tokens
    import voices

    cast = voices.auto_cast([{"name": "TOMMY", "voice": "child", "desc": "5-year-old boy with curly hair"}])
    assert cast["TOMMY"] == "am_puck"
    assert cast["TOMMY"] not in ("af_sky", "af_sarah", "af_bella")

    tok = character_tokens._character_from_book_entry(
        "TOMMY", {"voice": "child", "bio": "5-year-old boy", "gender": "male"}
    )
    assert tok.get("voice") == "am_puck"


# ---------------------------------------------------------------------------
# 5. 1-to-1 Dialogue Binding & Audio-First Clock
# ---------------------------------------------------------------------------


def test_speaking_shot_pairs_excludes_empty_and_offscreen(tmp_path):
    from studio_app import routes_post

    pd = tmp_path / "proj"
    (pd / "audio" / "dialogue").mkdir(parents=True)
    (pd / "shots").mkdir(parents=True)
    (pd / "videos").mkdir(parents=True)
    for sid in ("S001-01", "S001-02"):
        (pd / "videos" / f"{sid}.mp4").write_bytes(b"mp4data" * 50)
        with wave.open(str(pd / "audio" / "dialogue" / f"{sid}.wav"), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(48000)
            wf.writeframes(b"\x00\x00" * 48000)

    (pd / "dialogue_lines.json").write_text(
        json.dumps(
            {
                "lines": [
                    {"id": "S001-01", "scene": "S001", "character": "TOMMY", "shot_id": "S001-01", "text": "Hi!"},
                    {"id": "S001-02", "scene": "S001", "character": "JUDAH (O.S.)", "shot_id": "S001-02", "text": "Offscreen!"},
                ]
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
                        "shots": [
                            {"n": 1, "characters": ["TOMMY"], "seconds": 3.0},
                            {"n": 2, "characters": [], "seconds": 3.0},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    pairs = routes_post._speaking_shot_pairs(pd)
    shot_ids = [p["shot_id"] for p in pairs]
    assert "S001-01" in shot_ids
    assert "S001-02" not in shot_ids


# ---------------------------------------------------------------------------
# 6. Lip-Sync Safety, 4-Tier Routes, & Upscaler Selection
# ---------------------------------------------------------------------------


def test_lipsync_router_4tier_routes_and_upscale_recommendation():
    from studio_app import lipsync_router, pipeline_engines

    assert lipsync_router.STYLE_ROUTES["pixel_art_16bit"].engine == "prompt"
    assert lipsync_router.STYLE_ROUTES["toy_bricks"].engine == "prompt"
    assert lipsync_router.STYLE_ROUTES["plush_doll"].engine == "prompt"
    assert lipsync_router.STYLE_ROUTES["line_diagram"].engine == "prompt"
    assert lipsync_router.STYLE_ROUTES["flat_vector"].engine == "prompt"

    # engine_order should NOT include legacy wav2lip/liveportrait
    order = lipsync_router.engine_order({"engine": "latentsync"}, {"latentsync": True, "musetalk": True, "wav2lip": True, "liveportrait": True})
    assert "wav2lip" not in order
    assert "liveportrait" not in order

    # Upscaler recommendations
    assert pipeline_engines.recommend_upscale_engine("pixel_art_16bit") in ("realesrgan", "none")
    assert pipeline_engines.recommend_upscale_engine("live_action") in ("flashvsr", "seedvr2_3b", "realesrgan")


def test_verify_synced_video_rejects_frozen_single_frame(tmp_path):
    from studio_app import lipsync_router

    in_vid = tmp_path / "in.mp4"
    out_vid = tmp_path / "frozen.mp4"
    in_vid.write_bytes(b"0000")
    out_vid.write_bytes(b"0000")
    ok, reason = lipsync_router.verify_synced_video(in_vid, out_vid)
    assert ok is False
    assert reason


# ---------------------------------------------------------------------------
# 7. LLM Audit Auto-Apply Guardrails
# ---------------------------------------------------------------------------


def test_is_valid_content_replacement_blocks_meta_directives_and_truncations():
    from studio_app.early_prompt_audit import is_valid_content_replacement

    full_bio = "Tommy is a 5-year-old boy with curly brown hair, bright eyes, wearing a red space jacket and yellow socks."
    assert is_valid_content_replacement(full_bio, "Ensure Tommy is 5 years old.") is False
    assert is_valid_content_replacement(full_bio, "No changes to action.") is False
    assert is_valid_content_replacement(full_bio, "[breed TBD]") is False
    assert is_valid_content_replacement(full_bio, "solid yellow socks") is False
    assert is_valid_content_replacement(full_bio, full_bio + " He smiles warmly.") is True


# ---------------------------------------------------------------------------
# 8. Step 09-18 Guardrails (Cast, Props, Shot Compiler)
# ---------------------------------------------------------------------------


def test_cast_records_rank_prefix_and_cast_check_monochrome_and_toy():
    import cast_records
    from studio_app import cast_check

    # Monochrome bypasses hair/colour checks; toy character accepts robot figure
    problems_mono = cast_check.compare(
        {"figures": [{"kind": "person", "what": "man", "hair": "grey", "colour": "silver"}]},
        [{"name": "DETECTIVE", "kind": "person", "who": "adult man, black hair", "hair": {"black"}, "colours": set(), "nouns": set(), "is_toy": False, "is_anthro": False}],
        monochrome=True,
    )
    assert not any("hair" in p for p in problems_mono)

    problems_toy = cast_check.compare(
        {"figures": [{"kind": "robot", "what": "plastic minifigure", "hair": "", "colour": "yellow"}]},
        [{"name": "BRICK_HERO", "kind": "person", "who": "lego minifigure boy", "hair": set(), "colours": set(), "nouns": set(), "is_toy": True, "is_anthro": False}],
    )
    assert not problems_toy

    # cast_records.find strips rank prefixes like CAPTAIN
    fake_records = [{"name": "TOMMY", "aliases": []}]
    assert cast_records.find(fake_records, "CAPTAIN TOMMY") is not None


def test_props_backdrops_ignores_camera_glass_rings_and_ball_metaphor():
    from studio_app import props_backdrops

    text = (
        "Tommy turns to the camera and waves. Through the window glass, Saturn's rings shimmer around the giant golden ball. "
        "He holds a brass telescope."
    )
    props = props_backdrops.extract_hero_props([("S01", text)])
    names = {name.lower() for name, _ in props}
    assert "camera" not in names
    assert "glass" not in names
    assert "ring" not in names
    assert "ball" not in names


def test_shot_compiler_style_phrase_word_cap_and_whole_word_prop(tmp_path):
    from studio_app import shot_compiler

    pd = tmp_path / "proj"
    pd.mkdir()
    long_style = " ".join(f"w{i}" for i in range(45))
    (pd / "global_params.json").write_text(json.dumps({"visual_style": long_style}), encoding="utf-8")
    phr = shot_compiler.style_phrase(pd)
    assert len(phr.split()) <= 30

    # "rug" prop must NOT match "bridge" or "rugged" in action text
    (pd / "assets" / "props").mkdir(parents=True)
    (pd / "assets" / "props" / "rug.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (pd / "props.json").write_text(json.dumps({"props": [{"name": "Rug", "image": "assets/props/rug.png"}]}), encoding="utf-8")
    plan_no_rug = shot_compiler.plan_for(
        pd,
        "proj",
        {"id": "S001", "heading": "INT. BRIDGE - DAY"},
        {"n": 1, "action": "The rugged bridge plate glows.", "characters": []},
    )
    assert not any("rug" in (r.get("name") or "").lower() for r in (plan_no_rug or {}).get("refs", []))
