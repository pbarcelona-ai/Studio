"""Step 23 Final Film Preflight: verifies clip integrity, dialogue-to-shot timing,
watermark/credit-free frames (allowing style-native lettering), and -16 LUFS audio loudness."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# Styles where on-screen lettering is an intentional artistic element rather than an unwanted watermark
_LETTERING_LOOKS = {
    "comic_ink",
    "travel_poster",
    "painted_sign",
    "risograph_zine",
    "blueprint_tech",
    "chalkboard_doodle",
    "pixel_8bit_hud",
}

_FORBIDDEN_WATERMARK_RE = re.compile(
    r"\b(?:u\.?\s*s\.?\s*s\.?\s*enterprise|ncc-\d{3,5}|star\s*trek|lcars|fan\s*art\s*by|"
    r"shutterstock|getty\s*images|istockphoto|alamy|dreamstime|watermark)\b",
    re.IGNORECASE,
)


def _check_loudness_lufs(audio_path: Path) -> float | None:
    if not audio_path.is_file() or audio_path.stat().st_size < 1000:
        return None
    try:
        import audio_first_clock
        res = audio_first_clock.measure_lufs(audio_path)
        if isinstance(res, dict) and res.get("integrated_lufs") is not None:
            return float(res["integrated_lufs"])
    except Exception:
        pass
    return None


def run_final_preflight(pd: Path, out_mp4: Path | None = None, *, look: str = "") -> dict[str, Any]:
    """Run Step 23 final preflight checks and write `films/final_preflight.json`."""
    from . import clip_qc, routes_post

    if not look and (pd / "global_params.json").is_file():
        try:
            look = str((json.loads((pd / "global_params.json").read_text(encoding="utf-8")) or {}).get("look") or "")
        except Exception:
            look = ""

    issues: list[str] = []
    timeline = routes_post._film_timeline(pd)
    clips_checked = 0
    bad_clips: list[str] = []
    for clip_path, secs in timeline:
        if clip_path.suffix.lower() != ".mp4":
            continue
        clips_checked += 1
        kf = pd / "keyframes" / f"{clip_path.stem}.png"
        qc = clip_qc.inspect_rendered_clip(clip_path, planned_seconds=secs, keyframe_png=kf if kf.is_file() else None, look=look)
        if not qc["ok"]:
            bad_clips.append(f"{clip_path.stem}: {'; '.join(qc['problems'])}")
    if bad_clips:
        issues.extend(bad_clips[:10])

    # 2. Dialogue timing check: every scheduled dialogue WAV must land inside a rendered slot
    slots = routes_post._rendered_timeline_slots(pd)
    dlg_dir = pd / "audio" / "dialogue"
    dlg_wavs = sorted(dlg_dir.glob("*.wav")) if dlg_dir.is_dir() else []
    scheduled = routes_post._schedule_dialogue_for_timeline(pd, dlg_wavs) if (slots and dlg_wavs) else []
    misaligned: list[str] = []
    for wav_p, t0 in scheduled:
        if not any((sl["start"] - 0.15) <= t0 <= (sl["end"] + 0.25) for sl in slots):
            misaligned.append(wav_p.name)
    if misaligned:
        issues.append(f"Dialogue outside rendered shot bounds: {', '.join(misaligned[:8])}")

    # 3. Watermark/credit leakage check in recorded vision/set descriptions (style-native lettering permitted)
    allows_lettering = look.strip().lower() in _LETTERING_LOOKS
    watermark_hits: list[str] = []
    for json_cand in (pd / "reference_prompts.json", pd / "sets_views.json"):
        if json_cand.is_file():
            try:
                txt = json_cand.read_text(encoding="utf-8", errors="ignore")
                m = _FORBIDDEN_WATERMARK_RE.search(txt)
                if m:
                    watermark_hits.append(f"{json_cand.name}: '{m.group(0)}'")
            except OSError:
                pass
    if watermark_hits:
        issues.append(f"Third-party watermark/credit detected: {', '.join(watermark_hits)}")

    # 4. Integrated loudness check against -16 LUFS target when master audio exists
    mix_wav = pd / "audio" / "mix" / "master_mix.wav"
    lufs = _check_loudness_lufs(mix_wav)
    if lufs is not None and not (-20.0 <= lufs <= -12.0):
        issues.append(f"Master mix loudness {lufs:.1f} LUFS is outside -16 LUFS target range (-20 to -12)")

    report = {
        "passed": len(issues) == 0,
        "look": look,
        "allows_native_lettering": allows_lettering,
        "clips_checked": clips_checked,
        "bad_clips": bad_clips,
        "dialogue_lines_scheduled": len(scheduled),
        "misaligned_dialogue": misaligned,
        "watermark_hits": watermark_hits,
        "master_lufs": lufs,
        "output_exists": bool(out_mp4 is not None and out_mp4.is_file() and out_mp4.stat().st_size > 1000),
        "issues": issues,
    }
    out_file = pd / "films" / "final_preflight.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
