"""What a 3D set is built from: the place named by the set (an open field, a burrow, a kitchen), read from its name and
description, and the Blender code that builds it.

Until 2026-12-14 every set was the same indoor living room, so an open field and a fox's burrow rendered alike.

    set_features(name, text)   {kind: outdoor | tunnel, ground, grass_h, trees, ...}; {} for an indoor room
    room_features(text)        the furniture and colours of an indoor room beyond blender_runner's own list
    angles_for(features)       the five cameras, placed for that kind of set
    describe(features)         one line saying what was built, shown to the user
    BPY_SET_BUILDERS           Blender helpers (_build_outdoor, _build_tunnel), after blender_runner's common helpers
"""
from __future__ import annotations

import re
from typing import Any

_NEG = r"\b(?:no|not|without|free of|devoid of|never)\s+(?:\w+\s+){0,2}"
_INDOOR = (r"room|bedroom|kitchen|hallway|corridor|office|cockpit|cabin|shop|store|bar|diner|restaurant|cafe|library|"
           r"classroom|school|hospital|church|garage|attic|basement|bathroom|apartment|house|lobby|studio|warehouse|"
           r"factory|lab|laboratory|elevator|interior|indoors?|workshop|bakery|theat(?:er|re)|lantern room")
_OUTDOOR = (r"field|meadow|prairie|grassland|savannah?|plains?|pasture|farmland|clearing|forest|woods?|woodland|jungle|"
            r"desert|dunes?|beach|shore|coast|cliffs?|hills?|hillside|mountains?|valley|canyon|park|garden|yard|backyard|"
            r"lawn|street|road|alley|highway|sidewalk|parking lot|town square|plaza|rooftop|river|riverbank|lake|"
            r"lakeside|pond|ocean|sea|swamp|marsh|snowfield|tundra|glacier|countryside|outdoors?|exterior|dip|hollow|ridge|"
            r"trail|campsite|cemetery|orchard|vineyard|harbou?r|dock|pier")
_TUNNEL = r"burrow|den|warren|tunnel|cave|cavern|mine|mineshaft|sewer|catacombs?|lair|crypt|grotto"


def _has(words: str, text: str) -> bool:
    """One of the words is in the text and is not ruled out there ("no trees")."""
    return any(not re.search(_NEG + r"$", text[max(0, m.start() - 40):m.start()])
               for m in re.finditer(rf"\b(?:{words})\b", text))


def set_kind(name: str, text: str = "") -> str:
    """outdoor, tunnel or room. The set's name decides ("INT. BURROW", "OPEN FIELD"); its description only when the
    name says nothing: a kitchen with a garden outside its window is still a room."""
    n, t = str(name or "").lower(), str(text or "").lower()
    prefix = re.match(r"\s*(int|ext)\b", n)
    if _has(_TUNNEL, n):
        return "tunnel"
    if prefix and prefix.group(1) == "ext":
        return "outdoor"
    if _has(_INDOOR, n):
        return "room"
    if prefix:
        return "tunnel" if _has(_TUNNEL, t) else "room"
    if _has(_OUTDOOR, n):
        return "outdoor"
    if _has(_TUNNEL, t):
        return "tunnel"
    return "outdoor" if _has(_OUTDOOR, t) and not _has(_INDOOR, t) else "room"


def is_space(text: str, on_earth: bool) -> bool:
    """Space or another world. "moon" and "space" alone do not make it one when the place is already known: a field
    under the moon, an open space in the woods."""
    sure = r"saturn|titan|outer space|cockpit|spaceships?|spacecraft|rockets?|orbit|lunar|surface of the moon|moon base"
    return _has(sure, text) or (not on_earth and _has(r"moon|space", text))


def _light(t: str) -> str:
    for mood, words in (("night", r"night|midnight|moonlit|moonlight"),
                        ("sunset", r"sunset|sunrise|dusk|dawn|golden hour|golden (?:day)?light|late[- ]afternoon|low sun|evening"),
                        ("grey", r"overcast|cloudy|stormy?|rain|rainy|fog|foggy|mist|misty|gloomy")):
        if _has(words, t):
            return mood
    return "day"


def set_features(name: str, text: str = "") -> dict[str, Any]:
    kind = set_kind(name, text)
    if kind == "room":
        return {}
    t = f"{name} {text}".lower()
    light = _light(t)
    if kind == "tunnel":
        return {
            "kind": "tunnel", "light": light,
            "stone_ceiling": bool(re.search(
                r"\b(?:stone|slab|rock)\b[^.;]{0,50}\b(?:ceiling|roof|overhead)\b"
                r"|\b(?:ceiling|roof)\b[^.;]{0,30}\b(?:stone|slab|rock)\b", t)),
            "walls": "rock" if _has(r"cave|cavern|mine|mineshaft|grotto|crypt|catacombs?|sewer", t) else "earth",
            "roots": _has(r"roots?", t),
            "narrow": not _has(r"cavern|vast|huge|wide|large", t),
        }
    ground = next((g for g, words in (
        ("snow", r"snow|snowy|snowfield|tundra|glacier|ice|icy"),
        ("sand", r"desert|dunes?|beach|sand|sandy|shore"),
        ("road", r"street|road|alley|highway|sidewalk|parking lot|town square|plaza|rooftop|city|asphalt|pavement"),
        ("grass", r"grass|grassy|grasses|grassland|meadow|field|prairie|pasture|lawn|park|garden|yard|backyard|savannah?"),
        ("dirt", r"dirt|mud|muddy|earth|soil|canyon|farmland|trail")) if _has(words, t)), "grass")
    tall = _has(r"tall|waist[- ]high|knee[- ]high|long grass|overgrown|wheat|reeds", t)
    return {
        "kind": "outdoor", "light": light, "ground": ground,
        "grass_h": (0.85 if tall else 0.12) if ground == "grass" else 0.0,
        "gold": _has(r"gold|golden|dry|straw|yellow|wheat|amber|autumn", t),
        "forest": _has(r"forest|woods?|woodland|jungle|orchard", t),
        "trees": _has(r"trees?|oaks?|pines?|park|garden|yard|backyard", t),
        "treeline": _has(r"tree[- ]?line|distant trees|edge of the (?:forest|woods)", t),
        "hills": _has(r"hills?|hillside|mountains?|valley|canyon|cliffs?|ridge|peaks?", t),
        "water": _has(r"river|riverbank|lake|lakeside|pond|ocean|sea|beach|shore|coast|harbou?r|pier|dock|swamp|marsh", t),
        "buildings": _has(r"street|alley|city|town|buildings?|village|town square|plaza|rooftop|houses?", t),
        "stone": _has(r"stones?|rocks?|boulders?|slab", t),
        "dip": _has(r"dip|hollow|ditch|depression|pit|crater", t),
        "fence": _has(r"fences?|fenced", t),
        "sun": "right" if re.search(r"\bsun\b[^.;,]{0,20}\bright\b|\bright\b[^.;,]{0,12}\bsun\b", t) else "left",
    }


_COLOURS = {
    "white": (0.86, 0.86, 0.84), "cream": (0.86, 0.80, 0.66), "gray": (0.48, 0.49, 0.51), "grey": (0.48, 0.49, 0.51),
    "black": (0.07, 0.07, 0.08), "brown": (0.36, 0.23, 0.14), "red": (0.55, 0.13, 0.11), "green": (0.22, 0.40, 0.25),
    "blue": (0.22, 0.36, 0.56), "teal": (0.14, 0.42, 0.44), "yellow": (0.84, 0.70, 0.30), "orange": (0.80, 0.42, 0.16),
    "pink": (0.82, 0.55, 0.58), "purple": (0.40, 0.26, 0.50), "beige": (0.76, 0.68, 0.54), "brick": (0.50, 0.24, 0.17),
    "concrete": (0.46, 0.46, 0.45), "wood": (0.42, 0.28, 0.17), "wooden": (0.42, 0.28, 0.17), "stone": (0.42, 0.41, 0.39),
    "tile": (0.72, 0.74, 0.74), "tiled": (0.72, 0.74, 0.74), "marble": (0.82, 0.81, 0.79),
}


def _colour_of(part: str, text: str) -> tuple[float, float, float] | None:
    """The colour or material said of a part, in one phrase: "pale green walls", "walls of red brick"."""
    words = "|".join(_COLOURS)
    m = (re.search(rf"\b({words})\s+(?:\w+\s+)?(?:{part})\b", text)
         or re.search(rf"\b(?:{part})\b[^.;,]{{0,24}}?\b({words})\b", text))
    return _COLOURS[m.group(1)] if m else None


def room_features(text: str) -> dict[str, Any]:
    t = str(text or "").lower()
    return {
        "has_rug": _has(r"rug|carpet|living room|bedroom", t),
        "has_desk": _has(r"desk|office|workbench|workshop", t),
        "has_counter": _has(r"counter|kitchen|bar|diner|cafe|bakery|shop|store", t),
        "has_shelves": _has(r"shelf|shelves|bookcase|bookshelf|bookshelves|library", t),
        "has_fireplace": _has(r"fireplace|hearth", t),
        "wall_rgb": _colour_of(r"walls?", t),
        "floor_rgb": _colour_of(r"floors?|floorboards?", t),
    }


# angle: (camera position, target, lens)
_OUT_ANGLES = {
    "wide": ((0.0, -9.5, 2.1), (0.0, 4.0, 1.0), 26.0),
    "reverse": ((0.0, 9.5, 2.1), (0.0, -4.0, 1.0), 26.0),
    "corner": ((-8.0, -7.0, 2.4), (1.5, 2.0, 0.8), 28.0),
    "ots": ((-3.4, -3.6, 1.6), (1.2, 2.4, 0.5), 40.0),
    "top_down": ((0.0, -1.0, 17.0), (0.0, 0.2, 0.0), 28.0),
}
_TUN_ANGLES = {
    "wide": ((0.0, -4.6, 0.95), (0.0, 3.0, 0.75), 20.0),
    "reverse": ((0.0, 2.6, 0.85), (0.0, -6.0, 0.85), 20.0),
    "corner": ((-0.8, -3.4, 1.05), (0.6, 2.2, 0.45), 20.0),
    "ots": ((0.75, 1.9, 0.9), (-0.5, -3.5, 0.5), 24.0),
    "top_down": ((0.0, -0.8, 15.0), (0.0, -0.5, 0.0), 35.0),
}


def angles_for(features: dict[str, Any], room_angles: dict[str, Any]) -> dict[str, Any]:
    """{angle: (camera position, target, lens, label)}: the room's own list, moved for an outdoor place or a tunnel."""
    own = {"outdoor": _OUT_ANGLES, "tunnel": _TUN_ANGLES}.get(str(features.get("kind") or ""))
    if own is None:
        return dict(room_angles)
    size = 2.2 if features["kind"] == "tunnel" and not features.get("narrow", True) else 1.0     # a cavern is larger
    out = {}
    for key, (_pos, _tgt, _lens, label) in room_angles.items():
        pos, tgt, lens = own[key]
        out[key] = ((pos[0] * size, pos[1], pos[2] * size), (tgt[0] * size, tgt[1], tgt[2] * size), lens, label)
    return out


def describe(features: dict[str, Any]) -> str:
    f = features
    if f.get("is_space"):
        return "space: a moon surface with a ringed planet"
    if f.get("kind") == "tunnel":
        parts = [f"{'narrow' if f['narrow'] else 'wide'} {f['walls']} tunnel", "flat stone ceiling" if f["stone_ceiling"] else "",
                 "roots" if f["roots"] else "", "light at the entrance"]
        return "underground: " + ", ".join(p for p in parts if p)
    if f.get("kind") == "outdoor":
        ground = f["ground"]
        if ground == "grass":
            ground = f"{'tall ' if f['grass_h'] > 0.3 else 'short '}{'golden' if f['gold'] else 'green'} grass"
        names = (("forest", "forest"), ("trees", "trees"), ("treeline", "distant treeline"), ("hills", "hills"),
                 ("water", "water"), ("buildings", "buildings"), ("stone", "flat stone"), ("dip", "a dip in the ground"),
                 ("fence", "fence"))
        light = {"night": "night", "sunset": "low warm sun", "grey": "grey sky"}.get(str(f.get("light")), "daylight")
        return "outdoors: " + ", ".join([ground, *(w for k, w in names if f.get(k)), light])
    made = [k[4:].replace("_", " ") for k, v in f.items() if k.startswith("has_") and v]
    return "a room with " + ", ".join(made) if made else "an empty room: the description names no furniture or place it can build"


BPY_SET_BUILDERS = r'''
import random

def _mesh(name, verts, faces, mat, smooth=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    _assign_mat(obj, mat)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    return obj

def _tree(x, y, h, m_trunk, m_leaf, rng):
    _add_cyl("Tree_Trunk", (x, y, h * 0.22), h * 0.035, h * 0.46, m_trunk)
    for _ in range(3):
        ball = _add_sphere("Tree_Leaves", (x + rng.uniform(-.12, .12) * h, y + rng.uniform(-.12, .12) * h, h * rng.uniform(.55, .8)),
                           h * rng.uniform(.17, .25), m_leaf)
        ball.scale = (1.0, 1.0, 1.15)

def _build_outdoor(f):
    rng = random.Random(7)
    g = f.get("ground", "grass")
    gold = f.get("gold")
    col = {"grass": (0.34, 0.25, 0.09) if gold else (0.10, 0.20, 0.06), "sand": (0.72, 0.56, 0.35), "snow": (0.86, 0.89, 0.94),
           "road": (0.13, 0.13, 0.14), "dirt": (0.27, 0.18, 0.11)}[g]
    m_ground = _make_mat("Ground", col, roughness=0.95)
    rough = 0.0 if g == "road" else (0.35 if g == "sand" else 0.10)

    def height(x, y):
        z = rough * math.sin(x * 0.23 + 1.0) * math.cos(y * 0.19) * min(1.0, math.hypot(x, y) / 14.0)
        if f.get("dip"):
            z -= 0.9 * math.exp(-((x / 2.6) ** 2 + (y / 2.2) ** 2))
        return z

    n, size = 110, 70.0
    # finer near the middle, where the cameras are
    axis = [math.copysign(abs(t) ** 1.8, t) * size for t in (2.0 * i / n - 1.0 for i in range(n + 1))]
    verts = [(x, y, height(x, y)) for y in axis for x in axis]
    faces = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(n) for i in range(n)]
    _mesh("Ground_Terrain", verts, faces, m_ground, smooth=True)

    if f.get("stone"):
        slab = _add_box("Flat_Stone", (0.0, 0.0, height(0.0, 0.0) + (-0.13 if f.get("flush") else 0.14)), (1.9, 1.3, 0.30), _make_mat("Stone", (0.33, 0.34, 0.35), roughness=0.9))
        bev = slab.modifiers.new("Soft", "BEVEL")
        bev.width, bev.segments = 0.09, 2

    gh = float(f.get("grass_h") or 0.0)
    if g == "grass" and gh > 0:
        shades = [(0.62, 0.45, 0.14), (0.52, 0.36, 0.10), (0.72, 0.56, 0.22)] if gold else [(0.16, 0.32, 0.08), (0.11, 0.25, 0.06), (0.24, 0.40, 0.12)]
        for si, sh in enumerate(shades):
            v, fc = [], []
            for _ in range(15000):
                r = (24.0 if rng.random() < 0.55 else 10.0) * math.sqrt(rng.random())
                a = rng.uniform(0, math.tau)
                x, y = r * math.cos(a), r * math.sin(a)
                # shorter round the middle, so the stone, the dip and the ground there can be seen
                clear = min(1.0, max(0.0, (math.hypot(x / 1.35, y) - 0.9) / 2.6)) if f.get("stone") or f.get("dip") else 1.0
                if clear <= 0.02:
                    continue
                h = gh * (0.25 + 0.75 * clear) * rng.uniform(0.7, 1.15)
                w = 0.010 + 0.012 * gh + 0.0012 * r
                d = rng.uniform(0, math.tau)
                dx, dy = math.cos(d) * w, math.sin(d) * w
                lx, ly = rng.gauss(0.10, 0.14) * h, rng.gauss(0, 0.14) * h
                z = height(x, y) - 0.02
                b = len(v)
                v += [(x - dx, y - dy, z), (x + dx, y + dy, z), (x + lx * .4 + dx * .6, y + ly * .4 + dy * .6, z + h * .6), (x + lx, y + ly, z + h)]
                fc += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
            _mesh(f"Grass_{si}", v, fc, _make_mat(f"Grass{si}", sh, roughness=0.9))

    m_trunk = _make_mat("Trunk", (0.16, 0.10, 0.06), roughness=0.95)
    m_leaf = _make_mat("Leaves", (0.45, 0.24, 0.06) if (gold and f.get("forest")) else (0.08, 0.17, 0.06), roughness=0.95)
    if f.get("treeline"):
        for i in range(90):
            a = math.tau * i / 90 + rng.uniform(-.02, .02)
            r = rng.uniform(46, 54)
            s = _add_sphere("Treeline", (r * math.cos(a), r * math.sin(a), 1.0), rng.uniform(2.2, 3.6), m_leaf)
            s.scale = (1.0, 1.0, rng.uniform(0.8, 1.25))
    if f.get("forest"):
        placed = 0
        while placed < 55:
            x, y = rng.uniform(-26, 26), rng.uniform(-26, 26)
            if math.hypot(x, y) < 4.0 or abs(x) < 1.6 or math.hypot(x + 8.0, y + 7.0) < 2.5:
                continue                                 # the middle and the cameras stay free
            _tree(x, y, rng.uniform(5.5, 9.0), m_trunk, m_leaf, rng)
            placed += 1
    elif f.get("trees"):
        for x, y, h in ((-6.5, 6.0, 5.5), (7.5, 8.0, 6.5), (10.0, -5.0, 6.0), (-11.0, -1.0, 5.0)):
            _tree(x, y, h, m_trunk, m_leaf, rng)
    if f.get("hills"):
        m_hill = _make_mat("Hills", tuple(c * 0.75 for c in col), roughness=1.0)
        for i in range(14):
            a = math.tau * i / 14
            s = _add_sphere("Hill", (62 * math.cos(a), 62 * math.sin(a), -2.0), rng.uniform(13, 20), m_hill)
            s.scale = (1.25, 1.25, rng.uniform(0.45, 0.95))
    if f.get("water"):
        _add_box("Water", (0.0, 34.0, 0.16), (140.0, 46.0, 0.30), _make_mat("Water", (0.06, 0.20, 0.28), roughness=0.08, metallic=0.2))
    if f.get("buildings"):
        m_walk = _make_mat("Sidewalk", (0.42, 0.42, 0.42), roughness=0.95)
        m_win = _make_mat("Windows", (0.75, 0.68, 0.45) if f.get("light") in ("night", "sunset") else (0.35, 0.45, 0.55), roughness=0.2, emission=0.5)
        for side in (-1, 1):
            _add_box("Sidewalk", (side * 9.6, 0.0, 0.07), (2.4, 80.0, 0.14), m_walk)
            y = -38.0
            while y < 38.0:
                w, h = rng.uniform(6, 9), rng.uniform(6, 14)
                tone = rng.uniform(0.22, 0.5)
                _add_box("Building", (side * 14.8, y + w / 2, h / 2), (8.0, w - 0.3, h), _make_mat("Facade", (tone, tone * rng.uniform(.75, .95), tone * rng.uniform(.6, .9))))
                for k in range(int(h // 3)):
                    for wy in (0.28, 0.72):
                        _add_box("Window", (side * 10.78, y + w * wy, 1.7 + k * 3.0), (0.08, 1.1, 1.4), m_win)
                y += w
    if f.get("fence"):
        m_f = _make_mat("Fence", (0.40, 0.30, 0.20), roughness=0.9)
        for i in range(-10, 11):
            _add_box("Fence_Post", (i * 2.0, 8.0, 0.6), (0.12, 0.12, 1.2), m_f)
        for z in (0.5, 0.95):
            _add_box("Fence_Rail", (0.0, 8.0, z), (40.0, 0.06, 0.12), m_f)

def _tunnel_size(f):
    """(half width, height, entrance y, end y): a burrow, or a tunnel people fit in."""
    return (1.25, 1.35, -5.0, 4.0) if f.get("narrow") else (3.6, 3.1, -5.5, 5.0)

def _build_tunnel(f):
    """A tunnel along y: closed at +y, open to the light at -y."""
    rng = random.Random(11)
    half, top, y0, y1 = _tunnel_size(f)
    rock = f.get("walls") == "rock"
    m_wall = _make_mat("TunnelWall", (0.27, 0.26, 0.26) if rock else (0.25, 0.155, 0.09), roughness=1.0)
    m_floor = _make_mat("TunnelFloor", (0.22, 0.21, 0.20) if rock else (0.20, 0.125, 0.07), roughness=1.0)
    flat = f.get("stone_ceiling")
    na, ny = 40, 70
    jit = [[rng.uniform(-1, 1) for _ in range(na + 1)] for _ in range(ny + 1)]

    def row(j):                                          # y, how far it has rounded off to the closed end, its bend
        y = y0 + (y1 - y0) * j / ny
        end = max(0.0, (j / ny - 0.80) / 0.20)
        return y, math.sqrt(max(0.0, 1.0 - end * end)), 0.18 * half * math.sin(y * 0.8)

    verts, faces = [], []
    for j in range(ny + 1):
        y, sc, bend = row(j)
        for i in range(na + 1):
            a = math.pi * i / na
            bump = 1.0 + 0.045 * jit[j][i] + 0.07 * math.sin(y * 2.3 + a * 3.0)
            x, z = math.cos(a) * half * bump * sc, max(0.0, math.sin(a)) ** 0.75 * top * bump * sc
            verts.append((x + bend, y, min(z, top * 0.86) if flat else z))
    for j in range(ny):
        for i in range(na):
            b = j * (na + 1) + i
            faces.append((b, b + 1, b + na + 2, b + na + 1))
    # "cutaway" parts are hidden for the plan seen from above, as an architect's plan has no roof
    _mesh("Tunnel_Walls", verts, faces, m_wall, smooth=True)["cutaway"] = 1
    fv, ff, nx = [], [], 18
    for j in range(ny + 1):
        y = y0 - 3.0 + (y1 - y0 + 3.2) * j / ny
        for i in range(nx + 1):
            fv.append(((2.0 * i / nx - 1.0) * half * 1.35, y, 0.03 * half * rng.uniform(-1, 1)))
    for j in range(ny):
        for i in range(nx):
            b = j * (nx + 1) + i
            ff.append((b, b + 1, b + nx + 2, b + nx + 1))
    _mesh("Tunnel_Floor", fv, ff, m_floor, smooth=True)
    for side in (-1, 1):                                 # the foot of the walls, which stays in the plan
        wv, wf = [], []
        for j in range(ny + 1):
            y, sc, bend = row(j)
            x, out = side * half * 1.07 * sc + bend, side * 0.35 * half
            wv += [(x, y, -0.05), (x + out, y, -0.05), (x, y, top * 0.3), (x + out, y, top * 0.3)]
        for j in range(ny):
            b = 4 * j
            wf += [(b, b + 4, b + 6, b + 2), (b + 2, b + 6, b + 7, b + 3), (b + 1, b + 3, b + 7, b + 5)]
        _mesh("Tunnel_Side", wv, wf, m_wall)
    if flat:
        slab = _add_box("Stone_Ceiling", (0.0, (y0 + y1) / 2 - 0.3, top * 0.86), (half * 1.9, (y1 - y0) * 0.86, 0.10 * half),
                        _make_mat("SlabStone", (0.30, 0.30, 0.29), roughness=0.85))
        slab["cutaway"] = 1
    if f.get("roots"):
        m_root = _make_mat("Root", (0.15, 0.095, 0.055), roughness=0.95)
        for k in range(26):
            y = rng.uniform(y0 + 0.6, y1 - 1.6)
            side = rng.choice((-1, 1))
            off = side * half * rng.uniform(0.55, 0.92)
            x = off + 0.18 * half * math.sin(y * 0.8)
            z = top * (0.85 if flat else 0.92) * math.sqrt(max(0.05, 1 - (off / (half * 1.1)) ** 2))
            cu = bpy.data.curves.new("Root", "CURVE")
            cu.dimensions = "3D"
            cu.bevel_depth = 0.007 * half * rng.uniform(0.6, 1.5)
            sp = cu.splines.new("POLY")
            sp.points.add(5)
            for q in range(6):
                sp.points[q].co = (x, y, z, 1)
                x, y, z = x + rng.uniform(-.09, .06) * half * side, y + rng.uniform(-.12, .12) * half, z - rng.uniform(.04, .13) * top
            ob = bpy.data.objects.new("Root", cu)
            bpy.context.collection.objects.link(ob)
            _assign_mat(ob, m_root)
            ob["cutaway"] = 1

def _light_set(f):
    """The light of an outdoor place (a sun and a sky) or of a tunnel (daylight from its entrance)."""
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
    sky, amb, sun_col, power, elev = {
        "day": ((0.36, 0.58, 0.86), 0.9, (1.0, 0.96, 0.90), 3.2, 50),
        "sunset": ((0.92, 0.62, 0.36), 0.75, (1.0, 0.72, 0.42), 3.6, 14),
        "grey": ((0.55, 0.59, 0.63), 0.9, (0.9, 0.95, 1.0), 1.0, 55),
        "night": ((0.015, 0.025, 0.07), 0.9, (0.55, 0.68, 1.0), 0.55, 40),
    }[f.get("light", "day")]
    if bg:
        bg.inputs["Color"].default_value = (*sky, 1.0)
        bg.inputs["Strength"].default_value = amb
    if f.get("kind") == "tunnel":
        half, top, y0, _y1 = _tunnel_size(f)
        if bg:                                           # the sky is seen through the entrance, but does not light the walls inside
            nt = world.node_tree
            ray, mix = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMapRange")
            mix.inputs["To Min"].default_value, mix.inputs["To Max"].default_value = 0.07, amb
            nt.links.new(ray.outputs["Is Camera Ray"], mix.inputs["Value"])
            nt.links.new(mix.outputs["Result"], bg.inputs["Strength"])
        for name, loc, energy, rgb, aim in (
                ("Entrance_Light", (0.0, y0 - 0.4, top * 0.75), 210.0, sun_col, (0.0, 2.0, 0.2)),
                ("Deep_Fill", (0.0, 2.2, top * 0.6), 14.0, (0.75, 0.85, 1.0), (0.0, -2.0, 0.2))):
            bpy.ops.object.light_add(type="AREA", location=loc)
            lo = bpy.context.active_object
            lo.name = name
            lo.data.energy = energy * half / 1.25
            lo.data.color = rgb
            lo.data.size = half
            lo.rotation_euler = (Vector(aim) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        return
    bpy.ops.object.light_add(type="SUN", location=(0, 0, 20))
    sun = bpy.context.active_object
    sun.name = "Sun"
    sun.data.energy = power
    sun.data.color = sun_col
    sun.data.angle = math.radians(2.0)
    az = math.radians(-20 if f.get("sun") == "right" else 200)      # a little behind the wide camera
    el = math.radians(elev)
    d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
    sun.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
'''
