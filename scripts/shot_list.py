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
import copy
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
import logging

log = logging.getLogger(__name__)

SHOT_TYPES = ("ECU", "CU", "MCU", "MS", "MLS", "LS", "ELS", "WS", "OTS", "POV", "INSERT", "TWO SHOT", "GROUP")
HEIGHTS = ("ground", "low", "eye", "shoulder", "high", "overhead")
MOVES = ("static", "pan", "tilt", "dolly in", "dolly out", "truck", "crane", "handheld", "steadicam", "zoom", "push in", "pull out", "tracking")
TRANSITIONS = ("cut", "dissolve", "match cut", "smash cut", "fade in", "fade out", "whip pan", "j-cut", "l-cut")
# what moves in a shot, for the clip's physics (studio_app.video_prompt_audit.PHYSICS_KINDS); "still" = nothing
MOTION_KINDS = ("still", "walk", "run", "jump", "fall", "sit", "hold", "throw", "door", "fly", "animal", "vehicle",
                "rail_train", "liquid", "fire", "hair", "cloth")
TEXT_FIELDS = ("composition", "lighting", "blocking", "action", "end", "expression", "dialogue", "sound", "angle")
EDITABLE = (*TEXT_FIELDS, "type", "lens_mm", "height", "movement", "seconds", "transition", "priority", "characters", "props", "source", "camera_notes", "move_why",
            "set_name", "set_view", "set_view_end", "size_spots")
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
        return cast_names_merged(pdir, d) if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def cast_names_merged(pdir: Path, d: dict) -> dict:
    """Each shot's characters as the continuity book's cast: a bracket note is the same person ("MAX (TOY)" -> "MAX"),
    an off-screen cue ("DAD (OFFSTAGE)") is not drawn. A title in front of a name ("CAPTAIN SAM") is a character of its
    own since 2026-12-24 and keeps its name.
    Before, a film's shot list named SAM 79 times and CAPTAIN SAM 41: each variant got its own cast sheet,
    its own face and outfit, and the cast check did not know who CAPTAIN TOMMY was. A name the book does not have
    stays (a new character, a crowd). A bracket note that frames the shot ("hand only") was moved to `framing` already."""
    try:
        import character_identity
        cast = character_identity._book_cast_names(pdir)
        if not cast:
            return d
        overrides = character_identity.load_identity_overrides(pdir)
    except Exception as e:  # noqa: BLE001 - no book or an unreadable one: the names stay as written
        log.debug("cast names not merged: %s", e)
        return d
    for sc in d.get("scenes") or []:
        for sh in (sc.get("shots") or []) if isinstance(sc, dict) else []:
            if isinstance(sh, dict) and isinstance(sh.get("characters"), list):
                sh["characters"] = character_identity.normalize_shot_names([str(c) for c in sh["characters"]], cast,
                                                                           overrides=overrides)
    return d


def save(pdir: Path, d: dict) -> None:
    d = cast_names_merged(pdir, d)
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
    # Check phrase prefixes/suffixes like "eye level with Sam"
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


# A shot's picture is drawn from that shot alone: "Same room as Shot 1", "matching Shot 1 axis", "The composition echoes
# shot 1 but…" mean nothing to the picture model, and the Step 14 approval reads them as notes about a change, which
# stops Make Full Film. The reference goes; a sentence that is about the other shot goes.
_SHOT_REF_RE = re.compile(r"(?i)\b(?:shot\s*#?\d+|the\s+(?:opening|first|previous|last|next|prior)\s+shot)\b")
_SHOT_REF_PHRASE_RE = re.compile(
    r"(?i)\s*,?\s*\b(?:as\s+(?:in|per)|as|like|from|matching|mirroring|echoing|repeating)\s+"
    r"(?:shot\s*#?\d+|the\s+(?:opening|first|previous|last|next|prior)\s+shot)(?:'s)?"
    r"(?:\s+(?:axis|framing|angle|composition|layout|setup))?\b")
_DESCRIBED_FIELDS = ("composition", "lighting", "blocking", "action", "end", "expression")


_CUT_END_RE = re.compile(r"(?i)[\s,;]+(?:and|but|or|then|while|the|a|an)\s*[.!?]?\s*$")


def end_whole(text: str) -> str:
    """A field the writer stopped mid-sentence ("He clutches both toys under his arms and.") ends at its last whole
    word: the picture prompt made "and, caught sprinting off-screen left" of it."""
    t = orig = str(text or "").rstrip()
    while True:
        cut = _CUT_END_RE.sub("", t)
        if cut == t:
            break
        t = cut
    if t == orig or not t:
        return str(text or "") if t == orig else t
    return t if t[-1] in ".!?\"'”)" else t.rstrip(" ,;:") + "."


_TOWARD_MOVES = ("push in", "dolly in", "zoom")
_FOLLOW_MOVES = ("tracking", "truck", "steadicam")       # handheld is a shake (a rumbling ship), not a follow


def move_phrase(shot: dict) -> str:
    """The camera move with its reason, as a video prompt says it: "push in, toward Sam as he spots the comet". A shot
    written before Step 14 gave reasons ("move_why") gets the one its move implies about the first cast member its
    action names ("push in, toward Sam", "tracking, following Rex"), and none when the action names nobody (a push in
    on a glowing box is not "toward" the boy listed first); "" for a locked camera."""
    mv = str(shot.get("movement") or "static").strip().lower()
    if mv in ("", "static", "locked", "locked camera", "none"):
        return ""
    why = " ".join(str(shot.get("move_why") or "").split()).strip(" .;,")
    if not why:
        action = str(shot.get("action") or "")
        named = [(m.start(), c) for c in (str(c).strip() for c in shot.get("characters") or [] if str(c).strip())
                 if (m := re.search(rf"\b{re.escape(c)}\b", action, re.I))]
        who = min(named)[1] if named else ""
        if who and mv in _TOWARD_MOVES:
            why = f"toward {who}"
        elif who and mv in _FOLLOW_MOVES:
            why = f"following {who}"
    return f"{mv}, {why}" if why else mv


def drop_shot_refs(text: str) -> str:
    """The text without references to other shots by their number or place."""
    t = str(text or "")
    if not _SHOT_REF_RE.search(t):
        return t
    t = _SHOT_REF_PHRASE_RE.sub("", t)
    t = " ".join(x for x in re.split(r"(?<=[.!?])\s+", t) if x.strip() and not _SHOT_REF_RE.search(x))
    t = re.sub(r"\s+([,.;:!?)])", r"\1", t)
    return re.sub(r"\(\s*\)", "", " ".join(t.split())).strip()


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
           **{k: _strip_notes(" ".join((end_whole(drop_shot_refs(s.get(k, ""))) if k in _DESCRIBED_FIELDS else str(s.get(k, ""))).split()))
              for k in TEXT_FIELDS if k != "angle"}, "seconds": round(secs, 1), "transition": tr,
           "priority": prio, **lists, "source": src}
    if _NOT_SPOKEN_RE.match(out["dialogue"]):
        out["dialogue"] = ""                      # a note about speech is not speech (lip-sync and the mix read this field)
    cam_notes = " ".join(str(s.get("camera_notes", "")).split())
    if cam_notes:
        out["camera_notes"] = cam_notes
    why = end_whole(" ".join(str(s.get("move_why", "")).split())).strip(" .;,")
    if why and mv != "static":                    # a locked camera has no move to give a reason for
        out["move_why"] = why
    seen = " ".join(str(out.get(k) or "") for k in ("composition", "blocking", "action"))
    for k in ("set_name", "set_view", "set_view_end"):       # the set and its views the user picked in Step 18 (set_views)
        if str(s.get(k) or "").strip():
            out[k] = str(s[k]).strip()
    spots = s.get("size_spots")                   # where the user put each one in the size guide (studio_app.size_guide)
    if isinstance(spots, dict) and spots.get("off") is True:
        out["size_spots"] = {"off": True}         # this shot is drawn without it
    elif isinstance(spots, dict) and isinstance(spots.get("at"), dict):
        try:
            at = {str(n)[:60]: [round(min(1.0, max(0.0, float(v))), 4) for v in xy][:2] for n, xy in spots["at"].items()}
        except (TypeError, ValueError):
            raise ValueError("a place in the size guide is two numbers") from None
        if at and all(len(xy) == 2 for xy in at.values()):
            out["size_spots"] = {"pic": str(spots.get("pic") or "")[:16], "at": at}
    if s.get("cast_by_user") is True:             # who is in the shot is the user's own pick (set_cast): no check changes it
        out["cast_by_user"] = True
        out["cast_auto"] = [str(x)[:60] for x in s.get("cast_auto") or [] if str(x).strip()]
    else:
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


def lines_check(lines: list[str]) -> Callable[[dict], None]:
    """check_scene_reply, and every spoken line of the scene is in a shot (a writer can leave a line out, even when
    asked again, and the Step 14 approval then stops Make Full Film): the error is sent back for a reply that has it."""
    def check(d) -> None:
        check_scene_reply(d)
        import shot_sync
        miss = shot_sync.missing_lines(lines, [clean_shot(x, i) for i, x in enumerate(d["shots"], 1)])
        if miss:
            raise ValueError("every line of the scene is spoken in a shot: put each in the 'dialogue' of the shot it is "
                             "said in, as SPEAKER: line. In no shot: " + " | ".join(miss[:8]))
    return check


def _cue_has(cue: str, characters: list[str]) -> bool:
    import cast_records
    names = [n.lower() for n in cast_records.cue_names(cue)]
    return any(n and n in str(c).lower() for n in names for c in characters)


def place_missing_lines(shots: list[dict], lines: list[tuple[str, str]]) -> list[dict]:
    """Each spoken line (cue, text) no shot speaks is put in a shot: between the shots of the lines before and after
    it, a shot without a line where its speaker is seen first, else any shot there without a line, else the shot of
    the line before it. [{shot, line}] of what was placed."""
    import shot_sync
    texts = [t for _, t in lines]
    missing = set(shot_sync.missing_lines(texts, shots))
    if not missing:
        return []
    at: dict[int, int] = {}
    for k, t in enumerate(texts):
        if t not in missing:
            at[k] = next((x for x in range(len(shots)) if not shot_sync.missing_lines([t], shots[:x + 1])), -1)
    placed = []
    for k, (cue, t) in enumerate(lines):
        if t not in missing or not shots:
            continue
        prev = max((v for j, v in at.items() if j < k and v >= 0), default=-1)
        nxt = min((v for j, v in at.items() if j > k and v >= 0), default=len(shots))
        free = [x for x in range(prev + 1, min(nxt, len(shots))) if not str(shots[x].get("dialogue") or "").strip()]
        seen = [x for x in free if _cue_has(cue, shots[x].get("characters") or [])]
        pick = (seen or free or [max(prev, 0)])[0]
        sh = shots[pick]
        line = f"{cue}: {t}" if cue else t
        sh["dialogue"] = f"{sh['dialogue']}\n{line}" if str(sh.get("dialogue") or "").strip() else line
        at[k] = pick
        placed.append({"shot": sh.get("n", pick + 1), "line": t})
    return placed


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
    left 'issue' out) cost the whole shot list after every scene was written. Such notes are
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


def _in_scenes(sid: str, spec: str) -> bool:
    """Whether scene `sid` is in a row's scenes ("S001-S003,S009-S9999"): by number, so S005 is in "S004-S008" (a
    text search found only the scenes a range starts or ends with)."""
    m = re.match(r"(?i)S(\d+)", str(sid or "").strip())
    if not m:
        return False
    n = int(m.group(1))
    for part in str(spec or "").upper().replace(" ", "").split(","):
        ends = [int(x) for x in re.findall(r"S(\d+)", part)]
        if ends and min(ends) <= n <= max(ends):
            return True
    return False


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
            matched = _in_scenes(sid, st_scenes) or bool(blk_loc and st_loc and (st_loc in blk_loc or blk_loc in st_loc))
            if matched:
                lines.append(f"- SCENE WARDROBE OVERRIDE ({cname}): {w_desc}")
                break

    import cast_lock                          # only the locks that still match the cast sheet (cast_lock.load)
    scene_lock = cast_lock.load(pdir).get(sid)
    if isinstance(scene_lock, dict) and isinstance(scene_lock.get("characters"), dict):
        for cname, cdata in scene_lock["characters"].items():
            tok = str((cdata or {}).get("token") or "").strip() if isinstance(cdata, dict) else ""
            if tok:
                lines.append(f"- LOCKED CAST APPEARANCE ({cname}): {tok}")

    return "\n".join(lines)


def scene_cast(sc: dict) -> set[str]:
    """The lower-case names that belong in a scene: its plan's cast, everyone who speaks in it ("SAM, REX" is two)
    and every name its action mentions. Empty when the scene says nobody (an old project: nothing is checked)."""
    names = {re.sub(r"\s*\([^)]*\)", "", str(n)).strip().lower() for n in (sc.get("block") or {}).get("characters") or []}
    for e in sc.get("elements") or []:
        if isinstance(e, dict) and e.get("type") == "dialogue":
            names |= {re.sub(r"\s*\([^)]*\)", "", n).strip().lower() for n in str(e.get("character") or "").split(",")}
    return {n for n in names if n}


STORY_FIELDS = ("goal", "conflict", "turning_point", "outcome")


def story_line(sc: dict) -> str:
    """The scene's story for the shot writer, from the plan (Step 07): what the character wants, what stands in the
    way, the turning point and what changes. Worked out for every scene and, before this, only checked and shown."""
    st = sc.get("story") or {}
    parts = [f"{k.replace('_', ' ')}: {st[k]}" for k in STORY_FIELDS if st.get(k)]
    if not parts:
        return ""
    turn = " The shots must land the turning point: give it its own shot." if st.get("turning_point") else ""
    return "THE SCENE'S STORY: " + "; ".join(parts) + "." + turn


def in_scene_line(sc: dict) -> str:
    """The line that tells the shot writer who is in this scene (it is shown the film's whole cast): "" when the scene
    names nobody. Without it the mother was put on the imagined starship ("all characters on the command deck")."""
    names = [re.sub(r"\s*\([^)]*\)", "", str(n)).strip() for n in (sc.get("block") or {}).get("characters") or []]
    names = list(dict.fromkeys(n for n in names if n))
    if not names:
        return ""
    return (f"IN THIS SCENE: only {', '.join(names)}. Put no other character in any shot of it, and write each one's name "
            f"(never \"the crew\", \"everyone\" or \"all characters\").")


def _plain(name: object) -> str:
    """A shot's name without its framing note: "THE GIRL (hand only)" -> "THE GIRL"."""
    return re.sub(r"\s*\([^)]*\)", "", str(name)).strip()


def _use_form(sh: dict, old: str, new: str) -> None:
    """Name the character `new` instead of `old` in one shot: its cast, its framing and its words."""
    rx = re.compile(rf"\b{re.escape(_plain(old))}\b", re.I)
    words = re.compile(rf"\b(?:{re.escape(new)}|{re.escape(_plain(old))})\b", re.I)      # "Captain Sam" is not "Captain Captain Sam"
    names = [rx.sub(lambda _m: new, str(c)) if str(c) == old else c for c in sh.get("characters") or []]
    sh["characters"] = list(dict.fromkeys(names))
    if isinstance(sh.get("framing"), dict):
        sh["framing"] = {(rx.sub(lambda _m: new, k) if k == old else k): v for k, v in sh["framing"].items()}
    for k in ("composition", "blocking", "action", "end", "expression"):
        if sh.get(k):
            sh[k] = words.sub(lambda _m: new, str(sh[k]))


def set_cast(sh: dict, names: list[str] | None) -> dict:
    """The shot with the characters the user picked in Step 18; None goes back to the list it had before. The pick is
    marked (`cast_by_user`), so no check changes it, and the list before it is kept (`cast_auto`). A character swapped for
    their other form (FIRST OFFICER REX for REX) is swapped in the shot's words too."""
    import character_identity
    out = copy.deepcopy(sh)
    before = [str(c) for c in out.get("characters") or []]
    if names is None:
        if not out.get("cast_by_user"):
            return out
        want = [str(c) for c in out.get("cast_auto") or []]
    else:
        want = list(dict.fromkeys(" ".join(str(n).split())[:60] for n in names if str(n).strip()))
        if not out.get("cast_by_user"):
            out["cast_auto"] = before
        picked = {_plain(n).lower() for n in want}
        # only heard, or only a shadow: not in the picture, so not on the user's list, and still in the shot
        want += [c for c in before if _NOT_SHOWN_NOTE.search(c) and _plain(c).lower() not in picked]
    now, had = {_plain(n).lower() for n in want}, {_plain(n).lower() for n in before}
    added = [_plain(n) for n in want if _plain(n).lower() not in had]
    place = {_plain(c).lower(): i for i, c in enumerate(before)}               # the shot's order stays: its first character leads
    for old in [c for c in before if _plain(c).lower() not in now]:
        forms = [a for a in added if character_identity.is_titled_form(a, _plain(old)) or character_identity.is_titled_form(_plain(old), a)]
        if len(forms) == 1:
            _use_form(out, old, forms[0])
            place.setdefault(forms[0].lower(), place[_plain(old).lower()])
    out["characters"] = want if names is None else sorted(want, key=lambda n: place.get(_plain(n).lower(), len(before)))
    if isinstance(out.get("framing"), dict):
        out["framing"] = {k: v for k, v in out["framing"].items() if _plain(k).lower() in now}
    if names is None:
        out.pop("cast_auto", None)
        out.pop("cast_by_user", None)
    else:
        out["cast_by_user"] = True
    return out


def keep_scene_cast(shots: list[dict], sc: dict, links: dict[str, list[str]] | None = None,
                    swaps: list[dict[str, str]] | None = None) -> list[str]:
    """Take out of the shots a character the scene does not have, and the sentences that place them: the shot writer
    put the mother on the imagined starship ("all characters on the command deck") in a scene she is not in. A name
    whose word is a cast name ("Captain Sam" for Sam) stays. Returns the names taken out.
    `links` (cast_ids.links): characters the user linked as one in two forms. A shot that names the form its scene does not
    have gets the scene's own form instead, and `swaps` collects {"from", "to"}."""
    cast = scene_cast(sc)
    shots = [sh for sh in shots if not sh.get("cast_by_user")]                 # the user's own pick stays
    if not cast:
        return []
    action = " ".join(str(e.get("text") or "") for e in sc.get("elements") or [] if isinstance(e, dict)).lower()

    def belongs(name: str) -> bool:
        low = re.sub(r"\s*\([^)]*\)", "", name).strip().lower()
        words = set(re.findall(r"[a-z][a-z'-]+", low))
        return low in cast or bool(words & cast) or bool(low and re.search(rf"\b{re.escape(low)}\b", action))

    def in_scene(name: str, others: list[str]) -> bool:
        """The scene names exactly this one: "JUDAH" is not named by "FIRST OFFICER JUDAH", when they are linked."""
        low, text = name.lower(), action
        for o in sorted((o.lower() for o in others if low in o.lower() and o.lower() != low), key=len, reverse=True):
            text = re.sub(rf"\b{re.escape(o)}\b", " ", text)
        return low in cast or bool(re.search(rf"\b{re.escape(low)}\b", text))

    for sh in shots if links else []:
        for c in list(sh.get("characters") or []):
            name = _plain(c)
            forms = (links or {}).get(name.lower()) or []
            if not forms or in_scene(name, forms):
                continue
            here = [f for f in forms if in_scene(f, [name, *forms])]
            if len(here) == 1:                                 # two forms in the scene: no guess
                _use_form(sh, str(c), here[0])
                if swaps is not None:
                    swaps.append({"from": name, "to": here[0]})

    gone: list[str] = []
    for sh in shots:
        out = [c for c in sh.get("characters") or [] if not belongs(str(c))]
        if not out:
            continue
        sh["characters"] = [c for c in sh["characters"] if c not in out]
        if isinstance(sh.get("framing"), dict):
            sh["framing"] = {k: v for k, v in sh["framing"].items() if k not in out}
        rx = re.compile("|".join(rf"\b{re.escape(_plain(c))}\b" for c in out), re.I)
        for k in ("composition", "blocking", "action", "end", "expression"):
            sents = re.split(r"(?<=[.!?])\s+", str(sh.get(k) or ""))
            kept = " ".join(s for s in sents if not rx.search(s))
            if kept.strip() or k != "action":
                sh[k] = kept.strip()
        gone += [c for c in out if c not in gone]
    return gone


def scene_by_id(pdir: Path, sc_id: str) -> dict:
    """One scene as scenes_of gives it ({"block": {"characters"}, "elements"}), or {} (no plan or no screenplay)."""
    try:
        plan = adaptation.load(pdir) or {}
        s = next((x for x in plan.get("scenes") or [] if str(x.get("id") or "") == str(sc_id)), None)
        sc = screenplay.load_scene(pdir, s["id"]) if s else None
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return {"id": s["id"], "elements": sc.get("elements") or [], "block": {"characters": s.get("characters") or []}} if sc else {}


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
                        "block": blk, "story": {k: str(s.get(k) or "").strip() for k in STORY_FIELDS if str(s.get(k) or "").strip()}})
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
        lines.append("- LOCKED PROPS: " + "; ".join(f"{p['name']}: {p.get('token', '')}" for p in props))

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
- ONLY THE SCRIPT'S OBJECTS: "props" lists only the LOCKED PROPS above or objects this scene's screenplay text names; never add an object, toy, food, gadget or set piece the screenplay does not call for (and never the camera itself).
- WHAT THE CAMERA SEES: "action", "composition" and "blocking" say only what is visible; every sound goes in "sound" (never "boots crunch" or "a motor whirs" in the action). "characters" lists cast names exactly as the continuity book writes them, nothing else; a partial view goes in "framing" ({{"THE GIRL": "hand only"}}), never in the name.
- NO LOOKS IN THE ACTION: "action", "blocking", "composition" and "end" never say how a character, set or prop looks (body parts, materials, colours, clothes): the approved reference pictures show that, and words that differ from them change the character. Name them and say where they are and what they do ("The robot steps toward the planter", not "the rusted robot shuffles on its rubber treads").
- END FRAME: "end" is one sentence saying what the LAST frame of the shot shows once its action is done (where each character is, their pose, what changed): only what can be seen, no movement words ("The robot stands at the parapet, both arms raised over the sunflower."). The clip is animated from the first frame to that last frame.
- MOTIVATED CAMERA: a shot whose "movement" is not static has "move_why": a few words saying what the move follows, reveals or closes in on, and why at this moment ("toward the girl as she spots the comet", "following the dog across the kitchen"); a move with no story reason is "static". A static shot has no "move_why".
- MOTION: "motion" lists what physically moves in the shot, from: {motion_kinds}. "walk"/"run" only for a person or animal moving on foot, "vehicle" only for a car/cart/bike that drives, "fly" only for something airborne, "liquid" for water/rain/oil that moves, "hold" for an object held in a hand; ["still"] when nothing but small gestures move.
- SMOOTH FLOW & STORYLINE BRIDGES: Sequence shots for effortless visual rhythm and clear spatial continuity; when opening or closing a scene that jumps to or from a parallel storyline, choose a deliberate transition (match cut, L-cut/J-cut sound bridge, or clean establishing shot) so the cut flows smoothly.
Reply as JSON: {{"breakdown": {{"intent": "...", "emotional_beat": "...", "blocking": "...", "performance": "..."}}, "shots": [{{"type": "WS",
"lens_mm": 24, "height": "eye", "angle": "straight", "movement": "static", "composition": "...", "lighting": "...", "blocking": "...",
"action": "...", "end": "...", "expression": "...", "dialogue": "", "sound": "...", "seconds": 4, "transition": "cut", "priority": 1, "characters": [],
"props": [], "framing": {{}}, "motion": ["walk"], "source": "ai"}}]}}

THE CHARACTERS (from the continuity book):
{people}
{in_scene}
{story}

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
    import cast_ids
    cast_links = cast_ids.links(pdir)
    cache_dir = pdir / "shots" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_scenes = []
    placed_lines: list[dict] = []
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
        spoken = [(str(e.get("character") or ""), str(e["text"])) for e in sc["elements"]
                  if e.get("type") == "dialogue" and str(e.get("text") or "").strip()]
        key = scene_key(sc, book, set_ctx, rules=f"{rules} {shot_budget}", wardrobe_context=wardrobe_ctx)
        cache = cache_dir / f"{sc['id']}-{key}.json"
        if cache.is_file() and not force:
            d = json.loads(cache.read_text(encoding="utf-8"))
        else:
            say(f"Your director and cinematographer are breaking down scene {i} of {len(scenes)}")
            text = sc["heading"] + "\n" + "\n".join((f"{e['character']}: " if e["type"] == "dialogue" else "") + e["text"] for e in sc["elements"])
            prompt = SCENE_PROMPT.format(n=i, of=len(scenes), types=", ".join(SHOT_TYPES), heights=", ".join(HEIGHTS), moves=", ".join(MOVES), motion_kinds=", ".join(MOTION_KINDS),
                                         transitions=", ".join(TRANSITIONS), seconds=round(sc_secs), shot_budget=shot_budget, rules=rules,
                                         people=people(book, wardrobe_ctx), in_scene=in_scene_line(sc), story=story_line(sc),
                                         set_context=set_ctx, scene=text + f"\nBLOCK: {json.dumps(sc['block'], ensure_ascii=False)}")
            roles, step = ["director", "cinematographer", "editor"], f"shot list: scene {i}"
            try:
                d = ask(prompt, roles, step, lines_check([t for _, t in spoken]))
            except (RuntimeError, ValueError) as e:
                # asked again and still a line short: the reply is taken and the line put in a shot below
                say(f"Scene {i}: the shot writer still left a line out ({str(e)[:160]}); it is put in a shot.")
                d = ask(prompt, roles, step, check_scene_reply)
            cache.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        cleaned_shots = [clean_shot(s, n) for n, s in enumerate(d["shots"], 1)]
        swaps: list[dict[str, str]] = []
        gone = keep_scene_cast(cleaned_shots, sc, cast_links, swaps)
        for a, b in dict.fromkeys((s["from"], s["to"]) for s in swaps):
            say(f"Scene {i}: {a} is {b} in this scene; its shots now say {b}.")
        for name in gone:
            say(f"Scene {i}: {name} is not in this scene of the screenplay; taken out of its shots.")
        placed = place_missing_lines(cleaned_shots, spoken)       # a cached reply too: every line is filmed
        if placed:
            placed_lines.extend({"scene": sc["id"], **x} for x in placed)
        # Hard guard for every length (it was only for films up to 95 s, and a 6.5-minute film got 201 shots
        # and ran 9.2 minutes): a scene the model broke into far more shots than its budget keeps its highest-priority
        # shots, and every shot that speaks a line (a line is never lost), with the lengths scaled to the scene's time.
        if len(cleaned_shots) > max_shots + 2:
            speaking = {idx for idx, sh in enumerate(cleaned_shots) if str(sh.get("dialogue") or "").strip()}
            keep_n = max(max_shots + 1, len(speaking))
            ranked_idx = sorted(range(len(cleaned_shots)),
                                key=lambda idx: (idx not in speaking, int(cleaned_shots[idx].get("priority", 2)), idx))
            kept_indices = sorted(ranked_idx[:keep_n])
            cleaned_shots = [cleaned_shots[idx] for idx in kept_indices]
            per_sec = round(max(3.0, min(8.0, sc_secs / max(1, len(cleaned_shots)))), 1)
            for new_n, sh in enumerate(cleaned_shots, 1):
                sh["n"] = new_n
                sh["seconds"] = per_sec
        out_scenes.append({"id": sc["id"], "heading": sc["heading"], "breakdown": {k: str(d["breakdown"][k]) for k in ("intent", "emotional_beat", "blocking", "performance")},
                           "shots": cleaned_shots, "target_seconds": sc_secs})
    data = {"scenes": out_scenes, "target_seconds": round(settings["target_minutes"] * 60, 1), "checks": {}}
    if placed_lines:
        data["checks"]["placed_lines"] = placed_lines
        say(f"{len(placed_lines)} line(s) the shot writer left out were put in a shot")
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
    import shot_sync
    dropped = shot_sync.drop_invented_props(pdir, data)   # props only from Step 10, the cast, or the scene's own text
    if dropped:
        data["checks"]["invented_props"] = dropped
        say(f"{len(dropped)} prop(s) the screenplay and Step 10 do not have were taken out of the shots")
    longer = shot_sync.fit_lines(data)                     # a shot is at least as long as the lines spoken in it
    if longer:
        data["checks"]["fitted_to_lines"] = longer
    data["built_from"] = shot_sync.built_from(pdir)      # the screenplay this list films (shot_sync.check: out of date when it changes)
    data["actions_of"] = shot_sync.actions_of(pdir)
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
    as the blocking and drawn into the keyframe prompt (a claymation film). An instruction is carried out with
    its quoted text (prepend / append / replace); one that cannot be read gives "" (the field is left as it was)."""
    v = str(value or "").strip()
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
                shot[i["field"]] = " ".join(new.split())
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
            out["composition"] = " ".join(comp_m.group(1).split())
        if act_m:
            act_val = " ".join(act_m.group(1).split())
            if act_val:
                out["action"] = act_val
        if "action" not in out:
            out["action"] = str(existing.get("action") or out.get("composition") or "").strip()
        return out
    return {"action": " ".join(raw.split())}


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
    if "cast" in expanded:                        # Step 18: who is in the shot, picked by the user (null: Studio's own again)
        pick = expanded.pop("cast")
        if pick is not None and not isinstance(pick, list):
            raise ShotListError("cast is a list of names, or null for Studio's choice")
        cur = set_cast(cur, pick)
    new = {**cur, **{k: v for k, v in expanded.items() if k in EDITABLE}}
    try:
        sc["shots"][n - 1] = clean_shot(new, n)
    except ValueError as e:
        raise ShotListError(str(e)) from e
    save(pdir, d)
    return sc["shots"][n - 1]


def set_scene_place(pdir: Path, sid: str, name: str) -> list[int]:
    """Every shot of the scene in the set `name` ("": the set of the scene heading). The numbers of the shots changed."""
    d = load(pdir)
    changed = []
    for sh in _scene(d, sid)["shots"]:
        if str(sh.get("set_name") or "") != name:
            sh.pop("set_name", None)
            if name:
                sh["set_name"] = name
            changed.append(int(sh["n"]))
    if changed:
        save(pdir, d)
    return changed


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
            # the scene's spoken lines are filmed, as a real shot list does (the approval checks them against the script)
            said, in_scene = [], False
            for ln in prompt.split("\n"):
                ln = ln.strip()
                if re.match(r"^(?:INT|EXT|I/E)[./ ]", ln):
                    in_scene = True
                elif in_scene and not ln:
                    break
                elif (in_scene and re.match(r"^[A-Z][A-Z .'-]{1,40}: \S", ln)
                      and not ln.split(":", 1)[1].strip().startswith(("{", "["))           # not a BLOCK: {...} element
                      and not re.search(r"\b[A-Z][A-Z ]{2,}:", ln.split(":", 1)[1])):     # not a "CHARACTERS: .. LOCATION:" line
                    said.append(ln)
            for shot, line in zip(d["shots"][1:], said):
                shot["dialogue"] = line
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
