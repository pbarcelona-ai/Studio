"""The traits a description states (age, beard, glasses, hair colour, ...) and where a later step lost or changed one.

A film's Gus had "a grey beard" in the story and none in the continuity book, and a boy of nine was twelve in the script:
each later step copied the mistake. story_facts.py compares clothes and colours; this compares what a person has and is.

  traits("a man of 70 with a grey beard")   -> {"age": (70, 70), "beard": "grey"}
  differ(told, now)                         -> [("beard", "a grey beard", "")]   what is missing or changed, in words
  about(text, name, others)                 -> the parts of a script's action that describe that character
"""
from __future__ import annotations

import re
from typing import Any

import story_facts

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUM = rf"(?:\d{{1,3}}|(?:{'|'.join(_TENS)})(?:[- ](?:{'|'.join(_ONES[1:10])}))?|{'|'.join(_ONES[1:])})"
_AGE = re.compile(rf"(?i)\b(?:({_NUM})[- ]years?[- ]olds?\b|(?:aged?|age\s+of)\s+({_NUM})\b(?!\s*(?:inch|feet|foot|cm|m\b)))")
_DECADE = re.compile(r"(?i)\bin\s+(?:his|her|their|the)\s+(early|mid|late)?[- ]*(twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)\b")
_DECADES = dict(zip(("twenties", "thirties", "forties", "fifties", "sixties", "seventies", "eighties", "nineties"), range(20, 100, 10)))
# what a person has: the trait, and the words that say it
MARKS = {"beard": "beards?|bearded|goatee", "moustache": "moustaches?|mustaches?", "glasses": "glasses|spectacles|eyeglasses",
         "freckles": "freckles?|freckled", "scar": "scars?|scarred", "bald head": "bald|balding", "braids": "braids?|braided|pigtails?|plaits?",
         "ponytail": "ponytails?", "eyepatch": "eye[- ]?patch", "wheelchair": "wheelchair", "walking stick": "walking (?:stick|cane)|cane"}
_COLOUR = "|".join(story_facts.COLOURS)
_NOT = re.compile(r"(?i)\b(?:no|not|without|never|clean-shaven,?\s+no|lost|shaved)\b[^,.;]{0,24}$")


def number(word: str) -> int:
    w = word.lower().replace("-", " ").split()
    if w[0].isdigit():
        return int(w[0])
    return sum(_TENS.get(x, _ONES.index(x) if x in _ONES else 0) for x in w)


def age(text: str) -> tuple[int, int] | None:
    """(youngest, oldest) the text says, None when it says no age."""
    m = _AGE.search(text)
    if m:
        n = number(m.group(1) or m.group(2))
        return (n, n) if 0 < n < 130 else None
    d = _DECADE.search(text)
    if not d:
        return None
    lo = _DECADES[d.group(2).lower()]
    part = {"early": (0, 4), "mid": (3, 7), "late": (6, 9)}.get(str(d.group(1) or "").lower(), (0, 9))
    return lo + part[0], lo + part[1]


def traits(text: str) -> dict[str, Any]:
    text = " ".join(str(text or "").split())
    out: dict[str, Any] = {}
    a = age(text)
    if a:
        out["age"] = a
    for name, words in MARKS.items():
        for m in re.finditer(rf"(?i)(?:\b({_COLOUR})\s+(?:[a-z-]+\s+){{0,2}}?)?\b(?:{words})\b", text):
            if not _NOT.search(text[:m.start()]):
                out.setdefault(name, story_facts._colour(m.group(1)) if m.group(1) else "")
                break
    hair = re.search(rf"(?i)\b({_COLOUR})(?:[- ](?:{_COLOUR}))?\s+(?:[a-z-]+\s+){{0,2}}?hair\b", text)
    if hair and not _NOT.search(text[:hair.start()]):
        out["hair"] = story_facts._colour(hair.group(1))
    return out


def in_words(name: str, value: Any) -> str:
    if name == "age":
        return f"{value[0]} years old" if value[0] == value[1] else f"{value[0]} to {value[1]} years old"
    return f"{value} {name}".strip()


def differ(told: dict[str, Any], now: dict[str, Any], *, missing: bool = True) -> list[tuple[str, str, str]]:
    """[(trait, as told, as it is now)]: "" now = it is gone. missing=False: only what is stated otherwise (a script's scene
    does not have to say everything)."""
    out = []
    for k, v in told.items():
        if k not in now:
            if missing:
                out.append((k, in_words(k, v), ""))
        elif k == "age":
            if v[0] > now[k][1] or now[k][0] > v[1]:
                out.append((k, in_words(k, v), in_words(k, now[k])))
        elif v and now[k] and v != now[k]:
            out.append((k, in_words(k, v), in_words(k, now[k])))
    return out


def about(text: str, name: str, others: list[str]) -> str:
    """What the script's action says of `name` where it names them: "GUS (45), a grey beard, ..." up to the end of the
    sentence or the next character; an age right before the name ("the 9-year-old Gus") too. "GUS (45)" reads as an age."""
    parts = []
    stop = "|".join(re.escape(o) for o in others if o and not re.search(rf"(?i)\b{re.escape(name)}\b", o))
    for m in re.finditer(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", text):
        rest = re.split(r"[.!?;]", text[m.end():], maxsplit=1)[0]
        if stop:
            rest = re.split(rf"(?i)(?<!\w)(?:{stop})(?!\w)", rest, maxsplit=1)[0]
        rest = re.split(r"(?i)\b(?:looks? at|sees?|watch(?:es)?|toward|beside|next to|with (?:a|an|his|her|their) (?:friend|father|mother|brother|sister))\b", rest, maxsplit=1)[0]
        n = re.match(r"\s*[,(]\s*(\d{1,3})\s*[,)]", rest)
        parts.append((f"{n.group(1)} years old, " if n else "") + rest)
        before = re.search(rf"(?i)\b({_NUM}[- ]years?[- ]old)\s+(?:[a-z]+\s+)?$", text[:m.start()])
        if before:
            parts.append(before.group(1))
    return " . ".join(parts)
