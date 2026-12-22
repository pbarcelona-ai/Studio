"""The screenplay's structure and completeness (#12).

Tommy and Judah's screenplay lost its ending (it stopped at "There's our home": the re-entry, lunch and "next
adventure" were gone) and five scenes had another scene heading buried in their action (S002, S004, S005, S006, S019);
S019 was headed LIVING ROOM with the bridge scene under it. Nothing checked the screenplay after it was written.

- split_headings(): a heading inside a scene's action starts a scene of its own (as the first line it becomes the
  scene's heading). The new scene joins the plan right after the one it came from.
- missing_lines(): every line the input has a character say (story_facts.py) and every line quoted in the plan's
  ending has to be somewhere in the screenplay. A run of missing lines is a missing part of the story.
- write_missing(): the local writer writes that part from the input's own passage, as new scenes in their place;
  the screenplay's approval is cleared so the user reads them.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

HEADING_RE = re.compile(r"(?m)^\s*((?:INT|EXT|INT\.?/EXT|I/E)[\./]\s*[^\n]{2,120}?)\s*$")
_ANY_HEADING = re.compile(r"(?:INT|EXT|INT\.?/EXT|I/E)[\./]\s+\S")


def _clean_heading(h: str) -> str:
    return " ".join(h.replace("\u2013", "-").replace("\u2014", "-").replace("\ufffd", "-").split())


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(t or "").lower().replace("’", "").replace("'", ""))


# ------------------------------------------------------------------------------------------ buried headings
def _split_elements(els: list[dict]) -> list[tuple[str | None, list[dict]]]:
    """[(heading or None for the part before the first buried heading, elements)]."""
    parts: list[tuple[str | None, list[dict]]] = [(None, [])]
    for e in els:
        if not isinstance(e, dict):
            continue
        text = str(e.get("text") or "")
        if e.get("type") in ("action", "transition", "scene_heading", "heading") and _ANY_HEADING.search(text):
            pieces = re.split(r"(?m)^\s*((?:INT|EXT|INT\.?/EXT|I/E)[\./]\s*[^\n]{2,120}?)\s*$", text)
            if len(pieces) > 1:
                before = pieces[0].strip()
                if before:
                    parts[-1][1].append({**e, "text": before})
                for i in range(1, len(pieces), 2):
                    parts.append((_clean_heading(pieces[i]), []))
                    after = pieces[i + 1].strip() if i + 1 < len(pieces) else ""
                    if after:
                        parts[-1][1].append({"type": "action", "text": after})
                continue
        parts[-1][1].append(e)
    return parts


def buried_headings(pd: Path) -> list[dict]:
    """[{scene, heading, at}] for every heading inside a scene's elements."""
    import adaptation
    import screenplay
    out = []
    for s in adaptation.active_scenes(adaptation.load(pd) or {"scenes": []}):
        sc = screenplay.load_scene(pd, s["id"]) or {}
        for k, (h, _els) in enumerate(_split_elements(sc.get("elements") or [])):
            if h:
                out.append({"scene": s["id"], "heading": h, "at": k})
    return out


def split_headings(pd: Path) -> dict:
    """Give every buried heading its own scene. A heading before any other line replaces the scene's heading. Returns
    {"fixed": [{scene, heading, new_scene?}]}."""
    import adaptation
    import screenplay
    plan = adaptation.load(pd)
    if not plan:
        return {"fixed": []}
    fixed: list[dict] = []
    new_scenes: list[dict] = []
    pending: dict[int, list[tuple[dict, dict]]] = {}
    for idx, s in enumerate(plan["scenes"]):
        sc = screenplay.load_scene(pd, s["id"])
        if not sc or s.get("dropped"):
            new_scenes.append(s)
            continue
        parts = _split_elements(sc.get("elements") or [])
        if len(parts) == 1:
            new_scenes.append(s)
            continue
        head, first_els = sc["heading"], parts[0][1]
        rest = parts[1:]
        if not first_els:                                  # the scene starts with the buried heading: it is the real one
            head, first_els = rest[0][0] or head, rest[0][1]
            fixed.append({"scene": s["id"], "heading": head, "replaced": sc["heading"]})
            rest = rest[1:]
        total = max(1, sum(len(_words(json.dumps(p[1]))) for p in [(head, first_els)] + rest))
        screenplay.save_scene(pd, s["id"], {"heading": head, "elements": first_els}, edited=True)
        clips = max(1, int(s.get("clips") or 1))
        own = max(1, round(clips * len(_words(json.dumps(first_els))) / total))
        s2 = {**s, "clips": own, "location": _location(head) or s.get("location", "")}
        if head != sc["heading"]:
            s2["title"] = head[:80]
        new_scenes.append(s2)
        for h, els in rest:
            share = max(1, round(clips * len(_words(json.dumps(els))) / total))
            ns = {k: v for k, v in s.items() if k != "id"}
            ns.update({"clips": share, "location": _location(h or "") or s.get("location", ""), "title": (h or "")[:80],
                       "characters": sorted({str(e.get("character")) for e in els if e.get("type") == "dialogue" and e.get("character")}),
                       "split_from": s["id"]})
            new_scenes.append(ns)
            pending.setdefault(len(new_scenes) - 1, []).append((ns, {"heading": h, "elements": els}))
            fixed.append({"scene": s["id"], "heading": h})
    if not fixed:
        return {"fixed": []}
    plan["scenes"] = new_scenes
    adaptation._renumber(plan)
    adaptation.save(pd, plan)
    for i, items in pending.items():
        for ns, body in items:
            screenplay.save_scene(pd, plan["scenes"][i]["id"], body, edited=True)
            for f in fixed:
                if f.get("heading") == body["heading"] and f["scene"] == ns.get("split_from") and "new_scene" not in f and "replaced" not in f:
                    f["new_scene"] = plan["scenes"][i]["id"]
                    break
    screenplay.clear_approval(pd)
    return {"fixed": fixed}


def _location(heading: str) -> str:
    h = re.sub(r"^(?:INT|EXT|INT\.?/EXT|I/E)[\./\s]+", "", _clean_heading(heading), flags=re.I)
    return h.split(" - ")[0].strip().lower()


# ------------------------------------------------------------------------------------------ the whole story
def _quoted(text: str) -> list[str]:
    return [" ".join(q.split()) for q in re.findall(r"[\"“]([^\"”]{3,300})[\"”]", str(text or ""))]


def _found(line: str, script_words: str) -> bool:
    """A line is in the screenplay when at least 70% of its words appear there in order, near each other."""
    w = _words(line)
    if not w:
        return True
    if " ".join(w) in script_words:
        return True
    hits = sum(1 for x in w if f" {x} " in f" {script_words} ")
    return len(w) >= 3 and hits / len(w) >= 0.85


def required_lines(pd: Path) -> list[dict]:
    """The lines the screenplay must have: the input's spoken lines (story_facts) and the lines quoted in the plan's
    ending, in the input's order. [{text, speaker, from}]"""
    import adaptation
    import story_facts
    out: list[dict] = []
    seen: set[str] = set()
    for ln in story_facts.load(pd).get("lines") or []:
        k = " ".join(_words(ln.get("text")))
        if k and k not in seen:
            seen.add(k)
            out.append({"text": ln["text"], "speaker": ln.get("speaker", ""), "from": "input"})
    plan = adaptation.load(pd) or {}
    for q in _quoted(plan.get("ending") or ""):
        k = " ".join(_words(q))
        if k and k not in seen and len(_words(q)) >= 2:
            seen.add(k)
            out.append({"text": q, "speaker": "", "from": "ending"})
    return out


def _script_words(pd: Path) -> tuple[str, list[tuple[str, str]]]:
    import adaptation
    import screenplay
    per = []
    for s in adaptation.active_scenes(adaptation.load(pd) or {"scenes": []}):
        sc = screenplay.load_scene(pd, s["id"]) or {}
        per.append((s["id"], " ".join(_words(" ".join(str(e.get("text") or "") for e in sc.get("elements") or [] if isinstance(e, dict))))))
    return " ".join(w for _, w in per), per


def missing_lines(pd: Path) -> list[dict]:
    """The required lines the screenplay does not have, each with the scene after which it belongs (the scene of the
    last required line before it that is there), and "reworded" when most of its words are in one scene (the line is
    there in other words: for the user to decide, never written again)."""
    allw, per = _script_words(pd)
    out, after = [], ""
    for ln in required_lines(pd):
        hit = next((sid for sid, w in per if _found(ln["text"], w)), "")
        if hit:
            after = hit
        elif " ".join(_words(ln["text"])) not in allw:          # not across two scenes either
            lw = _words(ln["text"])
            best = max(((sum(1 for x in lw if f" {x} " in f" {w} ") / max(1, len(lw)), sid) for sid, w in per), default=(0.0, ""))
            out.append({**ln, "after": after, "reworded": best[1] if best[0] >= 0.6 and len(lw) >= 3 else ""})
    return out


def gaps(pd: Path) -> list[dict]:
    """Missing lines grouped into runs that belong in the same place: [{after, lines, ending}]. `ending`: the run
    holds the input's last line, so the screenplay stops before the story ends."""
    runs: list[dict] = []
    for ln in missing_lines(pd):
        if ln.get("reworded"):
            continue
        if runs and runs[-1]["after"] == ln["after"]:
            runs[-1]["lines"].append(ln)
        else:
            runs.append({"after": ln["after"], "lines": [ln]})
    req = required_lines(pd)
    last = req[-1]["text"] if req else None
    for r in runs:
        r["ending"] = r is runs[-1] and last is not None and any(ln["text"] == last for ln in r["lines"])
    return runs


def _passage(source: str, lines: list[dict]) -> str:
    """The input's own text around the missing lines (from a little before the first to a little after the last)."""
    low = source.lower()
    spots = [low.find(ln["text"].lower()[:40]) for ln in lines]
    spots = [s for s in spots if s >= 0]
    if not spots:
        return ""
    a, b = max(0, min(spots) - 1200), min(len(source), max(spots) + 1200)
    return source[a:b]


SCENE_SCHEMA = '{"scenes": [{"heading": "INT. PLACE - DAY", "elements": [{"type": "action", "text": "..."}, {"type": "dialogue", "character": "NAME", "text": "..."}]}]}'


def write_missing(pd: Path, ask: Callable[[str, str], dict] | None = None) -> dict:
    """Write each missing part of the story as new scenes, from the input's own passage, in their place. The lines
    are used word for word. Returns {"added": [{after, scenes: [ids]}], "left": [gap]}."""
    import adaptation
    import screenplay
    import story_facts
    plan = adaptation.load(pd)
    if not plan:
        return {"added": [], "left": []}
    source = story_facts.source_text(pd)
    added, left = [], []
    for gap in gaps(pd):
        if not gap.get("ending"):
            left.append(gap)                      # inside the story: the user decides (a scene may say it otherwise)
            continue
        passage = _passage(source, gap["lines"]) or (plan.get("ending") or "")
        if not passage:
            left.append(gap)
            continue
        lines = "\n".join(f"- {ln.get('speaker') or 'someone'}: \"{ln['text']}\"" for ln in gap["lines"])
        prompt = ("Write the screenplay scenes for this part of the story. It is missing from the screenplay. Use only "
                  "what the passage says: no new characters, places, props or events. Every line below must be spoken "
                  "word for word, in this order.\n\nLINES:\n" + lines + "\n\nPASSAGE OF THE INPUT:\n" + passage +
                  "\n\nReply as JSON: " + SCENE_SCHEMA)
        try:
            if ask is None:
                import bookkit
                data = bookkit.llm_json(prompt, "You are the screenwriter. You never add story. Reply with JSON only.",
                                        bookkit.default_local_model() or None, "local", retries=1, temperature=0.3)
            else:
                data = ask(prompt, "screenwriter")
        except Exception as e:  # noqa: BLE001 - no writer: the gap stays listed for the user
            log.warning("screenplay check: the writer did not answer: %s", e)
            left.append(gap)
            continue
        new = [s for s in (data or {}).get("scenes") or [] if isinstance(s, dict) and HEADING_RE.match(str(s.get("heading") or ""))
               and isinstance(s.get("elements"), list) and s["elements"]]
        if not new:
            left.append(gap)
            continue
        pos = len(plan["scenes"])                 # the end of the story goes at the end
        base = plan["scenes"][pos - 1] if pos > 0 and plan["scenes"] else {}
        rows = []
        for s in new:
            row = {k: v for k, v in base.items() if k not in ("id", "split_from")}
            row.update({"title": _clean_heading(s["heading"])[:80], "location": _location(s["heading"]), "clips": max(1, int(base.get("clips") or 2)),
                        "characters": sorted({str(e.get("character")) for e in s["elements"] if isinstance(e, dict) and e.get("character")}),
                        "written_for": "missing story"})
            rows.append((row, {"heading": _clean_heading(s["heading"]), "elements": s["elements"]}))
        plan["scenes"][pos:pos] = [r for r, _ in rows]
        adaptation._renumber(plan)
        adaptation.save(pd, plan)
        ids = []
        for i, (_row, body) in enumerate(rows):
            sid = plan["scenes"][pos + i]["id"]
            screenplay.save_scene(pd, sid, screenplay.clean_scene(body), edited=True)
            ids.append(sid)
        added.append({"after": gap["after"], "scenes": ids, "lines": [ln["text"] for ln in gap["lines"]]})
    if added:
        screenplay.clear_approval(pd)
    return {"added": added, "left": left}


def report(pd: Path) -> dict[str, Any]:
    """Everything this module checks, without changing anything."""
    return {"buried_headings": buried_headings(pd), "missing_lines": missing_lines(pd)}
