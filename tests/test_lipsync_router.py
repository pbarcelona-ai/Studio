"""Step 20 lip-sync runs to story_flow_requirements.md STEP 20 (scripts/studio_app/lipsync_router.py)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import step_layout  # noqa: E402
import story_standards  # noqa: E402
from studio_app import lipsync_router as lr  # noqa: E402
from studio_app import step_standards as ss  # noqa: E402

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _w(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")


# ------------------------------------------------------------------------------------------------ routing
@pytest.mark.parametrize("look,engine,finisher", [
    ("live_action", "latentsync", "clean"), ("noir", "latentsync", "grain"), ("vintage_16mm", "latentsync", "grain"),
    ("pixar_3d", "latentsync", "clean"), ("arcane_painterly_3d", "musetalk", "clean"),
    ("spiderverse_3d", "musetalk", "halftone"), ("anime", "musetalk", "clean"), ("cartoon_2d", "musetalk", "clean"),
    ("claymation", "musetalk", "clay12"), ("pixel_art_16bit", "musetalk", "pixel"),
    ("chalkboard_doodle", "musetalk", "chalk"), ("hybrid_2d_live_action", "split", "clean"),
])
def test_matrix_routes(look, engine, finisher):
    r = lr.style_route(look)
    assert (r.engine, r.finisher) == (engine, finisher)


def test_matrix_parameters_and_fallbacks():
    assert len(lr.STYLE_ROUTES) == 23
    assert lr.style_route("live_action").lips_expression >= 1.8 and lr.style_route("live_action").steps == 35
    assert lr.style_route("painted_3d").lips_expression <= 1.4                   # stylized: low guidance
    assert lr.style_route("cartoon_2d").bbox_shift == 3 and lr.style_route("toy_bricks").bbox_shift == -4
    assert lr.style_route("realistic").engine == "latentsync"                    # alias of live_action
    assert lr.style_route("felt").finisher == "clay12"                           # stop-motion category
    assert lr.style_route("no_such_style") == lr.DEFAULT_ROUTE


def _pair(**kw):
    return {"shot_id": "S001-02", "speaker": "Jack", "characters": ["Jack"], "is_two_shot": False,
            "speaker_side": "", **kw}


def test_route_shot_preflight():
    p = lr.route_shot("live_action", _pair(), {"type": "CU", "angle": "eye"}, {})
    assert p["action"] == "sync" and p["engine"] == "latentsync" and p["params"]["seed"] == lr.SEED
    assert lr.route_shot("live_action", _pair(), {"type": "WS"}, {})["action"] == "skip"
    assert lr.route_shot("live_action", _pair(), {"type": "MLS"}, {})["action"] == "sync"
    prof = lr.route_shot("live_action", _pair(), {"type": "MCU", "angle": "profile"}, {})
    assert any(i.startswith("profile") for i in prof["issues"])
    two = lr.route_shot("live_action", _pair(characters=["Jack", "Clara"], is_two_shot=True), {"type": "MS"}, {})
    assert any(i.startswith("two-shot") for i in two["issues"])


def test_route_shot_non_human_and_hybrid():
    bird = lr.route_shot("puppet_muppet", _pair(speaker="Pip"), {"type": "CU"}, {"pip": {"archetype": "avian"}})
    assert bird["action"] == "prompt" and "hinged" in bird["template"][0]
    fox = lr.route_shot("rubber_hose", _pair(speaker="Fox"), {"type": "CU"}, {})
    assert fox["action"] == "prompt" and "squash-and-stretch" in fox["template"][0]
    coat = lr.route_shot("live_action", _pair(speaker="Ann"), {"type": "CU"},
                         {"ann": {"token": "a woman in a fox-fur collar"}})
    assert coat["action"] == "sync"                                             # a person wearing fur
    toon = lr.route_shot("hybrid_2d_live_action", _pair(speaker="Blue"), {"type": "CU"},
                         {"blue": {"archetype": "vintage_cartoon_sidekick"}})
    actor = lr.route_shot("hybrid_2d_live_action", _pair(), {"type": "CU"}, {})
    assert (toon["engine"], actor["engine"]) == ("musetalk", "latentsync")


def test_split_points_at_pauses_and_evenly():
    assert lr.split_points(8.0) == [[0.0, 8.0]]
    pieces = lr.split_points(23.0, [4.0, 9.1, 15.5, 19.0])
    assert all(b - a <= lr.MAX_SEGMENT_S for a, b in pieces)
    assert pieces[0][1] == 9.1 and pieces[-1][1] == 23.0
    even = lr.split_points(25.0)
    assert len(even) == 3 and all(b - a <= lr.MAX_SEGMENT_S for a, b in even)


def test_engine_order_and_master_graph():
    plan = lr.route_shot("pixar_disney", _pair(), {"type": "CU"}, {})
    assert lr.engine_order(plan, {"latentsync": True}) == ["latentsync"]
    assert lr.engine_order(plan, {"musetalk": True}) == ["musetalk"]               # fallback
    assert lr.engine_order(plan, {"comfy_master": True}) == ["latentsync", "sonic", "musetalk"]
    wf = {"1": {"class_type": "ImpactSwitch", "_meta": {"title": "Switch_Engine"}, "inputs": {"select": 1}},
          "2": {"class_type": "ImpactSwitch", "_meta": {"title": "Switch_Post"}, "inputs": {"select": 1}},
          "3": {"class_type": "LatentSyncNode", "inputs": {}}, "4": {"class_type": "VHS_VideoCombine", "inputs": {}},
          "5": {"class_type": "LoadAudio", "inputs": {}}}
    clay = lr.route_shot("claymation", _pair(), {"type": "CU"}, {})
    g = lr.bind_master(wf, clay, {"audio": "a.wav"})
    assert g["1"]["inputs"]["select"] == 2 and g["2"]["inputs"]["select"] == 2
    assert g["4"]["inputs"]["frame_rate"] == 12 and g["5"]["inputs"]["audio"] == "a.wav"
    assert wf["1"]["inputs"]["select"] == 1                                       # the original is untouched


def test_srt_and_brief():
    text = lr.srt([(0.0, 1.5, "Room four-oh-nine."), (61.25, 63.0, "Let's finish this.")])
    assert "00:00:00,000 --> 00:00:01,500" in text and "00:01:01,250 --> 00:01:03,000" in text
    assert "profile" in story_standards.brief(20)


def test_requirement_graphs_are_saved():
    for name in ("master_lipsync_router.json", "post_process_style_finisher.json", "wan22_to_latentsync16.json"):
        d = json.loads((ROOT / "docs" / "workflows" / name).read_text(encoding="utf-8"))
        assert d["nodes"]
    master = json.loads((ROOT / "docs" / "workflows" / "master_lipsync_router.json").read_text(encoding="utf-8"))
    assert {"LatentSyncNode", "MuseTalkSampler", "SONICSampler"} <= {n["type"] for n in master["nodes"]}


# ------------------------------------------------------------------------------------------------ the run
def _project(tmp_path: Path, look: str) -> Path:
    root = tmp_path / "film"
    root.mkdir()
    pd = step_layout.project_path(root)
    _w(pd / "global_params.json", {"look": look})
    _w(pd / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "shots": [
        {"n": 1, "type": "WS", "characters": ["Jack"], "dialogue": "JACK: Room four-oh-nine."},
        {"n": 2, "type": "CU", "angle": "eye", "characters": ["Jack"], "dialogue": "JACK: Let's finish this."}]}]})
    _w(pd / "dialogue_lines.json", {"engine": "kokoro", "lines": {"S001-01": {"text": "Let's finish this."}}})
    return pd


def _media(pd: Path) -> tuple[Path, Path]:
    vid, wav = pd / "videos" / "S001-02.mp4", pd / "audio" / "dialogue" / "S001-01.wav"
    vid.parent.mkdir(parents=True, exist_ok=True)
    wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=3",
                    "-pix_fmt", "yuv420p", str(vid)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2.5",
                    "-ar", "44100", str(wav)], check=True)
    return vid, wav


@pytest.mark.skipif(not HAVE_FFMPEG, reason="needs ffmpeg")
def test_run_auto_falls_back_finishes_and_reports(tmp_path, monkeypatch):
    pd = _project(tmp_path, "claymation")                     # routed to MuseTalk; only LatentSync "installed"
    monkeypatch.setattr(lr, "cast_profiles", lambda _s, _p: {})
    vid, wav = _media(pd)
    before = vid.read_bytes()
    seen: dict = {}

    def fake_latentsync(tool, video, audio, out, *, steps, guidance, seed):
        seen.update(steps=steps, guidance=guidance, seed=seed, fps=lr.media_seconds(video))
        assert "16000" in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate", "-of",
                                          "csv=p=0", str(audio)], capture_output=True, text=True).stdout
        shutil.copy2(video, out)

    pair = {"shot_id": "S001-02", "video": vid, "wavs": [wav], "speaker": "Jack", "characters": ["Jack"],
            "is_two_shot": False, "speaker_side": ""}
    res = lr.run_auto(ROOT, "film", pd, [pair], latentsync=fake_latentsync, wav2lip=lambda *a: None, py=sys.executable,
                      splice=lambda full, synced, out, box: False, backup_dir=pd / "videos" / "pre_lipsync",
                      ready={"latentsync": True})
    assert res["synced"] == ["S001-02"], res
    r = res["results"][0]
    assert (r["engine"], r["fallback_from"], r["finisher"]) == ("latentsync", "musetalk", "clay12")
    assert seen["seed"] == lr.SEED and seen["guidance"] == 1.3
    assert (pd / "videos" / "pre_lipsync" / "S001-02.mp4").read_bytes() == before
    assert vid.read_bytes() != before
    lip = step_layout.project_path(pd) / "lipsync"
    assert (lip / "plan.json").is_file() and (lip / "qc.json").is_file()
    assert "Let's finish this." in (lip / "captions" / "S001-02.srt").read_text(encoding="utf-8")
    assert not list((lip / "work").iterdir())                                     # temporary files removed
    assert str(lip).replace("\\", "/").endswith("steps/20_polish/lipsync")


@pytest.mark.skipif(not HAVE_FFMPEG, reason="needs ffmpeg")
def test_run_auto_no_engine_and_prompt_driven(tmp_path, monkeypatch):
    pd = _project(tmp_path, "live_action")
    monkeypatch.setattr(lr, "cast_profiles", lambda _s, _p: {"pip": {"archetype": "avian"}})
    vid, wav = _media(pd)
    base = {"video": vid, "wavs": [wav], "characters": ["Jack"], "is_two_shot": False, "speaker_side": ""}
    res = lr.run_auto(ROOT, "film", pd, [{**base, "shot_id": "S001-02", "speaker": "Jack"}],
                      latentsync=lambda *a, **k: None, wav2lip=lambda *a: None, py=sys.executable,
                      splice=lambda *a: False, backup_dir=pd / "videos" / "pre_lipsync", ready={})
    assert res["failed"] and "not installed" in res["failed"][0]["error"]
    res = lr.run_auto(ROOT, "film", pd, [{**base, "shot_id": "S001-02", "speaker": "Pip"}],
                      latentsync=lambda *a, **k: None, wav2lip=lambda *a: None, py=sys.executable,
                      splice=lambda *a: False, backup_dir=pd / "videos" / "pre_lipsync", ready={"latentsync": True})
    assert res["prompt"] and not res["synced"]


# ------------------------------------------------------------------------------------------------ the auditor
def test_step20_auditor(tmp_path, monkeypatch):
    pd = _project(tmp_path, "live_action")
    monkeypatch.setattr(lr, "cast_profiles", lambda _s, _p: {})
    for n in (1, 2):
        _w(pd / "videos" / f"S001-0{n}.mp4", "x")
    msgs = " | ".join(i["issue"] for i in ss.audit(pd, "film", 20)["issues"])
    assert "S001-02 has dialogue but is not lip-synced (Auto would use latentsync" in msgs
    assert "S001-01" not in msgs                                                  # wide: not synced, not flagged
    _w(pd / "videos" / "pre_lipsync" / "S001-02.mp4", "x")
    _w(pd / "lipsync" / "qc.json", {"shots": [{"shot_id": "S001-02", "status": "synced",
                                               "qc": {"clip_seconds": 2.0, "audio_seconds": 3.4, "length_match": False}}]})
    msgs = " | ".join(i["issue"] for i in ss.audit(pd, "film", 20)["issues"])
    assert "shorter than its line" in msgs


def test_step20_auditor_prompt_driven_mouth(tmp_path, monkeypatch):
    pd = _project(tmp_path, "puppet_muppet")
    monkeypatch.setattr(lr, "cast_profiles", lambda _s, _p: {"jack": {"archetype": "avian"}})
    _w(pd / "videos" / "S001-02.mp4", "x")
    _w(pd / "video_prompts.json", {"S001-02": {"prompt": "The bird sits on the perch as the camera holds."}})
    msgs = " | ".join(i["issue"] for i in ss.audit(pd, "film", 20)["issues"])
    assert "does not move the mouth" in msgs
    _w(pd / "video_prompts.json", {"S001-02": {"prompt": "The bird's beak hinges open and closed as it talks."}})
    assert not ss.audit(pd, "film", 20)["issues"]


def test_route_auto_mode_records_each_shot(tmp_path, monkeypatch):
    from studio_app import routes_post as rp
    from studio_app.api import Request
    pd = _project(tmp_path, "anime")
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "_speaking_shot_pairs", lambda _pd, shot_filter="": [{"shot_id": "S001-02"}])
    monkeypatch.setattr(lr, "write_timeline_captions", lambda *_a: None)

    def fake_run(root, slug, pd_, pairs, **kw):
        assert kw["latentsync"] is rp._run_latentsync_clip and callable(kw["crop"]) and callable(kw["splice"])
        return {"synced": ["S001-02"], "failed": [], "skipped": [], "prompt": [], "plan": {"look": "anime"},
                "results": [{"shot_id": "S001-02", "status": "synced", "engine": "musetalk", "fallback_from": "",
                             "finisher": "clean", "segments": 1, "error": ""}]}

    monkeypatch.setattr(lr, "run_auto", fake_run)
    res = rp._v2_lipsync_run(Request(body={"project": "film"}))                 # auto is the default mode
    assert res["mode"] == "auto" and res["synced"] == ["S001-02"] and res["look"] == "anime"
    pol = json.loads((pd / "postprod_v2.json").read_text(encoding="utf-8"))["polish"]
    assert pol["lipsync_mode"] == "auto" and pol["lipsync_shots"]["S001-02"]["engine"] == "musetalk"


def test_run_musetalk_runs_in_a_plain_temp_folder_with_utf8_output(tmp_path, monkeypatch):
    """MuseTalk builds unquoted ffmpeg commands and prints CJK text: the runner hands it space-free copies, UTF-8 stdio,
    and reports its own log (not a progress bar) when no video comes out."""
    proj = tmp_path / "my project"
    proj.mkdir()
    (proj / "clip.mp4").write_bytes(b"v")
    (proj / "line.wav").write_bytes(b"a")
    seen = {}

    def fake_run(cmd, **kw):
        cfg = Path(cmd[cmd.index("--inference_config") + 1])
        res = Path(cmd[cmd.index("--result_dir") + 1])
        seen.update(env=kw["env"], encoding=kw.get("encoding"), yaml=cfg.read_text(encoding="utf-8"), base=res.parent)
        (res / "v15").mkdir(parents=True)
        (res / "v15" / "out.mp4").write_bytes(b"synced")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(lr.subprocess, "run", fake_run)
    out = proj / "out.mp4"
    lr.run_musetalk(tmp_path, proj / "clip.mp4", proj / "line.wav", out, -2, sys.executable)
    assert out.read_bytes() == b"synced"
    assert seen["env"]["PYTHONIOENCODING"] == "utf-8" and seen["encoding"] == "utf-8"
    assert "my project" not in seen["yaml"] and "bbox_shift: -2" in seen["yaml"]
    assert not seen["base"].exists()                                     # temp folder (and MuseTalk's ../*.pkl) removed

    def silent_fail(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, " 50%|#####| 50/100 [00:01<00:01, 15.0it/s]\nError occurred: codec", "")

    monkeypatch.setattr(lr.subprocess, "run", silent_fail)
    with pytest.raises(RuntimeError, match="Error occurred: codec") as e:
        lr.run_musetalk(tmp_path, proj / "clip.mp4", proj / "line.wav", out, 0, sys.executable)
    assert "it/s]" not in str(e.value)


@pytest.mark.skipif(not HAVE_FFMPEG, reason="needs ffmpeg")
def test_a_speaker_no_engine_finds_a_face_for_is_skipped_not_a_failed_step(tmp_path, monkeypatch):
    """Anime fox short: the girl speaks in a wide profile shot; LatentSync "Face not detected", MuseTalk "division by
    zero". The step failed with HTTP 500 and MuseTalk's reason shown was a loader warning about allow_pickle."""
    pd = _project(tmp_path, "claymation")
    monkeypatch.setattr(lr, "cast_profiles", lambda _s, _p: {})
    vid, wav = _media(pd)
    before = vid.read_bytes()

    def no_face(*_a, **_k):
        raise RuntimeError("LatentSync failed on S001-02_v25.mp4: RuntimeError: Face not detected")

    pair = {"shot_id": "S001-02", "video": vid, "wavs": [wav], "speaker": "Jack", "characters": ["Jack"],
            "is_two_shot": False, "speaker_side": ""}
    res = lr.run_auto(ROOT, "film", pd, [pair], latentsync=no_face, wav2lip=lambda *a: None, py=sys.executable,
                      splice=lambda full, synced, out, box: False, backup_dir=pd / "videos" / "pre_lipsync",
                      ready={"latentsync": True})
    assert res["failed"] == [] and [x["shot_id"] for x in res["skipped"]] == ["S001-02"], res
    assert "no face" in res["results"][0]["error"] and vid.read_bytes() == before


def test_musetalk_reports_its_own_error_not_the_loader_warning(tmp_path, monkeypatch):
    class P:
        returncode = 0
        stdout = "bbox_shift parameter adjustment\nError occurred during processing: division by zero\n"
        stderr = "Defaulting to unsafe serialization. Pass `allow_pickle=False` to raise an error instead.\n"
    monkeypatch.setattr(lr.subprocess, "run", lambda *a, **k: P())
    v, w = tmp_path / "v.mp4", tmp_path / "a.wav"
    v.write_bytes(b"x")
    w.write_bytes(b"x")
    with pytest.raises(RuntimeError, match="found no face"):
        lr.run_musetalk(tmp_path, v, w, tmp_path / "o.mp4", 0, sys.executable)
    P.stdout = "Error occurred during processing: CUDA out of memory\n"
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        lr.run_musetalk(tmp_path, v, w, tmp_path / "o.mp4", 0, sys.executable)


# ------------------------------------------------------------------------------------------------ Wav2Lip / LivePortrait
def _touch_all(tool: Path, rels) -> None:
    for r in rels:
        (tool / r).parent.mkdir(parents=True, exist_ok=True)
        (tool / r).write_bytes(b"x")


def test_wav2lip_and_liveportrait_need_their_weights_and_liveportrait_needs_wav2lip(tmp_path):
    la = tmp_path / ".local_ai"
    (la / "Wav2Lip").mkdir(parents=True)
    (la / "Wav2Lip" / "inference.py").write_text("#", encoding="utf-8")
    assert lr.local_engines(tmp_path)["wav2lip"] is False                     # code alone is not ready
    _touch_all(la / "LivePortrait", lr.LP_FILES)
    assert lr.local_engines(tmp_path)["liveportrait"] is False                # no Wav2Lip to drive its lips
    _touch_all(la / "Wav2Lip", lr.W2L_FILES)
    ready = lr.local_engines(tmp_path)
    assert ready["wav2lip"] is True and ready["liveportrait"] is True
    plan = lr.route_shot("pixar_disney", _pair(), {"type": "CU"}, {})
    assert lr.engine_order(plan, ready) == ["liveportrait", "wav2lip"]        # sharper LivePortrait first


def test_run_wav2lip_runs_in_a_plain_temp_folder(tmp_path, monkeypatch):
    proj = tmp_path / "my project"
    proj.mkdir()
    (proj / "clip.mp4").write_bytes(b"v")
    (proj / "line.wav").write_bytes(b"a")
    seen = {}

    def fake_run(cmd, **kw):
        cwd = Path(kw["cwd"])
        seen.update(cmd=cmd, cwd=cwd, temp=(cwd / "temp").is_dir(), face=(cwd / "v.mp4").read_bytes())
        (cwd / cmd[cmd.index("--outfile") + 1]).write_bytes(b"s" * 200)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(lr.subprocess, "run", fake_run)
    out = proj / "out.mp4"
    lr.run_wav2lip(tmp_path, proj / "clip.mp4", proj / "line.wav", out, sys.executable)
    assert out.read_bytes() == b"s" * 200
    assert seen["temp"] and seen["face"] == b"v" and "my project" not in " ".join(seen["cmd"])
    assert seen["cmd"][seen["cmd"].index("--checkpoint_path") + 1].endswith("wav2lip_gan.pth")
    assert not seen["cwd"].exists()                                            # temp folder removed

    def no_face(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "ValueError: Face not detected! Ensure the video contains a face")

    monkeypatch.setattr(lr.subprocess, "run", no_face)
    with pytest.raises(RuntimeError, match="found no face"):
        lr.run_wav2lip(tmp_path, proj / "clip.mp4", proj / "line.wav", out, sys.executable)


def test_run_liveportrait_moves_only_the_lips_to_a_wav2lip_driver(tmp_path, monkeypatch):
    (tmp_path / "clip.mp4").write_bytes(b"v")
    (tmp_path / "line.wav").write_bytes(b"a")
    calls = []

    def fake_w2l(root, video, wav, out, py):
        calls.append(("w2l", video.name))
        out.write_bytes(b"driver")

    def fake_run(cmd, **kw):
        calls.append(("lp", cmd))
        src, drv, odir = Path(cmd[cmd.index("-s") + 1]), Path(cmd[cmd.index("-d") + 1]), Path(cmd[cmd.index("-o") + 1])
        assert drv.read_bytes() == b"driver" and src.read_bytes() == b"v"
        odir.mkdir()
        (odir / f"{src.stem}--{drv.stem}.mp4").write_bytes(b"l" * 200)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(lr, "run_wav2lip", fake_w2l)
    monkeypatch.setattr(lr.subprocess, "run", fake_run)
    out = tmp_path / "out.mp4"
    lr.run_liveportrait(tmp_path, tmp_path / "clip.mp4", tmp_path / "line.wav", out, sys.executable)
    assert out.read_bytes() == b"l" * 200
    cmd = calls[1][1]
    assert calls[0] == ("w2l", "clip.mp4")
    assert "--no-flag-relative-motion" in cmd and cmd[cmd.index("--animation-region") + 1] == "lip"

    monkeypatch.setattr(lr.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "RuntimeError: boom"))
    with pytest.raises(RuntimeError, match="LivePortrait failed on clip.mp4: RuntimeError: boom"):
        lr.run_liveportrait(tmp_path, tmp_path / "clip.mp4", tmp_path / "line.wav", out, sys.executable)


def test_sync_segment_sends_liveportrait_to_its_runner(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(lr, "run_liveportrait", lambda root, v, w, o, py: seen.append((v.name, w.name, o.name)))
    plan = lr.route_shot("pixar_disney", _pair(), {"type": "CU"}, {})
    lr.sync_segment(tmp_path, "liveportrait", plan, tmp_path / "v.mp4", tmp_path / "a.wav", tmp_path / "o.mp4",
                    lambda *a, **k: None, lambda *a: None, sys.executable, {"liveportrait": True})
    assert seen == [("v.mp4", "a.wav", "o.mp4")]


@pytest.mark.skipif(not HAVE_FFMPEG, reason="needs ffmpeg")
def test_a_lip_sync_with_a_short_picture_keeps_the_original(tmp_path, monkeypatch):
    """#8: an engine that writes a few frames under the whole line fails by its picture, not its file length, and the
    clip from before the lip-sync stays."""
    pd = _project(tmp_path, "live_action")
    monkeypatch.setattr(lr, "cast_profiles", lambda _s, _p: {})
    vid, wav = _media(pd)
    before = vid.read_bytes()

    def short_latentsync(tool, video, audio, out, *, steps, guidance, seed):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a",
                        "-frames:v", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)

    pair = {"shot_id": "S001-02", "video": vid, "wavs": [wav], "speaker": "Jack", "characters": ["Jack"],
            "is_two_shot": False, "speaker_side": ""}
    res = lr.run_auto(ROOT, "film", pd, [pair], latentsync=short_latentsync, wav2lip=lambda *a: None, py=sys.executable,
                      splice=lambda full, synced, out, box: False, backup_dir=pd / "videos" / "pre_lipsync",
                      ready={"latentsync": True})
    assert res["synced"] == [] and "of picture for" in res["failed"][0]["error"]
    assert vid.read_bytes() == before
