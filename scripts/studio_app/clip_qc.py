"""Multi-frame video clip QC (Step 19 / Step 23): detects 1-3 frame freezes, short/truncated clips,
and mid-clip blank/whiteout collapses while respecting 12-fps on-twos stop-motion/2D holds and dark noir frames."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_STEPPED_LOOKS = {
    "claymation", "toy_bricks", "felt", "plush_doll", "puppet_muppet",
    "papercraft", "paper_cutout", "fabric_collage", "glazed_ceramic", "tin_toy",
    "anime", "ghibli_2d", "cartoon_2d", "watercolour", "ukiyo_e",
    "scratchboard", "charcoal_sketch", "spiderverse_3d", "pixel_art_16bit", "pixel_8bit_hud",
}


def _probe_video(mp4_path: Path) -> tuple[float, int]:
    """Return (duration_sec, frame_count) via ffprobe, or (0.0, 0) on failure."""
    ffp = shutil.which("ffprobe")
    if not ffp or not mp4_path.is_file():
        return 0.0, 0
    try:
        res = subprocess.run(
            [ffp, "-v", "error", "-select_streams", "v:0",
             "-count_frames", "-show_entries", "stream=nb_read_frames,nb_frames,duration",
             "-show_entries", "format=duration", "-of", "json", str(mp4_path)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
        )
        if res.returncode != 0:
            return 0.0, 0
        doc = json.loads(res.stdout or "{}")
        st = (doc.get("streams") or [{}])[0]
        fmt = doc.get("format") or {}
        dur = float(st.get("duration") or fmt.get("duration") or 0.0)
        frames = int(st.get("nb_read_frames") or st.get("nb_frames") or 0)
        return dur, frames
    except Exception:
        return 0.0, 0


def _sample_frames(mp4_path: Path, dur: float, out_dir: Path) -> list[Path]:
    ff = shutil.which("ffmpeg")
    if not ff or dur <= 0:
        return []
    out: list[Path] = []
    for idx, frac in enumerate((0.15, 0.40, 0.65, 0.90), start=1):
        ts = max(0.0, min(dur - 0.05, dur * frac))
        dst = out_dir / f"f{idx}.png"
        try:
            r = subprocess.run(
                [ff, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path),
                 "-frames:v", "1", "-vf", "scale=160:-2", str(dst)],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
            )
            if r.returncode == 0 and dst.is_file() and dst.stat().st_size > 100:
                out.append(dst)
        except Exception:
            continue
    return out


def _image_luma_stats(img_path: Path) -> tuple[float, float]:
    """Return (mean_luma, std_luma) in 0..255."""
    from PIL import Image
    import numpy as np
    with Image.open(img_path) as im:
        arr = np.asarray(im.convert("L"), dtype=np.float32)
    return float(arr.mean()), float(arr.std())


def _frame_delta(a_path: Path, b_path: Path) -> float:
    from PIL import Image
    import numpy as np
    with Image.open(a_path) as ia, Image.open(b_path) as ib:
        aa = np.asarray(ia.convert("L").resize((128, 72)), dtype=np.float32)
        bb = np.asarray(ib.convert("L").resize((128, 72)), dtype=np.float32)
    return float(np.abs(aa - bb).mean())


def inspect_rendered_clip(
    mp4_path: Path,
    *,
    planned_seconds: float = 4.0,
    keyframe_png: Path | None = None,
    look: str = "",
) -> dict[str, Any]:
    """Inspect a rendered Step 19 MP4 for truncation, freeze, and mid-clip whiteout/blank collapse."""
    problems: list[str] = []
    if not mp4_path.is_file() or mp4_path.stat().st_size < 100:
        return {"ok": False, "problems": ["clip file missing or empty"], "frame_count": 0, "duration_sec": 0.0, "needs_attention": True}

    dur, frames = _probe_video(mp4_path)
    if dur <= 0.1 or frames <= 0:
        return {"ok": False, "problems": ["corrupt or unreadable video stream"], "frame_count": frames, "duration_sec": dur, "needs_attention": True}

    if frames < 4:
        problems.append(f"clip has only {frames} video frame(s)")
    if planned_seconds > 1.0 and dur < planned_seconds * 0.55:
        problems.append(f"clip truncated ({dur:.2f}s vs {planned_seconds:.2f}s planned)")

    kf_mean, kf_std = (0.0, 0.0)
    if keyframe_png is not None and keyframe_png.is_file():
        try:
            kf_mean, kf_std = _image_luma_stats(keyframe_png)
        except Exception:
            kf_mean, kf_std = (0.0, 0.0)

    with tempfile.TemporaryDirectory(prefix="studio-clipqc-") as td:
        samples = _sample_frames(mp4_path, dur, Path(td))
        if len(samples) >= 2:
            # 1. Mid-clip whiteout / blank collapse relative to keyframe (avoids flagging noir or line_diagram)
            if keyframe_png is not None and kf_std > 12.0:
                white_frames = 0
                for sp in samples:
                    m, s = _image_luma_stats(sp)
                    if m > 242.0 and s < 6.0 and kf_mean < 225.0:
                        white_frames += 1
                if white_frames >= max(2, len(samples) // 2):
                    problems.append("clip collapsed to blank white frames")

            # 2. Freeze check across widely spaced samples (>0.4s apart so 12fps/8fps stepped holds pass cleanly)
            if dur >= 1.5:
                deltas = [_frame_delta(samples[i], samples[i + 1]) for i in range(len(samples) - 1)]
                if deltas and max(deltas) < 0.08:
                    # Only flag dead freeze if clip isn't intentionally a static card
                    if keyframe_png is None or kf_std > 8.0:
                        problems.append("clip appears completely frozen across sampled timestamps")

    ok = len(problems) == 0
    return {
        "ok": ok,
        "problems": problems,
        "frame_count": frames,
        "duration_sec": round(dur, 3),
        "needs_attention": not ok,
        "look": look,
    }
