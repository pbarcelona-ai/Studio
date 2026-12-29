"""The extra engines (studio_app/engines.py) and their places in the Pipeline (studio_app/pipeline_engines.py). No engine runs:
a stand-in writes the files. FFmpeg is real."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from studio_app import cleanup, clip_audio_routes as ca, engines, gallery, pipeline_engines as pe, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def _clip(path, secs=2.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=64x64:r=16:d={secs}", "-pix_fmt", "yuv420p", str(path)], check=True)


@pytest.fixture()
def fake(monkeypatch):
    """engines.run with a stand-in that writes a tone, a picture or a copy of the clip. Returns the calls."""
    calls = []

    def run(engine, items, **kw):
        calls.append((engine, items))
        for it in items:
            out = Path(it["out"])
            if out.suffix == ".wav":
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=440:d={it.get('seconds', 1)}", str(out)], check=True)
            elif out.suffix == ".mp4":
                out.write_bytes(Path(it["video"]).read_bytes() + b"big")
            else:
                out.write_bytes(b"png" * 100)
        return [{"ok": True, "size": "128x128"} for _ in items]
    monkeypatch.setattr(engines, "run", run)
    return calls


@pytest.fixture()
def sets(tmp_path, monkeypatch):
    base = tmp_path / "repo" / "projects" / "prompts"
    monkeypatch.setattr(gallery, "PROMPT_SETS", base)
    monkeypatch.setattr(cleanup, "ROOT", tmp_path / "repo")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    _clip(base / "s" / "videos" / "single_1.mp4")
    (base / "s" / "videos" / "single_1.mp4.render.json").write_text(json.dumps({"prompt": "a fox", "model": "m"}), encoding="utf-8")
    return base


# ---------------------------------------------------------------- delete
def test_delete_moves_the_result_and_its_record_to_the_trash(sets, tmp_path):
    ca._clip_delete(Request(body={"file": "s/videos/single_1.mp4"}))
    assert not list((sets / "s" / "videos").iterdir())
    assert sorted(p.name for p in (tmp_path / "home" / ".Trash").rglob("*") if p.is_file()) == ["single_1.mp4", "single_1.mp4.render.json"]


@pytest.mark.parametrize("file", ["", "s", "s/promptset.json", "../../secret.png", "s/videos/../../../x.mp4", "s/videos/single_1.mp4.render.json", "s/other/a.png"])
def test_delete_touches_nothing_but_results(sets, file):
    (sets / "s" / "promptset.json").write_text("{}", encoding="utf-8")
    for p in ("s/other/a.png", "../../secret.png", "../x.mp4"):
        f = sets / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    before = sorted(sets.parent.parent.rglob("*"))
    with pytest.raises(PlanError):
        ca._clip_delete(Request(body={"file": file}))
    assert sorted(sets.parent.parent.rglob("*")) == before


def test_delete_says_so_when_the_file_is_in_use(sets, monkeypatch):
    monkeypatch.setattr(cleanup.shutil, "move", lambda *a: (_ for _ in ()).throw(PermissionError(13, "in use")))
    with pytest.raises(PlanError, match="in use"):
        ca._clip_delete(Request(body={"file": "s/videos/single_1.mp4"}))


# ---------------------------------------------------------------- the catalog
def test_an_engine_that_is_not_installed_is_listed_and_says_how_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "LOCAL_AI", tmp_path)
    assert {e["id"] for e in engines.listing()} == set(engines.ENGINES) and not any(e["ready"] for e in engines.listing())
    assert "not installed" in engines.listing("music")[0]["label"] and "commercial" not in engines.listing("music")[0]["label"]      # Help > About says it
    with pytest.raises(PlanError, match="press Install"):
        engines.run("musicgen", [{"text": "x", "out": str(tmp_path / "a.wav")}])
    for e in engines.ENGINES.values():
        assert (engines.WORKERS / f"{e['worker']}.py").is_file() and (e["env"] in engines.ENVS or e["env"] in engines.PROGRAM_ENVS)


def test_a_worker_that_crashes_reports_why_and_keeps_what_was_made(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "_env_python", lambda env: Path(sys.executable))
    monkeypatch.setattr(engines, "WORKERS", tmp_path)
    (tmp_path / "w.py").write_text("import json,sys\njson.dump([{'ok': True}], open(sys.argv[2], 'w'))\nprint('@@ 1/2 x')\nprint('out of memory')\nsys.exit(3)\n", encoding="utf-8")
    res = engines._worker("media", "w", {"items": [{}, {}]}, 30)
    assert res[0]["ok"] and not res[1]["ok"] and "out of memory" in res[1]["error"] and "@@" not in res[1]["error"]


# ---------------------------------------------------------------- Create Anything
def test_pose_picture_gets_the_visual_style_and_is_filed_under_its_own_prompt(sets, fake):
    pic = sets / "s" / "images" / "a.png"
    pic.parent.mkdir()
    pic.write_bytes(b"x" * 200)
    import character_types_registry as ctr
    style = next(s for s in ctr.load_styles() if s.get("positives")) if hasattr(ctr, "load_styles") else None
    body = {"set": "s", "engine": "pose", "prompt": "a knight", "picture": "projects/prompts/s/images/a.png", "aspect": "4:5", "negative": "hats"}
    r = ca._make_picture(Request(body={**body, **({"style_id": style["id"]} if style else {})}))
    item = fake[0][1][0]
    assert item["text"].startswith("a knight") and (not style or style["positives"] in item["text"]) and item["negative"].startswith("hats")
    assert (item["width"], item["height"]) == (896, 1120)
    side = json.loads((sets.parent.parent / (r["rel_path"] + ".render.json")).read_text(encoding="utf-8"))
    assert side["prompt"] == "a knight" and side["model"] == "pose"


def test_chatterbox_second_voice_can_be_its_own_voice(sets, fake, monkeypatch):
    ref = sets / "bob.wav"
    ref.write_bytes(b"x" * 200)
    monkeypatch.setattr(routes_post, "_voice_library_load", lambda: {"bob": {"wav_file": "bob.wav"}})
    monkeypatch.setattr(routes_post, "VOICE_LIBRARY_DIR", sets)
    ca._make_dialogue(Request(body={"set": "s", "text": "Hi\nB: Hello", "engine": "chatterbox_turbo", "voice": "bob", "voice2": "own"}))
    assert [Path(i["ref"]).name if i["ref"] else "" for i in fake[0][1]] == ["bob.wav", ""]


def test_video_effects_need_the_video_and_upscale_keeps_the_original(sets, fake):
    with pytest.raises(PlanError, match="watches the video"):
        ca._make_sfx(Request(body={"set": "s", "text": "rain", "engine": "mmaudio_video"}))
    r = ca._make_sfx(Request(body={"set": "s", "text": "rain", "engine": "mmaudio_video", "clip": "s/videos/single_1.mp4"}))
    assert fake[-1][1][0]["video"].endswith("single_1.mp4") and r["seconds"] == pytest.approx(2, abs=0.1)
    up = ca._make_upscale(Request(body={"clip": "s/videos/single_1.mp4", "engine": "realesrgan"}))
    assert (sets / up["file"]).is_file() and (sets / "s/videos/single_1.mp4").is_file()
    assert any(i["file"] == up["file"] for i in gallery.prompt_set_results()["a fox"])


def test_music_goes_under_the_mix_and_lip_sync_needs_dialogue(sets, fake, monkeypatch):
    m = ca._make_music(Request(body={"set": "s", "text": "piano", "seconds": 1}))
    r = ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "music": m["file"]}))
    assert r["seconds"] == pytest.approx(2, abs=0.1)
    with pytest.raises(PlanError, match="needs dialogue"):
        ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "music": m["file"], "lipsync": "wav2lip"}))
    from studio_app import lipsync_router
    seen = {}
    monkeypatch.setattr(routes_post, "_detect_local_lipsync_engines", lambda: {"musetalk": True})
    monkeypatch.setattr(lipsync_router, "run_musetalk", lambda root, v, a, o, shift, py: (seen.update(v=ca._seconds(v), a=ca._seconds(a)), shutil.copyfile(v, o)))
    fx = ca._make_sfx(Request(body={"set": "s", "text": "rain", "engine": "mmaudio", "seconds": 4}))      # a 4 s "line" on a 2 s clip
    r = ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "dialogue": fx["file"], "sfx": fx["file"], "music": m["file"], "lipsync": "musetalk"}))
    assert r["seconds"] == pytest.approx(4.3, abs=0.15) and seen["v"] == pytest.approx(seen["a"], abs=0.15)       # the held picture is lip-synced too
    with pytest.raises(PlanError, match="not installed"):
        ca._clip_mix(Request(body={"clip": "s/videos/single_1.mp4", "dialogue": fx["file"], "lipsync": "wav2lip"}))


# ---------------------------------------------------------------- the Pipeline
@pytest.fixture()
def film(tmp_path, monkeypatch):
    pd = tmp_path / "film"
    clips = [pd / "videos" / f"S001-0{i}.mp4" for i in (1, 2)] + [pd / "videos" / "S002-01.mp4"]
    for c in clips:
        _clip(c)
    for mod in (pe, routes_post):
        monkeypatch.setattr(mod, "pdir", lambda *a, **k: pd)
    monkeypatch.setattr(routes_post, "_film_timeline", lambda p: [(c, 2.0) for c in clips])
    return pd


def _sound(**kw):
    return routes_post._v2_sound_design_render(Request(body={"project": "f", **kw}))


def test_step_17_uses_the_picked_engine(film, fake):
    _sound(kind="foley", engine="mmaudio", prompt="rain", preset="silent", duration=8)           # typed words override the Silent preset
    _sound(kind="score", engine="musicgen", prompt="piano", mood="wonder", duration=45)          # longer than an engine makes in one go
    assert [c[0] for c in fake] == ["mmaudio", "musicgen"] and fake[1][1][0]["seconds"] == 30
    assert ca._seconds(film / "audio/score/score_master.wav") == pytest.approx(45, abs=0.1)
    _sound(kind="foley", engine="mmaudio_video", prompt="", scene="S001", duration=8)
    assert [Path(i["video"]).stem for i in fake[2][1]] == ["S001-01", "S001-02"]
    assert ca._seconds(film / "audio/foley/scene_S001.wav") == pytest.approx(4, abs=0.1)
    _sound(kind="foley", engine="mmaudio", prompt="Silent (no ambient SFX or foley).", preset="silent", duration=8)
    _sound(kind="score", engine="local_synth", prompt="", mood="wonder", duration=8)
    assert len(fake) == 3                                                                         # silence and the synthesiser need no engine
    with pytest.raises(PlanError, match="unknown sound engine"):
        _sound(kind="score", engine="mmaudio", prompt="x", mood="wonder", duration=8)


def test_step_16_voices(film, fake):
    r = routes_post._v2_dialogue_render(Request(body={"project": "f", "engine": "qwen3_tts", "lines": [
        {"id": "S001-1", "text": "Hello.", "character": "Ann", "kokoro_voice": "af_bella", "emotion": "sad", "note": "whispering"},
        {"id": "S001-2", "text": "Hi.", "character": "Bo", "qwen_voice": "Eric", "emotion": "natural", "speed": 2}]}))
    a, b = fake[0][1]
    assert len(r["rendered"]) == 2 and a["voice"] in ("Serena", "Vivian", "Ono_Anna", "Sohee") and "sad, whispering" in a["direct"]
    assert b["voice"] == "Eric" and b["direct"] == ""
    assert abs(ca._seconds(Path(a["out"])) - 1.0) < 0.06 and abs(ca._seconds(Path(b["out"])) - 1 / 1.8) < 0.06      # Speed, at most 1.8x


def test_step_20_upscales_each_clip_once_and_keeps_the_first_version(film, fake):
    go = lambda: pe._v2_upscale_run(Request(body={"project": "f", "engine": "realesrgan"}))  # noqa: E731
    first = (film / "videos/S001-01.mp4").read_bytes()
    r = go()
    assert r["upscaled"] == ["S001-01", "S001-02", "S002-01"] and (film / "videos/pre_upscale/S001-01.mp4").read_bytes() == first
    assert (film / "videos/S001-01.mp4").read_bytes() != first
    assert go() == {"status": "ok", "engine": "realesrgan", "target": "none", "upscaled": [], "failed": [], "skipped": 3}
    import os
    os.utime(film / "videos/S001-02.mp4", (1, 1))                                                 # rendered again: a new clip
    assert go()["upscaled"] == ["S001-02"]
    saved = film / "postprod_v2.json"
    rec = json.loads(saved.read_text(encoding="utf-8"))
    rec["polish"]["upscaled"]["S001-02"]["size"] = "64x64"                                        # lip-synced after it was enlarged: same size
    saved.write_text(json.dumps(rec), encoding="utf-8")
    os.utime(film / "videos/S001-02.mp4", (1, 1))
    assert go()["upscaled"] == []
    other = pe._v2_upscale_run(Request(body={"project": "f", "engine": "seedvr2_3b", "shot_id": "S001-01"}))
    assert other["upscaled"] == ["S001-01"] and "pre_upscale" in fake[-1][1][0]["video"]          # from the first version, not twice as large again
    assert (film / "videos/pre_upscale/S001-01.mp4").read_bytes() == first
    assert pe._v2_upscale_run(Request(body={"project": "f", "engine": "none"}))["upscaled"] == []


def test_step_20_keeps_settings_saved_while_it_ran(film, fake, monkeypatch):
    run = engines.run

    def slow(engine, items, **kw):
        routes_post._v2_postprod_save(Request(body={"project": "f", "polish": {"lipsync_mode": "wav2lip"}}))
        return run(engine, items, **kw)
    monkeypatch.setattr(engines, "run", slow)
    pe._v2_upscale_run(Request(body={"project": "f", "engine": "realesrgan"}))
    polish = json.loads((film / "postprod_v2.json").read_text(encoding="utf-8"))["polish"]
    assert polish["lipsync_mode"] == "wav2lip" and len(polish["upscaled"]) == 3


def test_step_18_pose_needs_a_picture(film, fake):
    out = film / "keyframes" / "S001-01.png"
    out.parent.mkdir()
    with pytest.raises(PlanError, match="no picture yet"):
        pe.keyframe("pose", "f", film, "S001-01", "a knight", out, "16:9")
    out.write_bytes(b"old" * 100)
    r = pe.keyframe("pose", "f", film, "S001-01", "a knight", out, "16:9")
    assert out.read_bytes().startswith(b"png") and r["image_url"].endswith("/S001-01.png")


def test_step_20_musetalk_runs_musetalk():
    src = (Path(routes_post.__file__)).read_text(encoding="utf-8")
    assert '"musetalk": lambda root, v, a, o, py: lipsync_router.run_musetalk(root, v, a, o, 0, py)}[chosen]' in src


def test_a_lip_sync_gets_the_graphics_memory_first(monkeypatch, tmp_path):
    """LatentSync next to a loaded Ollama model ran out of graphics memory and took many times as long."""
    import gpu_line
    from local_runners import gpu_lease
    monkeypatch.setenv("STUDIO_GPU_LINE", str(tmp_path))
    asked = []
    monkeypatch.setattr(gpu_lease, "acquire_media_lease", lambda **kw: asked.append(kw))
    with engines.on_gpu("latentsync", engines.LIPSYNC_VRAM["latentsync"]):
        assert gpu_line.busy()
    assert asked == [{"media_vram_gb": 18.0, "model_key": "latentsync", "free_comfyui": True}] and not gpu_line.busy()
    assert set(engines.LIPSYNC_VRAM) == set(ca.LIPSYNC)


def test_two_installs_do_not_run_at_once(monkeypatch):
    import threading
    import time
    now, most = [], []

    def slow(engine, _e):
        now.append(engine)
        most.append(len(now))
        time.sleep(0.2)
        now.remove(engine)
        return {"status": "ok"}
    monkeypatch.setattr(engines, "ready", lambda _e: False)
    monkeypatch.setattr(engines, "_install", slow)
    both = [threading.Thread(target=engines.install, args=(n,)) for n in ("pose", "instantid")]
    [t.start() for t in both]
    [t.join(10) for t in both]
    assert most == [1, 1]
