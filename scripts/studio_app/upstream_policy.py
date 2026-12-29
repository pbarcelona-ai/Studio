"""A later pipeline step never changes what an earlier step holds, and changes reach later steps on approval.

An edit, import, audit or sync in one step updates that step and the steps after it, but never
writes into an earlier step: Step 11 Cast no longer rewrites the Step 09 Continuity Book or Step 05 Coverage, Step 14
no longer rewrites the Step 08 Screenplay, and so on. Each place that would have done so asks may_write() first and,
when it is refused, notes what it left alone in the sync report ("held_back"), which the page shows.

Changes also move forward one approval at a time: an edit in a step changes only that step. What it
would change in later steps waits ("deferred") until the user clicks that step's Approve & Next, which calls
POST /api/v2_step_approved (upstream_policy_routes.py). That runs the waiting changes and the step's forward cascade
inside approving(), and only then marks the later steps that use the data as needing a look. Sync functions that can
wait are marked @forward_on_approve: when one defers a write, its call is kept in <project>/forward_pending.json and
run again, on approval, with only the later steps' writes allowed to happen.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import importlib
import inspect
import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import step_numbers
import step_layout  # noqa: E402  (a project folder keeps its step folders)

log = logging.getLogger("studio.upstream_policy")

_IDS = {sid: num for num, sid, *_rest in step_numbers.STEPS}


def step_number(step: object) -> int:
    """A step's number from its number or its id in step_numbers.STEPS ("cast" -> 10); 0 when unknown."""
    if isinstance(step, bool):
        return 0
    if isinstance(step, int):
        return step if 1 <= step <= step_numbers.LAST else 0
    s = str(step or "").strip().lower()
    if s.isdigit():
        return step_number(int(s))
    return _IDS.get(s, 0)


_APPROVING: contextvars.ContextVar[int] = contextvars.ContextVar("studio_approving_step", default=0)
_PROJECT: contextvars.ContextVar[Path | None] = contextvars.ContextVar("studio_sync_project", default=None)
PENDING_FILE = "forward_pending.json"
MAX_PENDING = 300
_DEFERRABLE: dict[str, Callable[..., Any]] = {}
# the modules whose functions are marked @forward_on_approve: after a restart they may not be loaded yet when a step is approved
_SYNC_MODULES = ("continuity_sync", "studio_app.props_backdrops")


def _deferrable(name: str) -> Callable[..., Any] | None:
    """The sync function kept under `name`, loading its module when needed."""
    if name not in _DEFERRABLE and name.rpartition(".")[0] in _SYNC_MODULES:
        importlib.import_module(name.rpartition(".")[0])
    return _DEFERRABLE.get(name)


@contextlib.contextmanager
def approving(step: object) -> Iterator[None]:
    """Inside this block the user has approved `step`: its changes may reach the later steps."""
    token = _APPROVING.set(step_number(step))
    try:
        yield
    finally:
        _APPROVING.reset(token)


def _title(n: int) -> str:
    return str(step_numbers.STEPS[n - 1][3])


def _note(report: dict[str, Any] | None, key: str, note: str) -> None:
    if report is not None:
        lst = report.setdefault(key, [])
        if note not in lst:
            lst.append(note)
    log.info("%s", note)


def may_write(source_step: object, target_step: object, report: dict[str, Any] | None = None, what: str = "",
              pd: Path | None = None) -> bool:
    """May an edit that came from `source_step` change `target_step` now?

    Its own step, yes; an earlier step, never (noted in
    report["held_back"]); a later step only once the user has approved the source step (inside approving()),
    otherwise the write waits (noted in report["deferred"]). A step the user approved is locked: another step's edit
    never changes it (step_lock.py; the project is `pd`, or the one of the sync function that asks). Unknown steps:
    yes, as before."""
    src, dst = step_number(source_step), step_number(target_step)
    if not src or not dst or dst == src:
        return True
    if dst < src:
        _note(report, "held_back", f"Step {dst:02d} ({_title(dst)}) left as it was" + (f": {what}" if what else "")
              + f" — Step {src:02d} does not change earlier steps")
        return False
    pd = pd or _PROJECT.get()
    if pd is not None:
        import step_lock
        if step_lock.is_locked(pd, dst):
            _note(report, "held_back", f"Step {dst:02d} ({_title(dst)}) is approved and locked, left as it was"
                  + (f": {what}" if what else ""))
            return False
    if _APPROVING.get() >= src:
        return True
    _note(report, "deferred", f"Step {dst:02d} ({_title(dst)})" + (f": {what}" if what else "")
          + f" — waits until you approve Step {src:02d}")
    return False


def forward_waits() -> bool:
    """True while later steps must wait for an approval (no approval running)."""
    return not _APPROVING.get()


# ----- calls that waited for an approval ------------------------------------------------------------------------

def _pending_path(pd: Path) -> Path:
    return step_layout.project_path(pd) / PENDING_FILE


def load_pending(pd: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(_pending_path(pd).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def _save_pending(pd: Path, items: list[dict[str, Any]]) -> None:
    p = _pending_path(pd)
    if not items:
        with contextlib.suppress(OSError):
            p.unlink()
        return
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(items[-MAX_PENDING:], indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def forward_on_approve(default_source: object) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark a sync function `fn(pd, slug, ...) -> report` whose writes into later steps may wait for an approval.

    When a call defers a write (report["deferred"]), the call is kept and run again by apply_approved() when its
    source step is approved. Its arguments must be JSON values (they are, for the sync functions)."""
    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        name = f"{fn.__module__}.{fn.__qualname__}"
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def inner(pd: Path, slug: str, *args: Any, **kwargs: Any) -> Any:
            token = _PROJECT.set(Path(pd))
            try:
                report = fn(pd, slug, *args, **kwargs)
            finally:
                _PROJECT.reset(token)
            if isinstance(report, dict) and report.get("deferred") and not _APPROVING.get():
                bound = sig.bind(pd, slug, *args, **kwargs)
                kw = {k: v for k, v in bound.arguments.items() if k not in ("pd", "slug")}
                src = step_number(kw.get("source_step") or default_source)
                try:
                    json.dumps(kw)
                except (TypeError, ValueError):
                    log.warning("%s: arguments cannot be kept for the approval; its later steps were not updated", name)
                    return report
                items = load_pending(pd)
                items.append({"source": src, "fn": name, "slug": slug, "kwargs": kw, "at": int(time.time())})
                _save_pending(pd, items)
            return report

        _DEFERRABLE[name] = inner
        return inner
    return wrap


def apply_approved(pd: Path, slug: str, step: object) -> dict[str, Any]:
    """Run the kept calls of `step` (and of earlier steps, which an approval of a later step also approves) with
    their later-step writes allowed. Returns {"updated_steps": [...], "applied": n}. Call it inside approving()."""
    n = step_number(step)
    items = load_pending(pd)
    now, keep = [e for e in items if 0 < int(e.get("source") or 0) <= n], [e for e in items if not 0 < int(e.get("source") or 0) <= n]
    out: dict[str, Any] = {"updated_steps": [], "preserved": [], "held_back": [], "applied": 0}
    for e in now:
        fn = _deferrable(str(e.get("fn") or ""))
        if fn is None:
            log.warning("waiting change %s is no longer known; dropped", e.get("fn"))
            continue
        try:
            rep = fn(pd, str(e.get("slug") or slug), **dict(e.get("kwargs") or {}))
        except Exception as ex:  # one bad entry must not stop the approval
            log.warning("waiting change %s failed: %s", e.get("fn"), ex)
            continue
        rep = rep if isinstance(rep, dict) else {}
        if rep.get("updated_steps") or not any("approved and locked" in x for x in rep.get("held_back") or []):      # a lock kept it out: not made
            out["applied"] += 1
        for key in ("updated_steps", "preserved", "held_back"):
            for x in rep.get(key) or []:
                if x not in out[key]:
                    out[key].append(x)
    _save_pending(pd, keep)
    return out
