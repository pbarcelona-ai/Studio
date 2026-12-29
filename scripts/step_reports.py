"""What each of the 23 steps made, and the film's running log.

  <project>/pipeline.json    {"steps": {"12": <report>, "17": ..., "17fx": ...}}   the last report of each step
  <project>/run_log.jsonl    one line per event, never shortened: {"n", "at", "key", "step", "try", "level", "text"}

A report: {"step", "key", "state", "try", "at", "seconds", "used": {"steps", "settings", "models"}, "products": [files],
"not_made": [{"id", "text"}], "warnings": [text], "accepted": {id: text}, "reason", "finished", "stamp"}.

state: running, stopped, error (completed with error), passed, accepted (by the user, with "reason"), check (needs
checking: something changed, or it was made before the reports existed). No report: not started. Step 17 has two parts,
its score (17) and its sound effects (17fx, made from the clips after Step 19).

"stamp" is what the step's files, the steps it reads and the settings it uses looked like when it passed. stale() compares:
  own       its own files changed since: its result is checked again
  settings  a setting it used changed: checked again, never made again without being asked
  inputs    a step it reads changed: it is gone through again, and makes only what is missing
The run stamps the finished steps again after each of its own steps (restamp), so only somebody else's change counts;
user_changed() keeps a change the user made on the page during a run from being stamped away.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import film_settings
import step_layout
import step_lock

log = logging.getLogger("studio.step_reports")

STATE_FILE, LOG_FILE, OLD_FILE = "pipeline.json", "run_log.jsonl", "autopilot_progress.json"
# in the order Make Full Film makes them
KEYS = ("01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12", "13", "14", "15", "16", "17", "18", "19",
        "20", "17fx", "21", "22", "23")
DONE = ("passed", "accepted")
# the parts of the film each step is made from
NEEDS: dict[str, tuple[str, ...]] = {
    "01": (), "02": (), "03": (), "04": ("01",), "05": ("04",), "06": ("05",), "07": ("05", "06"), "08": ("06", "07"), "09": ("08",),
    "10": ("02", "08", "09"), "11": ("09",), "12": ("02", "11"), "13": ("02", "09"), "14": ("08", "09"), "15": ("11",),
    "16": ("14", "15"), "17": ("14",), "18": ("02", "10", "11", "12", "13", "14"), "19": ("16", "18"), "20": ("16", "19"),
    "17fx": ("19",), "21": ("14", "16", "17", "19", "20"), "22": ("16", "17", "17fx", "21"), "23": ("19", "20", "21", "22")}
_OLD_KEYS = {"08": ("05", "06", "07", "08"), "16": ("15", "16")}      # what one record of autopilot_progress.json stood for
_LOCK = threading.RLock()
_HASHES: dict[str, tuple[int, int, str]] = {}                       # file -> its size, time and fingerprint
_SKIP = (".tmp", ".new", ".part", ".lock", ".bak")


def step_of(key: str) -> int:
    return int(re.match(r"\d+", key).group(0))


def keys_of(step: int) -> tuple[str, ...]:
    return tuple(k for k in KEYS if step_of(k) == int(step))


# ---------------------------------------------------------------- fingerprints
def _plain(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items() if k not in step_lock._VOLATILE}
    return [_plain(x) for x in v] if isinstance(v, list) else v


def _print_of(p: Path) -> str:
    st = p.stat()
    name = os.fspath(p)
    known = _HASHES.get(name)
    if known and known[:2] == (st.st_size, st.st_mtime_ns):
        return known[2]
    if p.suffix.lower() in step_lock.TEXT and st.st_size < 20_000_000:
        data = p.read_bytes()
        if p.suffix.lower() == ".json":
            try:                                                     # a new date in it is no change
                data = json.dumps(_plain(json.loads(data)), sort_keys=True).encode()
            except ValueError:
                pass
        got = hashlib.sha256(data).hexdigest()[:16]
    else:
        got = f"{st.st_size:x}-{st.st_mtime_ns:x}"
    _HASHES[name] = (st.st_size, st.st_mtime_ns, got)
    return got


def files(pd: Path, step: int) -> dict[str, str]:
    """{file inside the step's folder: its fingerprint}."""
    root = Path(os.fspath(pd)) / "steps" / step_layout.step_folder(step)
    out: dict[str, str] = {}
    for folder, _dirs, names in os.walk(root):
        for n in names:
            p = Path(folder) / n
            if p.suffix.lower() in _SKIP or (step == 18 and p.is_relative_to(root / "qa")):      # the checks' own notes
                continue
            try:
                out[p.relative_to(root).as_posix()] = _print_of(p)
            except OSError:                                          # gone, or being written now
                continue
    return out


def _part(key: str, all_files: dict[str, str]) -> dict[str, str]:
    """Step 17's folder holds both its parts."""
    if step_of(key) != 17:
        return all_files
    fx = key == "17fx"
    return {f: h for f, h in all_files.items() if f.startswith(("foley/", "sfx/")) == fx}


def version(pd: Path, key: str) -> str:
    return hashlib.sha256(json.dumps(sorted(_part(key, files(pd, step_of(key))).items())).encode()).hexdigest()[:12]


def settings_of(pd: Path, key: str) -> dict[str, Any]:
    """The film's settings this step uses, with their values now."""
    n = step_of(key)
    other = {"17": "sound.foley_", "17fx": "sound.music_"}.get(key, "-")      # Step 17's two parts have their own settings
    try:
        got = film_settings.entries(pd)
    except (OSError, ValueError):
        return {}
    return {s.key: got[s.key].get("value") for s in film_settings.SETTINGS
            if (n in s.used_by or n == s.step) and not s.key.startswith(other) and isinstance(got.get(s.key), dict)}


def _stamp(pd: Path, key: str, versions: dict[str, str] | None = None) -> dict[str, Any]:
    v = versions if versions is not None else {}
    for k in (key, *NEEDS[key]):
        if k not in v:
            v[k] = version(pd, k)
    return {"own": v[key], "inputs": {k: v[k] for k in NEEDS[key]}, "settings": settings_of(pd, key)}


# ---------------------------------------------------------------- the reports
def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load(pd: Path) -> dict[str, dict[str, Any]]:
    """{key: report}. A film from before the reports: the steps its old record calls done need checking."""
    root = Path(os.fspath(pd))
    d = _read(root / STATE_FILE)
    if isinstance(d, dict) and isinstance(d.get("steps"), dict):
        return {k: r for k, r in d["steps"].items() if k in KEYS and isinstance(r, dict)}
    old = _read(root / OLD_FILE)
    done = old.get("done") if isinstance(old, dict) else None
    out: dict[str, dict[str, Any]] = {}
    for k, at in (done.items() if isinstance(done, dict) else ()):
        for key in _OLD_KEYS.get(k, (k,)):
            if key in KEYS:
                out[key] = {"key": key, "step": step_of(key), "state": "check", "try": 1, "at": str(at), "finished": True,
                            "reason": "made before Studio kept a report of each step"}
    return out


def _save(pd: Path, steps: dict[str, dict[str, Any]]) -> None:
    root = Path(os.fspath(pd))
    if not root.is_dir():
        return
    tmp = root / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps({"steps": steps}, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, root / STATE_FILE)


def update(pd: Path, key: str, **fields: Any) -> dict[str, Any]:
    with _LOCK:
        steps = load(pd)
        rec = {"state": "waiting", **steps.get(key, {}), "key": key, "step": step_of(key), **fields}
        steps[key] = rec
        _save(pd, steps)
        return rec


def finish(pd: Path, key: str, state: str, **fields: Any) -> dict[str, Any]:
    """The step's report. A step that passed (or was accepted) is stamped."""
    at = time.strftime("%Y-%m-%dT%H:%M:%S")
    extra: dict[str, Any] = {}
    if state in DONE:
        extra["stamp"] = _stamp(pd, key)
        if load(pd).get(key, {}).get("changed_by_user"):             # what it is made from changed while it was made
            extra["stamp"]["inputs"] = {}
    return update(pd, key, state=state, at=at, **extra, **fields)


def restamp(pd: Path, made: tuple[str, ...] = ()) -> None:
    """After a step of the run: what it changed in the other finished steps (an audit's fix) is not a change to look at.
    What it made itself (`made`) is one for the steps made from it: a new mix has to reach the film."""
    with _LOCK:
        steps, versions = load(pd), {}
        for key, rec in steps.items():
            if rec.get("state") in DONE and not rec.get("changed_by_user"):
                old = rec.get("stamp") or {}
                kept = old.get("settings")
                rec["stamp"] = _stamp(pd, key, versions)
                if key not in made:
                    rec["stamp"]["inputs"].update({k: v for k, v in (old.get("inputs") or {}).items() if k in made and k in NEEDS[key]})
                if kept is not None:                                 # a setting is only changed by the user or an audit's fix
                    rec["stamp"]["settings"] = kept
        _save(pd, steps)


def reset(pd: Path, keys: tuple[str, ...] = KEYS) -> None:
    """Force restart, or Redo this step: no result counts any more (nothing made is deleted)."""
    with _LOCK:
        steps = load(pd)
        for k in keys:
            if k in steps:
                steps[k] = {"key": k, "step": step_of(k), "state": "check", "try": int(steps[k].get("try") or 0), "again": True,
                            "reason": "you asked for it to be made again"}
        _save(pd, steps)


def stale(pd: Path, key: str, rec: dict[str, Any], versions: dict[str, str] | None = None) -> tuple[str, str]:
    """(what changed since a finished step's report: "", "own", "settings" or "inputs", in words)."""
    if rec.get("state") not in DONE:
        return "", ""
    was = rec.get("stamp") or {}
    now = _stamp(pd, key, versions)
    ins = [k for k in NEEDS[key] if (was.get("inputs") or {}).get(k) != now["inputs"][k]]
    if ins:
        names = ", ".join(dict.fromkeys(f"Step {step_of(k):02d}" for k in ins))
        return "inputs", f"{names} changed since"
    old = was.get("settings") or {}
    sets = [k for k, v in now["settings"].items() if k in old and old[k] != v]
    if sets:
        return "settings", "; ".join(f"{film_settings.setting(k).label} changed from {old[k]} to {now['settings'][k]}" for k in sets)
    if was.get("own") != now["own"]:
        return "own", "it was changed since"
    return "", ""


def mark(pd: Path, rel: str) -> str:
    """What tells one version of a file from the next ("": it is not there)."""
    import step_layout
    try:
        st = (step_layout.project_path(pd) / rel).stat()
    except OSError:
        return ""
    return f"{st.st_size}-{st.st_mtime_ns}"


def accepted(pd: Path, rec: dict[str, Any]) -> dict[str, str]:
    """What the user accepted of a step and is still as it was then: an item that was made again since is not accepted."""
    of = rec.get("accepted_files") or {}
    return {i: t for i, t in (rec.get("accepted") or {}).items() if i not in of or mark(pd, of[i]["file"]) == of[i]["mark"]}


def versions_now(pd: Path) -> dict[str, str]:
    return {k: version(pd, k) for k in KEYS}


def user_changed(pd: Path, before: dict[str, str], doing: tuple[str, ...]) -> None:
    """A change the user made on the page while a run goes on: those finished steps keep their old stamp, so the next
    look finds it. `doing`: the steps the run is making now (their files change anyway)."""
    after = versions_now(pd)
    moved = {k for k in KEYS if before.get(k) != after[k] and k not in doing}
    if not moved:
        return
    with _LOCK:
        steps = load(pd)
        for k, rec in steps.items():
            if (rec.get("state") in DONE and k in moved) or (rec.get("state") in (*DONE, "running") and moved & set(NEEDS[k])):
                rec["changed_by_user"] = True
        _save(pd, steps)


# ---------------------------------------------------------------- the running log
def add_log(pd: Path, text: str, key: str = "", level: str = "info", **extra: Any) -> None:
    """level: info, note (worth reading), problem, step (a step began or ended)."""
    root = Path(os.fspath(pd))
    if not root.is_dir():
        return
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "key": key, "step": step_of(key) if key else 0, "level": level, "text": str(text), **extra}
    try:
        with _LOCK, open(root / LOG_FILE, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:                                             # a full disk must not stop the film here
        log.warning("the run log of %s was not written: %s", root.name, e)


def read_log(pd: Path, since: int = 0) -> dict[str, Any]:
    """The lines from place `since` (bytes): {"rows", "next"}. A half-written last line waits for the next read."""
    f = Path(os.fspath(pd)) / LOG_FILE
    try:
        size = f.stat().st_size
        if since > size or since < 0:                                # another log than the one read before
            since = 0
        with open(f, "rb") as h:
            h.seek(since)
            data = h.read()
    except OSError:
        return {"rows": [], "next": 0}
    data = data[: data.rfind(b"\n") + 1]
    rows = []
    for ln in data.splitlines():
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    return {"rows": rows, "next": since + len(data)}
