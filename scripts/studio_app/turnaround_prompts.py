"""Step 12: the prompt of every picture on the page.

GET /api/v2_turnaround_prompts?project=&engine=
    {characters: {<name>: {<outfit id>: {<picture>: {used: {text, model, when}|null, next: {text}|null, note}}}}}

<picture> is front, three_quarter, profile, back, canvas (all views in one picture), expressions or sheet (the 3-panel
sheet). `used` is what the picture on the page was drawn with, kept in <project>/turnaround_prompts.json when it is
drawn (an older picture: its saved prompt file). `next` is what the button would send now: the drawing routes work it
out themselves with prompt_only, so the page never shows another text than the one sent. `editable`: the picture is
drawn from one prompt, which the user may type (`hand`: the one typed is in use).

POST /api/v2_turnaround_prompt_save {project, character, outfit_id, picture, text}
    Keep a typed prompt for one picture (under "_hand" in the same file); the drawing routes send it as it is, its
    "Negative:" paragraph as the negative prompt. An empty text goes back to the prompt Studio works out."""
from __future__ import annotations

import datetime as dt
import json
import re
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
HAND = "_hand"                      # the prompts typed on Step 12: {"<name>|<outfit>|<picture>": {text, when}}
EDITABLE = (*VIEWS, "canvas", "expressions")   # the sheet is three prompts, one per panel: shown, not typed
_NEG = re.compile(r"\n\s*Negative:[ \t]*", re.I)
_TURN = re.compile(r"^Turned from the .*?\(Angles app\):\s*Rotate the camera 45 degrees to the (?:left|right)\.\s*",
                   re.I | re.M)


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


def _outfit(raw: Any) -> str:
    """The outfit id as the drawing routes clean it ("Outfit2" -> "outfit2", none -> "default")."""
    return "".join(c for c in str(raw or "").strip().lower() if c.isalnum() or c in "_-") or "default"


def _hand_key(name: str, outfit: Any, picture: str) -> str:
    return f"{str(name).strip().lower()}|{_outfit(outfit)}|{picture}"


def hand(pd: Path, name: str, outfit: Any, picture: str) -> dict[str, str] | None:
    """The prompt typed for this picture: {prompt, negative} (its "Negative:" paragraph split off), or None."""
    row = (_load(pd).get(HAND) or {}).get(_hand_key(name, outfit, picture))
    text = str((row or {}).get("text") or "").strip() if isinstance(row, dict) else ""
    if not text:
        return None
    parts = _NEG.split(text, maxsplit=1)
    return {"prompt": parts[0].strip(), "negative": parts[1].strip() if len(parts) > 1 else ""}


def ring_details(text: str) -> str:
    """A turned view's typed prompt without its "Turned from the ... (Angles app): Rotate the camera ..." heads: the
    words the Angles app gets with its camera move (the move itself is fixed by the view)."""
    lines = [ln.strip() for ln in _TURN.sub("", str(text or "")).splitlines() if ln.strip()]
    return " ".join(dict.fromkeys(lines))         # a back turned twice repeats the same words on each line


def split_turn(text: str) -> tuple[str, str]:
    """A turned view's prompt as (camera moves, words): the moves are fixed by the view and shown above the box, the
    box holds only the words, so a typed text reads back as typed (with the moves in it, it looked unsaved).
    ("", text) when the text is not a turn."""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    heads = [m.group(0).strip() for ln in lines if (m := _TURN.match(ln))]
    if not lines or len(heads) != len(lines):
        return "", text
    return "\n".join(heads), ring_details(text)


def set_hand(pd: Path, name: str, outfit: Any, picture: str, text: str) -> None:
    with _LOCK:
        data = _load(pd)
        rows = data.get(HAND) if isinstance(data.get(HAND), dict) else {}
        key = _hand_key(name, outfit, picture)
        if text:
            rows[key] = {"text": text, "when": dt.datetime.now().strftime("%Y-%m-%d %H:%M")}
        else:
            rows.pop(key, None)
        if rows:
            data[HAND] = rows
        else:
            data.pop(HAND, None)
        tmp = pd / (FILE + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(pd / FILE)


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


def _next(call: Any, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    try:
        res = call(Request(query={}, body={**body, "prompt_only": True}))
        prompts = res.get("prompts") or []
        head, words = split_turn(as_text(prompts))
        return {"text": words, "head": head, "count": len(prompts)}, ""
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
    typed = kept.get(HAND) if isinstance(kept.get(HAND), dict) else {}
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
                # one prompt that draws something (a mirrored view or a sheet built from the views draws nothing)
                editable = (key in EDITABLE and nxt is not None and nxt.pop("count", 0) == 1
                            and not nxt["text"].rstrip().endswith("nothing is drawn."))
                rows[key] = {"used": used, "next": nxt, "note": note, "editable": editable,
                             "hand": _hand_key(c["name"], of["id"], key) in typed}
            out.setdefault(c["name"], {})[of["id"]] = rows
    return {"characters": out}


@route("POST", "/api/v2_turnaround_prompt_save")
def _v2_turnaround_prompt_save(r: Request):
    from . import routes_post

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("character") or "").strip()
    picture = str(r.body.get("picture") or "").strip()
    if not slug or not name:
        raise PlanError("project and character are required")
    if picture not in EDITABLE:
        raise PlanError(f"the prompt of {picture or 'this picture'} cannot be typed: it is built from several prompts")
    text = str(r.body.get("text") or "").replace("\r\n", "\n").strip()[:8000]
    if text and not hand_text_ok(text):
        raise PlanError("the prompt is only a Negative line: write what to draw above it")
    pd = routes_post.pdir(slug, "book")
    set_hand(pd, name, r.body.get("outfit_id"), picture, text)
    log.info("Step 12 prompt of %s (%s, %s) %s", name, _outfit(r.body.get("outfit_id")), picture,
             "typed by hand" if text else "back to automatic")
    return {"status": "ok", "character": name, "picture": picture, "hand": bool(text)}


def hand_text_ok(text: str) -> bool:
    """A typed prompt says what to draw: not empty once its Negative paragraph is taken off."""
    return bool(_NEG.split("\n" + text, maxsplit=1)[0].strip())
