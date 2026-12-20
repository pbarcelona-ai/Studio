"""The Prompt Library's prompt formulas, as a check the auditors run on every prompt that makes a picture or a clip.

The formulas are the ones shown on the Library tab (web/index.html, "Formula:" in each frame);
tests/test_prompt_formulas.py fails when the page and this file differ. Which one a prompt is held to:

    t2i  Text to Image   Steps 10 Props, 10 Cast, 11 Turnarounds, 12 Sets, 18 Keyframes (also when reference pictures
                         go with it: the prompt still describes the whole picture), Create Anything's pictures
    i2i  Image to Image  edits of a picture: keyframe edit, clone, inpaint, angle shift, restyle
    t2v  Text to Video   Create Anything's Text to Video
    i2v  Image to Video  Step 19 (clips start from the keyframe), Create Anything's Image to Video

A part counts as there when the prompt has words of its kind, in any order. This is a word check, not a judgement of how
good the part is. A part that a step's subject cannot have is left out by the caller (`skip`): an empty set has no
action, and a model without sound takes no audio.
"""
from __future__ import annotations

import re
from typing import Any

import story_standards as std

_I = re.IGNORECASE
# "-ing" words that name a thing or describe light and look, not an action
_NOT_ACTION = (r"(?!(?:light|build|even|morn|ceil|k|r|s|str|th|spr|w|br|someth|noth|anyth|everyth|shad|fram|paint|cloth|draw|"
               r"render|mold|mould|crosshatch|hatch|outlin|lin|stagger|engineer|scatter|subsurface-scatter|establish|open|"
               r"dur|includ|accord|preced|clos|styl|color|colour|grad|be|feel|stock|earr|rail|sid|pav|bedd|hous|"
               r"match|hav|rema|wear|animat|film|amaz|interest|strik|stunn|charm|appeal|vary|exist|surround|stor|mean)ing\b)")
_ACTION = re.compile(
    rf"\b{_NOT_ACTION}[a-z]{{2,}}ing\b|\b(?:stands?|sits?|lies|kneels?|crouch(?:es)?|leans?|holds?|grips?|looks?|stares?|gazes?|"
    r"faces?|reach(?:es)?|rests?|perch(?:es|ed)?|walks?|runs?|jumps?|waves?|smiles?|points?|carr(?:y|ies)|pose[sd]?|"
    r"[at]-pose|stance|curl(?:s|ed)|seated|poised|raises?|raised|lifts?|lifted|presse[sd]|turns?|turned|bent|bends?|"
    r"hovers?|floats?|lands?|bounces?|sways?|opens?|opened|drops?|frozen|caught|plays?|plants?|cross(?:es|ed)|tucked|"
    r"eats?|drinks?|speaks?|laughs?|sleeps?|glances?|tilts?|clutch(?:es|ed)|drapes?|hangs?|pulls?|pushes|"
    r"gives?|takes?|wipes?|steps?|emerges?|appears?|shines?|casts?|rises?|falls?|lit\s+up|spreads?|dives?|travels?|shifts?|pulses?|rakes?|flops?|erupts?|trembles?|receives?|writes?|wags?)\b", _I)
# in a clip's prompt any "<subject> <verb>s <where or what>" is an action ("his tail thumps the floor", "the ship skims
# just above"): no list of verbs holds them all. Not used for pictures, where "hills in the mist" reads the same.
_DOES = re.compile(r"\b\w+\s+(?:\w+ly\s+)?(?!(?:is|was|has|this|its|his|always|across|towards|less)\b)[a-z]{2,}s\s+(?:just\s+)?(?:the|an?|"
                   r"his|her|its|their|one|to|at|out|up|down|in|into|on|onto|across|over|off|away|back|past|through|toward|"
                   r"above|along|around|from|by|with|and|once|twice|first|open|shut|late|slowly|heavily)\b|"
                   r"\b(?:he|she|it|they|everyone)\s+(?:\w+ly\s+)?(?!(?:is|are|was|were|has|have)\b)[a-z]{3,}\b", _I)
_SETTING = re.compile(
    r"\bset\s*(?:\(|:)|\bfrom\s+image\s+\d+,\s+keeping\s+its\s+layout|\b(?:background|backdrop|environment|interior|exterior|indoors?|outdoors?|int\.|ext\.|setting|scene|"
    r"landscape|cityscape|skyline|horizon|seascape|studio|room|kitchen|bedroom|bathroom|living\s+room|hall(?:way)?|"
    r"corridor|lobby|office|house|home|cabin|castle|temple|church|school|shop|store|caf[eé]|diner|restaurant|bar|hotel|"
    r"garage|warehouse|factory|station|bridge|ship|deck|spaceship|starship|spacecraft|cockpit|space|void|planet|moon|"
    r"street|road|highway|alley|city|town|village|market|rooftop|roof|balcony|courtyard|garden|park|yard|playground|"
    r"forest|woods|jungle|meadow|field|grass(?:land)?|prairie|hill(?:side|top)?|mountains?|valley|canyon|cliff|cave|burrow|"
    r"desert|beach|shore|coast|sea|ocean|lake|river|stream|waterfall|pond|island|sky|clouds|snow|battlefield|ruins?|"
    r"arena|stage|theat(?:er|re)|museum|library|laborator(?:y|ies)|lab|hospital|prison|barn|farm|tabletop|countertop|"
    r"counter|floor|platform|tunnel|harbou?r|pier|dock|apiary|vault|tower|lighthouse|clearing|carpet)\b", _I)
_STYLE = re.compile(
    r"\bstyle\b|\b(?:photo(?:graph(?:y|ed|ic)?|real(?:ism|istic)?)?|(?:hyper-?)?realis(?:m|tic)|live[- ]action|cinematic|"
    r"film\s+(?:still|grain|noir|photography)|movie|documentary|editorial|commercial|advertis\w+|animat(?:ed|ion)|anime|"
    r"cartoon|comic(?:[- ]book)?|graphic[- ]novel|manga|cel[- ]shad\w+|claymation|stop[- ]motion|plasticine|clay|3d|2d|cgi|"
    r"render(?:ed|ing)?|illustrat\w+|painting|painted|painterly|watercolou?r|oil\s+paint\w*|gouache|ink|sketch|charcoal|"
    r"pencil|pixel\s+art|low[- ]poly|vector|concept\s+art|pop[- ]art|noir|vintage|retro|surreal\w*|minimalis\w+|"
    r"impressionis\w+|baroque|steampunk|cyberpunk|lo-?fi|pixar|brush\w*|halftone|monochrome|black[- ]and[- ]white)\b", _I)
_TECHNICAL = re.compile(
    r"\b(?:lens|camera|shot|framing|framed|angle|aperture|f/?\d(?:\.\d)?|macro|telephoto|wide[- ]?angle|fisheye|anamorphic|"
    r"depth\s+of\s+field|bokeh|deep[- ]focus|shallow[- ]focus|sharp\s+focus|in\s+focus|close[- ]?up|portrait|full[- ]body|"
    r"half[- ]body|waist[- ]up|chest[- ]up|head[- ]to[- ]toe|head\s+and\s+shoulders|headshot|eye[- ]level|overhead|"
    r"top[- ]down|bird'?s[- ]eye|worm'?s[- ]eye|aerial|isometric|orthographic|front(?:al)?\s+view|side\s+view|back\s+view|"
    r"three[- ]quarter|profile\s+view|symmetrical|rule\s+of\s+thirds|composition|centered|centred|resolution|4k|8k|35mm)\b", _I)
_CAMERA = re.compile(r"\bcamera\b|\b(?:tracking|static|locked|aerial|establishing|low[- ]angle|high[- ]angle|handheld|wide|medium|"
                     r"crane|drone|dolly|close[- ]?up)\s+(?:shot|framing|view)\b", _I)
_PACE = re.compile(r"\b(?:slow(?:ly)?|quick(?:ly)?|fast|rapid(?:ly)?|gradual(?:ly)?|gentle|gently|smooth(?:ly)?|steady|steadily|"
                   r"sudden(?:ly)?|brisk(?:ly)?|pace[sd]?|pacing|tempo|rhythm\w*|cadence|real[- ]time|slow[- ]motion|\d+\s*-?\s*fps|"
                   r"continuous(?:ly)?|seconds?|subtle|subtly|natural\s+(?:motion|movement))\b", _I)
_OVER_TIME = re.compile(r"\b(?:over\s+time|as\s+(?:he|she|it|they|the|a|an)\b|then|while|until|gradual(?:ly)?|begins?|starts?|ends?|"
                        r"finally|throughout|slowly|grow(?:s|ing)?|build(?:s|ing)?|fad(?:es|ing)|becom(?:es|ing)|reveal(?:s|ing)?|"
                        r"continu(?:es|ing|ous|ously)|seconds?)\b", _I)
# what the surroundings do, or that they do nothing (a still background is a direction too)
_ENV_MOTION = re.compile(std.AMBIENT.pattern + r"|\b(?:leaves|foliage|trees?|grass|branches|petals|dust|particles|pollen|embers|"
                         r"sparks|smoke|water|waves|clouds?|curtains?|flags?|reflections?|shadows?|lights?|crowd|traffic)\s+"
                         r"(?:\w+\s+){0,2}(?:mov\w+|shift\w*|play\w*|fall\w*|ris\w+|danc\w+|shimmer\w*|stir\w*|glow\w*|"
                         r"puls\w+|pass\w*|float\w*|flap\w*|bend\w*|streak\w*|crash\w*)\b|\b(?:background|surroundings|scenery|room|"
                         r"environment|set)\s+(?:\w+\s+)?(?:stays?|holds?|remains?|keeps?|is)\s+(?:\w+\s+)?(?:still|unchanged|static|fixed)\b"
                         r"|\bambient\s+motion\b", _I)
_AUDIO = re.compile(r"\b(?:audio|sounds?|sfx|music|foley|ambien(?:ce|t\s+(?:sound|noise))|dialogue|voice(?:s|over)?|says?|hum(?:s|ming)?|"
                    r"footsteps|whisper\w*|silen(?:t|ce)|chatter|crackl\w+|thunder|chirp\w*|birdsong|roar\w*)\b|[\"“][^\"”]{2,}[\"”]", _I)
_PROTECT = re.compile(r"\b(?:keep(?:s|ing)?|preserv\w+|maintain\w*|unchanged|same|consistent|identical|lock(?:ed)?|only|exact(?:ly)?|"
                      r"do\s+not|don't|no|without|avoid|never|must\s+not|nothing)\b", _I)
_KEEP = re.compile(r"\b(?:keep(?:s|ing)?|preserv\w+|maintain\w*|unchanged|same|identical|retain\w*|consistent|match(?:es|ing)?)\b", _I)
_CHANGE = re.compile(r"\b(?:replace\w*|chang\w+|transform\w*|turn\w*|convert\w*|add\w*|remov\w+|swap\w*|make|redraw\w*|restyl\w+|apply|"
                     r"render|place\w*|put|create|recolou?r\w*|shift|edit|update|fix|combine|modif\w+|improve|enhance|extend|"
                     r"relight\w*|give|move|restore|clean|new|wear\w*|show\w*|view)\b", _I)
_LOOK = re.compile(f"{std.LIGHT.pattern}|{_STYLE.pattern}|{_TECHNICAL.pattern}", _I)

# kind -> (name, the formula as the Library shows it, [(part id, part, what to add, what counts)])
Part = tuple[str, str, str, "re.Pattern[str] | None"]
FORMULAS: dict[str, tuple[str, str, tuple[Part, ...]]] = {
    "t2i": ("Text to Image",
            "[Subject] + [Action] + [Setting] + [Lighting] + [Style / Medium] + [Technical Details]",
            (("subject", "Subject", "who or what the picture is about", None),
             ("action", "Action", "the pose or what is happening, as one held moment", _ACTION),
             ("setting", "Setting", "the place or background", _SETTING),
             ("lighting", "Lighting", "the light's quality, direction and color", std.LIGHT),
             ("style", "Style / Medium", "the medium and look (live-action film still, 2D animation, claymation)", _STYLE),
             ("technical", "Technical Details", "angle, lens and framing", re.compile(
                 f"{_TECHNICAL.pattern}|{std.LENS.pattern}|{std.SHOT_WORDS.pattern}", _I)))),
    "i2i": ("Image to Image",
            "[Preserve] + [Transform] + [Style / Lighting / Composition] + [Constraints / Negative Prompts]",
            (("preserve", "Preserve", "what must stay the same from the picture", _KEEP),
             ("transform", "Transform", "the one clear change you want", _CHANGE),
             ("look", "Style / Lighting / Composition", "the style, lighting or framing of the result", _LOOK),
             ("constraints", "Constraints / Negative Prompts", "what to keep out (“no extra people, no text”)",
              re.compile(r"\b(?:no|not|without|avoid|never|only|unchanged|don't|exact(?:ly)?)\b", _I)))),
    "t2v": ("Text to Video",
            "[Subject] + [Action] + [Setting] + [Camera] + [Motion over time] + [Style] + [Lighting] + [Audio] + [Constraints]",
            (("subject", "Subject", "who or what the clip is about", None),
             ("action", "Action", "one clear action", re.compile(f"{_ACTION.pattern}|{_DOES.pattern}", _I)),
             ("setting", "Setting", "the place, time of day or weather", _SETTING),
             ("camera", "Camera", "the shot and one camera move, or a locked shot", _CAMERA),
             ("over_time", "Motion over time", "how the scene changes from start to end", re.compile(
                 f"{_OVER_TIME.pattern}|{_ENV_MOTION.pattern}", _I)),
             ("style", "Style", "the look and medium", _STYLE),
             ("lighting", "Lighting", "the light's quality, direction and color", std.LIGHT),
             ("audio", "Audio", "the sound to go with it", _AUDIO),
             ("constraints", "Constraints", "what to keep or avoid", _PROTECT))),
    "i2v": ("Image to Video",
            "[Subject action] + [Environmental motion] + [Camera movement] + [Speed / timing / continuity] + [Protection list]",
            (("action", "Subject action", "what the subject does or how it moves", re.compile(
                 f"{std.MOTION_VERB.pattern}|{_ACTION.pattern}|{_DOES.pattern}", _I)),
             ("environment", "Environmental motion", "what moves around the subject (“leaves sway”), or that the background "
              "stays still", _ENV_MOTION),
             ("camera", "Camera movement", "one camera move, or a locked shot", re.compile(
                 f"{_CAMERA.pattern}|{std.CAMERA_MOVES.pattern}", _I)),
             ("pace", "Speed / timing / continuity", "how fast or how long the motion is", _PACE),
             ("protect", "Protection list", "what must stay exactly the same", _PROTECT))),
}
_NEGATIVE = re.compile(r"\n\s*Negative\s*:", _I)      # Step 12's prompt files keep the negative prompt below the prompt


def split_negative(text: str) -> tuple[str, str]:
    """(prompt, the rest from "Negative:" on) of a saved prompt file."""
    m = _NEGATIVE.search(str(text or ""))
    return (str(text or ""), "") if not m else (text[:m.start()].rstrip(), text[m.start():])


def missing(text: str, kind: str, *, negative: str = "", skip: tuple[str, ...] = ()) -> list[Part]:
    """The formula's parts the prompt does not have, in the formula's order."""
    body, neg = split_negative(text)
    neg = negative or neg
    out = []
    for part in FORMULAS[kind][2]:
        pid, _label, _hint, rx = part
        if pid in skip or (pid == "constraints" and neg.strip()):
            continue
        if not (rx.search(body) if rx else len(re.findall(r"[^\W\d_]{2,}", body)) >= 2):
            out.append(part)
    return out


def message(parts: list[Part], kind: str) -> str:
    """One line for the page: which parts are missing, what to write, and the formula."""
    name, formula, _ = FORMULAS[kind]
    return (f"Does not follow the {name} formula: no " + "; no ".join(f"{label} ({hint})" for _id, label, hint, _rx in parts)
            + f". Formula: {formula}")


def report(text: str, kind: str, *, negative: str = "", skip: tuple[str, ...] = ()) -> dict[str, Any]:
    """What a render records about its prompt: {"formula", "missing", "message"} ("" when every part is there)."""
    parts = missing(text, kind, negative=negative, skip=skip)
    return {"formula": FORMULAS[kind][0], "missing": [p[1] for p in parts], "message": message(parts, kind) if parts else ""}
