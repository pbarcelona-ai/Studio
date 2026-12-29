"""Quality assurance, level 3: does a picture show what the story asks for?

A local vision model (Ollama, on this computer) writes down what it sees, without being told what it should be: asked "is
this right?" it passes nearly everything, and told "a red kite" it calls the bird a kite. What it wrote is then compared
with the story, not with the step's own prompt:
  by rule   beard, glasses, hair, age, colours of clothes (story_traits.py, story_facts.py), people in an empty set
  by words  is "red bird sculpture" the story's "red paper kite"? Things have many names, so the model is asked this
            about the two texts, without the picture
What seems to be another thing or another place is looked at a second time, with both descriptions side by side and without
saying which of them is wanted (_second_look, _place_fits): of a folded red kite the first look said "paper airplane".

faults of one picture: [{"expected", "received", "level", "fix"}]. fix: a sentence for the painter, used by the redo.
None: it could not be looked at (no Ollama, no vision model): "not checked", never a pass.

Kept in <project>/picture_checks.json, so that a picture is looked at once:
  {"seen": {file: {"mark", "ask", "model", "saw"}}, "judged": {hash: answer}, "fixes": {file: {"text", "avoid", "first"}}}
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import gpu_line
import story_facts
import story_traits

from . import cast_check, item_edits, render_jobs
from .log import get_logger

log = get_logger("picture_qa")
FILE = "picture_checks.json"
Fault = dict[str, str]
_LOCK = threading.RLock()
WORDS_OFF = 0.5                         # more than half of the words of a line are others
_OFF = [0.0]
_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT, "maxItems": 5}


def _shape(**props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props)}


# ---------------------------------------------------------------- what is asked about the picture
_BLIND = "Write down what this picture shows. Say only what you can see, and do not guess at a story. Short answers. "
_FIGURE = _shape(who=_TEXT, age=_TEXT, face_visible={"type": "boolean"}, hair=_TEXT, facial_hair=_TEXT, glasses={"type": "boolean"}, clothes=_TEXTS, holding=_TEXT)
_FIGURES = ("figures: each person or animal: who (man, woman, boy, girl, or which animal), age (about how old), face_visible, hair (colour and length), facial_hair "
            "(\"none\", its colour and kind, or \"not visible\"), glasses, clothes (colour and garment), holding (what is in the hands, or \"nothing\"). ")
ASK: dict[str, tuple[str, dict[str, Any]]] = {
    "thing": (_BLIND + "what: the name of the one main thing, in 1 to 5 words. looks: its shape, parts and material in one short sentence. colours: its main colours. "
              "people: how many people are in the picture.", _shape(what=_TEXT, looks=_TEXT, colours=_TEXTS, people={"type": "integer"})),
    "person": (_BLIND + _FIGURES, _shape(figures={"type": "array", "items": _FIGURE, "maxItems": 3})),
    "place": (_BLIND + "place: what kind of place it is, in a few words. looks: what is in it, in one sentence. inside: true for a room. light: day, dusk or dawn, night, or "
              "lamps. people: how many people are in the picture (not statues or pictures of people).",
              _shape(place=_TEXT, looks=_TEXT, inside={"type": "boolean"}, light=_TEXT, people={"type": "integer"})),
    "shot": (_BLIND + _FIGURES + "things: the separate objects and animals that matter, at most 6, also small ones in the sky or in a hand: what (its name), looks (shape and "
             "material, a few words), colours, where. place: the place in a few words. light: day, dusk or dawn, night, or lamps.",
             _shape(figures={"type": "array", "items": _FIGURE, "maxItems": 5}, place=_TEXT, light=_TEXT,
                    things={"type": "array", "items": _shape(what=_TEXT, looks=_TEXT, colours=_TEXTS, where=_TEXT), "maxItems": 6})),
}


def _make_room(model: str) -> None:
    """The writer (KoboldCpp) or the painter (ComfyUI) fills the graphics card: the picture model would run at a tenth of
    its speed beside them. Both load again by themselves when they are asked for something."""
    try:
        from local_runners import koboldcpp
        from local_runners.gpu_lease import get_default_manager
        mgr = get_default_manager()
        names, _gb, _warning = mgr.ollama_ps()
        if model in names:
            return
        if names:
            mgr.evict_ollama(names)
        koboldcpp.stop()
        mgr.free_comfyui()
    except Exception as e:  # noqa: BLE001 - it is slower then, not wrong
        log.debug("no room was made for %s: %s", model, e)


def _chat(text: str, shape: dict[str, Any], image: str | list[str] = "", most: int = 900, timeout: float = 150.0, *, before: list[dict[str, Any]] | None = None, room: int = 8192,
          what: str = "Checking a picture") -> tuple[dict[str, Any], str] | None:
    """The model's answer in this shape and the model's name; None when none answers. image: one picture, or those of a clip.
    before: what was said earlier in this talk; room: tokens for all of it."""
    if os.environ.get("STUDIO_NO_VISION") or time.monotonic() < _OFF[0]:
        return None
    v = cast_check._vision()
    if v is None and cast_check._start_vision():
        v = cast_check._vision()
    if v is None:
        _OFF[0] = time.monotonic() + 60                 # not asked again for each of a hundred pictures
        return None
    base, model = v
    from . import local_vision_qa
    body: dict[str, Any] = {"model": model, "stream": False, "format": shape, "keep_alive": "2m", "options": {"temperature": 0.0, "num_predict": most, "num_ctx": room},
                            "messages": [*(before or []), {"role": "user", "content": text, **({"images": [image] if isinstance(image, str) else image} if image else {})}]}
    if "thinking" in local_vision_qa.capabilities(model, base):
        body["think"] = False
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with gpu_line.turn(what, kind="check", model=f"ollama:{model}", share=True):
            _make_room(model)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                got = json.loads(str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or ""))
    except (OSError, ValueError) as e:
        log.warning("the picture check got no answer from %s: %s", model, e)
        return None
    return (got, model) if isinstance(got, dict) else None


# ---------------------------------------------------------------- what is kept
def _load(pd: Path) -> dict[str, dict[str, Any]]:
    try:
        d = json.loads((Path(os.fspath(pd)) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {k: d[k] if isinstance(d, dict) and isinstance(d.get(k), dict) else {} for k in ("seen", "judged", "fixes")}


def _put(pd: Path, part: str, key: str, value: Any) -> None:
    with _LOCK:
        d = _load(pd)
        if value is None:
            d[part].pop(key, None)
        else:
            d[part][key] = value
        f = Path(os.fspath(pd)) / FILE
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)


def _hash(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def _rel(pd: Path, png: Path) -> str:
    return "/".join(Path(os.fspath(png)).parts[-2:])


def saw(pd: Path, png: Path, kind: str, look: bool = True) -> dict[str, Any] | None:
    """What the model sees in the picture. look=False: only what it saw before."""
    st, key, ask = png.stat(), _rel(pd, png), _hash(ASK[kind])
    mark = f"{st.st_size}-{st.st_mtime_ns}"
    old = _load(pd)["seen"].get(key) or {}
    if old.get("mark") == mark and old.get("ask") == ask:
        return old["saw"]
    if not look:
        return None
    render_jobs.check_cancelled()
    render_jobs.check_paused()
    text, shape = ASK[kind]
    try:
        image = cast_check._jpeg_b64(png, 1024)
    except (OSError, ValueError):
        return None
    got = _chat(text, shape, image)
    if got is None:
        return None
    _put(pd, "seen", key, {"mark": mark, "ask": ask, "model": got[1], "saw": got[0]})
    return got[0]


def _judge(pd: Path, text: str, shape: dict[str, Any], look: bool) -> dict[str, Any] | None:
    key = _hash(text, shape)
    old = _load(pd)["judged"].get(key)
    if old is not None or not look:
        return old
    got = _chat(text, shape, most=500)
    if got is None:
        return None
    _put(pd, "judged", key, got[0])
    return got[0]


def _at_picture(pd: Path, png: Path, text: str, shape: dict[str, Any], look: bool) -> dict[str, Any] | None:
    """A question about the picture itself, asked once for this file."""
    st = png.stat()
    key = _hash(text, shape, _rel(pd, png), st.st_size, st.st_mtime_ns)
    old = _load(pd)["judged"].get(key)
    if old is not None or not look:
        return old
    render_jobs.check_cancelled()
    render_jobs.check_paused()
    try:
        image = cast_check._jpeg_b64(png, 1024)
    except (OSError, ValueError):
        return None
    got = _chat(text, shape, image, most=300)
    if got is None:
        return None
    _put(pd, "judged", key, got[0])
    return got[0]


def _second_look(pd: Path, png: Path, want: str, seen: str, look: bool) -> str | None:
    """Which of the two is in the picture: "want", "seen", "both" (the other fits better, but an odd or simplified "want" is possible) or "neither"? The order changes from picture to picture, so that a
    liking for the first answer does not always help the same side."""
    turned = int(_hash(want, seen, png.name), 16) % 2 == 1
    a, b = (seen, want) if turned else (want, seen)
    got = _at_picture(pd, png, f"Two people describe the same thing in this picture.\nA: {a}\nB: {b}\nLook at its shape, parts and colours. Whose words fit better? why: what you see that "
                      "decides it, in one short sentence. answer: A, B or neither. other: \"possible\" when the words you did not choose could also be said of it, because it is an unusual, "
                      "folded, torn or simplified one, or the light changes its colour a little; \"impossible\" when it is another kind of thing (a living animal, a statue, a vehicle) "
                      "or has clearly other colours.", _shape(why=_TEXT, answer={"enum": ["A", "B", "neither"]}, other={"enum": ["possible", "impossible"]}), look)
    if got is None:
        return None
    if got.get("answer") not in ("A", "B"):
        return "neither"
    return "want" if (got["answer"] == "A") != turned else "both" if got.get("other") == "possible" else "seen"


def _place_fits(pd: Path, png: Path, name: str, text: str, look: bool, action: str = "") -> bool | None:
    """Can the picture show this place or a part of it? A shot often shows only a doorway or a corner, and the model is not
    sure of those: it is another place only when it says so twice, asked with and without what happens in the shot."""
    for a in dict.fromkeys(("", action)):
        fits = _place_asked(pd, png, name, text, look, a)
        if fits is None or fits:
            return fits
    return False


def _place_asked(pd: Path, png: Path, name: str, text: str, look: bool, action: str) -> bool | None:
    got = _at_picture(pd, png, f"A film has this place: {name}. {' '.join(text.split())[:500]}" + (f"\nThe shot: {' '.join(action.split())[:300]}" if action else "") + "\nA shot often shows only a small part of a place: a doorway, a corner, a wall or a table, close or "
                      "blurred, and a place may look different in details. why: what you see that decides it, in one short sentence. fits: \"no\" only when what is seen cannot belong "
                      "to that place, else \"yes\".", _shape(why=_TEXT, fits={"enum": ["yes", "no"]}), look)
    return None if got is None else got.get("fits") != "no"


# ---------------------------------------------------------------- what the story says
def _noun(name: str) -> str:
    words = re.findall(r"[a-z]+", re.sub(r"\(.*?\)", "", name.lower()))
    return words[-1] if words else ""


def told_of(pd: Path, name: str) -> str:
    """The sentences of the story, else of the script, that name this thing."""
    noun = _noun(name)
    if len(noun) < 3:
        return ""
    texts = [story_facts.source_text(pd)]
    try:
        from . import step_standards
        texts.append(" ".join(str(e.get("text") or "") for d in step_standards._screenplay(pd).values() for e in step_standards._elements(d)))
    except Exception as e:  # noqa: BLE001 - no script yet: the story alone
        log.debug("no script to read %s in: %s", name, e)
    for t in texts:
        got = [s.strip() for s in re.split(r"(?<=[.!?])[\"”]?\s+", " ".join(t.split())) if re.search(rf"(?i)\b{noun}s?\b", s)]
        if got:
            return " ".join(got[:3])[:600]
    return ""


# ---------------------------------------------------------------- comparing
def _fault(expected: str, received: str, fix: str = "", avoid: str = "", level: str = "error") -> Fault:
    return {"expected": expected, "received": received, "level": level, "fix": fix, "avoid": avoid}


_SAME_THING = ("Things have more than one name, and a picture may be a model, a toy or a drawing of the thing in any style. A thing that looks like the wanted one is the wanted one, "
               "also when it was given another name or is worn, torn, folded or simplified. It is another thing when its kind is different: an animal instead of an object, a car "
               "instead of a boat. A name can mean two things (a kite is a toy and a bird, a crane is a machine and a bird): the story says which is meant. ")


# a metal, and the colours it is seen as: a brass key was drawn again and again for being "golden"
_METAL = {"brass": {"gold", "golden", "yellow", "bronze"}, "copper": {"orange", "bronze", "brown", "rust", "red", "rose"}, "bronze": {"brown", "gold", "golden", "copper"},
          "gold": {"yellow", "golden", "brass"}, "silver": {"grey", "gray", "white", "metallic"}, "steel": {"grey", "gray", "silver", "metallic"},
          "iron": {"grey", "gray", "black", "metallic"}, "pewter": {"grey", "gray", "silver"}}


def _metal_seen(name: str, seen: str) -> bool:
    """The colour seen is the one the named metal has."""
    has = set(re.findall(r"[a-z]+", seen.lower()))
    return any(has & (_METAL[w] | {w}) for w in re.findall(r"[a-z]+", name.lower()) if w in _METAL)


def thing(pd: Path, png: Path, name: str, look: bool = True) -> list[Fault] | None:
    """A prop's picture (Step 10)."""
    s = saw(pd, png, "thing", look)
    if s is None:
        return None
    told = told_of(pd, name)
    got = f"{s.get('what')}: {s.get('looks')}"
    j = _judge(pd, f"A picture was made of a thing in a film. Compare two texts; you do not see the picture.\nWanted: {name}." + (f"\nThe story says: {told}" if told else "")
               + f"\nSomeone who does not know the story says the picture shows: {got} Colours: {', '.join(s.get('colours') or [])}.\n{_SAME_THING}"
               "\nwanted_is: what the wanted thing is, with its colour and material if they are given, in 3 to 15 words. same: yes, no or unsure. colour: \"right\", \"wrong\" (the story or "
               "the name gives a colour and the picture's main colour is another one) or \"not given\".",
               _shape(wanted_is=_TEXT, same={"enum": ["yes", "no", "unsure"]}, colour={"enum": ["right", "wrong", "not given"]}), look)
    if j is None:
        return None
    want, seen = str(j["wanted_is"]).strip(" ."), str(s.get("what") or "something else")
    same = j["same"]
    if same == "no":
        sure = _second_look(pd, png, want, seen, look)
        if sure is None:
            return None
        if sure == "seen":
            return [_fault(want, seen, f"It is {want}.", seen)]
        same = "unsure"
    out = []
    if same == "unsure":
        out.append(_fault(want, seen, level="note"))
    if j["colour"] == "wrong" and not _metal_seen(name, f"{got} {' '.join(s.get('colours') or [])}"):
        out.append(_fault(want, f"{seen} in {', '.join(s.get('colours') or [])}", f"Its colour is right only as in: {want}."))
    if int(s.get("people") or 0) > 0:
        out.append(_fault(f"only {want}", "a picture with a person in it", "Only the thing itself, with nobody in the picture.", "person, hands"))
    return out


_YOUNG, _GROWN = re.compile(r"(?i)\b(?:boy|girl|child|kid|toddler|baby|teen\w*)\b"), re.compile(r"(?i)\b(?:man|woman|adult|elderly|lady|gentleman)\b")
_HE, _SHE = re.compile(r"(?i)\b(?:man|boy|he|his|male|gentleman|father|grandfather)\b"), re.compile(r"(?i)\b(?:woman|girl|she|her|female|lady|mother|grandmother)\b")


def _kind(text: str) -> tuple[str, str]:
    """(young or grown, he or she), "" where the text does not say."""
    a = story_traits.age(text)
    grown = "grown" if _GROWN.search(text) or (a and a[0] >= 18) else "young" if _YOUNG.search(text) or (a and a[1] < 14) else ""
    he, she = bool(_HE.search(text)), bool(_SHE.search(text))
    return grown, "he" if he and not she else "she" if she and not he else ""


def _fits(fig: dict[str, Any], who: str) -> bool:
    a, b = _kind(f"{fig.get('who')}"), _kind(who)
    return all(not x or not y or x == y for x, y in zip(a, b))


_HOLDS = re.compile(r"(?i)\b(?:hold|carr|clutch|grip|grasp|hug)\w*")
_NEAR_HAIR = ({"black", "brown"}, {"grey", "gray", "white"}, {"blond", "blonde", "yellow"}, {"red", "orange", "brown"})     # the light decides which of them is seen


_NEAR = ({"green", "olive"}, {"blue", "navy", "teal", "turquoise"}, {"brown", "tan", "beige", "cream"}, {"yellow", "gold", "mustard"}, {"purple", "violet", "lavender"},
         {"red", "maroon", "burgundy"}, {"grey", "silver"}, {"white", "cream", "ivory"})     # two names for nearly one colour


def _is_animal(who: str) -> bool:
    return bool(re.search(rf"(?i)\b(?:{'|'.join(story_facts.ANIMALS)})s?\b", who))


def looks_of(fig: dict[str, Any], told: str, card: str, strict: bool) -> list[Fault]:
    """One figure against what the story says of the character (told), else the character's card."""
    want = {**story_traits.traits(card), **story_traits.traits(told)}
    clothes = {**story_facts.pairs(card), **story_facts.pairs(told)}
    who = "man" if _kind(f"{told} {card}") == ("grown", "he") else "woman" if _kind(f"{told} {card}") == ("grown", "she") else "character"
    out: list[Fault] = []
    if fig.get("face_visible"):
        seen_on_face = str(fig.get("facial_hair") or "").lower()
        for name in ("beard", "moustache"):
            if name in want and seen_on_face and not re.search(r"visible|unclear|unknown", seen_on_face) and not re.search("beard|goatee|stubble" if name == "beard" else "moustache|mustache|beard", seen_on_face):
                full = story_traits.in_words(name, want[name])
                out.append(_fault(f"a {full}", f"no {name}", f"The {who} has a full {full} on the face.", "clean-shaven"))
        if "beard" not in want and re.search(r"\bbeard", seen_on_face) and strict and (told or card):
            out.append(_fault("no beard (none in the story)", seen_on_face, "Clean-shaven, no beard.", "beard", "note"))
        if "glasses" in want and fig.get("glasses") is False:
            out.append(_fault("glasses", "no glasses", f"The {who} wears glasses."))
    hair, got = str(want.get("hair") or ""), cast_check._hair_colours(str(fig.get("hair") or ""))
    mine = cast_check._hair_colours(hair)
    if mine and got and not mine & got:
        out.append(_fault(f"{hair} hair", f"{fig['hair']} hair", f"The {who} has {hair} hair.", "", "error" if strict and not any(mine | got <= near for near in _NEAR_HAIR) else "note"))
    now = story_facts.pairs("; ".join(str(c) for c in fig.get("clothes") or []))
    for garment, colour in clothes.items():
        if garment in now and now[garment] != colour and garment not in ("hair", "eyes", "fur"):
            out.append(_fault(f"a {colour} {garment}", f"a {now[garment]} {garment}", f"The {garment} is {colour}.", "",
                              "error" if strict and not any({now[garment], colour} <= near for near in _NEAR) else "note"))
    return out


def person(pd: Path, png: Path, told: str, card: str, view: str, look: bool = True) -> list[Fault] | None:
    """One view of a character (Step 12)."""
    if _is_animal(card) and not _kind(card)[0]:
        return []                                       # what an animal looks like is the cast check's (cast_check.py)
    s = saw(pd, png, "person", look)
    if s is None:
        return None
    figs = [f for f in s.get("figures") or [] if isinstance(f, dict)]
    if not figs:
        return [_fault("the character", "nobody")]
    out = []
    if len(figs) > 1:
        out.append(_fault("one person", f"{len(figs)}: " + ", ".join(str(f.get("who")) for f in figs), "One person only."))
    fig = figs[0]
    if not _fits(fig, f"{told} {card}"):
        out.append(_fault(" ".join(card.split())[:80], str(fig.get("who")), f"It is {' '.join(card.split())[:80]}."))
    out += looks_of(fig, told, card, True)
    held = str(fig.get("holding") or "").strip().lower()
    if held and not re.match(r"(?:nothing|none|no|not|empty|n/a)\b", held):
        own = _noun(held) in card.lower() or bool(_HOLDS.search(card))      # the character's card says so: said in Step 09, not here
        out.append(_fault("empty hands", held, "Both hands are empty.", held, "note" if own else "error"))
    if view == "back" and fig.get("face_visible"):
        out.append(_fault("the back of the character", "the face", "Seen from behind, the face is not visible.", "face", "note"))
    return out


def place(pd: Path, png: Path, name: str, text: str, look: bool = True) -> list[Fault] | None:
    """A set's picture (Step 13)."""
    s = saw(pd, png, "place", look)
    if s is None:
        return None
    out = []
    if int(s.get("people") or 0) > 0:
        out.append(_fault("an empty place", f"{s['people']} people in it", "The place is empty: no people.", "people, person"))
    j = _judge(pd, f"A picture was made of a place in a film. Compare two texts; you do not see the picture.\nWanted: {name}. {' '.join(text.split())[:700]}"
               f"\nSomeone who does not know the film says the picture shows: {s.get('place')}. {s.get('looks')}\nsame: \"yes\" when it can be this place, also when details are missing or "
               "different; \"no\" when it is another kind of place (a kitchen instead of a street); else \"unsure\". wanted_is: the wanted place in 3 to 12 words.",
               _shape(wanted_is=_TEXT, same={"enum": ["yes", "no", "unsure"]}), look)
    if j is None:
        return None
    if j["same"] != "yes":
        fits = _place_fits(pd, png, name, text, look) if j["same"] == "no" else True
        if fits is None:
            return None
        out.append(_fault(str(j["wanted_is"]).strip(" ."), str(s.get("place")), f"The place is {j['wanted_is']}.", "", "note" if fits else "error"))
    return out


def _small_same(name: str, seen: str) -> bool:
    """The seen thing is the same kind of creature, small in the picture: too small to tell its material (the copper robin in a wide shot
    was "a small ceramic bird")."""
    from .cast_check import _BREEDS
    want, got = set(re.findall(r"[a-z]+", name.lower())), set(re.findall(r"[a-z]+", seen.lower()))
    want |= {sp for sp, breeds in _BREEDS.items() if want & breeds}
    return bool(got & {"small", "tiny", "little"} and want & got & set(_BREEDS))


def shot(pd: Path, png: Path, *, cast: list[dict[str, str]], props: list[str], place_name: str, place_text: str, heading: str, action: str, look: bool = True) -> list[Fault] | None:
    """A keyframe (Step 18): the looks of the cast, the props, the place, the light. How many people there are is the cast
    check's. cast: [{"name", "told", "card"}]; props: the film's props that this shot names."""
    s = saw(pd, png, "shot", look)
    if s is None:
        return None
    out: list[Fault] = []
    figs = [f for f in s.get("figures") or [] if isinstance(f, dict)]
    for c in cast:
        text = f"{c['told']} {c['card']}"
        mine = [f for f in figs if _fits(f, text)]
        others = [x for x in cast if x is not c and any(_fits(f, f"{x['told']} {x['card']}") for f in mine)]
        if len(mine) == 1 and not others:               # sure who it is
            out += [{**f, "expected": f"{c['name']} with {f['expected']}"} for f in looks_of(mine[0], c["told"], c["card"], False)]
    told = {p: told_of(pd, p) for p in props}
    saw_text = "; ".join([*(f"{t.get('what')} ({t.get('looks')}; {', '.join(t.get('colours') or [])}; {t.get('where')})" for t in s.get("things") or [] if isinstance(t, dict)),
                          *(f"{f.get('who')} holding {f.get('holding')}" for f in figs if not re.match(r"(?i)nothing|none|not", str(f.get("holding") or "nothing")))]) or "no things"
    j = _judge(pd, "A picture was made for a shot of a film. Compare two texts; you do not see the picture.\n"
               f"Wanted place: {place_name}. {' '.join(place_text.split())[:400]}\nWanted things: " + ("; ".join(f"{p} (the story says: {told[p] or 'nothing more'})" for p in props) or "none")
               + f"\nThe shot: {' '.join(action.split())[:400]}\nSomeone who does not know the film says the picture shows: the place: {s.get('place')}. Things: {saw_text}.\n{_SAME_THING}"
               "\nthings: one entry for each wanted thing, with its name. result: \"right\" when one of the seen things can be it; \"wrong\" when something of another kind was drawn where "
               "it should be (a bird in the sky instead of the toy kite), or when it is there in other colours than the story gives (many colours instead of one); \"not seen\" when nothing "
               "seen can be it: it may be outside the picture. seen: the seen thing, or \"\". wanted_is: the wanted thing with its colour and material, in 3 to 12 words. place: \"yes\" when "
               "the seen place can be the wanted one or a part of it, \"no\" when it is another kind of place, else \"unsure\".",
               _shape(things={"type": "array", "maxItems": max(1, len(props)), "items": _shape(name=_TEXT, wanted_is=_TEXT, seen=_TEXT, result={"enum": ["right", "wrong", "not seen"]})},
                      place={"enum": ["yes", "no", "unsure"]}), look)
    if j is None:
        return None
    for t in j["things"] if props else []:
        want = str(t.get("wanted_is") or t.get("name")).strip(" .")
        if t.get("result") == "wrong":
            seen = str(t.get("seen") or "something else")
            sure = _second_look(pd, png, want, seen, look)
            if sure is None:
                return None
            if sure != "want":
                out.append(_fault(want, seen, f"The {_noun(str(t.get('name'))) or 'thing'} is {want}.", str(t.get("seen") or ""), "error" if sure == "seen" and not _small_same(str(t.get("name")), seen) else "note"))
        elif t.get("result") == "not seen":
            out.append(_fault(want, "a picture without it", level="note"))
    fits = _place_fits(pd, png, place_name, place_text, look, action) if j["place"] == "no" else True
    if fits is None:
        return None
    if not fits:
        out.append(_fault(f"the place {place_name}", str(s.get("place")), f"The place is {place_name.lower()}."))
    light, head = str(s.get("light") or "").lower(), heading.upper()
    if ("NIGHT" in head and light.startswith("day")) or (re.search(r"\bDAY\b", head) and light.startswith("night")):
        out.append(_fault("night" if "NIGHT" in head else "day", light, level="note"))
    return out


def seen_of(pd: Path, png: Path) -> dict[str, Any] | None:
    """What is kept of the look at this file, to give back with put_seen when the file comes back unchanged."""
    return _load(pd)["seen"].get(_rel(pd, png))


def put_seen(pd: Path, png: Path, rec: dict[str, Any] | None) -> None:
    if rec:
        _put(pd, "seen", _rel(pd, png), rec)


# ---------------------------------------------------------------- the correction for the next try
def set_fix(pd: Path, png: Path, text: str, avoid: str, first: bool) -> None:
    """What the painter is told when this picture is made again (first: before its own prompt). Not for a prompt the user
    wrote: that one is only drawn again."""
    if text and not item_edits.of_picture(png).get("prompt"):
        _put(pd, "fixes", _rel(pd, png), {"text": text, "avoid": avoid, "first": first})


def clear_fixes(pd: Path) -> None:
    for k in _load(pd)["fixes"]:
        _put(pd, "fixes", k, None)


def fix_of(png: Path) -> dict[str, Any]:
    """The correction for the picture that is being made again; {} when there is none."""
    root = next((p for p in list(Path(os.fspath(png)).parents)[:7] if (p / FILE).is_file()), None)
    return _load(root)["fixes"].get(_rel(root, png)) or {} if root else {}


def with_fix(prompt: str, fix: dict[str, Any]) -> str:
    text = str(fix.get("text") or "")
    return prompt if not text else f"{text} {prompt}" if fix.get("first") else f"{prompt.rstrip()} {text}"


# ---------------------------------------------------------------- recorded lines (Step 16)
_HEAR: list[Any] = []


def _hear(wav: Path) -> str | None:
    """What Whisper hears in a recording, on this computer; None when it is not installed."""
    import tts_audit
    if os.environ.get("STUDIO_NO_VISION"):              # the tests
        return None
    if not _HEAR:
        _HEAR.append(tts_audit.whisper_word_transcriber())
    if _HEAR[0] is None:
        return None
    try:
        return str(_HEAR[0](Path(os.fspath(wav))).get("text") or "")
    except Exception as e:  # noqa: BLE001 - its model is not there: not checked
        log.warning("Whisper did not listen to %s: %s", wav.name, e)
        return None


def heard(pd: Path, wav: Path, look: bool = True) -> str | None:
    """The words Whisper hears in a recording, kept until the file changes; None: not listened to."""
    st, key = wav.stat(), _rel(pd, wav)
    mark = f"{st.st_size}-{st.st_mtime_ns}"
    old = _load(pd)["seen"].get(key) or {}
    if old.get("mark") == mark:
        return str(old["saw"])
    if not look:
        return None
    render_jobs.check_cancelled()
    render_jobs.check_paused()
    got = _hear(wav)
    if got is not None:
        _put(pd, "seen", key, {"mark": mark, "ask": "words", "model": "whisper", "saw": got})
    return got


def is_heard(words: str, whole: str) -> bool:
    """Is this line somewhere in what was heard in the whole film? Half of its words, close together, are enough."""
    import tts_audit
    said, got = tts_audit.normalize_words(re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", words)), tts_audit.normalize_words(whole)
    n = len(said)
    return n < 3 or any(sum(1 for w in set(said) if w in got[i:i + n + 2]) >= len(set(said)) / 2 for i in range(max(1, len(got))))


def line(pd: Path, wav: Path, words: str, look: bool = True) -> list[Fault] | None:
    """Are these the words of the script? Names and short lines are often written otherwise by Whisper, so only a line
    that is mostly something else counts."""
    import tts_audit
    got = heard(pd, wav, look)
    if got is None:
        return None
    said = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", words)                 # "(laughing)" is not spoken
    n, wrong = len(tts_audit.normalize_words(said)), tts_audit.word_error_rate(said, got)
    if n < 3 or wrong <= WORDS_OFF:
        return []
    return [_fault(f'"{" ".join(said.split())}"', f'"{got}"' if got else "no words")]
