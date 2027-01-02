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

An open-plan room (a kitchen, a dining room and a living room with no walls between them) is one room: one set holds
it (its size, walls, doors, windows and all the furniture), and each of the others is "part_of" that set, with its
"area": where in the room it is (from the left wall and the back wall to the area's nearest edges, its width and its
depth). A set that holds the room may have an area too. Each set's cameras stand in and look at its own area;
room.glb and room.blend are built once, in the holding set's folder.

    load(pd, name) / save(pd, name, body) / state(pd, slug, name)
    space(pd, name)        the room a set is in: the set holding it, its layout, the set's area, the other parts
    boxes(pd, layout)      every box Blender builds (walls cut round the openings, the furniture), in the format above
    angles(room, area)     the camera places of Step 13's 3D angles, fitted to the room (or to the set's area of it)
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
import units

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
# common pieces to start a layout from, at standard sizes (w across its front, d front to back, h tall, in metres);
# "above": how high its bottom is off the floor; "ceiling": it hangs from the ceiling (above = the room's height - h)
HELPERS: dict[str, list[dict[str, Any]]] = {
    "Bedroom": [
        {"name": "double bed", "w": 1.40, "d": 2.00, "h": 0.55}, {"name": "queen bed", "w": 1.60, "d": 2.05, "h": 0.55},
        {"name": "single bed", "w": 0.90, "d": 2.00, "h": 0.55}, {"name": "nightstand", "w": 0.50, "d": 0.40, "h": 0.55},
        {"name": "wardrobe", "w": 1.20, "d": 0.60, "h": 2.00}, {"name": "chest of drawers", "w": 0.90, "d": 0.50, "h": 0.85},
        {"name": "dressing table", "w": 1.00, "d": 0.45, "h": 0.75}, {"name": "closet bench", "w": 1.00, "d": 0.40, "h": 0.45}],
    "Kitchen": [
        {"name": "counter", "w": 2.40, "d": 0.60, "h": 0.90}, {"name": "kitchen island", "w": 2.00, "d": 1.00, "h": 0.90},
        {"name": "wall cabinets", "w": 2.40, "d": 0.35, "h": 0.70, "above": 1.45},
        {"name": "tall cabinet", "w": 0.60, "d": 0.60, "h": 2.10},
        {"name": "fridge", "kind": "machine", "w": 0.90, "d": 0.70, "h": 1.80},
        {"name": "cooker", "kind": "machine", "w": 0.60, "d": 0.60, "h": 0.90},
        {"name": "kitchen chair", "w": 0.45, "d": 0.50, "h": 0.90}, {"name": "bar stool", "w": 0.40, "d": 0.40, "h": 0.75}],
    "Dining": [
        {"name": "dining table", "w": 1.80, "d": 0.90, "h": 0.75}, {"name": "round dining table", "w": 1.20, "d": 1.20, "h": 0.75},
        {"name": "dining chair", "w": 0.45, "d": 0.50, "h": 0.90}, {"name": "sideboard", "w": 1.60, "d": 0.45, "h": 0.80}],
    "Living room": [
        {"name": "sofa", "w": 2.00, "d": 0.90, "h": 0.85}, {"name": "armchair", "w": 0.85, "d": 0.85, "h": 0.95},
        {"name": "coffee table", "w": 1.20, "d": 0.60, "h": 0.45}, {"name": "tv unit", "w": 1.60, "d": 0.40, "h": 0.50},
        {"name": "television", "kind": "machine", "w": 1.25, "d": 0.08, "h": 0.72, "above": 0.50},
        {"name": "bookcase", "w": 0.80, "d": 0.30, "h": 1.80}, {"name": "rug", "kind": "prop", "w": 2.00, "d": 1.40, "h": 0.01},
        {"name": "living room cabinet", "w": 1.00, "d": 0.40, "h": 1.80},
        {"name": "living room buffet", "w": 1.60, "d": 0.45, "h": 0.85},
        {"name": "living room foot stool", "w": 0.45, "d": 0.35, "h": 0.40},
        {"name": "living room fireplace", "w": 1.50, "d": 0.40, "h": 1.20}],
    "Office": [
        {"name": "desk", "w": 1.40, "d": 0.70, "h": 0.75}, {"name": "office chair", "w": 0.65, "d": 0.65, "h": 1.10},
        {"name": "filing cabinet", "w": 0.45, "d": 0.60, "h": 1.30},
        {"name": "wall shelf", "w": 1.00, "d": 0.25, "h": 0.03, "above": 1.50}],
    "Bathroom": [
        {"name": "bathtub", "w": 1.70, "d": 0.75, "h": 0.55}, {"name": "shower", "w": 0.90, "d": 0.90, "h": 2.00},
        {"name": "toilet", "w": 0.40, "d": 0.70, "h": 0.80}, {"name": "washbasin", "w": 0.60, "d": 0.45, "h": 0.85},
        {"name": "shower stool", "w": 0.35, "d": 0.35, "h": 0.45},
        {"name": "bathroom towel rack", "w": 0.60, "d": 0.15, "h": 0.50, "above": 1.00}],
    "Lamps and lights": [
        {"name": "floor lamp", "kind": "prop", "w": 0.40, "d": 0.40, "h": 1.60},
        {"name": "table lamp", "kind": "prop", "w": 0.25, "d": 0.25, "h": 0.50, "above": 0.55},
        {"name": "pendant light", "kind": "prop", "w": 0.45, "d": 0.45, "h": 0.40, "ceiling": True, "drop": 0.60},
        {"name": "ceiling light", "kind": "prop", "w": 0.40, "d": 0.40, "h": 0.10, "ceiling": True}],
}
# a fireplace's firebox: the opening cut into the side it faces, as parts of its width, height and depth, and its bottom
# above the floor as a part of its height (a 1.50 m wide, 1.20 m tall, 0.40 m deep fireplace: 0.825 m wide, 0.66 m tall,
# 0.28 m deep, its bottom 0.12 m up)
FIREBOX = {"w": 0.55, "h": 0.55, "d": 0.70, "above": 0.10}
# a ceiling: flat (the room's height everywhere) or vaulted (two slopes from the walls' tops up to a ridge); the ridge
# runs from the left wall to the right wall (the slopes rise from the front and back walls) or from the front wall to the back
CEILINGS = ("flat", "vaulted")
RIDGES = {"left_right": "from the left wall to the right wall", "front_back": "from the front wall to the back wall"}
HELPERS_FILE = "furniture_helpers.json"         # the user's own helpers, beside Studio's settings (all projects)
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
    ceiling = None if model else validate_ceiling(body.get("ceiling") or {}, room)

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
            row = {"kind": kind, "wall": wall, "from_left": _len(o.get("from_left"), what + " (length from the wall's left end)", zero=True),
                   "width": _len(o.get("width"), what + " (width)"), "height": _len(o.get("height"), what + " (height)")}
            sill = o.get("sill")
            row["sill"] = SILL[kind] if sill in (None, "") else _len(sill, what + " (sill: length from the floor up)", zero=True)
            if row["from_left"] + row["width"] > _wall_len(room, wall) + 1e-6:
                raise ValueError(f"{what} ends {units.length(row['from_left'] + row['width'])} along a wall {units.length(_wall_len(room, wall))} long")
            if row["sill"] + row["height"] > room["h"] + 1e-6:
                raise ValueError(f"{what} reaches {units.length(row['sill'] + row['height'])} up a room {units.length(room['h'])} high")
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
               "from_left": _len(it.get("from_left"), f"{name} (length from the left wall)", zero=True),
               "from_back": _len(it.get("from_back"), f"{name} (length from the back wall)", zero=True)}
        own = it.get("size") or {}
        if any(str(own.get(a) or "").strip() for a in "wdh"):
            row["size"] = {a: _len(own.get(a), f"{name} ({n})") for a, n in (("w", "width"), ("d", "depth"), ("h", "height"))}
        above = _len(it.get("above"), f"{name} (length from the floor up to its bottom)", zero=True)
        if above > 0:
            row["above"] = round(above, 4)
        size, _ = item_size(pd, row)
        fx, fy = _footprint(size, faces)
        if row["from_left"] + fx > room["w"] + 0.01 or row["from_back"] + fy > room["d"] + 0.01:
            raise ValueError(f"{name} ({units.length(fx)} by {units.length(fy)} across) does not fit there: the room is "
                             f"{units.length(room['w'])} wide and {units.length(room['d'])} deep")
        x0 = -room["w"] / 2 + row["from_left"]
        y1 = room["d"] / 2 - row["from_back"]
        top = ceiling_over(room, ceiling, x0, x0 + fx, y1 - fy, y1)
        if row.get("above", 0.0) + size["h"] > top + 0.01:
            raise ValueError(f"{name} reaches {units.length(row.get('above', 0.0) + size['h'])} up, where the ceiling is {units.length(top)} high")
        items.append(row)

    out = {"format": FORMAT, "kind": "interior", "units": "m", "up": "+z", "front": "-y",
           "room": {a: round(float(room[a]), 4) for a in "wdh"}, "openings": openings, "items": items,
           "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if ceiling:
        out["ceiling"] = ceiling
    if model:
        out["model"] = model
    return out


def validate_ceiling(c: dict[str, Any], room: dict[str, float]) -> dict[str, Any] | None:
    """A vaulted ceiling from what was typed ({"shape", "peak", "ridge"}), in metres; None for a flat one. ValueError when
    the ridge is not above the walls' tops."""
    shape = str(c.get("shape") or "flat")
    if shape not in CEILINGS:
        raise ValueError("The ceiling is flat or vaulted")
    if shape == "flat":
        return None
    ridge = str(c.get("ridge") or "left_right")
    if ridge not in RIDGES:
        raise ValueError("The ridge runs " + " or ".join(RIDGES.values()))
    peak = _len(c.get("peak"), "The vaulted ceiling (height at the ridge)")
    if peak <= room["h"] + 0.05:
        raise ValueError(f"The vaulted ceiling's ridge ({units.length(peak)}) has to be higher than the walls "
                         f"({units.length(room['h'])}); for a ceiling the same height everywhere, pick flat")
    if peak > room["h"] + 20:
        raise ValueError(f"The vaulted ceiling's ridge is at most {units.length(room['h'] + 20)} high")
    return {"shape": "vaulted", "peak": round(peak, 4), "ridge": ridge}


def ceiling_over(room: dict[str, float], ceiling: dict[str, Any] | None, x0: float, x1: float, y0: float, y1: float) -> float:
    """The ceiling's lowest height over a footprint (left x, right x, front y, back y in the shared format)."""
    if not ceiling or ceiling.get("shape") != "vaulted":
        return room["h"]
    half = room["w"] / 2 if ceiling["ridge"] == "front_back" else room["d"] / 2
    far = max(abs(x0), abs(x1)) if ceiling["ridge"] == "front_back" else max(abs(y0), abs(y1))
    rise = (ceiling["peak"] - room["h"]) / half
    return room["h"] + rise * max(0.0, half - far)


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
    return f"The Sizes table has {label} at {units.length(room['w'])} x {units.length(room['d'])} x {units.length(room['h'])}."


# ---- saving ----------------------------------------------------------------------------------------------------------

def save(pd: Path, name: str, body: dict[str, Any]) -> dict[str, Any]:
    """Save the layout the user typed; the Sizes table takes the room's size. Returns the saved layout and a note.
    With "part_of", the set is an area of another set's room: only that and its area are kept."""
    name = str(name).strip()
    host = str(body.get("part_of") or "").strip()
    if host:
        return _save_part(pd, name, host, body.get("area") or {})
    layout = validate(pd, body, load(pd, name))
    layout["set"] = name
    a = body.get("area") or {}
    if any(str(a.get(k) or "").strip() for k in ("w", "d")):
        layout["area"] = validate_area(a, layout["room"])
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


# ---- an open-plan room: several sets in one room ---------------------------------------------------------------------

def all_layouts(pd: Path) -> dict[str, dict[str, Any]]:
    """Every set's layout in the project, by the set's name."""
    out: dict[str, dict[str, Any]] = {}
    base = pd.joinpath(*DIR)
    if not base.is_dir():
        return out
    for f in sorted(base.glob(f"*/{LAYOUT}")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and str(d.get("set") or "").strip():
            out[str(d["set"]).strip()] = d
    return out


def validate_area(a: dict[str, Any], room: dict[str, float]) -> dict[str, float]:
    """A set's area of the room, in metres: from the left wall and the back wall to its nearest edges, its width and depth."""
    area = {"from_left": _len(a.get("from_left"), "The area (length from the left wall)", zero=True),
            "from_back": _len(a.get("from_back"), "The area (length from the back wall)", zero=True),
            "w": _len(a.get("w"), "The area's width (a length)"), "d": _len(a.get("d"), "The area's depth (a length)")}
    if area["from_left"] + area["w"] > room["w"] + 0.01 or area["from_back"] + area["d"] > room["d"] + 0.01:
        raise ValueError(f"the area ({units.length(area['w'])} by {units.length(area['d'])}) does not fit there: the room is "
                         f"{units.length(room['w'])} wide and {units.length(room['d'])} deep")
    return {k: round(v, 4) for k, v in area.items()}


def parts_of(pd: Path, host: str, layouts: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """The sets that are areas of this set's room."""
    layouts = all_layouts(pd) if layouts is None else layouts
    return sorted(n for n, d in layouts.items() if str(d.get("part_of") or "").strip() == host)


def _save_part(pd: Path, name: str, host: str, area: dict[str, Any]) -> dict[str, Any]:
    if host == name:
        raise ValueError("a set cannot be part of its own room")
    layouts = all_layouts(pd)
    h = layouts.get(host) or {}
    if not h.get("room") or h.get("part_of"):
        raise ValueError(f"{host} has no room of its own: measure the room in {host}'s Room layout first")
    mine = parts_of(pd, name, layouts)
    if mine:
        raise ValueError(f"{', '.join(mine)} {'is' if len(mine) == 1 else 'are'} part of this set's room: make "
                         f"{'it its' if len(mine) == 1 else 'them their'} own room or part of {host}'s first")
    layout = {"format": FORMAT, "kind": "interior", "units": "m", "up": "+z", "front": "-y", "set": name,
              "part_of": host, "area": validate_area(area, h["room"]), "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _write(pd, name, layout)
    return {"layout": layout, "note": f"{name} is part of {host}'s room."}


def space(pd: Path, name: str) -> dict[str, Any]:
    """The room a set is in. host: the set holding the room (the set itself when it has its own room); layout: the
    room's layout (the host's); area: this set's area of it, or None (the whole room); parts: every set in the room
    with its area; missing: the host named but gone (then layout is {})."""
    lay = load(pd, name)
    host = str(lay.get("part_of") or "").strip()
    if not host:
        layouts = all_layouts(pd) if lay.get("room") else {}
        parts = {name: lay.get("area")}
        parts.update({n: layouts[n].get("area") for n in parts_of(pd, name, layouts)})
        return {"host": name, "layout": lay, "area": lay.get("area"), "parts": parts, "missing": ""}
    h = load(pd, host)
    if not h.get("room") or h.get("part_of"):
        return {"host": host, "layout": {}, "area": lay.get("area"), "parts": {}, "missing": host}
    layouts = all_layouts(pd)
    parts = {host: h.get("area")}
    parts.update({n: layouts[n].get("area") for n in parts_of(pd, host, layouts)})
    return {"host": host, "layout": h, "area": lay.get("area"), "parts": parts, "missing": ""}


def room_of(pd: Path, name: str) -> dict[str, Any]:
    """The layout of the room the set is in: its own, or the room it is part of."""
    return space(pd, name)["layout"]


def area_box(room: dict[str, float], area: dict[str, float] | None) -> tuple[float, float, float, float]:
    """The area's edges in the shared format: (left x, right x, front y, back y); the whole room without an area."""
    if not area:
        return (-room["w"] / 2, room["w"] / 2, -room["d"] / 2, room["d"] / 2)
    x0 = -room["w"] / 2 + area["from_left"]
    y1 = room["d"] / 2 - area["from_back"]
    return (x0, x0 + area["w"], y1 - area["d"], y1)


# ---- furniture helpers -------------------------------------------------------------------------------------------------

def _helpers_path() -> Path:
    import studio_paths
    return studio_paths.settings_file().parent / HELPERS_FILE


def own_helpers() -> list[dict[str, Any]]:
    """The helpers the user kept (Keep as a helper on a piece of furniture), for every project."""
    try:
        d = json.loads(_helpers_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [h for h in d if isinstance(h, dict) and h.get("name")] if isinstance(d, list) else []


def helpers() -> dict[str, list[dict[str, Any]]]:
    """The helpers by group: Studio's, then the user's own ("Mine")."""
    out = {g: [dict(h, kind=h.get("kind") or "furniture") for h in hs] for g, hs in HELPERS.items()}
    mine = own_helpers()
    if mine:
        out["Mine"] = mine
    return out


def keep_helper(it: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep a piece of furniture as one of the user's helpers (its name, kind, exact size and height above the floor);
    one of the same name is replaced."""
    name = " ".join(str(it.get("name") or "").split())[:120]
    if not name:
        raise ValueError("a helper needs a name")
    kind = str(it.get("kind") or "furniture")
    if kind not in FURNITURE_KINDS:
        raise ValueError(f"a helper is one of: {', '.join(FURNITURE_KINDS)}")
    own = it.get("size") or {}
    h = {"name": name, "kind": kind}
    h.update({a: round(_len(own.get(a), f"{name} ({n})"), 4) for a, n in (("w", "width"), ("d", "depth"), ("h", "height"))})
    above = _len(it.get("above"), f"{name} (length from the floor up to its bottom)", zero=True)
    if above > 0:
        h["above"] = round(above, 4)
    mine = [x for x in own_helpers() if x["name"].lower() != name.lower()] + [h]
    p = _helpers_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(mine, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return mine


def drop_helper(name: str) -> list[dict[str, Any]]:
    """Take one of the user's helpers away."""
    mine = [x for x in own_helpers() if x["name"].lower() != str(name or "").strip().lower()]
    p = _helpers_path()
    if p.is_file():
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(mine, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return mine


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
    host = str(load(pd, name).get("part_of") or "")
    if host:
        raise ValueError(f"{name} is part of {host}'s room: import the model or plan in {host}'s Room layout")
    k = scale_of(ext, raw, unit, width)
    room = {a: round(float(raw.get(a) or 0) * k, 4) for a in "wdh"}
    old = load(pd, name)
    if ext == ".svg":
        h = height if height not in (None, "") else (old.get("room") or {}).get("h")
        room["h"] = _len(h, "How tall the plan's walls stand")
    if not all(room[a] > 0 for a in "wdh") and ext != ".svg":
        raise ValueError("the model is flat: it has no size in one direction")
    if max(room.values()) > 2000:
        raise ValueError(f"at that scale the model is {units.length(max(room.values()))} across: check its units")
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
        ceiling = layout.get("ceiling") or {}
        if ceiling.get("shape") == "vaulted":
            out += vault_meshes(room, ceiling)
        else:
            out.append({"name": "Ceiling", "at": [0, 0, room["h"] + 0.05], "size": [room["w"] + 2 * WALL_T, room["d"] + 2 * WALL_T, 0.1],
                        "turn": 0, "mat": "ceiling", "cutaway": True})
    for it in layout.get("items") or []:
        size, src = item_size(pd, it)
        fx, fy = _footprint(size, it.get("faces") or "front")
        cx = -room["w"] / 2 + it["from_left"] + fx / 2
        cy = room["d"] / 2 - it["from_back"] - fy / 2
        out.append({"name": it["name"], "at": [round(cx, 4), round(cy, 4), round(float(it.get("above") or 0) + size["h"] / 2, 4)],
                    "size": [size["w"], size["d"], size["h"]], "turn": FACES.get(it.get("faces") or "front", 0),
                    "mat": it.get("kind") if it.get("kind") in COLOURS else "furniture", "item": True, "from": src})
        hole = firebox(it["name"], size)
        if hole:
            out[-1]["hole"] = hole
    return out


def firebox(name: str, size: dict[str, float]) -> dict[str, float] | None:
    """A fireplace's opening in the side it faces (its own width, height, depth and bottom above the floor, in metres),
    centred across it; None for anything that is not a fireplace."""
    words = re.findall(r"[a-z]+", str(name).lower())
    if not words or words[-1] not in ("fireplace", "fireplaces"):
        return None
    return {"w": round(size["w"] * FIREBOX["w"], 4), "h": round(size["h"] * FIREBOX["h"], 4),
            "d": round(size["d"] * FIREBOX["d"], 4), "above": round(size["h"] * FIREBOX["above"], 4)}


def _mesh(name: str, verts: list[tuple[float, float, float]], faces: list[tuple[int, ...]], mat: str, **kw: Any) -> dict[str, Any]:
    """A shape that is not a box, as its corners and faces; "at" and "size" are its bounding box."""
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    return dict({"name": name, "at": [round((a + b) / 2, 4) for a, b in zip(lo, hi)], "size": [round(b - a, 4) for a, b in zip(lo, hi)],
                 "turn": 0, "mat": mat, "mesh": {"verts": [[round(c, 4) for c in v] for v in verts], "faces": [list(f) for f in faces]}}, **kw)


_SLAB_FACES = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
_GABLE_FACES = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]


def vault_meshes(room: dict[str, float], ceiling: dict[str, Any]) -> list[dict[str, Any]]:
    """A vaulted ceiling: two slabs 0.1 m thick sloping from the walls' tops up to the ridge (hidden for the plan, as the
    flat ceiling is), and the two walls under the ridge's ends filled up to the slopes (gables). Blender turns the faces
    outward (their corner order is not relied on)."""
    w, d, h, peak, t = room["w"], room["d"], room["h"], ceiling["peak"], WALL_T
    along_y = ceiling["ridge"] == "front_back"
    half, run = (w / 2, d / 2) if along_y else (d / 2, w / 2)        # across the slopes; along the ridge
    low = h - (peak - h) / half * t                                  # the slope carried on over the wall's thickness
    # built as if the ridge ran along x (slopes rising from y = -half and y = +half), then turned when it runs along y
    put = (lambda a, b, z: (b, a, z)) if along_y else (lambda a, b, z: (a, b, z))
    out = []
    for side, s in (("front", -1), ("back", 1)) if not along_y else (("left", -1), ("right", 1)):
        e, r = s * (half + t), 0.0                                   # the eave (outside the wall) and the ridge, across
        base = [(-run - t, e, low), (-run - t, r, peak), (run + t, r, peak), (run + t, e, low)]
        verts = [put(a, b, z) for a, b, z in base] + [put(a, b, z + 0.1) for a, b, z in base]
        out.append(_mesh(f"Ceiling_{side}", verts, _SLAB_FACES, "ceiling", cutaway=True))
    ends = ("front", "back") if along_y else ("left", "right")
    for wall, s in zip(ends, (-1, 1)):
        a0, a1 = s * run, s * (run + t)                              # the wall's inner and outer faces, along the ridge
        tri = [(-half - t, h), (0.0, peak + 0.1), (half + t, h)]
        verts = [put(a0, b, z) for b, z in tri] + [put(a1, b, z) for b, z in tri]
        out.append(_mesh(f"Gable_{wall}", verts, _GABLE_FACES, "wall"))
    return out


def _lens(span: float, dist: float) -> float:
    """The lens (36 mm wide sensor) that sees `span` metres across at `dist` metres, 14 to 35 mm."""
    if dist <= 0:
        return 24.0
    return round(min(35.0, max(14.0, 36.0 * dist / max(span, 0.1))), 1)


def angles(room: dict[str, float], area: dict[str, float] | None = None
           ) -> dict[str, tuple[tuple[float, float, float], tuple[float, float, float], float, str]]:
    """Step 13's five 3D camera places in this room (blender_runner.SET_ANGLES' keys): eye height 1.45 m, inside the
    walls; the plan from above the room with the ceiling left out. With an area (a set that is part of an open-plan
    room) they stand in and look at that area, as if it were the room; nothing stops the view at its edges."""
    if area:
        x0, x1, y0, y1 = area_box(room, area)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        sub = angles({"w": x1 - x0, "d": y1 - y0, "h": room["h"]})
        move = lambda p: (round(p[0] + cx, 4), round(p[1] + cy, 4), p[2])      # noqa: E731
        return {k: (move(v[0]), move(v[1]), v[2], v[3]) for k, v in sub.items()}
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
    """A layout to build the set from (Step 13's 3D angles then use it, not the stock room): its own room, or the
    room it is part of."""
    lay = room_of(pd, name)
    return bool(lay.get("room")) and all(float(lay["room"].get(a) or 0) > 0 for a in "wdh")


# ---- the page --------------------------------------------------------------------------------------------------------

def _url(slug: str, pd: Path, p: Path) -> str:
    return f"/file/{slug}/{p.relative_to(pd).as_posix()}?v={int(p.stat().st_mtime)}"


def state(pd: Path, slug: str, name: str) -> dict[str, Any]:
    """Everything the Room layout panel shows: the layout (or the room's size from the Sizes table to start from),
    the furniture the Sizes table knows, and the plan, view and model built last (and whether the layout changed since)."""
    f = folder(pd, name)
    lay = load(pd, name)
    sp = space(pd, name)
    hf = folder(pd, sp["host"])                       # room.glb and room.blend are the room's, kept by the set holding it
    built = {}
    glb = hf / "room.glb"
    for key, fn in (("plan", "plan.png"), ("view", "view.png")):
        p = f / fn
        if p.is_file():
            built[key] = _url(slug, pd, p)
    if glb.is_file():
        built["glb"] = f"/download/{slug}/{glb.relative_to(pd).as_posix()}"
        built["at"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(glb.stat().st_mtime))
    newest = max([(x / LAYOUT).stat().st_mtime for x in (f, hf) if (x / LAYOUT).is_file()] or [0])
    built["stale"] = bool(lay) and (not glb.is_file() or not (f / "view.png").is_file() or newest > glb.stat().st_mtime
                                    or newest > (f / "view.png").stat().st_mtime)
    layouts = all_layouts(pd)
    shared = {"part_of": str(lay.get("part_of") or ""), "area": lay.get("area") or None, "missing": sp["missing"],
              "room": (sp["layout"] or {}).get("room") or {}, "parts": parts_of(pd, name, layouts),
              "others": sorted(n for n, d in layouts.items() if n != name and d.get("room") and not d.get("part_of")),
              "in_room": sorted(n for n in sp["parts"] if n != name)}
    sizes = [{"name": it["name"], "kind": it.get("kind") or "prop", "size": it.get("size") or {}}
             for it in z.load(pd).get("items") or [] if it.get("kind") in FURNITURE_KINDS]
    items = []
    for it in lay.get("items") or []:
        size, src = item_size(pd, it)
        items.append(dict(it, shown=size, size_from=src))
    imports = sorted(p.name for p in import_dir(pd, name).glob("*") if p.is_file()) if import_dir(pd, name).is_dir() else []
    return {"set": name, "layout": dict(lay, items=items) if lay else {}, "start_room": room_from_sizes(pd, name), "shared": shared,
            "sizes": sizes, "built": built, "imports": imports, "walls": list(WALLS), "faces": list(FACES),
            "openings": list(OPENINGS), "units": list(UNITS), "model_exts": sorted(MODEL_EXTS) + list(PLAN_EXTS),
            "needs_addon": NEEDS_ADDON, "kinds": list(FURNITURE_KINDS), "helpers": helpers(),
            "ridges": RIDGES}
