"""The inventory of the downloaded models, taken when Studio starts and again every minute while it runs.

A background thread reads what is on this computer (model_inventory.inventory(), the same list the Models & Hardware
page's "Downloaded models" card shows) and compares it with the list saved last time, kept beside the user's folder choice
(studio_paths.settings_file(): %APPDATA%/Studio/models_inventory.json), outside the install folder. Each change (a model
downloaded or deleted, at start or while Studio runs) raises "version", once a second check (15 s later) sees the same
list: a service that answers late (ComfyUI or Ollama starting) is never a change, and the models of a source that did not
answer at all (model_inventory "unanswered": Ollama) keep their last state. The page asks for it: on a new version every
section of Models & Hardware (Downloaded models, Video & Audio Models, Suggested Models) reads the inventory again and,
when models were added or removed, a dialog tells the user to restart Studio; its OK button closes it.

GET  /api/models/inventory_check      {checked, version, changed, added: [names], removed: [names], first}
POST /api/models/inventory_check/ok   the user saw the dialog: it is not shown again until the next change
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .api import Request, route
from .log import get_logger

log = get_logger("inventory_check")
FILE = "models_inventory.json"
_LOCK = threading.Lock()
WATCH_EVERY_S = 60.0                     # while Studio runs: how often the downloaded models are read again
_STATE: dict[str, Any] = {"checked": False, "version": 0, "changed": False, "added": [], "removed": [], "first": False,
                          "seen": False, "pending": None}


def snapshot_file() -> Path:
    """Where the last start's list is kept: beside the user's folder choice, never in the install folder."""
    import studio_paths
    return studio_paths.settings_file().parent / FILE


def downloaded(inv: dict[str, Any]) -> dict[str, str]:
    """{model id: name} of every model the inventory lists as ready (a model in several columns once)."""
    out: dict[str, str] = {}
    for col in inv.get("columns") or []:
        for m in col.get("models") or []:
            mid = str(m.get("id") or "")
            if mid and m.get("state", "ready") == "ready":
                out.setdefault(mid, str(m.get("label") or mid))
    return out


def settle(before: dict[str, str] | None, now: dict[str, str], unanswered: list[str]) -> dict[str, str]:
    """`now`, with the models of a source that did not answer (an id prefix such as "ollama:") kept as they were before:
    unknown is not deleted."""
    if not before or not unanswered:
        return now
    kept = {k: v for k, v in before.items() if any(k.startswith(u) for u in unanswered)}
    return {**kept, **{k: v for k, v in now.items() if not any(k.startswith(u) for u in unanswered)}}


def compare(before: dict[str, str] | None, now: dict[str, str]) -> dict[str, Any]:
    """What changed: the names added and removed. No earlier list (the first start): nothing to tell."""
    if before is None:
        return {"changed": False, "added": [], "removed": [], "first": True}
    added = sorted((now[k] for k in now.keys() - before.keys()), key=str.lower)
    removed = sorted((before[k] for k in before.keys() - now.keys()), key=str.lower)
    return {"changed": bool(added or removed), "added": added, "removed": removed, "first": False}


def _load(path: Path) -> dict[str, str] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    models = doc.get("models") if isinstance(doc, dict) else None
    return {str(k): str(v) for k, v in models.items()} if isinstance(models, dict) else None


def _save(path: Path, now: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"taken": time.strftime("%Y-%m-%dT%H:%M:%S"), "models": now}, indent=1, sort_keys=True),
                   encoding="utf-8")
    tmp.replace(path)


def check(path: Path | None = None) -> dict[str, Any]:
    """Take the inventory, compare it with the last check's (the last start's, at start) and save it. Never raises: a failure is logged and reported
    as checked with no change (the page then shows nothing)."""
    path = path or snapshot_file()
    try:
        from . import model_inventory
        inv = model_inventory.inventory()
        before = _load(path)
        now = settle(before, downloaded(inv), list(inv.get("unanswered") or []))
        res = compare(before, now)
        with _LOCK:
            seen_twice = res["changed"] and _STATE.get("pending") == now
            _STATE["pending"] = now if res["changed"] and not seen_twice else None
        if res["changed"] and not seen_twice:
            # told only when the next check sees the same list: a service starting up or slow to answer once is no change
            log.info("models may have changed (checking again): added %s, removed %s", res["added"], res["removed"])
            res = {**res, "changed": False, "added": [], "removed": [], "pending": True}
        else:
            if before is None or res["changed"] or now != before:
                _save(path, now)
            if res["changed"]:
                log.info("models changed: added %s, removed %s", res["added"], res["removed"])
    except Exception as e:  # noqa: BLE001 - never keep Studio from starting
        log.warning("model inventory at start not taken: %s", e)
        res = {"changed": False, "added": [], "removed": [], "first": False, "error": str(e)}
    with _LOCK:
        if res["changed"]:                    # a new change: the page reads the inventory again and tells the user
            _STATE.update(res, version=_STATE["version"] + 1, seen=False)
        elif not _STATE["checked"]:           # the first check of this start, with nothing new: nothing to tell
            _STATE.update(res)
        _STATE["checked"] = True
        return {**res, "checked": True, "version": _STATE["version"]}      # what this check found


CONFIRM_AFTER_S = 15.0                   # a change is checked again this soon before the user is told


def _watch(stop: threading.Event, every: float) -> None:
    res = check()
    while not stop.wait(min(every, CONFIRM_AFTER_S) if res.get("pending") else every):
        res = check()


def start(every: float = WATCH_EVERY_S) -> threading.Event:
    """Take the inventory now and every `every` seconds in the background (it reads the disk and asks Ollama), so Studio
    answers at once. Returns the event that stops the watching."""
    stop = threading.Event()
    threading.Thread(target=_watch, args=(stop, every), daemon=True, name="studio-inventory-check").start()
    return stop


@route("GET", "/api/models/inventory_check")
def _get(_r: Request) -> dict[str, Any]:
    with _LOCK:
        st = dict(_STATE)
    return {"checked": st["checked"], "version": st["version"], "changed": bool(st["changed"] and not st["seen"]),
            "added": st["added"], "removed": st["removed"], "first": st["first"]}


@route("POST", "/api/models/inventory_check/ok")
def _ok(_r: Request) -> dict[str, Any]:
    with _LOCK:
        _STATE["seen"] = True
    return {"status": "ok"}
