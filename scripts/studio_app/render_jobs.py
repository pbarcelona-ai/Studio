"""Lightweight background render-job registry for long-running local GPU image/turnaround renders.

Allows routes such as `/api/v2_keyframe_render` and `/api/v2_turnaround_render` to return
immediately with a `job_id` when `async: true` is passed (preventing 300-second ComfyUI
runs from holding HTTP request threads or hitting client timeouts), while callers poll
`GET /api/v2_render_job?id=<job_id>` for live status and final result.

While a job runs, the route doing the work can report progress (`report()`: a runner's on_progress events, e.g. Wan2GP's
"[3/8] Denoising | Phase 1/2 High Noise | 22.1s / 1m 05s") and say how to stop what runs now (`set_canceller()`: a
runner's cancel). `POST /api/v2_render_job_cancel {id}` asks the job to stop; the route checks `check_cancelled()`
between its stages, and a cancelled job ends with status "cancelled". Outside a job these helpers do nothing.
"""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import contextvars
import threading
import time
import uuid
from typing import Any

_MAX_JOBS = 128
_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_CANCELLERS: dict[str, Callable[[], None]] = {}
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="render-job")
_CURRENT: contextvars.ContextVar[str | None] = contextvars.ContextVar("render_job_id", default=None)
_PROGRESS_KEYS = ("phase", "progress", "step", "total", "label", "timing", "message")


class Cancelled(Exception):
    """The render job was cancelled from the page."""


def current_job_id() -> str | None:
    """The id of the render job this code runs in, or None outside a job."""
    return _CURRENT.get()


def report(event: dict[str, Any] | None = None, **fields: Any) -> None:
    """Record progress for the current job (pass a runner's on_progress dict, or fields). No-op outside a job."""
    jid = _CURRENT.get()
    if not jid:
        return
    data = {**(event or {}), **fields}
    with _LOCK:
        rec = _JOBS.get(jid)
        if rec is None:
            return
        prog = dict(rec.get("progress") or {})
        for k in _PROGRESS_KEYS:
            if k in data and data[k] is not None:
                prog[k] = data[k]
        prog["updated_at"] = round(time.time(), 3)
        rec["progress"] = prog


_MAX_LOG = 2000


def log_line(text: str) -> None:
    """Add a line to the current job's log (a run of many steps tells the page what it did). No-op outside a job."""
    jid = _CURRENT.get()
    if not jid:
        return
    with _LOCK:
        rec = _JOBS.get(jid)
        if rec is not None:
            rec.setdefault("log", []).append(str(text))
            del rec["log"][:-_MAX_LOG]


def set_stage(pct: int, text: str) -> None:
    """The step the current job is on, for the page's bar: {pct (0-100, or -1 when it stopped), text}. No-op outside a job."""
    jid = _CURRENT.get()
    if not jid:
        return
    with _LOCK:
        rec = _JOBS.get(jid)
        if rec is not None:
            rec["stage"] = {"pct": int(pct), "text": str(text)}


def set_label(label: str) -> None:
    """Rename the current job (a run of many clips names the clip it is on). No-op outside a job."""
    jid = _CURRENT.get()
    if not jid:
        return
    with _LOCK:
        rec = _JOBS.get(jid)
        if rec is not None:
            rec["label"] = str(label or rec["label"])


def set_canceller(fn: Callable[[], None] | None) -> None:
    """What stops the work running now (a runner's cancel), or None. Called at once when Cancel already came."""
    jid = _CURRENT.get()
    if not jid:
        return
    with _LOCK:
        if fn is None:
            _CANCELLERS.pop(jid, None)
        else:
            _CANCELLERS[jid] = fn
        asked = bool((_JOBS.get(jid) or {}).get("cancel_requested"))
    if asked and fn is not None:
        fn()


def is_cancelled() -> bool:
    jid = _CURRENT.get()
    with _LOCK:
        return bool(jid and (_JOBS.get(jid) or {}).get("cancel_requested"))


def check_cancelled() -> None:
    """Raise Cancelled when Cancel was pressed for the current job (call it between the stages of a render)."""
    if is_cancelled():
        raise Cancelled("Cancelled")


def cancel_render_job(job_id: str) -> bool:
    """Ask a queued or running job to stop, and stop what it runs now. False when unknown or already finished."""
    jid = str(job_id or "").strip()
    with _LOCK:
        rec = _JOBS.get(jid)
        if rec is None or rec.get("status") not in ("queued", "running"):
            return False
        rec["cancel_requested"] = True
        fn = _CANCELLERS.get(jid)
    if fn is not None:
        try:
            fn()
        except Exception:  # noqa: BLE001 - the job still ends as cancelled at its next check
            pass
    return True


def _prune_locked() -> None:
    if len(_JOBS) <= _MAX_JOBS:
        return
    finished = [
        (jid, float(rec.get("finished_at") or rec.get("created_at") or 0.0))
        for jid, rec in _JOBS.items()
        if rec.get("status") in ("done", "error", "cancelled")
    ]
    finished.sort(key=lambda item: item[1])
    for jid, _ts in finished[: max(1, len(_JOBS) - _MAX_JOBS)]:
        _JOBS.pop(jid, None)


def submit_render_job(label: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Queue `fn` on the render worker pool and return its initial job descriptor immediately."""
    jid = f"rj_{uuid.uuid4().hex[:12]}"
    now = round(time.time(), 3)
    rec: dict[str, Any] = {
        "job_id": jid,
        "label": str(label or "render"),
        "status": "queued",
        "created_at": now,
        "started_at": 0.0,
        "finished_at": 0.0,
        "result": None,
        "error": "",
        "progress": {},
        "cancel_requested": False,
    }
    with _LOCK:
        _JOBS[jid] = rec
        _prune_locked()

    def _run() -> None:
        token = _CURRENT.set(jid)
        with _LOCK:
            if _JOBS[jid]["cancel_requested"]:                  # cancelled while queued: never start it
                _JOBS[jid]["status"] = "cancelled"
                _JOBS[jid]["finished_at"] = round(time.time(), 3)
                _CURRENT.reset(token)
                return
            _JOBS[jid]["status"] = "running"
            _JOBS[jid]["started_at"] = round(time.time(), 3)
        try:
            res = fn()
            with _LOCK:
                _JOBS[jid]["status"] = "done"
                _JOBS[jid]["result"] = res
                _JOBS[jid]["finished_at"] = round(time.time(), 3)
        except Exception as exc:  # noqa: BLE001
            with _LOCK:
                cancelled = isinstance(exc, Cancelled) or bool(_JOBS[jid].get("cancel_requested"))
                _JOBS[jid]["status"] = "cancelled" if cancelled else "error"
                _JOBS[jid]["error"] = "Cancelled" if cancelled else (str(exc) or type(exc).__name__)
                _JOBS[jid]["finished_at"] = round(time.time(), 3)
        finally:
            with _LOCK:
                _CANCELLERS.pop(jid, None)
            _CURRENT.reset(token)

    _POOL.submit(_run)
    return {
        "status": "queued",
        "job_id": jid,
        "label": rec["label"],
        "poll_url": f"/api/v2_render_job?id={jid}",
        "cancel_url": "/api/v2_render_job_cancel",
    }


def get_render_job(job_id: str) -> dict[str, Any] | None:
    jid = str(job_id or "").strip()
    if not jid:
        return None
    with _LOCK:
        rec = _JOBS.get(jid)
        if rec is None:
            return None
        out = dict(rec)
        if "log" in out:
            out["log"] = list(out["log"])                     # a copy: the job goes on adding to its own
        return out


def list_render_jobs(limit: int = 30) -> list[dict[str, Any]]:
    with _LOCK:
        items = sorted(_JOBS.values(), key=lambda r: float(r.get("created_at") or 0.0), reverse=True)
        return [dict(r) for r in items[: max(1, int(limit))]]
