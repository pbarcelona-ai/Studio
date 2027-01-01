"""Step 18 keyframe prompts compiled from structured fields and bound to the approved reference pictures.

The approved pictures carry identity (Step 12 turnaround views, Step 13 set plates, Step 10 prop plates); the prompt
names each picture's role ("Image 1 is The Garden Robot") and says only what the shot adds: framing, where everyone is,
what they do, the light. It never re-describes a character that has a picture: the 2026-12-10 test (robot short
S001-01) drew the turnaround's robot 6 of 6 times with such a prompt, and a three-legged, spiky-armed robot with the old
2,000-character prompt that described the robot in words, called it "a real animal" and carried an auditor's note.

One function builds every keyframe prompt from the same fields, in the same order, so a fix here holds for every film:
- `plan_shot` -> the start keyframe: prompt, ordered reference pictures and their roles;
- `plan_end` -> the end keyframe: the start keyframe as image 1, the same cast pictures, the shot's `end` state.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MAX_REFS = 4          # FLUX.2 klein / Gemini: the cast first, then the set, then the props
_CLOSE = {"CU", "ECU", "BCU", "MCU", "INSERT"}
_SIZE_WORDS = {
    "EWS": "Extreme wide shot", "ELS": "Extreme wide shot", "WS": "Wide shot", "LS": "Wide shot", "EST": "Establishing wide shot",
    "MWS": "Medium wide shot", "MLS": "Medium wide shot", "FS": "Full shot", "MS": "Medium shot", "MCU": "Medium close-up",
    "CU": "Close-up", "BCU": "Big close-up", "ECU": "Extreme close-up", "OTS": "Over-the-shoulder shot",
    "TWO": "Two-shot", "2S": "Two-shot", "POV": "Point-of-view shot", "INSERT": "Insert close-up",
}
_PROFILE_RE = re.compile(r"(?i)\b(?:in\s+profile|side\s+(?:view|on|profile)|side-on|from\s+the\s+side)\b")
_BACK_RE = re.compile(r"(?i)\b(?:from\s+behind|back\s+to\s+(?:the\s+)?camera|rear\s+(?:view|angle)|walks?\s+away\s+from\s+(?:the\s+)?camera)\b")
_STYLE_TAIL_RE = re.compile(r"(?i)\s+(?:photographed|shot|captured|filmed|rendered)\s+(?:on|with|in)\b.*$")
_SENT_RE = re.compile(r"(?<=[.!?])\s+")
_NA_RE = re.compile(r"(?i)^\s*(?:n/?a|none|-)\b|^\s*(?:nothing|no\s+one)\s+moves\b|^\s*no\s+(?:movement|motion)\b")
# a sentence about the camera or the film's look, not about what is in the picture ("MS shot (40mm lens, truck camera
# movement)", "LOCKED LOCATION (...): ...", "cinematic 3D animated film still"): the framing line says it once
_NOT_SCENE_RE = re.compile(r"(?i)\b(?:film\s+still|\d+\s?mm\b|lens\b|camera\s+(?:movement|move)|locked\s+(?:location|character)|"
                           r"cgi|render(?:ed|ing)?\b|anamorphic|depth\s+of\s+field)")
_LABEL_RE = re.compile(r"\b[A-Z][A-Z &/-]{3,}\s*\([^)]*\)\s*:[^.!?]*[.!?]?")
_CAMERA_MOVE_RE = re.compile(r"(?i)^camera\s+(?:passes|tracks|pans|dollies|trucks|moves|pushes|pulls|cranes)\s+(?:in\s+on\s+|past\s+|over\s+|across\s+|to\s+)?")


# ------------------------------------------------------------------------------------------------- small helpers
def _read(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


NO_LIMIT = 100_000     # what the user wrote for a shot is never cut for its length (2026-12-26)


def _sentences(text: str, limit: int = NO_LIMIT) -> str:
    """Whole sentences of `text`, all of them unless a `limit` in characters is given, without the sentences about the camera or the look; "Camera passes the island" is the framing of a still: "Framing
    includes the island"."""
    import cast_records

    out = ""
    flat = cast_records.strip_notes(" ".join(str(text or "").split()))
    flat = _LABEL_RE.sub(" ", flat)          # "LOCKED LOCATION (INT. KITCHEN - MORNING): ..." is a builder's label
    for s in _SENT_RE.split(flat):
        s = s.strip()
        if not s or _NA_RE.match(s) or _NOT_SCENE_RE.search(s):
            continue
        if _CAMERA_MOVE_RE.match(s):
            s = "Framing includes " + _CAMERA_MOVE_RE.sub("", s)
        if s[-1] not in ".!?":
            s += "."
        if len(out) + len(s) + 1 > limit:
            break
        out = f"{out} {s}".strip()
    return out


def _png(p: Path) -> Path | None:
    return p if p.is_file() and p.stat().st_size > 100 else None


STYLE_WORDS = 30          # the look's medium, line and light; 8 words kept only "polished theatrical 3D CGI animated
                          # film still", and a 2D, pixel or chalk look lost the words that held it (Gemini B6)


def style_phrase(pd: Path) -> str:
    """The film's look: whole phrases of the style's wording, up to STYLE_WORDS words, without its camera jargon
    ("shot on 35mm")."""
    import step_layout
    gp = _read(step_layout.project_path(pd) / "global_params.json")      # Step 02's file, wherever pd was given from
    out: list[str] = []
    n = 0
    for part in str(gp.get("positives") or "").split(","):
        part = _STYLE_TAIL_RE.sub("", part).strip()
        words = part.split()
        if not words:
            continue
        if n + len(words) > STYLE_WORDS:
            if not out:                 # one long phrase: its first words
                out.append(" ".join(words[:STYLE_WORDS]))
            break
        out.append(part)
        n += len(words)
    return ", ".join(out)


# a sentence that only puts a character on a side: "Rex is to Sam's right.", "Rex sits at frame left."
_SIDE_ONLY = re.compile(r"(?i)^\s*(?P<who>[a-z][\w' -]{0,40}?)\s+(?:is|are|stands?|sits?|waits?|stays?|lies)?\s*"
                        r"(?:to|on|at)\s+(?:the\s+)?(?:[a-z][\w]*'s\s+)?(?:far\s+|frame\s+|screen\s+)?(?:left|right)"
                        r"(?:\s+(?:side|of\s+(?:the\s+)?(?:frame|screen)))?\s*[.!]?\s*$")


def placed_once(texts: list[str], names: list[str]) -> list[str]:
    """The shot's texts with a side-only sentence about a character taken out when another sentence places that
    character too. The shot list put a dog on the boy's right in one sentence ("Rex is to Sam's right.") and lying
    at his side in another, and the model drew two dogs, one for each (same seed: one dog without the first)."""
    sents = [re.split(r"(?<=[.!?])\s+", t) if t else [] for t in texts]
    every = [s for group in sents for s in group]
    out = []
    for group in sents:
        keep = []
        for s in group:
            m = _SIDE_ONLY.match(s)
            who = m.group("who").strip() if m else ""
            name = next((n for n in names if who and re.sub(r"\s*\([^)]*\)", "", n).strip().lower() == who.lower()), "")
            again = name and any(o is not s and re.search(rf"(?i)\b{re.escape(who)}\b", o) for o in every)
            if not again:
                keep.append(s)
        out.append(" ".join(keep))
    return out


# a group the shot list names instead of its members: the model fills it with more people ("the crew leans left"
# drew two extra crewmen on a bridge of four)
_GROUP = re.compile(r"(?i)\b(?:the\s+(?:whole\s+|entire\s+)?(?:crew|group|gang|team|kids|children|friends|party|"
                    r"companions|passengers)|all\s+(?:the\s+)?characters|all\s+of\s+them|everyone|everybody|"
                    r"all\s+(?:two|three|four|five|six)|the\s+(?:two|three|four|five|six)\s+of\s+them)\b")


def name_groups(text: str, names: list[str]) -> str:
    """`text` with a group word put as the names of the shot's characters ("The crew leans left" -> "Sam, Rex and
    Max leans left"): the group is exactly them, and each one's pose is the one pose (prompt_review.still_text)."""
    if len(names) < 2 or not text:
        return text
    who = ", ".join(names[:-1]) + " and " + names[-1]
    return _GROUP.sub(lambda m: who, text)


def from_behind(sh: dict[str, Any], name: str) -> bool:
    """The shot looks over `name`'s shoulder ("over-the-shoulder from behind Mom", "Mom's head and shoulder soft in
    the foreground"): only the back of their head is in it. Drawn "in full view" from their picture as well, the
    mother came out twice (once in the foreground, once facing the boy)."""
    text = " ".join(str(sh.get(k) or "") for k in ("type", "angle", "composition", "blocking"))
    n = re.escape(re.sub(r"\s*\([^)]*\)", "", name).strip())
    if not n or not re.search(r"(?i)over[- ]the[- ]shoulder|\bOTS\b", text):
        return False
    return bool(re.search(rf"(?i)(?:behind|over)\s+(?:the\s+)?{n}(?:['’]s)?\b|\b{n}['’]s\s+(?:right\s+|left\s+)?"
                          rf"(?:head|back|shoulders?|hair)\b[^.]*\b(?:foreground|soft|blurred|out\s+of\s+focus)", text))


def _style_for(pd: Path, people: list[str], cast: list[dict[str, Any]]) -> str:
    """The look for this shot: without its skin and hair phrases when nobody in the shot is human (an animal, a robot,
    a toy, an empty place); the whole look sent "subsurface-scattered skin, groomed hair" into a fox's shot, and a
    person appeared."""
    import cast_records
    from studio_app import turnaround_sheet

    style = style_phrase(pd)
    for n in people:
        ent = cast_records.find(cast, n) if cast else None
        rec = (ent or {}).get("record") if isinstance((ent or {}).get("record"), dict) else None
        if rec:
            if cast_records.toy_kind(rec).get("kind", "person") == "person":
                return style
            continue
        tok = str((ent or {}).get("token") or (ent or {}).get("description") or "")
        if not turnaround_sheet.is_non_humanoid(n, tok) and not cast_records.is_toy(tok):
            return style
    return turnaround_sheet.style_without_people(style)


def _same_words(a: str, b: str) -> bool:
    """One name is the other, or is in it as whole words ("red ball" in "the red ball", never "ring" in "rings")."""
    return bool(re.search(rf"\b{re.escape(a)}\b", b) or re.search(rf"\b{re.escape(b)}\b", a))


def _shot(pd: Path, shot_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    sc_id, _, num = str(shot_id).rpartition("-")
    sl = _read(pd / "shots" / "shotlist.json")
    for sc in sl.get("scenes") or []:
        if not isinstance(sc, dict) or str(sc.get("id") or sc.get("scene") or "") != sc_id:
            continue
        for idx, sh in enumerate(sc.get("shots") or [], start=1):
            if isinstance(sh, dict) and f"{int(sh.get('n') or idx):02d}" == num:
                return sc, sh
    return None


def turnaround_view(pd: Path, name: str, shot: dict[str, Any], outfit: str = "") -> tuple[Path | None, str]:
    """The character's Step 12 picture for this shot: the face crop for a close-up, the side or back view when the shot
    sees them so, else the front view; of the scene's outfit ("outfit2": <name>_outfit2_front.png) when there is one.
    Returns (picture, which view). A character with outfits has no <name>_front.png: its pictures were looked up
    without the scene's outfit, and a dog wore his adventure vest in the living room (and a 3-panel sheet was sent)."""
    import character_identity

    t_dir = pd / "assets" / "turnarounds"
    safe = character_identity.safe_char_slug(name)
    size = str(shot.get("type") or "").upper()
    seen = " ".join(str(shot.get(k) or "") for k in ("angle", "blocking", "composition"))
    order = ["front", "three_quarter"]
    if size in _CLOSE:
        order = ["face_crop", "front", "three_quarter"]
    elif _BACK_RE.search(seen):
        order = ["back", "front"]
    elif _PROFILE_RE.search(seen):
        order = ["profile", "three_quarter", "front"]
    want = str((shot.get("turn_views") or {}).get(name) or "")     # the view chosen in Shot setup (shot_setup.py)
    if want:
        order = [want, *(v for v in order if v != want)]
    # Step 12 keeps the first outfit's front as <name>_front.png and the views turned from it as <name>_outfit1_<view>.png:
    # both are one outfit, looked through together (else a three-quarter view was taken before the front asked for)
    first = ("_outfit1", "")
    tag = f"_{outfit}" if outfit and outfit != "default" else ""
    groups = [first] if tag in first else [(tag,), first]
    for group in groups:
        for view in order:
            for t in group:
                p = _png(t_dir / f"{safe}{t}_{view}.png")
                if p is not None:
                    return p, view
    return None, ""


# ------------------------------------------------------------------------------------------------- the plan
def plan_shot(pd: Path, slug: str, shot_id: str, *, ctx: dict[str, Any] | None = None,
              changes: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The start keyframe of one shot: {"prompt", "refs": [Path], "roles": [...], "cast", "props", "set"}. None when the
    shot is not in the shot list. `changes`: fields of the shot to read differently, for this plan only."""
    from studio_app import keyframe_context

    found = _shot(pd, shot_id)
    if found is None:
        return None
    sc, sh = found
    sh = {**sh, **(changes or {})}
    ctx = ctx or keyframe_context.load_keyframe_project_context(slug, pd)
    sc_id = str(sc.get("id") or sc.get("scene") or "")
    resolved = None
    try:   # the scene's names and pictures as the keyframe list resolves them
        resolved = keyframe_context.build_shot_keyframe_info(sh, sc_id, str(sc.get("heading") or ""), ctx).get("compiled_cast")
    except Exception as e:  # noqa: BLE001  the shot-list names are used instead
        log.warning("cast resolution failed for %s: %s", shot_id, e)
    return plan_for(pd, slug, sc, sh, ctx=ctx, resolved=resolved)


_SCREEN_NOUN = r"(?:view\s?screen|viewport|main\s+screen|porthole|window|monitor|screen)"
# the shot looks at what a screen or window shows: "through the viewscreen", "the viewscreen fills with", "on the
# monitor". A window named as part of the room ("rain-streaked windows provide the geography") is not one: the
# toybox in that sentence's shot was drawn as "the subject, filling the window"
_LOOK_THROUGH_RE = re.compile(
    r"(?i)\b(?:through|on|in|out|fills?|filling|filled|shows?|showing|displays?|framed\s+in)\s+(?:the\s+|a\s+)?"
    r"(?:[\w'-]+\s+){0,2}?(" + _SCREEN_NOUN + r")\b|\b(" + _SCREEN_NOUN + r")s?\s+(?:shows?|fills?|displays?|is\s+filled|"
    r"reveals?|now\s+shows?)\b")


def _screen_sentences(shot_text: str, shot_type: str) -> tuple[str, str]:
    """(the screen word, the sentences that look through it) for a shot that shows what a screen or window shows;
    ("view", the whole text) for a POV shot; ("", "") otherwise."""
    if re.search(r"(?i)\bPOV\b", shot_type or ""):
        return "view", shot_text
    hits = []
    word = ""
    for s in re.split(r"(?<=[.!?])\s+", shot_text or ""):
        m = _LOOK_THROUGH_RE.search(s)
        if m:
            word = word or (m.group(1) or m.group(2) or "")
            hits.append(s)
    return word, " ".join(hits)
# a set named another way inside the shot's text: "in the interior starship bridge, Saturn reveal set"
# (a stage stays: it is a place in a theatre story; an object set stays: "the chess set", "a tea set")
_OTHER_SET_RE = re.compile(r"(?i),?\s*\b(?:in|inside|on|of)\s+(?:the\s+)?(?:[\w'-]+\s+){1,5}?"
                           r"(?<!chess )(?<!tea )(?<!train )(?<!drum )(?<!tool )(?<!toy )(?<!box )(?<!dining )(?<!tv )"
                           r"set\b(?![- ]?(?:up|s\b))")


def plan_for(pd: Path, slug: str, sc: dict[str, Any], sh: dict[str, Any], *,
             ctx: dict[str, Any] | None = None, resolved: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """`plan_shot` for a scene and shot already read (the keyframe list builds every shot's prompt this way).
    `resolved`: the keyframe builder's cast for this shot ([{"name", "ref_path", "look"}]): the scene's names
    (TOMMY is CAPTAIN TOMMY on the bridge), characters known only from their Step 11 files, and their pictures."""
    import cast_records
    import continuity_book
    from studio_app import keyframe_context

    sc_id = str(sc.get("id") or sc.get("scene") or "")
    ctx = ctx or keyframe_context.load_keyframe_project_context(slug, pd)
    book = continuity_book.load(pd) or {}
    cast = [c for c in book.get("characters") or [] if isinstance(c, dict)]
    book_props = [p for p in book.get("props") or [] if isinstance(p, dict)]

    # a shot list written before shot_list.keep_scene_cast can hold a character the scene does not have (the mother
    # on the imagined starship): taken out here as well
    import copy

    import shot_list

    sh = copy.deepcopy(sh)
    if not str(sh.get("expression") or "").strip():
        # the shot writer's notes on how the scene is acted (only shown before): the shot's expression when it has
        # none of its own; the video writer reads the shot from here too
        sh["expression"] = str((sc.get("breakdown") or {}).get("performance") or "").strip()
    try:
        not_here = {n.lower() for n in shot_list.keep_scene_cast([sh], shot_list.scene_by_id(pd, sc_id),
                                                                    ctx.get("character_links") or {})}
    except Exception as e:  # the check is a guard: a scene it cannot read is drawn as the shot list says
        log.debug("scene cast %s: %s", sc_id, e)
        not_here = set()
    if not_here and resolved:
        resolved = [r for r in resolved if str((r or {}).get("name") or "").lower() not in not_here]
    off = keyframe_context.offscreen_shot_characters(sh)
    offscreen = {n.lower() for n, _how in off}
    named = [re.sub(r"\s*\([^)]*\)", "", str(n)).strip() for n in sh.get("characters") or []]
    named = [n for n in named if n and n.lower() not in offscreen]
    hint = {str(r.get("name") or ""): r for r in resolved or [] if isinstance(r, dict) and r.get("name")}
    if hint:
        people = [n for n in hint if n.lower() not in offscreen]
        # the builder resolved the names; a named one it left out is a prop only when it is not one of them
        # under another name ("TOMMY" -> "CAPTAIN TOMMY")
        extra = [n for n in named if not any(n.lower() in p.lower() or p.lower() in n.lower() for p in people)]
        # a cast member the shot names that the builder left out is still in the shot: drawn, by their picture (a
        # rag doll named with the boy and the action figure was dropped and came back as a bare prop name, "Dot.")
        people += [n for n in extra if cast and cast_records.cast_only(cast, [n])]
        extra = [n for n in extra if not cast or not cast_records.cast_only(cast, [n])]
        # the builder also resolves names the book holds as props ("The Sunflower"): those are props here (the
        # sunflower drawn as a figure with no picture and no words came out twice, robot 2-minute film S001-01)
        as_props = [n for n in people if book_props and cast_records.find(book_props, n)
                    and not (cast and cast_records.cast_only(cast, [n]))]
        people = [n for n in people if n not in as_props]
        extra = as_props + [n for n in extra if n not in as_props]
    else:
        people = cast_records.cast_only(cast, named) if cast else named
        extra = [n for n in named if n not in people]
    # a name the shot list puts with the characters that the book holds as a prop or a group ("The Sunflower",
    # "The Crows") is drawn as a prop, never locked in as a figure
    prop_names = [str(p) for p in sh.get("props") or [] if str(p).strip()]
    prop_names += [n for n in extra if n not in prop_names]
    # a cast member listed with the props too ("props": ["Toy Chest", "Max", "Dot"]) is drawn as a figure: not
    # also a prop line ("Max. Dot.")
    prop_names = [n for n in prop_names if not any(cast_records.bare_name(n).lower() == cast_records.bare_name(p).lower()
                                                   for p in people)]

    refs: list[Path] = []
    roles: list[dict[str, Any]] = []

    def add_ref(p: Path, role: str, name: str, rid: str = "", view: str = "") -> int:
        refs.append(p)
        roles.append({"image": len(refs), "role": role, "name": name, "id": rid, "path": str(p), "view": view})
        return len(refs)

    # 1. the cast: each by its own picture (up to 3; the shot-list standard is 1-2), never re-described. A fourth and
    # fifth member are still in the shot, by their look in words: dropped, the two toys a boy carries into the kitchen
    # were missing from the prompt and the model drew his mother twice to fill the frame
    cast_lines: list[str] = []
    cast_names: list[str] = []
    for i, name in enumerate(people):
        ent = cast_records.find(cast, name) or {"name": name}
        rec = ent.get("record") if isinstance(ent.get("record"), dict) else {}
        disp = str(ent.get("name") or name)
        outfit = cast_records.outfit_for(rec, sc_id) if (rec and rec.get("outfits")) else ""
        first_outfit = str(rec.get("outfit") or "") if rec else ""
        _wear, oid = keyframe_context.match_wardrobe_state(ctx, disp, sc_id, str(sc.get("heading") or ""))
        cast_names.append(disp)
        slot = i < 3 and len(refs) < MAX_REFS
        pic, view = turnaround_view(pd, disp, sh, oid) if slot else (None, "")
        h = hint.get(name) or {}
        if pic is None and slot and h.get("ref_path") and Path(str(h["ref_path"])).is_file():
            pic, view = Path(str(h["ref_path"])), "reference"
        if pic is None and slot:
            p2, _url, _src = keyframe_context.find_character_visual_ref(ctx, disp, prefer_outfit=oid, prefer_single_view=True)
            pic, view = (p2, "reference") if p2 is not None else (None, "")
        what = cast_records.clean_field(rec.get("who") or "") if rec else ""
        if pic is not None:
            n = add_ref(pic, "character", disp, str(ent.get("id") or ""), view)
            line = (f"{disp} from image {n}, seen from behind in the near foreground: only the back of the head and "
                    f"one shoulder, out of focus" if from_behind(sh, disp)
                    else f"{disp} from image {n}, exactly as in image {n}, in full view")
            limbs = str(rec.get("limbs") or "").strip() if rec and rec.get("kind") in ("machine", "creature") else ""
            if limbs:
                line += f", with exactly {cast_records._and(cast_records.limb_text(limbs))}"
            if outfit and outfit.strip().lower() != first_outfit.strip().lower():
                line += f", now wearing {outfit} instead of the clothes in image {n}"
            cast_lines.append(line + ".")
            roles[-1]["label"] = f"Image {n} is {disp}" + (f" ({what})" if what else "") + "."
        else:
            look = (cast_records.compile_token({**rec, "outfit": outfit or first_outfit}) if rec
                    else str(h.get("look") or ent.get("token") or ""))
            cast_lines.append(f"{disp}: {cast_records.clean_field(look)}." if look else f"{disp}.")

    # 2. the set: its Step 13 plate
    heading = str(sc.get("heading") or "")
    own_set = keyframe_context.picked_set(ctx, sh)            # the set the user gave this shot in Step 18
    set_key, set_png, _hits = keyframe_context.match_location_context(ctx, heading, sh)
    heading = keyframe_context.shot_heading(ctx, heading, sh)
    from studio_app import set_views
    seen_from = set_views.for_shot(ctx, set_png, sh)          # the set as this shot's camera sees it
    set_png = seen_from["path"]
    # match_location_context answers with the location's description: name the set by its record name ("ROOFTOP")
    loc_rec = ({"token": "", **((ctx.get("locations") or {}).get(own_set) or {}), "name": _hits[0]} if own_set else
               next((v for v in (ctx.get("locations") or {}).values()
                    if set_key and set_key in (str(v.get("token") or ""), str(v.get("name") or ""))), None))
    place = str((loc_rec or {}).get("name") or keyframe_context._plain_place(heading) or "the location")
    place = re.sub(r"^(?:the|a|an)\s+", "", place.strip(), flags=re.IGNORECASE) or "location"
    set_line = ""
    if set_png is not None and len(refs) < MAX_REFS:
        n = add_ref(set_png, "set", place)
        roles[-1]["label"] = f"Image {n} is the {place.lower()} set, empty."
        set_line = f"in the {place.lower()} from image {n}, keeping its layout, landmarks and light"
    else:
        loc = loc_rec or (ctx.get("locations") or {}).get(keyframe_context._norm_key(place)) or {}
        tok = cast_records.clean_field(loc.get("token") or "") if loc else ""
        set_line = f"in the {place.lower()}" + (f": {tok}" if tok else "")

    # 3. the props: a Step 10 plate when there is room, else the book's words
    prop_lines: list[str] = []
    images = ctx.get("prop_images") or {}
    # a viewscreen, window or POV shot: what fills the screen is its subject (#6: S012-01 and S019-07 came out as an
    # empty bridge). The Step 10 picture of the planet or rock the shot names goes first, with a line saying so.
    shot_text = f"{sh.get('composition') or ''} {sh.get('action') or ''}"
    screen_word, screen_text = _screen_sentences(shot_text, str(sh.get("type") or ""))
    on_screen: list[str] = []
    if screen_word:
        low_text = keyframe_context._norm_key(screen_text)
        on_screen = [str(v.get("name") or k) for k, v in images.items()
                     if k and len(k) > 2 and re.search(rf"\b{re.escape(k)}\b", low_text)]
        prop_names = on_screen + [n for n in prop_names if n not in on_screen]
    # the book's props (the story's recurring objects: THE SUNFLOWER in 25 shots) take the picture slots before a
    # shot's own small props (a dried leaf in 4); S001-01 sent the leaf's plate and drew the sunflower from words
    ordered = list(dict.fromkeys(prop_names))
    ordered.sort(key=lambda n: 0 if (book_props and cast_records.find(book_props, n)) else 1)
    for pn in ordered[:3]:
        key = keyframe_context._norm_key(pn)
        # whole words only (Gemini B4): "ring" took the ring's plate for "Saturn's rings", "ball" for "ballroom"
        ent = images.get(key) or next((v for k, v in images.items() if k and _same_words(k, key)), None)
        bp = cast_records.find(book_props, pn)
        disp = str((bp or {}).get("name") or pn)
        if ent and len(refs) < MAX_REFS and _png(Path(ent["path"])) is not None:
            n = add_ref(Path(ent["path"]), "prop", disp, str((bp or {}).get("id") or ""))
            roles[-1]["label"] = f"Image {n} is {disp.lower() if disp.lower().startswith('the ') else 'the ' + disp.lower()}."
            if pn in on_screen and screen_word:
                prop_lines.append(f"The {screen_word.lower()} is filled by {disp} from image {n}, "
                                  f"large and clear: {disp} is the subject of this shot.")
            else:
                prop_lines.append(f"{disp} from image {n}, exactly as in image {n}.")
        else:
            tok = cast_records.clean_field((bp or {}).get("token") or "") if bp else ""
            # no picture slot left (three of the cast and the set): its Step 10 description, so it is the same object
            # as in the shot before (a toybox drawn from its name alone came out another box)
            tok = tok or cast_records.clean_field(re.sub(r"(?i),?\s*(?:clean\s+)?neutral framing.*$|,?\s*with no characters.*$",
                                                         "", str((ent or {}).get("prompt") or "")), NO_LIMIT)
            if tok:
                prop_lines.append(f"{disp}: {tok}.")
            else:
                # its name alone ("patterned area rug.") read as a stray fragment: a sentence saying it is there
                low = disp if disp[:1].isupper() and disp.upper() == disp else disp.lower()
                what = low if re.match(r"(?i)(?:the|a|an)\s", low) else (("an " if low[:1] in "aeiou" else "a ") + low)
                prop_lines.append(f"{what[:1].upper()}{what[1:]} is in the shot.")

    size = str(sh.get("type") or "").upper()
    framing = _SIZE_WORDS.get(size, (f"{size} shot" if size else "Shot"))
    angle = str(sh.get("angle") or "").strip()
    angle = "" if angle.lower() in ("straight", "eye", "eye level", "eye-level", "") else angle
    # one still moment, as the picture checks want it ("caught mid-step", never "moves" or "then"): the same reading
    # the old builder used (prompt_review.still_text), one held pose per character across the parts
    from studio_app import prompt_review

    posed: set[str] = set()
    absent = keyframe_context.absent_characters(ctx, list(people) + [n for n, _h in off]) if named or sh.get("cast_by_user") else []

    def still(text: str) -> str:
        text = name_groups(_sentences(text), [str(x) for x in people])
        return prompt_review.still_text(keyframe_context.still_moment(text), list(people),
                                        posed=posed, absent=absent)

    composition = still(sh.get("composition") or "")
    action = still(sh.get("action") or "")
    blocking = still(sh.get("blocking") or "")
    # the shot list often repeats one sentence in composition, blocking and action: it is said once
    said: set[str] = set()

    def once(text: str) -> str:
        keep = []
        for sent in re.split(r"(?<=[.!?])\s+", text):
            k = re.sub(r"[^a-z0-9]+", " ", sent.lower()).strip()
            if k and k not in said:
                said.add(k)
                keep.append(sent)
        return " ".join(keep)

    composition, blocking, action = once(composition), once(blocking), once(action)
    composition, blocking, action = placed_once([composition, blocking, action], [str(x) for x in people])
    if set_png is not None:
        # one locked set (#6): "the curved panoramic bridge", "the Saturn reveal set" made a second design of it
        composition, blocking, action = (_OTHER_SET_RE.sub("", t).strip() for t in (composition, blocking, action))
        set_line += f" (the one {place.lower()} of the film: no other version of it)"
    # a pictured full figure put out of sight ("at the wheel", "in the cab") is moved beside the vehicle: the model
    # draws the whole reference figure anyway and a second one appeared (film 2 shot 11; prompt_rules rule 5)
    import prompt_rules

    pictured = [r["name"] for r in roles if r["role"] == "character"]
    blocking, _ = prompt_rules.unhide(blocking, pictured)
    action, _ = prompt_rules.unhide(action, pictured)
    light = _sentences(sh.get("lighting") or "").rstrip(".")
    expression = still(sh.get("expression") or "")
    style = _style_for(pd, list(people), cast)
    names = cast_names or [str(x) for x in people]

    # nobody in the shot: said first, or the model puts the character the composition names in it ("Fox's POV")
    parts = ["EMPTY FRAME: nobody is in the shot, only the place." if not people else ""]
    parts.append(" ".join(r["label"] for r in roles if r.get("label")))
    parts.append(f"{framing}{', ' + angle if angle else ''}, {set_line}.")
    # Shot setup's real camera: how its lens draws (shot_setup.lens_phrase); only set by a shot laid out there
    if str(sh.get("lens") or "").strip():
        parts.append(str(sh["lens"]).strip())
    parts += cast_lines + prop_lines
    for who, how in off:
        if "shadow" in how.lower() or "silhouette" in how.lower():
            parts.append(f"{who} is NOT in frame: only its {'silhouette' if 'silhouette' in how.lower() else 'shadow'} "
                         "falls across the scene.")
    if composition:
        parts.append(composition)
    if blocking:
        parts.append(blocking)
    if action:
        parts.append(action)
    if expression and size in _CLOSE:
        parts.append(expression)
    if light:
        parts.append(f"Light: {light}.")
    if names:
        # each cast member once (the duplicate fox); not "only": a flock or a crowd the shot holds as props stays
        parts.append(f"{names[0]} appears once, with no other people." if len(names) == 1
                     else f"{' and '.join(names)} appear once each, with no other people.")
        # a cast with no people at all (insects, robots, animals): a crowd is drawn as humans unless told (film 2
        # shot 20's party; prompt_rules rule 4)
        if cast and not prompt_rules.has_people(prompt_rules.facts_from_book(cast)):
            parts.append("There are no people anywhere.")
    from studio_app import reference_clean        # the shot's words without franchise names (#7); the look's own stay
    prompt = reference_clean.strip_franchise(" ".join(p.strip() for p in parts if p and p.strip()))
    prompt = dry_interior(prompt, heading)
    if style:
        prompt += f" Style: {style}."
    return {"prompt": prompt, "refs": refs, "roles": roles, "cast": names, "props": prop_names, "set": place, "style": style,
            "end_view": seen_from["end"],
            "scene_id": sc_id, "shot": sh, "heading": heading,
            "shot_id": f"{sc_id}-{int(sh.get('n') or 0):02d}" if str(sh.get('n') or '').isdigit() else sc_id}


_INTERIOR_RE = re.compile(r"^\s*(?:INT\.?|INTERIOR)\b(?!\.?\s*/\s*EXT)", re.I)     # INT./EXT. is both: left alone
_RAIN_RE = re.compile(r"(?i)\b(?:rain|drizzle|downpour|droplets?|rivulets?|storm)\b")
_RAIN_STREAKS = (
    (re.compile(r"(?i)\bwith rain streaks running down its panes\b"), "showing grey rainy daylight outside"),
    (re.compile(r"(?i)\brain runs down the glass in steady rivulets[^.]*"), "grey rainy weather is seen outside through the window"),
    (re.compile(r"(?i)\brain[- ]streaked\b|\brain streaks\b|\bsteady rivulets\b"), "overcast rainy"),
)


def dry_interior(prompt: str, heading: str) -> str:
    """An indoor scene with rain in its words keeps the rain outside: a CFG-1 model (FLUX.2 Klein) put droplets on the
    lens, the TV and the floor, and drew a window where the hall is (Gemini B1: the guard was only in the old builder)."""
    if not _INTERIOR_RE.match(heading or "") or not _RAIN_RE.search(prompt):
        return prompt
    for rx, plain in _RAIN_STREAKS:
        prompt = rx.sub(plain, prompt)
    return prompt + " The rain is only outside the existing windows: the room, its floor and its people are dry."


END_MIN_CHANGE = 0.02      # share of the picture that must visibly change for an end keyframe to be kept


def changed_share(start_png: Path, end_png: Path) -> float:
    """The share of the picture that visibly differs between two keyframes (grey levels 40+ apart at 256x144).
    Measured on the robot 2-minute film: end frames FLUX copied from the start changed 0-1.6%, real ones 7-8%."""
    from PIL import Image, ImageChops

    a = Image.open(start_png).convert("L").resize((256, 144))
    b = Image.open(end_png).convert("L").resize((256, 144))
    hist = ImageChops.difference(a, b).histogram()
    return sum(hist[41:]) / float(256 * 144)


def plan_end(pd: Path, slug: str, shot_id: str, start_png: Path, *, ctx: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The end keyframe of a shot: the rendered start keyframe is image 1 (the place, camera and light), the cast
    pictures follow, and the prompt says only where the shot ends (the shot list's `end`, else the end of its action).
    Step 19 then animates from the start picture to this one."""
    import cast_records

    base = plan_shot(pd, slug, shot_id, ctx=ctx)
    if base is None or _png(start_png) is None:
        return None
    sh = base["shot"]
    end_txt = _sentences(sh.get("end") or "")
    if not end_txt:
        act = _sentences(sh.get("action") or "")
        if not act:
            return None
        end_txt = f"The moment this has just finished: {act}"
    end_view = base.get("end_view")
    if end_view:
        # a pan or a zoom: the same people in the set as seen from where the camera ends. Drawn as a shot of its own; with
        # the start picture as image 1 the model drew the start picture again (0.1% of it changed)
        there = {"set_view": end_view["id"], "set_view_end": ""}
        said = {**there, "action": end_txt, "composition": "", "blocking": ""}
        end = plan_shot(pd, slug, shot_id, ctx=ctx, changes=said)
        silent = plan_shot(pd, slug, shot_id, ctx=ctx, changes={**said, "action": ""})
        if end and silent and end["prompt"] == silent["prompt"]:
            # nothing of the end was left (it names somebody who is not in the shot): they stay as the shot begins
            return plan_shot(pd, slug, shot_id, ctx=ctx, changes=there)
        return end
    refs: list[Path] = [start_png]
    roles: list[dict[str, Any]] = [{"image": 1, "role": "start", "name": shot_id, "path": str(start_png)}]
    lines: list[str] = []
    for r in base["roles"]:
        if r["role"] != "character" or len(refs) >= MAX_REFS:
            continue
        refs.append(Path(r["path"]))
        n = len(refs)
        roles.append({**r, "image": n})
        lines.append(f"{r['name']} looks exactly as in image {n}.")
    names = base["cast"]
    # everything the end text does not move stays as image 1 has it (the end frame of S001-01 lost both crows)
    keep = [str(x) for x in base.get("props") or [] if str(x).strip()]
    stay = ("Everything else stays exactly where image 1 has it" + (f", including {', '.join(keep[:4])}" if keep else "")
            + ".")
    style = base.get("style") if "style" in base else style_phrase(pd)
    prompt = " ".join(x for x in (
        "Image 1 is the first frame of this shot.",
        " ".join(f"Image {r['image']} is {r['name']}." for r in roles[1:]),
        f"The last frame of the same shot, a few seconds later: the same place, the same camera position and framing, "
        f"the same light as image 1. What has changed since image 1: {end_txt}",
        stay,
        " ".join(lines),
        (f"{names[0]} appears once, with no other people." if len(names) == 1
         else f"{' and '.join(names)} appear once each, with no other people.") if names else "",
        f"Style: {style}." if style else "",
    ) if x)
    return {"prompt": cast_records.strip_notes(prompt), "refs": refs, "roles": roles, "cast": names,
            "scene_id": base["scene_id"], "shot": sh}
