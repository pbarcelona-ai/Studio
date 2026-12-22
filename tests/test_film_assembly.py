"""Step 21's Runtime and crossfade, Step 20's resolution target and de-flicker, and ACE-Step in Steps 03 and 17."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from studio_app import engines, film_assembly as fa, pipeline_engines as pe, routes_get, routes_post as rp
from studio_app.api import Request
from studio_app.common import PlanError

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")


def _clip(path: Path, size: str, seconds: float, fps: int = 16) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:r={fps}:d={seconds}", "-f", "lavfi", "-i", f"sine=440:d={seconds}",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@pytest.fixture
def film(tmp_path, monkeypatch):
    pd = tmp_path / "t"
    for i, size in ((1, "320x184"), (2, "640x360"), (3, "184x320")):
        _clip(pd / "videos" / f"S001-0{i}.mp4", size, 2.0)
    (pd / "shots").mkdir()
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "shots": [{"n": i, "seconds": 2.0} for i in (1, 2, 3)]}]}), encoding="utf-8")
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(pe, "pdir", lambda slug, kind="book": pd)
    return pd


def test_a_crossfade_does_not_move_the_cuts():
    for fade in (0, 0.5, 2.0):
        plan = fa.layout([2.5, 2.0, 0.5], fade)
        assert [p["start"] for p in plan] == [0, 60, 108] and plan[-1]["start"] + plan[-1]["frames"] == 120
        assert all(a["start"] + a["frames"] == b["start"] + b["fade"] for a, b in zip(plan, plan[1:]))      # the tail lies under the fade
    assert [p["fade"] for p in fa.layout([2.5, 2.0, 0.5], 2.0)] == [0, 24, 6]                               # never over half of a short shot


@needs_ffmpeg
def test_the_film_fades_keeps_its_length_and_has_the_sound(film):
    _clip(film / "audio" / "mix" / "x.mp4", "64x64", 3.0)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(film / "audio" / "mix" / "x.mp4"), str(film / "audio" / "mix" / "master_mix.wav")], check=True)
    rp._v2_export_make(Request(body={"project": "t", "target": "master_mp4", "runtime": "ffmpeg", "crossfade": 0.5}))
    out = film / "films" / "master_cut.mp4"
    assert fa.frames_in(out) == 144 and pe._size(out) == "1920x1080"
    info = subprocess.run([FFMPEG, "-hide_banner", "-i", str(out)], capture_output=True, text=True).stderr
    assert "Audio: aac" in info and "bt709" in info and not list((film / "films").glob(".tmp*"))


@needs_ffmpeg
def test_a_long_film_fits_in_a_windows_command(tmp_path, monkeypatch):
    """300 clips in a deep folder: their full paths and the edit list passed Windows' 32,767 characters (WinError 206)."""
    pd = tmp_path / ("a_long_project_folder_name_" * 4)
    one = _clip(tmp_path / "one.mp4", "64x36", 0.5)
    scenes = []
    for s in range(1, 16):
        scenes.append({"id": f"S{s:03d}", "shots": [{"n": n, "seconds": 0.125} for n in range(1, 21)]})
        for n in range(1, 21):
            dst = pd / "videos" / f"S{s:03d}-{n:02d}.mp4"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(one, dst)
    (pd / "shots").mkdir()
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": scenes}), encoding="utf-8")
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(pe, "pdir", lambda slug, kind="book": pd)
    assert sum(len(str(p)) + 4 for p in (pd / "videos").glob("*.mp4")) > 32767                            # the old command could not start
    sent = []
    real = subprocess.run
    monkeypatch.setattr(rp.subprocess, "run", lambda cmd, **kw: sent.append(subprocess.list2cmdline(cmd)) or real(cmd, **kw))
    rp._v2_export_make(Request(body={"project": "t", "target": "master_mp4"}))
    assert len(sent) == 1 and len(sent[0]) < 32767 and "-/filter_complex" in sent[0]
    assert fa.frames_in(pd / "films" / "master_cut.mp4") == 900                                            # 300 shots of 3 frames at 24 fps
    assert not [p.name for p in (pd / "films").iterdir() if p.name != "master_cut.mp4"]                    # no graph or temp file left


@needs_ffmpeg
@pytest.mark.parametrize("runtime", ["remotion", "hyperframes", "blender"])
def test_the_picked_runtime_really_makes_the_film(film, monkeypatch, runtime):
    asked = []

    def maker(pieces, plan, out, size, folder):
        asked.append((runtime, len(pieces), size))
        fa._ffmpeg(pieces, plan, out, size, folder)
    monkeypatch.setitem(fa._MAKERS, runtime, maker)
    rp._v2_export_make(Request(body={"project": "t", "target": "shorts_9x16", "runtime": runtime}))
    assert asked == [(runtime, 3, (1080, 1920))] and pe._size(film / "films" / "shorts_9x16.mp4") == "1080x1920"


@needs_ffmpeg
def test_a_film_that_fails_or_is_too_short_replaces_nothing(film, monkeypatch):
    out = film / "films" / "master_cut.mp4"
    out.parent.mkdir()
    out.write_bytes(b"the old film")
    monkeypatch.setitem(fa._MAKERS, "blender", lambda pieces, plan, out, size, folder: shutil.copyfile(pieces[0], out))
    with pytest.raises(PlanError, match="instead of 144"):
        rp._v2_export_make(Request(body={"project": "t", "target": "master_mp4", "runtime": "blender"}))
    for bad in ({"runtime": "imovie"}, {"crossfade": "long"}):
        with pytest.raises(PlanError):
            rp._v2_export_make(Request(body={"project": "t", "target": "master_mp4", **bad}))
    assert out.read_bytes() == b"the old film" and [p.name for p in out.parent.iterdir()] == ["master_cut.mp4"]


def test_a_missing_program_says_what_to_do(monkeypatch, tmp_path):
    monkeypatch.setattr(fa.remotion_composer, "remotion_status", lambda: {"available": False, "hint": "Run 'npm install'"})
    monkeypatch.setattr(fa.hyperframes_composer, "hyperframes_status", lambda: {"available": False, "hint": "Install Node.js"})
    monkeypatch.setattr(fa, "blender_path", lambda: None)
    for maker, says in ((fa._remotion, "npm install"), (fa._hyperframes, "Install Node.js"), (fa._blender, "Blender was not found")):
        with pytest.raises(PlanError, match=says):
            maker([], [], tmp_path / "o.mp4", (1, 1), tmp_path)


def test_hyperframes_page_places_every_shot():
    plan = fa.layout([2.0, 2.0], 0.5)
    page = fa.hyperframes_page(["a.mp4", "b.mp4"], plan, (1080, 1920))
    assert page.count("<video") == 2 and 'data-start="2.000000" data-duration="2.000000"' in page and 'data-width="1080"' in page
    assert page.count("tl.fromTo") == 1 and "http" not in page                                              # nothing is loaded from the internet


# ---------------------------------------------------------------- Step 20
def _polish(film, **body):
    return pe._v2_upscale_run(Request(body={"project": "t", "engine": "none", "target": "1080p", "deflicker": False, **body}))


@needs_ffmpeg
def test_the_target_size_is_really_made_and_the_original_kept(film):
    clips = [film / "videos" / f"S001-0{i}.mp4" for i in (1, 2, 3)]
    before = clips[0].read_bytes()
    res = _polish(film, deflicker=True)
    assert res["upscaled"] == ["S001-01", "S001-02", "S001-03"] and not res["failed"]
    assert [pe._size(c) for c in clips] == ["1878x1080", "1920x1080", "1080x1878"]                          # the shape is kept, upright too
    info = subprocess.run([FFMPEG, "-hide_banner", "-i", str(clips[0])], capture_output=True, text=True).stderr
    assert "Audio:" in info and (film / "videos" / "pre_upscale" / "S001-01.mp4").read_bytes() == before
    assert _polish(film, deflicker=True)["skipped"] == 3                                                    # the same settings again: nothing to do
    saved = json.loads((film / "postprod_v2.json").read_text(encoding="utf-8"))["polish"]
    assert saved["upscaled"]["S001-02"]["engine"] == "none"


@needs_ffmpeg
def test_4k_doubles_twice_and_the_film_is_4k(film, monkeypatch):
    runs = []

    def run(engine, items, **_kw):
        runs.append((engine, len(items)))
        for it in items:
            w, h = (int(x) for x in pe._size(Path(it["video"])).split("x"))
            pe.ffmpeg(["-i", it["video"], "-vf", f"scale={2 * w}:{2 * h}", it["out"]])
        return [{"ok": True} for _ in items]
    monkeypatch.setattr(engines, "run", run)
    monkeypatch.setattr(engines, "ready", lambda e: True)
    _polish(film, engine="seedvr2_3b", target="4k", shot_id="S001-02")
    assert runs == [("seedvr2_3b", 1), ("realesrgan", 1)] and pe._size(film / "videos" / "S001-02.mp4") == "3840x2160"
    rp._v2_export_make(Request(body={"project": "t", "target": "master_mp4"}))
    assert pe._size(film / "films" / "master_cut.mp4") == "3840x2160"


@needs_ffmpeg
def test_a_lip_synced_clip_is_not_taken_back_to_before_the_lip_sync(film):
    clip, keep = film / "videos" / "S001-01.mp4", film / "videos" / "pre_upscale"
    _polish(film, shot_id="S001-01")
    import os
    os.utime(clip, (1, 1))                                                                                  # changed since, at the same size: a lip sync
    synced = clip.read_bytes()
    assert _polish(film, shot_id="S001-01")["skipped"] == 1
    assert _polish(film, shot_id="S001-01", target="4k")["upscaled"] == ["S001-01"]
    assert (keep / "S001-01.mp4").read_bytes() == synced and (keep / "S001-01_before_lipsync.mp4").is_file()
    with pytest.raises(PlanError, match="resolution target"):
        _polish(film, target="8k")


@needs_ffmpeg
def test_a_clip_rendered_again_at_the_same_size_is_done_again(film):
    import os
    _polish(film, shot_id="S001-02", target="none", deflicker=True)                                         # only de-flickered: its size stays
    os.utime(film / "videos" / "S001-02.mp4", (1, 1))
    assert _polish(film, shot_id="S001-02", target="none", deflicker=True)["upscaled"] == ["S001-02"]


# ---------------------------------------------------------------- ACE-Step
def test_ace_step_is_one_engine_everywhere_and_makes_long_pieces_in_one_go(tmp_path, monkeypatch):
    opts = [o["id"] for o in routes_get.build_step_hardware_plan("")["steps"]["17"]["options"]]
    assert opts.count("ace_step") == 1 and "ace_step" in [e["id"] for e in engines.listing("music")]
    asked = []
    monkeypatch.setattr(engines, "run_one", lambda engine, item, **kw: asked.append((engine, item["seconds"])) or Path(item["out"]).write_bytes(b"x"))
    monkeypatch.setattr(pe, "ffmpeg", lambda args, timeout=0: Path(args[-1]).write_bytes(b"x"))
    for engine in ("ace_step", "musicgen"):
        pe.make_sound(engine, "piano", tmp_path / "o.wav", 90, kind="music")
    assert asked == [("ace_step", 90), ("musicgen", 30.0)]


# ---------------------------------------------------------------- the page
def test_the_page_sends_what_is_picked_in_steps_17_20_and_21(server):
    from conftest import TOKEN
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("needs node and jsdom")
    r = subprocess.run(["node", "stepchoices.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out.get("film"), out["errors"]
    assert len(out["header"]) == 1 and out["sound"] == ["ace_step", "local_synth"]
    assert (out["polish"]["target"], out["polish"]["deflicker"], out["polish"]["engine"]) == ("4k", True, "realesrgan")
    assert out["runtimes"] == ["ffmpeg", "remotion", "hyperframes", "blender"]
    assert (out["film"]["runtime"], out["film"]["crossfade"], out["film"]["async"]) == ("blender", 1, True)


@needs_ffmpeg
def test_a_4k_short_stays_4k_when_it_is_reframed(film):
    (film / "postprod_v2.json").write_text(json.dumps({"polish": {"upscale_target": "4k"}}), encoding="utf-8")
    for target in ("master_mp4", "shorts_9x16"):
        rp._v2_export_make(Request(body={"project": "t", "target": target, "auto_reframe": True}))
    assert pe._size(film / "films" / "shorts_9x16.mp4") == "2160x3840"
