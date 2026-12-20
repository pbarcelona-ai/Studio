"""Audit a video prompt before a video model (Wan) renders it, and fix what can be fixed.

A video model fills anything a prompt leaves open with things of its own: people walk in, a cut to another place, a
sign with gibberish text, a second copy of the hero, a cup that melts into the hand. The auditor:

  1. Removes what makes the model invent: cuts / montages / flashbacks (a second shot inside the clip), quality-tag
     filler ("masterpiece, 8k, trending"), sound cues for a silent model, text on screen.
  2. Flags what it cannot fix safely (crowds and extra people the shot does not have, things described as gone, too
     many actions for the clip's length), so the reason a clip went wrong is on record.
  3. Adds a SCENE LOCK: only the shot's characters, once each; nothing enters, appears or vanishes; one continuous shot.
  4. Adds PHYSICS detail for each kind of motion it finds (walking, running, jumping, throwing, holding, liquids, fire,
     cloth and hair, flight, vehicles, sitting, doors, four-legged animals), plus general rules (gravity, contact,
     constant size, shape and count, no morphing).
  5. Holds the prompt to the Prompt Library's formula (prompt_formulas.py): Image to Video for a clip that starts from a
     picture, Text to Video for one made from words. Camera, pace and protection list are added when missing; the
     subject's action and what moves around it are only flagged, never invented.

audit_video_prompt() is deterministic (no AI call) and idempotent: auditing an audited prompt changes nothing.
"""
from __future__ import annotations

import re
from typing import Any

from . import prompt_formulas

LOCK_TAG = "SCENE LOCK:"
PHYSICS_TAG = "PHYSICS:"
# Wan's umT5 text encoder reads 512 tokens; the rest of a prompt is ignored. Stay a little under it.
WAN_TOKENS = 512
TOKEN_BUDGET = 500


def approx_tokens(text: str) -> int:
    """About how many T5 tokens a prompt is (the same estimate as single_prompts.approx_tokens)."""
    return round(max(len(text.split()) * 1.35, len(text) / 4.2))

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_CUT = re.compile(r"\b(?:cut(?:s)?\s+to|smash\s+cut|jump\s+cut\s+to|cross[- ]?fade|dissolve\s+to|fade\s+to|transition(?:s)?\s+to"
                  r"|montage|flashback|meanwhile|later\s+that|next\s+scene|in\s+the\s+next\s+shot|split[- ]screen"
                  r"|we\s+then\s+see|the\s+scene\s+changes|time[- ]lapse)\b", re.IGNORECASE)
_NO_CUT_RULE = re.compile(r"\b(?:no|zero|without|avoid\w*)\b[^.]{0,40}\b(?:cuts?|jump\s+cuts?|transitions?)\b", re.IGNORECASE)
_FILLER = re.compile(r",?\s*\b(?:masterpiece|best\s+quality|ultra[- ]?detailed|highly\s+detailed|hyper[- ]?realistic|8k|4k|uhd|"
                     r"trending\s+on\s+artstation|award[- ]winning|octane\s+render|unreal\s+engine\s*\d*|epic\s+composition)\b",
                     re.IGNORECASE)
# "AUDIO: birdsong" to the end of its line, at the start of a line or after a sentence.
_AUDIO = re.compile(r"(?:^|(?<=[.!?])\s*)\b(?:AUDIO|SOUND|SFX|MUSIC|FOLEY)\s*:.*$", re.IGNORECASE | re.MULTILINE)
_TEXT_ON_SCREEN = re.compile(r"\b(?:sign|banner|caption|title\s+card|subtitles?|label|poster|headline|logo)\s+(?:that\s+)?"
                             r"(?:reads?|reading|says|saying|with\s+the\s+words?)\b|\bthe\s+words?\s+[\"“]", re.IGNORECASE)
_CROWD = re.compile(r"\b(?:crowd|crowds|people|passers?[- ]by|onlookers|bystanders|audience|villagers|townsfolk|others|everyone"
                    r"|a\s+group\s+of|a\s+few\s+\w+s|several\s+\w+s|many\s+\w+s|dozens?\s+of|hundreds?\s+of)\b", re.IGNORECASE)
_APPEAR = re.compile(r"\b(?:appear(?:s|ing)?|emerg(?:es|ing)|materializ(?:es|ing)|pops?\s+into\s+view|comes?\s+into\s+(?:view|frame)"
                     r"|enter(?:s|ing)\s+(?:the\s+)?frame|arriv(?:es|ing)|walks?\s+in(?:to\s+(?:the\s+)?frame)?|steps?\s+into\s+frame"
                     r"|vanish(?:es|ing)?|disappear(?:s|ing)?|transform(?:s|ing)?\s+into|turns?\s+into|morph(?:s|ing)?)\b", re.IGNORECASE)
_GONE = re.compile(r"\b(?:is|are)\s+(?:\w+\s+)?(?:gone|absent|missing)\b|\bno\s+longer\s+(?:there|visible|in\s+(?:the\s+)?frame)\b",
                   re.IGNORECASE)
_REPEATS = re.compile(r"^\s*ESSENTIAL\s+SEQUENCE\s*:", re.IGNORECASE)
# The beat template's general physics sentences, said again in detail by the PHYSICS line.
_TEMPLATE_PHYSICS = re.compile(r"\s*(?:Keep hands, feet, and solid props physically grounded[^.\n]*\.|"
                               r"Secondary motion \(hair, fabric, props\) settles naturally under gravity\.)")
_AVOID_LIST = re.compile(r"\.?\s*Avoid\s*:[^\n]*", re.IGNORECASE)
# A rule sentence, not a description: "Avoid: extra people", "No jump cuts", "zero sliding".
_RULE = re.compile(r"^\s*(?:avoid|no|never|zero|without|do\s+not|don't|keep|preserve|style|essential\s+sequence)\b"
                   r"|\b(?:avoid|zero|never)\b\s*:?", re.IGNORECASE)
_ACTION_VERB = re.compile(r"\b(?:then|and\s+then|after\s+that|afterwards|next|finally|before\s+\w+ing)\b", re.IGNORECASE)
_CAMERA = re.compile(r"\b(?:locked[- ]camera|static\s+camera|camera\s+(?:pans?|tilts?|dollies|pushes|pulls|tracks|orbits|cranes|moves|holds)"
                     r"|pan(?:s)?\s+(?:left|right)|dolly|push(?:es)?\s+in|pull(?:s)?\s+back|tracking\s+shot|zoom(?:s)?\s+(?:in|out)"
                     r"|orbit|crane)\b", re.IGNORECASE)

# (name, pattern, physics sentence) in priority order: the first few that match are added.
_PHYSICS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("jump", re.compile(r"\b(?:jump\w*|leap\w*|hop\w*|pounc\w*|spring(?:s|ing)?|sprang|vault\w*|bounc\w*)\b", re.I),
     "A jump loads first (knees bend, body crouches), pushes off the ground, follows one smooth arc under gravity, and the "
     "knees bend again to absorb the landing."),
    ("fall", re.compile(r"\b(?:fall\w*|fell|tumbl\w*|trip\w*|drop\w*|collaps\w*|slip\w*)\b", re.I),
     "Falling things accelerate downward under gravity, hit the ground, and stop or bounce once, smaller each time; nothing "
     "floats or hangs in the air."),
    # not "rain runs down the glass" (liquid flowing: the liquid rule covers it)
    # "run", not "rung" (a ladder rung picked the running rule; the keeper's legs strode through the stairs)
    ("run", re.compile(r"\b(?:run(?:s|ning|ner|ners)?\b(?!\s+(?:down|along|off|over|through|out|across\s+the\s+glass))|ran|sprint\w*|dash\w*|chas\w*|rac(?:e|es|ing)|flee\w*|fled|gallop\w*|charg(?:e|es|ing))\b", re.I),
     "Running: the body leans into the run, arms swing opposite to the legs, both feet leave the ground mid-stride, and each "
     "foot lands under the body."),
    ("walk", re.compile(r"\b(?:walk\w*|step\w*|strid\w*|strode|stroll\w*|march\w*|wander\w*|pac(?:e|es|ing)|trot\w*|tiptoe\w*|"
                        r"limp\w*|shuffl\w*|approach\w*|cross(?:es|ing)\b)", re.I),
     "Walking: each foot plants and takes the weight before the other lifts, hips and shoulders sway in opposition, and feet "
     "never slide on the ground."),
    # an object leaving a hand or foot: not "each wave hit" or "swings his shoulder" (both picked this rule, and its
    # sentence drew a man throwing a ball into an empty storm shot; Hollywood lighthouse short)
    ("throw", re.compile(r"\b(?:throw\w*|threw|toss\w*|catch(?:es|ing)?\s+(?:a|an|the|it|his|her)\b"
                         # "catching the low sun" is light on a surface, not a catch (robot short)
                         r"(?!\s+(?:\w+\s+)?(?:sun|light|glow|gleam|glint|eye|breath|edge|wind|rain|shadow))|caught\s+(?:a|an|the|it)\b|"
                         r"kick(?:s|ed|ing)?\s+(?:a|an|the|it|his|her)\b|"
                         r"(?:swing\w*|swung)\s+(?:a|an|the|his|her)\s+(?:bat|club|sword|racket|racquet|axe|hammer|stick|"
                         r"rope|lasso|bag|sack)\b|launch\w*\s+(?:a|an|the|it)\b)", re.I),
     "A thrown or kicked object leaves the hand or foot only after contact, travels one smooth arc, keeps its size and shape, "
     "and spins at a steady rate."),
    # "holds the dusk light" / "holds still" hold nothing; "reaches toward the stem" is not a grip (the robot pulled
    # the sunflower out of its pot)
    ("hold", re.compile(r"\b(?:hold(?:s|ing)?\b(?!\s+(?:still|steady|firm|back|on\b|its\s+ground|(?:the|a|its|his|her)\s+"
                        r"(?:\w+\s+)?(?:light|gaze|pose|position|frame|beat|silence|breath|look|stare)))|held|grab\w*|grip\w*|carr(?:y|ies|ying|ied)|lift\w*|pick\w*\s+up|pull\w*|push\w*(?!\s+in\b)|"
                        r"hand(?:s|ed)?\s+(?:over|to)|reach\w*\s+(?:for|into|out\s+for)\b|tak(?:e|es|ing)\s+the|places?\b|puts?\b|drag\w*|"
                        r"flip\w*|pages?|turn(?:s|ing)?\s+(?:the\s+)?pages?|tug\w*|hug\w*|"
                        # a hand waving, not a wave of water ("with each wave hit" put a hand into the storm)
                        r"wav(?:es|ed|ing)\s+(?:at|to|goodbye|hello|back|a|an|the|his|her|their)\b)", re.I),
     # names no new object: "hands close around an object" put a second, invented object in the free hand
     "What is held stays in the same hand, moves with it, keeps its shape and never passes through the fingers."),
    # Liquid, fire and doors are chosen by an action on them, never by their mere presence: "rain lashing the windows",
    # "holding a brass lantern" or "a lake" picked these rules, and Wan, which reads the rule sentences as more scene,
    # filled the clip with splashes, flames and smoke (Hollywood test, single prompts). Their sentences name nothing new.
    ("liquid", re.compile(r"\b(?:pour\w*|splash(?:es|ing)?|drink\w*|drank|sip\w*|gulp\w*|spill\w*|drip\w*|swim\w*|swam|"
                          r"wad(?:e|es|ing)|stir\w*)\b|\b(?:rain\w*|water|tears?|wine|tea|coffee|milk)\s+(?:runs?|falls?|streams?|"
                          r"trickles?|drips?|flows?|pours?|rolls?)\b|\b(?:lands?|landing|landed|falls?|fell|jumps?|leaps?|div(?:e|es|ing)|"
                          r"dove|steps?|plunges?)\s+in(?:to)?\s+(?:the\s+|a\s+)?(?:stream|water|pool|river|lake|sea|ocean|puddle|pond|"
                          r"bath|creek)\b", re.I),
     "Liquid moves only where the action moves it, falls under gravity and keeps its amount."),
    ("fire", re.compile(r"\b(?:ignit\w*|light(?:s|ing)?\s+(?:a|the|his|her|their)\s+\w+|blow(?:s|ing)?\s+out|blew\s+out|"
                        r"bursts?\s+into\s+flames?|catch(?:es)?\s+fire|caught\s+fire|"
                        # flicker only of a flame: "the neon sign flickers" / "the lights flicker" drew fire (Diner test)
                        r"(?:flame|fire|candle|torch|lantern|campfire|match|wick|ember)\w*\s+(?:\w+\s+){0,2}flicker\w*|"
                        r"flicker\w*\s+(?:\w+\s+){0,2}(?:flame|fire|candle|torch|campfire|ember)\w*)\b", re.I),
     "Existing flames flicker gently in place and keep their size."),
    # hair only when the shot has hair to move: "Hair and clothing trail..." grew long streaming hair on a capped,
    # short-haired keeper (Wan draws every noun of the prompt)
    ("hair", re.compile(r"\b(?:hair\w*|braid\w*|ponytail\w*|curls?|locks|fur|mane|tail|beard)\b", re.I),
     "Hair and fur move with the head and body and settle after the motion stops."),
    ("cloth", re.compile(r"\b(?:cape|cloak|coat|dress|skirt|scarf|flag|curtain\w*|sail\w*|ribbon\w*|robe\w*|apron|"
                         r"banner)\b", re.I),     # wind alone moved the robot short's sunflower: no cloth to name
     "Clothing and fabric trail behind the motion that moves them and settle after it stops."),
    ("fly", re.compile(r"\b(?:fl(?:y|ies|ying|ew)|soar\w*|glid\w*|hover\w*|wings?|flutter\w*|flap\w*|swoop\w*|bird\w*|"
                       r"butterfl\w*|bee|bees|crows?|ravens?|gulls?|seagulls?|pigeons?|doves?|sparrows?|owls?|hawks?|"
                       r"eagles?|geese|goose|ducks?|bats?|(?:birds?|crows?|gulls?|flock)\s+wheel\w*)\b", re.I),
     "Wings beat in a steady rhythm with lift balancing weight; the body bobs slightly with each beat and banks into turns."),
    ("rail_train", re.compile(r"\b(?:train|trains|locomotive|steam\s+engine|railcar|boxcar|subway|tram|trolley)\b", re.I),
     "Heavy steel train wheels remain firmly locked on the iron rails at all times, gliding smoothly in one steady "
     "horizontal forward direction with zero vertical bounce, jumping, lifting, or reversing."),
    ("vehicle", re.compile(r"\b(?:car|cars|truck|bus|bike|bicycle|motorcycle|cart|wagon|boat|ship|canoe|carriage|"
                           # a vehicle's wheels, not "crows wheel in slow circles" (the verb drew a car onto the
                           # robot short's rooftop, doors opening)
                           r"(?:the|its|front|rear|back|four|two|steering|spinning)\s+wheels?|wheels?\s+(?:turn|spin|"
                           r"roll|squeal|lock|skid)\w*|sled|skateboard)\b", re.I),
     "Vehicles stay on the ground or water, wheels turn at the speed the vehicle moves, and the vehicle leans and slows "
     "with momentum, never stopping instantly."),
    ("sit", re.compile(r"\b(?:sit\w*|sat|kneel\w*|knelt|crouch\w*|lie|lies|lying|lay|lean\w*|stand(?:s|ing)?\s+up|"
                       r"get(?:s)?\s+up|rises?|bend\w*|flop\w*|slump\w*|plop\w*|sprawl\w*|rest(?:s|ing)?|curl\w*\s+up|"
                       r"sigh\w*)\b", re.I),
     "Sitting, kneeling and standing up shift the weight through the hands, knees and feet; the chair or ground takes "
     "the weight and nothing hovers above it."),
    # an action on a door, not the word "window" or "close" in "close-up"
    ("door", re.compile(r"\b(?:open(?:s|ed|ing)?|clos(?:e|es|ed|ing)(?![- ]?ups?\b)|slam\w*|unlock\w*|knock\w*|swings?\s+open)\b"
                        r"(?=[^.]{0,40}\b(?:door|gate|lid|drawer|hatch|shutter|box|chest)\b)|"
                        r"\b(?:door|gate|lid|drawer|hatch)\w*\s+(?:opens?|closes?|slams?|swings?)\b", re.I),
     # names no hand: "only when a hand pushes it" put a person beside the Diner's self-opening spacecraft hatch
     "A door, lid or hatch swings smoothly on its hinge and stops at its frame."),
    ("animal", re.compile(r"\b(?:fox|dog|cat|horse|rabbit|bunny|mouse|mice|deer|wolf|bear|lion|tiger|pony|squirrel|cow|sheep|"
                          r"goat|pig|puppy|kitten|frog|duck|hen|chicken|paws?|hoof|hooves|snout|muzzle)\b", re.I),
     "Four-legged animals move with a real gait: each paw plants and pushes off, the spine flexes with each stride, and "
     "the head stays steady."),
)
_ANIMAL_WORD = re.compile(r"(?i)\b(?:fox|dog|puppy|cat|kitten|bird|crow|raven|owl|hawk|eagle|gull|horse|pony|rabbit|"
                          r"deer|mouse|rat|panther|tiger|lion|bear|wolf|squirrel|cow|pig|sheep|goat|chicken|duck|goose|"
                          r"fish|whale|dolphin|snake|frog|insect|bee|butterfly|animal|creature|beast)s?\b")
_VEHICLE_WORD = re.compile(r"(?i)\b(?:car|cars|truck|van|bus|taxi|cab|jeep|bike|bicycle|motorcycle|scooter|cart|wagon|"
                           r"carriage|tractor|train|tram|boat|ship|vessel|ferry|yacht|canoe|kayak|raft|plane|"
                           r"aircraft|helicopter|spaceship|starship|rocket|sled|sleigh|skateboard)s?\b")
# what can move in a shot: the shot list's "motion" field (shot_list.MOTION_KINDS) names these
PHYSICS_KINDS = ("jump", "fall", "run", "walk", "throw", "hold", "liquid", "fire", "hair", "cloth", "fly", "rail_train",
                 "vehicle", "sit", "door", "animal")
_GENERAL_PHYSICS = ("Real physics: gravity, weight and momentum; contact before movement; solid things never pass through "
                    "each other; every object keeps its size, shape, colour and count; bodies keep their anatomy (two arms, "
                    "two legs, five fingers); shadows follow what casts them; nothing morphs, appears or vanishes.")
# a shot with nobody in it: no arms, legs or fingers named (the model draws every noun: a man walked into the storm)
# a sound sentence that also shows a movement keeps it ("The door slams shut" is seen)
_MOVES_VISIBLY = re.compile(r"(?i)\b(?:slams?\s+shut|shatters?|explod\w*|bursts?|collaps\w*|falls?|crash(?:es)?\s+(?:into|down|through)|"
                            r"swings?|opens?|closes?|knocks?\s+over|topples?)\b")
_GENERAL_PHYSICS_EMPTY = ("Real physics: gravity, weight and momentum; solid things never pass through each other; every "
                          "object keeps its size, shape, colour and count; shadows follow what casts them; nothing morphs, "
                          "appears or vanishes.")
# sentences that are only sound ("The iron creaks audibly. The wind in the shaft sustains a long hollow note."): this
# model makes no sound and draws them (a white cloth flew past the keeper on the "wind")
_SOUND_SENTENCE = re.compile(r"(?i)\b(?:audibl\w*|creak\w*|\bnotes?\b|hum(?:s|med|ming)?\b|echo\w*|whistl\w*|moan\w*|"
                             r"rumbl\w*|thud\w*|clang\w*|clank\w*|hiss\w*|sound\w*|nois\w*|heard|hears?\b|silen\w*|"
                             r"ring(?:s|ing)?\s+out|beep\w*|buzz\w*|squeak\w*|groan\w*|wail\w*|shriek\w*|thunder\w*|"
                             r"crackl\w*|rattl\w*|whispers?\b|murmur\w*|footsteps?\s+(?:echo|ring|sound))\b")
_CONTACT = (
    (re.compile(r"(?i)\b((?:swings?|drives?|slams?|throws?|rams?|shoves?|smashes?)\s+(?:his|her|their|its)\s+(?:\w+\s+)?"
                r"(?:shoulder|body|weight|hip|back|elbow))\s+(?:hard\s+)?into\s+the\b"), r"\1 against the"),
)
# a small effect said so that it stays small: "breath fogs the glass in a white cloud" became a burst of steam
_SUBTLE = (
    (re.compile(r"(?i)\b(his|her|their|its)\s+breath\s+(?:fogs|mists|clouds|steams)\s+(the\s+[\w\s-]{1,30}?)\s+in\s+"
                r"(?:a|an)\s+[^.;]*?\b(?:cloud|plume|puff|patch)\b"), r"\1 breath leaves a faint, small mist on \2"),
    # "Her breath fogs in the cold": a huge white cloud filled the frame (fox short)
    (re.compile(r"(?i)\b(his|her|their|its)\s+breath\s+(?:fogs|mists|clouds|steams|plumes|puffs)\b(?!\s+the\s)"
                r"(?:\s+(?:in|into)\s+(?:the\s+)?(?:cold|frozen|icy|freezing|night|winter)\s+air|\s+in\s+the\s+cold)?"),
     lambda m: f"a faint wisp of {m.group(1).lower()} breath shows"),
    (re.compile(r"(?i)\bwater\s+drips\s+from\s+(the\s+[\w\s-]{1,30}?)\s+onto\b"), r"a few small drops fall from \1 onto"),
    # "Oil weeps in a thin dark line down the rust": oil ran from the robot's eyes and both arms (robot short)
    (re.compile(r"(?i)\b(oil|grease|fluid|coolant)\s+(?:weeps|oozes|leaks|bleeds|pours|gushes|streams)\s+(?:out\s+)?"
                r"(?:in\s+a\s+(?:thin\s+|single\s+)?(?:dark\s+)?(?:line|trickle|stream)\s+)?"),
     lambda m: f"a single thin line of dark {m.group(1).lower()} slowly runs "),
    # "wings locked": the birds froze in the sky (robot short)
    (re.compile(r"(?i)\bwings\s+locked\b"), "wings spread wide, gliding"),
    # "A single flake of rust shakes loose from its shoulder and drifts down": a stream of orange pieces and a colour
    # trail from the robot's neck; "a burst of sparks and rust flakes scatters outward": the same, bigger
    (re.compile(r"(?i)\b(?:a\s+single\s+)?flakes?\s+of\s+(?:[\w-]+\s+){0,2}?(rust|paint|ash|plaster)\s+(?:shakes?|falls?|drifts?|"
                r"breaks?|comes?)\s+(?:loose\s+)?from\s+(\w+\s+\w+)[^.;]*"), r"a tiny speck of \1 falls from \2"),
    (re.compile(r"(?i)\ba\s+(?:burst|shower|spray|cloud|explosion)\s+of\s+([\w\s-]{2,40}?)\s+(?:scatters?|bursts?|"
                r"sprays?|flies|fly|explodes?)\s+outward\b"), r"a few tiny \1 fall"),
)
_COLOURS = {"white", "black", "red", "grey", "gray", "silver", "golden", "gold", "brown", "blue", "green", "orange",
            "yellow", "pink", "purple", "spotted", "striped", "tawny", "ginger", "amber", "copper", "rust", "snowy"}
_STOCK_LINES = re.compile(
    r"(?i)[^.]*\bholds? the opening composition\b[^.]*\.|Hold the clean, readable ending pose[^.]*\.|FINAL HOLD|"
    r"Secondary motion \(hair, fabric, props\)[^.]*\.|Keep hands, feet, and solid props physically grounded\.|"
    r"Complete the motion cleanly\.|STYLE & CONSISTENCY RULES:[^\n]*")
_BIRD = re.compile(r"(?i)\b(?:birds?|crows?|ravens?|gulls?|seagulls?|pigeons?|doves?|sparrows?|owls?|hawks?|eagles?|"
                   r"geese|goose|ducks?|bats?|butterfl\w*|bees?|dragon\w*|fair(?:y|ies)|angels?|flock)\b")
_FLIES = re.compile(r"(?i)\b(?:fl(?:y|ies|ying|ew)|soar\w*|glid\w*|hover\w*|flutter\w*|flap\w*|swoop\w*|wings?)\b")


# not the shot's own words: the beat template's frame and the style's cadence
_NOT_OWN = re.compile(r"(?i)Animate the uploaded keyframe[^.]*\.(?:\d[^.]*\.)?|Use the uploaded image[^.]*\.|Preserve [^.]*\.|"
                      r"One continuous [^.]*\.|\d[\d.]*\s*[–-]\s*[\d.]+ seconds\s*—[^\n]*|Motion cadence:.*")


def _find(kind: str, message: str, words: str = "", fixed: bool = False) -> dict[str, Any]:
    return {"kind": kind, "message": message, "words": words.strip()[:120], "fixed": fixed}


def _strip_tagged(text: str) -> str:
    """Drop an earlier audit's SCENE LOCK / PHYSICS lines, so auditing twice gives the same prompt."""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith((LOCK_TAG, PHYSICS_TAG))]
    return "\n".join(lines).strip()


# The beat template's stage directions that show nothing (the timing headers stay): first to go when the prompt is
# too long for the lock and identities (fox short).
_TEMPLATE_FILLER = re.compile(
    r"[^.\n]*\b(?:holds?|hold) the opening composition, settles? weight naturally, and begins? the clear anticipation "
    r"cue before main movement\.\s*|Hold the clean, readable ending pose so the cut lands cleanly on the beat\.\s*|"
    r"Complete the motion cleanly\.\s*", re.I)


def has_speech(dialogue: Any) -> bool:
    """Whether a shot's dialogue field holds spoken words (not "none", "—", "(silent)")."""
    d = str(dialogue or "").strip()
    return bool(d) and not re.match(r"(?i)^[\s(\[]*(?:none|n/?a|no dialogue|silent|silence|[-—–]+)[\s)\].]*$", d)


def person_look(tok: str, name: str = "", limit: int = 110) -> str:
    """A person's look in a few words for a clip: who they are, hair, the main garments ("a man in his mid fifties,
    short grey hair, solid dark navy wool overcoat"): the token without its name label, cut at a clause boundary."""
    t = re.sub(r"\s+", " ", str(tok or "")).strip()
    bare = re.sub(r"^the\s+", "", str(name or ""), flags=re.I)
    t = re.sub(rf"(?i)^(?:the\s+)?{re.escape(bare)}\s*(?:[,:—–-]\s*)", "", t) if bare else t
    t = re.sub(rf"(?i)(?:;\s*)?(?:the\s+)?{re.escape(bare)}\s*[,:—–-]\s*", "; ", t).strip("; ") if bare else t
    import story_standards as std
    clauses = [c.strip(" ,;.") for c in re.split(r"[,;.]\s+", t) if c.strip(" ,;.")]
    age = next((c for c in clauses if std.AGE.search(c)), "")
    hair = next((c for c in clauses if std.HAIR.search(c) and c != age), "")
    from studio_app.step_standards import _BODY_GARMENT
    body = [c for c in clauses if _BODY_GARMENT.search(c) and c not in (age, hair)]
    wear = body + [c for c in clauses if std.WARDROBE.search(c) and c not in (age, hair, *body)]
    picked: list[str] = []
    for c in [age, hair, *wear]:
        if c and len(", ".join([*picked, c])) <= limit:
            picked.append(c)
    return ", ".join(picked)


def cast_identities(pd: Any, names: list[str] | None, scene_id: str = "") -> dict[str, str]:
    """What each character of a shot is, from the continuity book, for the clip's scene lock: an animal or a machine
    by its own description's opening ("a luminous white fox"), a person as "a human … with no tail, animal ears or fur"
    when an animal shares the shot. Wan merged the girl and the white fox of the fox short (a fox-eared girl, a girl
    with a fox's tail, a red fox)."""
    out: dict[str, str] = {}
    try:
        import continuity_book
        from studio_app import turnaround_sheet
        cast = (continuity_book.load(pd) or {}).get("characters") or []
    except Exception:  # noqa: BLE001  no book: no identity line, the clip still renders
        return out
    found: list[tuple[str, str, str, bool]] = []
    import cast_records
    for n in names or []:
        n = re.sub(r"\s*\([^)]*\)", "", str(n)).strip()
        ent = cast_records.find(cast, n)
        if ent and isinstance(ent.get("record"), dict) and not ent.get("manual"):
            # the record: the same words in every clip, built from its fields (cast_records)
            rec = ent["record"]
            if scene_id and rec.get("outfits"):
                rec = {**rec, "outfit": cast_records.outfit_for(rec, scene_id)}    # this scene's clothes
            # the record's own look text, word for word: the same token in every keyframe without a picture and in
            # every clip (Step 11 "a fixed token reused verbatim in every shot"), never a shorter second version
            line = cast_records.compile_token(rec) or cast_records.short_identity(rec)
            hold = cast_records.design_hold(rec)
            if hold:
                line += f", {hold}"
            if line:
                out[n] = line
            continue
        w = set(re.findall(r"[a-z0-9']+", n.lower())) - {"the", "a", "an"}
        def _cw(c: dict) -> set[str]:
            return set(re.findall(r"[a-z0-9']+", str(c.get("name") or "").lower())) - {"the", "a", "an"}
        # "WHITE FOX" is "The Glowing White Fox"; "Garden Robot" (the script's fuller name) is "The Robot"
        c = next((c for c in cast if w and w <= _cw(c)), None) or next((c for c in cast if _cw(c) and _cw(c) <= w), None)
        if not c:
            continue
        tok = str(c.get("token") or "")
        animal = turnaround_sheet.is_non_humanoid(str(c.get("name") or ""), tok[:160])
        found.append((str(n), str(c.get("name") or ""), tok, animal))
    has_animal = any(f[3] for f in found)
    for n, cname, tok, animal in found:
        if animal and turnaround_sheet.is_machine(cname, tok[:160]):
            kind = (re.findall(r"(?i)\b(robot|android|droid|automaton|machine|mech)\b", f"{cname} {tok[:200]}") or ["robot"])[0]
            first = re.split(r"[.;]", tok, maxsplit=1)[0].strip().rstrip(",")
            look = f": {first[0].lower()}{first[1:]}" if first and len(first) <= 80 and kind.lower() not in first.lower()[:3] else ""
            out[n] = f"a {kind.lower()}{look}, with metal hands and a metal face, never human skin, hands or eyes"
            continue
        if animal:
            first = re.split(r"(?<=[a-z])\s+(?:whose|who|that|which|with)\b|[.;,(]", tok, maxsplit=1)[0].strip()
            if re.search(r"(?i)\b(?:an?|the)\b", first[:4]) is None:
                first = f"a {first}" if first else ""
            # the name's colour stays: "A small fox whose fur glows…" (The White Fox) made "a small fox", and the
            # last shot drew a red one
            cols = [w for w in re.findall(r"[a-z]+", cname.lower()) if w in _COLOURS and w not in first.lower()]
            if first and cols:
                head = (re.findall(r"[A-Za-z]+", first) or [""])[-1]
                first = re.sub(rf"\b{re.escape(head)}\b(?!.*\b{re.escape(head)}\b)", f"{' '.join(cols)} {head}", first) \
                    if head else first
            if first and len(first) <= 90:
                out[n] = f"{first[0].lower()}{first[1:]}, the same colour in every frame"
        elif has_animal:
            kid = re.search(r"(?i)\b(girl|boy|child|kid)\b", f"{cname} {tok[:200]}")
            out[n] = f"a human {kid.group(1).lower() if kid else 'person'} with no tail, animal ears or fur"
        else:
            # a person alone: their look, short, in every clip (the lighthouse keeper changed coat, tie and hat
            # from clip to clip with only "Preserve THE KEEPER, wardrobe")
            look = person_look(tok, cname)
            if look:
                out[n] = look
    return out


def audit_video_prompt(prompt: str, *, characters: list[str] | None = None, duration: float = 4.0,
                       camera: str = "", silent: bool = True, max_physics: int = 3,
                       motion_text: str | None = None, token_budget: int | None = TOKEN_BUDGET,
                       identities: dict[str, str] | None = None, speaking: bool | None = None,
                       motion_kinds: list[str] | None = None, formula: str = "i2v",
                       look: str = "") -> dict[str, Any]:
    """Audit and fix a video prompt. Returns {"prompt", "original", "findings", "changed", "physics"}.

    characters: the shot's characters (who may be in the clip); empty = whoever is in the start picture.
    silent: the model makes no sound (Wan), so sound cues are removed.
    motion_text: what happens in the shot (its action), to choose the physics from; default = the prompt's own
        description (a template's stock wording, e.g. "hair, fabric settle", would otherwise pick rules that do not apply).
    token_budget: what the model reads (Wan: 512 tokens); a longer prompt is shortened. None = no limit (a prompt
        copied to another engine).
    identities: name -> what each character is (cast_identities()): said in the lock, so a girl and a fox in one
        shot stay a girl and a white fox (the fox short: the girl grew a fox's tail, the white fox turned red).
    speaking: False = nobody speaks in the shot: mouths stay closed (the fox short's silent fox moved its mouth).
    formula: the Prompt Library formula it is held to, "i2v" or "t2v"; "" = none.
    look: style words that reach the clip another way (its start picture's Visual Style), counted for the formula.
    """
    original = str(prompt or "").strip()
    import cast_records
    text = cast_records.strip_notes(_strip_tagged(original))       # the crew's [notes] are never drawn
    if motion_text is not None:
        motion_text = cast_records.strip_notes(motion_text)
    findings: list[dict[str, Any]] = []
    # "Garden Robot (right hand and forearm only)": the framing note is not part of the name the model reads
    chars = [re.sub(r"\s*\([^)]*\)", "", c).strip() for c in (characters or []) if c and c.strip()]
    chars = [c for c in chars if c]

    if silent and _AUDIO.search(text):
        findings.append(_find("sound", "Sound cues removed: this video model makes no sound, and sound words become things "
                                       "it draws (a radio, a musician).", _AUDIO.search(text).group(0), True))
        text = _AUDIO.sub("", text)
    if silent:
        lines_out, gone = [], []
        for line in text.split("\n"):
            sents = re.split(r"(?<=[.!?])\s+", line)
            keep = [x for x in sents if not (_SOUND_SENTENCE.search(x) and not _MOVES_VISIBLY.search(x))]
            gone += [x for x in sents if x not in keep]
            lines_out.append(" ".join(keep))
        if gone:
            findings.append(_find("sound", "Sentences that are only sound removed: this video model makes no sound and "
                                           "draws them as things (a white cloth on the 'wind').", gone[0], True))
            text = "\n".join(lines_out)
    for rx, rep in _SUBTLE:
        if rx.search(text):
            findings.append(_find("subtle", "A small effect said as a small one: the model blew \"a white cloud\" of "
                                            "breath into a burst of steam.", rx.search(text).group(0), True))
            text = rx.sub(rep, text)

    m = _FILLER.search(text)
    if m:
        findings.append(_find("filler", "Quality-tag filler removed: it adds detail the shot does not have.", m.group(0), True))
        text = _FILLER.sub("", text)

    out_lines: list[str] = []
    content: list[str] = []          # sentences that describe the shot (not "Avoid: ..." / "No ..." rules)
    for line in text.splitlines():
        kept: list[str] = []
        for sent in _SENT_SPLIT.split(line):
            if not sent.strip():
                continue
            if _CUT.search(sent) and not _NO_CUT_RULE.search(sent):
                findings.append(_find("cut", "A cut, montage or flashback removed: one clip is one continuous shot; a "
                                             "second shot inside it makes the model invent a new place.", sent, True))
                continue
            kept.append(sent.strip())
            if not _RULE.search(sent):
                content.append(sent.strip())
        out_lines.append(" ".join(kept))
    text = "\n".join(out_lines)
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", re.sub(r"[ \t]+([,.;])", r"\1", text))).strip()
    # the beat template's stock lines say nothing about this shot: "hold the opening composition" and "Secondary
    # motion (hair, fabric, props)" chose the holding and hair rules for a robot's eye close-up
    described = _STOCK_LINES.sub(" ", " ".join(content))

    tm = _TEXT_ON_SCREEN.search(described)
    if tm:
        findings.append(_find("text", "Text on screen asked for: video models draw it as gibberish. Kept, but the lock "
                                      "forbids any other text.", tm.group(0)))
    cm = _CROWD.search(described)
    if cm:
        who = f"the shot's characters are {', '.join(chars)}" if chars else "only who is in the start picture"
        findings.append(_find("extra_people", f"Words that bring in extra people: {who}. The lock keeps anyone else out.",
                              cm.group(0)))
    am = _APPEAR.search(described)
    if am:
        findings.append(_find("appear", "Something appears, vanishes or transforms: the model may add or lose things. "
                                        "The lock says nothing else appears or vanishes.", am.group(0)))
    gm = _GONE.search(described)
    if gm:
        findings.append(_find("gone", "A sentence about something that is not there: the model draws it.", gm.group(0)))
    text = re.sub(r"([.!?]\s+|^|\n)(a (?:tiny|few|single|faint) )", lambda m: m.group(1) + m.group(2)[0].upper() + m.group(2)[1:], text)
    # The main action of a beat-template prompt holds what fits the clip: a 3-second clip asked to pivot, slam a
    # shoulder into the railing, climb three steps and leave frame drew a leg through the railing (lighthouse short)
    pm = re.search(r"(PRIMARY ACTION\.?\s*)(.*?)(?=\s*\d+(?:\.\d+)?\s*[–-]\s*\d+(?:\.\d+)?\s*seconds|$)", text, re.S)
    if pm:
        sents = [x for x in re.split(r"(?<=[.!?])\s+", pm.group(2).strip()) if x.strip()]
        room = max(1, int(duration // 1.5))
        if len(sents) > room:
            kept = " ".join(sents[:room])
            findings.append(_find("too_many_actions", f"{len(sents)} actions in {duration:g} s: the model rushes them and "
                                                      "limbs pass through things. Kept the first "
                                                      f"{room}.", " ".join(sents[room:]), True))
            text = text[:pm.start(2)] + kept + text[pm.end(2):]
    for rx, rep in _CONTACT:
        if rx.search(text):
            findings.append(_find("contact", "A body driven hard into something solid passes through it in this model: "
                                             "said as contact.", rx.search(text).group(0), True))
            text = rx.sub(rep, text)
    steps = len(_ACTION_VERB.findall(motion_text if motion_text is not None else described)) + 1
    if steps > max(2, int(duration // 2) + 1):
        findings.append(_find("too_many_actions", f"About {steps} actions in {duration:g} s: the model rushes or invents "
                                                  "in-between moves. One or two actions fit a short clip."))

    names = chars[0] if len(chars) == 1 else ", ".join(chars[:-1]) + " and " + chars[-1] if chars else ""
    # positive, so it survives the cleaner (negations go to the negative prompt, unused at CFG 1): the sunflower and
    # the planter are no characters but must stay (robot short, after the lock named only cast members)
    who = (f"Only {names} appear{'s' if len(chars) == 1 else ''}, each exactly once, and everything else in the start "
           f"picture stays where it is"
           if chars else "Only the characters and objects in the start picture appear, each exactly once")
    cam = ""
    if not _CAMERA.search(text):
        cam = (f" Camera: {camera}." if camera and camera.lower() not in ("locked", "static", "locked camera")
               else " Camera: locked, no pan, tilt or zoom.")
        findings.append(_find("camera", "No camera direction: the model picks its own moves. Added.", "", True))
    pace = ""
    if formula and any(p[0] == "pace" for p in prompt_formulas.missing(described, "i2v")):
        pace = f" Pace: smooth and steady over {duration:g} seconds."
        findings.append(_find("pace", "No speed or timing: the model picks its own pace. Added.", "", True))
    ident = " ".join(f"{n} is {d.rstrip('. ')}." for n, d in (identities or {}).items() if d)
    mouths = " Mouths stay closed: nobody speaks." if speaking is False and (chars or identities) else ""
    lock = (f"{LOCK_TAG} One continuous shot from the start picture, no cuts. {who}; no other people, animals or "
            f"objects enter, appear or vanish.{(' ' + ident) if ident else ''}{mouths} No text, signs or "
            f"watermarks.{cam}{pace}")

    motion = _STOCK_LINES.sub(" ", motion_text if motion_text else described)
    for rx, rep in _SUBTLE:                      # the physics of what the prompt now says, not what it said
        motion = rx.sub(rep, motion)
    matched = [(name, sentence) for name, rx, sentence in _PHYSICS if rx.search(motion)]
    # "A single thread of rain runs down the glass": water running is no runner (the lighthouse keeper, pausing on the
    # stairs, was made to run in place through the steps)
    if any(m[0] == "run" for m in matched):
        people_run = [x for x in re.split(r"(?<=[.!?;])\s+", motion) if re.search(r"(?i)\brun(?:s|ning|ner|ners)?\b", x)
                      and not re.search(r"(?i)\b(?:rain|water|tears?|drops?|droplets?|thread|stream|rivulets?|river|blood|"
                                        r"sweat|paint|wax|ink|oil|juice|liquid|light|shadow|line|crack|road|path|fence)\b"
                                        r"[^.;]{0,30}\brun", x)]
        if not people_run:
            matched = [m for m in matched if m[0] != "run"]
    # flight only when something in the shot flies: crows named in a robot's eye close-up gave the robot wings
    if chars and not _FLIES.search(motion) and not any(_BIRD.search(c) for c in chars):
        matched = [m for m in matched if m[0] != "fly"]
    if motion_kinds is not None:
        # the shot list says what moves (shot["motion"], from a fixed list): that, not the words of the action, picks
        # the physics ("rain runs down the glass" picked running; "crows wheel" picked a car's wheels)
        want = [k for k in motion_kinds if k in PHYSICS_KINDS]
        # a label the shot's own words cannot back is dropped: "animal" on the keeper climbing the stairs, "fly" on a
        # lighthouse beam (the shot list's writer mislabels a few)
        back = f"{motion} {' '.join(chars)}"
        if "animal" in want and not (_ANIMAL_WORD.search(_BIRD.sub(" ", back))):
            want.remove("animal")       # four-legged gait: never for birds alone (the robot short's crows)
        if "fly" in want and not (_FLIES.search(motion) or any(_BIRD.search(c) for c in chars)):
            want.remove("fly")
        if "vehicle" in want and not _VEHICLE_WORD.search(back):
            want.remove("vehicle")
        by_name = {name: sentence for name, _rx, sentence in _PHYSICS}
        matched = [(k, by_name[k]) for k in want]
    picked = matched[:max(0, max_physics)]
    has_body = bool(chars) or bool(re.search(r"(?i)\b(?:he|she|his|her|him|they|man|woman|boy|girl|child|person|people|"
                                             r"hands?|arms?|legs?|feet|fingers?)\b", motion))
    general = _GENERAL_PHYSICS if has_body else _GENERAL_PHYSICS_EMPTY

    def physics_line() -> str:
        return f"{PHYSICS_TAG} " + " ".join([s for _n, s in picked] + [general])

    def total() -> int:
        return approx_tokens(f"{text}\n{lock}\n{physics_line()}")

    if token_budget and total() > token_budget:
        # Too long: Wan ignores the end, where the lock and physics are. Drop what repeats them, in this order:
        # 1. the template's "ESSENTIAL SEQUENCE" line (the action again) and its "Avoid: ..." list (the lock says it);
        # 2. the template's general physics sentences (the PHYSICS line says it in detail);
        # 3. physics rules past the first two.
        short = _AVOID_LIST.sub(".", "\n".join(ln for ln in text.splitlines() if not _REPEATS.match(ln)))
        if approx_tokens(f"{short}\n{lock}\n{physics_line()}") > token_budget:
            short = _TEMPLATE_PHYSICS.sub("", short)
        if approx_tokens(f"{short}\n{lock}\n{physics_line()}") > token_budget:
            short = _TEMPLATE_FILLER.sub("", short)
        short = re.sub(r"\.\.+", ".", re.sub(r"[ \t]{2,}", " ", short)).strip()
        if short != text:
            findings.append(_find("shortened", "Lines that repeat the action, the scene lock or the physics removed, so "
                                               "the lock and physics fit in what the model reads.", "", True))
            text = short
        if total() > token_budget and len(picked) > 2:
            picked = picked[:2]
    tokens = total()
    if token_budget and tokens > token_budget:
        findings.append(_find("too_long", f"Prompt is about {tokens} tokens with the lock and physics; the model reads "
                                          f"{WAN_TOKENS}, so it may ignore the end. Shorten the shot's action."))
    final = f"{text}\n{lock}\n{physics_line()}".strip()
    if formula:
        # what the clip is about is judged on the shot's own words: the template, the lock and the physics also say
        # "settles", "falls" and "stays", in every prompt
        own = _STOCK_LINES.sub(" ", _NOT_OWN.sub(" ", motion_text or described))
        added = ("camera", "pace", "protect", "constraints")                  # the lock says these
        lacks = prompt_formulas.missing(f"{own}\n{look}", formula, skip=(*added, *(("audio",) if silent else ())))
        left = {p[0] for p in prompt_formulas.missing(final, formula)} & set(added)
        lacks += [p for p in prompt_formulas.FORMULAS[formula][2] if p[0] in left]
        if lacks:
            findings.append(_find("formula", prompt_formulas.message(lacks, formula)))
    return {
        "prompt": final,
        "original": original,
        "findings": findings,
        "changed": final != original,
        "physics": [n for n, _s in picked],
    }


def summary(audit: dict[str, Any]) -> str:
    """One line for the page: what the auditor fixed and flagged."""
    f = audit.get("findings") or []
    fixed = sum(1 for x in f if x.get("fixed"))
    flagged = len(f) - fixed
    phys = ", ".join(audit.get("physics") or []) or "general"
    return f"Prompt auditor: {fixed} fixed, {flagged} flagged; scene lock and physics ({phys}) added."
