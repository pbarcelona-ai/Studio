"""Anatomical constraint registry for image/video generation.

Diffusion models hallucinate extra anatomy (extra limbs, tails, ears, fingers, etc.)
unless explicitly constrained. This module provides a systematic way to inject
anatomical negative prompts based on detected subjects in the prompt.
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from typing import Dict, List, Set, Optional

# ─── Subject Type Definitions ──────────────────────────────────────────────

@dataclass(frozen=True)
class AnatomicalConstraints:
    """Canonical anatomy for a subject type."""
    subject_keywords: List[str]          # Keywords that trigger this constraint set
    standard_anatomy: Dict[str, int]     # body_part -> expected_count
    negative_prompts: List[str]          # Negative prompts to inject
    forbidden_patterns: List[str]        # Regex patterns that indicate anomalies
    singular_enforcement: bool = True    # Enforce singular subject when prompt uses singular
    # Subject counting: expected count for the primary subject
    expected_subject_count: int = 1
    # Keywords that should NOT appear in the scene (exclusions)
    exclude_subjects: List[str] = None  # e.g., ["human", "person", "people"] for city street


# ─── Master Registry ───────────────────────────────────────────────────────
# Ordered by specificity (most specific first). First match wins.

ANATOMICAL_REGISTRY: List[AnatomicalConstraints] = [
    # ─── Canines (fox, wolf, dog, coyote, jackal) ───
    AnatomicalConstraints(
        subject_keywords=["fox", "wolf", "dog", "coyote", "jackal", "dhole", "dingo"],
        standard_anatomy={
            "head": 1,
            "tail": 1,
            "ears": 2,
            "eyes": 2,
            "nose": 1,
            "mouth": 1,
            "front_legs": 2,
            "back_legs": 2,
            "front_paws": 2,
            "back_paws": 2,
            "toes_per_paw": 4,      # canines have 4 weight-bearing toes + dewclaw
        },
        negative_prompts=[
            "two tails", "double tail", "split tail", "bifurcated tail", "tail on each side",
            "three ears", "extra ear", "ear behind ear", "duplicated ear", "multiple ears",
            "three eyes", "extra eye", "two noses", "extra nose",
            "three front legs", "three back legs", "five legs", "six legs", "extra leg", "extra limb",
            "duplicated leg", "fused legs", "missing leg", "missing limb",
            "five toes on paw", "six toes on paw", "extra toe", "extra claw",
            "deformed paw", "malformed paw", "fused toes", "webbed paws",
            "asymmetrical face", "crooked jaw", "misaligned eyes",
            "mutation", "deformity", "malformed", "anatomical impossibility",
            "two heads", "double headed",
            # Subject count enforcement
            "two foxes", "multiple foxes", "several foxes", "many foxes", "pack of foxes",
            "two wolves", "multiple wolves", "pack of wolves",
            "two dogs", "multiple dogs", "several dogs",
            "two coyotes", "multiple coyotes",
        ],
        forbidden_patterns=[
            r"tail.*each side", r"ear.*behind.*ear", r"extra.*ear",
            r"three.*ear", r"double.*tail", r"split.*tail",
        ],
        expected_subject_count=1,
    ),

    # ─── Felines (cat, lion, tiger, leopard, cheetah, lynx, bobcat, puma) ───
    AnatomicalConstraints(
        subject_keywords=["cat", "kitten", "lion", "tiger", "leopard", "cheetah", "lynx", "bobcat", "puma", "cougar", "jaguar", "ocelot", "serval", "caracal"],
        standard_anatomy={
            "head": 1,
            "tail": 1,
            "ears": 2,
            "eyes": 2,
            "nose": 1,
            "mouth": 1,
            "front_legs": 2,
            "back_legs": 2,
            "front_paws": 2,
            "back_paws": 2,
            "toes_per_paw": 5,      # felines have 5 toes on front, 4 on back
        },
        negative_prompts=[
            "two tails", "double tail", "split tail", "bifurcated tail",
            "three ears", "extra ear", "ear behind ear", "duplicated ear",
            "three eyes", "extra eye", "two noses",
            "three front legs", "three back legs", "five legs", "six legs", "extra leg",
            "duplicated leg", "fused legs", "missing leg",
            "six toes on paw", "seven toes on paw", "extra toe", "extra claw",
            "deformed paw", "malformed paw", "fused toes",
            "asymmetrical face", "crooked jaw", "misaligned eyes",
            "mutation", "deformity", "malformed", "anatomical impossibility",
            "two heads",
        ],
        forbidden_patterns=[
            r"tail.*each side", r"ear.*behind.*ear", r"double.*tail",
        ],
        expected_subject_count=1,
    ),

    # ─── Equines (horse, pony, donkey, mule, zebra) ───
    AnatomicalConstraints(
        subject_keywords=["horse", "pony", "donkey", "mule", "zebra", "stallion", "mare", "foal", "colt", "filly"],
        standard_anatomy={
            "head": 1,
            "tail": 1,
            "ears": 2,
            "eyes": 2,
            "nostrils": 2,
            "mouth": 1,
            "front_legs": 2,
            "back_legs": 2,
            "hooves": 4,
        },
        negative_prompts=[
            "two tails", "double tail", "split tail",
            "three ears", "extra ear", "ear behind ear",
            "three eyes", "extra eye",
            "three front legs", "three back legs", "five legs", "extra leg",
            "duplicated leg", "fused legs", "missing leg",
            "split hoof", "extra hoof", "deformed hoof",
            "asymmetrical face", "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Humans (person, man, woman, child, boy, girl, human) ───
    AnatomicalConstraints(
        # only words that name a person: "character", "figure", "portrait", "face" and "hands" are said of beetles and foxes too
        subject_keywords=["person", "man", "woman", "child", "boy", "girl", "human", "people", "astronaut", "cosmonaut", "spacewalker", "space suit"],
        standard_anatomy={
            "head": 1,
            "face": 1,
            "eyes": 2,
            "ears": 2,
            "nose": 1,
            "mouth": 1,
            "arms": 2,
            "hands": 2,
            "fingers_per_hand": 5,
            "legs": 2,
            "feet": 2,
            "toes_per_foot": 5,
        },
        negative_prompts=[
            "three eyes", "extra eye", "one eye", "cyclops",
            "two noses", "extra nose", "no nose",
            "three ears", "extra ear", "missing ear", "pointed ears", "elf ears",
            "three arms", "extra arm", "four arms", "missing arm", "one arm",
            "three hands", "extra hand", "missing hand",
            "six fingers", "seven fingers", "eight fingers", "four fingers", "three fingers", "extra finger", "missing finger", "fused fingers", "webbed fingers", "deformed hand", "malformed hand", "claw hand",
            "three legs", "extra leg", "missing leg", "one leg",
            "three feet", "extra foot", "missing foot",
            "six toes", "extra toe", "fused toes", "webbed toes",
            "asymmetrical face", "crooked jaw", "misaligned eyes", "uneven eyes",
            "mutation", "deformity", "malformed", "anatomical impossibility",
            "two heads", "double headed", "conjoined",
        ],
        forbidden_patterns=[
            r"six.*finger", r"seven.*finger", r"extra.*finger", r"fused.*finger",
            r"three.*arm", r"extra.*arm", r"four.*arm",
            r"three.*leg", r"extra.*leg",
        ],
        expected_subject_count=1,
    ),

    # ─── Astronauts / Space-suited humans ───
    AnatomicalConstraints(
        subject_keywords=["astronaut", "cosmonaut", "spacewalker", "space suit", "spacesuit", "eva suit", "pressure suit"],
        standard_anatomy={
            "head": 1,
            "helmet": 1,        # Critical: astronaut MUST have helmet
            "visor": 1,
            "face": 1,          # Face inside helmet
            "eyes": 2,
            "ears": 2,
            "nose": 1,
            "mouth": 1,
            "arms": 2,
            "hands": 2,
            "fingers_per_hand": 5,
            "legs": 2,
            "feet": 2,
            "toes_per_foot": 5,
        },
        negative_prompts=[
            "no helmet", "missing helmet", "no visor", "exposed face in space", "face exposed to vacuum",
            "open helmet", "helmet off", "no spacesuit helmet", "bare head in space", "unhelmeted",
            "face visible in space", "no head protection", "uncovered head",
            "three arms", "extra arm", "four arms", "missing arm", "one arm",
            "six fingers", "seven fingers", "eight fingers", "four fingers", "three fingers", "extra finger", "missing finger", "fused fingers", "webbed fingers", "deformed hand", "malformed hand", "claw hand",
            "three legs", "extra leg", "missing leg", "one leg",
            "mutation", "deformity", "malformed", "anatomical impossibility",
            "two heads", "double headed", "conjoined",
            # Subject count
            "two astronauts", "multiple astronauts", "several astronauts",
        ],
        forbidden_patterns=[
            r"no helmet", r"missing helmet", r"exposed face", r"face.*space",
        ],
        expected_subject_count=1,
    ),

    # ─── Birds (bird, eagle, hawk, owl, raven, crow, sparrow, pigeon, dove, parrot, chicken, duck, swan) ───
    AnatomicalConstraints(
        subject_keywords=["bird", "eagle", "hawk", "owl", "raven", "crow", "sparrow", "pigeon", "dove", "parrot", "chicken", "duck", "swan", "goose", "flamingo", "peacock", "robin", "cardinal", "bluejay", "woodpecker", "hummingbird"],
        standard_anatomy={
            "head": 1,
            "beak": 1,
            "eyes": 2,
            "wings": 2,
            "legs": 2,
            "feet": 2,
            "toes_per_foot": 4,      # most birds have 4 toes (3 forward, 1 back)
            "tail": 1,
        },
        negative_prompts=[
            "two beaks", "extra beak", "deformed beak",
            "three eyes", "extra eye", "one eye",
            "three wings", "extra wing", "missing wing", "one wing",
            "three legs", "extra leg", "missing leg", "one leg",
            "three feet", "extra foot",
            "five toes", "six toes", "extra toe", "fused toes", "webbed feet",  # some birds have webbed feet but not all
            "mutation", "deformity", "malformed", "anatomical impossibility",
            "two heads", "double headed",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Bovines (cow, bull, ox, bison, buffalo, yak) ───
    AnatomicalConstraints(
        subject_keywords=["cow", "bull", "ox", "bison", "buffalo", "yak", "cattle", "steer", "heifer", "calf"],
        standard_anatomy={
            "head": 1,
            "tail": 1,
            "ears": 2,
            "eyes": 2,
            "horns": 2,
            "front_legs": 2,
            "back_legs": 2,
            "hooves": 4,
        },
        negative_prompts=[
            "two tails", "split tail",
            "three ears", "extra ear", "one ear",
            "three eyes", "extra eye",
            "three horns", "one horn", "extra horn", "deformed horn",
            "three front legs", "three back legs", "five legs", "extra leg",
            "missing leg", "fused legs",
            "split hoof", "extra hoof", "deformed hoof",
            "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Cervids (deer, elk, moose, reindeer, caribou, stag, doe, fawn) ───
    AnatomicalConstraints(
        subject_keywords=["deer", "elk", "moose", "reindeer", "caribou", "stag", "doe", "fawn", "antelope", "gazelle", "impala"],
        standard_anatomy={
            "head": 1,
            "tail": 1,
            "ears": 2,
            "eyes": 2,
            "antlers": 2,
            "front_legs": 2,
            "back_legs": 2,
            "hooves": 4,
        },
        negative_prompts=[
            "two tails", "split tail",
            "three ears", "extra ear",
            "three eyes", "extra eye",
            "three antlers", "one antler", "extra antler", "deformed antler", "asymmetrical antlers",
            "three front legs", "three back legs", "five legs", "extra leg",
            "missing leg", "fused legs",
            "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Reptiles (lizard, snake, turtle, crocodile, alligator, iguana, gecko, chameleon) ───
    AnatomicalConstraints(
        subject_keywords=["lizard", "snake", "turtle", "tortoise", "crocodile", "alligator", "caiman", "iguana", "gecko", "chameleon", "komodo", "monitor"],
        standard_anatomy={
            "head": 1,
            "eyes": 2,
            "legs": 4,      # snakes have 0 but we handle separately
            "tail": 1,
        },
        negative_prompts=[
            "two heads", "extra head",
            "three eyes", "extra eye",
            "extra leg", "missing leg", "five legs", "six legs",
            "two tails", "split tail",
            "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Vehicles/Transport (airship, spaceship, car, ship, plane, train) - no biological anatomy ───
    AnatomicalConstraints(
        subject_keywords=["airship", "spaceship", "spacecraft", "rocket", "satellite", "shuttle", "capsule",
                          "car", "automobile", "truck", "bus", "motorcycle", "bicycle", "train", "locomotive",
                          "ship", "boat", "submarine", "yacht", "sailboat", "vessel", "craft",
                          "plane", "airplane", "jet", "helicopter", "drone", "quadcopter",
                          "tank", "mech", "robot", "android", "mechanical", "machine"],
        standard_anatomy={},
        negative_prompts=[
            "biological", "organic", "flesh", "skin", "muscle", "bone", "blood",
            "eyes", "face", "head", "arms", "legs", "heart", "breathing",
            "living", "creature", "animal", "human", "person",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Molluscs (snail, slug): without an entry a snail scene fell to the scenery rule, whose negatives ban faces and
    # characters (full test 02a's Sheldon, 2026-12-17) ───
    AnatomicalConstraints(
        subject_keywords=["snail", "slug", "mollusc", "mollusk"],
        standard_anatomy={"shell": 1, "eye stalks": 2},
        negative_prompts=[
            "two shells", "extra shell", "extra eye stalk", "three eye stalks",
            "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Insects (insect, beetle, butterfly, moth, bee, wasp, ant, fly, dragonfly, grasshopper, spider) ───
    AnatomicalConstraints(
        subject_keywords=["insect", "beetle", "butterfly", "moth", "bee", "wasp", "ant", "fly", "dragonfly", "grasshopper", "mantis", "cricket", "spider", "arachnid", "scorpion",
                          "ladybug", "ladybird", "bumblebee"],
        standard_anatomy={
            "head": 1,
            "legs": 6,      # insects have 6, spiders have 8
            "wings": 2,     # or 4
            "antennae": 2,
            "eyes": 2,
        },
        negative_prompts=[
            "extra leg", "seven legs", "eight legs", "five legs",  # spiders have 8
            "three antennae", "extra antenna", "missing antenna",
            "four wings", "extra wing", "missing wing",  # varies by species
            "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Marine (fish, shark, whale, dolphin, seal, sea lion, octopus, squid, jellyfish) ───
    AnatomicalConstraints(
        subject_keywords=["fish", "shark", "whale", "dolphin", "porpoise", "seal", "sea lion", "walrus", "otter", "octopus", "squid", "jellyfish", "ray", "stingray", "eel", "salmon", "tuna", "clownfish"],
        standard_anatomy={
            "head": 1,
            "eyes": 2,
            "fins": 5,      # dorsal, caudal, anal, pectoral (2), pelvic (2)
            "tail": 1,
        },
        negative_prompts=[
            "two heads", "extra head",
            "three eyes", "extra eye",
            "extra fin", "missing fin", "deformed fin",
            "two tails", "split tail", "extra tail",
            "mutation", "deformity", "anatomical impossibility",
        ],
        forbidden_patterns=[],
        expected_subject_count=1,
    ),

    # ─── Scene/Environment (street, city, landscape, interior) - excludes humans unless specified ───
    # PLACED LAST: only matches when no specific subject (animal, vehicle, human) detected
    AnatomicalConstraints(
        subject_keywords=["street", "city", "urban", "alley", "boulevard", "avenue", "road", "highway", 
                          "landscape", "forest", "mountain", "ocean", "beach", "desert", "field", "meadow",
                          "interior", "room", "building", "house", "castle", "temple", "ruins",
                          "sky", "clouds", "sunset", "sunrise", "horizon", "panorama", "vista",
                          "market", "plaza", "square", "park", "garden", "courtyard"],
        standard_anatomy={},
        negative_prompts=[
            "person", "people", "human", "humans", "figure", "figures", "character", "characters",
            "man", "woman", "child", "boy", "girl", "crowd", "pedestrian", "pedestrians",
            "portrait", "face", "hand", "hands", "silhouette",
        ],
        forbidden_patterns=[],
        expected_subject_count=0,  # No primary subject expected
        exclude_subjects=["person", "people", "human", "figure", "character"],
    ),
]


# ─── Escape Hatch Keywords ─────────────────────────────────────────────────
# If any of these appear in the prompt, skip ALL anatomical constraints
# (user is intentionally creating non-standard anatomy)
ANATOMICAL_OPTOUT_KEYWORDS = [
    "alien", "extraterrestrial", "xenomorph", "mutant", "mutation",
    "fantasy creature", "mythical", "chimera", "hybrid", "cyborg",
    "robot", "android", "mechanical", "machine", "construct",
    "eldritch", "lovecraftian", "abomination", "monstrosity",
    "extra arms", "extra legs", "four arms", "six arms", "eight arms",
    "extra eyes", "three eyes", "four eyes", "many eyes",
    "two heads", "three heads", "multiple heads",
    "two tails", "three tails", "multiple tails",
    "extra fingers", "six fingers", "claws instead of hands",
    "tentacles", "wings instead of arms", "no legs", "no arms",
    "non-human anatomy", "alien anatomy", "impossible anatomy",
    "surreal", "abstract", "stylized", "cartoonish", "exaggerated",
    "deformed by design", "intentionally malformed",
]

def _word_re(kw: str) -> re.Pattern[str]:
    """A keyword as whole word(s), plural allowed: "ant" finds "ants" but not "giant" or "plant"; "man" not "many"."""
    return re.compile(r"\b" + re.escape(kw.lower()) + r"(?:s|es)?\b")


_OPTOUT_RES = [_word_re(kw) for kw in ANATOMICAL_OPTOUT_KEYWORDS]


def _has_anatomical_optout(prompt: str) -> bool:
    """Check if prompt explicitly opts out of standard anatomical constraints (whole words only)."""
    prompt_lower = prompt.lower()
    return any(rx.search(prompt_lower) for rx in _OPTOUT_RES)


# ─── Detection & Application Functions ──────────────────────────────────────

# Pre-compile keyword sets for fast lookup
_SUBJECT_KEYWORD_MAP: Dict[str, AnatomicalConstraints] = {}
for constraints in ANATOMICAL_REGISTRY:
    for kw in constraints.subject_keywords:
        _SUBJECT_KEYWORD_MAP[kw.lower()] = constraints


_SUBJECT_KEYWORD_RES = [(_word_re(kw), c) for kw, c in _SUBJECT_KEYWORD_MAP.items()]


def _first_named_subject(prompt_lower: str) -> Optional[AnatomicalConstraints]:
    """The subject the prompt names first (whole words): a prompt leads with its subject, so "a beetle ... a snail ...
    a character" is a beetle. Before, the registry's order decided and any substring counted ("giant" was an ant)."""
    best: tuple[int, Optional[AnatomicalConstraints]] = (len(prompt_lower) + 1, None)
    living: tuple[int, Optional[AnatomicalConstraints]] = (len(prompt_lower) + 1, None)
    for rx, constraints in _SUBJECT_KEYWORD_RES:
        m = rx.search(prompt_lower)
        if m and m.start() < best[0]:
            best = (m.start(), constraints)
        if m and constraints.standard_anatomy and m.start() < living[0]:
            living = (m.start(), constraints)
    # A lifeless subject (vehicle, scenery: no anatomy, negatives that ban faces and creatures) leads only when nothing
    # living is named anywhere: "a truck ... and Bix, a beetle" is a beetle scene, or its negatives remove the beetle
    # (full test 02a, 2026-12-17)
    if best[1] is not None and not best[1].standard_anatomy and living[1] is not None:
        return living[1]
    return best[1]


def build_anatomical_negatives(prompt: str, existing_negative: str = "") -> str:
    """Build combined negative prompt including anatomical constraints for detected subjects."""
    # Check for opt-out first
    if _has_anatomical_optout(prompt):
        return existing_negative  # No anatomical constraints applied
    
    constraints = detect_subject_type(prompt)
    if not constraints:
        return existing_negative

    # Combine existing negative with anatomical negatives
    parts = []
    if existing_negative:
        parts.append(existing_negative)
    parts.extend(constraints.negative_prompts)

    # Deduplicate while preserving order
    seen = set()
    result = []
    for p in parts:
        p_lower = p.lower().strip()
        if p_lower not in seen:
            seen.add(p_lower)
            result.append(p)

    return ", ".join(result)


def get_anatomical_constraints(prompt: str) -> Optional[AnatomicalConstraints]:
    """Get the full anatomical constraints for a prompt's detected subject."""
    return detect_subject_type(prompt)


# ─── Custom Anatomy Registry ────────────────────────────────────────────────
# For recurring non-standard characters (aliens, fantasy races, etc.)
# Users can register custom anatomy profiles

_CUSTOM_ANATOMY_REGISTRY: Dict[str, AnatomicalConstraints] = {}

def register_custom_anatomy(name: str, constraints: AnatomicalConstraints) -> None:
    """Register a custom anatomy profile for a named character/race.
    Usage: register_custom_anatomy("xenomorph", AnatomicalConstraints(...))"""
    _CUSTOM_ANATOMY_REGISTRY[name.lower()] = constraints


def detect_custom_anatomy(prompt: str) -> Optional[AnatomicalConstraints]:
    """Check if prompt references a registered custom anatomy."""
    prompt_lower = prompt.lower()
    for name, constraints in _CUSTOM_ANATOMY_REGISTRY.items():
        if name in prompt_lower:
            return constraints
    return None


def detect_subject_type(prompt: str) -> Optional[AnatomicalConstraints]:
    """Detect the primary subject type from a prompt. Returns constraints or None."""
    # First check for explicit opt-out
    if _has_anatomical_optout(prompt):
        return None  # Skip all anatomical constraints
    
    # Check for registered custom anatomy
    custom = detect_custom_anatomy(prompt)
    if custom:
        return custom
    
    return _first_named_subject(prompt.lower())


# ─── Validation Helper ──────────────────────────────────────────────────────

def validate_image_anatomy(prompt: str, description: str) -> List[str]:
    """Validate an image description against anatomical constraints for the prompt's subject.
    Returns list of violations (empty if all good)."""
    constraints = detect_subject_type(prompt)
    if not constraints:
        return []

    violations = []
    desc_lower = description.lower()

    # Check for forbidden patterns
    for pattern in constraints.forbidden_patterns:
        if re.search(pattern, desc_lower):
            violations.append(f"Forbidden pattern detected: {pattern}")

    # Check standard anatomy counts (basic keyword presence check)
    # This is a simple heuristic - a full check would need a vision model
    anatomy_keywords = {
        "tail": ["tail", "tails"],
        "ear": ["ear", "ears"],
        "eye": ["eye", "eyes"],
        "leg": ["leg", "legs", "limb", "limbs"],
        "arm": ["arm", "arms"],
        "hand": ["hand", "hands"],
        "finger": ["finger", "fingers"],
        "toe": ["toe", "toes"],
        "wing": ["wing", "wings"],
        "head": ["head", "heads"],
    }

    for part, keywords in anatomy_keywords.items():
        expected = constraints.standard_anatomy.get(part)
        if expected is None:
            continue
        # Count mentions in description (very rough heuristic)
        count = sum(desc_lower.count(kw) for kw in keywords)
        if count > expected * 2:  # Allow some redundancy in description
            violations.append(f"Possible extra {part}: description mentions {count}x but expected {expected}")

    return violations