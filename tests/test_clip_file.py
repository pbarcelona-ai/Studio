"""A clip that is written again keeps its frames, frame rate, colours, colour label and sound (clip_file.py), and a clip a few frames
short of its shot is found (clip_qc.short)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studio_app import clip_file, clip_qc, film_qa, lipsync_router, made_from, routes_post
from tests.test_film_items import film, real  # noqa: F401
from tests.test_film_qa import put, sound_film  # noqa: F401

RED = "0xC83228"                                                # 200, 50, 40: far apart in the two matrices


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], stdin=subprocess.DEVNULL, check=True)


def clip(p: Path, seconds=2.0, rate=24, colour=RED, size="320x180", matrix="bt709", sound=True) -> Path:
    """matrix "": as a program writes it that says nothing (bt601 numbers, no label)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    vf = f"format=gbrp,{clip_file.coloured({}, matrix).replace('in_color_matrix=bt601:', '')}" if matrix else "format=gbrp,scale=out_color_matrix=bt601:out_range=tv,format=yuv420p,setparams=colorspace=unknown"
    ff("-f", "lavfi", "-i", f"color=c={colour}:s={size}:r={rate}", *(["-f", "lavfi", "-i", "sine"] if sound else []), "-t", seconds, "-vf", vf, "-c:v", "libx264", "-qp", "0",
       *(["-c:a", "aac"] if sound else []), p)
    return p


def pixel(p: Path, at=0.5, x=160, y=90) -> tuple[int, ...]:
    """The colour a player shows there."""
    m = "bt709" if clip_file.matrix_of(clip_file.facts(p)) == "bt709" else "bt601"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(p), "-frames:v", "1", "-vf", f"scale=in_color_matrix={m},format=rgb24,crop=2:2:{x}:{y}", "-f", "rawvideo", "-"],
                         stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    return tuple(raw[:3])


def near(a, b, by=4):
    return all(abs(x - y) <= by for x, y in zip(a, b, strict=True))


def test_a_clip_without_a_label_gets_the_right_one_and_the_same_pictures(tmp_path):
    a = clip(tmp_path / "a.mp4", matrix="")
    before = subprocess.run(["ffmpeg", "-v", "error", "-i", str(a), "-map", "0:v", "-f", "md5", "-"], stdin=subprocess.DEVNULL, capture_output=True).stdout
    assert clip_file.facts(a)["matrix"] == "" and clip_file.label(a) == "smpte170m"
    f = clip_file.facts(a)
    assert (f["matrix"], f["frames"], f["rate"], f["sound"]) == ("smpte170m", 48, "24/1", "aac") and near(pixel(a), (200, 50, 40))
    assert subprocess.run(["ffmpeg", "-v", "error", "-i", str(a), "-map", "0:v", "-f", "md5", "-"], stdin=subprocess.DEVNULL, capture_output=True).stdout == before
    b = clip(tmp_path / "b.mp4")
    was = b.read_bytes()
    assert clip_file.label(b) == "bt709" and b.read_bytes() == was
    assert clip_file.label(tmp_path / "none.mp4") == "" and list(tmp_path.glob(".label*")) == []


@pytest.mark.parametrize(("rate", "matrix"), [(24, "bt709"), (16, ""), ("24000/1001", "bt709")])
def test_the_lip_synced_part_goes_back_into_the_same_clip(tmp_path, rate, matrix):
    """An engine answers with 25 frames a second, no colour label, no sound, and only as long as the speech."""
    whole = clip(tmp_path / "whole.mp4", 3.0, rate, matrix=matrix)
    clip_file.label(whole)
    was = clip_file.facts(whole)
    part, out = clip(tmp_path / "part.mp4", 1.2, 25, "0x28C832", matrix="", sound=False), tmp_path / "out.mp4"
    clip_file.put_back(whole, part, out)
    now = clip_file.facts(out)
    assert now == was and now["sound"] == "aac"
    assert near(pixel(out, 0.5), (40, 200, 50)) and near(pixel(out, 2.0), (200, 50, 40))          # the speech, then the clip goes on
    clip_file.put_back(whole, part, out, box=(160, 0, 160, 180))
    assert clip_file.facts(out) == was
    assert near(pixel(out, 0.5, 240), (40, 200, 50)) and near(pixel(out, 0.5, 60), (200, 50, 40))


def test_a_look_and_an_enlargement_keep_the_length(tmp_path):
    a = clip(tmp_path / "a.mp4", 2.0)
    assert lipsync_router.finish(a, tmp_path / "twos.mp4", "clay12") and clip_file.facts(tmp_path / "twos.mp4") == clip_file.facts(a)
    assert lipsync_router.finish(a, tmp_path / "chalk.mp4", "chalk") and clip_file.facts(tmp_path / "chalk.mp4") == clip_file.facts(a)
    big = clip(tmp_path / "big.mp4", 1.8, 24, size="640x360", matrix="", sound=False)              # an upscaler that lost frames, label and sound
    clip_file.again(big, tmp_path / "out.mp4", "", like=a)
    f = clip_file.facts(tmp_path / "out.mp4")
    assert f == {**clip_file.facts(a), "width": 640, "height": 360} and near(pixel(tmp_path / "out.mp4"), (200, 50, 40))


@pytest.mark.parametrize(("frames", "ok"), [(97, True), (96, True), (95, True), (94, False), (90, False), (80, False)])
def test_a_few_frames_short_is_found(tmp_path, frames, ok):
    a = tmp_path / "a.mp4"
    ff("-f", "lavfi", "-i", "testsrc=s=160x90:r=24", "-frames:v", frames, "-pix_fmt", "yuv420p", a)
    said = clip_qc.short(a, 4.0)
    assert (said == "") is ok and (ok or f"({frames} frames)" in said)


def test_the_app_is_asked_for_enough_seconds(tmp_path):
    put(tmp_path / "app.json", {"inputs": [{"id": "duration", "max": 15}]})
    assert [clip_qc.seconds_asked(tmp_path, s) for s in (1.0, 4.0, 4.01, 4.4, 12, 22)] == [2, 4, 4, 5, 12, 15]
    assert clip_qc.longest(tmp_path / "none") == 10
    assert all(clip_qc.longest(routes_post.ROOT / "apps" / a) == 15 for a in ("video", "video-t2v"))        # tried on a 24 GB card


def findings(step, pd, **want):
    return {f["id"]: f for f in getattr(film_qa, f"_{step}")("demo", pd, lambda _p: {"scenes": [{"shots": [{"id": s} for s in ("S001-01", "S001-02", "S002-01")]}]}, want)}


def test_a_shot_made_longer_later_is_found_and_a_shot_too_long_for_the_model_is_yours(film):  # noqa: F811
    pd = film[0]
    for s in ("S001-01", "S001-02", "S002-01"):
        clip(real(pd, f"videos/{s}.mp4"), 3.0)
    from studio_app import attention
    for s in ("S001-01", "S001-02", "S002-01"):
        attention.record_clip(pd, s, [], ran=True)                                   # each was looked at
    f = real(pd, "shots/shotlist.json")
    doc = json.loads(f.read_text(encoding="utf-8"))
    doc["scenes"][0]["shots"][1]["seconds"], doc["scenes"][1]["shots"][0]["seconds"] = 3.5, 25
    f.write_text(json.dumps(doc), encoding="utf-8")
    made_from.clip_made(pd, "S002-01", {"engine": "comfyui"})
    got = findings(19, pd)
    assert "clip:S001-01" not in got
    assert got["clip:S001-02"]["level"] == "error" and "3.00 s (72 frames) for a 3.50 s shot" in got["clip:S001-02"]["text"] and got["clip:S001-02"]["file"]
    too_long = got["clip length:S002-01"]
    assert "split the shot in Step 14" in too_long["text"] and "file" not in too_long        # not made again in vain


def test_a_clip_that_lost_frames_or_its_label_in_the_lip_sync_is_told(film, monkeypatch):  # noqa: F811
    pd = film[0]
    monkeypatch.setattr(film_qa, "_speaking", lambda *_a: iter(()))
    for s, now in (("S001-01", 3.0), ("S001-02", 2.96), ("S002-01", 2.8)):
        clip(real(pd, "videos/pre_lipsync") / f"{s}.mp4", 3.0)
        clip(real(pd, f"videos/{s}.mp4"), now, matrix="" if s == "S001-01" else "bt709")
    got = {f["id"]: f for f in film_qa._20("demo", pd, lambda _p: {}, {})}
    assert got["polish:S002-01"]["level"] == "error" and "72 frames" in got["polish:S002-01"]["text"]
    assert got["polish:S001-02"]["level"] == "note" and got["polish colour:S001-01"]["level"] == "note" and "polish:S001-01" not in got


def test_the_engines_worker_copy_keeps_the_frames(tmp_path):
    import sys
    sys.path.insert(0, str(Path(routes_post.__file__).resolve().parents[1] / "engine_workers"))
    try:
        import common as worker
    finally:
        sys.path.pop(0)
    a = clip(tmp_path / "a.mp4", 1.0)
    gen, fps, w, h, _n = worker.read_video(str(a))
    assert worker.write_video(str(tmp_path / "b.mp4"), gen, fps, w, h, str(a)) == 24
    clip_file.again(tmp_path / "b.mp4", tmp_path / "c.mp4", "", like=a)
    assert clip_file.facts(tmp_path / "c.mp4") == clip_file.facts(a) and near(pixel(tmp_path / "c.mp4"), pixel(a))


def test_the_film_of_clips_in_two_matrices_shows_one_red(tmp_path):
    from studio_app import film_assembly
    a, b = clip(tmp_path / "a.mp4", 1.0), clip(tmp_path / "b.mp4", 1.0, 16, matrix="")
    clip_file.label(b)
    film_assembly.assemble("ffmpeg", [(a, 1.0), (b, 1.0)], tmp_path / "film.mp4", size=(320, 180), norm="scale=320:180")
    assert clip_file.facts(tmp_path / "film.mp4")["matrix"] == "bt709"
    assert near(pixel(tmp_path / "film.mp4", 0.5), (200, 50, 40)) and near(pixel(tmp_path / "film.mp4", 1.5), (200, 50, 40))
    assert shutil.which("ffprobe")
