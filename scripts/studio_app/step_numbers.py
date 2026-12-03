"""The film pipeline's steps, numbered as the page shows them, and the one-time move of saved projects to that numbering.

STEPS is the one list of the guided pipeline: the step panels of web/index.html, the step pills, the Goto Step dialog
(menubar.js), V2_STEPS in studio_v2.js and workflow_sync.STEP_CATALOG must match it (tests/test_step_numbers.py
checks them). Python code names a step by its constant (SHOTS, KEYFRAMES, ...) instead of a bare number.

Numbering scheme 2 (2026-12): "Visual Props & Dynamic Backdrops" moved out of Step 08 into its own Step 09, so the old
Steps 09-22 became 10-23. migrate_all() moves the step numbers that projects saved under scheme 1 (step_models.json,
workflow_sync_queue.json, early_audit_reports.json, project.json "last_step") once, and leaves
projects/step_numbers.json so it never runs twice. Projects made after that are already in scheme 2.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger("studio.step_numbers")

SCHEME = 2

# (number, id, pill label, title, phase)
STEPS: tuple[tuple[int, str, str, str, int], ...] = (
    (1, "ingest", "01 Ingest", "Story Ingest & Source", 1),
    (2, "chapters", "02 Chapters", "Check & Split Chapters", 1),
    (3, "coverage", "03 Coverage", "Coverage & Logline", 1),
    (4, "format", "04 Scope", "Format & Runtime Scope", 1),
    (5, "structure", "05 Outline", "Story Outline & Beat Sheet", 1),
    (6, "screenplay", "06 Script", "Screenplay Editor", 1),
    (7, "look", "07 Style", "Art Direction & Style Recipe", 2),
    (8, "continuity", "08 Continuity", "Continuity & World Rules", 2),
    (9, "props", "09 Props", "Visual Props & Dynamic Backdrops", 2),
    (10, "cast", "10 Cast", "Cast & Characters", 2),
    (11, "lookdev", "11 Turnaround", "Look Development & Turnarounds", 2),
    (12, "locations", "12 Static Sets", "Static Sets", 2),
    (13, "shots", "13 Shots", "Shot List & Cinematography", 3),
    (14, "hardware", "14 Hardware", "Hardware & Where to Run", 3),
    (15, "voices", "15 Voices", "Voice Casting & Dialects", 4),
    (16, "dialogue", "16 Dialogue", "Spoken Dialogue Delivery", 4),
    (17, "score", "17 Score & Foley", "Score & Foley Sound Design", 4),
    (18, "keyframes", "18 Keyframes", "Storyboard Keyframes", 5),
    (19, "video", "19 Video", "Motion & Video Synthesis", 5),
    (20, "polish", "20 Polish", "Lip-Sync & Polish", 5),
    (21, "timeline", "21 Timeline", "Sequence Timeline Assembly", 6),
    (22, "mix", "22 Audio Mix", "Stem Audio Mix", 6),
    (23, "premiere", "23 Premiere", "Premiere & Export", 6),
)
LAST = len(STEPS)

(INGEST, CHAPTERS, COVERAGE, SCOPE, OUTLINE, SCREENPLAY, STYLE, CONTINUITY, PROPS, CAST, TURNAROUNDS, SETS, SHOTS,
 HARDWARE, VOICES, DIALOGUE, SCORE, KEYFRAMES, VIDEO, POLISH, TIMELINE, MIX, PREMIERE) = range(1, LAST + 1)

_MARKER = "step_numbers.json"
# Scheme 1 -> 2. Pipeline steps: 9..22 moved up one. The early prompt audit's own ids were older still (7 = the
# Continuity Book, 10 = Turnarounds, 12 = Shot List, 17 = its Keyframes view); they are pipeline numbers now.
_AUDIT_IDS = {7: CONTINUITY, 10: TURNAROUNDS, 12: SHOTS, 17: KEYFRAMES}


def title(n: int) -> str:
    """'Step 13: Shot List & Cinematography'."""
    for num, _id, _short, ttl, _ph in STEPS:
        if num == n:
            return f"Step {num:02d}: {ttl}"
    raise ValueError(f"no pipeline step {n}")


def from_scheme1(n: int) -> int:
    """A pipeline step number saved under scheme 1, in today's numbering."""
    n = int(n)
    return n + 1 if 9 <= n <= 22 else n


def _renumber_text(text: str) -> str:
    """'Step 12 changed' (scheme 1) -> 'Step 13 changed'."""
    return re.sub(r"\b(Steps?\s+)(\d{1,2})\b", lambda m: f"{m.group(1)}{from_scheme1(int(m.group(2))):0{len(m.group(2))}d}", text)


def _read(p: Path) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(p: Path, data: Any) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _num(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _migrate_step_models(p: Path) -> bool:
    d = _read(p)
    if not isinstance(d, dict) or not d:
        return False
    out = {}
    for k, v in d.items():
        n = _num(k)
        # the props' picture model was chosen on old Step 08 (props lived there); it belongs to Step 09 now
        out[str(PROPS if n == 8 else from_scheme1(n)) if n is not None else k] = v
    _write(p, out)
    return True


def _migrate_queue(p: Path) -> bool:
    d = _read(p)
    if not isinstance(d, dict):
        return False
    from studio_app import workflow_sync
    if _num(d.get("origin_step")):
        d["origin_step"] = from_scheme1(d["origin_step"])
    for it in d.get("items") or []:
        if isinstance(it, dict) and _num(it.get("step")):
            it["step"] = from_scheme1(it["step"])
            it.update({k: v for k, v in workflow_sync.STEP_CATALOG.get(it["step"], {}).items() if k in ("short", "title", "action")})
    for key in ("step_versions", "ai_sync_required"):        # {"<step>": a time, or the banner's message}
        vers = d.get(key)
        if isinstance(vers, dict):
            d[key] = {(str(from_scheme1(n)) if (n := _num(k)) is not None else k): (_renumber_text(v) if isinstance(v, str) else v)
                      for k, v in vers.items()}
    _write(p, d)
    return True


def _migrate_audits(p: Path) -> bool:
    d = _read(p)
    if not isinstance(d, dict) or not isinstance(d.get("steps"), dict):
        return False
    from studio_app import early_prompt_audit
    steps = {}
    for k, rep in d["steps"].items():
        n = _num(k)
        new = _AUDIT_IDS.get(n, n) if n is not None else None
        if isinstance(rep, dict) and new is not None:
            rep["step"] = new
            if new in early_prompt_audit.STEP_LABELS:
                rep["label"] = early_prompt_audit.STEP_LABELS[new]
        steps[str(new) if new is not None else k] = rep
    d["steps"] = steps
    _write(p, d)
    return True


def _migrate_manifest(p: Path) -> bool:
    d = _read(p)
    if not isinstance(d, dict) or not _num(d.get("last_step")):
        return False
    d["last_step"] = from_scheme1(d["last_step"])
    _write(p, d)
    return True


def migrate_project(pd: Path) -> list[str]:
    """Move one project folder's saved step numbers from scheme 1. Returns the files changed."""
    changed = []
    for name, fn in (("step_models.json", _migrate_step_models), ("workflow_sync_queue.json", _migrate_queue),
                     ("early_audit_reports.json", _migrate_audits), ("project.json", _migrate_manifest)):
        p = pd / name
        if p.is_file():
            try:
                if fn(p):
                    changed.append(name)
            except OSError as e:
                log.warning("step numbers: could not update %s: %s", p, e)
    return changed


def migrate_all(projects_root: Path | None = None, dirs: list[Path] | None = None) -> dict[str, list[str]]:
    """Move every project to scheme 2 once (the marker in the projects folder records it). Safe to call at every start."""
    import layout
    root = Path(projects_root) if projects_root else layout.PROJECTS
    marker = root / _MARKER
    doc = _read(marker)
    if isinstance(doc, dict) and int(doc.get("scheme") or 0) >= SCHEME:
        return {}
    if not root.is_dir():
        return {}
    done: dict[str, list[str]] = {}
    for pd in dirs if dirs is not None else layout.all_dirs():
        if pd.is_dir():
            changed = migrate_project(pd)
            if changed:
                done[pd.name] = changed
    _write(marker, {"scheme": SCHEME, "note": "Step 09 is Visual Props & Dynamic Backdrops; old Steps 09-22 are 10-23"})
    if done:
        log.info("step numbers: moved %d project(s) to the new numbering", len(done))
    return done
