"""The picture of a clip, checked with ffmpeg: no vision model needed (#19).

A film had clips of 1 to 13 frames under 2.6-4 s of sound, and the old check passed them, because it read the
file's length (which the soundtrack sets), not the picture. Now every clip is checked for:

- a short picture: more than one frame fewer than the shot's planned length. Of 49 clips of two films every clip made at the
  asked length had one frame more than planned; 27 of 12-second shots were 1.96 s short, and 80% (the limit before) let them pass;
- a frozen picture: one frame held for most of the clip;
- a black picture for most of the clip;
- a blank white one, unless its keyframe is as white (a drawing of thin lines on paper).

Looks that hold frames on purpose are allowed for: stop-motion and claymation animate on twos (a frame held for two),
puppets, paper cut-out and pixel art move in steps, so only a hold of a second or more counts as frozen there. A
card (black, fade, title: card_shots) is never checked: it is still and black by design.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

HELD_FRAME_LOOKS = ("claymation", "stop_motion", "stopmotion", "puppet", "paper_cutout", "papercraft", "shadow_puppet",
                    "pixel", "chalkboard", "cutout", "limited")


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def holds_frames(look: str) -> bool:
    low = str(look or "").lower()
    return any(k in low for k in HELD_FRAME_LOOKS)


def video_seconds(mp4: Path) -> tuple[float, int]:
    """(seconds, frames) of the video stream itself, counted by decoding (not the file's length)."""
    r = subprocess.run([_ffmpeg(), "-v", "info", "-i", str(mp4), "-map", "0:v:0", "-f", "null", "-"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
    frames = re.findall(r"frame=\s*(\d+)", r.stderr)
    times = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr)
    n = int(frames[-1]) if frames else 0
    secs = 0.0
    if times:
        h, m, s = times[-1]
        secs = int(h) * 3600 + int(m) * 60 + float(s)
    return secs, n


def longest(app_dir: Path) -> int:
    """The most seconds a ComfyUI app makes in one clip."""
    try:
        inputs = json.loads((app_dir / "app.json").read_text(encoding="utf-8")).get("inputs") or []
        return int(next(i["max"] for i in inputs if i.get("id") == "duration"))
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return 10


def seconds_asked(app_dir: Path, planned: float) -> int:
    """Whole seconds to ask of the app for a shot: never fewer than the shot has, as far as the app goes."""
    return max(2, min(longest(app_dir), math.ceil(round(planned, 2) - 0.02)))


def short(mp4: Path, planned: float) -> str:
    """What the clip lacks of its shot's length: more than one frame. "" when it is long enough."""
    from . import clip_file
    f = clip_file.facts(mp4)
    if not f or planned <= 0 or f["seconds"] + f["seconds"] / max(1, f["frames"]) + 0.002 >= planned:
        return ""
    return f"the picture is {f['seconds']:.2f} s ({f['frames']} frames) for a {planned:.2f} s shot"


def _spans(stderr: str, key: str, total: float) -> float:
    """Total seconds of the detected spans (freezedetect / blackdetect lines). A span still open at the end of the
    clip (a start with no end: the picture froze and never moved again) runs to the end."""
    if key == "freeze":
        starts = [float(x) for x in re.findall(r"freeze_start:\s*([\d.]+)", stderr)]
        ends = [float(x) for x in re.findall(r"freeze_end:\s*([\d.]+)", stderr)]
        return sum((ends[i] if i < len(ends) else total) - st for i, st in enumerate(starts))
    spans = re.findall(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)", stderr)
    return sum(float(b) - float(a) for a, b in spans)


def _white(png: Path) -> float:
    """The share of a picture that is white paper (0 to 1)."""
    from PIL import Image
    try:
        with Image.open(png) as im:
            h = im.convert("L").resize((320, 180)).histogram()
    except OSError:
        return 0.0
    return sum(h[240:]) / max(1, sum(h))


def check(mp4: Path, planned: float, *, look: str = "", still_shot: bool = False, keyframe: Path | None = None) -> list[str]:
    """The picture's problems ([] when it is fine). `still_shot`: the shot is planned with nothing moving. `keyframe`: the
    picture the clip was made from; without one only a wholly white picture counts as blank."""
    if not mp4.is_file():
        return ["there is no clip"]
    secs, _frames = video_seconds(mp4)
    out = []
    if (lacks := short(mp4, planned)):
        out.append(lacks)
    if secs <= 0.2:
        return out or ["the clip has no picture"]
    hold = 1.0 if holds_frames(look) else 0.5
    r = subprocess.run([_ffmpeg(), "-v", "info", "-i", str(mp4), "-map", "0:v:0",
                        "-vf", f"freezedetect=n=-60dB:d={hold},blackdetect=d=0.5:pix_th=0.08", "-f", "null", "-"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
    frozen = _spans(r.stderr, "freeze", secs)
    if not still_shot and frozen >= 0.7 * secs:
        out.append(f"the picture is frozen for {frozen:.1f} of {secs:.1f} s")
    black = _spans(r.stderr, "black", secs)
    if black >= 0.5 * secs:
        out.append(f"the picture is black for {black:.1f} of {secs:.1f} s")
    drawn = keyframe is not None and keyframe.is_file()
    if not drawn or _white(keyframe) < 0.85:
        r = subprocess.run([_ffmpeg(), "-v", "info", "-i", str(mp4), "-map", "0:v:0",
                            "-vf", f"negate,blackdetect=d=0.5:pix_th=0.06:pic_th={0.98 if drawn else 0.999}", "-f", "null", "-"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
        white = _spans(r.stderr, "black", secs)
        if white >= 0.5 * secs:
            out.append(f"the picture is blank white for {white:.1f} of {secs:.1f} s")
    return out


def check_shot(pd: Path, shot_id: str, mp4: Path, planned: float, shot: dict[str, Any]) -> list[str]:
    """check() for a Step 19 clip, with the project's look and the shot's own motion."""
    from studio_app import card_shots
    if card_shots.card_kind(shot):
        return []
    from studio_app import cast_check
    look = cast_check.project_look(pd)
    motion = [str(m).lower() for m in shot.get("motion") or []]
    return check(mp4, planned, look=look, still_shot=motion == ["still"], keyframe=Path(pd / "keyframes" / f"{shot_id}.png"))
