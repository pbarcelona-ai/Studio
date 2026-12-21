"""Single Prompts: a prompt set is a small project of its own, kept in projects/prompts/<set>/.

GET  /api/prompt_sets                     {sets: [{set, saved, prompts}]}   every prompt set folder, newest saved first
GET  /api/prompt_set?set=                  {set, saved, data}                what Save Prompt Set kept (data = {} when nothing yet)
POST /api/prompt_set_save {set, data, uploads?: [data-URL]}   keep the tab's work: prompts, negative prompt, idea, references,
                                           visual style, aspect ratio, video length, seed. Uploaded pictures are written to
                                           <set>/refs/ and kept as references of the set. Also writes <set>/prompts.txt.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import layout
from bookkit import SLUG_RE

from .api import Request, route
from .common import PlanError
import studio_paths  # noqa: E402  (the projects and books folders the user chose)

META = "single_prompt_set.json"
_TEXT_KEYS = ("prompts", "negative", "idea", "style_id", "aspect_ratio")
_MAX_TEXT = 200_000


def _set_name(raw: Any) -> str:
    """The folder name the tab uses: lowercase letters, digits and underscores, 2-40 long."""
    s = "".join(c if (c.isalnum() or c == "_") else "_" for c in str(raw or "").strip().lower()).strip("_")
    if not (2 <= len(s) <= 40) or not SLUG_RE.match(s):
        raise PlanError("Name the prompt set: 2-40 lowercase letters, digits or underscores.")
    return s


def _set_dir(name: str) -> Path:
    return layout.PROMPTS / name


def _studio_root() -> Path:
    return layout.PROMPTS.parent.parent          # projects/prompts -> the Studio folder (where ref paths start)


def _clean(data: Any) -> dict[str, Any]:
    """Only the fields the tab saves, as plain text and numbers."""
    data = data if isinstance(data, dict) else {}
    out: dict[str, Any] = {}
    for k in _TEXT_KEYS:
        out[k] = str(data.get(k) or "")[:_MAX_TEXT]
    try:
        out["duration"] = max(2, min(12, int(data.get("duration") or 4)))
    except (TypeError, ValueError):
        out["duration"] = 4
    seed = str(data.get("seed") or "").strip()
    out["seed"] = seed if seed.isdigit() else ""
    refs = data.get("refs") if isinstance(data.get("refs"), list) else []
    out["refs"] = []
    root = _studio_root().resolve()
    for r in refs[:24]:
        rel = str((r or {}).get("rel_path") if isinstance(r, dict) else r or "").strip().lstrip("/")
        if not rel:
            continue
        p = studio_paths.from_rel(rel).resolve()
        if studio_paths.PROJECTS.resolve() not in p.parents or not p.is_file():
            continue                                    # only pictures inside projects/ that exist
        label = str((r.get("label") if isinstance(r, dict) else "") or p.name)[:120]
        out["refs"].append({"rel_path": p.relative_to(root).as_posix(), "label": label})
    return out


def _with_urls(name: str, data: dict[str, Any]) -> dict[str, Any]:
    """Each reference also gets the /file/ URL the page shows it with."""
    refs = []
    for r in data.get("refs") or []:
        rel = str(r.get("rel_path") or "")
        parts = rel.split("/")
        url = ""
        if len(parts) > 3 and parts[0] == "projects" and parts[1] in ("prompts", "books"):
            url = f"/file/{parts[2]}/{'/'.join(parts[3:])}"
        elif len(parts) > 2 and parts[0] == "projects":
            url = f"/file/{parts[1]}/{'/'.join(parts[2:])}"
        refs.append({**r, "url": url})
    return {**data, "refs": refs}


@route("GET", "/api/prompt_sets")
def _prompt_sets(r: Request):
    out = []
    base = layout.PROMPTS
    if base.is_dir():
        for d in base.iterdir():
            if not d.is_dir() or not SLUG_RE.match(d.name):
                continue
            meta = d / META
            saved, n = "", 0
            if meta.is_file():
                try:
                    j = json.loads(meta.read_text(encoding="utf-8"))
                    saved = str(j.get("saved") or "")
                    n = len([x for x in str((j.get("data") or {}).get("prompts") or "").splitlines() if x.strip()])
                except (OSError, ValueError):
                    pass
            out.append({"set": d.name, "saved": saved, "prompts": n})
    out.sort(key=lambda x: (x["saved"], x["set"]), reverse=True)
    return {"sets": out}


@route("GET", "/api/prompt_set")
def _prompt_set(r: Request):
    name = _set_name(r.q("set"))
    meta = _set_dir(name) / META
    if not meta.is_file():
        return {"set": name, "saved": "", "data": {}, "exists": _set_dir(name).is_dir()}
    try:
        j = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PlanError(f"{name}: the saved prompt set could not be read ({e})") from e
    return {"set": name, "saved": str(j.get("saved") or ""), "data": _with_urls(name, _clean(j.get("data"))), "exists": True}


@route("POST", "/api/prompt_set_save")
def _prompt_set_save(r: Request):
    from . import upload_validation

    name = _set_name(r.body.get("set"))
    d = _set_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "promptset.json").exists():            # the marker Run batch / the ticked-model run look for
        (d / "promptset.json").write_text(json.dumps({"type": "prompts"}), encoding="utf-8")
    raw = r.body.get("data") if isinstance(r.body.get("data"), dict) else {}
    refs = list(raw.get("refs") or []) if isinstance(raw.get("refs"), list) else []
    # Uploaded pictures (data URLs) become files of the set, so they come back with it.
    uploads = r.body.get("uploads") if isinstance(r.body.get("uploads"), list) else []
    if uploads:
        (d / "refs").mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for i, up in enumerate(uploads[:12]):
        src = up.get("data") if isinstance(up, dict) else up
        label = (up.get("label") if isinstance(up, dict) else "") or f"upload {i + 1}"
        blob, ext = upload_validation.decode_verified_base64(str(src or ""), kind="image", min_bytes=64)
        f = d / "refs" / f"saved_{stamp}_{i}{ext if ext.startswith('.') else '.' + ext}"
        f.write_bytes(blob)
        refs.append({"rel_path": f.resolve().relative_to(_studio_root().resolve()).as_posix(), "label": str(label)[:120]})
    data = _clean({**raw, "refs": refs})
    saved = time.strftime("%Y-%m-%d %H:%M:%S")
    tmp = d / (META + ".tmp")
    tmp.write_text(json.dumps({"set": name, "saved": saved, "data": data}, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, d / META)
    lines = [x.strip() for x in data["prompts"].splitlines() if x.strip()]
    (d / "prompts.txt").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return {"set": name, "saved": saved, "data": _with_urls(name, data), "folder": f"projects/prompts/{name}/"}
