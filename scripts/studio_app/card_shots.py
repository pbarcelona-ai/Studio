"""Black, fade and title shots are cards, made with ffmpeg, never drawn by the image model (#5).

Tommy and Judah's S023-04 was "Hold on black" with no characters; its stored prompt named six characters and the
image model drew a crowd with a police officer. A shot that is black, a fade or a title now becomes a card: the
keyframe is a plain frame (black, or the title in the look's colours) and the clip is that frame held for the shot's
length. A title card takes its colours from the style card's palette, so it follows the look.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

_BLACK_RE = re.compile(r"(?i)^\s*(?:\(?\s*)?(?:hold(?:s|ing)?\s+on\s+black|(?:on\s+)?black(?:\s+screen|\s+frame)?\s*[.!]?\s*$|"
                       r"(?:smash\s+)?cut\s+to\s+black|fade\s+(?:out|in|to\s+black|from\s+black|up\s+from\s+black)|"
                       r"black\s*\.?\s*silence|the\s+screen\s+(?:is|goes|stays)\s+black)")
_TITLE_RE = re.compile(r"(?i)^\s*(?:title(?:\s+card)?|card|intertitle|caption\s+card|super)\s*[:\-–—]\s*(.+)$")
_QUOTED = re.compile(r"[\"“]([^\"”]{1,80})[\"”]")

# colour words of a style card's palette, as ffmpeg colours
_COLOURS = {
    "black": "0x101010", "charcoal": "0x2b2b2b", "navy": "0x1b2a49", "midnight": "0x191970", "indigo": "0x2e1a6b",
    "brown": "0x5b3a29", "maroon": "0x5e1a1a", "forest": "0x1f4d2b", "teal": "0x1f6f6f", "slate": "0x3d4a5c",
    "white": "0xf4f4f0", "cream": "0xf3ead3", "ivory": "0xfffff0", "gold": "0xe0b84f", "amber": "0xffbf3f",
    "yellow": "0xf2d64b", "orange": "0xf28c28", "pink": "0xf4a6c1", "peach": "0xf6c39f", "sky": "0x9fd3f2",
    "red": "0xc8322b", "blue": "0x3a6fc4", "green": "0x4a9b4f", "purple": "0x7b4fa3", "gray": "0x8a8a8a", "grey": "0x8a8a8a",
}
_DARK = ("black", "charcoal", "navy", "midnight", "indigo", "brown", "maroon", "forest", "teal", "slate")
_LIGHT = ("white", "cream", "ivory", "gold", "amber", "yellow", "orange", "pink", "peach", "sky")


def card_kind(shot: dict[str, Any]) -> str:
    """"black", "title" or "" for a shot. A shot with characters in it is never a card."""
    if not isinstance(shot, dict) or shot.get("characters"):
        return ""
    typ = str(shot.get("type") or "").strip().upper()
    if typ in ("BLACK", "FADE", "CARD"):
        return "black"
    if typ in ("TITLE", "TITLE CARD", "INTERTITLE"):
        return "title"
    for f in ("composition", "action"):
        t = str(shot.get(f) or "")
        if _TITLE_RE.match(t):
            return "title"
        if _BLACK_RE.match(t):
            return "black"
    return ""


def card_text(shot: dict[str, Any]) -> str:
    """The words of a title card: the shot's "title", else what follows "Title:", else the quoted words."""
    if str(shot.get("title") or "").strip():
        return str(shot["title"]).strip()[:80]
    for f in ("composition", "action"):
        t = str(shot.get(f) or "")
        m = _TITLE_RE.match(t)
        if m:
            q = _QUOTED.search(m.group(1))
            return (q.group(1) if q else m.group(1)).strip().strip(".")[:80]
        q = _QUOTED.search(t)
        if q:
            return q.group(1).strip()[:80]
    return ""


def look_colours(pd: Path) -> tuple[str, str]:
    """(background, text) for a title card from the chosen look's palette; black and white when it names none."""
    pal = ""
    try:
        import styles
        for st in styles.chosen(pd)[:1]:
            pal = str(styles.card_of(pd, st["id"]).get("palette") or "")
    except Exception:  # noqa: BLE001 - no style card yet: the plain card
        pal = ""
    words = re.findall(r"[a-z]+", pal.lower())
    bg = next((_COLOURS[w] for w in words if w in _DARK), "0x000000")
    fg = next((_COLOURS[w] for w in words if w in _LIGHT), "0xffffff")
    return bg, fg


FONTS = ("C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf")


def _ffmpeg() -> str:
    """ffmpeg (mix_film.py's lookup: it cannot be imported here, it reads the command line when imported)."""
    return shutil.which("ffmpeg") or "ffmpeg"


def _filter_path(p: Path | str) -> str:
    return "'" + str(p).replace("\\", "/").replace(":", "\\:").replace("'", "'\\''") + "'"


def render_png(pd: Path, shot: dict[str, Any], out_png: Path, size: tuple[int, int] = (1280, 720)) -> Path:
    """The card's keyframe: black, or the title centred in the look's colours."""
    w, h = size
    kind = card_kind(shot)
    text = card_text(shot) if kind == "title" else ""
    bg, fg = look_colours(pd) if text else ("0x000000", "0xffffff")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    vf = []
    if text:
        font = next((f for f in FONTS if Path(f).is_file()), None)
        if font:
            tf = out_png.with_suffix(".card.txt")
            tf.write_text(text, encoding="utf-8")
            fs = max(18, min(h // 9, int(w * 1.7 / max(len(text), 1))))
            vf = ["-vf", f"drawtext=fontfile={_filter_path(font)}:textfile={_filter_path(tf)}:fontcolor={fg}:"
                         f"fontsize={fs}:x=(w-text_w)/2:y=(h-text_h)/2"]
    cmd = [_ffmpeg(), "-y", "-f", "lavfi", "-i", f"color=c={bg}:s={w}x{h}:d=1", *vf, "-frames:v", "1", str(out_png)]
    subprocess.run(cmd, check=True, capture_output=True, stdin=subprocess.DEVNULL)
    return out_png


def render_clip(png: Path, seconds: float, out_mp4: Path, fps: int = 24) -> Path:
    """The card held for the shot's length (silent: the mix lays the sound)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg(), "-y", "-loop", "1", "-i", str(png), "-t", f"{max(0.5, seconds):.2f}", "-r", str(fps),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(out_mp4)]
    subprocess.run(cmd, check=True, capture_output=True, stdin=subprocess.DEVNULL)
    return out_mp4
