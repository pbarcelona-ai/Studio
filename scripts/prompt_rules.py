"""Picture-prompt rules learned on film 2 (projects/prompts/ft02a_klein_iter/ROUNDS.md), applied from cast facts so a user
never has to find them by trial and error.

A cast sheet is a list of facts, one per character, prop or group:
  {"name": "Bix", "kind": "creature", "picture": true,
   "description": "a small glossy cobalt-blue beetle courier with a red cap ...",   # the words Studio pastes in shots
   "scale": "Bix is small, about the height of the truck's cab door",
   "key": "its silver wind-up key on the driver's door",     # a detail the picture has that the words must keep
   "many": false,                                              # a group: many of these is intended
   "every": "Every guest at the party is a small insect from the party guests image",
   "look": {"colour": "blue", "nouns": ["beetle", "bix"]}}   # how the picture check recognises it

The rules (compile):
  1. a character or prop with a picture is named, never described (the pasted description is taken out);
  2. a prop's key detail is said once, at its first mention, so the model keeps it;
  3. one size line per figure in the shot, from the sheet;
  4. count lines: "There is only one Bix in the picture"; "no people anywhere" for a cast with no people;
  5. a full-figure character placed out of sight (at the wheel, in the cab) is moved beside the vehicle in full view:
     the model draws the whole reference figure anyway, and a second one appears (film 2 shot 11);
  6. a shot with no action verb, and invented nouns the sheet does not explain, are reported (notes) for the writer.

The check (check) compares what a local vision model lists (studio_app.cast_check.describe) with the sheet; patch()
turns the problems it finds into prompt lines for the next try.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_HIDDEN = re.compile(r"(?i)\b(?:(?:on|at|behind|grips?|grabs?|holds?)\s+(?:the|his|her|its)\s+(?:steering\s+)?wheel|"
                     r"in(?:side)?\s+(?:the|his|her)\s+(?:cab|cabin|driver'?s\s+seat)|from\s+the\s+driver'?s\s+seat)\b")
_VERB = re.compile(r"(?i)\b[a-z]+(?:s|es|ing)\b")
_NOT_VERB = {"its", "his", "this", "is", "was", "has", "glass", "grass", "less", "across", "lens", "lights", "shadows",
             "leaves", "drops", "rays", "balls", "spots", "guests", "insects", "characters", "colours", "flowers",
             "clouds", "trees", "stones", "wheels", "ropes", "eyes", "cheeks", "hands", "legs", "wings", "lettuce",
             "morning", "evening", "sparkling", "building", "something", "nothing", "everything", "ceiling"}
_COMPOUND = re.compile(r"\b([a-z]+-[a-z]+\s+[a-z]+)\b")
_CONSTRAINT_OLD = re.compile(r"(?i)keep every character's colours, outfit and size identical to the description")


def load_sheet(path: Path) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    facts = data.get("cast") if isinstance(data, dict) else data
    return [f for f in facts or [] if isinstance(f, dict) and f.get("name")]


def _find(facts: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    low = name.strip().lower()
    return next((f for f in facts if str(f["name"]).lower() == low), None)


def has_people(facts: list[dict[str, Any]]) -> bool:
    return any(str(f.get("kind") or "") == "person" for f in facts)


def _strip_descriptions(text: str, facts: list[dict[str, Any]]) -> str:
    """Rule 1: "Bix, a small glossy ... satchel" -> "Bix"; a prop's pasted description -> its name."""
    for f in facts:
        desc = str(f.get("description") or "").strip()
        if not desc or not f.get("picture"):
            continue
        name = str(f["name"])
        # longest first: the sheet may hold a variant that adds words ("... strapped on its flatbed with a thread")
        for d in sorted({desc, *[str(x) for x in f.get("also") or []]}, key=len, reverse=True):
            text = re.sub(rf"{re.escape(name)},\s*{re.escape(d)}(?:\s*,)?", name, text)
            text = re.sub(rf"(?i)\b(?:a|an|the)\s+{re.escape(d)}", f"the {name}", text)
            text = text.replace(d, name)
    return text


def _key_once(text: str, facts: list[dict[str, Any]]) -> str:
    """Rule 2: the first mention of a pictured prop carries its key detail."""
    for f in facts:
        key = str(f.get("key") or "").strip()
        if not key or not f.get("picture"):
            continue
        name = str(f["name"])
        m = re.search(rf"(?i)\bthe {re.escape(name)}\b", text)
        if m and key.lower() not in text.lower():
            text = text[:m.end()] + f" (as in its image, with {key})" + text[m.end():]
    return text


def _show_hidden(text: str, present: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Rule 5: a pictured full figure put out of sight (at the wheel, in the cab) is moved beside the vehicle, in full
    view: the model draws the whole reference figure anyway, and asked to show him in the cab window it drew him there
    and a second one outside (film 2 shot 11, rounds 3-5 and r9)."""
    notes = []
    for f in present:
        if f.get("kind") in ("prop", "group") or not f.get("picture"):
            continue
        name = str(f["name"])
        parts = re.split(r"(?<=[.;!?])\s+", text)
        for i, sent in enumerate(parts):
            if name in sent and _HIDDEN.search(sent):
                parts[i] = _HIDDEN.sub("on the truck's door, standing beside it", sent, count=1)
                notes.append(f"{name} was out of sight in the action; he now stands beside the truck in full view (rule 5)")
                text = " ".join(parts)
                break
    return text, notes


def unhide(text: str, names: list[str]) -> tuple[str, list[str]]:
    """Rule 5 for Step 18's shot fields: `names` are the characters the shot shows by their pictures."""
    return _show_hidden(text, [{"name": n, "picture": True, "kind": "character"} for n in names])


def facts_from_book(cast: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cast facts from Studio's continuity book (its characters): name, kind and, when the record has one, a scale."""
    out = []
    for c in cast or []:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        rec = c.get("record") if isinstance(c.get("record"), dict) else {}
        out.append({"name": str(c["name"]), "kind": str(rec.get("kind") or "person"), "picture": True,
                    "scale": str(rec.get("scale") or "").strip()})
    return out


def notes_for(text: str, facts: list[dict[str, Any]]) -> list[str]:
    """Rule 6: what the writer should look at (nothing is changed)."""
    notes = []
    first = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]
    if not [w for w in _VERB.findall(first) if w.lower() not in _NOT_VERB]:
        notes.append("the shot's first sentence has no action verb: say what someone does")
    known = " ".join(str(f["name"]).lower() for f in facts)
    for c in dict.fromkeys(_COMPOUND.findall(text.lower())):
        if c.split()[-1] in known or "-up" in c or c.startswith(("late-", "early-", "mid-", "medium-", "close-", "slow-", "on-")):
            continue
        notes.append(f"'{c}' may be an invented thing: describe it in plain words in the sheet")
    return notes


def compile_prompt(text: str, facts: list[dict[str, Any]], names: list[str]) -> dict[str, Any]:
    """The shot's prompt with the rules applied. `names`: the characters, props and groups the shot shows."""
    present = [f for f in (_find(facts, n) for n in names) if f]
    out = _CONSTRAINT_OLD.sub("keep every character's and prop's colours, outfit and details identical to their "
                              "reference images", text)
    out = _strip_descriptions(out, facts)
    out = _key_once(out, present)
    out, notes = _show_hidden(out, present)
    lines = []
    for f in present:                                             # rule 3
        if f.get("scale"):
            lines.append(f"Scale: {str(f['scale']).rstrip('.')}.")
    for f in present:                                             # rule 4
        if f.get("kind") in ("prop", "group") or f.get("many"):
            if f.get("every"):
                lines.append(str(f["every"]).rstrip(".") + ".")
            continue
        lines.append(f"There is only one {f['name']} in the picture.")
    if not has_people(facts):
        lines.append("There are no people anywhere.")
    out = " ".join([out.strip()] + lines)
    return {"prompt": out, "notes": notes + notes_for(out, facts), "names": [f["name"] for f in present]}


# --------------------------------------------------------------------------------------------- the picture check
def _words(t: str) -> set[str]:
    return set(re.findall(r"[a-z]+", str(t or "").lower()))


def _is(fig: dict[str, Any], f: dict[str, Any]) -> bool:
    look = f.get("look") or {}
    nouns = {n.lower() for n in look.get("nouns") or []}
    if _words(fig.get("what")) & nouns:
        return True
    col = str(look.get("colour") or "").lower()
    # a small vision model calls Bix a "robot", a "man" or a "dog"; his colour is what it gets right
    return bool(col) and col in _words(fig.get("colour")) and fig.get("kind") in ("robot", "creature", "person", "animal") \
        and not (_words(fig.get("what")) & set(look.get("not") or []))


def check(figures: list[dict[str, Any]], facts: list[dict[str, Any]], names: list[str]) -> list[str]:
    """Problems: a character shown more than once or not at all, people in a cast without people."""
    present = [f for f in (_find(facts, n) for n in names) if f]
    problems = []
    claimed: set[int] = set()
    for f in present:
        if f.get("kind") in ("prop", "group") or f.get("many") or not f.get("look"):
            continue
        hits = [i for i, g in enumerate(figures) if i not in claimed and _is(g, f)]
        claimed.update(hits)
        if len(hits) > 1:
            problems.append(f"{len(hits)} {f['name']} instead of 1")
        elif not hits:
            problems.append(f"{f['name']} is not in the picture")
    if not has_people(facts):
        people = [g for i, g in enumerate(figures) if g.get("kind") == "person" and i not in claimed]
        if len(people) >= 2 or (people and not any(f.get("many") for f in present)):
            problems.append(f"{len(people)} people in the picture")
    return problems


def patch(prompt: str, problems: list[str], facts: list[dict[str, Any]]) -> str:
    """Prompt lines for the next try, one per kind of problem the check found."""
    add = []
    groups = [f for f in facts if f.get("many") and f.get("every")]
    for p in problems:
        m = re.match(r"(\d+) (.+) instead of 1", p)
        if m:
            add.append(f"Exactly one {m.group(2)}: no second {m.group(2)} anywhere in the picture, not in the background "
                       f"and not inside a vehicle.")
        elif p.endswith("is not in the picture"):
            name = p[: -len(" is not in the picture")]
            f = _find(facts, name) or {}
            add.append(f"{name} is clearly in the picture, in full view" + (f", {f['scale']}" if f.get("scale") else "") + ".")
        elif "people in the picture" in p or "extra person" in p:
            if has_people(facts):
                add.append("No one else is in the picture: no extra people, not in the background either.")
            else:
                add.append("No humans at all: every figure is one of the reference pictures"
                           + (f"; {groups[0]['every'][0].lower()}{groups[0]['every'][1:].rstrip('.')}" if groups else "")
                           + ".")
    add = [a for a in dict.fromkeys(add) if a not in prompt]
    return " ".join([prompt] + add)
