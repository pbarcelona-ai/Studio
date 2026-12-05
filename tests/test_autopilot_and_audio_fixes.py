"""Regression tests for:
1. Auto runtime inflation fix (30s story stays 0.5 min, never inflates to 10.0 min) + 30s/1min targets.
2. Dialogue scoping to rendered shots & exact shot timecode placement.
3. Cinema score genres (noir, thriller, drama, horror, action, comedy, romance) + 48 kHz Stereo audio export.
4. SFX silent by default (Step 17 state & render fallback).
5. Automatic Era & Time-of-Day World Rules (1940s + MIDNIGHT) across Step 08, Step 12, and Step 18.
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
    # Also verify Jack Marlowe + JACK deduplicated to 1 character in Step 08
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
