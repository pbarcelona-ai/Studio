"""A check never changes how a character, a prop or a set looks: it suggests, and the user accepts.

The Step 09 audit saved an AI's advice ("Consolidate: use a single canonical token…") as the description itself, and the
rules after it added hair and clothes from a fixed list; both were then copied to the Step 11 cast cards. So:

  hold()       after a check has worked on a document in memory, puts every description back as it was and turns what the
               check wanted into one finding per character, prop or set, with the old and the new text to choose from
  is_advice()  text that tells someone what to do is never a description
  waits()      findings Autopilot leaves for the user
  keep()       "Keep Current Line" is remembered: the same description is not questioned again until it changes
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

KINDS = {"characters": "character", "locations": "location", "props": "prop"}
_HELD = ("token", "description", "record", "manual")
_FIELDS = ("token", "description", "appearance", "wardrobe", "record", "dossier", "visual_token", "clothing",
           "consistency_notes")
PICTURE_STEPS = (10, 11, 12, 13)          # props, cast, turnarounds, sets: their prompt files say how the thing looks
STEPS = (5, 9, *PICTURE_STEPS)
KEPT_FILE = "look_decisions.json"
NEW_LABEL = "Use the new description"

# verbs that never begin a description
_ORDER = re.compile(r"(?i)^(?:please\s+|you\s+should\s+)?(?:add|remove|delete|consolidate|ensure|specify|clarify|replace|"
                    r"include|rename|update|revise|rewrite|define|avoid|consider|simplify|standardi[sz]e|make\s+sure|"
                    r"choose|merge|unify|use|keep|describe|provide|assign|correct|"
                    r"(?:set|state|change|split|combine|move|track|pick|fix|note|mention)\s+(?:(?:the|a|an|its|their|all|"
                    r"any|both|this|that|to|in|out|exact|explicit)\b|(?=['\"‘“])))(?![\w-])")
_ABOUT_THE_TEXT = re.compile(r"(?i)\b(?:(?:this|prop|character|both|location|set|single|canonical|visual)\s+tokens?|"
                             r"(?:prop|character|cast|location)\s+records?|cross-?referenc\w+|continuity\s+book|"
                             r"should\s+(?:be|have|state|say)|must\s+(?:be|state|say)|needs?\s+to\s+(?:be|state|say)|"
                             r"to\s+be\s+(?:decided|determined|specified)|tbd|n/a|e\.g\.)(?=\W|$)")
_NOTHING = re.compile(r"(?i)^(?:none|empty|unchanged|no\s+changes?|same\s+as\s+.*|see\s+above|unknown|unspecified)[.\s]*$")


def is_advice(text: Any) -> bool:
    """The text says what to do with a description, or talks about it, instead of being one."""
    t = " ".join(str(text or "").split())
    if not t:
        return False
    after_name = re.sub(r"^[^:;,.]{1,60}:\s*", "", t)            # "KIBBLE: Remove the …"
    return any(bool(_ORDER.match(x) or _NOTHING.match(x)) for x in (t, after_name)) or bool(_ABOUT_THE_TEXT.search(t))


ADVICE_ERROR = ("That is an instruction, not a description, so it was not saved. Write what the camera sees "
                "(for example: \"six inches tall, solid green fatigues, solid black boots\").")


def waits(step: Any, field: Any) -> bool:
    """A finding about how a character, prop or set looks: Autopilot leaves it for the user."""
    try:
        n = int(step)
    except (TypeError, ValueError):
        return False
    f = str(field or "").strip().lower()
    if n not in STEPS:
        return False
    return f in _FIELDS or f.split(" ")[-1] in _FIELDS or (n in PICTURE_STEPS and f.endswith(".txt"))


# ------------------------------------------------------------------------------------------------- the user's "keep it"
def _kept(pd: Path) -> dict[str, str]:
    try:
        d = json.loads((pd / KEPT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}


def _key(step: int, target: str) -> str:
    return f"{int(step)}:{' '.join(str(target or '').lower().split())}"


def keep(pd: Path, step: int, target: str, text: str) -> None:
    """The user kept this description as it is."""
    d = _kept(pd)
    d[_key(step, target)] = " ".join(str(text or "").split())
    (pd / KEPT_FILE).write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


def is_kept(pd: Path, step: int, target: str, text: str) -> bool:
    return _kept(pd).get(_key(step, target)) == " ".join(str(text or "").split())


# --------------------------------------------------------------------------------------------------------- suggestions
def suggestion(target: str, name: str, old: str, options: list[dict[str, str]], why: str, *, field: str = "token",
               severity: str = "major", asks: bool = False) -> dict[str, Any]:
    lead = f"{name} needs you" if asks else f"New description suggested for {name} (nothing changes unless you accept it)"
    return {"target": target, "field": field, "severity": severity, "character": name if target.startswith("character:") else "",
            "issue": f"{lead}: {why}", "fixed": False, "ambiguous": True, "needs_user_decision": True, "look": True,
            "risk": "Every picture of it is drawn from this description.", "current_text": old, "options": options}


def ask(target: str, name: str, old: str, what: str, *, severity: str = "major") -> dict[str, Any]:
    """Something the story does not say: the user is asked, nothing is made up."""
    return suggestion(target, name, old, [{"label": "Write it yourself (add it to the text below)",
                                           "summary": f"Add {what}, then Apply.", "replacement_text": old}],
                      f"the story never says {what}. Add it, so every picture shows the same one.", severity=severity, asks=True)


def take(doc: dict[str, Any], kinds: tuple[str, ...] = tuple(KINDS)) -> dict[tuple[str, int], dict[str, Any]]:
    """The descriptions of a document as they are now."""
    return {(k, i): {f: copy.deepcopy(e[f]) for f in _HELD if f in e}
            for k in kinds for i, e in enumerate(doc.get(k) if isinstance(doc.get(k), list) else []) if isinstance(e, dict)}


def _is_about(issue: dict[str, Any], kind: str, name: str) -> bool:
    f = str(issue.get("field") or "").lower().split(" ")[-1]
    t, n = str(issue.get("target") or "").strip().lower(), name.lower()
    return bool(issue.get("fixed")) and f in ("token", "record", "description") and (
        t in (n, f"{kind}:{n}") or str(issue.get("character") or "").strip().lower() == n)


def hold(pd: Path, step: int, doc: dict[str, Any], before: dict[tuple[str, int], dict[str, Any]],
         issues: list[dict[str, Any]], *, main: str = "token", plain_target: bool = False) -> tuple[list[dict[str, Any]], int]:
    """Put back every description a check changed in `doc`; the change becomes a suggestion. Returns (the findings, how
    many of them had been counted as fixes)."""
    out, uncounted = list(issues), 0
    for (k, i), old in before.items():
        e = doc[k][i]
        now = {f: e[f] for f in _HELD if f in e}
        if now == old:
            continue
        for f in _HELD:
            if f in old:
                e[f] = old[f]
            else:
                e.pop(f, None)
        kind, name = KINDS[k], str(e.get("name") or "").strip()
        about = [x for x in out if _is_about(x, kind, name)]
        for x in out:                                # an open question about it shows the text that is saved
            if x.get("ambiguous") and str(x.get("target") or "").lower() == f"{kind}:{name}".lower():
                x["current_text"] = str(old.get(main) or "")
        out = [x for x in out if not any(x is a for a in about)]
        uncounted += len(about)
        was, new = str(old.get(main) or ""), str(now.get(main) or "").strip()
        target = name if plain_target else f"{kind}:{name}"
        if re.findall(r"[^\W_]+", new.lower()) == re.findall(r"[^\W_]+", was.lower()) or not new or is_advice(new) or is_kept(pd, step, target, was):
            continue
        why = " ".join(dict.fromkeys(str(a.get("issue") or "").strip() for a in about)) or "the check worded it differently."
        out.append(suggestion(target, name, was, [{"label": NEW_LABEL, "summary": "", "replacement_text": new}],
                              why, field=main, severity="critical" if any(a.get("severity") == "critical" for a in about) else "major"))
    return out, uncounted


def merge(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One decision per description: two checks that each suggest something for it become one finding with both to choose
    from (accepting one would leave the other comparing with a text that is gone)."""
    out: list[dict[str, Any]] = []
    first: dict[str, dict[str, Any]] = {}
    for it in issues:
        target = str(it.get("target") or "").lower()
        is_look = it.get("look") or (it.get("field") == "token" and target.split(":", 1)[0] in KINDS.values())
        key = target if is_look and it.get("ambiguous") else ""
        if key:
            it["look"] = True
            it.setdefault("options", [])
            it.setdefault("current_text", "")
        if not key or key not in first:
            if key:
                first[key] = it
            out.append(it)
            continue
        top = first[key]
        top["issue"] = f"{top['issue']} {it['issue']}"
        if it.get("highlight") and not top.get("highlight"):
            top["highlight"] = it["highlight"]
        have = {" ".join(o["replacement_text"].split()) for o in top["options"]}
        top["options"] += [o for o in it["options"] if " ".join(o["replacement_text"].split()) not in have]
        # everything the check wanted in one text first, "write it yourself" last
        top["options"].sort(key=lambda o: (o["replacement_text"] == top["current_text"], o["label"] != NEW_LABEL))
    return out
