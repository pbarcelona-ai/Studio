"""The lock of a step on the page (scripts/step_lock.py): once a step is approved, only the user changes it.

GET  /api/v2_step_locks?project              {"locks": {"8": {"at"}}, "compare": [steps with an approved copy to compare]}
POST /api/v2_step_lock {project, step, locked}         lock (approve) or unlock a step
GET  /api/v2_step_changes?project&step       what differs from the approved copy
POST /api/v2_step_restore {project, step}    put the approved text back

guard() runs before every POST route (api.dispatch), guard_job() before every script job (jobs.JOB.start). A request that
has the AI, or a sync, write into a locked step is answered 423 with "locked_steps"; the page (step_lock.js) asks the
user, unlocks those steps and sends it again. Make Full Film is not asked: the step is left as it is.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import step_lock
from bookkit import SLUG_RE, slugify
from layout import project_dir

from . import step_numbers as S
from .api import HttpError, Request, route
from .common import PlanError

Steps = tuple[int, ...]
Rule = Callable[[dict[str, Any]], Steps]


def _always(*steps: int) -> Rule:
    return lambda _b: steps


def _when(test: Callable[[dict[str, Any]], bool], *steps: int) -> Rule:
    return lambda b: steps if test(b) else ()


def _of_step(b: dict[str, Any]) -> Steps:
    n = str(b.get("step") or S.KEYFRAMES)
    return (int(n),) if n.isdigit() else ()


# Requests that have the AI (or a sync from other steps) write these steps. The user's own saves are not here.
REWRITES: dict[str, Rule] = {
    "/api/v2_ingest_book": _always(S.CHAPTERS),
    "/api/sources_to_chapters": _always(S.CHAPTERS),
    "/api/v2_beats_sync_from_screenplay": _always(S.OUTLINE),
    "/api/screenplay_edit": _when(lambda b: b.get("action") == "rewrite_scene", S.SCREENPLAY),
    "/api/v2_humanize_script": _when(lambda b: bool(b.get("apply", True)), S.SCREENPLAY),
    "/api/continuity_bootstrap": _always(S.CONTINUITY),
    "/api/v2_story_facts_restore": _always(S.CONTINUITY),
    "/api/v2_props_backdrops_extract": _always(S.PROPS),
    "/api/v2_cast_merge": _always(S.CAST, S.SHOTS),
    "/api/v2_turnarounds_sync_descriptions": _always(S.CAST),
    "/api/characters": _when(lambda b: b.get("action") == "sync" and not b.get("dry_run"), S.CAST),
    "/api/v2_set_analyze_sync": _always(S.SETS),
    "/api/media_autoedit": _always(S.SHOTS),
    "/api/shot_list": _always(S.SHOTS),
    "/api/v2_keyframe_sync_prompts": _always(S.KEYFRAMES),
    "/api/v2_prompt_fix": _of_step,
    "/api/edl_suggest": _always(S.TIMELINE),
    "/api/edl_edit": _when(lambda b: b.get("op") == "reassemble", S.TIMELINE),
}
# The user's own choices on the page; in Make Full Film nobody chose them, so a locked step keeps what it has.
UNATTENDED: dict[str, Rule] = {
    "/api/global_params": _always(S.STYLE),
    "/api/production_rating": _always(S.SCOPE),
    "/api/v2_item_sizes": _when(lambda b: b.get("run") is not False, S.SCREENPLAY),
    "/api/redo_audio": _always(S.VOICES, S.DIALOGUE),
    "/api/v2_sound_design_render": _always(S.SCORE),
    "/api/v2_lipsync_run": _always(S.POLISH),
    "/api/v2_audio_mix_render": _always(S.MIX),
    "/api/edl_edit": _always(S.TIMELINE),
}
# The scripts a job runs, and the steps each writes
SCRIPTS: dict[str, Steps] = {
    "book_ingest.py": (S.CHAPTERS,),
    "read_it_in.py": (S.COVERAGE, S.SCOPE, S.OUTLINE, S.SCREENPLAY),
    "book_adapt.py": (S.OUTLINE,),
    "book_screenplay.py": (S.SCREENPLAY,),
    "continuity_book.py": (S.CONTINUITY,),
    "book_continuity.py": (S.CONTINUITY,),
    "shot_list.py": (S.SHOTS,),
    "sound_design.py": (S.SCORE,),
}


class LockedError(HttpError):
    """423: the steps the request would rewrite are locked."""

    def __init__(self, steps: Steps):
        names = ", ".join(f"Step {n:02d} {S.STEPS[n - 1][3]}" for n in steps)
        one = len(steps) == 1
        super().__init__(423, f"{names} {'is' if one else 'are'} approved and locked: only you change {'it' if one else 'them'}.")
        self.extra = {"locked_steps": list(steps)}


def _project(b: dict[str, Any]) -> Path | None:
    slug = str(b.get("project") or "").strip()
    if not slug and b.get("filename"):
        slug = slugify(Path(str(b["filename"])).stem)
    if not slug or not SLUG_RE.match(slug):
        return None
    pd = project_dir(slug, "book")
    return pd if pd.is_dir() else None


def _refuse(pd: Path | None, steps: Steps) -> None:
    locked = tuple(n for n in steps if step_lock.is_locked(pd, n)) if pd is not None else ()
    if locked:
        raise LockedError(locked)


def guard(path: str, body: dict[str, Any]) -> None:
    """Raise LockedError when this request would rewrite a locked step."""
    rule = (UNATTENDED.get(path) if step_lock.is_automatic() else None) or REWRITES.get(path)
    if rule is None:
        return
    steps = rule(body)
    if steps:
        _refuse(_project(body), steps)


def guard_job(steps: list[dict[str, Any]]) -> None:
    """The same for a job: each script with the project it is run on (its first argument that is not an option)."""
    for st in steps:
        argv = [str(a) for a in st.get("argv") or []]
        for i, a in enumerate(argv):
            writes = SCRIPTS.get(os.path.basename(a.replace("\\", "/")))
            slug = argv[i + 1] if i + 1 < len(argv) else ""
            if not writes:
                continue
            if "--audiobook" in argv:                      # sound_design.py only joins what is there
                continue
            _refuse(_project({"project": slug}), writes)
            break


# ----- the page ------------------------------------------------------------------------------------------------
def _pd(value: object) -> Path:
    pd = _project({"project": value})
    if pd is None:
        raise PlanError("unknown project")
    return pd


def _step(value: object) -> int:
    s = str(value or "")
    if not re.fullmatch(r"\d{1,2}", s) or not 1 <= int(s) <= S.LAST:
        raise PlanError(f"step (1-{S.LAST}) is required")
    return int(s)


def view(pd: Path) -> dict[str, Any]:
    locks = {str(k): v for k, v in step_lock.load(pd).items()}
    if str(S.SCREENPLAY) not in locks and step_lock.is_locked(pd, S.SCREENPLAY):
        locks[str(S.SCREENPLAY)] = {"at": ""}
    return {"locks": locks, "compare": [n for n in step_lock.COMPARE if step_lock.changes_known(pd, n)]}


@route("GET", "/api/v2_step_locks")
def _locks(r: Request) -> dict[str, Any]:
    pd = _project({"project": r.q("project")})
    return view(pd) if pd is not None else {"locks": {}, "compare": []}


@route("POST", "/api/v2_step_lock")
def _set_lock(r: Request) -> dict[str, Any]:
    pd, step = _pd(r.body.get("project")), _step(r.body.get("step"))
    if step_lock.is_automatic():
        raise PlanError("only the user locks and unlocks a step")
    if r.body.get("locked"):
        step_lock.lock(pd, step)
    else:
        step_lock.unlock(pd, step)
    return view(pd)


@route("GET", "/api/v2_step_changes")
def _changes(r: Request) -> dict[str, Any]:
    return step_lock.changes(_pd(r.q("project")), _step(r.q("step")))


@route("POST", "/api/v2_step_restore")
def _restore(r: Request) -> dict[str, Any]:
    pd, step = _pd(r.body.get("project")), _step(r.body.get("step"))
    try:
        return {"restored": step_lock.restore(pd, step), **view(pd)}
    except ValueError as e:
        raise PlanError(str(e)) from e
