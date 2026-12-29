"""What the user changed on one item (a prop, a view, a set, a line, a keyframe, a clip, the music, the effects) in the
pop-up of Make Full Film (film_items.py): kept in <project>/item_edits.json, and stronger than an audit or a redo.

{"keyframe:S001-02": {"values": {field: text}, "before": {field: text}, "file": "keyframes/S001-02", "note", "at"}}

The texts a step has of its own (a prompt, a description) are saved in that step too; this keeps which ones are the user's
(keep() puts them back after the run's audits), and what no step has a place for: the words to avoid and the item's model.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

FILE = "item_edits.json"
_LOCK = threading.RLock()


def load(pd: Any) -> dict[str, dict[str, Any]]:
    try:
        d = json.loads((Path(os.fspath(pd)) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


def _save(pd: Any, d: dict[str, dict[str, Any]]) -> None:
    f = Path(os.fspath(pd)) / FILE
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def change(pd: Any, ident: str, values: dict[str, str], was: dict[str, str], file: str, note: str | None = None) -> dict[str, Any]:
    """Keep the user's values; `was` is what each one replaced (for "Back to the text before")."""
    with _LOCK:
        d = load(pd)
        rec = {"values": {}, "before": {}, **d.get(ident, {}), "file": file}
        if values:
            rec["values"] = {**rec["values"], **values}
            rec["before"] = {**rec["before"], **{k: was.get(k, "") for k in values}}
            rec["at"] = time.time()
        if note is not None:
            rec["note"] = note
        d[ident] = rec
        _save(pd, d)
        return rec


def restore(pd: Any, ident: str, rec: dict[str, Any]) -> None:
    with _LOCK:
        d = load(pd)
        d[ident] = rec
        _save(pd, d)


def _mark(f: Path) -> str:
    try:
        st = Path(os.fspath(f)).stat()
    except OSError:
        return ""
    return f"{st.st_size}-{st.st_mtime_ns}"


def own(pd: Any, ident: str, f: Path) -> None:
    """The file is the user's (uploaded, or a try they chose): a redo does not replace it."""
    with _LOCK:
        d = load(pd)
        d[ident] = {"values": {}, "before": {}, **d.get(ident, {}), "own": _mark(f), "own_file": Path(os.fspath(f)).name}
        _save(pd, d)


def is_own(pd: Any, ident: str, f: Any) -> bool:
    rec = load(pd).get(ident) or {}
    return bool(f and rec.get("own") and rec.get("own_file") == Path(os.fspath(f)).name and rec["own"] == _mark(Path(os.fspath(f))))


def drop(pd: Any, ident: str, field: str) -> None:
    with _LOCK:
        d = load(pd)
        if ((d.get(ident) or {}).get("values") or {}).pop(field, None) is not None:
            _save(pd, d)


def rename(pd: Any, ident: str, to: str) -> None:
    with _LOCK:
        d = load(pd)
        if ident in d:
            d[to] = d.pop(ident)
            _save(pd, d)


def left_out(pd: Any, ident: str) -> bool:
    """The user goes on without this item."""
    return value(pd, ident, "left_out") == "yes"


def value(pd: Any, ident: str, field: str, default: str = "") -> str:
    v = (load(pd).get(ident) or {}).get("values") or {}
    return str(v[field]) if field in v else default


def of_picture(out_png: Path) -> dict[str, str]:
    """The user's values for the item this picture file is (its avoided words, its model); {} when there are none."""
    parents = list(Path(os.fspath(out_png)).parents)[:7]
    root = next((p for p in parents if (p / FILE).is_file()), None)
    if root is None:
        return {}
    here = f"{parents[0].name}/{out_png.name.split('.')[0]}".lower()
    for rec in load(root).values():
        if "/".join(str(rec.get("file") or "").lower().split("/")[-2:]) == here:
            return {str(k): str(v) for k, v in (rec.get("values") or {}).items()}
    return {}
