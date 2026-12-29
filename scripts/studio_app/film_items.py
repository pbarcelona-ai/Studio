"""One item of a step in the pop-up of Make Full Film (web/static/js/film_items.js): what was expected and received, its
tries, every field it is made from, and what the user decides.

GET  /api/v2_film_item?project&step[&id]   {"step", "title", "state", "label", "locked", "items": [{id, title, problem}], "item": {...} | None}
POST /api/v2_film_item {project, step, id, action, values?, note?, n?, reason?, data?, name?}
     save     the changed fields, as the user's own: later audits and redos leave them (item_edits.py)
     try      save, then make this item again (a job; it does not count towards the two redos)
     use      take an earlier try back; it is then accepted
     upload   the user's own picture or recording in its place; it is then accepted
     reference  the user's own picture to draw a prop or a set from
     accept   this item is good enough, until it changes
     leave    the film goes on without it (a prop, a clip, the music, the effects)
     ready    before Continue: save; an item whose text changed after it was made is set aside, so the run makes it again;
              the step is checked again. Says which finished steps the change reaches.

Items are named as in the checks (film_checks.py, film_qa.py): "keyframe:S001-02". Every change goes through the route the
step's own page uses, so its locks and its log hold here too.
"""
from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import film_settings
import step_layout
import step_lock
import step_reports

from . import attention, autopilot_run, film_checks, film_run, item_edits, made_from, render_jobs, step_numbers
from .api import Request, dispatch, route
from .common import PlanError
from .log import get_logger

log = get_logger("film_items")
S = step_numbers
KINDS = {"10": "prop", "12": "view", "13": "set", "16": "line", "17": "score", "17fx": "foley", "18": "keyframe", "19": "clip", "20": "lips"}
LEAVE = {"prop": "The film is made without its picture, and it is not listed again.",
         "clip": "The film holds the shot's keyframe still for its length.",
         "score": "The film plays without music.", "foley": "The film plays without sound effects."}
_AUDIO = ("line", "score", "foley")
LIP_SIDES = (("", "Studio looks for the speaker"), ("left", "On the left"), ("center", "In the middle"), ("right", "On the right"), ("full", "The largest face in the picture"),
             ("none", "Do not lip-sync this shot"))


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    from urllib.parse import parse_qs, urlsplit
    u = urlsplit(path)
    code, out = dispatch(method, u.path, Request(query=parse_qs(u.query), body=body or {}))
    if code >= 400 or (isinstance(out, dict) and out.get("error")):
        raise PlanError(str((out or {}).get("error") or f"{u.path} failed"))
    return out


def _root(pd: Path) -> Path:
    return Path(os.fspath(pd))


# ---------------------------------------------------------------- the items of a step
def _found(slug: str, pd: Path, key: str) -> list[dict[str, Any]]:
    """Every item the step makes: {"id", "title", "rel": its file without the step folder, and what its fields are read from}."""
    q, kind = f"project={slug}", KINDS.get(key, "")
    if kind == "prop":
        from . import props_backdrops
        return [{"id": f"prop:{i['name']}", "title": i["name"], "raw": i,
                 "rel": f"assets/props/{props_backdrops.safe_item_slug(str(i.get('id') or i['name']))}.png"}
                for i in _call("GET", f"/api/v2_props_backdrops?{q}").get("items") or [] if isinstance(i, dict) and i.get("name")]
    if kind == "view":
        d, out = _call("GET", f"/api/v2_turnarounds?{q}"), []
        for c in d.get("characters") or []:
            safe = "".join(x if x.isalnum() else "_" for x in str(c["name"]).lower()).strip("_") or "char"
            for n, o in enumerate(c.get("outfits") or []):
                oid = str(o.get("id") or "default")
                for vk, label in (*autopilot_run.TURN_VIEWS, ("sheet", "3-Panel Pro Sheet")):
                    title = f"{c['name']}: {label}" + (f" ({o['scenes']})" if len(c["outfits"]) > 1 and o.get("scenes") else "")
                    out.append({"id": f"view:{c['name']}/{oid}/{vk}", "title": title, "raw": {"c": c, "o": o, "n": n, "view": vk, "look": d.get("look") or ""},
                                "rel": f"assets/turnarounds/{safe}_{'' if oid == 'default' else oid + '_'}{vk}.png"})
        return out
    if kind == "set":
        from .routes_post import _safe_set_slug
        book = _call("GET", f"/api/continuity_book?{q}").get("book") or {}
        hidden = {str(x).lower() for x in _call("GET", f"/api/v2_sets_hidden?{q}").get("deleted") or []}
        out, seen = [], set()
        for loc in book.get("locations") or []:
            raw = loc if isinstance(loc, dict) else {"name": loc}
            name = str(raw.get("name") or "").strip()
            if name and name.lower() not in seen | hidden:
                seen.add(name.lower())
                out.append({"id": f"set:{name}", "title": name, "raw": raw, "rel": f"assets/sets/{_safe_set_slug(name)}.png"})
        return out
    if kind == "line":
        d = _call("GET", f"/api/v2_dialogue?{q}")
        return [{"id": f"line:{ln['id']}", "title": f"{ln['id']} {ln.get('character')}", "raw": {**ln, "engine": d.get("engine"), "dialect": d.get("dialect")},
                 "rel": f"audio/dialogue/{''.join(c for c in str(ln['id']) if c.isalnum() or c in '-_')}.wav"} for ln in d.get("lines") or []]
    if kind in ("keyframe", "clip"):
        d = _call("GET", f"/api/v2_keyframes?{q}")
        shots = [s for s in film_checks.shots_of(d) if s.get("id")]
        if kind == "clip":
            shots = [s for s in shots if film_checks.drawn(s) or s.get("has_video")]
        return [{"id": f"{kind}:{s['id']}", "title": str(s["id"]), "raw": {**s, "choices": d.get("model_choices") or {}},
                 "rel": f"keyframes/{s['id']}.png" if kind == "keyframe" else f"videos/{s['id']}.mp4"} for s in shots]
    if kind == "lips":
        from . import routes_post
        at = step_layout.project_path(pd)
        return [{"id": f"lips:{p['shot_id']}", "title": f"{p['shot_id']} {p.get('speaker') or ''}".strip(), "raw": p, "rel": f"videos/{p['shot_id']}.mp4"}
                for p in routes_post._speaking_shot_pairs(at)]
    if kind:
        name = {"score": "Music", "foley": "Sound effects"}[kind]
        return [{"id": kind, "title": name, "raw": _call("GET", f"/api/v2_sound_design?{q}"), "rel": f"audio/{kind}/{kind}_master.wav"}]
    return []


def _items(slug: str, pd: Path, step: int) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """(the step's items with their open findings first, {item id: item}). A finding on nothing listed is an item with no fields."""
    steps, out, rest = step_reports.load(pd), [], []
    known: dict[str, dict[str, Any]] = {}
    for key in step_reports.keys_of(step):
        rec = steps.get(key) or {}
        ok = step_reports.accepted(pd, rec)
        found = _found(slug, pd, key)
        for it in found:
            known[it["id"]] = {**it, "key": key, "problems": []}
        for p in rec.get("not_made") or []:
            own = _own(p["id"], found)
            it = known.setdefault(own or p["id"], {"id": p["id"], "title": p["text"].split(":")[0], "rel": "", "raw": {}, "key": key, "problems": []})
            it["problems"].append({**p, "accepted": p["id"] in ok})
    for it in known.values():
        bad = any(not p["accepted"] for p in it["problems"])
        (out if bad else rest).append({"id": it["id"], "title": it["title"], "problem": bad})
    return out + rest, known


def _own(ident: str, found: list[dict[str, Any]]) -> str:
    """The item a finding is about: "clip:S001-02:old" is the clip S001-02, "views:Tommy/pj" Tommy's first missing view."""
    ids = [i["id"] for i in found]
    if ident in ids:
        return ident
    kind, _, name = ident.partition(":")
    if kind == "clip":
        return next((i for i in ids if ident.startswith(i + ":")), "")
    if kind == "views":
        return next((i for i in ids if i.startswith(f"view:{name}/") or i.startswith(f"view:{name.split(':')[0]}/")), "")
    return kind if kind in ("score", "foley") and kind in ids else ""


def files_of(pd: Path, key: str, ids: set[str]) -> dict[str, str]:
    """{finding id: the file of its item}, for the findings of a step that are about one."""
    slug = _root(pd).name
    try:
        found = _found(slug, pd, key)
    except PlanError as e:                                          # accepted by its name alone, as before
        log.warning("the items of step %s: %s", key, e)
        return {}
    rel = {i["id"]: i["rel"] for i in found}
    return {i: rel[own] for i in ids if (own := _own(i, found))}


def file_of(pd: Path, it: dict[str, Any]) -> Path | None:
    return step_layout.project_path(pd) / it["rel"] if it.get("rel") else None


# ---------------------------------------------------------------- the fields
def _field(name: str, label: str, value: Any, kind: str = "text", **more: Any) -> dict[str, Any]:
    return {"name": name, "label": label, "value": str(value if value is not None else ""), "kind": kind, **more}


_AVOID_HINT = "Some fast models do not read this. To be sure, also say in the text what should be there."


def _picture_models(slug: str, pd: Path, step: int) -> list[dict[str, str]]:
    from .routes_get import _kf_model_choices, _read_step_models
    now = _read_step_models(pd).get(str(step)) or "auto"
    return [{"id": "", "label": f"The step's model ({now})"}] + [
        {"id": m["id"], "label": m["label"] + ("" if m.get("ready") else " (not installed)")} for m in _kf_model_choices(pd)["draw"]]


def _voices(engine: str, now: str) -> tuple[str, list[dict[str, str]]]:
    from bookkit import KOKORO_VOICES

    from . import clip_audio_routes, engines
    field, names = {"gemini-tts": ("gemini_voice", {v: v for v in clip_audio_routes.GEMINI_VOICES}),
                    "qwen3_tts": ("qwen_voice", dict(engines.QWEN_VOICES))}.get(engine, ("kokoro_voice", {v: clip_audio_routes._kokoro_label(v) for v in KOKORO_VOICES}))
    if now and now not in names:
        names = {now: now, **names}
    return field, [{"id": k, "label": v} for k, v in names.items()]


def fields(slug: str, pd: Path, it: dict[str, Any]) -> list[dict[str, Any]]:
    """Every field that goes into the item, as it is now."""
    kind, raw = it["id"].partition(":")[0], it["raw"]
    mine = (item_edits.load(pd).get(it["id"]) or {}).get("values") or {}

    def own(name: str) -> str:
        return str(mine.get(name) or "")
    if not raw:
        return []
    if kind in ("prop", "view", "set"):
        step = {"prop": S.PROPS, "view": S.TURNAROUNDS, "set": S.SETS}[kind]
        tail = [_field("avoid", "Avoid", own("avoid"), "area", hint=_AVOID_HINT),
                _field("model", "Model", own("model"), "select", options=_picture_models(slug, pd, step))]
        if kind in ("prop", "set") and _reference(slug, pd, it):
            tail.append(_field("use_ref", "Your reference picture", own("use_ref"), "select", options=[
                {"id": "", "label": "Redraw it in the film's style" + (" (the prompt is not used)" if kind == "prop" else "")}, {"id": "no", "label": "Do not use it"}]))
        if kind == "prop":
            return [_field("name", "Name", raw["name"], hint="A shot whose text uses the old name keeps it: change it there too (Step 14)."),
                    _field("prompt", "Prompt", raw.get("prompt"), "area"), *tail]
        if kind == "set":
            return [_field("description", "Description", own("description") or raw.get("description") or raw.get("token"), "area"),
                    _field("lighting", "Light", own("lighting") or raw.get("lighting")), *tail]
        c, o = raw["c"], raw["o"]
        out = [_field("description", f"What {c['name']} looks like", c.get("desc"), "area", hint="For every view and outfit of this character.")]
        if str(o.get("id") or "default") != "default":
            out.append(_field("wardrobe", "Outfit", o.get("wardrobe"), "area"))
        if raw["view"] == "sheet":
            return [*out, *tail]
        from . import turnaround_prompts
        typed = turnaround_prompts.hand(pd, c["name"], o.get("id"), raw["view"])
        text = typed["prompt"] if typed else ""
        return [*out, _field("prompt", "Prompt of this view", text, "area", hint="Empty: Studio writes it from the description."), *tail]
    if kind == "line":
        engine = str(raw.get("engine") or "")
        field, voices = _voices(engine, "")
        now = str(raw.get(field) or "")
        field, voices = _voices(engine, now)
        return [_field("text", "Line", raw.get("text"), "area", hint="Changes what is spoken here. The script is changed in Step 8."),
                _field(field, "Voice", now, "select", options=voices), _field("note", "How it is said", raw.get("note")),
                _field("speed", "Speed (0.5 to 1.8)", raw.get("speed") or 1.0, "number", low=0.5, high=1.8)]
    if kind == "keyframe":
        choices = raw["choices"]
        models = [{"id": "", "label": f"The step's model ({choices.get('draw_step') or 'auto'})"}] + [
            {"id": m["id"], "label": m["label"] + ("" if m.get("ready") else " (not installed)")} for m in choices.get("draw") or []]
        from . import keyframe_store
        pick = str((keyframe_store.shot_models(step_layout.project_path(pd)).get(str(raw["id"])) or {}).get("draw") or "")
        return [_field("prompt", "Prompt", raw.get("prompt"), "area"), _field("avoid", "Avoid", own("avoid"), "area", hint=_AVOID_HINT),
                _field("model", "Model", pick, "select", options=models)]
    if kind == "clip":
        if raw.get("clip_source") == "text":
            return []
        from .routes_get import model_pack_choices
        engines = [("", "The step's model"), ("wan2gp", "Wan2GP"), ("wan_diffusers", "Wan 2.2 Diffusers"), ("comfyui", "ComfyUI"),
                   ("local_animatic", "Moving still (no AI)"), *((m["id"], m["label"]) for m in model_pack_choices()[1] if m.get("ready"))]
        return [_field("prompt", "What moves", raw.get("motion_prompt"), "area"), _field("avoid", "Avoid", raw.get("negative_motion_prompt"), "area"),
                _field("model", "Model", own("model"), "select", options=[{"id": k, "label": v} for k, v in engines])]
    if kind == "lips":
        from . import routes_post
        at = step_layout.project_path(pd)
        side, box = routes_post._lipsync_target_for(str(raw["shot_id"]), {}, {}, routes_post._lipsync_saved_targets(at))
        return [_field("side", f"Where is {raw.get('speaker') or 'the speaker'}?", "" if side == "box" else side, "select", hint="Only the mouth on that side is moved." + (" A face box you drew is used now." if box else ""),
                       options=[{"id": k, "label": v} for k, v in LIP_SIDES])]
    from . import engines as sound_engines
    d = raw.get(kind) if isinstance(raw.get(kind), dict) else {}
    return [_field("prompt", "What it should sound like", own("prompt") or d.get("prompt"), "area", hint="Empty: Studio writes it from the film."),
            _field("model", "Model", own("model"), "select", options=[{"id": "", "label": "The film's model"}] + [
                {"id": e["id"], "label": e["label"]} for e in sound_engines.listing("music" if kind == "score" else "sfx")])]


def _reference(slug: str, pd: Path, it: dict[str, Any]) -> str:
    """The address of the user's reference picture of a prop or a set ("" without one)."""
    kind = it["id"].partition(":")[0]
    if kind == "prop":
        return str(it["raw"].get("ref_url") or "")
    if kind != "set":
        return ""
    from . import set_views
    f = str(set_views._view(step_layout.project_path(pd), it["raw"]["name"], "main").get("ref_image") or "")
    p = step_layout.project_path(pd) / f if f else None
    return _url(slug, pd, p) if p and p.is_file() else ""


def _suggested(pd: Path, it: dict[str, Any], prompt: str) -> str:
    """The prompt with what the checks found put right: a sentence from picture_qa.py, and for a keyframe one line for each
    fault the cast check found (prompt_rules.patch). "" when there is nothing to add."""
    if not prompt:
        return ""
    new = prompt
    faults = [p["text"].partition(": ")[2] for p in it["problems"] if not p.get("expected") and ": " in p["text"]]
    if faults and it["id"].partition(":")[0] == "keyframe":
        from .routes_post import _patched_prompt
        new = _patched_prompt(step_layout.project_path(pd), prompt, faults)
    fix = " ".join(dict.fromkeys(str(p["fix"]) for p in it["problems"] if p.get("fix")))
    if fix and fix not in new:
        new = f"{new.rstrip()} {fix}"
    return new if new.strip() != prompt.strip() else ""


# ---------------------------------------------------------------- the tries
def _tries_dir(pd: Path, key: str) -> Path:
    return _root(pd) / "tries" / f"step_{key}"


def tries(pd: Path, it: dict[str, Any]) -> list[Path]:
    """The earlier tries of the item, the oldest first."""
    f, d = file_of(pd, it), _tries_dir(pd, it["key"])
    if f is None or not d.is_dir():
        return []
    return sorted((p for p in d.iterdir() if p.name.split(".")[0] == f.stem and p.suffix == f.suffix), key=lambda p: p.name)


def _url(slug: str, pd: Path, p: Path) -> str:
    from urllib.parse import quote
    p = Path(os.fspath(p))
    return f"/file/{slug}/{quote(p.relative_to(_root(pd)).as_posix())}?v={p.stat().st_mtime_ns}"


def _keep_try(pd: Path, it: dict[str, Any], *, move: bool) -> Path | None:
    """The item as it is now goes into its tries."""
    f = file_of(pd, it)
    if f is None or not f.is_file():
        return None
    f, d = Path(os.fspath(f)), _tries_dir(pd, it["key"])
    d.mkdir(parents=True, exist_ok=True)
    base, n = f"{f.stem}.{time.strftime('%Y%m%d-%H%M%S')}", 0
    while (to := d / f"{base}.yours{n or ''}{f.suffix}").exists():
        n += 1
    os.replace(f, to) if move else shutil.copy2(f, to)
    rec = f.with_suffix(".render.json")
    if rec.is_file():                                               # what it was made from stays with it
        shutil.copy2(rec, to.with_suffix(".render.json"))
    return to


def _its_record(kept: Path | None, f: Path) -> None:
    """The record beside f is that of the file that is there now: the one of the try, or none."""
    f = Path(os.fspath(f))
    rec, old = f.with_suffix(".render.json"), kept.with_suffix(".render.json") if kept else None
    if old is not None and old.is_file():
        shutil.copy2(old, rec)
    else:
        rec.unlink(missing_ok=True)


def _detail(slug: str, pd: Path, it: dict[str, Any], locked: bool) -> dict[str, Any]:
    f, rec = file_of(pd, it), item_edits.load(pd).get(it["id"]) or {}
    got = fields(slug, pd, it)
    for x in got:
        if x["name"] in (rec.get("before") or {}):
            x["before"] = rec["before"][x["name"]]
        x["yours"] = x["name"] in (rec.get("values") or {})
    kind, now = it["id"].partition(":")[0], bool(f and f.is_file())
    prompt = next((x["value"] for x in got if x["name"] == "prompt"), "")
    url = _url(slug, pd, f) if now else ""
    if not url and kind == "view":                                  # an outfit without its own picture shows the character's
        o = it["raw"]["o"]
        url = str(((o.get("sheet") if it["raw"]["view"] == "sheet" else (o.get("views") or {}).get(it["raw"]["view"])) or {}).get("image_url") or "")
    return {"id": it["id"], "title": it["title"], "kind": kind, "media": "video" if kind in ("clip", "lips") else "audio" if kind in _AUDIO else "picture" if it["rel"] else "",
            "problems": it["problems"], "fields": got, "suggested": _suggested(pd, it, prompt), "note": rec.get("note") or "",
            "made": made_from.words(f) if f is not None and now else [],
            "now": url, "tries": [{"n": n, "url": _url(slug, pd, p)} for n, p in enumerate(tries(pd, it), 1)],
            "from": _from(kind, it["raw"]), "reference": _reference(slug, pd, it), "can_refer": kind in ("prop", "set") and bool(got) and not locked,
            "can_try": bool(got) and not locked, "can_upload": kind in ("prop", "view", "set", "keyframe", *_AUDIO) and bool(got) and not locked,
            "leave": "" if locked else LEAVE.get(kind, "")}


def _from(kind: str, raw: dict[str, Any]) -> str:
    """Where what is expected comes from."""
    if kind == "prop":
        return "Step 10" + (f"; scenes {', '.join(str(s) for s in raw['scenes'])}" if raw.get("scenes") else "")
    return {"view": "Step 9 and Step 11, the character's card", "set": "Step 9, the continuity book", "line": f"the script (Step 8), scene {raw.get('scene')}",
            "keyframe": f"the shot list (Step 14): {raw.get('action') or ''}", "clip": f"the shot list (Step 14): {raw.get('action') or ''}", "lips": "Step 16, who says the line"}.get(kind, "").rstrip(": ")


# ---------------------------------------------------------------- saving
def _same(a: str, b: str) -> bool:
    """The same text: spacing and a last full stop are the step's own to set (Step 12 joins texts with them)."""
    return " ".join(a.split()).rstrip(". ") == " ".join(b.split()).rstrip(". ")


def _save(slug: str, pd: Path, it: dict[str, Any], values: dict[str, Any], note: str | None, by: str = "you") -> list[str]:
    """Save the fields that changed where the step keeps them, and as the user's. Returns their names."""
    now = {f["name"]: f for f in fields(slug, pd, it)}
    new: dict[str, str] = {}
    for k, v in values.items():
        if k not in now:
            raise PlanError(f"{it['title']} has no field {k}")
        text = str(v if v is not None else "").strip()
        if len(text) > 20000:
            raise PlanError(f"{now[k]['label']}: too long")
        if now[k]["kind"] == "select" and text not in {o["id"] for o in now[k]["options"]}:
            raise PlanError(f"{now[k]['label']}: {text} is not one of the choices")
        if now[k]["kind"] == "number":
            try:
                x = float(text)
            except ValueError:
                raise PlanError(f"{now[k]['label']}: enter a number") from None
            if not now[k]["low"] <= x <= now[k]["high"]:
                raise PlanError(f"{now[k]['label']}: enter a number from {now[k]['low']} to {now[k]['high']}")
        if text != now[k]["value"].strip():
            new[k] = text
    kind, raw, base = it["id"].partition(":")[0], it["raw"], {"project": slug}
    must = {"prop": ("name", "prompt"), "set": ("description",), "line": ("text",), "keyframe": ("prompt",), "clip": ("prompt",), "view": ("description", "wardrobe")}.get(kind, ())
    for k in must:
        if k in new and not new[k]:
            raise PlanError(f"{now[k]['label']}: write something first")
    if new:
        def at(name: str) -> str:
            return new.get(name, now[name]["value"])
        if kind == "prop" and "name" in new:
            _rename(slug, pd, it, new["name"])
        if kind == "prop" and "prompt" in new:
            _call("POST", "/api/v2_prop_backdrop_save", {**base, "id": raw.get("id") or "", "name": at("name"), "kind": raw.get("kind") or "prop", "prompt": new["prompt"],
                                                         "home_room": raw.get("home_room") or "", "state": raw.get("state") or "", "scenes": raw.get("scenes") or []})
        elif kind == "set" and {"description", "lighting"} & set(new):
            _call("POST", "/api/v2_set_save", {**base, "name": raw["name"], "description": at("description"), "lighting": at("lighting")})
        elif kind == "view":
            who = raw["c"]["name"]
            if "description" in new:
                _call("POST", "/api/v2_turnaround_text_save", {**base, "character": who, "text": new["description"]})
            if "wardrobe" in new:
                _call("POST", "/api/v2_turnaround_text_save", {**base, "character": who, "text": new["wardrobe"], "outfit_index": raw["n"]})
            if "prompt" in new:
                _call("POST", "/api/v2_turnaround_prompt_save", {**base, "character": who, "outfit_id": raw["o"].get("id"), "picture": raw["view"], "text": new["prompt"]})
        elif kind == "line":
            _call("POST", "/api/v2_dialogue_save", {**base, "engine": raw.get("engine") or "", "lines": [{"id": raw["id"], **new}]})
        elif kind == "keyframe":
            if "prompt" in new:
                _call("POST", "/api/v2_keyframe_prompts_save", {**base, "prompts": {raw["id"]: new["prompt"]}})
            if "model" in new:
                _call("POST", "/api/v2_keyframe_shot_model", {**base, "id": raw["id"], "kind": "draw", "model": new["model"]})
        elif kind in ("score", "foley") and "prompt" in new:
            _call("POST", "/api/v2_sound_design_save", {**base, kind: {"prompt": new["prompt"]}})
        elif kind == "lips":
            _call("POST", "/api/v2_lipsync_targets", {**base, "shot_id": raw["shot_id"], "side": new["side"] or "auto"})
        elif kind == "clip" and {"prompt", "avoid"} & set(new):
            _save_motion(pd, raw["id"], at("prompt"), at("avoid"))
        for k, v in new.items():
            if by == "you":
                step_reports.add_log(pd, f"By you: {it['title']}, {now[k]['label']}: changed", it["key"], "info")
            log.info("%s of %s changed by the user (%d characters)", k, it["id"], len(v))
    if new or note is not None:
        item_edits.change(pd, it["id"], new, {k: now[k]["value"] for k in new}, it["rel"].rsplit(".", 1)[0], note)
    return list(new)


def _rename(slug: str, pd: Path, it: dict[str, Any], name: str) -> None:
    """The prop keeps its picture and its texts; the old name is not listed again from the script."""
    import json

    from . import props_backdrops as pb
    raw, new = it["raw"], pb.norm_item_key(name)
    if any(pb.norm_item_key(i["title"]) == new and i["id"] != it["id"] for i in _found(slug, pd, "10")):
        raise PlanError(f"there is already a {name}")
    _call("POST", "/api/v2_prop_backdrop_save", {"project": slug, "id": raw.get("id") or "", "name": name, "kind": raw.get("kind") or "prop", "prompt": raw.get("prompt") or "",
                                                 "home_room": raw.get("home_room") or "", "state": raw.get("state") or "", "scenes": raw.get("scenes") or []})
    f = pb.props_backdrops_path(step_layout.project_path(pd))
    d = json.loads(f.read_text(encoding="utf-8"))
    d["deleted"] = sorted({*(d.get("deleted") or []), pb.norm_item_key(raw["name"])} - {new})
    f.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    item_edits.rename(pd, it["id"], f"prop:{name}")
    it["id"], it["title"] = f"prop:{name}", name


def _save_motion(pd: Path, sid: str, prompt: str, avoid: str) -> None:
    """Step 19 keeps a shot's motion prompt in video_prompts.json (v2_video_render writes it as it renders)."""
    import json
    f = step_layout.project_path(pd) / "video_prompts.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    d[sid] = {"prompt": prompt, "negative_prompt": avoid}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- making one item
def _make(slug: str, pd: Path, it: dict[str, Any], cfg: dict[str, Any]) -> None:
    """The item, by the request its step's button and Make Full Film send, with a new random start."""
    kind, raw, key = it["id"].partition(":")[0], it["raw"], it["key"]
    f = autopilot_run._Film(slug, cfg, {}, {}, str(cfg.get("text_model") or ""))
    base: dict[str, Any] = {"project": slug, "engine": f.visual, "fresh_seed": True}
    if kind == "prop":
        _call("POST", "/api/v2_prop_backdrop_render", {**base, "id": raw.get("id") or "", "name": raw["name"], "kind": raw.get("kind") or "prop", "use_ref": bool(raw.get("ref_url")) and item_edits.value(pd, it["id"], "use_ref") != "no"})
    elif kind == "set":
        _call("POST", "/api/v2_set_render", {**base, "use_ref": item_edits.value(pd, it["id"], "use_ref") != "no", "name": raw["name"], "view_id": "main", "view_label": "Establishing View",
                                             "description": item_edits.value(pd, it["id"], "description", str(raw.get("description") or raw.get("token") or "")),
                                             "lighting": item_edits.value(pd, it["id"], "lighting", str(raw.get("lighting") or ""))})
    elif kind == "view":
        c, o = raw["c"], raw["o"]
        body = {**base, "character": c["name"], "outfit_id": o.get("id") or "default", "desc": c.get("desc") or "", "wardrobe": o.get("wardrobe") or "", "look": f.look or raw["look"]}
        _call("POST", "/api/v2_turnaround_sheet", {**body, "sheet_mode": "auto"}) if raw["view"] == "sheet" else _call("POST", "/api/v2_turnaround_render", {**body, "view": raw["view"]})
    elif kind == "line":
        res = _call("POST", "/api/v2_dialogue_render", {"project": slug, "dialect": f.dialect, "engine": f.engines["voice"] or raw.get("engine"), "lines": [raw]})
        if res.get("failed"):
            raise PlanError(str(res["failed"][0].get("error") or "the line was not recorded"))
    elif kind == "keyframe":
        _call("POST", "/api/v2_keyframe_render", {**base, "id": raw["id"], "prompt": raw.get("prompt"), "aspect_ratio": f.aspect, "allow_findings": True})
    elif kind == "clip":
        from . import clip_batch
        _call("POST", "/api/v2_video_render", clip_batch.request_of(slug, str(raw["id"]), f.text_model, fresh=True))
    elif kind == "lips":
        _lip_sync(slug, pd, str(raw["shot_id"]))
    elif key in ("17", "17fx"):
        autopilot_run.make_sound(f, kind)


def _lip_sync(slug: str, pd: Path, sid: str) -> None:
    """One shot again, from the clip as it was before its lip-sync."""
    at = Path(os.fspath(step_layout.project_path(pd)))
    clip, before = at / "videos" / f"{sid}.mp4", at / "videos" / "pre_lipsync" / f"{sid}.mp4"
    if before.is_file():
        shutil.copy2(before, clip)
    from .routes_post import _lipsync_saved_targets
    if (_lipsync_saved_targets(at).get(sid) or {}).get("side") == "none":
        return
    res = _call("POST", "/api/v2_lipsync_run", {"project": slug, "mode": film_settings.value(pd, "polish.lipsync") or "auto", "shot_id": sid})
    if res.get("failed"):
        raise PlanError(str(res["failed"][0].get("error") or "it was not lip-synced"))
    if not res.get("synced"):
        raise PlanError(str(((res.get("skipped") or [{}])[0] if isinstance(res.get("skipped"), list) else {}).get("reason") or "this shot is not lip-synced"))


def _get_again(slug: str, pd: Path, step: int, ident: str) -> dict[str, Any]:
    it = _items(slug, pd, step)[1].get(ident)
    if not it:
        raise PlanError(f"Step {step:02d} has no item {ident}")
    return it


def _check(slug: str, pd: Path, step: int, cfg: dict[str, Any], look: Any = False) -> None:
    """Look at the step again. A part that was never made is not looked at (it would pass without its audits), and one that
    still has to go to its end does so."""
    was = step_reports.load(pd)
    keys = tuple(k for k in step_reports.keys_of(step) if (was.get(k) or {}).get("state", "waiting") != "waiting")
    if not keys:
        return
    autopilot_run.check_step(slug, step, cfg, keys, look)
    now = step_reports.load(pd)
    for k in keys:
        if (was[k].get("again") or not was[k].get("finished", True)) and now[k].get("state") in step_reports.DONE:
            step_reports.update(pd, k, state="check", again=True, reason="it goes on from there")


def _try(slug: str, pd: Path, step: int, ident: str, cfg: dict[str, Any]) -> dict[str, Any]:
    it = _get_again(slug, pd, step, ident)
    f = file_of(pd, it)
    with autopilot_run._logged(slug):
        render_jobs.set_stage(5, f"Step {step:02d}: making {it['title']} again…")
        step_reports.add_log(pd, f"By you: {it['title']} is made again", it["key"], "step")
        kept = _keep_try(pd, it, move=it["key"] != "20")             # a lip-sync is made on the clip that is there
        _forget_accept(pd, it)
        item_edits.drop(pd, ident, "left_out")
        try:
            _make(slug, pd, it, cfg)
            if f is None or not f.is_file():
                raise PlanError(f"{it['title']}: no file was made")
        except BaseException as e:
            if kept is not None and f is not None and not f.is_file():
                os.replace(kept, f)                             # what was there before is there again
            elif kept is not None and f is not None and it["key"] == "20":
                shutil.copy2(kept, f)
            if kept is not None and f is not None:
                _its_record(kept, f)
            step_reports.add_log(pd, f"✗ {it['title']} was not made: {e or type(e).__name__}", it["key"], "problem")
            raise
        render_jobs.set_stage(90, f"Step {step:02d}: checking {it['title']}…")
        _check(slug, pd, step, cfg, look=f)
    return {"status": "ok"}


def _forget_accept(pd: Path, it: dict[str, Any]) -> None:
    rec = step_reports.load(pd).get(it["key"]) or {}
    ok = dict(rec.get("accepted") or {})
    if any(ok.pop(p["id"], None) is not None for p in [*it["problems"], {"id": it["id"]}]):
        step_reports.update(pd, it["key"], accepted=ok)


# ---------------------------------------------------------------- the user decides
def _take(pd: Path, it: dict[str, Any], put: Callable[[Path], None], what: str, was: Path | None = None) -> None:
    """Something the user chose takes the item's place: it is new now, and it is accepted. was: the try it is."""
    f = file_of(pd, it)
    if f is None:
        raise PlanError(f"{it['title']} has no file")
    kept = _keep_try(pd, it, move=False)
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        put(f)
    except BaseException:
        if kept is not None:
            shutil.copy2(kept, f)
            kept.unlink()
        raise
    if not f.is_file():
        raise PlanError(f"{it['title']}: nothing was put in its place")
    os.utime(f)                                                     # what is made from it sees that it is another one
    _its_record(was, f)
    if it["id"].startswith("line:"):
        from . import dialogue_record
        dialogue_record.record(step_layout.project_path(pd), [(str(it["raw"]["id"]), str(it["raw"].get("text") or ""), str(it["raw"].get("character") or ""))])
    item_edits.own(pd, it["id"], f)
    step_reports.add_log(pd, f"By you: {it['title']}: {what}", it["key"], "step")


def _upload(slug: str, it: dict[str, Any], data: str, name: str) -> Callable[[Path], None]:
    """Checked, and saved as it is."""
    def put(f: Path) -> None:
        import io

        from . import upload_validation
        kind = it["id"].partition(":")[0]
        if kind == "line":
            _call("POST", "/api/v2_dialogue_upload", {"project": slug, "id": it["raw"]["id"], "audio_base64": data, "filename": name})
        elif kind in _AUDIO:
            _call("POST", "/api/v2_sound_design_render", {"project": slug, "kind": kind, "audio_base64": data, "filename": name})
        else:
            from PIL import Image
            raw, _ext = upload_validation.decode_verified_base64(data, kind="image", min_bytes=64)
            with Image.open(io.BytesIO(raw)) as im:
                im.convert("RGB").save(Path(os.fspath(f)), "PNG")
    return put


def _leave(slug: str, pd: Path, it: dict[str, Any]) -> None:
    kind = it["id"].partition(":")[0]
    if kind not in LEAVE:
        raise PlanError(f"{it['title']} cannot be left out here")
    if kind == "prop":
        _call("POST", "/api/v2_prop_backdrop_save", {"project": slug, "id": it["raw"].get("id") or "", "name": it["raw"]["name"], "delete": True})
    else:
        _keep_try(pd, it, move=True)
        item_edits.change(pd, it["id"], {"left_out": "yes"}, {}, it["rel"].rsplit(".", 1)[0])
    step_reports.add_log(pd, f"By you: {it['title']} is left out. {LEAVE[kind]}", it["key"], "step")


def _reached(pd: Path, key: str) -> list[str]:
    """The finished steps that a change in step `key` reaches: the run goes through them again."""
    after = {key}
    for _ in step_reports.KEYS:                                     # what is made from it, and what is made from that
        after |= {k for k, needs in step_reports.NEEDS.items() if after & set(needs)}
    out, versions = [], {}
    for k, rec in step_reports.load(pd).items():
        if k in after and k != key and rec.get("state") in step_reports.DONE and step_reports.stale(pd, k, rec, versions)[0] in ("inputs", "settings"):
            out.append(autopilot_run.title(k))
    return out


def view(slug: str, pd: Path, step: int, ident: str = "") -> dict[str, Any]:
    items, known = _items(slug, pd, step)
    row = film_run._row(pd, step, step_reports.load(pd), {}, bool(autopilot_run.current_job(slug)))
    it = known.get(ident) or (known.get(items[0]["id"]) if items else None)
    return {"step": step, "title": row["title"], "state": row["state"], "label": row["label"], "locked": row["locked"],
            "running": bool(autopilot_run.current_job(slug)), "items": items, "item": _detail(slug, pd, it, row["locked"]) if it else None}


@route("GET", "/api/v2_film_item")
def _get(r: Request) -> dict[str, Any]:
    slug = r.q("project", "").strip()
    return view(slug, film_run._pd(slug), film_run._step(r.q("step", "")), r.q("id", ""))


@route("POST", "/api/v2_film_item")
def _post(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    pd, step, action = film_run._pd(slug), film_run._step(r.body.get("step")), str(r.body.get("action") or "")
    if action not in ("save", "try", "use", "upload", "reference", "accept", "leave", "ready"):
        raise PlanError("action: save, try, use, upload, reference, accept, leave or ready")
    if autopilot_run.current_job(slug):
        raise PlanError("the film is being made now: pause it first")
    if step_lock.is_locked(pd, step) and action != "accept":
        raise PlanError(f"Step {step:02d} is approved and locked: unlock it first, then change it")
    ident = str(r.body.get("id") or "")
    cfg = autopilot_run.load_settings(slug)
    values = r.body.get("values") if isinstance(r.body.get("values"), dict) else {}
    note = str(r.body["note"]).strip()[:2000] if isinstance(r.body.get("note"), str) else None
    if action == "ready" and not ident:                             # a step with nothing to edit
        _check(slug, pd, step, cfg)
        return {**view(slug, pd, step), "reached": []}
    it = _get_again(slug, pd, step, ident)
    if action in ("save", "try", "ready"):
        _save(slug, pd, it, values, note)
        ident = it["id"]                                            # a prop may have another name now
    elif note is not None:
        item_edits.change(pd, ident, {}, {}, it["rel"].rsplit(".", 1)[0], note)
    if action == "try":
        if not fields(slug, pd, it):
            raise PlanError(f"{it['title']} cannot be made on its own: use Redo this step")
        return {**autopilot_run.start_job(slug, lambda: _try(slug, pd, step, ident, cfg)), "id": ident}
    if action == "use":
        n, was = r.body.get("n"), tries(pd, it)
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(was):
            raise PlanError("choose one of the tries")
        src = was[n - 1]
        _take(pd, it, lambda f: shutil.copyfile(src, Path(os.fspath(f))), f"try {n} is used", src)
        item_edits.drop(pd, ident, "left_out")
    elif action == "upload":
        if it["id"].partition(":")[0] in ("clip", "lips") or not it["rel"]:
            raise PlanError(f"{it['title']}: a file cannot be put in its place here")
        _take(pd, it, _upload(slug, it, str(r.body.get("data") or ""), str(r.body.get("name") or "file")), "your own file is used")
        item_edits.drop(pd, ident, "left_out")
    elif action == "reference":
        kind = ident.partition(":")[0]
        if kind not in ("prop", "set"):
            raise PlanError(f"{it['title']} takes its reference pictures from the earlier steps")
        _call("POST", "/api/v2_prop_backdrop_upload" if kind == "prop" else "/api/v2_set_ref_upload", {
            "project": slug, "id": it["raw"].get("id") or "", "name": it["raw"]["name"], "kind": it["raw"].get("kind") or "", "view_id": "main",
            "image_base64": str(r.body.get("data") or ""), "file_name": str(r.body.get("name") or "file"), "convert_now": False, "auto_describe": False})
        item_edits.drop(pd, ident, "use_ref")
        step_reports.add_log(pd, f"By you: {it['title']}: a reference picture was added", it["key"], "info")
    elif action == "leave":
        _leave(slug, pd, it)
    elif action == "ready":
        f, rec = file_of(pd, it), item_edits.load(pd).get(ident) or {}
        if f is not None and f.is_file() and float(rec.get("at") or 0) > f.stat().st_mtime:
            _keep_try(pd, it, move=True)
            _forget_accept(pd, it)
            if it["key"] == "18":                                   # the run draws the shots it chose, and this one
                run = autopilot_run._Film(slug, cfg)
                step_reports.update(pd, "18", shots={"limit": run.limit, "ids": list(dict.fromkeys([*run.shots(), str(it["raw"]["id"])]))})
            step_reports.add_log(pd, f"{it['title']} was changed by you: the run makes it again", it["key"], "step")
    if action not in ("accept", "save", "reference"):
        _check(slug, pd, step, cfg)
    if action in ("use", "upload", "accept"):
        now = it if action == "accept" else _items(slug, pd, step)[1].get(ident)
        row = film_run._row(pd, step, step_reports.load(pd), {}, False)["state"]
        if now and row == "error" and any(not p["accepted"] for p in now["problems"]):
            film_run.accept(pd, step, note or str(r.body.get("reason") or "").strip()[:500] or ("your choice" if action != "accept" else ""), only={p["id"] for p in now["problems"]},
                            files={p["id"]: now["rel"] for p in now["problems"]} if now["rel"] else {})
        elif action == "accept":
            raise PlanError(f"{it['title']} has no error to accept")
        if action != "accept" and it["id"].startswith("keyframe:"):
            attention.accept(step_layout.project_path(pd), str(it["raw"]["id"]))
    return {**view(slug, pd, step, ident), "reached": _reached(pd, it["key"]) if action != "accept" else []}


def keep(slug: str, pd: Path, before: dict[str, dict[str, str]]) -> None:
    """After an audit of the run: a text of the user's that the audit changed is put back."""
    for ident, was in before.items():
        key = next((k for k, v in KINDS.items() if v == ident.partition(":")[0]), "")
        try:
            it = _items(slug, pd, step_reports.step_of(key))[1].get(ident)
            if not it:
                continue
            now = {f["name"]: f["value"] for f in fields(slug, pd, it)}
            back = {k: v for k, v in was.items() if k in now and not _same(now[k], v)}
            if back:
                old = item_edits.load(pd).get(ident) or {}
                _save(slug, pd, it, back, None, by="the run")
                item_edits.restore(pd, ident, old)
                autopilot_run._say(f"  ✓ {it['title']}: your own text is kept ({', '.join(back)}).")
        except Exception as e:  # noqa: BLE001 - it must be seen, and must not stop the film
            log.exception("the user's text of %s", ident)
            autopilot_run._say(f"  ⚠ Your own text of {ident} could not be put back: {e}")


def yours(slug: str, pd: Path, steps: tuple[int, ...]) -> dict[str, dict[str, str]]:
    """The user's texts of these steps' items that are still as the user left them."""
    out: dict[str, dict[str, str]] = {}
    edits = item_edits.load(pd)
    for step in steps:
        kinds = {KINDS.get(k, "-") for k in step_reports.keys_of(step)}
        mine = {i: r.get("values") or {} for i, r in edits.items() if i.partition(":")[0] in kinds}
        if not mine:
            continue
        known = _items(slug, pd, step)[1]
        for ident, vals in mine.items():
            if ident in known:
                now = {f["name"]: f["value"] for f in fields(slug, pd, known[ident])}
                same = {k: v for k, v in vals.items() if k in now and k not in ("avoid", "model") and _same(now[k], v)}
                if same:
                    out[ident] = same
    return out

