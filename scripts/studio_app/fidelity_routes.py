"""Routes of the checks that keep the film to the user's input (the story-fidelity fixes).

  POST /api/v2_story_facts          {project, force?}  the input's locked facts (story_facts.py) and where the book differs
  POST /api/v2_story_facts_restore  {project}          put the input's facts back into the continuity book
  POST /api/v2_screenplay_check     {project, fix?}    buried scene headings and missing story (screenplay_check.py);
                                                       fix: split the headings and write a missing ending
  POST /api/v2_shot_sync            {project}          where the shot list does not film the screenplay (shot_sync.py)
"""
from __future__ import annotations

from typing import Any

import item_sizes
import screenplay_check
import shot_sync
import story_facts
from bookkit import SLUG_RE
from layout import project_dir

from .api import Request, route
from .common import PlanError


def _pd(r: Request):
    slug = str(r.body.get("project") or "").strip()
    if not slug or not SLUG_RE.match(slug) or not project_dir(slug, "book").is_dir():
        raise PlanError("unknown project")
    return project_dir(slug, "book")


@route("POST", "/api/v2_story_facts")
def _facts(r: Request) -> dict[str, Any]:
    pd = _pd(r)
    doc = story_facts.build(pd, force=bool(r.body.get("force")))
    return {"status": "ok", "facts": doc, "conflicts": story_facts.check_book(pd, facts=doc)}


@route("POST", "/api/v2_story_facts_restore")
def _restore(r: Request) -> dict[str, Any]:
    pd = _pd(r)
    story_facts.build(pd)
    return {"status": "ok", **story_facts.restore_book(pd)}


@route("POST", "/api/v2_screenplay_check")
def _screenplay_check(r: Request) -> dict[str, Any]:
    pd = _pd(r)
    story_facts.build(pd)                         # the input's lines are what the screenplay is checked against
    out: dict[str, Any] = {"status": "ok"}
    import step_lock
    locked = out["step_locked"] = step_lock.audit_only_reports(pd, 8)
    if r.body.get("fix") and not locked:          # an approved script (or the user's own) is only reported on
        out["split"] = screenplay_check.split_headings(pd).get("fixed") or []
        out["written"] = screenplay_check.write_missing(pd)
        out["put_back"] = screenplay_check.put_back_lines(pd)    # a line the writer left out is said again
        out["forms"] = screenplay_check.split_forms(pd)         # a toy that becomes a real man: two characters
    out.update(screenplay_check.report(pd))
    if out.get("put_back", {}).get("placed") and isinstance(out.get("written"), dict):
        # a part of the story the writer could not write is "left" only while its lines are still missing
        still = {" ".join(screenplay_check._words(m["text"])) for m in out.get("missing_lines") or []}
        out["written"]["left"] = [g for g in out["written"].get("left") or []
                                  if any(" ".join(screenplay_check._words(ln["text"])) in still for ln in g.get("lines") or [])]
    return out


@route("POST", "/api/v2_item_sizes")
def _item_sizes(r: Request) -> dict[str, Any]:
    """The real-world size of every character, prop and place of the screenplay, checked (item_sizes.py): the sizes
    the screenplay gives, the rest flagged for the user to write in; {"web": true} (the autopilot) fills them from a
    web search. {"run": false}: the last audit, without running it again."""
    pd = _pd(r)
    doc = item_sizes.load(pd) if r.body.get("run") is False else item_sizes.audit(pd, web=bool(r.body.get("web")))
    return {"status": "ok", **doc}


@route("POST", "/api/v2_shot_sync")
def _shot_sync(r: Request) -> dict[str, Any]:
    pd = _pd(r)
    issues = shot_sync.check(pd)
    return {"status": "ok", "issues": issues, "summary": shot_sync.summary(issues)}
