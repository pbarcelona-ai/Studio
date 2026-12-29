"""Quality assurance: is what a step made sound, and is it what the story, the script and the settings ask for?

film_checks.py says what is not there. This looks at what is there:
  level 1  a picture opens and is no flat colour, a recording is no silence, a clip moves, nothing is older than what it was made from
  level 2  counts, lengths, ages, traits, names, loudness, against the story (story_facts.py), the script and the settings
  level 3  what a picture shows and what a recording says (picture_qa.py), with the local vision model and Whisper. Only when
           want["look"] is given: True looks at what was not looked at yet, False uses what was seen before, a file: only at that

check(key, slug, pd, ask, want) -> [finding]. It changes nothing (want: see film_checks.py). finding:
  id        names the thing, so what the user accepted is not reported again
  text      in one line, for the log
  expected, received
  level     "error" (the step is not passed) or "note" (a warning in the log)
  fix, avoid  what the painter is told when it is made again
  file      the file that is wrong, when making it again can help: the runner (autopilot_run.py) sets it aside and makes that
            item again. Without it the finding is for the user: text you wrote or approved is never rewritten.
A rule that cannot be worked out is a note, "not checked": never a pass that was not looked at.
"""
from __future__ import annotations

import json
import os
import re
import wave
from array import array
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import film_settings
import shot_list
import shot_sync
import step_layout
import story_facts
import story_standards as std
import story_traits

from . import film_checks, render_jobs, step_numbers
from .log import get_logger

log = get_logger("film_qa")
Ask = Callable[[str], Any]
Finding = dict[str, Any]
LENGTH_OFF = 0.10                       # the shot list against Step 06's length
_AT_ONCE = 4                            # clips looked at together (ffmpeg)


def _bad(ident: str, thing: str, expected: str, received: str, file: Path | None = None, level: str = "error") -> Finding:
    out: Finding = {"id": ident, "text": f"{thing}: expected {expected}, received {received}", "expected": expected, "received": received, "level": level}
    if file is not None:
        out["file"] = str(file)
    return out


def _note(ident: str, text: str) -> Finding:
    return {"id": ident, "text": text, "level": "note"}


def _json(p: Path) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _dict(x: Any) -> dict[str, Any]:
    return x if isinstance(x, dict) else {}


# ---------------------------------------------------------------- level 1: the files
def picture(p: Path) -> str:
    """What is wrong with a picture file, "" when it is sound."""
    from PIL import Image, ImageStat
    try:
        with Image.open(p) as im:
            im.load()
            w, h = im.size
            small = im.convert("RGB").resize((64, 64))
    except (OSError, ValueError, SyntaxError):
        return "a file that does not open"
    if min(w, h) < 64:
        return f"a picture of {w} x {h} points"
    if max(ImageStat.Stat(small).stddev) < 1.5:
        return "one flat colour"
    return ""


def sound(p: Path) -> tuple[float, float]:
    """(seconds, loudest sample 0-1) of a sound file; (0, 0) when it does not open."""
    try:
        with wave.open(str(p), "rb") as w:
            n, rate, width = w.getnframes(), w.getframerate(), w.getsampwidth()
            if width == 2 and rate:
                top = 0
                while data := w.readframes(rate * 30):
                    a = array("h", data[: len(data) // 2 * 2])
                    top = max(top, max(a, default=0), -min(a, default=0))
                return n / rate, top / 32768
    except (OSError, EOFError, wave.Error):
        pass
    import subprocess

    from . import clip_qc
    try:
        r = subprocess.run([clip_qc._ffmpeg(), "-v", "info", "-i", str(p), "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=300)
    except (OSError, subprocess.SubprocessError):
        raise film_checks.Unknown(f"{p.name}: ffmpeg did not run") from None
    t, v = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr), re.findall(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
    if not t or not v:
        return 0.0, 0.0
    hh, mm, ss = t[-1]
    return int(hh) * 3600 + int(mm) * 60 + float(ss), 10 ** (float(v[-1]) / 20)


QUIET = 0.003                           # -50 dB: nothing is heard


def _sound_fault(p: Path) -> str:
    secs, top = sound(p)
    return "a file that does not open" if secs <= 0 else "silence" if top < QUIET else ""


def _at(pd: Path, url: Any) -> Path | None:
    """The file behind a page address (/file/<project>/...), None when there is none."""
    parts = unquote(str(url or "").split("?")[0]).split("/", 3)
    p = pd / parts[3] if len(parts) == 4 and parts[1] == "file" else None
    return p if p is not None and p.is_file() else None


def _picture(ident: str, thing: str, p: Path | None) -> Iterator[Finding]:
    fault = picture(p) if p is not None else ""
    if fault:
        yield _bad(ident, thing, "a picture", fault, p)


class _Looks:
    """Level 3 of one step: a finding for each picture that shows something else, and one note for those not looked at."""

    def __init__(self, want: dict[str, Any], of: str) -> None:
        self.look, self.of, self.left = want.get("look"), of, 0

    def at(self, ident: str, thing: str, p: Path | None, see: Callable[[Path, bool], list[dict[str, str]] | None]) -> Iterator[Finding]:
        if self.look is None or p is None or not p.is_file():
            return
        only = self.look if isinstance(self.look, os.PathLike) else None
        got = see(p, bool(self.look) if only is None else Path(os.fspath(only)) == Path(os.fspath(p)))
        if got is None:
            self.left += 1
            return
        for x in [x for x in got if x["level"] == "note"]:
            yield _note(ident, f"{thing}: expected {x['expected']}, received {x['received']}")
        bad = [x for x in got if x["level"] == "error"]
        if bad:
            out = _bad(ident, thing, "; ".join(x["expected"] for x in bad), "; ".join(x["received"] for x in bad), p)
            yield {**out, "fix": " ".join(dict.fromkeys(x["fix"] for x in bad if x["fix"])), "avoid": ", ".join(dict.fromkeys(x["avoid"] for x in bad if x["avoid"])), "wrong": len(bad)}

    def end(self) -> Iterator[Finding]:
        if self.left:
            yield _note("looks", f"{self.left} {self.of} not checked by looking or listening: "
                        + ("the local model for it did not run." if self.look is True else "a run of the step does that."))


# ---------------------------------------------------------------- what the story says
def _facts(pd: Path, names: list[str]) -> dict[str, str]:
    """{character: all the story says of their look}."""
    by = story_facts._facts_by_character(story_facts.load(pd), names)
    return {n: "; ".join(str(f.get("text") or "") for f in fs) for n, fs in by.items()}


def _book(pd: Path) -> dict[str, Any]:
    import continuity_book
    return _dict(continuity_book.load(pd))


def _cast(pd: Path) -> list[dict[str, Any]]:
    return [c for c in _book(pd).get("characters") or [] if isinstance(c, dict) and c.get("name")]


def _look(c: dict[str, Any]) -> str:
    rec = _dict(c.get("record"))
    return "; ".join([str(c.get("token") or ""), *(str(rec.get(k) or "") for k in ("who", "build", "hair", "face", "features", "outfit"))])


def _standard(pd: Path, slug: str, step: int, fields: str = "", notes: str = "", craft: str = "") -> Iterator[Finding]:
    """The serious findings of the step's own standard (step_standards.py), which only looks here. fields: which of them.
    notes: the lesser findings that are said too, as a note: matters of craft the film can do without.
    craft: findings the standard calls serious and the film can still do without, so only a note (a logline of 52 words)."""
    from . import step_standards
    rep = step_standards.audit(pd, slug, step, auto_apply=False)
    if rep.get("error"):
        raise film_checks.Unknown(str(rep["error"]))
    seen: set[str] = set()
    for it in rep["issues"]:
        text, name = str(it.get("issue") or ""), str(it.get("field") or it.get("target") or "")
        serious = it.get("severity") in ("major", "critical") and (not fields or re.search(fields, f"{name} {text}")) and not (craft and re.search(craft, text))
        if not serious and not any(rx and re.search(rx, text) for rx in (notes, craft)):
            continue
        ident = f"rule:{name}:{re.sub(r'[^a-z]+', ' ', text.lower())[:60].strip()}"
        if ident not in seen:
            seen.add(ident)
            yield {"id": ident, "text": text, "level": "error" if serious else "note"}


def _minutes(pd: Path) -> float:
    """The film's length: Step 06's, in minutes (0: not set)."""
    try:
        return float(_dict(_json(pd / "production.json")).get("target_minutes") or 0)
    except (TypeError, ValueError):
        return 0.0


def _events(pd: Path, where: str, text: str) -> Iterator[Finding]:
    """The story's events (Step 05) that `text` does not tell. It compares words, so an event told in quite other words
    is a note."""
    import screenplay_check
    for e in _dict(_json(pd / "readin" / "coverage.json")).get("key_events") or []:
        event = " ".join(str(_dict(e).get("event") or _dict(e).get("text") or _dict(e).get("description") or "" if isinstance(e, dict) else e).split())
        share = screenplay_check.event_told(event, text)
        if share < screenplay_check.EVENT_GONE:
            yield _bad(f"event:{event[:40]}", where, f"the story's event \"{event[:90]}\"", "nothing about it")
        elif share < screenplay_check.EVENT_THIN:
            yield _note(f"event:{event[:40]}", f"{where} may leave out the story's event \"{event[:90]}\": look at it.")


# ---------------------------------------------------------------- one check per step
def _01(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import step_standards
    text = story_facts.source_text(pd)
    bad = step_standards.MOJIBAKE.search(text) or re.search("\ufffd", text)
    if bad:
        yield _bad("source:characters", "The story", "readable text", f"broken characters (\"{text[max(0, bad.start() - 12):bad.end() + 12]}\")")


def _02(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    g = _dict(_json(pd / "global_params.json"))
    want, avoid = ({t.strip().lower() for t in re.split(r"[,;.\n]", str(g.get(k) or "")) if t.strip()} for k in ("positives", "negatives"))
    for t in sorted(want & avoid):
        yield _bad(f"style:{t}", f"The style words \"{t}\"", "a word to use or a word to avoid", "both")


def _ollama_models() -> set[str] | None:
    """The models Ollama has on this computer, None when it does not answer."""
    import urllib.request

    from . import local_vision_qa
    try:
        with urllib.request.urlopen(f"{local_vision_qa.ollama_base_url()}/api/tags", timeout=3) as r:
            return {str(m.get("name")) for m in json.loads(r.read()).get("models") or []}
    except (OSError, ValueError):
        return None


def _03(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import engines
    local: dict[str, str] = {}
    for step, v in _dict(_json(pd / "step_models.json")).items():
        e, _, name = str(v or "").strip().partition("|")
        if e.lower() in engines.ENGINES and not engines.ready(e.lower()):
            yield _bad(f"model:{step}", f"The model of Step {step}", "one that is installed", f"{e}, which is not")
        elif e == "local" and name and "/" not in name:              # an Ollama model (another program's has its name before the "/")
            local[step] = name
    if local:
        have = _ollama_models()
        if have is None:
            yield _note("models", "The writing models were not looked for: Ollama is not running.")
        for step, name in local.items() if have is not None else ():
            if not {name, f"{name}:latest"} & have:
                yield _bad(f"model:{step}", f"The model of Step {step}", "one that is installed in Ollama", f"{name}, which is not")


def _04(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    chs = [c for c in _dict(_json(pd / "chapters.json")).get("chapters") or [] if isinstance(c, dict)]
    if not chs:
        return
    if [c.get("n") for c in chs] != list(range(1, len(chs) + 1)):
        yield _bad("chapters:order", "The chapters", f"numbers 1 to {len(chs)} in order", ", ".join(str(c.get("n")) for c in chs[:12]))
    total, src = 0, pd / "source_text.txt"
    for c in chs:
        f = pd / str(c.get("file") or f"chapters/chapter-{int(c.get('n') or 0):03d}.txt")
        text = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else str(c.get("text") or "")
        total += len(text.split())
        if not text.strip() and (f.is_file() or not c.get("words")):
            yield _bad(f"chapter:{c.get('n')}", f"Chapter {c.get('n')} ({c.get('title') or 'no title'})", "text", "nothing")
    if src.is_file() and total:
        words = len(src.read_text(encoding="utf-8", errors="replace").split())
        if words and total < 0.95 * words:
            yield _bad("chapters:text", "The chapters together", f"the story's {words} words", f"{total} words")


def _05(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    cov = _dict(_json(pd / "readin" / "coverage.json"))
    if cov and not cov.get("synced_from_screenplay"):              # an imported script has no reader's report
        yield from _standard(pd, slug, 5, notes=r"^The logline names", craft=r"^The logline is \d+ words")
        people = [c for c in cov.get("characters") or [] if isinstance(c, dict) and c.get("name")]
        names = [str(c["name"]) for c in people] or [str(c.get("name")) for c in story_facts.load(pd).get("characters") or [] if isinstance(c, dict)]
        for n, told in _facts(pd, names).items():
            card = next((" ".join(str(v) for k, v in c.items() if k != "name" and isinstance(v, str)) for c in people if str(c["name"]) == n), "")
            said = story_traits.about(f"{cov.get('logline') or ''} {cov.get('synopsis') or ''}", n, names)
            for trait, expected, got in story_traits.differ(story_traits.traits(told), story_traits.traits(f"{said} . {card}"), missing=False):
                yield _bad(f"coverage:{n}:{trait}", f"The coverage, {n}", f"{expected} (as in the story)", got)


def _06(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    key = "film.length_minutes"
    try:
        yours = float(film_settings.value(pd, key)) if film_settings.set_by(pd, key) == "user" else 0.0
    except (OSError, ValueError, TypeError, KeyError):
        yours = 0.0
    now = _minutes(pd)
    if yours and now and abs(yours - now) > 0.01:
        yield _bad("length:yours", "The film's length", f"{yours:g} min, as you set it", f"{now:g} min")
    words = len(story_facts.source_text(pd).split())
    pages = words / std.WORDS_PER_PAGE
    if now and pages > 3 * now:
        yield _note("length:story", f"The story has {words} words, about {pages:.0f} minutes when all of it is filmed: a film of {now:g} min leaves most of it out.")


def _07(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    d = _dict(_json(pd / "readin" / "beats.json"))
    if d and not d.get("acts"):
        yield _bad("outline:acts", "The outline", "acts with their beats", "none")
    yield from _standard(pd, slug, 7, notes=r"^Act \w+ takes|does not show these beats|follows with \"and then")


def _08(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    import screenplay_check

    from . import step_standards
    script = step_standards._screenplay(pd)
    if not script:
        return
    yield from _standard(pd, slug, 8, r"heading|is not a character of the story")
    cast = [str(c["name"]) for c in _cast(pd)]
    names = cast or [str(c.get("name")) for c in story_facts.load(pd).get("characters") or [] if isinstance(c, dict)]
    told = {n: story_traits.traits(t) for n, t in _facts(pd, names).items()}
    for sid, doc in sorted(script.items()):
        text = " ".join(str(e.get("text") or "") for e in step_standards._elements(doc) if e.get("type") == "action")
        broken = step_standards.MOJIBAKE.search(" ".join(str(e.get("text") or "") for e in step_standards._elements(doc)))
        if broken:
            yield _bad(f"script:{sid}:characters", f"{sid}", "readable text", f"broken characters (\"{broken.group(0)}\")")
        for n, t in told.items():
            now = story_traits.traits(story_traits.about(text, n, names))
            for trait, want, got in story_traits.differ(t, now, missing=False):
                yield _bad(f"script:{sid}:{n}:{trait}", f"{sid}, {n}", f"{want} (as in the story)", got)
    yield from _twice_or_damaged(script, story_facts.source_text(pd))
    if not screenplay_check.prose_fits(pd, story_facts.load(pd).get("lines") or []):
        yield _note("story lines", "The story's characters say more than fits in this film: which of their lines the script keeps was not checked.")
    for x in screenplay_check.missing_lines(pd):
        line = str(x.get("text") or x.get("line") or "")
        if x.get("reworded"):
            yield _note(f"story line:{line[:40]}", f"{x['reworded']} says the story's line in other words: \"{line[:80]}\"")
        else:
            yield _bad(f"story line:{line[:40]}", "The script", f"the story's line \"{line[:80]}\"", "a script without it")
    els = [e for d in script.values() for e in step_standards._elements(d)]
    whole = " ".join([*(str(d.get("heading") or "") for d in script.values()), *(f"{e.get('character') or ''} {e.get('text') or ''}" for e in els)])
    yield from _events(pd, "The script", whole)
    now, pages = _minutes(pd), sum(len(str(e.get("text") or "").split()) for e in els) / std.WORDS_PER_PAGE
    speech = sum(len(re.findall(r"[\w']+", str(e.get("text") or ""))) for e in els if e.get("type") == "dialogue") / shot_sync.WORDS_PER_SECOND / 60
    if now and speech > 1.1 * now:                                        # its lines alone do not fit
        yield _bad("script:length", "The script", f"lines that fit in {now:g} min (Step 06)", f"{speech:.1f} min of speech")
    elif now >= 3 and pages > 2 * now:                                    # a very short film has more words to its minute
        yield _bad("script:length", "The script", f"about {now:g} pages for {now:g} min (Step 06)", f"{pages:.1f} pages")
    elif now >= 1 and not 0.5 * now <= pages <= 1.5 * now:
        yield _note("script:length", f"The script has {pages:.1f} pages for a film of {now:g} min: a page is about a minute.")


def _twice_or_damaged(script: dict[str, Any], story: str) -> Iterator[Finding]:
    """The same line in two scenes (the ending told twice), a paragraph told twice in a scene, someone who speaks and was never seen to
    be there, and sentences with words cut out of them."""
    import screenplay
    import screenplay_check

    from . import step_standards
    said: dict[tuple[str, str], str] = {}
    told = " ".join(re.findall(r"[\w']+", story.lower()))
    for sid, doc in sorted(script.items()):
        shown: list[str] = []
        unseen: set[str] = set()
        for n, e in enumerate(step_standards._elements(doc)):
            text = str(e.get("text") or "")
            if e.get("type") == "action":
                if len(text.split()) >= 12 and any(screenplay_check.alike(text, t) >= screenplay_check.SAME for t in shown):
                    yield _bad(f"script:{sid}:again:{n}", sid, "each thing told once", f'the same paragraph again: "{text[:80]}"')
                shown.append(text)
            elif e.get("type") == "dialogue" and (name := str(e.get("character") or "").strip()) and name not in unseen \
                    and not re.search(r"(?i)\(|\bv\.?o|\bo\.?s|narrator|voice", f"{name} {e.get('extension') or ''}"):
                if not any(re.search(rf"(?i)\b{re.escape(w)}\b", " ".join(shown)) for w in name.split() if len(w) > 2):
                    unseen.add(name)
                    yield _note(f"script:{sid}:unseen:{name}", f"{sid}: {name} speaks before the script shows them there: was their entrance left out?")
            if (at := screenplay.damaged(text)):
                yield _bad(f"script:{sid}:cut:{n}", sid, "whole sentences", f'one with words cut out of it ("{at}")')
            words = re.findall(r"[\w']+", text.lower())
            if e.get("type") != "dialogue" or len(words) < 3:
                continue
            who, line = str(e.get("character") or "").upper(), " ".join(words)
            if said.setdefault((who, line), sid) != sid and told.count(line) < 2:
                yield _bad(f"script:{sid}:twice:{line[:40]}", sid, "each line once", f'{who} says "{text[:80]}" again: it is already in {said[(who, line)]}')


def _clothes_change(chars: list[dict[str, Any]], script: dict[str, Any]) -> Iterator[Finding]:
    """Other clothes in the next scene, in the same place at the same time."""
    order = sorted(script)
    for c in chars:
        by: dict[str, str] = {}
        for o in _dict(c.get("record")).get("outfits") or []:
            said = str(_dict(o).get("scenes") or "")
            ends = re.findall(r"S\d{3}", said)
            span = len(ends) == 2 and bool(re.search(r"S\d{3}\s*[-–]\s*S\d{3}", said))
            for s in order:
                if s in ends or (span and ends[0] <= s <= ends[1]):
                    by[s] = str(o.get("outfit") or "")
        for a, b in zip(order, order[1:]):
            if not by.get(a) or not by.get(b) or str(script[a].get("heading")) != str(script[b].get("heading")):
                continue
            was, now, colours = story_facts._worn(by[a]), story_facts._worn(by[b]), story_facts.pairs(by[b])
            if (was - now and now - was) or any(colours.get(g, col) != col for g, col in story_facts.pairs(by[a]).items()):
                yield _bad(f"book:{c['name']}:clothes:{b}", f"{c['name']} in {b}", f"the clothes of {a}, the same place and time ({by[a]})", by[b])


def _09(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import step_standards
    chars = _cast(pd)
    if not chars:
        return
    names = [str(c["name"]) for c in chars]
    if not story_facts.load(pd).get("characters"):
        yield _note("facts", "The looks in the book were not compared with the story: Studio has not read the story's facts yet.")
    told = _facts(pd, names)
    for x in story_facts.check_book(pd):
        yield _bad(f"book:{x['character']}:{x['garment']}", str(x["character"]), f"{x['input']} {'' if x['kind'] != 'colour' else x['garment']}".strip()
                   + f" (the story: \"{x['quote']}\")", f"{x['book']} {x['garment']}" if x["kind"] == "colour" else x["book"] or "nothing about it")
    for c in chars:
        n = str(c["name"])
        for trait, want, got in story_traits.differ(story_traits.traits(told.get(n, "")), story_traits.traits(_look(c))):
            yield _bad(f"book:{n}:{trait}", n, f"{want} (as in the story)", got or "nothing about it")
    script = step_standards._screenplay(pd)
    yield from _clothes_change(chars, script)
    for who in sorted(step_standards._speakers(pd)):
        if not any(step_standards._named(n, who) or step_standards._named(who, n) for n in names):
            yield _bad(f"book:speaker:{who}", "The book", f"an entry for {who}, who speaks in the script", "none")
    places = {str(p.get("name") if isinstance(p, dict) else p).lower(): "" for p in _book(pd).get("locations") or []}
    for place in sorted({step_standards.place_of(str(d.get("heading") or "")) for d in script.values()} - {""}):
        if places and not step_standards._set_for(place, places):
            yield _bad(f"book:place:{place}", "The book", f"an entry for {place}, a place of the script", "none")
    yield from _standard(pd, slug, 9, r"the look shows an action|holds notes no picture can show")


def _10(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import picture_qa
    looks = _Looks(want, "prop picture(s)")
    for i in film_checks._get(ask, f"/api/v2_props_backdrops?project={slug}").get("items") or []:
        if isinstance(i, dict) and i.get("name"):
            ident, name, p = f"prop:{i['name']}", str(i["name"]), _at(pd, i.get("image_url"))
            faults = list(_picture(ident, name, p))
            yield from faults
            if not faults and i.get("kind") != "backdrop":
                yield from looks.at(ident, name, p, lambda f, look, name=name: picture_qa.thing(pd, f, name, look))
    yield from looks.end()
    yield from _story_props(pd)
    yield from _standard(pd, slug, 10, r"^$", notes=r"no tier")


def _story_props(pd: Path) -> Iterator[Finding]:
    """The story's things that the script uses and Step 10 has not."""
    import screenplay_check

    from . import step_standards
    script = " ".join(str(e.get("text") or "") for d in step_standards._screenplay(pd).values() for e in step_standards._elements(d) if e.get("type") == "action").lower()
    have = {w for i in _dict(_json(pd / "props_backdrops.json")).get("items") or [] if isinstance(i, dict) for w in screenplay_check._stems(str(i.get("name") or ""))}
    cast = {w for c in _cast(pd) for w in screenplay_check._stems(str(c["name"]))}
    gone = []
    for p in story_facts.load(pd).get("props") or []:
        head = shot_sync._head_noun(str(_dict(p).get("name") or ""))
        if head and re.search(rf"\b{re.escape(head.rstrip('s'))}(?:e?s)?\b", script) and not screenplay_check._stems(head) & (have | cast):
            gone.append(str(p["name"]))
    if gone:
        yield _note("prop:story", f"In the story and the script, with no entry here: {', '.join(gone)}.")


def _11(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    folder = Path(pd) / "steps" / step_layout.step_folder(step_numbers.CAST) / "characters"
    files = [d for f in (sorted(folder.glob("*.json")) if folder.is_dir() else []) if (d := _dict(_json(f))).get("name")]
    for c in _cast(pd):
        d = next((x for x in files if str(x["name"]).strip().lower() == str(c["name"]).strip().lower()), None)
        if d is None:
            continue
        now = "; ".join(str(d.get(k) or "") for k in ("description", "visual_token", "clothing", "consistency_notes"))
        for trait, want, got in story_traits.differ(story_traits.traits(_look(c)), story_traits.traits(now)):
            yield _bad(f"cast:{c['name']}:{trait}", f"{c['name']}'s cast card", f"{want} (as in Step 09)", got or "nothing about it")
    yield from _outfits(pd)


def _outfits(pd: Path) -> Iterator[Finding]:
    """Someone who changes clothes has an outfit in every scene they are in. An animal or a toy may well wear nothing."""
    import cast_records

    from . import step_standards
    script = step_standards._screenplay(pd)
    cast = _cast(pd)
    names = [str(c["name"]) for c in cast]
    for c in cast:
        rec, n = _dict(c.get("record")), str(c["name"])
        if not script or not rec.get("outfits") or not _sex_and_age(c)[0]:
            continue
        bare = [sid for sid, d in sorted(script.items()) if n in step_standards._scene_people(d, names) and not cast_records.outfit_for(rec, sid).strip()]
        if bare:
            yield _bad(f"outfit:{n}", f"{n}'s outfits", "clothes for every scene they are in", f"none for {', '.join(bare)}")


def _sex_and_age(c: dict[str, Any]) -> tuple[str, str]:
    """(woman | man | "" when the book does not say, child | adult | old) of a character."""
    from . import pipeline_engines
    text = f"{c.get('token') or ''} {_dict(c.get('record')).get('who') or ''}"
    a, b = pipeline_engines.who_speaks(text, "af_x"), pipeline_engines.who_speaks(text, "am_x")      # the voice decides only when the words do not
    return (a[0] if a == b else ""), a[1]


def _12(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import picture_qa
    from .autopilot_run import TURN_VIEWS
    looks = _Looks(want, "view(s)")
    cards = {str(c["name"]).lower(): _look(c) for c in _cast(pd)}
    told = _facts(pd, [str(c["name"]) for c in _cast(pd)])
    for c in film_checks._get(ask, f"/api/v2_turnarounds?project={slug}").get("characters") or []:
        for o in [o for o in c.get("outfits") or [] if isinstance(o, dict)]:
            for k, label in (*TURN_VIEWS, ("sheet", "3-Panel Pro Sheet")):
                v = _dict(o.get("sheet") if k == "sheet" else _dict(o.get("views")).get(k))
                ident, thing, p = f"view:{c['name']}/{o.get('id') or 'default'}/{k}", f"{label} of {c['name']}", _at(pd, v.get("image_url") or v.get("url"))
                faults = list(_picture(ident, thing, p))
                yield from faults
                card = cards.get(str(c["name"]).lower(), "")
                if o is not next((x for x in c.get("outfits") or [] if isinstance(x, dict)), None):       # another outfit: its clothes are its own
                    card = _NOT_CLOTHES.sub(" ", card)
                if not faults and k != "sheet" and card:
                    yield from looks.at(ident, thing, p, lambda f, look, c=c, card=card, k=k: picture_qa.person(pd, f, told.get(str(c["name"]), ""), card, k, look))
    yield from looks.end()


def _13(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    book = _book(pd)
    from . import picture_qa
    looks = _Looks(want, "set picture(s)")
    have = _dict(film_checks._get(ask, f"/api/v2_sets_hidden?project={slug}").get("set_images"))
    for loc in book.get("locations") or []:
        name = str((loc.get("name") if isinstance(loc, dict) else loc) or "").strip()
        got = have.get(name.lower()) or have.get(re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"))
        faults = list(_picture(f"set:{name}", name, _at(pd, got)))
        yield from faults
        if not faults and name:
            text = str(loc.get("token") or loc.get("description") or "") if isinstance(loc, dict) else ""
            yield from looks.at(f"set:{name}", name, _at(pd, got), lambda f, look, name=name, text=text: picture_qa.place(pd, f, name, text, look))
    yield from looks.end()


def _14(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import step_standards
    for x in shot_sync.check(pd):
        yield {"id": f"shots:{x['kind']}:{x.get('scene')}:{x.get('shot') or ''}:{str(x['text'])[:30]}", "level": "error",
               "text": shot_sync.summary([x])}
    if told := shot_sync.actions_changed(pd, shot_list.load(pd)):
        yield _note(f"shots:action:{'+'.join(told)}", f"What happens in {', '.join(told)} was rewritten in the screenplay after the shot list was made: see whether its shots still show it.")
    film, target = step_standards._film_seconds(pd), _minutes(pd) * 60
    if film and target and abs(film - target) > LENGTH_OFF * target:
        yield _bad("shots:length", "The shot list", f"about {target / 60:.1f} min (Step 06), 10% more or less", f"{film / 60:.1f} min")
    yield from _standard(pd, slug, 14, r"not in scene|no shot size|no [a-z_, ]*action")
    sl = shot_list.load(pd)
    if not sl.get("scenes"):
        return
    yield from _events(pd, "The shot list", json.dumps(sl, ensure_ascii=False))
    few: dict[str, list[str]] = {}
    unknown: dict[str, list[str]] = {}
    for x in shot_sync.invented_props(pd, sl):
        unknown.setdefault(str(x["prop"]), []).append(f"{x['scene']}-{x['shot']:02d}")
    for prop, where in unknown.items():
        yield _bad(f"shots:prop:{prop}", ", ".join(where), "a prop of the script or of Step 10", prop)
    for prop, where in shot_sync.props_without_entry(pd, sl).items():
        if len(where) >= 3:
            yield _bad(f"shots:entry:{prop}", f"{prop}, in {len(where)} shots", "an entry in Step 10, so that it looks the same in each", "none")
        else:
            few[prop] = where
    if few:
        yield _note("shots:props", "Props without an entry in Step 10: " + "; ".join(f"{p} ({', '.join(w)})" for p, w in few.items()) + ".")
    crowd = [f"{i} ({len(sh.get('characters') or [])})" for sc in step_standards._scenes(pd) for i, sh in step_standards._shots(sc) if len(sh.get("characters") or []) > 2]
    if crowd:
        yield _note("shots:crowd", f"More than 2 characters in {len(crowd)} shot(s), which the video models mix up easily: {', '.join(crowd)}.")


def _15(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    import cast_records
    import character_identity

    from . import step_standards
    if not step_standards._speakers(pd):
        return
    names = [str(c["name"]) for c in _cast(pd)]
    d = film_checks._get(ask, f"/api/v2_dialogue?project={slug}")
    field = {"kokoro": "kokoro_voice", "gemini-tts": "gemini_voice", "macos-say": "macos_voice", "qwen3_tts": "qwen_voice"}.get(str(want.get("voice") or d.get("engine") or ""))
    used: dict[str, set[str]] = {}
    people = {character_identity.canonical_character_key(str(c["name"]), known_names=names).replace("_", " ").upper(): c for c in _cast(pd)}
    mute, wrong = set(), set()
    for ln in d.get("lines") or []:
        voice = str(ln.get(field) or "") if field else ""
        cues = cast_records.cue_names(str(ln.get("character") or ""))      # a line said together has no voice of its own
        who = character_identity.canonical_character_key(cues[0], known_names=names).replace("_", " ").upper() if len(cues) == 1 else ""
        if field and who and not voice and who not in mute:
            mute.add(who)
            yield _bad(f"voice:none:{who}", who, "a voice", "none")
        fault = _voice_fault(field, voice, people[who]) if voice and who in people else None
        if fault and (who, voice) not in wrong:
            wrong.add((who, voice))
            yield _bad(f"voice:fit:{who}:{voice}", f"The voice of {who}", *fault)
        if voice and who:
            used.setdefault(f"{voice} {ln.get('kokoro_blend') or ''}".strip() if field == "kokoro_voice" else voice, set()).add(who)
    for voice, whos in sorted(used.items()):
        if len(whos) > 1:
            yield _bad(f"voice:{voice}", " and ".join(sorted(whos)), "a voice each", f"the same one ({voice})")


def _voice_fault(field: str, voice: str, c: dict[str, Any]) -> tuple[str, str] | None:
    """(expected, received) when a voice does not suit the character's sex or age; None when it does or nobody can tell."""
    from . import pipeline_engines as pe
    sex, age = _sex_and_age(c)
    if field == "kokoro_voice":
        m = re.match(r"[a-z]([fm])_", voice)
        sexes, ages = {"woman" if m.group(1) == "f" else "man"} if m else set(), set()
    elif field == "qwen_voice":
        fits = [k for k, vs in pe._QWEN_BY.items() if voice in vs]
        sexes, ages = {s for s, _ in fits}, {a for _, a in fits}
    else:
        return None
    if sex and sexes and sex not in sexes:
        return f"a {_VOICE_OF[sex, age]}'s voice", f"a {'woman' if sex == 'man' else 'man'}'s ({voice})"
    if sex and age == "child" and ages == {"old"}:
        return f"a {_VOICE_OF[sex, age]}'s voice", f"an old one ({voice})"
    return None


_VOICE_OF = {(s, a): {"child": {"man": "boy", "woman": "girl"}[s]}.get(a, s) for s in ("man", "woman") for a in ("child", "adult", "old")}


def _16(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import picture_qa
    looks = _Looks(want, "recording(s)")
    lasts: dict[str, float] = {}
    for ln in film_checks._get(ask, f"/api/v2_dialogue?project={slug}").get("lines") or []:
        p = _at(pd, ln.get("audio_url")) if ln.get("has_audio") else None
        if p is None:
            continue
        secs, top = sound(p)
        words, ident, thing = len(re.findall(r"[\w']+", str(ln.get("text") or ""))), f"line:{ln['id']}", f"Line {ln['id']}"
        if secs <= 0 or top < QUIET:
            yield _bad(ident, thing, "speech", "silence" if secs > 0 else "a file that does not open", p)
        elif words >= 3 and secs < words / 7:
            yield _bad(ident, thing, f"{words} words", f"{secs:.1f} s of sound: it is cut off", p)
        elif secs > 5 + words * 1.6:
            yield _bad(ident, thing, f"{words} words", f"{secs:.1f} s of sound: more than its words", p)
        else:
            lasts[str(ln["id"])] = secs
            yield from looks.at(ident, thing, p, lambda f, look, ln=ln: picture_qa.line(pd, f, str(ln.get("text") or ""), look))
    yield from looks.end()
    yield from _lines_in_shots(pd, lasts)


def _lines_in_shots(pd: Path, lasts: dict[str, float]) -> Iterator[Finding]:
    """The recordings of a shot end with it, or run on a little over the next one: what the final check allows too."""
    from . import routes_post
    seconds, by = routes_post._shotlist_seconds(pd), {}
    for (scene, n), shot in shot_sync.line_shots(pd).items():
        lid = next((x for x in (f"{scene}-{n:02d}", f"{scene}-{n}") if x in lasts), "")
        if lid and seconds.get(shot):
            by.setdefault(shot, []).append(lid)
    for shot, lids in sorted(by.items()):
        said = sum(lasts[x] for x in lids)
        if said > seconds[shot] + max(1.0, 0.5 * lasts[lids[-1]]):
            yield _bad(f"fits:{shot}", f"Shot {shot}", f"at least {said:.1f} s, for its line(s) {', '.join(lids)}", f"{seconds[shot]:g} s: make the shot longer in Step 14")


def _tracks(pd: Path, part: str) -> list[Path]:
    d = pd / "audio" / part
    return [p for p in sorted(d.rglob("*")) if p.suffix.lower() in (".wav", ".mp3", ".flac") and p.stat().st_size > 1000] if d.is_dir() else []


def _silent_on_purpose(pd: Path, part: str) -> bool:
    """The user picked no music / no effects in Step 17: its silent track is right."""
    d = _dict(_dict(_json(pd / "sound_design_v2.json")).get(part))
    return any(str(d.get(k) or "").strip().lower() in ("silent", "none") for k in ("preset", "mood")) \
        or str(d.get("prompt") or "").lower().startswith("silent")


def _17(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    if want.get("score") in ("", "none") or _silent_on_purpose(pd, "score"):      # no music was asked for
        return
    master = [p for p in _tracks(pd, "score") if "master" in p.stem] or _tracks(pd, "score")
    for p in master:
        if fault := _sound_fault(p):
            yield _bad(f"score:{p.stem}", "The music", "sound", fault, p)
        elif "master" in p.stem:
            yield from _long_enough(pd, f"score:{p.stem}", "The music", p, "sound.music_seconds")


def _long_enough(pd: Path, ident: str, thing: str, p: Path, key: str) -> Iterator[Finding]:
    """A track that ends before the film leaves its end silent; a longer one is cut to it."""
    from . import step_standards
    film, secs = step_standards._film_seconds(pd), sound(p)[0]
    if not film or secs >= film - max(2.0, 0.1 * film):
        return
    if film_settings.set_by(pd, key) == "user":
        yield _note(ident, f"{thing} ends after {secs:.0f} s, as you set it; the film goes on to {film:.0f} s.")
    else:
        yield _bad(ident, thing, f"{film:.0f} s, as long as the film", f"{secs:.0f} s", p)


def _17fx(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    tracks = _tracks(pd, "foley") if want.get("foley") and not _silent_on_purpose(pd, "foley") else []
    for p in [p for p in tracks if "master" in p.stem] or tracks:      # one shot may well be silent, the whole track not
        if fault := _sound_fault(p):
            yield _bad(f"foley:{p.stem}", "The sound effects", "sound", fault, p)
        elif "master" in p.stem:
            yield from _long_enough(pd, f"foley:{p.stem}", "The sound effects", p, "sound.foley_seconds")


_NOT_CLOTHES = re.compile(r"(?i)\bwear(?:s|ing)\b[^;.]*|\b(?:solid )?(?:" + "|".join(story_facts.COLOURS) + r")\b(?=\s+(?:[a-z-]+\s+){0,2}?(?:" + story_facts._GARMENT_RE + r")\b)")


def _ratio(text: str) -> float:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)\s*", text)
    return float(m.group(1)) / float(m.group(2)) if m else 0.0


def _18(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from PIL import Image

    from . import card_shots, routes_post
    looks = _Looks(want, "keyframe(s)")
    scenes = {f"{sc.get('id')}-{int(sh.get('n') or n):02d}": (sc, sh) for sc in _dict(_json(pd / "shots" / "shotlist.json")).get("scenes") or []
              for n, sh in enumerate(sc.get("shots") or [], 1)}
    shape = _ratio(str(_dict(_json(pd / "production.json")).get("aspect") or ""))
    for s in film_checks.shots_of(film_checks._get(ask, f"/api/v2_keyframes?project={slug}")):
        sid = str(s.get("id") or "")
        p = pd / "keyframes" / f"{sid}.png"
        if s.get("locked") or not s.get("has_image") or not p.is_file() or card_shots.card_kind(routes_post._shot_entry(pd, sid) or {}):
            continue
        found = list(_picture(f"keyframe:{sid}", f"Keyframe {sid}", p))
        yield from found
        if found:
            continue
        with Image.open(p) as im:
            w, h = im.size
        if shape and abs(w / h - shape) > 0.08 * shape:
            yield _bad(f"keyframe:{sid}", f"Keyframe {sid}", f"the film's shape ({shape:.2f}:1)", f"{w} x {h} ({w / h:.2f}:1)", p)
        elif sid in scenes:
            yield from looks.at(f"keyframe:{sid}", f"Keyframe {sid}", p, lambda f, look, sid=sid: shot_faults(pd, f, *scenes[sid], look))
    yield from looks.end()


def people(pd: Path, names: list[Any]) -> list[dict[str, str]]:
    """[{"name", "told": by the story, "card": in the continuity book}] of the characters with these names."""
    from . import step_standards
    cast = _cast(pd)
    told = _facts(pd, [str(c["name"]) for c in cast])
    return [{"name": str(c["name"]), "told": told.get(str(c["name"]), ""), "card": _look(c)} for c in cast if any(step_standards._named(str(c["name"]), str(n)) for n in names)]


def shot_faults(pd: Path, png: Path, scene: dict[str, Any], sh: dict[str, Any], look: bool = True) -> list[dict[str, str]] | None:
    """Level 3 of a keyframe: what the story, the book and the shot list say of it, against what is seen in it."""
    from . import picture_qa, step_standards
    here = people(pd, sh.get("characters") or [])
    heading = str(scene.get("heading") or "")
    action = f"{sh.get('action') or ''} {sh.get('end') or ''}"
    items = [str(i["name"]) for i in _dict(_json(pd / "props_backdrops.json")).get("items") or [] if isinstance(i, dict) and i.get("name") and i.get("kind") != "backdrop"]
    listed = {str(p).lower() for p in sh.get("props") or []}
    props = [n for n in items if n.lower() in listed or re.search(rf"(?i)\b{re.escape(n)}\b", action) or re.search(rf"(?i)\b{re.escape(picture_qa._noun(n))}\b", action)]
    places = {str(p.get("name")).lower(): str(p.get("token") or p.get("description") or "") for p in _book(pd).get("locations") or [] if isinstance(p, dict)}
    name = step_standards.place_of(heading)
    return picture_qa.shot(pd, png, cast=here, props=props[:5], place_name=name, place_text=places.get(str(step_standards._set_for(name, places) or "").lower(), ""),
                           heading=heading, action=action, look=look)


def _19(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import attention, card_shots, clip_qc, clip_watch, routes_post
    shots = film_checks.shots_of(film_checks._get(ask, f"/api/v2_keyframes?project={slug}"))
    seconds = routes_post._shotlist_seconds(pd)
    known = attention._read(attention._clip_checks_path(pd))
    todo, there, faulty = [], [], set()
    for s in shots:
        sid = str(s.get("id") or "")
        mp4, png = pd / "videos" / f"{sid}.mp4", pd / "keyframes" / f"{sid}.png"
        if s.get("locked") or not mp4.is_file():
            continue
        there.append((sid, mp4))
        if png.is_file() and s.get("clip_source") != "text" and png.stat().st_mtime > mp4.stat().st_mtime + 2:
            yield _bad(f"clip:{sid}:old", f"Clip {sid}", "one made from the keyframe as it is now", "one made from the keyframe before it", mp4)
        if float(_dict(known.get(sid)).get("at") or 0) < mp4.stat().st_mtime - 2:      # not looked at since it was made (attention.py)
            todo.append((sid, mp4))
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        got = pool.map(lambda x: clip_qc.check_shot(pd, x[0], x[1], 0.0, routes_post._shot_entry(pd, x[0]) or {}), todo)        # its length: _length()
        for (sid, mp4), faults in zip(todo, got):
            if faults:
                faulty.add(sid)
                yield _bad(f"clip:{sid}", f"Clip {sid}", "a moving picture", "; ".join(faults), mp4)
    yield from _length(pd, [x for x in there if x[0] not in faulty], seconds)
    yield from _shape_and_rate(pd, there)
    looks = _Looks(want, "clip(s)")
    if there and want.get("look") is True:
        yield _note("clips:action", "Not checked: whether the planned action happens in each clip. No model on this computer tells that well enough: watch the clips yourself.")
    for sid, mp4 in there:
        if sid not in faulty and not card_shots.card_kind(routes_post._shot_entry(pd, sid) or {}):
            yield from looks.at(f"clip:{sid}", f"Clip {sid}", mp4, lambda f, look: clip_watch.faults(pd, f, look))
    yield from looks.end()


def _length(pd: Path, clips: list[tuple[str, Path]], seconds: dict[str, float]) -> Iterator[Finding]:
    """Every clip, also one looked at before: the shot may have been made longer since. A shot longer than the model makes is yours to
    change (making the clip again gives the same length)."""
    from . import card_shots, clip_qc, made_from, routes_post
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        for (sid, mp4), lacks in zip(clips, pool.map(lambda x: clip_qc.short(x[1], seconds.get(x[0], 0.0)), clips)):
            if not lacks or card_shots.card_kind(routes_post._shot_entry(pd, sid) or {}):
                continue
            made = made_from.record_of(mp4)
            most = clip_qc.longest(routes_post.ROOT / "apps" / "video") if "comfyui" in (made.get("engine"), made.get("model")) else 0
            want = f"{seconds.get(sid, 0):.2f} s of moving picture"
            if most and seconds.get(sid, 0) > most:
                yield _bad(f"clip length:{sid}", f"Clip {sid}", want, f"{lacks}. The model makes at most {most} s: split the shot in Step 14 or take another video model")
            else:
                yield _bad(f"clip:{sid}", f"Clip {sid}", want, lacks, mp4)


FEW_FRAMES = 15.0                       # below this movement is seen to jump


def _videos(files: list[Path]) -> list[dict[str, Any]]:
    """{w, h, fps} of each file; {} for one that says nothing."""
    from . import step_standards
    if files and not step_standards.shutil.which("ffprobe"):
        raise film_checks.Unknown("ffprobe is not installed, so the size and frame rate of the clips are not known")
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        return list(pool.map(step_standards._probe, files))


def _shape_and_rate(pd: Path, clips: list[tuple[str, Path]]) -> Iterator[Finding]:
    """Making such a clip again gives the same one (its model draws that size), so these carry no file: they are yours."""
    from . import card_shots, film_assembly, routes_post
    shape = _ratio(str(_dict(_json(pd / "production.json")).get("aspect") or ""))
    slow: dict[float, list[str]] = {}
    for (sid, _p), v in zip(clips, _videos([p for _, p in clips])):
        if not v or not v["h"] or not v["fps"] or card_shots.card_kind(routes_post._shot_entry(pd, sid) or {}):
            continue
        if shape and abs(v["w"] / v["h"] - shape) > 0.08 * shape:
            yield _bad(f"clip shape:{sid}", f"Clip {sid}", f"the film's shape ({shape:.2f}:1)", f"{v['w']} x {v['h']} ({v['w'] / v['h']:.2f}:1)")
        if v["fps"] < FEW_FRAMES:
            yield _bad(f"clip rate:{sid}", f"Clip {sid}", f"{film_assembly.FPS:g} frames a second", f"{v['fps']:.3g}")
        elif v["fps"] < film_assembly.FPS - 1:
            slow.setdefault(round(v["fps"], 2), []).append(sid)
    for fps, ids in slow.items():
        yield _note(f"clip rate:{fps:g}", f"{len(ids)} clip(s) have {fps:g} frames a second in a film of {film_assembly.FPS:g}: some of their frames are shown twice ({', '.join(ids)}).")


def _20(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    """A finished clip keeps its length (its line was cut off otherwise), its size and its frame rate."""
    from . import clip_file
    before = pd / "videos" / "pre_lipsync"
    pairs = [(b, pd / "videos" / b.name) for b in sorted(before.glob("*.mp4"))] if before.is_dir() else []
    pairs = [(b, n) for b, n in pairs if n.is_file()]
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        for (b, n), was, now in zip(pairs, pool.map(clip_file.facts, [b for b, _ in pairs]), pool.map(clip_file.facts, [n for _, n in pairs])):
            if not was or not now:
                continue
            lost = was["seconds"] - now["seconds"]
            if lost > 1.01 / 24:
                yield _bad(f"polish:{n.stem}", f"Clip {n.stem} after its lip-sync", f"{was['seconds']:.2f} s ({was['frames']} frames)", f"{now['seconds']:.2f} s ({now['frames']} frames)")
            elif lost > 0.002:
                yield _note(f"polish:{n.stem}", f"Clip {n.stem} lost a frame in its lip-sync ({was['frames']} before, {now['frames']} now).")
            if was["matrix"] and not now["matrix"]:
                yield _note(f"polish colour:{n.stem}", f"Clip {n.stem} lost its colour label ({was['matrix']}) in its lip-sync: its colours can look a little different in other programs.")
    first, last = _videos([b for b, _ in pairs]), _videos([n for _, n in pairs])
    for (b, n), v, w in zip(pairs, first, last):
        if not v or not w or not v["h"] or not w["h"]:
            continue
        if w["w"] < 0.95 * v["w"] or abs(w["w"] / w["h"] - v["w"] / v["h"]) > 0.05 * v["w"] / v["h"]:      # larger is the upscaler's work
            yield _bad(f"polish size:{n.stem}", f"Clip {n.stem} after its lip-sync", f"{v['w']} x {v['h']}", f"{w['w']} x {w['h']}")
        if abs(w["fps"] - v["fps"]) > 2:
            yield _bad(f"polish rate:{n.stem}", f"Clip {n.stem} after its lip-sync", f"{v['fps']:.3g} frames a second", f"{w['fps']:.3g}")
        elif abs(w["fps"] - v["fps"]) > 0.1:
            yield _note(f"polish rate:{n.stem}", f"Clip {n.stem} went from {v['fps']:.3g} to {w['fps']:.3g} frames a second in its lip-sync.")
    yield from _speaking(pd, want, {n.stem for _, n in pairs})


def _speaking(pd: Path, want: dict, before: set[str]) -> Iterator[Finding]:
    """Level 3 of Step 20: the mouth matches the line (lip_check.py), and the one who says it moves it (clip_watch.py)."""
    from . import cast_check, clip_watch, engines, lip_check, lipsync_router, routes_post, step_standards
    if want.get("look") is None:
        return
    pairs = [p for p in routes_post._speaking_shot_pairs(pd) if p["wavs"] and lipsync_router.media_seconds(p["wavs"][0]) > 0]
    look, saved = bool(want["look"]), routes_post._lipsync_saved_targets(pd)
    knows, left = lip_check.knows(cast_check.project_look(pd)), []
    synced = [p for p in pairs if p["shot_id"] in before and len(p["wavs"]) == 1]
    scored = dict(zip([p["shot_id"] for p in synced], lip_check.scores(pd, [(p["video"], p["wavs"][0]) for p in synced], look)))
    for p in pairs:
        sid, who, secs = p["shot_id"], str(p.get("speaker") or ""), lipsync_router.media_seconds(p["wavs"][0])
        side, _box = routes_post._lipsync_target_for(sid, {}, {}, saved)
        here = people(pd, p.get("characters") or [])
        if p.get("is_two_shot") and not side:
            side = str(clip_watch.side_of(pd, p["video"], who, here, False) or "")
        got = lip_check.faults(scored.get(sid), secs, who, side, knows)
        if p.get("is_two_shot") and len(here) > 1 and not got:
            talks = clip_watch.who_talks(pd, p["video"], here, look)
            if talks in {c["name"] for c in here} and not step_standards._named(talks, who):
                got = [{"expected": f"{who} says the line", "received": f"{talks} talks", "level": "error", "fix": "", "avoid": ""}]
        if got:
            yield _bad(f"lips:{sid}", f"Clip {sid}", "; ".join(x["expected"] for x in got), "; ".join(x["received"] for x in got))
        elif got is None and sid in before:
            left.append(sid)
    if left:
        why = "" if engines.ready(lip_check.ENGINE) else " (the lip-sync check is not installed: Step 20)"
        yield _note("lips", f"Not checked whether the mouth matches the line, look at them yourself: {', '.join(left)}{why}.")


def _21(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    for x in _standard(pd, slug, 21, notes=r"out of story order"):          # never said of a cut you edited
        yield {**x, "level": "error"}


def _cut_seconds(pd: Path) -> float:
    from . import routes_post
    return sum(c["seconds"] for c in routes_post._film_cut(pd))


def _lines_in_mix(slug: str, pd: Path, ask: Ask, mix: Path, look: bool) -> Iterator[Finding]:
    """The whole mix is listened to once, as an audience does: a recorded line that is not made out in it is said."""
    from . import picture_qa
    lines = [x for x in film_checks._get(ask, f"/api/v2_dialogue?project={slug}").get("lines") or [] if x.get("has_audio")]
    if not lines:
        return
    whole = picture_qa.heard(pd, mix, look)
    if whole is None:
        yield _note("mix:lines", "Not checked whether the lines can be understood in the mix: listen to it yourself.")
        return
    for x in lines:
        if not picture_qa.is_heard(str(x.get("text") or ""), whole):
            yield _note(f"mix:line:{x['id']}", f'Line {x["id"]} was not made out in the mix, listen to it there: "{x.get("text")}"')


def _22(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    p = pd / "audio" / "mix" / "master_mix.wav"
    if p.is_file():
        secs, top = sound(p)
        film = _cut_seconds(pd)
        if secs <= 0 or top < QUIET:
            yield _bad("mix:sound", "The mix", "sound", "silence" if secs > 0 else "a file that does not open", p)
        elif film and abs(secs - film) > max(1.5, 0.03 * film):
            yield _bad("mix:length", "The mix", f"{film:.1f} s, as long as the cut", f"{secs:.1f} s", p)
        else:
            from . import preflight
            lufs, target = preflight.loudness(p), preflight.loudness_target(pd)
            if lufs is None:
                yield _note("mix:loudness", "The loudness of the mix was not measured.")
            elif abs(lufs - target) > preflight.LUFS_TOLERANCE:
                yield _bad("mix:loudness", "The mix", f"{target:g} LUFS, 2 more or less (Step 22)", f"{lufs:.1f} LUFS", p)
            if want.get("look") is not None:
                yield from _lines_in_mix(slug, pd, ask, p, bool(want["look"]))
    yield from _standard(pd, slug, 22)


def _23(slug: str, pd: Path, ask: Ask, want: dict) -> Iterator[Finding]:
    from . import clip_qc, routes_post
    p = pd / "films" / "master_cut.mp4"
    if not p.is_file():
        return
    secs, _frames = clip_qc.video_seconds(p)
    film = _cut_seconds(pd)
    if secs <= 0:
        yield _bad("film:picture", "The film", "a film that plays", "a file that does not play", p)
        return
    if film and abs(secs - film) > max(1.5, 0.03 * film):
        cut = routes_post._film_cut(pd)
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            there = pool.map(lambda c: min(c["seconds"], clip_qc.video_seconds(c["path"])[0]) if c["path"].suffix.lower() == ".mp4" else c["seconds"], cut)
            short = film - sum(there)
        if secs < film and short > 0.5 * (film - secs):               # making the film again gives the same one
            yield _bad("film:length", "The film", f"{film:.1f} s, as long as the cut",
                       f"{secs:.1f} s: its clips (Step 19) are together {short:.1f} s shorter than their shots, so the picture ends before the sound")
        else:
            yield _bad("film:length", "The film", f"{film:.1f} s, as long as the cut", f"{secs:.1f} s", p)
    heard, top = sound(p)
    if (pd / "audio" / "mix" / "master_mix.wav").is_file() and (heard <= 0 or top < QUIET):
        yield _bad("film:sound", "The film", "its sound", "silence", p)
    yield from _standard(pd, slug, 23)


CHECKS: dict[str, Callable[[str, Path, Ask, dict], Iterator[Finding]]] = {
    "01": _01, "02": _02, "03": _03, "04": _04, "05": _05, "06": _06, "07": _07, "08": _08, "09": _09, "10": _10, "11": _11, "12": _12,
    "13": _13, "14": _14, "15": _15, "16": _16, "17": _17, "17fx": _17fx, "18": _18, "19": _19, "20": _20, "21": _21, "22": _22, "23": _23}
assert len({k[:2] for k in CHECKS}) == step_numbers.LAST


def check(key: str, slug: str, pd: Path, ask: Ask, want: dict[str, Any]) -> list[Finding]:
    out: list[Finding] = []
    try:
        for f in CHECKS[key](slug, step_layout.project_path(pd), ask, want):
            out.append(f)
    except render_jobs.Cancelled:                    # Stop or Pause, while the pictures are looked at
        raise
    except film_checks.Unknown as e:
        out.append(_note("unknown", f"not checked for quality: {e}"))
    except Exception as e:  # noqa: BLE001 - a rule that breaks must not stop the film, and must not look like a pass
        log.exception("the quality check of step %s of %s", key, slug)
        out.append(_note("unknown", f"not checked for quality: {type(e).__name__}: {e}"))
    return out
