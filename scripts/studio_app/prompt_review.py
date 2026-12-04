"""Every step audit reviews each prompt the step has saved (<project>/steps/<NN>_<step>/prompts/*.txt, step_files.py).

The rules for a prompt that makes a picture (Steps 09 Props, 10 Cast, 11 Lookdev, 12 Sets and 18 Keyframes):

  1. One of each character. Several characters may share a picture, but each one is in it only once: no "two foxes"
     when the fox is one character, no "another Tommy", no reflection or clone of a character, no character sheet,
     split screen or several views of a character in one picture.
  2. No movement. A picture is one still moment: no walking, running or turning, no "then" or "begins to", no camera
     move. (Step 19's video prompts describe motion and are not held to this.)
  3. Keyframes (Step 18) show the transition: the first keyframe of a scene is the exact moment the scene begins, carrying
     on from where the scene before ended (its place and the characters who are there), and the last keyframe of a scene
     is the moment it ends, with the characters who are there at its end. With the AI on, the AI also judges each
     scene-to-scene pair and suggests a rewrite.

review(pd, slug, step) returns the findings in the audit's issue format (early_prompt_audit._make_issue). The prompts are
not changed: each finding names the prompt file, quotes the words, and (with the AI) gives a suggested rewrite.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import step_layout

from . import step_files, step_numbers
from .audit_log import say

log = logging.getLogger("studio.prompt_review")

IMAGE_STEPS = (step_numbers.PROPS, step_numbers.CAST, step_numbers.TURNAROUNDS, step_numbers.SETS, step_numbers.KEYFRAMES)
_V = r"(?:s|es|ed|ing)?"
MOVEMENT = re.compile(r"\b(?:" + "|".join((
    r"walk" + _V, r"run(?:s|ning)?", r"ran", r"jump" + _V, r"leap(?:s|ed|ing|t)?", r"hop(?:s|ped|ping)?",
    r"fl(?:y|ies|ying|ew)", r"fall(?:s|ing)?", r"fell", r"climb" + _V, r"crawl" + _V, r"swim(?:s|ming)?", r"swam",
    r"dash" + _V, r"rush" + _V, r"hurr(?:y|ies|ied|ying)", r"chas(?:e|es|ed|ing)", r"spin(?:s|ning)?", r"spun",
    r"twirl" + _V, r"roll(?:ed|ing)", r"rolls\s+(?:across|down|over|away|off|into|toward|towards)",
    r"slid(?:e|es|ing)", r"tumbl(?:e|es|ed|ing)", r"sprint" + _V,
    r"approach" + _V, r"enter(?:s|ed|ing)", r"exit(?:s|ed|ing)", r"arriv(?:e|es|ed|ing)", r"leav(?:e|ing)",
    r"leaves\s+(?:the|a|his|her|their|through|for|behind)",
    r"mov(?:e|es|ed|ing)", r"movement", r"motion", r"turn(?:s|ed|ing)?\s+(?:around|away|toward|towards|to|back|left|right)",
    r"step(?:s|ped|ping)?\s+(?:forward|back|backward|into|out|toward|towards|onto|off)",
    r"begin(?:s|ning)?\s+to", r"began\s+to", r"start(?:s|ed|ing)?\s+to", r"then", r"after\s+that", r"followed\s+by",
    r"slowly", r"gradually", r"suddenly", r"as\s+(?:he|she|it|they)\s+\w+s",
    r"(?:camera\s+)?pan(?:s|ned|ning)\b(?!\s+(?:of|with|on|and))", r"pan\s+(?:left|right|across|over|up|down|to)",
    r"(?:camera\s+)?tilt(?:s|ing)\s+(?:up|down|toward|towards|to)", r"tilt\s+(?:up|down)",
    r"dolly\s+(?:in|out|shot|forward|back|zoom)", r"zoom" + _V, r"tracking\s+shot", r"push(?:es)?\s+in",
    r"pull(?:s)?\s+back", r"crane\s+shot", r"time[- ]lapse", r"sequence",
)) + r")\b", re.IGNORECASE)
MANY_VIEWS = re.compile(r"\b(?:(?:character|turnaround|model|reference|expression)\s+sheet|multiple\s+(?:views|angles|poses|panels)"
                        r"|front\s+and\s+(?:side|back|profile)\s+views?|several\s+views|split[- ]screen|side[- ]by[- ]side"
                        r"|collage|comic\s+panels|clones?|duplicates?|doppelg[aä]nger)\b",
                        re.IGNORECASE)
COUNT = r"(?:two|three|four|five|several|multiple|many|a\s+pair\s+of|a\s+group\s+of|twin)"   # not "both": "both Tommy and Judah"
OTHER = (r"(?:another|a\s+second|the\s+other|a\s+copy\s+of|copies\s+of|a\s+clone\s+of|clones\s+of"
         r"|(?:a\s+|the\s+|his\s+|her\s+|its\s+)?(?:reflection|mirror\s+image)\s+of)")


def _read_json(p: Path) -> Any:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else None
    except (OSError, ValueError):
        return None


def character_names(pd: Path, slug: str) -> list[str]:
    """The project's characters: the Step 10 dossiers and the continuity book's names."""
    names: set[str] = set()
    try:
        import character_tokens
        for e in character_tokens.list_characters(slug):
            n = str(e.get("name") or "") if isinstance(e, dict) else str(e or "")
            if n.strip():
                names.add(n.strip())
    except Exception as e:                       # the review must not fail on one unreadable dossier
        log.debug("character list of %s: %s", slug, e)
    try:
        import bookkit
        book = _read_json(bookkit.continuity_file(pd))
        for c in (book or {}).get("characters") or [] if isinstance(book, dict) else []:
            n = str(c.get("name") or "") if isinstance(c, dict) else ""
            if n.strip():
                names.add(n.strip())
    except Exception as e:
        log.debug("continuity book of %s: %s", slug, e)
    one: dict[str, str] = {}
    for n in sorted(names):                                  # "MOM" and "Mom" are one character
        n = re.sub(r"\s*\([^)]*\)", "", n).strip()           # "Kibble (shrinking to toy)" is Kibble
        if len(n) >= 2:
            one.setdefault(n.lower(), n)
    return sorted(one.values(), key=lambda n: (-len(n), n.lower()))


def _plural(word: str) -> str:
    w = word.lower()
    return w + "es" if w.endswith(("s", "x", "z", "ch", "sh")) else w + "s"


def duplicate_characters(text: str, names: list[str]) -> list[str]:
    """The words of the prompt that show one character more than once."""
    hits: list[str] = []
    low = " ".join(str(text or "").split())
    for name in names:
        n = re.escape(name.lower())
        p = re.escape(_plural(name))
        for rx in (rf"\b{COUNT}\s+(?:\w+\s+)?(?:{n}|{p})\b", rf"\b{OTHER}\s+(?:\w+\s+)?{n}\b", rf"\b{n}\s*(?:,|and|&)\s*{n}\b"):
            hits += [m.group(0) for m in re.finditer(rx, low, re.IGNORECASE)]
    hits += [m.group(0) for m in MANY_VIEWS.finditer(low)]
    seen: set[str] = set()
    return [h for h in hits if not (h.lower() in seen or seen.add(h.lower()))]


STILL = re.compile(r"(?:" + "|".join((                   # wording that describes a still scene, not movement
    r"sliding\s+(?:\w+\s+){0,2}(?:door|doors|glass|panel|window|lid)",
    r"running\s+(?:along|across|down|up|the\s+length|the\s+width|water|lights?|shoes)",
    r"(?:light|daylight|sunlight|moonlight|lamplight|glow|rays?|beams?|shadows?|haze|mist)\s+(?:\w+\s+){0,2}"
    r"(?:enters|enter|entering|falls|falling|fall|moves|leaving|leaves|spills|runs|running)",
    r"(?:fading|fades|darkening|darkens|shading|tapering|tapers|softening)\s+gradually",
    r"gradually\s+(?:toward|towards|into|to|fading|darker|lighter|darkening|brightening)",
    r"leaving\s+(?:the\s+)?(?:\w+\s+){0,4}(?:in\s+(?:shadow|darkness|silhouette)|subtle|dark|soft)",
    r"motion\s+blur", r"(?:frozen|caught|captured|paused|stopped)\s+(?:\w+\s+){0,2}mid[- ]?\w+",
)) + r")", re.IGNORECASE)


def movement_words(text: str) -> list[str]:
    """The words that describe movement or a sequence of moments (not light, layout or a frozen mid-action pose)."""
    t = str(text or "")
    still = [m.span() for m in STILL.finditer(t)]
    seen: set[str] = set()
    out = []
    for m in MOVEMENT.finditer(t):
        if any(a <= m.start() < b for a, b in still):
            continue
        w = m.group(0)
        if w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    return out


def _issue(**kw) -> dict[str, Any]:
    from .early_prompt_audit import _make_issue
    return _make_issue(**kw)


def _prompt_files(pd: Path, slug: str, step: int) -> list[tuple[str, str]]:
    """(file name, text) of every prompt the step has saved; the step's older saved prompts are written out first."""
    try:
        step_files.fill_in(pd, slug, step)
    except Exception as e:
        log.debug("fill_in %s step %s: %s", slug, step, e)
    folder = step_files.folder(pd, step, "prompts")
    out = []
    for f in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        try:
            out.append((f.name, f.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
    return out


# ------------------------------------------------------------------------------------------ Step 18: scene transitions

def _scenes(pd: Path) -> list[dict[str, Any]]:
    d = _read_json(step_layout.project_path(pd) / "shots" / "shotlist.json")
    return [s for s in (d.get("scenes") or []) if isinstance(s, dict)] if isinstance(d, dict) else []


def _shot_ids(sc: dict[str, Any]) -> list[str]:
    sid = str(sc.get("id") or sc.get("scene") or "")
    out = []
    for i, sh in enumerate(sc.get("shots") or [], start=1):
        if isinstance(sh, dict):
            out.append(f"{sid}-{int(sh.get('n') or i):02d}")
    return out


def _scene_people(pd: Path, sid: str, names: list[str], *, at_end: bool) -> list[str]:
    """The characters named in the scene's first (or last) action and dialogue lines of the screenplay."""
    doc = _read_json(step_layout.project_path(pd) / "screenplay" / f"scene-{sid}.json")
    els = [e for e in (doc or {}).get("elements") or [] if isinstance(e, dict)] if isinstance(doc, dict) else []
    els = els[-3:] if at_end else els[:3]
    text = " ".join(str(e.get("text") or "") + " " + str(e.get("character") or "") for e in els).lower()
    return [n for n in names if re.search(rf"\b{re.escape(n.lower())}\b", text)]


def _place_words(heading: str) -> list[str]:
    h = re.sub(r"^\s*(?:INT|EXT|INT/EXT|I/E)\.?\s*", "", str(heading or ""), flags=re.IGNORECASE)
    h = re.split(r"\s+-\s+", h)[0]
    return [w for w in re.findall(r"[A-Za-z']{4,}", h)]


def transition_findings(pd: Path, slug: str, prompts: dict[str, tuple[str, str]], names: list[str], *,
                        use_llm: bool) -> list[dict[str, Any]]:
    """Each scene's first keyframe shows the moment the scene begins (its place, who is there), carrying on from the
    scene before; its last keyframe shows the moment it ends (who is there at the end)."""
    out: list[dict[str, Any]] = []
    scenes = _scenes(pd)
    prev_last: tuple[str, str, str] | None = None             # (scene, shot, prompt) of the scene before
    for sc in scenes:
        sid = str(sc.get("id") or sc.get("scene") or "")
        shots = [s for s in _shot_ids(sc) if s in prompts]
        if not sid or not shots:
            continue
        first, last = shots[0], shots[-1]
        fname, ftxt = prompts[first]
        low = ftxt.lower()
        place = _place_words(sc.get("heading") or "")
        if place and not any(w.lower() in low for w in place):
            out.append(_issue(target="Step 18 Keyframes", field=fname, severity="major", scene_id=sid,
                              issue=f"{first} opens scene {sid} but does not show where it begins "
                                    f"({sc.get('heading')}): the first keyframe is the moment the scene starts",
                              current_text=ftxt, highlight=""))
        for who, shot, (fn, txt), end in ((_scene_people(pd, sid, names, at_end=False), first, prompts[first], False),
                                          (_scene_people(pd, sid, names, at_end=True), last, prompts[last], True)):
            missing = [n for n in who if not re.search(rf"\b{re.escape(n.lower())}\b", txt.lower())]
            if missing:
                out.append(_issue(target="Step 18 Keyframes", field=fn, severity="minor", scene_id=sid,
                                  issue=f"{shot} is the {'last' if end else 'first'} keyframe of scene {sid}: "
                                        f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} there at its "
                                        f"{'end' if end else 'start'} in the screenplay but not in the prompt",
                                  current_text=txt))
        if use_llm and prev_last is not None:
            say(f"AI check of the transition {prev_last[0]} -> {sid}…")
            out += _ai_transition(prev_last, (sid, first, ftxt), fname)
        prev_last = (sid, last, prompts[last][1])
    return out


def _ai_transition(before: tuple[str, str, str], after: tuple[str, str, str], fname: str) -> list[dict[str, Any]]:
    from .early_prompt_audit import _call_ai_json
    ask = (
        "Two storyboard keyframe prompts of a film, each one still picture. The first is the last moment of scene "
        f"{before[0]} (shot {before[1]}), the second the first moment of scene {after[0]} (shot {after[1]}).\n\n"
        f"LAST OF {before[0]}: {before[2]}\n\nFIRST OF {after[0]}: {after[2]}\n\n"
        "Does the second describe the exact moment the new scene begins, as one still picture that carries on from the "
        "first (characters who are in both keep their look, nothing jumps), with every character shown only once and "
        'no movement? Reply with JSON only: {"ok": true|false, "issue": "what is wrong, one sentence", '
        '"rewrite": "the second prompt rewritten as that exact still moment"}')
    try:
        res, _model = _call_ai_json(ask, use_llm=True, timeout=40.0)
    except Exception as e:
        log.debug("AI transition check: %s", e)
        return []
    if not isinstance(res, dict) or res.get("ok", True) is True or not str(res.get("issue") or "").strip():
        return []
    opts = [{"label": "Use this rewrite", "summary": "AI suggestion", "replacement_text": str(res.get("rewrite") or "")}] \
        if str(res.get("rewrite") or "").strip() else None
    return [_issue(target="Step 18 Keyframes", field=fname, severity="major", scene_id=after[0],
                   issue=f"{after[1]} (scene {before[0]} -> {after[0]}): {str(res['issue']).strip()}",
                   current_text=after[2], options=opts)]


# ------------------------------------------------------------------------------------------------------ the review

def review(pd: Path, slug: str, step: int, *, use_llm: bool = False) -> dict[str, Any]:
    """Review every saved prompt of `step`. Returns {"step", "prompts", "issues"}; a step without picture prompts only
    reports how many prompts it has."""
    step = step_files.check_step(step)
    files = _prompt_files(pd, slug, step)
    issues: list[dict[str, Any]] = []
    if step in IMAGE_STEPS and files:
        names = character_names(pd, slug)
        label = f"Step {step:02d} {step_numbers.STEPS[step - 1][3]}"
        for k, (fname, text) in enumerate(files, start=1):
            say(f"Prompt {k}/{len(files)}: {fname[:-4]}")
            dup = duplicate_characters(text, names)
            if dup:
                issues.append(_issue(target=label, field=fname, severity="major",
                                     issue=f"{fname[:-4]}: a character is in this picture more than once ("
                                           + "; ".join(f'"{d}"' for d in dup) + "). Each character may appear only once.",
                                     current_text=text, highlight=dup[0]))
            mv = movement_words(text)
            if mv:
                issues.append(_issue(target=label, field=fname, severity="major",
                                     issue=f"{fname[:-4]}: describes movement (" + ", ".join(f'"{m}"' for m in mv)
                                           + "). A picture prompt describes one still moment.",
                                     current_text=text, highlight=mv[0]))
        if step == step_numbers.KEYFRAMES:
            by_shot = {}
            for fname, text in files:
                m = re.match(r"^(S\d+-\d+)\b", fname)
                if m:
                    by_shot[m.group(1)] = (fname, text)
            say("Checking each scene's first and last keyframe (the scene transitions)…")
            issues += transition_findings(pd, slug, by_shot, names, use_llm=use_llm)
    return {"step": step, "prompts": len(files), "issues": issues}
