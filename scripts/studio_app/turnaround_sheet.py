"""Clean single-subject 3-Panel Pro Character Sheet builder, subject sanitizer, anatomy constraints, and optional Vision QA.

Eliminates extra/missing appendages and stray props on 3-Panel Pro Sheets by:
1. Stripping screenplay stage directions, held props, furniture, and room background clauses from character descriptions.
2. Enforcing species-aware affirmative anatomy prompts (no CFG=1-breaking "NO ..." words in positive prompts) paired with
   strong anatomy & prop exclusions in the negative prompt.
3. Rendering each of the 3 panels (Close-Up Portrait | Full Body Front | Full Body Back) as its own single-subject render
   and stitching them cleanly into a crisp 1600x1200 (4:3) sheet with Pillow.
4. Optionally running a fast local Ollama Vision (`qwen2.5vl:7b`) limb/prop sanity check with 1 automatic re-roll if enabled.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import urllib.request
from pathlib import Path
from typing import Any

import gpu_line

log = logging.getLogger("studio.turnaround_sheet")

# Stage-direction / room / prop phrases that often appear in script-extracted descriptions and cause stray props or seated poses
_STAGE_CLAUSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i),?\s*\bheld\s+in\s+(?:a\s+|the\s+|one\s+|\w+'s\s+)?hands?\b"),     # a toy's size note, not its pose: drew a giant hand
    # Leading action intro like "He pulls out KIBBLE, ..." -> keep from KIBBLE onward
    re.compile(r"(?i)^(?:he|she|they|tommy|mom)\s+(?:pulls?\s+out|grabs?|holds?|picks?\s+up|carries?)\s+"),
    # Trailing/embedded stage actions involving furniture, TVs, bowls, consoles, rooms, or other characters
    re.compile(r"(?i),?\s*\b(?:sits?|sitting|sat|stands?|standing|walks?|walking|pads?(?=\s+(?:across|over|to|toward|towards|into|along|through|around|up|down|in|out|off|away|forward|after|behind|beside|back)\b)|lunges?|follows?|turns?\s+around|looks?\s+at|stares?\s+at|faces?(?=\s+(?:the|a|an|toward|towards|away|forward|front|left|right|him|her|them|his|its|their|each|one|out|up|down|off|back|camera)\b)|facing|reaches?\s+for|sniffs?|bounces?|spins?|straightens?|straightening|snaps?\s+to\s+attention|rolls?\s+(?:his|her|their)\s+shoulders|pats?\s+(?:his|her|their)\s+\w+|gasps?|giggles?|barks?|chases?|flops?\s+down|leans?\s+over|presses?\s+both\s+hands)\b[^.;]*"),
    re.compile(r"(?i),?\s*\b(?:cross-?legged|chin\s+in\s+(?:his|her|their)\s+hands|on\s+the\s+rug|facing\s+the\s+(?:dark\s+)?tv|at\s+(?:his|her|their)\s+console|beside\s+(?:his|her|their)\s+paws|in\s+the\s+(?:captain'?s\s+)?chair|near\s+the\s+\w+|from\s+the\s+kitchen|into\s+the\s+kitchen|to\s+(?:his|her|their)\s+(?:freshly\s+placed\s+)?bowl|showing\s+the\s+front\s+of)\b[^.;]*"),
    re.compile(r"(?i)\b(?:his|her|their)\s+cheese\s+toy[^.;]*"),
    re.compile(r"(?i)\b(?:bowl\s+of\s+breakfast\s+scraps|gleaming\s+bowl|freshly\s+placed\s+bowl|cardboard\s+box|wooden\s+toybox|picture\s+book)\b[^.;]*"),
)

_QUADRUPED_RE = re.compile(
    r"(?i)\b(dog|labrador|puppy|hound|retriever|terrier|beagle|poodle|cat|kitten|feline|"
    r"panther|cougar|puma|jaguar|leopard|cheetah|lynx|bobcat|coyote|jackal|hyena|"
    r"horse|pony|wolf|fox|bear|cub|deer|elk|moose|lion|tiger|cow|calf|sheep|lamb|goat|pig|boar|"
    r"rabbit|bunny|squirrel|otter|raccoon|badger|ferret|weasel|quadruped)\b"
)
_BIPED_OVERRIDE_RE = re.compile(r"(?i)\b(anthro|anthropomorphic|bipedal|humanoid|two\s+legs|standing\s+on\s+two)\b")


def is_quadruped(char_name: str, desc: str = "", archetype: str = "") -> bool:
    """Detect whether a character is a four-legged animal (e.g. dog/cat/horse) rather than a bipedal figure."""
    blob = f"{char_name} {desc} {archetype}"
    if _BIPED_OVERRIDE_RE.search(blob):
        return False
    return bool(_QUADRUPED_RE.search(blob))


_INSECT_RE = re.compile(
    r"(?i)\b(insect|insects|bug|bugs|grasshopper|grasshoppers|locust|locusts|cricket|crickets|"
    r"katydid|mantis|ant|ants|termite|termites|bee|bees|honeybee|bumblebee|wasp|wasps|hornet|hornets|"
    r"yellowjacket|fly|flies|housefly|horsefly|mosquito|mosquitoes|gnat|midge|beetle|beetles|"
    r"ladybug|scarab|weevil|firefly|cockroach|roach|dragonfly|damselfly|butterfly|butterflies|"
    r"moth|moths|caterpillar|cicada|aphid|flea|tick|spider|spiders|tarantula|scorpion)\b"
)


def is_insect(char_name: str, desc: str = "", archetype: str = "") -> bool:
    """Detect whether a character is a natural insect/arthropod rather than a humanoid figure."""
    blob = f"{char_name} {desc} {archetype}"
    if _BIPED_OVERRIDE_RE.search(blob):
        return False
    return bool(_INSECT_RE.search(blob))


_BIRD_RE = re.compile(
    r"(?i)\b(bird|birds|crow|crows|raven|ravens|rook|magpie|jay|owl|owls|eagle|hawk|falcon|sparrow|robin|finch|"
    r"pigeon|dove|gull|seagull|parrot|duck|goose|swan|heron|stork|penguin|chicken|hen|rooster|wren|starling|blackbird)\b"
)
# a machine character: the human template gave "The Rusty Garden Robot" a woman's face (Hollywood test, robot short)
_MACHINE_RE = re.compile(r"(?i)\b(robot|robots|android|droid|automaton|mech|mecha|machine|servo\w*|clockwork)\b")


def is_bird(char_name: str, desc: str = "", archetype: str = "") -> bool:
    """A bird (crow, owl, duck...): wings, beak and two thin legs, never human anatomy."""
    blob = f"{char_name} {desc} {archetype}"
    if _BIPED_OVERRIDE_RE.search(blob):
        return False
    if _BIRD_RE.search(f"{char_name} {archetype}"):
        return True
    # what the description says the character IS ("A large black crow with..."), not a bird it mentions ("a woman
    # feeding the pigeons")
    return bool(re.match(r"(?i)\s*(?:[\w'-]+:\s*)?(?:an?|the)\s+(?:[\w'-]+,?\s+){0,4}" + _BIRD_RE.pattern[4:],
                         str(desc or "")))


def is_machine(char_name: str, desc: str = "", archetype: str = "") -> bool:
    """A robot or machine: metal parts and a machine head, never a human face, skin or hair. Judged by the name and
    archetype first: a person "working the machine" is not one."""
    if _MACHINE_RE.search(f"{char_name} {archetype}"):
        return True
    # what the description says the character IS, at its start ("A small, worn garden-maintenance unit with...")
    return bool(re.match(r"(?i)\s*(?:[\w'-]+:\s*)?(?:an?|the)\s+(?:[\w'-]+,?\s+){0,4}"
                         r"(?:robot|android|droid|automaton|mech|machine|unit)\b", str(desc or "")))


def _machine_eyes(desc: str) -> str:
    """The robot's eyes as the story gives them: "a dimming sensor light" / "the single sensor eye" is ONE eye (the
    robot short's turnaround had two lenses, and the close-up lit one, then both)."""
    d = str(desc or "").lower()
    if re.search(r"\b(?:eyes|lenses|sensors|optics|lights)\b", d):
        return "lens or sensor eyes"
    if re.search(r"\b(?:single|one|lone|a|an|its)\s+(?:[\w-]+\s+){0,2}(?:sensor|lens|optic|eye|camera[- ]eye|visor)"
                 r"(?:\s+(?:light|eye|lens))?\b", d):
        return "one single round sensor eye in the middle of its face"
    return "lens or sensor eyes"


# human surfaces only: "fabric", "felt" and "yarn" are what a puppet, plush or stop-motion look is made of, and
# went with them (Gemini B7); "skin and woven fabric textures" still goes, for its skin
_PEOPLE_SURFACE_RE = re.compile(r"(?i)\b(?:skin|hair|pores|freckles|makeup|wardrobe|clothing)\b")


# clothes' fabric ("woven fabric shaders") goes too, but a look made of cloth keeps it ("stitched felt and yarn")
_FABRIC_RE = re.compile(r"(?i)\b(?:fabric|cloth|textile)s?\b")
_CRAFT_RE = re.compile(r"(?i)\b(?:felt|yarn|stitch(?:ed|es)?|plush|knit(?:ted)?|crochet(?:ed)?|quilt(?:ed)?|burlap|"
                       r"puppet|patchwork|embroider(?:ed|y)|collage|sewn)\b")


def style_without_people(style: str) -> str:
    """A style line for a picture with no person in it: its clauses about skin, hair and clothes go ("natural
    unretouched skin and woven fabric textures" put a woman into a robot-and-crows rooftop shot; the model draws
    every noun). Other clauses are kept word for word."""
    parts = [x.strip() for x in str(style or "").split(",")]
    return ", ".join(x for x in parts if x and not _PEOPLE_SURFACE_RE.search(x)
                     and not (_FABRIC_RE.search(x) and not _CRAFT_RE.search(x)))


def is_non_humanoid(char_name: str, desc: str = "", archetype: str = "") -> bool:
    """Return True for animals, insects, birds and machines: they must not receive an invented human face, hair or
    human anatomy."""
    return (is_quadruped(char_name, desc, archetype) or is_insect(char_name, desc, archetype)
            or is_bird(char_name, desc, archetype) or is_machine(char_name, desc, archetype))


# the whole detail goes, its colour words too: "solid black pants" left "solid black", which can colour the shirt
_LOWER_BODY_WORDS_RE = re.compile(
    r"(?i)(?:\b(?:solid|dark|light|bright|pale|plain|faded|worn|white|black|gr[ae]y|brown|blue|navy|denim|green|red|"
    r"khaki|tan|beige|maroon|olive|pink|purple|yellow|orange|gold|silver|cargo|baggy|tight|short|long)\s+)*"
    r"\b(?:blue\s+jeans|jeans|trousers|pants|slacks|shorts|skirt|boots?|shoes?|sneakers|slippers|socks?|flats|footwear)\b[^,.;)]*"
)
_ANIMAL_LOWER_BODY_RE = re.compile(
    r"(?i)\b(?:four\s+legs|all\s+four\s+legs|six\s+legs|jointed\s+legs|hind\s+legs|front\s+legs|paws?|hindquarters|tail|full[- ]body|head\s+to\s+toe|head\s+to\s+tail|standing\s+on\s+all\s+four)\b[^,.;]*"
)
_FRONT_EMBLEM_RE = re.compile(
    r"(?i)\s*(?:with|featuring)\s+(?:a|an)?\s*(?:(?:gold|silver|red|blue|white|black|yellow)\s+)?(?:emblem|logo|badge|letter|symbol)?\s*(?:\"[A-Z0-9]+\"|'[A-Z0-9]+'|\b(?:emblem|logo|badge|letter|symbol)\b)[^,.;]*"
)
_TRANSFORM_SPLIT_RE = re.compile(
    r"(?i)\b(?:turns?\s+into\s+the\s+\w+,?\s*(?:as\s+(?:his|her|their)\s+)?|shimmers?\s+and\s+becomes?\s+|becomes?\s+)"
)


def sanitize_turnaround_subject(desc: str, wardrobe: str = "") -> str:
    """Remove narrative stage directions, room furniture, held props, and superseded pre-transformation outfits."""
    raw = str(desc or "").strip()
    if wardrobe and wardrobe.lower() not in raw.lower():
        raw = f"{raw}. {wardrobe}" if raw else wardrobe
    if not raw:
        return ""

    # Process sentence by sentence so we drop pure stage-action sentences while preserving identity & clothing sentences
    cleaned_sents: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", raw):
        s = sent.strip()
        if not s:
            continue
        for pat in _STAGE_CLAUSE_PATTERNS:
            s = pat.sub("", s)
        s = re.sub(r"\s{2,}", " ", s).strip(" ,;:-.")
        # Skip tiny leftover fragments that carry no appearance information (e.g. "Then", "alive")
        if len(s) < 6 or s.lower() in ("alive", "then", "and", "he", "she", "they"):
            continue
        cleaned_sents.append(s)

    # If a description contains both a pre-transformation outfit sentence AND a "turns into / becomes" outfit sentence,
    # keep the identity traits from sentence 1 (age, hair, species) while dropping the superseded home outfit so
    # image models don't blend both outfits (e.g. blue jeans + black trousers) in the same character sheet!
    if len(cleaned_sents) >= 2 and any(_TRANSFORM_SPLIT_RE.search(cs) for cs in cleaned_sents[1:]):
        intro = _LOWER_BODY_WORDS_RE.sub("", cleaned_sents[0])
        intro = re.sub(r"(?i),?\s*\bin\s+(?:a|an|his|her|their)\s+[^,.;]*\b(?:t-?shirt|shirt|apron|uniform|cardigan)\b[^,.;]*", "", intro)
        intro = re.sub(r"\s{2,}", " ", intro).strip(" ,;:-.")
        xf_sents = []
        for cs in cleaned_sents[1:]:
            # Strip "his solid brown t-shirt shimmers and becomes" -> keep "solid maroon shirt with a gold C, ..."
            cs2 = re.sub(r"(?i)\b(?:his|her|their)\s+[^,.;]*?\bshimmers?\s+and\s+becomes?\s+", "", cs)
            cs2 = re.sub(r"(?i)\b(?:his|her|their)\s+(?:blue\s+jeans|jeans|white\s+socks|socks)\s+becomes?\s+", "", cs2)
            xf_sents.append(re.sub(r"\s{2,}", " ", cs2).strip(" ,;:-."))
        cleaned_sents = ([intro] if intro else []) + [x for x in xf_sents if x]

    out = ". ".join(cleaned_sents)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,;:-")
    import continuity_book                      # no action, nothing behind them ("wiping her hands on a towel")
    out = continuity_book.strip_cast_clutter(out).strip(" ,;:-") or out
    return out or raw


def extract_portrait_subject(subject: str) -> str:
    """Keep only head, hair, face, and upper-body collar/top details for close-up portrait framing."""
    s = _LOWER_BODY_WORDS_RE.sub("", str(subject or ""))
    s = _ANIMAL_LOWER_BODY_RE.sub("", s)
    s = re.sub(r"\s*,\s*,+", ", ", s)
    s = re.sub(r"\s*,\s*\)", ")", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;:-.")
    return s


def make_portrait_reference_crop(src_png: Path, out_png: Path) -> Path:
    """Create a tight head-and-shoulders crop from a full-body front view to guide Panel 1 portrait framing."""
    from PIL import Image

    with Image.open(src_png) as raw:
        im = raw.convert("RGB")
        w, h = im.size
        bg = _sample_corner_bg(im)
        min_x, max_x, min_y, max_y = w, -1, h, -1
        step_x = max(1, w // 96)
        step_y = max(1, h // 96)
        for y in range(0, h, step_y):
            for x in range(0, w, step_x):
                r, g, b = im.getpixel((x, y))[:3]
                if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 54:
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y
        if max_x <= min_x or max_y <= min_y:
            cx = w // 2
            crop_h = max(64, int(round(h * 0.52)))
            crop_w = max(64, int(round(crop_h * 0.65)))
            x0 = max(0, cx - crop_w // 2)
            y0 = 0
            cropped = im.crop((x0, y0, min(w, x0 + crop_w), min(h, y0 + crop_h)))
        else:
            fg_h = max_y - min_y + 1
            fg_cx = (min_x + max_x) // 2
            # Take top ~48% of the character height (head, ears, face, neck, upper chest) with headroom
            y0 = max(0, min_y - max(12, int(round(fg_h * 0.08))))
            y1 = min(h, min_y + max(64, int(round(fg_h * 0.48))))
            crop_h = max(64, y1 - y0)
            crop_w = min(w, max(64, int(round(crop_h * 0.72))))
            x0 = max(0, min(w - crop_w, fg_cx - crop_w // 2))
            cropped = im.crop((x0, y0, x0 + crop_w, y1))
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(out_png, format="PNG")
    return out_png


def extract_back_subject(subject: str, *, clothed: bool = True) -> str:
    """Remove front-chest emblem/badge details so the back view keeps a clean solid back. `clothed` False (an animal,
    insect, bird or machine): nothing is said of a shirt, which the image model would draw."""
    s = _FRONT_EMBLEM_RE.sub("", str(subject or ""))
    s = re.sub(r"\s*,\s*,+", ", ", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;:-.")
    if not clothed:
        return s
    return f"{s}, plain solid back of shirt with no emblem or lettering" if s else "plain solid back of outfit"


def anatomy_clauses(char_name: str, desc: str = "", archetype: str = "") -> tuple[str, str, str]:
    """Return `(positive_front_pose, positive_back_pose, negative_anatomy_and_props)` tailored to species.

    Positive clauses use ONLY affirmative phrasing (safe for CFG=1 models like FLUX.2 Klein).
    Negative clauses carry strong limb-count and prop exclusions for CFG>1 models.
    """
    if is_insect(char_name, desc, archetype):
        pos_front = (
            "solo natural insect resting low and horizontal with its body parallel to a bare seamless neutral light-gray studio floor, "
            "all six jointed legs planted flat on the floor supporting the horizontal body (front legs on the floor, folded wings flat along the back, head, antennae, compound eyes, thorax, segmented abdomen), "
            "centered full body head to tail, empty solid neutral light-gray studio backdrop"
        )
        pos_back = (
            "solo natural insect viewed strictly from directly behind facing completely away from the camera on a bare seamless neutral light-gray studio floor, "
            "facing away so the eyes and face are hidden, showing ONLY the rear of the head, dorsal thorax, folded wings, rear abdomen tip, and rear legs, "
            "centered full body, empty solid neutral light-gray studio backdrop"
        )
        neg = (
            "humanoid, bipedal, standing upright on two legs, sitting upright, human arms, human hands, five fingers, human face, "
            "clothing, shirt, pants, shoes, furniture, room background, second creature, "
            "text, labels, watermark, cropped body"
        )
        return pos_front, pos_back, neg

    if is_machine(char_name, desc, archetype):
        # only what is there (CFG-1 models draw every noun, "no human face" draws one): metal, joints, a machine head
        pos_front = (
            "solo machine figure standing upright on its own mechanical legs or base, full body built of metal plates, "
            f"bolts, joints and visible mechanical parts, a mechanical head with {_machine_eyes(desc)}, "
            "centered full body, empty solid neutral light-gray studio backdrop"
        )
        pos_back = (
            "solo machine figure viewed strictly from directly behind facing away from the camera, showing the back "
            "panels, joints and mechanical parts, centered full body, empty solid neutral light-gray studio backdrop"
        )
        neg = ("human face, human skin, human hair, person, man, woman, clothing, shirt, trousers, second figure, "
               "held object, furniture, room background, text, labels, watermark, cropped body")
        return pos_front, pos_back, neg

    if is_bird(char_name, desc, archetype):
        pos_front = (
            "solo bird standing on two thin legs on a bare seamless neutral light-gray studio floor, wings folded "
            "along the body, one head, one beak, feathers, tail feathers, centered full body head to tail, "
            "empty solid neutral light-gray studio backdrop"
        )
        pos_back = (
            "solo bird viewed strictly from directly behind facing away from the camera, folded wings, back "
            "feathers and tail feathers, two thin legs, centered full body, empty solid neutral light-gray studio backdrop"
        )
        neg = ("humanoid, person, human face, human arms, human hands, clothing, second bird, flock, extra wings, "
               "extra legs, furniture, room background, text, labels, watermark, cropped body")
        return pos_front, pos_back, neg

    if is_quadruped(char_name, desc, archetype):
        pos_front = (
            "solo animal standing horizontally on all four straight extended legs with level back and hindquarters raised off a bare seamless neutral light-gray studio floor, "
            "all four paws planted cleanly on the floor, anatomically accurate with four legs, four paws, one head, two ears, one tail, relaxed closed mouth, "
            "centered full body, empty solid neutral light-gray studio backdrop"
        )
        pos_back = (
            "solo animal viewed strictly from directly behind facing away from the camera, "
            "standing horizontally on all four straight extended legs on a bare seamless neutral light-gray studio floor, "
            "showing back of head, ears, back of fur coat, hindquarters, and one tail, "
            "anatomically accurate with four legs and four paws, centered full body, empty solid neutral light-gray studio backdrop"
        )
        neg = (
            "sitting, seated on haunches, humanoid, bipedal, standing on two legs, human arms, human hands, "
            "extra legs, five legs, three legs, missing leg, missing paw, extra tail, two tails, extra head, "
            "fused limbs, deformed paws, mutated anatomy, dog bowl, food bowl, toy, cheese, ball, bone, "
            "furniture, rug, chair, tv, console, room background, second person, held object, props, "
            "text, labels, watermark, cropped head, cropped paws, mismatched outfit"
        )
        return pos_front, pos_back, neg

    pos_front = (
        "solo figure standing straight upright in a clean neutral A-pose facing directly forward, "
        "anatomically accurate with two arms relaxed slightly away from sides, two empty open hands with five fingers each, "
        "two straight legs and two feet planted cleanly on a bare seamless neutral light-gray studio floor, "
        "centered full body head to toe, empty solid neutral light-gray studio backdrop"
    )
    pos_back = (
        "solo figure viewed strictly from directly behind facing completely away from the camera, "
        "showing the back of the head, back of hair, and back of clothing, "
        "standing straight upright in a clean neutral A-pose with two arms relaxed slightly away from sides, "
        "two empty open hands, two straight legs and two feet planted cleanly on a bare seamless neutral light-gray studio floor, "
        "centered full body head to toe, empty solid neutral light-gray studio backdrop"
    )
    neg = (
        "extra limbs, extra arms, extra legs, extra hands, extra fingers, six fingers, three arms, three legs, "
        "missing arm, missing leg, missing hand, missing foot, amputated, fused limbs, deformed hands, mutated anatomy, "
        "holding object, held prop, weapon, gun, rifle, sword, stick, tool, toy, bowl, cheese, book, "
        "chair, sofa, rug, tv, console, table, furniture, room background, second person, giant hand holding figure, "
        "duplicate character, text, labels, watermark, cropped head, cropped feet, mismatched outfit"
    )
    return pos_front, pos_back, neg


_FRONT_ONLY_RE = re.compile(r"(?i)\b(?:chest|belly|throat|muzzle|snout|nose|eyes?|face|mouth|lips?|beard|chin|brows?|"
                            r"eyebrows?|moustache|mustache|bib)\b")


def seen_from_behind(*fields: str) -> str:
    """The parts of a cast record's fields that show from behind ("solid red-orange fur, black lower legs"): a comma
    part that names the chest, face or eyes is left out, or the model draws it on the back."""
    parts = [x.strip() for f in fields for x in re.split(r"[,;]", str(f or ""))]
    return ", ".join(x for x in parts if x and not _FRONT_ONLY_RE.search(x))


_TOP_RE = re.compile(r"(?i)\b((?:solid\s+)?[a-z]+\s+(?:blouse|shirt|t-shirt|sweater|cardigan|dress|top|tunic|jacket|uniform))\b")
_FRONT_TEXT_RE = re.compile(r"(?i)\bwith\s+(\"[^\"]+\"|'[^']+'|[A-Z][A-Z0-9]*|(?:a\s+)?[a-z]+\s+(?:logo|emblem|badge|letter))\s+on\s+"
                            r"(?:the\s+)?(?:front|(?:upper\s+)?(?:left\s+|right\s+)?chest)")


# The 360-degree turnaround: eight views 45 degrees apart. Each is its neighbour nearer the front turned 45 degrees
# with the Angles app (Qwen-Image-Edit Multiple Angles LoRA, which has no larger turn): the right side is front -> 3/4
# -> side -> rear 3/4 -> back, the left side is front -> 3/4 left -> side left -> rear 3/4 left. Each view is
# drawn from a picture of the same outfit, so what goes round the body (Mom's apron straps) stays right.
RING_VIEWS: tuple[str, ...] = ("front", "three_quarter", "profile", "back_three_quarter", "back",
                               "back_three_quarter_left", "profile_left", "three_quarter_left")
RING_SOURCE: dict[str, tuple[str, str]] = {          # view -> (the view it is turned from, which way)
    "three_quarter": ("front", "right"),
    "profile": ("three_quarter", "right"),
    "back_three_quarter": ("profile", "right"),
    "back": ("back_three_quarter", "right"),
    "three_quarter_left": ("front", "left"),
    "profile_left": ("three_quarter_left", "left"),
    "back_three_quarter_left": ("profile_left", "left"),
}
# The Angles LoRA was trained on Chinese camera commands: the command it gets has the Chinese words, then the English.
TURN_MOVES = {
    "right": "\u5c06\u955c\u5934\u5411\u53f3\u65cb\u8f6c45\u5ea6 Rotate the camera 45 degrees to the right.",
    "left": "\u5c06\u955c\u5934\u5411\u5de6\u65cb\u8f6c45\u5ea6 Rotate the camera 45 degrees to the left.",
}
VIEW_WORDS = {"front": "0° front view", "three_quarter": "45° 3/4 view", "profile": "90° side view",
              "back_three_quarter": "135° rear 3/4 view", "back": "180° back view", "back_three_quarter_left": "225° rear 3/4 view",
              "profile_left": "270° side view", "three_quarter_left": "315° 3/4 view"}


def _figure_mask(arr: Any) -> Any:
    """How far each pixel is from the backdrop (the figure is far). The studio backdrop shades from wall to floor, so each row's backdrop colour is the median
    of that row's outer columns (the figure does not reach the sides); a pixel far from it is the figure."""
    import numpy as np
    a = arr.astype(np.float32)
    w = a.shape[1]
    edge = max(4, w // 25)
    bg = np.median(np.concatenate([a[:, :edge], a[:, -edge:]], axis=1), axis=1)    # one colour per row
    return np.abs(a - bg[:, None, :]).sum(axis=2)


def match_figure_colours(png: Path, ref_png: Path, strength: float = 0.8) -> None:
    """Move the figure's colours in `png` towards those of the figure in `ref_png` (mean and spread of each channel,
    backdrop left out). Each 45-degree turn of the Angles app shifts colours a little and the next turn copies the
    shift: Rex's black coat went brown at 90 degrees and blue-grey at 180. Matched to the front view, every view
    keeps its colours."""
    import numpy as np
    from PIL import Image
    with Image.open(png) as im_raw, Image.open(ref_png) as ref_raw:
        im = np.asarray(im_raw.convert("RGB")).astype(np.float32)
        ref = np.asarray(ref_raw.convert("RGB")).astype(np.float32)
    dist, rdist = _figure_mask(im), _figure_mask(ref)
    m, rm = dist > 150, rdist > 150                     # surely figure: the statistics come from these
    if m.sum() < 500 or rm.sum() < 500:
        return
    # the change fades in with the distance from the backdrop: a floor shadow (a little darker than the floor) keeps
    # its colour, the figure takes the front view's
    weight = np.clip((dist - 60.0) / 120.0, 0.0, 1.0) * strength
    out = im.copy()
    for c in range(3):
        src, dst = im[..., c][m], ref[..., c][rm]
        s_mean, s_std, d_mean, d_std = src.mean(), src.std() + 1e-3, dst.mean(), dst.std() + 1e-3
        moved = (im[..., c] - s_mean) * (d_std / s_std) + d_mean
        out[..., c] = im[..., c] * (1 - weight) + moved * weight
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(png)


_ASYMMETRIC_RE = re.compile(r"(?i)(\"[^\"]+\"|'[A-Za-z0-9]+'|\b(?:letter(?:s|ing)?|logo|emblem|badge|patch|writing|"
                            r"text|word|name tag|number|on (?:the )?(?:front|left|right|chest))\b|\b[A-Z]{2,}\b(?=[^,]*\bon\b))")


def mirror_safe(desc: str) -> bool:
    """True when the left side may be the right side mirrored: nothing written, printed or worn on one side (Mom's
    CHEF apron, Sam's C on the chest, a patch on one sleeve would come out reversed or on the other side)."""
    return not _ASYMMETRIC_RE.search(str(desc or ""))


_WORN_RE = re.compile(r"(?i)\b(vest|jacket|shirt|t-shirt|sweater|hoodie|bandana|scarf|cape|harness|uniform|coat(?=\s*(?:,|$))"
                      r"(?<!shiny coat)|hat|cap|helmet|boots?|collar|bow ?tie|tie|backpack|saddle)\b")


def worn_from_behind(wardrobe: str) -> str:
    """What an animal wears, seen from behind (Rex's back view in his blue vest came out with only a strap at the
    neck: the back words named the fur and never the vest). "" when nothing is worn."""
    parts = [p.strip() for p in re.split(r"[,;]", str(wardrobe or "")) if p.strip()]
    worn = [p for p in parts if _WORN_RE.search(p) and not re.search(r"(?i)\b(fur|coat)\b\s*$", p)]
    if not worn:
        return ""
    body = [w for w in worn if re.search(r"(?i)\b(vest|jacket|shirt|t-shirt|sweater|hoodie|cape|harness|uniform|coat)\b", w)]
    tail = f"; the {body[0]} covers the back and sides of the body, seen from behind" if body else ", seen from behind"
    return f"wearing {', '.join(worn)}{tail}"


# a detail that says who or what the character is, not what it wears: an outfit row with one is a whole look
_WHO_RE = re.compile(r"(?i)\b(?:boy|girl|man|woman|lady|child|kid|baby|toddler|teen\w*|adult|dog|puppy|cat|kitten|bird|horse|"
                     r"animal|creature|robot|toy|doll|figure|year[- ]old|tall|feet|foot|inch(?:es)?|cm|build|proportions|"
                     r"face|eyes|hair|fur|skin|beard)\b")
_CLOTHES_RE = re.compile(r"(?i)\b(?:wearing|dressed|t-?shirts?|shirts?|blouse|jeans|trousers|pants|shorts|socks|shoes|boots|"
                         r"sneakers|flats|slippers|sandals|dress|skirt|jacket|cardigan|sweater|jumper|hoodie|vest|uniform|"
                         r"apron|fatigues|hat|cap|collar|coat|scarf|gloves|belt|pyjamas|pajamas|overalls|costume|suit|tunic|cape)\b")


def outfit_subject(desc: str, wardrobe: str) -> tuple[str, str]:
    """(description, wardrobe) to draw one outfit card. An outfit row from Step 09 can be a whole look (who, size, face,
    clothes: the scene's cast-lock token); added to the character's main description it drew both outfits at once, so a
    whole look replaces the description. A row of clothes alone never does: the boy's "solid brown t-shirt, blue jeans,
    white socks" (the clothes his description already wore) replaced "a five-year-old boy ... messy brown hair" and
    his sheet came out with black hair. Clothes the description already wears add nothing; other clothes take the
    place of the description's own."""
    desc, wardrobe = str(desc or "").strip(), str(wardrobe or "").strip()
    if not (desc and wardrobe):
        return desc, wardrobe
    if _WHO_RE.search(wardrobe):
        return wardrobe, ""
    import continuity_book
    w_parts, d_parts = continuity_book._outfit_parts(wardrobe), continuity_book._outfit_parts(desc)
    if w_parts <= d_parts:
        return desc, ""
    kept = [p for p in re.split(r"\s*[,;]\s*", desc) if p.strip() and not _CLOTHES_RE.search(p)]
    return (", ".join(kept).strip(" ,.") or desc), wardrobe


def front_only_from_behind(desc: str) -> str:
    """What a person's front-only clothing looks like from behind, for the back view (the front view alone made the
    model put Mom's apron bib and its CHEF lettering on her back). "" when the look has nothing front-only."""
    d = str(desc or "")
    out = []
    if re.search(r"(?i)\baprons?\b", d):
        top = _TOP_RE.search(re.sub(r"(?i)[^,;]*\bapron\b[^,;]*", "", d))
        under = f"the back of the {top.group(1).lower()}" if top else "the back of the clothes"
        out.append(f"from behind the apron is only a thin strap around the neck and a bow tied at the small of the back, "
                   f"over {under}; the apron's bib and front are not seen")
    m = _FRONT_TEXT_RE.search(d)
    if m:
        out.append(f"the {m.group(1).strip(chr(39) + chr(34))} on the front is not seen from behind")
    return "; ".join(out)


def back_view_prompt(char_name: str, desc: str = "", archetype: str = "", *, style: str = "", details: str = "") -> str:
    """The full-body back view drawn from a reference picture of the same character, for the Step 12 Back button and
    the back panel of the 3-panel sheet. `desc` only tells the species apart. `style` empty: the art style of the
    reference picture. `details` (optional) is what the reference does not show, such as another outfit."""
    look = f"{style} style" if style else "art style, linework and shading"
    tail = f" Subject details: {details}." if details else ""
    if is_insect(char_name, desc, archetype):
        return (
            f"Keep the exact same insect ({char_name}) from the reference image — preserve the exact same shell colors, markings, halftone shading, black ink linework, and {look} — "
            "eye-level studio camera directly behind the insect standing on a flat neutral light-gray studio floor, facing away from the camera, "
            "looking from behind its tapered tail and folded wings toward the back of its head, flanked by its two huge bent hind jumping legs folded up in an inverted V on either side while its four smaller front walking legs rest forward under the body, "
            f"soft ground shadow on the studio floor, empty plain neutral light-gray backdrop, soft even studio lighting.{tail}"
        )
    _front, pos_back, _neg = anatomy_clauses(char_name, desc, archetype)
    if is_non_humanoid(char_name, desc, archetype):
        who, same = "animal/creature", "coat/fur/body colors and pattern, natural anatomy"
        if is_machine(char_name, desc, archetype):
            who, same = "machine", "body, parts, colors, markings"
    else:
        who, same = "character", "hair, body proportions, clothing colors, footwear"
    return (
        f"Keep the exact same {who} ({char_name}) from the reference image — identical {same}, and {look} — "
        f"rotated 180 degrees to show {pos_back}.{tail} Soft even studio lighting."
    )


# Where the camera is, asked of the local vision model: the back view is often not 180 degrees from the front (each
# 45-degree turn of the Angles app goes a little short or far, and four turns add up: a dog's back came out as a
# rear 3/4). Tried on Step 12 pictures, qwen2.5vl:7b told the straight backs (E) from the turned ones (D), in 1 s.
CAMERA_SIDES = {"A": "front", "B": "front 3/4", "C": "side", "D": "rear 3/4", "E": "directly behind"}
_CAMERA_Q = (
    "This is a character turnaround picture. Where is the camera relative to the character's body? Answer with one letter:\n"
    "A) directly in front (face fully visible)\n"
    "B) front three-quarter (face visible, body turned)\n"
    "C) exact side view (profile)\n"
    "D) rear three-quarter (back seen, body turned, side of head or face partly visible, body seen at an angle)\n"
    "E) directly behind (only the back, body straight away from camera, left and right sides look balanced)\n"
    "Answer with the letter only."
)
_VISION_KEYS = ("qwen2.5vl", "qwen2-vl", "llava", "llama3.2-vision", "minicpm-v")


def camera_side(image_path: Path, timeout: float = 60.0) -> str | None:
    """The letter of CAMERA_SIDES the local vision model sees, or None when it cannot be asked (Ollama not running, no
    vision model, an unreadable picture or answer): the caller then keeps the picture as drawn."""
    if not image_path.is_file() or image_path.stat().st_size < 100:
        return None
    raw = _ask_vision(image_path, _CAMERA_Q, 4, timeout=timeout)
    if raw is None:
        return None
    m = re.search(r"\b([A-E])\b", raw.strip().upper())
    return m.group(1) if m else None


# The hair as the front picture shows it, in words for every other view: told only "the same character", the turns
# restyled a woman's loose shoulder-length waves into a side sweep at 315 degrees, and her cast record said "hair
# pulled back", which the picture does not show. Asked once per front picture (kept in _hair.json beside it).
_HAIR_Q = ("Describe only this character's hair as it looks in the picture, in one short phrase of 8 to 16 words: length, "
           "colour, texture (straight, wavy, curly), how it falls or is styled, the parting, and any hat or cap worn on it. "
           "No other words.")
_NOT_THERE = re.compile(r"(?i),?\s*\b(?:no|without)\s+(?:hat|cap|hats|caps|parting|part|headwear)\b(?:\s+or\s+(?:hat|cap))?[^,.]*")
HAIR_FILE = "_hair.json"


def front_hair(front_png: Path) -> str:
    """The hair of the front picture in words ("dark brown, wavy, falls to shoulders, parted center"), or "" when it
    cannot be asked. What is not there ("no hat") is left out: a named thing is drawn."""
    if not front_png or not front_png.is_file() or front_png.stat().st_size < 100:
        return ""
    import hashlib
    key = hashlib.sha256(front_png.read_bytes()).hexdigest()[:16]
    store = front_png.parent / HAIR_FILE
    try:
        seen = json.loads(store.read_text(encoding="utf-8"))
        seen = seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        seen = {}
    row = seen.get(front_png.name)
    if isinstance(row, dict) and row.get("key") == key:
        return str(row.get("hair") or "")
    raw = _ask_vision(front_png, _HAIR_Q, 60, size=768)
    hair = _NOT_THERE.sub("", raw or "").strip(" .,;")
    hair = re.sub(r"\s+", " ", hair)[:200]
    if hair:
        seen[front_png.name] = {"key": key, "hair": hair}
        try:
            store.write_text(json.dumps(seen, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            log.warning("could not keep the hair of %s: %s", front_png.name, e)
    return hair


def without_hair(desc: str) -> str:
    """The description without its hair words ("..., hair pulled back, warm eyes" -> "..., warm eyes"): used where the
    front picture's hair is said instead."""
    parts = [p for p in re.split(r"(?<=[,;])\s*", str(desc or ""))]
    kept = [p for p in parts if not re.search(r"(?i)\b(?:hair|bangs|fringe|ponytail|pony tail|bun|braids?|curls|locks|bob)\b", p)]
    return re.sub(r"[,;]\s*$", "", " ".join(kept).strip()).strip()


def _ask_vision(image_path: Path, question: str, num_predict: int, *, size: int = 512, timeout: float = 60.0) -> str | None:
    """One answer of the local vision model about a picture, or None (no Ollama, no vision model, an error, or
    STUDIO_NO_VISION set: the tests never ask the real model)."""
    if os.environ.get("STUDIO_NO_VISION"):
        return None
    try:
        import io
        from PIL import Image
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as r:
            tags = json.loads(r.read().decode("utf-8", errors="replace"))
        models = [str(m.get("name") or "") for m in (tags.get("models") or []) if isinstance(m, dict)]
        vmodel = next((m for m in models if any(k in m.lower() for k in _VISION_KEYS)), "")
        if not vmodel:
            return None
        with Image.open(image_path) as im:
            small = im.convert("RGB")
            small.thumbnail((size, size))
        buf = io.BytesIO()
        small.save(buf, "PNG")
        payload = json.dumps({"model": vmodel, "prompt": question, "images": [base64.b64encode(buf.getvalue()).decode("ascii")],
                              "stream": False, "options": {"temperature": 0.0, "num_predict": num_predict}}).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=payload, method="POST",
                                     headers={"Content-Type": "application/json"})
        with gpu_line.asking(req, timeout, "Looking at a character picture", vmodel) as resp:
            return str(json.loads(resp.read().decode("utf-8", errors="replace")).get("response") or "").strip()
    except Exception as e:  # noqa: BLE001 - no answer is never a reason to stop drawing
        log.debug("vision question skipped for %s: %s", image_path.name, e)
        return None


def is_straight_back(image_path: Path) -> bool | None:
    """True: seen from directly behind; False: another angle (the vision model's letter is logged); None: not checked."""
    side = camera_side(image_path)
    if side is None:
        return None
    if side != "E":
        log.info("%s is not seen from directly behind: the vision model sees the %s", image_path.name, CAMERA_SIDES[side])
    return side == "E"


def check_panel_anatomy_ollama(
    image_path: Path,
    char_name: str,
    *,
    quadruped: bool,
    panel_label: str,
    insect: bool = False,
) -> tuple[bool, str]:
    """Optional fast local Ollama Vision QA check (qwen2.5vl:7b) for extra/missing limbs or stray props.

    Gracefully returns `(True, "skipped")` if Ollama isn't running or has no vision model installed,
    so generation is never blocked.
    """
    if not image_path.is_file() or image_path.stat().st_size < 100:
        return True, "skipped"
    try:
        req_tags = urllib.request.Request("http://127.0.0.1:11434/api/tags", method="GET")
        with urllib.request.urlopen(req_tags, timeout=1.5) as r:
            tags = json.loads(r.read().decode("utf-8", errors="replace"))
        models = [str(m.get("name") or "") for m in (tags.get("models") or []) if isinstance(m, dict)]
        vmodel = next(
            (m for m in models if any(k in m.lower() for k in ("qwen2.5vl", "qwen2-vl", "llava", "llama3.2-vision", "minicpm-v"))),
            "",
        )
        if not vmodel:
            return True, "no_vision_model"

        b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
        if insect:
            expected = (
                "a single natural insect with exactly 6 jointed legs, 2 antennae, 1 head, thorax, abdomen, and folded wings, "
                "resting horizontally with NO extra legs, NO missing antennae, NO humanoid arms/hands, and NO stray debris or props"
            )
        elif quadruped:
            expected = "a single 4-legged animal with exactly 4 legs, 1 head, 1 tail, and NO bowls, toys, furniture, or human hands"
        else:
            expected = (
                "a single standing character with exactly 2 arms, 2 hands, 2 legs, 2 feet, 1 head, holding NOTHING, "
                "and NO stray props, weapons, toys, or furniture"
            )
        qa_prompt = (
            f"Inspect this character turnaround image ({panel_label} of {char_name}). "
            f"It should show {expected}. "
            "Check strictly for: (1) extra or missing limbs/appendages/tails/heads, (2) unwanted held props/weapons/toys/bowls/furniture, "
            "(3) duplicate figures or split panels. "
            'Reply ONLY with JSON: {"ok": true, "issue": ""} or {"ok": false, "issue": "short description of defect"}.'
        )
        payload = json.dumps({
            "model": vmodel,
            "prompt": qa_prompt,
            "images": [b64],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0, "num_predict": 120},
        }).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with gpu_line.asking(req, 12, "Checking a character sheet", vmodel) as resp:
            outer = json.loads(resp.read().decode("utf-8", errors="replace"))
        raw = str(outer.get("response") or "").strip()
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return True, "unparseable"
        parsed = json.loads(m.group(0))
        ok = bool(parsed.get("ok", True))
        issue = str(parsed.get("issue") or "").strip()
        return ok, issue
    except Exception as e:
        log.debug("Ollama vision panel QA skipped: %s", e)
        return True, "skipped"


def deterministic_panel_seed(
    slug: str,
    char_key: str,
    outfit_id: str,
    style_id: str,
    panel_name: str,
    ref_paths: list[Path] | None = None,
    subject: str = "",
) -> int:
    """Compute a reproducible 31-bit seed from character identity, style, subject, and reference image bytes."""
    import hashlib

    h = hashlib.sha256()
    h.update(f"{slug}|{char_key}|{outfit_id}|{style_id}|{panel_name}|{subject}".encode("utf-8", errors="ignore"))
    for rp in ref_paths or []:
        if rp and rp.is_file():
            try:
                h.update(hashlib.sha256(rp.read_bytes()).digest())
            except OSError:
                h.update(str(rp).encode("utf-8", errors="ignore"))
    return (int.from_bytes(h.digest()[:4], "little") % 2_000_000_000) + 1


def _sample_corner_bg(im: Any) -> tuple[int, int, int]:
    """Median RGB of the four image corners so panel padding blends seamlessly into each panel's studio backdrop."""
    w, h = im.size
    pts = [(2, 2), (max(0, w - 3), 2), (2, max(0, h - 3)), (max(0, w - 3), max(0, h - 3))]
    cols = [im.getpixel(pt)[:3] for pt in pts]
    r = sorted(c[0] for c in cols)[len(cols) // 2]
    g = sorted(c[1] for c in cols)[len(cols) // 2]
    b = sorted(c[2] for c in cols)[len(cols) // 2]
    return (int(r), int(g), int(b))


def _smart_trim_horizontal_studio_bg(im: Any, target_aspect: float) -> Any:
    """If an image is wider than `target_aspect` (e.g. 1:1 studio render into a 530x1200 vertical slot),
    trim uniform studio backdrop columns from the left/right edges without ever clipping the centered character."""
    w, h = im.size
    if w <= 0 or h <= 0:
        return im
    cur_ar = w / float(h)
    if cur_ar <= target_aspect * 1.05:
        return im

    desired_w = max(1, int(round(h * target_aspect)))
    if desired_w >= w:
        return im

    bg = _sample_corner_bg(im)
    # Find horizontal bounding box of non-background pixels (ignoring faint studio floor shadows)
    min_x, max_x = w, -1
    step_y = max(1, h // 64)
    step_x = max(1, w // 128)
    y_start = int(h * 0.03)
    y_end = int(h * 0.92)
    for x in range(0, w, step_x):
        col_has_fg = False
        for y in range(y_start, y_end, step_y):
            r, g, b = im.getpixel((x, y))[:3]
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 64:
                col_has_fg = True
                break
        if col_has_fg:
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x

    if max_x <= min_x:
        # Fallback: center crop
        cx = w // 2
        x0 = max(0, cx - desired_w // 2)
        return im.crop((x0, 0, min(w, x0 + desired_w), h))

    fg_w = max_x - min_x + 1
    pad_fg = max(16, int(w * 0.04))
    crop_w = max(desired_w, fg_w + pad_fg * 2)
    crop_w = min(w, crop_w)
    fg_cx = (min_x + max_x) // 2
    x0 = max(0, min(w - crop_w, fg_cx - crop_w // 2))
    return im.crop((x0, 0, x0 + crop_w, h))


def compose_3panel_sheet(panel_paths: list[Path], out_png: Path, *, width: int = 1600, height: int = 1200) -> Path:
    """Stitch 3 individual character panels `[Portrait, Full Body Front, Full Body Back]` into a crisp 4:3 PNG sheet.

    Trims excess empty studio side-margins cleanly so vertical panels fill the 4:3 sheet without ugly letterbox bands,
    while never cropping appendages, paws, heads, or tails.
    """
    from PIL import Image, ImageDraw

    if len(panel_paths) != 3:
        raise ValueError("compose_3panel_sheet requires exactly 3 panel images")

    divider_w = 4
    panel_w = (width - divider_w * 2) // 3
    extra_w = width - (panel_w * 3 + divider_w * 2)

    loaded = [Image.open(p).convert("RGB") for p in panel_paths]
    try:
        canvas_bg = _sample_corner_bg(loaded[1])
        sheet = Image.new("RGB", (width, height), canvas_bg)
        draw = ImageDraw.Draw(sheet)

        x = 0
        for idx, im in enumerate(loaded):
            slot_w = panel_w + (extra_w if idx == 1 else 0)
            slot_ar = slot_w / float(height)
            trimmed = _smart_trim_horizontal_studio_bg(im, slot_ar)
            slot_bg = _sample_corner_bg(trimmed)
            slot = Image.new("RGB", (slot_w, height), slot_bg)

            scale = min(slot_w / float(trimmed.width), height / float(trimmed.height))
            new_w = max(1, int(round(trimmed.width * scale)))
            new_h = max(1, int(round(trimmed.height * scale)))
            resized = trimmed.resize((new_w, new_h), Image.Resampling.LANCZOS)

            ox = (slot_w - new_w) // 2
            # Anchor Panel 0 (close-up portrait) to the bottom edge so chest/shoulders sit flush
            # with zero gap underneath (never smear portrait fur/clothing into vertical stripes).
            oy = (height - new_h) if idx == 0 else (height - new_h) // 2

            def _row_is_bg(ry: int) -> bool:
                row_cols = [resized.getpixel((rx, ry))[:3] for rx in range(0, new_w, max(1, new_w // 32))]
                return all(
                    abs(c[0] - slot_bg[0]) + abs(c[1] - slot_bg[1]) + abs(c[2] - slot_bg[2]) <= 48
                    for c in row_cols
                )

            if oy > 0 and _row_is_bg(0):
                top_strip = resized.crop((0, 0, new_w, 1)).resize((slot_w, oy), Image.Resampling.BILINEAR)
                slot.paste(top_strip, (0, 0))
            bot_h = height - (oy + new_h)
            if bot_h > 0 and _row_is_bg(new_h - 1):
                # Only extend the bottom row if it is uniform studio backdrop (no foreground touching the edge)
                bot_strip = resized.crop((0, new_h - 1, new_w, new_h)).resize((slot_w, bot_h), Image.Resampling.BILINEAR)
                slot.paste(bot_strip, (0, oy + new_h))
            slot.paste(resized, (ox, oy))
            sheet.paste(slot, (x, 0))
            x += slot_w
            if idx < 2:
                div_col = (
                    max(0, canvas_bg[0] - 32),
                    max(0, canvas_bg[1] - 32),
                    max(0, canvas_bg[2] - 32),
                )
                draw.rectangle([x, 0, x + divider_w - 1, height - 1], fill=div_col)
                x += divider_w

        out_png.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_png, format="PNG")
    finally:
        for im in loaded:
            im.close()
    return out_png


# ------------------------------------------------------------------------------ one-canvas turnaround (Step 12)
VIEW_ORDER = ("front", "three_quarter", "profile", "back")


def compose_ring_sheet(paths: list[Path], out_png: Path, *, height: int = 900) -> Path:
    """The all-views picture built from the views already drawn (left to right, in ring order), each cropped to its
    figure and set on one ground line: drawn again in one pass, Rex got two tails, an extra ear and no side view."""
    import numpy as np
    from PIL import Image
    tiles = []
    for p in paths:
        with Image.open(p) as raw:
            im = raw.convert("RGB")
        dist = _figure_mask(np.asarray(im))
        cols = np.where((dist > 90).sum(axis=0) > max(3, im.height // 200))[0]
        if cols.size:
            pad = max(12, im.width // 40)
            im = im.crop((max(0, int(cols[0]) - pad), 0, min(im.width, int(cols[-1]) + 1 + pad), im.height))
        tiles.append(im.resize((max(1, round(im.width * height / im.height)), height)))
    gap = height // 20
    sheet = Image.new("RGB", (sum(t.width for t in tiles) + gap * (len(tiles) + 1), height + 2 * gap),
                      _sample_corner_bg(tiles[0]) if tiles else (225, 225, 228))
    x = gap
    for t in tiles:
        sheet.paste(t, (x, gap))
        x += t.width + gap
    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return out_png


def one_canvas_prompt(name: str, kind: str = "character", views: tuple[str, ...] = VIEW_ORDER) -> str:
    """The turnaround drawn in one picture, from the approved front view (image 1): the model draws every view in one
    pass, so the views share the same details, as a model sheet does. Tested 2026-12-10 on the robot short: 5 of 6
    canvases came out as four separate views of the same robot (same head, eye, body, arms and legs)."""
    # "machine" is also Step 09's kind for toys (Dot the rag doll, Max the action figure): the word drew a robot
    what = {"creature": "the creature", "animal": "the animal"}.get(kind, "the character")
    words = {"front": "facing the camera", "three_quarter": "turned three-quarters to the right",
             "profile": "in side profile facing right", "back": "seen from behind"}
    seq = ", ".join(words[v] for v in views if v in words)
    return (f"Model sheet: {name}, {what} from image 1, drawn {len(views)} times in one row, left to right: {seq}. "
            f"Every view keeps exactly the head, face, body, limbs, colours and clothes of image 1"
            + (", and each view is one single animal with one head, two ears, one tail and four legs, no more"
               if kind in ("animal", "creature") else "") + ". Same height, same "
            f"ground line, wide gaps between the views, plain light grey background, even studio light.")


def expression_sheet_prompt(name: str, kind: str = "character") -> str:
    """Step 11 expression & pose sheet in one picture from the front view (image 1). A machine has no face to act
    with: asked for "happy" and "sad", the one-eyed robot short's robot got two eyes, a smiling mouth and hair
    (2026-12-10), so everything but a person gets three full-body poses (four do not fit one canvas), each keeping exactly the parts of image 1; a person
    gets four expressions of the same head."""
    if kind == "quadruped":
        # a four-legged animal: the poses a person makes ("standing still, walking, sitting on the floor") and the word
        # "arms" drew Rex the dog as a dog-man standing upright with a human chest and hands
        return (f"Pose sheet: {name} from image 1, a real four-legged animal, full body, drawn three times in one row, "
                f"left to right: standing on all four paws, trotting side-on on all four paws, sitting on its haunches "
                f"with its front legs straight. Each figure is one single {name} on four legs with one tail, never "
                f"standing upright, no human body, no hands. Every pose keeps exactly the head, coat, body, colours and "
                f"what it wears in image 1; only the pose changes. Same size, wide gaps between the poses, plain light "
                f"grey background, even studio light.")
    if kind != "person":
        # an animal, creature or machine: poses (a "happy" robot or fox gets a human face, the same test). Simple
        # poses, and the limbs counted: "crouching low and reaching forward, mid-step" drew Bits with three feet and
        # three arms (2026-12-19).
        return (f"Pose sheet: {name} from image 1, full body, drawn three times in one row, left to right: standing "
                f"still, turned to the side and walking, sitting on the floor. Each figure is one single {name} with "
                f"exactly the same number of limbs as image 1, no more. Every pose keeps exactly the "
                f"head, eyes, body, limbs and colours of image 1; only the pose changes. Same size, wide gaps "
                f"between the poses, plain light grey background, even studio light.")
    return (f"Expression sheet: the head and shoulders of {name} from image 1, drawn four times in one row, left to "
            f"right: neutral, happy, sad, afraid. Every head keeps exactly the face, eyes, hair, colours and clothes "
            f"of image 1; only the expression changes. Same size, facing the camera, wide gaps between the heads, "
            f"plain light grey background, even studio light.")


QUADRUPED_POSES = ("standing on all four paws, side-on", "trotting side-on on all four paws",
                   # turned three-quarters: sitting face-on, Klein drew the genitals whatever the words said
                   "sitting upright like a well-trained dog, turned three-quarters to the left, its hind leg folded "
                   "along its side, front legs straight and close together, tail out of sight behind it")


PERSON_EXPRESSIONS = (
    ("neutral", "a calm, neutral face, mouth closed"),
    ("happy", "a big happy smile showing teeth, cheeks raised, eyes bright and crinkled"),
    ("sad", "sad: eyebrows raised in the middle, eyes teary and looking down, corners of the mouth turned down"),
    ("afraid", "afraid: eyes wide open, eyebrows raised high, mouth open in fright"),
)


def head_and_shoulders(front_png: Path, out_png: Path, frac: float = 0.36) -> Path:
    """The top of the figure in the front view (head and shoulders, 3:4), given to the drawing model so it copies that
    framing: with the full-body front view it drew Sam's expressions full body, whatever the words said."""
    import numpy as np
    from PIL import Image
    with Image.open(front_png) as raw:
        im = raw.convert("RGB")
    m = _figure_mask(np.asarray(im)) > 90
    rows = np.where(m.sum(axis=1) > max(3, im.width // 200))[0]
    if not rows.size:
        im.save(out_png)
        return out_png
    top, bottom = int(rows[0]), int(rows[-1])
    band_h = max(32, int((bottom - top) * frac))
    y0 = max(0, top - band_h // 12)
    y1 = min(im.height, y0 + band_h + band_h // 12)
    cols = np.where(m[y0:y1].sum(axis=0) > 2)[0]
    cx = int((cols[0] + cols[-1]) // 2) if cols.size else im.width // 2
    w = max(int((y1 - y0) * 3 / 4), int((cols[-1] - cols[0]) * 1.15) if cols.size else 0)
    x0 = max(0, min(im.width - w, cx - w // 2))
    im.crop((x0, y0, min(im.width, x0 + w), y1)).save(out_png)
    return out_png


def person_expression_prompt(name: str, expression: str) -> str:
    """One expression of a person's head, drawn on its own: four heads in one picture gave Sam a back of a head cut
    off at the edge for "happy" and four nearly equal faces (2026-12-19)."""
    return (f"Head and shoulders of {name} from image 1, facing the camera, {expression}. Exactly the same face, "
            f"hair, colours and clothes as image 1; only the expression changes. One single person, centred, plain "
            f"light grey studio background, even studio light.")


def quadruped_pose_prompt(name: str, pose: str, wears: str = "") -> str:
    """One pose of a four-legged animal, drawn on its own: three dogs drawn in one picture came out with a loose paw,
    two tails and a lost collar (Rex); one dog per picture came out right. Kept short: a longer
    "family film, underside covered in fur" sentence gave the trotting dog two heads ("smooth furry belly" and the
    tail round the paws keep a sitting dog decent)."""
    worn = f", wearing exactly what it wears in image 1 ({wears})" if wears else ", wearing exactly what it wears in image 1"
    return (f"{name} from image 1, a real four-legged animal, full body, {pose}{worn}. One single {name} with four "
            f"legs and one tail, never standing upright, no human body, no hands, smooth furry belly. Same head, coat "
            f"and colours as image 1. Plain light grey studio background, even studio light.")


def lineup_prompt(names: list[str], heights: list[str]) -> str:
    """Step 11 scale lineup: the cast side by side on one ground line, so every shot keeps their relative size."""
    who = "; ".join(f"{n} from image {i}" + (f" ({h})" if h else "") for i, (n, h) in enumerate(zip(names, heights), 1))
    return (f"Height line-up: {who}, standing side by side in one row on the same floor line, full body, facing the "
            f"camera, each exactly as in its image and at its true size next to the others. Plain light grey "
            f"background with faint horizontal height lines, even studio light.")


def split_views(png: Path, n: int = 4, *, min_gap_frac: float = 0.012) -> list[tuple[int, int]]:
    """The left and right edge of each figure on a plain-background canvas: columns that differ from the background
    colour (taken from the border) are figure, runs of background columns separate the figures. Returns up to the
    `n` widest figures, left to right; fewer means the model drew fewer views."""
    from PIL import Image, ImageChops, ImageStat

    im = Image.open(png).convert("RGB")
    w, h = im.size
    border = [im.getpixel((x, y)) for x in (0, w - 1) for y in range(0, h, max(1, h // 20))]
    bg = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    diff = ImageChops.difference(im, Image.new("RGB", (w, h), bg)).convert("L").point(lambda v: 255 if v > 28 else 0)
    # the upper 80% only: floor shadows under neighbouring figures join them into one (the robot's side and
    # three-quarter views read as one figure, 2026-12-10)
    top = int(h * 0.8)
    cols = [ImageStat.Stat(diff.crop((x, 0, x + 1, top))).mean[0] / 255.0 for x in range(w)]
    is_fig = [c > 0.015 for c in cols]
    runs: list[list[int]] = []
    x = 0
    while x < w:
        if is_fig[x]:
            x0 = x
            while x < w and is_fig[x]:
                x += 1
            runs.append([x0, x])
        else:
            x += 1
    # join runs split by a thin gap (an arm held away from the body)
    gap = max(2, int(w * min_gap_frac))
    merged: list[list[int]] = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < gap:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    merged = [r for r in merged if r[1] - r[0] >= w * 0.03]          # specks are not figures
    best = sorted(sorted(merged, key=lambda r: r[1] - r[0], reverse=True)[:n])
    return [(a, b) for a, b in best]


def crop_views(png: Path, spans: list[tuple[int, int]], pad_frac: float = 0.05) -> list[Any]:
    """Each figure cut out with a margin, at the canvas's full height (the shared ground line stays)."""
    from PIL import Image

    im = Image.open(png).convert("RGB")
    w, h = im.size
    pad = int(w * pad_frac)
    out = []
    for i, (a, b) in enumerate(spans):
        left = max(0, a - pad) if i == 0 else max((spans[i - 1][1] + a) // 2, a - pad)
        right = min(w, b + pad) if i == len(spans) - 1 else min((b + spans[i + 1][0]) // 2, b + pad)
        out.append(im.crop((left, 0, right, h)))
    return out


def expression_kind(kind: str, name: str = "", desc: str = "") -> str:
    """The sheet a character gets: "person" (four expressions of the head) for a person and for anything humanoid
    with a face (Dot the rag doll, Max the action figure: Step 09 files toys as "machine"), else the kind itself
    (three poses: an animal, a creature, a robot)."""
    if kind == "person" or (desc and not is_non_humanoid(name, desc) and re.search(r"(?i)\bface\b", desc)):
        return "person"
    if desc and is_quadruped(name, desc, ""):
        return "quadruped"                          # four-legged poses (Rex the dog)
    return kind


def expression_sheet_count(kind: str) -> int:
    """How many figures the Step 11 sheet holds: 4 heads for a person, 3 full-body poses for anything else."""
    return 4 if kind == "person" else 3
