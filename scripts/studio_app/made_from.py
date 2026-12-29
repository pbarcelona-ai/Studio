"""What each keyframe and clip was made from, and which were made with something that has changed since.

A keyframe's record (keyframes/<shot>.render.json, keyframe_store.py) has "sources": every reference picture with its
fingerprint. A clip's (videos/<shot>.render.json, written here) has its engine, model, seed, prompt, length and the keyframe it
started from; a lip-sync is added to it. Both stay beside the file when it goes into the tries.

out_of_date(): the keyframes and clips whose source is another file now, or gone. Older records have no fingerprints: there the
time of the file tells. Nothing is made again by itself: the user chooses. Yours and locked ones are listed, never made again.

  GET  /api/v2_made_from?project=X                              {"items", "running"}
  POST /api/v2_made_from {project, action: "redraw", ids}       a job (as Make Full Film's): keyframes, then clips, then lip-sync
  POST /api/v2_made_from {project, action: "keep", ids}         they stay as they are, until a source changes once more
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import step_layout
import step_lock
import step_reports

from . import item_edits, render_jobs
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("made_from")
_SEEN: dict[tuple[str, int, int], str] = {}               # fingerprints of this session: a picture is read once
_DRAWN: dict[str, dict[str, Any]] = {}                    # a picture just drawn (its fingerprint) -> the seed and the words it was drawn with


def _read(p: Path) -> str:
    """The fingerprint of a file as it is this moment; "" when it is not there."""
    try:
        with Path(os.fspath(p)).open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()[:32]
    except OSError:
        return ""


def mark(p: Path) -> str:
    """The fingerprint of a file, kept while its size and time stay the same; "" when it is not there."""
    p = Path(os.fspath(p))
    try:
        st = p.stat()
        key = (str(p), st.st_size, st.st_mtime_ns)
        if key not in _SEEN:
            _SEEN[key] = _read(p)
        return _SEEN[key]
    except OSError:
        return ""


def drawn(png: Path, seed: int, prompt: str) -> None:
    """A picture was drawn with this. Of several tries the best one stays, so the record looks its own seed up (drawn_with)."""
    m = _read(png)
    if m:
        _DRAWN[m] = {"seed": seed, "sent_prompt": prompt}
        for old in list(_DRAWN)[:-200]:
            _DRAWN.pop(old, None)


def drawn_with(png: Path) -> dict[str, Any]:
    """{"seed", "sent_prompt"} the picture was drawn with; {} for one that was changed after it was drawn."""
    return dict(_DRAWN.get(_read(png)) or {})


def app_model(app_dir: Path) -> str:
    """The model file an app of ComfyUI makes its pictures with, by its workflow; "" when it names none."""
    try:
        nodes = json.loads((app_dir / "workflow.api.json").read_text(encoding="utf-8"))
        names = [str(n["inputs"][k]) for n in nodes.values() if isinstance(n, dict) for k in ("unet_name", "ckpt_name") if isinstance((n.get("inputs") or {}).get(k), str)]
    except (OSError, ValueError, AttributeError):
        return ""
    return ", ".join(dict.fromkeys(names))


def _root(pd: Path) -> Path:
    return Path(os.fspath(pd))


def _at(pd: Path, *parts: str) -> Path:
    """Where the film keeps this: in its step's folder, or beside the others in an older film."""
    return Path(os.fspath(step_layout.project_path(pd).joinpath(*parts)))


def _rel(pd: Path, p: Any) -> str:
    """The file inside the film's folder, also when the record is from another place (a film that was moved or copied)."""
    f, root = str(p).replace("\\", "/"), str(_root(pd)).replace("\\", "/").rstrip("/")
    if f.lower().startswith(root.lower() + "/"):
        return f[len(root) + 1:]
    m = re.search(r"/(steps/\d\d_.+)$", f) or re.search(rf"/{re.escape(Path(root).name)}/(.+)$", f)
    return m.group(1) if m else ("" if re.match(r"(?:[A-Za-z]:)?/", f) else f)


def sources(pd: Path, refs: list[Any], roles: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    """[{"file", "mark", "what"}] of the reference pictures that come from the earlier steps. Sketches and mixed pictures made
    for one drawing (in the keyframes' own folder) are left out: they are made anew each time."""
    of = {int(r.get("image") or 0): r for r in roles or []}
    out = []
    for n, p in enumerate(refs, 1):
        rel = _rel(pd, p)
        if not rel or re.search(r"(?:^|/)(?:keyframes|previs|_crowd|layouts?)/", rel) or not (_root(pd) / rel).is_file():
            continue
        r = of.get(n) or {}
        out.append({"file": rel, "mark": mark(_root(pd) / rel), "what": " ".join(x for x in (str(r.get("name") or ""), f"({r['view']})" if r.get("view") else "") if x)})
    return out


# ---------------------------------------------------------------- the record of a clip
def record_of(f: Path) -> dict[str, Any]:
    try:
        d = json.loads(f.with_suffix(".render.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write(f: Path, d: dict[str, Any]) -> None:
    to = f.with_suffix(".render.json")
    part = to.with_name(to.name + ".part")
    try:
        part.write_text(json.dumps(d, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(part, to)
    except OSError as e:
        log.warning("could not record what %s was made from: %s", f.name, e)


def clip_made(pd: Path, sid: str, res: dict[str, Any]) -> None:
    """After Step 19 made a clip. res: the answer of its render."""
    f, key = _at(pd, "videos", f"{sid}.mp4"), _at(pd, "keyframes", f"{sid}.png")
    if not f.is_file():
        return
    text = res.get("source") == "text"
    used = [] if text else [key, *([key.with_name(f"{sid}.end.png")] if res.get("end_frame_used") else [])]
    _write(f, {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "engine": res.get("engine") or res.get("model") or "", "model": res.get("model_used") or res.get("engine") or res.get("model") or "",
               "seed": res.get("seed_used"), "prompt": res.get("motion_prompt_used") or res.get("prompt") or "", "avoid": res.get("negative_motion_prompt_used") or "",
               "cfg": res.get("motion_cfg"), "seconds": res.get("duration"), "from": "words only" if text else "keyframe",
               "sources": [{"file": _rel(pd, p), "mark": mark(p), "what": "the end keyframe" if n else "the keyframe"} for n, p in enumerate(used) if p.is_file()]})


def lip_synced(pd: Path, sids: list[str], shots: dict[str, Any] | None, engine: str) -> None:
    """The clip's record stays, and says that its mouth was moved."""
    for sid in sids:
        f = _at(pd, "videos", f"{sid}.mp4")
        if f.is_file():
            _write(f, {**record_of(f), "lipsync": {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "engine": str(((shots or {}).get(sid) or {}).get("engine") or engine)}})


def words(f: Path) -> list[dict[str, str]]:
    """The record of a picture or clip for the page: [{"label", "text"}]."""
    d = record_of(f)
    if not d:
        return []
    lip, kept = d.get("lipsync") or {}, [str(s.get("what") or Path(str(s.get("file"))).stem) for s in d.get("sources") or []]
    if "sources" not in d:                                  # an older record: the files' names
        kept = [str(r.get("name") or "") + (f" ({r['view']})" if r.get("view") else "") for r in d.get("roles") or [] if r.get("name")] or [Path(str(x)).stem for x in d.get("references") or []]
    rows = (("Model", d.get("model")), ("Seed", d.get("seed") if d.get("seed") != -1 else "not kept (drawn before Studio noted it)"), ("Made", d.get("at")), ("Made from", ", ".join(kept) or ("words only" if d.get("from") == "words only" else "")),
            ("Lip-sync", f"{lip.get('engine')}, {lip.get('at')}" if lip else ""), ("Prompt sent", d.get("sent_prompt") or d.get("prompt")))
    return [{"label": k, "text": str(v)} for k, v in rows if v not in (None, "")]


# ---------------------------------------------------------------- what is out of date
def _changed(pd: Path, made: Path, d: dict[str, Any]) -> list[str]:
    """The sources of this picture or clip that are another file now: "Red Kite (props/red_kite.png)"."""
    kept, out = d.get("kept") or {}, []
    old = d.get("sources")
    if old is None:                                                # a record of before the fingerprints
        try:
            at = time.mktime(time.strptime(str(d.get("at")), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            return []
        at = max(at, made.stat().st_mtime)                          # a film that was copied: every file is new, none was made again
        by = [{**s, "at": at} for s in sources(pd, d.get("references") or [], d.get("roles"))]
    else:
        by = [s for s in old if isinstance(s, dict)]
    for s in by:
        f = _root(pd) / str(s.get("file") or "")
        now = mark(f)
        if now == kept.get(s.get("file"), "-"):                     # you kept it as it is
            continue
        if (f.stat().st_mtime > s["at"] + 2) if "at" in s and now else now != s.get("mark"):
            out.append(f"{s.get('what') or f.stem} {'was made again' if now else 'is not there any more'}")
    return out


def _shot_locks(pd: Path) -> set[str]:
    try:
        d = json.loads(_at(pd, "keyframes_v2.json").read_text(encoding="utf-8"))
        return {str(x) for x in d.get("locked") or []}
    except (OSError, ValueError, AttributeError):
        return set()


def out_of_date(pd: Path) -> list[dict[str, Any]]:
    """[{"id", "shot", "step", "why", "no": why it cannot be chosen, "file"}], shot by shot, the keyframe before its clip."""
    out: list[dict[str, Any]] = []
    keys, clips = ({f.stem: f for f in _at(pd, d).glob(g) if "." not in f.stem and not f.stem.startswith("_")} for d, g in (("keyframes", "*.png"), ("videos", "*.mp4")))
    held, locked = _shot_locks(pd), {s: step_lock.is_locked(pd, s) for s in (18, 19)}
    for sid in sorted({*keys, *clips}):
        why = _changed(pd, keys[sid], record_of(keys[sid])) if sid in keys else []
        mine = sid in keys and item_edits.is_own(pd, f"keyframe:{sid}", keys[sid])
        if why:
            out.append({"id": f"keyframe:{sid}", "shot": sid, "step": 18, "why": why, "file": keys[sid],
                        "no": "yours" if mine else "locked" if locked[18] or sid in held else ""})
        if sid not in clips:
            continue
        f, d = clips[sid], record_of(clips[sid])
        if d:
            behind = _changed(pd, f, d)
        else:                                                      # a clip of before this record: is its keyframe newer? A lip-sync keeps the first clip's time
            first = _at(pd, "videos", "pre_lipsync", f.name)
            made = min(p.stat().st_mtime for p in (f, first) if p.is_file())
            behind = ["the keyframe was made again"] if sid in keys and keys[sid].stat().st_mtime > made + 2 else []
        if d.get("from") != "words only" and not behind and why and not (d.get("kept") or {}):
            behind = ["its keyframe is out of date"]
        if behind:
            out.append({"id": f"clip:{sid}", "shot": sid, "step": 19, "why": behind, "file": f,
                        "no": "yours" if item_edits.is_own(pd, f"clip:{sid}", f) else "locked" if locked[19] else ""})
    return out


def keep(pd: Path, ids: list[str]) -> None:
    """The user is content with these: their sources as they are now count as the ones they were made from."""
    for x in out_of_date(pd):
        if x["id"] in ids:
            d = record_of(x["file"])
            if not d:
                key = _at(pd, "keyframes", f"{x['shot']}.png")
                d = {"sources": [{"file": _rel(pd, key), "mark": "", "what": "the keyframe"}]}
            old = d["sources"] if d.get("sources") is not None else sources(pd, d.get("references") or [], d.get("roles"))
            _write(x["file"], {**d, "kept": {str(s["file"]): mark(_root(pd) / str(s["file"])) for s in old} or {"-": "-"}})


def redraw(slug: str, pd: Path, ids: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    """The chosen ones, one after the other: keyframes first, then clips, then the lip-sync of the clips that had one."""
    from . import autopilot_run, film_items
    spoke = [i for i in ids if i.startswith("clip:") and (_at(pd, "videos", "pre_lipsync", f"{i[5:]}.mp4")).is_file()]
    todo = [(18, i) for i in ids if i.startswith("keyframe:")] + [(19, i) for i in ids if i.startswith("clip:")] + [(20, f"lips:{i[5:]}") for i in spoke]
    made, failed = [], []
    for n, (step, ident) in enumerate(todo, 1):
        render_jobs.check_cancelled()
        with autopilot_run._logged(slug):
            step_reports.add_log(pd, f"By you: {n} of {len(todo)}, made again because its source changed: {ident.partition(':')[2]}", str(step), "info")
        try:
            film_items._try(slug, pd, step, ident, cfg)
            made.append(ident)
        except render_jobs.Cancelled:
            raise
        except Exception as e:  # noqa: BLE001 - the others are still made; this one is told
            log.warning("%s was not made again: %s", ident, e)
            failed.append({"id": ident, "why": str(e) or type(e).__name__})
    wrong = [p for k in ("18", "19", "20") for p in (step_reports.load(pd).get(k) or {}).get("not_made") or [] if p.get("id") in made]
    return {"status": "ok", "made": made, "failed": failed, "wrong": [{"id": p["id"], "why": p["text"]} for p in wrong]}


# ---------------------------------------------------------------- the page
def view(slug: str, pd: Path) -> dict[str, Any]:
    from . import autopilot_run, film_items
    items = []
    for x in out_of_date(pd):
        pic = _at(pd, "keyframes", f"{x['shot']}.png")
        items.append({**{k: x[k] for k in ("id", "shot", "step", "why", "no")}, "picture": film_items._url(slug, pd, pic) if pic.is_file() else ""})
    return {"items": items, "running": bool(autopilot_run.current_job(slug))}


@route("GET", "/api/v2_made_from")
def _get(r: Request) -> dict[str, Any]:
    from . import film_run
    slug = r.q("project", "").strip()
    return view(slug, film_run._pd(slug))


@route("POST", "/api/v2_made_from")
def _post(r: Request) -> dict[str, Any]:
    from . import autopilot_run, film_run
    slug, action = str(r.body.get("project") or "").strip(), str(r.body.get("action") or "")
    pd = film_run._pd(slug)
    if action not in ("redraw", "keep"):
        raise PlanError("action: redraw or keep")
    if autopilot_run.current_job(slug):
        raise PlanError("the film is being made now: pause it first")
    known = {x["id"]: x for x in out_of_date(pd)}
    asked = r.body.get("ids")
    ids = [i for i in dict.fromkeys(asked if isinstance(asked, list) else []) if isinstance(i, str) and i in known]
    if not ids:
        raise PlanError("choose at least one from the list")
    if action == "keep":
        keep(pd, ids)
        return view(slug, pd)
    for i in ids:
        if known[i]["no"]:
            raise PlanError(f"{i.partition(':')[2]} is {known[i]['no']}: it is not made again")
    cfg = autopilot_run.load_settings(slug)
    return autopilot_run.start_job(slug, lambda: redraw(slug, pd, ids, cfg))
