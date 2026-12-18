"""Create Anything's sound: dialogue, sound effects and the mix are made apart (studio_app/clip_audio_routes.py). FFmpeg is real."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import templates  # noqa: E402
from studio_app import clip_audio_routes as ca, gallery, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
NEON = next(t for t in templates.TEMPLATES if t["id"] == "t2v_neon_city")


def _tone(path, hz, secs, gain=0.4):
    path.parent.mkdir(parents=True, exist_ok=True)
    x = np.sin(2 * np.pi * hz * np.arange(int(24000 * secs)) / 24000) * gain
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def _level(clip, hz, a, b):
    """How loud the tone `hz` is between a and b seconds."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-ac", "1", "-ar", "24000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)[int(a * 24000):int(b * 24000)]
    return float(np.abs(np.dot(x, np.exp(-2j * np.pi * hz * np.arange(len(x)) / 24000))) / max(1, len(x)) * 2)


@pytest.fixture()
def made(tmp_path, monkeypatch):
    """A set with a 4 s clip of the Neon City prompt (as "Use this" sends it: without the sound sentence), a 1 s line and 1 s of effects."""
    sets = tmp_path / "prompts"
    monkeypatch.setattr(gallery, "PROMPT_SETS", sets)
    monkeypatch.setattr(gallery, "LIBRARY_MEDIA", tmp_path / "lib")
    monkeypatch.setattr(gallery, "compare_data", lambda: {"prompts": []})
    clip = sets / "s" / "videos" / "single_1.mp4"
    clip.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=16:d=4", "-pix_fmt", "yuv420p", str(clip)], check=True)
    clip.with_name(clip.name + ".render.json").write_text(json.dumps({"prompt": templates.split_audio(NEON)["video_prompt"], "model": "wan2gp"}), encoding="utf-8")
    _tone(sets / "s" / "audio" / "d.wav", 1000, 1)
    _tone(sets / "s" / "audio" / "x.wav", 300, 1)
    return sets


def _mix(**kw):
    return ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "dialogue": "s/audio/d.wav", "sfx": "s/audio/x.wav", **kw}))


def test_the_mix_is_a_new_clip_in_the_prompts_library_folder(made):
    res = _mix()
    out = made / res["file"]
    assert out.is_file() and (made / "s/videos/single_1.mp4").is_file() and res["seconds"] == pytest.approx(4, abs=0.1)
    assert _level(out, 1000, 0.1, 0.9) > 0.05 and _level(out, 1000, 1.5, 3.5) < 0.01       # the line, then it is over
    assert _level(out, 300, 2, 3.4) > 0.02                                             # 1 s of effects goes on for the whole clip
    assert _level(out, 300, 0.4, 0.9) < 0.5 * _level(out, 300, 2, 3.4)                     # and dips under the voice
    sample = next(t for t in gallery.library()["templates"] if t["id"] == "t2v_neon_city")["sample"]
    assert sample["file"].endswith("_mix.mp4") and sample["model"] == "wan2gp + sound"
    assert _level(gallery.LIBRARY_MEDIA.parent / "lib" / sample["file"].split("/", 1)[1], 1000, 0.1, 0.9) > 0.05      # the small copy keeps it
    side = made / "s/videos/single_1.mp4.render.json"
    for prompt in (NEON["prompt"], templates.split_audio(NEON)["video_prompt"]):          # with or without the sound sentence
        side.write_text(json.dumps({"prompt": prompt}), encoding="utf-8")
        clip, = ca.clips()                                                        # a mix is not offered to mix again
        assert clip["file"] == "s/videos/single_1.mp4" and clip["prompt"] == gallery._prompt_key(templates.split_audio(NEON)["video_prompt"])


@pytest.mark.parametrize("balance", list(ca.BALANCES))
def test_every_balance(made, balance):
    out = made / _mix(balance=balance)["file"]
    voice, effects = _level(out, 1000, 0.2, 0.9), _level(out, 300, 0.2, 0.9)
    assert {"duck": voice > 2 * effects, "voice": voice > 2 * effects, "even": 0.5 < voice / effects < 2, "effects": effects > 2 * voice,
            "dialogue_only": effects < 0.005 < voice, "sfx_only": voice < 0.005 < effects}[balance], (voice, effects)


def test_volumes_and_start(made):
    loud, off = made / _mix(balance="even")["file"], made / _mix(balance="even", dialogue_volume=0, sfx_volume=50)["file"]
    assert _level(off, 1000, 0.2, 0.9) < 0.005 and _level(off, 300, 2, 3) == pytest.approx(0.5 * _level(loud, 300, 2, 3), rel=0.15)
    end = made / _mix(balance="dialogue_only", start="end")["file"]
    assert _level(end, 1000, 0.2, 2.5) < 0.005 < _level(end, 1000, 3.2, 3.8)


@pytest.mark.parametrize("overflow,seconds", [("hold", 5.3), ("speed", 4), ("cut", 4)])
def test_a_line_longer_than_the_clip(made, overflow, seconds):
    _tone(made / "s" / "audio" / "d.wav", 1000, 5)
    res = _mix(overflow=overflow)
    assert res["seconds"] == pytest.approx(seconds, abs=0.1) and ca._seconds(made / res["file"]) == pytest.approx(seconds, abs=0.15)
    assert bool(res["warnings"]) == (overflow == "cut")


@pytest.mark.parametrize("body", [{"clip": "../x.mp4"}, {"clip": "s/audio/d.wav"}, {"dialogue": "s/videos/single_1.mp4"}, {"balance": "loudest"},
                                  {"dialogue": "", "sfx": ""}, {"dialogue_volume": 900}, {"dialogue": "", "balance": "dialogue_only"}])
def test_a_bad_request_is_refused(made, body):
    with pytest.raises(PlanError):
        _mix(**body)


def test_dialogue_is_spoken_in_order_by_two_voices(made, monkeypatch):
    said = []

    def kokoro(text, voice, dialect, speed, path, **_):
        said.append((voice, text))
        _tone(path, 440, 1)
    monkeypatch.setattr(routes_post, "find_kokoro_python", lambda: "python")
    monkeypatch.setattr(routes_post, "_render_line_kokoro", kokoro)
    res = ca._clip_dialogue(Request(body={"set": "s", "text": 'Who is there?\n\nB: "Only me."\na: Oh.', "engine": "kokoro", "voice": "af_heart", "voice2": "am_adam"}))
    assert said == [("af_heart", "Who is there?"), ("am_adam", "Only me."), ("af_heart", "Oh.")]
    assert res["seconds"] == pytest.approx(3.6, abs=0.1) and (made / res["file"]).is_file()
    with pytest.raises(PlanError):
        ca._clip_dialogue(Request(body={"set": "s", "text": "x", "engine": "kokoro", "voice": "../x"}))


def test_the_built_in_effects_and_the_recordings(made, monkeypatch):
    res = ca._clip_sfx(Request(body={"set": "s", "text": "rain, distant thunder", "engine": "synth", "seconds": "5"}))
    assert (made / res["file"]).is_file() and res["seconds"] >= 5 and not res["warnings"]
    monkeypatch.setattr(ca.sfx_local, "search_openverse", lambda q, *a: [] if "zither" in q else [{"url": "https://e/" + q, "attribution": q}])
    monkeypatch.setattr(ca.sfx_local, "download_and_convert", lambda u, dest, secs: _tone(dest, 300, 1))
    res = ca._clip_sfx(Request(body={"set": "s", "text": "rain and zither", "engine": "openverse", "seconds": 5}))
    assert res["credits"] == ["rain"] and "zither" in res["warnings"][0] and res["seconds"] == pytest.approx(5, abs=0.1)


def test_every_video_prompt_has_its_sound_apart():
    for t in templates.TEMPLATES:
        p = templates.split_audio(t)
        assert bool(p["sfx"]) == (t["kind"] == "video") and not re.search(r"\bAudio\b", p["video_prompt"]), t["id"]
    assert templates.split_audio({"id": "x", "kind": "video", "prompt": 'A man waves. Dialogue: "Hello there." Audio includes wind.'}) == {
        "video_prompt": "A man waves.", "sfx": "wind", "dialogue": "Hello there."}


def test_narration_plays_first_and_the_line_follows_it(made):
    # full test 02 version f: a narrator over the shot and a character's line, one mix (the line can be lip-synced, not the narration)
    _tone(made / "s" / "audio" / "n.wav", 600, 1)
    res = _mix(narration="s/audio/n.wav")
    out = made / res["file"]
    assert _level(out, 600, 0.1, 0.9) > 0.05 and _level(out, 1000, 0.1, 0.9) < 0.01          # the narration first
    assert _level(out, 1000, 1.4, 2.2) > 0.05 and _level(out, 600, 1.4, 2.2) < 0.01          # then the line, after it
    assert _level(out, 300, 0.3, 0.9) < 0.5 * _level(out, 300, 3, 3.8)                        # effects dip under the narration too
    assert json.loads((out.with_name(out.name + ".render.json")).read_text(encoding="utf-8"))["narration"] == "s/audio/n.wav"
    alone = made / ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "narration": "s/audio/n.wav", "balance": "dialogue_only"}))["file"]
    assert _level(alone, 600, 0.1, 0.9) > 0.05 and ca._seconds(alone) == pytest.approx(4, abs=0.15)


def test_music_can_cover_a_short_film():
    assert ca._length({"seconds": 130}, ca.MUSIC_LONGEST) == 130 and ca._length({"seconds": 130}) == 30


def test_keep_sound_lays_music_under_the_clips_own_sound(made):
    # full test 02 versions h and i: the joined film's effects (or voices) stay, the score goes under them
    with_fx = made / _mix(balance="sfx_only")["file"]                     # a clip whose own sound is the 300 Hz effects
    _tone(made / "s" / "audio" / "m.wav", 150, 2)
    rel = with_fx.relative_to(made).as_posix()
    res = ca._clip_mix(Request(body={"clip": rel, "music": "s/audio/m.wav", "keep_sound": True}))
    out = made / res["file"]
    assert _level(out, 300, 1, 3) > 0.02 and _level(out, 150, 1, 3) > 0.002            # both: the effects stayed, the music is under
    dropped = made / ca._clip_mix(Request(body={"clip": rel, "music": "s/audio/m.wav"}))["file"]
    assert _level(dropped, 300, 1, 3) < 0.005                                          # without it the mix replaces the clip's sound
    silent = made / ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "music": "s/audio/m.wav", "keep_sound": True}))["file"]
    assert _level(silent, 150, 1, 3) > 0.002                                           # a clip without sound: nothing to keep, no error


def test_a_clip_that_speaks_waits_for_the_narration(made):
    # full test 02 versions f and i: Pika said its line from 0 s and the narration, also from 0 s, buried it
    speaking = made / _mix(balance="dialogue_only")["file"]                 # a clip that says its own line (1000 Hz) at 0-1 s
    _tone(made / "s" / "audio" / "n.wav", 600, 1)
    rel = speaking.relative_to(made).as_posix()
    out = made / ca._clip_mix(Request(body={"clip": rel, "narration": "s/audio/n.wav", "sfx": "s/audio/x.wav",
                                            "keep_sound": True, "own_speech": True}))["file"]
    assert _level(out, 600, 0.1, 0.9) > 0.05 and _level(out, 1000, 0.1, 0.9) < 0.01          # the narration first
    assert _level(out, 1000, 1.4, 2.2) > 0.05 and _level(out, 600, 1.4, 2.2) < 0.01          # then the clip's own line
    assert ca._seconds(out) == pytest.approx(4 + 1.3, abs=0.15)                              # over the held first picture
    assert _level(out, 300, 1.4, 2.2) < 0.5 * _level(out, 300, 3.5, 4.5)                     # effects dip under the clip's line
    with pytest.raises(ca.PlanError):
        ca._clip_mix(Request(body={"clip": rel, "dialogue": "s/audio/d.wav", "keep_sound": True, "own_speech": True}))


def test_music_alone_is_not_a_quiet_bed(made):
    # full test 02 version b: a film with only its score came out at -25 LUFS beside -15 for the others
    _tone(made / "s" / "audio" / "m.wav", 150, 4)
    alone = made / ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "music": "s/audio/m.wav"}))["file"]
    under = made / ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "music": "s/audio/m.wav", "sfx": "s/audio/x.wav"}))["file"]
    assert _level(alone, 150, 1, 3) > 2.5 * _level(under, 150, 1, 3)
