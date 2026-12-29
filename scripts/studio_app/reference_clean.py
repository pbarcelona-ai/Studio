"""Reference photos cleaned when they are added, and descriptions kept free of franchise names (#7).

A film's bridge reference was a fan-art picture with a title bar ("U.S.S. ENTERPRISE NCC-1701-E · Deck 01 ·
Main Bridge") and an artist's credit along the bottom. Studio turned it into the film's set with both still in it, and
all 118 bridge shots carried them; the vision descriptions copied "NX02 ENTERPRISE decals" and "LCARS" into the set and
prop prompts. Now, when a set or prop reference is added:

- the local vision model reads it for writing: a caption, title bar or credit along an edge is cropped off;
  writing elsewhere (a watermark across the picture) is reported;
- a picture that looks like someone's published artwork (a credit, "fan art", an artist site in the file name) is
  reported to the user: it is theirs to decide;
- franchise and trademark names are taken out of descriptions (strip_franchise).
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import gpu_line

log = logging.getLogger(__name__)

_FRANCHISE = re.compile(
    r"(?i)\b(?:star\s*trek|starfleet|u\.?s\.?s\.?\s+enterprise|(?:nx|ncc)[- ]?\d[\w-]*(?:\s+enterprise)?|enterprise[- ](?:[a-e]|d|e)\b|"
    r"lcars|star\s*wars|millennium\s+falcon|tie\s+fighter|x-wing|death\s+star|jedi|sith|marvel|avengers|dc\s+comics|"
    r"batman|superman|spider-?man|disney|pixar|dreamworks|lego|nintendo|super\s+mario|pok[eé]mon|minecraft|"
    r"harry\s+potter|hogwarts|transformers|autobots?|doctor\s+who|tardis)\b")
_CREDIT = re.compile(r"(?i)(?:fan\s*art|\b(?:art|artwork|drawn|painted|illustrated|made|render(?:ed)?)\s+by\b|©|\(c\)|copyright|deviantart|artstation|"
                     r"pixiv|behance|instagram|@\w{3,}|www\.|\.com\b|watermark|all\s+rights)")
_NAME_ART = re.compile(r"(?i)(?:fan[-_ ]?art|deviantart|artstation|pixiv|behance|_by_|-by-|wallpaper)")
_ASK = ("Is there any writing in this picture: a caption, title bar, label, credit, signature, logo or watermark? "
        "For each piece give the exact text and where it is: \"top\" or \"bottom\" (a band along that edge), "
        "\"corner\", or \"middle\", and the height of its band as a percent of the picture's height. Reply with JSON "
        "only: {\"text\": [{\"words\": \"...\", \"where\": \"bottom\", \"band_pct\": 8}]}, or {\"text\": []}.")


def strip_franchise(text: str) -> str:
    """The description without franchise or trademark names ("NX02 ENTERPRISE decals" -> "decals")."""
    text = str(text or "")
    if not _FRANCHISE.search(text):
        return text
    out = _FRANCHISE.sub("", text)
    out = re.sub(r"\(\s*\)", "", out)
    out = re.sub(r"\s+([,.;:])(?=\s|$)", r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip(" ,;")


def _ask_vision(png: Path) -> list[dict[str, Any]] | None:
    from studio_app import cast_check, local_vision_qa
    v = cast_check._vision()
    if v is None:
        return None
    base, model = v
    import urllib.request
    body: dict[str, Any] = {"model": model, "stream": False, "format": "json", "keep_alive": "2m",
                            "options": {"temperature": 0.0, "num_predict": 300, "num_ctx": 8192},
                            "messages": [{"role": "user", "content": _ASK, "images": [cast_check._jpeg_b64(png, 1024)]}]}
    if "thinking" in local_vision_qa.capabilities(model, base):
        body["think"] = False
    try:
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with gpu_line.asking(req, 120, "Looking for words in a picture", model) as r:
            content = str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "")
        data = json.loads(content[content.find("{"):content.rfind("}") + 1] or "{}")
    except Exception as e:  # noqa: BLE001 - no answer: the picture is kept as it is, and the check says so
        log.debug("reference text check: %s", e)
        return None
    return [t for t in data.get("text") or [] if isinstance(t, dict) and str(t.get("words") or "").strip()]


def crop_edges(png: Path, top_pct: float, bottom_pct: float) -> bool:
    """Cut bands off the top and bottom of the picture (in place)."""
    from PIL import Image
    if top_pct <= 0 and bottom_pct <= 0:
        return False
    im = Image.open(png)
    w, h = im.size
    t, b = int(h * min(top_pct, 25) / 100), int(h * min(bottom_pct, 25) / 100)
    if h - t - b < h * 0.5:
        return False
    fmt = im.format or "PNG"
    out = im.crop((0, t, w, h - b))
    if fmt == "JPEG":
        out.convert("RGB").save(png, format=fmt, quality=95)
    else:
        out.save(png, format=fmt)
    return True


def clean(png: Path, original_name: str = "", ask: Any = None) -> dict[str, Any]:
    """Check a reference just added: {checked, text, cropped: {top, bottom}, notes: [...]}. Edge bands of writing are
    cropped off in place; anything else is reported."""
    found = (ask or _ask_vision)(png)
    notes: list[str] = []
    rep: dict[str, Any] = {"checked": found is not None, "text": [], "cropped": {"top": 0, "bottom": 0}, "notes": notes}
    if _NAME_ART.search(original_name or png.name):
        notes.append("This looks like someone else's published artwork (its file name). Use it only if you may.")
    if not found:
        if found is None:
            notes.append("Not checked for captions or watermarks: no local vision model answered.")
        return rep
    top = bottom = 0.0
    for t in found:
        words, where = str(t.get("words")), str(t.get("where") or "").lower()
        rep["text"].append(words)
        try:
            band = float(t.get("band_pct") or 8)
        except (TypeError, ValueError):
            band = 8.0
        if where == "top":
            top = max(top, band + 1)
        elif where == "bottom":
            bottom = max(bottom, band + 1)
        else:
            notes.append(f"Writing in the picture ({where or 'somewhere'}): \"{words[:60]}\". Paint it out before using it.")
        if _CREDIT.search(words):
            notes.append(f"It carries a credit (\"{words[:60]}\"): it may be someone else's published artwork. "
                         "Use it only if you may.")
    if crop_edges(png, top, bottom):
        rep["cropped"] = {"top": top, "bottom": bottom}
        notes.append("A caption or credit band was cut off the " + " and ".join(x for x, v in (("top", top), ("bottom", bottom)) if v) + ".")
    return rep
