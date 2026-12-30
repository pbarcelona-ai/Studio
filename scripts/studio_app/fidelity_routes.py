"""Routes of the checks that keep the film to the user's input (the story-fidelity fixes).

  POST /api/v2_story_facts          {project, force?}  the input's locked facts (story_facts.py) and where the book differs
  POST /api/v2_story_facts_restore  {project}          put the input's facts back into the continuity book
  POST /api/v2_screenplay_check     {project, fix?}    buried scene headings and missing story (screenplay_check.py);
                                                       fix: split the headings and write a missing ending
  POST /api/v2_shot_sync            {project}          where the shot list does not film the screenplay (shot_sync.py)
  POST /api/v2_item_sizes           {project, web?, run?}  every item's real-world size (item_sizes.py)
  POST /api/v2_sizes_table          {project, action?}  Step 08's Sizes table: the user's sizes over the screenplay's
                                                       (sizes_table.py); action "read" reads the screenplay again
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

import item_sizes
import screenplay_check
import shot_sync
import sizes_table
import story_facts
from bookkit import SLUG_RE
from layout import project_dir

from .api import Request, route
from .common import PlanError


log = logging.getLogger("studio.fidelity_routes")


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


_READING: dict[str, dict[str, Any]] = {}       # the screenplay's sizes being read, by project: {"at", "error"}
_READING_LOCK = threading.Lock()


def _read_sizes(slug: str, pd) -> None:
    """Read the screenplay's sizes (item_sizes.audit, the local writer: minutes) off the request."""
    err = ""
    try:
        item_sizes.audit(pd)
    except Exception as e:  # noqa: BLE001  (said on the page)
        log.warning("sizes: reading the screenplay failed: %s", e)
        err = str(e) or type(e).__name__
    with _READING_LOCK:
        _READING[slug] = {"at": "", "error": err, "done": time.time()}


@route("POST", "/api/v2_sizes_table")
def _sizes_table(r: Request) -> dict[str, Any]:
    """Step 08's Sizes table (sizes_table.py): every item's size, where it came from and what the checks say.
    {"action": "set", "name", "typed": {"w"|"d"|"h": text in any unit, "" to follow again}, "kind", "age",
    "floors", "preset", "rel": {"of", "times", "axis", "own"} | null} saves the user's sizes of one item, which
    override the screenplay's; {"action": "reset", "name"} gives it the screenplay's size again;
    {"action": "add", "name", "kind", "what"} adds an item the screenplay does not name; {"action": "remove",
    "name"} deletes an item (one of the screenplay's is left out until {"action": "restore", "name"} brings it
    back; the answer's "deleted" lists them); {"action": "read"} reads the screenplay's sizes again in the background (the
    local writer takes minutes; the answer's "reading" is true until it is done, then "read_error" says if it
    failed). A size that is not one exact length is refused with what to write."""
    pd = _pd(r)
    slug = str(r.body.get("project") or "").strip()
    action = str(r.body.get("action") or "")
    name = str(r.body.get("name") or "").strip()
    try:
        if action == "read":
            with _READING_LOCK:
                if not (_READING.get(slug) or {}).get("at"):
                    _READING[slug] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "error": ""}
                    threading.Thread(target=_read_sizes, args=(slug, pd), name=f"sizes-{slug}", daemon=True).start()
            doc = sizes_table.table(pd)
        elif action == "set":
            doc = sizes_table.set_row(pd, name, r.body)
        elif action == "reset":
            doc = sizes_table.reset_row(pd, name)
        elif action == "add":
            doc = sizes_table.add_item(pd, name, str(r.body.get("kind") or ""), str(r.body.get("what") or ""))
        elif action == "remove":
            doc = sizes_table.remove_item(pd, name)
        elif action == "restore":
            doc = sizes_table.restore_item(pd, name)
        elif action in ("", "get"):
            doc = sizes_table.table(pd)
        else:
            raise PlanError(f"unknown action '{action}'")
    except ValueError as e:
        raise PlanError(str(e)) from None
    with _READING_LOCK:
        st = dict(_READING.get(slug) or {})
    return {"status": "ok", **doc, "reading": bool(st.get("at")), "read_error": st.get("error") or "",
            "read_done": st.get("done") or 0}


@route("POST", "/api/v2_shot_sync")
def _shot_sync(r: Request) -> dict[str, Any]:
    pd = _pd(r)
    issues = shot_sync.check(pd)
    return {"status": "ok", "issues": issues, "summary": shot_sync.summary(issues)}
