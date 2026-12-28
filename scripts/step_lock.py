"""The lock of a step: once the user approves a step, only the user changes it.

  <project>/step_locks.json            {"8": {"at": "2026-12-27T17:20:00"}}
  <project>/approved/08_script/...     the step's text files as they were when it was approved (to compare and go back)

The user's own edits keep the lock on. While it is on:
  - the step's audit only suggests: nothing is applied (early_prompt_audit._run_audit_step);
  - a change in another step stays out of it (studio_app/upstream_policy.may_write);
  - a button that has the AI rewrite the step asks the user to unlock it first (studio_app/step_lock_routes.py);
  - Make Full Film leaves it as it is (automatic()): it is not asked, and nothing is unlocked.
Pictures, sound and clips the user asks for are still made: the lock is on what the step says, not on drawing it.
"""
from __future__ import annotations

import contextlib
import contextvars
import difflib
import json
import os
import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import step_layout

LOCKS_FILE = "step_locks.json"
COPY_DIR = "approved"
TEXT = (".json", ".txt", ".md", ".csv", ".fountain")
COMPARE = (5, 6, 7, 8, 9, 14)                      # steps that are words only: their approved copy can be put back
_VOLATILE = {"updated", "updated_at", "at", "saved_at", "created", "modified", "edited", "checks", "approved_at"}
_LOCK = threading.RLock()
_AUTO: contextvars.ContextVar[bool] = contextvars.ContextVar("studio_automatic", default=False)


@contextlib.contextmanager
def automatic() -> Iterator[None]:
    """Inside this block nobody is at the page (Make Full Film): a locked step is left as it is."""
    token = _AUTO.set(True)
    try:
        yield
    finally:
        _AUTO.reset(token)


def is_automatic() -> bool:
    return _AUTO.get()


def _file(pd: Path) -> Path:
    return step_layout.project_path(pd) / LOCKS_FILE


def load(pd: Path) -> dict[int, dict[str, Any]]:
    """The locked steps: {8: {"at": ...}}. A file that cannot be read raises: an unknown lock is never taken for none."""
    f = _file(pd)
    if not f.is_file():
        return {}
    d = json.loads(f.read_text(encoding="utf-8"))
    return {int(k): v for k, v in d.items() if str(k).isdigit() and isinstance(v, dict)}


def _save(pd: Path, locks: dict[int, dict[str, Any]]) -> None:
    f = _file(pd)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({str(k): v for k, v in sorted(locks.items())}, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def _script_approved(pd: Path) -> bool:
    """A screenplay approved before the locks existed (screenplay/approval.json) is locked too."""
    try:
        import adaptation
        import screenplay
        return bool(screenplay.status(pd, adaptation.load(pd)).get("approved"))
    except Exception:  # noqa: BLE001 - no plan or screenplay yet: nothing approved
        return False


def is_locked(pd: Path, step: int) -> bool:
    return int(step) in load(pd) or (int(step) == 8 and _script_approved(pd))


def audit_only_reports(pd: Path, step: int) -> bool:
    """The step's audit may not change it: the step is locked, or the story is (story_lock.py, Steps 05-08)."""
    import story_lock
    return is_locked(pd, step) or (int(step) in story_lock.STORY_STEPS and story_lock.locked(pd))


def lock(pd: Path, step: int) -> dict[str, Any]:
    """The user approved the step: lock it and keep a copy of its text as approved."""
    with _LOCK:
        locks = load(pd)
        locks[int(step)] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        _copy(pd, int(step))
        _save(pd, locks)
        return locks[int(step)]


def unlock(pd: Path, step: int) -> None:
    """The user took the lock off. The approved copy stays, to compare with or go back to."""
    with _LOCK:
        locks = load(pd)
        if locks.pop(int(step), None) is not None:
            _save(pd, locks)
        if int(step) == 8 and _script_approved(pd):
            import screenplay
            screenplay.clear_approval(pd)


def clear(pd: Path) -> None:
    """Start over: every step begins again."""
    with _LOCK:
        _file(pd).unlink(missing_ok=True)


# ----- the approved copy ----------------------------------------------------------------------------------------
def _folder(pd: Path, step: int) -> Path:
    return step_layout.project_path(pd) / "steps" / step_layout.step_folder(step)


def _kept(pd: Path, step: int) -> Path:
    return step_layout.project_path(pd) / COPY_DIR / step_layout.step_folder(step)


def _texts(root: Path) -> dict[str, Path]:
    if not root.is_dir():
        return {}
    return {p.relative_to(root).as_posix(): p for p in sorted(root.rglob("*"))
            if p.is_file() and p.suffix.lower() in TEXT and p.name != "approval.json"}


def _copy(pd: Path, step: int) -> None:
    if step not in COMPARE:
        return
    dst = _kept(pd, step)
    new = dst.with_name(dst.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    for rel, p in _texts(_folder(pd, step)).items():
        (new / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, new / rel)
    if dst.exists():                                      # the new copy is whole before the old one goes
        shutil.rmtree(dst)
    os.replace(new, dst)


def _lines(v: Any, where: str = "") -> list[str]:
    """A JSON value as readable lines, 'characters > TOMMY > token: a boy ...'. List places are left out, so an added
    line does not make every line after it look changed."""
    if isinstance(v, dict):
        return [ln for k, x in v.items() if k not in _VOLATILE for ln in _lines(x, f"{where} > {k}" if where else str(k))]
    if isinstance(v, list):
        out: list[str] = []
        for x in v:
            name = next((str(x[k]) for k in ("name", "id", "character", "n") if isinstance(x, dict) and x.get(k)), "")
            out += _lines(x, f"{where} > {name}" if name else where)
        return out
    return [f"{where}: {v}"] if v not in (None, "") else []


def _read_lines(p: Path) -> list[str]:
    text = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() == ".json":
        try:
            return _lines(json.loads(text))
        except ValueError:
            pass
    return [ln for ln in text.splitlines() if ln.strip()]


def changes_known(pd: Path, step: int) -> bool:
    return step in COMPARE and _kept(pd, step).is_dir()


def changes(pd: Path, step: int) -> dict[str, Any]:
    """What differs from the approved copy: {"has_copy", "files": [{"file", "removed": [...], "added": [...]}]}."""
    kept = _kept(pd, step)
    if step not in COMPARE or not kept.is_dir():
        return {"has_copy": False, "files": []}
    old, new = _texts(kept), _texts(_folder(pd, step))
    files = []
    for rel in sorted(set(old) | set(new)):
        a = _read_lines(old[rel]) if rel in old else []
        b = _read_lines(new[rel]) if rel in new else []
        if a == b:
            continue
        diff = list(difflib.ndiff(a, b)) if len(a) + len(b) < 4000 else list(difflib.unified_diff(a, b, n=0, lineterm=""))[2:]
        cut = 2 if len(a) + len(b) < 4000 else 1
        files.append({"file": rel, "removed": [d[cut:] for d in diff if d.startswith("-")],
                      "added": [d[cut:] for d in diff if d.startswith("+")]})
    return {"has_copy": True, "files": files}


def restore(pd: Path, step: int) -> list[str]:
    """Put the approved text back (the step as it is now is kept in the project's history first). Files made since are
    left. Returns the files put back."""
    kept = _kept(pd, step)
    if step not in COMPARE or not kept.is_dir():
        raise ValueError(f"Step {step:02d} has no approved copy to go back to")
    import history
    history.create(step_layout.project_path(pd), f"before going back to the approved Step {step:02d}", "manual")
    out = []
    with _LOCK:
        now = _folder(pd, step)
        for rel, src in _texts(kept).items():
            dst = now / rel
            if dst.is_file() and dst.read_bytes() == src.read_bytes():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".tmp")
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
            out.append(rel)
    return out
