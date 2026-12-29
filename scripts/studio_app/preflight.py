"""The finished film checked before Step 23 makes it (#21).

Make Full Film announced "Full Film Complete!" over a film with frozen clips, lines over the wrong shots and a
caption burned into every bridge shot. Before the film is made, this checks:

- every clip in the cut: its picture against the shot's planned length, and that it is not frozen or black (clip_qc);
- every spoken line: recorded, from the screenplay's current words, and starting and ending inside its own shot;
- written words on the screen (a sample of frames read by the local vision model): captions, credits and watermarks
  are always faults; a look's own lettering (comic, poster, chalkboard …) and words the script puts there are not;
- the mix's loudness against its target (-16 LUFS, within 2 LU).

  POST /api/v2_preflight {project, text?: false}  -> {ok, problems: [{kind, shot, text}], checked}; qa/preflight.json
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import gpu_line
from bookkit import SLUG_RE
from layout import project_dir

from .api import Request, route
from .common import PlanError

log = logging.getLogger(__name__)

LUFS_TARGET = -16.0
LUFS_TOLERANCE = 2.0
# looks that letter their own pictures: their words are part of the look, not a caption
LETTERING_LOOKS = ("comic_ink", "travel_poster", "chalkboard_doodle", "painted_sign", "risograph_zine", "blueprint_tech",
                   "pixel_8bit_hud", "line_diagram", "flat_vector")
# words that are a caption, a credit or a watermark in any look
_NEVER = re.compile(r"(?i)(?:fan\s*art|©|\(c\)|copyright|\bby\s+[A-Z]|www\.|\.com\b|\bdeck\s*\d|\bNCC\b|subscribe|"
                    r"trademark|watermark|shutterstock|getty|adobe\s*stock|\bstudios?\b|all\s+rights)")
_TEXT_Q = ("Is any written text visible in this picture: letters, words, numbers, a caption, subtitle, title bar, logo, "
           "watermark or artist credit? Copy each piece of text exactly as written. Reply with JSON only: "
           "{\"text\": [\"...\"]}, or {\"text\": []} when there is no writing.")


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def _words(t: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(t or "").lower()))


# ------------------------------------------------------------------------------------------ the checks
def check_clips(pd: Path) -> list[dict[str, Any]]:
    from studio_app import clip_qc, routes_post
    out = []
    needs: dict[str, tuple[Path, float]] = {}      # each clip once, with the seconds of it the cut uses (under a crossfade its last picture is held)
    for c in routes_post._film_cut(pd):
        sid = c["path"].stem.upper()
        needs[sid] = (c["path"], max(needs.get(sid, (None, 0.0))[1], c["trim_in"] + c["seconds"]))
    for sid, (path, secs) in needs.items():
        shot = routes_post._shot_entry(pd, sid) or {}
        for p in clip_qc.check_shot(pd, sid, path, secs, shot):
            out.append({"kind": "clip", "shot": sid, "text": p})
    return out


def _wav_seconds(p: Path) -> float:
    import wave
    try:
        with wave.open(str(p), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except (OSError, EOFError, wave.Error):
        return 0.0


def check_lines(pd: Path) -> list[dict[str, Any]]:
    """Each line of a shot in the cut: recorded from its current words, and inside its shot."""
    import shot_sync
    from studio_app import dialogue_record, routes_post
    slots = {s["shot_id"]: s for s in reversed(routes_post._rendered_timeline_slots(pd))}
    if not slots:
        return []
    texts = routes_post._load_screenplay_dialogue_texts(pd)
    rec = dialogue_record.load(pd)
    out = []
    shots = shot_sync.line_shots(pd)
    placed = {p.stem.upper(): t for p, t in routes_post._schedule_dialogue_for_timeline(
        pd, sorted((pd / "audio" / "dialogue").glob("*.wav")) if (pd / "audio" / "dialogue").is_dir() else [])}
    for (sc, n), shot in sorted(shots.items()):
        if shot not in slots:
            continue                               # its shot is not in this cut
        lid = f"{sc}-{n:02d}"
        wav = pd / "audio" / "dialogue" / f"{lid}.wav"
        text = texts.get((routes_post._norm_scene_key(sc), n), "")
        if not wav.is_file():
            out.append({"kind": "line", "shot": shot, "text": f"{lid} is not recorded: \"{text[:50]}\""})
            continue
        if not dialogue_record.is_current(rec.get(lid), text):
            out.append({"kind": "line", "shot": shot, "text": f"{lid} was recorded from other words: record it again"})
        start = placed.get(lid.upper())
        slot = slots[shot]
        if start is None:
            out.append({"kind": "line", "shot": shot, "text": f"{lid} is not placed in the mix"})
            continue
        length = _wav_seconds(wav)
        end = start + length
        # a line may run on over the next shot (an L-cut); starting outside its shot, or running on for more than half
        # of itself, puts it over the wrong picture
        if start < slot["start"] - 0.05 or start >= slot["end"] or end > slot["end"] + max(1.0, 0.5 * length):
            out.append({"kind": "line", "shot": shot,
                        "text": f"{lid} plays {start:.1f}-{end:.1f} s, its shot is {slot['start']:.1f}-{slot['end']:.1f} s"})
    return out


def _script_words(pd: Path) -> set[str]:
    import screenplay_check
    import shot_list
    words: set[str] = set(screenplay_check._script_words(pd)[0].split())
    for sc in shot_list.load(pd).get("scenes") or []:
        for sh in sc.get("shots") or []:
            words |= _words(" ".join(str(sh.get(k) or "") for k in ("composition", "action", "dialogue")))
    return words


def _frame(mp4: Path, out: Path) -> Path | None:
    r = subprocess.run([_ffmpeg(), "-v", "error", "-y", "-ss", "0.6", "-i", str(mp4), "-frames:v", "1", str(out)],
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    return out if r.returncode == 0 and out.is_file() else None


def _read_text(png: Path) -> list[str] | None:
    """The words the local vision model reads in a picture; None when no model answers."""
    from studio_app import cast_check, local_vision_qa
    v = cast_check._vision()
    if v is None:
        return None
    base, model = v
    import urllib.request
    body: dict[str, Any] = {"model": model, "stream": False, "format": "json", "keep_alive": "2m",
                            "options": {"temperature": 0.0, "num_predict": 200, "num_ctx": 8192},
                            "messages": [{"role": "user", "content": _TEXT_Q, "images": [cast_check._jpeg_b64(png, 1024)]}]}
    if "thinking" in local_vision_qa.capabilities(model, base):
        body["think"] = False
    try:
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with gpu_line.asking(req, 120, "Looking for words in a picture", model) as r:
            content = str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "")
        data = json.loads(content[content.find("{"):content.rfind("}") + 1] or "{}")
    except Exception as e:  # noqa: BLE001 - no answer: the check says it did not run
        log.debug("text check: %s", e)
        return None
    return [str(t).strip() for t in data.get("text") or [] if str(t).strip()]


def check_text(pd: Path, *, per_scene: int = 1, limit: int = 30) -> tuple[list[dict[str, Any]], int]:
    """(problems, frames read) for written words on screen, a frame from the first clip of each scene."""
    from studio_app import card_shots, cast_check, routes_post
    look = cast_check.project_look(pd)
    lettering = any(k in look for k in LETTERING_LOOKS)
    allowed = _script_words(pd)
    seen_scene: dict[str, int] = {}
    picks = []
    for path, _secs in routes_post._film_timeline(pd):
        sid = path.stem.upper()
        sc = sid.split("-")[0]
        if seen_scene.get(sc, 0) >= per_scene or card_shots.card_kind(routes_post._shot_entry(pd, sid) or {}):
            continue
        seen_scene[sc] = seen_scene.get(sc, 0) + 1
        picks.append((sid, path))
    out, read = [], 0
    with tempfile.TemporaryDirectory(prefix="studio-preflight-") as tmp:
        for sid, path in picks[:limit]:
            png = _frame(path, Path(tmp) / f"{sid}.png")
            words = _read_text(png) if png else None
            if words is None:
                continue
            read += 1
            for t in words:
                if _NEVER.search(t):
                    out.append({"kind": "text", "shot": sid, "text": f"a caption, credit or watermark on screen: \"{t[:60]}\""})
                elif not lettering and not (_words(t) <= allowed):
                    out.append({"kind": "text", "shot": sid, "text": f"words on screen the script does not call for: \"{t[:60]}\""})
    return out, read


def loudness(wav: Path) -> float | None:
    """Integrated loudness (LUFS) of a file, by ffmpeg's EBU R128 meter."""
    if not wav.is_file():
        return None
    r = subprocess.run([_ffmpeg(), "-v", "info", "-i", str(wav), "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    m = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", r.stderr)
    return float(m[-1]) if m else None


def loudness_target(pd: Path) -> float:
    """The film's loudness setting (Step 22). It was always -16 here, so a film set to -20 could never be made."""
    import film_settings
    try:
        return float(film_settings.value(pd, "mix.loudness"))
    except (OSError, KeyError, TypeError, ValueError):
        return LUFS_TARGET


def check_loudness(pd: Path) -> tuple[list[dict[str, Any]], float | None]:
    mix = pd / "audio" / "mix" / "master_mix.wav"
    lufs = loudness(mix)
    if lufs is None:
        return [{"kind": "loudness", "shot": "", "text": "there is no mix to measure (Step 22)"}], None
    target = loudness_target(pd)
    if abs(lufs - target) > LUFS_TOLERANCE:
        return [{"kind": "loudness", "shot": "", "text": f"the mix is {lufs:.1f} LUFS, the target is {target:g}"}], lufs
    return [], lufs


def run(pd: Path, *, text: bool = True) -> dict[str, Any]:
    import step_layout
    pd = step_layout.project_path(pd)
    problems = check_clips(pd) + check_lines(pd)
    read = 0
    if text and os.environ.get("STUDIO_PREFLIGHT_TEXT", "1").strip().lower() not in ("0", "false", "no", "off"):
        tp, read = check_text(pd)
        problems += tp
    lp, lufs = check_loudness(pd)
    problems += lp
    rep = {"ok": not problems, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "problems": problems,
           "checked": {"text_frames": read, "lufs": lufs}}
    out = pd / "qa" / "preflight.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    return rep


@route("POST", "/api/v2_preflight")
def _preflight(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    if not SLUG_RE.match(slug) or not project_dir(slug, "book").is_dir():
        raise PlanError("unknown project")
    return {"status": "ok", **run(project_dir(slug, "book"), text=r.body.get("text", True) is not False)}
