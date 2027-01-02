"""The size guide: how big a character is in a set's picture, and the set's picture with the shot's cast in it at that size.

The image model was given the empty room and each character on a plain sheet, and nothing said how big one is beside the
other: a boy of 1.07 m came out as tall as the fireplace in one shot and doll-sized in the next (2026-12-27). The 3D
layout (shot_layout.py) knows the characters' heights but not the room's furniture.

- The scale of a picture. The user marks things of known height standing on the floor (a door, a chair): where each
  touches the floor and where it ends. For a level camera a thing of height H whose foot is at y (0 top .. 1 bottom) is
  H * (y - horizon) / camera_height tall in the picture. Two marks at different depths give both numbers; one mark is
  read with the camera CAMERA_M above the floor.
- The guide. The Step 12 cut-outs of the shot's cast are put into the set's picture, each with its feet on its spot and
  at its true height. It goes to the image model in the place of the empty set, so it costs no extra picture.
- The spots. The set has a strip of free floor (two points) and the shot's cast is spread along it; the user can move each
  one on the shot's card (shot["size_spots"]).

Marks are kept with the view of the set they were made on (sets_views.json: view["scale"]), with a fingerprint of the
picture: a new picture of the set needs new marks.
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

from .api import Request, route
from .common import SETS_VIEWS_LOCK, PlanError

log = logging.getLogger("studio.size_guide")

CAMERA_M = 1.5                      # a room is usually photographed from about here
SEATED = 0.62                       # a person sitting on the floor or a low seat reaches this share of their height
LYING = 0.35                        # a person lying down (the size guide page's figures, shot_layout)
# the share of the standing picture left when the pose has no picture of its own (shot_setup.POSE_HEIGHT); a figure's own
# "keep" wins (an animal lying on its belly keeps more of itself than a person does)
POSE_KEEP = {"sit": SEATED, "lie": LYING, "lie_side": 0.25, "lie_back": 0.15, "lie_front": 0.15, "bend": 0.75, "crouch": 0.6,
             "head_down": 0.8}
FLOOR = [[0.4, 0.88], [0.6, 0.88]]        # the free floor when none is marked
GUIDE_DIR = ("assets", "previs", "size_guides")
# how much of the picture's height the main figure fills in the closer shots; the wide ones keep the whole set
_CLOSER = {"FS": 0.85, "MLS": 0.95, "MWS": 0.95, "MS": 1.15, "TWOSHOT": 0.9, "TWO": 0.9, "2S": 0.9}
_NO_GUIDE = {"CU", "ECU", "BCU", "MCU", "INSERT", "OTS", "POV"}      # the room is out of focus, or seen past somebody
_MIN_CROP = 0.42                    # less of the set's picture than this is too coarse to draw from


def solve(marks: list[dict[str, Any]]) -> dict[str, float] | None:
    """{"horizon", "camera_m"} of a picture from its marks [{"foot", "top", "height_m"}] (foot and top as shares of the
    picture's height, from the top). None without a usable mark; ValueError says which marks do not go together."""
    rows = []
    for m in marks or []:
        try:
            foot, top, h = float(m["foot"]), float(m["top"]), float(m["height_m"])
        except (KeyError, TypeError, ValueError):
            continue
        if foot - top > 0.01 and 0.05 <= h <= 30:
            rows.append((foot, (foot - top) / h))             # (where it stands, picture share of one metre there)
    if not rows:
        return None
    n = len(rows)
    mean_y, mean_s = sum(y for y, _ in rows) / n, sum(s for _, s in rows) / n
    spread = sum((y - mean_y) ** 2 for y, _ in rows)
    if n == 1 or spread < 0.0009:                             # one mark, or all at one depth: the usual camera height
        return {"horizon": round(mean_y - mean_s * CAMERA_M, 4), "camera_m": CAMERA_M}
    slope = sum((y - mean_y) * (s - mean_s) for y, s in rows) / spread           # metres-to-share grows with y
    if slope <= 0:
        raise ValueError("The nearer thing (lower in the picture) has to come out bigger for its height. Check the heights "
                         "and the marks: each starts where the thing touches the floor.")
    return {"horizon": round(mean_y - mean_s / slope, 4), "camera_m": round(1 / slope, 4)}


def share(scale: dict[str, float], foot: float, height_m: float) -> float:
    """How tall, as a share of the picture's height, something of height_m is with its foot at `foot`."""
    return max(0.0, height_m * (foot - scale["horizon"]) / scale["camera_m"])


def digest(png: Path) -> str:
    return hashlib.sha256(png.read_bytes()).hexdigest()[:16]


def compose(plate: Path, figures: list[dict[str, Any]], scale: dict[str, float], out: Path, *, fill: float = 0.0) -> dict[str, Any]:
    """The set's picture with the figures in it, saved to `out`. `figures`: [{"name", "picture", "height_m", "x", "y",
    "pose": "stand" | one of POSE_KEEP}], x and y where it touches the floor (shares); with "share" (its standing height as a
    share of the picture's height, from a 3D camera: shot_setup.py) the scale is not needed. `fill`: how much of the frame's height the
    first figure fills (0: the whole set's picture). Returns {"box": the part of the plate used, "figures": [...]}."""
    from PIL import Image, ImageDraw, ImageFilter

    import size_scale
    base = Image.open(plate).convert("RGB")
    w, h = base.size
    placed = []
    for f in sorted(figures, key=lambda f: f["y"]):            # the far ones first
        with Image.open(f["picture"]) as im:                  # a cut-out already, or a picture on its plain backdrop
            cut = im.copy() if im.mode == "RGBA" else size_scale.cutout(Path(f["picture"]))
        if cut is None:
            continue
        full = float(f["share"]) * h if f.get("share") else share(scale, f["y"], f["height_m"]) * h
        if full < 6:
            continue
        cut = cut.resize((max(1, round(cut.width * full / cut.height)), max(1, round(full))), Image.LANCZOS)
        if f.get("pose") in POSE_KEEP:                         # what is left above the floor: the head keeps its true size
            keep = float(f.get("keep") or POSE_KEEP[f["pose"]])
            cut = cut.crop((0, 0, cut.width, max(1, round(cut.height * keep))))
        x, y = round(f["x"] * w - cut.width / 2), round(f["y"] * h - cut.height)
        shade = Image.new("L", base.size, 0)
        ry = max(2, round(cut.width * 0.11))
        ImageDraw.Draw(shade).ellipse((x, f["y"] * h - ry, x + cut.width, f["y"] * h + ry), fill=110)
        base.paste((20, 16, 14), (0, 0), shade.filter(ImageFilter.GaussianBlur(max(1, ry / 2))))
        base.paste(cut, (x, y), cut)
        placed.append({"name": f["name"], "height_m": f["height_m"], "box": [x / w, y / h, (x + cut.width) / w, f["y"]]})
    box = (0.0, 0.0, 1.0, 1.0)
    if fill and placed:
        first = next((p for p in placed if p["name"] == figures[0]["name"]), placed[-1])
        tall = first["box"][3] - first["box"][1]
        x0, x1 = min(p["box"][0] for p in placed), max(p["box"][2] for p in placed)      # nobody is left out of the frame
        y0, y1 = min(p["box"][1] for p in placed), max(p["box"][3] for p in placed)
        part = min(1.0, max(_MIN_CROP, tall / fill, x1 - x0 + 0.04, (y1 - y0) * 1.1 if len(placed) > 1 else 0.0))
        cx = (first["box"][0] + first["box"][2]) / 2 if len(placed) == 1 else (x0 + x1) / 2
        top = min(first["box"][1], y0) - part * 0.08                    # a little air over the head
        left = min(max(0.0, cx - part / 2), 1 - part)
        top = min(max(0.0, top), 1 - part)
        box = (left, top, left + part, top + part)
        base = base.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h))).resize((w, h), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.save(out)
    return {"box": [round(b, 4) for b in box], "figures": placed}


# ------------------------------------------------------------------------------------------------- the marks of a set
def _picture(pd: Path, name: str, view: dict[str, Any]) -> Path | None:
    """The finished picture of a set's view."""
    from . import routes_post
    rel = str(view.get("converted_image") or "")
    if not rel and view.get("id") == "main":
        rel = f"assets/sets/{routes_post._safe_set_slug(name)}.png"
    p = pd / rel if rel else None
    return p if p is not None and p.is_file() and p.stat().st_size > 100 else None


def state(png: Path, view: dict[str, Any]) -> str:
    """"ok" when the view has marks for this picture, "older" when they were made on an earlier one, else ""."""
    sc = view.get("scale")
    return "" if not isinstance(sc, dict) else "ok" if sc.get("digest") == digest(png) else "older"


def scale_of(pd: Path, plate: Path) -> dict[str, Any] | None:
    """{"horizon", "camera_m", "floor"} of a set's picture, or None when it has no marks. Found by the picture itself: a
    pinned baseline is a copy of the view it was made from."""
    from . import routes_post
    want = ""
    for rec in routes_post._load_sets_views_doc(pd)["sets"].values():
        for v in (rec.get("views") or []) if isinstance(rec, dict) else []:
            sc = v.get("scale") if isinstance(v, dict) else None
            if not isinstance(sc, dict):
                continue
            want = want or digest(plate)
            if sc.get("digest") == want:
                try:
                    got = solve(sc.get("marks") or [])
                except ValueError:
                    got = None
                return {**got, "floor": sc.get("floor") or FLOOR} if got else None
    return None


def heights(pd: Path) -> dict[str, dict[str, Any]]:
    """{NAME (lower case): {"m", "stated", "animal"}} of the cast: the height written on the Step 11 card, else the Step 08
    size, else the usual one for what the character is (stated: False)."""
    import item_sizes
    from local_runners import blender_runner as br
    out = {}
    for s in br.cast_specs(pd)[0]:
        said = s["height_m"] if s.get("stated") else 0
        sized = float(item_sizes.size_of(pd, s["name"]).get("h") or 0)
        out[s["name"].lower()] = {"m": float(said or sized or s["height_m"]), "stated": bool(said or sized),
                                  "animal": s.get("kind") in ("dog", "quadruped")}
    return out


def words(m: float) -> str:
    """1.067 -> "3 feet 6 inches"; 0.152 -> "6 inches"."""
    inches = max(1, round(m / 0.0254))
    ft, i = divmod(inches, 12)
    part = [f"{ft} {'foot' if ft == 1 else 'feet'}"] if ft else []
    return " ".join(part + ([f"{i} {'inch' if i == 1 else 'inches'}"] if i or not ft else []))


def _cut(pd: Path, png: Path) -> Path | None:
    """The figure of a picture without its backdrop, kept beside the guides."""
    import size_scale
    out = pd.joinpath(*GUIDE_DIR, "cuts") / f"{digest(png)}.png"
    if not out.is_file():
        try:
            cut = size_scale.cutout(png)
        except (OSError, ValueError):
            cut = None
        if cut is None:
            return None
        out.parent.mkdir(parents=True, exist_ok=True)
        cut.save(out)
    return out


# ------------------------------------------------------------------------------------------------- a shot's guide
def figures_for(pd: Path, plan: dict[str, Any], scale: dict[str, Any], plate: Path) -> list[dict[str, Any]]:
    """Who and what is put in the set's picture for a shot: its cast, then its props, that have a picture. The first is the
    one the shot is framed on. Places: the user's own for this picture, else spread along the set's free floor."""
    from PIL import Image

    import size_scale

    from . import shot_layout
    sh = plan.get("shot") or {}
    tall = heights(pd)
    laid = {str(i.get("name") or "").lower(): i for i in shot_layout.layout_spec(pd, plan)["items"]}
    figs: list[dict[str, Any]] = []
    for r in plan.get("roles") or []:
        name, png = str(r.get("name") or ""), Path(str(r.get("path") or ""))
        if r.get("role") not in ("character", "prop") or not png.is_file():
            continue
        if r["role"] == "character" and r.get("view") == "reference":       # a sheet or a photo: use the front view
            png = size_scale.front_picture(pd / "assets" / "turnarounds", name) or png
        info = tall.get(name.lower()) if r["role"] == "character" else None
        lay = laid.get(name.lower()) or {}
        size = shot_layout.prop_size(name, "") if r["role"] == "prop" else None
        m = float((info or {}).get("m") or (size[0] if size else 0) or lay.get("height_m") or 0)
        cut = _cut(pd, png) if m else None
        if cut is None:
            continue
        with Image.open(cut) as im:
            aspect = im.width / im.height
        animal = bool((info or {}).get("animal"))
        figs.append({"name": name, "role": r["role"], "cut_path": cut, "aspect": aspect, "height_m": m, "animal": animal,
                     "stands_m": m * size_scale.HEAD_ABOVE_SHOULDER if animal else m,
                     "stated": bool((info or {}).get("stated")) or r["role"] == "prop",
                     "pose": "stand" if animal or r["role"] == "prop" else str(lay.get("pose") or "stand"),
                     "sx": float(lay.get("sx") or 0.0)})
    if not figs:
        return []
    a, b = scale["floor"]
    order = sorted(figs, key=lambda f: f["sx"])                # along the free floor, in the shot's left to right order
    with Image.open(plate) as im:
        flat = im.height / im.width
    for i, f in enumerate(order):
        k = (i + 0.5) / len(order)
        f["x"], f["y"] = a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        f["w"] = share(scale, f["y"], f["stands_m"]) * f["aspect"] * flat
    need = sum(f["w"] for f in order)
    if len(order) > 1 and need > abs(b[0] - a[0]):             # wider than the free floor: side by side, not behind each other
        x = min(max(0.0, (a[0] + b[0] - need) / 2), max(0.0, 1 - need))
        for f in order if b[0] >= a[0] else order[::-1]:
            f["x"], x = x + f["w"] / 2, x + f["w"]
    own = sh.get("size_spots") if isinstance(sh.get("size_spots"), dict) else {}
    at = own.get("at") if own.get("pic") == digest(plate) else {}
    for f in figs:
        if (at or {}).get(f["name"]):
            f["x"], f["y"] = at[f["name"]]
        f["x"], f["y"] = min(0.98, max(0.02, f["x"])), min(1.0, max(0.0, f["y"]))
    return figs


def for_shot(pd: Path, plan: dict[str, Any]) -> dict[str, Any]:
    """What the shot's guide is made of: {"plate", "scale", "figures", "fill"}; or {"why": what is missing}."""
    size = re.sub(r"[^A-Z]", "", str((plan.get("shot") or {}).get("type") or "").upper())
    room = next((r for r in plan.get("roles") or [] if r.get("role") == "set"), None)
    if room is None:
        return {"why": "This shot's set has no picture."}
    plate = Path(str(room["path"]))
    out: dict[str, Any] = {"plate": plate, "scale": None, "figures": [], "fill": _CLOSER.get(size, 0.0), "why": ""}
    if not plan.get("cast"):
        return {**out, "why": "Nobody is in this shot."}
    if size in _NO_GUIDE:
        return {**out, "why": "Close-ups and over-the-shoulder shots do not use the size guide: the room is behind the characters."}
    scale = scale_of(pd, plate)
    if scale is None:
        return {**out, "why": "This set picture has no scale yet. In Step 13, click Set scale on it."}
    figs = figures_for(pd, plan, scale, plate)
    if not any(f["role"] == "character" for f in figs):
        return {**out, "scale": scale, "why": "The characters of this shot have no Step 12 picture."}
    return {**out, "scale": scale, "figures": figs}


def is_off(plan: dict[str, Any]) -> bool:
    """The user turned the guide off for this shot."""
    spots = (plan.get("shot") or {}).get("size_spots")
    return isinstance(spots, dict) and spots.get("off") is True


def make(pd: Path, plan: dict[str, Any], shot_id: str) -> dict[str, Any] | None:
    """The shot's guide picture: {"path", "figures": [{"name", "height_m", "part": share of the frame's height}]}, or None."""
    if is_off(plan):
        return None
    got = for_shot(pd, plan)
    if got.get("why"):
        return None
    out = pd.joinpath(*GUIDE_DIR) / f"{shot_id}.png"
    done = compose(got["plate"], [{**f, "picture": f["cut_path"], "height_m": f["stands_m"]} for f in got["figures"]],
                   got["scale"], out, fill=got["fill"])
    if not done["figures"]:
        return None
    part = done["box"][3] - done["box"][1]
    real = {f["name"]: f for f in got["figures"]}
    return {"path": out, "figures": [{"name": f["name"], "role": real[f["name"]]["role"], "height_m": real[f["name"]]["height_m"],
                                      "animal": real[f["name"]]["animal"],
                                      "pose": real[f["name"]]["pose"], "part": min(1.0, (f["box"][3] - f["box"][1]) / part)}
                                     for f in done["figures"]]}


def _part_words(p: float) -> str:
    steps = [(0.11, "a tenth"), (0.17, "a seventh"), (0.22, "a fifth"), (0.29, "a quarter"), (0.41, "a third"), (0.58, "half"),
             (0.71, "two thirds"), (0.87, "three quarters")]
    return next((w for lim, w in steps if p < lim), "almost all")


def apply(sent: str, refs: list[Path], roles: list[dict[str, Any]], guide: dict[str, Any], place: str) -> tuple[str, list[Path]]:
    """The prompt and pictures with the guide as image 1, in the place of the empty set. As the second or third picture it
    was followed loosely (a boy a fifth too big); as the first, with "redraw image 1", the size and the spot were kept
    (FLUX.2 Klein 9B, 2026-12-27)."""
    room = next(r for r in roles if r.get("role") == "set")
    at = int(room["image"])

    def moved(m: re.Match[str]) -> str:
        n = int(m.group(2))
        return f"{m.group(1)} {1 if n == at else (n + 1 if n < at else n)}"
    text = sent.replace(str(room.get("label") or "\0"), "").strip()
    text = re.sub(r"(?i)\b(image)\s+(\d+)\b", moved, text)
    people = [f for f in guide["figures"] if f["role"] == "character"]
    who = " and ".join(f["name"] for f in [*people, *(f for f in guide["figures"] if f["role"] != "character")])
    sizes = "; ".join(f"{f['name']} is {words(f['height_m'])} tall" + (" at the shoulder" if f.get("animal") else "")
                      + f" and takes up about {_part_words(f['part'])} of the picture's height" for f in people)
    lead = (f"Image 1 is this shot's finished framing: the {place.lower()} with {who} already in it at true size. Redraw image 1 "
            f"with the same camera, the same room and furniture, and {who} on the same spot at the same size: {sizes}. Only the "
            "pose, the expression and the light follow the words below.")
    return f"{lead} {text}", [Path(guide["path"]), *(p for i, p in enumerate(refs, 1) if i != at)]


# ------------------------------------------------------------------------------------------------- the page
def _view(pd: Path, name: str, vid: str) -> tuple[dict[str, Any], Path]:
    from . import set_views
    view = {"id": vid, **set_views._view(pd, name, vid)}
    png = _picture(pd, name, view)
    if png is None:
        raise PlanError("This view has no finished picture yet.")
    return view, png


def _url(slug: str, pd: Path, p: Path) -> str:
    import step_layout
    return f"/file/{slug}/{step_layout.rel_old(Path(str(pd)), Path(p).relative_to(Path(str(pd))).as_posix())}"


def _shown(slug: str, pd: Path, f: dict[str, Any]) -> dict[str, Any]:
    return {"name": f["name"], "role": f["role"], "url": _url(slug, pd, f["cut_path"]), "aspect": round(f["aspect"], 4),
            "stands_m": round(f["stands_m"], 4), "height": words(f["height_m"]), "stated": f["stated"], "pose": f["pose"],
            "x": round(f["x"], 4), "y": round(f["y"], 4)}


@route("POST", "/api/v2_set_scale")
def _set_scale(r: Request) -> dict[str, Any]:
    """Step 13: the marks of known height on a set's picture. With "marks" they are saved ([] takes them away); without,
    the ones there are read. Body: project, name, view_id, marks [{"x", "foot", "top", "height_m", "label"}], floor [[x, y], [x, y]]."""
    from . import routes_post
    slug, name = str(r.body.get("project") or "").strip(), str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = routes_post.pdir(slug, "book")
    vid = routes_post._safe_view_id(str(r.body.get("view_id") or "main"))
    view, png = _view(pd, name, vid)
    now = digest(png)
    if r.body.get("marks") is not None:
        try:
            marks = [{"label": str(m.get("label") or "")[:60], "x": float(m["x"]), "foot": float(m["foot"]), "top": float(m["top"]),
                      "height_m": float(m["height_m"])} for m in r.body["marks"]]
            floor = [[min(1.0, max(0.0, float(v))) for v in xy] for xy in r.body.get("floor") or FLOOR]
            if [len(xy) for xy in floor] != [2, 2]:
                raise ValueError("floor")
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise PlanError("Each mark needs its top, its foot on the floor and a height.") from e
        got = None
        if marks:
            try:
                got = solve(marks)
            except ValueError as e:
                raise PlanError(str(e)) from e
            if got is None:
                raise PlanError("Put the top of each mark above its foot, and give its height.")
            if min(xy[1] for xy in floor) <= got["horizon"] + 0.02:
                raise PlanError("The free floor is above eye level: put both ends on the floor.")
        with SETS_VIEWS_LOCK:
            doc = routes_post._load_sets_views_doc(pd)
            _srec, v = routes_post._ensure_set_view_entry(doc, name, vid)
            v.pop("scale", None)
            if marks:
                v["scale"] = {"marks": marks, "floor": floor, "digest": now}
            view = {**v}
            routes_post._save_sets_views_doc(pd, doc)
    sc = view.get("scale") if isinstance(view.get("scale"), dict) else {}
    return {"status": "ok", "image_url": _url(slug, pd, png), "marks": sc.get("marks") or [], "floor": sc.get("floor") or FLOOR,
            "older_picture": bool(sc) and sc.get("digest") != now,
            "cast": [{"name": n.upper(), "m": round(h["m"], 3), "height": words(h["m"])} for n, h in heights(pd).items()]}


def _scale_at(pd: Path, plate: Path, set_name: str = "") -> dict[str, str] | None:
    """The set and view whose picture `plate` is ({"name", "view", "label"}), where its scale marks are kept: a set's listed
    view, else the main picture of the shot's set (`set_name`, as Set scale finds it with no record); None when it is
    neither (a picture only on disk)."""
    from . import routes_post, set_views
    want = Path(plate).resolve()
    for key, rec in routes_post._load_sets_views_doc(pd)["sets"].items():
        if not isinstance(rec, dict):
            continue
        name = str(rec.get("name") or key)
        for v in rec.get("views") or []:
            rel = str(v.get("converted_image") or "") if isinstance(v, dict) else ""
            if rel and (pd / rel).resolve() == want:
                return {"name": name, "view": str(v.get("id") or set_views.MAIN), "label": str(v.get("label") or v.get("id") or "")}
        main = set_views.main_picture(pd, name)
        if main is not None and main.resolve() == want:
            return {"name": name, "view": set_views.MAIN, "label": "Main view"}
    main = set_views.main_picture(pd, set_name) if set_name else None
    if main is not None and main.resolve() == want:
        return {"name": set_name, "view": set_views.MAIN, "label": "Main view"}
    return None


@route("POST", "/api/v2_size_guide")
def _size_guide(r: Request) -> dict[str, Any]:
    """Step 18: what a shot's size guide shows, for the page to draw and drag. Nothing is saved."""
    from . import routes_post, shot_compiler
    slug, sid = str(r.body.get("project") or "").strip(), str(r.body.get("shot_id") or "").strip()
    if not slug or not sid:
        raise PlanError("project and shot are required")
    pd = routes_post.pdir(slug, "book")
    plan = shot_compiler.plan_shot(pd, slug, sid)
    if plan is None:
        raise PlanError(f"{sid} is not in the shot list")
    got = for_shot(pd, plan)
    why = got.get("why") or ("" if routes_post._size_guide_model_ok(pd, sid) else
                             "FLUX.2 Klein 4B does not follow the size guide. Choose FLUX.2 Klein 9B at the top of Step 18.")
    plate = got.get("plate")
    # a picture with no scale yet: which set and view it is, so the page can open Set scale on it right there
    scale_at = _scale_at(pd, plate, str(plan.get("set") or "")) if plate and got.get("plate") and got.get("scale") is None and "no scale" in why else None
    return {"status": "ok", "why": why, "scale_at": scale_at, "image_url": _url(slug, pd, plate) if plate else "",
            "pic": digest(plate) if plate else "", "scale": got.get("scale"), "closer": bool(got.get("fill")), "off": is_off(plan),
            "figures": [_shown(slug, pd, f) for f in got.get("figures") or []]}
