"""One job at a time on a keyframe. Two tools writing one shot's picture at once left the picture of one and the record
and checks of the other (Shot setup's draw and the card's Render Angle, both on one shot): each tool that writes a
keyframe now holds the shot while it works, and a second one is refused with what is running.

The hold is per project and shot, and the same thread may take it again (Shot setup's job holds the shot, then calls
the keyframe render, which takes it too)."""
from __future__ import annotations

import functools
import threading
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterator

from .common import PlanError

_LOCK = threading.Lock()
_HELD: dict[tuple[str, str], dict[str, Any]] = {}     # (project, shot) -> {"thread", "what", "depth", "since"}


def _key(slug: str, shot: str) -> tuple[str, str]:
    return (str(slug or "").strip(), str(shot or "").strip())


def busy(slug: str, shot: str) -> str:
    """What is working on the shot's keyframe now ("" when nothing, or when it is this thread)."""
    with _LOCK:
        h = _HELD.get(_key(slug, shot))
        return "" if not h or h["thread"] == threading.get_ident() else h["what"]


def refused(shot: str, what: str) -> str:
    return (f"{shot}'s keyframe is being worked on ({what}). Wait until it is done, then try again: two tools drawing "
            "one keyframe at once would leave the picture of one and the record of the other.")


@contextmanager
def hold(slug: str, shot: str, what: str) -> Iterator[None]:
    """Hold the shot's keyframe while `what` works on it; PlanError when another job holds it."""
    k = _key(slug, shot)
    me = threading.get_ident()
    with _LOCK:
        h = _HELD.get(k)
        if h and h["thread"] != me:
            raise PlanError(refused(shot, h["what"]))
        if h:
            h["depth"] += 1
        else:
            _HELD[k] = {"thread": me, "what": what, "depth": 1, "since": time.time()}
    try:
        yield
    finally:
        with _LOCK:
            h = _HELD.get(k)
            if h and h["thread"] == me:
                h["depth"] -= 1
                if h["depth"] <= 0:
                    _HELD.pop(k, None)


def one_at_a_time(what: str) -> Callable:
    """A keyframe route holds its shot (body "project" and "id") while it runs. A request that only queues the work
    ("async") does not: the queued call holds it in its own thread."""
    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def run(r: Any, *a: Any, **k: Any) -> Any:
            body = getattr(r, "body", None) or {}
            slug = str(body.get("project") or "").strip()
            shot = "".join(c for c in str(body.get("id") or "").strip() if c.isalnum() or c in "-_")
            if not slug or not shot or body.get("async"):
                return fn(r, *a, **k)
            with hold(slug, shot, what):
                return fn(r, *a, **k)
        return run
    return deco
