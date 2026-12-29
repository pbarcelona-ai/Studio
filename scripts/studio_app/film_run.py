"""The film's run on the page: every step's state, the running log and the buttons (the run itself: autopilot_run.py).

GET  /api/v2_film_run?project              {"running", "job_id", "pausing", "stage", "next_key", "steps": [one row per step]}
POST /api/v2_film_run {project, action, step?, reason?, cfg?, ...}
     pause    the run ends after the picture, clip or line it is making now
     stop     it ends at once; what is made is kept
     redo     this step again, through the same function as Make Full Film (what is there is kept, what is missing is made)
     check    look at this step now, nothing is made
     accept   this step is good enough as it is; the reason is kept
     (continue = POST /api/v2_autopilot_run without restart)
GET  /api/v2_film_run_log?project&since    {"rows": [...], "next"}: the log from place `since`

What the user makes with a step's own buttons goes into the same log (page_request, script_ended), and Approve & Next
runs the same check as the run does (after_approval).
"""
from __future__ import annotations

import contextlib
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import step_lock
import step_reports
from bookkit import SLUG_RE
from layout import project_dir

from . import attention, autopilot_run, render_jobs, step_numbers
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("film_run")

# state -> what the page says
LABELS = {"waiting": "Not started", "ready": "Ready", "running": "Running", "checking": "Checking", "redoing": "Making again", "fixing": "Making faulty items again",
          "passed": "Passed", "error": "Completed with error", "accepted": "Accepted by you", "check": "Needs checking",
          "stopped": "Stopped"}
_WORST = ("error", "running", "stopped", "check", "waiting", "accepted", "passed")


def _pd(slug: Any) -> Path:
    slug = str(slug or "").strip()
    if not SLUG_RE.match(slug):
        raise PlanError("project is required")
    pd = project_dir(slug, "book")
    if not pd.is_dir():
        raise PlanError(f"there is no project {slug}")
    return pd


def _step(value: Any) -> int:
    n = str(value or "")
    if not n.isdigit() or not 1 <= int(n) <= step_numbers.LAST:
        raise PlanError(f"step (1-{step_numbers.LAST}) is required")
    return int(n)


# ---------------------------------------------------------------- the steps as the page shows them
def _row(pd: Path, step: int, steps: dict[str, dict[str, Any]], versions: dict[str, str], running: bool) -> dict[str, Any]:
    keys = step_reports.keys_of(step)
    recs, states, why = [steps.get(k) or {} for k in keys], [], ""
    for k, rec in zip(keys, recs):
        st = str(rec.get("state") or "waiting")
        if st == "running" and not running:                    # Studio was closed while it was made
            st = "stopped"
        words = str(rec.get("reason") or "") if st in ("check", "accepted", "passed") else ""
        if st in step_reports.DONE and not running:
            what, changed = step_reports.stale(pd, k, rec, versions)
            if what:
                st, words = "check", changed
        states.append(st)
        why = why or words
    state = min(states, key=_WORST.index)
    if state == "waiting" and any(s in step_reports.DONE for s in states):
        why = "the score is done; the sound effects are made from the clips, after Step 19"
    now = next((r for r, s in zip(recs, states) if s == "running"), None)
    if now:
        state = "checking" if now.get("doing") == "check" else "fixing" if now.get("doing") == "redo" else "redoing" if int(now.get("try") or 0) > 1 else "running"
    many = len(keys) > 1

    def every(name: str) -> list[Any]:
        return [x for r in recs for x in r.get(name) or []]
    title = step_numbers.STEPS[step - 1][3]
    ok = {i for r in recs for i in step_reports.accepted(pd, r)}
    return {"step": step, "title": title, "state": state, "label": LABELS[state] + (f" ({now['redo']} of {now.get('redos', 2)})" if state == "fixing" else ""), "why": why, "locked": step_lock.is_locked(pd, step),
            "try": max(int(r.get("try") or 0) for r in recs), "at": max(str(r.get("at") or "") for r in recs),
            "seconds": round(sum(float(r.get("seconds") or 0) for r in recs), 1),
            "problems": [{**p, "accepted": p["id"] in ok} for p in every("not_made")], "warnings": every("warnings"),
            "mended": every("mended"), "products": [f"steps/{step_numbers.folder_name(step)}/{f}" for f in every("products")],
            "used": recs[0].get("used") or {} if not many else {k: r.get("used") or {} for k, r in zip(keys, recs)}}


def view(slug: str, pd: Path) -> dict[str, Any]:
    job = autopilot_run.current_job(slug)
    steps, versions = step_reports.load(pd), {}
    rows = [_row(pd, n, steps, versions, bool(job)) for n in range(1, step_numbers.LAST + 1)]
    todo = next((r for r in rows if r["state"] not in step_reports.DONE), None)
    if todo and todo["state"] == "waiting":
        todo.update(state="ready", label=LABELS["ready"])
    return {"project": slug, "running": bool(job), "job_id": (job or {}).get("job_id", ""), "pausing": bool((job or {}).get("pause_requested")),
            "stage": (job or {}).get("stage") or {}, "progress": (job or {}).get("progress") or {},
            "started": bool(steps), "next_step": todo["step"] if todo else 0, "steps": rows}


@route("GET", "/api/v2_film_run")
def _get(r: Request) -> dict[str, Any]:
    slug = r.q("project", "").strip()
    return view(slug, _pd(slug))


@route("GET", "/api/v2_film_run_log")
def _log(r: Request) -> dict[str, Any]:
    since = r.q("since", "0")
    return step_reports.read_log(_pd(r.q("project", "")), int(since) if since.isdigit() else 0)


# ---------------------------------------------------------------- the buttons
def accept(pd: Path, step: int, reason: str, only: set[str] | None = None, files: dict[str, str] | None = None) -> None:
    """Good enough: its errors are not reported again. A step that did not get to its end is gone through once more, past
    what was accepted. only: these findings (one item of the pop-up, film_items.py); the step is accepted with its last one.
    An item is accepted as it is now: made again, it is looked at again."""
    from . import film_items
    steps = step_reports.load(pd)
    keys = [k for k in step_reports.keys_of(step) if (steps.get(k) or {}).get("state") == "error"]
    if not keys:
        raise PlanError(f"Step {step:02d} has no error to accept")
    for k in keys:
        rec = steps[k]
        was = step_reports.accepted(pd, rec)
        new = {p["id"]: p["text"] for p in rec.get("not_made") or [] if only is None or p["id"] in only}
        ok = {**was, **new}
        about = film_items.files_of(pd, k, set(new)) if files is None else {i: f for i, f in files.items() if i in new}
        of = {**{i: v for i, v in (rec.get("accepted_files") or {}).items() if i in was},
              **{i: {"file": rel, "mark": step_reports.mark(pd, rel)} for i, rel in about.items()}}
        for ident in new:                                       # Steps 18 and 19 list them too
            kind, _, sid = ident.partition(":")
            if kind in ("keyframe", "clip") and sid:
                attention.accept(pd, sid if kind == "keyframe" else f"clip:{sid}")
        note = reason or "no reason given"
        if any(p["id"] not in ok for p in rec.get("not_made") or []):       # others still need the user
            step_reports.update(pd, k, accepted=ok, accepted_files=of)
            step_reports.add_log(pd, f"{autopilot_run.title(k)}: accepted by you: {', '.join(new.values())} ({note})", k, "step")
            continue
        if rec.get("finished"):
            step_reports.finish(pd, k, "accepted", accepted=ok, accepted_files=of, reason=note)
        else:
            step_reports.update(pd, k, state="check", again=True, accepted=ok, accepted_files=of, reason=f"accepted by you ({note}): it goes on from there")
        step_reports.add_log(pd, f"{autopilot_run.title(k)}: accepted by you: {note}", k, "step")


@route("POST", "/api/v2_film_run")
def _post(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    pd, action = _pd(slug), str(r.body.get("action") or "")
    job = autopilot_run.current_job(slug)
    if action in ("pause", "stop"):
        if not job:
            raise PlanError("nothing is running")
        if action == "pause":
            render_jobs.pause_render_job(job["job_id"])
            step_reports.add_log(pd, "Pause asked: the run ends after what it is making now.", "", "step")
        else:
            step_reports.add_log(pd, "Stop asked.", "", "step")
            render_jobs.cancel_render_job(job["job_id"])
        return view(slug, pd)
    if action not in ("redo", "check", "accept"):
        raise PlanError("action: pause, stop, redo, check or accept")
    if job:
        raise PlanError("the film is being made now: pause it first")
    step = _step(r.body.get("step"))
    cfg = {**autopilot_run.load_settings(slug), **(r.body.get("cfg") if isinstance(r.body.get("cfg"), dict) else {})}
    if action == "accept":
        accept(pd, step, str(r.body.get("reason") or "").strip()[:500])
    elif action == "check":
        autopilot_run.check_step(slug, step, cfg)
    else:
        if step_lock.is_locked(pd, step):
            raise PlanError(f"Step {step:02d} is approved and locked: unlock it first, then make it again")
        args = tuple(r.body.get(k) if isinstance(r.body.get(k), dict) else {} for k in ("look_recipe", "writer"))
        key = step_reports.keys_of(step)[-1 if step == step_numbers.SCORE and r.body.get("part") == "effects" else 0]
        autopilot_run.start_job(slug, lambda: autopilot_run._run_safely(slug, cfg, *args, str(r.body.get("text_model") or ""), one=key))
    return view(slug, pd)


def after_approval(pd: Path, slug: str, step: int) -> dict[str, Any]:
    """Approve & Next: the same check as the run makes, so the page and Make Full Film say the same of a step. During a run nothing is checked: the run does it."""
    if autopilot_run.current_job(slug):
        return {}
    try:
        autopilot_run.check_step(slug, step, autopilot_run.load_settings(slug))
        row = _row(pd, step, step_reports.load(pd), {}, False)
        return {k: row[k] for k in ("state", "label", "problems", "warnings")}
    except Exception:  # noqa: BLE001 - the approval itself is done
        log.exception("step %s of %s was not checked after its approval", step, slug)
        return {}


# ---------------------------------------------------------------- what the user makes with the step's own buttons
_S = step_numbers
MAKES: dict[str, tuple[int, str]] = {
    "/api/v2_ingest_book": (_S.CHAPTERS, "Chapters"), "/api/read_it_in": (_S.COVERAGE, "Coverage, beats and screenplay"),
    "/api/continuity_bootstrap": (_S.CONTINUITY, "Continuity book"), "/api/v2_props_backdrops_extract": (_S.PROPS, "Props from the script"),
    "/api/v2_prop_backdrop_render": (_S.PROPS, "Picture"), "/api/v2_turnaround_render": (_S.TURNAROUNDS, "View"),
    "/api/v2_turnaround_sheet": (_S.TURNAROUNDS, "3-Panel Pro Sheet"), "/api/v2_set_render": (_S.SETS, "Set picture"),
    "/api/shot_list": (_S.SHOTS, "Shot list"), "/api/redo_audio": (_S.VOICES, "Voices"), "/api/v2_dialogue_render": (_S.DIALOGUE, "Spoken lines"),
    "/api/v2_sound_design_render": (_S.SCORE, "Sound"), "/api/v2_keyframe_render": (_S.KEYFRAMES, "Keyframe"),
    "/api/v2_video_render": (_S.VIDEO, "Clip"), "/api/v2_local_video_render": (_S.VIDEO, "Clip"), "/api/v2_video_render_all": (_S.VIDEO, "All missing clips"),
    "/api/v2_lipsync_run": (_S.POLISH, "Lip-sync"), "/api/v2_upscale_run": (_S.POLISH, "Finished clips"), "/api/edl_edit": (_S.TIMELINE, "Edit"),
    "/api/v2_audio_mix_render": (_S.MIX, "Mix"), "/api/v2_export_make": (_S.PREMIERE, "Export")}
SCRIPTS = {"book_ingest.py": _S.CHAPTERS, "read_it_in.py": _S.COVERAGE, "book_adapt.py": _S.OUTLINE, "book_screenplay.py": _S.SCREENPLAY,
           "continuity_book.py": _S.CONTINUITY, "book_continuity.py": _S.CONTINUITY, "shot_list.py": _S.SHOTS, "sound_design.py": _S.SCORE}


def _key(step: int, body: dict[str, Any]) -> str:
    return "17fx" if step == _S.SCORE and body.get("kind") == "foley" else f"{step:02d}"


@contextlib.contextmanager
def page_request(method: str, path: str, req: Request) -> Iterator[Callable[[Any], None]]:
    """Around every route: a POST the user made (not the run's own) that makes something is written in the film's log, and
    during a run what it changed is kept from being taken for the run's own work."""
    slug = str(req.body.get("project") or "").strip() if method == "POST" and isinstance(req.body, dict) else ""
    if not slug or step_lock.is_automatic() or not SLUG_RE.match(slug) or path in ("/api/v2_film_run", "/api/v2_film_item"):
        yield lambda _out: None
        return
    pd = project_dir(slug, "book")
    making = None if req.body.get("prompt_only") else MAKES.get(path)
    busy = autopilot_run.current_job(slug) if pd.is_dir() else None
    before = step_reports.versions_now(pd) if busy else {}

    def write(text: str, level: str) -> None:
        if making:
            name = " ".join(str(req.body[k]) for k in ("id", "name", "character", "view", "kind", "op", "target") if isinstance(req.body.get(k), str) and req.body[k])
            step_reports.add_log(pd, f"By you: {making[1]}{f' {name}' if name else ''}: {text}", _key(making[0], req.body), level)

    def told(out: Any) -> None:
        d = out if isinstance(out, dict) else {}
        if d.get("job_id") and d.get("status") in ("queued", "running"):
            write("started", "info")
            render_jobs.on_end(str(d["job_id"]), lambda rec: write(
                {"done": "made", "cancelled": "stopped"}.get(rec["status"], f"✗ not made: {rec.get('error')}"), "info" if rec["status"] != "error" else "problem"))
        elif d.get("started") or d.get("queued") or path in ("/api/read_it_in", "/api/shot_list"):
            write("started", "info")
        else:
            write("made", "info")
    try:
        yield told
    except Exception as e:
        write(f"✗ not made: {e}", "problem")
        raise
    finally:
        if busy:
            now = step_reports.load(pd)
            step_reports.user_changed(pd, before, tuple(k for k, x in now.items() if x.get("state") == "running"))


def script_ended(steps: list[dict[str, Any]], opt: dict[str, Any], stopped: bool, failed: str) -> None:
    """A script job (Read it in, the shot list) the user started has ended: its end in the film's log."""
    for st in steps:
        argv = [str(a) for a in st.get("argv") or []]
        for i, a in enumerate(argv[:-1]):
            step, slug = SCRIPTS.get(os.path.basename(a.replace("\\", "/"))), argv[i + 1]
            if not step or not SLUG_RE.match(slug) or not project_dir(slug, "book").is_dir() or autopilot_run.current_job(slug):
                continue
            text = "stopped" if stopped else f"✗ {failed.lstrip('! ')}" if failed else "made"
            step_reports.add_log(project_dir(slug, "book"), f"By you: {st.get('label') or os.path.basename(a)}: {text}", f"{step:02d}",
                                 "problem" if failed and not stopped else "info")
            return
