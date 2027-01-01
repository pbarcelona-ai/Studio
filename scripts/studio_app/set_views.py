"""A set seen from other camera places, made from its own Step 13 picture, and which of them a Step 18 shot uses.

The views are drawn from the set's picture by the `angles` app (Qwen-Image-Edit with the multiple-angles LoRA, ComfyUI), so
they show the same room: a Blender room is built from the set's words only and is another room. They are kept as views of the
set (sets_views.json) beside imported photos and converted Blender renders, and Step 18 can use any finished one.

A shot uses the view the user picked on its card (`set_view`), else one its camera height or angle asks for, else the set's
main picture. `set_view_end` is where the camera ends: the shot's end picture is drawn there, for a pan or a zoom.

POST /api/v2_set_angle {project, name, angle}   makes one view (about 20 seconds)
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

from .api import Request, route
from .common import SETS_VIEWS_LOCK, PlanError

log = logging.getLogger("studio.set_views")

MAIN = "main"
# id: (label, the camera move, the view it is made from). "Move back" is not here: it drew the room mirrored.
ANGLES: dict[str, tuple[str, str, str]] = {
    "angle_left": ("Camera 45° left", "rotate_left_45", MAIN),
    "angle_right": ("Camera 45° right", "rotate_right_45", MAIN),
    "angle_far_left": ("Camera 90° left", "rotate_left_45", "angle_left"),
    "angle_far_right": ("Camera 90° right", "rotate_right_45", "angle_right"),
    "angle_close": ("Closer", "move_forward", MAIN),
    "angle_top": ("From above", "top_down", MAIN),
    "angle_low": ("Low angle", "low_angle", MAIN),
}
_KEEP = "The same empty room or place, with the same furniture, objects, materials, colors and light. No people."


def _ok(p: Path) -> bool:
    return p.is_file() and p.stat().st_size > 100


def _digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def main_picture(pd: Path, name: str) -> Path | None:
    """The set's own picture: its pinned Baseline, else its main plate."""
    from . import routes_post
    rec = routes_post._load_sets_views_doc(pd)["sets"].get(name.strip().lower()) or {}
    main = next((v for v in rec.get("views") or [] if isinstance(v, dict) and v.get("id") == MAIN), {})
    for rel in (rec.get("baseline_snapshot"), main.get("converted_image"), f"assets/sets/{routes_post._safe_set_slug(name)}.png"):
        if rel and _ok(pd / str(rel)):
            return pd / str(rel)
    return None


def _draw(out: Path, source: Path, camera: str) -> str:
    """One angle by the Angles app. ComfyUI that lost the graphics card on the way is started again, once."""
    from local_runners import comfyui_lifecycle
    from . import routes_post
    why = ""
    for _ in range(2):
        try:
            model = routes_post._try_comfyui_image(_KEEP, out, "16:9", ref_images=[source], angle_move=camera, seed=7)
        except (RuntimeError, OSError, ValueError) as e:
            log.warning("camera angle not drawn: %s", e)
            model, why = "", str(e)
        if model and _ok(out):
            return model
        if not comfyui_lifecycle.lost_the_card():
            break
    if comfyui_lifecycle.is_comfyui_reachable(timeout=3.0):
        raise PlanError(f"ComfyUI could not draw it: {why[:300]}" if why else
                        "the Angles app's models (Qwen-Image-Edit) are not all here: download them on Models & Hardware")
    raise PlanError("ComfyUI, which draws the camera angles, is not answering. Exit and Restart the Server, then try again. "
                    "If it still fails, restart the computer: the graphics driver may have stopped")


def make(pd: Path, name: str, angle: str) -> dict[str, Any]:
    """Draw one view of the set and list it on its card. A 90° view is made from the 45° one, which is made first."""
    from . import keyframe_context, routes_post
    if angle not in ANGLES:
        raise PlanError(f"there is no camera angle called {angle!r}")
    plate = main_picture(pd, name)
    if plate is None:
        raise PlanError(f"{name} has no picture yet: make its set picture first, then its camera angles")
    label, move, base = ANGLES[angle]
    source, made_from = plate, _digest(plate)
    if base != MAIN:
        near = _view(pd, name, base)
        if near.get("made_from") != made_from or not _ok(pd / str(near.get("converted_image") or "-")):
            make(pd, name, base)
            near = _view(pd, name, base)
        source = pd / str(near["converted_image"])
    rel = f"assets/sets/{routes_post._safe_set_slug(name)}__view_{angle}.png"
    out = pd / rel
    tmp = out.with_name(f"{out.stem}.new.png")               # the view there is stays until the new one is drawn
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        model = _draw(tmp, source, keyframe_context.ANGLES_CAMERA_MOVES[move][1])
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    with SETS_VIEWS_LOCK:                                    # read again: another view may have been saved meanwhile
        doc = routes_post._load_sets_views_doc(pd)
        _srec, view = routes_post._ensure_set_view_entry(doc, name, angle, view_label=label)
        view.update({"converted_image": rel, "source": "angle", "made_from": made_from})
        routes_post._save_sets_views_doc(pd, doc)
    return {"id": angle, "label": label, "rel": rel, "model": model}


def _view(pd: Path, name: str, vid: str) -> dict[str, Any]:
    from . import routes_post
    rec = routes_post._load_sets_views_doc(pd)["sets"].get(name.strip().lower()) or {}
    return next((v for v in rec.get("views") or [] if isinstance(v, dict) and v.get("id") == vid), {})


def options(ctx: dict[str, Any], plate: Path | None) -> list[dict[str, Any]]:
    """The finished views of the set whose picture is `plate`: [{id, label, path, auto}]. `auto`: made from this very picture,
    so Studio may choose it by itself; an imported photo, a Blender room or a view of an older picture is the user's to pick."""
    if plate is None:
        return []
    seen: dict[str, list[dict[str, Any]]] = ctx.setdefault("_set_view_options", {})
    if str(plate) in seen:
        return seen[str(plate)]
    from . import keyframe_context, routes_post
    pd: Path = ctx["pd"]
    keys = {k for k, p in (ctx.get("set_images") or {}).items() if p == plate}
    out: list[dict[str, Any]] = []
    digest = ""
    sets = routes_post._load_sets_views_doc(pd)["sets"]
    same = {k: r for k, r in sets.items() if isinstance(r, dict) and keyframe_context._norm_key(str(r.get("name") or k)) in keys}
    several = sum(any(isinstance(v, dict) and v.get("id") != MAIN and v.get("converted_image") for v in r.get("views") or [])
                  for r in same.values()) > 1                  # "living room" and "the living room" both have views: say whose
    for key, rec in same.items():
        for v in rec.get("views") or []:
            rel = str(v.get("converted_image") or "") if isinstance(v, dict) else ""
            if not rel or v.get("id") == MAIN or not _ok(pd / rel):
                continue
            digest = digest or _digest(plate)
            current = v.get("source") == "angle" and v.get("made_from") == digest
            label = str(v.get("label") or v["id"])
            if several:
                label += f" ({rec.get('name') or key})"
            if v.get("source") == "angle" and not current:
                label += ", from an older picture"
            out.append({"id": f"{key}/{v['id']}", "view": v["id"], "label": label, "path": pd / rel, "auto": current})
    out += _room_files(plate, out, sets)
    seen[str(plate)] = out
    return out


def _family(stem: str) -> str:
    """The room a set picture's name is of: "living_room", "the_living_room" and "living_room_2" are one room."""
    return re.sub(r"_?\d+$", "", re.sub(r"^the_", "", stem.lower()))


def _room_files(plate: Path, listed: list[dict[str, Any]], sets: dict[str, Any]) -> list[dict[str, Any]]:
    """Every other picture of the same room in the plate's folder: each set of that room's main picture and its views
    (angles, Blender views), also those no record lists. The user's to pick (never chosen by Studio by itself); a picture
    of another set of the room says whose it is."""
    folder = plate.parent
    fam = _family(plate.stem.split("__view_")[0])
    have = {str(plate).lower(), *(str(o["path"]).lower() for o in listed)}
    names = {re.sub(r"[^a-z0-9]+", "_", str((r or {}).get("name") or k).lower()).strip("_"): str((r or {}).get("name") or k)
             for k, r in sets.items() if isinstance(r, dict)}
    stems = sorted({f.stem for f in folder.glob("*.png") if "__view_" not in f.stem and _family(f.stem) == fam})
    own = plate.stem.split("__view_")[0]
    out: list[dict[str, Any]] = []
    for stem in sorted(stems, key=lambda x: (x != own, x)):
        whose = "" if stem == own else f" ({names.get(stem) or stem.replace('_', ' ').upper()})"
        order = [*ANGLES, "blender_reverse", "blender_ots"]
        views = sorted(folder.glob(f"{stem}__view_*.png"),
                       key=lambda f: (order.index(f.stem.split("__view_")[1]) if f.stem.split("__view_")[1] in order else 99, f.name))
        for f in [folder / f"{stem}.png", *views]:
            if str(f).lower() in have or not _ok(f):
                continue
            vid = f.stem.split("__view_")[1] if "__view_" in f.stem else MAIN
            if vid in ANGLES:
                label = ANGLES[vid][0]
            elif vid == MAIN:
                label = "Main view"
            elif vid.startswith("blender_"):
                label = "3D room: " + {"ots": "over the shoulder"}.get(vid[len("blender_"):], vid[len("blender_"):].replace("_", " "))
            else:
                label = vid.replace("_", " ").capitalize()
            out.append({"id": f"file/{f.name}", "view": vid, "label": label + whose, "path": f, "auto": False})
            have.add(str(f).lower())
    return out


def _asked_by_camera(sh: dict[str, Any]) -> str:
    """The angle the shot's camera fields ask for. Only the camera's own fields: "frame left" in the composition says where
    somebody stands, not where the camera is."""
    height = str(sh.get("height") or "").lower()
    angle = str(sh.get("angle") or "").lower()
    if height == "overhead" or re.search(r"overhead|top[- ]?down|bird'?s[- ]eye", angle):
        return "angle_top"
    if height in ("low", "ground") or re.search(r"\blow[- ]angle|looking up", angle):
        return "angle_low"
    side = re.search(r"\b(left|right)\b", angle)
    return f"angle_{side.group(1)}" if side else ""


def for_shot(ctx: dict[str, Any], plate: Path | None, sh: dict[str, Any] | None) -> dict[str, Any]:
    """The set picture of this shot: {path, id, label, by, end}. `by`: "user", "camera" or "main". `end`: the view the
    camera ends on, or None."""
    sh = sh or {}
    out: dict[str, Any] = {"path": plate, "id": MAIN, "label": "Main view", "by": "main", "end": None}
    if not plate:
        return out
    views = options(ctx, plate)
    by_id = {v["id"]: v for v in views}
    want, end = str(sh.get("set_view") or ""), str(sh.get("set_view_end") or "")
    hit = by_id.get(want)
    if want == MAIN:
        out["by"] = "user"
    elif hit:
        out.update(path=hit["path"], id=hit["id"], label=hit["label"], by="user")
    else:
        asked = _asked_by_camera(sh)
        hit = next((v for v in views if v["auto"] and v["view"] == asked), None)
        if hit:
            out.update(path=hit["path"], id=hit["id"], label=hit["label"], by="camera")
    if end == MAIN:
        out["end"] = {"id": MAIN, "label": "Main view", "path": plate}
    elif end in by_id:
        out["end"] = {k: by_id[end][k] for k in ("id", "label", "path")}
    if out["end"] and out["end"]["id"] == out["id"]:
        out["end"] = None                                    # it ends where it starts
    return out


@route("POST", "/api/v2_set_angle")
def _set_angle(r: Request) -> dict[str, Any]:
    from .routes_post import pdir
    slug, name = str(r.body.get("project") or "").strip(), str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    made = make(pdir(slug, "book"), name, str(r.body.get("angle") or ""))
    return {"status": "ok", **made, "image_url": f"/file/{slug}/{made['rel']}"}
