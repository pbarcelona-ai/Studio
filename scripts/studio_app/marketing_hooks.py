"""Step 23: the words that sell the film (tagline, poster, thumbnail, YouTube title, teasers, posts), three options of each.

GET  /api/marketing_hooks?project=                    {kinds, options, chosen, model, reason}
POST /api/marketing_hooks_write  {project, kinds?}    new options for every kind, or only for `kinds` (async: true = a job for runRenderJob)
POST /api/marketing_hooks_choose {project, kind, text, on, old?}    use an option (as edited in its box; in place of `old`), or stop using it

The local model of keyframe_writer (qwen3.8:27b first) writes them. It is given only the first part of the screenplay, so it cannot
give the ending away. Every line is checked here for length, worn openers, hype and claims nobody made about the film; then the model
reads all lines once more as a stranger would and rewrites the weak ones. The marketing kit (marketing.py) uses the chosen lines.

The four weaknesses looked for (late topic, confusing, about nobody, no open question) and the contrast rule come from the viral-hooks
skill of github.com/artemnovitckii/content-skills, MIT License, Copyright (c) 2026 Artem Novitckii, reworded here for films.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import marketing
from layout import project_dir

from . import clip_audio_routes, engines, keyframe_writer as kw, render_jobs
from .api import Request, route
from .common import PlanError

# kind: (label, what it is for the model, most words, most characters, how many can be used)
KINDS: dict[str, tuple[str, str, int, int, int]] = {
    "tagline": ("Tagline", "one line under the film's title, 3 to 10 words", 12, 90, 1),
    "poster": ("Poster text", "a few words on the poster, at most 6", 6, 50, 1),
    "thumbnail": ("Thumbnail text", "2 to 4 words that make no sense without the film, so people want to know; not the name of a thing", 5, 32, 1),
    "youtube_title": ("YouTube title", "the title of the film's video page, under 60 characters; its first words say what the film is about", 14, 70, 1),
    "teaser": ("Teaser captions", "a caption burned into a vertical teaser of a few seconds, 5 to 14 words", 16, 110, 3),
    "post": ("Social posts", "a post that shares the film, 15 to 35 words; its first sentence says what the film is about", 45, 300, 3),
}
OPTIONS, TRIES, MAX_STORY, SEEN = 3, 3, 6000, 0.6
MAX_TEXT = 300
WEAK = {"late": "the subject comes too late", "confusing": "hard to follow on one reading", "nobody": "gives the viewer nothing to care about",
        "flat": "leaves no question open", "vague": "could be about any film"}

_WORN = re.compile(r"^\W*(?:let me (?:explain|tell)|let's (?:talk|explore|dive)|story ?time|nobody (?:talks|is talking)|what no one tells you|wait (?:till|until) you see|"
                   r"you won't believe|in a world|get ready|have you ever|imagine|pov:|prepare (?:to|for)|meet\b)", re.I)
_HYPE = re.compile(r"\b(?:epic|unforgettable|breathtaking|must[- ]see|game[- ]?chang\w+|heart[- ]?(?:stopping|pounding)|edge of your seat|like never before|jaw[- ]dropping|stunning|"
                   r"thrilling|gripping|captivating|testament|tapestry|delve|unleash\w*|journey|ultimate|masterpiece)\b", re.I)
_CLAIM = re.compile(r"\b(?:award|oscar|critics?|acclaimed|best[- ]?selling|based on a true|true story|from the (?:director|creators?|makers?|studio)|in (?:cinemas|theat(?:er|re)s)|"
                    r"(?:now )?streaming|netflix|sundance|cannes|box office|coming (?:soon|this)|out now|millions?|viral)\b", re.I)
_NOT_BUT = re.compile(r"\b(?:it'?s|this is|he'?s|she'?s|they'?re)(?: not|n't)\b[^.!?]*[.,;]\s*(?:it'?s|but|this is|he'?s|she'?s|they'?re)\b", re.I)
_DASH = re.compile(r"\s*[—–]\s*|\s+-{1,2}\s+")

_LINE = {"type": "object", "properties": {"text": {"type": "string"}, "angle": {"type": "string"}, "why": {"type": "string"}}, "required": ["text", "angle", "why"]}
_REVIEW = {"type": "object", "properties": {"weak": {"type": "array", "items": {
    "type": "object", "properties": {"n": {"type": "integer"}, "problem": {"type": "string", "enum": list(WEAK)}, "quote": {"type": "string"}, "rewrite": {"type": "string"}},
    "required": ["n", "problem", "quote", "rewrite"]}}}, "required": ["weak"]}

WRITE = ("You write the short lines that make people want to watch a film. You are given the first part of its story. Use only what is in it: "
         "never invent characters, events, places, numbers, prizes, reviews or release dates, and do not guess how the story ends. "
         "A good line does two things: the reader knows at once what the film is about, and one question stays open. "
         "The question comes from a contrast: what someone expects against what is really so (small against strong, safe against watched, hunter against hunted). "
         "Be concrete: name the animal, the person, the place or the object from the story, not \"danger\" or \"secrets\". A line that would fit another film is wrong. "
         "Do not just describe a picture or list what is in it: say what is about to go wrong, what someone does not know, or what it will cost. "
         "Examples from another film, a widow and her piano. Weak, only describes: \"A widow plays the piano at night\". Weak, a label: \"The old piano\". "
         "Strong tagline: \"She sold the piano. It still plays at night.\" Strong thumbnail text: \"She sold it\". Strong video title: \"A widow sells her piano, and hears it that night\". "
         "Never reuse these examples. "
         "Simple words, active voice, one idea a sentence. Speak of the film's characters; do not force \"you\" into a line. "
         "No greeting, no hype words (epic, thrilling, unforgettable), no \"in a world\", no \"it's not X, it's Y\", no hashtags, no emoji, no dashes, no exclamation marks. "
         "Do not repeat a line in another kind. "
         f"For every kind in WRITE give exactly {OPTIONS} options that are different ideas, not one idea reworded. angle names the idea in 1 to 3 words "
         "(for example: stakes, contrast, a question, the object, the hunter's view). why is one short plain sentence on what makes the reader curious. Reply as JSON.")
REVIEW = ("You are a stranger who sees each of these lines for one second while scrolling. You know nothing about the film. Report only the lines that fail, at most six, worst first: "
          "flat (it only describes a picture or names a thing, and leaves no question open), late (the subject comes after empty words), confusing (it takes a second reading), nobody (there is no one and nothing to care about), "
          "vague (it would fit many other films). quote is the failing words copied exactly from the line. "
          "rewrite is a better line of the same kind and about the same length, using only facts from STORY, with no hype words, no dashes and no \"it's not X, it's Y\". "
          "Most lines are fine: an empty list is a good answer. Reply as JSON.")


# ---------------------------------------------------------------- the story
def _json(f: Path) -> Any:
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def opening(pd: Path) -> str:
    """The first part of the screenplay (SEEN of it, whole paragraphs), without the ending."""
    lines: list[str] = []
    for f in sorted((pd / "screenplay").glob("scene-*.json")):
        scene = _json(f)
        if not isinstance(scene, dict):
            continue
        if scene.get("heading"):
            lines.append(str(scene["heading"]))
        for el in scene.get("elements") or []:
            text = " ".join(str(el.get("text") or "").split()) if isinstance(el, dict) else ""
            if text:
                who = str(el.get("character") or "").strip() if el.get("type") == "dialogue" else ""
                lines.append(f"{who}: {text}" if who else text)
    room = min(MAX_STORY, int(sum(len(x) for x in lines) * SEEN))
    out: list[str] = []
    for x in lines:
        if out and sum(len(y) for y in out) + len(x) > room:
            break
        out.append(x)
    return "\n".join(out)[:MAX_STORY]


def facts(pd: Path) -> dict[str, Any]:
    cov, proj = _json(pd / "readin" / "coverage.json"), _json(pd / "project.json")
    cov, proj = (cov if isinstance(cov, dict) else {}), (proj if isinstance(proj, dict) else {})
    story = opening(pd)
    if not story:                                            # no screenplay: the logline is all there is, and it may tell the ending
        story = str(cov.get("logline") or "").strip()
    if not story:
        raise PlanError("There is no story to write from yet: write the screenplay in Step 06 first")
    return {"TITLE": str(proj.get("title") or pd.name), "GENRE": str(cov.get("genre") or ""), "TONE": str(cov.get("tone") or ""),
            "CHARACTERS": [f"{c.get('name')} ({c.get('role')})" if c.get("role") else str(c.get("name"))      # not what becomes of them
                           for c in cov.get("characters") or [] if isinstance(c, dict) and c.get("name")][:8], "STORY": story}


# ---------------------------------------------------------------- one line
def clean(text: Any) -> str:
    """Quotes around it, dashes, hashtags and emoji off."""
    t = " ".join(str(text or "").split())
    t = re.sub(r"(?:^|\s)#\w+", "", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", t)
    t = _DASH.sub(", ", t).strip()
    while len(t) > 1 and t[0] in "\"'“‘" and t[-1] in "\"'”’":
        t = t[1:-1].strip()
    return " ".join(t.split())


def problems(kind: str, text: str, given: str) -> tuple[list[str], list[str]]:
    """(why the line cannot be offered, what is only weak). `given` is all the model was told about the film."""
    _label, _what, words, chars, _use = KINDS[kind]
    if not text:
        return ["it is empty"], []
    hard = []
    claim = _CLAIM.search(text)
    if claim and claim.group(0).lower() not in given.lower():
        hard.append(f'"{claim.group(0)}" claims something the story does not say')
    known = set(re.findall(r"\d+", given))
    hard += [f"the number {n} is not in the story" for n in re.findall(r"\d+", text) if n not in known]
    if len(text.split()) > words or len(text) > chars:
        hard.append(f"it is too long ({len(text.split())} words, {len(text)} characters; at most {words} and {chars})")
    soft = []
    for pattern, why in ((_WORN, "opens with worn words"), (_HYPE, "uses a hype word"), (_NOT_BUT, "uses \"it's not X, it's Y\"")):
        m = pattern.search(text)
        if m:
            soft.append(f'{why} ("{m.group(0).strip()[:40]}")')
    return hard, soft


def _key(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


# ---------------------------------------------------------------- writing them
def _write_lines(model: dict[str, Any], story: dict[str, Any], kinds: list[str], old: dict[str, list[str]]) -> dict[str, list[dict[str, Any]]]:
    """OPTIONS lines of every kind. What is still weak after the last try is offered with a note; what is wrong is not offered."""
    given = json.dumps(story, ensure_ascii=False)
    good: dict[str, list[dict[str, Any]]] = {k: [] for k in kinds}
    spare: dict[str, list[dict[str, Any]]] = {k: [] for k in kinds}
    seen = {_key(t) for rows in old.values() for t in rows}
    wrong: list[str] = []
    for i in range(TRIES):
        need = [k for k in kinds if len(good[k]) < OPTIONS]
        if not need:
            break
        render_jobs.check_cancelled()
        render_jobs.report(phase="write", progress=0.05 + 0.25 * i, label=f"{model['id']} is writing the lines" + (f" (try {i + 1})" if i else ""))
        ask = {**story, "WRITE": {k: KINDS[k][1] for k in need}, "ALREADY THERE, WRITE OTHER IDEAS": {k: [*old.get(k, []), *(x["text"] for x in good[k])] for k in need}}
        if wrong:
            ask["WRONG LAST TIME"] = wrong[:12]
        schema = {"type": "object", "properties": {k: {"type": "array", "items": _LINE, "minItems": OPTIONS, "maxItems": OPTIONS} for k in need}, "required": need}
        got = kw.answer(model, [{"role": "system", "content": WRITE}, {"role": "user", "content": json.dumps(ask, ensure_ascii=False, indent=1)}],
                        schema, temperature=0.7, num_predict=3500)
        wrong = []
        for k in need:
            rows = got.get(k)
            for row in rows if isinstance(rows, list) else []:
                text = clean(row.get("text")) if isinstance(row, dict) else ""
                if not text or _key(text) in seen:
                    continue
                seen.add(_key(text))
                hard, soft = problems(k, text, given)
                wrong += [f"{k}: \"{text}\": {w}" for w in hard + soft]
                line = {"text": text, "angle": clean(row.get("angle"))[:40], "why": clean(row.get("why"))[:200], "note": "; ".join(soft)}
                if not hard:
                    (spare if soft else good)[k].append(line)
    return {k: (good[k] + spare[k])[:OPTIONS] for k in kinds}


def _review(model: dict[str, Any], story: dict[str, Any], options: dict[str, list[dict[str, Any]]]) -> None:
    """The model reads every line as a stranger; a weak one is rewritten, or keeps a note when the new line is no good either."""
    flat = [(k, x) for k, rows in options.items() for x in rows]
    if not flat:
        return
    render_jobs.check_cancelled()
    render_jobs.report(phase="write", progress=0.85, label=f"{model['id']} is checking the lines")
    ask = {"STORY": story["STORY"], "LINES": [{"n": i, "kind": KINDS[k][0], "line": x["text"]} for i, (k, x) in enumerate(flat, 1)]}
    got = kw.answer(model, [{"role": "system", "content": REVIEW}, {"role": "user", "content": json.dumps(ask, ensure_ascii=False, indent=1)}],
                    _REVIEW, temperature=0.2, num_predict=1500)
    given, done = json.dumps(story, ensure_ascii=False), set()
    rows = got.get("weak")
    for w in rows if isinstance(rows, list) else []:
        n = w.get("n") if isinstance(w, dict) else None
        if not isinstance(n, int) or not 1 <= n <= len(flat) or n in done or w.get("problem") not in WEAK:
            continue
        kind, line = flat[n - 1]
        quote = _key(str(w.get("quote") or ""))
        if not quote or quote not in _key(line["text"]):     # it has to point at words that are there
            continue
        done.add(n)
        new = clean(w.get("rewrite"))
        taken = {_key(x["text"]) for _k, x in flat}
        why = WEAK[w["problem"]]
        if new and _key(new) not in taken and problems(kind, new, given) == ([], []):
            line.update(was=f"\"{line['text']}\" ({why})", text=new, note="", why="")      # its why was said about the old words
        elif not line["note"]:
            line["note"] = why


# ---------------------------------------------------------------- the routes
def _book(slug: Any) -> Path:
    name = str(slug or "").strip()
    try:
        pd = project_dir(name, "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not name or not pd.is_dir():
        raise PlanError("pick a project first")
    return pd


def _save(pd: Path, doc: dict[str, Any]) -> None:
    f = marketing.hooks_path(pd)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def _view(pd: Path) -> dict[str, Any]:
    doc = marketing.load_hooks(pd)
    return {"kinds": [{"id": k, "label": v[0], "use": v[4], "max_chars": v[3]} for k, v in KINDS.items()],
            "options": doc["options"], "chosen": doc["chosen"], "model": doc["model"]}


@route("GET", "/api/marketing_hooks")
def _get(r: Request) -> dict[str, Any]:
    m = kw.writer()
    why = "" if m["id"] else "Ollama has no model that can write" if m["running"] else "Ollama is not running: start it to write hooks"
    return {**_view(_book(r.q("project"))), "writer": m["id"], "reason": why}


@route("POST", "/api/marketing_hooks_write")
def _write(r: Request) -> Any:
    return clip_audio_routes._as_job(r, "marketing:hooks", write)


def write(r: Request) -> dict[str, Any]:
    pd = _book(r.body.get("project"))
    asked = r.body.get("kinds")
    kinds = [k for k in KINDS if not asked or (isinstance(asked, list) and k in asked)]
    if not kinds:
        raise PlanError("That is not a kind of line Studio writes")
    story, model, doc = facts(pd), kw._model(), marketing.load_hooks(pd)
    old = {k: [*(x["text"] for x in doc["options"].get(k, [])), *doc["chosen"].get(k, [])] for k in kinds}
    with engines.on_gpu(f"ollama:{model['id']}", 0 if kw._loaded(model["id"]) else model["gb"] + 2):
        options = _write_lines(model, story, kinds, old)
        _review(model, story, options)
    if not any(options.values()):
        raise PlanError(f"{model['id']} wrote nothing usable: the lines you had are kept. Try again")
    doc = marketing.load_hooks(pd)                           # a line may have been chosen while this ran
    doc["options"].update({k: v for k, v in options.items() if v})
    _save(pd, {**doc, "model": model["id"], "made": time.strftime("%Y-%m-%d %H:%M")})
    short = [KINDS[k][0] for k, v in options.items() if len(v) < OPTIONS]
    return {"status": "ok", **_view(pd), "model": model["id"], "short": short}


@route("POST", "/api/marketing_hooks_choose")
def _choose(r: Request) -> dict[str, Any]:
    pd, kind = _book(r.body.get("project")), str(r.body.get("kind") or "")
    text = " ".join(str(r.body.get("text") or "").split())
    if kind not in KINDS:
        raise PlanError("That is not a kind of line Studio writes")
    if not text or len(text) > MAX_TEXT:
        raise PlanError(f"A line has 1 to {MAX_TEXT} characters")
    doc = marketing.load_hooks(pd)
    old, rows = str(r.body.get("old") or ""), doc["chosen"].get(kind, [])
    if old in rows and r.body.get("on", True):               # edited: the new words keep the old ones' place
        rows = [text if t == old else t for t in rows if t != text]
    else:
        rows = [t for t in rows if t != text]
    if r.body.get("on", True) and text not in rows:
        rows = [*rows, text][-KINDS[kind][4]:]               # the newest pick takes the oldest one's place
    doc["chosen"][kind] = rows
    _save(pd, doc)
    return {"status": "ok", **_view(pd)}
