"""Regression tests for the Step 18 cast / reference fixes and the Step 19 -> 22 -> 23 film assembly fixes."""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import time
import wave
from pathlib import Path

import pytest

from local_runners import wan2gp_runner
from studio_app import keyframe_context as kc
from studio_app import routes_post as rp
from studio_app.api import Request

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")

FOX_TOKEN = (
    "small adult red fox, slightly smaller than the black panther, narrow pointed muzzle, "
    "clean neutral studio backdrop, no background clutter, no text"
)
PANTHER_TOKEN = "large adult black panther, several times the red fox's size, short sleek solid black coat"


def _ctx(tmp_path: Path) -> dict:
    return {
        "pd": tmp_path,
        "slug": "t",
        "style_prefix": "",
        "known_names": ["RED FOX", "BLACK PANTHER"],
        "cast_profiles": {"red fox": {"token": FOX_TOKEN}, "black panther": {"token": PANTHER_TOKEN}},
        "identity_overrides": {},
    }


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)
    return path


# ---- Step 18: character tokens, animal detection, reference choice ------------------------------------------

def test_clean_token_drops_other_cast_names_and_sheet_boilerplate(tmp_path):
    ctx = _ctx(tmp_path)
    cleaned = kc.clean_character_token(FOX_TOKEN, ctx, "RED FOX")
    assert "panther" not in cleaned.lower()
    assert "studio backdrop" not in cleaned and "no text" not in cleaned
    assert "red fox" in cleaned and "narrow pointed muzzle" in cleaned


def test_clean_token_keeps_own_description_when_names_overlap(tmp_path):
    ctx = _ctx(tmp_path)
    ctx["known_names"] = ["FOX", "RED FOX"]
    assert "small adult red fox" in kc.clean_character_token(FOX_TOKEN, ctx, "RED FOX")


def test_animals_with_a_coat_are_not_people(tmp_path):
    ctx = _ctx(tmp_path)
    assert not kc.is_human_character(ctx, "BLACK PANTHER")
    ctx["cast_profiles"]["mom"] = {"token": "woman in a red coat"}
    assert kc.is_human_character(ctx, "MOM")


def test_scene_renders_prefer_single_view_and_keep_wardrobe(tmp_path):
    ctx = _ctx(tmp_path)
    t_dir = tmp_path / "assets" / "turnarounds"
    _png(t_dir / "red_fox_sheet.png")
    _png(t_dir / "red_fox_three_quarter.png")
    _png(t_dir / "red_fox_winter_sheet.png")

    assert kc.find_character_visual_ref(ctx, "RED FOX")[0].name == "red_fox_sheet.png"
    assert kc.find_character_visual_ref(ctx, "RED FOX", prefer_single_view=True)[0].name == "red_fox_three_quarter.png"
    # A scene wardrobe sheet beats the default-outfit single view.
    got = kc.find_character_visual_ref(ctx, "RED FOX", prefer_outfit="winter", prefer_single_view=True)[0]
    assert got.name == "red_fox_winter_sheet.png"


# ---- Step 19: Wan2GP clip hand-off and shot lengths ------------------------------------------------------------

def test_wan2gp_frames_follow_duration():
    settings = wan2gp_runner.Wan2GPRunner()._build_settings(
        {"model_id": "wan2gp:wan22-i2v", "image_start": "kf.png", "prompt": "p", "duration_seconds": 2.6}
    )
    assert settings["video_length"] == 45  # 2.6 s * 16 fps -> 42, rounded up to 4n+1
    assert (settings["video_length"] - 1) % 4 == 0
    # Other families run at other frame rates: leave their own length alone.
    ltx = wan2gp_runner.Wan2GPRunner()._build_settings({"model_id": "wan2gp:ltx-video", "prompt": "p", "duration_seconds": 2.6})
    assert "video_length" not in ltx


def test_move_runner_clip(tmp_path):
    src = tmp_path / "2026-12-01-wan_output.mp4"
    src.write_bytes(b"v" * 200)
    out = tmp_path / "S001-01.mp4"
    assert rp._move_runner_clip({"output_path": str(src)}, out)
    assert out.is_file() and not src.exists()
    assert not rp._move_runner_clip({"output_path": str(tmp_path / "missing.mp4")}, tmp_path / "x.mp4")
    assert not rp._move_runner_clip(None, tmp_path / "y.mp4")


def _project(tmp_path: Path, shots: list[tuple[str, int, float]]) -> Path:
    pd = tmp_path / "proj"
    scenes: dict[str, list] = {}
    for sc, n, secs in shots:
        scenes.setdefault(sc, []).append({"n": n, "seconds": secs})
    (pd / "shots").mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(
        json.dumps({"scenes": [{"id": k, "shots": v} for k, v in scenes.items()]}), encoding="utf-8"
    )
    return pd


def test_shotlist_seconds_and_timeline_order(tmp_path):
    pd = _project(tmp_path, [("S001", 1, 2.5), ("S001", 2, 1.5), ("S002", 1, 3.0)])
    assert rp._shotlist_seconds(pd) == {"S001-01": 2.5, "S001-02": 1.5, "S002-01": 3.0}
    (pd / "videos").mkdir()
    (pd / "videos" / "S001-02.mp4").write_bytes(b"v" * 200)
    (pd / "videos" / "2026-12-01-stray_wan_name.mp4").write_bytes(b"v" * 200)  # not a shot: ignored
    _png(pd / "keyframes" / "S001-01.png")
    _png(pd / "keyframes" / "S002-01.png")
    timeline = [(p.name, s) for p, s in rp._film_timeline(pd)]
    assert timeline == [("S001-01.png", 2.5), ("S001-02.mp4", 1.5), ("S002-01.png", 3.0)]


# ---- Step 17: stems as long as asked, and the reported length is the real one ------------------------------------

@pytest.mark.parametrize("kind,extra", [("score", {"mood": "mysterious"}), ("foley", {"preset": "custom", "prompt": "breeze in tall grass"})])
def test_sound_design_stem_is_full_length(tmp_path, monkeypatch, kind, extra):
    pd = tmp_path / "proj"
    pd.mkdir()
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    res = rp._v2_sound_design_render(Request(body={"project": "t", "kind": kind, "duration": 45, **extra}))
    wav_path = pd / "audio" / kind / f"{kind}_master.wav"
    with wave.open(str(wav_path), "rb") as wf:
        secs = wf.getnframes() / wf.getframerate()
    assert secs == pytest.approx(45, abs=0.1)  # was clamped to 30 s
    assert res["duration"] == pytest.approx(secs, abs=0.01)


def test_whole_film_stems_default_to_planned_runtime(tmp_path, monkeypatch):
    pd = _project(tmp_path, [("S001", 1, 20.0), ("S001", 2, 16.5)])
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    res = rp._v2_sound_design_render(Request(body={"project": "t", "kind": "score", "mood": "mysterious"}))
    assert res["duration"] == pytest.approx(37, abs=0.1)  # ceil(36.5); the One-Click pass no longer sends 15 s


@needs_ffmpeg
def test_video_render_auto_uses_planned_length_and_runs_as_job(tmp_path, monkeypatch):
    from local_runners import comfyui_runner, wan_diffusers_runner
    from studio_app import render_jobs

    pd = _project(tmp_path, [("S001", 1, 2.5)])
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(wan2gp_runner.Wan2GPRunner, "is_installed", lambda self: False)
    monkeypatch.setattr(wan_diffusers_runner.WanDiffusersRunner, "is_installed", lambda self: False)
    # a ComfyUI running on this computer took the shot (a real render, and not the fallback this test is about)
    monkeypatch.setattr(comfyui_runner.ComfyUIRunner, "is_installed", lambda self: False)
    kf = pd / "keyframes" / "S001-01.png"
    kf.parent.mkdir(parents=True)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360", "-frames:v", "1", str(kf)], check=True)

    job = rp._v2_video_render(Request(body={"project": "t", "id": "S001-01", "engine": "auto", "async": True}))
    assert job["status"] == "queued" and job["poll_url"].endswith(job["job_id"])
    for _ in range(300):
        rec = render_jobs.get_render_job(job["job_id"])
        if rec["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert rec["status"] == "done", (rec.get("error"), rec.get("stage"), (rec.get("log") or [])[-8:])
    assert rec["result"]["engine"] == "local_animatic" and rec["result"]["duration"] == 2.5
    assert _duration(pd / "videos" / "S001-01.mp4", "v:0") == pytest.approx(2.5, abs=0.1)


# ---- Step 22 + 23 end to end with real media ----------------------------------------------------------------------

def _make_clip(path: Path, size: str, fps: int, secs: float) -> None:
    subprocess.run(
        [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate={fps}", "-t", str(secs),
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )


def _make_wav(path: Path, secs: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(22050)
        wf.writeframes(struct.pack("<h", 1000) * int(22050 * secs))


def _duration(path: Path, stream: str) -> float:
    out = subprocess.run(
        [FFMPEG.replace("ffmpeg", "ffprobe"), "-v", "error", "-select_streams", stream, "-show_entries",
         "stream=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()[0]
    return float(out)


@needs_ffmpeg
def test_mix_and_master_cover_the_whole_film(tmp_path, monkeypatch):
    pd = _project(tmp_path, [("S001", 1, 3.0), ("S001", 2, 2.0), ("S001", 3, 3.0)])
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    (pd / "videos").mkdir()
    _make_clip(pd / "videos" / "S001-01.mp4", "832x480", 16, 3.0)   # Wan-style clip
    _make_clip(pd / "videos" / "S001-02.mp4", "1280x720", 24, 4.0)  # old 4 s animatic for a 2 s shot: trimmed
    kf = pd / "keyframes" / "S001-03.png"                            # no clip yet: keyframe held 3 s
    kf.parent.mkdir(parents=True)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360", "-frames:v", "1", str(kf)], check=True)
    _make_wav(pd / "audio" / "score" / "score_master.wav", 1.5)     # much shorter than the film

    mix = rp._v2_audio_mix_render(Request(body={"project": "t"}))
    assert mix["duration_sec"] >= 8.0

    res = rp._v2_export_make(Request(body={"project": "t", "target": "master_mp4"}))
    assert res["status"] == "ok"
    master = pd / "films" / "master_cut.mp4"
    assert _duration(master, "v:0") == pytest.approx(8.0, abs=0.25)
    assert _duration(master, "a:0") == pytest.approx(8.0, abs=0.35)


def test_long_shot_description_survives_the_prompt_budget():
    """A long shot plus long reference guidance: the shot's blocking must reach the model, guidance fills what is left."""
    shot = "WS shot. " + " ".join(f"Detail {i} of the field." for i in range(40)) + " The panther lies flat in the dip."
    guide = "ATTACHED VISUAL REFERENCES: " + "x " * 1500
    shot_txt = rp._succinct_image_prompt(shot, max_chars=rp.KEYFRAME_SHOT_CHARS)
    guide_txt = rp._succinct_image_prompt(guide, max_chars=rp.KEYFRAME_PROMPT_CHARS - len(shot_txt) - 1)
    final = rp._succinct_image_prompt(f"{shot_txt}\n{guide_txt}", max_chars=rp.KEYFRAME_PROMPT_CHARS)
    assert "The panther lies flat in the dip." in final
    assert "ATTACHED VISUAL REFERENCES" in final
    assert len(final) <= rp.KEYFRAME_PROMPT_CHARS


def test_character_token_keeps_one_full_description(tmp_path):
    ctx = _ctx(tmp_path)
    tok = ("small adult red fox, slender light build, narrow pointed. Small adult red fox, 16 inches tall, "
           "slender build, narrow pointed muzzle, white chest")
    out = kc.clean_character_token(tok, ctx, "RED FOX")
    assert out.lower().count("small adult red fox") == 1 and "16 inches tall" in out


def test_prop_token_drops_isolated_asset_sheet_framing(tmp_path):
    """A prop's own reference-sheet text ('against a stark, flat, pure-white ... background') turned shots white."""
    ctx = _ctx(tmp_path)
    tok = ("a slender, dried, beige prairie grass stalk, 15cm tall, against a stark, flat, pure-white illustration "
           "paper background, style-matched shading mimicking natural light, clear, natural, single isolated element "
           "only, no people, no hands, no text, no watermarks")
    out = kc.clean_prop_token(tok, ctx)
    assert out == "a slender, dried, beige prairie grass stalk, 15cm tall"
    keep = "lone low flat gray stone, wider than tall, sitting in tall golden grass"
    assert kc.clean_prop_token(keep, ctx) == keep


def test_keyframe_fresh_seed_reaches_the_renderer(tmp_path, monkeypatch):
    """Step 18 re-roll passed seed=-1 without fresh_seed, so the renderer hashed the prompt into the same seed."""
    seen = {}

    def _fake_render(prompt, out_png, **kw):
        seen.update(kw)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)
        return "fake"

    pd = _project(tmp_path, [("S001", 1, 2.0)])
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", _fake_render)
    monkeypatch.setattr(rp, "_inspect_keyframe_free_first", lambda *a, **k: {"passed": True, "issues": []})
    rp._v2_keyframe_render(Request(body={"project": "t", "id": "S001-01", "prompt": "WS shot.", "fresh_seed": True}))
    assert seen["fresh_seed"] is True and seen["seed"] == -1
    rp._v2_keyframe_render(Request(body={"project": "t", "id": "S001-01", "prompt": "WS shot."}))
    assert seen["fresh_seed"] is False


def test_still_moment_keeps_the_first_instant():
    """'eyes hold still, then the panther blinks' drew extra eyes; 'Over the shot ... swallows the fox' a black blob."""
    assert kc.still_moment("The two amber eyes hold perfectly still, then the panther gives one slow blink.") == (
        "The two amber eyes hold perfectly still."
    )
    txt = "The fox runs in the right third. Over the shot, the shadow climbs the haunches, then swallows the fox."
    assert kc.still_moment(txt) == "The fox runs in the right third."
    assert kc.still_moment("Fox holds perfectly still. Eye glints.") == "Fox holds perfectly still. Eye glints."
    assert kc.still_moment("") == ""


def test_effects_rule_detects_shots_that_ask_for_speed_lines():
    assert kc._EFFECTS_RE.search("Bold ink speed lines and Ben-Day halftone in the background")
    assert kc._EFFECTS_RE.search("a white impact burst behind the claws")
    assert not kc._EFFECTS_RE.search("Golden grass sways under a calm late-afternoon sky")
