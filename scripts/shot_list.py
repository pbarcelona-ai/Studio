#!/usr/bin/env python3
"""The director's breakdown and the shot list (BOOK_TO_SCREEN_BUILD.md Sections 3.3 and 6, milestone M4).

  python3 shot_list.py <project> [--engine claude|... |fake] [--model M] [--force]

Per scene of the screenplay, the Director, the Cinematographer (DP) and the Editor write together:
  breakdown  {intent, emotional_beat, blocking, performance}: the director's notes, using the characters' personality profiles
  shots      [{n, type, lens_mm, height, angle, movement, composition, lighting, blocking, action, expression, dialogue, sound, seconds,
               transition, priority 1-3, characters[], props[], source: ai | footage}]
Then the critique loop of Section 3.3: the Script Supervisor checks continuity against the continuity book (wardrobe, props, injuries, time
of day, screen direction) and the fixes are applied; the Editor checks the pacing (runtime against the target) and the shot lengths are fitted.
The result is projects/books/<book>/shots/shotlist.json; each scene's answer is cached, so a re-run only redoes scenes that changed.
The page edits it (edit_shot / move_shot / delete_shot / add_shot) and the owner approves it (gates.py, step "shotlist").
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation  # noqa: E402
import continuity_book  # noqa: E402
import crew  # noqa: E402
import production  # noqa: E402
import screenplay  # noqa: E402
from studio_app import step_home

SHOT_TYPES = ("ECU", "CU", "MCU", "MS", "MLS", "LS", "ELS", "WS", "OTS", "POV", "INSERT", "TWO SHOT", "GROUP")
HEIGHTS = ("ground", "low", "eye", "shoulder", "high", "overhead")
MOVES = ("static", "pan", "tilt", "dolly in", "dolly out", "truck", "crane", "handheld", "steadicam", "zoom", "push in", "pull out", "tracking")
TRANSITIONS = ("cut", "dissolve", "match cut", "smash cut", "fade in", "fade out", "whip pan", "j-cut", "l-cut")
# what moves in a shot, for the clip's physics (studio_app.video_prompt_audit.PHYSICS_KINDS); "still" = nothing
MOTION_KINDS = ("still", "walk", "run", "jump", "fall", "sit", "hold", "throw", "door", "fly", "animal", "vehicle",
                "rail_train", "liquid", "fire", "hair", "cloth")
TEXT_FIELDS = ("composition", "lighting", "blocking", "action", "end", "expression", "dialogue", "sound", "angle")
EDITABLE = (*TEXT_FIELDS, "type", "lens_mm", "height", "movement", "seconds", "transition", "priority", "characters", "props", "source", "camera_notes")
MIN_SECONDS, MAX_SECONDS = 1.5, 12.0
PACE_TOLERANCE = 0.10
Ask = Callable[[str, str | list[str], str, Callable[[dict], None]], dict]


class ShotListError(RuntimeError):
    """The shot list cannot be made or changed as asked; the message says why."""


def path(pdir: Path) -> Path:
    return pdir / "shots" / "shotlist.json"


def load(pdir: Path) -> dict:
    try:
        d = json.loads(path(pdir).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(pdir: Path, d: dict) -> None:
    d["runtime_seconds"] = round(sum(float(s["seconds"]) for sc in d.get("scenes", []) for s in sc["shots"]), 1)
    path(pdir).parent.mkdir(parents=True, exist_ok=True)
    tmp = path(pdir).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path(pdir))


_TYPE_ALIASES: dict[str, str] = {
    "TWO-SHOT": "TWO SHOT", "2-SHOT": "TWO SHOT", "2 SHOT": "TWO SHOT",
    "GROUP SHOT": "GROUP", "CLOSE-UP": "CU", "CLOSE UP": "CU", "CLOSEUP": "CU",
    "EXTREME CLOSE-UP": "ECU", "EXTREME CLOSE UP": "ECU", "MEDIUM CLOSE-UP": "MCU", "MEDIUM CLOSE UP": "MCU",
    "MEDIUM SHOT": "MS", "MEDIUM": "MS", "MEDIUM LONG SHOT": "MLS", "MEDIUM WIDE": "MLS", "MWS": "MLS",
    "LONG SHOT": "LS", "FULL SHOT": "LS", "FS": "LS",
    "EXTREME LONG SHOT": "ELS", "EXTREME WIDE": "ELS", "EWS": "ELS", "ESTABLISHING": "ELS", "ESTABLISHING SHOT": "ELS",
    "WIDE SHOT": "WS", "WIDE": "WS", "OVER THE SHOULDER": "OTS", "OVER-THE-SHOULDER": "OTS", "OS": "OTS",
    "POINT OF VIEW": "POV", "DETAIL": "INSERT", "DETAIL SHOT": "INSERT", "CUTAWAY": "INSERT",
}

_HEIGHT_ALIASES: dict[str, str] = {
    "ground level": "ground", "floor": "ground", "floor level": "ground", "worm's eye": "ground", "worms eye": "ground", "worm eye": "ground",
    "low angle": "low", "knee": "low", "knee level": "low", "hip": "low", "hip level": "low", "table": "low", "table level": "low", "tabletop": "low", "dog": "low", "dog level": "low", "dog eye": "low",
    "eye level": "eye", "neutral": "eye", "normal": "eye", "mid": "eye", "medium": "eye", "waist": "eye", "waist level": "eye", "chest": "eye", "chest level": "eye", "child eye": "eye", "child's eye": "eye", "kid eye": "eye", "subject eye": "eye", "seated": "eye", "standing": "eye",
    "shoulder level": "shoulder", "over shoulder": "shoulder",
    "high angle": "high", "elevated": "high", "adult eye": "high", "adult's eye": "high",
    "top down": "overhead", "bird's eye": "overhead", "birds eye": "overhead", "bird eye": "overhead", "aerial": "overhead", "god's eye": "overhead", "gods eye": "overhead", "top": "overhead", "ceiling": "overhead",
}

_MOVE_ALIASES: dict[str, str] = {
    "none": "static", "still": "static", "fixed": "static", "locked": "static", "locked off": "static", "tripod": "static", "hold": "static", "stationary": "static",
    "pan left": "pan", "pan right": "pan", "panning": "pan", "whip pan": "pan", "swish pan": "pan", "pan across": "pan",
    "tilt up": "tilt", "tilt down": "tilt", "tilting": "tilt", "pedestal": "tilt", "pedestal up": "tilt", "pedestal down": "tilt",
    "dolly": "dolly in", "dolly forward": "dolly in", "push": "push in", "creep in": "push in", "move in": "push in", "drift in": "push in",
    "dolly back": "dolly out", "dolly backward": "dolly out", "pull": "pull out", "pull back": "pull out", "drift out": "pull out", "retreat": "pull out",
    "lateral": "truck", "sideways": "truck", "truck left": "truck", "truck right": "truck", "slide": "truck", "slider": "truck", "dolly lateral": "truck",
    "boom": "crane", "boom up": "crane", "boom down": "crane", "jib": "crane", "jib up": "crane", "jib down": "crane", "crane up": "crane", "crane down": "crane", "rise": "crane", "rising": "crane", "descend": "crane", "descending": "crane", "swoop": "crane", "elevation": "crane",
    "hand held": "handheld", "shaky": "handheld", "shake": "handheld", "camera shake": "handheld", "rumble": "handheld", "vibrating": "handheld", "vibration": "handheld",
    "steadycam": "steadicam", "gimbal": "steadicam", "stabilized": "steadicam", "floating": "steadicam",
    "zoom in": "zoom", "zoom out": "zoom", "crash zoom": "zoom", "snap zoom": "zoom", "dolly zoom": "zoom", "zooming": "zoom",
    "track": "tracking", "follow": "tracking", "following": "tracking", "orbit": "tracking", "orbiting": "tracking", "arc": "tracking", "arcing": "tracking", "circle": "tracking", "circling": "tracking", "drift": "tracking", "drifting": "tracking", "glide": "tracking", "gliding": "tracking", "sweep": "tracking", "sweeping": "tracking", "dolly track": "tracking",
}

_TRANSITION_ALIASES: dict[str, str] = {
    "": "cut", "none": "cut", "hard cut": "cut", "straight cut": "cut", "standard cut": "cut", "direct cut": "cut", "jump cut": "cut", "cut to": "cut", "end": "cut", "end of scene": "cut",
    "match": "match cut", "graphic match": "match cut", "visual match": "match cut", "audio match": "match cut", "sound match": "match cut",
    "smash": "smash cut", "impact cut": "smash cut", "hard smash cut": "smash cut",
    "cross dissolve": "dissolve", "crossfade": "dissolve", "cross fade": "dissolve", "lap dissolve": "dissolve", "fade": "dissolve", "morph": "dissolve", "soft dissolve": "dissolve",
    "fade from black": "fade in", "fade up": "fade in", "iris in": "fade in",
    "fade to black": "fade out", "fade to white": "fade out", "fade down": "fade out", "iris out": "fade out", "wipe": "fade out", "iris": "fade out",
    "swish pan": "whip pan", "whip": "whip pan",
    "j cut": "j-cut", "jcut": "j-cut",
    "l cut": "l-cut", "lcut": "l-cut",
}

_MODIFIER_WORDS_RE = re.compile(r"\b(?:slow|slowly|gentle|gently|subtle|subtly|slight|slightly|smooth|smoothly|quick|quickly|fast|rapid|gradual|gradually|micro|very|soft|softly|steady|steadily|dramatic|sweeping|slight|tight|wide)\b")


def _norm_spaces(val: str) -> str:
    return " ".join(re.sub(r"[-_/]+", " ", str(val or "").lower()).split())


def _normalize_type(raw: object) -> str:
    t = " ".join(str(raw or "").upper().split())
    if t in SHOT_TYPES:
        return t
    if t in _TYPE_ALIASES:
        return _TYPE_ALIASES[t]
    cleaned = t.replace("-", " ")
    if cleaned in SHOT_TYPES:
        return cleaned
    return _TYPE_ALIASES.get(cleaned, t)


def _normalize_height(raw: object) -> str:
    h = str(raw or "eye").lower().strip()
    if h in HEIGHTS:
        return h
    norm = _norm_spaces(h)
    if norm in HEIGHTS:
        return norm
    if norm in _HEIGHT_ALIASES:
        return _HEIGHT_ALIASES[norm]
    stripped = " ".join(_MODIFIER_WORDS_RE.sub(" ", norm).split())
    if stripped in HEIGHTS:
        return stripped
    if stripped in _HEIGHT_ALIASES:
        return _HEIGHT_ALIASES[stripped]
    # Check phrase prefixes/suffixes like "eye level with Tommy"
    for cand in (*HEIGHTS, *_HEIGHT_ALIASES):
        if norm.startswith(cand + " ") or norm.endswith(" " + cand):
            return cand if cand in HEIGHTS else _HEIGHT_ALIASES[cand]
    return h


def _normalize_move(raw: object) -> str:
    mv = str(raw or "static").lower().strip()
    if mv in MOVES:
        return mv
    # If compound movement ("dolly in and tilt up", "slow pan / tracking"), evaluate primary phrase first
    primary = re.split(r"\s*(?:,|/|&|\+|\band\b|\bto\b|\binto\b|\bwith\b)\s*", mv, maxsplit=1)[0].strip()
    for candidate in (mv, primary):
        norm = _norm_spaces(candidate)
        if norm in MOVES:
            return norm
        if norm in _MOVE_ALIASES:
            return _MOVE_ALIASES[norm]
        stripped = " ".join(_MODIFIER_WORDS_RE.sub(" ", norm).split())
        if stripped in MOVES:
            return stripped
        if stripped in _MOVE_ALIASES:
            return _MOVE_ALIASES[stripped]
        for key in (*MOVES, *_MOVE_ALIASES):
            if stripped.startswith(key + " ") or stripped.endswith(" " + key):
                return key if key in MOVES else _MOVE_ALIASES[key]
    return mv


def _normalize_transition(raw: object) -> str:
    tr = str(raw or "cut").lower().strip()
    if tr in TRANSITIONS:
        return tr
    norm = _norm_spaces(tr)
    if norm in TRANSITIONS:
        return norm
    if norm in _TRANSITION_ALIASES:
        return _TRANSITION_ALIASES[norm]
    stripped = " ".join(_MODIFIER_WORDS_RE.sub(" ", norm).split())
    if stripped in TRANSITIONS:
        return stripped
    if stripped in _TRANSITION_ALIASES:
        return _TRANSITION_ALIASES[stripped]
    return tr


# ---------------------------------------------------------------------------------------------- checking one shot
# a dialogue field that only says there is no new line: "(continuation … no new lines)", "none", "no dialogue", "—"
_NOT_SPOKEN_RE = re.compile(r"(?is)^\s*(?:\([^()]*\)|\[[^\[\]]*\]|none\.?|n/?a|no (?:new )?(?:dialogue|lines?)\.?|"
                            r"silen(?:t|ce)\.?|[-–—.\s]*)\s*$")


def _strip_notes(text: str) -> str:
    import cast_records
    return cast_records.strip_notes(text)       # an auditor's [question] in a shot's action is never drawn


def clean_shot(s: dict, n: int) -> dict:
    """A checked shot (ValueError says what is wrong, for the AI or for the page)."""
    if not isinstance(s, dict):
        raise ValueError("every shot is an object")
    t = _normalize_type(s.get("type", ""))
    if t not in SHOT_TYPES:
        raise ValueError(f"shot type {t!r} must be one of {', '.join(SHOT_TYPES)}")
    try:
        raw_lens = str(s.get("lens_mm", 0)).lower().replace("mm", "").strip()
        raw_secs = str(s.get("seconds", 0)).lower().removesuffix("sec").removesuffix("s").strip()
        lens = int(float(raw_lens))
        secs = float(raw_secs)
        prio = int(s.get("priority", 2))
    except (TypeError, ValueError):
        raise ValueError("lens_mm, seconds and priority are numbers") from None
    if not 8 <= lens <= 600:
        raise ValueError("lens_mm is the focal length in mm (8-600)")
    if not MIN_SECONDS <= secs <= 60:
        raise ValueError(f"seconds is the shot's length ({MIN_SECONDS}-60)")
    if prio not in (1, 2, 3):
        raise ValueError("priority is 1 (must have), 2 or 3 (nice to have)")
    h = _normalize_height(s.get("height", "eye"))
    mv = _normalize_move(s.get("movement", "static"))
    tr = _normalize_transition(s.get("transition", "cut"))
    if h not in HEIGHTS or mv not in MOVES or tr not in TRANSITIONS:
        raise ValueError(
            f"invalid camera/transition (got height={h!r}, movement={mv!r}, transition={tr!r}): "
            f"height is one of {', '.join(HEIGHTS)}; movement one of {', '.join(MOVES)}; transition one of {', '.join(TRANSITIONS)}"
        )
    if not str(s.get("action", "")).strip():
        raise ValueError("every shot says what happens in it ('action')")
    src = str(s.get("source", "ai")).lower()
    if src not in ("ai", "footage"):
        raise ValueError("source is ai or footage")
    lists = {k: [str(x)[:60] for x in s.get(k, []) if str(x).strip()] if isinstance(s.get(k, []), list) else [] for k in ("characters", "props")}
    out = {"n": n, "type": t, "lens_mm": lens, "height": h, "angle": str(s.get("angle", "straight"))[:60], "movement": mv,
           **{k: _strip_notes(" ".join(str(s.get(k, "")).split()))[:600] for k in TEXT_FIELDS if k != "angle"}, "seconds": round(secs, 1), "transition": tr,
           "priority": prio, **lists, "source": src}
    if _NOT_SPOKEN_RE.match(out["dialogue"]):
        out["dialogue"] = ""                      # a note about speech is not speech (lip-sync and the mix read this field)
    cam_notes = " ".join(str(s.get("camera_notes", "")).split())[:600]
    if cam_notes:
        out["camera_notes"] = cam_notes
    seen = " ".join(str(out.get(k) or "") for k in ("composition", "blocking", "action"))
    out["characters"] = [c for c in out["characters"] if not off_screen(c, seen)]
    # motion: only the fixed kinds; framing: a partial view, kept out of the names ("THE GIRL (hand only)" became a
    # new character with its own face)
    raw_motion = s.get("motion")
    if isinstance(raw_motion, str):
        raw_motion = re.split(r"[,;/ ]+", raw_motion)
    if isinstance(raw_motion, list):
        out["motion"] = list(dict.fromkeys(str(m).strip().lower() for m in raw_motion if str(m).strip().lower() in MOTION_KINDS))
    framing = {str(k)[:60]: " ".join(str(v).split())[:60] for k, v in (s.get("framing") or {}).items()
               if str(k).strip() and str(v).strip()} if isinstance(s.get("framing"), dict) else {}
    names: list[str] = []
    for c in out["characters"]:
        m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", c)
        if m and m.group(1).strip() and not _NOT_SHOWN_NOTE.search(m.group(2)):
            framing.setdefault(m.group(1).strip(), m.group(2).strip())
            c = m.group(1).strip()
        if c not in names:
            names.append(c)
    out["characters"] = names
    if framing:
        out["framing"] = framing
    return out


# a note that the character is not seen ("(O.S.)", "(shadow only)"): it stays with the name, as Step 18 reads it
_NOT_SHOWN_NOTE = re.compile(r"(?i)\b(?:o\.\s?s|v\.\s?o|off[- ]?(?:screen|camera)|shadow|silhouette|voice|heard|"
                             r"reflection|offstage)\b")


_OFF = r"(?:off[- ]?(?:screen|camera|frame)|o\.\s?s\.|out\s+of\s+(?:frame|shot|view))"


def off_screen(name: str, text: str) -> bool:
    """Does the shot say this character is not in the picture ("facing left toward Sal (off-screen)", "Sal, out of
    frame", "the off-screen Sal")? Listed in `characters` anyway, Sal was drawn into June's close-up as its subject,
    June turned her back to the lens and lip-sync found no face (Diner test)."""
    titles = {"the", "mr", "mrs", "ms", "miss", "dr", "agent", "captain", "officer", "sir", "lady", "lord", "aunt", "uncle"}
    words = [x for x in re.findall(r"[A-Za-z][\w'-]*", str(name or "")) if x.lower().rstrip(".") not in titles]
    if not words:
        return False
    # the whole name, or the given name of a longer one ("Teo" for "Teo Delgado"); never a common word of it
    # ("Mother" of "Zib's Mother", "Man" of "Old Man"), which would drop a visible character for someone else
    forms = [r"\s+".join(re.escape(x) for x in words)]
    if len(words) > 1 and not words[0].lower().endswith("'s") and words[0][:1].isupper() and words[0].lower() not in (
            "old", "young", "little", "big", "tall", "short", "fat", "thin", "the"):
        forms.append(re.escape(words[0]))
    w = "(?:" + "|".join(forms) + ")"
    return bool(re.search(rf"(?i)\b{w}\b(?:'s)?[\s,(]*(?:is\s+|stays\s+|remains\s+|now\s+)?{_OFF}", text)
                or re.search(rf"(?i){_OFF}[\s,]+(?:\w+\s+){{0,2}}{w}\b", text))


def check_scene_reply(d) -> None:
    if not isinstance(d, dict) or not isinstance(d.get("breakdown"), dict) or not isinstance(d.get("shots"), list) or not d["shots"]:
        raise ValueError('reply with {"breakdown": {...}, "shots": [...]} and at least one shot')
    for k in ("intent", "emotional_beat", "blocking", "performance"):
        if not str(d["breakdown"].get(k, "")).strip():
            raise ValueError(f"the breakdown needs '{k}'")
    for i, s in enumerate(d["shots"], 1):
        clean_shot(s, i)


# what local models call the note when they do not call it 'issue'
_ISSUE_KEYS = ("issue", "description", "problem", "note", "reason", "error", "message", "detail", "details", "text")


def _issue_text(i) -> str:
    if isinstance(i, str):
        return i.strip()
    if not isinstance(i, dict):
        return ""
    for k in _ISSUE_KEYS:
        v = i.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def check_continuity_reply(d) -> None:
    """Only the shape is required: one note without its text (a local model wrote {"scene", "shot", "field", "value"} and
    left 'issue' out) cost the whole shot list after every scene was written (test_project2, 2026-12-19). Such notes are
    read with the text under another name, or dropped, in continuity_check."""
    if isinstance(d, dict) and isinstance(d.get("issues"), dict):
        d["issues"] = [d["issues"]]
    if not isinstance(d, dict) or not isinstance(d.get("issues"), list):
        raise ValueError('reply with {"issues": [...]} (an empty list when everything matches)')


# ---------------------------------------------------------------------------------------------- writing it
def _read_json_dict(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _norm_key(s: str) -> str:
    s2 = re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()
    return re.sub(r"^(?:the|a|an)\s+", "", s2).strip()


def _load_deleted_set_keys(pdir: Path) -> set[str]:
    deleted: set[str] = set()
    for fname in ("sets_deleted.json", "sets_state.json"):
        doc = _read_json_dict(pdir / fname)
        raw_del = doc.get("deleted")
        if isinstance(raw_del, list):
            for x in raw_del:
                s = str(x or "").strip().lower()
                if s:
                    deleted.add(s)
    return deleted


def _load_live_props_backdrops(pdir: Path) -> tuple[list[dict], list[dict]]:
    """Return (live_props, live_backdrops) from Step 02 `props_backdrops.json`."""
    pb_doc = _read_json_dict(pdir / "props_backdrops.json")
    props_out: list[dict] = []
    backdrops_out: list[dict] = []
    for it in pb_doc.get("items") or []:
        if not isinstance(it, dict):
            continue
        iname = str(it.get("name") or "").strip()
        iprompt = str(it.get("prompt") or "").strip()
        if not iname:
            continue
        entry = {"name": iname, "token": iprompt}
        if str(it.get("kind") or "prop").strip().lower() == "backdrop":
            backdrops_out.append(entry)
        else:
            props_out.append(entry)
    return props_out, backdrops_out


def live_continuity_book(pdir: Path, book: dict) -> dict:
    """Overlay live Step 11 Cast, Step 10 Props/Backdrops, and Step 13 Deleted Sets onto `book`."""
    removed = continuity_book._load_cast_removed(pdir)
    deleted_sets = _load_deleted_set_keys(pdir)

    # 1. Live Step 11 Cast dossiers + cast_removed.json
    chars_by_key: dict[str, dict] = {}
    ordered_keys: list[str] = []
    for c in book.get("characters") or []:
        if not isinstance(c, dict):
            continue
        cname = str(c.get("name") or "").strip()
        if not cname or cname.lower() in removed:
            continue
        ck = cname.lower()
        chars_by_key[ck] = dict(c)
        ordered_keys.append(ck)

    import contextlib

    with contextlib.suppress(Exception):
        import character_tokens

        for ch in character_tokens.list_characters(pdir.name) or []:
            if not isinstance(ch, dict):
                continue
            cname = str(ch.get("name") or "").strip()
            if not cname or cname.lower() in removed:
                continue
            full_ch = character_tokens.load_character(pdir.name, cname) or ch
            tok = str(full_ch.get("visual_token") or full_ch.get("description") or "").strip()
            ck = cname.lower()
            if ck in chars_by_key:
                if tok:
                    chars_by_key[ck]["token"] = tok
            elif tok:
                chars_by_key[ck] = {"name": cname, "token": tok, "personality": {}}
                ordered_keys.append(ck)

    # 2. Live Step 10 Props & Backdrops + Step 13 Deleted Sets
    live_props, live_backdrops = _load_live_props_backdrops(pdir)
    props_by_key: dict[str, dict] = {}
    prop_keys: list[str] = []
    for p in book.get("props") or []:
        if not isinstance(p, dict):
            continue
        pname = str(p.get("name") or "").strip()
        nk = _norm_key(pname)
        if nk:
            props_by_key[nk] = dict(p)
            prop_keys.append(nk)
    for lp in live_props:
        nk = _norm_key(lp["name"])
        if not nk:
            continue
        if nk in props_by_key:
            if lp["token"]:
                props_by_key[nk]["token"] = lp["token"]
        else:
            props_by_key[nk] = dict(lp)
            prop_keys.append(nk)

    locs_by_key: dict[str, dict] = {}
    loc_keys: list[str] = []
    for loc in book.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        lname = str(loc.get("name") or "").strip()
        nk = _norm_key(lname)
        if not lname or lname.lower() in deleted_sets or nk in deleted_sets:
            continue
        if nk:
            locs_by_key[nk] = dict(loc)
            loc_keys.append(nk)
    for lb in live_backdrops:
        nk = _norm_key(lb["name"])
        if not nk or lb["name"].lower() in deleted_sets or nk in deleted_sets:
            continue
        if nk in locs_by_key:
            if lb["token"]:
                locs_by_key[nk]["token"] = lb["token"]
        else:
            locs_by_key[nk] = dict(lb)
            loc_keys.append(nk)

    out = dict(book)
    out["characters"] = [chars_by_key[k] for k in ordered_keys]
    out["props"] = [props_by_key[k] for k in prop_keys]
    out["locations"] = [locs_by_key[k] for k in loc_keys]
    return out


def _scene_wardrobe_context(pdir: Path, sc: dict) -> str:
    """Resolve live per-scene wardrobe overrides from Step 09 `wardrobe_states.json` and `cast_lock.json`."""
    sid = str(sc.get("id") or "").strip().upper()
    blk_loc = _norm_key(str((sc.get("block") or {}).get("location") or ""))
    lines: list[str] = []

    try:                                                   # one row per outfit, numbered by first scene, from Step 09
        import continuity_book as _cbw
        _cbw.write_scene_wardrobe(pdir)
    except Exception:  # noqa: BLE001 - the file as it is still works
        pass
    raw_ws = _read_json_dict(step_home.data_file(pdir, "wardrobe_states.json"))
    for cname, states in raw_ws.items():
        if not isinstance(states, list):
            continue
        for st in states:
            if not isinstance(st, dict):
                continue
            w_desc = str(st.get("wardrobe") or "").strip()
            if not w_desc:
                continue
            st_scenes = str(st.get("scenes") or "").upper()
            st_loc = _norm_key(str(st.get("location") or ""))
            matched = bool(sid and sid in st_scenes) or bool(blk_loc and st_loc and (st_loc in blk_loc or blk_loc in st_loc))
            if matched:
                lines.append(f"- SCENE WARDROBE OVERRIDE ({cname}): {w_desc}")
                break

    raw_lock = _read_json_dict(pdir / "cast_lock.json")
    scene_lock = (raw_lock.get("scenes") or {}).get(sid) if isinstance(raw_lock.get("scenes"), dict) else None
    if isinstance(scene_lock, dict) and isinstance(scene_lock.get("characters"), dict):
        for cname, cdata in scene_lock["characters"].items():
            tok = str((cdata or {}).get("token") or "").strip() if isinstance(cdata, dict) else ""
            if tok:
                lines.append(f"- LOCKED CAST APPEARANCE ({cname}): {tok}")

    return "\n".join(lines)


def scenes_of(pdir: Path) -> list[dict]:
    plan = adaptation.load(pdir) or {}
    try:
        blocks = {i: s.get("block", {}) for i, s in enumerate(json.loads((pdir / "readin" / "screenplay.json").read_text(encoding="utf-8"))["scenes"], 1)}
    except (OSError, ValueError, KeyError):
        blocks = {}
    out = []
    for i, s in enumerate(plan.get("scenes", []), 1):
        sc = screenplay.load_scene(pdir, s["id"])
        if sc:
            # Never inherit stale readin/screenplay.json block.wardrobe (even on unedited scenes);
            # always prefer Step 07 adaptation.json location/characters/time_of_day.
            cand_blk = blocks.get(i)
            raw_blk: dict = cand_blk if (not sc.get("edited") and isinstance(cand_blk, dict)) else {}
            blk = {
                "characters": s.get("characters") or raw_blk.get("characters") or [],
                "location": s.get("location") or raw_blk.get("location") or "",
                "time_of_day": s.get("time_of_day") or raw_blk.get("time_of_day") or "",
            }
            out.append({"id": s["id"], "heading": sc["heading"], "elements": sc["elements"], "seconds": float(s.get("seconds", 30)),
                        "block": blk})
    if not out:
        raise ShotListError("There is no screenplay yet: press Read it in first.")
    return out


def people(book: dict, wardrobe_context: str = "") -> str:
    base = "\n".join(
        f"- {c['name']}: {c['token']}. Personality: " + "; ".join(f"{k} {v}" for k, v in (c.get("personality") or {}).items())
        for c in book.get("characters", [])
    )
    return f"{base}\n{wardrobe_context}".strip() if wardrobe_context else base


def scene_set_and_props_context(pdir: Path, sc: dict, book: dict) -> str:
    """Resolve locked Step 13 baselined set descriptions + Step 09 location/prop tokens for a scene."""
    heading_low = str(sc.get("heading") or "").lower()
    blk_loc = str((sc.get("block") or {}).get("location") or "").lower()
    match_blob = f"{heading_low} {blk_loc}".strip()
    deleted_sets = _load_deleted_set_keys(pdir)
    live_props, live_backdrops = _load_live_props_backdrops(pdir)

    lines: list[str] = []
    matched_set = False
    sc_path = pdir / "sets_custom.json"
    if sc_path.is_file():
        sets_custom = _read_json_dict(sc_path)
        for sk, sv in sets_custom.items():
            if not isinstance(sv, dict):
                continue
            nk = _norm_key(sk)
            if str(sk).strip().lower() in deleted_sets or nk in deleted_sets:
                continue
            if nk and (nk in _norm_key(match_blob) or _norm_key(blk_loc) == nk):
                desc = str(sv.get("description") or "").strip()
                light = str(sv.get("lighting") or "").strip()
                if desc:
                    lines.append(f"- LOCKED BASELINED SET ({sk}): {desc}")
                    matched_set = True
                if light:
                    lines.append(f"- LOCKED SET LIGHTING: {light}")
                if matched_set:
                    break

    if not matched_set:
        for loc in list(book.get("locations", []) or []) + live_backdrops:
            if not isinstance(loc, dict):
                continue
            lname = str(loc.get("name") or "").strip()
            ltok = str(loc.get("token") or "").strip()
            nk = _norm_key(lname)
            if lname.lower() in deleted_sets or nk in deleted_sets:
                continue
            if nk and ltok and (nk in _norm_key(match_blob) or _norm_key(blk_loc) == nk):
                lines.append(f"- LOCKED LOCATION ({lname}): {ltok}")
                break

    merged_props: dict[str, dict] = {}
    for p in list(book.get("props") or []) + live_props:
        if not isinstance(p, dict) or not str(p.get("name") or "").strip():
            continue
        nk = _norm_key(p["name"])
        if nk:
            prev = merged_props.get(nk) or {}
            merged_props[nk] = {"name": p["name"], "token": p.get("token") or prev.get("token", "")}
    props = list(merged_props.values())
    if props:
        lines.append("- LOCKED PROPS: " + "; ".join(f"{p['name']}: {p.get('token', '')}" for p in props[:14]))

    return "\n".join(lines) if lines else "- Follow the screenplay heading and continuity book strictly; do not invent missing furniture or windows."


SCENE_PROMPT = """Break down scene {n} of {of} and write its shot list. First the director's breakdown (intent, emotional beat, blocking,
performance notes using the characters' personalities), then the shots: shot type ({types}), lens in mm, camera height ({heights}), angle,
movement ({moves}), composition, lighting setup, blocking, action, expression, the dialogue spoken in the shot, sound, length in seconds,
transition to the next shot ({transitions}), priority (1 must have, 3 nice to have), characters and props in frame, and source "ai" (or
"footage" when the owner's own footage will be used). The shots together run about {seconds} seconds. {shot_budget} {rules}
STRICT CONTINUITY RULES:
- WARDROBE LOCK: Every character must keep their exact, singular locked outfit and exact clothing colours from the continuity book across every shot in this scene (never change or improvise clothing mid-scene; an outfit change belongs in a new scene).
- LOCATION LOCK: Keep every shot strictly anchored in this scene's single locked location, spatial layout, and background props; characters stay in this location until a scene transition explicitly moves them to the next scene's location.
- PROP PERSISTENCE & ROOM BOUNDARIES: Never introduce a prop (e.g. box, newspaper, coat, bowl, mug) in one shot and make it vanish in the next shot showing the same area, and never contradict your own shot (e.g. never put a coat on an "empty/bare hook"). Keep room-specific props (like a dog bowl at a kitchen threshold) in their proper room — never teleport them into the living room rug or change their size across shots.
- GROUNDED SURFACES & REAL-WORLD SCALE: Place every small prop (mug, bowl, remote, book) solidly ON a real furniture surface that exists in the room (never invent missing tables or drop mugs on the floor). State realistic relative sizes between adults (~5'4"-5'10"), young children (~3'6", waist-high to adults), dogs (~2 ft at shoulder, knee-high to adults — NEVER write "fills the frame" for a dog/child beside an adult), and small props (~4-inch mug, ~8-inch dog bowl).
- COVERAGE STANDARD: Open the scene on a wide or establishing shot (WS/LS/EWS) that shows the geography; cover conversations with medium shots, two-shots or over-the-shoulder (OTS) angles; give emotional turns, reactions and important objects a close-up or insert; give every shot its size, angle, camera movement, action, seconds, sound and characters; keep at most 2 characters and at most 2 interactive props in a shot; one clear camera movement per shot; plan overlapping action and cutaways so every cut is motivated.
- WHAT THE CAMERA SEES: "action", "composition" and "blocking" say only what is visible; every sound goes in "sound" (never "boots crunch" or "a motor whirs" in the action). "characters" lists cast names exactly as the continuity book writes them, nothing else; a partial view goes in "framing" ({{"THE GIRL": "hand only"}}), never in the name.
- NO LOOKS IN THE ACTION: "action", "blocking", "composition" and "end" never say how a character, set or prop looks (body parts, materials, colours, clothes): the approved reference pictures show that, and words that differ from them change the character. Name them and say where they are and what they do ("The robot steps toward the planter", not "the rusted robot shuffles on its rubber treads").
- END FRAME: "end" is one sentence saying what the LAST frame of the shot shows once its action is done (where each character is, their pose, what changed): only what can be seen, no movement words ("The robot stands at the parapet, both arms raised over the sunflower."). The clip is animated from the first frame to that last frame.
- MOTION: "motion" lists what physically moves in the shot, from: {motion_kinds}. "walk"/"run" only for a person or animal moving on foot, "vehicle" only for a car/cart/bike that drives, "fly" only for something airborne, "liquid" for water/rain/oil that moves, "hold" for an object held in a hand; ["still"] when nothing but small gestures move.
- SMOOTH FLOW & STORYLINE BRIDGES: Sequence shots for effortless visual rhythm and clear spatial continuity; when opening or closing a scene that jumps to or from a parallel storyline, choose a deliberate transition (match cut, L-cut/J-cut sound bridge, or clean establishing shot) so the cut flows smoothly.
Reply as JSON: {{"breakdown": {{"intent": "...", "emotional_beat": "...", "blocking": "...", "performance": "..."}}, "shots": [{{"type": "WS",
"lens_mm": 24, "height": "eye", "angle": "straight", "movement": "static", "composition": "...", "lighting": "...", "blocking": "...",
"action": "...", "end": "...", "expression": "...", "dialogue": "", "sound": "...", "seconds": 4, "transition": "cut", "priority": 1, "characters": [],
"props": [], "framing": {{}}, "motion": ["walk"], "source": "ai"}}]}}

THE CHARACTERS (from the continuity book):
{people}

LOCKED SET & PROPS FOR THIS SCENE (match ONLY real furniture, windows, doors, and props listed here):
{set_context}

THE SCENE:
{scene}"""


def scene_key(sc: dict, book: dict, set_context: str = "", rules: str = "", wardrobe_context: str = "") -> str:
    return hashlib.sha256(
        json.dumps(
            [
                sc["heading"],
                sc["elements"],
                sc["block"],
                round(float(sc.get("seconds", 30)), 2),
                rules,
                book.get("characters", []),
                set_context,
                wardrobe_context,
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()[:16]


def screenplay_fingerprint(pdir: Path) -> dict[str, Any]:
    """Stable hash + scene count + headings of Step 08 screenplay/scene-*.json for staleness detection."""
    import hashlib
    scenes = scenes_of(pdir)
    payload = json.dumps(
        [{"id": sc.get("id"), "heading": sc.get("heading"), "elements": sc.get("elements")} for sc in scenes],
        sort_keys=True, ensure_ascii=False,
    ).encode("utf-8")
    return {
        "sha256": hashlib.sha256(payload).hexdigest()[:16],
        "scene_count": len(scenes),
        "headings": [str(sc.get("heading") or "") for sc in scenes],
    }


def is_stale_against_screenplay(pdir: Path) -> tuple[bool, str]:
    """Return (True, reason) when shots/shotlist.json was built from a different Step 08 screenplay."""
    sp_dir = pdir / "screenplay"
    if not sp_dir.is_dir() or not any(sp_dir.glob("scene-*.json")):
        return False, ""
    sl = load(pdir)
    if not sl or not sl.get("scenes"):
        return False, ""
    cur_fp = screenplay_fingerprint(pdir)
    saved_fp = sl.get("source_screenplay")
    if isinstance(saved_fp, dict) and saved_fp.get("sha256"):
        if saved_fp["sha256"] != cur_fp["sha256"]:
            return True, f"screenplay changed ({saved_fp.get('scene_count')} -> {cur_fp['scene_count']} scenes)"
        return False, ""
    if len(sl["scenes"]) != cur_fp["scene_count"]:
        return True, f"shot list has {len(sl['scenes'])} scenes vs screenplay's {cur_fp['scene_count']}"
    return False, ""


def _enforce_closed_world_scene(
    shots: list[dict],
    sc: dict,
    book: dict,
    *,
    set_text: str = "",
    allowed_props: list[str] | None = None,
) -> list[dict]:
    """Enforce closed-world faithfulness per scene:
    1) Strip hallucinated character names not in the approved Continuity Book (resolving canonical aliases).
    2) Reconcile spoken dialogue strictly to the screenplay's verbatim dialogue elements (no invented/dropped lines).
    3) Strip unscripted props not present in the scene text, set description, or approved hero props.
    """
    import cast_records
    cast = [c for c in (book.get("characters") or []) if isinstance(c, dict)]
    sc_dlg = [
        {
            "idx": k,
            "character": str(el.get("character") or "").strip(),
            "text": " ".join(str(el.get("text") or "").split()),
        }
        for k, el in enumerate(sc.get("elements") or [], start=1)
        if isinstance(el, dict) and el.get("type") == "dialogue" and str(el.get("text") or "").strip()
    ]
    # 1. Canonical cast lock
    for sh in shots:
        if cast:
            clean_chars: list[str] = []
            for raw_c in sh.get("characters") or []:
                ent = cast_records.find(cast, str(raw_c))
                if ent is not None:
                    cname = str(ent.get("name") or raw_c)
                    if cname not in clean_chars:
                        clean_chars.append(cname)
            sh["characters"] = clean_chars

    # 2. Verbatim dialogue lock (only when screenplay has dialogue elements)
    if sc_dlg:
        def _words(t: str) -> set[str]:
            return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2}

        matched_dlg: set[int] = set()
        for sh in shots:
            raw_d = str(sh.get("dialogue") or "").strip()
            if not raw_d:
                continue
            rw = _words(raw_d)
            best_i, best_sc = -1, 0.0
            for idx, d in enumerate(sc_dlg):
                dw = _words(d["text"])
                if d["text"].lower() in raw_d.lower() or raw_d.lower() in d["text"].lower():
                    score = 1.0
                else:
                    score = (len(rw & dw) / max(1, len(rw | dw))) if rw and dw else 0.0
                if score > best_sc:
                    best_sc, best_i = score, idx
            if best_i >= 0 and best_sc >= 0.4:
                matched_dlg.add(best_i)
                sh["dialogue_speaker"] = sc_dlg[best_i]["character"]
            else:
                sh["dialogue"] = ""  # drop hallucinated unscripted dialogue
        # Ensure any unplaced screenplay dialogue line is attached to a shot featuring that speaker
        for idx, d in enumerate(sc_dlg):
            if idx in matched_dlg:
                continue
            spk = d["character"]
            spk_low = re.sub(r"\s*\([^)]*\)", "", spk).strip().lower()
            target_sh = next(
                (sh for sh in shots if not str(sh.get("dialogue") or "").strip()
                 and any(spk_low in c.lower() or c.lower() in spk_low for c in (sh.get("characters") or []))),
                None,
            ) or next((sh for sh in shots if not str(sh.get("dialogue") or "").strip()), None)
            if target_sh is not None:
                target_sh["dialogue"] = d["text"]
                target_sh["dialogue_speaker"] = spk

    # 3. Prop noun lock against scene text + set description + approved hero props
    sc_blob = " ".join([
        str(sc.get("heading") or ""),
        set_text or "",
        " ".join(str(el.get("text") or "") for el in (sc.get("elements") or []) if isinstance(el, dict)),
        " ".join(str(p) for p in (allowed_props or [])),
        " ".join(str(p.get("name") if isinstance(p, dict) else p) for p in (book.get("props") or [])),
    ]).lower()
    if sc_blob.strip():
        for sh in shots:
            raw_props = sh.get("props")
            if not isinstance(raw_props, list) or not raw_props:
                continue
            kept_props: list[str] = []
            for p in raw_props:
                ps = str(p or "").strip()
                if not ps:
                    continue
                words = [w for w in re.findall(r"[a-z]{3,}", ps.lower())]
                if any(re.search(rf"\b{re.escape(w)}s?\b", sc_blob) for w in words):
                    kept_props.append(ps)
            sh["props"] = kept_props
    return shots


def write(pdir: Path, ask: Ask, say: Callable[[str], None] = print, force: bool = False, *, run_ai_audit: bool = False) -> dict:
    raw_book = continuity_book.load(pdir)
    if not raw_book.get("characters"):
        raise ShotListError("There is no continuity book yet: make it first (Continuity book card).")
    book = live_continuity_book(pdir, raw_book)
    settings = production.load(pdir)
    rules = (f"Aspect ratio {settings['aspect']}. Rating {production.RATINGS[settings['rating']]}.")
    scenes = scenes_of(pdir)
    target_total_sec = round(float(settings["target_minutes"]) * 60.0, 1)
    raw_total_sec = sum(float(sc.get("seconds", 30)) for sc in scenes)
    if target_total_sec > 0 and raw_total_sec > target_total_sec * 1.25:
        scale = target_total_sec / raw_total_sec
        for sc in scenes:
            sc["seconds"] = max(4.0, round(float(sc.get("seconds", 30)) * scale, 1))
    cache_dir = pdir / "shots" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_scenes = []
    for i, sc in enumerate(scenes, 1):
        set_ctx = scene_set_and_props_context(pdir, sc, book)
        wardrobe_ctx = _scene_wardrobe_context(pdir, sc)
        sc_secs = float(sc.get("seconds", 30))
        target_shots = max(1, min(14, round(sc_secs / 4.5)))
        min_shots = max(1, target_shots - 1)
        max_shots = max(min_shots, target_shots + 1)
        shot_budget = (
            f"SHOT COUNT & DURATION BUDGET: Write {min_shots}-{max_shots} shots (average ~4-5 seconds each, minimum 3 seconds per shot) "
            f"totaling ~{round(sc_secs)} seconds. Do NOT split this scene into rapid-fire 1-2 second micro-cuts."
        )
        key = scene_key(sc, book, set_ctx, rules=f"{rules} {shot_budget}", wardrobe_context=wardrobe_ctx)
        cache = cache_dir / f"{sc['id']}-{key}.json"
        if cache.is_file() and not force:
            d = json.loads(cache.read_text(encoding="utf-8"))
        else:
            say(f"Your director and cinematographer are breaking down scene {i} of {len(scenes)}")
            text = sc["heading"] + "\n" + "\n".join((f"{e['character']}: " if e["type"] == "dialogue" else "") + e["text"] for e in sc["elements"])
            d = ask(SCENE_PROMPT.format(n=i, of=len(scenes), types=", ".join(SHOT_TYPES), heights=", ".join(HEIGHTS), moves=", ".join(MOVES), motion_kinds=", ".join(MOTION_KINDS),
                                        transitions=", ".join(TRANSITIONS), seconds=round(sc_secs), shot_budget=shot_budget, rules=rules,
                                        people=people(book, wardrobe_ctx),
                                        set_context=set_ctx, scene=text + f"\nBLOCK: {json.dumps(sc['block'], ensure_ascii=False)}"),
                    ["director", "cinematographer", "editor"], f"shot list: scene {i}", check_scene_reply)
            cache.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        cleaned_shots = [clean_shot(s, n) for n, s in enumerate(d["shots"], 1)]
        cleaned_shots = _enforce_closed_world_scene(cleaned_shots, sc, book, set_text=set_ctx)
        # Universal shot-count budget guard across ALL film lengths: prevent rapid-fire micro-cut bloat
        # while never dropping shots that carry spoken dialogue.
        dlg_count = sum(1 for sh in cleaned_shots if str(sh.get("dialogue") or "").strip())
        hard_cap = max(max_shots + 1, dlg_count)
        if len(cleaned_shots) > hard_cap + 1:
            ranked_idx = sorted(
                range(len(cleaned_shots)),
                key=lambda idx: (0 if str(cleaned_shots[idx].get("dialogue") or "").strip() else 1,
                                 int(cleaned_shots[idx].get("priority", 2)), idx),
            )
            kept_indices = sorted(ranked_idx[:hard_cap])
            cleaned_shots = [cleaned_shots[idx] for idx in kept_indices]
            per_sec = round(max(3.0, min(8.0, sc_secs / max(1, len(cleaned_shots)))), 1)
            for new_n, sh in enumerate(cleaned_shots, 1):
                sh["n"] = new_n
                sh["seconds"] = per_sec
        out_scenes.append({"id": sc["id"], "heading": sc["heading"], "breakdown": {k: str(d["breakdown"][k]) for k in ("intent", "emotional_beat", "blocking", "performance")},
                           "shots": cleaned_shots, "target_seconds": sc_secs})
    data = {"scenes": out_scenes, "target_seconds": round(settings["target_minutes"] * 60, 1),
            "source_screenplay": screenplay_fingerprint(pdir), "checks": {}}
    say("Your script supervisor is checking continuity")
    try:
        data["checks"]["continuity"] = continuity_check(data, book, ask)
    except (RuntimeError, ValueError) as e:
        # the scenes are written: a failed check is a note to act on, not a lost shot list
        say(f"The continuity check could not be read ({e}); the shot list is kept without it. Run the Step 14 audit to check it.")
        data["checks"]["continuity"] = [{"scene": "", "shot": 0, "issue": f"continuity check not done: {e}", "fixed": False}]
    # Automatic deterministic shot-to-shot prop, surface, and scale sanity pass on every new book import
    import contextlib
    with contextlib.suppress(Exception):
        from studio_app import shot_continuity_audit
        auto_fixes = shot_continuity_audit.run_deterministic_shot_sanity(data, pdir)
        if auto_fixes:
            data["checks"]["auto_prop_scale_fixes"] = auto_fixes
    say("Your editor is checking the pacing")
    data["checks"]["pacing"] = pace(data)
    save(pdir, data)
    # Run frame-by-frame AI shot continuity audit automatically on real book imports
    with contextlib.suppress(Exception):
        from studio_app import early_prompt_audit
        early_prompt_audit.audit_step(pdir, pdir.name, 14, use_llm=run_ai_audit, auto_apply=True, record_sync=False)
    say(f"Done: {sum(len(s['shots']) for s in out_scenes)} shots in {len(out_scenes)} scenes, {round(load(pdir)['runtime_seconds'] / 60, 1)} minutes.")
    return load(pdir)


_EDIT_VERB = re.compile(r"^\s*(prepend|append|add|insert|replace|change|update|set|rewrite|amend|continue)\b[^:'\"]{0,60}:",
                        re.IGNORECASE)
_BARE_EDIT = re.compile(r"^\s*(?:change|update|replace|rewrite|amend|revise|fix|modify|adjust|set|make)\s+(?:the|this|its|his|"
                        r"her|their)\s+\w+(?:\s+\w+)?\s+(?:so|to|that|by|with|from)\b", re.IGNORECASE)
_QUOTED = re.compile(r"""(?:^|[\s:(])['"\u2018\u201c](.+?)['"\u2019\u201d](?=[\s.,;)]|$)""")


def resolve_edit(current: str, value: str) -> str:
    """The new text for a field from a reviewer's note. Usually the note IS the new text; sometimes the model writes an
    edit instruction instead ("Prepend to the blocking: 'Koan's hand detaches…' Then continue: '…'"), which was saved
    as the blocking and drawn into the keyframe prompt (Hollywood heist short). An instruction is carried out with
    its quoted text (prepend / append / replace); one that cannot be read gives "" (the field is left as it was)."""
    v = str(value or "").strip()
    if re.match(r"^(?:ensure|clarify|verify|confirm|make\s+sure|no\s+changes?\b|unchanged\b|n/?a\b|tbd\b)", v, re.IGNORECASE):
        return ""
    m = _EDIT_VERB.match(v)
    if not m:
        # "Change the blocking so Vex is left": an instruction without the new text
        return "" if _BARE_EDIT.match(v) else v
    quotes = [q.strip() for q in _QUOTED.findall(v) if q.strip()]
    if not quotes:
        return ""
    verb = m.group(1).lower()
    cur = str(current or "").strip()
    if verb == "prepend":
        rest = " ".join(quotes[1:]) if re.search(r"\bthen\s+continue\b", v, re.IGNORECASE) else ""
        return " ".join(x for x in (quotes[0], rest or cur) if x)
    if verb in ("append", "add", "insert", "continue"):
        return " ".join(x for x in (cur, *quotes) if x)
    return " ".join(quotes)


def continuity_check(data: dict, book: dict, ask: Ask) -> list[dict]:
    """The Script Supervisor's continuity notes; inspects composition, blocking, action, props, surfaces, and relative scale."""
    listing = "\n".join(
        f"scene {sc['id']} shot {s['n']}: {s['type']} {s.get('lens_mm', 35)}mm | chars {', '.join(s['characters'])} | "
        f"props {', '.join(s['props'])} | comp: {s.get('composition', '')} | blk: {s.get('blocking', '')} | "
        f"act: {s['action']} | light: {s['lighting']}"
        for sc in data["scenes"]
        for s in sc["shots"]
    )
    d = ask("Check this shot list shot-by-shot for continuity against the continuity book: wardrobe, prop persistence (no disappearing boxes/props or self-contradictions like a coat on a bare hook), "
            "room-boundary prop placement (no kitchen bowls teleporting onto living room rugs), grounded furniture surfaces, and realistic character/prop scale "
            "(adults vs children vs dogs vs small mugs/bowls — never 'fills the frame' for a dog beside an adult), plus time of day and screen direction. "
            "For each problem give the scene id, the shot number, the field to change (one of " + ", ".join(TEXT_FIELDS) + ") and its "
            'new text. Reply as JSON: {"issues": [{"scene": "S001", "shot": 2, "issue": "...", "field": "composition", "value": "..."}]}\n\n'
            f"CONTINUITY BOOK:\n{people(book)}\nLocations: " + "; ".join(f"{x['name']}: {x['token']}" for x in book.get("locations", []))
            + "\nProps: " + "; ".join(f"{x['name']}: {x['token']}" for x in book.get("props", [])) + f"\n\nSHOT LIST:\n{listing}",
            "script_supervisor", "shot list: continuity check", check_continuity_reply)
    notes = []
    for i in d["issues"]:
        text = _issue_text(i)
        if not isinstance(i, dict):
            i = {}
        if not text:
            # a fix without its reason still fixes the shot; one with neither is nothing
            if not str(i.get("value", "")).strip():
                continue
            text = f"{i.get('field') or 'shot'} changed for continuity"
        i = {**i, "issue": text}
        fixed = False
        sc = next((x for x in data["scenes"] if x["id"] == str(i.get("scene", ""))), None)
        shot = next((s for s in sc["shots"] if s["n"] == int(i.get("shot", 0) or 0)), None) if sc else None
        if shot is not None and i.get("field") in TEXT_FIELDS and str(i.get("value", "")).strip():
            new = resolve_edit(str(shot.get(i["field"]) or ""), str(i["value"]))
            if new:
                shot[i["field"]] = " ".join(new.split())[:600]
                fixed = True
        notes.append({"scene": i.get("scene", ""), "shot": i.get("shot", 0), "issue": str(i["issue"]), "fixed": fixed})
    return notes


def pace(data: dict) -> dict:
    """The Editor's pacing check: when the runtime is more than 10% off the target, every shot's length is scaled (within 1.5-12 s; the
    priority-3 shots give or take the most), and the note says by how much."""
    shots = [s for sc in data["scenes"] for s in sc["shots"]]
    runtime = sum(s["seconds"] for s in shots)
    target = data["target_seconds"]
    if not shots or not target or abs(runtime - target) <= PACE_TOLERANCE * target:
        return {"runtime": round(runtime, 1), "target": target, "changed": 0, "note": "The pacing fits the target length."}
    planned = runtime
    for _ in range(4):
        runtime = sum(s["seconds"] for s in shots)
        if abs(runtime - target) <= PACE_TOLERANCE * target / 2:
            break
        factor = target / runtime
        for s in shots:
            weight = {1: 0.6, 2: 1.0, 3: 1.4}[s["priority"]]
            s["seconds"] = round(min(MAX_SECONDS, max(MIN_SECONDS, s["seconds"] * (1 + (factor - 1) * weight))), 1)
    after = round(sum(s["seconds"] for s in shots), 1)
    word = "trimmed" if after < planned else "lengthened"
    return {"runtime": after, "target": target, "changed": len(shots),
            "note": f"The editor {word} the shots to fit: {round(planned)} s planned, {round(after)} s now, {round(target)} s wanted."
                    + ("" if abs(after - target) <= PACE_TOLERANCE * target else " Add or cut scenes to get closer (each shot is kept between 1.5 and 12 s).")}


# ---------------------------------------------------------------------------------------------- editing by hand
def _scene(d: dict, sid: str) -> dict:
    sc = next((s for s in d.get("scenes", []) if s["id"] == sid), None)
    if sc is None:
        raise ShotListError(f"no scene {sid}")
    return sc


def _renumber(sc: dict) -> None:
    for i, s in enumerate(sc["shots"], 1):
        s["n"] = i


def parse_camera_motion_fields(raw_text: str, existing: dict) -> dict:
    """Parse a free-text Step 14 'Camera & Motion' edit into valid (height, movement, lighting, camera_notes)."""
    txt = " ".join(str(raw_text or "").replace("\r", "\n").split())
    if not txt:
        return {"height": existing.get("height", "eye"), "movement": existing.get("movement", "static"), "lighting": "", "camera_notes": ""}
    segments = [p.strip() for p in re.split(r"[,;\n]+", str(raw_text or "")) if p.strip()]
    height = str(existing.get("height", "eye"))
    movement = str(existing.get("movement", "static"))
    found_h = False
    found_m = False
    rest: list[str] = []
    for seg in segments:
        nh = _normalize_height(seg)
        if not found_h and nh in HEIGHTS:
            height = nh
            found_h = True
            continue
        nm = _normalize_move(seg)
        if not found_m and nm in MOVES:
            movement = nm
            found_m = True
            continue
        rest.append(seg)
    lighting = ", ".join(rest).strip()
    canonical = ", ".join(x for x in (height, movement, lighting) if x)
    # Preserve exact custom wording in camera_notes whenever the user typed modifiers/phrases beyond exact canonical tokens
    camera_notes = txt if txt.lower() != canonical.lower() else ""
    return {"height": height, "movement": movement, "lighting": lighting, "camera_notes": camera_notes}


def parse_subject_action_fields(raw_text: str, existing: dict) -> dict:
    """Parse Step 14 'Subject & Action' textarea into (composition, action) without losing either field."""
    raw = str(raw_text or "").strip()
    if not raw:
        return {"action": str(existing.get("action") or "").strip()}
    comp_m = re.search(r"(?im)^\s*(?:subject|composition)\s*:\s*(.+?)(?=\n\s*action\s*:|\Z)", raw, re.DOTALL)
    act_m = re.search(r"(?im)^\s*action\s*:\s*(.+)\Z", raw, re.DOTALL)
    if comp_m or act_m:
        out: dict[str, str] = {}
        if comp_m:
            out["composition"] = " ".join(comp_m.group(1).split())[:600]
        if act_m:
            act_val = " ".join(act_m.group(1).split())[:600]
            if act_val:
                out["action"] = act_val
        if "action" not in out:
            out["action"] = str(existing.get("action") or out.get("composition") or "").strip()[:600]
        return out
    return {"action": " ".join(raw.split())[:600]}


def edit_shot(pdir: Path, sid: str, n: int, fields: dict) -> dict:
    d = load(pdir)
    sc = _scene(d, sid)
    if not 1 <= n <= len(sc["shots"]):
        raise ShotListError(f"scene {sid} has no shot {n}")
    cur = sc["shots"][n - 1]
    expanded = dict(fields)
    if "camera_motion" in expanded:
        parsed_cam = parse_camera_motion_fields(str(expanded.pop("camera_motion") or ""), cur)
        expanded.update(parsed_cam)
    if "subject_action" in expanded:
        parsed_sa = parse_subject_action_fields(str(expanded.pop("subject_action") or ""), cur)
        expanded.update(parsed_sa)
    new = {**cur, **{k: v for k, v in expanded.items() if k in EDITABLE}}
    try:
        sc["shots"][n - 1] = clean_shot(new, n)
    except ValueError as e:
        raise ShotListError(str(e)) from e
    save(pdir, d)
    return sc["shots"][n - 1]


def move_shot(pdir: Path, sid: str, n: int, to: int) -> list[dict]:
    d = load(pdir)
    sc = _scene(d, sid)
    if not (1 <= n <= len(sc["shots"]) and 1 <= to <= len(sc["shots"])):
        raise ShotListError("no such shot position")
    sc["shots"].insert(to - 1, sc["shots"].pop(n - 1))
    _renumber(sc)
    save(pdir, d)
    return sc["shots"]


def delete_shot(pdir: Path, sid: str, n: int) -> list[dict]:
    d = load(pdir)
    sc = _scene(d, sid)
    if len(sc["shots"]) <= 1:
        raise ShotListError("a scene keeps at least one shot")
    if not 1 <= n <= len(sc["shots"]):
        raise ShotListError(f"scene {sid} has no shot {n}")
    sc["shots"].pop(n - 1)
    _renumber(sc)
    save(pdir, d)
    return sc["shots"]


def add_shot(pdir: Path, sid: str, after: int) -> list[dict]:
    """A copy of shot `after` (to change), placed after it."""
    d = load(pdir)
    sc = _scene(d, sid)
    if not 1 <= after <= len(sc["shots"]):
        raise ShotListError(f"scene {sid} has no shot {after}")
    sc["shots"].insert(after, dict(sc["shots"][after - 1]))
    _renumber(sc)
    save(pdir, d)
    return sc["shots"]


def gate_data(d: dict) -> list:
    """What the approval covers: every scene's shots (not the computed runtime or the notes)."""
    return [[sc["id"], sc["shots"]] for sc in d.get("scenes", [])]


def fake_ask(pdir: Path) -> Ask:
    def ask(prompt: str, roles, step: str, validate: Callable[[dict], None]) -> dict:
        if "continuity check" in step:
            first = prompt.split("SHOT LIST:\n", 1)[-1].split(" ", 4)
            d: dict = {"issues": [{"scene": first[1], "shot": 1, "issue": "The lamp is lit in the next shot: keep it lit.", "field": "lighting",
                                   "value": "warm lamplight from the brass lamp, cold moonlight through the window"}]}
        else:
            people_ = [ln[2:].split(":")[0] for ln in prompt.split("THE CHARACTERS (from the continuity book):\n", 1)[-1].split("\n") if ln.startswith("- ")][:1]
            d = {"breakdown": {"intent": "show her resolve", "emotional_beat": "dread to resolve", "blocking": "she crosses to the window",
                               "performance": "slow, sure steps, rubs the scar"},
                 "shots": [{"type": t, "lens_mm": lens, "height": "eye", "angle": "straight", "movement": mv, "composition": "rule of thirds",
                            "lighting": "low-key, practical lamp", "blocking": "at the window", "action": a, "expression": "set jaw", "dialogue": "",
                            "sound": "wind, sea", "seconds": 4, "transition": "cut", "priority": p, "characters": people_, "props": ["the lamp"], "source": "ai"}
                           for t, lens, mv, a, p in (("WS", 24, "static", "She climbs the last stairs.", 1), ("MCU", 50, "push in", "She lights the lamp.", 1),
                                                     ("CU", 85, "static", "Her eyes on the sea.", 3))]}
        validate(d)
        return d
    return ask


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--engine", default="local", choices=["claude", "fcc-claude", "codex", "fcc-codex", "hf", "local", "fake"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    from layout import project_dir
    pdir = project_dir(a.project, "book")
    if not pdir.is_dir():
        print(f"no book called {a.project}", flush=True)
        return 1
    if a.engine == "fake":
        ask = fake_ask(pdir)
    else:
        import bookkit

        def ask(prompt, roles, step, validate):
            return bookkit.llm_json(prompt, crew.system(roles, pdir, step), model=a.model, engine=a.engine, validate=validate)
    try:
        write(pdir, ask, lambda t: print(t, flush=True), force=a.force, run_ai_audit=(a.engine != "fake"))
    except (ShotListError, RuntimeError) as e:
        print(f"The shot list was not made: {e}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
