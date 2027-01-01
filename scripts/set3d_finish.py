"""A built 3D set matched to the set's picture, and its views drawn in that picture's look (Step 13's Room layout).

Camera fit: the user clicks at least four points of the set whose places are known (the room's corners, the
corners of its doors, windows and furniture) on the set's picture (assets/sets/<set>.png); the
camera that sees those corners there is solved (OpenCV, the lens found with it), kept in fit.json beside layout.json
and checked by drawing the 3D room's edges over the picture (fit_check.png).

The finishing pass: Blender renders each camera place of the room (set3d.angles, and three moves from the fitted
camera) as guides: its edges (lines) and its depth. Qwen-Image-Edit (ComfyUI) draws each view from them with the set's
picture as the look: the room's shape comes from the guides, its materials, colours and light from the picture.
In an open-plan room (set3d.space) a view takes the picture of the set whose area it looks at, so looking from the
kitchen into the living room shows the living room as its own picture has it.
The views are listed on the set's Step 13 card (sets_views.json, "blender_<key>"): the grey render as the view's
reference, the drawn picture as its finished picture, which Step 18 uses.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

import set3d

FIT = "fit.json"
GUIDE_W = 1344                         # the guides' width; Qwen draws at about one megapixel
# the room's eight corners: (words on the page, x of w/2, y of d/2, z of h). Left and right as seen from the front wall.
CORNERS: dict[str, tuple[str, int, int, int]] = {
    "back_left_floor": ("Room: back wall, left corner, at the floor", -1, 1, 0),
    "back_right_floor": ("Room: back wall, right corner, at the floor", 1, 1, 0),
    "back_right_ceiling": ("Room: back wall, right corner, at the ceiling", 1, 1, 1),
    "back_left_ceiling": ("Room: back wall, left corner, at the ceiling", -1, 1, 1),
    "front_left_floor": ("Room: front wall, left corner, at the floor", -1, -1, 0),
    "front_right_floor": ("Room: front wall, right corner, at the floor", 1, -1, 0),
    "front_right_ceiling": ("Room: front wall, right corner, at the ceiling", 1, -1, 1),
    "front_left_ceiling": ("Room: front wall, left corner, at the ceiling", -1, -1, 1),
}
MIN_POINTS = 4
MAX_ERROR = 0.02                       # the corners seen off their clicks by more than 2% of the picture's width: refused
# camera moves from the fitted camera: (label, turn round what it looks at in degrees, counter-clockwise seen from
# above: a negative turn moves it to its left; how far it moves towards what it looks at)
FIT_MOVES: dict[str, tuple[str, float, float]] = {
    "fit_left": ("Picture camera, 45° left", -45.0, 0.0),
    "fit_right": ("Picture camera, 45° right", 45.0, 0.0),
    "fit_closer": ("Picture camera, closer", 0.0, 0.4),
}
PROMPT = ("Draw a finished photograph of the place in image 3, seen exactly as image 1 (an edge map) and image 2 (a depth "
          "map) lay it out: the same camera, the same lines where the walls meet the floor and the ceiling, and every piece "
          "of furniture, counter, cabinet, door and window exactly where and as big as images 1 and 2 show them. Take the "
          "materials, colours, furniture style, decoration, lamps and the light and time of day from image 3. Image 3 may show "
          "another side of the place: draw only what images 1 and 2 show. Where they show a plain wall, draw a plain wall in "
          "image 3's wall finish, without cabinets, counters, shelves or appliances on it. No people. "
          "A real photograph: no drawn lines, no grey boxes, no text.")


# ---- camera fit ------------------------------------------------------------------------------------------------------

def corner_xyz(room: dict[str, float], key: str) -> tuple[float, float, float]:
    _w, sx, sy, sz = CORNERS[key]
    return (sx * room["w"] / 2, sy * room["d"] / 2, sz * room["h"])


def points(pd: Path, name: str) -> dict[str, tuple[str, tuple[float, float, float]]]:
    """Every point of the set whose place is known exactly, to click on the picture: the room's corners, the corners
    of each door and window, and the top corners (and the front ones at the floor) of each piece of furniture.
    key: (words on the page, x, y, z in metres)."""
    lay = set3d.room_of(pd, name)                   # an area of an open-plan room: the points of the whole room
    room = lay.get("room") or {}
    if not set3d.has_build(pd, name):
        return {}
    out = {k: (v[0], corner_xyz(room, k)) for k, v in CORNERS.items()}
    walls = {"back": "back wall", "front": "front wall", "left": "left wall", "right": "right wall"}
    for i, o in enumerate(lay.get("openings") or [], 1):
        org, (dx, dy), _n = set3d._WALL_AXES[o["wall"]][0](room["w"], room["d"]), *set3d._WALL_AXES[o["wall"]][1:]
        what = f"{o['kind'].capitalize()} {i} on the {walls[o['wall']]}"
        for edge, u in (("left", o["from_left"]), ("right", o["from_left"] + o["width"])):
            for level, z in (("bottom", o["sill"]), ("top", o["sill"] + o["height"])):
                if level == "bottom" and o["sill"] <= 1e-6 and o["kind"] != "window":
                    level = "floor"
                out[f"op{i}_{level}_{edge}"] = (f"{what}: {level} {edge} corner (facing that wall)",
                                               (org[0] + dx * u, org[1] + dy * u, z))
    for i, b in enumerate(set3d.boxes(pd, lay), 1):
        if not b.get("item"):
            continue
        sx, sy = (b["size"][0], b["size"][1]) if b["turn"] % 180 == 0 else (b["size"][1], b["size"][0])
        cx, cy = b["at"][0], b["at"][1]
        bottom = b["at"][2] - b["size"][2] / 2                       # above the floor: a wall cabinet, a lamp
        top = bottom + b["size"][2]
        low = "floor" if bottom < 1e-6 else "bottom"
        for fb, y in (("back", cy + sy / 2), ("front", cy - sy / 2)):
            for lr, x in (("left", cx - sx / 2), ("right", cx + sx / 2)):
                out[f"it{i}_top_{fb}_{lr}"] = (f"{b['name']}: top, {fb}-{lr} corner", (x, y, top))
                if fb == "front":
                    out[f"it{i}_{low}_{fb}_{lr}"] = (f"{b['name']}: {low}, {fb}-{lr} corner", (x, y, bottom))
    return {k: (w, tuple(round(float(c), 5) for c in xyz)) for k, (w, xyz) in out.items()}


def _pose(obj: np.ndarray, img: np.ndarray, f: float, size: tuple[int, int]):
    import cv2
    k = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1]], float)
    ok, rvec, tvec = cv2.solvePnP(obj, img, k, None, flags=cv2.SOLVEPNP_SQPNP)
    if not ok:
        return None
    ok, rvec, tvec = cv2.solvePnP(obj, img, k, None, rvec, tvec, useExtrinsicGuess=True, flags=cv2.SOLVEPNP_ITERATIVE)
    r = cv2.Rodrigues(rvec)[0]
    if np.any((obj @ r.T + tvec.reshape(1, 3))[:, 2] <= 0.05):       # a corner behind the camera: not this lens
        return None
    proj = cv2.projectPoints(obj, rvec, tvec, k, None)[0].reshape(-1, 2)
    return float(np.sqrt(np.mean(np.sum((proj - img) ** 2, axis=1)))), r, tvec.reshape(3)


def solve(known: dict[str, tuple[str, tuple[float, float, float]]], clicks: list[dict[str, Any]], size: tuple[int, int],
          room: dict[str, float]) -> dict[str, Any]:
    """The camera that sees the clicked points where they were clicked. clicks: [{corner, x, y}] (corner: a key of
    `known`, from points()), x and y as parts of the picture's width and height (0 to 1). ValueError when the clicks
    cannot be one camera in this set."""
    seen = {}
    for p in clicks:
        if p.get("corner") not in known:
            raise ValueError(f"the point {p.get('corner')!r} is not in this set's layout any more: click it again")
        x, y = float(p["x"]), float(p["y"])
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("a click is outside the picture")
        seen[p["corner"]] = (x * size[0], y * size[1])
    if len(seen) < MIN_POINTS:
        raise ValueError(f"click at least {MIN_POINTS} different points on the picture ({len(seen)} so far)")
    obj = np.array([known[k][1] for k in seen], float)
    img = np.array(list(seen.values()), float)
    if np.linalg.matrix_rank(obj - obj.mean(axis=0), tol=1e-6) < 2:
        raise ValueError("the points clicked are all on one line: click points that are not in a row")
    best = None
    for f in np.geomspace(0.25 * size[0], 8.0 * size[0], 160):     # the lens: from very wide to long
        got = _pose(obj, img, f, size)
        if got and (best is None or got[0] < best[0]):
            best = (got[0], f, got[1], got[2])
    if best is None:
        raise ValueError("no camera sees those points there: check which point each click is")
    lo, hi = best[1] / 1.05, best[1] * 1.05                          # the lens found more exactly
    for _ in range(40):
        a, b = lo + (hi - lo) * 0.382, lo + (hi - lo) * 0.618
        ga, gb = _pose(obj, img, a, size), _pose(obj, img, b, size)
        if ga is None or (gb is not None and gb[0] < ga[0]):
            lo = a
        else:
            hi = b
    f = (lo + hi) / 2
    got = _pose(obj, img, f, size) or (best[0], best[2], best[3])
    err, r, t = got
    if err > MAX_ERROR * size[0]:
        raise ValueError(f"the clicks are {err / size[0] * 100:.1f}% of the picture off any camera in a room "
                         f"{room['w']} x {room['d']} x {room['h']} m: check which point each click is, and the sizes in the layout")
    pos = (-r.T @ t).tolist()
    rot = (r.T @ np.diag([1.0, -1.0, -1.0])).tolist()       # OpenCV's camera (y down, looking +z) as Blender's (-z, y up)
    return {"pos": [round(v, 5) for v in pos], "rot_matrix": [[round(v, 6) for v in row] for row in rot],
            "lens": round(float(f) / size[0] * 36.0, 3), "error_px": round(float(err), 2)}


def picture(pd: Path, name: str) -> Path | None:
    from studio_app import set_views
    return set_views.main_picture(pd, name)


def _digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def load_fit(pd: Path, name: str) -> dict[str, Any]:
    p = set3d.folder(pd, name) / FIT
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def fit_ok(pd: Path, name: str) -> dict[str, Any]:
    """The fitted camera, if it still belongs to this room and this picture; else {}."""
    fit = load_fit(pd, name)
    pic = picture(pd, name)
    room = set3d.room_of(pd, name).get("room") or {}
    if not fit.get("camera") or pic is None or fit.get("picture_sha") != _digest(pic) or fit.get("room") != room:
        return {}
    known = points(pd, name)
    if any(known.get(p["corner"], ("", None))[1] != tuple(p.get("xyz") or ()) for p in fit.get("points") or []):
        return {}                                     # a door or a piece of furniture it was fitted to moved
    return fit


def save_fit(pd: Path, name: str, clicks: list[dict[str, Any]]) -> dict[str, Any]:
    """Solve the camera from the clicks and keep it (fit.json); the check picture is drawn by check()."""
    from PIL import Image
    if not set3d.has_build(pd, name):
        raise ValueError("Save the room's size first: the camera is fitted to it")
    pic = picture(pd, name)
    if pic is None:
        raise ValueError(f"{name} has no picture yet: make its set picture first")
    with Image.open(pic) as im:
        size = im.size
    room = set3d.room_of(pd, name)["room"]
    known = points(pd, name)
    cam = solve(known, clicks, size, room)
    fit = {"format": 1, "picture": pic.name, "picture_sha": _digest(pic), "size": list(size), "room": room,
           "points": [{"corner": p["corner"], "x": round(float(p["x"]), 5), "y": round(float(p["y"]), 5),
                       "xyz": list(known[p["corner"]][1])} for p in clicks],
           "camera": cam, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    f = set3d.folder(pd, name)
    f.mkdir(parents=True, exist_ok=True)
    tmp = f / (FIT + ".tmp")
    tmp.write_text(json.dumps(fit, indent=2), encoding="utf-8")
    tmp.replace(f / FIT)
    (f / "fit_check.png").unlink(missing_ok=True)
    return fit


def clear_fit(pd: Path, name: str) -> None:
    f = set3d.folder(pd, name)
    for n in (FIT, "fit_check.png"):
        (f / n).unlink(missing_ok=True)


def _guide_size(fit: dict[str, Any] | None) -> list[int]:
    if fit:
        w, h = fit["size"]
        return [GUIDE_W, int(round(GUIDE_W * h / w / 8)) * 8]
    return [GUIDE_W, 768]


def lines(facing: Path, depth: Path, out: Path) -> None:
    """The room's edges, white on black: where a surface turns (facing) or one thing stands before another (depth)."""
    import cv2
    f = cv2.imread(str(facing))
    d = cv2.imread(str(depth), cv2.IMREAD_GRAYSCALE)
    if f is None or d is None:
        raise RuntimeError("Blender gave no guide pictures")
    e = cv2.Canny(f, 20, 60) | cv2.Canny(d, 8, 24)
    cv2.imwrite(str(out), cv2.dilate(e, np.ones((2, 2), np.uint8)))


def check(pd: Path, slug: str, name: str) -> Path:
    """The 3D room's edges from the fitted camera drawn in red over the set's picture (fit_check.png)."""
    from PIL import Image
    from local_runners import blender_room
    fit = fit_ok(pd, name)
    if not fit:
        raise ValueError("Fit the camera first")
    f = set3d.folder(pd, name)
    g = f / "guides"
    g.mkdir(parents=True, exist_ok=True)
    cam = fit["camera"]
    size = list(fit["size"])
    blender_room.build(pd, slug, name, [{"pos": cam["pos"], "rot_matrix": cam["rot_matrix"], "lens": cam["lens"], "size": size,
                                         "depth_out": str(g / "fit_depth.png"), "facing_out": str(g / "fit_facing.png")}])
    lines(g / "fit_facing.png", g / "fit_depth.png", g / "fit_lines.png")
    pic = Image.open(picture(pd, name)).convert("RGB")
    edge = Image.open(g / "fit_lines.png").convert("L").resize(pic.size)
    red = Image.new("RGB", pic.size, (255, 40, 40))
    out = f / "fit_check.png"
    Image.composite(red, pic, edge).save(out)
    return out


def _reach(room: dict[str, float], pos: np.ndarray, fwd: np.ndarray) -> float:
    """How far a camera's view goes before it meets the floor or a wall of the room."""
    w, d = room["w"], room["d"]
    ts = [t for t in ((0.0 - pos[2]) / fwd[2] if fwd[2] < -1e-6 else math.inf,
                      (d / 2 - pos[1]) / fwd[1] if fwd[1] > 1e-6 else math.inf,
                      (-d / 2 - pos[1]) / fwd[1] if fwd[1] < -1e-6 else math.inf,
                      (w / 2 - pos[0]) / fwd[0] if fwd[0] > 1e-6 else math.inf,
                      (-w / 2 - pos[0]) / fwd[0] if fwd[0] < -1e-6 else math.inf) if t > 0]
    return min(min(ts) if ts else max(w, d) / 2, max(w, d))


def look_of(pd: Path, name: str, cam: dict[str, Any]) -> tuple[str, Path | None]:
    """Whose picture gives a view its look. In an open-plan room it is the set whose area the camera looks at (where
    its view meets the floor or the far wall; the smallest area holding that point), when that set has a picture;
    else the set's own."""
    sp = set3d.space(pd, name)
    room = (sp["layout"] or {}).get("room")
    own = picture(pd, name)
    if not room or len(sp["parts"]) < 2:
        return name, own
    pos = np.array(cam["pos"], float)
    fwd = np.array(cam["tgt"], float) - pos
    if np.linalg.norm(fwd[:2]) < 1e-6:                              # straight down: what is under it
        at = pos
    else:
        fwd /= np.linalg.norm(fwd)
        at = pos + fwd * _reach(room, pos, fwd) * 0.98
    best: tuple[float, str] | None = None
    for n, a in sp["parts"].items():
        x0, x1, y0, y1 = set3d.area_box(room, a)
        if x0 - 1e-6 <= at[0] <= x1 + 1e-6 and y0 - 1e-6 <= at[1] <= y1 + 1e-6:
            size = (x1 - x0) * (y1 - y0)
            if (best is None or size < best[0]) and picture(pd, n) is not None:
                best = (size, n)
    if best is None:
        return name, own
    return best[1], picture(pd, best[1])


def _orbit(room: dict[str, float], cam: dict[str, Any], turn: float, closer: float) -> dict[str, Any]:
    """A camera moved from the fitted one: turned round the point it looks at (inside the room), or moved towards it."""
    pos = np.array(cam["pos"], float)
    fwd = -np.array(cam["rot_matrix"], float)[:, 2]                 # Blender's camera looks along its -z
    w, d, h = room["w"], room["d"], room["h"]
    tgt = pos + fwd * _reach(room, pos, fwd) * 0.6
    m = 0.3
    if closer:
        new = pos + (tgt - pos) * closer
    else:
        a = math.radians(turn)
        v = pos[:2] - tgt[:2]
        new = np.array([tgt[0] + v[0] * math.cos(a) - v[1] * math.sin(a), tgt[1] + v[0] * math.sin(a) + v[1] * math.cos(a), pos[2]])
    new = np.array([min(max(new[0], -w / 2 + m), w / 2 - m), min(max(new[1], -d / 2 + m), d / 2 - m),
                    min(max(new[2], 0.3), h - 0.15)])
    return {"pos": new.round(5).tolist(), "tgt": tgt.round(5).tolist(), "lens": cam["lens"]}


def cameras(pd: Path, name: str) -> dict[str, dict[str, Any]]:
    """Every camera place the finishing pass draws: Step 13's five (in the set's area of an open-plan room), one looking
    into each other set's area of that room, and three from the fitted camera."""
    sp = set3d.space(pd, name)
    room = sp["layout"]["room"]
    out = {k: {"pos": list(v[0]), "tgt": list(v[1]), "lens": v[2], "label": v[3], "no_ceiling": k == "top_down"}
           for k, v in set3d.angles(room, sp["area"]).items()}
    out.update(across(room, name, sp["parts"]))
    fit = fit_ok(pd, name)
    if fit:
        for k, (label, turn, closer) in FIT_MOVES.items():
            out[k] = dict(_orbit(room, fit["camera"], turn, closer), label=label)
    return out


def across(room: dict[str, float], name: str, parts: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """In an open-plan room, a camera in this set's area looking across into each other set's area: it stands at the
    far side of this area from the other (0.35 m in from the area's edge), at eye height, and looks at the other's middle."""
    import re
    mine = parts.get(name)
    x0, x1, y0, y1 = set3d.area_box(room, mine)
    here = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
    eye = min(1.45, room["h"] * 0.6)
    m = 0.35
    out: dict[str, dict[str, Any]] = {}
    for other, a in parts.items():
        if other == name or not a:
            continue
        ox0, ox1, oy0, oy1 = set3d.area_box(room, a)
        there = np.array([(ox0 + ox1) / 2, (oy0 + oy1) / 2])
        way = there - here
        if np.linalg.norm(way) < 0.5:                                 # the same place: nothing to look across at
            continue
        way /= np.linalg.norm(way)
        back = here - way * max(x1 - x0, y1 - y0)
        pos = np.array([min(max(back[0], x0 + m), x1 - m), min(max(back[1], y0 + m), y1 - m), eye])
        tgt = np.array([there[0], there[1], eye * 0.8])
        span = abs(way[1]) * (ox1 - ox0) + abs(way[0]) * (oy1 - oy0)  # how wide the other area is, seen from here
        key = "into_" + (re.sub(r"[^a-z0-9]+", "_", other.lower()).strip("_")[:40] or "area")
        out[key] = {"pos": pos.round(4).tolist(), "tgt": tgt.round(4).tolist(), "label": f"Looking into {other}",
                    "lens": set3d._lens(span, float(np.linalg.norm(tgt[:2] - pos[:2]))), "no_ceiling": False}
    return out


# ---- the finishing pass ----------------------------------------------------------------------------------------------

def finish(pd: Path, slug: str, name: str, keys: list[str] | None = None,
           progress: Callable[[str], None] = lambda s: None, draw: Callable[..., None] | None = None) -> list[dict[str, Any]]:
    """Render the guides of each camera place, draw each view in the set picture's look and list it on the set's card."""
    from local_runners import blender_room, blender_runner
    from studio_app import routes_post
    from studio_app.common import SETS_VIEWS_LOCK
    if picture(pd, name) is None:
        raise ValueError(f"{name} has no picture yet: make its set picture first, it gives the views their look")
    if not set3d.has_build(pd, name):
        raise ValueError("Save the room's size first")
    if draw is None:
        from studio_app import crowd_passes
        if not crowd_passes.qwen_ready():
            raise RuntimeError("ComfyUI with Qwen-Image-Edit 2509 is not running: start ComfyUI (Models & Hardware), then try again")
        draw = crowd_passes.qwen_edit
    places = cameras(pd, name)
    keys = [k for k in (keys or list(places)) if k in places]
    if not keys:
        raise ValueError("no camera places to draw")
    size = _guide_size(fit_ok(pd, name) or None)
    out_dir = pd / "assets" / "sets" / "blender_3d"
    g = set3d.folder(pd, name) / "guides"
    out_dir.mkdir(parents=True, exist_ok=True)
    g.mkdir(parents=True, exist_ok=True)
    safe = blender_runner._safe_slug(name, "set")
    progress(f"Blender is making the guides of {len(keys)} views")
    cams = []
    for k in keys:
        c = places[k]
        cams.append({"pos": c["pos"], "tgt": c["tgt"], "lens": c["lens"], "size": size, "no_ceiling": c.get("no_ceiling", False),
                     "out": str(out_dir / f"{safe}_{k}.png"), "depth_out": str(g / f"{k}_depth.png"),
                     "facing_out": str(g / f"{k}_facing.png")})
    blender_room.build(pd, slug, name, cams)
    blender_runner._register_set_views(pd, name, [{"angle": k, "label": places[k]["label"],
                                                   "rel": f"assets/sets/blender_3d/{safe}_{k}.png"} for k in keys])
    done = []
    for i, k in enumerate(keys, 1):
        progress(f"Drawing view {i} of {len(keys)}: {places[k]['label']}")
        look_set, look = look_of(pd, name, places[k])              # in an open-plan room: the area the camera looks at
        made_from = _digest(look)
        lines(g / f"{k}_facing.png", g / f"{k}_depth.png", g / f"{k}_lines.png")
        rel = f"assets/sets/blender_3d/{safe}_{k}_drawn.png"
        tmp = pd / f"assets/sets/blender_3d/{safe}_{k}_drawn.new.png"
        try:
            draw(g / f"{k}_lines.png", [g / f"{k}_depth.png", look], PROMPT, tmp, 7 + i)
            tmp.replace(pd / rel)
        finally:
            tmp.unlink(missing_ok=True)
        with SETS_VIEWS_LOCK:
            doc = routes_post._load_sets_views_doc(pd)
            _rec, view = routes_post._ensure_set_view_entry(doc, name, f"blender_{k}", view_label=f"3D {places[k]['label']}")
            view.update({"converted_image": rel, "source": "blender_3d", "made_from": made_from, "look_from": look_set})
            routes_post._save_sets_views_doc(pd, doc)
        done.append({"key": k, "label": places[k]["label"], "rel": rel, "look_from": look_set})
    return done


def state(pd: Path, slug: str, name: str) -> dict[str, Any]:
    """What the Room layout panel shows of the picture match and the drawn views."""
    pic = picture(pd, name)
    fit = load_fit(pd, name)
    ok = fit_ok(pd, name)
    f = set3d.folder(pd, name)
    out: dict[str, Any] = {"points": [{"key": k, "words": v[0]} for k, v in points(pd, name).items()], "min_points": MIN_POINTS,
                           "picture": set3d._url(slug, pd, pic) if pic else "", "fit": {}}
    if fit:
        chk = f / "fit_check.png"
        out["fit"] = {"points": fit.get("points") or [], "camera": fit.get("camera") or {}, "stale": not ok,
                      "check": set3d._url(slug, pd, chk) if chk.is_file() and ok else ""}
    from studio_app import routes_post
    rec = routes_post._load_sets_views_doc(pd)["sets"].get(name.strip().lower()) or {}
    drawn = []
    digests: dict[str, str] = {}
    for v in rec.get("views") or []:
        if isinstance(v, dict) and str(v.get("id", "")).startswith("blender_") and v.get("converted_image") \
                and v.get("source") == "blender_3d" and (pd / str(v["converted_image"])).is_file():
            who = str(v.get("look_from") or name)
            if who not in digests:
                p = picture(pd, who)
                digests[who] = _digest(p) if p else ""
            drawn.append({"id": v["id"], "label": v.get("label") or v["id"], "url": set3d._url(slug, pd, pd / v["converted_image"]),
                          "old": v.get("made_from") != digests[who], "look_from": who if who != name else ""})
    out["drawn"] = drawn
    return out
