"""Routes for the reference prompt windows (see reference_prompts.py).

GET  /api/reference_prompts?project=&step=                 every reference prompt of the step
POST /api/reference_prompt_regen {project, step, name}      describe the item's reference again (in the background)
POST /api/reference_prompt_save  {project, step, name, prompt}   keep the user's edit of the prompt
"""
from __future__ import annotations

from pathlib import Path

from bookkit import SLUG_RE
from layout import project_dir

from . import reference_prompts, step_files
from .api import Request, route
from .common import PlanError


def _project(slug: object) -> Path:
    s = str(slug or "").strip()
    if not SLUG_RE.match(s):
        raise PlanError("pick a project first")
    pd = project_dir(s, "book")
    if not pd.is_dir():
        raise PlanError(f"no project {s!r}")
    return pd


def _step(v: object) -> int:
    try:
        return step_files.check_step(v)
    except ValueError as e:
        raise PlanError(str(e)) from None


def _existing(pd: Path, step: int, name: object) -> dict:
    rec = reference_prompts.get(pd, step, str(name or ""))
    if rec is None:
        raise PlanError("this item has no imported reference yet")
    return rec


def _source(pd: Path, rec: dict) -> Path:
    """The reference file the record names, only when it is still inside the project."""
    base = pd.resolve()
    src = (base / str(rec.get("source") or "")).resolve()
    if base not in src.parents or not src.is_file():
        raise PlanError("the imported reference file is gone: import it again")
    return src


@route("GET", "/api/reference_prompts")
def _reference_prompts(r: Request):
    pd = _project(r.q("project"))
    step = _step(r.q("step"))
    return {"step": step, "items": reference_prompts.list_step(pd, step)}


@route("POST", "/api/reference_prompt_regen")
def _reference_prompt_regen(r: Request):
    pd = _project(r.body.get("project"))
    step = _step(r.body.get("step"))
    rec = _existing(pd, step, r.body.get("name"))
    return {"status": "ok", "item": reference_prompts.generate_in_background(pd, step, rec["name"], _source(pd, rec))}


@route("POST", "/api/reference_prompt_save")
def _reference_prompt_save(r: Request):
    pd = _project(r.body.get("project"))
    step = _step(r.body.get("step"))
    rec = _existing(pd, step, r.body.get("name"))
    prompt = str(r.body.get("prompt") or "").strip()
    if not prompt:
        raise PlanError("the prompt is empty")
    if len(prompt) > 8000:
        raise PlanError("the prompt is too long (8000 characters at most)")
    item = reference_prompts.record(pd, step, rec["name"], source=rec.get("source") or "", prompt=prompt,
                                    engine=rec.get("engine") or "", edited=True)
    return {"status": "ok", "item": item}
