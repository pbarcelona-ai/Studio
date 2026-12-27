"""Step 12: the cast's pictures at their true relative sizes, from the sizes of the screenplay audit (item_sizes.py).

Image models copy a figure's size from its reference picture, not from words: a 12 cm toy's sheet fills the frame,
so it comes out as tall as the boy. Here the pictures are scaled by measurement, not drawn:

    cutout     a character's front view without its plain background (the background is what joins the border)
    lineup     the given characters side by side on one floor line, each cut-out scaled so its height in pixels is
               its real height, on a light grey canvas with height lines every 10 cm (50 cm when the tallest is over
               2 m). The tallest fills 80% of the height. Written to the turnarounds folder: cast_lineup.png for the
               whole cast, lineup_<names>.png for a group (a shot's characters)

The height of a figure's picture is its standing height; an animal's size is at the shoulder, and its head stands
higher (HEAD_ABOVE_SHOULDER). Characters without a size or a front view are left out and listed.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HEAD_ABOVE_SHOULDER = 1.3          # a standing dog's head is 1.2-1.4x its shoulder height
_BG_TOL = 28                       # how far from the background colour a pixel is still background
CANVAS_H = 1024
FILL = 0.80                        # the tallest figure's share of the canvas height


def _slug(name: str) -> str:
    import character_identity
    return character_identity.safe_char_slug(name)


def front_picture(t_dir: Path, name: str) -> Path | None:
    """The character's front view: <slug>_front.png, else its first outfit's (<slug>_<outfit>_front.png)."""
    s = _slug(name)
    one = Path(t_dir) / f"{s}_front.png"
    if one.is_file() and one.stat().st_size > 100:
        return one
    rx = re.compile(rf"^{re.escape(s)}_[a-z0-9_]+_front\.png$")
    outfits = sorted(p for p in Path(t_dir).glob(f"{s}_*_front.png") if rx.match(p.name) and p.stat().st_size > 100)
    return outfits[0] if outfits else None


def _row_background(im: Image.Image) -> Image.Image:
    """The backdrop without the figure: each row's colour from its own left and right edges (the middle of them), so
    a studio sweep that darkens toward the floor is backdrop too."""
    w, h = im.size
    edge = max(2, w // 30)
    px = im.load()
    bg = Image.new("RGB", (1, h))
    for y in range(h):
        cs = [px[x, y] for x in list(range(edge)) + list(range(w - edge, w))]
        bg.putpixel((0, y), tuple(sorted(c[i] for c in cs)[len(cs) // 2] for i in range(3)))
    return bg.resize((w, h), Image.NEAREST)


def _figure_mask(im: Image.Image) -> Image.Image | None:
    """The figure of a plain-background picture as a mask (OpenCV), or None when it finds none or OpenCV is missing.
    What differs from the backdrop in colour or strongly in light is the figure; then what is paler than the backdrop
    beside it (a white blouse), then what sharp edges enclose under the legs (white shoes on a white floor: a shadow
    there has soft edges). GrabCut finds the exact outline from that."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None

    def parts(m: Any, connectivity: int = 8) -> tuple[int, Any, Any]:
        n, lab, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=connectivity)
        return n, lab, st[:, cv2.CC_STAT_AREA]

    def grow(m: Any, w: int, h: int) -> Any:
        return cv2.dilate(m.astype(np.uint8), np.ones((h, w), np.uint8)) > 0

    rgb = np.asarray(im)
    h, w = rgb.shape[:2]
    diff = rgb.astype(np.int16) - np.asarray(_row_background(im)).astype(np.int16)
    light = diff.mean(2)
    strong = (np.abs(diff - light[..., None]).max(2) > 22) | (np.abs(light) > 75)
    n, lab, area = parts(cv2.morphologyEx(strong.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)))
    if n < 2 or area[1:].max() < 0.002 * w * h:
        return None
    keep = np.isin(lab, [i for i in range(1, n) if area[i] >= 0.02 * area[1:].max()])

    # the backdrop beside the figure, row by row, drawn across behind it
    k = max(3, int(0.05 * h))
    far = ~grow(keep, 2 * k + 1, k)
    soft = cv2.GaussianBlur(rgb.astype(np.float32), (0, 0), 4).mean(2)
    behind, xs = np.empty_like(soft), np.arange(w)
    for y in range(h):
        g = far[y]
        behind[y] = np.interp(xs, xs[g], soft[y, g]) if g.sum() > 8 else soft[y, [0, -1]].mean()
    paler = rgb.astype(np.float32).mean(2) - cv2.GaussianBlur(behind, (0, 0), 9)
    touch, size = grow(keep, 9, 9), keep.sum()
    n, lab, area = parts(cv2.morphologyEx((paler > 13).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)))
    for i in range(1, n):
        if 60 < area[i] < 0.25 * size and touch[lab == i].any():
            keep |= lab == i

    rows = np.where(keep.any(1))[0]
    low, tall = int(rows.max()), int(rows.max() - rows.min())
    top, reach = max(0, low - int(0.06 * tall)), int(0.05 * tall)
    cols = np.where(keep[top:low + 1].any(0))[0]
    feet = np.zeros((h, w), bool)
    feet[top:low + int(0.09 * tall), max(0, int(cols.min()) - reach):int(cols.max()) + reach] = True
    edges = cv2.Canny(cv2.GaussianBlur(rgb, (0, 0), 1.2), 12, 30) > 0
    q = max(5, int(0.012 * tall) | 1)
    dot = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (q, q))
    closed = cv2.morphologyEx(((edges | keep) & feet).astype(np.uint8), cv2.MORPH_CLOSE, dot)
    shoes = np.zeros((h, w), np.uint8)
    cv2.drawContours(shoes, cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, 1, -1)
    n, lab, _area = parts(cv2.morphologyEx(shoes, cv2.MORPH_OPEN, dot))
    for i in range(1, n):
        if touch[lab == i].any():
            keep |= (lab == i) & (np.abs(paler) < 60)

    m = 2 * int(0.03 * h) + 1
    seeds = np.full((h, w), cv2.GC_BGD, np.uint8)
    seeds[grow(keep, m, m)] = cv2.GC_PR_BGD
    seeds[keep] = cv2.GC_PR_FGD
    seeds[cv2.erode(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = cv2.GC_FGD
    cv2.setRNGSeed(1)                                            # the same picture gives the same outline
    cv2.grabCut(rgb[:, :, ::-1].copy(), seeds, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
    n, lab, area = parts((seeds == cv2.GC_FGD) | (seeds == cv2.GC_PR_FGD))
    if n < 2:
        return None
    big = area[1:].max()
    figure = np.isin(lab, [i for i in range(1, n) if area[i] >= 0.02 * big])
    n, lab, area = parts(~figure, connectivity=4)                # a small hole, or a pale one (a white letter), is figure
    for i in range(1, n):
        if area[i] < 0.004 * big or (area[i] < 0.05 * big and np.median(paler[lab == i]) > 10):
            figure |= lab == i
    return Image.fromarray(figure.astype(np.uint8) * 255)


def cutout(png: Path) -> Image.Image | None:
    """The figure of a plain-background picture, cropped to it, with the backdrop transparent; None when the picture
    is blank. Backdrop: each row's edge colour (_row_background). Only backdrop that joins the border is taken out,
    after the figure's outline is sealed, so a white sock or a light cheek stays. That is the way without OpenCV; with it,
    _figure_mask finds the figure."""
    im = Image.open(png).convert("RGB")
    w, h = im.size
    found = _figure_mask(im)
    if found is not None:
        out = im.convert("RGBA")
        out.putalpha(found.filter(ImageFilter.GaussianBlur(0.9)))
        return out.crop(found.getbbox())
    near = ImageChops.difference(im, _row_background(im)).convert("L").point(lambda v: 0 if v <= _BG_TOL else 255)
    sealed = near.filter(ImageFilter.MaxFilter(7))               # close gaps of a few pixels in the outline
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (0, h // 2), (w - 1, h // 2)):
        if sealed.getpixel((x, y)) == 0:
            ImageDraw.floodfill(sealed, (x, y), 128)
    mask = sealed.point(lambda v: 0 if v == 128 else 255).filter(ImageFilter.MinFilter(7))   # back to the outline
    box = mask.getbbox()
    if not box or (box[2] - box[0]) * (box[3] - box[1]) < 0.002 * w * h:
        return None
    out = im.convert("RGBA")
    out.putalpha(mask.filter(ImageFilter.GaussianBlur(0.8)))
    return out.crop(box)


def picture_height(size: dict, kind: str) -> float:
    """How tall the figure in its picture is, in metres: an animal's head stands above its shoulder."""
    h = float(size.get("h") or 0)
    return h * HEAD_ABOVE_SHOULDER if kind == "animal" else h


def _sizes(pd: Path) -> dict[str, dict]:
    import cast_records
    import item_sizes
    return {cast_records.bare_name(str(it.get("name") or "")).lower(): it for it in item_sizes.load(pd).get("items") or []
            if isinstance(it, dict) and it.get("kind") in item_sizes.FIGURES}


def lineup(pd: Path, names: list[str], t_dir: Path, out: Path | None = None, *,
           pictures: dict[str, Path] | None = None) -> dict[str, Any]:
    """The line-up of `names` at their true sizes (see the module doc). `pictures`: a name's picture to use instead of
    its front view (the outfit it wears in a shot). Returns {"status": "ok" | "skipped", "path",
    "figures": [{"name", "height_m", "px"}], "left_out": [{"name", "why"}]}; "skipped" when fewer than two
    characters have both a size and a front view."""
    import cast_records
    sizes = _sizes(pd)
    figs, left = [], []
    for n in names:
        it = sizes.get(cast_records.bare_name(n).lower())
        if not it or not float((it.get("size") or {}).get("h") or 0):
            left.append({"name": n, "why": "no size in Step 08"})
            continue
        png = (pictures or {}).get(n) or front_picture(t_dir, n) or front_picture(t_dir, cast_records.bare_name(n))
        cut = cutout(png) if png else None
        if cut is None:
            left.append({"name": n, "why": "no front view in Step 12"})
            continue
        figs.append({"name": n, "height_m": round(picture_height(it["size"], it.get("kind") or ""), 4), "im": cut,
                     "source": it.get("source")})
    if len(figs) < 2:
        return {"status": "skipped", "figures": [], "left_out": left,
                "message": "A line-up needs at least 2 characters with a size (Step 08) and a front view (Step 12)."}
    tallest = max(f["height_m"] for f in figs)
    px_per_m = FILL * CANVAS_H / tallest
    floor = int(CANVAS_H * 0.92)
    gap = 40
    for f in figs:
        ph = max(4, round(f["height_m"] * px_per_m))
        f["im"] = f["im"].resize((max(1, round(f["im"].width * ph / f["im"].height)), ph), Image.LANCZOS)
        f["px"] = ph
    width = max(CANVAS_H, sum(f["im"].width for f in figs) + gap * (len(figs) + 1))
    canvas = Image.new("RGB", (width, CANVAS_H), (232, 232, 232))
    draw = ImageDraw.Draw(canvas)
    step = 0.1 if tallest <= 2.0 else 0.5
    k = 1
    while k * step <= tallest * 1.1 and k <= 40:
        y = floor - round(k * step * px_per_m)
        draw.line([(0, y), (width, y)], fill=(212, 212, 212), width=1)
        k += 1
    draw.line([(0, floor), (width, floor)], fill=(170, 170, 170), width=2)
    x = (width - sum(f["im"].width for f in figs) - gap * (len(figs) - 1)) // 2
    for f in figs:
        canvas.paste(f["im"], (x, floor - f["im"].height), f["im"])
        x += f["im"].width + gap
    if out is None:
        key = "_".join(_slug(f["name"]) for f in figs)
        out = Path(t_dir) / (f"lineup_{key}.png" if len(key) <= 60 else f"lineup_{hashlib.sha1(key.encode()).hexdigest()[:12]}.png")
    canvas.save(out)
    return {"status": "ok", "path": str(out), "left_out": left,
            "figures": [{"name": f["name"], "height_m": f["height_m"], "px": f["px"], "source": f["source"]} for f in figs]}
