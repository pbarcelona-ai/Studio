"""The "Multi-Runtime Composer & Pre-Render QA" card of Film Studio: its four tools, run on the open project.

POST /api/film_tool {project, tool, async}
    qa       the shot list's variety and the shots that have no clip or keyframe yet (needs no film)
    critic   pictures from five moments of the film, black pictures, silence and clipping
    silence  the film without its pauses, as a new file
    reframe  the film in 9:16 and in 1:1, as new files
The film itself is never changed."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from layout import project_dir as pdir
import post_tools
from qa.slideshow_risk import score_slideshow_risk
from qa.visual_qa import run_visual_qa

from . import render_jobs
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("film_tools")

SHAPES = (("9x16", "portrait", 9, 16), ("1x1", "square", 1, 1))
DERIVED = ("_no_pauses", *(f"_{s[0]}" for s in SHAPES))      # files made here, or the Shorts: not "the film"


def the_film(pd: Path) -> Path:
    """Step 21's film, else the newest other film of the project."""
    films = pd / "films"
    master = films / "master_cut.mp4"
    if master.is_file() and master.stat().st_size:
        return master
    others = [p for p in films.glob("*.mp4") if p.stat().st_size and not p.name.startswith(".") and not p.stem.endswith(DERIVED)] if films.is_dir() else []
    if not others:
        raise PlanError("This project has no film yet: make it in Step 21 first")
    return max(others, key=lambda p: p.stat().st_mtime)


def _url(slug: str, pd: Path, p: Path) -> str:
    return f"/file/{quote(slug)}/{quote(p.relative_to(pd).as_posix())}"


def _qa(slug: str, pd: Path) -> dict[str, Any]:
    from .routes_post import _film_timeline
    path = pd / "shots" / "shotlist.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError) as e:
        raise PlanError(f"The shot list could not be read: {e}") from e
    shots: list[dict[str, Any]] = []
    for scene in (doc.get("scenes") if isinstance(doc, dict) else None) or []:
        intent = (scene.get("breakdown") or {}).get("intent") or ""
        for sh in scene.get("shots") or []:
            shots.append({"type": sh.get("type") or "unknown", "description": sh.get("action") or "", "shot_intent": intent,
                          "shot_language": {"shot_size": sh.get("type") or "none", "camera_movement": sh.get("movement") or "static"}})
    if not shots:
        raise PlanError("This project has no shot list yet: make it in Step 13 first")
    risk = score_slideshow_risk(shots)
    timeline = _film_timeline(pd)
    stills = sum(p.suffix.lower() != ".mp4" for p, _s in timeline)
    aimless = sum(not s["shot_intent"] for s in shots)
    notes = [f"{aimless} of {len(shots)} shots are in a scene with no stated intent (Step 13)"] if aimless else []
    notes += [d["reason"] for k, d in risk["dimensions"].items() if d["score"] >= 2 and k not in ("decorative_visuals", "weak_motion", "weak_shot_intent")]
    if len(timeline) < len(shots):
        notes.append(f"{len(shots) - len(timeline)} of {len(shots)} shots have no clip or keyframe yet")
    if stills:
        notes.append(f"{stills} shots are still pictures (no clip yet)")
    return {"verdict": risk["verdict"], "average": risk["average"], "shots": len(shots), "ready": len(timeline), "notes": notes}


def _critic(slug: str, pd: Path) -> dict[str, Any]:
    film = the_film(pd)
    out = pd / "exports" / "film_review"
    if out.is_dir():
        for old in out.glob("frame_*.jpg"):                # the last review's pictures
            old.unlink(missing_ok=True)
    look = run_visual_qa({"operation": "review", "input_path": str(film), "output_dir": str(out)})
    render_jobs.check_cancelled()
    if not look.get("success") or not look.get("frame_count"):
        raise PlanError(f"The film could not be looked at: {look.get('error') or 'no picture could be read from it'}")
    has_sound = post_tools._probe_video_info(film)[5]
    sound = run_visual_qa({"operation": "audio_levels", "input_path": str(film)}) if has_sound else {}
    notes = [f"The picture is black at {f['timestamp']:.1f} s" for f in look["frames"] if f.get("black_frame")]
    if not has_sound:
        notes.append("The film has no sound track")
    elif not sound.get("success"):
        notes.append(f"The sound could not be checked: {sound.get('error')}")
    elif sound.get("unexpected_silence"):
        notes.append("The film is silent at the places checked")
    elif sound.get("clipping_detected"):
        notes.append("The sound is at its loudest limit and may distort")
    return {"film": film.name, "notes": notes,
            "frames": [{"seconds": round(f["timestamp"], 1), "url": _url(slug, pd, Path(f["path"]))} for f in look["frames"] if f.get("path")]}


def _silence(slug: str, pd: Path) -> dict[str, Any]:
    film = the_film(pd)
    if not post_tools._probe_video_info(film)[5]:
        raise PlanError("The film has no sound track, so there are no pauses to cut")
    out, part = film.with_name(f"{film.stem}_no_pauses.mp4"), film.with_name(f".tmp_{film.stem}_no_pauses.mp4")
    try:
        res = post_tools.silence_cutter({"input_path": str(film), "output_path": str(part), "mode": "remove"})
        if not res.get("success"):
            raise PlanError(f"The pauses could not be cut: {res.get('error')}")
        if not part.is_file() or not part.stat().st_size:
            return {"film": film.name, "files": [], "notes": [str(res.get("message") or "No pauses were found")]}
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)
    before, after = post_tools._probe_video_info(film)[4], post_tools._probe_video_info(out)[4]
    return {"film": film.name, "notes": [f"{before:.1f} s became {after:.1f} s"], "files": [{"name": out.name, "url": _url(slug, pd, out)}]}


def _reframe(slug: str, pd: Path) -> dict[str, Any]:
    film = the_film(pd)
    w, h = post_tools._probe_video_info(film)[:2]
    side = min(w, h) // 2 * 2                              # a 4K film stays 4K
    if not side:
        raise PlanError("The film could not be read")
    files = []
    for i, (name, aspect, a, b) in enumerate(SHAPES):
        render_jobs.check_cancelled()
        render_jobs.report(phase="reframe", progress=i / len(SHAPES), step=i + 1, total=len(SHAPES), label=f"Reframing to {a}:{b}")
        out, part = film.with_name(f"{film.stem}_{name}.mp4"), film.with_name(f".tmp_{film.stem}_{name}.mp4")
        try:
            res = post_tools.auto_reframe({"input_path": str(film), "output_path": str(part), "target_aspect": aspect,
                                           "target_width": side, "target_height": side * b // a // 2 * 2})
            if not res.get("success") or not part.is_file():
                raise PlanError(f"The film could not be reframed to {a}:{b}: {res.get('error')}")
            part.replace(out)
        finally:
            part.unlink(missing_ok=True)
        files.append({"name": out.name, "url": _url(slug, pd, out)})
    return {"film": film.name, "notes": [], "files": files}


TOOLS = {"qa": _qa, "critic": _critic, "silence": _silence, "reframe": _reframe}


@route("POST", "/api/film_tool")
def _film_tool(r: Request) -> dict[str, Any]:
    slug, tool = str(r.body.get("project") or "").strip(), str(r.body.get("tool") or "")
    if not slug:
        raise PlanError("Pick a project first")
    if tool not in TOOLS:
        raise PlanError("unknown film tool")
    pd = pdir(slug, "book")

    def run() -> dict[str, Any]:
        try:
            return {"status": "ok", "tool": tool, **TOOLS[tool](slug, pd)}
        except (ValueError, RuntimeError, OSError) as e:
            if isinstance(e, PlanError):
                raise
            log.warning("%s failed for %s: %s", tool, slug, e)
            raise PlanError(str(e)) from e
    return render_jobs.submit_render_job(f"film_tool:{slug}:{tool}", run) if r.body.get("async") else run()
