"""Step 12: the prompt of every picture on the page.

GET /api/v2_turnaround_prompts?project=&engine=
    {characters: {<name>: {<outfit id>: {<picture>: {used: {text, model, when}|null, next: {text}|null, note}}}}}

<picture> is front, three_quarter, profile, back, canvas (all views in one picture), expressions or sheet (the 3-panel
sheet). `used` is what the picture on the page was drawn with, kept in <project>/turnaround_prompts.json when it is
drawn (an older picture: its saved prompt file). `next` is what the button would send now: the drawing routes work it
out themselves with prompt_only, so the page never shows another text than the one sent."""
from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from . import step_files, step_numbers
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("turnaround_prompts")
FILE = "turnaround_prompts.json"
VIEWS = ("front", "three_quarter", "profile", "back_three_quarter", "back", "back_three_quarter_left", "profile_left",
         "three_quarter_left")   # the 360-degree ring (turnaround_sheet.RING_VIEWS)
_LOCK = threading.Lock()


def as_text(prompts: list[dict[str, str]]) -> str:
    """The prompts of one picture as one text: each with its label (a sheet has three) and its negative prompt."""
    out = []
    for p in prompts:
        head = f"{p['label']}:\n" if p.get("label") else ""
        neg = f"\n\nNegative: {p['negative']}" if p.get("negative") else ""
        out.append(f"{head}{p.get('prompt') or ''}{neg}")
    return "\n\n".join(out)


def _load(pd: Path) -> dict[str, Any]:
    try:
        data = json.loads((pd / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _change(pd: Path, name: str, entry: dict[str, str] | None) -> None:
    """Set or remove one picture's entry. A failure is logged: it never loses the picture that was just drawn."""
    try:
        with _LOCK:
            data = _load(pd)
            if entry is None:
                if data.pop(name, None) is None:
                    return
            else:
                data[name] = entry
            tmp = pd / (FILE + ".tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(pd / FILE)
    except OSError as e:
        log.warning("could not keep the prompt of %s: %s", name, e)


def keep(pd: Path, picture: Path, prompts: list[dict[str, str]], model: str = "") -> None:
    _change(pd, picture.name, {"text": as_text(prompts), "model": str(model or ""),
                               "when": dt.datetime.now().strftime("%Y-%m-%d %H:%M")})


def forget(pd: Path, picture: Path) -> None:
    """The picture was deleted, or replaced by an uploaded one: no prompt drew it."""
    _change(pd, picture.name, None)


def _saved_file(pd: Path, name: str, view: str, outfit_id: str) -> dict[str, str] | None:
    """The prompt file of a picture drawn before this list existed."""
    words = view.replace("_", " ") + ("" if outfit_id == "default" else f" {outfit_id}")
    stem = step_files.file_stem(f"{step_files.file_stem(f'{name} {words}', '')} - turnaround render prompt")
    path = step_files.folder(pd, step_numbers.TURNAROUNDS, "prompts") / f"{stem}.txt"
    try:
        text = path.read_text(encoding="utf-8").strip()
        when = dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return None
    return {"text": text, "model": "", "when": when, "saved_file": "1"} if text else None


def _next(call: Any, body: dict[str, Any]) -> tuple[dict[str, str] | None, str]:
    try:
        res = call(Request(query={}, body={**body, "prompt_only": True}))
        return {"text": as_text(res.get("prompts") or [])}, ""
    except PlanError as e:                       # "Generate the Front View first"
        return None, str(e)
    except Exception as e:                       # one character's odd data must not hide every other prompt
        log.warning("Step 12 prompt of %s (%s): %s", body.get("character"), body.get("view") or "sheet", e)
        return None, f"The prompt could not be worked out: {e}"


@route("GET", "/api/v2_turnaround_prompts")
def _v2_turnaround_prompts(r: Request):
    from . import routes_get, routes_post

    slug = str(r.q("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = routes_post.pdir(slug, "book")
    page = routes_get._v2_turnarounds(Request(query={"project": [slug]}, body={}))
    kept = _load(pd)
    out: dict[str, Any] = {}
    for c in page["characters"]:
        for of in c["outfits"]:
            body = {"project": slug, "character": c["name"], "outfit_id": of["id"], "desc": c["desc"],
                    "wardrobe": of.get("wardrobe") or "", "look": page["look"], "engine": str(r.q("engine") or "auto")}
            rows: dict[str, Any] = {}
            for key in (*VIEWS, "canvas", "expressions", "sheet"):
                info = (of["views"] if key in VIEWS else of).get(key) or {}
                used = None
                if info.get("has_image"):
                    used = kept.get(Path(unquote(urlparse(str(info.get("image_url"))).path)).name)
                    if used is None and key in VIEWS:
                        used = _saved_file(pd, c["name"], key, of["id"])
                call = {"canvas": routes_post._v2_turnaround_views, "expressions": routes_post._v2_expression_sheet,
                        "sheet": routes_post._v2_turnaround_sheet}.get(key, routes_post._v2_turnaround_render)
                nxt, note = _next(call, {**body, "view": key} if key in VIEWS else body)
                rows[key] = {"used": used, "next": nxt, "note": note}
            out.setdefault(c["name"], {})[of["id"]] = rows
    return {"characters": out}
