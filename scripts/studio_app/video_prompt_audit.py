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

audit_video_prompt() is deterministic (no AI call) and idempotent: auditing an audited prompt changes nothing.
"""
from __future__ import annotations

import re
from typing import Any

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
    ("run", re.compile(r"\b(?:run\w*(?!\s+(?:down|along|off|over|across\s+the\s+glass))|ran|sprint\w*|dash\w*|chas\w*|rac(?:e|es|ing)|flee\w*|fled|gallop\w*|charg(?:e|es|ing))\b", re.I),
     "Running: the body leans into the run, arms swing opposite to the legs, both feet leave the ground mid-stride, and each "
     "foot lands under the body."),
    ("walk", re.compile(r"\b(?:walk\w*|step\w*|strid\w*|strode|stroll\w*|march\w*|wander\w*|pac(?:e|es|ing)|trot\w*|tiptoe\w*|"
                        r"limp\w*|shuffl\w*|approach\w*|cross(?:es|ing)\b)", re.I),
     "Walking: each foot plants and takes the weight before the other lifts, hips and shoulders sway in opposition, and feet "
     "never slide on the ground."),
    ("throw", re.compile(r"\b(?:throw\w*|threw|toss\w*|catch\w*|caught|kick\w*|ball|swing\w*|swung|hit(?:s|ting)?|launch\w*)\b", re.I),
     "A thrown or kicked object leaves the hand or foot only after contact, travels one smooth arc, keeps its size and shape, "
     "and spins at a steady rate."),
    ("hold", re.compile(r"\b(?:hold\w*|held|grab\w*|grip\w*|carr(?:y|ies|ying|ied)|lift\w*|pick\w*\s+up|pull\w*|push\w*|"
                        r"hand(?:s|ed)?\s+(?:over|to)|reach\w*|tak(?:e|es|ing)\s+the|places?\b|puts?\b|drag\w*|"
                        r"flip\w*|pages?|turn(?:s|ing)?\s+(?:the\s+)?pages?|tug\w*|hug\w*|wav(?:e|es|ing)\b)", re.I),
     "Hands close around an object before it moves; held objects move with the hand, never pass through fingers, keep their "
     "shape, and their weight shows in the arm."),
    ("liquid", re.compile(r"\b(?:pour\w*|water|splash\w*|rain\w*|river|stream|pond|lake|sea|ocean|wave\w*|drink\w*|spill\w*|"
                          r"drip\w*|puddle\w*|tea|coffee|milk|soup)\b", re.I),
     "Liquids flow downward, splash outward on impact and settle; the amount of liquid stays the same, and wet surfaces "
     "darken and reflect."),
    ("fire", re.compile(r"\b(?:fire|flame\w*|candle\w*|torch\w*|smoke|steam\w*|campfire|fireplace|lantern\w*|burn\w*)\b", re.I),
     "Flames flicker upward, smoke and steam rise and spread out as they fade, and firelight flickers on nearby faces and "
     "surfaces."),
    ("cloth", re.compile(r"\b(?:hair|cape|cloak|coat|dress|skirt|scarf|flag|curtain\w*|sail\w*|ribbon\w*|fur|tail|mane|wind\w*|"
                         r"breeze|leaves|grass|banner)\b", re.I),
     "Hair, fur, cloth and leaves trail behind the motion that moves them, all in the same wind direction, and settle "
     "after it stops."),
    ("fly", re.compile(r"\b(?:fl(?:y|ies|ying|ew)|soar\w*|glid\w*|hover\w*|wings?|flutter\w*|flap\w*|swoop\w*|bird\w*|"
                       r"butterfl\w*|bee|bees)\b", re.I),
     "Wings beat in a steady rhythm with lift balancing weight; the body bobs slightly with each beat and banks into turns."),
    ("rail_train", re.compile(r"\b(?:train|trains|locomotive|steam\s+engine|railcar|boxcar|subway|tram|trolley)\b", re.I),
     "Heavy steel train wheels remain firmly locked on the iron rails at all times, gliding smoothly in one steady "
     "horizontal forward direction with zero vertical bounce, jumping, lifting, or reversing."),
    ("vehicle", re.compile(r"\b(?:car|cars|truck|bus|bike|bicycle|motorcycle|cart|wagon|boat|ship|canoe|carriage|"
                           r"wheel\w*|sled|skateboard)\b", re.I),
     "Vehicles stay on the ground or water, wheels turn at the speed the vehicle moves, and the vehicle leans and slows "
     "with momentum, never stopping instantly."),
    ("sit", re.compile(r"\b(?:sit\w*|sat|kneel\w*|knelt|crouch\w*|lie|lies|lying|lay|lean\w*|stand(?:s|ing)?\s+up|"
                       r"get(?:s)?\s+up|rises?|bend\w*|flop\w*|slump\w*|plop\w*|sprawl\w*|rest(?:s|ing)?|curl\w*\s+up|"
                       r"sigh\w*)\b", re.I),
     "Sitting, kneeling and standing up shift the weight through the hands, knees and feet; the chair or ground takes "
     "the weight and nothing hovers above it."),
    ("door", re.compile(r"\b(?:door\w*|gate\w*|lid|drawer\w*|window\w*|hatch\w*|open\w*|clos(?:e|es|ing))\b", re.I),
     "Doors, lids and gates swing on their hinges only after a hand pushes or pulls them, and stop at their frame."),
    ("animal", re.compile(r"\b(?:fox|dog|cat|horse|rabbit|bunny|mouse|mice|deer|wolf|bear|lion|tiger|pony|squirrel|cow|sheep|"
                          r"goat|pig|puppy|kitten|frog|duck|hen|chicken|paws?|hoof|hooves|snout|muzzle)\b", re.I),
     "Four-legged animals move with a real gait: each paw plants and pushes off, the spine flexes with each stride, and "
     "the head stays steady."),
)
_GENERAL_PHYSICS = ("Real physics: gravity, weight and momentum; contact before movement; solid things never pass through "
                    "each other; every object keeps its size, shape, colour and count; bodies keep their anatomy (two arms, "
                    "two legs, five fingers); shadows follow what casts them; nothing morphs, appears or vanishes.")


def _find(kind: str, message: str, words: str = "", fixed: bool = False) -> dict[str, Any]:
    return {"kind": kind, "message": message, "words": words.strip()[:120], "fixed": fixed}


def _strip_tagged(text: str) -> str:
    """Drop an earlier audit's SCENE LOCK / PHYSICS lines, so auditing twice gives the same prompt."""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith((LOCK_TAG, PHYSICS_TAG))]
    return "\n".join(lines).strip()


def audit_video_prompt(prompt: str, *, characters: list[str] | None = None, duration: float = 4.0,
                       camera: str = "", silent: bool = True, max_physics: int = 3,
                       motion_text: str | None = None, token_budget: int | None = TOKEN_BUDGET) -> dict[str, Any]:
    """Audit and fix a video prompt. Returns {"prompt", "original", "findings", "changed", "physics"}.

    characters: the shot's characters (who may be in the clip); empty = whoever is in the start picture.
    silent: the model makes no sound (Wan), so sound cues are removed.
    motion_text: what happens in the shot (its action), to choose the physics from; default = the prompt's own
        description (a template's stock wording, e.g. "hair, fabric settle", would otherwise pick rules that do not apply).
    token_budget: what the model reads (Wan: 512 tokens); a longer prompt is shortened. None = no limit (a prompt
        copied to another engine).
    """
    original = str(prompt or "").strip()
    text = _strip_tagged(original)
    findings: list[dict[str, Any]] = []
    chars = [c.strip() for c in (characters or []) if c and c.strip()]

    if silent and _AUDIO.search(text):
        findings.append(_find("sound", "Sound cues removed: this video model makes no sound, and sound words become things "
                                       "it draws (a radio, a musician).", _AUDIO.search(text).group(0), True))
        text = _AUDIO.sub("", text)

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
    described = " ".join(content)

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
    steps = len(_ACTION_VERB.findall(motion_text if motion_text is not None else described)) + 1
    if steps > max(2, int(duration // 2) + 1):
        findings.append(_find("too_many_actions", f"About {steps} actions in {duration:g} s: the model rushes or invents "
                                                  "in-between moves. One or two actions fit a short clip."))

    names = chars[0] if len(chars) == 1 else ", ".join(chars[:-1]) + " and " + chars[-1] if chars else ""
    who = (f"Only {names} appear{'s' if len(chars) == 1 else ''}, each exactly once"
           if chars else "Only the characters and objects in the start picture appear, each exactly once")
    cam = ""
    if not _CAMERA.search(text):
        cam = (f" Camera: {camera}." if camera and camera.lower() not in ("locked", "static", "locked camera")
               else " Camera: locked, no pan, tilt or zoom.")
        findings.append(_find("camera", "No camera direction: the model picks its own moves. Added.", "", True))
    lock = (f"{LOCK_TAG} One continuous shot from the start picture, no cuts. {who}; no other people, animals or "
            f"objects enter, appear or vanish. No text, signs or watermarks.{cam}")

    motion = motion_text if motion_text else described
    matched = [(name, sentence) for name, rx, sentence in _PHYSICS if rx.search(motion)]
    picked = matched[:max(0, max_physics)]
    def physics_line() -> str:
        return f"{PHYSICS_TAG} " + " ".join([s for _n, s in picked] + [_GENERAL_PHYSICS])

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
