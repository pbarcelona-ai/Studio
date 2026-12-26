"""Regression tests for:
1. Auto runtime inflation fix (30s story stays 0.5 min, never inflates to 10.0 min) + 30s/1min targets.
2. Dialogue scoping to rendered shots & exact shot timecode placement.
3. Cinema score genres (noir, thriller, drama, horror, action, comedy, romance) + 48 kHz Stereo audio export.
4. SFX silent by default (Step 17 state & render fallback).
5. Automatic Era & Time-of-Day World Rules (1940s + MIDNIGHT) across Step 09, Step 13, and Step 18.
6. Cast deduplication (Jack Marlowe vs. Jack) without collapsing ambiguous shared first names.
"""
from __future__ import annotations

import array
import json
import struct
import wave
from pathlib import Path

import pytest

import character_identity as ci
import continuity_book as cb
import production
import read_it_in
from studio_app import keyframe_context as kc
from studio_app import projects as studio_projects
from studio_app import routes_get as rg
from studio_app import routes_post as rp
from studio_app.api import Request


def _write_wav(path: Path, secs: float, freq_amp: int = 12000, sr: int = 24000, ch: int = 1) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(sr * secs)
    samples = array.array("h", [freq_amp if (i % 40) < 20 else -freq_amp for i in range(n * ch)])
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    return path


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)
    return path


# 1. Auto runtime inflation fix --------------------------------------------------------------------

def test_auto_runtime_respects_short_story_estimate(tmp_path, monkeypatch):
    pd = tmp_path / "short_noir"
    pd.mkdir()
    (pd / "chapters.json").write_text(
        json.dumps({"chapters": [{"n": 1, "title": "Ch 1", "words": 75}]}),
        encoding="utf-8",
    )
    assert production.estimate_book_minutes(pd) == 0.5

    # Calling save_global_params with look only (as Autopilot Auto mode does) must NOT inflate to 10.0
    monkeypatch.setattr(studio_projects, "pdir", lambda slug: pd)
    studio_projects.save_global_params("short_noir", look="live_action")
    prod = production.load(pd)
    assert prod["target_minutes"] == 0.5

    # ReadItIn without production.json also estimates 0.5 min instead of 10.0
    (pd / "production.json").unlink()
    job = read_it_in.ReadItIn(pd, lambda *a, **k: {})
    assert job.settings["target_minutes"] == 0.5

    # Explicit target_minutes override works for 0.5 and 1.0
    job2 = read_it_in.ReadItIn(pd, lambda *a, **k: {}, target_minutes=1.0)
    assert job2.settings["target_minutes"] == 1.0


# 2. Dialogue scoping to rendered shots & 48 kHz Stereo export -------------------------------------

def test_dialogue_scoped_to_rendered_shots_at_exact_timecodes_and_48k_stereo(tmp_path, monkeypatch):
    pd = tmp_path / "cut12"
    (pd / "shots").mkdir(parents=True)
    (pd / "screenplay").mkdir(parents=True)

    # 3 scenes in shotlist; only Scene 1 (2 shots = 8s) and Scene 2 shot 1 (4s) are rendered
    shotlist = {
        "scenes": [
            {
                "id": "S001",
                "shots": [
                    {"n": 1, "seconds": 4.0, "dialogue": ""},
                    {"n": 2, "seconds": 4.0, "dialogue": "Rain never stops in this town."},
                ],
            },
            {
                "id": "S002",
                "shots": [
                    {"n": 1, "seconds": 4.0, "dialogue": "Who sent you, Marlowe?"},
                    {"n": 2, "seconds": 4.0, "dialogue": "Unrendered shot two line."},
                ],
            },
            {
                "id": "S003",
                "shots": [
                    {"n": 1, "seconds": 5.0, "dialogue": "Scene three is completely unrendered."},
                ],
            },
        ]
    }
    (pd / "shots" / "shotlist.json").write_text(json.dumps(shotlist), encoding="utf-8")
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. OFFICE - MIDNIGHT", "elements": [{"type": "dialogue", "character": "JACK", "text": "Rain never stops in this town."}]}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-002.json").write_text(
        json.dumps({
            "scene": "S002",
            "heading": "EXT. ALLEY - MIDNIGHT",
            "elements": [
                {"type": "dialogue", "character": "VERA", "text": "Who sent you, Marlowe?"},
                {"type": "dialogue", "character": "JACK", "text": "Unrendered shot two line."},
            ],
        }),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-003.json").write_text(
        json.dumps({"scene": "S003", "heading": "INT. DOCKS - MIDNIGHT", "elements": [{"type": "dialogue", "character": "JACK", "text": "Scene three is completely unrendered."}]}),
        encoding="utf-8",
    )

    # Render keyframes ONLY for S001-01, S001-02, S002-01 (total 12.0s)
    _png(pd / "keyframes" / "S001-01.png")
    _png(pd / "keyframes" / "S001-02.png")
    _png(pd / "keyframes" / "S002-01.png")

    # Create dialogue WAVs for ALL 4 lines across all 3 scenes
    _write_wav(pd / "audio" / "dialogue" / "S001-01.wav", 1.0)
    _write_wav(pd / "audio" / "dialogue" / "S002-01.wav", 1.0)
    _write_wav(pd / "audio" / "dialogue" / "S002-02.wav", 1.0)
    _write_wav(pd / "audio" / "dialogue" / "S003-01.wav", 1.0)

    scoped = [p.name for p in rp._mix_dialogue_files(pd)]
    assert scoped == ["S001-01.wav", "S002-01.wav"]

    sched = rp._schedule_dialogue_for_timeline(pd, sorted((pd / "audio" / "dialogue").glob("*.wav")))
    assert [(p.name, t) for p, t in sched] == [("S001-01.wav", 4.0), ("S002-01.wav", 8.0)]

    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    res = rp._v2_audio_mix_render(Request(body={"project": "cut12"}))
    assert res["sample_rate"] == 48000
    assert res["channels"] == 2
    assert res["duration_sec"] == pytest.approx(12.0, abs=0.1)
    assert res["stems"]["dialogue_files"] == 2

    mix_wav = pd / "audio" / "mix" / "master_mix.wav"
    with wave.open(str(mix_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        raw = wf.readframes(wf.getnframes())
    pcm = array.array("h")
    pcm.frombytes(raw)
    # First 3.5 seconds (S001-01 has no dialogue, no score/foley) must be silent (NOT stacked at 00:00!)
    assert max(abs(x) for x in pcm[: int(3.5 * 48000 * 2)]) == 0
    # At 4.2s (inside S001-02) and 8.2s (inside S002-01), dialogue is audible!
    s4 = int(4.2 * 48000 * 2)
    s8 = int(8.2 * 48000 * 2)
    assert max(abs(x) for x in pcm[s4 : s4 + 4800]) > 1000
    assert max(abs(x) for x in pcm[s8 : s8 + 4800]) > 1000


# 3. Cinema score moods & 48 kHz Stereo synthesis --------------------------------------------------

@pytest.mark.parametrize("mood", ["noir", "thriller", "drama", "horror", "action", "comedy", "romance"])
def test_cinema_score_moods_render_48k_stereo(tmp_path, mood):
    wav_path = tmp_path / f"score_{mood}.wav"
    rp._synth_score_wav(wav_path, mood, duration=6)
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        assert wf.getnframes() == 48000 * 6
        raw = wf.readframes(48000)
    pcm = array.array("h")
    pcm.frombytes(raw)
    assert max(abs(x) for x in pcm) > 500


# 4. SFX silent by default -------------------------------------------------------------------------

def test_sfx_is_silent_by_default(tmp_path, monkeypatch):
    pd = tmp_path / "quiet_film"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. OFFICE - MIDNIGHT", "elements": [{"type": "action", "text": "Rain beats on the window."}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(rg, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)

    sd = rg._v2_sound_design(Request(query={"project": "quiet_film"}))
    assert sd["foley"]["preset"] == "silent"
    assert sd["foley"]["prompt"] == ""
    assert sd["scenes"][0]["sfx_preset"] == "silent"
    assert sd["scenes"][0]["sfx_cue"] == ""

    res = rp._v2_sound_design_render(Request(body={"project": "quiet_film", "kind": "foley", "duration": 4}))
    assert res["layers"] == ["silent"]
    wav_path = pd / "audio" / "foley" / "foley_master.wav"
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getframerate() == 48000
        raw = wf.readframes(wf.getnframes())
    assert all(b == 0 for b in raw)


# 5. Automatic Era & Time-of-Day World Rules (1940s + MIDNIGHT) ------------------------------------

def test_1940s_midnight_world_rules_enforced_in_step08_and_step18(tmp_path):
    pd = tmp_path / "noir_1940s"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "readin").mkdir(parents=True)
    (pd / "source_text.txt").write_text(
        "1940s Los Angeles, past midnight. Detective Jack Marlowe sits by a brass desk lamp as rain hits the blinds.",
        encoding="utf-8",
    )
    (pd / "readin" / "coverage.json").write_text(
        json.dumps({"genre": "1940s Film Noir", "tone": "dark midnight mystery", "characters": [{"name": "Jack Marlowe", "description": "weary detective in a trench coat"}]}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({
            "scene": "S001",
            "heading": "INT. MARLOWE'S OFFICE - MIDNIGHT",
            "elements": [
                {"type": "action", "text": "Rain streaks the window pane in the dark 1940s office."},
                {"type": "dialogue", "character": "JACK", "text": "Midnight again."},
            ],
        }),
        encoding="utf-8",
    )

    book = cb.bootstrap_from_readin(pd)
    # Also verify Jack Marlowe + JACK deduplicated to 1 character in Step 09
    assert len(book["characters"]) == 1
    wr = book.get("world_rules") or {}
    assert "1940s" in wr.get("era", "").lower()
    assert "midnight" in wr.get("time_of_day", "").lower()
    assert "computer keyboard" in wr.get("negative_rules", "").lower()
    assert "overcast daylight" in wr.get("negative_rules", "").lower()

    # Global params auto-populated with era & midnight negatives
    gp = json.loads((pd / "global_params.json").read_text(encoding="utf-8"))
    assert "computer keyboard" in gp["negatives"].lower()
    assert "daylight" in gp["negatives"].lower()

    # Step 18 keyframe reference pack enforces era & midnight rules and never leaks "overcast weather"
    ctx = kc.load_keyframe_project_context("noir_1940s", pd)
    sl_data = {
        "scenes": [
            {
                "id": "S001",
                "heading": "INT. MARLOWE'S OFFICE - MIDNIGHT",
                "shots": [{"n": 1, "seconds": 4.0, "characters": ["Jack Marlowe"], "action": "Rain falls outside the window."}],
            }
        ]
    }
    pack = kc.collect_render_references(
        ctx,
        "S001-01",
        "Medium shot of Jack at his wooden desk while rain falls outside the window.",
        sl_data,
        pd / "keyframes",
        {},
    )
    assert "overcast" not in pack["continuity_prefix"].lower()
    assert "midnight" in pack["continuity_prefix"].lower()
    assert "computer keyboard" in pack["style_negatives"].lower()
    assert "overcast daylight" in pack["style_negatives"].lower()


# 6. Cast deduplication (Jack Marlowe vs. Jack) ----------------------------------------------------

def test_cast_deduplicates_first_name_with_full_name_safely():
    groups = ci.group_cast_names(["Jack Marlowe", "JACK", "Vera Vance"])
    assert len(groups) == 2
    jack_g = next(g for g in groups if g["key"] == "jack")
    assert {jack_g["name"], *jack_g["aliases"]} == {"Jack", "Jack Marlowe"}

    # Ambiguous shared first name must NOT collapse two different people!
    ambig = ci.group_cast_names(["Jack Marlowe", "Jack Vance", "Jack"])
    keys = {g["key"] for g in ambig}
    assert "jack_marlowe" in keys and "jack_vance" in keys


# 7. Stage direction never spoken as dialogue ------------------------------------------------------

def test_stage_direction_filtered_from_dialogue(tmp_path, monkeypatch):
    import screenplay as sp_mod

    assert sp_mod.is_stage_direction_only("Fading purple-yellow bruise circles her wrist.", "JACK")
    assert sp_mod.is_stage_direction_only("(turns slowly toward the door)", "VERA")
    assert not sp_mod.is_stage_direction_only("Who sent you, Marlowe?", "VERA")
    assert not sp_mod.is_stage_direction_only("We go now.", "MARA")
    # V.O. narration is still allowed
    assert not sp_mod.is_stage_direction_only("Fading purple-yellow bruise circles her wrist.", "JACK (V.O.)")

    cleaned = sp_mod.clean_scene({
        "heading": "INT. HOTEL ROOM - MIDNIGHT",
        "elements": [
            {"type": "dialogue", "character": "JACK", "text": "Fading purple-yellow bruise circles her wrist."},
            {"type": "dialogue", "character": "VERA", "text": "(whispering) Don't look at it."},
        ],
    })
    assert cleaned["elements"][0]["type"] == "action"
    assert cleaned["elements"][1]["type"] == "dialogue"
    assert cleaned["elements"][1]["text"] == "Don't look at it."

    # _v2_dialogue also filters stage directions from already-saved screenplay files
    pd = tmp_path / "stage_dir_test"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({
            "scene": "S001",
            "heading": "INT. ROOM - MIDNIGHT",
            "elements": [
                {"type": "dialogue", "character": "JACK", "text": "Fading purple-yellow bruise circles her wrist."},
                {"type": "dialogue", "character": "JACK", "text": "Who did this to you?"},
            ],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(rg, "pdir", lambda slug, kind="book": pd)
    dlg = rg._v2_dialogue(Request(query={"project": "stage_dir_test"}))
    assert [l["text"] for l in dlg["lines"]] == ["Who did this to you?"]


# 8. 30s target skips subplot expansion & caps rapid-fire shot bloat -------------------------------

def test_micro_short_skips_development_and_caps_shot_bloat(tmp_path):
    import shot_list

    pd = tmp_path / "micro_30s"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "readin").mkdir(parents=True)
    production.save(pd, {**production.defaults(), "target_minutes": 0.5})

    job = read_it_in.ReadItIn(pd, lambda *a, **k: {})
    short_story = " ".join(["word"] * 60)
    # 60-word story for a 30s film must NOT trigger subplot-inventing development expansion
    assert job.development({"thin": True, "text": short_story}, {"length": "too_short"}) is None
    assert "MICRO-SHORT RUNTIME LOCK" in job.rules()

    # Shot list hard guard: even if LLM returns 20 rapid-fire 1.5s shots for a 30s scene, cap tightly
    (pd / "micro_30s.json").write_text(
        json.dumps({
            "title": "Micro",
            "setting": "1940s noir",
            "music_theme": "noir",
            "characters": [{"name": "Jack", "token": "clean-shaven 1940s detective in trench coat", "voice": "male",
                            "personality": {"temperament": "calm", "motivation": "truth", "speech": "terse", "mannerisms": "still", "movement": "slow"}}],
            "locations": [{"name": "Office", "token": "dark office"}],
            "props": [],
        }),
        encoding="utf-8",
    )
    (pd / "adaptation").mkdir(parents=True)
    (pd / "adaptation" / "adaptation.json").write_text(
        json.dumps({"runtime_minutes": 0.5, "scenes": [{"id": "S001", "seconds": 30.0, "characters": ["Jack"], "location": "Office", "time_of_day": "midnight"}]}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-S001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. OFFICE - MIDNIGHT", "elements": [{"type": "action", "text": "Jack listens to the rain."}]}),
        encoding="utf-8",
    )

    def _bloated_ask(prompt, roles, step, validate):
        if "scene" in step:
            return {
                "breakdown": {"intent": "noir", "emotional_beat": "dread", "blocking": "desk", "performance": "still"},
                "shots": [
                    {"type": "MS", "lens_mm": 35, "height": "eye", "angle": "straight", "movement": "static",
                     "composition": "framed", "lighting": "low-key", "blocking": "desk", "action": f"beat {i}",
                     "expression": "grim", "dialogue": "", "sound": "rain", "seconds": 1.5, "transition": "cut",
                     "priority": 1 if i <= 6 else 3, "characters": ["Jack"], "props": [], "source": "ai"}
                    for i in range(1, 21)
                ],
            }
        return {"issues": []}

    data = shot_list.write(pd, _bloated_ask, say=lambda *a: None, force=True, run_ai_audit=False)
    shots = data["scenes"][0]["shots"]
    assert len(shots) <= 9
    assert all(s["seconds"] >= 3.0 for s in shots)


def test_a_longer_film_is_capped_too_and_never_loses_a_line(tmp_path):
    """Gemini A6: the shot budget held only for films up to 95 s (Tommy and Judah, 6.5 min planned, got 201 shots and
    ran 9.2 min). Now every length is capped, and a shot that speaks a line is always kept, whatever its priority."""
    import shot_list

    pd = tmp_path / "five_min"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "readin").mkdir(parents=True)
    production.save(pd, {**production.defaults(), "target_minutes": 5})
    (pd / "five_min.json").write_text(json.dumps({
        "title": "Five", "setting": "home", "music_theme": "",
        "characters": [{"name": "Jack", "token": "a man in a grey coat", "voice": "male",
                        "personality": {"temperament": "calm", "motivation": "home", "speech": "terse", "mannerisms": "still", "movement": "slow"}}],
        "locations": [{"name": "Office", "token": "dark office"}], "props": []}), encoding="utf-8")
    (pd / "adaptation").mkdir(parents=True)
    (pd / "adaptation" / "adaptation.json").write_text(json.dumps({"runtime_minutes": 5, "scenes": [
        {"id": "S001", "seconds": 30.0, "characters": ["Jack"], "location": "Office", "time_of_day": "night"}]}), encoding="utf-8")
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps({"scene": "S001", "heading": "INT. OFFICE - NIGHT", "elements": [
        {"type": "action", "text": "Jack listens to the rain."}, {"type": "dialogue", "character": "JACK", "text": "Not tonight."},
        {"type": "dialogue", "character": "JACK", "text": "Go home."}]}), encoding="utf-8")
    lines = {15: "Not tonight.", 19: "Go home."}

    def _bloated_ask(prompt, roles, step, validate):
        if "scene" in step:
            return {"breakdown": {"intent": "x", "emotional_beat": "x", "blocking": "x", "performance": "x"}, "shots": [
                {"type": "MS", "lens_mm": 35, "height": "eye", "angle": "straight", "movement": "static", "composition": "framed",
                 "lighting": "low-key", "blocking": "desk", "action": f"beat {i}", "expression": "grim", "dialogue": lines.get(i, ""),
                 "sound": "rain", "seconds": 1.5, "transition": "cut", "priority": 1 if i <= 6 else 3, "characters": ["Jack"],
                 "props": [], "source": "ai"} for i in range(1, 21)]}
        return {"issues": []}

    shots = shot_list.write(pd, _bloated_ask, say=lambda *a: None, force=True, run_ai_audit=False)["scenes"][0]["shots"]
    assert len(shots) <= 9
    assert [s["dialogue"] for s in shots if s.get("dialogue")] == ["Not tonight.", "Go home."]


# 9. No exterior typewriter bleed, interior neon boundary, and actor age/clone lock ----------------

def test_no_exterior_typewriter_and_interior_neon_and_age_lock(tmp_path):
    pd = tmp_path / "noir_guards"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "readin").mkdir(parents=True)
    (pd / "source_text.txt").write_text("1940s film noir at midnight outside the hotel.", encoding="utf-8")
    (pd / "readin" / "coverage.json").write_text(
        json.dumps({"genre": "1940s Noir", "tone": "midnight", "characters": [{"name": "Jack Marlowe", "description": "clean-shaven 35-year-old detective"}]}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. BEDROOM - MIDNIGHT", "elements": [{"type": "dialogue", "character": "JACK", "text": "Stay quiet."}]}),
        encoding="utf-8",
    )
    cb.bootstrap_from_readin(pd)
    _png(pd / "assets" / "turnarounds" / "jack_marlowe_front.png")

    wr_ext = cb.infer_era_and_time_world_rules(pd, scene_heading="EXT. HOTEL STREET - MIDNIGHT")
    assert "typewriter" not in wr_ext["era_positive"].lower()

    ctx = kc.load_keyframe_project_context("noir_guards", pd)
    sl_data = {
        "scenes": [
            {
                "id": "S001",
                "heading": "INT. BEDROOM - MIDNIGHT",
                "shots": [{"n": 1, "seconds": 4.0, "characters": ["Jack Marlowe"], "action": "Red neon glow hits the curtains."}],
            }
        ]
    }
    pack = kc.collect_render_references(
        ctx, "S001-01", "Close-up of Jack Marlowe in the bedroom as red neon glows through the window.", sl_data, pd / "keyframes", {}
    )
    assert "INTERIOR NEON BOUNDARY" in pack["continuity_prefix"]
    assert "ACTOR IDENTITY & AGE LOCK" in pack["continuity_prefix"]
    assert "neon sign inside room" in pack["style_negatives"].lower()
    assert "white beard" in pack["style_negatives"].lower()
    assert "garbled text" in pack["style_negatives"].lower()
    assert "duplicate person" in pack["style_negatives"].lower()


# 10. Step 16 remembers chosen local TTS engine (Kokoro) -------------------------------------------

def test_step16_remembers_chosen_local_tts_engine(tmp_path, monkeypatch):
    pd = tmp_path / "local_kokoro"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. OFFICE - NIGHT", "elements": [{"type": "dialogue", "character": "JACK", "text": "Stay put."}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rg, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "_render_line_kokoro", lambda text, voice_id, dialect, speed, wav_path, **kw: (_write_wav(wav_path, 0.5), "am_puck")[1])

    # Render locally with kokoro
    res = rp._v2_dialogue_render(Request(body={
        "project": "local_kokoro",
        "engine": "kokoro",
        "dialect": "american",
        "lines": [{"id": "S001-01", "character": "JACK", "text": "Stay put."}],
    }))
    assert res["engine"] == "kokoro"
    dl = json.loads((pd / "dialogue_lines.json").read_text(encoding="utf-8"))
    assert dl["engine"] == "kokoro"

    # Reopening Step 16 returns kokoro even if Gemini is ready
    monkeypatch.setattr(rg, "_indextts2_ready", lambda: False)
    dlg = rg._v2_dialogue(Request(query={"project": "local_kokoro"}))
    assert dlg["engine"] == "kokoro"


# 11. Range serving on 0-byte file does not emit 416 -----------------------------------------------

def test_handler_serve_zero_byte_range_returns_200_not_416(tmp_path):
    from studio_app.handler import Handler

    empty_mp4 = tmp_path / "empty.mp4"
    empty_mp4.write_bytes(b"")

    sent = {}

    class _FakeHandler:
        headers = {"Range": "bytes=0-"}
        command = "GET"

        def _headers(self, code, ctype, length, extra=None):
            sent["code"] = code
            sent["length"] = length
            sent["extra"] = extra or {}

    Handler._serve(_FakeHandler(), empty_mp4, "video/mp4")
    assert sent["code"] == 200
    assert sent["length"] == 0


# 12. Step 13 POST /api/v2_set_render no longer throws NameError HTTP 500 --------------------------

def test_step12_set_render_succeeds_without_dedupe_nameerror(tmp_path, monkeypatch):
    pd = tmp_path / "noir_set"
    pd.mkdir()
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    captured = {}

    def _fake_render(prompt, out_png, **kw):
        captured["prompt"] = prompt
        captured["extra_negative"] = kw.get("extra_negative", "")
        _png(out_png)
        return "fake_local"

    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", _fake_render)
    res = rp._v2_set_render(Request(body={"project": "noir_set", "name": "Marlowe's Office", "description": "1940s noir office at midnight"}))
    assert res["status"] == "ok"
    assert "garbled text" in captured["extra_negative"].lower()
    assert (pd / "assets" / "sets" / "marlowe_s_office.png").is_file()


# 13. Wan2GP motion prompt sanitizer strips S001 / shot / camera tokens ----------------------------

def test_sanitize_wan2gp_motion_prompt_strips_technical_tokens():
    raw = "S001-01 MLS 35mm tracking shot: camera pushes in on Jack as he turns in the rain, shot on DSLR camera"
    clean = rp._sanitize_wan2gp_motion_prompt(raw)
    low = clean.lower()
    assert "s001" not in low
    assert "shot" not in low
    assert "camera" not in low
    assert "35mm" not in low
    assert "dslr" not in low
    assert "jack" in low and "rain" in low


# 14. Shot-chaining relaxes on framing changes (MLS -> CU / ECU / LS) ------------------------------

@pytest.mark.parametrize("cur_type", ["CU", "ECU", "LS", "WS"])
def test_framing_change_drops_prev_frame_conditioning(cur_type):
    mode, strength = kc.detect_camera_continuity(
        {"type": cur_type, "lens_mm": 50, "height": "eye", "angle": "straight", "action": "Jack looks up"},
        {"type": "MLS", "lens_mm": 35, "height": "eye", "angle": "straight", "action": "Jack looks up"},
        "Jack looks up",
        "Jack looks up",
    )
    assert mode == "scene_cut"
    assert strength is None


# 15. Step 17 per-scene custom SFX wired into Step 22 mix at exact scene timecodes -----------------

def test_step17_scene_sfx_wired_into_step22_mix(tmp_path, monkeypatch):
    pd = tmp_path / "scene_sfx"
    (pd / "shots").mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps({
            "scenes": [
                {"id": "S001", "shots": [{"n": 1, "seconds": 2.0}]},
                {"id": "S002", "shots": [{"n": 1, "seconds": 2.0}]},
            ]
        }),
        encoding="utf-8",
    )
    _png(pd / "keyframes" / "S001-01.png")
    _png(pd / "keyframes" / "S002-01.png")
    # Scene 1 has NO custom SFX (silent master); Scene 2 has a loud custom SFX WAV
    _write_wav(pd / "audio" / "foley" / "scene_S002.wav", 1.0, freq_amp=14000, sr=48000, ch=2)

    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    res = rp._v2_audio_mix_render(Request(body={"project": "scene_sfx", "foley_db": 0.0}))
    assert res["stems"]["scene_foley"] is True
    with wave.open(str(pd / "audio" / "mix" / "master_mix.wav"), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    pcm = array.array("h")
    pcm.frombytes(raw)
    # Scene 1 (0..1.8s) is silent; Scene 2 (2.2..3.8s) has the custom scene SFX!
    assert max(abs(x) for x in pcm[: int(1.8 * 48000 * 2)]) == 0
    s2 = int(2.2 * 48000 * 2)
    assert max(abs(x) for x in pcm[s2 : s2 + 4800]) > 2000


# 16. .fdx discovery in books/ and Step 08 steps/08_script/ priority picker --------------------

def test_fdx_discovery_and_step06_folder_picker(tmp_path, monkeypatch):
    from studio_app import readin_routes

    books_dir = tmp_path / "books"
    books_dir.mkdir()
    (books_dir / "noir_script.fdx").write_text("<FinalDraft/>", encoding="utf-8")
    (books_dir / "pilot.fountain").write_text("INT. OFFICE - NIGHT\n", encoding="utf-8")
    monkeypatch.setattr(studio_projects, "LIBRARY", books_dir)
    lib = studio_projects.library_files()
    assert "noir_script.fdx" in lib and "pilot.fountain" in lib

    pd = tmp_path / "proj_fdx"
    (pd / "steps" / "08_script").mkdir(parents=True)
    (pd / "steps" / "08_script" / "draft.fdx").write_text("<FinalDraft/>", encoding="utf-8")
    monkeypatch.setattr(readin_routes, "_book", lambda slug: pd)
    import layout
    monkeypatch.setattr(layout, "ROOT", tmp_path)

    listed = readin_routes._import_files(Request(query={"project": "proj_fdx"}))
    assert listed["files"][0]["name"] == "draft.fdx"
    assert listed["files"][0]["location"] == "steps/08_script/"


# 17. Single Prompts saves per-image .render.json provenance ---------------------------------------

def test_single_prompt_saves_render_json_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "ROOT", tmp_path)
    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", lambda prompt, out_png, **kw: (_png(out_png), "flux2_klein")[1])
    res = rp._v2_single_prompt_render(Request(body={
        "set": "pitch_room",
        "mode": "image",
        "prompt": "1940s detective under neon rain",
        "style_id": "live_action",
        "aspect_ratio": "16:9",
    }))
    assert res["status"] == "ok"
    assert res["rel_path"].startswith("projects/prompts/pitch_room/images/")
    prov_file = tmp_path / res["provenance_path"]
    assert prov_file.is_file()
    prov = json.loads(prov_file.read_text(encoding="utf-8"))
    assert prov["prompt"] == "1940s detective under neon rain"
    assert prov["model"] == "flux2_klein"
    assert prov["aspect_ratio"] == "16:9"


# 18. 90-minute feature crash fix: revise() parses scene-range strings like '4-5' ------------------

def test_read_it_in_revise_parses_scene_ranges_without_crashing(tmp_path):
    assert read_it_in.ReadItIn._parse_scene_nums("4-5") == {4, 5}
    assert read_it_in.ReadItIn._parse_scene_nums("Scenes 2, 4–6") == {2, 4, 5, 6}
    assert read_it_in.ReadItIn._parse_scene_nums(0) == set()
    assert read_it_in.ReadItIn._parse_scene_nums("all") == set()

    pd = tmp_path / "feat90"
    pd.mkdir()
    scenes = [
        {"heading": f"INT. ROOM {i} - NIGHT", "elements": [{"type": "action", "text": f"Scene {i}."}],
         "block": {"characters": ["JACK"], "location": f"room {i}", "time_of_day": "night", "props": [], "wardrobe": [],
                   "scene_type": "Action", "purpose": "p", "sequence": "s", "goal": "g", "conflict": "c",
                   "turning_point": "t", "outcome": "o", "story_beats": ["b"], "emotional_beat": "dread", "seconds": 30},
         "act": 1 if i <= 3 else 2}
        for i in range(1, 6)
    ]
    revised_acts = []

    def _fake_ask(prompt, roles, step, validate):
        revised_acts.append(step)
        return {"scenes": [
            {"heading": "INT. ROOM 4 - NIGHT", "elements": [{"type": "action", "text": "Revised 4."}], "block": scenes[3]["block"]},
            {"heading": "INT. ROOM 5 - NIGHT", "elements": [{"type": "action", "text": "Revised 5."}], "block": scenes[4]["block"]},
        ]}

    job = read_it_in.ReadItIn(pd, _fake_ask, say=lambda *a: None)
    doctor = {"score": 7, "notes": [{"scene": "4-5", "note": "Tighten pacing across scenes 4-5."}]}
    director = {"score": 8, "notes": []}
    out = job.revise(scenes, [{"n": 1, "name": "Act 1"}, {"n": 2, "name": "Act 2"}], doctor, director, 1)
    assert len(out) == 5
    assert len(revised_acts) == 1  # Act 1 untouched, Act 2 revised cleanly!


# 19. Step 20 temp title sanitization + local LatentSync runner execution --------------------------

def test_step20_sanitizes_tmp_title_and_executes_local_lipsync(tmp_path, monkeypatch):
    pd = tmp_path / "test5_fdx_import"
    (pd / "readin").mkdir(parents=True)
    (pd / "shots").mkdir(parents=True)
    (pd / "videos").mkdir(parents=True)
    (pd / "screenplay").mkdir(parents=True)
    # Simulate old garbled temp title saved in coverage.json
    (pd / "readin" / "coverage.json").write_text(json.dumps({"title": "Tmpn7Cwqify"}), encoding="utf-8")
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps({"scenes": [{"id": "S001", "shots": [{"n": 1, "seconds": 4.0, "dialogue": "Train leaves at 12. Fix it."}]}]}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. STATION - NIGHT", "elements": [{"type": "dialogue", "character": "ARTHUR", "text": "Train leaves at 12. Fix it."}]}),
        encoding="utf-8",
    )
    (pd / "videos" / "S001-01.mp4").write_bytes(b"v" * 500)
    _write_wav(pd / "audio" / "dialogue" / "S001-01.wav", 1.5, sr=48000, ch=1)

    monkeypatch.setattr(rg, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)

    pp = rg._v2_postprod(Request(query={"project": ["test5_fdx_import"]}))
    assert pp["title"] == "Test5 Fdx Import"  # never "Tmpn7Cwqify"!

    # Mock installed LatentSync runner and verify POST /api/v2_lipsync_run executes and backs up pre-lipsync clip
    monkeypatch.setattr(rp, "_detect_local_lipsync_engines", lambda: {"latentsync": True, "liveportrait": False, "wav2lip": False})
    called = []

    def _fake_ls(tool_dir, in_mp4, in_wav, out_mp4):
        called.append((in_mp4.name, in_wav.name))
        out_mp4.write_bytes(b"SYNCED" * 100)

    monkeypatch.setattr(rp, "_run_latentsync_clip", _fake_ls)
    res = rp._v2_lipsync_run(Request(body={"project": "test5_fdx_import", "mode": "latentsync"}))
    assert res["status"] == "ok"
    assert res["synced"] == ["S001-01"]
    assert called == [("S001-01.mp4", "S001-01.wav")]
    assert (pd / "videos" / "pre_lipsync" / "S001-01.mp4").is_file()
    assert (pd / "videos" / "S001-01.mp4").read_bytes().startswith(b"SYNCED")


# 20. Strict Monochrome B&W enforcement + ARTHUR <-> ARTHUR PENN alias resolution ------------------

def test_strict_monochrome_bw_and_arthur_alias_resolution(tmp_path, monkeypatch):
    from PIL import Image

    pd = tmp_path / "noir_bw_test"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "global_params.json").write_text(
        json.dumps({"look": "film_noir_bw", "positives": "1940s black and white film noir, silver halide"}),
        encoding="utf-8",
    )
    (pd / "noir_bw_test.json").write_text(
        json.dumps({
            "title": "Noir",
            "setting": "1940s city",
            "music_theme": "noir",
            "characters": [
                {"name": "Arthur Penn", "token": "1940s watchmaker in tweed vest", "voice": "male",
                 "personality": {"temperament": "calm", "motivation": "truth", "speech": "measured", "mannerisms": "still", "movement": "steady"}},
                {"name": "Vera Vance", "token": "woman in trench coat", "voice": "female",
                 "personality": {"temperament": "sharp", "motivation": "survival", "speech": "quick", "mannerisms": "poised", "movement": "swift"}},
            ],
            "locations": [],
            "props": [],
        }),
        encoding="utf-8",
    )
    (pd / "voice_cast.json").write_text(
        json.dumps({"dialect": "american", "cast": {"Arthur Penn": "am_michael", "Vera Vance": "af_bella"}}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({
            "scene": "S001",
            "heading": "INT. SHOP - MIDNIGHT",
            "elements": [
                {"type": "dialogue", "character": "ARTHUR", "text": "Train leaves at 12."},
                {"type": "dialogue", "character": "VERA", "text": "Fix it."},
            ],
        }),
        encoding="utf-8",
    )

    # 1. Step 15/16 voice alias resolution: ARTHUR inherits Arthur Penn's male voice (am_michael)
    monkeypatch.setattr(rg, "pdir", lambda slug, kind="book": pd)
    dlg = rg._v2_dialogue(Request(query={"project": "noir_bw_test"}))
    voices = {l["character"]: l["voice"] for l in dlg["lines"]}
    assert voices["ARTHUR"] == "am_michael"
    assert voices["VERA"] == "af_bella"

    # 2. Step 18 alias resolution: ARTHUR auto-attaches arthur_penn_front.png
    _png(pd / "assets" / "turnarounds" / "arthur_penn_front.png")
    ctx = kc.load_keyframe_project_context("noir_bw_test", pd)
    ref_p, _, _ = kc.find_character_visual_ref(ctx, "ARTHUR")
    assert ref_p is not None and ref_p.name == "arthur_penn_front.png"

    # 3. Strict monochrome PNG post-processing removes all color leaks (R == G == B on every pixel)
    color_png = pd / "assets" / "turnarounds" / "vera_vance_front.png"
    color_png.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (220, 40, 30)).save(color_png, format="PNG")
    assert rp._is_monochrome_project("film_noir_bw", "", pd) is True
    assert rp._enforce_monochrome_png(color_png) is True
    with Image.open(color_png) as im:
        r, g, b = im.getpixel((16, 16))
        assert r == g == b


# 21. LatentSync Ready badge requires real checkpoints & all-failed raises PlanError ---------------

def test_latentsync_detection_requires_checkpoints_and_surfaces_failure(tmp_path, monkeypatch):
    from studio_app.common import PlanError

    ls_dir = tmp_path / ".local_ai" / "LatentSync"
    (ls_dir / "scripts").mkdir(parents=True)
    (ls_dir / "scripts" / "inference.py").write_text("# stub", encoding="utf-8")
    monkeypatch.setattr(rp, "ROOT", tmp_path)

    # Code present, checkpoints missing -> NOT ready, missing_ckpt=True!
    det = rp._detect_local_lipsync_engines()
    assert det["latentsync"] is False
    assert det["latentsync_missing_ckpt"] is True

    # Add valid checkpoints -> Ready!
    (ls_dir / "checkpoints" / "whisper").mkdir(parents=True)
    (ls_dir / "checkpoints" / "latentsync_unet.pt").write_bytes(b"x" * 1_100_000)
    (ls_dir / "checkpoints" / "whisper" / "tiny.pt").write_bytes(b"x" * 200_000)
    det2 = rp._detect_local_lipsync_engines()
    assert det2["latentsync"] is True
    assert det2["latentsync_missing_ckpt"] is False

    # If all shots fail during _v2_lipsync_run, it raises PlanError with the real error (never 0-synced success)
    pd = tmp_path / "fail_ls"
    (pd / "shots").mkdir(parents=True)
    (pd / "videos").mkdir(parents=True)
    (pd / "screenplay").mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps({"scenes": [{"id": "S001", "shots": [{"n": 1, "seconds": 4.0, "dialogue": "Hello."}]}]}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-001.json").write_text(
        json.dumps({"scene": "S001", "heading": "INT. ROOM - NIGHT", "elements": [{"type": "dialogue", "character": "JACK", "text": "Hello."}]}),
        encoding="utf-8",
    )
    (pd / "videos" / "S001-01.mp4").write_bytes(b"v" * 500)
    _write_wav(pd / "audio" / "dialogue" / "S001-01.wav", 1.0, sr=48000, ch=1)
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "_run_latentsync_clip", lambda *a, **k: (_ for _ in ()).throw(PlanError("CUDA OOM")))
    with pytest.raises(PlanError, match="CUDA OOM"):
        rp._v2_lipsync_run(Request(body={"project": "fail_ls", "mode": "latentsync"}))


# 22. Hardware-aware automatic selection between ComfyUI and Wan2GP for keyframe-to-video ----------

def test_auto_select_keyframe_to_video_engine_by_hardware(tmp_path, monkeypatch):
    # High-VRAM RTX 5090 (48 GB CUDA): ComfyUI when running, Wan2GP when ComfyUI offline
    p_5090 = {"backend": "cuda", "name": "NVIDIA RTX 5090", "vram_gb": 48.0, "tier": "full_48g", "supports_local_video": True}
    eng, reason = rp._select_keyframe_to_video_engine(p_5090, wan2gp_ready=True, comfyui_ready=True)
    assert eng == "comfyui" and "ComfyUI" in reason
    eng2, reason2 = rp._select_keyframe_to_video_engine(p_5090, wan2gp_ready=True, comfyui_ready=False)
    assert eng2 == "wan2gp" and "Wan2GP" in reason2

    # Mid-VRAM GPU (16 GB CUDA): prefers Wan2GP (low-VRAM offload) even if ComfyUI is also running
    p_4070 = {"backend": "cuda", "name": "NVIDIA RTX 4070 Ti", "vram_gb": 16.0, "tier": "standard_gpu", "supports_local_video": True}
    eng3, _ = rp._select_keyframe_to_video_engine(p_4070, wan2gp_ready=True, comfyui_ready=True)
    assert eng3 == "wan2gp"
    eng4, _ = rp._select_keyframe_to_video_engine(p_4070, wan2gp_ready=False, comfyui_ready=True)
    assert eng4 == "comfyui"

    # Apple Silicon 36 GB MPS: prefers Wan2GP
    p_mac36 = {"backend": "mps", "name": "Apple M3 Max", "vram_gb": 36.0, "tier": "standard_gpu", "supports_local_video": True}
    eng5, _ = rp._select_keyframe_to_video_engine(p_mac36, wan2gp_ready=True, comfyui_ready=False)
    assert eng5 == "wan2gp"

    # 8 GB Mac / CPU-only: safe local_animatic
    p_mac8 = {"backend": "mps", "name": "Apple M1", "vram_gb": 8.0, "tier": "mac_8g_lite", "supports_local_video": False}
    eng6, _ = rp._select_keyframe_to_video_engine(p_mac8, wan2gp_ready=True, comfyui_ready=True)
    assert eng6 == "local_animatic"

    # End-to-end auto fallback: on 48 GB GPU if ComfyUI raises, seamlessly falls back to Wan2GP
    from local_runners import comfyui_runner, wan2gp_runner, wan_diffusers_runner
    from studio_app import gpus as gpus_mod

    pd = tmp_path / "hw_auto_vid"
    (pd / "shots").mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps({"scenes": [{"id": "S001", "shots": [{"n": 1, "seconds": 4.0, "action": "Rain falls softly."}]}]}),
        encoding="utf-8",
    )
    _png(pd / "keyframes" / "S001-01.png")
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(gpus_mod, "gpu_profile", lambda: p_5090)
    monkeypatch.setattr(comfyui_runner.ComfyUIRunner, "is_installed", lambda self: True)
    monkeypatch.setattr(comfyui_runner.ComfyUIRunner, "run", lambda self, *a, **k: (_ for _ in ()).throw(RuntimeError("LTX pack missing")))
    monkeypatch.setattr(wan_diffusers_runner.WanDiffusersRunner, "is_installed", lambda self: False)
    monkeypatch.setattr(wan2gp_runner.Wan2GPRunner, "is_installed", lambda self: True)

    def _fake_wgp_run(self, spec, **kw):
        out_p = Path(spec["output_dir"]) / "wgp_out.mp4"
        out_p.write_bytes(b"MP4" * 200)
        return {"output_path": str(out_p)}

    monkeypatch.setattr(wan2gp_runner.Wan2GPRunner, "run", _fake_wgp_run)
    res = rp._v2_video_render(Request(body={"project": "hw_auto_vid", "id": "S001-01", "engine": "auto"}))
    assert res["engine"] == "wan2gp"
    assert "fallback" in res["engine_selection_reason"].lower()
    assert (pd / "videos" / "S001-01.mp4").is_file()


# 23. Every step (1..23) is hardware-aware with sticky user overrides ------------------------------

def test_every_step_hardware_aware_with_sticky_override(tmp_path, monkeypatch):
    from studio_app import gpus as gpus_mod

    pd = tmp_path / "hw_steps_proj"
    pd.mkdir()
    monkeypatch.setattr(rp, "ROOT", tmp_path)
    monkeypatch.setattr(rg, "ROOT", tmp_path)
    monkeypatch.setattr(rg, "_GLOBAL_STEP_MODELS_FILE", tmp_path / ".studio_step_overrides.json")
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rg, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(
        gpus_mod,
        "gpu_profile",
        lambda: {"backend": "cuda", "name": "NVIDIA RTX 5090", "vram_gb": 48.0, "ram_gb": 64.0, "tier": "full_48g", "supports_local_video": True},
    )

    plan = rg.build_step_hardware_plan("hw_steps_proj")
    assert set(plan["steps"].keys()) == {str(i) for i in range(1, 24)}
    assert plan["hardware"]["tier"] == "full_48g"
    assert plan["steps"]["19"]["override"] == ""
    assert len(plan["steps"]["19"]["options"]) >= 4

    # Save sticky override on Step 19 -> Wan2GP
    saved = rp._v2_step_models_save(Request(body={"project": "hw_steps_proj", "step": "19", "model_id": "wan2gp"}))
    assert saved["step_models"]["19"] == "wan2gp"

    plan2 = rg.build_step_hardware_plan("hw_steps_proj")
    assert plan2["steps"]["19"]["override"] == "wan2gp"
    assert plan2["steps"]["19"]["effective"] == "wan2gp"

    # Resetting back to "auto" clears the sticky override cleanly
    rp._v2_step_models_save(Request(body={"project": "hw_steps_proj", "step": "19", "model_id": "auto"}))
    plan3 = rg.build_step_hardware_plan("hw_steps_proj")
    assert plan3["steps"]["19"]["override"] == ""


# 24. LatentSync clip-duration splice preserves full original clip length & two-shot speaker ROI ---

def test_lipsync_splice_preserves_full_duration_and_two_shot_targeting(tmp_path):
    import shutil
    import subprocess

    # Two-shot speaker side inference
    assert rp._infer_two_shot_speaker_side("CLARA", ["Arthur", "Clara"], "Arthur stands on the left, Clara speaks on the right.") == "right"
    assert rp._infer_two_shot_speaker_side("CLARA", ["Arthur", "Clara"], "Arthur is on the left side of the desk.") == "right"
    assert rp._infer_two_shot_speaker_side("ARTHUR", ["Arthur"], "Arthur stands on the left.") == ""

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")

    orig = tmp_path / "orig_6s.mp4"
    synced = tmp_path / "synced_2s.mp4"
    spliced = tmp_path / "spliced.mp4"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24", "-t", "6", "-pix_fmt", "yuv420p", str(orig)], check=True)
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24", "-t", "2", "-pix_fmt", "yuv420p", str(synced)], check=True)

    # Full-frame splice restores 6.0s duration instead of staying trimmed to 2.0s!
    assert rp._splice_lipsync_into_full_clip(orig, synced, spliced) is True
    dur, w, h = rp._probe_video_meta(spliced)
    assert dur == pytest.approx(6.0, abs=0.3)
    assert (w, h) == (320, 240)

    # Two-shot ROI crop overlay also preserves full 6.0s duration!
    roi_out = tmp_path / "spliced_roi.mp4"
    assert rp._splice_lipsync_into_full_clip(orig, synced, roi_out, crop_box=(144, 0, 176, 240)) is True
    dur_roi, _, _ = rp._probe_video_meta(roi_out)
    assert dur_roi == pytest.approx(6.0, abs=0.3)


# 25. Negative motion prompt box, negation-trap extraction, and train/clock physics ----------------

def test_motion_negation_trap_extraction_and_train_clock_physics():
    from local_runners.wan2gp_runner import Wan2GPRunner
    from studio_app import video_prompt_audit

    pos, neg = rp._extract_negations_from_motion_prompt("Jade cylinder floats gently, no wings, without extra people")
    assert "wings" not in pos.lower()
    assert "wings" in neg.lower() and "extra people" in neg.lower()

    full_neg = rp._build_motion_negative_prompt("Steam train departs past the station clock", user_neg="blurry", extracted_neg=neg)
    assert "jumping train" in full_neg.lower()
    assert "man emerging from clock" in full_neg.lower()
    assert "wings" in full_neg.lower()

    settings = Wan2GPRunner()._build_settings({"model_id": "wan2gp:wan22-i2v", "image_start": "kf.png", "prompt": pos, "negative_prompt": full_neg})
    assert settings["negative_prompt"] == full_neg

    audit = video_prompt_audit.audit_video_prompt("The steam train glides forward out of the station.", duration=5.0)
    assert "rail_train" in audit["physics"]
    assert "locked on the iron rails" in audit["prompt"].lower()


# 26. Lightning negative-prompt CFG, read_it_in bool guard, bare noir B&W + MP4, surname alias guard

def test_lightning_cfg_bare_noir_and_alias_dedup(tmp_path):
    from local_runners.wan2gp_runner import Wan2GPRunner
    import character_identity
    import read_it_in

    # 1. Wan 2.2 Lightning bumps high-noise guidance_scale to LIGHTNING_NEG_CFG (2.0) when negative_prompt is present
    wgp = Wan2GPRunner()
    s_neg = wgp._build_settings({
        "model_id": "wan2gp:wan22-i2v-lightning",
        "image_start": "kf.png",
        "prompt": "Steam train departs smoothly",
        "negative_prompt": "wings, jumping train",
    })
    assert s_neg["guidance_scale"] == 2.0
    assert s_neg["guidance2_scale"] == 1.0

    s_none = wgp._build_settings({
        "model_id": "wan2gp:wan22-i2v-lightning",
        "image_start": "kf.png",
        "prompt": "Steam train departs smoothly",
    })
    assert "guidance_scale" not in s_none

    s_explicit = wgp._build_settings({
        "model_id": "wan2gp:wan22-i2v-lightning",
        "image_start": "kf.png",
        "prompt": "Steam train departs smoothly",
        "negative_prompt": "wings",
        "guidance_scale": 2.0,
        "guidance2_scale": 1.2,
    })
    assert s_explicit["guidance_scale"] == 2.0
    assert s_explicit["guidance2_scale"] == 1.2

    # 2. read_it_in._parse_scene_nums handles ranges & ignores booleans
    assert read_it_in.ReadItIn._parse_scene_nums("4-5") == {4, 5}
    assert read_it_in.ReadItIn._parse_scene_nums(True) == set()
    assert read_it_in.ReadItIn._parse_scene_nums(False) == set()

    # 3. Bare "noir" style ID and production.json look="noir" both trigger monochrome enforcement
    assert rp._is_monochrome_project("noir", "") is True
    assert rp._is_monochrome_project("color noir", "") is False
    pd_noir = tmp_path / "bare_noir_proj"
    pd_noir.mkdir()
    (pd_noir / "production.json").write_text(json.dumps({"look": "noir"}), encoding="utf-8")
    assert rp._is_monochrome_project("", "", pd_noir) is True

    # 4. Character alias deduplication: a first name joins its full name; a titled name is a character of its own
    # (2026-12-24), so "DETECTIVE VANCE" is not "VERA VANCE"; two Vances stay distinct
    g_single = character_identity.group_cast_names(["DETECTIVE VANCE", "VERA VANCE", "ARTHUR", "ARTHUR PENN"])
    assert sorted(g["key"] for g in g_single) == ["arthur", "detective_vance", "vera_vance"]
    g_two = character_identity.group_cast_names(["VERA VANCE", "MARCUS VANCE", "DETECTIVE VANCE"])
    keys_two = {g["key"] for g in g_two}
    assert "vera_vance" in keys_two and "marcus_vance" in keys_two









