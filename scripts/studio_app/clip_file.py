"""One way to write a clip again: it keeps its colours and their label, its number of frames, its frame rate and its sound.

Measured on real clips (29 December 2026): four compressions in a row, as the lip-sync made them, left the picture at SSIM 0.980; working
copies without loss and one good last pass leave it at 0.997, for a kept clip about 1.6 times as large. Working copies are taken away
after the step.

Colours: a video program that writes RGB pictures as video takes the old matrix (bt601) and says so nowhere. Such a clip is first given
the label it should have (label(), no compression), and whatever is written from it is converted, not only labelled.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

from .common import PlanError
from .log import get_logger

log = get_logger("clip_file")
WORK = ["-c:v", "libx264", "-qp", "0", "-preset", "veryfast", "-pix_fmt", "yuv420p"]                       # without loss, for the files of one step
KEEP = ["-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]     # a clip that stays
_CODES = {"bt709": 1, "smpte170m": 6, "bt470bg": 5}        # the matrices a clip can have here


def _tool(name: str) -> str:
    exe = shutil.which(name)
    if not exe:
        raise PlanError(f"{name} is not on PATH: the clip cannot be read")
    return exe


def run(args: list[Any], timeout: int = 900) -> None:
    r = subprocess.run([_tool("ffmpeg"), "-y", "-v", "error", *[str(a) for a in args]], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {(r.stderr or '').strip()[-300:]}")


def facts(clip: Path) -> dict[str, Any]:
    """{"frames", "rate" ("24/1"), "seconds" (of the picture), "width", "height", "matrix" ("" without a label), "sound"}; {} when it
    cannot be read."""
    try:
        r = subprocess.run([_tool("ffprobe"), "-v", "error", "-count_packets", "-show_entries",
                            "stream=codec_type,codec_name,nb_read_packets,avg_frame_rate,r_frame_rate,width,height,color_space", "-of", "json", str(clip)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        streams = json.loads(r.stdout or "{}").get("streams") or []
        v = next(s for s in streams if s.get("codec_type") == "video")
        rate = next(Fraction(x) for x in (v.get("avg_frame_rate"), v.get("r_frame_rate")) if x and not str(x).startswith("0/") and not str(x).endswith("/0"))
        n = int(v["nb_read_packets"])
        return {"frames": n, "rate": f"{rate.numerator}/{rate.denominator}", "seconds": float(n / rate), "width": int(v["width"]), "height": int(v["height"]),
                "matrix": str(v.get("color_space") or "").replace("unknown", ""), "sound": next((str(s.get("codec_name")) for s in streams if s.get("codec_type") == "audio"), "")}
    except (OSError, ValueError, KeyError, StopIteration, subprocess.TimeoutExpired) as e:
        log.debug("%s cannot be read: %s", clip, e)
        return {}


def matrix_of(f: dict[str, Any]) -> str:
    """The matrix the clip's numbers are in. Without a label: bt601, which every program here writes when it writes none."""
    return f["matrix"] if f.get("matrix") in _CODES else "smpte170m"


def coloured(f: dict[str, Any], to: str = "bt709") -> str:
    """The end of a filter chain: from whatever it is into the matrix `to`, and labelled so."""
    return (f"scale=in_color_matrix={'bt709' if matrix_of(f) == 'bt709' else 'bt601'}:out_color_matrix={'bt709' if to == 'bt709' else 'bt601'}:out_range=tv:"
            f"flags=bicubic+accurate_rnd+full_chroma_int,format=yuv420p,{named(to)}")                 # the quick rounding darkens by 1%


def named(to: str = "bt709") -> str:
    return f"setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace={to}"


def label(clip: Path) -> str:
    """Give a clip without a colour label the one it should have; its pictures are not touched. Returns the matrix it has now."""
    f = facts(clip)
    if not f or f["matrix"]:
        return f.get("matrix", "")
    part = clip.with_name(f".label_{os.getpid()}_{clip.name}")
    try:
        run(["-i", clip, "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-bsf:v",
             f"h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients={_CODES[matrix_of(f)]}:video_full_range_flag=0", "-movflags", "+faststart", part])
        after = facts(part)
        if after.get("frames") != f["frames"] or not after.get("matrix"):
            raise RuntimeError("the labelled copy is not the same clip")
        os.replace(part, clip)
        return str(after["matrix"])
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:       # not H.264, or open in a player: the clip stays as it is
        log.warning("%s keeps no colour label: %s", clip.name, e)
        return ""
    finally:
        part.unlink(missing_ok=True)


def again(src: Path, out: Path, vf: str, *, like: Path | None = None) -> None:
    """`src` through the filters `vf` into `out`, with exactly the frames, the rate, the matrix and the sound of `like` (else of src).
    The filters may change the size and the look, not the length: a frame too few at the end repeats the last one."""
    a, want = facts(src), facts(like or src)
    if not a or not want:
        raise RuntimeError(f"{src.name} cannot be read")
    to = "bt709" if want["matrix"] in ("", "bt709") else want["matrix"]
    chain = ",".join(x for x in (vf, f"fps={want['rate']}", "tpad=stop=-1:stop_mode=clone", "setsar=1") if x)
    run(["-i", src, "-i", like or src, "-filter_complex", f"[0:v:0]{chain},{coloured(a, to)}[v]", "-map", "[v]", "-map", "1:a:0?", "-frames:v", want["frames"],
         *KEEP, "-c:a", "copy", out], timeout=3600)


def put_back(whole: Path, part: Path, out: Path, *, box: tuple[int, int, int, int] | None = None, look: str = "") -> None:
    """`part` (a clip of the same moment, from its first frame, maybe shorter) laid over `whole`: over all of it, or over `box` (x, y, w, h).
    After the part ends the whole goes on. `look`: filters on the result. The frames, rate, matrix and sound are those of `whole`."""
    w, p = facts(whole), facts(part)
    if not w or not p:
        raise RuntimeError(f"{(part if w else whole).name} cannot be read")
    x, y, bw, bh = box or (0, 0, w["width"], w["height"])
    to = "bt709" if w["matrix"] in ("", "bt709") else w["matrix"]
    last = f"{look},fps={w['rate']},tpad=stop=-1:stop_mode=clone,{coloured({'matrix': to}, to)}" if look else named(to)
    run(["-i", whole, "-i", part, "-filter_complex",
         f"[0:v:0]setpts=PTS-STARTPTS,{coloured(w, to)}[a];"
         f"[1:v:0]setpts=PTS-STARTPTS,scale={bw}:{bh}:flags=lanczos,fps={w['rate']},setsar=1,{coloured(p, to)}[b];"
         f"[a][b]overlay=x={x}:y={y}:eof_action=pass:format=yuv420,{last}[v]",
         "-map", "[v]", "-map", "0:a:0?", "-frames:v", w["frames"], *KEEP, "-c:a", "copy", out], timeout=1800)
