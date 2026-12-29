"""What each step must have made: the check after every step of the film, by Make Full Film and on the page (film_run.py).

check(key, slug, pd, ask, want) -> [{"id", "text"}]: what is missing or needs the user. [] = the step passed.
ask(path) is a GET of the Studio's own routes, so the check sees what the page shows; None (the route failed) raises
Unknown: the step could not be checked, which is said and is no error of the step. want: {"shots": the shots the film
draws now, asked only by the steps that need them (autopilot_run._Film.shots), "score", "foley": the engine's name or ""}.

An id names the thing, so what the user accepted once is not reported again.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import step_layout

from . import item_edits

Ask = Callable[[str], Any]
Found = list[dict[str, str]]


class Unknown(Exception):
    """The step could not be looked at."""


def _it(ident: str, text: str) -> dict[str, str]:
    return {"id": ident, "text": text}


def _get(ask: Ask, path: str) -> dict[str, Any]:
    got = ask(path)
    if not isinstance(got, dict):
        raise Unknown(f"{path.split('?')[0]} did not answer")
    return got


def _has(p: Path) -> bool:
    return any(x.is_file() and x.stat().st_size > 100 for x in p.rglob("*")) if p.is_dir() else p.is_file() and p.stat().st_size > 0


def shots_of(kf: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**sh, "_scene": sc.get("id") or sc.get("scene") or ""} for sc in kf.get("scenes") or [] for sh in sc.get("shots") or []]


def drawn(s: dict[str, Any]) -> bool:
    return bool(s.get("has_image") or s.get("clip_source") == "text")


def scene_key(x: Any) -> str:
    m = re.search(r"(\d+)", str(x or ""))
    return str(int(m.group(1))) if m else str(x or "").lower()


def lines_wanted(kf: dict[str, Any] | None, dialogue: dict[str, Any], ids: list[str]) -> list[dict[str, Any]]:
    """The spoken lines this film needs now: those of the scenes whose shots are drawn, or are to be drawn now."""
    scenes: set[str] | None = None
    if kf and shots_of(kf):
        keep = [s for s in shots_of(kf) if drawn(s) or s.get("locked") or str(s.get("id")) in ids]
        scenes = {scene_key(s["_scene"] or str(s.get("id") or "").split("-")[0]) for s in keep}
    return [ln for ln in dialogue.get("lines") or []
            if scenes is None or scene_key(ln.get("scene") or str(ln.get("id") or "").split("-")[0]) in scenes]


def places_without_a_set(book: dict[str, Any], hidden: dict[str, Any]) -> list[dict[str, str]]:
    """The story's places that have no Step 13 picture (one the user deleted is not asked for), each once."""
    have, gone = hidden.get("set_images") or {}, {str(x or "").lower() for x in hidden.get("deleted") or []}
    seen: set[str] = set()
    out = []
    for loc in book.get("locations") or []:
        d = loc if isinstance(loc, dict) else {"name": loc}
        name = str(d.get("name") or "").strip()
        low = name.lower()
        if not name or low in gone or low in seen:
            continue
        seen.add(low)
        if have.get(low) or have.get(re.sub(r"^_+|_+$", "", re.sub(r"[^a-z0-9]+", "_", low))):
            continue
        out.append({"name": name, "description": str(d.get("description") or d.get("token") or ""), "lighting": str(d.get("lighting") or "")})
    return out


# ---------------------------------------------------------------- one check per step
def _story(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    if any(_has(pd / x) for x in ("source", "source_text.txt", "chapters", "chapters.json", "screenplay")):
        return []
    return [_it("story", "there is no story yet: paste or upload it in Step 01")]


def _style(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [] if _get(ask, f"/api/global_params?{q}").get("look") else [_it("look", "no look is chosen")]


def _chapters(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [] if _get(ask, f"/api/chapters?{q}").get("chapters") else [_it("chapters", "the story is not split into chapters")]


def _screenplay(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [] if _get(ask, f"/api/screenplay?{q}").get("scenes") else [_it("screenplay", "there is no screenplay")]


def _continuity(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    book = _get(ask, f"/api/continuity_book?{q}").get("book") or {}
    return [] if book.get("characters") else [_it("book", "the continuity book names no characters")]


def _props(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [_it(f"prop:{i['name']}", f"{i['name']} has no picture") for i in _get(ask, f"/api/v2_props_backdrops?{q}").get("items") or []
            if isinstance(i, dict) and i.get("name") and not i.get("image_url")]


def _turnarounds(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    from .autopilot_run import TURN_VIEWS
    out = []
    for c in _get(ask, f"/api/v2_turnarounds?{q}").get("characters") or []:
        outfits = [o for o in c.get("outfits") or [] if isinstance(o, dict)]
        for o in outfits:
            views = o.get("views") or {}
            left = [(k, lb) for k, lb in TURN_VIEWS if not (views.get(k) or {}).get("has_image")]
            if not (o.get("sheet") or {}).get("has_image"):
                left.append(("sheet", "3-Panel Pro Sheet"))
            if left:
                who = f"{c['name']} ({o.get('scenes')})" if len(outfits) > 1 and o.get("scenes") else str(c["name"])
                out.append(_it(f"views:{c['name']}/{o.get('id') or 'default'}:{'+'.join(k for k, _ in left)}",
                               f"{who}: not made: {', '.join(lb for _, lb in left)}"))
    return out


def _sets(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    book = _get(ask, f"/api/continuity_book?{q}").get("book") or {}
    return [_it(f"set:{p['name']}", f"{p['name']} has no picture") for p in places_without_a_set(book, _get(ask, f"/api/v2_sets_hidden?{q}"))]


def _shot_list(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    sl = _get(ask, f"/api/shot_list?{q}")
    if not (sl.get("list") or {}).get("scenes"):
        return [_it("shots", "there is no shot list")]
    return [_it("approval", "the shot list is not approved")] if (sl.get("gate") or {}).get("approved") is False else []


def _dialogue(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    lines = lines_wanted(_get(ask, f"/api/v2_keyframes?{q}"), _get(ask, f"/api/v2_dialogue?{q}"), want["shots"]())
    return [_it(f"line:{ln.get('id')}", f"line {ln.get('id')} is not recorded") for ln in lines if not ln.get("has_audio")]


def _score(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    if want["score"] in ("", "none") or _has(pd / "audio" / "score"):
        return []
    return [_it("score", "the music is not made")]


def _effects(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [_it("foley", "the sound effects are not made")] if want["foley"] and not _has(pd / "audio" / "foley") else []


def _needs_you(kind: str, q: str, ask: Ask) -> Found:
    return [_it(f"{kind[:-1]}:{b['id']}", f"{b['id']}: " + ("; ".join(b.get("problems") or []) or "failed its check"))
            for b in _get(ask, f"/api/v2_attention?{q}").get(kind) or []]


def _keyframes(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    shots = shots_of(_get(ask, f"/api/v2_keyframes?{q}"))
    ids = set(want["shots"]())
    if not shots:
        return [_it("shots", "there are no shots to draw: make the shot list first (Step 14)")]
    missing = [s for s in shots if str(s.get("id")) in ids and not drawn(s) and not s.get("locked")]   # past the limit: not asked for
    return [_it(f"keyframe:{s.get('id')}", f"{s.get('id')} has no keyframe") for s in missing] + _needs_you("keyframes", q, ask)


def _clips(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    shots = shots_of(_get(ask, f"/api/v2_keyframes?{q}"))
    if not any(drawn(s) for s in shots):
        return [_it("clips", "there is no keyframe to make a clip from (Step 18)")]
    return [_it(f"clip:{s.get('id')}", f"{s.get('id')} has no clip") for s in shots if drawn(s) and not s.get("has_video")
            and not item_edits.left_out(pd, f"clip:{s.get('id')}")] \
        + _needs_you("clips", q, ask)


def _edit(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [] if _has(pd / "edit" / "edl.json") else [_it("edit", "the edit is not assembled")]


def _mix(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [] if _has(pd / "audio" / "mix" / "master_mix.wav") else [_it("mix", "the sound is not mixed")]


def _film(q: str, pd: Path, ask: Ask, want: dict) -> Found:
    return [] if _has(pd / "films" / "master_cut.mp4") else [_it("film", "the film is not made")]


CHECKS: dict[str, Callable[[str, Path, Ask, dict], Found]] = {
    "01": _story, "02": _style, "04": _chapters, "08": _screenplay, "09": _continuity, "10": _props, "12": _turnarounds, "13": _sets,
    "14": _shot_list, "16": _dialogue, "17": _score, "17fx": _effects, "18": _keyframes, "19": _clips, "21": _edit, "22": _mix, "23": _film}


def check(key: str, slug: str, pd: Path, ask: Ask, want: dict[str, Any]) -> Found:
    """Steps 03, 05-07, 11, 15 and 20 have no check of their own: what they lack shows in the step that uses it."""
    fn = CHECKS.get(key)
    return fn(f"project={slug}", step_layout.project_path(pd), ask, want) if fn else []
