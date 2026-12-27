"""The story-flow requirements of story_flow_requirements.md, as data the generators and the auditors share.

The generators (read_it_in, continuity_book, shot_list, the Step 10-19 prompt writers) put brief(step) in what they ask
the model, so new material is written to the standard. The auditors (studio_app.step_standards) check the same limits
and fix what they can, so material written before, or edited since, is held to it too.

  Step 05  logline: 1-2 sentences, 25-35 words (50 at most), a descriptor not a name, inciting incident, goal,
           obstacle, stakes ("When [incident], a [protagonist] must [goal] despite [obstacle], or else [stakes]");
           coverage: header (title, genre, format, pages), logline, present-tense synopsis with the ending, comments on
           premise, plot & pacing, characters, dialogue, structure, commercial viability; Pass/Consider/Recommend for
           the script and for the writer.
  Step 06  scope: runtime, in-world timeframe, locations, cast and POV, one external and one internal conflict.
  Step 07  outline: overview (title, genre, logline, theme, want vs need, antagonist) and the 11 three-act beats,
           Act I ~25 %, Act II ~50 %, Act III ~25 %, beats linked by cause and effect ("therefore" / "but").
  Step 08  screenplay: master-scene headings, present-tense action of what the camera sees and hears (no thoughts),
           action paragraphs of 3-4 lines, short parentheticals, few transitions, 1 page ~ 1 minute.
  Step 09  continuity: fixed look (age, hair, eyes, wardrobe), a scene-by-scene log (time, location, characters, props).
  Step 10  props: hero / supporting / background tiers, material and surface, no micro-detail, 1-2 interactive props
           a shot; backdrops: foreground / midground / background, slow ambient motion, fixed lighting.
  Step 11  cast: a fixed 15-25 word physical + wardrobe token, 1-2 anchor markers, no micro-details, distinct looks.
  Step 12  turnarounds: front, 3/4, side and back, same scale, neutral pose, flat even light, neutral background.
  Step 13  static sets: an empty master plate, 2-3 persistent landmarks, a fixed light source (direction, colour),
           three depth planes, a lens focal length, restrained detail.
  Step 14  shots: id, size, angle, movement, action, duration, audio, setting, cast; open on an establishing shot,
           medium / OTS for conversations, close-ups or inserts for turns, 1-2 characters and 1-2 props a shot.
  Step 18  keyframes: anchor (style, aspect, subject with locked outfit, setting, lighting), shot size, one state,
           no redundant keyframes.
  Step 19  video: what stays locked, the motion between frames, one camera move, pacing; sound kept apart.
  Step 20  lip-sync: a clear front or 3/4 face, steady head and camera, one speaker per pass, clean 16 kHz mono
           audio matched to a 25 fps clip, run late (after the script, voices and shots are locked); the engine and
           finisher follow the style (studio_app.lipsync_router).
"""
from __future__ import annotations

import re
from typing import Any

# ------------------------------------------------------------------------------------------------------- Step 05
LOGLINE_IDEAL = (25, 35)
LOGLINE_MAX = 50
LOGLINE_FORMULA = "When [inciting incident] happens, a [specific protagonist] must [concrete goal] despite [central obstacle], or else [stakes]."
GOAL_WORDS = re.compile(r"\b(?:must|has\s+to|have\s+to|needs?\s+to|sets?\s+out|tries|try|fights?|races?|struggles?|"
                        r"seeks?|vows?|sets?\s+off|hunts?|searches|search|attempts?|plots?|schemes?|scrambles?|"
                        r"battles?|risks?|chases?|works?\s+to|wants?\s+to|is\s+forced\s+to|learns?\s+to)\b", re.IGNORECASE)
STAKES_WORDS = re.compile(r"\b(?:or\s+else|or\s+(?:lose|risk|face|die|be)|before|lest|risk(?:s|ing)?|lose|losing|"
                          r"forever|doom(?:ed)?|death|die|destroy(?:ed)?|ruin(?:ed)?|perish|fail(?:s|ure)?|cost)\b",
                          re.IGNORECASE)
COVERAGE_COMMENTS = ("premise", "plot_pacing", "characters", "dialogue", "structure", "commercial")
VERDICTS = ("Pass", "Consider", "Recommend")
PAST_TENSE = re.compile(r"\b(?:was|were|had|did|went|said|came|saw|took|found|told|became|knew|thought|left|"
                        r"felt|got|made|gave|ran|began|stood|looked|turned|walked|asked|decided|realized|tried|"
                        r"wanted|returned|arrived|killed|died)\b", re.IGNORECASE)
PRESENT_TENSE = re.compile(r"\b(?:is|are|has|does|goes|says|comes|sees|takes|finds|tells|becomes|knows|leaves|feels|"
                           r"gets|makes|gives|runs|begins|stands|looks|turns|walks|asks|decides|realizes|tries|"
                           r"wants|returns|arrives|kills|dies)\b", re.IGNORECASE)

# ------------------------------------------------------------------------------------------------------- Step 06
# (minutes up to, label, locations, speaking characters, POVs, subplots)
SCOPES = (
    (1.5, "micro-short", 2, 3, 1, 0),
    (15.0, "short film", 3, 6, 1, 1),
    (40.0, "long short / pilot", 6, 10, 2, 2),
    (10_000.0, "feature", 30, 25, 4, 4),
)


def scope_for(minutes: float) -> dict[str, Any]:
    """The scope limits of a runtime (the narrow/broad table of the requirements)."""
    for top, label, locs, cast, povs, subplots in SCOPES:
        if minutes <= top:
            return {"label": label, "locations": locs, "cast": cast, "povs": povs, "subplots": subplots}
    return {"label": "feature", "locations": 30, "cast": 25, "povs": 4, "subplots": 4}


# ------------------------------------------------------------------------------------------------------- Step 07
# (beat, words that name it): the universal three-act outline.
OUTLINE_BEATS = (
    ("Opening Image / Hook", ("opening", "hook", "ordinary world", "setup")),
    ("Inciting Incident", ("inciting", "catalyst")),
    ("Debate / Refusal", ("debate", "refusal", "hesitat")),
    ("Plot Point 1", ("plot point 1", "plot point one", "point of no return", "break into two", "break into act ii",
                      "first plot point", "lock in")),
    ("Rising Action / Fun & Games", ("rising", "fun and games", "fun & games", "promise of the premise")),
    ("Midpoint", ("midpoint", "mid-point")),
    ("Bad Guys Close In", ("bad guys", "close in", "complication", "pressure")),
    ("All Is Lost / Dark Night", ("all is lost", "dark night", "low point", "lowest point")),
    ("Break into Three", ("break into three", "break into act iii", "plot point 2", "plot point two", "final plan")),
    ("Climax", ("climax", "confrontation", "showdown", "finale")),
    ("Resolution", ("resolution", "falling action", "final image", "new normal", "denouement", "closing")),
)
ACT_SHARES = ((0.15, 0.35), (0.40, 0.60), (0.15, 0.35))
AND_THEN = re.compile(r"^\s*(?:and\s+then|then|and|next|after\s+that)\b", re.IGNORECASE)

# ------------------------------------------------------------------------------------------------------- Step 08
THOUGHT = re.compile(r"\b(?:thinks?|thought\s+of|remembers?|recalls?|realizes?|realises?|wonders?|knows\s+that|"
                     r"feels\s+that|believes?|wishes|hopes\s+that|deep\s+down|secretly\s+(?:knows|wants|fears)|"
                     r"inside,?\s+(?:he|she|they))\b", re.IGNORECASE)
PAST_ACTION = re.compile(r"\b(?:walked|looked|turned|said|stood|ran|opened|closed|grabbed|smiled|sat|entered|left|"
                         r"stared|nodded|picked|reached|pulled|pushed|shouted|whispered)\b", re.IGNORECASE)
WORDS_PER_PAGE = 180          # dialogue + action of a page of Courier 12: about one minute of screen time

# ------------------------------------------------------------------------------------------------------- Step 02
AI_NEGATIVES = ("morphing objects", "extra fingers", "warping background lines", "sudden lighting shifts",
                "floating props")

# ------------------------------------------------------------------------------------------------- Steps 09-11
TOKEN_WORDS = (15, 25)
HAIR = re.compile(r"\b(?:hair|bald|shaved\s+head|braids?|ponytail|bun|curls|fur|mane|crest|feathers?|scales?)\b", re.I)
EYES = re.compile(r"\beyes?\b|\bgoggles\b|\bglasses\b", re.IGNORECASE)
AGE = re.compile(r"\b(?:\d{1,3}[- ]?(?:year[- ]old|yo|s)\b|teen\w*|child|kid|toddler|baby|young|elderly|old|aged|"
                 r"middle[- ]aged|adult|boy|girl|man|woman|puppy|kitten|cub|senior|in\s+(?:his|her|their)\s+\w+ies|"
                 # "THE KEEPER, mid-fifties": an age, so no second one is added (lighthouse: "in his thirties … mid-fifties")
                 r"(?:(?:early|mid|late)[- ]?)?(?:twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)\b)",
                 re.IGNORECASE)
WARDROBE = re.compile(r"\b(?:wears?|wearing|dressed|coat|jacket|shirt|t-shirt|dress|suit|trousers|pants|jeans|skirt|"
                      r"boots|shoes|sneakers|hat|cap|uniform|robe|cloak|sweater|hoodie|vest|scarf|apron|gown|armou?r|"
                      r"overalls|fatigues|camouflage|jumpsuit|spacesuit|coveralls|shorts|leggings|stockings|socks|tights|gloves|helmet|"
                      r"beret|cape|poncho|pyjamas|pajamas|kimono|sari|toga|cardigan|jumper|waistcoat|blazer|tuxedo|sandals|slippers|flats|"
                      r"tunic|blouse|collar|harness|fedora|trench)\b", re.IGNORECASE)
MICRO_DETAIL = re.compile(r"\b(?:intricate|filigree|ornate|lace|embroider(?:ed|y)|tiny\s+text|small\s+text|lettering|"
                          r"logo|brand\s+name|fine\s+print|complex\s+jewel\w*|delicate\s+(?:jewel\w*|chain|wires?)|"
                          r"thin\s+wires?|paisley|houndstooth|pinstripes?|tartan|plaid|checkered|polka[- ]dots?|"
                          r"striped|stripes|patterned|tattoos?\s+of\s+words)\b", re.IGNORECASE)

# ------------------------------------------------------------------------------------------------------- Step 10
HERO_USE = re.compile(r"\b(?:holds?|holding|grabs?|grips?|gripping|picks?\s+up|lifts?|carr(?:y|ies|ying)|hands?\s+(?:over|it)|"
                      r"opens?|reads?|drinks?|pours?|swings?|aims?|fires?|throws?|clutch(?:es|ing)?|wields?|raises?|"
                      r"pockets?|slams?|drops?|turns?\s+the|uses?)\b", re.IGNORECASE)
MATERIAL = re.compile(r"\b(?:wood(?:en)?|metal(?:lic)?|steel|iron|brass|copper|bronze|silver|gold(?:en)?|chrome|tin|"
                      r"leather|cloth|fabric|canvas|cotton|wool|felt|silk|velvet|paper|cardboard|plastic|rubber|glass|"
                      r"frosted|ceramic|porcelain|clay|stone|marble|granite|concrete|brick|bone|ivory|wicker|rope|"
                      r"matte|glossy|polished|scratched|weathered|rusted|rusty|oxidi[sz]ed|worn|chipped|enamel|"
                      r"lacquer(?:ed)?|painted|varnished|fur|feather|crystal|bamboo|cork|resin|vinyl|denim)\b", re.I)
DEPTH = re.compile(r"\bforeground\b|\bmid-?ground\b|\bbackground\b|\bdepth\b|\blayer(?:s|ed)\b|\bplanes?\b|"
                   r"\bparallax\b|\breceding\b|\bdistant\b|\bfar\b", re.IGNORECASE)
AMBIENT = re.compile(r"\b(?:drift\w*|sway\w*|flicker\w*|ripple\w*|rustl\w*|swirl\w*|billow\w*|fog|mist|haze|smoke|"
                     r"dust\s+motes|rain|snow|wind|breeze|steam|clouds?\s+mov\w*|wav(?:es|ing)|flow\w*)\b", re.I)
LIGHT = re.compile(r"\b(?:light(?:ing|s)?|lit|sun(?:light|lit)?|daylight|moonlight|moonlit|lamp\w*|tungsten|neon|"
                   r"candle\w*|glow\w*|shadows?|overcast|dusk|dawn|golden\s+hour|backlit|key\s+light|chiaroscuro|"
                   r"fluorescent|firelight|torchlight|practical)\b", re.IGNORECASE)
LIGHT_DIRECTION = re.compile(r"\bfrom\s+(?:the\s+)?(?:left|right|above|behind|below|frame\s+(?:left|right)|camera\s+"
                             r"(?:left|right)|the\s+\w+\s+window|a\s+window|the\s+window|overhead)\b|\boverhead\b|"
                             r"\bbacklit\b|\b(?:left|right)[- ]side\b|\bside[- ]lit\b|\btop[- ]lit\b", re.IGNORECASE)
COLOR_TEMP = re.compile(r"\b(?:warm|cool|cold|neutral|tungsten|daylight|\d{4}\s?k|amber|golden|blue|bluish|orange|"
                        r"teal|sodium)\b", re.IGNORECASE)
LENS = re.compile(r"\b\d{2,3}\s?mm\b", re.IGNORECASE)
LANDMARK = re.compile(r"\b(?:door(?:way)?|window|clock|shel(?:f|ves)|bookshel(?:f|ves)|fireplace|staircase|stairs|"
                      r"counter|desk|bed|sofa|couch|table|lamp|painting|portrait|mirror|pillar|column|arch|tree|"
                      r"fence|gate|sign|statue|fountain|bar|stove|sink|fridge|bench|wall|tower|bridge|rock|boulder|"
                      r"hearth|rug|curtains?|piano|bookcase|cabinet|dresser|chandelier|railing|dock|pier)\b", re.I)

# ------------------------------------------------------------------------------------------------------- Step 12
TURNAROUND_VIEWS = ("front", "three_quarter", "profile", "back")
TURNAROUND_ANCHOR = ("Orthographic character turnaround sheet, four full-body views side-by-side: front view, "
                     "three-quarter view, side profile view, back view")
TURNAROUND_CONSTANTS = ("matching height and proportions, flat even studio lighting, solid neutral gray background, "
                        "no text or labels")
TURNAROUND_WORKFLOW = "docs/workflows/turnaround_to_video_master.json"

# ------------------------------------------------------------------------------------------------------- Step 14
SHOT_FIELDS = ("type", "angle", "movement", "action", "seconds", "characters")
CONVERSATION_SIZES = {"MS", "MCU", "OTS", "TWO", "2S", "MWS", "MLS", "3S", "OS"}
DETAIL_SIZES = {"CU", "MCU", "ECU", "XCU", "BCU", "INSERT", "CUTAWAY", "REACTION"}
MAX_CAST_PER_SHOT = 2
MAX_PROPS_PER_SHOT = 2

# ------------------------------------------------------------------------------------------------- Steps 18-19
# Abbreviations in capitals only ("Ms. Clara" is not a medium shot); words need "shot" / "up" ("a long coat" is not).
SHOT_WORDS = re.compile(r"\b(?:(?-i:EWS|ELS|XLS|WS|LS|VWS|FS|MLS|MWS|MS|MCU|CU|BCU|ECU|XCU|OTS|POV|INSERT)|"
                        r"(?:extreme\s+|very\s+|medium\s+|full\s+)?(?:wide|long)\s+shot|"
                        r"(?:extreme\s+|medium\s+)?close[- ]?up|medium\s+(?:shot|wide)|establishing\s+shot|"
                        r"over[- ]the[- ]shoulder|two[- ]shot|bird'?s[- ]eye|insert\s+shot)\b", re.IGNORECASE)
ASPECT_WORDS = re.compile(r"\b(?:\d+(?:\.\d+)?:\d+|widescreen|anamorphic|vertical\s+frame|square\s+frame)\b", re.I)
CAMERA_MOVES = re.compile(r"\b(?:pan(?:s|ning)?|tilt(?:s|ing)?|dolly(?:ing)?|dollies|track(?:s|ing)\s+shot|tracking|"
                          r"truck(?:s|ing)?|crane(?:s|ing)?|zoom(?:s|ing)?|push(?:es)?[- ]in|pull(?:s)?[- ]?(?:back|out)|"
                          r"orbit(?:s|ing)?|arc(?:s|ing)?\s+(?:around|shot)|handheld|steadicam|whip[- ]pan|"
                          r"boom(?:s|ing)?\s+(?:up|down)|rack\s+focus)\b", re.IGNORECASE)
STATIC_CAMERA = re.compile(r"\b(?:static|locked[- ]off|fixed)\s+(?:camera|shot|frame)\b|\bcamera\s+(?:holds|stays)\b",
                           re.IGNORECASE)
MOTION_VERB = re.compile(r"\b\w+(?:s|es|ing)\b\s+(?:toward|towards|away|across|forward|back|up|down|around|into|out|"
                         r"over|through|along|aside|closer)\b|\b(?:walks?|runs?|turns?|reaches?|lifts?|raises?|lowers?|"
                         r"leans?|steps?|nods?|shakes?|opens?|closes?|moves?|rises?|falls?|jumps?|sways?|drifts?|"
                         r"flickers?|blinks?|breathes?|glances?|looks?|smiles?|speaks?|talks?|pours?|swings?|grabs?|"
                         r"pushes?|pulls?|spins?|flies|flying|flows?|rolls?|slides?|tilts?|pans?|dolly|pushes\s+in|"
                         r"walking|running|turning|reaching|moving|rising|falling|swaying|drifting|flickering)\b", re.I)


# ------------------------------------------------------------------------------------------------- the briefs
BRIEFS: dict[int, str] = {
    5: ("LOGLINE STANDARD: 1-2 sentences, ideally 25-35 words (never over 50); use an evocative descriptor for the "
        "protagonist (\"a burned-out detective\"), not a proper name, unless they are a famous real figure; include "
        "the inciting incident, the protagonist's defining trait or role, a concrete goal, the antagonist or obstacle "
        "and the stakes; active voice in the genre's tone, with any irony of the set-up. Formula: "
        f"\"{LOGLINE_FORMULA}\" COVERAGE STANDARD (ICM story-department format): a header (title, genre, format, page "
        "count), the logline, a linear present-tense synopsis of the whole plot including the ending (major beats "
        "and motivations only, no commentary), and comments on premise/concept, plot & pacing, characters, dialogue, "
        "structure and commercial viability (budget level, target audience, comparable titles); verdicts Pass, "
        "Consider or Recommend for the script and for the writer."),
    6: ("SCOPE STANDARD: match the premise to the runtime; define how much in-world time passes; limit the "
        "locations (a short or contained story uses 1-2 primary settings), the active cast and the points of view "
        "(single POV for a short); keep one central external conflict and one internal character conflict and cut "
        "subplots and backstory that do not escalate the main stakes."),
    7: ("OUTLINE STANDARD: an overview (title & genre, logline, theme, the protagonist's want vs need, the "
        "antagonist or primary obstacle) and the universal three-act outline - Act I Setup (~25 %): Opening Image / "
        "Hook, Inciting Incident, Debate / Refusal, Plot Point 1 (point of no return); Act II Confrontation (~50 %): "
        "Rising Action (Fun & Games), Midpoint shift, Bad Guys Close In, All Is Lost / Dark Night of the Soul; "
        "Act III Resolution (~25 %): Break into Three, Climax, Falling Action & Resolution. Every beat follows from "
        "the one before by cause and effect (\"therefore\" or \"but\", never \"and then\")."),
    8: ("SCREENPLAY STANDARD: scene headings in ALL CAPS as INT./EXT. LOCATION - TIME OF DAY; action strictly in "
        "the present tense, only what the camera can see and hear (no thoughts, memories or backstory that cannot be "
        "filmed), paragraphs of 3-4 lines at most; character cues in ALL CAPS; parentheticals only for brief "
        "delivery notes; transitions (CUT TO:) used sparingly; one page is about one minute of screen time; objects, "
        "props and positions stay consistent from shot to shot."),
    9: ("CONTINUITY STANDARD: lock each character's physical traits (age, build, face, hair, eye colour, scars) and "
        "wardrobe so they never shift; each location token locks 2-3 persistent landmarks, wall/ground colours and "
        "a fixed light source (direction and colour temperature); track who holds which prop and its condition; "
        "keep the time of day, elapsed time and world rules consistent from scene to scene."),
    10: ("PROP & BACKDROP STANDARD: every prop reveals character, period or plot; say its tier (hero = handled by a "
        "character, supporting = interactive context, background = set dressing), its exact material and surface "
        "(\"scratched matte leather\", \"oxidized copper\"), real-world scale and wear; avoid tiny, intricate or "
        "thin details and small text that flicker in video; a hero prop plate is the prop alone on a neutral "
        "background. A backdrop is layered in foreground, midground and background planes, with slow, controlled "
        "ambient motion (drifting fog, a flickering sign) and a fixed lighting descriptor, and no people."),
    11: ("CAST STANDARD: each character has a fixed 15-25 word physical + wardrobe token reused verbatim in every "
         "shot, 1-2 unmistakable anchor markers (round tortoise-shell glasses, a red scarf, a scar), a distinct "
         "silhouette, hair shape and signature colour palette that separate them from every other cast member; no "
         "intricate patterns, small text on clothing or complex jewellery."),
    12: ("TURNAROUND STANDARD: front, three-quarter, side profile and back views, full body, same scale and ground "
         "line, neutral relaxed pose with arms at the sides, flat even studio lighting, solid neutral gray or white "
         "background, identical clothing, hair and accessories in every view, no text or labels."),
    13: ("STATIC SET STANDARD: an empty master plate (no people) with a clear anchor layout; 2-3 persistent "
         "landmarks that stay in the same place from every angle; one fixed light source with its direction, colour "
         "temperature and hardness; foreground framing, a clear midground blocking zone and a softer background; a "
         "lens focal length (e.g. 35mm); restrained detail density (no busy, high-frequency textures behind the "
         "characters)."),
    14: ("SHOT LIST STANDARD: every shot has its size, camera angle, camera movement, action, duration, audio and "
         "cast; open each scene on a wide or establishing shot, cover conversations with medium shots, two-shots or "
         "over-the-shoulder angles, and give emotional turns and important objects a close-up or insert; keep 1-2 "
         "characters and 1-2 interactive props in a shot; plan overlapping action and cutaways for the edit."),
    18: ("KEYFRAME STANDARD: begin with the anchor (style and aspect ratio, the main subject with its locked outfit "
         "and props, the setting and its lighting), state the shot size and focal point, and show one frozen visual "
         "state; place keyframes only where the visual state changes (entrance, reveal, action beat, angle change); "
         "restate clothing, key props, lighting direction and aspect ratio so nothing drifts."),
    19: ("VIDEO PROMPT STANDARD: (1) what stays locked (character look, outfit, setting, lighting), (2) the motion "
         "that bridges the frames (how bodies, props and light move, with weight and contact) instead of describing "
         "what the frame already shows, (3) one clear camera move and its speed, with the beats in keyframe order, "
         "(4) sound, if any, kept apart from the visual motion."),
    20: ("LIP-SYNC READINESS: when a character speaks, keep the face clear and unobstructed (no hand, prop or heavy "
         "shadow over the mouth), front-facing or a moderate 3/4 angle (never a profile), the head and camera steady "
         "so the mouth can be tracked, the speaker's look locked to their reference, one speaking face in frame, and "
         "a close-up or medium shot so the mouth is large enough; a character with a beak, snout or no human mouth "
         "moves its jaw in rhythmic speech cadences in the motion itself."),
}


def brief(step: int) -> str:
    """The checklist of a step, to put in what a model is asked ('' for a step without one)."""
    return BRIEFS.get(int(step), "")
