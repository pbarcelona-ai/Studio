"""What the user typed into each step's text boxes, kept as text files so it can be put back after AI rewrote the box.

    <project>/steps/<NN>_<step id>/fields/<field name>.txt                      the last text typed into the box
    <project>/steps/<NN>_<step id>/fields/earlier/<field name>/<date time>.txt  earlier versions (the newest 10)

e.g. steps/08_continuity/fields/Wardrobe, props, and world continuity rules.txt. The page saves a box a moment after
the user stops typing in it (web/static/js/field_memory.js); text a program puts into the box is not saved. Each time
the user starts typing in a box again, the text saved before is kept as an earlier version. The routes are in
step_files_routes.py.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import step_files

KIND = "fields"
EARLIER = "earlier"
KEEP_EARLIER = 10
MAX_CHARS = 200_000
PREVIEW = 160


def _path(pd: Path, step: int, name: object, *, create: bool = False) -> Path:
    return step_files.folder(pd, step, KIND, create=create) / (step_files.file_stem(name, "field") + ".txt")


def _earlier_dir(pd: Path, step: int, name: object) -> Path:
    return step_files.folder(pd, step, KIND) / EARLIER / step_files.file_stem(name, "field")


def _stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H%M%S", time.localtime(t))


def _when(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def _keep_earlier(pd: Path, step: int, name: object, old: Path) -> None:
    """Copy the saved text into earlier/<name>/<its date>.txt and keep only the newest KEEP_EARLIER there."""
    d = _earlier_dir(pd, step, name)
    d.mkdir(parents=True, exist_ok=True)
    stem = _stamp(old.stat().st_mtime)
    dest = step_files.unique_path(d, stem, ".txt")
    step_files._write_text(dest, _read(old))
    for p in sorted(d.glob("*.txt"), key=lambda q: q.name, reverse=True)[KEEP_EARLIER:]:
        p.unlink(missing_ok=True)


def save_field(pd: Path, step: int, name: object, text: object, *, new_version: bool = False) -> dict[str, Any]:
    """Save what the user typed in the box. An empty box saves nothing (the text saved before stays).
    new_version: the user started typing in the box again, so the text saved before is kept as an earlier version."""
    step = step_files.check_step(step)
    if not str(name or "").strip():
        raise ValueError("the box has no name")
    body = str(text if text is not None else "").replace("\r\n", "\n")
    if not body.strip():
        return {"saved": "", "kept_earlier": False}
    if len(body) > MAX_CHARS:
        raise ValueError(f"the text is too long to keep ({len(body)} characters, at most {MAX_CHARS})")
    path = _path(pd, step, name, create=True)
    kept = False
    if path.is_file():
        old = _read(path)
        if old == body:
            return {"saved": path.relative_to(pd).as_posix(), "kept_earlier": False}
        if new_version and old.strip():
            _keep_earlier(pd, step, name, path)
            kept = True
    step_files._write_text(path, body)
    return {"saved": path.relative_to(pd).as_posix(), "kept_earlier": kept}


def read_field(pd: Path, step: int, name: object) -> dict[str, Any] | None:
    """The saved text of one box and its earlier versions (newest first), or None when nothing was saved for it."""
    path = _path(pd, step_files.check_step(step), name)
    if not path.is_file():
        return None
    versions = []
    d = _earlier_dir(pd, step, name)
    if d.is_dir():
        for p in sorted(d.glob("*.txt"), key=lambda q: q.name, reverse=True):
            versions.append({"id": p.stem, "updated": _when(p.stat().st_mtime), "text": _read(p)})
    return {"name": path.stem, "text": _read(path), "updated": _when(path.stat().st_mtime),
            "file": path.relative_to(pd).as_posix(), "earlier": versions}


def list_fields(pd: Path, step: int) -> list[dict[str, Any]]:
    """Every box of the step with saved text, newest first: [{name, updated, chars, preview, earlier}]."""
    f = step_files.folder(pd, step_files.check_step(step), KIND)
    if not f.is_dir():
        return []
    out = []
    for p in f.glob("*.txt"):
        if not p.is_file():
            continue
        text = _read(p)
        d = f / EARLIER / p.stem
        out.append({"name": p.stem, "updated": _when(p.stat().st_mtime), "mtime": p.stat().st_mtime, "chars": len(text),
                    "preview": " ".join(text.split())[:PREVIEW], "earlier": len(list(d.glob("*.txt"))) if d.is_dir() else 0})
    out.sort(key=lambda r: (-r["mtime"], r["name"].lower()))
    for r in out:
        r.pop("mtime")
    return out


__all__ = ["KIND", "save_field", "read_field", "list_fields", "MAX_CHARS"]
