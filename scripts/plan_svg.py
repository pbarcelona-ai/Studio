"""A floor plan as an SVG: from a picture (JPG, WebP, PNG) or a PDF, for Step 13's Room layout (set3d.py).

    to_svg(src, out, page=0)   writes out (.svg) and says how: {"how": "vector" | "traced", "paths", "width", "height"}

- A PDF drawn by a CAD or drawing program keeps its lines: the page's paths (lines, curves, rectangles) are copied
  exactly, with their stroke widths, through nested drawings (form XObjects). Text is left out.
- A PDF that is a scan holds a picture: the largest picture on the page is traced as a picture is.
- A picture is traced: the dark lines (walls) become filled shapes. Kept are thick strokes (at least 0.6% of the
  picture's longer side) at least 1.5% of it and five times their thickness long, and thin lines at least 15% of it long; letters, numbers and
  specks are left out. The SVG is in the picture's pixels: Room layout asks for the plan's real width.

Only pypdf, Pillow, NumPy and OpenCV, which Studio already has. ValueError says why a file cannot be made into a plan.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger("studio.plan_svg")

PICTURE_EXTS = (".jpg", ".jpeg", ".webp", ".png")
EXTS = PICTURE_EXTS + (".pdf",)
MAX_SIDE = 4000            # a picture is traced at most this many pixels across (larger ones are shrunk first)
MIN_SHAPE = 0.015          # a shape smaller than this share of the picture's longer side is a speck or a letter
MIN_VECTOR_PATHS = 3       # fewer drawn paths than this: the PDF is a scan
THICK, THICK_PX = 0.006, 6  # a wall's stroke is at least this share of the longer side (and this many pixels)
ELONG = 5                   # a wall runs at least this many times its thickness (a letter or a word is shorter)
INK_STEP = 40               # ink is at least this much darker (or lighter) than the sheet, of 255
LONG = 0.15                 # a thin line this long (share of the longer side) is a wall of a plan drawn in thin lines


def to_svg(src: Path, out: Path, page: int = 0) -> dict[str, Any]:
    """Write the plan in src as an SVG at out."""
    src, out = Path(src), Path(out)
    ext = src.suffix.lower()
    if ext not in EXTS:
        raise ValueError("a plan to convert is a JPG, WebP, PNG or PDF file")
    if ext == ".pdf":
        svg, info = _from_pdf(src, page)
    else:
        from PIL import Image
        try:
            with Image.open(src) as im:
                svg, info = _trace(im)
        except OSError as e:
            raise ValueError(f"{src.name} is not a picture Studio can read: {e}") from None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    return info


# ---- a picture -------------------------------------------------------------------------------------------------------

def _trace(im) -> tuple[str, dict[str, Any]]:
    """The dark lines of a picture as filled shapes (holes kept), in the picture's pixels."""
    import cv2
    import numpy as np
    from PIL import Image
    im = im.convert("L")
    k = min(1.0, MAX_SIDE / max(im.size))
    if k < 1.0:
        im = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    g = np.asarray(im, dtype=np.uint8)
    # the sheet is the picture's middle tone; ink is what stands clearly off it (a near-empty page has no ink, where
    # Otsu alone would cut the white in two)
    sheet = float(np.median(g))
    t, _ = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if sheet >= 128:                                                                # dark lines on a light sheet
        ink = np.where(g < min(t, sheet - INK_STEP), 255, 0).astype(np.uint8)
    else:                                                                           # a light drawing on a dark sheet
        ink = np.where(g > max(t, sheet + INK_STEP), 255, 0).astype(np.uint8)
    h, w = g.shape
    least = MIN_SHAPE * max(w, h)
    # keep what is drawn as a wall: thick strokes of some length, or thin lines that run far (a plan drawn in thin
    # lines); letters, numbers and specks are thin and short. A word can be as long as a short wall, not as thick.
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, 3)
    thick = np.zeros(n, np.float32)
    np.maximum.at(thick, labels.ravel(), dist.ravel())
    span = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    wall = max(THICK_PX, THICK * max(w, h)) / 2
    keep_ids = [i for i in range(1, n) if (thick[i] >= wall and span[i] >= max(least, ELONG * 2 * thick[i]))
                or span[i] >= LONG * max(w, h)]
    ink = np.where(np.isin(labels, keep_ids), 255, 0).astype(np.uint8)
    contours, hier = cv2.findContours(ink, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    keep: dict[int, list] = {}                     # outer shape -> its outline and its holes
    for i, c in enumerate(contours):
        parent = int(hier[0][i][3]) if hier is not None else -1
        x, y, cw, ch = cv2.boundingRect(c)
        if parent < 0 and max(cw, ch) >= least:
            keep.setdefault(i, []).insert(0, c)
    for i, c in enumerate(contours):
        parent = int(hier[0][i][3]) if hier is not None else -1
        if parent >= 0 and parent in keep and max(cv2.boundingRect(c)[2:]) >= least / 3:
            keep[parent].append(c)
    paths = []
    for rings in keep.values():
        d = []
        for c in rings:
            pts = cv2.approxPolyDP(c, 1.2, True).reshape(-1, 2)
            if len(pts) >= 3:
                d.append("M" + " L".join(f"{int(px)} {int(py)}" for px, py in pts) + " Z")
        if d:
            paths.append(f'<path d="{" ".join(d)}"/>')
    if not paths:
        raise ValueError("no lines were found in the picture: a plan needs dark lines on a light sheet")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
           f'<g fill="#000" fill-rule="evenodd" stroke="none">\n' + "\n".join(paths) + "\n</g>\n</svg>\n")
    return svg, {"how": "traced", "paths": len(paths), "width": w, "height": h}


# ---- a PDF -----------------------------------------------------------------------------------------------------------

def _mul(a: list[float], b: list[float]) -> list[float]:
    """The PDF matrix a then b ([a b c d e f])."""
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def _pt(m: list[float], x: float, y: float) -> tuple[float, float]:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


_FILL = {"f", "F", "f*", "B", "B*", "b", "b*"}
_STROKE = {"S", "s", "B", "B*", "b", "b*"}
_CLOSE = {"s", "b", "b*"}


def _walk(ops, resources, ctm: list[float], out: list[dict[str, Any]], depth: int = 0) -> None:
    """The page's drawn paths in page space: [{"d", "fill", "stroke", "width"}]."""
    from pypdf.generic import ContentStream
    stack: list[tuple[list[float], float]] = []
    lw = 1.0
    d: list[str] = []
    cur = (0.0, 0.0)
    for operands, op in ops:
        op = op.decode("latin-1") if isinstance(op, bytes) else str(op)
        try:
            n = [float(v) for v in operands] if op in ("cm", "m", "l", "c", "v", "y", "re", "w") else []
        except (TypeError, ValueError):
            continue
        if op == "q":
            stack.append((ctm[:], lw))
        elif op == "Q" and stack:
            ctm, lw = stack.pop()
        elif op == "cm" and len(n) == 6:
            ctm = _mul(n, ctm)
        elif op == "w" and n:
            lw = n[0]
        elif op == "m" and len(n) == 2:
            cur = (n[0], n[1])
            d.append("M%.3f %.3f" % _pt(ctm, *cur))
        elif op == "l" and len(n) == 2:
            cur = (n[0], n[1])
            d.append("L%.3f %.3f" % _pt(ctm, *cur))
        elif op in ("c", "v", "y") and len(n) >= 4:
            if op == "c" and len(n) == 6:
                p1, p2, p3 = (n[0], n[1]), (n[2], n[3]), (n[4], n[5])
            elif op == "v":
                p1, p2, p3 = cur, (n[0], n[1]), (n[2], n[3])
            else:
                p1, p2, p3 = (n[0], n[1]), (n[2], n[3]), (n[2], n[3])
            cur = p3
            d.append("C%.3f %.3f %.3f %.3f %.3f %.3f" % (*_pt(ctm, *p1), *_pt(ctm, *p2), *_pt(ctm, *p3)))
        elif op == "re" and len(n) == 4:
            x, y, rw, rh = n
            c = [_pt(ctm, x, y), _pt(ctm, x + rw, y), _pt(ctm, x + rw, y + rh), _pt(ctm, x, y + rh)]
            d.append("M%.3f %.3f L%.3f %.3f L%.3f %.3f L%.3f %.3f Z" % tuple(v for p in c for v in p))
        elif op == "h":
            d.append("Z")
        elif op in _FILL or op in _STROKE or op == "n":
            if d and op != "n":
                if op in _CLOSE:
                    d.append("Z")
                scale = (abs(ctm[0] * ctm[3] - ctm[1] * ctm[2])) ** 0.5 or 1.0
                out.append({"d": " ".join(d), "fill": op in _FILL, "stroke": op in _STROKE, "width": max(lw * scale, 0.1),
                            "evenodd": op.endswith("*")})
            d = []
        elif op == "Do" and operands and depth < 4 and resources is not None:
            xo = (resources.get("/XObject") or {})
            x = xo.get(operands[0]) if hasattr(xo, "get") else None
            x = x.get_object() if x is not None else None
            if x is not None and x.get("/Subtype") == "/Form":
                fm = [float(v) for v in x.get("/Matrix", [1, 0, 0, 1, 0, 0])]
                sub = ContentStream(x, None)
                _walk(sub.operations, x.get("/Resources") or resources, _mul(fm, ctm), out, depth + 1)


def _images(page) -> list:
    try:
        return list(page.images)
    except Exception as e:                           # noqa: BLE001  (a broken image entry: no picture to trace)
        log.info("plan_svg: the PDF's pictures could not be read: %s", e)
        return []


def _from_pdf(src: Path, page: int) -> tuple[str, dict[str, Any]]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    from pypdf.generic import ContentStream
    try:
        reader = PdfReader(str(src))
        if reader.is_encrypted:
            raise ValueError("the PDF is locked with a password")
        if not 0 <= page < len(reader.pages):
            raise ValueError(f"the PDF has {len(reader.pages)} page(s); page {page + 1} is not one of them")
        pg = reader.pages[page]
        box = [float(v) for v in pg.mediabox]
        content = pg.get_contents()
        ops = ContentStream(content, reader).operations if content is not None else []
        paths: list[dict[str, Any]] = []
        _walk(ops, pg.get("/Resources"), [1, 0, 0, 1, 0, 0], paths)
    except PyPdfError as e:
        raise ValueError(f"{src.name} is not a PDF Studio can read: {e}") from None
    if len(paths) >= MIN_VECTOR_PATHS:
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        body = []
        for p in paths:
            fill = "#000" if p["fill"] else "none"
            stroke = f' stroke="#000" stroke-width="{p["width"]:.3f}"' if p["stroke"] else ""
            rule = ' fill-rule="evenodd"' if p["evenodd"] else ""
            body.append(f'<path d="{p["d"]}" fill="{fill}"{stroke}{rule}/>')
        # PDF y runs up, SVG's down: one flip for the whole drawing
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}" height="{h:.2f}" viewBox="0 0 {w:.3f} {h:.3f}">\n'
               f'<g transform="matrix(1 0 0 -1 {-x0:.3f} {y1:.3f})" stroke-linecap="square">\n' + "\n".join(body) + "\n</g>\n</svg>\n")
        return svg, {"how": "vector", "paths": len(paths), "width": round(w, 2), "height": round(h, 2)}
    imgs = _images(pg)
    if not imgs:
        raise ValueError("the PDF page has no drawing and no picture to make a plan from")
    from PIL import Image
    biggest = max(imgs, key=lambda i: len(i.data or b""))
    try:
        with Image.open(io.BytesIO(biggest.data)) as im:
            return _trace(im)
    except OSError as e:
        raise ValueError(f"the picture in the PDF cannot be read: {e}") from None
