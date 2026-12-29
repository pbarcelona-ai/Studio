"""The film before any clip is made: every keyframe held for its shot's time, with the recorded voices, effects and music.

The cut, the lengths and the mix are those of the finished film (routes_post._film_cut, _mix_stems_to_wav): a shot lasts as long
as in the shot list, or as its recorded line when that is longer. No clip is made and none is used, also when there is one. A shot
without a keyframe is a card with what happens in it. Lengths can be changed here (kept in the shot list, Step 14) and the film
previewed again.

  GET  /api/v2_preview?project=X                                          {"shots", "total", "url", "current", ...}
  POST /api/v2_preview {project, action: "make"}                          a job
  POST /api/v2_preview {project, action: "lengths", lengths: {shot: s}}   keeps them; nothing is made
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import film_settings
import step_layout
import step_lock

from . import film_assembly, made_from, render_jobs, step_numbers
from .api import Request, route
from .common import PlanError, write_whole
from .log import get_logger

log = get_logger("preview_film")
SIZE, BAR = (1280, 720), 44                                # pixels; the bar with the shot's name lies under the picture
LOW, HIGH = 1.0, 30.0                                      # seconds of a shot (Step 19 makes no others)


def _at(pd: Path, name: str) -> Path:
    return Path(os.fspath(step_layout.project_path(pd) / "assets" / "previs" / name))


def _made(pd: Path) -> dict[str, Any]:
    """The preview there is: {"file", "mark", "seconds", "voices"}; {} without one."""
    try:
        d = json.loads(_at(pd, "preview_film.json").read_text(encoding="utf-8"))
        return d if _at(pd, d["file"]).is_file() else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _file(pd: Path) -> Path | None:
    was = _made(pd)
    return _at(pd, was["file"]) if was else None


def _shot_list(pd: Path) -> dict[str, Any]:
    try:
        d = json.loads(Path(os.fspath(step_layout.project_path(pd) / "shots" / "shotlist.json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _shots(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{shot id: its entry in the shot list}"""
    out = {}
    for sc in doc.get("scenes") or []:
        for i, sh in enumerate((sc.get("shots") or []) if isinstance(sc, dict) else [], 1):
            if isinstance(sh, dict):
                try:
                    out[f"{sc.get('id')}-{int(sh.get('n') or i):02d}".upper()] = sh
                except (TypeError, ValueError):
                    continue
    return out


def plan(pd: Path) -> list[dict[str, Any]]:
    """The film as it would be cut now: [{"shot", "start", "seconds", "asked": in the shot list, "line": its voices need, "picture",
    "action", "silent": a line with no recording}]."""
    from . import routes_post
    pd = step_layout.project_path(pd)
    lengths, said, of = routes_post._shotlist_seconds(pd), routes_post._spoken_seconds(pd), _shots(_shot_list(pd))
    cut = routes_post._the_cut(pd, lengths) or [{"shot": s, "seconds": n, "trim_in": 0.0, "fade": 0.0} for s, n in lengths.items()]
    out, at = [], 0.0
    for c, nxt in zip(cut, [*cut[1:], None]):
        sh, sid = of.get(c["shot"]) or {}, c["shot"]
        fade = min(c["fade"], c["seconds"] / 2, nxt["seconds"] / 2) if nxt else 0.0
        png = Path(os.fspath(pd / "keyframes" / f"{sid}.png"))
        out.append({"shot": sid, "start": round(at, 3), "seconds": round(c["seconds"] - fade, 3), "fade": fade, "asked": float(sh.get("seconds") or 0), "line": round(said.get(sid, 0.0), 2),
                    "picture": png if png.is_file() and png.stat().st_size > 100 else None, "action": str(sh.get("action") or ""),
                    "silent": bool(str(sh.get("dialogue") or "").strip()) and sid not in said, "own_length": abs(c["seconds"] - lengths.get(sid, c["seconds"])) > 0.01})
        at += c["seconds"] - fade
    return out


def _mix(pd: Path) -> dict[str, Any]:
    levels: dict[str, Any] = {a: float(film_settings.value(pd, k)) for a, k in (("dlg_db", "mix.dialogue_db"), ("foley_db", "mix.effects_db"), ("score_db", "mix.music_db"))}
    # without music only when the user said so ("none" is also what nobody chose), or when the film's last mix has none
    said_no = film_settings.value(pd, "make_film.music") == "none" and film_settings.set_by(pd, "make_film.music") == "user"
    try:
        last = json.loads(Path(os.fspath(step_layout.project_path(pd) / "postprod_v2.json")).read_text(encoding="utf-8")).get("mix") or {}
    except (OSError, ValueError, AttributeError):
        last = {}
    return {**levels, "ducking": bool(film_settings.value(pd, "mix.ducking")), "use_score": not said_no and last.get("score", True) is not False}


def _mark(pd: Path, shots: list[dict[str, Any]]) -> str:
    """What the preview is made of: another picture, length, voice, music or level gives another mark."""
    root = step_layout.project_path(pd)
    sound = [(p.name, made_from.mark(p)) for d in ("dialogue", "score", "foley") for p in sorted(Path(os.fspath(root / "audio" / d)).glob("*.wav"))]
    return hashlib.sha256(json.dumps([[s["shot"], s["seconds"], s["fade"], made_from.mark(s["picture"]) if s["picture"] else s["action"]] for s in shots] + [sound, _mix(pd)]).encode()).hexdigest()[:32]


# ---------------------------------------------------------------- the pictures
def _picture(s: dict[str, Any], to: Path) -> None:
    """The keyframe (or a card with what happens) over a bar with the shot's name and its time."""
    from PIL import Image, ImageDraw, ImageFont
    im, room = Image.new("RGB", SIZE, (16, 18, 24)), (SIZE[0], SIZE[1] - BAR)
    pen, font, big = ImageDraw.Draw(im), ImageFont.load_default(20), ImageFont.load_default(30)
    if s["picture"]:
        with Image.open(s["picture"]) as p:
            pic = p.convert("RGB")
        pic.thumbnail(room, Image.Resampling.LANCZOS)
        im.paste(pic, ((room[0] - pic.width) // 2, (room[1] - pic.height) // 2))
    else:
        lines, line = ["No keyframe yet", ""], ""
        for w in s["action"].split():
            if pen.textlength(f"{line} {w}", big) > room[0] - 160:
                lines.append(line)
                line = ""
            line = f"{line} {w}".strip()
        pen.multiline_text((80, 90), "\n".join([*lines, line][:14]), (225, 228, 235), big, spacing=10)
    pen.text((16, SIZE[1] - BAR + 9), f"{s['shot']}     {s['start']:.1f} s     {s['seconds']:.1f} s long" + ("     its line is not recorded yet" if s["silent"] else ""), (240, 242, 246), font)
    im.save(to)


def make(slug: str, pd: Path) -> dict[str, Any]:
    from . import routes_post
    pd = step_layout.project_path(pd)
    shots = plan(pd)
    if not shots:
        raise PlanError("There are no shots yet: make the shot list first (Step 14)")
    mark = _mark(pd, shots)
    out = _at(pd, f"preview_film_{time.time_ns():x}.mp4")      # a name of its own: the one before may be playing, and Windows keeps it then
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(".preview_film.part.mp4")
    with tempfile.TemporaryDirectory(prefix="studio-preview-", ignore_cleanup_errors=True) as td:
        folder = Path(td)
        cut = []
        for n, s in enumerate(shots, 1):
            render_jobs.check_cancelled()
            render_jobs.report(phase="preview", progress=0.05 * n / len(shots), step=n, total=len(shots), label="Laying out the preview")
            _picture(s, folder / f"{s['shot']}.png")
            cut.append({"shot": s["shot"], "path": folder / f"{s['shot']}.png", "seconds": s["seconds"], "trim_in": 0.0, "fade": s["fade"]})
        routes_post._PREVIEW.cut = cut                          # the mixer lays the voices on these shots
        try:
            voices = routes_post._mix_dialogue_files(pd)
            routes_post._mix_stems_to_wav(pd, voices, folder / "mix.wav", **_mix(pd))
        finally:
            routes_post._PREVIEW.cut = None
        norm = f"scale={SIZE[0]}:{SIZE[1]}"
        try:
            film_assembly.assemble("ffmpeg", [(c["path"], c["seconds"]) for c in cut], part, size=SIZE, norm=norm, mix=folder / "mix.wav", fades=[c["fade"] for c in cut])
            os.replace(part, out)
        finally:
            part.unlink(missing_ok=True)
    total = round(sum(s["seconds"] for s in shots), 1)
    write_whole(_at(pd, "preview_film.json"), json.dumps({"file": out.name, "mark": mark, "seconds": total, "voices": len(voices)}))
    for old in out.parent.glob("preview_film_*.mp4"):
        if old != out:
            try:
                old.unlink()
            except OSError:                                    # still open in a player: the next preview takes it away
                pass
    log.info("preview of %d shots, %.1f s, %d voices", len(shots), total, len(voices))
    return {"status": "ok", "seconds": total, "shots": len(shots), "voices": len(voices), "no_picture": [s["shot"] for s in shots if not s["picture"]]}


# ---------------------------------------------------------------- lengths
def set_lengths(pd: Path, new: dict[str, Any]) -> list[str]:
    """The lengths the user wrote, into the shot list. Returns the shots that changed."""
    doc = _shot_list(pd)
    of, want = _shots(doc), {}
    for sid, v in new.items():
        try:
            secs = float(v)
        except (TypeError, ValueError):
            secs = math.nan
        if sid not in of:
            raise PlanError(f"{sid} is not in the shot list")
        if not LOW <= secs <= HIGH:
            raise PlanError(f"{sid}: a shot is {LOW:g} to {HIGH:g} seconds long")
        if abs(float(of[sid].get("seconds") or 0) - secs) > 0.005:
            want[sid] = round(secs, 2)
    if want:
        if step_lock.is_locked(pd, step_numbers.SHOTS):
            raise PlanError(f"Step {step_numbers.SHOTS} is approved and locked: unlock it first, then change the lengths")
        for sid, secs in want.items():
            of[sid]["seconds"] = secs
        f = Path(os.fspath(step_layout.project_path(pd) / "shots" / "shotlist.json"))
        write_whole(f, json.dumps(doc, indent=2, ensure_ascii=False))
    return list(want)


# ---------------------------------------------------------------- the page
def view(slug: str, pd: Path) -> dict[str, Any]:
    from . import autopilot_run, film_items
    shots, f, was = plan(pd), _file(pd), _made(pd)
    return {"shots": [{k: v for k, v in s.items() if k not in ("picture", "fade")} | {"picture": bool(s["picture"])} for s in shots], "total": round(sum(s["seconds"] for s in shots), 1),
            "url": film_items._url(slug, pd, f) if f else "", "current": bool(f) and was.get("mark") == _mark(pd, shots),
            "locked": step_lock.is_locked(pd, step_numbers.SHOTS), "running": bool(autopilot_run.current_job(slug)), "low": LOW, "high": HIGH}


@route("GET", "/api/v2_preview")
def _get(r: Request) -> dict[str, Any]:
    from . import film_run
    slug = r.q("project", "").strip()
    return view(slug, film_run._pd(slug))


@route("POST", "/api/v2_preview")
def _post(r: Request) -> dict[str, Any]:
    from . import autopilot_run, film_run
    slug, action = str(r.body.get("project") or "").strip(), str(r.body.get("action") or "")
    pd = film_run._pd(slug)
    if action == "make":
        return render_jobs.submit_render_job(f"preview:{slug}", lambda: make(slug, pd))
    if action != "lengths":
        raise PlanError("action: make or lengths")
    if autopilot_run.current_job(slug):
        raise PlanError("the film is being made now: pause it first")
    new = r.body.get("lengths")
    changed = set_lengths(pd, new if isinstance(new, dict) else {})
    return {**view(slug, pd), "changed": changed}
