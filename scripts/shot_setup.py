"""Step 18's Shot setup: a shot laid out in its set's measured 3D room (Step 13 Room layout) before its keyframe is drawn.

What the user sets, and where it is kept (keyframes/setup/shot_setup.json):
  - per scene, where each character and prop is ("places"): the length from the left wall and from the back wall to the
    middle of where it stands, which way it faces, standing / sitting / lying, what it is on and what it holds. One place per
    scene, so everyone stays put from shot to shot.
  - per shot: the camera (one of the room's camera places, aimed at somebody with the shot's framing, then turned, moved
    closer, raised or zoomed), the one moment each character holds in the picture, which Step 12 view of each character is
    used, and the model that draws (FLUX.2 Klein, or Qwen-Image-Edit drawing over the guide).
Nothing set is a first guess from the shot list and the room's furniture ("guessed": true); the user's own always wins.

What Studio makes from it (keyframes/setup/<shot>/):
  preview.png   the room in grey from the shot's camera, with everyone as a coloured block at true size (Blender)
  set.png       the empty set drawn from that camera in the set picture's look (Qwen-Image-Edit over Blender's guides)
  guide.png     set.png with each character's Step 12 picture put where they stand, at the size the camera sees them:
                the keyframe model redraws it (image 1), so the camera, the room, the places and the sizes are kept.

Units are metres, as in set3d.py: +z up, the room centred on x = y = 0, the back wall at y = +d/2, the front wall (the
camera side) at y = -d/2, the left wall at x = -w/2. Every length is one exact number; "about" or "~" is refused.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

import set3d
import units

log = logging.getLogger(__name__)

DIR = ("keyframes", "setup")
DOC = "shot_setup.json"
SIZE = (1344, 760)                     # the guides and the drawn set: about one megapixel, 16:9
SENSOR_W = 36.0                        # Blender's camera: 36 mm wide sensor, fitted horizontally
POSES = ("stand", "sit", "lie_side", "lie_back", "lie_front", "bend", "crouch", "head_down")
# lying on the side, on the back or on the stomach (2027-01-01); a place saved before as "lie" was drawn on the back
# (a person) or on the belly (an animal), and keeps that (norm_pose)
LIE_POSES = ("lie_side", "lie_back", "lie_front")
# the poses each kind can take: bending at the waist and at the knees for people, the head down (eating, sniffing) for animals
PERSON_POSES = ("stand", "sit", *LIE_POSES, "bend", "crouch")
ANIMAL_POSES = ("stand", "sit", *LIE_POSES, "head_down")
FACINGS = ("camera", "front", "back", "left", "right")
FACE_WORDS = {"camera": "towards the camera", "front": "towards the front wall", "back": "towards the back wall",
              "left": "towards the left wall", "right": "towards the right wall"}
VIEWS = ("front", "three_quarter", "three_quarter_left", "profile", "profile_left", "back_three_quarter",
         "back_three_quarter_left", "back", "face_crop")
VIEW_WORDS = {"front": "Front", "three_quarter": "Three-quarter", "three_quarter_left": "Three-quarter (other side)",
              "profile": "Side", "profile_left": "Side (other side)", "back_three_quarter": "Back three-quarter",
              "back_three_quarter_left": "Back three-quarter (other side)", "back": "Back", "face_crop": "Face close-up"}
MODELS = {"klein": "FLUX.2 Klein (draws the keyframe from the guide and the character pictures)",
          "qwen_edit": "Qwen-Image-Edit (paints over the guide, keeping everything where it is)"}
# how much of a figure's height the framing shows (from the top of the head down): a medium close-up is head to chest
FRAMING = {"ECU": 0.12, "BCU": 0.18, "CU": 0.25, "MCU": 0.42, "MS": 0.6, "MLS": 0.85, "MWS": 0.85, "FS": 1.2, "TWOSHOT": 1.2,
           "OTS": 0.6, "POV": 1.2, "WS": 0, "LS": 0, "EWS": 0, "ELS": 0, "EST": 0, "INSERT": 0.25}
FRAMING_WORDS = {"ECU": "Extreme close-up", "BCU": "Big close-up", "CU": "Close-up", "MCU": "Medium close-up", "MS": "Medium shot",
                 "MLS": "Medium wide shot", "FS": "Full shot (head to feet)", "WS": "Wide (the whole room: not aimed)"}
SEATED = 0.62                          # a sitting person reaches this share of their height (size_guide.SEATED)
# lying: a person's body depth on the back or stomach, its shoulders' width on the side; an animal on its belly keeps its
# head up, on its back its legs are in the air
LYING = {"lie_side": 0.25, "lie_back": 0.15, "lie_front": 0.15}
ANIMAL_LYING = {"lie_side": 0.35, "lie_back": 0.45, "lie_front": 0.55}
BENT = 0.75                             # bending at the waist: the back is the top
CROUCHED = 0.6                          # bending at the knees, squatting
HEAD_DOWN = 0.8                         # an animal with its head down to the floor: its back is the top
# the share of the standing height each pose reaches (size_guide.POSE_KEEP)
POSE_HEIGHT = {"stand": 1.0, "sit": SEATED, **LYING, "bend": BENT, "crouch": CROUCHED, "head_down": HEAD_DOWN}


def norm_pose(pose: Any, animal: bool = False) -> str:
    """A saved pose as one of POSES: "lie" (before lying was split) is on the back for a person, on the belly for an animal."""
    pose = str(pose or "stand")
    if pose == "lie":
        return "lie_front" if animal else "lie_back"
    return pose


def pose_height(pose: str, animal: bool = False) -> float:
    """The share of the standing height a pose reaches."""
    if animal and pose in ANIMAL_LYING:
        return ANIMAL_LYING[pose]
    return POSE_HEIGHT.get(pose, 1.0)
SEATS = {"sofa": 0.45, "couch": 0.45, "settee": 0.45, "armchair": 0.45, "chair": 0.46, "bench": 0.45, "stool": 0.0,
         "bed": 0.0, "ottoman": 0.0, "pouf": 0.0, "step": 0.0, "stairs": 0.0}     # 0: on its top
FIGURE_COLOURS = [(0.85, 0.25, 0.22), (0.20, 0.45, 0.85), (0.20, 0.65, 0.30), (0.85, 0.60, 0.15), (0.60, 0.30, 0.75),
                  (0.15, 0.70, 0.70)]
_LOCK = threading.Lock()


# ---- the saved setup ---------------------------------------------------------------------------------------------------

def folder(pd: Path) -> Path:
    return pd.joinpath(*DIR)


def shot_folder(pd: Path, shot_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", str(shot_id))[:40] or "shot"
    return folder(pd) / safe


def load(pd: Path) -> dict[str, Any]:
    try:
        d = json.loads((folder(pd) / DOC).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    d.setdefault("scenes", {})
    d.setdefault("shots", {})
    return d


def _write(pd: Path, doc: dict[str, Any]) -> None:
    p = folder(pd) / DOC
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def update(pd: Path, fn) -> dict[str, Any]:
    """Change the saved setup under the lock: fn(doc) changes it in place."""
    with _LOCK:
        doc = load(pd)
        fn(doc)
        _write(pd, doc)
        return doc


def _len(v: Any, what: str, *, zero: bool = True) -> float:
    return set3d._len(v, what, zero=zero)


# ---- the shot, its scene and its set -------------------------------------------------------------------------------------

def shot_of(pd: Path, shot_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    from studio_app import shot_compiler
    found = shot_compiler._shot(pd, shot_id)
    if found is None:
        raise ValueError(f"shot {shot_id} is not in the shot list")
    return found


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def set_of(pd: Path, names: list[str]) -> str:
    """The Step 13 set with a room layout that one of `names` (the shot's set, the plan's place) names; "" when none."""
    have = {_key(n): n for n in set3d.all_layouts(pd)}
    for n in names:
        k = _key(n)
        if not k:
            continue
        if k in have:
            return have[k]
        k2 = re.sub(r"^(?:the|a|an) ", "", k)
        hit = next((v for kk, v in have.items() if re.sub(r"^(?:the|a|an) ", "", kk) == k2), "")
        if hit:
            return hit
    return ""


def plan(pd: Path, slug: str, shot_id: str, changes: dict[str, Any] | None = None, ctx: dict[str, Any] | None = None
         ) -> dict[str, Any]:
    from studio_app import shot_compiler
    p = shot_compiler.plan_shot(pd, slug, shot_id, ctx=ctx, changes=changes)
    if p is None:
        raise ValueError(f"shot {shot_id} is not in the shot list")
    return p


def scene_shots(pd: Path, sc_id: str) -> list[str]:
    from studio_app import shot_compiler
    sl = shot_compiler._read(pd / "shots" / "shotlist.json")
    for sc in sl.get("scenes") or []:
        if isinstance(sc, dict) and str(sc.get("id") or sc.get("scene") or "") == sc_id:
            return [f"{sc_id}-{int(sh.get('n') or i):02d}" for i, sh in enumerate(sc.get("shots") or [], 1) if isinstance(sh, dict)]
    return []


def _text(sh: dict[str, Any]) -> str:
    return " ".join(str(sh.get(k) or "") for k in ("composition", "blocking", "action", "expression"))


# ---- sizes -------------------------------------------------------------------------------------------------------------

def figure_size(pd: Path, name: str, kind: str) -> dict[str, float]:
    """A character's or a prop's size: the cast's height (Step 11 card, Step 08 Sizes table, usual), a prop's Step 08 size."""
    import item_sizes
    if kind == "character":
        from studio_app import size_guide
        info = size_guide.heights(pd).get(name.lower()) or {}
        h = float(info.get("m") or 0) or float(item_sizes.size_of(pd, name).get("h") or 0) or 1.2
        if info.get("animal"):
            return {"w": round(h * 0.5, 3), "d": round(h * 1.6, 3), "h": h, "animal": True}
        return {"w": round(max(0.2, h * 0.27), 3), "d": round(max(0.12, h * 0.15), 3), "h": h}
    s = item_sizes.size_of(pd, name)
    if all(float(s.get(a) or 0) > 0 for a in "wdh"):
        return {a: float(s[a]) for a in "wdh"}
    t = item_sizes.typical(name, "prop") or (0.3, 0.2, 0.2)
    return {"w": t[0], "d": t[1], "h": t[2]}


# ---- places: where everyone is in the room -------------------------------------------------------------------------------

def furniture(pd: Path, set_name: str) -> list[dict[str, Any]]:
    """The room's furniture as boxes: [{"name", "x", "y", "top", "faces", "size"}] in room coordinates."""
    lay = set3d.room_of(pd, set_name)
    out = []
    for b in set3d.boxes(pd, lay):
        if not b.get("item"):
            continue
        it = next((i for i in lay.get("items") or [] if i["name"] == b["name"]), {})
        out.append({"name": b["name"], "x": b["at"][0], "y": b["at"][1], "top": b["at"][2] + b["size"][2] / 2,
                    "size": b["size"], "faces": it.get("faces") or "front"})
    return out


def _seat(piece: dict[str, Any]) -> float:
    words = _key(piece["name"]).split()
    for w in reversed(words):
        w = w.rstrip("s") if w.endswith("s") and w.rstrip("s") in SEATS else w
        if w in SEATS:
            return SEATS[w] or piece["top"]
    return min(piece["top"], 0.5)


def _pronoun_subject(sent: str) -> bool:
    return bool(re.match(r"(?i)\s*(?:he|she|it|they|his|her)\b", sent))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if s.strip()]


def _mentions(sent: str, name: str) -> bool:
    import cast_records
    bare = cast_records.bare_name(name)
    first = bare.split()[0] if bare else name
    return bool(re.search(rf"(?i)\b(?:{re.escape(bare)}|{re.escape(first)})\b", sent))


def _lie_of(low: str, animal: bool) -> str:
    """Which way a lying figure lies, from the shot's words: on its back, its stomach or its side; said no way, a person
    lies on the back and an animal on its belly (as drawn before lying was split)."""
    own = r"(?:his|her|its|their|the)"
    if re.search(rf"\b(?:on {own} back|face up|facing up|belly up|tummy up|paws in the air)\b", low):
        return "lie_back"
    if re.search(rf"\b(?:on {own} (?:stomach|belly|tummy|front|chest)|face ?down|prone)\b", low):
        return "lie_front"
    if re.search(rf"\b(?:on {own} side|curled up|stretched out on {own} side)\b", low):
        return "lie_side"
    return "lie_front" if animal else "lie_back"


def guess_places(pd: Path, set_name: str, figures: list[tuple[str, str]], texts: list[str]) -> dict[str, dict[str, Any]]:
    """First guesses of where each (name, kind) is, from the shot list's words and the room's furniture: "sits on the sofa"
    puts him on the sofa, "by the window" in front of it; the rest spread across the middle of the room (or of the set's
    area of an open-plan room), facing the front wall."""
    sp = set3d.space(pd, set_name)
    room = sp["layout"]["room"]
    x0, x1, y0, y1 = set3d.area_box(room, sp["area"])
    pieces = furniture(pd, set_name)
    ops = sp["layout"].get("openings") or []
    sents = [s for t in texts for s in _sentences(t)]
    single = len([f for f in figures if f[1] == "character"]) == 1
    out: dict[str, dict[str, Any]] = {}
    free = []
    taken: set[str] = set()
    for name, kind in figures:
        mine = [s for s in sents if _mentions(s, name) or (single and kind == "character" and _pronoun_subject(s))]
        low = " ".join(mine).lower()
        pose = "stand"
        if kind == "character":
            animal = _is_animal(pd, name)
            if animal and re.search(r"\b(?:eat(?:s|ing)?|grazes|grazing|sniff(?:s|ing)?|drink(?:s|ing)?|laps? (?:up|at)|"
                                    r"lapping|head down|nose to the ground)\b", low):
                pose = "head_down"
            elif re.search(r"\b(?:sits?|sitting|seated|perched|kneel(?:s|ing)?)\b", low):
                pose = "sit"
            elif re.search(r"\b(?:lies|lying|lays|laying|asleep|sleeping|sprawl(?:s|ed|ing)?|prone|curled up)\b", low):
                pose = _lie_of(low, animal)
            elif re.search(r"\b(?:crouch(?:es|ing)?|squat(?:s|ting)?|hunker(?:s|ing)?|bends? (?:his |her |their )?knees|"
                           r"bending (?:his |her |their )?knees)\b", low):
                pose = "crouch" if not animal else "sit"
            elif not animal and re.search(r"\b(?:bends? (?:over|down)|bending (?:over|down)|stoop(?:s|ing)?|"
                                          r"leans? over|leaning over|bows?|bowing)\b", low):
                pose = "bend"
        place: dict[str, Any] = {"pose": pose, "faces": "front", "on": "", "holds": "", "guessed": True}
        hit = None
        for piece in pieces:
            words = [w for w in _key(piece["name"]).split() if len(w) > 2]
            if words and re.search(rf"\b{re.escape(words[-1])}s?\b", low):
                hit = piece
                break
        if hit is None and pose == "sit":                       # seated, no seat named: the room's nearest seat
            seats = [q for q in pieces if any(w.rstrip("s") in SEATS for w in _key(q["name"]).split())
                     and x0 <= q["x"] <= x1 and y0 <= q["y"] <= y1 and q["name"] not in taken]
            hit = min(seats, key=lambda q: math.hypot(q["x"] - (x0 + x1) / 2, q["y"] - (y0 + y1) / 2), default=None)
        if hit is not None and pose != "stand":
            taken.add(hit["name"])
        if hit is not None and (pose != "stand" or re.search(rf"\bon (?:the|a|his|her) [a-z ]*{re.escape(_key(hit['name']).split()[-1])}", low)):
            place.update(x=hit["x"], y=hit["y"] - (0.1 if pose == "sit" else 0.0), on=hit["name"], faces=hit["faces"])
        elif hit is not None:                                   # by, at, near the piece: in front of it
            place.update(x=hit["x"], y=hit["y"] - hit["size"][1] / 2 - 0.45)
        else:
            op = next((o for o in ops if re.search(rf"\b{o['kind']}s?\b", low)), None)
            if op is not None:
                u = op["from_left"] + op["width"] / 2
                axes = set3d._WALL_AXES[op["wall"]]
                org, (dx, dy), (nx, ny) = axes[0](room["w"], room["d"]), axes[1], axes[2]     # n points out of the room
                place.update(x=org[0] + dx * u - nx * 0.6, y=org[1] + dy * u - ny * 0.6)
            else:
                free.append(name)
        out[name] = place
    for i, name in enumerate(free):                              # spread across the middle, side by side
        k = (i + 1) / (len(free) + 1)
        out[name].update(x=x0 + (x1 - x0) * k, y=y0 + (y1 - y0) * 0.45)
    for name, p in out.items():
        p["x"] = min(max(p["x"], -room["w"] / 2 + 0.15), room["w"] / 2 - 0.15)
        p["y"] = min(max(p["y"], -room["d"] / 2 + 0.15), room["d"] / 2 - 0.15)
        p["from_left"] = round(p.pop("x") + room["w"] / 2, 3)
        p["from_back"] = round(room["d"] / 2 - p.pop("y"), 3)
    return out


def validate_place(p: dict[str, Any], room: dict[str, float], name: str, pieces: list[dict[str, Any]],
                   animal: bool | None = None) -> dict[str, Any]:
    fl = _len(p.get("from_left"), f"{name} (length from the left wall)")
    fb = _len(p.get("from_back"), f"{name} (length from the back wall)")
    if fl > room["w"] + 1e-6 or fb > room["d"] + 1e-6:
        raise ValueError(f"{name} is outside the room: it is {units.length(room['w'])} wide and {units.length(room['d'])} deep")
    pose = norm_pose(p.get("pose"), bool(animal))
    faces = str(p.get("faces") or "front")
    if pose not in POSES:
        raise ValueError(f"{name}: standing, sitting, lying (on the side, back or stomach), bending or head down")
    if animal is True and pose not in ANIMAL_POSES:
        raise ValueError(f"{name} is an animal: standing, sitting, lying (on the side, back or stomach) or head down")
    if animal is False and pose not in PERSON_POSES:
        raise ValueError(f"{name}: head down is for animals; pick bending at the waist or at the knees")
    if faces not in FACINGS:
        raise ValueError(f"{name}: which way does it face?")
    on = str(p.get("on") or "").strip()
    if on and on not in {x["name"] for x in pieces}:
        raise ValueError(f"{name} is on {on}, which is not in the room's furniture")
    return {"from_left": round(fl, 4), "from_back": round(fb, 4), "faces": faces, "pose": pose, "on": on,
            "holds": " ".join(str(p.get("holds") or "").split())[:160], "guessed": False}


# ---- cameras -------------------------------------------------------------------------------------------------------------

def camera_places(pd: Path, set_name: str) -> dict[str, dict[str, Any]]:
    """The room's camera places (set3d_finish.cameras) and, when the set picture's camera is fitted, that camera itself."""
    import set3d_finish
    out = set3d_finish.cameras(pd, set_name)
    fit = set3d_finish.fit_ok(pd, set_name)
    if fit:
        c = fit["camera"]
        out = {"fit": {"pos": c["pos"], "rot_matrix": c["rot_matrix"], "lens": c["lens"], "label": "The set picture's camera (fitted)"},
               **out}
    return out


def _basis(cam: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(position, right, up, forward) of a camera."""
    pos = np.array(cam["pos"], float)
    if cam.get("rot_matrix"):
        r = np.array(cam["rot_matrix"], float)
        return pos, r[:, 0], r[:, 1], -r[:, 2]
    fwd = np.array(cam["tgt"], float) - pos
    fwd /= max(np.linalg.norm(fwd), 1e-9)
    side = np.cross(fwd, [0.0, 0.0, 1.0])
    if np.linalg.norm(side) < 1e-6:                                 # straight down: the picture's top is the back wall
        side = np.array([1.0, 0.0, 0.0])
    side /= np.linalg.norm(side)
    return pos, side, np.cross(side, fwd), fwd


def project(cam: dict[str, Any], xyz, size: tuple[int, int] = SIZE) -> tuple[float, float, float]:
    """Where a point of the room is in the camera's picture: (x share, y share from the top, distance ahead)."""
    pos, right, up, fwd = _basis(cam)
    d = np.array(xyz, float) - pos
    z = float(d @ fwd)
    if z <= 1e-6:
        return math.nan, math.nan, z
    f = cam["lens"] / SENSOR_W                                     # a share of the picture's width per metre at 1 m
    return 0.5 + f * float(d @ right) / z, 0.5 - f * float(d @ up) / z * size[0] / size[1], z


def _vfov_half_tan(lens: float, size: tuple[int, int] = SIZE) -> float:
    return SENSOR_W * size[1] / size[0] / 2 / lens


def _clamp(room: dict[str, float], p: np.ndarray, m: float = 0.15) -> np.ndarray:
    return np.array([min(max(p[0], -room["w"] / 2 + m), room["w"] / 2 - m), min(max(p[1], -room["d"] / 2 + m), room["d"] / 2 - m),
                     min(max(p[2], 0.2), room["h"] - 0.1)])


def figure_points(pd: Path, set_name: str, name: str, kind: str, place: dict[str, Any]) -> dict[str, Any]:
    """A placed figure in room coordinates: {"x", "y", "z0" (its bottom), "h" (standing height), "shown_h", "size", "pose"}."""
    room = set3d.room_of(pd, set_name)["room"]
    size = figure_size(pd, name, kind)
    x = -room["w"] / 2 + float(place["from_left"])
    y = room["d"] / 2 - float(place["from_back"])
    z0 = 0.0
    if place.get("on"):
        piece = next((p for p in furniture(pd, set_name) if p["name"] == place["on"]), None)
        if piece is not None:
            z0 = _seat(piece) if place.get("pose") == "sit" else piece["top"]
    pose = norm_pose(place.get("pose"), bool(size.get("animal")))
    shown = size["h"] * pose_height(pose, bool(size.get("animal")))
    return {"x": x, "y": y, "z0": z0, "h": size["h"], "shown_h": shown, "size": size, "pose": pose,
            "faces": str(place.get("faces") or "front")}


def camera(pd: Path, set_name: str, setup: dict[str, Any], figs: dict[str, dict[str, Any]], shot_type: str = "") -> dict[str, Any]:
    """The shot's camera in the room: {"pos", "tgt" or "rot_matrix", "lens", "label"}. `setup`: {"base", "aim", "framing",
    "turn" (degrees, round what it looks at), "closer" (metres; less than 0 moves back), "up" (metres), "zoom" (times)}."""
    room = set3d.room_of(pd, set_name)["room"]
    places = camera_places(pd, set_name)
    base = str(setup.get("base") or "")
    if base not in places:
        base = "fit" if "fit" in places else "wide"
    c = dict(places[base])
    label = c.get("label") or base
    aim = str(setup.get("aim") or "")
    framing = str(setup.get("framing") or re.sub(r"[^A-Z]", "", shot_type.upper()) or "MS")
    moved = any(float(setup.get(k) or 0) for k in ("turn", "closer", "up")) or float(setup.get("zoom") or 1) != 1
    if c.get("rot_matrix") and (aim or moved):                      # a fitted camera moved: as a point it looks at
        pos, _r, _u, fwd = _basis(c)
        import set3d_finish
        c = {"pos": c["pos"], "tgt": (pos + fwd * set3d_finish._reach(room, pos, fwd) * 0.6).tolist(), "lens": c["lens"]}
    lens = float(c["lens"])
    share = FRAMING.get(framing, 0.6)
    if aim in figs and share and base != "top_down":
        f = figs[aim]
        top = f["z0"] + f["shown_h"]
        seen = max(0.18, f["h"] * share)
        tgt = np.array([f["x"], f["y"], top - seen / 2 + seen * 0.05])
        pos0 = np.array(c["pos"], float)
        way = tgt[:2] - pos0[:2]
        way = way / np.linalg.norm(way) if np.linalg.norm(way) > 1e-6 else np.array([0.0, 1.0])
        if base not in ("ots", "reverse") and f.get("faces") in _FACE_VEC and share <= 0.85:
            # a closer shot sees the face: the camera stands on the side the character faces, a little to one side
            fx, fy = _FACE_VEC[f["faces"]]
            a = math.radians(20)
            way = -np.array([fx * math.cos(a) - fy * math.sin(a), fx * math.sin(a) + fy * math.cos(a)])
        dist = seen / 2 / _vfov_half_tan(lens)
        pos = np.array([tgt[0] - way[0] * dist, tgt[1] - way[1] * dist, tgt[2]])
        inside = _clamp(room, pos)
        if np.linalg.norm(inside[:2] - pos[:2]) > 1e-3:             # not room to stand back: a wider lens where it can stand
            d2 = max(0.3, float(np.linalg.norm(tgt[:2] - inside[:2])))
            lens = max(12.0, min(200.0, SENSOR_W * SIZE[1] / SIZE[0] * d2 / seen))
            pos = inside
        c = {"pos": pos.tolist(), "tgt": tgt.tolist(), "lens": lens}
        label = f"{label}, aimed at {aim}"
    elif aim in figs and base != "top_down":
        # a wide framing keeps the camera place and its lens, turned to look at the one it is aimed at
        f = figs[aim]
        c = {"pos": list(c["pos"]), "tgt": [f["x"], f["y"], f["z0"] + f["shown_h"] / 2], "lens": lens}
        label = f"{label}, turned to {aim}"
    if moved and not c.get("rot_matrix"):
        pos, tgt = np.array(c["pos"], float), np.array(c["tgt"], float)
        a = math.radians(float(setup.get("turn") or 0))
        if a:
            v = pos[:2] - tgt[:2]
            pos[:2] = tgt[:2] + np.array([v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a)])
        step = float(setup.get("closer") or 0)
        if step:
            way = tgt - pos
            n = float(np.linalg.norm(way))
            pos = pos + way / n * min(step, n - 0.3) if n > 1e-6 else pos
        pos[2] += float(setup.get("up") or 0)
        c = {"pos": _clamp(room, pos).tolist(), "tgt": tgt.tolist(), "lens": max(10.0, min(300.0, lens * float(setup.get("zoom") or 1)))}
        said = []
        t = float(setup.get("turn") or 0)
        if t:
            said.append(f"turned {abs(t):g}° {'right' if t > 0 else 'left'}")
        t = float(setup.get("closer") or 0)
        if t:
            said.append(f"{units.length(abs(t))} {'closer' if t > 0 else 'further back'}")
        t = float(setup.get("up") or 0)
        if t:
            said.append(f"{units.length(abs(t))} {'higher' if t > 0 else 'lower'}")
        t = float(setup.get("zoom") or 1)
        if t != 1:
            said.append(f"lens {'narrower' if t > 1 else 'wider'} (×{t:.2f})")
        if said:
            label += ", " + ", ".join(said)
    c["label"] = label
    c["no_ceiling"] = base == "top_down"
    return c


def guess_camera(sh: dict[str, Any], cast: list[str], places: dict[str, Any]) -> dict[str, Any]:
    """The camera the shot list's words ask for: the reverse, over the shoulder or from above when it says so, else the wide
    place; aimed at the first of the cast with the shot's framing."""
    words = f"{sh.get('angle') or ''} {sh.get('height') or ''} {sh.get('composition') or ''}".lower()
    size = re.sub(r"[^A-Z]", "", str(sh.get("type") or "").upper())
    base = "wide"
    if re.search(r"overhead|top[- ]?down|bird'?s[- ]eye", words):
        base = "top_down"
    elif size == "OTS" or "over the shoulder" in words or "over-the-shoulder" in words:
        base = "ots"
    elif "reverse" in words:
        base = "reverse"
    aim = next((n for n in cast if n in places), "")
    return {"base": base, "aim": aim if FRAMING.get(size, 0.6) else "", "framing": size or "MS", "turn": 0, "closer": 0, "up": 0,
            "zoom": 1, "guessed": True}


def validate_camera(c: dict[str, Any], places: dict[str, Any], figs: list[str]) -> dict[str, Any]:
    base = str(c.get("base") or "")
    if base not in places:
        raise ValueError("pick one of the room's camera places")
    aim = str(c.get("aim") or "")
    if aim and aim not in figs:
        raise ValueError(f"{aim} has no place in the room yet")
    framing = str(c.get("framing") or "MS").upper()
    if framing not in FRAMING:
        raise ValueError("pick a framing")

    def num(k: str, lo: float, hi: float, dflt: float) -> float:
        try:
            v = float(c.get(k) if c.get(k) not in (None, "") else dflt)
        except (TypeError, ValueError):
            raise ValueError(f"the camera's {k} is not a number") from None
        return min(max(v, lo), hi)
    return {"base": base, "aim": aim, "framing": framing, "turn": num("turn", -180, 180, 0), "closer": num("closer", -20, 20, 0),
            "up": num("up", -5, 5, 0), "zoom": num("zoom", 0.25, 4, 1), "guessed": False}


# ---- the moment each character holds --------------------------------------------------------------------------------------

_SEQUENCE = re.compile(r"(?i),?\s*\b(?:initially|at first|first|slowly|gradually|finally|eventually|then|suddenly|afterwards?)\b,?")
_FRAMING_RE = re.compile(r"(?i)\b(?:close[- ]up|wide shot|medium shot|framing|frames?|framed|two[- ]shot|establishing|"
                         r"over[- ]the[- ]shoulder|camera|lens|shot of)\b")


def moment_choices(sh: dict[str, Any], name: str, single: bool) -> list[str]:
    """The moments the shot list gives a character, one still each: every sentence with the character as its subject (the
    name, or he / she when the shot has one character), split at "then", sequence words taken out. The first is the shot's
    start, which is what the keyframe shows (Step 19 animates the rest)."""
    out: list[str] = []
    for field in ("composition", "blocking", "action"):
        for sent in _sentences(sh.get(field) or ""):
            for piece in re.split(r"(?i),?\s+(?:and then|then|before|after which)\s+", sent):
                piece = _SEQUENCE.sub("", piece).strip(" ,").rstrip(".")     # "Then he stares": "he stares"
                if not piece or _FRAMING_RE.search(piece):
                    continue
                import cast_records
                bare = cast_records.bare_name(name) or name
                if not (re.match(rf"(?i)\s*(?:{re.escape(bare)}|{re.escape(bare.split()[0])})\b", piece)
                        or (single and _pronoun_subject(piece))):
                    continue
                piece = _SEQUENCE.sub("", piece).strip(" ,")
                piece = piece[0].upper() + piece[1:] if piece else piece
                if piece and piece.lower() not in {o.lower() for o in out}:
                    out.append(piece + ".")
    return out


def moment_sentence(name: str, text: str) -> str:
    """A moment as a sentence with the character named: "He stares at the window." -> "KID stares at the window." """
    t = " ".join(str(text or "").split()).strip()
    if not t:
        return ""
    t = re.sub(r"(?i)^(?:he|she|it|they)\b", name, t)
    if not _mentions(t, name):
        t = f"{name}: {t}"
    return t if t.endswith((".", "!", "?")) else t + "."


# ---- which view of each character ---------------------------------------------------------------------------------------

_FACE_VEC = {"front": (0.0, -1.0), "back": (0.0, 1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}


def auto_view(cam: dict[str, Any], fig: dict[str, Any], faces: str, framing: str) -> str:
    """The Step 12 view that shows the character as the camera sees it: the angle between where it faces and the camera."""
    if faces == "camera":
        ang = 0.0
    else:
        fx, fy = _FACE_VEC.get(faces, (0.0, -1.0))
        cx, cy = cam["pos"][0] - fig["x"], cam["pos"][1] - fig["y"]
        n = math.hypot(cx, cy)
        ang = 0.0 if n < 1e-6 else math.degrees(math.acos(max(-1.0, min(1.0, (fx * cx + fy * cy) / n))))
    if ang > 150:
        return "back"
    if ang > 120:
        return "back_three_quarter"
    if ang > 60:
        return "profile"
    if framing in ("ECU", "BCU", "CU", "MCU") and ang <= 35:
        return "face_crop"
    return "three_quarter" if ang > 25 else "front"


def view_picture(pd: Path, name: str, view: str, outfit_tag: str = "") -> Path | None:
    """The character's Step 12 picture of that view, in the scene's outfit. Step 12 keeps the first outfit's front as
    <name>_front.png (no outfit in the name) and the views turned from it as <name>_outfit1_<view>.png, so the first outfit
    (and a scene with no outfit) takes both. Another outfit with pictures of its own takes only those: never the other
    clothes' picture of a view it lacks (shot_compiler.turnaround_view keeps the outfit first too)."""
    import character_identity
    t = pd / "assets" / "turnarounds"
    safe = character_identity.safe_char_slug(name)
    first = ("_outfit1", "")
    if outfit_tag and outfit_tag not in first and any(t.glob(f"{safe}{outfit_tag}_*.png")):
        tags: tuple[str, ...] = (outfit_tag,)
    else:
        tags = first
    for tag in tags:
        p = t / f"{safe}{tag}_{view}.png"
        if p.is_file() and p.stat().st_size > 100:
            return p
    return None


def _outfit_tag(p: Path, name: str) -> str:
    import character_identity
    views = "|".join(sorted(VIEWS, key=len, reverse=True))
    m = re.match(rf"{re.escape(character_identity.safe_char_slug(name))}(_outfit[a-z0-9]*)_(?:{views})\.png$", p.name)
    return m.group(1) if m else ""


# ---- what the setup makes -----------------------------------------------------------------------------------------------

def _digest(obj: Any) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]


def _file_digest(p: Path | None) -> str:
    if p is None or not Path(p).is_file():
        return ""
    st = Path(p).stat()
    return f"{st.st_size}-{int(st.st_mtime)}"


def _layout_digest(pd: Path, set_name: str) -> str:
    sp = set3d.space(pd, set_name)
    return _digest(sp["layout"])


def set_picture(ctx: dict[str, Any], sc: dict[str, Any], sh: dict[str, Any]) -> dict[str, Any]:
    """The set picture this shot uses and every picture of its room to choose from (set_views.py: the one the user picked
    on the Step 18 card or here, kept in the shot list as `set_view`; else the one its camera asks for; else the main one):
    {"id", "label", "by", "path", "options": [{"id", "label", "path"}]}."""
    from studio_app import keyframe_context, set_views
    plate = keyframe_context.match_location_context(ctx, str(sc.get("heading") or ""), sh)[1]
    if plate is None:
        return {"id": "", "label": "", "by": "", "path": None, "options": []}
    sv = set_views.for_shot(ctx, plate, sh)
    opts = [{"id": set_views.MAIN, "label": "Main view", "path": plate},
            *({k: o[k] for k in ("id", "label", "path")} for o in set_views.options(ctx, plate))]
    return {"id": sv["id"], "label": sv["label"], "by": sv["by"], "path": sv["path"], "options": opts}


def _look(pd: Path, res: dict[str, Any]) -> tuple[str, Path | None]:
    """Whose picture gives the set drawn from the camera its look: the set picture the user picked for this shot, else the
    one set3d_finish.look_of finds (in an open-plan room, the part the camera looks at)."""
    import set3d_finish
    sp = res.get("set_picture") or {}
    if sp.get("by") == "user" and sp.get("path") is not None and Path(sp["path"]).is_file():
        return res["set"], Path(sp["path"])
    return set3d_finish.look_of(pd, res["set"], {**res["cam"], "tgt": res["cam"].get("tgt") or res["cam"]["pos"]})


def resolved(pd: Path, slug: str, shot_id: str, doc: dict[str, Any] | None = None, ctx: dict[str, Any] | None = None
             ) -> dict[str, Any]:
    """Everything the shot's setup is, with the first guesses filled in where the user set nothing:
    {"shot_id", "scene", "set", "why", "cast", "props", "places", "camera", "cam", "figs", "moments", "views", "model", "plan"}.
    `why`: why the shot cannot be set up in 3D ("" when it can)."""
    doc = doc if doc is not None else load(pd)
    sc, sh = shot_of(pd, shot_id)
    sc_id = str(sc.get("id") or sc.get("scene") or "")
    if ctx is None:
        from studio_app import keyframe_context
        ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    base_plan = plan(pd, slug, shot_id, ctx=ctx)
    set_name = set_of(pd, [str(sh.get("set_name") or ""), str(base_plan.get("set") or ""), str(sc.get("heading") or "")])
    out: dict[str, Any] = {"shot_id": shot_id, "scene": sc_id, "set": set_name, "why": "", "shot": sh, "plan": base_plan,
                           "cast": list(base_plan.get("cast") or []), "props": [], "places": {}, "camera": {}, "cam": {},
                           "figs": {}, "moments": {}, "views": {}, "model": "klein",
                           "set_picture": set_picture(ctx, sc, sh)}
    if not set_name:
        out["why"] = ("This shot's set has no 3D room yet. Open the set's Room layout in Step 13, measure the room and press "
                      "Save and build 3D; the shot is drawn without 3D until then.")
        return out
    if not set3d.has_build(pd, set_name):
        out["why"] = f"{set_name} has no room size yet: open its Room layout in Step 13."
        return out
    pictured_props = [r["name"] for r in base_plan.get("roles") or [] if r.get("role") == "prop"]
    out["props"] = pictured_props
    room = set3d.room_of(pd, set_name)["room"]
    pieces = furniture(pd, set_name)
    saved_scene = (doc["scenes"].get(sc_id) or {}) if isinstance(doc["scenes"].get(sc_id), dict) else {}
    saved_places = saved_scene.get("places") if isinstance(saved_scene.get("places"), dict) else {}
    who = [(n, "character") for n in out["cast"]] + [(n, "prop") for n in pictured_props]
    # the scene's whole cast, for guesses that do not put two of them on one spot
    texts = []
    for sid in scene_shots(pd, sc_id):
        try:
            texts.append(_text(shot_of(pd, sid)[1]))
        except ValueError:
            continue
    guessed = guess_places(pd, set_name, who, texts or [_text(sh)])
    places = {}
    for n, kind in who:
        p = saved_places.get(n)
        places[n] = dict(p, kind=kind) if isinstance(p, dict) and p.get("from_left") is not None else dict(guessed[n], kind=kind)
    for n, p in places.items():
        if p.get("pose") == "lie":                      # saved before lying was split: as it was drawn then
            p["pose"] = norm_pose("lie", p["kind"] == "character" and _is_animal(pd, n))
        p["from_left"] = min(max(float(p["from_left"]), 0.0), room["w"])
        p["from_back"] = min(max(float(p["from_back"]), 0.0), room["d"])
    out["places"] = places
    out["figs"] = {n: figure_points(pd, set_name, n, p["kind"], p) for n, p in places.items()}
    shot_saved = doc["shots"].get(shot_id) if isinstance(doc["shots"].get(shot_id), dict) else {}
    cam_setup = shot_saved.get("camera") if isinstance(shot_saved.get("camera"), dict) else guess_camera(sh, out["cast"], places)
    out["camera"] = cam_setup
    out["cam"] = camera(pd, set_name, cam_setup, {n: f for n, f in out["figs"].items() if places[n]["kind"] == "character"},
                        str(sh.get("type") or ""))
    single = len(out["cast"]) == 1
    saved_m = shot_saved.get("moments") if isinstance(shot_saved.get("moments"), dict) else {}
    for n in out["cast"]:
        choices = moment_choices(sh, n, single)
        chosen = str(saved_m.get(n) or "") if n in saved_m else (choices[0] if choices else "")
        out["moments"][n] = {"chosen": chosen, "choices": choices, "guessed": n not in saved_m}
    saved_v = shot_saved.get("views") if isinstance(shot_saved.get("views"), dict) else {}
    framing = str(cam_setup.get("framing") or "MS")
    for n in out["cast"]:
        role = next((r for r in base_plan.get("roles") or [] if r.get("role") == "character" and r.get("name") == n), None)
        tag = _outfit_tag(Path(str(role["path"])), n) if role else ""
        have = [v for v in VIEWS if view_picture(pd, n, v, tag) is not None]
        auto = auto_view(out["cam"], out["figs"][n], places[n]["faces"], framing)
        if auto not in have:
            near = {"front": ("three_quarter", "face_crop"), "face_crop": ("front", "three_quarter"), "three_quarter": ("front",),
                    "profile": ("three_quarter", "profile_left"), "back_three_quarter": ("back", "profile"), "back": ("back_three_quarter",)}
            auto = next((v for v in (*near.get(auto, ()), "three_quarter", "front", "profile", "back") if v in have), auto)
        want = str(saved_v.get(n) or "")
        out["views"][n] = {"view": want if want in have else auto, "auto": auto, "options": have, "user": want in have,
                           "outfit": tag}
    out["model"] = shot_saved.get("model") if shot_saved.get("model") in MODELS else "klein"
    return out


# the look of the shot's real lens (36 mm sensor, as Blender's): the guide shows where everyone is, not how the lens draws
_LENS_LOOK = ((20, "ultra-wide-angle ", "strongly stretched perspective, near things look much bigger than far ones"),
              (30, "wide-angle ", "deep perspective, lines run fast towards the back of the room"),
              (45, "", "natural perspective, as the eye sees it"),
              (70, "standard ", "little distortion"),
              (10 ** 6, "telephoto ", "flattened perspective, the background looks close behind them"))
_CLOSE = ("ECU", "BCU", "CU", "MCU", "INSERT")


def lens_phrase(res: dict[str, Any]) -> str:
    """One sentence on how the shot's camera draws: "Shot on a 24 mm wide-angle lens: ...; everything in sharp focus."
    Depth of field from the lens and how near the camera is: close and long is a soft background, else deep focus."""
    cam = res.get("cam") or {}
    try:
        mm = float(cam.get("lens") or 0)
    except (TypeError, ValueError):
        return ""
    if mm <= 0:
        return ""
    kind, look = next((k, w) for top, k, w in _LENS_LOOK if mm < top)
    framing = str((res.get("camera") or {}).get("framing") or "")
    aim = (res.get("figs") or {}).get(str((res.get("camera") or {}).get("aim") or ""))
    near = None
    if aim is not None and cam.get("pos"):
        near = math.dist(cam["pos"][:2], (aim["x"], aim["y"]))
    soft = framing in _CLOSE or (mm >= 50 and near is not None and near < 2.5)
    focus = "the background softly out of focus behind them" if soft else "everything in sharp focus from front to back"
    return f"Shot on a {round(mm)} mm {kind}lens: {look}; {focus}."


def changes_for(res: dict[str, Any]) -> dict[str, Any]:
    """The shot's fields as the keyframe prompt reads them with the setup: the moments (and what each holds) as its action;
    no composition or blocking (the guide shows where everyone is and the camera); how the shot's lens draws (lens_phrase);
    each character's chosen view."""
    lines = []
    for n in res["cast"]:
        s = moment_sentence(n, res["moments"].get(n, {}).get("chosen", ""))
        if s:
            lines.append(s)
        holds = (res["places"].get(n) or {}).get("holds")
        if holds:
            lines.append(f"{n} holds {holds}.")
    return {"action": " ".join(lines), "composition": "", "blocking": "", "lens": lens_phrase(res),
            "turn_views": {n: v["view"] for n, v in res["views"].items()}}


def _footprint(f: dict[str, Any]) -> tuple[float, float]:
    """A figure's width and depth on the floor: a person lying down is as long as they are tall."""
    s = f["size"]
    if f["pose"] in LIE_POSES and not s.get("animal"):
        return s["w"], s["h"]
    return s["w"], s["d"]


def _boxes(res: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, list[float]]]:
    boxes, colours = [], {}
    for i, (n, f) in enumerate(res["figs"].items()):
        s = f["size"]
        tall = f["shown_h"]
        w, d = _footprint(f)
        key = f"figure_{i}"
        colours[key] = list(FIGURE_COLOURS[i % len(FIGURE_COLOURS)])
        boxes.append({"name": f"Figure_{n}", "at": [round(f["x"], 4), round(f["y"], 4), round(f["z0"] + tall / 2, 4)],
                      "size": [round(w, 4), round(d, 4), round(tall, 4)], "turn": 0, "mat": key, "figure": True})
    return boxes, colours


def preview(pd: Path, slug: str, res: dict[str, Any]) -> dict[str, Path]:
    """Blender: preview.png (the room in grey with everyone as a coloured block) and the empty room's depth and facing guides
    from the shot's camera."""
    from local_runners import blender_room
    f = shot_folder(pd, res["shot_id"])
    f.mkdir(parents=True, exist_ok=True)
    cam = res["cam"]
    c = {"pos": cam["pos"], "lens": cam["lens"], "size": list(SIZE), "no_ceiling": cam.get("no_ceiling", False)}
    if cam.get("rot_matrix"):
        c["rot_matrix"] = cam["rot_matrix"]
    else:
        c["tgt"] = cam["tgt"]
    boxes, colours = _boxes(res)
    cams = [{**c, "out": str(f / "preview.png")},
            {**c, "no_figures": True, "depth_out": str(f / "empty_depth.png"), "facing_out": str(f / "empty_facing.png")},
            {"plan": True, "no_ceiling": True, "no_figures": True, "size": [1024, 768], "out": str(f / "plan_base.png")}]
    blender_room.render_extra(pd, res["set"], boxes, colours, cams, f)
    return {"preview": f / "preview.png", "depth": f / "empty_depth.png", "facing": f / "empty_facing.png"}


def _inputs(pd: Path, res: dict[str, Any], kind: str) -> dict[str, Any]:
    base = {"cam": res["cam"], "room": _layout_digest(pd, res["set"])}
    if kind == "preview":
        return {**base, "figs": res["figs"]}
    look_set, look = _look(pd, res)
    if kind == "set":
        return {**base, "look": _file_digest(look), "look_set": look_set}
    doc = load(pd)
    pics = {n: str(_pose_of(pd, res, n, doc) or _paste_picture(pd, res, n) or "") for n in res["figs"]}
    return {**base, "look": _file_digest(look), "figs": res["figs"], "pics": pics,
            "pic_digests": {n: _file_digest(Path(p)) if p else "" for n, p in pics.items()}}


def _made(pd: Path, res: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads((shot_folder(pd, res["shot_id"]) / "made.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _mark(pd: Path, res: dict[str, Any], kind: str, inputs: dict[str, Any], extra: dict[str, Any] | None = None) -> None:
    f = shot_folder(pd, res["shot_id"])
    d = _made(pd, res)
    d[kind] = {"inputs": _digest(inputs), "at": time.strftime("%Y-%m-%dT%H:%M:%S"), **(extra or {})}
    f.mkdir(parents=True, exist_ok=True)
    (f / "made.json").write_text(json.dumps(d, indent=1), encoding="utf-8")


def fresh(pd: Path, res: dict[str, Any], kind: str) -> bool:
    """The picture `kind` ("preview", "set", "guide") was made from the setup as it is now."""
    f = shot_folder(pd, res["shot_id"]) / f"{kind}.png"
    if kind == "preview" and not f.with_name("plan_base.png").is_file():
        return False
    rec = _made(pd, res).get(kind) or {}
    return f.is_file() and rec.get("inputs") == _digest(_inputs(pd, res, kind))


SET_PROMPT = ("Draw a finished photograph of the place in image 3, seen exactly as image 1 (an edge map) and image 2 (a depth "
              "map) show it: the same camera, the same walls, the same openings and the same furniture at the same places and "
              "sizes, nothing added and nothing left out. Take the materials, the colours and the light from image 3. Image 3 "
              "may show another side of the place: draw only what images 1 and 2 show. Where they show a plain wall, draw a "
              "plain wall. Nobody is in the room.")


def draw_set(pd: Path, slug: str, res: dict[str, Any], draw=None) -> Path:
    """set.png: the empty set from the shot's camera, drawn over Blender's guides in the set picture's look."""
    import set3d_finish
    f = shot_folder(pd, res["shot_id"])
    if not fresh(pd, res, "preview"):
        preview(pd, slug, res)
        _mark(pd, res, "preview", _inputs(pd, res, "preview"))
    look_set, look = _look(pd, res)
    if look is None:
        raise ValueError(f"{res['set']} has no set picture yet: make it in Step 13, it gives the drawn set its look")
    if draw is None:
        from studio_app import crowd_passes
        if not crowd_passes.qwen_ready():
            raise RuntimeError("ComfyUI with Qwen-Image-Edit 2509 is not running: start ComfyUI (Models & Hardware), then try again")
        draw = crowd_passes.qwen_edit
    set3d_finish.lines(f / "empty_facing.png", f / "empty_depth.png", f / "empty_lines.png")
    tmp = f / "set.new.png"
    try:
        draw(f / "empty_lines.png", [f / "empty_depth.png", look], SET_PROMPT, tmp, 11)
        tmp.replace(f / "set.png")
    finally:
        tmp.unlink(missing_ok=True)
    _mark(pd, res, "set", _inputs(pd, res, "set"), {"look_from": look_set})
    return f / "set.png"


def _pose_of(pd: Path, res: dict[str, Any], name: str, doc: dict[str, Any] | None = None) -> Path | None:
    """The kept pose picture of a character who sits or lies in this shot, else None."""
    place = (res.get("places") or {}).get(name) or {}
    if place.get("kind") != "character":
        return None
    outfit = ((res.get("views") or {}).get(name) or {}).get("outfit") or ""
    return pose_picture(pd, doc if doc is not None else load(pd), name, pose_key(place), outfit)


def _paste_picture(pd: Path, res: dict[str, Any], name: str) -> Path | None:
    """The full-figure picture put into the guide: the chosen view (the three-quarter or front one for a face close-up)."""
    if name in res["views"]:
        v = res["views"][name]
        order = [v["view"]] if v["view"] != "face_crop" else []
        order += [x for x in ("three_quarter", "front", "profile", "back_three_quarter", "back") if x not in order]
        for view in order:
            p = view_picture(pd, name, view, v.get("outfit") or "")
            if p is not None:
                return p
        return None
    role = next((r for r in res["plan"].get("roles") or [] if r.get("name") == name and r.get("role") == "prop"), None)
    return Path(str(role["path"])) if role and Path(str(role["path"])).is_file() else None


# ---- pose pictures: a character sitting, lying, bending or head down, drawn once from its front picture ---------------------------------------

POSE_PICS = {"sit_floor": "sitting on the floor", "sit_chair": "sitting on a seat", "lie_side": "lying on the side",
             "lie_back": "lying on the back", "lie_front": "lying on the stomach",
             "bend": "bending at the waist", "crouch": "bending at the knees", "head_down": "eating with the head down"}
_WIDE_POSES = (*LIE_POSES, "bend", "head_down")           # seen from the side: a wide picture
_POSE_DRAW = {
    ("person", "sit_floor"): "sitting cross-legged on the floor, facing the viewer, hands resting on the knees",
    ("person", "sit_chair"): ("sitting upright on a plain light grey box the same colour as the background, facing the viewer, "
                              "knees bent, feet flat on the ground"),
    ("person", "lie_back"): "lying flat on the back on the floor, face up, arms by the sides, seen from the side, head to the left",
    ("person", "lie_front"): ("lying flat on the stomach on the floor, face down with the head turned to one side, arms "
                              "folded under the chin, seen from the side, head to the left"),
    ("person", "lie_side"): ("lying on one side on the floor, facing the viewer, the head resting on the lower arm, knees "
                             "a little bent, head to the left"),
    ("animal", "sit_floor"): "sitting on its haunches, facing the viewer",
    ("animal", "sit_chair"): "sitting on its haunches, facing the viewer",
    ("animal", "lie_front"): "lying down on its belly with the head up, seen from the side, head to the left",
    ("animal", "lie_side"): ("lying flat on its side on the floor, legs stretched out, the head resting on the floor, "
                             "seen from the side, head to the left"),
    ("animal", "lie_back"): "lying on its back on the floor, belly up, legs in the air, seen from the side, head to the left",
    ("person", "bend"): ("bending forward at the waist, back tipped forward, legs straight, hands reaching down towards the "
                         "knees, seen from the side, head to the left"),
    ("person", "crouch"): ("crouching down with the knees deeply bent and the back upright, feet flat on the ground, forearms "
                           "resting on the knees, facing the viewer"),
    ("animal", "head_down"): ("standing on all its legs with the head lowered right down so the nose touches the floor, "
                              "eating, seen from the side, head to the left; no bowl and no food drawn"),
}
_POSE_Q = ("Image 1 should show the character of image 2 {pose}. Is it the same character: the same kind of face, hair or "
           "fur colour, skin and the main colours of the clothes? Small details do not count (the shoes, the exact hairstyle, "
           "a crease). Is it {pose}, and is the whole body in view? Reply only with JSON: {{\"same\": true or false, "
           "\"pose\": true or false, \"whole\": true or false, \"differs\": \"what is wrong, in a few words, or empty\"}}")


def pose_key(place: dict[str, Any]) -> str:
    """The pose picture a place needs ("" for standing)."""
    pose = norm_pose(place.get("pose"), bool(place.get("animal")))
    if pose == "sit":
        return "sit_chair" if place.get("on") else "sit_floor"
    return pose if pose in (*LIE_POSES, "bend", "crouch", "head_down") else ""


def _pose_file(pd: Path, name: str, key: str, outfit_tag: str = "") -> Path:
    import character_identity
    tag = outfit_tag if outfit_tag not in ("", "_outfit1") else "_outfit1"
    return pd / "assets" / "turnarounds" / "poses" / f"{character_identity.safe_char_slug(name)}{tag}_{key}.png"


def pose_record(doc: dict[str, Any], name: str, key: str, outfit_tag: str = "") -> dict[str, Any]:
    tag = outfit_tag if outfit_tag not in ("", "_outfit1") else "_outfit1"
    rec = ((doc.get("poses") or {}).get(name) or {}).get(f"{tag}:{key}")
    return rec if isinstance(rec, dict) else {}


def stored_key(pd: Path, doc: dict[str, Any], name: str, key: str, outfit_tag: str = "") -> str:
    """The name a pose picture is stored under: one made before lying was split is stored as "lie", and it is still the
    picture of lying on the back (a person) or on the belly (an animal) until that pose is drawn again."""
    if (key in LIE_POSES and not _pose_file(pd, name, key, outfit_tag).is_file()
            and _pose_file(pd, name, "lie", outfit_tag).is_file() and key == norm_pose("lie", _is_animal(pd, name))):
        return "lie"
    return key


def pose_picture(pd: Path, doc: dict[str, Any], name: str, key: str, outfit_tag: str = "") -> Path | None:
    """The kept pose picture (the user kept it, or it passed its check when Studio made it on its own); None when there is none."""
    if not key:
        return None
    key = stored_key(pd, doc, name, key, outfit_tag)
    f = _pose_file(pd, name, key, outfit_tag)
    rec = pose_record(doc, name, key, outfit_tag)
    return f if f.is_file() and rec.get("kept") and rec["kept"] == _file_digest(f) else None


def _is_animal(pd: Path, name: str) -> bool:
    try:
        return bool(figure_size(pd, name, "character").get("animal"))
    except Exception:  # noqa: BLE001
        return False


def make_pose(pd: Path, name: str, key: str, outfit_tag: str = "", *, keep_if_passed: bool = False, seed: int | None = None,
              tries: int = 3) -> dict[str, Any]:
    """Draw the character `key` (sitting or lying) with the edit model from its front picture, on a plain backdrop, then
    check it with the local vision model. Returns the record {"file", "check", "kept", "at"}; `keep_if_passed` keeps a
    picture that passed its check (autopilot), else the user keeps it."""
    import random

    from PIL import Image

    from studio_app import crowd_passes
    if key not in POSE_PICS:
        raise ValueError("pick one of: " + ", ".join(POSE_PICS.values()))
    front = view_picture(pd, name, "front", outfit_tag) or view_picture(pd, name, "three_quarter", outfit_tag)
    if front is None:
        raise ValueError(f"{name} has no Step 12 front picture yet: make it in Step 12 first")
    model = crowd_passes.DEFAULT_EDIT
    if not crowd_passes.edit_ready(model):
        raise RuntimeError("No edit model is ready: start ComfyUI with Qwen-Image-Edit (Models & Hardware), then try again")
    kind = "animal" if _is_animal(pd, name) else "person"
    out = _pose_file(pd, name, key, outfit_tag)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas = out.with_name(out.stem + ".canvas.png")
    # the character itself in image 1, standing on the plain backdrop: the edit model changes the pose of who is there (on
    # an empty backdrop it drew another boy in other clothes)
    if (kind, key) not in _POSE_DRAW:
        raise ValueError(f"{name}: {'an animal' if kind == 'animal' else 'a person'} is not drawn {POSE_PICS[key]}")
    back = Image.new("RGB", (1344, 768) if key in _WIDE_POSES else (1024, 1024), (214, 214, 214))
    with Image.open(front) as im:
        fig = im.convert("RGBA")
    k = back.height * 0.9 / fig.height
    fig = fig.resize((max(1, round(fig.width * k)), max(1, round(fig.height * k))), Image.LANCZOS)
    back.paste(fig, ((back.width - fig.width) // 2, (back.height - fig.height) // 2), fig)
    back.save(canvas)
    what = _POSE_DRAW[(kind, key)]
    # the front picture alone as the reference (with the three-quarter one too it drifted further: another jacket)
    refs = [front]
    text = (f"Change only the pose of the character in image 1: now {what}. Keep the character exactly as in image 2: the same "
            "face, eye colour, hair or fur, colours, clothes, shoes and art style. The whole body stays in view, centred, on the same plain "
            "light grey background: no floor line, no shadow, no furniture, no other objects and nobody else.")
    # up to `tries` draws until one passes its check (the edit model drifts: other eyes, other shoes, another jacket)
    check: dict[str, Any] = {}
    try:
        for n in range(max(1, tries)):
            crowd_passes.qwen_edit(canvas, refs, text, out, (random.randint(0, 2**31 - 1) if seed is None else seed + n))
            check = _pose_check(out, front, POSE_PICS[key])
            check["tries"] = n + 1
            if check.get("passed") or not check.get("ran"):
                break
    finally:
        canvas.unlink(missing_ok=True)
    rec = {"file": out.name, "check": check, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "kept": _file_digest(out) if keep_if_passed and check.get("passed") else None}
    tag = outfit_tag if outfit_tag not in ("", "_outfit1") else "_outfit1"
    update(pd, lambda d: d.setdefault("poses", {}).setdefault(name, {}).__setitem__(f"{tag}:{key}", rec))
    return rec


def keep_pose(pd: Path, name: str, key: str, outfit_tag: str = "") -> None:
    key = stored_key(pd, load(pd), name, key, outfit_tag)
    f = _pose_file(pd, name, key, outfit_tag)
    if not f.is_file():
        raise ValueError(f"{name} has no {POSE_PICS.get(key, key)} picture yet: make it first")
    tag = outfit_tag if outfit_tag not in ("", "_outfit1") else "_outfit1"
    update(pd, lambda d: d.setdefault("poses", {}).setdefault(name, {}).setdefault(f"{tag}:{key}", {"file": f.name})
           .update(kept=_file_digest(f)))


def _pose_check(png: Path, front: Path, pose_words: str, timeout: float = 90.0) -> dict[str, Any]:
    """{"ran", "passed", "why"}: the local vision model on the pose picture and the front picture."""
    import urllib.request

    import gpu_line

    from studio_app import cast_check, local_vision_qa
    v = cast_check._vision()
    if v is None:
        return {"ran": False, "passed": False, "why": "Not checked: the local vision model (Ollama) did not answer."}
    base, model = v
    body: dict[str, Any] = {"model": model, "stream": False, "format": "json", "keep_alive": "2m",
                            "options": {"temperature": 0.0, "num_predict": 160, "num_ctx": 8192},
                            "messages": [{"role": "user", "content": _POSE_Q.format(pose=pose_words),
                                          "images": [cast_check._jpeg_b64(png, 768), cast_check._jpeg_b64(front, 640)]}]}
    if "thinking" in local_vision_qa.capabilities(model, base):
        body["think"] = False
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with gpu_line.asking(req, timeout, "Checking a pose picture", model) as r:
            content = str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "")
        d = json.loads(content[content.find("{"):content.rfind("}") + 1] or "{}")
    except Exception as e:  # noqa: BLE001  a check that cannot run never stops anything
        log.debug("pose check: %s", e)
        return {"ran": False, "passed": False, "why": "Not checked: the local vision model did not answer."}
    same, pose_ok, whole = bool(d.get("same")), bool(d.get("pose")), bool(d.get("whole"))
    differs = " ".join(str(d.get("differs") or "").split())[:160]
    wrong = [w for w, ok in (("not the same character", same), (f"not {pose_words}", pose_ok),
                             ("not the whole body", whole)) if not ok]
    why = "" if not wrong else ("; ".join(wrong) + (f" ({differs})" if differs else "") + ". Make it again.")
    return {"ran": True, "passed": not wrong, "why": why[:1].upper() + why[1:], "model": model}


def pose_warnings(pd: Path, res: dict[str, Any], doc: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """A character who sits or lies with no kept pose picture: the guide then shows the standing picture cut off."""
    doc = doc if doc is not None else load(pd)
    out = []
    for n in res.get("cast") or []:
        place = (res.get("places") or {}).get(n) or {}
        key = pose_key(place)
        outfit = ((res.get("views") or {}).get(n) or {}).get("outfit") or ""
        if key and pose_picture(pd, doc, n, key, outfit) is None:
            out.append({"kind": "pose", "name": n, "pose": key,
                        "text": f"{n} is {POSE_PICS[key]} but has no picture of that yet, so the guide shows the standing "
                                "picture cut off, and the keyframe model may draw them standing or twice. Make one under How "
                                "each character is seen (about a minute)."})
    return out


def placed(res: dict[str, Any]) -> list[dict[str, Any]]:
    """Where each figure is in the camera's picture: [{"name", "role", "x", "y" (where it meets what it stands or sits on),
    "share" (its standing height as a share of the picture's height), "pose", "box": [x0, y0, x1, y1]}]; those the camera
    does not see are left out."""
    out = []
    for n, f in res["figs"].items():
        u, v, z = project(res["cam"], (f["x"], f["y"], f["z0"]))
        _u2, v2, _z2 = project(res["cam"], (f["x"], f["y"], f["z0"] + f["h"]))
        if not (z > 0.05) or math.isnan(u) or math.isnan(v2):
            continue
        share = v - v2
        shown = share * (f["shown_h"] / f["h"])
        half_w = share * f["size"]["w"] / f["h"] * SIZE[1] / SIZE[0] / 2
        box = [u - half_w, v - shown, u + half_w, v]
        if box[2] < 0 or box[0] > 1 or box[3] < 0 or box[1] > 1:
            continue
        out.append({"name": n, "role": res["places"][n]["kind"], "x": u, "y": v, "share": share, "pose": f["pose"],
                    "box": [round(b, 4) for b in box], "height_m": f["h"], "animal": bool(f["size"].get("animal"))})
    return out


def frame_warnings(res: dict[str, Any]) -> list[dict[str, str]]:
    """Who the camera does not show whole: a wide or full framing must show each figure head to feet; a closer one must
    show the head of each character (its body may go out at the bottom). [{"kind": "frame", "name", "text"}]."""
    out: list[dict[str, str]] = []
    if not res.get("figs") or not res.get("cam"):
        return out
    framing = str((res.get("camera") or {}).get("framing") or "MS")
    share = FRAMING.get(framing, 0.6)
    aim = str((res.get("camera") or {}).get("aim") or "")
    for n, f in res["figs"].items():
        kind = res["places"][n]["kind"]
        s = f["size"]
        tall = f["shown_h"]
        w, d = _footprint(f)
        whole = kind != "character" or not share or share >= 1.2 or bool(aim and n != aim)
        z_lo = f["z0"] if whole else f["z0"] + tall - max(0.15, 0.2 * tall)
        # the body's middle line, not its box: the box's near corners stand out past the head and the feet
        half = w / 2 if whole else w * 0.3
        pts = [project(res["cam"], (f["x"] + dx * half, f["y"], z)) for dx in (-1, 1) for z in (z_lo, f["z0"] + tall)]
        ahead = [(u, v) for u, v, z in pts if z > 0.05 and not (math.isnan(u) or math.isnan(v))]
        part = "" if whole else "'s head"
        if not ahead:
            out.append({"kind": "frame", "name": n, "text": f"{n} is behind the camera: nobody will be drawn there."})
            continue
        us, vs = [u for u, _v in ahead], [v for _u, v in ahead]
        x0, x1, y0, y1 = min(us), max(us), min(vs), max(vs)
        if x1 < 0 or x0 > 1 or y1 < 0 or y0 > 1:
            out.append({"kind": "frame", "name": n, "text": f"{n} is outside the picture: turn the camera or pick a wider framing."})
            continue
        edges = [e for e, off in (("left", x0 < -0.02), ("right", x1 > 1.02), ("top", y0 < -0.02), ("bottom", y1 > 1.02)) if off]
        if len(ahead) < len(pts) and not edges:
            edges = ["bottom"]
        if edges:
            out.append({"kind": "frame", "name": n, "text": f"{n}{part} is cut off at the {' and the '.join(edges)} of the picture: "
                        "the keyframe model then draws them from the words alone. Turn the camera, move back or pick a wider "
                        "framing, until the grey preview shows them whole."})
    return out


def room_warnings(pd: Path, set_name: str) -> list[dict[str, str]]:
    """The 3D room holds nothing yet: the set is then drawn from an empty box (bare walls and floor)."""
    lay = set3d.room_of(pd, set_name)
    model = lay.get("model") or {}
    if model and model.get("ext") != ".svg":
        return []                                   # an imported model holds its own furniture
    openings, items = lay.get("openings") or [], lay.get("items") or []
    if not openings and not items:
        text = (f"{set_name}'s 3D room has no doors, windows or furniture yet, so the set is drawn from an empty box and "
                "the keyframe loses the room's look. In Step 13, open its Room layout, add the doors, windows and main "
                "furniture, then Save and build 3D.")
    elif not items:
        text = (f"{set_name}'s 3D room has no furniture yet, so the set is drawn with bare floors. In Step 13, open its Room "
                "layout and add the main furniture, then Save and build 3D.")
    else:
        return []
    return [{"kind": "room", "name": set_name, "text": text}]


def view_warnings(res: dict[str, Any]) -> list[dict[str, str]]:
    """A picked view that is not the one the camera sees: the model draws that picture's pose and turn, and may draw the
    character a second time the way the words say."""
    out = []
    for n, v in res["views"].items():
        if v.get("user") and v["view"] != v["auto"]:
            words = VIEW_WORDS.get(v["view"], v["view"]).lower()
            out.append({"kind": "view", "name": n, "text": f"{n}: you picked the {words} picture, but the camera sees the "
                        f"{VIEW_WORDS.get(v['auto'], v['auto']).lower()}. A picture that does not match the pose and the turn can make "
                        "the model draw them twice; Chosen by the camera is safer."})
    return out


def warnings(pd: Path, res: dict[str, Any]) -> list[dict[str, str]]:
    """What to put right before drawing: who the camera cuts off (this stops the guide), an empty 3D room, a picked view
    that does not match."""
    if res["why"]:
        return []
    return frame_warnings(res) + room_warnings(pd, res["set"]) + view_warnings(res) + pose_warnings(pd, res)


def blocking(pd: Path, res: dict[str, Any]) -> str:
    """Why the guide is not made as the setup is ("" when it can be): someone the camera cuts off."""
    return " ".join(w["text"] for w in frame_warnings(res)) if not res["why"] else ""


def make_guide(pd: Path, slug: str, res: dict[str, Any], draw=None) -> dict[str, Any]:
    """guide.png: the drawn set with each character's picture where they stand, at the size the camera sees them.
    Returns the size_guide.make form: {"path", "figures": [{"name", "role", "height_m", "animal", "pose", "part"}]}."""
    from studio_app import size_guide
    f = shot_folder(pd, res["shot_id"])
    if not fresh(pd, res, "set"):
        draw_set(pd, slug, res, draw)
    figs = []
    doc = load(pd)
    for p in placed(res):
        posed = _pose_of(pd, res, p["name"], doc)
        pic = posed or _paste_picture(pd, res, p["name"])
        cut = size_guide._cut(pd, pic) if pic is not None else None
        if cut is None:
            continue
        if posed is not None:
            # the pose picture is the figure as it is: from the floor (a seat's feet) or what it lies on, to the head
            fg = res["figs"][p["name"]]
            low = 0.0 if pose_key(res["places"][p["name"]]) == "sit_chair" else fg["z0"]
            high = fg["z0"] + fg["shown_h"]
            u, vb, _zb = project(res["cam"], (fg["x"], fg["y"], low))
            _u, vt, _zt = project(res["cam"], (fg["x"], fg["y"], high))
            if not (math.isnan(vb) or math.isnan(vt)) and vb > vt:
                figs.append({"name": p["name"], "picture": cut, "height_m": p["height_m"], "x": u, "y": vb, "share": vb - vt,
                             "pose": "stand"})
                continue
        figs.append({"name": p["name"], "picture": cut, "height_m": p["height_m"], "x": p["x"], "y": p["y"],
                     "share": p["share"], "pose": p["pose"] if p["pose"] in POSE_HEIGHT else "stand",
                     "keep": res["figs"][p["name"]]["shown_h"] / res["figs"][p["name"]]["h"]})
    done = size_guide.compose(f / "set.png", figs, {}, f / "guide.png")
    _mark(pd, res, "guide", _inputs(pd, res, "guide"))
    by = {p["name"]: p for p in placed(res)}
    return {"path": f / "guide.png",
            "figures": [{"name": d["name"], "role": by[d["name"]]["role"], "height_m": by[d["name"]]["height_m"],
                         "animal": by[d["name"]]["animal"], "pose": by[d["name"]]["pose"],
                         "part": min(1.0, max(0.01, d["box"][3] - d["box"][1]))} for d in done["figures"]]}


def guide_info(pd: Path, res: dict[str, Any]) -> dict[str, Any] | None:
    """The guide as it was made, when it is up to date; else None."""
    if not fresh(pd, res, "guide"):
        return None
    by = {p["name"]: p for p in placed(res)}
    return {"path": shot_folder(pd, res["shot_id"]) / "guide.png",
            "figures": [{"name": n, "role": p["role"], "height_m": p["height_m"], "animal": p["animal"], "pose": p["pose"],
                         "part": min(1.0, max(0.01, p["box"][3] - p["box"][1]))} for n, p in by.items()]}


# ---- the keyframe with the setup ---------------------------------------------------------------------------------------

def auto_on() -> bool:
    import os
    return os.environ.get("STUDIO_SHOT_SETUP_AUTO", "1").strip().lower() not in ("0", "false", "no", "off")


def for_render(pd: Path, slug: str, shot_id: str, body: dict[str, Any] | None = None, ctx: dict[str, Any] | None = None
               ) -> dict[str, Any] | None:
    """What Step 18 draws the shot with when it has a 3D setup: {"changes", "guide", "model", "res"}; None when the shot's
    set has no 3D room, the setup is turned off for this render, or the guide cannot be made now (no ComfyUI): the keyframe is
    then drawn the usual way. A shot the user set nothing for uses the first guesses, unless STUDIO_SHOT_SETUP_AUTO=0."""
    body = body or {}
    if body.get("shot_setup") is False:
        return None
    doc = load(pd)
    try:
        res = resolved(pd, slug, shot_id, doc, ctx)
    except Exception as e:  # noqa: BLE001  the shot is drawn the usual way
        log.warning("shot setup %s: %s", shot_id, e)
        return None
    if res["why"]:
        return None
    if shot_id not in doc["shots"] and not auto_on():
        return None
    cut = blocking(pd, res)
    if cut:
        log.info("shot setup %s: drawn the usual way (%s)", shot_id, cut)
        return None
    for w in pose_warnings(pd, res, doc):
        try:
            rec = make_pose(pd, w["name"], w["pose"], (res["views"].get(w["name"]) or {}).get("outfit") or "",
                            keep_if_passed=True)
            if not rec.get("kept"):
                log.info("shot setup %s: the %s picture of %s did not pass its check (%s)", shot_id, w["pose"], w["name"],
                         rec["check"].get("why"))
        except Exception as e:  # noqa: BLE001  without it the guide cuts the standing picture, as before
            log.info("shot setup %s: no %s picture of %s (%s)", shot_id, w["pose"], w["name"], e)
    guide = guide_info(pd, res)
    if guide is None:
        try:
            guide = make_guide(pd, slug, res)
        except Exception as e:  # noqa: BLE001  without the guide the shot is drawn the usual way
            log.warning("shot setup %s: no guide (%s)", shot_id, e)
            return None
    if not guide["figures"] and res["cast"]:
        log.info("shot setup %s: the camera sees nobody of the cast; drawn the usual way", shot_id)
        return None
    return {"changes": changes_for(res), "guide": guide, "model": res["model"], "res": res}


QWEN_LEAD = ("Image 1 is this shot's finished framing: keep its camera, its room and its furniture exactly, and keep each "
             "character on the same spot at the same size. Repaint each character in image 1 as a finished, lit part of the "
             "picture, matching the character pictures that follow; only the pose, the expression and the light follow the "
             "words below.")


def qwen_prompt(sent: str) -> str:
    return f"{QWEN_LEAD} {sent}"


# ---- checking the prompt ------------------------------------------------------------------------------------------------

_MOTION = re.compile(r"(?i)\b(?:then|initially|at first|begins? to|starts? to|slowly|gradually|eventually|finally|"
                     r"afterwards?|before|after|while|as (?:he|she|it|they) )\b")
_LOOKS = re.compile(r"(?i)\b(?:hair|eyes|wears?|wearing|dressed|skin|freckles|beard|shirt|dress|jacket|coat|"
                    r"chubby|slim|blonde|brunette)\b")
_ABOUT = re.compile(r"(?i)(?:\babout|\bapproximately|\broughly|\baround|~)\s*\d")


def lint(text: str, pictured: list[str], cast: list[str]) -> list[dict[str, str]]:
    """What is wrong with a keyframe prompt, each a line the user can act on."""
    out: list[dict[str, str]] = []
    sents = _sentences(text)
    seen: dict[str, int] = {}
    for s in sents:
        k = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
        if k:
            seen[k] = seen.get(k, 0) + 1
    for k, n in seen.items():
        if n > 1:
            out.append({"level": "warn", "text": f"Said {n} times: \"{k[:80]}\". Say it once."})
    for s in sents:
        if s.startswith(("Image ", "Style:", "Light:")) or "redraw image 1" in s.lower():
            continue
        if _MOTION.search(s):
            out.append({"level": "error", "text": f"More than one moment in a still picture: \"{s[:100]}\". Pick one moment "
                                                  "under The moment; the video step shows the rest."})
        for n in pictured:
            if _mentions(s, n) and _LOOKS.search(s) and "from image" not in s and "now wearing" not in s:
                out.append({"level": "warn", "text": f"{n} has a picture but is also described in words: \"{s[:100]}\". The "
                                                     "picture gives the look; words about it can fight it."})
        if _ABOUT.search(s):
            out.append({"level": "error", "text": f"A size that is not exact: \"{s[:100]}\". Give one exact number."})
    for n in cast:
        if n not in pictured:
            out.append({"level": "warn", "text": f"{n} has no Step 12 picture: drawn from words only, so it may look "
                                                 "different in every shot."})
    return out


def sources(text: str, res: dict[str, Any]) -> list[dict[str, str]]:
    """The prompt's sentences, each with where it comes from."""
    moments = " ".join(m["chosen"] for m in res["moments"].values()).lower()
    holds = [str(p.get("holds") or "").lower() for p in res["places"].values() if p.get("holds")]
    out = []
    for s in _sentences(text):
        low = s.lower()
        if (low.startswith("image 1 is this shot's finished framing") or "redraw image 1" in low
                or low.startswith("only the pose, the expression") or low.startswith(QWEN_LEAD[:40].lower())):
            src = "3D guide"
        elif low.startswith("shot on a ") and " mm " in low:
            src = "3D camera (its lens)"
        elif re.match(r"(?i)(?:extreme |big |medium |)(?:close-up|wide shot|shot|full shot|establishing|over-the-shoulder|medium)", s):
            src = "Shot list (framing) and the set"
        elif re.match(r"(?i)image \d+ is ", s):
            src = "Pictures"
        elif low.startswith("style:"):
            src = "Project style"
        elif low.startswith("light:"):
            src = "Shot list (lighting)"
        elif "appear" in low and "once" in low or "no people anywhere" in low or "no other version" in low:
            src = "Rule"
        elif any(h and h in low for h in holds):
            src = "Who and where (holds)"
        elif any(w and w in moments for w in re.findall(r"[a-z]{4,}", low)[:6]) and not re.search(r"from image \d", low):
            src = "The moment"
        elif re.search(r"from image \d", low):
            src = "Pictures"
        else:
            src = "Shot list"
        out.append({"text": s, "source": src})
    return out


def compiled(pd: Path, slug: str, shot_id: str, res: dict[str, Any] | None = None) -> dict[str, Any]:
    """The prompt and the pictures the keyframe would be drawn with now: {"prompt", "pictures": [{"n", "what", "path"}],
    "sentences", "lint"}."""
    from studio_app import size_guide
    res = res or resolved(pd, slug, shot_id)
    p = plan(pd, slug, shot_id, changes=changes_for(res) if not res["why"] else None)
    labels = " ".join(str(x.get("label") or "") for x in p["roles"] if x.get("label"))
    sent = p["prompt"] if (not labels or re.search(r"(?i)\bimage\s+1\b", p["prompt"])) else f"{labels} {p['prompt']}"
    refs = list(p["refs"])
    roles = p["roles"]
    guide = None if res["why"] else guide_info(pd, res)
    if guide is not None and any(r.get("role") == "set" for r in roles):
        sent, refs = size_guide.apply(sent, refs, roles, guide, str(p.get("set") or "set"))
    if res.get("model") == "qwen_edit" and guide is not None:
        sent = qwen_prompt(sent)
    pics = []
    for i, path in enumerate(refs, 1):
        r = next((x for x in roles if str(x.get("path")) == str(path)), None)
        what = ("The 3D guide: the set from this shot's camera with everyone in place" if guide and str(path) == str(guide["path"])
                else f"{r['name']} ({VIEW_WORDS.get(r.get('view') or '', r.get('view') or 'picture')})" if r and r.get("role") == "character"
                else f"The {r['name'].lower()} set" if r and r.get("role") == "set"
                else r["name"] if r else Path(str(path)).name)
        pics.append({"n": i, "what": what, "path": str(path)})
    pictured = [r["name"] for r in roles if r.get("role") == "character"]
    return {"prompt": sent, "pictures": pics, "sentences": sources(sent, res), "lint": lint(sent, pictured, list(p["cast"])),
            "guide": bool(guide)}


# ---- checking the drawn keyframe ----------------------------------------------------------------------------------------

_SAME_Q = ("Image 1 is part of a picture. Image 2 shows {name}. Is {name} in image 1, and is it the same character as in image 2 "
           "(the same face, hair, colours and clothes)? Reply only with JSON: {{\"there\": true or false, \"same\": true or false, "
           "\"differs\": \"what is different, in a few words, or empty\"}}")


_COUNT_Q = ("Look across this picture from its left edge to its right edge. List every person, animal, robot, creature and "
            "toy figure in it, one entry each time one appears, even when two look alike, also small, partly hidden or "
            "cut-off ones. For each give \"kind\" (person / animal / robot / creature / toy), \"what\" (one or two words: "
            "boy, girl, man, woman, dog, cat ...), \"where\" (a number from 0 at the left edge to 100 at the right edge), "
            "\"pose\" (standing, sitting, lying, bending or crouching) and \"looks\" (a few words: colours, clothes). Reply with JSON only: "
            "{\"figures\": [{\"kind\": \"\", \"what\": \"\", \"where\": 0, \"pose\": \"\", \"looks\": \"\"}]}")
_KINDS = ("person", "animal", "robot", "creature", "toy")
_NUMBER = {1: "once", 2: "twice", 3: "three times", 4: "four times"}
# a stylised child was listed as a "toy": what it is named decides that it is a person
_PERSON_WORDS = {"boy", "girl", "man", "woman", "child", "kid", "person", "toddler", "baby", "teen", "teenager", "lady",
                 "gentleman", "father", "mother", "dad", "mom", "mum", "grandma", "grandpa", "human"}


def _plural(n: int, kind: str) -> str:
    word = "person" if kind == "person" else kind
    if n == 1:
        return f"1 {word}"
    return f"{n} {'people' if kind == 'person' else kind + 's'}"


def _side(where: float) -> str:
    return "left" if where < 35 else "right" if where > 65 else "middle"


def _listing(png: Path, base: str, model: str, timeout: float) -> list[dict[str, Any]] | None:
    """Everyone the vision model sees in the picture, left to right: [{"kind", "what", "where" (0-100), "pose", "looks"}]."""
    import urllib.request

    import gpu_line

    from studio_app import cast_check, local_vision_qa
    body: dict[str, Any] = {"model": model, "stream": False, "format": "json", "keep_alive": "2m",
                            "options": {"temperature": 0.0, "num_predict": 700, "num_ctx": 8192},
                            "messages": [{"role": "user", "content": _COUNT_Q, "images": [cast_check._jpeg_b64(png, 1024)]}]}
    if "thinking" in local_vision_qa.capabilities(model, base):
        body["think"] = False
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with gpu_line.asking(req, timeout, "Counting the people in a keyframe", model) as r:
            content = str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "")
        data = json.loads(content[content.find("{"):content.rfind("}") + 1] or "{}")
    except Exception as e:  # noqa: BLE001  a check that cannot run never stops anything
        log.debug("count check: %s", e)
        return None
    out = []
    for f in data.get("figures") or []:
        if not isinstance(f, dict):
            continue
        kind = str(f.get("kind") or "").strip().lower()
        kind = {"machine": "robot", "android": "robot", "doll": "toy", "puppet": "toy", "plush": "toy"}.get(kind, kind)
        if kind not in _KINDS:
            continue
        what = " ".join(str(f.get("what") or kind).lower().split())[:30]
        try:
            where = min(100.0, max(0.0, float(f.get("where") or 50)))
        except (TypeError, ValueError):
            where = 50.0
        out.append({"kind": kind, "what": what, "where": where,
                    "pose": " ".join(str(f.get("pose") or "").lower().split())[:20],
                    "looks": " ".join(str(f.get("looks") or "").split())[:80]})
    return out


def _said(f: dict[str, Any]) -> str:
    """"the boy standing at the left (grey t-shirt, blue jeans)"."""
    pose = f" {f['pose']}" if f["pose"] in ("standing", "sitting", "lying", "bending", "crouching") else ""
    return f"the {f['what']}{pose} at the {_side(f['where'])}" + (f" ({f['looks']})" if f["looks"] else "")


def count_check(pd: Path, png: Path, res: dict[str, Any], vision: tuple[str, str], timeout: float = 120.0
                ) -> dict[str, Any] | None:
    """Is each character in the picture once, with nobody else? Asked of the local vision model on the whole keyframe:
    {"name": "Everyone", "check": "count", "passed", "why", "remove": [who to take out, in words], "model"}; None when it
    does not answer. Studio's own cast check (Step 18) looks at the same picture; this one also says where each extra is,
    so Fix can take them out."""
    from studio_app import cast_check
    base, model = vision
    seen = _listing(png, base, model, timeout)
    if seen is None:
        return None
    names = [p["name"] for p in placed(res) if p["role"] == "character"] or list(res["cast"])
    want = cast_check.expected(pd, names) or [{"name": n, "kind": "animal" if res["figs"].get(n, {}).get("size", {}).get("animal")
                                               else "person", "nouns": set()} for n in names]
    # the second opinion: the cast check's own listing, when it sees more of a kind than this one did
    other = cast_check.describe(png, timeout=timeout) or {}
    more = {k: sum(1 for f in other.get("figures") or [] if f.get("kind") == k) for k in _KINDS}
    spot = {p["name"]: p["x"] * 100 for p in placed(res)}
    for f in seen:
        if f["kind"] in ("toy", "creature", "robot") and set(f["what"].split()) & _PERSON_WORDS:
            f["kind"] = "person"
    # a figure listed as another kind than the cast's (a person as a toy): counted for the kind that is short first
    wanted = {k: sum(1 for x in want if x["kind"] == k) for k in _KINDS}
    for k in ("person", "toy", "creature", "robot"):
        while sum(1 for f in seen if f["kind"] == k) < wanted[k]:
            spare = next((f for f in seen if f["kind"] in ("person", "toy", "creature", "robot") and f["kind"] != k
                          and sum(1 for g in seen if g["kind"] == f["kind"]) > wanted[f["kind"]]), None)
            if spare is None:
                break
            spare["kind"] = k
    remove, said = [], []
    for kind in _KINDS:
        w = [x for x in want if x["kind"] == kind]
        got = [f for f in seen if f["kind"] == kind]
        # an animal that is none of the cast's (a cat when the cast has a dog) is extra whatever the count
        if kind != "person" and w and any(x["nouns"] for x in w):
            odd = [f for f in got if not any(set(f["what"].split()) & x["nouns"] for x in w)]
            for f in odd:
                remove.append(_said(f))
                said.append(f"an extra {f['what']} is in the picture (at the {_side(f['where'])})")
            got = [f for f in got if f not in odd]
        if len(got) > len(w):
            # the ones farthest from where the cast was put are the extra ones
            far = sorted(got, key=lambda f: -min([abs(f["where"] - spot.get(x["name"], 50)) for x in w] or [100]))
            extra = far[:len(got) - len(w)]
            remove += [_said(f) for f in extra]
            if len(w) == 1:
                said.append(f"{w[0]['name']} is in the picture {_NUMBER.get(len(got), f'{len(got)} times')}: there should be one")
            else:
                said.append(f"{_plural(len(got), kind)} {'is' if len(got) == 1 else 'are'} in the picture but "
                            f"{len(w) or 'none'} should be")
        elif len(got) < len(w) and more.get(kind, 0) > len(w):
            said.append(f"more {'people' if kind == 'person' else kind + 's'} are in the picture than the cast ({more[kind]} seen)")
            remove.append(f"every {kind} that is not one of those in image 2, and any second copy of one")
    why = ""
    if said:
        why = "; ".join(said) + ". Fix with the edit model takes out " + ", ".join(remove) + "; or Draw again."
        why = why[0].upper() + why[1:]
    return {"name": "Everyone", "check": "count", "passed": not said, "why": why, "remove": remove, "model": model}


def identity_checks(pd: Path, png: Path, res: dict[str, Any], timeout: float = 90.0) -> list[dict[str, Any]]:
    """For each character the camera sees: is it in its place, and is it the same character as its picture? Asked of the
    local vision model, on the part of the keyframe where the character was put. Empty when no vision model answers."""
    import base64
    import io
    import urllib.request

    from PIL import Image

    import gpu_line

    from studio_app import cast_check, local_vision_qa
    v = cast_check._vision()
    if v is None or not png.is_file():
        return []
    base, model = v
    out = []
    with Image.open(png) as im:
        full = im.convert("RGB")
    W, H = full.size
    for p in placed(res):
        if p["role"] != "character":
            continue
        pic = view_picture(pd, p["name"], res["views"][p["name"]]["view"], res["views"][p["name"]].get("outfit") or "") \
            or _paste_picture(pd, res, p["name"])
        if pic is None:
            continue
        x0, y0, x1, y1 = p["box"]
        mx, my = (x1 - x0) * 0.6, (y1 - y0) * 0.25
        crop = full.crop((max(0, int((x0 - mx) * W)), max(0, int((y0 - my) * H)), min(W, int((x1 + mx) * W)),
                          min(H, int((y1 + my) * H))))
        if crop.width < 24 or crop.height < 24:
            continue
        buf = io.BytesIO()
        crop.thumbnail((640, 640))
        crop.save(buf, "JPEG", quality=88)
        req_body: dict[str, Any] = {"model": model, "stream": False, "format": "json", "keep_alive": "2m",
                                    "options": {"temperature": 0.0, "num_predict": 160, "num_ctx": 8192},
                                    "messages": [{"role": "user", "content": _SAME_Q.format(name=p["name"]),
                                                  "images": [base64.b64encode(buf.getvalue()).decode("ascii"),
                                                             cast_check._jpeg_b64(pic, 640)]}]}
        if "thinking" in local_vision_qa.capabilities(model, base):
            req_body["think"] = False
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(req_body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with gpu_line.asking(req, timeout, "Checking a character in a keyframe", model) as r:
                content = str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "")
            d = json.loads(content[content.find("{"):content.rfind("}") + 1] or "{}")
        except Exception as e:  # noqa: BLE001  a check that cannot run never stops anything
            log.debug("identity check %s: %s", p["name"], e)
            continue
        there, same = bool(d.get("there")), bool(d.get("same"))
        differs = " ".join(str(d.get("differs") or "").split())[:160]
        if not there:
            why = (f"{p['name']} is not at the spot you put them (the {_side(p['x'] * 100)} of the picture). The edit model "
                   "does not move anyone: check the camera and Who and where, then Draw again.")
        elif not same:
            why = (f"{p['name']} does not look like their picture" + (f" ({differs})" if differs else "") + ". Check which view "
                   "is used under How each character is seen, then Draw again; or Fix with the edit model.")
        else:
            why = ""
        out.append({"name": p["name"], "check": "identity", "passed": there and same, "why": why, "model": model,
                    "differs": differs, "there": there})
    counted = count_check(pd, png, res, v, timeout)
    if counted is not None:
        out.insert(0, counted)
    return out


# ---- the window's answer ------------------------------------------------------------------------------------------------

def _url(slug: str, pd: Path, p: Path) -> str:
    import step_layout
    rel = Path(p).relative_to(Path(str(pd))).as_posix()
    return f"/file/{slug}/{step_layout.rel_old(Path(str(pd)), rel)}?v={int(Path(p).stat().st_mtime)}"


def _locked(pd: Path, shot_id: str) -> bool:
    from studio_app import keyframe_store
    try:
        return shot_id in [str(x) for x in (keyframe_store.load(pd).get("locked") or [])]
    except (OSError, ValueError):
        return False


def state(pd: Path, slug: str, shot_id: str) -> dict[str, Any]:
    """What the Shot setup window shows."""
    doc = load(pd)
    res = resolved(pd, slug, shot_id, doc)
    sh = res["shot"]
    out: dict[str, Any] = {"shot_id": shot_id, "scene": res["scene"], "set": res["set"], "why": res["why"],
                           "shot_type": str(sh.get("type") or ""), "cast": res["cast"], "props": res["props"],
                           "framings": [{"key": k, "label": FRAMING_WORDS.get(k, k)} for k in FRAMING_WORDS],
                           "poses": list(POSES), "facings": [{"key": k, "label": FACE_WORDS[k]} for k in FACINGS],
                           "views_words": VIEW_WORDS, "models": [{"key": k, "label": v} for k, v in MODELS.items()],
                           "model": res["model"], "shot_text": {k: str(sh.get(k) or "") for k in
                                                                ("composition", "blocking", "action", "expression", "lighting")}}
    kf = pd / "keyframes" / f"{shot_id}.png"
    try:
        rec = json.loads((pd / "keyframes" / f"{shot_id}.render.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rec = {}
    saved_shot = doc["shots"].get(shot_id) if isinstance(doc["shots"].get(shot_id), dict) else {}
    kept = saved_shot.get("kept")
    now_digest = _file_digest(kf) if kf.is_file() else ""
    # the checks and the draw record are of the picture they looked at: another tool (Render Angle, an edit) may have
    # replaced it since; then they are not shown as this picture's
    checked_for = saved_shot.get("checks_for")
    changed = bool(kf.is_file() and checked_for and checked_for != now_digest)
    drew = (rec or {}).get("shot_setup") or {}
    rec_changed = bool(drew.get("picture") and drew.get("picture") != now_digest)
    out["keyframe"] = {"url": _url(slug, pd, kf) if kf.is_file() else "",
                       # kept here, or locked in Step 18 (either way no automatic run draws it again)
                       "kept": bool(kf.is_file() and ((kept and kept.get("digest") == now_digest) or _locked(pd, shot_id))),
                       # the draw record's people check, when it is known to be of this picture
                       "cast_check": (rec or {}).get("cast_check") or {} if drew.get("picture") == now_digest else {},
                       "checks": [] if changed else saved_shot.get("checks") or [],
                       "changed": changed or rec_changed,
                       "setup_used": bool(drew) and not rec_changed}
    spic = res["set_picture"]
    out["set_pictures"] = {"chosen": spic["id"] if spic["by"] == "user" else "", "now": spic["label"], "by": spic["by"],
                           "scene": res["scene"], "n": sh.get("n"),
                           "options": [{"id": o["id"], "label": o["label"], "url": _url(slug, pd, Path(o["path"]))}
                                       for o in spic["options"]]}
    if res["why"]:
        out["prompt"] = _with_urls(slug, pd, compiled(pd, slug, shot_id, res))
        return out
    room = set3d.room_of(pd, res["set"])["room"]
    out["room"] = room
    out["furniture"] = [p["name"] for p in furniture(pd, res["set"])]
    out["cameras"] = [{"key": k, "label": v.get("label") or k} for k, v in camera_places(pd, res["set"]).items()]
    out["camera"] = res["camera"]
    out["camera_label"] = res["cam"].get("label")
    out["lens"] = round(float(res["cam"]["lens"]), 1)
    out["places"] = [{"name": n, **{k: v for k, v in p.items()}, "height_m": res["figs"][n]["h"],
                      "poses": list(POSES if p["kind"] != "character" else
                                    ANIMAL_POSES if res["figs"][n]["size"].get("animal") else PERSON_POSES)}
                     for n, p in res["places"].items()]
    out["moments"] = res["moments"]
    out["views"] = {n: {**v, "urls": {o: _url(slug, pd, view_picture(pd, n, o, v.get("outfit") or "")) for o in v["options"]}}
                    for n, v in res["views"].items()}
    f = shot_folder(pd, shot_id)
    pics = {}
    for kind in ("preview", "set", "guide"):
        p = f / f"{kind}.png"
        pics[kind] = {"url": _url(slug, pd, p) if p.is_file() else "", "fresh": fresh(pd, res, kind) if p.is_file() else False}
    out["pictures"] = pics
    out["seen"] = [p["name"] for p in placed(res)]
    out["warnings"] = warnings(pd, res)
    poses = {}
    for n in res["cast"]:
        key = pose_key(res["places"].get(n) or {})
        if not key:
            continue
        outfit = (res["views"].get(n) or {}).get("outfit") or ""
        sk = stored_key(pd, doc, n, key, outfit)
        f = _pose_file(pd, n, sk, outfit)
        rec = pose_record(doc, n, sk, outfit)
        poses[n] = {"pose": key, "label": POSE_PICS[key], "url": _url(slug, pd, f) if f.is_file() else "",
                    "kept": pose_picture(pd, doc, n, key, outfit) is not None, "check": rec.get("check") or {}}
    out["pose_pictures"] = poses
    import set3d_finish
    out["has_look"] = _look(pd, res)[1] is not None
    plan_pic = f / "plan.png"
    lay_f = f / "plan_base.png"                     # the room from above, rendered with the preview
    if lay_f.is_file():
        try:
            mark_plan(lay_f, plan_pic, room, res)
            out["plan_url"] = _url(slug, pd, plan_pic)
        except Exception as e:  # noqa: BLE001  the window works without the marked plan
            log.debug("plan mark: %s", e)
    out["prompt"] = _with_urls(slug, pd, compiled(pd, slug, shot_id, res))
    out["saved"] = {"places": bool((doc["scenes"].get(res["scene"]) or {}).get("places")), "shot": shot_id in doc["shots"]}
    return out


def _with_urls(slug: str, pd: Path, comp: dict[str, Any]) -> dict[str, Any]:
    for p in comp["pictures"]:
        try:
            p["url"] = _url(slug, pd, Path(p.pop("path")))
        except (ValueError, OSError):
            p["url"] = ""
    return comp


def mark_plan(src: Path, out: Path, room: dict[str, float], res: dict[str, Any]) -> None:
    """The room's plan with everyone's place (a numbered dot) and the camera (a triangle towards what it looks at)."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(src).convert("RGB")
    W, H = im.size
    mpp = max(room["w"] + 0.6, (room["d"] + 0.6) * W / H) / W

    def px(x: float, y: float) -> tuple[float, float]:
        return W / 2 + x / mpp, H / 2 - y / mpp
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=15)
    except TypeError:
        font = ImageFont.load_default()
    for i, (n, f) in enumerate(res["figs"].items()):
        c = tuple(int(v * 255) for v in FIGURE_COLOURS[i % len(FIGURE_COLOURS)])
        x, y = px(f["x"], f["y"])
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=c, outline=(255, 255, 255), width=2)
        d.text((x + 12, y - 8), n, fill=c, font=font)
    cam = res["cam"]
    pos, _r, _u, fwd = _basis(cam)
    x, y = px(pos[0], pos[1])
    a = math.atan2(-fwd[1], fwd[0]) if np.linalg.norm(fwd[:2]) > 1e-6 else -math.pi / 2
    tip = (x + 22 * math.cos(a), y + 22 * math.sin(a))
    left = (x + 10 * math.cos(a + 2.4), y + 10 * math.sin(a + 2.4))
    right = (x + 10 * math.cos(a - 2.4), y + 10 * math.sin(a - 2.4))
    d.polygon([tip, left, right], fill=(20, 20, 20), outline=(255, 255, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
