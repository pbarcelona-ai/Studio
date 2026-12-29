"""The screenplay's structure and completeness (#12).

A film's screenplay lost its ending (it stopped at "There's our home": the re-entry, lunch and "next
adventure" were gone) and five scenes had another scene heading buried in their action (S002, S004, S005, S006, S019);
S019 was headed LIVING ROOM with the bridge scene under it. Nothing checked the screenplay after it was written.

- split_headings(): a heading inside a scene's action starts a scene of its own (as the first line it becomes the
  scene's heading). The new scene joins the plan right after the one it came from.
- missing_lines(): every line the input has a character say (story_facts.py) and every line quoted in the plan's
  ending has to be somewhere in the screenplay. A run of missing lines is a missing part of the story.
- write_missing(): the local writer writes that part from the input's own passage, as new scenes in their place;
  the screenplay's approval is cleared so the user reads them.
- put_back_lines(): a line left out inside the story is said again, word for word, by its speaker, right after the
  line the input has before it (a line said in other words stays as written).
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


_PLAIN = frozenset(re.findall(r"[a-z]+", "the a an and or of to in on at by for with from his her their its it is are was were as into who that which they he she him them then "
                   "but be has have after before while when where through"))


def _stems(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", text.lower().replace("'s", "").replace("\u2019s", "")):
        if len(w) > 2 and w not in _PLAIN:
            end = next((e for e in ("ing", "ed", "es", "ly", "s") if w.endswith(e) and len(w) - len(e) >= 3), "")
            out.add((w[:-len(end)] if end else w).rstrip("e"))
    return out


EVENT_GONE, EVENT_THIN = 0.35, 0.50     # of an event's words: told events of five real films have 0.55 and more


def alike(a: str, b: str) -> float:
    """How far two paragraphs are the same words in the same order (0 to 1)."""
    import difflib
    one, two = (re.findall(r"[\w']+", str(t).lower()) for t in (a, b))
    return difflib.SequenceMatcher(None, one, two, autojunk=False).ratio() if one and two else 0.0


SAME = 0.75         # paragraphs this much alike tell the same thing


def event_told(event: str, text: str) -> float:
    """The share of an event's words that a text has; 1.0 for an event of fewer than five ("Gus shows him how" says too little)."""
    words = _stems(event)
    return len(words & _stems(text)) / len(words) if len(words) >= 5 else 1.0


def left_out(pd: Path, scenes: list[dict], events: list[str]) -> list[str]:
    """What a draft lacks of the story, in words for its writer: events not told, spoken lines not said."""
    import story_facts
    text = " ".join(f"{s.get('heading') or ''} " + " ".join(f"{e.get('character') or ''} {e.get('text') or ''}" for e in s.get("elements") or []) for s in scenes)
    said = " ".join(_words(text))
    out = [f'The script leaves out this event of the story: "{e}". Show it, in its place, for the camera to see.' for e in events if event_told(e, text) < EVENT_GONE]
    lines = story_facts.spoken_lines(story_facts.source_text(pd))
    if prose_fits(pd, lines):
        out += [f'The script leaves out a line of the story: {ln["speaker"] or "someone"} says "{ln["text"]}". It is spoken word for word, in its place.'
                for ln in lines if not _found(ln["text"], said)]
    return out


def prose_fits(pd: Path, lines: list[dict]) -> bool:
    """Whether everything the characters of a prose story say fits in the film (at most 60% of its time). A novel's lines do not: there the
    adaptation chooses, and nothing is demanded."""
    import shot_sync
    words = sum(len(_words(ln.get("text"))) for ln in lines if ln.get("from") == "prose")
    try:
        minutes = float((json.loads((pd / "production.json").read_text(encoding="utf-8")) or {}).get("target_minutes") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        minutes = 0.0
    return not words or words / shot_sync.WORDS_PER_SECOND <= 0.6 * 60 * minutes


def required_lines(pd: Path) -> list[dict]:
    """The lines the screenplay must have: the input's spoken lines (story_facts) and the lines quoted in the plan's
    ending, in the input's order. [{text, speaker, from}]"""
    import adaptation
    import story_facts
    out: list[dict] = []
    seen: set[str] = set()
    told = story_facts.load(pd).get("lines") or []
    if not prose_fits(pd, told):
        told = [ln for ln in told if ln.get("from") != "prose"]
    for ln in told:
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


def _overlap(line: str, text: str) -> float:
    """How much of a line is in a text: the share of its words found there (1.0 when it is there whole)."""
    lw = _words(line)
    if not lw:
        return 0.0
    tw = " ".join(_words(text))
    if " ".join(lw) in tw:
        return 1.0
    return sum(1 for x in lw if f" {x} " in f" {tw} ") / len(lw)


def _locate(line: str, scenes: list[tuple[str, dict]], start: tuple[int, int] | None) -> tuple[int, int] | None:
    """(scene index, element index) of the dialogue that says the line (most of its words): the first one after
    `start`, else the best one anywhere (the writer moved it)."""
    best, at = 0.0, None
    s0, e0 = start if start else (0, -1)
    for i, (_sid, sc) in enumerate(scenes):
        for j, e in enumerate(sc.get("elements") or []):
            if not isinstance(e, dict) or e.get("type") != "dialogue":
                continue
            v = _overlap(line, str(e.get("text") or ""))
            if v >= 0.6 and (i, j) > (s0, e0):
                return i, j
            if v > best:
                best, at = v, (i, j)
    return at if best >= 0.6 else None


def _cue(speaker: str, scenes: list[tuple[str, dict]]) -> str:
    """The speaker as the screenplay names them: its own cue when one is the name ("SAM", or "CAPTAIN SAM" when
    only that is used), else the name in capitals."""
    name = " ".join(str(speaker or "").split()).upper()
    cues = [str(e.get("character") or "").upper() for _sid, sc in scenes for e in sc.get("elements") or []
            if isinstance(e, dict) and e.get("type") == "dialogue"]
    if name in cues:
        return name
    for c in cues:
        if c.split() and c.split()[-1] == name:
            return c
    return name


def put_back_lines(pd: Path) -> dict:
    """Every line of the input the screenwriter left out is said again, word for word, by its speaker, right after the
    line the input has before it (before the next one when it is the first). A film's screenplay kept 28 of the
    story's 43 lines and dropped the jokes and the replies ("Thanks Mom!") that the story is made of; the run only
    warned. A line the screenplay says in other words ("reworded") stays as written, and a line with no speaker (a
    quote of the plan's ending) is listed in `left`. Returns {"placed": [{scene, speaker, text}], "left": [line]}."""
    import adaptation
    import screenplay
    plan = adaptation.load(pd)
    if not plan:
        return {"placed": [], "left": []}
    gone = {" ".join(_words(m["text"])) for m in missing_lines(pd) if not m.get("reworded")}
    if not gone:
        return {"placed": [], "left": []}
    scenes = [(s["id"], sc) for s in adaptation.active_scenes(plan) if (sc := screenplay.load_scene(pd, s["id"]))]
    if not scenes:
        return {"placed": [], "left": []}
    placed, left, changed = [], [], set()
    pos: tuple[int, int] | None = None
    waiting: list[dict] = []                     # missing before any line that is there: goes before the next one
    for ln in required_lines(pd):
        if " ".join(_words(ln["text"])) not in gone:
            loc = _locate(ln["text"], scenes, pos)
            if loc is None:
                continue
            if waiting:                          # the first lines of the story: before this one
                i, j = loc
                for k, w in enumerate(waiting):
                    scenes[i][1]["elements"].insert(j + k, {"type": "dialogue", "character": _cue(w["speaker"], scenes), "text": w["text"]})
                    placed.append({"scene": scenes[i][0], "speaker": w["speaker"], "text": w["text"]})
                changed.add(i)
                loc = (i, j + len(waiting))
                waiting = []
            pos = loc
            continue
        if not str(ln.get("speaker") or "").strip():
            left.append(ln)
            continue
        if pos is None:
            waiting.append(ln)
            continue
        i, j = pos
        scenes[i][1]["elements"].insert(j + 1, {"type": "dialogue", "character": _cue(ln["speaker"], scenes), "text": ln["text"]})
        placed.append({"scene": scenes[i][0], "speaker": ln["speaker"], "text": ln["text"]})
        changed.add(i)
        pos = (i, j + 1)
    left += waiting                               # nothing of the input is in the screenplay to put them by
    if not changed:
        return {"placed": [], "left": left}
    rows = {s["id"]: s for s in plan["scenes"]}
    for i in sorted(changed):
        sid, sc = scenes[i]
        screenplay.save_scene(pd, sid, {"heading": sc["heading"], "elements": sc["elements"]}, edited=True)
        row = rows.get(sid)
        if row is not None:                      # a speaker put back in a scene is in its cast
            who = {str(e.get("character")) for e in sc["elements"] if isinstance(e, dict) and e.get("type") == "dialogue"}
            have = {str(c).upper() for c in row.get("characters") or []}
            row["characters"] = list(row.get("characters") or []) + sorted(c for c in who if c.upper() not in have)
    adaptation.save(pd, plan)
    screenplay.clear_approval(pd)
    return {"placed": placed, "left": left}


# ------------------------------------------------------------------------------------------------ change of form
_FORM_PREFIX = {"person": "Human", "toy": "Toy", "machine": "Robot"}


def form_name(name: str, kind: str, look: str) -> str:
    """The name of a character's other form: "Human Max" for a toy that becomes a real man, "Toy Sam" for a boy made
    a toy, "Cat Mia" for a girl turned into a cat (the animal or creature the look names)."""
    word = _FORM_PREFIX.get(kind, "")
    if not word:
        head = re.split(r"(?i)\b(?:with|in|holding|wearing|who|that|on|at)\b", str(look or ""))[0]
        nouns = re.findall(r"[A-Za-z]+", head)
        word = (nouns[-1] if nouns else kind).title()
    return f"{word} {name}"


def _rename(text: str, name: str, new: str) -> str:
    """Every mention of `name` in `text` as `new`, in the same case ("MAX" -> "HUMAN MAX", "Max's" ->
    "Human Max's"); a mention that is already the new name stays."""
    prefix = new[: -len(name)].strip()
    pat = re.compile(rf"(?i)(?<!{re.escape(prefix)} )\b{re.escape(name)}\b")
    return pat.sub(lambda m: new.upper() if m.group(0).isupper() else new, str(text or ""))


def split_forms(pd: Path) -> dict:
    """A character that becomes another kind of thing for a stretch of the film (a toy that is a real man in the
    imagined adventure, a dream version, a spell) is two characters from then on, each with its own name, as two
    different people are: one name for both made the toy's pictures, size and check follow the man onto the bridge,
    and the man's into the living room. The change is found from how the screenplay introduces the character
    (cast_records.detect_forms: "MAX, a tin soldier action figure" ... "suddenly a real crew member"). From the
    sentence of the change on, the screenplay names the other form "Human Max" ("Now HUMAN MAX, a tall man
    in a red uniform."), in the action and the dialogue cues (never in what is said), until the story is back where it
    was before; the plan's
    scene casts follow. A form already split is left alone. Returns {"split": [{name, as, kind, look, scenes}]}."""
    import adaptation
    import cast_records
    import screenplay
    plan = adaptation.load(pd)
    if not plan:
        return {"split": []}
    rows = adaptation.active_scenes(plan)
    loaded = [(s["id"], sc) for s in rows if (sc := screenplay.load_scene(pd, s["id"]))]
    if not loaded:
        return {"split": []}

    def action(sc: dict) -> str:
        return " ".join(str(e.get("text") or "") for e in sc.get("elements") or [] if e.get("type") == "action")

    def everything(sc: dict) -> str:
        return " ".join(f"{e.get('character') or ''} {e.get('text') or ''}" for e in sc.get("elements") or [])

    names: dict[str, str] = {}
    for s in rows:
        for n in s.get("characters") or []:
            names.setdefault(cast_records.bare_name(str(n)), re.sub(r"\s*\([^)]*\)", "", str(n)).strip())
    for _sid, sc in loaded:
        for e in sc.get("elements") or []:
            if e.get("type") == "dialogue" and str(e.get("character") or "").strip():
                n = re.sub(r"\s*\([^)]*\)", "", str(e["character"])).strip()
                names.setdefault(cast_records.bare_name(n), n.title())
    triples = [(sid, str(sc.get("heading") or ""), action(sc)) for sid, sc in loaded]
    whole = " ".join(everything(sc) for _sid, sc in loaded).lower()
    done, changed = [], set()
    for low, disp in names.items():
        if not low:
            continue
        base = next((k for x, said_as_change in (i for _s, _h, txt in triples for i in cast_records._intros(txt, disp))
                     if not said_as_change and (k := cast_records.form_kind(x))), "")
        if not base:
            continue
        for form in cast_records.detect_forms(triples, disp, base):
            new = form_name(disp, form["kind"], form["look"])
            if new.lower() in whole:
                continue                                       # split already
            ends = [cast_records._scene_no(x) for x in form["scenes"].split("-")]
            first, last = ends[0], ends[-1]
            for i, (sid, sc) in enumerate(loaded):
                n = cast_records._scene_no(sid)
                if not first <= n <= last:
                    continue
                els = sc.get("elements") or []
                start = 0
                if n == first:                                 # the change itself: before it, the old name
                    for k, e in enumerate(els):
                        if e.get("type") != "action":
                            continue
                        sents = re.split(r"(?<=[.!?])\s+", str(e.get("text") or ""))
                        hit = next((j for j, s in enumerate(sents) if any(c for _x, c in cast_records._intros(s, disp))), None)
                        if hit is None:
                            continue
                        rest = " ".join(_rename(s, disp, new) for s in sents[hit + 1:])
                        intro = f"Now {new.upper()}, {form['look']}."
                        e["text"] = " ".join(x for x in (*sents[:hit + 1], intro, rest) if x)
                        start = k + 1
                        break
                for e in els[start:]:
                    if e.get("type") == "dialogue" and cast_records.bare_name(str(e.get("character") or "")) == low:
                        e["character"] = _rename(str(e["character"]), disp, new)      # "MAX (O.S.)" too
                    if e.get("type") == "action":    # what is said stays word for word: they still call him Max
                        e["text"] = _rename(str(e.get("text") or ""), disp, new)
                changed.add(i)
            done.append({"name": disp, "as": new, "kind": form["kind"], "look": form["look"], "scenes": form["scenes"]})
    if not changed:
        return {"split": []}
    by_id = {s["id"]: s for s in plan["scenes"]}
    for i in sorted(changed):
        sid, sc = loaded[i]
        screenplay.save_scene(pd, sid, {"heading": sc["heading"], "elements": sc["elements"]}, edited=True)
        row = by_id.get(sid)
        if row is None:
            continue
        text = " ".join(str(e.get("character") or "") if e.get("type") == "dialogue" else str(e.get("text") or "")
                        for e in sc.get("elements") or [])          # who is seen or speaks; a name said is not there
        cast = list(row.get("characters") or [])
        for d in done:                                         # the new name is in the scene's cast; the old one
            if re.search(rf"(?i)\b{re.escape(d['as'])}\b", text) and d["as"] not in cast:     # stays only if seen
                cast.append(d["as"])
            if not re.search(rf"(?i)(?<!{re.escape(d['as'].split()[0])} )\b{re.escape(d['name'])}\b", text):
                cast = [c for c in cast if cast_records.bare_name(str(c)) != cast_records.bare_name(d["name"])]
        row["characters"] = cast
    adaptation.save(pd, plan)
    screenplay.clear_approval(pd)
    return {"split": done}


def report(pd: Path) -> dict[str, Any]:
    """Everything this module checks, without changing anything."""
    return {"buried_headings": buried_headings(pd), "missing_lines": missing_lines(pd)}
