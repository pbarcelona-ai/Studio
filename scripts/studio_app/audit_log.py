"""A live progress log for each audit, shown in the step's log frame while the audit runs (web/static/js/audit_log.js).

The page sends a run id with the audit request (body "audit_run") and, while it waits for the answer, asks
GET /api/audit_log?run=<id>&since=<n> every second for the new lines. The audit code writes them with say(...): the
step it is on, each prompt it reviews, each AI call and how long it took, what it found. The run is the one the
request set (running(...)); say() does nothing outside a run, so the audits work the same without a log.

Work the audits hand to a thread pool keeps the run: use submit_in_run / map_in_run (they copy the context).
"""
from __future__ import annotations

import contextvars
import re
import threading
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterable

from .api import Request, route
from .common import PlanError

MAX_RUNS = 40
MAX_LINES = 3000
_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_runs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()
_current: contextvars.ContextVar[str] = contextvars.ContextVar("audit_run", default="")


def _new(run_id: str, title: str) -> None:
    with _lock:
        if len(_runs) >= MAX_RUNS:                            # forget the oldest finished runs
            for k in sorted((k for k, v in _runs.items() if v["done"]), key=lambda k: _runs[k]["started"])[:10]:
                _runs.pop(k, None)
        _runs[run_id] = {"title": title, "lines": [], "done": False, "ok": None, "started": time.time()}


@contextmanager
def running(run_id: object, title: str):
    """Make run_id the current audit run for this request (an empty or bad id: no log)."""
    rid = str(run_id or "").strip()
    if not _RUN_ID.match(rid):
        yield ""
        return
    _new(rid, title)
    token = _current.set(rid)
    say(f"{title} — started")
    ok = False
    try:
        yield rid
        ok = True
    finally:
        say("Finished." if ok else "Stopped with an error (see the message above the log).")
        with _lock:
            if rid in _runs:
                _runs[rid]["done"], _runs[rid]["ok"] = True, ok
        _current.reset(token)


def say(message: object) -> None:
    """Add a line to the current run's log, with the time since it started."""
    rid = _current.get()
    if not rid:
        return
    with _lock:
        run = _runs.get(rid)
        if run is None or len(run["lines"]) >= MAX_LINES:
            return
        t = int(time.time() - run["started"])
        run["lines"].append(f"[{t // 60:02d}:{t % 60:02d}] {' '.join(str(message).split())}")


def active() -> bool:
    return bool(_current.get())


def submit_in_run(pool, fn: Callable, *args, **kw):
    ctx = contextvars.copy_context()
    return pool.submit(ctx.run, fn, *args, **kw)


def map_in_run(pool, fn: Callable, items: Iterable) -> list:
    return [f.result() for f in [submit_in_run(pool, fn, it) for it in items]]


def read(run_id: str, since: int = 0) -> dict[str, Any]:
    with _lock:
        run = _runs.get(run_id)
        if run is None:
            return {"run": run_id, "known": False, "lines": [], "next": since, "done": False}
        lines = run["lines"][max(0, since):]
        return {"run": run_id, "known": True, "title": run["title"], "lines": lines, "next": since + len(lines),
                "done": run["done"], "ok": run["ok"], "elapsed_sec": round(time.time() - run["started"], 1)}


@route("GET", "/api/audit_log")
def _audit_log(r: Request):
    rid = str(r.q("run") or "").strip()
    if not _RUN_ID.match(rid):
        raise PlanError("run is required")
    try:
        since = max(0, int(r.q("since") or 0))
    except ValueError:
        since = 0
    return read(rid, since)
