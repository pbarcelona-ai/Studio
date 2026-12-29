"""The shot list against the screenplay it must film (#13).

A film's shot list had 23 scenes against the screenplay's 19, 9 headings that disagreed (screenplay S001 is the
living room, shot-list S001 the dining room) and 11 spoken lines the screenplay does not have; the update pass still
marked Step 14 "done, no changes needed", because approval looked at the shot list only, never at what it came from.

- built_from(): a fingerprint of the screenplay (every active scene's heading and lines, in order). shot_list.write()
  stores it; a shot list whose screenplay has changed since is out of date.
- check(): the screenplay's scenes all have a shot scene in the same place; every spoken line is in exactly one shot
  (or said over two or three shots in a row); no shot speaks a line the screenplay does not have.

Step 14 cannot be approved while check() finds a problem.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

# a speaker's name in front of a line, or several said together ("ANNA, BEN, CARL: Wow!" was read as a line the
# screenplay does not have, and the approval stopped Make Full Film)
_SPEAKER = re.compile(r"^\s*[A-Z][A-Z0-9 .,&'-]{0,80}(?:\([^)]*\))?\s*:\s*")


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(t or "").lower().replace("’", "").replace("'", ""))


def _place(heading: str) -> set[str]:
    h = re.sub(r"^(?:INT|EXT|INT\.?/EXT|I/E)[\./\s]+", "", " ".join(str(heading or "").split()), flags=re.I)
    h = re.split(r"\s+[-–—]\s+", h)[0]
    return {w for w in _words(h) if w not in _GENERIC}


# words every place shares: "living room" and "dining room" are different places
_GENERIC = frozenset(("the", "a", "an", "of", "and", "s", "room", "area", "interior", "exterior", "inside", "outside",
                      "continuous", "same", "later", "main", "big", "small", "old", "new"))


def screenplay_scenes(pd: Path) -> list[dict]:
    """[{id, heading, lines: [text]}] of the film's active scenes, in order."""
    import adaptation
    import screenplay
    out = []
    for s in adaptation.active_scenes(adaptation.load(pd) or {"scenes": []}):
        sc = screenplay.load_scene(pd, s["id"])
        if sc:
            out.append({"id": s["id"], "heading": sc.get("heading", ""),
                        "lines": [str(e.get("text") or "") for e in sc.get("elements") or [] if isinstance(e, dict) and e.get("type") == "dialogue"]})
    return out


def built_from(pd: Path) -> str:
    """The fingerprint of the screenplay a shot list is written from."""
    data = [[s["id"], s["heading"], s["lines"]] for s in screenplay_scenes(pd)]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()[:16]


def actions_of(pd: Path) -> dict[str, str]:
    """{scene id: a fingerprint of what happens in it}: the words of its action, not its spaces, commas or capitals."""
    import screenplay
    out = {}
    for s in screenplay_scenes(pd):
        els = (screenplay.load_scene(pd, s["id"]) or {}).get("elements") or []
        told = [w for e in els if isinstance(e, dict) and e.get("type") == "action" for w in _words(str(e.get("text") or ""))]
        out[s["id"]] = hashlib.sha256(" ".join(told).encode()).hexdigest()[:16]
    return out


def actions_changed(pd: Path, sl: dict) -> list[str]:
    """The scenes whose action was rewritten after the shot list was made. To look at, not a refusal: the shots may still
    film it. (A film without dialogue was never out of date: check() compares headings and lines.)"""
    was, now = sl.get("actions_of"), actions_of(pd)
    return [s for s in now if s in was and was[s] != now[s]] if isinstance(was, dict) else []


def _shot_lines(shot: dict) -> list[str]:
    """The spoken lines of one shot (its dialogue field, a speaker's name in front taken off)."""
    raw = str(shot.get("dialogue") or "").strip()
    if not raw:
        return []
    parts = re.split(r"\s*(?:\n|/|(?<=[.!?\"”])\s+(?=[A-Z][A-Z0-9 .,&'-]{1,80}:))\s*", raw)
    return [_SPEAKER.sub("", p).strip().strip('"“”') for p in parts if _SPEAKER.sub("", p).strip()]


def _covers(a: list[str], b: list[str]) -> float:
    """How much of a is in b (share of a's words)."""
    if not a:
        return 1.0
    bs = set(b)
    return sum(1 for w in a if w in bs) / len(a)


def _spoken(shots: list[dict]) -> list[tuple[int, list[str]]]:
    """(shot number, words) of every line spoken in the shots, in order."""
    return [(int(sh.get("n") or i), _words(t)) for i, sh in enumerate(shots, 1) if isinstance(sh, dict) for t in _shot_lines(sh)]


def _split_hit(lw: list[str], spoken: list[tuple[int, list[str]]]) -> bool:
    """A line said over two or three shots one after another ("We made it!" / "And the river is still there!"):
    together they say it, and each part is part of it."""
    for size in (2, 3):
        for k in range(len(spoken) - size + 1):
            part = spoken[k:k + size]
            if len({n for n, _ in part}) < 2:
                continue
            together = [w for _, w in part for w in w]
            if _covers(lw, together) >= 0.85 and all(_covers(w, lw) >= 0.8 for _, w in part):
                return True
    return False


def missing_lines(lines: list[str], shots: list[dict]) -> list[str]:
    """The screenplay lines no shot speaks (the shot writer's reply is checked with it before it is kept)."""
    spoken = _spoken(shots)
    out = []
    for line in lines:
        lw = _words(line)
        if lw and not any(_covers(lw, w) >= 0.85 and _covers(w, lw) >= 0.5 for _, w in spoken) and not _split_hit(lw, spoken):
            out.append(line)
    return out


def check(pd: Path, sl: dict | None = None) -> list[dict[str, Any]]:
    """[{kind, scene, shot?, text}] where the shot list does not film the screenplay. Kinds: stale, scene_missing,
    scene_extra, place, line_missing, line_repeated, line_extra, note (a field that is a note about a change, #4)."""
    import shot_list
    sl = sl if sl is not None else shot_list.load(pd)
    sp = screenplay_scenes(pd)
    if not sp or not sl.get("scenes"):
        return []
    out: list[dict[str, Any]] = []
    if sl.get("built_from") and sl["built_from"] != built_from(pd):
        out.append({"kind": "stale", "scene": "", "text": "the screenplay changed after this shot list was written"})
    by = {str(sc.get("id")): sc for sc in sl["scenes"] if isinstance(sc, dict)}
    for s in sp:
        sc = by.get(s["id"])
        if sc is None:
            out.append({"kind": "scene_missing", "scene": s["id"], "text": s["heading"]})
            continue
        want, got = _place(s["heading"]), _place(sc.get("heading", ""))
        if want and got and not (want & got):
            out.append({"kind": "place", "scene": s["id"], "text": f"screenplay: {s['heading']} / shot list: {sc.get('heading', '')}"})
        shots = [sh for sh in sc.get("shots") or [] if isinstance(sh, dict)]
        spoken = _spoken(shots)
        for line in s["lines"]:
            lw = _words(line)
            if len(lw) < 1:
                continue
            hits = {n for n, w in spoken if _covers(lw, w) >= 0.85 and _covers(w, lw) >= 0.5}
            if not hits and not _split_hit(lw, spoken):
                out.append({"kind": "line_missing", "scene": s["id"], "text": line})
            elif len(hits) > 1 and len(lw) >= 3:
                out.append({"kind": "line_repeated", "scene": s["id"], "shot": sorted(hits), "text": line})
        lines_w = [_words(x) for x in s["lines"]]
        allw = [w for lw in lines_w for w in lw]
        for n, w in spoken:
            if len(w) >= 3 and _covers(w, allw) < 0.6:
                out.append({"kind": "line_extra", "scene": s["id"], "shot": n, "text": " ".join(w)})
    from studio_app.shot_continuity_audit import is_change_note
    for sc in sl["scenes"]:
        for i, sh in enumerate(sc.get("shots") or [], 1):
            for f in ("composition", "action", "blocking", "lighting", "end", "expression"):
                if isinstance(sh, dict) and is_change_note(sh.get(f) or ""):
                    out.append({"kind": "note", "scene": str(sc.get("id")), "shot": int(sh.get("n") or i),
                                "text": f"{f}: {str(sh.get(f))[:80]}"})
    ids = {s["id"] for s in sp}
    for sid in by:
        if sid not in ids:
            out.append({"kind": "scene_extra", "scene": sid, "text": str(by[sid].get("heading") or "")})
    return out


def summary(issues: list[dict]) -> str:
    """One line for a refused approval: how many of each kind, with the first few examples."""
    if not issues:
        return ""
    kinds: dict[str, int] = {}
    for x in issues:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    words = {"stale": "screenplay changed since", "scene_missing": "screenplay scene(s) with no shots",
             "scene_extra": "shot scene(s) not in the screenplay", "place": "scene(s) in another place",
             "line_missing": "line(s) not filmed", "line_repeated": "line(s) said twice", "line_extra": "line(s) not in the screenplay",
             "note": "shot field(s) that are a note about a change, not the shot"}
    head = ", ".join(f"{n} {words.get(k, k)}" for k, n in kinds.items())
    eg = "; ".join(f"{x['scene']}: {x['text'][:60]}" for x in issues[:3])
    return f"The shot list does not match the screenplay: {head} (e.g. {eg})."


# ------------------------------------------------------------------------------------------ props (#14, #16)
_PROP_STOP = frozenset(("the", "a", "an", "of", "and", "s", "his", "her", "their", "its", "on", "in", "with", "small",
                        "little", "big", "large", "old", "new", "tiny", "exterior", "interior", "view"))


def _allowed_words(pd: Path, scene_id: str) -> tuple[set[str], list[set[str]]]:
    """(words of the scene's screenplay text, [words of each Step 10 item and each cast name])."""
    import screenplay
    import shot_list
    sc = screenplay.load_scene(pd, scene_id) or {}
    text = " ".join([str(sc.get("heading") or "")] + [str(e.get("text") or "") for e in sc.get("elements") or [] if isinstance(e, dict)])
    names: list[set[str]] = []
    props, backdrops = shot_list._load_live_props_backdrops(pd)
    for it in props + backdrops:
        names.append(set(_words(it["name"])) - _PROP_STOP)
    return set(_words(text)), [n for n in names if n]


def _cast_words(pd: Path) -> set[str]:
    import character_identity
    return {w for n in character_identity._book_cast_names(pd) for w in _words(n)}


_SAME = {"tv": {"television"}, "television": {"tv"}, "sofa": {"couch"}, "couch": {"sofa"}, "screen": {"viewscreen"},
         "viewscreen": {"screen"}, "mug": {"cup"}, "cup": {"mug"}, "ship": {"spaceship", "starship"},
         "spaceship": {"ship", "starship"}, "starship": {"ship", "spaceship"}}


def _head_noun(name: str) -> str:
    """The object a prop name is ("cold tea mug on the table" -> mug, "block of yellow cheese" -> cheese,
    "Rex's cheese toy" -> toy)."""
    name = re.sub(r"\s*\([^)]*\)", "", str(name or ""))      # "Wooden Toybox (closed)" is the toybox
    t = re.split(r"(?i)\s+(?:on|with|in|by|from|at|that|which|near|under|over|beside|inside)\s+", name)[0]
    m = re.match(r"(?i)^\s*(?:a\s+|the\s+)?(?:block|piece|slice|pile|stack|cup|glass|bowl|bottle|box|bag|jar)s?\s+of\s+(.+)$", t)
    if m:
        t = m.group(1)
    w = [x for x in _words(t) if x not in _PROP_STOP]
    return w[-1] if w else ""


def _plural_ok(w: str, pool: set[str]) -> bool:
    return w in pool or w.rstrip("s") in pool or f"{w}s" in pool or f"{w}es" in pool


def invented_props(pd: Path, sl: dict) -> list[dict[str, Any]]:
    """[{scene, shot, prop}] for each shot prop that is neither a Step 10 prop or set, nor a cast member, nor named in
    the scene's screenplay text or its locked set. The shot writer may only film what the script and Step 10 have."""
    out = []
    cast = _cast_words(pd)                                  # "Max action figure" is Max
    cache: dict[str, tuple[set[str], list[set[str]]]] = {}
    for sc in sl.get("scenes") or []:
        sid = str(sc.get("id") or "")
        if sid not in cache:
            cache[sid] = _allowed_words(pd, sid)
        script, items = cache[sid]
        script = script | set(_words(f"{sc.get('set_visual_description') or ''} {sc.get('heading') or ''}"))   # the locked set
        for i, sh in enumerate(sc.get("shots") or [], 1):
            for p in sh.get("props") or []:
                head = _head_noun(p)
                if not head or cast & set(_words(p)):
                    continue
                pool = {head} | _SAME.get(head, set())
                if any(_plural_ok(x, script) for x in pool):
                    continue
                if any(any(_plural_ok(x, it) for x in pool) for it in items):
                    continue
                out.append({"scene": sid, "shot": int(sh.get("n") or i), "prop": str(p)})
    return out


def props_without_entry(pd: Path, sl: dict) -> dict[str, list[str]]:
    """{prop: [shot ids]} for the shot props the script has and Step 10 has not: nothing says how they look, so each
    shot draws them otherwise. Cast members, and things that are part of the scene's set, are not props."""
    cast = _cast_words(pd)
    invented = {(b["scene"], b["shot"], b["prop"]) for b in invented_props(pd, sl)}
    out: dict[str, list[str]] = {}
    cache: dict[str, list[set[str]]] = {}
    for sc in sl.get("scenes") or []:
        sid = str(sc.get("id") or "")
        items = cache.setdefault(sid, _allowed_words(pd, sid)[1])
        here = set(_words(str(sc.get("set_visual_description") or "")))
        for i, sh in enumerate(sc.get("shots") or [], 1):
            n = int(sh.get("n") or i)
            for p in sh.get("props") or []:
                head = _head_noun(p)
                pool = {head} | _SAME.get(head, set())
                if not head or cast & set(_words(p)) or (sid, n, str(p)) in invented or any(_plural_ok(x, here) for x in pool):
                    continue
                if not any(any(_plural_ok(x, it) for x in pool) for it in items):
                    out.setdefault(str(p), []).append(f"{sid}-{n:02d}")
    return out


def drop_invented_props(pd: Path, sl: dict) -> list[dict[str, Any]]:
    """Take invented props out of the shots' prop lists (the keyframe is drawn from that list and the references
    picked by it). Returns what was dropped."""
    bad = invented_props(pd, sl)
    gone = {(b["scene"], b["shot"], b["prop"]) for b in bad}
    for sc in sl.get("scenes") or []:
        for i, sh in enumerate(sc.get("shots") or [], 1):
            n = int(sh.get("n") or i)
            if sh.get("props"):
                sh["props"] = [p for p in sh["props"] if (str(sc.get("id") or ""), n, str(p)) not in gone]
    return bad


# ------------------------------------------------------------------------------------------ each line's shot (#9)
def line_shots(pd: Path, sl: dict | None = None) -> dict[tuple[str, int], str]:
    """{(scene id, 1-based line number): shot id} for the screenplay's spoken lines: each line goes to the shot that
    speaks it, in the screenplay's order (a line never goes to a shot before the one of the line before it). The mix
    places a line at the start of its shot; it used to guess by fuzzy text and spread the rest through the scene."""
    import shot_list
    sl = sl if sl is not None else shot_list.load(pd)
    by = {str(sc.get("id")): sc for sc in sl.get("scenes") or [] if isinstance(sc, dict)}
    out: dict[tuple[str, int], str] = {}
    for s in screenplay_scenes(pd):
        sc = by.get(s["id"])
        if not sc:
            continue
        shots = [(int(sh.get("n") or i), [_words(t) for t in _shot_lines(sh)])
                 for i, sh in enumerate(sc.get("shots") or [], 1) if isinstance(sh, dict)]
        floor = 0
        for idx, line in enumerate(s["lines"], 1):
            lw = _words(line)
            best, best_n = 0.0, 0
            for n, spoken in shots:
                if n < floor:
                    continue
                for w in spoken:
                    score = min(_covers(lw, w), 1.0) * 0.7 + _covers(w, lw) * 0.3
                    if score > best:
                        best, best_n = score, n
            if best_n and best >= 0.6:
                out[(s["id"].upper(), idx)] = f"{s['id'].upper()}-{best_n:02d}"
                floor = best_n
    return out


WORDS_PER_SECOND = 2.6          # unhurried film dialogue; a child's line or a shout is no faster


def fit_lines(sl: dict) -> list[dict[str, Any]]:
    """Make each shot at least as long as the lines spoken in it (5 s lines on 3-4 s shots played over
    the next shot). Returns [{scene, shot, from, to}] of the shots made longer."""
    out = []
    for sc in sl.get("scenes") or []:
        for i, sh in enumerate(sc.get("shots") or [], 1):
            n_words = sum(len(_words(t)) for t in _shot_lines(sh))
            if not n_words:
                continue
            need = round(n_words / WORDS_PER_SECOND + 0.6, 1)
            try:
                have = float(sh.get("seconds") or 0)
            except (TypeError, ValueError):
                have = 0.0
            if have < need:
                sh["seconds"] = need
                out.append({"scene": str(sc.get("id")), "shot": int(sh.get("n") or i), "from": have, "to": need})
    return out
