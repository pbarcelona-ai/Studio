"""Real-world sizes of everything in the screenplay (Step 08): every character, prop and place gets dimensions in
metres, and the auditor checks them.

Why: the picture models copy a figure's size from its reference picture, not from words ("a 12 cm toy soldier" came
out as tall as the boy). With true sizes, the later steps can shrink or enlarge each picture before it is sent.

    items     every character, prop and place the screenplay names, with what it is ("a large black Labrador
              retriever"), any size the script gives ("12 cm tall", "five-year-old"), the things it gets into,
              sits in or rides in, and its scenes (the local writer reads the screenplay; without it: the speakers
              and the scene headings)
    exact     a size is one number: no "about", "approximately", "~" or range. A size the screenplay gives with one
              is flagged in the pipeline ("write one exact size"); the autopilot takes the middle of a range
    two ways  in the pipeline (Step 08, the user at hand) the screenplay is the source: a size comes only from its
              words, and every item without one is flagged with a typical size to write in, for the user to update
              the screenplay; in the autopilot (nobody to ask) the missing sizes are filled from a web search and the
              local writer, as below
    size      {"w", "d", "h"} in metres (width, depth, height; a figure standing, an animal at the shoulder with "d"
              its length): the script's words first; else the local writer's estimate, given what a web search says;
              else the web's numbers; else a table of typical sizes. The web search is a plain search, no cloud AI
              (Studio runs on local AI only): DuckDuckGo's result snippets and Wikipedia, gently, stopping for the
              run at the first refusal; else none, and the report says so
    checks    every item has a size; each dimension is plausible against the web's numbers and the table of typical
              sizes (off by more than 2x, or 3x from the table, is a finding: fixed when it was only an estimate,
              reported as the story's choice when the script says it); a thing a
              character gets into, sits in or rides in holds them (a box a boy sits in, a car); a place holds
              everything in its scenes

Written to steps/08_script/sizes.json. Only what a thing is, in at most four words, is sent to the web ("dog",
"rag doll", "living room"; a real planet or moon by its name), never a name or a description from the film; results
are cached for 30 days. STUDIO_SIZE_LOOKUP=0 turns the lookup off (the tests do).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("studio.item_sizes")

FILE = "sizes.json"
KINDS = ("person", "animal", "toy", "creature", "machine", "vehicle", "furniture", "prop", "place", "celestial")
FIGURES = ("person", "animal", "toy", "creature", "machine")
Ask = Callable[[str, Callable[[dict], None]], dict]

_UNIT = {"mm": 0.001, "millimetre": 0.001, "millimeter": 0.001, "cm": 0.01, "centimetre": 0.01, "centimeter": 0.01,
         "m": 1.0, "metre": 1.0, "meter": 1.0, "km": 1000.0, "kilometre": 1000.0, "kilometer": 1000.0,
         "in": 0.0254, "inch": 0.0254, "inches": 0.0254, '"': 0.0254, "ft": 0.3048, "foot": 0.3048, "feet": 0.3048,
         "'": 0.3048, "yd": 0.9144, "yard": 0.9144, "mi": 1609.34, "mile": 1609.34}
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
              "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
              "seventeen": 17, "eighteen": 18, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100}
_LEN = re.compile(r"(?i)(?<![\w.])(\d+(?:\.\d+)?|" + "|".join(_NUM_WORDS) + r")(?:\s*(?:-|–|to)\s*(\d+(?:\.\d+)?))?"
                  r"\s*-?\s*(millimet(?:re|er)s?|centimet(?:re|er)s?|kilomet(?:re|er)s?|met(?:re|er)s?|inch(?:es)?|"
                  r"feet|foot|yards?|miles?|mm|cm|km|m|ft|yd|mi)\b")     # not a bare "in": "two in the box" is no length
_AXIS = (("h", r"tall|high|height|withers|shoulder|stands?"), ("d", r"long|length|deep|depth"),
         ("w", r"wide|width|across|broad|diameter|span"))
# a child's height by age (WHO / CDC medians, both sexes), metres
_CHILD = {1: 0.75, 2: 0.87, 3: 0.96, 4: 1.03, 5: 1.10, 6: 1.16, 7: 1.22, 8: 1.28, 9: 1.33, 10: 1.38, 11: 1.44,
          12: 1.49, 13: 1.56, 14: 1.63, 15: 1.68, 16: 1.71, 17: 1.73}
_AGE = re.compile(r"(?i)\b(\d{1,2}|" + "|".join(_NUM_WORDS) + r")[\s-]*(?:years?[\s-]*old|year-old|yo)\b")

# typical sizes (w, d, h) in metres: the floor when nothing else gives one. Keys are words of what the item is.
TYPICAL: tuple[tuple[str, tuple[float, float, float]], ...] = (
    (r"baby|infant|toddler", (0.30, 0.20, 0.80)),
    (r"action figure|toy soldier|figurine|minifig", (0.05, 0.03, 0.15)),
    (r"rag doll|doll|puppet", (0.12, 0.06, 0.30)),
    (r"teddy|stuffed|plush", (0.25, 0.20, 0.35)),
    (r"toy car|toy truck|toy train|toy spaceship|toy rocket|toy plane", (0.10, 0.25, 0.08)),
    (r"toy", (0.10, 0.10, 0.20)),
    (r"labrador|retriever|shepherd|husky|large dog", (0.30, 1.00, 0.58)),
    (r"terrier|dachshund|chihuahua|small dog|puppy", (0.20, 0.50, 0.30)),
    (r"dog", (0.28, 0.85, 0.50)),
    (r"cat|kitten", (0.15, 0.46, 0.25)),
    (r"horse|pony", (0.60, 2.40, 1.60)),
    (r"bird|parrot|crow|sparrow", (0.15, 0.25, 0.20)),
    (r"mouse|rat|hamster", (0.05, 0.15, 0.05)),
    (r"grasshopper|insect|beetle|ant|bee|bug", (0.01, 0.04, 0.01)),
    (r"robot|android", (0.50, 0.40, 1.50)),
    (r"woman|man|adult|mother|father|mom|dad|lady|gentleman|person", (0.45, 0.25, 1.70)),
    (r"boy|girl|child|kid", (0.35, 0.20, 1.20)),
    (r"sofa|couch|settee", (2.00, 0.90, 0.85)),
    (r"armchair", (0.85, 0.85, 0.95)),
    (r"captain'?s chair|swivel chair|office chair", (0.65, 0.65, 1.15)),
    (r"chair|stool|seat", (0.50, 0.55, 0.90)),
    (r"bed", (1.50, 2.00, 0.60)),
    (r"side table|end table|coffee table|nightstand|bedside table", (0.50, 0.50, 0.55)),
    (r"table|desk", (1.40, 0.80, 0.75)),
    (r"counter|countertop|worktop", (1.80, 0.60, 0.90)),
    (r"cutting board|chopping board", (0.40, 0.25, 0.02)),
    (r"knife", (0.03, 0.30, 0.02)),
    (r"dish towel|tea towel", (0.45, 0.01, 0.70)),
    (r"towel", (0.70, 0.01, 1.40)),
    (r"viewscreen|screen|monitor|television|tv", (1.50, 0.10, 0.90)),
    (r"hat|cap|beret", (0.25, 0.25, 0.12)),
    (r"vest|jacket|shirt|uniform|coat|dress", (0.50, 0.25, 0.70)),
    (r"toy ?box|toy chest|chest|trunk", (0.80, 0.45, 0.50)),
    (r"cardboard box|box|crate", (0.60, 0.45, 0.45)),
    (r"console|control panel|dashboard", (1.80, 0.80, 1.00)),
    (r"door", (0.90, 0.05, 2.05)),
    (r"window", (1.20, 0.10, 1.20)),
    (r"(?:desk|table|bedside|bench|reading|oil|banker'?s) lamp", (0.25, 0.25, 0.50)),
    (r"(?:hanging|pendant|ceiling) (?:lamp|light)|chandelier", (0.45, 0.45, 0.60)),
    (r"lamp", (0.40, 0.40, 1.60)),
    (r"rug|carpet", (2.00, 1.40, 0.01)),
    (r"bicycle|bike", (0.60, 1.75, 1.05)),
    (r"car|taxi|sedan", (1.80, 4.50, 1.50)),
    (r"truck|lorry|van", (2.50, 7.00, 3.20)),
    (r"bus", (2.55, 12.0, 3.20)),
    (r"boat", (2.50, 6.00, 2.00)),
    (r"rocket|spaceship|starship|spacecraft", (20.0, 60.0, 15.0)),
    (r"bridge|command deck|cockpit", (14.0, 10.0, 4.00)),
    (r"living room|lounge|bedroom|kitchen|bathroom|room|nursery|office|classroom", (5.00, 4.50, 2.50)),
    (r"hall|hallway|corridor", (2.00, 8.00, 2.60)),
    (r"house|home|cottage|apartment", (10.0, 10.0, 7.00)),
    (r"garden|yard|backyard|park|street|road|forest|field|beach|meadow", (40.0, 40.0, 15.0)),
    (r"moon|planet|saturn|jupiter|mars|earth|titan|asteroid|star|sun", (1.0e6, 1.0e6, 1.0e6)),
)


def lengths(text: str) -> dict[str, float]:
    """The sizes a text gives, by axis ({"h": 0.12} for "12 cm tall"); a length with no axis word near it
    counts as the height (a figure) unless an axis is already given. Ranges give their middle."""
    out: dict[str, float] = {}
    loose: list[float] = []
    for m in _LEN.finditer(str(text or "")):
        a = m.group(1).lower()
        v = float(_NUM_WORDS.get(a, a)) if not a.replace(".", "").isdigit() else float(a)
        if m.group(2):
            v = (v + float(m.group(2))) / 2
        unit = m.group(3).lower()
        f = _UNIT.get(unit) or _UNIT.get(unit.rstrip("s")) or next((x for k, x in _UNIT.items() if unit.startswith(k) and len(k) > 2), None)
        if not f:
            continue
        near = str(text)[max(0, m.start() - 30):m.end() + 30].lower()
        axis = next((ax for ax, rx in _AXIS if re.search(rf"\b(?:{rx})\b", near)), "")
        if axis and axis not in out:
            out[axis] = round(v * f, 4)
        elif not axis:
            loose.append(v * f)
    if loose and "h" not in out:
        out["h"] = round(loose[0], 4)
    return out


_HEDGE = re.compile(r"(?i)(?:\b(?:about|approximately|approx|roughly|around|nearly|almost|circa|ca|some|"
                    r"or so|give or take|more or less|-ish)\b|~|≈|\d\s*(?:-|–|to)\s*\d|\d\s*\+)")


def hedged(text: str) -> str:
    """The word that makes a size inexact ("about", "~", a range "12-15"); "" when the size is exact or absent."""
    if not _LEN.search(str(text or "")):
        return ""
    m = _HEDGE.search(str(text or ""))
    return m.group(0).strip() if m else ""


def age_height(text: str) -> float:
    """A child's height from an age in the text ("a five-year-old boy" -> 1.10); 0 when none, or an adult."""
    m = _AGE.search(str(text or ""))
    if not m:
        return 0.0
    a = m.group(1).lower()
    age = int(_NUM_WORDS.get(a, a)) if not a.isdigit() else int(a)
    return _CHILD.get(age, 1.70 if age > 17 else 0.0)


_CLAUSE = re.compile(r"(?i)\s+(?:with|wearing|on|in|of|at|from|covering|wrapped|holding|that|which|who|where|"
                     r"pulled|full|filled|made|for|under|over|by|near|beside)\b.*$")
_TOY_ROWS = ("toy", "doll", "figure", "teddy", "plush")
_GENERIC_ROWS = ("toy",)
_NO_SIZE = re.compile(r"(?i)\b(?:outer space|space|sky|the stars|stars|universe|galaxy|horizon)$")


def head(what: str) -> str:
    """What a thing is, without what it has or where it is: "a modest living room with tall windows" -> "a modest
    living room"; "the bridge of a spaceship" -> "the bridge"."""
    return _CLAUSE.sub("", " ".join(str(what or "").split())).strip(" ,;.")


def noun(what: str) -> str:
    """The head without its article, for a sentence: "a large dog" -> "large dog"."""
    return re.sub(r"(?i)^(?:a|an|the)\s+", "", head(what))


def thing(it: dict) -> str:
    """What an item is, in its most exact words: the "desk lamp" that is "a lamp that casts amber light" is a desk lamp."""
    what, name = str(it.get("what") or ""), " ".join(str(it.get("name") or "").split())
    last = (noun(what).split() or [""])[-1].lower()
    exact = last and it.get("kind") in ("prop", "furniture") and len(name.split()) > 1 and name.lower().endswith(" " + last)
    if exact and typical_row(name) == typical_row(last) != typical_row(what):
        return what                                 # "BRASS LAMP" says no more than "lamp"; "a hanging lamp" does
    return name if exact else what or name


def typical_row(what: str, kind: str = "") -> tuple[str, tuple[float, float, float]] | None:
    """The table row of what an item is: the row of its head noun, the last word of its head (English puts the noun
    last: "a starship bridge" is a bridge, "a kitchen knife" a knife, not a kitchen). A toy is matched only to a toy
    row. None when the noun is not in the table."""
    low = head(what).lower().rstrip(" ,;.")
    for rx, dims in TYPICAL:
        if kind == "toy" and not any(t in rx for t in _TOY_ROWS):
            continue
        if re.search(rf"\b(?:{rx})(?:e?s)?$", low):
            return rx, dims
    return None


def typical(what: str, kind: str = "") -> tuple[float, float, float] | None:
    """The typical (w, d, h) of what an item is, from the table (typical_row), else of its kind; None when neither."""
    row = typical_row(what, kind)
    if row:
        return row[1]
    return {"person": (0.45, 0.25, 1.70), "animal": (0.28, 0.85, 0.50), "toy": (0.06, 0.04, 0.20),
            "vehicle": (1.80, 4.50, 1.50), "furniture": (0.80, 0.60, 0.80), "prop": (0.30, 0.20, 0.20),
            "place": (5.00, 5.00, 2.60), "creature": (0.40, 0.60, 0.50), "machine": (0.50, 0.40, 1.20)}.get(kind)


# ---- the web reference ---------------------------------------------------------------------------------------------

_ADJ = re.compile(r"(?i)\b(?:a|an|the|old|young|modest|cozy|cosy|bright|dark|"
                  r"black|white|brown|red|blue|green|gray|grey|gold(?:en)?|silver|shiny|plastic|wooden|soft|floppy|faded|"
                  r"cushioned|curved|blinking|luminous|cratered|round|warm|his|her|their|its|my|our|some|two|three|"
                  r"flat-folded|folded)\b")


def _query(it: dict, names: list[str]) -> str:
    """What is sent to the web: what the item is in at most four words, no name or description from the film; a real
    planet or moon by its name."""
    if it.get("kind") == "celestial":
        return re.sub(r"(?i)^the\s+", "", str(it.get("name") or "")).strip()[:40]
    q = head(it.get("what") or it.get("name") or "")
    for n in sorted(names, key=len, reverse=True):
        if n.strip():
            q = re.sub(rf"(?i)\b{re.escape(n.strip())}\b", " ", q)
    q = _ADJ.sub(" ", q)
    q = " ".join(re.sub(r"[^A-Za-z' -]", " ", q).split()[-4:])
    if it.get("kind") == "toy" and q and not re.search(r"(?i)\b(?:toy|doll|figure|figurine|plush|teddy|puppet)\b", q):
        q = f"toy {q}"                                  # a toy spaceship is not a spaceship
    return q


_LAST_WEB = [0.0]
_REFUSED: set[str] = set()                            # sites that refused this run: not asked again


def _search_snippets(q: str) -> list[str] | None:
    """The result snippets of a web search (DuckDuckGo's plain page), None when it refused or failed."""
    import html as _html
    import urllib.request
    if "ddg" in _REFUSED:
        return None
    wait = 3.0 - (time.time() - _LAST_WEB[0])
    if wait > 0:
        time.sleep(wait)                              # one search at a time, gently
    _LAST_WEB[0] = time.time()
    req = urllib.request.Request("https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote(q),
                                 headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            t = r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        log.debug("sizes: web search failed (%s): %s", q, e)
        return None
    if "anomaly" in t.lower() or "captcha" in t.lower():
        log.info("sizes: the web search asked for a human check; not asked again this run")
        _REFUSED.add("ddg")
        return None
    return [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
            for x in re.findall(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", t, re.S)][:8]


def _wiki_sizes(term: str) -> tuple[str, str]:
    """Sentences of the Wikipedia article on a term that give sizes, and its link; ("", "") when none."""
    from studio_app import reference_lookup as rl
    if "wiki" in _REFUSED:
        return "", ""
    data = rl._fetch_json("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch="
                          + urllib.parse.quote(term))
    if data is None:
        _REFUSED.add("wiki")                          # offline or "too many requests": not asked again this run
    hits = ((data or {}).get("query") or {}).get("search") or []
    if not hits:
        return "", ""
    title = str(hits[0].get("title") or "")
    page = rl._fetch_json("https://en.wikipedia.org/w/api.php?action=query&prop=extracts&explaintext=1&format=json"
                          "&redirects=1&titles=" + urllib.parse.quote(title))
    text = " ".join(str(p.get("extract") or "") for p in (((page or {}).get("query") or {}).get("pages") or {}).values())
    sents = [x for x in re.split(r"(?<=[.!?])\s+", text) if _LEN.search(x) and _SIZE_WORDS.search(x)][:4]
    return " ".join(sents)[:900], "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))


_SIZE_WORDS = re.compile(r"(?i)\b(?:tall|high|height|long|length|wide|width|deep|depth|withers|shoulder|measur\w*|"
                         r"size|dimension\w*|diameter|span|radius)\b")


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2


def _agreed(vs: list[float]) -> float:
    """The web's number for a dimension: the middle value, when at least three results give one and the middle half
    of them agree within 2x; 0 otherwise (snippets give every length near the words, so one number proves nothing)."""
    vs = sorted(vs)
    if len(vs) < 3:
        return 0.0
    mid = vs[len(vs) // 4: len(vs) - len(vs) // 4] or vs
    return round(_median(vs), 4) if mid[-1] <= 2 * mid[0] else 0.0


def web_lookup(term: str, kind: str = "") -> dict:
    """What the web says about a thing's size: {"text": the snippets that give sizes, "dims": the middle value of each
    dimension they give, "url": where}, cached on disk for 30 days; {} offline or when nothing is found. A real
    planet or moon is looked up on Wikipedia; anything else with a web search ("<term> typical dimensions",
    "<term> height" for a figure), Wikipedia when the search refuses."""
    term = " ".join(str(term or "").split())
    if len(term) < 3 or os.environ.get("STUDIO_SIZE_LOOKUP", "1").strip().lower() in ("0", "false", "no", "off"):
        return {}
    from studio_app import reference_lookup as rl
    cache = rl._load_cache()
    key = f"size:{kind}:{term.lower()}"
    hit = cache.get(key)
    if isinstance(hit, dict) and time.time() - float(hit.get("ts") or 0) < 30 * 24 * 3600:
        return hit.get("v") or {}
    text, url = "", ""
    if kind != "celestial":
        q = (f"{term} average height" if kind in ("person", "animal", "creature")
             else f"{term} size cm" if kind in ("toy", "machine") else f"{term} typical dimensions")
        snips = _search_snippets(q)
        if snips is not None:
            text = " | ".join(x for x in snips if _LEN.search(x))[:1500]
            url = "https://duckduckgo.com/?q=" + urllib.parse.quote(q)
    if not text:
        text, url = _wiki_sizes(term)
    out: dict[str, Any] = {}
    if text:
        per: dict[str, list[float]] = {}
        for part in re.split(r" \| |(?<=[.!?])\s+", text):
            for ax, v in lengths(part).items():
                per.setdefault(ax, []).append(v)
        out = {"text": text, "url": url, "dims": {ax: d for ax, vs in per.items() if (d := _agreed(vs))}}
    cache[key] = {"ts": int(time.time()), "v": out}
    rl._save_cache(cache)
    return out


# ---- the items -----------------------------------------------------------------------------------------------------

_ITEMS_PROMPT = """Read this screenplay and list every character, prop and place in it that could be seen on screen.

For each one give:
- "name": as the screenplay writes it
- "kind": one of {kinds}
- "what": what it is, as a common noun phrase with no name in it ("a large black Labrador retriever", "a small plastic
  toy soldier action figure", "a cardboard box", "the bridge of a spaceship")
- "stated": the screenplay's own words that give its size or age ("12 cm tall", "five-year-old"), or ""
- "inside": the names of the items it gets into, sits in, sits on, lies in or rides in anywhere in the screenplay
- "scenes": the scene ids it is in

Reply with JSON: {{"items": [{{"name": "...", "kind": "...", "what": "...", "stated": "", "inside": [], "scenes": []}}]}}

SCREENPLAY:
{script}"""


def _script(pd: Path) -> tuple[str, list[tuple[str, dict]]]:
    import continuity_book
    scenes = [(str(sc.get("id") or ""), sc) for sc in continuity_book._load_authoritative_scenes(pd)[0]]
    parts = []
    for sid, sc in scenes:
        lines = [f"[{sid}] {sc.get('heading') or ''}"]
        for e in sc.get("elements") or []:
            if isinstance(e, dict):
                lines.append((f"{e.get('character')}: " if e.get("type") == "dialogue" else "") + str(e.get("text") or ""))
        parts.append("\n".join(lines))
    return "\n\n".join(parts), scenes


def _check_items(d: dict) -> None:
    if not isinstance(d, dict) or not isinstance(d.get("items"), list) or not d["items"]:
        raise ValueError('reply with {"items": [...]} listing at least one item')
    for it in d["items"]:
        if not isinstance(it, dict) or not str(it.get("name") or "").strip():
            raise ValueError("every item needs a name")
        if str(it.get("kind") or "") not in KINDS:
            raise ValueError(f"'kind' of {it.get('name')} is one of {', '.join(KINDS)}")


def items_from_script(pd: Path, ask: Ask | None) -> list[dict]:
    """Every character, prop and place of the screenplay (see the module doc). Without the local writer: the speakers
    (people) and the places of the scene headings."""
    script, scenes = _script(pd)
    if ask is not None and script.strip():
        got: list[dict] = []
        for i in range(0, len(script), 14000):            # a long screenplay is read in parts; an item is kept once
            try:
                d = ask(_ITEMS_PROMPT.format(kinds=", ".join(KINDS), script=script[i:i + 14000]), _check_items)
            except Exception as e:  # noqa: BLE001  (the writer failed: the plain list below)
                log.warning("sizes: the writer could not list the items: %s", e)
                got = []
                break
            for it in d.get("items") or []:
                old = next((g for g in got if g["name"].lower() == str(it["name"]).strip().lower()), None)
                if old:
                    old["scenes"] = sorted(set(old["scenes"]) | set(it.get("scenes") or []))
                    old["inside"] = sorted(set(old["inside"]) | set(it.get("inside") or []))
                    old["stated"] = old["stated"] or str(it.get("stated") or "")
                else:
                    got.append({"name": str(it["name"]).strip(), "kind": it["kind"], "what": str(it.get("what") or "").strip(),
                                "stated": str(it.get("stated") or "").strip(),
                                "inside": [str(x) for x in it.get("inside") or [] if str(x).strip()],
                                "scenes": [str(x) for x in it.get("scenes") or []]})
        if got:
            return got
    who: dict[str, set[str]] = {}
    where: dict[str, set[str]] = {}
    for sid, sc in scenes:
        for e in sc.get("elements") or []:
            if isinstance(e, dict) and e.get("type") == "dialogue":
                for n in str(e.get("character") or "").split(","):
                    n = re.sub(r"\s*\([^)]*\)", "", n).strip().title()
                    if n:
                        who.setdefault(n, set()).add(sid)
        place = re.sub(r"(?i)^(?:int|ext|i/e)[./\s]+", "", str(sc.get("heading") or "")).split(" - ")[0].strip()
        if place:
            where.setdefault(place.title(), set()).add(sid)
    return ([{"name": n, "kind": "person", "what": "a person", "stated": "", "inside": [], "scenes": sorted(s)} for n, s in who.items()]
            + [{"name": n, "kind": "place", "what": n.lower(), "stated": "", "inside": [], "scenes": sorted(s)} for n, s in where.items()])


# ---- sizes ---------------------------------------------------------------------------------------------------------

_EST_PROMPT = """Give the real-world size of each thing below, in metres: "w" width, "d" depth (an animal's or a
vehicle's length), "h" height (a person or figure standing; an animal at the shoulder). Use what the web says when it
is given; a toy is toy-sized; a real planet or moon has its real size.

{things}

Reply with JSON: {{"sizes": [{{"name": "...", "w": 0.0, "d": 0.0, "h": 0.0}}]}}, one entry for every thing, in order."""


def _check_sizes(names: list[str]) -> Callable[[dict], None]:
    def check(d: dict) -> None:
        got = {str(x.get("name") or "").strip().lower(): x for x in (d.get("sizes") or []) if isinstance(x, dict)}
        for n in names:
            x = got.get(n.lower())
            if x is None:
                raise ValueError(f"give the size of {n}")
            for k in ("w", "d", "h"):
                v = x.get(k)
                if not isinstance(v, (int, float)) or not 0 < float(v) < 1e10:
                    raise ValueError(f"'{k}' of {n} is a size in metres, more than 0")
    return check


def estimate(items: list[dict], ask: Ask | None) -> dict[str, dict]:
    """The local writer's sizes {name: {"w","d","h"}}, eight things per question, each with what the web said."""
    out: dict[str, dict] = {}
    if ask is None:
        return out
    for i in range(0, len(items), 8):
        part = items[i:i + 8]
        things = "\n".join(f"- {it['name']}: {it.get('what') or it['name']} ({it.get('kind')})"
                           + (f". The script says: {it['stated']}" if it.get("stated") else "")
                           + (f". The web says: {it['reference']['text'][:500]}" if (it.get("reference") or {}).get("text") else "")
                           for it in part)
        try:
            d = ask(_EST_PROMPT.format(things=things), _check_sizes([it["name"] for it in part]))
        except Exception as e:  # noqa: BLE001  (no estimate: the web's numbers or the table)
            log.warning("sizes: the writer could not size %s: %s", ", ".join(it["name"] for it in part), e)
            continue
        got = {str(x.get("name") or "").strip().lower(): x for x in d.get("sizes") or [] if isinstance(x, dict)}
        for it in part:
            x = got.get(it["name"].lower())
            if x:
                out[it["name"]] = {k: round(float(x[k]), 4) for k in ("w", "d", "h")}
    return out


def _scaled(base: dict, known: dict) -> dict:
    """`base` scaled so its main given dimension is the known one, with the known dimensions set."""
    if not known:
        return dict(base)
    ax = "h" if "h" in known else next(iter(known))
    f = known[ax] / max(1e-9, float(base.get(ax) or 1e-9))
    out = {k: round(float(v) * f, 4) for k, v in base.items()}
    out.update(known)
    return out


def size_item(it: dict, est: dict | None = None) -> dict:
    """The item with its size {"w","d","h"} and where it came from ("script", "estimate", "reference", "typical"):
    the script's own words decide; else the writer's estimate; else the web's numbers in the table's proportions;
    else the table."""
    kind, what = it.get("kind") or "prop", thing(it)
    base = dict(zip(("w", "d", "h"), typical(what, kind) or (0.5, 0.5, 0.5)))
    stated = lengths(it.get("stated") or "")
    if not stated.get("h") and kind == "person" and age_height(f"{it.get('stated')} {what}"):
        stated["h"] = age_height(f"{it.get('stated')} {what}")
    ref_dims = (it.get("reference") or {}).get("dims") or {}
    if est:
        size, source = dict(est), "estimate"
    elif ref_dims:
        size, source = _scaled(base, ref_dims), "reference"
    else:
        size, source = base, "typical"
    if stated:
        size, source = _scaled(size, stated), "script"
    return {**it, "size": {k: round(float(size[k]), 4) for k in ("w", "d", "h")}, "source": source}


# ---- the checks ----------------------------------------------------------------------------------------------------

def _main(dims: dict, kind: str) -> tuple[str, float]:
    """The dimension a size is judged by: a figure's height, the longest side of anything else."""
    if kind in FIGURES and dims.get("h"):
        return "h", float(dims["h"])
    k = max(("w", "d", "h"), key=lambda a: float(dims.get(a) or 0))
    return k, float(dims.get(k) or 0)


_KEPT = ("script", "user", "relative")     # sizes the checks never change: the screenplay's, the Sizes table's


def _kept_why(src: str) -> str:
    return "the script says so" if src == "script" else "it is set in the Sizes table"


def check(items: list[dict], fix: bool = True) -> list[dict]:
    """The auditor's findings, fixing what it may: [{"item", "issue", "severity": "error" | "warning" | "note",
    "fixed": bool}]. `fix` False (the Sizes table): nothing is changed, each fix is said as what would fit.
    A size the user set in the Sizes table (sizes_table.py) is kept as a stated one is. Each dimension is checked against the web's numbers (off by more than 2x) and the table's
    typical size of that thing (off by more than 3x, measured in proportion to its main dimension); an estimate that
    is off takes the reference's value. A thing a figure gets into is made big enough to hold it; a place big enough
    for the figures and furniture in its scenes. A size the script states is never changed: a finding says what it
    contradicts (a giant may be the story)."""
    out: list[dict] = []
    by = {it["name"].lower(): it for it in items}
    for it in items:
        if not it.get("size") or not all(float(it["size"].get(k) or 0) > 0 for k in ("w", "d", "h")):
            out.append({"item": it["name"], "issue": f"{it['name']} has no size.", "severity": "error", "fixed": False})
            continue
        what = noun(thing(it))
        rd = (it.get("reference") or {}).get("dims") or {}
        row = typical_row(thing(it), it.get("kind") or "") if it.get("kind") != "celestial" else None
        if row and row[0] in _GENERIC_ROWS:
            row = None                              # "a toy" has no shape of its own to check against
        z = it["size"]
        if (fix and row and it.get("source") not in _KEPT and (z["w"] - z["d"]) * (row[1][0] - row[1][1]) < 0
                and max(z["w"], z["d"]) > 1.5 * min(z["w"], z["d"]) and max(row[1][:2]) > 1.5 * min(row[1][:2])):
            z["w"], z["d"] = z["d"], z["w"]     # a counter 60 cm wide and 2 m deep is one seen from its end: it became 6 m wide and 3 m tall
        ax, main = _main(it["size"], it.get("kind") or "")
        for k in ("w", "d", "h"):
            v = float(it["size"][k])
            want, why, limit = None, "", 2.0
            if rd.get(k) and k == ax:               # the web's number for the dimension the thing is judged by
                want, why = float(rd[k]), f"the web gives {_m(rd[k])} ({it['reference'].get('url')})"
            elif row and k != ax:                   # the other dimensions: the table's proportions
                t = dict(zip(("w", "d", "h"), row[1]))
                if t[k] and 1 / 1.5 <= v / t[k] <= 1.5:
                    continue                    # as that thing is: a longer counter is not a taller one
                tm = t[ax] or 1e-9
                want, why, limit = t[k] * main / tm, f"a typical {what} in proportion is {_m(t[k] * main / tm)}", 3.0
            elif row and not rd:
                want, why, limit = dict(zip(("w", "d", "h"), row[1]))[k], f"a typical {what} is {_m(dict(zip(('w', 'd', 'h'), row[1]))[k])}", 3.0
            if not want or 1 / limit <= v / want <= limit:
                continue
            say = f"{it['name']} is {_m(v)} {_AXN[k]}; {why}"
            if it.get("source") in _KEPT:
                out.append({"item": it["name"], "issue": say + f": {_kept_why(it.get('source'))}, kept.", "severity": "note", "fixed": False})
            elif not fix:
                out.append({"item": it["name"], "issue": say + ".", "severity": "warning", "fixed": False})
            else:
                it["size"][k] = round(want, 4)
                it["source"] = "checked"
                out.append({"item": it["name"], "issue": say + ": set to that.", "severity": "warning", "fixed": True})
    for it in items:                                   # what a figure gets into holds it
        if it.get("kind") not in FIGURES or not it.get("size"):
            continue
        for o in it.get("inside") or []:
            outer = by.get(str(o).lower())
            if not outer or not outer.get("size") or outer.get("kind") in ("place", "celestial"):
                continue
            need = 0.6 * it["size"]["h"]               # sitting or crouched: about 60% of the standing height
            have = max(outer["size"][k] for k in ("w", "d", "h"))
            if have >= need:
                continue
            say = (f"{it['name']} ({_m(it['size']['h'])} tall) gets into {outer['name']}, which is only {_m(have)}: it must be at "
                   f"least {_m(need)}")
            if outer.get("source") in _KEPT:
                out.append({"item": outer["name"], "issue": say + f" ({_kept_why(outer.get('source'))}: please check).", "severity": "error", "fixed": False})
            elif not fix:
                out.append({"item": outer["name"], "issue": say + ".", "severity": "warning", "fixed": False})
            else:
                f = need / have
                outer["size"] = {k: round(x * f, 4) for k, x in outer["size"].items()}
                outer["source"] = "fitted"
                out.append({"item": outer["name"], "issue": say + ": made that big.", "severity": "warning", "fixed": True})
    for pl in items:                                   # a place holds everything in its scenes
        if pl.get("kind") != "place" or not pl.get("size"):
            continue
        inside = [it for it in items if it is not pl and it.get("kind") in FIGURES + ("furniture", "vehicle") and it.get("size")
                  and set(it.get("scenes") or []) & set(pl.get("scenes") or [])]
        if not inside:
            continue
        tall = max(inside, key=lambda it: it["size"]["h"] if it.get("kind") in FIGURES else 0)
        wide = max(inside, key=lambda it: max(it["size"]["w"], it["size"]["d"]))
        grow = max(1.1 * tall["size"]["h"] / pl["size"]["h"] if tall.get("kind") in FIGURES else 0,
                   max(wide["size"]["w"], wide["size"]["d"]) / max(pl["size"]["w"], pl["size"]["d"]))
        if grow <= 1.0:
            continue
        say = f"{pl['name']} ({_dims(pl['size'])}) is too small for {tall['name'] if grow == 1.1 * tall['size']['h'] / pl['size']['h'] else wide['name']}"
        if pl.get("source") in _KEPT:
            out.append({"item": pl["name"], "issue": say + f" ({_kept_why(pl.get('source'))}: please check).", "severity": "error", "fixed": False})
        elif not fix:
            out.append({"item": pl["name"], "issue": say + f": it should be at least {_dims({k: x * grow for k, x in pl['size'].items()})}.", "severity": "warning", "fixed": False})
        else:
            pl["size"] = {k: round(x * grow, 4) for k, x in pl["size"].items()}
            pl["source"] = "fitted"
            out.append({"item": pl["name"], "issue": say + f": made {_dims(pl['size'])}.", "severity": "warning", "fixed": True})
    return out


_AXN = {"w": "wide", "d": "deep", "h": "tall"}


def _m(v: float) -> str:
    v = float(v)
    return f"{v * 100:.0f} cm" if v < 1 else f"{v:.2f} m" if v < 1000 else f"{v / 1000:,.0f} km"


def _dims(s: dict) -> str:
    return " x ".join(_m(s[k]) for k in ("w", "d", "h"))


# ---- the audit -----------------------------------------------------------------------------------------------------

def audit(pd: Path, ask: Ask | None = None, lookup: Callable[[str, str], dict] | None = None, *, writer: bool = True,
          web: bool = False) -> dict:
    """List, size and check every item of the screenplay; write steps/08_script/sizes.json. `ask`: the local writer
    (cast_records.default_ask() when `writer` and none is given). `web` (the autopilot): fill the sizes the
    screenplay does not give from a web search (`lookup`, else web_lookup) and the writer's
    estimate; without it (the pipeline) they are flagged for the user to write into the screenplay."""
    if ask is None and writer:
        try:
            import cast_records
            ask = cast_records.default_ask()
        except Exception as e:  # noqa: BLE001  (no writer: the plain list and the table of sizes)
            log.warning("sizes: no local writer (%s)", e)
            ask = None
    items = items_from_script(pd, ask)
    names = [it["name"] for it in items] + [w for it in items for w in it["name"].split() if len(w) > 2]
    _REFUSED.clear()
    if not web:
        sized = _with_table(pd, [size_item(it, None) for it in items])
        findings = check(sized)
        for it in sized:
            if it.get("source") == "script" and hedged(it.get("stated") or ""):
                findings.append({"item": it["name"], "severity": "warning", "fixed": False, "needs": True,
                                 "issue": f"{it['name']}'s size in the screenplay is not exact (\"{it['stated'][:80]}\": "
                                          f"\"{hedged(it['stated'])}\"): write one exact size, for example "
                                          f"{_m(_main(it['size'], it.get('kind') or '')[1])}."})
                continue
            if it.get("source") in _KEPT or it.get("kind") == "celestial" or _NO_SIZE.search(noun(it.get("what") or it["name"])):
                continue                            # a real planet has its size; open space has none
            if it.get("source") == "fitted":        # the check above says how big it must be
                hint = f" (it must be at least {_dims(it['size'])}, width x depth x height, for what goes in it)"
            else:
                row = typical_row(thing(it), it.get("kind") or "")
                hint = (f" (a typical {noun(it.get('what') or '') or it['kind']} is "
                        f"{_dims(dict(zip(('w', 'd', 'h'), row[1])))}, width x depth x height)") if row else ""
                findings.append({"item": it["name"], "severity": "warning", "fixed": False, "needs": True,
                                 "issue": f"{it['name']} has no size in the screenplay: write one where it first appears"
                                          f"{hint}."})
        doc = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "items": sized, "findings": findings, "web": [], "mode": "screenplay"}
        _write(pd, doc)
        return doc
    queries = {it["name"]: _query(it, names) for it in items}
    for it in items:
        ref = (lookup or web_lookup)(queries[it["name"]], it.get("kind") or "") or {}
        it["reference"] = {k: v for k, v in ref.items() if k in ("text", "url", "dims")}
    est = estimate(items, ask)
    sized = _with_table(pd, [size_item(it, est.get(it["name"])) for it in items])
    findings = check(sized)
    unchecked = [it["name"] for it in sized if not (it.get("reference") or {}).get("dims") and it.get("source") not in _KEPT]
    if unchecked:
        why = "the web search refused or was not reached" if "ddg" in _REFUSED else "the web gave no agreeing numbers"
        findings.append({"item": "", "severity": "warning", "fixed": False,
                         "issue": f"{len(unchecked)} size(s) not checked against the web ({why}): " + ", ".join(unchecked[:12])
                                  + ("..." if len(unchecked) > 12 else "") + ". They are the local writer's or the table's."})
    doc = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "items": sized, "findings": findings,
           "web": sorted({"ddg", "wiki"} - _REFUSED), "mode": "web"}
    _write(pd, doc)
    return doc


def _with_table(pd: Path, items: list[dict]) -> list[dict]:
    """The items with the Sizes table's rows applied (sizes_table.py): the user's sizes override the screenplay's."""
    import sizes_table
    return sizes_table.apply(pd, items)


def _write(pd: Path, doc: dict) -> None:
    path = pd / FILE                                  # pd / name: a project folder maps it to steps/08_script
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")


def load(pd: Path) -> dict:
    """The last audit, with the Sizes table's rows applied (the user's sizes override the screenplay's) and the
    items the user added; {} when there is neither."""
    try:
        d = json.loads((pd / FILE).read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    items = _with_table(pd, [it for it in d.get("items") or [] if isinstance(it, dict)])
    if items or d:
        d["items"] = items
    return d


def size_of(pd: Path, name: str) -> dict:
    """{"w", "d", "h"} of an item by name (a role title or a bracket note is the same item), or {}."""
    import cast_records
    want = cast_records.bare_name(name).lower()
    for it in load(pd).get("items") or []:
        if cast_records.bare_name(str(it.get("name") or "")).lower() == want or str(it.get("name") or "").lower() == str(name).lower():
            return dict(it.get("size") or {})
    return {}


def relative_heights(pd: Path, names: list[str]) -> dict[str, float]:
    """Each named figure's height as a share of the tallest of them (1.0): how much each reference picture is shrunk
    so the model copies the true sizes. Names without a size are left out."""
    hs = {n: float(size_of(pd, n).get("h") or 0) for n in names}
    hs = {n: h for n, h in hs.items() if h > 0}
    top = max(hs.values(), default=0)
    return {n: round(h / top, 4) for n, h in hs.items()} if top else {}
