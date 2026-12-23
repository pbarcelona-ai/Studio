"""Deterministic black frames, fade-to-black cards, and look-styled title/intertitle cards
for Step 18/19 so empty card shots never go to diffusion models."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_BLACK_RE = re.compile(
    r"\b(?:hold\s+on\s+black|black\s+screen|fade\s+to\s+black|cut\s+to\s+black|black\s+frame|solid\s+black)\b",
    re.IGNORECASE,
)
_TITLE_RE = re.compile(
    r"^\s*(?:title\s+card|intertitle|super\s+title|end\s+title)\s*:\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)


def classify_card_shot(shot: dict[str, Any] | None, prompt: str = "") -> tuple[str, str]:
    """Return ('black', '') or ('title', text) when a shot is purely a card with no characters/dialogue; else ('', '')."""
    sh = shot or {}
    if sh.get("characters") or str(sh.get("dialogue") or "").strip():
        return "", ""
    blob = " ".join(
        str(x or "").strip()
        for x in (sh.get("action"), sh.get("composition"), sh.get("blocking"), prompt)
        if x
    ).strip()
    if not blob:
        return "", ""
    if _BLACK_RE.search(blob):
        return "black", ""
    m = _TITLE_RE.match(str(sh.get("action") or prompt or "").strip())
    if m:
        return "title", m.group(1).strip()[:120]
    return "", ""


def _aspect_dims(aspect: str) -> tuple[int, int]:
    a = (aspect or "16:9").strip()
    return {
        "9:16": (720, 1280),
        "1:1": (1024, 1024),
        "4:3": (1024, 768),
        "21:9": (1344, 576),
    }.get(a, (1280, 720))


def _card_palette(look: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    lk = (look or "").strip().lower()
    if lk == "chalkboard_doodle":
        return (24, 42, 34), (240, 240, 232)
    if lk == "blueprint_tech":
        return (16, 52, 112), (235, 245, 255)
    if lk in ("vintage_1940s_2d", "noir", "charcoal_sketch"):
        return (20, 20, 22), (236, 228, 210)
    return (8, 8, 10), (244, 244, 246)


def render_card_png(
    out_png: Path,
    kind: str,
    text: str = "",
    *,
    look: str = "",
    aspect: str = "16:9",
) -> Path:
    """Render a deterministic black or look-styled title card PNG without invoking diffusion."""
    from PIL import Image, ImageDraw, ImageFont

    w, h = _aspect_dims(aspect)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if kind == "black":
        Image.new("RGB", (w, h), (0, 0, 0)).save(out_png)
        return out_png

    bg, fg = _card_palette(look)
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    label = (text or "THE END").strip()
    try:
        font = ImageFont.truetype("arial.ttf", max(28, w // 22))
    except OSError:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((w - tw) // 2, (h - th) // 2), label, fill=fg, font=font)
    img.save(out_png)
    return out_png
