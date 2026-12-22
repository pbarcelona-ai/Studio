"""The picture of a clip, checked with ffmpeg: no vision model needed (#19).

Tommy and Judah had clips of 1 to 13 frames under 2.6-4 s of sound, and the old check passed them, because it read the
file's length (which the soundtrack sets), not the picture. Now every clip is checked for:

- a short picture: the video stream (its frames) is under 80% of the shot's planned length;
- a frozen picture: one frame held for most of the clip;
- a black or blank picture for most of the clip.

Looks that hold frames on purpose are allowed for: stop-motion and claymation animate on twos (a frame held for two),
puppets, paper cut-out and pixel art move in steps, so only a hold of a second or more counts as frozen there. A
card (black, fade, title: card_shots) is never checked: it is still and black by design.
"""
from __future__ import annotations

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


def _spans(stderr: str, key: str, total: float) -> float:
    """Total seconds of the detected spans (freezedetect / blackdetect lines). A span still open at the end of the
    clip (a start with no end: the picture froze and never moved again) runs to the end."""
    if key == "freeze":
        starts = [float(x) for x in re.findall(r"freeze_start:\s*([\d.]+)", stderr)]
        ends = [float(x) for x in re.findall(r"freeze_end:\s*([\d.]+)", stderr)]
        return sum((ends[i] if i < len(ends) else total) - st for i, st in enumerate(starts))
    spans = re.findall(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)", stderr)
    return sum(float(b) - float(a) for a, b in spans)


def check(mp4: Path, planned: float, *, look: str = "", still_shot: bool = False) -> list[str]:
    """The picture's problems ([] when it is fine). `still_shot`: the shot is planned with nothing moving."""
    if not mp4.is_file():
        return ["there is no clip"]
    secs, frames = video_seconds(mp4)
    out = []
    if planned > 0 and secs < 0.8 * planned:
        out.append(f"the picture is {secs:.1f} s ({frames} frames) for a {planned:.1f} s shot")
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
    return out


def check_shot(pd: Path, shot_id: str, mp4: Path, planned: float, shot: dict[str, Any]) -> list[str]:
    """check() for a Step 19 clip, with the project's look and the shot's own motion."""
    from studio_app import card_shots
    if card_shots.card_kind(shot):
        return []
    from studio_app import cast_check
    look = cast_check.project_look(pd)
    motion = [str(m).lower() for m in shot.get("motion") or []]
    return check(mp4, planned, look=look, still_shot=motion == ["still"])
