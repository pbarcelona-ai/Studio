"""One record per character, set and prop: a fixed id, the names the script uses for it, and the few fields a picture
needs. The look text every later step sends to the picture and video models (the entry's "token") is built from those
fields only, so it can no longer carry a sound ("A motor whir"), a moment of action ("Snow sprays from her boots"), a
story note ("Serves as the story's agent of change") or a "no hat" that draws a hat.

Fields
  character  kind (person / animal / machine / creature), who ("a man in his mid fifties", "a small white fox"),
             build, hair (fur or feathers for an animal), face, outfit, features
  location   place, layout, fixtures, surfaces, palette
  prop       what, colour, material, size, features

The local language model fills the fields from the script (one call per kind); without it, the fields come from the
entry's own text and the plain defaults of continuity_book. A field may say only what a camera sees.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

KINDS = ("person", "animal", "machine", "creature", "toy")
CHAR_FIELDS = ("kind", "who", "build", "hair", "face", "outfit", "features", "moves", "limbs")
LOC_FIELDS = ("place", "layout", "fixtures", "surfaces", "palette")
PROP_FIELDS = ("what", "colour", "material", "size", "features")
# what each kind of character must have before a picture is made of it
REQUIRED = {
    "person": ("who", "build", "hair", "face", "outfit"),
    "animal": ("who", "build", "hair", "face"),
    "machine": ("who", "build", "face", "moves", "limbs"),
    "creature": ("who", "build", "face", "moves", "limbs"),
    "toy": ("who", "build", "face"),
}
# a toy that comes alive is a toy, not a person: an action figure filed as "person" was drawn as a grown man in
# fatigues, with skin and groomed hair (a film's Max the action figure)
_TOY = re.compile(r"(?i)\b(?:toys?|dolls?|puppets?|plush(?:ie)?|figurines?|action\s+figures?|teddy(?:\s+bear)?|"
                  r"stuffed\s+(?:animal|toy|bear)|rag[- ]dolls?|rag[- ]bodied|marionettes?|tin\s+soldiers?|toy\s+soldiers?)\b")


def is_toy(rec_or_text: Any) -> bool:
    """A record (or a "who" text) that is a toy: "a soldier action figure", "a rag doll", "a teddy bear"."""
    who = rec_or_text.get("who") if isinstance(rec_or_text, dict) else rec_or_text
    return bool(_TOY.search(str(who or "")))


def toy_kind(rec: dict) -> dict:
    """The record with kind "toy" when its "who" is a toy but it was filed as a person or creature (the writer, or a
    record made before there was a toy kind)."""
    if isinstance(rec, dict) and rec.get("kind") in ("person", "creature", None, "") and is_toy(rec):
        return {**rec, "kind": "toy"}
    return rec
LOC_REQUIRED = ("place", "layout", "surfaces")
PROP_REQUIRED = ("what", "colour")

_MACHINE = re.compile(r"(?i)\b(?:robot|android|droid|automaton|machine|mech|cyborg|drone|bot)\b")
_ANIMAL = re.compile(
    r"(?i)\b(?:fox|dog|puppy|cat|kitten|bird|crow|raven|owl|hawk|eagle|gull|sparrow|robin|pigeon|duck|goose|swan|"
    r"bear|wolf|horse|pony|rabbit|hare|deer|stag|mouse|rat|panther|tiger|lion|leopard|cheetah|elephant|monkey|ape|"
    r"squirrel|badger|otter|hedgehog|frog|toad|turtle|tortoise|snake|lizard|fish|whale|dolphin|shark|cow|pig|sheep|"
    r"goat|chicken|hen|rooster|butterfly|bee|spider|dragonfly|moth|beetle|seal|penguin|bat|raccoon|beaver|moose|"
    r"camel|giraffe|zebra|kangaroo|koala|lamb|calf|foal|cub|fawn)\b")
_CREATURE = re.compile(r"(?i)\b(?:dragon|ghost|spirit|monster|troll|goblin|fairy|elf|giant|alien|creature|beast|golem|"
                       r"phantom|wraith|demon|angel|unicorn|griffin|phoenix|mermaid|yeti)\b")
# a camera sees none of these
_SOUND = re.compile(r"(?i)\b(?:whirr?(?:s|ed|ing)?|groan(?:s|ed|ing)?|clicks?|clicking|hum(?:s|med|ming)?|creak\w*|"
                    r"buzz\w*|beeps?|beeping|rattl\w*|clank\w*|hiss\w*|ticking|roar\w*|sounds?|noises?|caws?|squeal\w*|"
                    r"whine[sd]?|whining|thuds?|crunch\w*|clatter\w*|chirp\w*|echo\w*|voice|says|speaks|whispers?)\b")
_NEGATION = re.compile(r"(?i)\b(?:no|not|never|without|none|nothing)\b")
_STORY = re.compile(r"(?i)\b(?:serves?\s+as|story|arc|motivat\w*|wants?|needs?|fears?|hopes?|believes?|role|protagonist|"
                    r"antagonist|agent\s+of|represents?|symboli[sz]\w*|backstory|personality|feels?|remembers?|functions?|"
                    r"catalyst|guide|(?:non-)?speaking|silent|mute|posture|neutral)\b")
_ACTION = re.compile(r"(?i)\b(?:sprays?|kneels?|kneeling|runs?|running|walks?|walking|stands?|standing|sits?|sitting|"
                     r"turns?|looks?|reaches?|steps?\s+(?:in|into|out|forward|back|onto|off|toward|towards|up|down)|"
                     r"enters?|leaves?|appears?|fades?|leads?\s+(?:the|her|him|them|us|it)|scans?|strikes?|"
                     r"lifts?|drops?|falls?|grabs?|holds?|holding|carrying|carries|clutch\w*|pulls?|pushes?|"
                     r"crouch\w*|lunges?|flies|flutters?|"
                     r"drifts?|shakes?|trembles?|nods?|smiles?|frowns?|stares?|catch(?:es)?|swells?|sparks?|"
                     r"flickers?|ignites?|shudders?|hammers?\s+(?:at|on|against|down)|claws?\s+at|"
                     r"rakes?\s+(?:across|over|through)|gesture|moment|suddenly|then|working|drifting|"
                     r"braced?|meets?|dimming|already|glances?|blinks?)\b")


# ---------------------------------------------------------------------------------------------------- ids and names
def bare_name(name: str) -> str:
    """The name without a framing note or a leading article: "THE GIRL (hand only)" -> "girl"."""
    n = re.sub(r"\s*\([^)]*\)", "", str(name or "")).strip()
    return re.sub(r"(?i)^(?:the|a|an)\s+", "", n).strip().lower()


_GROUP_CUE_RE = re.compile(r"\s*(?:,|&|/|\band\b|\+)\s*", re.I)
_ALL_CUE_RE = re.compile(r"(?i)^(?:all|both|everyone|everybody|together|all together|chorus|the others|others)$")
_TITLE_ONLY_RE = re.compile(r"(?i)^(?:mr|mrs|ms|miss|dr|sir|lady|lord|mister|missus)\.?$")


def cue_names(cue: str) -> list[str]:
    """The characters a dialogue cue names. "ANNA, BEN, CARL" (a line said together) is three speakers, not a character
    of that name (Step 09 asked the writer for a record under the whole cue, which no reply can give, and stopped; a
    character who speaks only in such a line got no record). "ALL" or "BOTH" names nobody new. A note in brackets goes ("MOM (O.S.)").
    "MR. AND MRS. SMITH" stays one cue: a title alone is not a name."""
    c = re.sub(r"\s*\([^)]*\)", "", str(cue or "")).strip()
    if not c or _ALL_CUE_RE.match(c):
        return []
    parts = [x.strip() for x in _GROUP_CUE_RE.split(c) if x and x.strip()]
    if len(parts) < 2 or any(_TITLE_ONLY_RE.match(x) or len(x) < 2 for x in parts):
        return [c]
    return [x for x in parts if not _ALL_CUE_RE.match(x)]


def make_id(prefix: str, name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", bare_name(name)).strip("_") or "item"
    rid, i = f"{prefix}_{base}", 2
    while rid in taken:
        rid, i = f"{prefix}_{base}_{i}", i + 1
    taken.add(rid)
    return rid


def names_of(entry: dict) -> list[str]:
    """Every name an entry answers to: its own and its aliases, each without framing notes."""
    out = [str(entry.get("name") or "")] + [str(a) for a in (entry.get("aliases") or [])]
    return [n for n in out if n.strip()]


def find(entries: list[dict], name: str) -> dict | None:
    """The entry a shot's name means: an exact name or alias first, then the one entry holding all the name's words
    ("ROBOT" -> "The Garden Robot"), never a guess between two."""
    want = bare_name(name)
    if not want:
        return None
    for e in entries:
        if any(bare_name(n) == want for n in names_of(e)) or str(e.get("id") or "") == name:
            return e
    words = set(re.findall(r"[a-z0-9']+", want))
    hits = [e for e in entries
            if any(words and words <= set(re.findall(r"[a-z0-9']+", bare_name(n))) for n in names_of(e))]
    if len(hits) == 1:
        return hits[0]
    if hits:
        return None
    # a role title of a cast member ("CAPTAIN TOMMY", "SECURITY OFFICER KIBBLE"): the cast check took these for no one
    # and reported 57 of a film's shots as "an empty shot has 1 boy in it"
    import character_identity
    by_name = {str(n): e for e in entries for n in names_of(e) if str(n or "").strip()}
    hit = character_identity.resolve_cast_name(str(name), list(by_name))
    return by_name.get(hit) if hit and hit in by_name else None


# ---------------------------------------------------------------------------------------------------- field hygiene
# for a set or a prop: what moves or acts in the scene goes, a still fixture stays ("a shelf holds jars", "stone
# steps", "the corridor leads to the vault"); and no one is in a set
_SET_ACTION = re.compile(r"(?i)\b(?:sprays?|kneels?|runs?\s+(?:across|through|to|toward|from)|running|walks?|walking|"
                         r"enters?|appears?|fades?|strikes?|grabs?|lunges?|flutters?|trembles?|catch(?:es)?|swells?|"
                         r"ignites?|shudders?|suddenly|then|moment|gesture|claws?\s+at|hammers?\s+(?:at|on|against)|"
                         r"rakes?\s+(?:across|over)|looks?\s+(?:at|up|down|out)|another)\b")
_PEOPLE = re.compile(r"(?i)\b(?:he|she|they|him|her|his|their|man|woman|girl|boy|child|person|people|figure|someone|"
                     r"crowd)\b")


# what someone does with their body is not how they look ("wiping her hands", "chasing his tail" were saved as looks)
_GESTURE = re.compile(r"(?i)\b(?:press|rest|wip|chas|hold|rais|wav|lift|lower|grip|clutch|turn|nod|shak|tilt|cross|plac|put|"
                      r"point|wag|push|pull|rub|scratch|stretch|clap|tap|reach|open|clos|blink|adjust|straighten)"
                      r"(?:s|es|ing|ting|ping|ging|bing)?\s+(?:his|her|its|their)\s+(?:\w+\s+)?(?:hands?|arms?|fingers?|paws?|tail|head|"
                      r"legs?|feet|foot|eyes|shoulders?|chest|chin|palms?|fists?|ears?|wings?|mouth)\b")


def clean_field(text: Any, kind: str = "character") -> str:
    """Only what a camera sees: clauses holding a sound, a negation, a story note or an action go (for a set or prop:
    a moving thing or a person goes; a fixture stays)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip(".;, ")
    if not t:
        return ""
    keep = []
    for clause in re.split(r"\s*[;.]\s+|\s*,\s+(?=(?:no|not|never|without)\b)", t):
        c = clause.strip(" ,;.")
        if not c or _SOUND.search(c) or _NEGATION.search(c) or _STORY.search(c):
            continue
        if kind == "character":
            c = ", ".join(x for x in re.split(r",\s*", c) if not _GESTURE.search(x))
            if not c or _ACTION.search(c):
                continue
        if kind != "character" and (_SET_ACTION.search(c) or _PEOPLE.search(c)):
            continue
        keep.append(c)
    out = ", ".join(keep)
    while out.count("(") != out.count(")"):            # a bracket cut in half ("STORM (")
        out = re.sub(r"\s*\([^)]*$", "", out) if out.count("(") > out.count(")") else out.replace(")", "", 1)
    return out.strip(" ,;.")


def kind_of(name: str, text: str = "") -> str:
    probe = f"{name} {str(text or '')[:200]}"
    if _TOY.search(probe):
        return "toy"
    if _MACHINE.search(probe):
        return "machine"
    if _ANIMAL.search(str(name or "")) or (not re.search(r"(?i)\b(?:man|woman|girl|boy|child|person|kid)\b", probe)
                                           and _ANIMAL.search(probe)):
        return "animal"
    if _CREATURE.search(probe):
        return "creature"
    return "person"


def missing(rec: dict, kind: str = "character") -> list[str]:
    if kind == "location":
        need = LOC_REQUIRED
    elif kind == "prop":
        need = PROP_REQUIRED
    else:
        need = REQUIRED.get(str(rec.get("kind") or "person"), REQUIRED["person"])
    return [f for f in need if not str(rec.get(f) or "").strip()]


def with_colours(who: str, name: str) -> str:
    """"a small fox" for The White Fox -> "a small white fox": the name's colour goes before the noun."""
    cols = [c for c in _colour_words(name) if c not in str(who or "").lower()]
    if not cols or not who:
        return who
    noun = next((w for w in reversed(re.findall(r"[A-Za-z]+", who)) if _ANIMAL.search(w) or _MACHINE.search(w)
                 or _CREATURE.search(w)), (re.findall(r"[A-Za-z]+", who) or [""])[-1])
    return re.sub(rf"\b{re.escape(noun)}\b(?!.*\b{re.escape(noun)}\b)", f"{' '.join(cols)} {noun}", who, count=1)


def _colour_words(name: str) -> list[str]:
    cols = {"white", "black", "red", "grey", "gray", "silver", "golden", "gold", "brown", "blue", "green", "orange",
            "yellow", "pink", "purple", "spotted", "striped", "tawny", "ginger", "amber", "copper", "rusty", "rusted"}
    return [w for w in re.findall(r"[a-z]+", str(name or "").lower()) if w in cols]


# ---------------------------------------------------------------------------------------------------- text from fields
def _lc(t: str) -> str:
    """"Short brown hair" -> "short brown hair" inside a list; a name or an acronym ("SNOWY", "Jack's") keeps its case."""
    return t[0].lower() + t[1:] if len(t) > 1 and t[0].isupper() and t[1].islower() and not re.match(r"[A-Z][a-z]+'s\b", t) else t


def compile_token(rec: dict, kind: str = "character") -> str:
    """The look text the picture models get, built from the fields alone, always in the same order."""
    if kind == "character":
        rec = toy_kind(rec)

    def f(k: str) -> str:
        return _lc(str(rec.get(k) or "").strip().strip(".,; "))

    if kind == "location":
        return "; ".join(x for x in (f("place"), f("layout"), f("fixtures"), f("surfaces"), f("palette")) if x)
    if kind == "prop":
        bits = [f("what")]
        for k in ("colour", "material", "size", "features"):
            if f(k) and f(k).lower() not in bits[0].lower():
                bits.append(f(k))
        return ", ".join(x for x in bits if x)
    k = f("kind") or "person"
    parts = [f("who"), f("build")]
    if k in ("person", "animal", "creature", "toy") and f("hair"):
        hair = _of_hair(f("hair")) if k == "person" else f("hair")
        if k == "person" and not re.search(r"(?i)\b(?:hair|bald|shaved|ponytail|braids?|curls|bun|cut|afro|"
                                           r"dreadlocks|mohawk|wig|hood|hat|cap)\b", hair):
            hair = f"{hair} hair"                       # "short, grey, thinning" said what, not of what
        parts.append(hair)
    face = f("face")
    if face and k in ("machine", "creature") and not re.search(r"(?i)\b(?:head|face)\b", face):
        # "a single dim amber optical lens" with no place: the turnaround put the lens on the chest and gave the head
        # two eyes (robot 2-minute film, 2026-12-10). The face field is the head's.
        face = f"a head with {face}"
    parts.append(face)
    if k in ("machine", "creature") and f("moves"):
        parts.append(f("moves"))      # never left to the model: "a small rusted robot" got tank treads (robot short)
    if k in ("machine", "creature") and f("limbs"):
        parts.append(f"exactly {_and(f('limbs'))}")   # "tine-arms" drew 3 arms and 3 or 4 legs (robot short keyframes)
    if f("outfit"):
        parts.append(f"wearing {f('outfit')}" if k in ("person", "toy") and not f("outfit").lower().startswith("wearing")
                     else f("outfit"))
    parts.append(f("features"))
    out: list[str] = []
    said: set[str] = set()
    for item in ", ".join(x for x in parts if x).split(", "):      # "solid red collar" as an outfit and again as a feature
        same = re.sub(r"^wearing\s+", "", item.strip().lower())
        if same not in said or "(" in item or ")" in item:
            out.append(item)
        said.add(same)
    return ", ".join(out)


def _of_hair(hair: str) -> str:
    """"silver, twisted into a bun" -> "silver hair, twisted into a bun": the colour alone said not of what, for the picture model and for the check."""
    first, comma, rest = hair.partition(",")
    if comma and re.search(r"(?i)\b(?:bun|ponytail|braids?|knot|plait|topknot)\b", rest) and not re.search(r"(?i)\bhair(?:ed)?\b", hair) \
            and not re.search(r"(?i)\b(?:bun|ponytail|braids?|knot|plait|topknot|bald|shaved|wig|curls|afro|dreadlocks)\b", first):
        return f"{first} hair,{rest}"
    return hair


def short_identity(rec: dict) -> str:
    """Who someone is in a few words, for the lock of every clip: the same words in every shot."""
    rec = toy_kind(rec)

    def f(k: str) -> str:
        return _lc(str(rec.get(k) or "").strip().strip(".,; "))
    k = f("kind") or "person"
    if k == "person":
        return ", ".join(x for x in (f("who"), _of_hair(f("hair")), f"wearing {f('outfit')}" if f("outfit") else "") if x)
    if k == "animal":
        return ", ".join(x for x in (f("who"), f("hair"), "the same colour in every frame") if x)
    if k == "toy":
        return ", ".join(x for x in (f("who"), f("build"), f"wearing {f('outfit')}" if f("outfit") else "") if x)
    return ", ".join(x for x in (f("who"), f("build"), f("face"), f("moves"),
                                 f"exactly {_and(f('limbs'))}" if f("limbs") else "") if x)


_NUM = {"no": 0, "zero": 0, "one": 1, "a single": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "eight": 8}
_LIMB = re.compile(r"(?i)\b(no|zero|one|a single|single|two|three|four|five|six|eight|\d)\s+(?:[\w-]+\s+){0,2}?"
                   r"(arms?|legs?|wings?|tentacles?)\b")


def limb_counts(text: str) -> dict[str, int]:
    """{"arms": 2, "legs": 2} from "two arms, two legs" (only the parts it names)."""
    out: dict[str, int] = {}
    for m in _LIMB.finditer(str(text or "")):
        n = _NUM.get(m.group(1).lower(), int(m.group(1)) if m.group(1).isdigit() else -1)
        part = m.group(2).lower().rstrip("s") + "s"
        if n >= 0 and part not in out:
            out[part] = n
    return out


def _and(text: str) -> str:
    """"two arms, two legs" -> "two arms and two legs" (a list the model reads as one count)."""
    return re.sub(r",\s*([^,]+)$", r" and \1", text) if "," in text and " and " not in text else text


def limb_text(text: str) -> str:
    c = limb_counts(text)
    words = {0: "no", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 8: "eight"}
    return ", ".join(f"{words.get(n, str(n))} {p if n != 1 else p[:-1]}" for p, n in c.items())


def design_hold(rec: dict) -> str:
    """For a designed character (a machine or a creature): keep the start picture's design in every frame. A robot
    that moved drifted into the video model's stock robot (binocular eyes, a box body, treads) within the clip."""
    k = str(rec.get("kind") or "")
    if k not in ("machine", "creature"):
        return ""
    limbs = _lc(str(rec.get("moves") or "").strip().strip(".,; ")) or "limbs"
    face = _lc(str(rec.get("face") or "").strip().strip(".,; "))
    if face and re.search(r"(?i)\b(?:one|single|a)\b", face) and re.search(r"(?i)\b(?:lens|sensor|eye|disc|light)\b", face):
        # "eyes" said of a one-lens robot: Wan drew it a pair of binocular eyes mid-clip (robot 2-minute film S001-02)
        face = re.sub(r"(?i)^a head with\s+", "", face)
        return (f"keeping exactly the head with only {face} (never two eyes), the body and {limbs} it has in the "
                f"start picture, in every frame")
    if face:
        head = re.sub(r"(?i)^a head with\s+", "", face)
        return f"keeping exactly the head with {head}, the body and {limbs} it has in the start picture, in every frame"
    return f"keeping exactly the head, body and {limbs} it has in the start picture, in every frame"


# ---------------------------------------------------------------------------------------------------- fallback fields
def _clauses(text: str) -> list[str]:
    t = re.sub(r"\(([^()]*)\)", r", \1,", str(text or ""))
    t = re.sub(r"(?i)\bapprox\.", "about", t)
    return [c.strip(" ,;.") for c in re.split(r"[,;.]\s+|\.\s*$", t) if c.strip(" ,;.")]


_GARMENT = re.compile(r"(?i)\b(?:coat|overcoat|jacket|parka|sweater|jumper|cardigan|hoodie|sweatshirt|shirt|t-shirt|"
                      r"blouse|top|tunic|dress|gown|robe|uniform|suit|overalls|fatigues|dungarees|vest|waistcoat|cloak|cape|"
                      r"poncho|trousers|jeans|skirt|shorts|boots|shoes|sneakers|scarf|hat|cap|gloves|mittens|apron)\b")
_BODY = re.compile(r"(?i)\b(?:coat|overcoat|jacket|parka|sweater|jumper|cardigan|hoodie|sweatshirt|shirt|t-shirt|"
                   r"blouse|top|tunic|dress|gown|robe|uniform|suit|overalls|fatigues|dungarees|vest|waistcoat|cloak|cape|"
                   r"poncho|turtleneck|smock|apron)\b")
_BUILD = re.compile(r"(?i)\b(?:build|tall|stocky|slim|thin|lean|heavy|broad|slight|wiry|small|large|tiny|huge|height|"
                    r"body|torso|frame|base|chassis)\b")
_FACE = re.compile(r"(?i)\b(?:face|beard|moustache|lens|sensor|eyes?|muzzle|snout|beak|freckles|scar|jaw|nose|lips)\b")


def _usable(clause: str, names: list[str]) -> str:
    """A script fragment fit for a field: short, clean, and not about anyone by name ("THE GIRL", "GIRL's scarf")."""
    c = clean_field(clause)
    if not c or len(c.split()) > 12 or re.search(r"\b[A-Z]{3,}\b|'s\b", c) or \
            re.match(r"(?i)(?:before|after|behind|beside|it|its|he|she|they|his|her|their)\b", c):
        return ""
    if any(n and re.search(rf"(?i)\b{re.escape(n)}\b", c) for n in names):
        return ""
    return c


_WHO = re.compile(r"(?i)\b(an?\s+(?:[a-z0-9][\w.-]*\s+){0,3}?(?:man|woman|boy|girl|child|kid|teenager|teen|person|"
                  r"lady|gentleman|grandfather|grandmother|toddler))\b")
_HAIR_PHRASE = re.compile(r"(?i)\b((?:[a-z][\w-]*\s+){0,3}(?:hair|ponytail|braids?|curls|bun|buzz\s+cut|crew\s+cut|"
                          r"afro|dreadlocks|mohawk))\b")
_FUR_PHRASE = re.compile(r"(?i)\b((?:[a-z][\w-]*\s+){0,3}(?:fur|feathers|plumage|coat|scales|hide|mane|pelt))\b")
_WEARS = re.compile(r"(?i)\b(?:in|wears?|wearing|dressed\s+in)\s+((?:an?\s+)?[^.;]*?\b(?:coat|overcoat|jacket|parka|"
                    r"sweater|jumper|cardigan|hoodie|sweatshirt|shirt|t-shirt|blouse|top|tunic|dress|gown|robe|uniform|"
                    r"suit|overalls|fatigues|dungarees|vest|waistcoat|cloak|cape|poncho|trousers|jeans|skirt|shorts|turtleneck)\b"
                    r"[^.;]*)")
_SIZE_PHRASE = re.compile(r"(?i)\b((?:child-sized|[\d.]+\s*(?:feet|foot|ft)\s+tall|~?\d'\d+\"?\s*tall|"
                          r"waist-high\s+to\s+an\s+adult|(?:tall|short|stocky|slim|thin|lean|heavy|broad|slight|wiry|"
                          r"petite|burly|lanky)(?:\s+build)?))\b")


# a feature is a mark on the body (a scar, glasses, a notched ear), never a trait ("the meticulous one")
_FEATURE = re.compile(r"(?i)\b(?:scar\w*|tattoo\w*|glasses|spectacles|freckles|mole|birthmark|beard|moustache|"
                      r"mustache|stubble|earring\w*|piercing\w*|ears?|tail|chest|paws?|nose|snout|muzzle|beak|"
                      r"wings?|horns?|antlers?|eyes?|lens|sensor|antenna\w*|wheels?|treads?|arms?|hands?|legs?|"
                      r"plates?|bolts?|rivets?|dents?|rust\w*|paint|stripes?|spots?|patch\w*|markings?|collar|"
                      r"glow\w*|light)\b")
# "five", "ten or eleven", "mid-fifties": an age said alone, already in "who"
_ONLY_NUMBERS = re.compile(r"(?i)^(?:(?:about|around|maybe|or|and|early|mid|late|-|\d+|one|two|three|four|five|six|seven|"
                           r"eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
                           r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|\w+ties|\w+teens?)[\s-]*)+$")


def _phrase_until_action(text: str) -> str:
    """"a solid brown t-shirt, blue jeans and white socks, sits on the rug" -> up to the first clause that acts."""
    keep = []
    for c in re.split(r",\s*", text):
        if _ACTION.search(c) or _SOUND.search(c) or re.search(r"(?i)\b(?:becomes?|turns?\s+into|shimmers?)\b", c):
            break
        keep.append(c.strip())
    return ", ".join(k for k in keep if k)


def fallback_character(name: str, text: str, voice: str = "", context: str = "", taken: str = "") -> dict:
    """Fields from the entry's own short, clean fragments, the gaps filled with continuity_book's plain defaults
    (used when the local writer is off)."""
    import continuity_book as cb
    import story_standards as std
    kind = kind_of(name, text)
    noun = bare_name(name)
    names = [noun, *noun.split()] if kind != "person" else [noun]
    cl = [u for u in (_usable(c, names) for c in _clauses(text)) if u]
    hair = next((c for c in cl if std.HAIR.search(c) and len(c.split()) <= 8), "")
    face = next((c for c in cl if _FACE.search(c) and c != hair and len(c.split()) <= 8), "")
    build = next((c for c in cl if _BUILD.search(c) and not _GARMENT.search(c) and c not in (hair, face)
                  and len(c.split()) <= 8), "")
    wear = list(dict.fromkeys(c for c in cl if _GARMENT.search(c) and c not in (hair, face, build)))[:3]
    # whole phrases first, by pattern: "a 5-year-old boy with messy brown hair in a green hoodie and sneakers" is one
    # clause holding who, hair and clothes
    flat = re.sub(r"\s+", " ", re.sub(r"\(([^()]*)\)", r", \1,", str(text or "")))
    flat = re.sub(r"(?i)\bapprox\.", "about", flat)
    hp = next((clean_field(m.group(1)) for m in (_FUR_PHRASE if kind == "animal" else _HAIR_PHRASE).finditer(flat)
               if clean_field(m.group(1)) and not re.search(r"\b[A-Z]{3,}\b", m.group(1))), "")
    hair = re.sub(r"(?i)^with\s+", "", hp or hair)
    sz = next((m.group(1) for m in _SIZE_PHRASE.finditer(_HAIR_PHRASE.sub(" ", flat))), "")
    build = build or sz
    if kind == "person":
        worn = [clean_field(_phrase_until_action(m.group(1))) for m in _WEARS.finditer(flat)]
        worn = [w for w in worn if w and len(w.split()) <= 25]
        if worn:
            wear = [worn[0]]                                 # the first outfit the script gives; a change is a variant
    rec: dict[str, Any] = {"kind": kind}
    if kind == "person":
        v = str(voice or "").lower()
        look = cb.default_look(name, v if v in ("male", "female", "child") else "male", f"{text} {context}", taken) or ""
        dl = _clauses(look)[1:]                              # the name first
        said = next((clean_field(m.group(1)) for m in _WHO.finditer(flat) if clean_field(m.group(1))
                     and not re.search(r"\b[A-Z]{3,}\b", m.group(1))), "")
        who = said.lower() if said else (dl[0] if dl else "a person")
        rec.update(who=who, build=build or "average build",
                   # hair and clothes the story does not give stay empty: the Step 09 audit asks the user for them
                   hair=hair, face=face or "a calm, natural face", outfit=", ".join(wear), features="")
        rest = [c for c in cl if c not in (hair, face, build, *wear) and not _WHO.search(c)
                and not _GARMENT.search(c) and not std.HAIR.search(c) and not std.AGE.search(c)
                and not _SIZE_PHRASE.search(c) and not _ONLY_NUMBERS.match(c) and _FEATURE.search(c)]
        rec["features"] = ", ".join(rest[:2])
    else:
        # "Judah, a big black dog" is a dog, not "a judah"
        said_kind = _ANIMAL.search(str(text or "")) if kind == "animal" and not _ANIMAL.search(noun) else None
        head = said_kind.group(0).lower() if said_kind else noun.split()[-1] if noun else "creature"
        who = with_colours(f"a {head}", name)
        who = re.sub(r"^a (?=[aeiou])", "an ", who)
        rest = [c for c in cl if c not in (hair, face, build, *wear) and _FEATURE.search(c)]
        rec.update(who=who, build=build or f"the body of {who}",
                   hair=hair if kind != "machine" else "",
                   face=face or ("one round glass sensor eye" if kind == "machine" else f"the face of {who}"),
                   outfit=", ".join(wear) if kind == "machine" else "",
                   features=", ".join(rest[:2]))
        if kind in ("machine", "creature"):
            mv = _MOVES.search(str(text or ""))
            rec["moves"] = (mv.group(0) if mv else
                            "two short jointed legs" if kind == "machine" else "four legs")
            rec["limbs"] = limb_text(text) or ("two arms, two legs" if kind == "machine" else "four legs")
    return {k: clean_field(v) if k != "kind" else v for k, v in rec.items()}


_MOVES = re.compile(r"(?i)\b(?:(?:two|rubber|four|six|eight|three|thin|short|long|jointed|spindly|stubby|metal|rusted|"
                    r"spider)[\s-]+)*(?:legs|treads|tracks|caterpillar\s+tracks|wheels?|castors?|hover\w*|"
                    r"tentacles)\b")


def fallback_location(name: str, token: str = "", description: str = "") -> dict:
    place = clean_field(re.sub(r"(?i),?\s*\b(?:day|night|dawn|dusk|morning|evening|afternoon|continuous|later)\b.*$", "",
                               str(token or name)), kind="location") or str(name)
    cl = [clean_field(c, kind="location") for c in _clauses(description)]
    cl = [c for c in cl if c and not re.search(r"(?i)\b(?:he|she|they|his|her|their)\b", c)]
    return {"place": place, "layout": cl[0] if cl else f"the space of {place.lower()}",
            "fixtures": ", ".join(cl[1:3]), "surfaces": cl[3] if len(cl) > 3 else "", "palette": ""}


def fallback_prop(name: str, token: str = "") -> dict:
    t = clean_field(token, kind="prop") or str(name)
    cols = _colour_words(t) or _colour_words(name)
    return {"what": t if bare_name(name) in t.lower() else f"{name}: {t}", "colour": cols[0] if cols else "",
            "material": "", "size": "", "features": ""}


# ---------------------------------------------------------------------------------------------------- the local writer
_CHAR_PROMPT = """You are the costume designer and script supervisor of a film. For each character below, write the
fields a camera can see, from the script evidence. Fill gaps in the build and the face with a plain, specific choice that
fits the story. NEVER make up a person's hair or clothes: when the evidence does not give them, "hair" or "outfit" is ""
(the user is asked). Clothes it does give are solid colours, one outfit. Never write sounds, actions, feelings, story notes, or "no ..." / "without ..." phrases: write
only what IS there. Keep each field under 15 words.

Fields: "kind" (person / animal / machine / creature / toy: a toy, doll, puppet, plush or action figure, also one that
comes alive, is "toy"), "who" (article + age + sex or species + colour: "a man in his
mid fifties", "a ten-year-old girl", "a small white fox", "a small rusted garden robot"), "build" (height, body shape,
for a machine its body shape and material), "hair" (hair; fur or feathers for an animal; "" for a machine), "face"
(eyes, face, for a machine its sensors), "outfit" (garments with colours for a person; "" for an animal), "features"
(one or two marks that make it recognisable, or ""), "moves" (for a machine or creature, how it gets about, as a camera
sees it: "two thin jointed legs", "four short legs", "rubber treads", "three wheels", "hovers"; "" for a person or an
ordinary animal), "limbs" (for a machine or creature, the exact count: "two arms, two legs", "four legs, no arms";
"" for a person or an ordinary animal).
"outfit" is what they wear when first seen. "outfits" lists every LATER change of clothes the script shows, scene by
scene (the evidence marks scenes as [S007]): {{"scenes": "S007" or a range "S007-S012", "outfit": "garments with
colours"}}; a change lasts until the next one. [] when they never change.

Characters and evidence:
{evidence}

Reply with JSON: {{"characters": [{{"name": "...", "kind": "...", "who": "...", "build": "...", "hair": "...",
"face": "...", "outfit": "...", "features": "...", "moves": "...", "limbs": "...", "outfits": [{{"scenes": "...", "outfit": "..."}}]}}]}}"""

_SET_PROMPT = """You are the production designer of a film. For each set and prop below, write the fields a camera can
see, from the script evidence. Fill gaps with a plain, specific choice that fits the story. Never write people,
characters, sounds, actions, story notes or "no ..." phrases: only the empty place and the objects. Each field under 15
words.

Set fields: "place" (what and where), "layout" (the shape of the space), "fixtures" (fixed objects that are always
there), "surfaces" (floor, walls, ground), "palette" (main colours).
Prop fields: "what" (the object), "colour", "material", "size", "features".

Sets:
{sets}

Props:
{props}

Reply with JSON: {{"sets": [{{"name": "...", "place": "...", "layout": "...", "fixtures": "...", "surfaces": "...",
"palette": "..."}}], "props": [{{"name": "...", "what": "...", "colour": "...", "material": "...", "size": "...",
"features": "..."}}]}}"""

Ask = Callable[[str, Callable[[dict], None]], dict]


class WriterUnavailable(RuntimeError):
    """The local writer could not be started: the records are never guessed without it."""


def default_ask() -> Ask | None:
    """The local writer (Ollama on this computer), started when it is not running. It always fills the records; if
    it cannot be started, WriterUnavailable says why (Step 09 stops with that message). Only the tests turn it off,
    with STUDIO_RECORDS_LLM=0: the fields then come from the entry's own words."""
    if os.environ.get("STUDIO_RECORDS_LLM", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    import bookkit
    if not bookkit.default_local_model():
        try:
            from local_runners import ollama_lifecycle
            st = ollama_lifecycle.ensure_ollama_started(wait_ready_s=90.0)
        except Exception as e:  # noqa: BLE001
            raise WriterUnavailable(f"Step 09 needs the local writer to fill the cast records, and starting it failed "
                                    f"({e}). Start Ollama, then run Step 09 again.") from e
        if st.get("status") == "not_installed":
            raise WriterUnavailable("Step 09 needs the local writer to fill the cast records, and Ollama is not "
                                    "installed. Install it (ollama.com) and pull a chat model, then run Step 09 again.")
        if st.get("status") in ("failed", "unreachable_remote"):
            raise WriterUnavailable(f"Step 09 needs the local writer to fill the cast records, and Ollama did not "
                                    f"start ({st.get('status')}; see {st.get('log_path') or st.get('url')}).")
        if not bookkit.default_local_model():
            raise WriterUnavailable("Ollama is running but has no chat model. Pull one (for example "
                                    "`ollama pull qwen2.5:14b`), then run Step 09 again.")

    def ask(prompt: str, validate: Callable[[dict], None]) -> dict:
        msgs = [{"role": "system", "content": "You reply with one JSON object and nothing else."},
                {"role": "user", "content": prompt}]
        return bookkit.hf_json(msgs, None, validate, retries=2,
                               chat=lambda m, model: bookkit.local_chat(m, model, temperature=0.3))
    return ask


def _check_chars(names: list[str]) -> Callable[[dict], None]:
    def check(d: dict) -> None:
        got = d.get("characters")
        if not isinstance(got, list):
            raise ValueError("'characters' must be a list")
        seen = {bare_name(str(c.get("name") or "")) for c in got if isinstance(c, dict)}
        lost = [n for n in names if bare_name(n) not in seen]
        if lost:
            raise ValueError(f"give every character, also: {', '.join(lost)}")
        for c in got:
            if not isinstance(c, dict):
                raise ValueError("each character is an object")
            if str(c.get("kind") or "") not in KINDS:
                raise ValueError(f"{c.get('name')}: kind is one of {', '.join(KINDS)}")
            gap = [g for g in missing(c) if g not in ("hair", "outfit")]     # not in the script: the user is asked
            if gap:
                raise ValueError(f"{c.get('name')}: fill {', '.join(gap)}")
    return check


def _check_sets(sets: list[str], props: list[str]) -> Callable[[dict], None]:
    def check(d: dict) -> None:
        for key, want in (("sets", sets), ("props", props)):
            got = d.get(key)
            if not isinstance(got, list):
                raise ValueError(f"'{key}' must be a list")
            seen = {bare_name(str(c.get("name") or "")) for c in got if isinstance(c, dict)}
            lost = [n for n in want if bare_name(n) not in seen]
            if lost:
                raise ValueError(f"give every one of the {key}, also: {', '.join(lost)}")
    return check


def _llm_fields(ask: Ask | None, prompt: str, check: Callable[[dict], None]) -> dict:
    """The writer's reply (asked twice more with the error when it is not usable). Without a writer (the tests) {}."""
    if ask is None:
        return {}
    last: Exception | None = None
    for _ in range(2):
        try:
            return ask(prompt, check) or {}
        except Exception as e:  # noqa: BLE001 - asked once more; then Step 09 stops with the reason
            last = e
    raise WriterUnavailable(f"the local writer did not fill the cast records ({last}). Run Step 09 again.")


# ---------------------------------------------------------------------------------------------------- the book
def apply(book: dict, evidence: dict[str, str] | None = None, ask: Ask | None = None,
          aliases: dict[str, list[str]] | None = None) -> dict:
    """Give every character, set and prop of `book` an id, a record and the look text built from it. Entries with a
    record already (or "manual": true, a look written by hand) keep theirs. `evidence` maps a lower-case name to the
    script's words about it; `aliases` maps a lower-case name to the other names the script uses for it."""
    evidence = evidence or {}
    aliases = aliases or {}
    chars = [c for c in book.get("characters") or [] if isinstance(c, dict)]
    locs = [c for c in book.get("locations") or [] if isinstance(c, dict)]
    props = [c for c in book.get("props") or [] if isinstance(c, dict)]
    taken = {str(e.get("id")) for e in chars + locs + props if e.get("id")}
    for prefix, group in (("char", chars), ("set", locs), ("prop", props)):
        for e in group:
            if not e.get("id"):
                e["id"] = make_id(prefix, str(e.get("name") or ""), taken)
            extra = [a for a in aliases.get(str(e.get("name") or "").lower(), []) if a not in names_of(e)]
            paren = re.search(r"\(([^()]{2,40})\)\s*$", str(e.get("name") or ""))
            if paren and paren.group(1) not in names_of(e):
                extra.append(paren.group(1))
            if extra:
                e["aliases"] = [*(e.get("aliases") or []), *extra]

    todo = [c for c in chars if not c.get("record") and not c.get("manual")]
    if todo:
        ev = "\n".join(f"- {c['name']}: {(evidence.get(str(c['name']).lower()) or '')[:2500] or c.get('token') or ''}"
                       for c in todo)
        try:
            got = _llm_fields(ask, _CHAR_PROMPT.format(evidence=ev), _check_chars([c["name"] for c in todo]))
        except WriterUnavailable:
            if len(todo) < 2:
                raise
            # a big cast in one reply failed: one character per call
            got = {"characters": []}
            for c in todo:
                one = f"- {c['name']}: {(evidence.get(str(c['name']).lower()) or '')[:2500] or c.get('token') or ''}"
                got["characters"] += _llm_fields(ask, _CHAR_PROMPT.format(evidence=one),
                                                 _check_chars([c["name"]])).get("characters") or []
        by = {bare_name(str(x.get("name") or "")): x for x in got.get("characters") or [] if isinstance(x, dict)}
        others = ""
        for c in todo:
            rec = {k: (clean_field(v) if k != "kind" else str(v)) for k, v in (by.get(bare_name(c["name"])) or {}).items()
                   if k in CHAR_FIELDS}
            base = fallback_character(c["name"], evidence.get(str(c["name"]).lower()) or str(c.get("token") or ""),
                                      str(c.get("voice") or ""), str(c.get("token") or ""), others)
            if rec.get("kind") not in KINDS:
                rec["kind"] = base["kind"]
            rec = toy_kind(rec)
            if rec["kind"] == "person":               # hair or clothes the writer made up: the story names none
                import story_standards as std
                told = f"{evidence.get(str(c['name']).lower()) or ''} {c.get('token') or ''}"
                if not std.HAIR.search(told):
                    rec["hair"] = ""
                if not (_GARMENT.search(told) or _BODY.search(told) or re.search(r"(?i)\b(?:wear\w*|dressed|costume)\b", told)):
                    rec["outfit"] = ""
            for k in CHAR_FIELDS:                     # a field the writer left empty (or that held no look) is filled
                if not rec.get(k) and base.get(k) and (k in REQUIRED[rec["kind"]] or k == "features"):
                    rec[k] = base[k]
            if rec["kind"] != "person":                # "The White Fox" is white in every shot
                rec["who"] = with_colours(str(rec.get("who") or ""), c["name"])
            raw_out = (by.get(bare_name(c["name"])) or {}).get("outfits")
            rec["outfits"] = clean_outfits(raw_out) if raw_out is not None else \
                fallback_outfits(evidence.get(str(c["name"]).lower()) or "")
            rec["source"] = "writer" if by.get(bare_name(c["name"])) else "script"
            c["record"] = rec
            others += " " + compile_token(rec)
    for c in chars:                                 # new records and kept ones: an outfit put on later is not worn before
        rec = c.get("record") if isinstance(c.get("record"), dict) else None
        if rec and not c.get("manual"):
            new = late_outfit(rec, evidence.get(str(c.get("name") or "").lower()) or "")
            if new is not rec:
                c["record"] = new
                c["token"] = compile_token(new)
    todo_l = [c for c in locs if not c.get("record") and not c.get("manual")]
    todo_p = [c for c in props if not c.get("record") and not c.get("manual")]
    if todo_l or todo_p:
        sets_ev = "\n".join(f"- {c['name']}: {(evidence.get(str(c['name']).lower()) or '')[:2500] or c.get('description') or c.get('token') or ''}"
                            for c in todo_l) or "(none)"
        props_ev = "\n".join(f"- {c['name']}: {(evidence.get(str(c['name']).lower()) or '')[:2500] or c.get('token') or ''}"
                             for c in todo_p) or "(none)"
        got = _llm_fields(ask, _SET_PROMPT.format(sets=sets_ev, props=props_ev),
                          _check_sets([c["name"] for c in todo_l], [c["name"] for c in todo_p]))
        by_s = {bare_name(str(x.get("name") or "")): x for x in got.get("sets") or [] if isinstance(x, dict)}
        by_p = {bare_name(str(x.get("name") or "")): x for x in got.get("props") or [] if isinstance(x, dict)}
        # a set is drawn empty: a clause naming a cast member ("the robot's planter") goes from every set field
        # by each name's head word: "The Lighthouse Keeper" is "keeper"; "lighthouse" stays a place word
        cast_words = {bare_name(n).split()[-1] for e in chars for n in names_of(e) if bare_name(n)}

        def no_cast(text: str) -> str:
            return ", ".join(x for x in str(text or "").split(", ")
                             if not (set(re.findall(r"[a-z]+", x.lower())) & cast_words))
        for c in todo_l:
            rec = {k: no_cast(clean_field(v, kind="location")) for k, v in (by_s.get(bare_name(c["name"])) or {}).items()
                   if k in LOC_FIELDS}
            base = fallback_location(c["name"], str(c.get("token") or ""), str(c.get("description") or ""))
            for k in LOC_FIELDS:
                rec.setdefault(k, "")
                if not rec[k]:
                    rec[k] = base.get(k, "") if k == "place" else no_cast(base.get(k, ""))
            rec["source"] = "writer" if by_s.get(bare_name(c["name"])) else "script"
            c["record"] = rec
        for c in todo_p:
            rec = {k: clean_field(v, kind="prop") for k, v in (by_p.get(bare_name(c["name"])) or {}).items()
                   if k in PROP_FIELDS}
            base = fallback_prop(c["name"], str(c.get("token") or ""))
            for k in PROP_FIELDS:
                rec.setdefault(k, "")
                if not rec[k]:
                    rec[k] = base.get(k, "")
            if bare_name(c["name"]) not in str(rec.get("what") or "").lower():
                # "a tall yellow flower" for The Sunflower: the prop's own name leads, so the right thing is drawn
                rec["what"] = f"{c['name']}, {rec['what']}" if rec.get("what") else str(c["name"])
            rec["source"] = "writer" if by_p.get(bare_name(c["name"])) else "script"
            c["record"] = rec
    for kind, group in (("character", chars), ("location", locs), ("prop", props)):
        for e in group:
            if e.get("manual") or not isinstance(e.get("record"), dict):
                continue
            tok = compile_token(e["record"], kind)
            if tok:
                e["token"] = tok
    return book


# ---------------------------------------------------------------------------------------------------- outfits
_SCENE_ID = re.compile(r"(?i)^s?0*(\d{1,4})$")


def _scene_no(sid: Any) -> int:
    m = _SCENE_ID.match(str(sid or "").strip())
    return int(m.group(1)) if m else 0


def clean_outfits(raw: Any) -> list[dict[str, str]]:
    """The writer's outfit changes, checked: {"scenes": "S007" or "S007-S012", "outfit": "..."} with a scene id and a
    garment, in scene order."""
    out = []
    for o in raw if isinstance(raw, list) else []:
        if not isinstance(o, dict):
            continue
        sc = re.sub(r"\s+", "", str(o.get("scenes") or o.get("scene") or ""))
        parts = [x for x in re.split(r"[-–]", sc) if x]
        if not parts or not all(_scene_no(x) for x in parts[:2]):
            continue
        wear = clean_field(o.get("outfit") or o.get("wardrobe") or "")
        if wear and (_GARMENT.search(wear) or _BODY.search(wear) or re.search(r"(?i)\b(?:armou?r|costume|outfit)\b", wear)):
            out.append({"scenes": "-".join(f"S{_scene_no(x):03d}" for x in parts[:2]), "outfit": wear})
    return sorted(out, key=lambda o: _scene_no(o["scenes"].split("-")[0]))


_CHANGE = re.compile(r"(?i)\b(?:becomes?|changes?\s+into|now\s+(?:wears?|in)|puts?\s+on|dressed\s+in|"
                     r"changed\s+into|wearing)\s+((?:an?\s+)?[^.;]*?\b(?:coat|overcoat|jacket|parka|sweater|"
                     r"jumper|cardigan|hoodie|sweatshirt|shirt|t-shirt|blouse|top|tunic|dress|gown|robe|uniform|"
                     r"suit|overalls|fatigues|vest|waistcoat|cloak|cape|poncho|trousers|jeans|skirt|armou?r|costume)\b[^.;]*)")


def fallback_outfits(evidence: str) -> list[dict[str, str]]:
    """Outfit changes from scene-marked evidence ("[S007] … his t-shirt becomes a solid maroon shirt …"), used only
    without the writer (the tests): a garment phrase after "becomes / changes into / now wears" in a later scene."""
    out: list[dict[str, str]] = []
    first: int | None = None
    for m in re.finditer(r"\[(S\d{1,4})\]\s*([^\[]*)", str(evidence or "")):
        n = _scene_no(m.group(1))
        if first is None:
            first = n
            continue
        ch = _CHANGE.search(m.group(2))
        if ch and n != first:
            wear = clean_field(_phrase_until_action(ch.group(1)))
            if wear:
                out.append({"scenes": f"S{n:03d}", "outfit": wear})
    return out


def outfit_for(rec: dict, scene_id: str) -> str:
    """The outfit a character wears in a scene: the last change at or before it (a single scene "S007" lasts until the
    next change; a range "S007-S009" ends at its last scene, then the first outfit is back), else the first outfit."""
    base = str(rec.get("outfit") or "")
    n = _scene_no(scene_id)
    wear = base
    for o in rec.get("outfits") or []:
        parts = str(o.get("scenes") or "").split("-")
        a = _scene_no(parts[0])
        b = _scene_no(parts[-1]) if len(parts) > 1 else 0
        if a and n >= a:
            wear = base if (b and n > b) else str(o.get("outfit") or base)
    return wear


def outfit_timeline(rec: dict) -> list[tuple[int, int, str]]:
    """(first scene, last scene, outfit) for the whole film: the first outfit up to the first change, each change
    until the next one (or the end of its range, after which the first outfit is back). 9999 = to the end."""
    base = str(rec.get("outfit") or "")
    marks: list[tuple[int, int, str]] = []
    for o in rec.get("outfits") or []:
        parts = str(o.get("scenes") or "").split("-")
        a = _scene_no(parts[0])
        b = _scene_no(parts[-1]) if len(parts) > 1 else 0
        if a:
            marks.append((a, b, str(o.get("outfit") or base)))
    marks.sort()
    out: list[tuple[int, int, str]] = []
    cur = 1
    for i, (a, b, wear) in enumerate(marks):
        if a > cur:
            out.append((cur, a - 1, base))
        nxt = marks[i + 1][0] if i + 1 < len(marks) else 10000
        end = min(b, nxt - 1) if b else nxt - 1
        out.append((a, max(a, end), wear))
        cur = max(a, end) + 1
    if marks and cur < 10000:
        out.append((cur, 9999, base))
    return [seg for seg in out if seg[2]]


# ------------------------------------------------------------------------------------------------ change of form
# A character can be another kind of thing for a stretch of the film: a toy that becomes a real man in a child's
# imagined adventure, a girl turned into a cat by a spell, a dream version. That other form is a character of its own,
# with its own name, from the change on (screenplay_check.split_forms); these find the change in the screenplay.
FORM_KINDS = ("person", "animal", "machine", "creature", "toy")
_PERSON_WORD = re.compile(r"(?i)\b(?:man|woman|boy|girl|men|women|child|kid|guy|lady|gentleman|person|human|soldier|"
                          r"sailor|pilot|captain|crew\s*member|teenager|teen|adult|grown[- ]up)\b")
_BECOMES = re.compile(r"(?i)\b(?:suddenly|now|becomes?|became|turns?\s+into|turned\s+into|transforms?(?:\s+into)?|"
                      r"comes?\s+(?:alive|to\s+life)|springs?\s+to\s+life|grows?\s+(?:to|into)|life[- ]size[d]?|"
                      r"real\s+(?:crew|man|woman|person|boy|girl|soldier|sailor|muscles|flesh))\b")


def form_kind(text: str) -> str:
    """The kind a description names: a toy word first ("a soldier action figure"), then a machine, an animal, a
    creature, a person word; "" when it names none. Only its head counts: "a five-year-old boy clutching a toy robot"
    is a boy, "a tall man in a red uniform" a man."""
    t = re.split(r"(?i)\b(?:with|in|holding|clutching|carrying|hugging|wearing|who|that|whose|on|at|beside|near|"
                 r"next\s+to|under|behind|from)\b", str(text or ""))[0]
    if _TOY.search(t):
        return "toy"
    if _MACHINE.search(t):
        return "machine"
    if _ANIMAL.search(t):
        return "animal"
    if _CREATURE.search(t):
        return "creature"
    return "person" if _PERSON_WORD.search(t) else ""


def _intros(text: str, name: str) -> list[tuple[str, bool]]:
    """How a scene's action introduces a character, (description, said as a change): "MAX, a tall man in a red
    uniform, leans ..." -> ("a tall man in a red uniform", False); "Max ..., suddenly a real crew member
    with real muscles" -> ("a real crew member with real muscles", True)."""
    nm = re.escape(bare_name(name))
    out = [(m.group(1), False) for m in re.finditer(rf"(?i)\b{nm}\b,\s+((?:a|an)\s+[^,.;]{{4,160}})", text)]
    for s in re.split(r"(?<=[.!?])\s+", text):
        if re.search(rf"(?i)\b{nm}\b", s) and _BECOMES.search(s):
            m = re.search(r"(?i)\b(?:suddenly|now|becomes?|became|into)\s+((?:a|an)\s+[^,.;]{4,160})", s)
            if m:
                out.append((m.group(1), True))
    return out


def detect_forms(scenes: list[tuple[str, str, str]], name: str, base_kind: str) -> list[dict[str, str]]:
    """The forms the screenplay gives a character: [(scene id, heading, action text)] in story order. A scene that
    introduces it as another kind than its own starts a form ("MAX, a tin soldier action figure" in S001, "suddenly a
    real crew member" in S004); the form lasts while the story stays away from the places seen before it, and ends
    when it comes back to one (the living room after the imagined starship) or introduces the character as its own
    kind again. Its look is the plainest introduction of it in that form. [] when it never changes."""
    base = base_kind if base_kind in FORM_KINDS else ""
    seen_places: set[str] = set()
    forms: list[dict[str, str]] = []
    cur: dict[str, Any] | None = None
    for sid, heading, text in scenes:
        place = re.sub(r"(?i)^(?:INT|EXT|INT\./EXT|I/E)\.?\s*|\s*-\s*.*$", "", str(heading or "")).strip().upper()
        kinds = [(form_kind(x), x, change) for x, change in _intros(text, name)]
        own = any(k == base for k, _x, _c in kinds)
        other = next(((k, x, c) for k, x, c in kinds if k and k != base), None)
        if cur is not None and (own or (place and place in cur["before"])):
            forms.append(cur["form"])
            cur = None
        if cur is None and base and other is not None:
            cur = {"form": {"scenes": sid, "kind": other[0], "look": clean_field(other[1])},
                   "before": set(seen_places), "said_as_change": other[2]}
        elif cur is not None:
            cur["form"]["scenes"] = f"{cur['form']['scenes'].split('-')[0]}-{sid}"
            if other is not None and other[0] == cur["form"]["kind"] and cur["said_as_change"] and not other[2]:
                cur["form"]["look"] = clean_field(other[1])     # "a tall man in a red uniform" over
                cur["said_as_change"] = False                         # "a real crew member with real muscles"
        if place:
            seen_places.add(place)
    if cur is not None:
        forms.append(cur["form"])
    return forms


_PUT_ON = re.compile(r"(?i)\b(?:sports?|puts?\s+on|dons?|now\s+wears?|now\s+in|appears?|is\s+wearing|wears?|wearing|"
                     r"slips?\s+into|fitted\s+with|gets?)\b")


def late_outfit(rec: dict, evidence: str) -> dict:
    """A record whose only outfit is first put on after the character's first scene: the scenes before it show the
    character without it. The writer filed a dog's vest, put on when the adventure starts ("Rex sports a blue vest",
    the second scene), as his only look, and he wore it at home in the first scene too. `evidence` is the scene-marked
    script ("[S002] Rex sports a blue vest ..."). Only for a character that is not a person (a person always wears
    something, and the writer gives a person's changes); the record is returned unchanged when nothing says so."""
    wear = str(rec.get("outfit") or "").strip()
    if not wear or rec.get("outfits") or str(toy_kind(rec).get("kind") or "person") == "person":
        return rec
    nouns = [m.group(0).lower() for m in _GARMENT.finditer(wear)]
    if not nouns:
        return rec
    marks = [(_scene_no(m.group(1)), m.group(2)) for m in re.finditer(r"\[(S\d{1,4})\]\s*([^\[]*)", str(evidence or ""))]
    marks = [(n, txt) for n, txt in marks if n]
    if not marks:
        return rec
    first = min(n for n, _ in marks)
    noun_rx = re.compile(r"(?i)\b(?:" + "|".join(re.escape(n) for n in dict.fromkeys(nouns)) + r")\b")
    on = min((n for n, txt in marks if noun_rx.search(txt)), default=0)
    if not on or on <= first:
        return rec
    return {**rec, "outfit": "", "outfits": [{"scenes": f"S{on:03d}", "outfit": wear}],
            "features": ", ".join(x for x in re.split(r"\s*,\s*", str(rec.get("features") or "")) if x and not noun_rx.search(x))}


# the look of a character who wears nothing outside their costume scenes (a dog that puts on a vest for the
# adventure): a row of its own, so those scenes get a picture without the costume
NO_OUTFIT = "no clothing or accessories"


def wardrobe_states(book: dict) -> dict[str, list[dict[str, str]]]:
    """The records' outfits in Step 09's per-scene wardrobe format (wardrobe_states.json): name -> rows
    [{"wardrobe", "scenes", "location", "source": "record"}] covering the whole film, the first outfit first (Step 12
    makes one turnaround per row; its first row is the character's first look). A character that is not a person and
    has no first outfit wears NO_OUTFIT outside its costume scenes: a film's dog had one row, his vest for S004-S009,
    so his only turnaround was the vest and he wore it in the living room too."""
    out: dict[str, list[dict[str, str]]] = {}
    for c in book.get("characters") or []:
        rec = c.get("record") if isinstance(c, dict) and isinstance(c.get("record"), dict) else None
        if not rec or c.get("manual") or not rec.get("outfits"):
            continue
        if not str(rec.get("outfit") or "").strip() and str(toy_kind(rec).get("kind") or "person") != "person":
            rec = {**rec, "outfit": NO_OUTFIT}
        rows: list[dict[str, str]] = []
        seen: dict[str, dict[str, str]] = {}
        for a, b, wear in outfit_timeline(rec):
            span = f"S{a:03d}" if a == b else f"S{a:03d}-S{b:03d}" if b < 9999 else f"S{a:03d}-S9999"
            if wear in seen:                                # the first outfit again later: one row, both spans
                seen[wear]["scenes"] += f",{span}"
                continue
            row = {"wardrobe": wear, "scenes": span, "location": "", "source": "record"}
            seen[wear] = row
            rows.append(row)
        out[str(c.get("name") or "").lower()] = rows
    return out


_NOTE = re.compile(r"\s*\[[^\[\]]*\](?!\()|\s*\[[^\[\]]*$")


def strip_notes(text: str) -> str:
    """Square-bracket notes are the crew's, never the camera's: an auditor's "[LOCOMOTION MECHANISM NEEDS HUMAN
    DECISION - 'solid black rubber treads' is an ungrounded invention]" in a shot's action went into the clip prompt,
    and the robot grew treads (robot short)."""
    out = _NOTE.sub("", str(text or ""))
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def cast_only(cast: list[dict], names: list[str]) -> list[str]:
    """The names of a shot that are cast members. The shot list may name weather or a crowd as a character ("THE
    STORM"); locked into a clip as a figure ("Only THE KEEPER and THE STORM appear … a churning mass of black water"),
    it took the keeper's staircase out onto the open sea. Without a cast (an old project), every name is kept."""
    if not cast:
        return list(names)
    return [n for n in names if find(cast, re.sub(r"\s*\([^)]*\)", "", str(n)).strip()) is not None]


def resolve_look(entry: dict, text: str) -> dict:
    """A look the user chose for a character (the Step 11/12 appearance check): the record's fields take what the
    text says (its hair, outfit, build ...), each field the text says nothing about keeps its value, and the entry is
    marked as written by hand so a Step 09 rebuild keeps the chosen words. Before this the choice went into the
    description only: the cast check and the keyframes drawn without a sheet kept the old record, and the next Step 09
    rebuild wrote the description from the record again."""
    text = str(text or "").strip()
    if not text:
        return entry
    old = dict(entry.get("record") or {})
    got = fallback_character(str(entry.get("name") or ""), text, str(entry.get("voice") or ""))
    low = text.lower()

    def said(v: str) -> bool:                       # the field's words are in the chosen text (not a default)
        words = [w for w in re.findall(r"[a-z][a-z'-]{2,}", str(v).lower()) if w not in ("the", "and", "with")]
        return bool(words) and sum(w in low for w in words) >= max(1, (len(words) + 1) // 2)

    rec = dict(old)
    for k in CHAR_FIELDS:
        if k == "kind":
            rec["kind"] = old.get("kind") or got.get("kind") or "person"
        elif got.get(k) and said(got[k]):
            rec[k] = got[k]
    if rec["kind"] == "animal" and not said(rec.get("outfit") or ""):
        rec["outfit"] = ""                          # a person's clothes left on a dog
    rec["source"] = "user"
    entry["record"] = rec
    entry["token"] = re.sub(r"\s+", " ", text)     # the user's words as chosen ("no vest" stays)
    entry["manual"] = True
    return entry


def set_field(entry: dict, field: str, value: str, kind: str = "character") -> dict:
    """Change one field of a record by hand; the look text is built again from the fields."""
    fields = CHAR_FIELDS if kind == "character" else LOC_FIELDS if kind == "location" else PROP_FIELDS
    if field not in fields:
        raise ValueError(f"{field} is not a field; use one of {', '.join(fields)}")
    rec = dict(entry.get("record") or {})
    rec[field] = str(value).strip() if field == "kind" else clean_field(value, kind=kind)
    if field == "kind" and rec[field] not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    entry["record"] = rec
    entry.pop("manual", None)
    entry["token"] = compile_token(rec, kind)
    return entry


def summary(book: dict) -> dict[str, Any]:
    """For the Step 09 audit: every entry's id and the required fields it still lacks."""
    out: dict[str, Any] = {}
    for kind, key in (("character", "characters"), ("location", "locations"), ("prop", "props")):
        for e in book.get(key) or []:
            if isinstance(e, dict):
                rec = e.get("record") if isinstance(e.get("record"), dict) else {}
                out[str(e.get("name"))] = {"id": e.get("id"), "kind": kind,
                                           "missing": missing(rec, kind) if rec else ["record"],
                                           "manual": bool(e.get("manual"))}
    return out


if __name__ == "__main__":                                   # python scripts/cast_records.py <continuity.json>
    import sys
    print(json.dumps(summary(json.loads(open(sys.argv[1], encoding="utf-8").read())), indent=1))
