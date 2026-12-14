"""Step 18 shot layouts: each shot laid out in 3D (Blender) before the image model draws it.

The image model is good at what things look like (the approved pictures carry that) and poor at where they are and how
big: the robot 2-minute film (2026-12-11) drew a 1.6 m robot beside a sunflower its own height, a seated robot
standing, and the crows in the foreground when the shot list put them on the far parapet. Blender knows sizes and
places exactly, so the layout comes from it:

- `layout_spec(pd, plan)` reads the shot (its type, lens, camera height, blocking and composition words) and the
  book (each character's kind and build, each prop's size words) into a scene spec: every visible thing with its height
  in metres, where it stands across the frame (left third, right edge...), how deep (foreground / far background) and
  its pose (standing, seated, lying), plus the camera. Colours come from the approved pictures (the set plate's ground
  and sky, each turnaround's main colour), so the layout already carries the picture's palette;
- `blender_runner.render_layouts` renders every spec in one headless Blender run (the batch manifest of blender.md:
  one start-up for the whole film, not one per shot): a layout picture and a depth picture per shot;
- the compiled keyframe (routes_post._render_compiled_keyframe) sends the layout as its last reference picture, named
  as a blocking sketch to copy places, sizes and the camera from, never its look; the set picture keeps the place.
  Tested on the robot film: as the start (init) image it was ignored next to the reference pictures, and without them
  FLUX.2 klein painted its grey blocks; as a named reference the robot came back into S003-01 (cropped out before).
  The set's landmarks ("three empty planters in a row") are laid out too: a bare floor wiped them out of the pictures.
  Cached by the spec's hash: a shot is laid out again only when its words, cast or pictures change.

Pure Python: no Blender, no network. Tested in tests/test_shot_layout.py.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SENSOR_W_MM = 36.0
SENSOR_H_MM = 20.25                      # 16:9 on a 36 mm back
LAYOUT_DIR = ("assets", "previs", "layouts")

# share of the frame height the main figure fills, by shot size (a medium shot cuts at the waist: > 1)
_FILL = {"EWS": 0.12, "ELS": 0.12, "EST": 0.15, "WS": 0.35, "LS": 0.55, "FS": 0.8, "MWS": 0.7, "MLS": 0.75,
         "MS": 1.2, "TWO": 0.9, "2S": 0.9, "OTS": 1.1, "POV": 0.6, "MCU": 1.8, "CU": 3.0, "BCU": 4.0, "ECU": 5.0,
         "INSERT": 3.0, "GROUP": 0.5}

_WORD_NUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "pair": 2, "couple": 2, "several": 3, "few": 3}

# prop sizes (metres, the height of one) by the words in its name and description, most specific first
_PROP_SIZES: list[tuple[tuple[str, ...], float, str]] = [
    (("sunflower",), 1.2, "plant"),
    (("tree",), 4.0, "plant"),
    (("bush", "shrub", "hedge"), 1.0, "plant"),
    (("flower", "plant", "stem", "vine", "seedling", "sprout"), 0.5, "plant"),
    (("crow", "raven", "bird", "pigeon", "gull", "sparrow", "owl"), 0.35, "bird"),
    (("planter", "trough"), 0.45, "box"),
    (("pot", "bucket", "vase", "jar", "tin can", "trash can", "bin", "barrel"), 0.35, "cyl"),
    (("car", "van", "truck"), 1.5, "box"),
    (("door", "doorway", "gate"), 2.1, "box"),
    (("lamp", "lamppost", "streetlight", "pole"), 2.5, "cyl"),
    (("table", "desk", "counter", "bench"), 0.75, "box"),
    (("chair", "stool", "seat"), 0.9, "box"),
    (("chest", "crate", "box", "suitcase", "trunk"), 0.5, "box"),
    (("bed", "sofa", "couch"), 0.6, "box"),
    (("bottle", "cup", "mug", "glass"), 0.15, "cyl"),
]
_TINY = ("leaf", "coin", "note", "key", "ring", "seed", "petal", "letter", "card", "button", "photo", "pen", "dust")

_SIDE = [   # (pattern, screen x: -1 left edge .. 1 right edge)
    (r"left\s+edge|far\s+left|frame\s+left\s+edge", -0.8),
    (r"left\s+third|left\s+side|left\s+of\s+(?:the\s+)?frame|frame\s+left|screen\s+left|on\s+the\s+left|at\s+left|\bleft\b", -0.5),
    (r"right\s+edge|far\s+right", 0.8),
    (r"right\s+third|right\s+side|right\s+of\s+(?:the\s+)?frame|frame\s+right|screen\s+right|on\s+the\s+right|at\s+right|\bright\b", 0.5),
    (r"cent(?:er|re)|middle", 0.0),
]
_NOT_SOMEONE = r"(?!(?:frame|centre|center|screen|shot|picture|image)\b)"     # "right of frame" is the frame's side
_REL_RIGHT = re.compile(r"(?i)\b(?:to|on)\s+(?:its|his|her|their)\s+right\b|\bright\s+of\s+(?:the\s+)?" + _NOT_SOMEONE + r"(\w+)")
_REL_LEFT = re.compile(r"(?i)\b(?:to|on)\s+(?:its|his|her|their)\s+left\b|\bleft\s+of\s+(?:the\s+)?" + _NOT_SOMEONE + r"(\w+)")
_FAR = re.compile(r"(?i)\b(?:far\s+background|background|in\s+the\s+distance|distant|far\s+(?:edge|end)|parapet|ledge|"
                  r"on\s+the\s+(?:\w+\s+)?(?:edge|rim|wall|railing)|"
                  r"out\s+of\s+focus|bokeh|beyond|behind\s+(?:them|it|him|her))\b")
_NEAR = re.compile(r"(?i)\b(?:foreground|close\s+to\s+(?:the\s+)?(?:camera|lens)|nearest|in\s+front\s+of\s+(?:the\s+)?camera)\b")
_SIT = re.compile(r"(?i)\b(?:sits?|sitting|seated|slumped|crouch(?:es|ed|ing)?|kneel(?:s|ing)?|knelt|squat(?:s|ting)?)\b")
_LIE = re.compile(r"(?i)\b(?:lies|lying|lay|sprawled|collapsed|fallen\s+over|on\s+its\s+side)\b")
_DROOP = re.compile(r"(?i)\b(?:droop(?:s|ing)?|hang(?:s|ing)?|bowed|wilt(?:ed|ing)?|bent)\b")
_FILL_WORDS = re.compile(r"(?i)\bfill(?:s|ing)?\s+(?:roughly\s+|about\s+|nearly\s+|almost\s+)?(half|a\s+third|two[-\s]thirds|"
                         r"a\s+quarter|most)\s+(?:of\s+)?the\s+frame")
_FILL_SHARE = {"half": 0.5, "a third": 0.33, "two thirds": 0.66, "two-thirds": 0.66, "a quarter": 0.25, "most": 0.8}


def _short(name: str) -> str:
    return re.sub(r"(?i)^(?:the|a|an)\s+", "", str(name or "")).strip()


def _sentences_about(text: str, name: str) -> list[str]:
    """The clauses of `text` that talk about `name` ("The Robot" -> also "Robot", "robot's")."""
    short = _short(name).lower()
    if not short:
        return []
    pat = re.compile(r"(?i)\b" + re.escape(short) + r"(?:'s|s)?\b")
    out = []
    for sent in re.split(r"(?<=[.!?;])\s+", str(text or "")):
        if pat.search(sent):
            out.append(sent)
    return out


def _own_part(sent: str, name: str, others: list[str]) -> str:
    """The part of a sentence from `name` up to the next other name ("The Robot sits left; the Sunflower stands
    right" -> "The Robot sits left;" for the robot)."""
    low = sent.lower()
    i = low.find(_short(name).lower())
    if i < 0:
        return sent
    end = len(sent)
    for o in others:
        j = low.find(_short(o).lower(), i + 1)
        if 0 <= j < end and _short(o).lower() != _short(name).lower():
            end = j
    return sent[i:end]


def screen_x(text: str) -> float | None:
    for pat, x in _SIDE:
        if re.search(r"(?i)" + pat, text):
            return x
    return None


def count_of(text: str) -> int:
    m = re.search(r"(?i)\b(two|three|four|five|six|pair|couple|several|few|\d)\b", text)
    if not m:
        return 1
    w = m.group(1).lower()
    return min(6, int(w)) if w.isdigit() else _WORD_NUM.get(w, 1)


def figure_height(rec: dict[str, Any], words: str) -> tuple[float, str]:
    """(height in metres, body shape) for a cast record: its kind and build words decide it."""
    from local_runners import blender_runner as br

    kind = str(rec.get("kind") or "person")
    blob = " ".join(str(rec.get(k) or "") for k in ("who", "build", "features")) + " " + words
    low = blob.lower()
    spec = br._classify_character_spec("", blob)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m|cm|metres?|meters?|centimetres?|centimeters?|ft|feet|foot)\b", low)
    if m:
        v, u = float(m.group(1)), m.group(2)
        h = v / 100 if u.startswith("c") else (v * 0.3048 if u.startswith("f") else v)
        if 0.05 <= h <= 8:
            shape = "bird" if spec["kind"] == "bird" else ("quadruped" if spec["kind"] in ("dog", "quadruped", "insect") else "biped")
            return round(h, 2), shape
    if kind == "machine":
        h = 0.3 if re.search(r"\b(?:tiny|toy|palm-sized)\b", low) else (
            0.9 if re.search(r"\b(?:small|little|squat|short|compact|child-sized|knee-high|waist-high)\b", low) else (
                2.4 if re.search(r"\b(?:giant|huge|towering|massive)\b", low) else 1.7))
        return h, "biped"
    if kind in ("animal", "creature") or spec["kind"] in ("dog", "quadruped", "bird", "insect"):
        shape = "bird" if spec["kind"] == "bird" else ("quadruped" if spec["kind"] in ("dog", "quadruped", "insect") else "biped")
        return float(spec["height_m"]), shape
    if re.search(r"\b(?:tall|towering)\b", low):
        return 1.85, "biped"
    if re.search(r"\b(?:short|petite|small)\b", low) and spec["kind"] == "adult":
        return 1.58, "biped"
    return float(spec["height_m"]), "biped"


def prop_size(name: str, token: str) -> tuple[float, str] | None:
    """(height in metres, shape) of a prop, or None for one too small to lay out (a leaf, a coin)."""
    nm = re.sub(r"\s*\([^)]*\)", "", name).lower()     # "overturned pot (Sunflower container)" is a pot
    low = f"{nm} {token}".lower()
    for words, h, shape in _PROP_SIZES:      # the prop's own name decides first ("dried sunflower stem" is a stem)
        if any(re.search(r"\b" + w + r"s?\b", nm) for w in words):
            if shape == "plant" and "stem" in nm and "sunflower" in nm:
                return 0.5, "plant"
            return h, shape
    if any(re.search(r"\b" + w + r"s?\b", nm) for w in _TINY):
        return None
    for words, h, shape in _PROP_SIZES:
        if any(re.search(r"\b" + w + r"s?\b", low) for w in words):
            return h, shape
    return 0.4, "box"


# -------------------------------------------------------------------------------------------- colours
def _avg_rgb(path: Path, box: tuple[float, float, float, float]) -> tuple[float, float, float] | None:
    """Mean colour (0..1, linear-ish) of a region of a picture given as fractions (left, top, right, bottom)."""
    try:
        from PIL import Image

        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            crop = im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h))).resize((16, 16))
            px = list(crop.getdata())
    except Exception:  # noqa: BLE001  no colour: the layout's neutral one is used
        return None
    if not px:
        return None
    r, g, b = (sum(p[i] for p in px) / len(px) / 255.0 for i in range(3))
    # sRGB -> linear, so Blender shows the picture's colour
    return tuple(round(c ** 2.2, 4) for c in (r, g, b))  # type: ignore[return-value]


def _subject_rgb(path: Path) -> tuple[float, float, float] | None:
    """The main colour of a turnaround or prop plate: its centre, where the subject is (plain backdrops round it)."""
    return _avg_rgb(path, (0.38, 0.3, 0.62, 0.7))


# -------------------------------------------------------------------------------------------- the spec
def layout_spec(pd: Path, plan: dict[str, Any]) -> dict[str, Any]:
    """The Blender scene for one shot from its compiled plan (shot_compiler.plan_shot): camera, ground, sky and every
    figure and prop with its height, place and pose. Deterministic: the same shot gives the same spec."""
    import cast_records
    import continuity_book

    sh = plan.get("shot") or {}
    book = continuity_book.load(pd) or {}
    cast = [c for c in book.get("characters") or [] if isinstance(c, dict)]
    book_props = [p for p in book.get("props") or [] if isinstance(p, dict)]
    words = " ".join(str(sh.get(k) or "") for k in ("blocking", "composition", "action"))
    roles = {(r.get("role"), str(r.get("name") or "").lower()): r for r in plan.get("roles") or []}
    names = [str(n) for n in plan.get("cast") or []]
    prop_names = [str(n) for n in plan.get("props") or []]
    every = names + prop_names

    items: list[dict[str, Any]] = []

    def place(name: str) -> dict[str, Any]:
        about = [_own_part(s, name, every) for s in _sentences_about(words, name)]
        text = " ".join(about)
        # "stands to its right" is a place next to someone, read below; not the right of the frame
        rel = bool(_REL_RIGHT.search(text) or _REL_LEFT.search(text))
        return {"sx": None if rel else screen_x(text), "far": bool(_FAR.search(text)), "near": bool(_NEAR.search(text)),
                "sit": bool(_SIT.search(text)), "lie": bool(_LIE.search(text)), "droop": bool(_DROOP.search(text)),
                "text": text, "fill": _FILL_WORDS.search(text)}

    for name in names:
        ent = cast_records.find(cast, name) or {"name": name}
        rec = ent.get("record") if isinstance(ent.get("record"), dict) else {}
        # without a Step 08 record only the name says what it is ("GRASSHOPPER")
        h, shape = figure_height(rec, str(ent.get("token") or "") if rec else f"{name}. {ent.get('token') or ''}")
        p = place(name)
        role = roles.get(("character", name.lower())) or {}
        items.append({"name": name, "role": "character", "shape": shape, "height_m": h, "count": 1,
                      "pose": "lie" if p["lie"] else ("sit" if p["sit"] else "stand"), "sx": p["sx"],
                      "depth": "far" if p["far"] and not p["near"] else ("near" if p["near"] else "mid"),
                      "fill": _FILL_SHARE.get(re.sub(r"\s+", " ", p["fill"].group(1).lower())) if p["fill"] else None,
                      "color": _subject_rgb(Path(role["path"])) if role.get("path") else None,
                      "kind": str(rec.get("kind") or "person")})
    for name in prop_names:
        bp = cast_records.find(book_props, name) or {}
        token = str(bp.get("token") or "")
        size = prop_size(name, token)
        if size is None:
            continue
        p = place(name)
        role = roles.get(("prop", str(bp.get("name") or name).lower())) or roles.get(("prop", name.lower())) or {}
        n = count_of(f"{name} {token[:60]}") if re.search(r"(?i)s\b", _short(name)) else 1
        items.append({"name": str(bp.get("name") or name), "role": "prop", "shape": size[1], "height_m": size[0],
                      "count": n, "pose": "droop" if (size[1] == "plant" and p["droop"]) else "stand",
                      "sx": p["sx"], "depth": "far" if p["far"] and not p["near"] else ("near" if p["near"] else "mid"),
                      "fill": None, "color": _subject_rgb(Path(role["path"])) if role.get("path") else None,
                      "kind": "prop"})

    # relative places: "The Sunflower stands to its right" puts it right of the one before it
    for i, it in enumerate(items):
        if it["sx"] is not None:
            continue
        p = place(it["name"])
        prev = next((o for o in items[:i][::-1] if o["sx"] is not None), None)
        base = prev["sx"] if prev else 0.0
        if _REL_RIGHT.search(p["text"]):
            it["sx"] = round(min(0.8, base + 0.45), 2)
        elif _REL_LEFT.search(p["text"]):
            it["sx"] = round(max(-0.8, base - 0.45), 2)
    # the rest spread evenly across what is left (characters first, then props)
    free = [it for it in items if it["sx"] is None]
    taken = [it["sx"] for it in items if it["sx"] is not None]
    slots = [x for x in (0.0, -0.45, 0.45, -0.75, 0.75, -0.2, 0.2) if all(abs(x - t) > 0.25 for t in taken)]
    for it, x in zip(free, slots + [0.0] * len(free)):
        it["sx"] = x

    # the camera: framed on the main figure (the first character, else the biggest prop)
    size = str(sh.get("type") or "MS").upper().replace(" ", "")
    main = next((it for it in items if it["role"] == "character"), None) or max(items, key=lambda it: it["height_m"], default=None)
    lens = float(sh.get("lens_mm") or 35)
    seen_h = (main["height_m"] * (0.62 if main["pose"] == "sit" else (0.3 if main["pose"] == "lie" else 1.0))) if main else 1.7
    fill = (main or {}).get("fill") or _FILL.get(size, 0.8)
    dist = max(0.4, seen_h / (fill * SENSOR_H_MM / lens))
    height_word = str(sh.get("height") or "eye").lower()
    cam_h = {"ground": 0.12, "low": max(0.15, seen_h * 0.35), "eye": seen_h * 0.85, "shoulder": seen_h * 0.8,
             "high": seen_h + 1.2, "overhead": seen_h + 3.0}.get(height_word, seen_h * 0.85)
    # a wide shot centres the figure; a closer one keeps its head a little under the top of the frame
    aim_h = seen_h * (0.55 if fill <= 1.0 else max(0.3, 1.0 - 0.45 / fill))

    heading = str(plan.get("heading") or "")
    set_role = next((r for r in plan.get("roles") or [] if r.get("role") == "set"), None)
    set_path = Path(set_role["path"]) if set_role and set_role.get("path") else None
    set_name = str(plan.get("set") or "").strip().lower()
    loc_words = " ".join(str(loc.get("token") or "") for loc in book.get("locations") or []
                         if set_name and isinstance(loc, dict) and set_name in str(loc.get("name") or "").lower())
    # the set's own landmarks ("three empty planters in a row") stand behind the action: a bare floor in the layout
    # wiped them out of the keyframes
    have = {re.sub(r"[^a-z]", "", _short(it["name"]).lower()) for it in items}
    items += set_pieces(loc_words, have)
    spec = {
        "shot_id": str(plan.get("shot_id") or ""),
        "camera": {"lens_mm": lens, "distance_m": round(dist, 3), "height_m": round(cam_h, 3), "aim_h": round(aim_h, 3),
                   "tilt": str(sh.get("angle") or "")},
        "exterior": not heading.strip().upper().startswith("INT") if heading else True,
        "edge_wall": bool(re.search(r"(?i)\b(?:rooftop|roof|parapet|balcony|terrace|ledge)\b", f"{heading} {loc_words}")),
        "ground_rgb": _avg_rgb(set_path, (0.0, 0.75, 1.0, 1.0)) if set_path else None,
        "sky_rgb": _avg_rgb(set_path, (0.0, 0.0, 1.0, 0.25)) if set_path else None,
        "items": items,
    }
    return spec


_SET_PIECE_RE = r"\b(?:(two|three|four|five|six|pair\s+of|\d)\s+)?(?:[a-z-]+\s+){{0,2}}?({w})(e?s)?\b"


def set_pieces(loc_words: str, have: set[str]) -> list[dict[str, Any]]:
    """The location's landmark objects as layout pieces at the back of the set: [{"name": "planter", "count": 3...}].
    Things already in the shot (`have`, bare lower-case names) are not added twice."""
    out: list[dict[str, Any]] = []
    low = str(loc_words or "").lower()
    for words, h, shape in _PROP_SIZES:
        if shape in ("plant", "bird") or h < 0.3:     # living things are the shot's; a glass is no landmark
            continue
        for w in words:
            m = re.search(_SET_PIECE_RE.format(w=re.escape(w)), low)
            if not m or any(w in h_ for h_ in have):
                continue
            num = (m.group(1) or "").split()
            n = int(num[0]) if num and num[0].isdigit() else _WORD_NUM.get(num[0] if num else "", 1)
            out.append({"name": w, "role": "set", "shape": shape, "height_m": h, "count": min(6, n), "pose": "stand",
                        "sx": 0.0, "depth": "back", "fill": None, "color": None, "kind": "set"})
            have.add(w)
            break
        if len(out) >= 3:
            break
    return out


def spec_key(spec: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def layout_paths(pd: Path, shot_id: str) -> tuple[Path, Path, Path]:
    d = pd.joinpath(*LAYOUT_DIR)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", shot_id) or "shot"
    return d / f"{safe}.png", d / f"{safe}.depth.png", d / f"{safe}.json"


def cached_layout(pd: Path, shot_id: str, spec: dict[str, Any]) -> Path | None:
    """The shot's layout picture when it was rendered from this very spec."""
    png, _dep, meta = layout_paths(pd, shot_id)
    try:
        if png.is_file() and json.loads(meta.read_text(encoding="utf-8")).get("key") == spec_key(spec):
            return png
    except (OSError, ValueError):
        pass
    return None


def ensure_layouts(pd: Path, specs: dict[str, dict[str, Any]], *, timeout: float = 600.0) -> dict[str, Path]:
    """Render every shot whose layout is missing or out of date in one Blender run; returns {shot_id: layout png}.
    Shots Blender could not render are left out (the keyframe is then drawn without a layout)."""
    from local_runners import blender_runner as br

    out: dict[str, Path] = {}
    jobs = []
    for sid, spec in specs.items():
        hit = cached_layout(pd, sid, spec)
        if hit is not None:
            out[sid] = hit
            continue
        png, dep, _meta = layout_paths(pd, sid)
        jobs.append({"shot_id": sid, "spec": spec, "png": str(png), "depth": str(dep)})
    if not jobs:
        return out
    if br.find_blender_executable() is None:
        log.info("Blender is not installed: %d shot(s) drawn without a layout", len(jobs))
        return out
    try:
        done = br.render_layouts(jobs, timeout=timeout)
    except Exception as e:  # noqa: BLE001  the keyframes are drawn without layouts
        log.warning("Blender layout run failed: %s", e)
        return out
    for j in jobs:
        png, _dep, meta = layout_paths(pd, j["shot_id"])
        if j["shot_id"] in done and png.is_file():
            meta.write_text(json.dumps({"key": spec_key(j["spec"]), "spec": j["spec"]}, indent=1, default=str),
                            encoding="utf-8")
            out[j["shot_id"]] = png
    return out


def layout_label(n: int, set_image: int = 0) -> str:
    """How the keyframe prompt names the layout picture: places, sizes and camera only, never its look. The set's
    landmarks come from the set picture: the layout's bare floor otherwise wiped the rooftop's three planters out of
    every test keyframe (robot film S002-01, S003-01, S004-02, 2026-12-11)."""
    place = (f" The place, every landmark in it and its light come from image {set_image}, never from image {n}."
             if set_image else "")
    return (f"Image {n} is a grey 3D blocking sketch of this shot: copy only where each character and prop stands, "
            f"its size and the camera angle from image {n}; draw nothing of its look, its colours or its grey "
            f"blocks.{place}")


def specs_for(pd: Path, slug: str, shot_ids: list[str]) -> dict[str, dict[str, Any]]:
    """The layout spec of each shot that is in the shot list and has someone or something to place."""
    from studio_app import keyframe_context, shot_compiler

    ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    out: dict[str, dict[str, Any]] = {}
    for sid in shot_ids:
        plan = shot_compiler.plan_shot(pd, slug, sid, ctx=ctx)
        if plan is None:
            continue
        spec = layout_spec(pd, plan)
        if spec["items"]:
            spec["shot_id"] = sid
            out[sid] = spec
    return out


def all_shot_ids(pd: Path) -> list[str]:
    sl = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8")) if (pd / "shots" / "shotlist.json").is_file() else {}
    ids = []
    for sc in sl.get("scenes") or []:
        sc_id = str(sc.get("id") or sc.get("scene") or "") if isinstance(sc, dict) else ""
        for idx, sh in enumerate(sc.get("shots") or [] if isinstance(sc, dict) else [], start=1):
            if isinstance(sh, dict) and sc_id:
                ids.append(f"{sc_id}-{int(sh.get('n') or idx):02d}")
    return ids
