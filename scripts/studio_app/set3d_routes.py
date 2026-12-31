"""Routes of Step 13's Room layout panel (set3d.py, local_runners/blender_room.py).

POST /api/v2_set3d {project, name, action}
    "get" (or none)   the panel's state: the layout, the Sizes table's furniture, what was built last
    "save"            {room, openings, items}: the layout the user measured (the Sizes table takes the room's size)
    "build"           build the set in Blender (room.glb, plan.png, view.png); runs in the background
    "measure"         {file, page}: how big an imported file reads in its own units, and the unit offered first; a
                      plan sent as a JPG, WebP, PNG or PDF (that page) is made an SVG first (plan_svg.py) and that is
                      the file measured
    "import"          {file, unit | width, height}: the imported file becomes the set, then it is built
    "open"            {file?, width?, height?}: Blender's window with the set as built (room.blend), or with an SVG
                      plan of the set (blender_room.open_svg: scaled to its width, walls of that height)
    "clear"           take the layout, the imports and what was built away
The answer's "working" is true while Blender builds; "work_error" says why the last build failed.

POST /api/set3d_upload?project&set&filename   (handler.py streams the file here: import_file below)
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

import set3d
from layout import project_dir as pdir

from .api import Request, route
from .common import PlanError

log = logging.getLogger("studio.set3d_routes")

_WORK: dict[tuple[str, str], dict[str, Any]] = {}       # (project, set) -> {"at", "what", "error"}
_WORK_LOCK = threading.Lock()


def _pd(slug: str) -> Path:
    try:
        return pdir(slug, "book")
    except ValueError as e:
        raise PlanError(str(e)) from None


def _work(slug: str, pd: Path, name: str, what: str, fn) -> None:
    """Run fn in the background, once at a time for a set; the page asks how it goes."""
    k = (slug, name)
    with _WORK_LOCK:
        if (_WORK.get(k) or {}).get("at"):
            raise PlanError(f"{name} is already being built; wait for it")
        _WORK[k] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "what": what, "error": ""}

    def go() -> None:
        err = ""
        try:
            fn()
        except Exception as e:                       # noqa: BLE001  (shown to the user; the build may fail many ways)
            log.warning("set3d: %s of %s failed: %s", what, name, e)
            err = str(e) or type(e).__name__
        with _WORK_LOCK:
            _WORK[k] = {"at": "", "what": what, "error": err}

    threading.Thread(target=go, name=f"set3d-{slug}", daemon=True).start()


def _build(slug: str, pd: Path, name: str) -> None:
    from local_runners import blender_room
    blender_room.build(pd, slug, name)


def _import(slug: str, pd: Path, name: str, fname: str, unit: str, width: Any, height: Any) -> None:
    from local_runners import blender_room
    raw = blender_room.measure(set3d.import_dir(pd, name) / fname)
    set3d.set_model(pd, name, fname, raw, unit, width, height)
    blender_room.build(pd, slug, name)


@route("POST", "/api/v2_set3d")
def _set3d(r: Request) -> dict[str, Any]:
    """Step 13's Room layout panel (see the module's docstring)."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()[:200]
    action = str(r.body.get("action") or "get")
    if not name:
        raise PlanError("which set?")
    pd = _pd(slug)
    extra: dict[str, Any] = {}
    try:
        if action == "save":
            extra["note"] = set3d.save(pd, name, r.body)["note"]
        elif action == "build":
            if not set3d.has_build(pd, name):
                raise PlanError("Save the room's size first.")
            _work(slug, pd, name, "build", lambda: _build(slug, pd, name))
        elif action in ("measure", "import"):
            fname = set3d.safe_file(str(r.body.get("file") or ""))
            if not (set3d.import_dir(pd, name) / fname).is_file():
                raise PlanError(f"{fname} was not uploaded")
            if action == "measure":
                from local_runners import blender_room
                if Path(fname).suffix.lower() in set3d.PLAN_EXTS:      # a picture or a PDF: made an SVG plan first
                    try:
                        page = max(0, int(r.body.get("page") or 1) - 1)
                    except (TypeError, ValueError):
                        raise PlanError("the page is a whole number") from None
                    fname, extra["converted"] = set3d.as_plan(pd, name, fname, page)
                raw = blender_room.measure(set3d.import_dir(pd, name) / fname)
                extra["measure"] = {"file": fname, "raw": raw, "unit": set3d.guess_unit(Path(fname).suffix.lower(), raw),
                                    "own_units": set3d.MODEL_EXTS[Path(fname).suffix.lower()] == "own",
                                    "plan": Path(fname).suffix.lower() == ".svg"}
            else:
                unit, width, height = str(r.body.get("unit") or ""), r.body.get("width"), r.body.get("height")
                set3d.scale_of(Path(fname).suffix.lower(), {"w": 1, "d": 1, "h": 1}, unit, width)   # refused now, not later
                _work(slug, pd, name, "import", lambda: _import(slug, pd, name, fname, unit, width, height))
        elif action == "open":
            from local_runners import blender_room, blender_runner
            fname = str(r.body.get("file") or "")
            if fname:                                  # a plan: Blender's window with the SVG in it, true size
                fname = set3d.safe_file(fname)
                svg = set3d.import_dir(pd, name) / fname
                if svg.suffix.lower() != ".svg" or not svg.is_file():
                    raise PlanError(f"{fname} is not an SVG plan of this set")
                extra["opened"] = blender_room.open_svg(svg, width=r.body.get("width"), height=r.body.get("height"),
                                                        blend=svg.with_suffix(".blend"))
            else:                                      # the set as built
                blend = set3d.folder(pd, name) / "room.blend"
                if not blend.is_file():
                    raise PlanError("Build the set first: there is no room.blend yet")
                extra["opened"] = blender_runner.launch_blender_live(blend)
        elif action == "clear":
            with _WORK_LOCK:
                if (_WORK.get((slug, name)) or {}).get("at"):
                    raise PlanError(f"{name} is being built; wait for it")
            set3d.clear(pd, name)
        elif action != "get":
            raise PlanError(f"unknown action '{action}'")
    except ValueError as e:
        raise PlanError(str(e)) from None
    except RuntimeError as e:                         # Blender could not read the file
        raise PlanError(str(e)) from None
    with _WORK_LOCK:
        w = dict(_WORK.get((slug, name)) or {})
    return {"status": "ok", **set3d.state(pd, slug, name), **extra, "working": bool(w.get("at")),
            "work_what": w.get("what") or "", "work_error": w.get("error") or ""}


def import_file(slug: str, name: str, fname: str, stream, size: int) -> dict[str, Any]:
    """Save an uploaded model in the set's import folder (handler.py streams it). PlanError says why not."""
    name = str(name or "").strip()[:200]
    if not name:
        raise PlanError("which set?")
    pd = _pd(slug)
    try:
        fname = set3d.safe_file(fname)
    except ValueError as e:
        raise PlanError(str(e)) from None
    if size <= 0 or size > set3d.MAX_IMPORT:
        raise PlanError(f"the file must be 1 byte to {set3d.MAX_IMPORT // 2**20} MB")
    d = set3d.import_dir(pd, name)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / (fname + ".part")
    left = size
    try:
        with open(tmp, "wb") as f:
            while left:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            raise PlanError("the upload stopped before the end; try again")
        tmp.replace(d / fname)
    finally:
        tmp.unlink(missing_ok=True)
    return {"file": fname, "bytes": size}
