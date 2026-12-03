"""Animated caption styles, cue remapping after jump cuts, filler/retake detection, dubbing and IndexTTS 2 detection."""
from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import audio_first_clock as afc
import dub_film
import external_tools
import post_tools
import pytest
from studio_app import export as export_mod
from studio_app import routes_get, routes_post
from studio_app.api import Request
from studio_app.common import PlanError

FFMPEG = shutil.which("ffmpeg")


def _req(body: dict | None = None, query: dict | None = None) -> Request:
    q = {k: ([v] if isinstance(v, str) else list(v)) for k, v in (query or {}).items()}
    return Request(query=q, body=body or {}, path="/test")


def _sine_wav(path: Path, seconds: float, sr: int = 24000, amp: float = 0.2) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(sr * seconds)
    frames = bytearray()
    for i in range(n):
        frames.extend(struct.pack("<h", int(amp * math.sin(2 * math.pi * 330.0 * i / sr) * 32767)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return path


WORDS = [
    {"word": "We", "start": 0.0, "end": 0.2},
    {"word": "found", "start": 0.25, "end": 0.6},
    {"word": "the", "start": 0.65, "end": 0.75},
    {"word": "map", "start": 0.8, "end": 1.2},
]


# ---- captions ----------------------------------------------------------------------------------------------------

def test_cues_carry_word_timings_inside_the_cue():
    cues = afc.segment_safe_captions(WORDS, fps=24)
    assert cues
    for c in cues:
        assert [w["word"] for w in c["words"]] == c["text"].split()
        assert all(c["start"] <= w["start"] <= w["end"] <= c["end"] for w in c["words"])


@pytest.mark.parametrize("style", sorted(afc.CAPTION_STYLES))
def test_every_caption_style_writes_valid_ass(style):
    cues = afc.segment_safe_captions(WORDS, fps=24)
    ass = afc.cues_to_ass(cues, is_vertical=True, style=style)
    events = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]
    assert events, style
    # every event has the 10 ASS fields and balanced override braces
    for ev in events:
        assert len(ev.split(",", 9)) == 10
        assert ev.count("{") == ev.count("}")
    mode = afc.CAPTION_STYLES[style]["mode"]
    if mode == "word":
        assert len(events) == len(WORDS)      # one redraw per spoken word (all in one cue here)
    if mode == "karaoke":
        assert "\\kf" in events[0]
    if afc.CAPTION_STYLES[style]["upper"]:
        assert "MAP" in ass
    tags = afc.CAPTION_STYLES[style]["line_tags"]
    if tags and mode == "word":
        # the reset after the spoken word must not drop the line-wide look for the words after it
        assert all(ev.count(tags) >= 2 for ev in events[:-1])


def test_unknown_style_falls_back_and_text_cannot_inject_overrides():
    cues = [{"start": 0.0, "end": 1.0, "text": "a {\\b1} b\\N", "font_px": 60}]
    ass = afc.cues_to_ass(cues, style="nope")
    ev = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")][0]
    text = ev.split(",", 9)[9]
    assert "{" not in text and "}" not in text and "\\" not in text
    assert "Style: SafeCap,Arial," in ass


def test_proofread_keeps_words_in_step_with_text():
    cues = afc.segment_safe_captions(WORDS, fps=24)
    fixed, n = afc.apply_caption_proofread(cues, {"map": "treasure map"})
    assert n == 1
    words = afc.cue_words(fixed[0])
    assert " ".join(w["word"] for w in words) == fixed[0]["text"]
    assert words[-1]["end"] <= fixed[0]["end"] + 1e-6


def test_remap_cues_after_a_jump_cut():
    cues = [{"start": 0.0, "end": 4.0, "text": "one two three four", "words": [
        {"word": "one", "start": 0.0, "end": 0.5}, {"word": "two", "start": 1.0, "end": 1.5},
        {"word": "three", "start": 2.0, "end": 2.5}, {"word": "four", "start": 3.0, "end": 3.5}]}]
    # the cut removed 0.8-2.8 s: "two" and "three" are gone, "four" moves 2 s earlier
    out = afc.remap_cues_to_kept(cues, [{"start": 0.0, "end": 0.8}, {"start": 2.8, "end": 4.0}])
    assert len(out) == 1
    assert out[0]["text"] == "one four"
    four = out[0]["words"][1]
    assert four["start"] == pytest.approx(1.0, abs=1e-3)
    assert four["end"] == pytest.approx(1.5, abs=1e-3)
    assert afc.remap_cues_to_kept(cues, [{"start": 0.8, "end": 0.9}]) == []


# ---- filler / retake detection ------------------------------------------------------------------------------------

def _w(seq):
    out, t = [], 0.0
    for word in seq:
        out.append({"word": word, "start": round(t, 2), "end": round(t + 0.3, 2)})
        t += 0.4
    return out


def test_fillers_are_cut_but_real_words_stay():
    words = _w(["So", "um,", "I", "think", "uh", "we", "like", "it."])
    cuts = post_tools.find_filler_cuts(words)
    texts = [c["text"] for c in cuts]
    assert texts == ["um,", "uh"]
    assert all(c["reason"] == "filler" for c in cuts)
    # the cut runs into the gap before the next kept word, never past it
    assert cuts[0]["end"] <= words[2]["start"]


def test_retakes_cut_the_first_take_and_deliberate_doubles_stay():
    words = _w(["I", "went", "to", "the", "I", "went", "to", "the", "store", "and", "had", "had", "enough"])
    cuts = post_tools.find_filler_cuts(words, remove_fillers=False)
    assert len(cuts) == 1
    assert cuts[0]["text"] == "I went to the"
    assert cuts[0]["reason"] == "retake"
    assert cuts[0]["start"] == words[0]["start"]
    assert cuts[0]["end"] == words[4]["start"]


def test_filler_phrases_only_when_asked():
    words = _w(["it", "was", "you", "know", "fine"])
    assert post_tools.find_filler_cuts(words) == []
    cuts = post_tools.find_filler_cuts(words, include_phrases=True)
    assert [c["text"] for c in cuts] == ["you know"]


def test_kept_segments_complement_the_cuts_with_padding():
    kept = post_tools._kept_segments([{"start": 1.0, "end": 2.0}], total=5.0, padding=0.05)
    assert kept == [{"start": 0.0, "end": 1.05}, {"start": 1.95, "end": 5.0}]


def test_filler_cutter_rejects_bad_mode_and_missing_input(tmp_path):
    with pytest.raises(ValueError):
        post_tools.filler_cutter({"input_path": __file__, "mode": "explode"})
    res = post_tools.filler_cutter({"input_path": str(tmp_path / "missing.mp4")})
    assert res["success"] is False


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
def test_filler_cutter_removes_supplied_cuts_from_a_video(tmp_path):
    src = tmp_path / "talk.mp4"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=24:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=4", "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True, stdin=subprocess.DEVNULL)
    words = [{"word": "hello", "start": 0.2, "end": 0.8}, {"word": "um", "start": 1.0, "end": 2.0},
             {"word": "world", "start": 2.2, "end": 3.0}]
    out = tmp_path / "clean.mp4"
    res = post_tools.filler_cutter({"input_path": str(src), "output_path": str(out), "words": words})
    assert res["success"], res
    assert res["fillers"] == 1
    assert out.is_file()
    assert res["output_duration"] < 4.0 - 0.9
    marked = post_tools.filler_cutter({"input_path": str(src), "output_path": str(tmp_path / "m.json"), "words": words, "mode": "mark"})
    assert json.loads(Path(marked["output"]).read_text(encoding="utf-8"))["cut_count"] == 1
    unchanged = post_tools.filler_cutter({"input_path": str(src), "output_path": str(tmp_path / "u.mp4"), "words": words[:1]})
    assert unchanged["success"] and unchanged["output"] == str(src) and not (tmp_path / "u.mp4").exists()


# ---- dubbing -----------------------------------------------------------------------------------------------------

def test_kokoro_voice_keeps_gender_and_refuses_unsupported_language():
    assert dub_film.kokoro_voice_for("es", "af_bella") == "ef_dora"
    assert dub_film.kokoro_voice_for("pt-BR", "am_puck") == "pm_alex"
    with pytest.raises(dub_film.DubError):
        dub_film.kokoro_voice_for("de", "am_puck")
    assert dub_film.language_name("pt-BR") == "Brazilian Portuguese"
    assert dub_film.language_name("xx") == "xx"


def test_translate_lines_validates_count_and_sends_durations():
    seen = {}

    def llm(prompt, check):
        seen["prompt"] = prompt
        data = {"lines": ["Hola.", "Adiós."]}
        check(data)
        return data

    out = dub_film.translate_lines([{"text": "Hi.", "seconds": 1.2, "character": "ANA"},
                                    {"text": "Bye.", "seconds": 0.8, "character": "BO"}], "es", llm)
    assert out == ["Hola.", "Adiós."]
    assert "Spanish" in seen["prompt"] and "1.2 s" in seen["prompt"] and "ANA" in seen["prompt"]

    def short(prompt, check):
        data = {"lines": ["solo una"]}
        check(data)
        return data

    with pytest.raises(dub_film.DubError):
        dub_film.translate_lines([{"text": "a", "seconds": 1}, {"text": "b", "seconds": 1}], "es", short)


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
@pytest.mark.parametrize(("have", "target", "speed", "overflow"), [(1.0, 2.0, 1.0, False), (2.4, 2.0, 1.2, False), (4.0, 2.0, 1.4, True)])
def test_fit_to_length_matches_the_original_line(tmp_path, have, target, speed, overflow):
    src = _sine_wav(tmp_path / "take.wav", have)
    dst = tmp_path / "fit.wav"
    res = dub_film.fit_to_length(FFMPEG, src, dst, target, max_speed=1.4)
    assert res["speed"] == pytest.approx(speed, abs=0.01)
    assert res["overflow"] is overflow
    assert dub_film.wav_seconds(dst) == pytest.approx(target, abs=0.03)


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
def test_dub_route_makes_a_timed_track_the_export_card_lists(tmp_path, monkeypatch):
    pd = tmp_path / "film"
    _sine_wav(pd / "audio" / "dialogue" / "L001.wav", 1.5)
    _sine_wav(pd / "audio" / "dialogue" / "L002.wav", 1.0)
    _sine_wav(pd / "audio" / "dialogue" / "zz_upload.wav", 0.5)       # a take with no Step 16 line: kept as is
    lines = [
        {"id": "L001", "character": "ANA", "text": "Where is the map?", "voice": "af_bella", "kokoro_voice": "af_bella", "speed": 1.0},
        {"id": "L002", "character": "BO", "text": "Here.", "voice": "am_puck", "kokoro_voice": "am_puck", "speed": 1.0},
    ]
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(routes_get, "_v2_dialogue", lambda r: {"lines": lines, "dialect": "american"})
    monkeypatch.setattr(routes_post, "_shotlist_seconds", lambda _pd: {"S1": 5.0})

    def fake_llm(prompt, system, model=None, engine="claude", validate=None, temperature=None, **_):
        data = {"lines": ["¿Dónde está el mapa que buscamos?", "Aquí."]}
        validate(data)
        return data

    import bookkit
    monkeypatch.setattr(bookkit, "llm_json", fake_llm)
    voices = []

    def fake_kokoro(text, voice_id, dialect, speed, wav_path, blend_voice=""):
        voices.append(voice_id)
        _sine_wav(wav_path, 2.0 if "mapa" in text else 0.4)
        return voice_id

    monkeypatch.setattr(routes_post, "_render_line_kokoro", fake_kokoro)
    res = routes_post._v2_dub_render(_req({"project": "film", "language": "es", "engine": "kokoro"}))
    assert res["status"] == "ok"
    assert res["lines_dubbed"] == 2 and res["lines_kept"] == 1
    assert voices == ["ef_dora", "em_alex"]
    # every dubbed line is exactly as long as the original, so the dub keeps the film's timing
    for name in ("L001.wav", "L002.wav", "zz_upload.wav"):
        assert dub_film.wav_seconds(pd / "audio" / "dub" / "es" / name) == pytest.approx(
            dub_film.wav_seconds(pd / "audio" / "dialogue" / name), abs=0.03)
    assert not list((pd / "audio" / "dub" / "es").glob("_*.take.wav"))
    assert (pd / res["audio_track"]["file"]).is_file()
    report = json.loads((pd / "audio" / "dub" / "es" / "dub.json").read_text(encoding="utf-8"))
    assert report["lines"][0]["translation"].startswith("¿Dónde")

    monkeypatch.setattr(export_mod, "_book", lambda slug: pd)
    assert export_mod.dub_tracks(pd) == [{"lang": "es", "file": "audio/mix/dub_es.wav"}]


def test_dub_route_rejects_bad_input(tmp_path, monkeypatch):
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": tmp_path)
    with pytest.raises(PlanError):
        routes_post._v2_dub_render(_req({"project": "film", "language": "../x"}))
    with pytest.raises(PlanError):
        routes_post._v2_dub_render(_req({"project": "film", "language": "es", "engine": "say"}))
    with pytest.raises(PlanError, match="Kokoro"):
        routes_post._v2_dub_render(_req({"project": "film", "language": "de", "engine": "kokoro"}))
    with pytest.raises(PlanError, match="max_speed"):
        routes_post._v2_dub_render(_req({"project": "film", "language": "es", "max_speed": "fast"}))


def test_mix_helpers_keep_the_timeline_order_and_limit(tmp_path):
    for i in range(25):
        _sine_wav(tmp_path / "audio" / "dialogue" / f"L{i:03d}.wav", 0.05)
    files = routes_post._mix_dialogue_files(tmp_path)
    assert len(files) == 20 and files[0].name == "L000.wav" and files == sorted(files)


# ---- IndexTTS 2 ----------------------------------------------------------------------------------------------------

def test_indextts2_detection(tmp_path, monkeypatch):
    monkeypatch.delenv("INDEXTTS_DIR", raising=False)
    assert external_tools.find_indextts2(tmp_path) is None
    repo = tmp_path / "index-tts"
    (repo / "checkpoints").mkdir(parents=True)
    (repo / "checkpoints" / "config.yaml").write_text("x", encoding="utf-8")
    assert external_tools.find_indextts2(tmp_path) is None          # no venv yet
    sub = "Scripts" if external_tools.sys.platform == "win32" else "bin"
    py = repo / ".venv" / sub / ("python.exe" if sub == "Scripts" else "python")
    py.parent.mkdir(parents=True)
    py.write_text("", encoding="utf-8")
    assert external_tools.find_indextts2(tmp_path) == (repo, py)
    ids = {t["id"]: t for t in external_tools.detect_all_tools(tmp_path.parent)["tools"]}
    assert "indextts2" in ids


def test_indextts2_engine_needs_a_baseline_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(routes_post, "_indextts2_paths", lambda: (tmp_path, tmp_path / "python"))
    with pytest.raises(PlanError, match="baseline"):
        routes_post._render_line_indextts2("Hello", None, "angry", "", tmp_path / "o.wav", character="ANA")
    monkeypatch.setattr(routes_post, "_indextts2_paths", lambda: None)
    with pytest.raises(PlanError, match="not set up"):
        routes_post._render_line_indextts2("Hello", None, "", "", tmp_path / "o.wav")



_FAKE_INDEXTTS = '''import json, wave
class IndexTTS2:
    def __init__(self, **kw):
        self.kw = kw
    def infer(self, spk_audio_prompt, text, output_path, lang=None, **kw):
        if 'FAIL' in text:
            raise ValueError('bad line')
        with wave.open(output_path, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050); w.writeframes(bytes(4410))
        with open(output_path + '.json', 'w') as f:
            json.dump({'init': self.kw, 'lang': lang, 'kw': kw}, f)
'''


def _fake_indextts_repo(tmp_path: Path, version: str = "2.5") -> tuple[Path, Path]:
    """An index-tts checkout whose model writes a small WAV per line ("FAIL" in the text raises), for the batch worker."""
    import sys as _sys
    repo = tmp_path / "index-tts"
    (repo / "checkpoints").mkdir(parents=True)
    (repo / "checkpoints" / "config.yaml").write_text(f"gpt_checkpoint: gpt.pth\nversion: {version}\n", encoding="utf-8")
    pkg = repo / "indextts"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    body = _FAKE_INDEXTTS
    (pkg / "infer_v2_5.py").write_text(body, encoding="utf-8")
    (pkg / "infer_v2.py").write_text(body, encoding="utf-8")
    return repo, Path(_sys.executable)


def test_indextts_model_dir_reads_the_version(tmp_path):
    repo, _ = _fake_indextts_repo(tmp_path, "2.5")
    assert external_tools.indextts_model_dir(repo) == (repo / "checkpoints", "2.5")
    (repo / "checkpoints" / "config.yaml").unlink()
    (repo / "checkpoints_2").mkdir()
    (repo / "checkpoints_2" / "config.yaml").write_text("version: 2.0\n", encoding="utf-8")
    assert external_tools.indextts_model_dir(repo) == (repo / "checkpoints_2", "2")
    (repo / "checkpoints_2" / "config.yaml").unlink()
    with pytest.raises(FileNotFoundError):
        external_tools.indextts_model_dir(repo)


def test_indextts_batch_renders_every_line_in_one_process(tmp_path, monkeypatch):
    repo, py = _fake_indextts_repo(tmp_path)
    monkeypatch.setattr(routes_post, "_indextts2_paths", lambda: (repo, py))
    ref = _sine_wav(tmp_path / "ref.wav", 1.0)
    jobs = [
        {"text": "Look at the rings!", "ref_wav": ref, "emotion": "excited", "note": "whispering", "wav_path": tmp_path / "out" / "a.wav", "character": "TOM"},
        {"text": "FAIL here", "ref_wav": ref, "emotion": "natural", "note": "", "wav_path": tmp_path / "out" / "b.wav", "character": "TOM"},
        {"text": "Hola.", "ref_wav": ref, "emotion": "natural", "note": "", "wav_path": tmp_path / "out" / "c.wav", "character": "TOM", "lang": "ES"},
    ]
    res = routes_post._render_lines_indextts2(jobs)
    assert [r["ok"] for r in res] == [True, False, True]
    assert res[0]["voice_used"] == "indextts2.5 clone of ref.wav (excited, whispering)"
    assert "bad line" in res[1]["error"]
    first = json.loads((tmp_path / "out" / "a.wav.json").read_text(encoding="utf-8"))
    assert first["init"]["use_qwen_emo"] is True and first["lang"] == "EN"
    assert first["kw"]["use_emo_text"] is True and first["kw"]["emo_text"] == "excited, whispering"
    third = json.loads((tmp_path / "out" / "c.wav.json").read_text(encoding="utf-8"))
    assert third["lang"] == "ES" and "use_emo_text" not in third["kw"]          # a neutral line has no emotion text


def test_dialogue_route_batches_indextts_lines(tmp_path, monkeypatch):
    calls = []

    def fake_batch(jobs):
        calls.append([j["id"] for j in jobs])
        out = []
        for j in jobs:
            if j["id"] == "L2":
                out.append({"ok": False, "error": "boom"})
            else:
                j["wav_path"].write_bytes(b"x" * 200)
                out.append({"ok": True, "voice_used": "indextts2.5 clone"})
        return out

    pd = tmp_path / "book"
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind: pd)
    monkeypatch.setattr(routes_post, "_indextts2_paths", lambda: (tmp_path, tmp_path / "python"))
    monkeypatch.setattr(routes_post, "_character_ref_wav", lambda p, c: _sine_wav(tmp_path / "ref.wav", 0.5))
    monkeypatch.setattr(routes_post, "_render_lines_indextts2", fake_batch)
    body = {"project": "demo", "engine": "indextts2", "lines": [
        {"id": "L1", "text": "One.", "character": "A"}, {"id": "L2", "text": "Two.", "character": "A"}, {"id": "L3", "text": "Three.", "character": "A"}]}
    out = routes_post._v2_dialogue_render(_req(body))
    assert calls == [["L1", "L2", "L3"]]                                     # one model load for the whole request
    assert [r["id"] for r in out["rendered"]] == ["L1", "L3"] and out["failed"] == [{"id": "L2", "error": "boom"}]
    monkeypatch.setattr(routes_post, "_render_lines_indextts2", lambda jobs: [{"ok": False, "error": "no GPU"} for _ in jobs])
    with pytest.raises(PlanError, match="no GPU"):
        routes_post._v2_dialogue_render(_req(body))

def test_kokoro_language_comes_from_the_voice_id(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        _sine_wav(Path(cmd[-1]), 0.1)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(routes_post, "find_kokoro_python", lambda: "/other/python")
    monkeypatch.setattr(routes_post.subprocess, "run", fake_run)
    for voice, lang in (("ef_dora", "e"), ("bm_fable", "b"), ("am_puck", "a"), ("Puck", "a"), ("zm_yunjian", "z")):
        routes_post._render_line_kokoro("hola", voice, "american", 1.0, tmp_path / "k.wav")
        assert calls[-1][3] == lang, voice
