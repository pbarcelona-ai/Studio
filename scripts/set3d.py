"""Step 13's 3D sets: one format every 3D set is kept in, and the room layout a user measures or imports.

A 3D set is a folder, assets/sets/3d/<set>/ (step 13), holding
    layout.json   what the set is: the room in true metres, its doors and windows, the furniture and where each stands,
                  or a model the user imported (OBJ, FBX, glTF, STL, PLY, or an SVG floor plan)
    room.glb      the set built in Blender from layout.json (true metres; glTF is Y-up, Blender Z-up)
    room.blend    the same, to open in Blender
    plan.png      the set seen from above, view.png from the front wall: what the user checks
    import/       the files the user imported (a plan sent as a picture or a PDF, and the SVG made of it)

The shared format (every builder writes it: rooms now; objects, vehicles, landscapes and creatures later):
    units "m", up "+z", front "-y": the floor is at z = 0, the room's middle at x = y = 0, the back wall at
    y = +d/2, the front wall (where the camera usually stands) at y = -d/2, the left wall at x = -w/2.

The user measures as one does in a room: the room's width (left wall to right wall), depth (front to back) and height;
each door or window by its wall, how far its left edge is from the wall's left end (seen from inside, facing that
wall), its width, its height and its sill; each piece of furniture by how far it is from the left wall and from the
back wall, and which way it faces. Every length is one exact number in any unit (sizes_table.parse_length).

The furniture's sizes come from Step 08's Sizes table (one size for the whole film), unless the layout gives its own.
The room's size is written to the Sizes table, so the line-up and later steps read the same room.

    load(pd, name) / save(pd, name, body) / state(pd, slug, name)
    boxes(pd, layout)      every box Blender builds (walls cut round the openings, the furniture), in the format above
    angles(room)           the camera places of Step 13's 3D angles, fitted to the room
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any

import item_sizes as z
import sizes_table

log = logging.getLogger("studio.set3d")

FORMAT = 1
DIR = ("assets", "sets", "3d")
LAYOUT = "layout.json"
WALLS = ("back", "left", "right", "front")
OPENINGS = ("door", "window", "opening")
FACES = {"front": 0, "right": 90, "back": 180, "left": 270}       # which way a piece of furniture faces; its turn in degrees
WALL_T = 0.12                       # the walls' thickness, outside the room's measured inside
SILL = {"door": 0.0, "opening": 0.0, "window": 0.9}
# a model the user brings: the formats Blender reads without add-ons, and whether the file says its own units
MODEL_EXTS = {".glb": "own", ".gltf": "own", ".fbx": "own", ".obj": "unit", ".stl": "unit", ".ply": "unit", ".svg": "plan"}
NEEDS_ADDON = {".dxf": "Import AutoCAD DXF", ".ifc": "Bonsai (IFC)"}
PLAN_EXTS = (".jpg", ".jpeg", ".webp", ".png", ".pdf")     # a plan as a picture or a PDF: made an SVG first (plan_svg.py)
UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001, "in": 0.0254, "ft": 0.3048}
MAX_IMPORT = 300 * 1024 * 1024
FURNITURE_KINDS = ("furniture", "prop", "machine", "vehicle", "toy")
COLOURS = {"furniture": (0.46, 0.33, 0.22), "prop": (0.62, 0.50, 0.32), "machine": (0.45, 0.48, 0.52),
           "vehicle": (0.35, 0.40, 0.55), "toy": (0.75, 0.42, 0.30)}


# ---- where a set is kept ---------------------------------------------------------------------------------------------

def folder(pd: Path, name: str) -> Path:
    """assets/sets/3d/<set>: the set's name made safe, with a short fingerprint so two names never share a folder."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("which set?")
    safe = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:48] or "set"
    return pd.joinpath(*DIR) / f"{safe}_{hashlib.sha1(name.encode('utf-8')).hexdigest()[:6]}"


def load(pd: Path, name: str) -> dict[str, Any]:
    """The set's layout, or {} when it has none."""
    try:
        d = json.loads((folder(pd, name) / LAYOUT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write(pd: Path, name: str, layout: dict[str, Any]) -> None:
    path = folder(pd, name) / LAYOUT
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(layout, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# ---- reading what the user typed -------------------------------------------------------------------------------------

def _len(v: Any, what: str, *, zero: bool = False) -> float:
    """One exact length in metres from what was typed. ValueError says which field."""
    if zero and re.fullmatch(r"\s*0+(?:\.0*)?\s*[a-z'\"]*\s*", str(v if v is not None else "")):
        return 0.0                                  # against the wall: 0, 0 m, 0 ft
    try:
        m = sizes_table.parse_length(v)
    except ValueError as e:
        raise ValueError(f"{what}: {e}") from None
    if m is None:
        if zero:
            return 0.0
        raise ValueError(f"{what}: type a length, such as 3.5 m or 11 ft 6 in")
    return m


def _wall_len(room: dict[str, float], wall: str) -> float:
    return room["w"] if wall in ("back", "front") else room["d"]


def _footprint(size: dict[str, float], faces: str) -> tuple[float, float]:
    """(across x, across y) of a thing turned to face that way."""
    return (size["d"], size["w"]) if FACES.get(faces, 0) in (90, 270) else (size["w"], size["d"])


def item_size(pd: Path, it: dict[str, Any]) -> tuple[dict[str, float], str]:
    """A piece of furniture's size and where it comes from: the layout's own, else the Sizes table, else typical."""
    own = it.get("size") or {}
    if all(float(own.get(a) or 0) > 0 for a in "wdh"):
        return {a: float(own[a]) for a in "wdh"}, "layout"
    s = z.size_of(pd, it["name"])
    if all(float(s.get(a) or 0) > 0 for a in "wdh"):
        return {a: float(s[a]) for a in "wdh"}, "sizes"
    t = z.typical(it["name"], it.get("kind") or "furniture") or (0.5, 0.5, 0.5)
    return dict(zip("wdh", t)), "typical"


def validate(pd: Path, body: dict[str, Any], old: dict[str, Any] | None = None) -> dict[str, Any]:
    """The layout from what the page sent, in metres. ValueError on a length that is not exact, a door that does not
    fit its wall, a piece of furniture outside the room."""
    old = old or {}
    model = copy.deepcopy(old.get("model")) if old.get("model") and body.get("keep_model", True) else None
    r = body.get("room") or {}
    if model and model.get("ext") != ".svg":
        room = dict(old.get("room") or {})                       # the model's own size; it is not typed
    else:
        room = {a: _len(r.get(a), f"The room's {n}") for a, n in (("w", "width"), ("d", "depth"), ("h", "height"))}
    if model and model.get("ext") == ".svg":
        room["h"] = _len(r.get("h"), "The room's height")
    if not all(float(room.get(a) or 0) > 0 for a in "wdh"):
        raise ValueError("the room needs its width, depth and height")
    if max(room.values()) > 2000:
        raise ValueError("a set is at most 2 km across; a city or a landscape comes in a later step")

    openings = []
    if not model:
        for i, o in enumerate(body.get("openings") or [], 1):
            kind = str(o.get("kind") or "door")
            wall = str(o.get("wall") or "")
            if kind not in OPENINGS:
                raise ValueError(f"Opening {i}: a door, a window or an opening")
            if wall not in WALLS:
                raise ValueError(f"Opening {i}: which wall? back, left, right or front")
            what = f"The {kind} on the {wall} wall"
            row = {"kind": kind, "wall": wall, "from_left": _len(o.get("from_left"), what + " (from the wall's left end)", zero=True),
                   "width": _len(o.get("width"), what + " (width)"), "height": _len(o.get("height"), what + " (height)")}
            sill = o.get("sill")
            row["sill"] = SILL[kind] if sill in (None, "") else _len(sill, what + " (sill)", zero=True)
            if row["from_left"] + row["width"] > _wall_len(room, wall) + 1e-6:
                raise ValueError(f"{what} ends {row['from_left'] + row['width']:.3f} m along a wall {_wall_len(room, wall):.3f} m long")
            if row["sill"] + row["height"] > room["h"] + 1e-6:
                raise ValueError(f"{what} reaches {row['sill'] + row['height']:.3f} m up a room {room['h']:.3f} m high")
            openings.append(row)
        for wall in WALLS:
            mine = sorted((o for o in openings if o["wall"] == wall), key=lambda o: o["from_left"])
            for a, b in zip(mine, mine[1:]):
                if b["from_left"] < a["from_left"] + a["width"] - 1e-6:
                    raise ValueError(f"The {a['kind']} and the {b['kind']} on the {wall} wall overlap")

    items = []
    for i, it in enumerate(body.get("items") or [], 1):
        name = " ".join(str(it.get("name") or "").split())[:120]
        if not name:
            raise ValueError(f"Furniture {i} needs a name")
        faces = str(it.get("faces") or "front")
        if faces not in FACES:
            raise ValueError(f"{name}: it faces front, right, back or left")
        row = {"name": name, "kind": str(it.get("kind") or "furniture"), "faces": faces,
               "from_left": _len(it.get("from_left"), f"{name} (from the left wall)", zero=True),
               "from_back": _len(it.get("from_back"), f"{name} (from the back wall)", zero=True)}
        own = it.get("size") or {}
        if any(str(own.get(a) or "").strip() for a in "wdh"):
            row["size"] = {a: _len(own.get(a), f"{name} ({n})") for a, n in (("w", "width"), ("d", "depth"), ("h", "height"))}
        size, _ = item_size(pd, row)
        fx, fy = _footprint(size, faces)
        if row["from_left"] + fx > room["w"] + 0.01 or row["from_back"] + fy > room["d"] + 0.01:
            raise ValueError(f"{name} ({fx:.2f} m by {fy:.2f} m across) does not fit there: the room is {room['w']:.2f} m wide "
                             f"and {room['d']:.2f} m deep")
        if size["h"] > room["h"] + 0.01:
            raise ValueError(f"{name} is {size['h']:.2f} m tall, in a room {room['h']:.2f} m high")
        items.append(row)

    out = {"format": FORMAT, "kind": "interior", "units": "m", "up": "+z", "front": "-y",
           "room": {a: round(float(room[a]), 4) for a in "wdh"}, "openings": openings, "items": items,
           "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if model:
        out["model"] = model
    return out


# ---- the Sizes table ---------------------------------------------------------------------------------------------------

def place_name(name: str) -> str:
    """The set's name as a place in the Sizes table: "INT. KITCHEN - NIGHT" -> "KITCHEN"."""
    n = re.sub(r"^\s*(?:INT\.?\s*/\s*EXT\.?|EXT\.?\s*/\s*INT\.?|INT\.?|EXT\.?|I/E\.?)\s+", "", str(name or ""), flags=re.I)
    n = re.sub(r"\s+[-–—]\s+(?:DAY|NIGHT|MORNING|EVENING|DUSK|DAWN|LATER|CONTINUOUS|SAME|MOMENTS LATER|AFTERNOON|SUNSET|SUNRISE)\b.*$",
               "", n, flags=re.I)
    return " ".join(n.split()) or str(name or "").strip()


def _place_item(pd: Path, name: str) -> dict[str, Any] | None:
    want = {sizes_table.key(name), sizes_table.key(place_name(name))}
    want |= {re.sub(r"^the\s+", "", w) for w in want}
    for it in z.load(pd).get("items") or []:
        k = sizes_table.key(it.get("name") or "")
        if it.get("kind") == "place" and (k in want or re.sub(r"^the\s+", "", k) in want):
            return it
    return None


def room_from_sizes(pd: Path, name: str) -> dict[str, float]:
    """The room's size the Sizes table has for this set, or {}."""
    it = _place_item(pd, name)
    s = (it or {}).get("size") or {}
    return {a: float(s[a]) for a in "wdh"} if all(float(s.get(a) or 0) > 0 for a in "wdh") else {}


def sync_sizes(pd: Path, name: str, room: dict[str, float]) -> str:
    """Write the room's size to the Sizes table (adding the set as a place when it is not there). Says what was done."""
    it = _place_item(pd, name)
    label = it["name"] if it else place_name(name)
    if it is None:
        sizes_table.add_item(pd, label, "place", "a set (Step 13)")
    sizes_table.set_row(pd, label, {"typed": {a: f"{room[a]} m" for a in "wdh"}})
    return f"The Sizes table has {label} at {room['w']} x {room['d']} x {room['h']} m."


# ---- saving ----------------------------------------------------------------------------------------------------------

def save(pd: Path, name: str, body: dict[str, Any]) -> dict[str, Any]:
    """Save the layout the user typed; the Sizes table takes the room's size. Returns the saved layout and a note."""
    layout = validate(pd, body, load(pd, name))
    layout["set"] = str(name).strip()
    _write(pd, name, layout)
    try:
        note = sync_sizes(pd, name, layout["room"])
    except (ValueError, OSError) as e:                            # the layout is saved; the table says why it is not
        log.warning("set3d: the Sizes table did not take %s: %s", name, e)
        note = f"The Sizes table did not take the room's size: {e}"
    return {"layout": layout, "note": note}


def clear(pd: Path, name: str) -> None:
    """Take the set's layout and what was built from it away (the imported files too)."""
    import shutil
    f = folder(pd, name)
    if f.is_dir():
        shutil.rmtree(f)


# ---- importing a model -----------------------------------------------------------------------------------------------

def import_dir(pd: Path, name: str) -> Path:
    return folder(pd, name) / "import"


def safe_file(fname: str) -> str:
    """The uploaded file's name made safe; ValueError when Studio cannot read that kind of file."""
    f = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(str(fname or "")).name).strip()[:120]
    ext = Path(f).suffix.lower()
    if ext in NEEDS_ADDON:
        raise ValueError(f"{ext.upper()[1:]} files need the free Blender add-on {NEEDS_ADDON[ext]}, which is not installed yet")
    if (ext not in MODEL_EXTS and ext not in PLAN_EXTS) or len(f) < len(ext) + 1:
        raise ValueError("a model is an OBJ, FBX, glTF/GLB, STL or PLY file; a floor plan an SVG, a JPG, WebP or PNG "
                         "picture, or a PDF")
    return f


def as_plan(pd: Path, name: str, fname: str, page: int = 0) -> tuple[str, dict[str, Any]]:
    """A plan uploaded as a picture or a PDF made an SVG beside it (plan_svg.py): the SVG's name and how it was made."""
    import plan_svg
    src = import_dir(pd, name) / fname
    svg = f"{Path(fname).stem}_{Path(fname).suffix.lower()[1:]}_plan.svg"
    info = plan_svg.to_svg(src, import_dir(pd, name) / svg, page)
    return svg, info


def scale_of(ext: str, raw: dict[str, float], unit: str = "", width: Any = None) -> float:
    """How much the imported file is scaled to metres: from its own units, a unit the user picked, or its real width."""
    if width not in (None, ""):
        w = _len(width, "The model's real width")
        if float(raw.get("w") or 0) <= 0:
            raise ValueError("the model has no width to scale from")
        return w / float(raw["w"])
    if ext == ".svg":
        raise ValueError("a floor plan has no units of its own: type how wide it really is")
    if unit in ("", "own"):
        if MODEL_EXTS.get(ext) != "own":
            raise ValueError(f"{ext.upper()[1:]} files do not say their units: pick one, or type the model's real width")
        return 1.0
    if unit not in UNITS:
        raise ValueError(f"the unit is one of {', '.join(UNITS)}")
    return UNITS[unit]


def guess_unit(ext: str, raw: dict[str, float]) -> str:
    """The unit offered first for a file without units, from how big it reads (the user confirms or changes it)."""
    if MODEL_EXTS.get(ext) == "own":
        return "own"
    top = max(float(raw.get(a) or 0) for a in "wdh")
    return "mm" if top > 1000 else "cm" if top > 60 else "m"


def set_model(pd: Path, name: str, fname: str, raw: dict[str, float], unit: str = "", width: Any = None,
              height: Any = None) -> dict[str, Any]:
    """Make the imported file the set: its size in metres becomes the room. A floor plan's walls stand as tall as the
    height typed (or the room's height already saved)."""
    ext = Path(fname).suffix.lower()
    k = scale_of(ext, raw, unit, width)
    room = {a: round(float(raw.get(a) or 0) * k, 4) for a in "wdh"}
    old = load(pd, name)
    if ext == ".svg":
        h = height if height not in (None, "") else (old.get("room") or {}).get("h")
        room["h"] = _len(h, "How tall the plan's walls stand")
    if not all(room[a] > 0 for a in "wdh") and ext != ".svg":
        raise ValueError("the model is flat: it has no size in one direction")
    if max(room.values()) > 2000:
        raise ValueError(f"at that scale the model is {max(room.values()):.0f} m across: check its units")
    layout = {"format": FORMAT, "kind": "interior", "units": "m", "up": "+z", "front": "-y", "set": str(name).strip(),
              "room": room, "openings": [], "items": list(old.get("items") or []),
              "model": {"file": fname, "ext": ext, "scale": round(k, 8), "raw": {a: float(raw.get(a) or 0) for a in "wdh"},
                        "unit": unit or ("own" if MODEL_EXTS.get(ext) == "own" else ""), "width": str(width or "")},
              "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
    layout["items"] = [it for it in layout["items"] if _fits(pd, it, room)]
    _write(pd, name, layout)
    try:
        note = sync_sizes(pd, name, room)
    except (ValueError, OSError) as e:
        note = f"The Sizes table did not take the room's size: {e}"
    return {"layout": layout, "note": note}


def _fits(pd: Path, it: dict[str, Any], room: dict[str, float]) -> bool:
    size, _ = item_size(pd, it)
    fx, fy = _footprint(size, it.get("faces") or "front")
    return it["from_left"] + fx <= room["w"] + 0.01 and it["from_back"] + fy <= room["d"] + 0.01


# ---- what Blender builds ---------------------------------------------------------------------------------------------

_WALL_AXES = {     # origin (the wall's left end seen from inside), direction to its right end, outward normal
    "back": (lambda w, d: (-w / 2, d / 2), (1, 0), (0, 1)),
    "front": (lambda w, d: (w / 2, -d / 2), (-1, 0), (0, -1)),
    "left": (lambda w, d: (-w / 2, -d / 2), (0, 1), (-1, 0)),
    "right": (lambda w, d: (w / 2, d / 2), (0, -1), (1, 0)),
}


def _wall_box(wall: str, room: dict[str, float], a: float, b: float, z0: float, z1: float, tag: str,
              thick: float = WALL_T) -> dict[str, Any]:
    org, (dx, dy), (nx, ny) = _WALL_AXES[wall][0](room["w"], room["d"]), _WALL_AXES[wall][1], _WALL_AXES[wall][2]
    u = (a + b) / 2
    cx, cy = org[0] + dx * u + nx * WALL_T / 2, org[1] + dy * u + ny * WALL_T / 2
    along, cross = b - a, thick
    sx, sy = (along, cross) if dx else (cross, along)
    return {"name": f"Wall_{wall}", "at": [round(cx, 4), round(cy, 4), round((z0 + z1) / 2, 4)],
            "size": [round(sx, 4), round(sy, 4), round(z1 - z0, 4)], "turn": 0, "mat": tag}


def wall_boxes(room: dict[str, float], openings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each wall as boxes around its doors and windows. The back and front walls run past the corners, so the room
    is closed; the room's inside is exactly the size measured."""
    out = []
    h = room["h"]
    for wall in WALLS:
        L = _wall_len(room, wall)
        holes = sorted((o for o in openings if o["wall"] == wall), key=lambda o: o["from_left"])
        start = -WALL_T if wall in ("back", "front") else 0.0
        end = L + WALL_T if wall in ("back", "front") else L
        u = start
        for o in holes:
            a, b = o["from_left"], o["from_left"] + o["width"]
            if a - u > 1e-6:
                out.append(_wall_box(wall, room, u, a, 0.0, h, "wall"))
            if o["sill"] > 1e-6:
                out.append(_wall_box(wall, room, a, b, 0.0, o["sill"], "wall"))
            if h - (o["sill"] + o["height"]) > 1e-6:
                out.append(_wall_box(wall, room, a, b, o["sill"] + o["height"], h, "wall"))
            if o["kind"] == "window":
                g = _wall_box(wall, room, a, b, o["sill"], o["sill"] + o["height"], "glass", thick=0.02)
                g["name"] = f"Window_{wall}"
                out.append(g)
            u = b
        if end - u > 1e-6:
            out.append(_wall_box(wall, room, u, end, 0.0, h, "wall"))
    return out


def boxes(pd: Path, layout: dict[str, Any]) -> list[dict[str, Any]]:
    """Every box of the set: the floor, the walls round their openings and the ceiling (when no model is the room),
    and each piece of furniture at its place, turned the way it faces."""
    room = layout["room"]
    out: list[dict[str, Any]] = []
    model = layout.get("model") or {}
    if not model or model.get("ext") == ".svg":
        out.append({"name": "Floor", "at": [0, 0, -0.05], "size": [room["w"] + 2 * WALL_T, room["d"] + 2 * WALL_T, 0.1],
                    "turn": 0, "mat": "floor"})
    if not model:
        out += wall_boxes(room, layout.get("openings") or [])
        out.append({"name": "Ceiling", "at": [0, 0, room["h"] + 0.05], "size": [room["w"] + 2 * WALL_T, room["d"] + 2 * WALL_T, 0.1],
                    "turn": 0, "mat": "ceiling", "cutaway": True})
    for it in layout.get("items") or []:
        size, src = item_size(pd, it)
        fx, fy = _footprint(size, it.get("faces") or "front")
        cx = -room["w"] / 2 + it["from_left"] + fx / 2
        cy = room["d"] / 2 - it["from_back"] - fy / 2
        out.append({"name": it["name"], "at": [round(cx, 4), round(cy, 4), round(size["h"] / 2, 4)],
                    "size": [size["w"], size["d"], size["h"]], "turn": FACES.get(it.get("faces") or "front", 0),
                    "mat": it.get("kind") if it.get("kind") in COLOURS else "furniture", "item": True, "from": src})
    return out


def _lens(span: float, dist: float) -> float:
    """The lens (36 mm wide sensor) that sees `span` metres across at `dist` metres, 14 to 35 mm."""
    if dist <= 0:
        return 24.0
    return round(min(35.0, max(14.0, 36.0 * dist / max(span, 0.1))), 1)


def angles(room: dict[str, float]) -> dict[str, tuple[tuple[float, float, float], tuple[float, float, float], float, str]]:
    """Step 13's five 3D camera places in this room (blender_runner.SET_ANGLES' keys): eye height 1.45 m, inside the
    walls; the plan from above the room with the ceiling left out."""
    w, d, h = room["w"], room["d"], room["h"]
    eye = min(1.45, h * 0.6)
    m = min(0.35, d / 6, w / 6)
    top = max(w, d)
    return {
        "wide": ((0.0, -d / 2 + m, eye), (0.0, d / 2, eye * 0.8), _lens(w, d - m), "Wide Establishing"),
        "reverse": ((0.0, d / 2 - m, eye), (0.0, -d / 2, eye * 0.76), _lens(w, d - m), "Reverse Angle"),
        "corner": ((-w / 2 + m, -d / 2 + m, min(eye + 0.1, h - 0.1)), (w / 4, d / 4, eye * 0.7),
                   _lens(math.hypot(w, d) * 0.7, math.hypot(w, d) - 2 * m), "Corner Three-Quarter"),
        "ots": ((-w / 4, d / 6, eye), (w / 4, -d / 6, eye * 0.65), 35.0, "Over-the-Shoulder"),
        "top_down": ((0.0, -0.001, h + top * 1.2), (0.0, 0.0, 0.0), 24.0, "Top-Down Floorplan"),
    }


def has_build(pd: Path, name: str) -> bool:
    """A layout to build the set from (Step 13's 3D angles then use it, not the stock room)."""
    lay = load(pd, name)
    return bool(lay.get("room")) and all(float(lay["room"].get(a) or 0) > 0 for a in "wdh")


# ---- the page --------------------------------------------------------------------------------------------------------

def _url(slug: str, pd: Path, p: Path) -> str:
    return f"/file/{slug}/{p.relative_to(pd).as_posix()}?v={int(p.stat().st_mtime)}"


def state(pd: Path, slug: str, name: str) -> dict[str, Any]:
    """Everything the Room layout panel shows: the layout (or the room's size from the Sizes table to start from),
    the furniture the Sizes table knows, and the plan, view and model built last (and whether the layout changed since)."""
    f = folder(pd, name)
    lay = load(pd, name)
    built = {}
    glb = f / "room.glb"
    for key, fn in (("plan", "plan.png"), ("view", "view.png")):
        p = f / fn
        if p.is_file():
            built[key] = _url(slug, pd, p)
    if glb.is_file():
        built["glb"] = f"/download/{slug}/{glb.relative_to(pd).as_posix()}"
        built["at"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(glb.stat().st_mtime))
    built["stale"] = bool(lay) and (not glb.is_file() or (f / LAYOUT).stat().st_mtime > glb.stat().st_mtime)
    sizes = [{"name": it["name"], "kind": it.get("kind") or "prop", "size": it.get("size") or {}}
             for it in z.load(pd).get("items") or [] if it.get("kind") in FURNITURE_KINDS]
    items = []
    for it in lay.get("items") or []:
        size, src = item_size(pd, it)
        items.append(dict(it, shown=size, size_from=src))
    imports = sorted(p.name for p in import_dir(pd, name).glob("*") if p.is_file()) if import_dir(pd, name).is_dir() else []
    return {"set": name, "layout": dict(lay, items=items) if lay else {}, "start_room": room_from_sizes(pd, name),
            "sizes": sizes, "built": built, "imports": imports, "walls": list(WALLS), "faces": list(FACES),
            "openings": list(OPENINGS), "units": list(UNITS), "model_exts": sorted(MODEL_EXTS) + list(PLAN_EXTS),
            "needs_addon": NEEDS_ADDON, "kinds": list(FURNITURE_KINDS)}
