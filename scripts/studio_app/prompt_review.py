"""Every step audit reviews each prompt the step has saved (<project>/steps/<NN>_<step>/prompts/*.txt, step_files.py).

The rules for a prompt that makes a picture (Steps 10 Props, 10 Cast, 11 Lookdev, 12 Sets and 18 Keyframes):

  1. One of each character. Several characters may share a picture, but each one is in it only once: no "two foxes"
     when the fox is one character, no "another Sam", no reflection or clone of a character, no character sheet,
     split screen or several views of a character in one picture.
  2. No movement. A picture is one still moment: no walking, running or turning, no "then" or "begins to", no camera
     move. (Step 19's video prompts describe motion and are not held to this.)
  3. Keyframes (Step 18) show the transition: the first keyframe of a scene is the exact moment the scene begins, carrying
     on from where the scene before ended (its place and the characters who are there), and the last keyframe of a scene
     is the moment it ends, with the characters who are there at its end. With the AI on, the AI also judges each
     scene-to-scene pair and suggests a rewrite.

review(pd, slug, step) returns the findings in the audit's issue format (early_prompt_audit._make_issue). The prompts are
not changed: each finding names the prompt file, quotes the words, and (with the AI) gives a suggested rewrite.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import step_layout

from . import step_files, step_numbers
from .audit_log import say

log = logging.getLogger("studio.prompt_review")

IMAGE_STEPS = (step_numbers.PROPS, step_numbers.CAST, step_numbers.TURNAROUNDS, step_numbers.SETS, step_numbers.KEYFRAMES)
_V = r"(?:s|es|ed|ing)?"
MOVEMENT = re.compile(r"\b(?:" + "|".join((
    r"walk" + _V, r"run(?:s|ning)?", r"ran", r"jump" + _V, r"leap(?:s|ed|ing|t)?", r"hop(?:s|ped|ping)?",
    r"fl(?:y|ies|ying|ew)", r"fall(?:s|ing)?", r"fell", r"climb" + _V, r"crawl" + _V, r"swim(?:s|ming)?", r"swam",
    r"dash" + _V, r"rush" + _V, r"hurr(?:y|ies|ied|ying)", r"chas(?:e|es|ed|ing)", r"spin(?:s|ning)?", r"spun",
    r"twirl" + _V, r"roll(?:ed|ing)", r"rolls\s+(?:across|down|over|away|off|into|toward|towards)",
    r"slid(?:e|es|ing)", r"tumbl(?:e|es|ed|ing)", r"sprint" + _V,
    r"approach" + _V, r"enter(?:s|ed|ing)", r"exit(?:s|ed|ing)", r"arriv(?:e|es|ed|ing)", r"leav(?:e|ing)",
    r"leaves\s+(?:the|a|his|her|their|through|for|behind)",
    r"mov(?:e|es|ed|ing)", r"movement", r"motion", r"turn(?:s|ed|ing)?\s+(?:around|away|toward|towards|to|back|left|right)",
    r"step(?:s|ped|ping)?\s+(?:forward|back|backward|into|out|toward|towards|onto|off)",
    r"begin(?:s|ning)?\s+to", r"began\s+to", r"start(?:s|ed|ing)?\s+to", r"then", r"after\s+that", r"followed\s+by",
    r"slowly", r"gradually", r"suddenly", r"as\s+(?:he|she|it|they)\s+\w+s",
    r"(?:camera\s+)?pan(?:s|ned|ning)\b(?!\s+(?:of|with|on|and))", r"pan\s+(?:left|right|across|over|up|down|to)",
    r"(?:camera\s+)?tilt(?:s|ing)\s+(?:up|down|toward|towards|to)", r"tilt\s+(?:up|down)",
    r"dolly\s+(?:in|out|shot|forward|back|zoom)", r"zoom" + _V, r"tracking\s+shot", r"push(?:es)?\s+in",
    r"pull(?:s)?\s+back", r"crane\s+shot", r"time[- ]lapse", r"sequence",
    # How animals and people move in a shot list (S001: "trots in and veers", "springs", "pounces", "lands").
    # Only the verb forms: "a shallow dip", "the land", "lower legs", "grass stalks" are not movement.
    r"trot(?:s|ting|ted)", r"veer(?:s|ing|ed)", r"quiver(?:s|ing|ed)", r"sway(?:s|ing|ed)", r"dip(?:s|ping|ped)",
    r"stir(?:s|ring|red)", r"swish(?:es|ing|ed)", r"springing", r"sprang",
    r"springs\s+(?:up|into|forward|at|from|toward|towards|after|with|off|out|away|clear|high|back)",
    r"snap(?:s|ping|ped)\s+(?:toward|towards|to|around|back|up|shut|at|round)", r"pounc(?:es|ing|ed)",
    r"launch(?:es|ing|ed)", r"land(?:s|ed)", r"paus(?:es|ing)", r"shak(?:es|ing)", r"lung(?:es|ing|ed)",
    r"dart(?:s|ing|ed)", r"scurr(?:ies|ying|ied)", r"scamper(?:s|ing|ed)", r"creep(?:s|ing)", r"crept",
    r"sneak(?:s|ing|ed)", r"stalking", r"prowl(?:s|ing|ed)", r"wander(?:s|ing|ed)", r"stroll(?:s|ing|ed)",
    r"strides", r"striding", r"strode", r"march(?:es|ing|ed)", r"gallop(?:s|ing|ed)", r"wad(?:es|ing|ed)",
    r"glid(?:es|ing|ed)", r"soar(?:s|ing|ed)", r"swoop(?:s|ing|ed)", r"div(?:es|ing)", r"drifting", r"drifted",
    r"flutter(?:s|ing|ed)", r"flap(?:s|ping|ped)", r"wag(?:s|ging|ged)", r"nod(?:s|ding|ded)", r"toss(?:es|ing|ed)",
    r"kick(?:s|ing|ed)", r"swinging", r"swung", r"bounc(?:es|ing|ed)", r"wobbl(?:es|ing|ed)", r"trembl(?:es|ing|ed)",
    r"twitch(?:es|ing|ed)", r"sniff(?:s|ing|ed)", r"lower(?:s|ing)", r"rub(?:s|bing|bed)", r"flick(?:s|ing|ed)",
    r"arc(?:s|ing|ed)\s+(?:left|right|toward|towards|around|over|across|up|down|back)", r"pop(?:s|ping|ped)\s+up",
    r"shuffl(?:es|ing|ed)", r"stumbl(?:es|ing|ed)", r"skid(?:s|ding|ded)",
)) + r")\b", re.IGNORECASE)
# A sentence about something that is not in the picture ("the grasshopper is visibly gone"): the model draws it.
GONE = re.compile(r"\b(?:is|are)\s+(?:\w+\s+)?(?:gone|absent|missing)\b|\bno\s+longer\s+(?:there|visible|in\s+(?:the\s+)?frame)\b"
                  r"|\bha(?:s|ve)\s+(?:\w+\s+)?(?:vanished|disappeared|left\s+the\s+frame)\b", re.IGNORECASE)
_ADVERBS = re.compile(r"\s*\b(?:slowly|gradually|suddenly|quickly)\b", re.IGNORECASE)
MANY_VIEWS = re.compile(r"\b(?:(?:character|turnaround|model|reference|expression)\s+sheet|multiple\s+(?:views|angles|poses|panels)"
                        r"|front\s+and\s+(?:side|back|profile)\s+views?|several\s+views|split[- ]screen"
                        r"|side[- ]by[- ]side\s+(?:views?|panels?|images?|pictures?|comparison|shots?)"
                        r"|collage|comic\s+panels|clones?|duplicates?|doppelg[aä]nger)\b",
                        re.IGNORECASE)
COUNT = r"(?:two|three|four|five|several|multiple|many|a\s+pair\s+of|a\s+group\s+of|twin)"   # not "both": "both Sam and Rex"
OTHER = (r"(?:another|a\s+second|the\s+other|a\s+copy\s+of|copies\s+of|a\s+clone\s+of|clones\s+of"
         r"|(?:a\s+|the\s+|his\s+|her\s+|its\s+)?(?:reflection|mirror\s+image)\s+of)")


def _read_json(p: Path) -> Any:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).is_file() else None
    except (OSError, ValueError):
        return None


def character_names(pd: Path, slug: str) -> list[str]:
    """The project's characters: the Step 11 dossiers and the continuity book's names."""
    names: set[str] = set()
    try:
        import character_tokens
        for e in character_tokens.list_characters(slug):
            n = str(e.get("name") or "") if isinstance(e, dict) else str(e or "")
            if n.strip():
                names.add(n.strip())
    except Exception as e:                       # the review must not fail on one unreadable dossier
        log.debug("character list of %s: %s", slug, e)
    try:
        import bookkit
        book = _read_json(bookkit.continuity_file(pd))
        for c in (book or {}).get("characters") or [] if isinstance(book, dict) else []:
            n = str(c.get("name") or "") if isinstance(c, dict) else ""
            if n.strip():
                names.add(n.strip())
    except Exception as e:
        log.debug("continuity book of %s: %s", slug, e)
    one: dict[str, str] = {}
    for n in sorted(names):                                  # "MOM" and "Mom" are one character
        n = re.sub(r"\s*\([^)]*\)", "", n).strip()           # "Max (shrinking to toy)" is Max
        if len(n) >= 2:
            one.setdefault(n.lower(), n)
    # "FOX" is the "RED FOX": a name that ends a longer name is the same character
    keep = [n for n in one.values() if not any(o != n.lower() and o.endswith(" " + n.lower()) for o in one)]
    return sorted(keep, key=lambda n: (-len(n), n.lower()))


def _short(name: str) -> str:
    """The word a prompt usually calls a character by: "RED FOX" -> "fox" (its last word)."""
    return name.split()[-1].lower() if name.split() else ""


def _named(name: str, low_text: str) -> bool:
    """Whether lower-case `low_text` names the character, by its name or the word it is called by ("the fox")."""
    return bool(re.search(rf"\b(?:{re.escape(name.lower())}|{re.escape(_short(name))})\b", low_text))


def _plural(word: str) -> str:
    w = word.lower()
    return w + "es" if w.endswith(("s", "x", "z", "ch", "sh")) else w + "s"


def duplicate_characters(text: str, names: list[str], *, views: bool = True) -> list[str]:
    """The words of the prompt that show one character more than once (`views`: also a sheet or several views)."""
    hits: list[str] = []
    low = " ".join(str(text or "").split())
    for name in names:
        n = re.escape(name.lower())
        p = re.escape(_plural(name))
        twice = rf"\b{n}\s*(?:,|and|&)\s*{n}\b(?!-)"
        if " " in name.strip():                              # "two foxes" is two of the RED FOX
            # "TOMMY, CAPTAIN TOMMY" are two characters; "Tommy and Tommy" is one twice
            s, first = re.escape(_short(name)), re.escape(name.lower()[:-len(_short(name))])
            twice += rf"|(?<!{first})\b{s}\s*(?:,|and|&)\s*{s}\b(?!-)"
            n = f"(?:{n}|{s})"
            p = f"(?:{p}|{re.escape(_plural(_short(name)))})"
        # (?!-): "several fox-lengths away" is a distance, not foxes
        for rx in (rf"\b{COUNT}\s+(?:\w+\s+)?(?:{n}|{p})\b(?!-)", rf"\b{OTHER}\s+(?:\w+\s+)?{n}\b(?!-)",
                   twice):
            hits += [m.group(0) for m in re.finditer(rx, low, re.IGNORECASE)]
    if views:
        hits += [m.group(0) for m in MANY_VIEWS.finditer(low)]
    seen: set[str] = set()
    return [h for h in hits if not (h.lower() in seen or seen.add(h.lower()))]


STILL = re.compile(r"(?:" + "|".join((                   # wording that describes a still scene, not movement
    r"sliding\s+(?:\w+\s+){0,2}(?:door|doors|glass|panel|window|lid)",
    r"running\s+(?:along|across|down|up|the\s+length|the\s+width|water|lights?|shoes)",
    r"(?:light|daylight|sunlight|moonlight|lamplight|glow|rays?|beams?|shadows?|haze|mist)\s+(?:\w+\s+){0,2}"
    r"(?:enters|enter|entering|falls|falling|fall|moves|leaving|leaves|spills|runs|running)",
    r"(?:fading|fades|darkening|darkens|shading|tapering|tapers|softening)\s+gradually",
    r"gradually\s+(?:toward|towards|into|to|fading|darker|lighter|darkening|brightening)",
    r"leaving\s+(?:the\s+)?(?:\w+\s+){0,4}(?:in\s+(?:shadow|darkness|silhouette)|subtle|dark|soft)",
    r"motion\s+blur", r"(?:frozen|caught|captured|paused|stopped)\s+(?:\w+\s+){0,2}mid[- ]?\w+",
    # a medium and a garment state, not movement: the claymation header ("stop-motion miniature film still") and
    # "sleeves rolled to mid-forearm" made fix_prompt delete the style line and a character (a claymation film)
    r"stop[- ]motion", r"(?:sleeves?|cuffs?|hems?|collars?|trousers|pants|jeans|chinos|socks?|shirt)\s+(?:\w+\s+)?rolled",
    r"rolled[- ](?:up|down|back)\s+(?:\w+\s+){0,2}(?:sleeves?|cuffs?|hems?|collars?|trousers|pants|jeans|chinos|socks?)",
    r"(?:speed|motion|action|impact)\s+lines?", r"jumping\s+(?:legs?|spiders?|jacks?)",
    r"\b(?:the|a|this|that)\s+chase\b", r"chase\s+(?:line|scene|sequence|path)",
    r"(?:fill|light|bounce|sun|sunlight|glow|reflection)\s+(?:\w+\s+)?bounc(?:es|ing)", r"flying\s+(?:stalks?|seeds?|dust|sparks?|"
    r"debris|petals?|leaves|grass|hair|fur|spray|snow|ash)",
    # one pose of a still ("The fox, caught trotting in from screen right"): what still_text writes
    r"caught\s+\w+ing\b(?:\s+(?:up|down|in|out|toward|towards|to|at|back|around|round|shut|off|away|into))?",
    # things that lie along something ("the lip runs across the upper third", "the path runs to the gate")
    r"\b(?:lip|edge|line|road|path|fence|wall|river|stream|trail|ridge|shelf|shelves|border|horizon|seam|crack|stripe|"
    r"track|rail|beam|cable|wire|hedge|row|scar|vein|crease|fold)s?\s+(?:\w+\s+)?(?:runs?|running|falls?)\b",
    r"falls?\s+(?:into|in|across|on|onto|over)\s+(?:[\w-]+\s+){0,3}(?:shadow|shade|darkness|mid-?tones?|silhouette|"
    r"light|halftone|crosshatch\w*)",
    # how hair or cloth hangs ("falls neatly over shoulders": Studio's own hair sentence on the turnaround prompts)
    r"falls?\s+(?:\w+ly\s+)?(?:over|to|past|around|down|below|across|onto|on)\s+(?:(?:the|her|his|their|its|one|both)\s+)?"
    r"(?:shoulders?|back|neck|nape|ears?|eyes?|face|forehead|brows?|chin|jaw|collar|chest|waist|knees?|ankles?)\b",
)) + r")", re.IGNORECASE)


def _moves(text: str) -> list[re.Match[str]]:
    still = [m.span() for m in STILL.finditer(text)]
    return [m for m in MOVEMENT.finditer(text) if not any(a <= m.start() < b for a, b in still)]


def movement_words(text: str) -> list[str]:
    """The words that describe movement or a sequence of moments (not light, layout or a frozen mid-action pose)."""
    seen: set[str] = set()
    out = []
    for m in _moves(str(text or "")):
        w = m.group(0)
        if w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    return out


# ------------------------------------------------------------------------------------------- one still moment
_SENTENCES = re.compile(r"(?<=[.!?])\s+")
_LATER = re.compile(r"(?:\s*[,;:]\s*|\s+)(?:and\s+)?(?:then|before|until|after\s+that|followed\s+by)\b.*$", re.IGNORECASE)
_CLAUSES = re.compile(r"\s*;\s*|\s*(?<!\d):(?!\d)\s*|,\s+and\s+", re.IGNORECASE)   # "16:9" is no clause break
_SUBORDINATE = re.compile(r"\s+(?:as|while|whereupon|where)\s+", re.IGNORECASE)
_PRONOUN = re.compile(r"^(?:it|he|she|they|its\s+\w+|his\s+\w+|her\s+\w+|their\s+\w+)$", re.IGNORECASE)
_DANGLING = re.compile(r"(?:\s*,)?\s*\b(?:and|or|to|then|with)\s*$|\s*,\s*$", re.IGNORECASE)
_NOT_POSE = re.compile(r"^(?:then|slowly|gradually|suddenly|sequence|time[- ]lapse|movement|motion|camera|pan|tilt|dolly|"
                       r"zoom|tracking|push|pull|crane|begin|began|start)", re.IGNORECASE)


def _gerund(verb: str) -> str:
    """'trots' -> 'trotting', 'pounces' -> 'pouncing', 'lowers' -> 'lowering'; '' when the word is not a present verb."""
    v = verb.lower()
    if v.endswith("ing"):
        return v
    if len(v) < 3 or not v.endswith("s") or v.endswith(("ss", "us", "is")):    # "as", "us", "this" are no verbs
        return ""
    if v.endswith("ies"):
        base = v[:-3] + "y"
    elif v.endswith("es") and v[:-2].endswith(("s", "x", "z", "ch", "sh")):
        base = v[:-2]
    else:
        base = v[:-1]
    if base.endswith("e") and not base.endswith(("ee", "ye", "oe")):
        return base[:-1] + "ing"
    vowels = "aeiou"
    if (len(base) <= 4 and len(base) >= 3 and base[-1] not in vowels + "wxy" and base[-2] in vowels
            and base[-3] not in vowels):
        return base + base[-1] + "ing"                 # trot -> trotting, dip -> dipping, stir -> stirring
    return base + "ing"


def _who(subject: str, names: list[str]) -> str:
    """Whose pose a clause is: the character it names, else the owner of a part ("the fox's head" -> fox), else its
    last word."""
    low = subject.lower()
    for n in names:
        if re.search(rf"\b(?:{re.escape(n.lower())}|{re.escape(_short(n))})\b", low):
            return n.lower()
    m = re.search(r"(\w+)['’]s\b", low)
    if m:
        return m.group(1)
    words = re.findall(r"[a-z]+", low)
    return words[-1] if words else ""


# a still clause that gives its subject a body position: "Rex lies on the rug", "Sam and Dot are seated in the rows"
_HELD = re.compile(r"(?i)\b(?:(?:is|are|remains?|stays?|sits?|lies?)\s+(?:still\s+)?(?:seated|standing|kneeling|lying|sitting|"
                   r"crouched|crouching|perched|curled(?:\s+up)?|sprawled|slumped|hunched|huddled|propped|tucked|nestled)|"
                   r"lies|lie|sits|sit|stands|stand|kneels|kneel|crouches|crouch|perches|perch|rests|rest|curls|sprawls|"
                   r"leans|lean|lounges|squats|slumps|reclines|hunches|huddles|cowers|nestles|lay|"
                   r"seated|kneeling|crouched|crouching|perched|sprawled|slumped|huddled)\b")


def _subjects(subject: str, names: list[str]) -> list[str]:
    """Every character a subject names ("Sam, Rex and Max" is three), lower case; [] when it names none."""
    low = subject.lower()
    return [n.lower() for n in names if re.search(rf"\b(?:{re.escape(n.lower())}|{re.escape(_short(n))})\b", low)]


def _held(clause: str, names: list[str], posed: set[str]) -> str:
    """A still clause: as it is, or '' when it poses a character that already has its pose in this picture (the dog
    "lies on the rug" in the blocking and was "caught leaping up" in the action: two dogs were drawn). Its
    characters are posed from here on."""
    m = _HELD.search(clause)
    if not m:
        return clause
    subject = clause[:m.start()].strip(" ,")
    if not subject or len(subject.split()) > 10:
        return clause
    who = _subjects(subject, names)
    if not who:
        return clause
    if all(w in posed for w in who):
        return ""
    posed.update(who)
    return clause


def _pose(clause: str, names: list[str], posed: set[str]) -> str:
    """A clause that moves, as one held pose: "The red fox trots in from screen right" -> "The red fox, caught
    trotting in from screen right". '' when it cannot be (a camera move, "then", no subject) or the character already
    has its pose in this picture (a second pose would draw it twice)."""
    moves = _moves(clause)
    if not moves:
        return clause
    m = moves[0]
    if re.match(r"(?i)as\s", m.group(0)):              # "a tilt of her head as she delivers her line": the moment
        ger = _gerund(m.group(0).split()[-1])          # held -> "a tilt of her head, delivering her line"
        head = clause[:m.start()].rstrip(" ,")
        tail = clause[m.end():].strip()
        return f"{head}, {ger} {tail}".strip() if ger and head else head
    verb, _, particle = m.group(0).partition(" ")
    if verb.lower().endswith("ing"):                    # "a ripple of moving grass", "snagged on it and quivering"
        cut = _DANGLING.sub("", (clause[:m.start()].rstrip() + " " + clause[m.end():].lstrip()).strip())
        cut = re.sub(r"\s{2,}", " ", cut).strip(" ,")
        # "in a tumbling, shrieking cloud" -> "in a shrieking cloud", not "in a , shrieking cloud"
        cut = re.sub(r"(?i)\b(a|an|the)\s*,\s*", r"\1 ", cut)
        cut = re.sub(r"\s+([,.;])", r"\1", cut)
        return _pose(cut, names, posed) if cut and len(cut.split()) > 1 else ""
    subject = clause[:m.start()].strip(" ,")
    if _NOT_POSE.match(verb) or not subject or len(subject.split()) > 12 or re.search(r"\bcamera\b", subject, re.I):
        return ""
    ger = _gerund(verb)
    if not ger:
        return ""
    if _PRONOUN.match(subject):                         # "It shakes out its coat": the one already posed, again
        if posed:
            return ""
        who = subject.lower()
    else:
        who = _who(subject, names)
    if who and who in posed:
        return ""
    posed.add(who)
    posed.update(_subjects(subject, names))             # "Sam, Rex and Max lean left": all three are posed
    rest = clause[m.end():].strip()
    more = _moves(rest)
    if more:                                            # "trots in and veers to rub": the first stage only
        rest = _DANGLING.sub("", rest[:more[0].start()].strip(" ,"))
        # the next stage's own article or joining word stays behind it: "into frame right, the [camera pans]" made
        # "As Rex, caught leaping into frame right, the."
        while True:
            cut = re.sub(r"(?i)[\s,;]*\b(?:the|a|an|and|then|while|as|his|her|its|their|so)\s*$", "", rest)
            if cut == rest:
                break
            rest = cut.strip(" ,")
    return " ".join(x for x in (f"{subject}, caught {ger}", particle, rest) if x).strip()


def still_text(text: str, names: list[str] | None = None, *, posed: set[str] | None = None,
               absent: list[str] | None = None) -> str:
    """`text` as one still moment, for a picture prompt:
    - later stages go ("…, then it pounces", "before…", "until…");
    - a clause that moves becomes one held pose ("The fox, caught trotting in from screen right"), one per character
      (`posed` carries that across the parts of one prompt), and a clause that cannot be a pose goes;
    - a sentence about something that is not there ("the grasshopper is gone") goes, and so does one that names a
      character in `absent` (in the story, not in this shot);
    - "slowly", "suddenly", ... go.
    Sentences that are already still are kept word for word."""
    names = list(names or [])
    posed = posed if posed is not None else set()
    gone = [a for a in (absent or []) if a.strip()]
    out: list[str] = []
    for sent in _SENTENCES.split(str(text or "").strip()):
        s = sent.strip()
        if not s:
            continue
        if GONE.search(s) or any(re.search(rf"\b{re.escape(a.lower())}\b", s.lower()) for a in gone):
            continue
        if not _moves(s):
            if posed is not None and names and _HELD.search(s):
                parts = [c for c in (_held(c.strip(), names, posed) for c in re.split(r"\s*;\s*", s.rstrip(".!?")))
                         if c]
                if parts:
                    out.append("; ".join(parts) + (s[-1] if s[-1] in ".!?" else "."))
                continue
            out.append(s)
            continue
        end = s[-1] if s[-1] in ".!?" else "."
        body = _LATER.sub("", s.rstrip(".!?")).strip()
        body = _ADVERBS.sub("", body).strip()
        kept: list[str] = []
        for clause in (c.strip() for c in _CLAUSES.split(body)):
            parts = _SUBORDINATE.split(clause, maxsplit=1)
            if len(parts) > 1 and _moves(parts[1]):     # "… receding as the fox moves away": that is later
                clause = _DANGLING.sub("", parts[0].strip())
            if not clause:
                continue
            pose = _pose(clause, names, posed)          # still as it is, one held pose, or '' (a second moment)
            if pose:
                kept.append(pose)
        if kept:
            line = ", ".join(kept)
            out.append(line[0].upper() + line[1:] + end)
    return " ".join(out)


def _issue(**kw) -> dict[str, Any]:
    from .early_prompt_audit import _make_issue
    return _make_issue(**kw)


def _prompt_files(pd: Path, slug: str, step: int) -> list[tuple[str, str]]:
    """(file name, text) of every prompt the step has saved; the step's older saved prompts are written out first."""
    try:
        step_files.fill_in(pd, slug, step)
    except Exception as e:
        log.debug("fill_in %s step %s: %s", slug, step, e)
    folder = step_files.folder(pd, step, "prompts")
    out = []
    for f in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        try:
            out.append((f.name, f.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
    return out


# ------------------------------------------------------------------------------------------ Step 18: scene transitions

def _scenes(pd: Path) -> list[dict[str, Any]]:
    d = _read_json(step_layout.project_path(pd) / "shots" / "shotlist.json")
    return [s for s in (d.get("scenes") or []) if isinstance(s, dict)] if isinstance(d, dict) else []


def _shot_ids(sc: dict[str, Any]) -> list[str]:
    sid = str(sc.get("id") or sc.get("scene") or "")
    out = []
    for i, sh in enumerate(sc.get("shots") or [], start=1):
        if isinstance(sh, dict):
            out.append(f"{sid}-{int(sh.get('n') or i):02d}")
    return out


def _scene_people(pd: Path, sid: str, names: list[str], *, at_end: bool) -> list[str]:
    """The characters named in the scene's first (or last) action and dialogue lines of the screenplay."""
    doc = _read_json(step_layout.project_path(pd) / "screenplay" / f"scene-{sid}.json")
    els = [e for e in (doc or {}).get("elements") or [] if isinstance(e, dict)] if isinstance(doc, dict) else []
    els = els[-3:] if at_end else els[:3]
    text = " ".join(str(e.get("text") or "") + " " + str(e.get("character") or "") for e in els).lower()
    return [n for n in names if _named(n, text)]


def _place_words(heading: str) -> list[str]:
    h = re.sub(r"^\s*(?:INT|EXT|INT/EXT|I/E)\.?\s*", "", str(heading or ""), flags=re.IGNORECASE)
    h = re.split(r"\s+-\s+", h)[0]
    return [w for w in re.findall(r"[A-Za-z']{4,}", h)]


def transition_findings(pd: Path, slug: str, prompts: dict[str, tuple[str, str]], names: list[str], *,
                        use_llm: bool) -> list[dict[str, Any]]:
    """Each scene's first keyframe shows the moment the scene begins (its place, who is there), carrying on from the
    scene before; its last keyframe shows the moment it ends (who is there at the end)."""
    out: list[dict[str, Any]] = []
    scenes = _scenes(pd)
    prev_last: tuple[str, str, str] | None = None             # (scene, shot, prompt) of the scene before
    for sc in scenes:
        sid = str(sc.get("id") or sc.get("scene") or "")
        shots = [s for s in _shot_ids(sc) if s in prompts]
        if not sid or not shots:
            continue
        first, last = shots[0], shots[-1]
        fname, ftxt = prompts[first]
        low = ftxt.lower()
        place = _place_words(sc.get("heading") or "")
        if place and not any(w.lower() in low for w in place):
            out.append(_issue(target="Step 18 Keyframes", field=fname, severity="major", scene_id=sid,
                              issue=f"{first} opens scene {sid} but does not show where it begins "
                                    f"({sc.get('heading')}): the first keyframe is the moment the scene starts",
                              current_text=ftxt, highlight=""))
        for who, shot, (fn, txt), end in ((_scene_people(pd, sid, names, at_end=False), first, prompts[first], False),
                                          (_scene_people(pd, sid, names, at_end=True), last, prompts[last], True)):
            missing = [n for n in who if not _named(n, txt.lower())]
            if missing:
                out.append(_issue(target="Step 18 Keyframes", field=fn, severity="minor", scene_id=sid,
                                  issue=f"{shot} is the {'last' if end else 'first'} keyframe of scene {sid}: "
                                        f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} there at its "
                                        f"{'end' if end else 'start'} in the screenplay but not in the prompt",
                                  current_text=txt))
        if use_llm and prev_last is not None:
            say(f"AI check of the transition {prev_last[0]} -> {sid}…")
            out += _ai_transition(prev_last, (sid, first, ftxt), fname)
        prev_last = (sid, last, prompts[last][1])
    return out


def _ai_transition(before: tuple[str, str, str], after: tuple[str, str, str], fname: str) -> list[dict[str, Any]]:
    from .early_prompt_audit import _call_ai_json
    ask = (
        "Two storyboard keyframe prompts of a film, each one still picture. The first is the last moment of scene "
        f"{before[0]} (shot {before[1]}), the second the first moment of scene {after[0]} (shot {after[1]}).\n\n"
        f"LAST OF {before[0]}: {before[2]}\n\nFIRST OF {after[0]}: {after[2]}\n\n"
        "Does the second describe the exact moment the new scene begins, as one still picture that carries on from the "
        "first (characters who are in both keep their look, nothing jumps), with every character shown only once and "
        'no movement? Reply with JSON only: {"ok": true|false, "issue": "what is wrong, one sentence", '
        '"rewrite": "the second prompt rewritten as that exact still moment"}')
    try:
        res, _model = _call_ai_json(ask, use_llm=True, timeout=40.0)
    except Exception as e:
        log.debug("AI transition check: %s", e)
        return []
    if not isinstance(res, dict) or res.get("ok", True) is True or not str(res.get("issue") or "").strip():
        return []
    opts = [{"label": "Use this rewrite", "summary": "AI suggestion", "replacement_text": str(res.get("rewrite") or "")}] \
        if str(res.get("rewrite") or "").strip() else None
    return [_issue(target="Step 18 Keyframes", field=fname, severity="major", scene_id=after[0],
                   issue=f"{after[1]} (scene {before[0]} -> {after[0]}): {str(res['issue']).strip()}",
                   current_text=after[2], options=opts, ambiguous=bool(opts))]


# ------------------------------------------------------------------------------------------------------ the review

def problems(text: str, names: list[str], step: int = step_numbers.KEYFRAMES) -> list[tuple[str, str]]:
    """(what is wrong, the words that show it) of one picture prompt; [] when it is one still moment with each
    character once. A Step 12 turnaround is a sheet of views of one character on purpose: its views are not counted."""
    out: list[tuple[str, str]] = []
    dup = duplicate_characters(text, names, views=step != step_numbers.TURNAROUNDS)
    if dup:
        out.append(("a character is in this picture more than once (" + "; ".join(f'"{d}"' for d in dup)
                    + "). Each character may appear only once", dup[0]))
    mv = movement_words(text)
    if mv:
        out.append(("describes movement (" + ", ".join(f'"{m}"' for m in mv)
                    + "). A picture prompt describes one still moment", mv[0]))
    gone = [m.group(0) for m in GONE.finditer(text)]
    if gone:
        out.append((f'names something that is not in the picture ("{gone[0]}"): the model draws what a prompt names',
                    gone[0]))
    return out


def outsiders(text: str, names: list[str], shot_characters: list[str]) -> list[str]:
    """The project's characters a keyframe prompt names that are not in the shot (#5: S004-07's prompt named "Max the
    security officer" with no Max in the shot, and the model drew a policeman with no reference to follow). Names
    are compared by who they are ("CAPTAIN TOMMY" is TOMMY)."""
    from character_identity import canonical_character_key as key
    inside = {key(c) for c in shot_characters or [] if str(c).strip()}
    low = str(text or "").lower()
    out = []
    for n in names:
        k = key(n)
        if k and k not in inside and re.search(rf"\b{re.escape(n.lower())}\b", low) and n not in out:
            if not any(re.search(rf"\b{re.escape(n.lower())}\b", str(c).lower()) for c in shot_characters or []):
                out.append(n)
    return out


def drop_outsiders(text: str, gone: list[str]) -> str:
    """The prompt without the sentences that name a character who is not in the shot. The first sentence (the look,
    shot size and frame) stays, with the name taken out of it."""
    if not gone:
        return text
    pat = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted(gone, key=len, reverse=True)) + r")\b", re.IGNORECASE)
    parts = _SENTENCES.split(str(text or ""))
    keep = [parts[0]] + [p for p in parts[1:] if not pat.search(p)] if parts else []
    if keep and pat.search(keep[0]):
        keep[0] = re.sub(r"\s*(?:,|\band\b)?\s*" + pat.pattern + r"(?:'s)?", "", keep[0], flags=re.IGNORECASE).strip()
    return " ".join(x for x in keep if x.strip())


def fix_prompt(text: str, names: list[str], step: int = step_numbers.KEYFRAMES) -> str:
    """The prompt rewritten so `problems` finds nothing: one still moment (each moving clause one held pose, later
    stages gone), each character once, nothing named that is not there. Still sentences stay word for word."""
    fixed = still_text(text, names)
    for d in duplicate_characters(fixed, names, views=step != step_numbers.TURNAROUNDS):
        words = d.split()
        if re.match(rf"^{COUNT}\b", d, re.IGNORECASE):          # "two Sams" -> "Sam", "two foxes" -> "fox"
            one = words[-1]
            one = one[:-2] if re.search(r"(?:s|x|z|ch|sh)es$", one, re.IGNORECASE) else re.sub(r"s$", "", one)
            fixed = fixed.replace(d, one, 1)
        elif len(words) >= 2 and re.match(r"^(\w+)\s*(?:,|and|&)\s*\1$", d, re.IGNORECASE):   # "Rex, Rex"
            fixed = fixed.replace(d, words[0].rstrip(","), 1)
    for _ in range(3):
        left = problems(fixed, names, step)
        if not left:
            break
        words = [w.lower() for _, w in left]
        parts = _SENTENCES.split(fixed)
        # The last resort drops the sentences still showing a problem, but never the look (the first sentence: style,
        # shot size, lens, frame) or the cast ("Characters: …"): without them a claymation film's keyframes came out
        # photoreal with both men in one outfit. A sentence is kept when it is one of those.
        fixed = " ".join(x for i, x in enumerate(parts)
                         if x.strip() and (i == 0 or _KEEP_SENTENCE.match(x) or not any(w in x.lower() for w in words)))
    return fixed.strip()


_KEEP_SENTENCE = re.compile(r"^\s*(?:Characters?|Cast|Style|Look|Set|Lighting)\s*:", re.IGNORECASE)


def _ai_still_check(item: tuple[str, str], names: list[str]) -> dict[str, Any] | None:
    """The AI's look at a keyframe prompt the word checks passed: one moment, each character once?"""
    from .early_prompt_audit import _call_ai_json
    fname, text = item
    ask = (
        "A storyboard keyframe prompt for an image model. A keyframe is ONE still picture: one instant, every character "
        "in it exactly once (" + ", ".join(names[:12]) + " are characters). Does the prompt describe more than one "
        "instant (a character in two places, two stages of an action), the same character twice, or something that "
        "is not in the picture?\n\nPROMPT: " + text + "\n\n"
        'Reply with JSON only: {"ok": true|false, "issue": "what is wrong, one sentence", '
        '"rewrite": "the prompt rewritten as one still instant, every character once, keeping everything else"}')
    try:
        res, _model = _call_ai_json(ask, use_llm=True, timeout=40.0)
    except Exception as e:
        log.debug("AI still check of %s: %s", fname, e)
        return None
    if not isinstance(res, dict) or res.get("ok", True) is True or not str(res.get("issue") or "").strip():
        return None
    rewrite = str(res.get("rewrite") or "").strip()
    if rewrite and problems(rewrite, names):
        rewrite = fix_prompt(rewrite, names)
    return {"issue": str(res["issue"]).strip(), "rewrite": rewrite}


def _finding(label: str, fname: str, text: str, found: list[tuple[str, str]], fixed: str, *,
             summary: str = "Rewritten as one still moment with each character once; the rest is kept word for word",
             ) -> dict[str, Any]:
    m = re.match(r"^(S\d+)-\d+\b", fname)
    opts = ([{"label": "Fix this prompt", "summary": summary, "replacement_text": fixed}]
            if fixed and fixed != text.strip() else None)
    return _issue(target=label, field=fname, severity="major", scene_id=m.group(1) if m else "",
                  issue=f"{fname[:-4]}: " + "; ".join(p for p, _ in found) + ".",
                  current_text=text, highlight=found[0][1] if found else "",
                  ambiguous=bool(opts), options=opts)


def review(pd: Path, slug: str, step: int, *, use_llm: bool = False) -> dict[str, Any]:
    """Review every saved prompt of `step`. Returns {"step", "prompts", "issues"}; a step without picture prompts only
    reports how many prompts it has. Each picture-prompt finding carries its fix ("Fix this prompt": `fix_prompt`, or
    the AI's rewrite) for the audit's decision panel and Fix all (`apply_fix`)."""
    step = step_files.check_step(step)
    if step == step_numbers.KEYFRAMES:
        from . import keyframe_store
        keyframe_store.sync_files(pd)               # the text files say what Render uses
    files = _prompt_files(pd, slug, step)
    issues: list[dict[str, Any]] = []
    if step in IMAGE_STEPS and files:
        names = character_names(pd, slug)
        label = f"Step {step:02d} {step_numbers.STEPS[step - 1][3]}"
        clean: list[tuple[str, str]] = []
        for k, (fname, text) in enumerate(files, start=1):
            say(f"Prompt {k}/{len(files)}: {fname[:-4]}")
            found = problems(text, names, step)
            if found:
                issues.append(_finding(label, fname, text, found, fix_prompt(text, names, step)))
            else:
                clean.append((fname, text))
        if use_llm and step == step_numbers.KEYFRAMES and clean:
            from concurrent.futures import ThreadPoolExecutor

            from .audit_log import map_in_run
            say(f"AI check of {len(clean)} keyframe prompt(s) the word checks passed…")
            with ThreadPoolExecutor(max_workers=3) as pool:
                answers = map_in_run(pool, lambda it: _ai_still_check(it, names), clean)
            for (fname, text), ans in zip(clean, answers, strict=True):
                if ans:
                    issues.append(_finding(label, fname, text, [(ans["issue"].rstrip("."), "")], ans["rewrite"],
                                           summary="AI rewrite"))
        if step == step_numbers.KEYFRAMES:
            by_shot = {}
            for fname, text in files:
                m = re.match(r"^(S\d+-\d+)\b", fname)
                if m:
                    by_shot[m.group(1)] = (fname, text)
            say("Checking each scene's first and last keyframe (the scene transitions)…")
            issues += transition_findings(pd, slug, by_shot, names, use_llm=use_llm)
    return {"step": step, "prompts": len(files), "issues": issues}


# --------------------------------------------------------------------------------------------------- applying a fix

def shot_of(file_name: str) -> str:
    """'S001-04 - keyframe, WS ….txt' -> 'S001-04' ('' for a file that is not a shot's)."""
    m = re.match(r"^(S\d+-\d+)\b", str(file_name or ""))
    return m.group(1) if m else ""


def apply_fix(pd: Path, step: int, file_name: str, text: str) -> str:
    """Write a fixed prompt (one you chose in the audit, or Fix all) where the step keeps it. Step 18: the shot's
    prompt in keyframes_v2.json and its text file, marked as yours so no rebuild replaces it; Step 10: the prop's
    prompt too; other steps: the prompt file. Returns where it went. Never touches the Step 14 shot list."""
    step = step_files.check_step(step)
    text = str(text or "").strip()
    if not text:
        raise ValueError("the fixed prompt is empty")
    folder = step_files.folder(pd, step, "prompts")
    name = Path(str(file_name or "")).name
    if not name.lower().endswith(".txt") or name != str(file_name):
        raise ValueError(f"not a prompt file: {file_name!r}")
    if step == step_numbers.KEYFRAMES and shot_of(name):
        from . import keyframe_store
        sid = shot_of(name)
        meta = keyframe_store.load(pd)
        if sid in {str(x) for x in (meta.get("locked") or [])}:
            raise ValueError(f"keyframe {sid} is locked: unlock it first")
        keyframe_store.set_prompt(pd, meta, sid, text)
        keyframe_store.save(pd, meta, [sid])
        return f"Step 18 prompt of {sid}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    if step == step_numbers.PROPS:
        data = _read_json(step_layout.project_path(pd) / "props_backdrops.json")
        items = data.get("items") if isinstance(data, dict) else None
        item_name = name[:-4].split(" - ", 1)[0].strip().lower()
        for it in items if isinstance(items, list) else []:
            if isinstance(it, dict) and step_files.file_stem(it.get("name")).lower() == item_name:
                it["prompt"] = text
                (step_layout.project_path(pd) / "props_backdrops.json").write_text(
                    json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
                break
    return f"{folder.name}/{name}"


def fix_all(pd: Path, slug: str, step: int, *, scene: str = "") -> dict[str, Any]:
    """Apply the fix of every picture prompt of the step (of one scene, for Step 18) that has one, skipping locked
    keyframes; then review again. Returns {"fixed": [file names], "skipped": [..], "left": [issues still open]}."""
    step = step_files.check_step(step)
    rep = review(pd, slug, step, use_llm=False)
    fixed, skipped = [], []
    for it in rep["issues"]:
        fname = str(it.get("field") or "")
        opts = it.get("options") or []
        if not opts or (scene and not fname.upper().startswith(scene.upper() + "-")):
            continue
        try:
            apply_fix(pd, step, fname, str(opts[0].get("replacement_text") or ""))
            fixed.append(fname)
            say(f"Fixed {fname[:-4]}")
        except (OSError, ValueError) as e:
            skipped.append(f"{fname[:-4]}: {e}")
    after = review(pd, slug, step, use_llm=False)
    left = [i for i in after["issues"] if not scene or str(i.get("field") or "").upper().startswith(scene.upper() + "-")]
    return {"fixed": fixed, "skipped": skipped, "left": left}
