"""Routes of Step 18's Shot setup window (shot_setup.py).

POST /api/v2_shot_setup {project, shot, action}
    "get" (or none)   the window's state (shot_setup.state) and how the background work goes
    "places_save"     {places: {name: {from_left, from_back, faces, pose, on, holds}}}: where everyone is, for the whole scene
    "places_reset"    forget the scene's places: back to Studio's first guesses
    "camera_save"     {camera: {base, aim, framing, turn, closer, up, zoom}}: the shot's camera
    "camera_reset"    back to the camera the shot list's words ask for
    "moment_save"     {moments: {name: text}}: the one moment each character holds
    "views_save"      {views: {name: view or ""}}: which Step 12 view of each character ("" = chosen by the camera)
    "model_save"      {model}: "klein" or "qwen_edit"
    "preview"         the grey 3D preview from the camera (Blender); in the background
    "draw_set"        the empty set drawn from the camera in the set picture's look (Qwen-Image-Edit); in the background
    "guide"           the guide: the drawn set with everyone put in at true size; in the background
    "draw"            {fresh, unkeep}: the keyframe, drawn from the guide (Step 18's own render); in the background.
                      unkeep: the keyframe was kept (locked) and the user asked to draw it again: the lock comes off
    "fix"             the edit model fixes what the checks found wrong; in the background
    "keep"            keep the keyframe as it is: locked, so no automatic run draws it again
The answer's "working" is true while something is made; "work_what" and "work_now" say what, "work_error" why it failed.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path
from typing import Any

import shot_setup
from layout import project_dir as pdir

from . import keyframe_busy
from .api import Request, route
from .common import PlanError

log = logging.getLogger("studio.shot_setup_routes")

_WORK: dict[tuple[str, str], dict[str, Any]] = {}       # (project, shot) -> {"at", "what", "error", "now"}
_WORK_LOCK = threading.Lock()
JOBS = {"preview": "Making the 3D preview", "draw_set": "Drawing the set from this camera", "guide": "Making the guide",
        "draw": "Drawing the keyframe", "fix": "Fixing the keyframe with the edit model",
        "check": "Checking the keyframe", "pose_make": "Drawing the pose picture"}


def _pd(slug: str) -> Path:
    try:
        return pdir(slug, "book")
    except ValueError as e:
        raise PlanError(str(e)) from None


def _work(slug: str, shot: str, what: str, fn) -> None:
    k = (slug, shot)
    with _WORK_LOCK:
        if (_WORK.get(k) or {}).get("at"):
            raise PlanError(f"{shot} is busy ({(_WORK[k].get('what') or '').lower()}); wait for it")
        _WORK[k] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "what": what, "error": "", "now": ""}

    def now(text: str) -> None:
        with _WORK_LOCK:
            if (_WORK.get(k) or {}).get("at"):
                _WORK[k]["now"] = str(text)[:200]

    def go() -> None:
        err = ""
        try:
            fn(now)
        except Exception as e:                       # noqa: BLE001  shown to the user
            log.warning("shot setup: %s of %s failed: %s", what, shot, e)
            err = str(e) or type(e).__name__
        with _WORK_LOCK:
            _WORK[k] = {"at": "", "what": what, "error": err, "now": ""}

    threading.Thread(target=go, name=f"shot-setup-{shot}", daemon=True).start()


def _busy(slug: str, shot: str) -> bool:
    with _WORK_LOCK:
        return bool((_WORK.get((slug, shot)) or {}).get("at"))


def _draw(slug: str, pd: Path, shot: str, fresh: bool, now) -> None:
    with keyframe_busy.hold(slug, shot, "Shot setup: drawing the keyframe"):
        _draw_held(slug, pd, shot, fresh, now)


def _draw_held(slug: str, pd: Path, shot: str, fresh: bool, now) -> None:
    from . import routes_post
    res = shot_setup.resolved(pd, slug, shot)
    if res["why"]:
        raise ValueError(res["why"])
    if shot_setup.guide_info(pd, res) is None:
        now("Making the guide (the set from this camera, everyone in place)")
        shot_setup.make_guide(pd, slug, res)
    now("Drawing the keyframe")
    p = shot_setup.plan(pd, slug, shot, changes=shot_setup.changes_for(res))
    routes_post._v2_keyframe_render(Request(body={"project": slug, "id": shot, "prompt": p["prompt"], "allow_findings": True,
                                                  "fresh_seed": bool(fresh)}))


def fix_faults(checks: list[dict]) -> list[str]:
    """What the edit model is asked to do about the failed checks: take out each extra figure, and make a character look
    like its picture. Someone not at their spot is left out: the edit model cannot move them (asked to, it drew another)."""
    out = []
    for c in checks:
        if c.get("passed"):
            continue
        if c.get("check") == "count":
            out += [f"remove {w}" for w in c.get("remove") or []]
        elif c.get("check") == "identity" and c.get("there", True) and "does not look like" in str(c.get("why") or ""):
            differs = str(c.get("differs") or "")
            out.append(f"make {c['name']} look exactly as in image 2" + (f" (now: {differs})" if differs else ""))
    return out


def _fix(slug: str, pd: Path, shot: str, now) -> None:
    with keyframe_busy.hold(slug, shot, "Shot setup: fixing the keyframe"):
        _fix_held(slug, pd, shot, now)


def _check(slug: str, pd: Path, shot: str, now) -> None:
    """The checks again, on the keyframe as it is now (another tool changed it after the last ones)."""
    with keyframe_busy.hold(slug, shot, "Shot setup: checking the keyframe"):
        png = pd / "keyframes" / f"{shot}.png"
        if not png.is_file():
            raise ValueError("Draw the keyframe first")
        res = shot_setup.resolved(pd, slug, shot)
        if res["why"]:
            raise ValueError(res["why"])
        looked = shot_setup._file_digest(png)
        checks = shot_setup.identity_checks(pd, png, res)
        if not checks:
            raise RuntimeError("the local vision model (Ollama) did not answer")
        shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).update(checks=checks, checks_for=looked))


def _fix_held(slug: str, pd: Path, shot: str, now) -> None:
    from . import crowd_passes
    png = pd / "keyframes" / f"{shot}.png"
    if not png.is_file():
        raise ValueError("Draw the keyframe first")
    edit_id = crowd_passes.edit_model(pd, shot, {})
    if not edit_id or not crowd_passes.edit_ready(edit_id):
        raise RuntimeError("No edit model is ready: start ComfyUI with Qwen-Image-Edit (Models & Hardware), then try again")
    doc = shot_setup.load(pd)
    checks = ((doc["shots"].get(shot) or {}).get("checks") or [])
    faults = fix_faults(checks)
    if not faults:
        if any(not c.get("passed") for c in checks):
            raise ValueError("The edit model does not move anyone. Check the camera and Who and where, then Draw again.")
        raise ValueError("The checks found nothing to fix. Draw again for another try, or Keep it.")
    res = shot_setup.resolved(pd, slug, shot, doc)
    p = shot_setup.plan(pd, slug, shot, changes=shot_setup.changes_for(res))
    names = list(res["cast"])
    now("The edit model is fixing " + ", ".join(c["name"] for c in checks if not c.get("passed")))
    crowd_passes.fix(pd, png, names, faults, random.randint(0, 2**31 - 1), pictures=crowd_passes.pictures_of(p, names), model=edit_id)
    now("Checking the fixed keyframe")
    looked = shot_setup._file_digest(png)
    again = shot_setup.identity_checks(pd, png, res)
    shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).update(checks=again, checks_for=looked, kept=None))


def _keep(pd: Path, shot: str) -> None:
    from . import keyframe_store
    png = pd / "keyframes" / f"{shot}.png"
    if not png.is_file():
        raise PlanError("There is no keyframe to keep yet")
    meta = keyframe_store.load(pd)
    locked = [str(x) for x in (meta.get("locked") or [])]
    if shot not in locked:
        meta["locked"] = locked + [shot]
        keyframe_store.save(pd, meta, [shot])
    shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).update(
        kept={"digest": shot_setup._file_digest(png), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}))


def _unkeep(pd: Path, shot: str) -> None:
    """Draw again on a kept keyframe: the user asked for it, so the lock Keep put on it comes off first."""
    from . import keyframe_store
    meta = keyframe_store.load(pd)
    locked = [str(x) for x in (meta.get("locked") or [])]
    if shot in locked:
        meta["locked"] = [x for x in locked if x != shot]
        keyframe_store.save(pd, meta, [shot])
    shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).update(kept=None))


@route("POST", "/api/v2_shot_setup")
def _shot_setup(r: Request) -> dict[str, Any]:
    """Step 18's Shot setup window (see the module's docstring)."""
    slug = str(r.body.get("project") or "").strip()
    shot = "".join(c for c in str(r.body.get("shot") or "").strip() if c.isalnum() or c in "-_")[:40]
    action = str(r.body.get("action") or "get")
    if not shot:
        raise PlanError("which shot?")
    pd = _pd(slug)
    note = ""
    try:
        if action in ("places_save", "camera_save", "moment_save", "views_save", "model_save", "places_reset", "camera_reset",
                      "preview", "draw_set", "guide", "draw", "fix", "keep") and _busy(slug, shot):
            raise PlanError(f"{shot} is busy; wait for it to finish")
        if action == "places_save":
            res = shot_setup.resolved(pd, slug, shot)
            if res["why"]:
                raise PlanError(res["why"])
            room = shot_setup.set3d.room_of(pd, res["set"])["room"]
            pieces = shot_setup.furniture(pd, res["set"])
            given = r.body.get("places") or {}
            if not isinstance(given, dict):
                raise PlanError("places must be given by name")
            clean = {}
            for n, p in given.items():
                if n not in res["places"]:
                    raise PlanError(f"{n} is not in this shot")
                animal = (bool(shot_setup.figure_size(pd, n, "character").get("animal"))
                          if res["places"][n].get("kind") == "character" else None)
                try:
                    clean[n] = shot_setup.validate_place(p if isinstance(p, dict) else {}, room, n, pieces, animal)
                except ValueError as e:
                    raise PlanError(str(e)) from None
            shot_setup.update(pd, lambda d: d["scenes"].setdefault(res["scene"], {}).setdefault("places", {}).update(clean))
            note = f"Saved where everyone is, for every shot of {res['scene']}."
        elif action == "places_reset":
            res = shot_setup.resolved(pd, slug, shot)
            shot_setup.update(pd, lambda d: d["scenes"].pop(res["scene"], None))
            note = "Back to Studio's first guesses of where everyone is."
        elif action == "camera_save":
            res = shot_setup.resolved(pd, slug, shot)
            if res["why"]:
                raise PlanError(res["why"])
            cam = shot_setup.validate_camera(r.body.get("camera") or {}, shot_setup.camera_places(pd, res["set"]),
                                             [n for n, p in res["places"].items() if p["kind"] == "character"])
            shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).update(camera=cam))
            note = "Saved the camera. Make the preview to see it."
        elif action == "camera_reset":
            shot_setup.update(pd, lambda d: (d["shots"].get(shot) or {}).pop("camera", None))
            note = "Back to the camera the shot list asks for."
        elif action == "moment_save":
            res = shot_setup.resolved(pd, slug, shot)
            given = r.body.get("moments") or {}
            if not isinstance(given, dict):
                raise PlanError("moments must be a list by name")
            bad = [n for n in given if n not in res["cast"]]
            if bad:
                raise PlanError(f"{', '.join(bad)} is not in this shot")
            clean = {n: " ".join(str(t or "").split())[:400] for n, t in given.items()}
            shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).setdefault("moments", {}).update(clean))
            note = "Saved the moment."
        elif action == "views_save":
            res = shot_setup.resolved(pd, slug, shot)
            given = r.body.get("views") or {}
            if not isinstance(given, dict):
                raise PlanError("views must be a list by name")
            clean = {}
            for n, v in given.items():
                if n not in res["views"]:
                    raise PlanError(f"{n} is not in this shot")
                v = str(v or "")
                if v and v not in res["views"][n]["options"]:
                    raise PlanError(f"{n} has no {shot_setup.VIEW_WORDS.get(v, v).lower()} picture in Step 12")
                clean[n] = v
            shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).setdefault("views", {}).update(clean))
            note = "Saved which picture of each character is used."
        elif action == "model_save":
            model = str(r.body.get("model") or "")
            if model not in shot_setup.MODELS:
                raise PlanError("pick one of the models")
            shot_setup.update(pd, lambda d: d["shots"].setdefault(shot, {}).update(model=model))
            note = "Saved the model that draws."
        elif action in ("preview", "draw_set", "guide"):
            res = shot_setup.resolved(pd, slug, shot)
            if res["why"]:
                raise PlanError(res["why"])
            cut = shot_setup.blocking(pd, res) if action == "guide" and not r.body.get("anyway") else ""
            if cut:
                raise PlanError(cut)
            if action == "preview":
                def job(now):
                    shot_setup.preview(pd, slug, res)
                    shot_setup._mark(pd, res, "preview", shot_setup._inputs(pd, res, "preview"))
            elif action == "draw_set":
                def job(now):
                    shot_setup.draw_set(pd, slug, res)
            else:
                def job(now):
                    shot_setup.make_guide(pd, slug, res)
            _work(slug, shot, JOBS[action], job)
        elif action in ("draw", "fix", "check") and keyframe_busy.busy(slug, shot):
            raise PlanError(keyframe_busy.refused(shot, keyframe_busy.busy(slug, shot)))
        elif action == "draw":
            fresh = bool(r.body.get("fresh"))
            if not r.body.get("anyway"):
                res = shot_setup.resolved(pd, slug, shot)
                cut = shot_setup.blocking(pd, res)
                if cut:
                    raise PlanError(cut)
            if r.body.get("unkeep"):
                _unkeep(pd, shot)
            _work(slug, shot, JOBS["draw"], lambda now: _draw(slug, pd, shot, fresh, now))
        elif action == "fix":
            _work(slug, shot, JOBS["fix"], lambda now: _fix(slug, pd, shot, now))
        elif action == "check":
            _work(slug, shot, JOBS["check"], lambda now: _check(slug, pd, shot, now))
        elif action in ("pose_make", "pose_keep"):
            name = str(r.body.get("name") or "")
            res = shot_setup.resolved(pd, slug, shot)
            if name not in res["cast"]:
                raise PlanError(f"{name} is not in this shot")
            key = shot_setup.pose_key(res["places"].get(name) or {})
            if not key:
                raise PlanError(f"{name} stands in this shot: set another pose under Who and where first")
            outfit = (res["views"].get(name) or {}).get("outfit") or ""
            if action == "pose_keep":
                try:
                    shot_setup.keep_pose(pd, name, key, outfit)
                except ValueError as e:
                    raise PlanError(str(e)) from None
                note = f"Kept: the guide now shows {name} {shot_setup.POSE_PICS[key]} (in every shot where they do)."
            else:
                _work(slug, shot, JOBS["pose_make"], lambda now: shot_setup.make_pose(pd, name, key, outfit))
        elif action == "keep":
            _keep(pd, shot)
            note = "Kept: this keyframe is locked, so no automatic run draws it again."
        elif action != "get":
            raise PlanError(f"unknown action {action}")
        out = shot_setup.state(pd, slug, shot)
    except ValueError as e:
        raise PlanError(str(e)) from None
    with _WORK_LOCK:
        w = dict(_WORK.get((slug, shot)) or {})
    return {"status": "ok", **out, "note": note, "working": bool(w.get("at")), "work_what": w.get("what") or "",
            "work_now": w.get("now") or "", "work_error": w.get("error") or ""}
