"""The user's World Rules (Step 09, project_rules.json) in the pictures' prompts (2026-12-28: only the writers read them).

for_picture(pd, step, names, place, text) says which rules a picture gets: {"say": what it shows, "avoid": what it must not}.
A rule is one line. It goes only where it applies:
  - it names somebody of the cast: their turnaround (Step 12) and the keyframes they are in (Step 18);
  - it names a place: that set (Step 13) and its scenes' keyframes;
  - it names a prop: that prop's picture (Step 10) and the keyframes whose prompt has it;
  - it names none of them ("The year is 1938", "It always snows"): every set and keyframe, not the cast and props, which
    stand on a plain background.
"Never", "no" and "without" go into the words to avoid: a picture model draws what it reads, also after "no".
A rule about how shots follow each other ("Track handheld items across cuts") says nothing one picture can show: the
writers and the audits read it.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

PROPS, TURNAROUNDS, SETS, KEYFRAMES = 10, 12, 13, 18
_BETWEEN = re.compile(r"(?i)\b(?:across|between|throughout|consecutive|consistent(?:ly)?|consistency|within each|every scene|"
                      r"from shot to shot|unless a scene|continuity|each sequence)\b")
_NOT = re.compile(r"(?i)\b(?:must\s+never|must\s+not|should\s+not|shouldn't|do\s+not|does\s+not|don't|doesn't|is\s+not|are\s+not|"
                  r"isn't|aren't|never|not|no|without|avoid|nobody|none)\b")
_LABEL = re.compile(r"^\s*(?:[-*•]\s*|\d+[.)]\s*)?(?:(wardrobe|props?|atmosphere|world|era|period|place|places|cast|characters?|tone|physics|rules?)\s*:\s*)?", re.I)


def lines(pd: Path) -> list[str]:
    import crew
    return [ln.strip() for ln in crew.read_rules(pd)["body"].splitlines() if _LABEL.sub("", ln).strip()]


def _named(text: str, name: str) -> bool:
    name = re.sub(r"(?i)^the\s+", "", name.strip())
    return bool(name) and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def _names(entries: Any) -> list[list[str]]:
    """Each entry's names, itself first: a character is meant by an alias too."""
    out = []
    for e in entries or []:
        if isinstance(e, str):
            out.append([e])
        elif isinstance(e, dict) and e.get("name"):
            out.append([str(e["name"]), *[str(a) for a in e.get("aliases") or [] if a]])
    return out


def _about(rule: str, entries: Any) -> list[str]:
    """The names of the entries a rule is about; of names inside one another (TOMMY, CAPTAIN TOMMY) the longest counts."""
    hits = [(n[0], x) for n in _names(entries) for x in n if _named(rule, x)]
    return list(dict.fromkeys(full for full, x in hits
                              if not any(len(y) > len(x) and _named(y, x) and full != other for other, y in hits)))


def _book(pd: Path) -> dict[str, Any]:
    import continuity_book
    b = continuity_book.load(pd)
    return b if isinstance(b, dict) else {}


def _split(rule: str) -> tuple[str, str]:
    """(what to show, what to avoid) of one rule."""
    show, avoid = [], []
    for s in re.split(r"(?<=[.!?;])\s+", _LABEL.sub("", rule, count=1).strip()):
        m = _NOT.search(s)
        if not m:
            show.append(s.strip(" .;"))
            continue
        who, what = s[:m.start()].strip(" ,;:"), s[m.end():].strip(" .;!")
        what = re.sub(r"(?i)^(?:be|any|a|an|the|use|show|have|has|add)\s+", "", what)
        if what:
            avoid.append(f"{who} {what}".strip() if who and not re.fullmatch(r"(?i)(?:there\s+(?:is|are)|it|we|and|but|please)", who) else what)
    return ". ".join(show), ", ".join(avoid)


def _where(rule: str, book: dict[str, Any]) -> dict[str, list[str]]:
    return {"cast": _about(rule, book.get("characters")), "places": _about(rule, book.get("locations")), "props": _about(rule, book.get("props"))}


def for_picture(pd: Path, step: int, *, names: list[str] | tuple[str, ...] = (), place: str = "", text: str = "") -> dict[str, str]:
    rules = [r for r in lines(pd) if not _BETWEEN.search(r)]
    if not rules:
        return {"say": "", "avoid": ""}
    book = _book(pd)
    here = {n.lower() for n in names}
    say, avoid = [], []
    for r in rules:
        w = _where(r, book)
        if step == TURNAROUNDS:
            fits = bool({c.lower() for c in w["cast"]} & here) and not w["places"]
        elif step == PROPS:
            fits = bool({p.lower() for p in w["props"]} & here) and not w["cast"]
        elif step == SETS:
            fits = not w["cast"] and not w["props"] and (not w["places"] or any(_named(place, p) or _named(p, place) for p in w["places"]))
        else:
            fits = ((not w["cast"] or bool({c.lower() for c in w["cast"]} & here))
                    and (not w["places"] or any(_named(f"{place} {text}", p) for p in w["places"]))
                    and (not w["props"] or bool(w["cast"]) or any(_named(text, p) for p in w["props"])))
        if fits:
            a, b = _split(r)
            say += [a] if a else []
            avoid += [b] if b else []
    return {"say": ". ".join(say), "avoid": ", ".join(avoid)}


def report(pd: Path) -> list[dict[str, str]]:
    """What the page says after a save: each rule and the pictures it goes into."""
    book, out = _book(pd), []
    for r in lines(pd):
        w = _where(r, book)
        if _BETWEEN.search(r):
            used = "read by the writers and the audits: it is about how shots follow each other, which one picture cannot show"
        elif w["cast"]:
            used = f"Step 12 pictures of {', '.join(w['cast'])}, and the Step 18 keyframes they are in"
        elif w["props"]:
            used = f"Step 10 picture of {', '.join(w['props'])}, and the Step 18 keyframes that have it"
        elif w["places"]:
            used = f"Step 13 pictures of {', '.join(w['places'])}, and the Step 18 keyframes there"
        else:
            used = "every Step 13 set and Step 18 keyframe"
        show, avoid = ("", "") if _BETWEEN.search(r) else _split(r)
        out.append({"rule": r, "used": used, "how": "as words to avoid" if avoid and not show else ""})
    return out


def quietly(pd: Path, step: int, **kw: Any) -> dict[str, str]:
    """for_picture, and nothing when the book or the rules cannot be read: a picture is still made."""
    try:
        return for_picture(pd, step, **kw)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        import logging
        logging.getLogger("studio.world_rules").exception("the world rules were not read")
        return {"say": "", "avoid": ""}
