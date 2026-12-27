"""The continuity book and the director's breakdown + shot list for the page (milestone M4), each with its review gate.

POST /api/continuity_book {project, engine, claude_model}        write it (a job: scripts/continuity_book.py)
GET  /api/continuity_book?project=                              {book, gate}
POST /api/continuity_edit {project, kind, name, fields}          change one character / location / prop by hand
POST /api/continuity_approve {project}
POST /api/shot_list {project, engine, claude_model, force}       write it (a job: scripts/shot_list.py)
GET  /api/shot_list?project=                                    {list, gate}
POST /api/shot_edit {project, scene, n, action: edit|move|delete|add, fields, to}
POST /api/shot_list_approve {project}
"""
from __future__ import annotations

from pathlib import Path

import continuity_book
import gates
import shot_list
from layout import project_dir

from . import conflicts
from .api import Request, route
from .common import PlanError
from .jobs import JOB
from .steps import engine_args, requested_engine


def _book(slug) -> Path:
    try:
        d = project_dir(str(slug or ""), "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not d.is_dir():
        raise PlanError("pick a book first")
    return d


def _job(script: str, label: str, body: dict, force: bool = False) -> dict:
    slug = str(body.get("project") or "")
    _book(slug)
    engine = requested_engine(body)
    argv = ["python3", script, slug] + (["--engine", "fake"] if engine == "fake" else engine_args(body)) + (["--force"] if force else [])
    ahead = JOB.start([{"label": label, "argv": argv, "env": {}}], body, queue=bool(body.get("queue")))
    return {"started": ahead == 0, "ahead": ahead}


def _cb_view(d: Path) -> dict:
    book = continuity_book.load(d)
    data = [book.get("characters", []), book.get("locations", []), book.get("props", [])]
    return {"book": book if book else None, "gate": gates.status(d, "continuity", data)}


def _sl_view(d: Path) -> dict:
    sl = shot_list.load(d)
    return {"list": sl or None, "gate": gates.status(d, "shotlist", shot_list.gate_data(sl))}


@route("POST", "/api/continuity_book")
def _cb_start(r: Request):
    return _job("continuity_book.py", "Write the continuity book from the screenplay", r.body)


@route("POST", "/api/continuity_bootstrap")
def _cb_bootstrap(r: Request):
    d = _book(r.body.get("project"))
    try:
        continuity_book.bootstrap_from_readin(d)
    except (continuity_book.ContinuityError, ValueError) as e:
        raise PlanError(str(e)) from e
    return _cb_view(d)


@route("GET", "/api/continuity_book")
def _cb_get(r: Request):
    try:
        return _cb_view(_book(r.q("project")))
    except PlanError:
        return {"book": None, "gate": {"approved": False, "approved_at": "", "changed_since": False}}


@route("POST", "/api/continuity_edit")
def _cb_edit(r: Request):
    import continuity_sync

    d = _book(r.body.get("project"))
    conflicts.check("continuity", r.body)
    fields = r.body.get("fields")
    if not isinstance(fields, dict):
        raise PlanError("fields must be an object")
    kind = str(r.body.get("kind", ""))
    name = str(r.body.get("name", ""))
    prev_book = continuity_book.load(d)
    prev_item = next(
        (x for x in (prev_book.get(kind) or []) if isinstance(x, dict) and str(x.get("name") or "") == name),
        {},
    )
    try:
        updated_item = continuity_book.edit(d, kind, name, fields)
    except ValueError as e:
        raise PlanError(str(e)) from e

    slug = str(r.body.get("project") or d.name)
    sync_report: dict = {"updated_steps": [], "changes": [], "preserved": []}
    if kind == "characters":
        sync_report = continuity_sync.sync_character_profile(
            d,
            slug,
            name=name,
            old_token=str(prev_item.get("token") or ""),
            new_token=str(updated_item.get("token") or ""),
            old_voice=str(prev_item.get("voice") or ""),
            new_voice=str(updated_item.get("voice") or ""),
            source_step="continuity",
        )
    elif kind == "locations":
        sync_report = continuity_sync.sync_location_change(
            d,
            slug,
            name=name,
            old_desc=str(prev_item.get("token") or prev_item.get("description") or ""),
            new_desc=str(updated_item.get("token") or ""),
            source_step="continuity",
        )
    res = _cb_view(d)
    res["sync_report"] = sync_report
    return res


@route("POST", "/api/continuity_approve")
def _cb_approve(r: Request):
    d = _book(r.body.get("project"))
    book = continuity_book.load(d)
    if not book.get("characters"):
        raise PlanError("there is no continuity book to approve yet")
    gates.approve(d, "continuity", [book.get("characters", []), book.get("locations", []), book.get("props", [])])
    return _cb_view(d)


@route("POST", "/api/shot_list")
def _sl_start(r: Request):
    d = _book(r.body.get("project"))
    book = continuity_book.load(d)
    if not gates.approved(d, "continuity", [book.get("characters", []), book.get("locations", []), book.get("props", [])]):
        raise PlanError("approve the continuity book first: the shot list is written from it")
    return _job("shot_list.py", "Write the director's breakdown and the shot list", r.body, force=bool(r.body.get("force")))


@route("GET", "/api/shot_list")
def _sl_get(r: Request):
    try:
        return _sl_view(_book(r.q("project")))
    except PlanError:
        return {"list": None, "gate": {"approved": False, "approved_at": "", "changed_since": False}}


def _known_set(d, r: Request, name: object) -> str:
    """The Step 13 set the page names, checked: it has a picture. "" is the set of the scene heading."""
    key = str(name or "").strip()
    if key:
        from . import keyframe_context
        ctx = keyframe_context.load_keyframe_project_context(str(r.body.get("project") or d.name), d)
        if not keyframe_context.picked_set(ctx, {"set_name": key}):
            raise PlanError(f"The set '{key}' has no picture in Step 13. Make one there first.")
    return key


@route("POST", "/api/shot_edit")
def _sl_edit(r: Request):
    import continuity_sync

    d = _book(r.body.get("project"))
    conflicts.check("shotlist", r.body)
    sid, action = str(r.body.get("scene", "")), str(r.body.get("action", "edit"))
    sync_report: dict = {"updated_steps": [], "changes": [], "preserved": []}
    try:
        n = int(r.body.get("n", 0))
        if action == "edit":
            fields = r.body.get("fields")
            if not isinstance(fields, dict):
                raise PlanError("fields must be an object")
            _known_set(d, r, fields.get("set_name"))
            shot_list.edit_shot(d, sid, n, fields)
            sync_report = continuity_sync.sync_shot_edit(
                d, str(r.body.get("project") or d.name), scene_id=sid, shot_n=n, fields=fields,
            )
        elif action == "scene_set":                          # Step 18: the whole scene in one set
            name = _known_set(d, r, r.body.get("set_name"))
            for k in shot_list.set_scene_place(d, sid, name):
                one = continuity_sync.sync_shot_edit(d, str(r.body.get("project") or d.name), scene_id=sid, shot_n=k,
                                                     fields={"set_name": name})
                for part in ("updated_steps", "changes", "preserved"):
                    sync_report[part] += [x for x in one.get(part) or [] if x not in sync_report[part]]
        elif action == "move":
            shot_list.move_shot(d, sid, n, int(r.body.get("to", 0)))
        elif action == "delete":
            shot_list.delete_shot(d, sid, n)
        elif action == "add":
            shot_list.add_shot(d, sid, n)
        else:
            raise PlanError("action is edit, scene_set, move, delete or add")
    except (TypeError, ValueError, shot_list.ShotListError) as e:
        raise PlanError(str(e)) from e
    res = _sl_view(d)
    res["sync_report"] = sync_report
    return res


@route("POST", "/api/shot_list_approve")
def _sl_approve(r: Request):
    d = _book(r.body.get("project"))
    sl = shot_list.load(d)
    if not sl.get("scenes"):
        raise PlanError("there is no shot list to approve yet")
    import shot_sync
    problems = shot_sync.check(d, sl)            # it has to film the screenplay as it is now, scene by scene, line by line
    if problems:
        raise PlanError(shot_sync.summary(problems))
    gates.approve(d, "shotlist", shot_list.gate_data(sl))
    return _sl_view(d)
