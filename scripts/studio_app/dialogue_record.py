"""What each dialogue WAV was recorded from: its text and its shot (#9). `audio/dialogue/recorded.json`.

- A line whose text changed since it was recorded counts as not recorded (Step 16 and Make Full Film record it again).
- The mix places a line at the start of its shot.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _path(pd: Path) -> Path:
    return pd / "audio" / "dialogue" / "recorded.json"


def load(pd: Path) -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(_path(pd).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def record(pd: Path, items: list[tuple[str, str]]) -> None:
    """[(line id "S002-04", text)] just recorded: kept with the shot that speaks it."""
    if not items:
        return
    import shot_sync
    try:
        shots = shot_sync.line_shots(pd)
    except Exception:  # noqa: BLE001 - no shot list yet: the shot is found again at the mix
        shots = {}
    d = load(pd)
    for lid, text in items:
        sc, _, n = str(lid).rpartition("-")
        shot = shots.get((sc.upper(), int(n))) if n.isdigit() else None
        d[lid] = {"text": " ".join(str(text or "").split()), "shot": shot or ""}
    p = _path(pd)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def is_current(rec: dict[str, Any] | None, text: str) -> bool:
    """False when the line was recorded from other words (no record: an older WAV, taken as it is)."""
    if not rec:
        return True
    return rec.get("text") == " ".join(str(text or "").split())
