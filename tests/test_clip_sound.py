"""Pika's sound kept for a Step 19 shot, its place in the Step 22 mix, and the model licences in Help > About (no model runs)."""
import array
import json
import math
import sys
import wave
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import step_layout  # noqa: E402
from local_runners import pika_flex  # noqa: E402
from studio_app import clip_sound as snd, clip_source, engines, model_licences, pipeline_engines, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402


def wav(f, level, seconds=1.0, rate=48000):
    f.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(f), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(array.array("h", [int(level * 32767)] * int(seconds * rate) * 2).tobytes())


@pytest.fixture
def film(tmp_path, monkeypatch):
    """Three one-second shots with clips."""
    root = step_layout.project_path(tmp_path / "demo")
    shots = [{"n": n, "type": "MS", "seconds": 1, "characters": ["RED FOX"], "action": "The fox trots", "sound": "Insect hum. Soft steps."} for n in (1, 2, 3)]
    (root / "shots").mkdir(parents=True)
    (root / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "heading": "EXT. FIELD - DAY", "shots": shots}]}), encoding="utf-8")
    (root / "videos").mkdir(parents=True)
    for n in (1, 2, 3):
        (root / "videos" / f"S001-0{n}.mp4").write_bytes(b"v" * 200)
    for mod, name in ((routes_post, "pdir"), (clip_source, "project_dir")):
        monkeypatch.setattr(mod, name, lambda *_a, **_k: root)
    monkeypatch.setenv("STUDIO_CAST_CHECK", "0")
    return root


def levels(pd, **kw):
    """The mix's level in the middle of each shot."""
    out = pd / "mix.wav"
    n = routes_post._mix_stems_to_wav(pd, [], out, foley_db=0, score_db=0, **kw)
    with wave.open(str(out), "rb") as w:
        pcm = array.array("h")
        pcm.frombytes(w.readframes(n))
    return [round(pcm[int((i + 0.5) * 48000) * 2] / 32767, 2) for i in range(3)]


def test_a_kept_sound_takes_the_place_of_the_effects_in_its_shot(film):
    wav(film / "audio" / "foley" / "scene_S001.wav", 0.1)
    wav(snd.path(film, "S001-02"), 0.5)
    assert levels(film) == [0.1, 0.5, 0.1]


def test_a_kept_sound_beside_the_master_track_and_alone(film):
    wav(snd.path(film, "S001-02"), 0.5)
    assert levels(film) == [0, 0.5, 0]
    f = film / "audio" / "foley" / "foley_master.wav"         # 0.1, 0.2, 0.3: one second each
    f.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(f), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(array.array("h", [int(v * 32767) for v in (0.1, 0.2, 0.3) for _ in range(96000)]).tobytes())
    assert levels(film) == [0.1, 0.5, 0.3]                    # it runs on, and does not start again at each shot
    snd.drop(film, "S001-02")
    assert levels(film) == [0.1, 0.2, 0.3]


def test_a_short_sound_is_not_repeated_and_a_broken_one_is_passed_over(film):
    wav(film / "audio" / "foley" / "scene_S001.wav", 0.1)
    wav(snd.path(film, "S001-01"), 0.5, seconds=0.2)
    snd.path(film, "S001-03").write_bytes(b"not a wav" * 30)
    assert levels(film) == [0, 0.1, 0.1]


def test_only_clips_that_are_in_the_film_bring_their_sound(film):
    for n in (1, 2):
        wav(snd.path(film, f"S001-0{n}"), 0.5)
    cloud = film / "videos" / "gemini_omni_12_flash"
    cloud.mkdir()
    (cloud / "S001-01.mp4").write_bytes(b"v" * 200)           # a cloud take of the shot wins
    assert list(snd.of_timeline(film, routes_post._film_timeline(film))) == ["S001-02"]


def test_the_mix_and_the_stems_can_be_made_from_kept_sounds_alone(film):
    wav(snd.path(film, "S001-02"), 0.5)
    res = routes_post._v2_audio_mix_render(Request(query={}, body={"project": "demo"}))
    assert res["stems"]["clip_sounds"] == ["S001-02"] and res["stems"]["foley"]
    wav(film / "audio" / "dialogue" / "S001_01.wav", 0.1)
    assert routes_post._v2_export_make(Request(query={}, body={"project": "demo", "target": "stems_zip"}))["files"] == 3
    with zipfile.ZipFile(film / "exports" / "audio_stems.zip") as z:
        assert sorted(z.namelist()) == ["clip_sound/S001-02.wav", "dialogue/S001_01.wav", "mix/master_mix.wav"]


@pytest.fixture
def pika(film, monkeypatch):
    asked = []

    def make(_engine, _runner, *, prompt, out_mp4, **_k):
        asked.append(prompt)
        pipeline_engines.ffmpeg(["-f", "lavfi", "-i", "testsrc=s=64x36:d=5:r=24", "-f", "lavfi", "-i", "sine=440:d=5", "-pix_fmt", "yuv420p", str(out_mp4)])
    monkeypatch.setattr(pika_flex, "problem", lambda *_a: "")
    monkeypatch.setattr(pika_flex, "make_clip", make)
    monkeypatch.setattr("studio_app.gpus.gpu_profile", lambda: {"backend": "cuda"})
    (film / "keyframes").mkdir(parents=True)
    (film / "keyframes" / "S001-01.png").write_bytes(b"k" * 200)

    def render(**body):
        return routes_post._v2_video_render(Request(query={}, body={"project": "demo", "id": "S001-01", "engine": "pika_h3_flex_turbo", **body}))
    return render, asked


def test_render_keeps_the_sound_only_when_asked(film, pika):
    render, asked = pika
    res = render(keep_sound=True)
    assert any("Insect hum. Soft steps. No music" in p.read_text(encoding="utf-8") for p in film.parent.rglob("*video motion*.txt"))
    assert "Insect hum. Soft steps. No music" in asked[0] and res["sound_url"].startswith("/file/demo/videos/clip_sound/S001-01.wav") and res["notes"] == []
    with wave.open(str(snd.path(film, "S001-01")), "rb") as w:
        assert w.getframerate() == 48000 and w.getnchannels() == 2 and math.isclose(w.getnframes() / 48000, 1.0, abs_tol=0.05)
    res = render()                                             # a new take without it
    assert res["sound_url"] == "" and not snd.path(film, "S001-01").exists() and "Sound:" not in asked[1]
    render(keep_sound=True)
    snd._remove(Request(query={}, body={"project": "demo", "shot": "S001-01"}))
    assert not snd.there(film, "S001-01")


def test_a_failed_render_keeps_the_clip_and_its_sound(film, pika, monkeypatch):
    render, _ = pika
    render(keep_sound=True)
    monkeypatch.setattr(pika_flex, "make_clip", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("no")))
    with pytest.raises(RuntimeError):
        render()
    assert snd.there(film, "S001-01")


def test_a_clip_without_sound_is_said(film, tmp_path):
    wav(snd.path(film, "S001-01"), 0.5)
    (tmp_path / "x.mp4").write_bytes(b"nothing")
    assert "could not be kept" in snd.take(film, "S001-01", tmp_path / "x.mp4", 1.0)
    assert not list(snd.path(film, "S001-01").parent.glob("*.wav")) and "natural sounds" in snd.prompt_with_sound("The fox trots.", "")


# ---- the licences
def test_licences_are_in_about():
    rows = model_licences.listing()
    by = {r["licence"]: r for r in rows}
    assert "MiniMax" in rows[0]["licence"] and "South Korea" in rows[0]["note"] and "Pika H3 Flex and Flex Turbo" in rows[0]["models"]
    assert "MusicGen" in by["Non-commercial use only"]["models"] and by["Apache-2.0"]["note"] == ""
    assert len({str(k).lower() for k in by}) == len(by)


def test_no_licence_is_shown_where_a_model_is_picked():
    assert not any("commercial" in e["label"].lower() or "licen" in e["label"].lower() for e in engines.listing())
    for f in ("index.html", "static/js/create_anything.js", "static/js/studio_v2.js", "static/js/film.js"):
        text = (ROOT / "web" / f).read_text(encoding="utf-8").lower()
        assert "non-commercial" not in text and "h3 licence" not in text and "research license" not in text, f
    assert "model_licences" in (ROOT / "web/static/js/menubar.js").read_text(encoding="utf-8")


def test_a_film_without_music_leaves_an_old_score_out(film):
    """No background music: an earlier run's score_master.wav on disk is not mixed in (Gemini C1)."""
    wav(film / "audio" / "foley" / "scene_S001.wav", 0.1)
    wav(film / "audio" / "score" / "score_master.wav", 0.3, seconds=3)
    assert levels(film, ducking=False) == [0.4, 0.4, 0.4]
    assert levels(film, ducking=False, use_score=False) == [0.1, 0.1, 0.1]


# ---------------------------------------------------------------- a line stays above what lies under it
def _under(effects=0.4, music=0.2, voice=0.1):
    n = 48000
    line = [voice if k % 2 else -voice for k in range(n)]
    fx, mus = routes_post._under_speech([(n, line)], 3 * n, 1.0, ([effects] * n, 1.0), ([music] * n, 1.0), 0.45)
    return n, fx, mus


def test_loud_effects_go_well_under_the_line_and_come_back():
    n, fx, mus = _under()
    assert fx[0] == mus[0] == fx[-1] == mus[-1] == 1.0
    mid = n + n // 2
    bed = ((0.4 * fx[mid]) ** 2 + (0.2 * mus[mid]) ** 2) ** 0.5
    assert abs(bed - 0.1 * 10 ** (-0.5)) < 0.001                       # 10 dB under the voice
    assert max(abs(fx[i + 1] - fx[i]) for i in range(3 * n - 1)) < 0.001      # no steps to be heard


def test_quiet_effects_are_lowered_no_more_than_before():
    n, fx, mus = _under(effects=0.01, music=0.01)
    assert abs(fx[n + 100] - 0.75) < 1e-6 and abs(mus[n + 100] - 0.45) < 1e-6


def test_the_mix_keeps_a_line_above_the_effects(film):
    wav(film / "audio" / "foley" / "foley_master.wav", 0.5)
    line = film / "audio" / "dialogue" / "S001-01.wav"
    wav(line, 0.2)
    said = {}
    for ducking in (True, False):
        out = film / "mix.wav"
        n = routes_post._mix_stems_to_wav(film, [line], out, foley_db=0, score_db=0, ducking=ducking)
        with wave.open(str(out), "rb") as w:
            pcm = array.array("h")
            pcm.frombytes(w.readframes(n))
        said[ducking] = [round(pcm[int((i + 0.5) * 48000) * 2] / 32767, 2) for i in range(3)]
    assert 0.7 in said[False] and 0.7 not in said[True] and 0.26 in said[True] and 0.5 in said[True]
