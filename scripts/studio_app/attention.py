"""Pictures and clips that failed their checks and need the user (#3, #19).

A film's keyframes failed the cast check (a grown soldier for Sam, a girl, Dad who is never on screen) and
went on to video anyway: the check's result was written next to the picture and nothing read it. Now:

- keyframes(pd): every keyframe whose last render failed the cast check (keyframes/<shot>.render.json), or whose
  check could not run (the picture checker was down: two copies of a boy went through as "passed"), unless the user
  accepted it or locked it. A check turned off (STUDIO_CAST_CHECK=0) is not a fault.
- clips(pd): every clip whose last check failed or could not run (qa/clip_checks.json, written by the video render).
- accept(pd, id): the user keeps it as it is.

Make Full Film stops before video while a keyframe needs attention, and before the edit while a clip does.

  GET  /api/v2_attention         ?project=     {keyframes: [{id, problems}], clips: [{id, problems}]}
  POST /api/v2_attention_accept  {project, id} keep this picture / clip as it is
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from bookkit import SLUG_RE
from layout import project_dir

from .api import Request, route
from .common import PlanError


def _read(p: Path) -> dict[str, Any]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, d: dict[str, Any]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _accepted_path(pd: Path) -> Path:
    return pd / "qa" / "accepted.json"


def _clip_checks_path(pd: Path) -> Path:
    return pd / "qa" / "clip_checks.json"


def _accepted(pd: Path) -> dict[str, float]:
    return {str(k): float(v) for k, v in _read(_accepted_path(pd)).items() if isinstance(v, (int, float))}


def accept(pd: Path, sid: str) -> None:
    """The user keeps this keyframe / clip as it is (until it is made again)."""
    d = _accepted(pd)
    d[sid] = time.time()
    _write(_accepted_path(pd), d)


def _is_accepted(acc: dict[str, float], key: str, made: Path) -> bool:
    return key in acc and made.is_file() and acc[key] >= made.stat().st_mtime - 1


UNCHECKED = "not checked: the picture checker (the vision model in Ollama) did not run; look at it yourself"


def keyframes(pd: Path) -> list[dict[str, Any]]:
    """[{id, problems}] of the keyframes whose last render failed the cast check."""
    import step_layout
    root = step_layout.project_path(pd)
    kdir = root / "keyframes"
    if not kdir.is_dir():
        return []
    meta = _read(root / "keyframes_v2.json")
    locked = set(meta.get("locked") or [])
    acc = _accepted(root)
    out = []
    for rj in sorted(kdir.glob("*.render.json")):
        sid = rj.name[: -len(".render.json")]
        rec = _read(rj)
        qa = rec.get("cast_check") or {}
        png = kdir / f"{sid}.png"
        if not png.is_file() or sid in locked or _is_accepted(acc, sid, png) or not qa:
            continue
        if qa.get("ran") and qa.get("passed") is False:
            from . import cast_check
            wrong = cast_check.still_wrong(root, qa, [str(n) for n in rec.get("characters") or []])
            if wrong or not qa.get("problems"):
                out.append({"id": sid, "problems": wrong})
        elif qa.get("ran") is False and not qa.get("off"):
            out.append({"id": sid, "problems": [UNCHECKED]})
    return out


def record_clip(pd: Path, sid: str, problems: list[str], *, ran: bool = True) -> None:
    """The last check of a clip (cast check, frames, frozen or black picture): kept for clips()."""
    import step_layout
    p = _clip_checks_path(step_layout.project_path(pd))
    d = _read(p)
    d[sid] = {"ran": ran, "problems": list(problems), "at": time.time()}
    _write(p, d)


def clips(pd: Path) -> list[dict[str, Any]]:
    """[{id, problems}] of the clips whose last check failed."""
    import step_layout
    root = step_layout.project_path(pd)
    acc = _accepted(root)
    out = []
    for sid, rec in sorted(_read(_clip_checks_path(root)).items()):
        mp4 = root / "videos" / f"{sid}.mp4"
        if not isinstance(rec, dict) or not mp4.is_file() or _is_accepted(acc, f"clip:{sid}", mp4):
            continue
        if rec.get("problems"):
            out.append({"id": sid, "problems": list(rec["problems"])})
        elif rec.get("ran") is False:
            out.append({"id": sid, "problems": [UNCHECKED.replace("picture checker", "clip checker")]})
    return out


def _pd(slug: Any) -> Path:
    slug = str(slug or "").strip()
    if not SLUG_RE.match(slug):
        raise PlanError("project is required")
    pd = project_dir(slug, "book")
    if not pd.is_dir():
        raise PlanError(f"there is no project {slug}")
    return pd


@route("GET", "/api/v2_attention")
def _get(r: Request) -> dict[str, Any]:
    pd = _pd(r.q("project"))
    return {"status": "ok", "keyframes": keyframes(pd), "clips": clips(pd)}


@route("POST", "/api/v2_attention_accept")
def _accept(r: Request) -> dict[str, Any]:
    pd = _pd(r.body.get("project"))
    sid = "".join(c for c in str(r.body.get("id") or "") if c.isalnum() or c in "-_:")
    if not sid:
        raise PlanError("id is required")
    import step_layout
    accept(step_layout.project_path(pd), sid)
    return {"status": "ok", "keyframes": keyframes(pd), "clips": clips(pd)}
