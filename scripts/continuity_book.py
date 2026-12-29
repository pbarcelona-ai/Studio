#!/usr/bin/env python3
"""The continuity book from the screenplay (BOOK_TO_SCREEN_BUILD.md Sections 6 and 7.2, milestone M4).

  python3 continuity_book.py <project> [--engine claude|... |fake] [--model M]

The Script Supervisor, the Casting Director and the Production Designer read the screenplay that Read it in wrote (readin/screenplay.json:
scenes and their hidden blocks) and the coverage, and write the continuity book into the book's <book>.json (the file every later step reads):

  characters  {name, token, voice, personality: {temperament, motivation, speech, mannerisms, movement}, stages?}
  locations   {name, token}        props {name, token}
Tokens are STYLE-NEUTRAL: identity only (age, build, height relative to the others, face shape, hair shape and colour, eye colour, skin tone,
outfit cut and colours, one distinctive feature), never rendering words ("photorealistic", "clay", "3D" ...): each style's look is added
later by its style card (M5). The previous file is kept as <book>.json.bak. The owner then reviews and approves it (gates.py).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crew  # noqa: E402
import story_standards  # noqa: E402
import cast_records  # noqa: E402  (cue_names: a line said together names each speaker)
from bookkit import VOICE_MAP, continuity_file  # noqa: E402
from studio_app import step_home

PERSONALITY = ("temperament", "motivation", "speech", "mannerisms", "movement")
STYLE_WORDS = re.compile(r"(?i)\b(photo-?realistic|photoreal|hyper-?realistic|claymation|plasticine|3d|cgi|pixar|anime|manga|cartoon\w*|"
                         r"watercolou?r|oil[- ]painting|illustrat\w*|render\w*|cel[- ]shad\w*|stop[- ]motion|noir|black[- ]and[- ]white|comic[- ]book|"
                         r"sketch\w*|storybook|unreal engine|octane)\b")   # rendering words only: "a clay pot" or "a felt hat" are identity
Ask = Callable[[str, str | list[str], str, Callable[[dict], None]], dict]


class ContinuityError(RuntimeError):
    """The continuity book cannot be written; the message says why."""


def style_words(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in STYLE_WORDS.finditer(text or "")})


def check(d) -> None:
    if not isinstance(d, dict):
        raise ValueError("reply with one JSON object")
    chars = d.get("characters")
    if not isinstance(chars, list) or not chars:
        raise ValueError("'characters' must list every character who appears")
    for kind in ("characters", "locations", "props"):
        for c in d.get(kind, []) or []:
            if not isinstance(c, dict) or not str(c.get("name", "")).strip() or not str(c.get("token", "")).strip():
                raise ValueError(f"every item of '{kind}' needs a name and a token")
            bad = style_words(c["token"])
            if bad:
                raise ValueError(f"the token of {c['name']} uses rendering words ({', '.join(bad)}): describe identity only, the style is added later")
    for c in chars:
        if c.get("voice") not in VOICE_MAP:
            raise ValueError(f"the voice of {c['name']} must be one of {', '.join(sorted(VOICE_MAP))}")
        p = c.get("personality")
        if not isinstance(p, dict) or any(not str(p.get(k, "")).strip() for k in PERSONALITY):
            raise ValueError(f"{c['name']} needs a personality with {', '.join(PERSONALITY)}")


_WARDROBE_CUE_RE = re.compile(
    r"(?i)\b(wears?|wearing|in\s+(?:a|an|his|her|their)\s+|becomes?|turns?\s+into|shimmers?|"
    r"hair|coat|collar|t-?shirt|shirt|jeans|trousers|pants|boots?|shoes?|socks?|hat|vest|apron|"
    r"badge|fatigues|tunic|cardigan|slippers|jacket|uniform|dress|skirt|hoodie|scarf|glasses|"
    r"overalls|fatigues|suit|veil|gown|robe|cloak|cape|sweater|jumper|coveralls|kimono|helmet|gloves|beard|stubble|"
    r"moustache|mustache|braids?|ponytail|bun|freckles|scar|tattoo|bald|cap|beanie|raincoat|oilskin|weathered|"
    r"doll|action\s+figure|figure|dog|labrador|boy|girl|woman|man|year-old|five|"
    r"fur|feathers|scales|mane|whiskers|muzzle|snout|tail|markings|spots|stripes|antlers|beak|hooves)\b"
)
_TRANSFORM_CUE_RE = re.compile(
    r"(?i)\b(becomes?|turns?\s+into|shimmers?|transforms?|changes?\s+into|now\s+with|now\s+wearing)\b"
)
_OFFSCREEN_NAME_RE = re.compile(r"(?i)\((?:referenced|heard|offstage|voice)\s*(?:only)?\)|\b(?:referenced|heard)\s+only\b")


# A voice from a device is heard, never seen: "PA (V.O.)" got a man's reference sheet in a claymation film. Its lines
# keep the narrator's voice.
_DEVICE_VOICE_RE = re.compile(r"(?i)^(?:the\s+)?(?:p\.?\s?a\.?(?:\s+system)?|intercom|loudspeaker|speaker\s+system|tannoy|"
                              r"announcer'?s?\s+voice|radio|police\s+radio|car\s+radio|tv|television|news\s+anchor\s+\(tv\)|"
                              r"gps|sat\s?nav|voicemail|answering\s+machine|recording|recorded\s+voice|automated\s+voice|"
                              r"computer\s+voice|alarm\s+voice|security\s+system|ship'?s\s+computer)$")


def _load_cast_removed(pdir: Path) -> set[str]:
    rf = step_home.data_file(pdir, "cast_removed.json")
    if not rf.is_file():
        return set()
    try:
        doc = json.loads(rf.read_text(encoding="utf-8")) or {}
        if isinstance(doc, dict) and isinstance(doc.get("removed"), list):
            return {str(x).strip().lower() for x in doc["removed"] if str(x or "").strip()}
    except (OSError, ValueError):
        pass
    return set()


def _load_authoritative_scenes(pdir: Path) -> tuple[list[dict], bool]:
    """Load scenes from Step 08 `screenplay/scene-*.json` (authoritative) if present, else `readin/screenplay.json`.

    Returns `(scenes, from_step06)` where `from_step06=True` means the Step 08 edited/approved screenplay files
    are the single source of truth and any stale `readin/` metadata must NOT override them.
    """
    sp_dir = pdir / "screenplay"
    ordered_ids: list[str] = []
    adapt_path = pdir / "adaptation" / "adaptation.json"
    if adapt_path.is_file():
        try:
            plan = json.loads(adapt_path.read_text(encoding="utf-8")) or {}
            for s in plan.get("scenes") or []:
                sid = str(s.get("id") or "").strip()
                if sid and (sp_dir / f"scene-{sid}.json").is_file() and sid not in ordered_ids:
                    ordered_ids.append(sid)
        except (OSError, ValueError):
            pass
    if sp_dir.is_dir():
        for sf in sorted(sp_dir.glob("scene-*.json")):
            sid = sf.stem[len("scene-"):]
            if sid and sid not in ordered_ids:
                ordered_ids.append(sid)

    step06_scenes: list[dict] = []
    for sid in ordered_ids:
        sf = sp_dir / f"scene-{sid}.json"
        try:
            sc = json.loads(sf.read_text(encoding="utf-8")) or {}
            if isinstance(sc, dict) and (sc.get("heading") or sc.get("elements")):
                step06_scenes.append({
                    "id": sid,
                    "heading": str(sc.get("heading") or "").strip(),
                    "elements": sc.get("elements") if isinstance(sc.get("elements"), list) else [],
                    "edited": bool(sc.get("edited", True)),
                })
        except (OSError, ValueError):
            continue
    if step06_scenes:
        return step06_scenes, True

    rd_sp_path = pdir / "readin" / "screenplay.json"
    try:
        sp = json.loads(rd_sp_path.read_text(encoding="utf-8")) or {}
        rd_scenes = [s for s in (sp.get("scenes") or []) if isinstance(s, dict)]
        if rd_scenes:
            return rd_scenes, False
    except (OSError, ValueError):
        pass
    return [], False


_CLOTHING_ONLY_RE = re.compile(
    r"(?i)\b(collar|t-?shirt|shirt|jeans|trousers|pants|boots?|shoes?|socks?|hat|vest|apron|"
    r"badge|fatigues|tunic|cardigan|slippers|jacket|uniform|dress|skirt|hoodie|scarf|glasses|cape|helmet|"
    r"overalls|fatigues|suit|veil|gown|robe|cloak|sweater|jumper|coveralls|kimono|gloves|cap|beanie|raincoat|oilskin)\b"
)
# a sentence ends at . ! ? before a capital, but not after a title ("MR. PIKE (40s…)" is one sentence)
_SENTENCE_SPLIT_RE = re.compile(r"(?<![Mm][Rr]\.)(?<![Mm][Rr][Ss]\.)(?<![Mm][Ss]\.)(?<![Dd][Rr]\.)(?<![Ss][Tt]\.)"
                                r"(?<![Jj][Rr]\.)(?<![Ss][Rr]\.)(?<=[.!?])\s+(?=[A-Z\"'])")
_PRONOUN_START_RE = re.compile(r"^(?:he|she|her|his|they|their)\b", re.I)


# What a body is made of and looks like, said without clothes: "Dark grey metal body. One amber eye-lens, cracked."
_BODY_LOOK_RE = re.compile(r"(?i)\b(?:metal|steel|chrome|copper|brass|iron|tin|rust\w*|plates?|plating|bolts?|rivets?|"
                           r"eye-?lens\w*|lens\w*|antenna\w*|visor|fur|pelt|feathers?|plumage|scales?|whiskers?|tail|"
                           r"body|torso|chassis|frame|eyes?|hair|skin|beard|freckles|joints?|limbs?|wings?|horns?|"
                           r"tall|short|small|tiny|huge|slender|stocky|thin|heavy-?set)\b")
# a sound is no look: "A motor whir, small and strained. A low mechanical groan from its shoulder joint."
# whole words only: "hum\w*" took "human" ("A 5-year-old human boy" lost its look)
_SOUND_LOOK_RE = re.compile(r"(?i)\b(?:whirr?(?:s|ed|ing)?|groan(?:s|ed|ing)?|clicks?|clicked|clicking|hum(?:s|med|ming)?|"
                            r"creak\w*|buzz\w*|beeps?|beeped|beeping|rattl\w*|clank\w*|hiss\w*|ticks?|ticking|roar\w*|"
                            r"sounds?|noises?|noisy|caws?|cawing|squeal\w*|whine[sd]?|whining|grind(?:s|ing)?|thuds?|crunch\w*|"
                            r"clatter\w*|chirp\w*|ring(?:s|ing)\b|echo\w*|silen\w*)\b")
# an action, not a look: "Flakes of rust shake loose from its shoulder" names its body but shows it moving
_LOOK_ACTION_RE = re.compile(r"(?i)\b(?:is|are|was|were|shakes?|drifts?|moves?|turns?|falls?|press(?:es)?|crouch\w*|"
                             r"stands?|sits?|walks?|looks?|reach(?:es)?|finds?|strikes?|hits?|lifts?|raises?|grabs?|"
                             r"pulls?|pushes?|opens?|closes?|steps?|runs?|says?|watches?|waits?)\b")


def _extract_script_descriptions(scenes: list[dict], char_names: list[str],
                                 aliases: dict[str, list[str]] | None = None) -> dict[str, str]:
    """Extract authoritative visual & wardrobe descriptions (including costume changes) for each character directly from screenplay action lines.

    aliases: name (lower) -> other names the script uses for them ("The Robot" is "the GARDEN ROBOT")."""
    if not scenes or not char_names:
        return {}
    patterns: dict[str, re.Pattern[str]] = {}
    intros: dict[str, re.Pattern[str]] = {}
    for nm in char_names:
        # "The Grandfather" is "GRANDFATHER kneels…" in the action lines
        base = re.sub(r"^the\s+", "", re.sub(r"\s*\([^)]*\)\s*", " ", nm).strip(), flags=re.I)
        if base:
            alts = sorted({base, *[re.sub(r"^the\s+", "", a, flags=re.I) for a in (aliases or {}).get(nm.lower(), [])]},
                          key=len, reverse=True)
            patterns[nm.lower()] = re.compile(r"(?i)\b(?:" + "|".join(re.escape(a) for a in alts) + r")\b")
            # the screenplay introduction "NORA (16, freckles, long blond braid, green overalls)": the writer's own
            # description of the character, whatever words it uses
            # "TEO DELGADO (20s…)" introduces "Teo": a surname may sit between the name and the parenthesis
            intros[nm.lower()] = re.compile(rf"(?i)\b{re.escape(base)}(?:\s+[A-Z][\w'.-]*){{0,2}}\s*\(([^)]{{6,}})\)")

    collected: dict[str, list[str]] = {nm.lower(): [] for nm in char_names}
    looks: dict[str, list[str]] = {nm.lower(): [] for nm in char_names}
    has_clothing_intro: dict[str, bool] = {nm.lower(): False for nm in char_names}
    has_clothing_xf: dict[str, bool] = {nm.lower(): False for nm in char_names}

    for sc in scenes:
        for el in sc.get("elements") or []:
            if not isinstance(el, dict) or el.get("type") != "action":
                continue
            txt = str(el.get("text") or "").strip()
            if not txt:
                continue
            # each short fragment on its own: "Rounded torso streaked with rust. One optical lens, clouded. Jaw
            # closed." stayed one piece and was too long to read as a look
            sents = [f for sent in _SENTENCE_SPLIT_RE.split(txt) for f in re.split(r"(?<=[a-z][.!?])\s+(?=[A-Z])", sent)]
            active_subject: str | None = None
            look_run: str | None = None          # the character whose nameless look fragments follow
            for sent in sents:
                s = sent.strip()
                if len(s) < 10:
                    continue
                matched_keys = [k for k, pat in patterns.items() if pat.search(s)]
                if (look_run and not matched_keys and len(s.split()) <= 16 and _BODY_LOOK_RE.search(s)
                        and not _LOOK_ACTION_RE.search(s) and not _PRONOUN_START_RE.match(s)
                        and not _SOUND_LOOK_RE.search(s)):
                    # "The GARDEN ROBOT crouches beside a planter. Dark grey metal body. Orange-brown rust streaking
                    # its torso. One amber eye-lens, cracked.": the writer's description of who was just introduced
                    if len(looks[look_run]) < 5:
                        looks[look_run].append(s)
                    continue
                look_run = None
                if len(matched_keys) == 1:
                    pat_m = patterns[matched_keys[0]].search(s)
                    # "Beak and chest strike the robot's front": the character is only the object here
                    if pat_m and pat_m.start() > 12 and s[pat_m.end():pat_m.end() + 2] == "'s" and not \
                            (matched_keys[0] in intros and intros[matched_keys[0]].search(s)):
                        active_subject = None
                        continue
                    # the introduction's run only: a later "The robot powers up. A thin ring of amber light. A motor
                    # whir…" is a moment, not its look ("Beside it, a small GARDEN ROBOT sits in standby." is one)
                    look_run = matched_keys[0] if pat_m and not looks[matched_keys[0]] else None
                    active_subject = matched_keys[0]
                elif len(matched_keys) > 1:
                    active_subject = None
                elif active_subject and _PRONOUN_START_RE.match(s):
                    matched_keys = [active_subject]
                elif active_subject and _CLOTHING_ONLY_RE.search(s) and len(_CLOTHING_ONLY_RE.findall(s)) >= 2:
                    # "THIEF A works inside the pool. Solid black turtleneck, black slim cargo pants, black boots.": the
                    # costume right after the introduction names nobody; it is the character just introduced
                    matched_keys = [active_subject]
                else:
                    continue

                is_intro = any(intros[k].search(s) for k in matched_keys if k in intros)
                if not is_intro and not _WARDROBE_CUE_RE.search(s):
                    continue
                has_cloth = bool(_CLOTHING_ONLY_RE.search(s))
                is_xf = bool(_TRANSFORM_CUE_RE.search(s)) and has_cloth

                for key in matched_keys:
                    cur = collected[key]
                    m_intro = intros[key].search(s) if key in intros else None
                    # only the introduction itself: "NORA (16, freckles, …)", not "… lifts a honeycomb frame" (an
                    # action in the reference sheet is repeated in every shot)
                    piece = s[m_intro.start():m_intro.end()] if m_intro else s
                    joined_low = " ".join(cur).lower()
                    if piece.lower() in joined_low:
                        continue
                    if not has_clothing_intro[key]:
                        if m_intro or _CLOTHING_ONLY_RE.search(piece):
                            cur.append(piece)
                            has_clothing_intro[key] = True
                            if is_xf:
                                has_clothing_xf[key] = True
                        elif len(cur) < 1:
                            cur.append(piece)
                    elif is_xf and not has_clothing_xf[key]:
                        cur.append(piece)
                        has_clothing_xf[key] = True

    out = {k: " ".join(v) for k, v in collected.items() if v}
    for k, v in looks.items():
        if v:
            out[k] = " ".join([*v, out.get(k, "")]).strip()
    return out


def material(pdir: Path) -> str:
    scenes, from_step06 = _load_authoritative_scenes(pdir)
    if not scenes:
        raise ContinuityError("There is no screenplay yet: press Read it in first.")
    rd = pdir / "readin"
    try:
        cov = json.loads((rd / "coverage.json").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        cov = {}

    # When Step 08 screenplay files exist, NEVER pass stale coverage.characters or stale readin block.wardrobe
    # that could contradict the user's edited/approved script!
    if from_step06:
        cov_meta = {k: cov[k] for k in ("logline", "genre", "tone") if k in cov}
        lines: list[str] = []
        for i, s in enumerate(scenes, 1):
            sid = s.get("id") or f"S{i:03d}"
            lines.append(f"{i}. [{sid}] {s.get('heading', '')}")
            for e in s.get("elements") or []:
                if not isinstance(e, dict):
                    continue
                prefix = f"  {e.get('character', '')}: " if e.get("type") == "dialogue" else "  "
                lines.append(prefix + str(e.get("text") or ""))
        return (
            f"FILM OVERVIEW (metadata only — defer to APPROVED SCREENPLAY below for ALL outfits, props, and details):\n"
            f"{json.dumps(cov_meta, ensure_ascii=False)}\n\n"
            f"APPROVED STEP 08 SCREENPLAY (SINGLE SOURCE OF TRUTH):\n" + "\n".join(lines)
        )

    lines = []
    for i, s in enumerate(scenes, 1):
        b = s.get("block", {})
        lines.append(f"{i}. {s['heading']} | characters: {', '.join(b.get('characters', []))} | props: {', '.join(b.get('props', []))} | "
                     f"wardrobe: {'; '.join(b.get('wardrobe', []))} | {b.get('time_of_day', '')}")
        lines += [("  " + e.get("character", "") + ": " if e["type"] == "dialogue" else "  ") + e["text"] for e in s["elements"]][:20]
    return f"COVERAGE:\n{json.dumps(cov, ensure_ascii=False)}\n\nSCREENPLAY (with each scene's block):\n" + "\n".join(lines)


PROMPT = """Write the continuity book for this film from its APPROVED SCREENPLAY: every character who appears on screen, every distinct location,
and only the key recurring or plot-critical hero props (at most 20 props — omit minor one-off background clutter), described so they look the
same in every picture of every style.
CRITICAL: The APPROVED SCREENPLAY is the SINGLE SOURCE OF TRUTH. Follow its exact clothing colours, costume transformations, collars, hats,
badges, boots, aprons, and props verbatim — never invent or fall back to outdated outfits not written in the screenplay.
Character tokens MUST use ONLY text describing the character's own physical identity and worn wardrobe (species, age, build, height relative to the others,
face shape, hair shape and colour, eye colour, skin/fur tone, and exact worn clothing/costume). NEVER include held props/objects (toys, bowls, books,
tools, bags, weapons), NEVER include distances or camera framing (e.g. "10 feet away", "in the distance", "foreground", "close-up", "wide shot"),
and NEVER include room furniture, backgrounds, or stage-direction actions (put props in "props" and sets in "locations").
NEVER make up a person's hair or clothes: leave out what the screenplay does not say (the user is asked for it).
Location tokens must lock concrete spatial landmarks, wall/ground colours, and key furniture from the screenplay.
CRITICAL for "locations": Include ONLY actual scenes / physical sets / environments where action takes place (rooms, buildings, streets, forests, clearings, courtyards, caves). NEVER list standalone objects or props (such as a stone, rock, stick, leaf, bowl, lamp, chair, or key) as a location — put those in "props". Deduplicate locations whose wording differs only slightly (e.g. "kitchen" vs "the kitchen", "clearing" vs "the clearing", "INT. KITCHEN - DAY" vs "Kitchen") into ONE single canonical entry per physical set.
Never use words such as photorealistic, clay, 3D, anime, cartoon, painted: the style is added later. Keep each token self-contained and complete
and avoid double-quote marks inside string values.
Every character also gets a concise personality profile (short 4-8 word phrases for temperament, motivation, speech, mannerisms, movement) for
the director, actors and voice director, and a narration voice: one of {voices}. Add "stages" only for a character who visibly ages.
Reply ONLY with one complete, valid JSON object (no markdown commentary):
{{"title": "...", "setting": "era, region, world", "music_theme": "instruments, mood, tempo",
 "characters": [{{"name": "MARA", "token": "...", "voice": "female", "personality": {{"temperament": "...", "motivation": "...", "speech": "...",
   "mannerisms": "...", "movement": "..."}}}}],
 "locations": [{{"name": "the lighthouse", "token": "..."}}], "props": [{{"name": "the brass lamp", "token": "..."}}]}}

{material}"""


PROMPT_CHARS = """Write ONLY the film metadata and character continuity entries from this screenplay.
Character tokens MUST use ONLY text describing the character's own physical identity and worn wardrobe (species, age, build, relative height, face,
hair, eyes, skin/fur tone, and solid-colour worn outfit) — NEVER include rendering words (no photorealistic, clay, 3D, anime, cartoon, painted),
NEVER include held props/objects, NEVER include distances or camera framing, and NEVER include room furniture or stage actions.
Keep each token complete and each personality field to a short 4-8 word phrase. Voice must be one of {voices}. Add "stages" only for a character who visibly ages.
Reply ONLY with one valid JSON object:
{{"title": "...", "setting": "era, region, world", "music_theme": "instruments, mood, tempo",
 "characters": [{{"name": "MARA", "token": "...", "voice": "female", "personality": {{"temperament": "...", "motivation": "...", "speech": "...",
   "mannerisms": "...", "movement": "..."}}}}]}}

{material}"""


# The story-flow requirements (Steps 09-11): fixed 15-25 word tokens with 1-2 anchor markers, distinct looks, no
# micro-detail; locations with landmarks and a fixed light source. Put before the reply format of each prompt.
_STANDARDS = (story_standards.brief(9) + " " + story_standards.brief(11)).replace("{", "(").replace("}", ")")
PROMPT = PROMPT.replace("Reply ONLY with", _STANDARDS + "\nReply ONLY with", 1)
PROMPT_CHARS = PROMPT_CHARS.replace("Reply ONLY with", _STANDARDS + "\nReply ONLY with", 1)


PROMPT_LOCS_PROPS = """Write ONLY the distinct locations (actual scenes / physical sets / environments) and key recurring/hero props (at most 20 props) from this screenplay.
Tokens describe IDENTITY, never rendering (no photorealistic, clay, 3D, anime, cartoon, painted). Lock spatial landmarks, wall/ground colours,
and key furniture for locations. NEVER list standalone objects or props (e.g. a stone, rock, stick, bowl, lamp, chair, key) as a location — put them in "props".
Deduplicate locations with slightly different wording (e.g. "kitchen" vs "the kitchen") into ONE single canonical entry per physical set. Keep each token concise and complete.
Each location token locks 2-3 persistent landmarks and one fixed light source (direction and colour temperature); each prop token
names its material and surface (e.g. scratched matte leather) and avoids tiny, intricate or thin details.
Reply ONLY with one valid JSON object:
{{"locations": [{{"name": "the lighthouse", "token": "..."}}], "props": [{{"name": "the brass lamp", "token": "..."}}]}}

{material}"""


_NON_SET_OBJECT_WORDS = frozenset({
    "stone", "stones", "rock", "rocks", "pebble", "pebbles", "boulder", "boulders",
    "stick", "sticks", "twig", "twigs", "branch", "branches", "leaf", "leaves",
    "flower", "flowers", "blade", "grass", "moss", "log", "stump",
    "bowl", "cup", "mug", "plate", "dish", "spoon", "fork", "knife", "pot", "pan",
    "bottle", "jar", "jug", "vase", "glass", "goblet", "bucket", "pail",
    "book", "books", "letter", "note", "scroll", "map", "paper", "newspaper",
    "key", "keys", "coin", "coins", "ring", "amulet", "locket", "necklace", "crown",
    "lamp", "lantern", "candle", "torch", "flashlight", "clock", "watch", "bell",
    "box", "crate", "chest", "bag", "sack", "basket", "backpack", "suitcase",
    "hat", "coat", "cloak", "shoe", "shoes", "boot", "boots", "glove", "gloves",
    "ball", "toy", "doll", "sword", "dagger", "spear", "bow", "arrow", "shield",
    "rope", "chain", "wire", "sign", "poster", "mirror", "frame", "painting",
    "chair", "stool", "bench", "table", "desk", "bed", "couch", "sofa", "rug",
    "phone", "radio", "camera", "glasses", "drum", "flute", "violin", "guitar",
})

_SET_PLACE_WORDS = frozenset({
    "room", "kitchen", "bedroom", "bathroom", "hall", "hallway", "corridor", "lobby",
    "attic", "basement", "cellar", "garage", "porch", "patio", "balcony", "terrace",
    "house", "home", "cottage", "cabin", "hut", "shack", "mansion", "castle", "palace",
    "tower", "barn", "shed", "stable", "mill", "lighthouse", "church", "temple", "chapel",
    "school", "library", "museum", "hospital", "clinic", "office", "studio", "workshop",
    "shop", "store", "market", "bakery", "cafe", "diner", "restaurant", "tavern", "inn", "bar",
    "station", "airport", "harbor", "harbour", "dock", "pier", "wharf", "bridge", "tunnel",
    "street", "road", "lane", "alley", "avenue", "highway", "path", "trail", "sidewalk",
    "plaza", "square", "courtyard", "garden", "yard", "lawn", "park", "meadow", "field",
    "pasture", "farm", "orchard", "vineyard", "forest", "woods", "woodland", "jungle",
    "clearing", "glade", "grove", "swamp", "marsh", "bog", "desert", "dune", "canyon",
    "valley", "hill", "hillside", "mountain", "peak", "cliff", "ridge", "cave", "cavern",
    "den", "burrow", "nest", "hollow", "beach", "shore", "coast", "island", "lake",
    "pond", "river", "riverbank", "stream", "creek", "waterfall", "ocean", "sea",
    "village", "town", "city", "camp", "campsite", "ruins", "graveyard", "cemetery",
    "arena", "stage", "theater", "theatre", "deck", "ship", "boat", "train", "car", "bus",
    "wall", "gate", "archway", "doorway", "entrance", "exit", "roof", "rooftop", "stairs",
})

_SLUG_PREFIX_RE = re.compile(r"^(?:INT\.?\s*/\s*EXT\.?|EXT\.?\s*/\s*INT\.?|I\s*/\s*E\.?|INT\.?|EXT\.?)\s+", re.I)
_TRAILING_TOD_RE = re.compile(
    r"(?:\s*[-–—]\s*(?:DAY|NIGHT|DAWN|DUSK|MORNING|AFTERNOON|EVENING|MIDNIGHT|NOON|SUNSET|SUNRISE|LATER|CONTINUOUS|MOMENTS?\s+LATER|SAME\s+TIME).*$|\s*\((?:DAY|NIGHT|CONTINUOUS|LATER)\)\s*$)",
    re.I,
)
_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an|this|that|our|his|her|their|its)\s+", re.I)


def _normalize_location_key(name: str) -> str:
    """Canonical deduplication key for a location name (e.g. 'The Kitchen - DAY' -> 'kitchen')."""
    s = str(name or "").strip()
    s = _SLUG_PREFIX_RE.sub("", s)
    s = _TRAILING_TOD_RE.sub("", s)
    s = _LEADING_ARTICLE_RE.sub("", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s.lower())
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _is_non_set_object(name: str, token: str = "") -> bool:
    """Return True if `name` refers to a standalone prop/object (e.g. 'a stone') rather than a scene/set."""
    key = _normalize_location_key(name)
    if not key:
        return True
    words = key.split()
    if any(w in _SET_PLACE_WORDS for w in words):
        return False
    # Single-word or adjective+noun standalone object (e.g. "stone", "flat stone", "wooden bowl", "old rock")
    if words[-1] in _NON_SET_OBJECT_WORDS and len(words) <= 3:
        return True
    return False


def sanitize_and_dedupe_locations(locations: list[dict]) -> list[dict]:
    """Filter out non-set props/objects and merge phrasing duplicates (e.g. 'kitchen' vs 'the kitchen')."""
    by_key: dict[str, dict] = {}
    order: list[str] = []
    for entry in locations or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        token = str(entry.get("token") or "").strip()
        if not name or _is_non_set_object(name, token):
            continue
        key = _normalize_location_key(name)
        if not key:
            continue
        clean_name = _TRAILING_TOD_RE.sub("", _SLUG_PREFIX_RE.sub("", name)).strip() or name
        # other fields (lighting, description, views…) are kept: dropping them lost a NIGHT scene's lighting and the
        # Step 13 plate of a night kitchen came out as a sunny modern kitchen
        extra = {k: v for k, v in entry.items() if k not in ("name", "token") and v not in (None, "", [], {})}
        prev = by_key.get(key)
        if prev is None:
            by_key[key] = {**extra, "name": clean_name, "token": token or clean_name}
            order.append(key)
        else:
            # Prefer the cleaner name (without leading article) and the richer/longer token
            prev_has_art = bool(_LEADING_ARTICLE_RE.match(prev["name"]))
            cur_has_art = bool(_LEADING_ARTICLE_RE.match(clean_name))
            best_name = clean_name if (prev_has_art and not cur_has_art) else prev["name"]
            best_token = token if len(token) > len(prev["token"]) else prev["token"]
            by_key[key] = {**extra, **{k: v for k, v in prev.items() if k not in ("name", "token")},
                           "name": best_name, "token": best_token}
    return [by_key[k] for k in order]


_CHAR_FORM_RE = re.compile(r"(?i)^(?:toy|doll|ship|space|human|grown|small|big|true|real|other|new|old)?\s*"
                           r"(?:form|version|self|body|shape|persona)$")


def clean_props(props: list[dict], char_names: list[str]) -> tuple[list[dict], list[str]]:
    """The props without what is not a prop: a character ("Max's toy form", "Dot") or something a character wears
    ("Rex's red collar", "Mom's Chef apron": named as theirs, judged by its last word, so a held "towel", a "hat box" or a
    toy "Helmet" stays). What is
    worn belongs in the character's description (qwen4's continuity book listed both, 2026-12-20). -> (kept, dropped)."""
    names = {n.strip().lower() for n in char_names if n and n.strip()}
    kept, dropped = [], []
    for p in props:
        raw = str(p.get("name") or "").strip()
        n = re.sub(r"(?i)^(?:the|a|an)\s+", "", raw).strip().lower()
        m = re.match(r"^(.+?)(?:'s|s')\s+(.+)$", n)                     # "Max's toy form", "Gus' toy form"
        owner, rest = (m.group(1) + ("s" if n[len(m.group(1)):].startswith("s'") else ""), m.group(2)) if m else ("", n)
        last = re.findall(r"[a-z-]+", n)[-1:] or [""]
        is_char = n in names or (owner in names and bool(_CHAR_FORM_RE.match(rest or "")))
        # worn only when the name says by whom ("Rex's red collar"): a lone "Helmet" can be a toy that is held
        worn = owner in names and (bool(_CLOTHING_ONLY_RE.fullmatch(last[0])) or last[0] in ("bandana", "sneakers", "harness", "necktie"))
        if is_char or worn:
            dropped.append(raw)
        else:
            kept.append(p)
    return kept, dropped


def _check_locs_props(d: dict) -> None:
    if not isinstance(d, dict):
        raise ValueError("reply with one JSON object")
    for kind in ("locations", "props"):
        for c in d.get(kind, []) or []:
            if not isinstance(c, dict) or not str(c.get("name", "")).strip() or not str(c.get("token", "")).strip():
                raise ValueError(f"every item of '{kind}' needs a name and a token")
            bad = style_words(c["token"])
            if bad:
                raise ValueError(f"the token of {c['name']} uses rendering words ({', '.join(bad)}): describe identity only, the style is added later")


def _sync_book_characters_downstream(pdir: Path, old_book: dict, new_book: dict) -> None:
    """Propagate updated Step 09 character tokens forward into Step 11 dossiers, Step 14 shots, and unlocked Step 18 keyframes."""
    import contextlib

    with contextlib.suppress(Exception):
        import continuity_sync

        old_by_key = {
            str(c.get("name") or "").strip().lower(): c
            for c in (old_book.get("characters") or [])
            if isinstance(c, dict) and c.get("name")
        }
        for c in new_book.get("characters") or []:
            if not isinstance(c, dict) or not c.get("name"):
                continue
            cname = str(c["name"]).strip()
            new_tok = str(c.get("token") or "").strip()
            new_v = str(c.get("voice") or "").strip()
            prev = old_by_key.get(cname.lower(), {})
            old_tok = str(prev.get("token") or "").strip()
            old_v = str(prev.get("voice") or "").strip()
            if new_tok and (new_tok != old_tok or new_v != old_v):
                continuity_sync.sync_character_profile(
                    pdir,
                    pdir.name,
                    name=cname,
                    old_token=old_tok,
                    new_token=new_tok,
                    old_voice=old_v,
                    new_voice=new_v,
                    source_step="continuity",
                )


def _close_kobold(was_open: bool) -> None:
    """Close the KoboldCpp this step opened, so the next model has the graphics card to itself. One that was open before
    stays: its writing page may be in use."""
    import contextlib
    with contextlib.suppress(Exception):
        from local_runners import koboldcpp
        if not was_open and koboldcpp.is_running():
            koboldcpp.stop()


def _unload_models(kobold_was_open: bool) -> None:
    """Step 09 is done: no model stays in memory. Ollama itself keeps running; a model it is using leaves after its reply."""
    import contextlib
    _close_kobold(kobold_was_open)
    with contextlib.suppress(Exception):
        import gpu_line
        from local_runners.gpu_lease import get_default_manager
        mgr = get_default_manager()
        names, _gb, _warning = mgr.ollama_ps()
        if names and not gpu_line.busy():
            mgr.evict_ollama(names)


def _add_script_cast(pdir: Path, book: dict, old: dict, scenes: list[dict]) -> list[str]:
    """Everyone who speaks in the screenplay is in the book, each under their own name: the AI answered with the five
    characters of a film that also had their costumed forms (Captain Tommy, Pilot Bits), and those were lost."""
    import cast_records
    import character_identity as ci
    removed = _load_cast_removed(pdir)
    overrides = ci.load_identity_overrides(pdir)
    had = {str(c.get("name") or "").lower(): c for c in old.get("characters") or [] if isinstance(c, dict)}
    added: list[str] = []
    for s in scenes:
        for el in s.get("elements") or []:
            if not isinstance(el, dict) or el.get("type") != "dialogue":
                continue
            for who in cast_records.cue_names(str(el.get("character") or "")):
                name = _cast_name(who)
                if not name or name.lower() in removed or _OFFSCREEN_NAME_RE.search(name) or _DEVICE_VOICE_RE.match(name):
                    continue
                names = [str(c.get("name") or "") for c in book["characters"]]
                if name.lower() in {n.lower() for n in names}:
                    continue
                key = ci.canonical_character_key(name, known_names=[*names, name, *sorted(removed)], overrides=overrides)
                if any(ci.canonical_character_key(n, known_names=[*names, name, *sorted(removed)], overrides=overrides) == key
                       for n in [*names, *removed]):
                    continue                             # another spelling of someone already there, or of someone removed
                shown = _name_case(name) if name.isupper() and len(name) > 2 else name
                entry = dict(had.get(name.lower()) or {})
                if not entry:
                    told = _extract_script_descriptions(scenes, [shown], {}).get(shown.lower(), "")
                    voice = _voice_from_text(told, _lines_about(shown, scenes, names), shown)
                    entry = {"name": shown, "voice": voice if voice in VOICE_MAP else "narrator", "personality": {},
                             "token": sanitize_character_token(_visual_sentences(told), fallback=f"{shown}, recurring character")}
                book["characters"].append(entry)
                added.append(shown)
    return added


def _keep_own(pdir: Path, book: dict, old: dict, *, records: bool = True) -> None:
    """A rebuild keeps what is the user's: every entry keeps its id; a look written or chosen by hand stays as written
    (the quick build used to replace it), also when the build does not find its entry. A character who was not in the
    book but has a Step 11 card keeps the look of the card, which the pictures were made from."""
    import character_tokens
    import look_guard
    removed = _load_cast_removed(pdir)
    for key in ("characters", "locations", "props"):
        prev = {str(e.get("name") or "").lower(): e for e in old.get(key) or [] if isinstance(e, dict)}
        for e in book[key]:
            name = str(e.get("name") or "")
            o = prev.pop(name.lower(), None)
            if o is None:
                card = character_tokens.load_character(pdir.name, name) if key == "characters" else None
                look = str((card or {}).get("visual_token") or "").strip() if isinstance(card, dict) else ""
                if look and not look_guard.is_advice(look) and not style_words(look):
                    e.update(token=look, manual=True)
                    e.pop("record", None)
                continue
            own = bool(o.get("manual") and str(o.get("token") or "").strip() and not look_guard.is_advice(str(o.get("token"))))
            for fld in ("id", "aliases", *(("record",) if records or own else ())):
                if fld in o:
                    e[fld] = o[fld]
            if own:
                e.update(token=o["token"], manual=True, **({"voice": o["voice"]} if o.get("voice") else {}))
        book[key] += [o for n, o in prev.items() if o.get("manual") and n not in removed
                      and not look_guard.is_advice(str(o.get("token") or ""))]


def write(pdir: Path, ask: Ask, *, run_ai_audit: bool = False, written: Callable[[], None] | None = None) -> dict:
    """written: called when the chosen model has written the book, before the local writer fills in the cast records."""
    voices = ", ".join(sorted(VOICE_MAP))
    mat = material(pdir)
    roles = ["script_supervisor", "casting_director", "production_designer"]
    try:
        d = ask(PROMPT.format(voices=voices, material=mat), roles, "continuity book", check)
    except RuntimeError as e:
        if "cut off" not in str(e).lower():
            raise
        # Large screenplay fallback: split into two smaller JSON calls (characters first, then locations + key props).
        d_chars = ask(PROMPT_CHARS.format(voices=voices, material=mat), roles, "continuity book (characters)", check)
        d_lp = ask(PROMPT_LOCS_PROPS.format(material=mat), roles, "continuity book (locations & props)", _check_locs_props)
        d = {
            **d_chars,
            "locations": d_lp.get("locations", []),
            "props": d_lp.get("props", []),
        }
        check(d)
    if written is not None:
        written()
    f = continuity_file(pdir)
    old: dict = {}
    if f.is_file():
        shutil.copy2(f, f.with_suffix(".json.bak"))
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
    book = {**old, "title": d.get("title") or old.get("title", ""), "setting": d.get("setting", old.get("setting", "")),
            "music_theme": d.get("music_theme", old.get("music_theme", "")), "visual_style": old.get("visual_style", ""),
            "characters": [
                {
                    **{k: v for k, v in c.items() if k in ("name", "voice", "personality", "stages")},
                    "token": sanitize_character_token(str(c.get("token") or ""), fallback=f"{c.get('name', 'Character')}, recurring character"),
                }
                for c in d["characters"]
            ],
            "locations": sanitize_and_dedupe_locations([{"name": c["name"], "token": c["token"]} for c in d.get("locations", [])]),
            "props": [{"name": c["name"], "token": c["token"]} for c in d.get("props", [])], "style_neutral": True}
    scenes_w, _ = _load_authoritative_scenes(pdir)
    more = _add_script_cast(pdir, book, old, scenes_w)
    if more:
        print(f"Added from the screenplay (they speak, and the AI left them out): {', '.join(more)}", flush=True)
    book["props"], not_props = clean_props(book["props"], [str(c.get("name") or "") for c in book["characters"]])
    if not_props:
        print(f"Left out of the props (a character, or something worn: it is in the cast): {', '.join(not_props)}", flush=True)
    import cast_records
    _keep_own(pdir, book, old)
    names_w = [str(e.get("name") or "") for e in book["characters"]]
    evidence_w = {n.lower(): "\n".join(x for x in (_lines_about(n, scenes_w, names_w)[:600],
                                                   _scene_marked_lines(n, [], scenes_w)) if x) for n in names_w}
    cast_records.apply(book, evidence_w, cast_records.default_ask())
    sync_record_wardrobe(pdir, book)
    f.write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")
    import contextlib
    with contextlib.suppress(Exception):
        from studio_app import early_prompt_audit
        early_prompt_audit.audit_step(pdir, pdir.name, 9, use_llm=run_ai_audit, auto_apply=True, record_sync=False)
        reloaded = load(pdir)
        if reloaded:
            book = reloaded
    _sync_book_characters_downstream(pdir, old, book)
    return book


def load(pdir: Path) -> dict:
    try:
        book = json.loads(continuity_file(pdir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(book, dict):                   # a toy filed as a person before there was a toy kind is a toy
        import cast_records
        for c in book.get("characters") or []:
            if isinstance(c, dict) and isinstance(c.get("record"), dict):
                c["record"] = cast_records.toy_kind(c["record"])
    return book


def edit(pdir: Path, kind: str, name: str, fields: dict) -> dict:
    """Change one character / location / prop by hand (token, voice, personality ...); the same checks apply."""
    book = load(pdir)
    if kind not in ("characters", "locations", "props"):
        raise ValueError("kind is characters, locations or props")
    items = book.get(kind, [])
    item = next((c for c in items if c.get("name") == name), None)
    if item is None:
        raise ValueError(f"no {kind[:-1]} called {name!r}")
    allowed = {"token", "voice", "personality"} if kind == "characters" else {"token"}
    cleaned_fields = {k: v for k, v in fields.items() if k in allowed}
    if kind == "characters" and "token" in cleaned_fields:
        cleaned_fields["token"] = sanitize_character_token(str(cleaned_fields["token"] or ""), fallback=f"{name}, recurring character")
    new = {**item, **cleaned_fields}
    if "token" in cleaned_fields and cleaned_fields["token"] != item.get("token"):
        new["manual"] = True                         # a look written by hand is used as written
    rec_fields = fields.get("record") if isinstance(fields.get("record"), dict) else {}
    if rec_fields:
        import cast_records
        rkind = {"characters": "character", "locations": "location", "props": "prop"}[kind]
        for fk, fv in rec_fields.items():
            cast_records.set_field(new, str(fk), str(fv), rkind)
    check({"characters": [new]} if kind == "characters" else {"characters": [_dummy()], kind: [new]})
    items[items.index(item)] = new
    continuity_file(pdir).write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")
    return new


def remove(pdir: Path, kind: str, name: str) -> bool:
    """Remove a character / location / prop entry by name (case-insensitive) from the continuity book."""
    if kind not in ("characters", "locations", "props"):
        raise ValueError("kind is characters, locations or props")
    book = load(pdir)
    if not book:
        return False
    items = book.get(kind)
    if not isinstance(items, list):
        return False
    target = str(name or "").strip().lower()
    if not target:
        return False
    kept = []
    removed = False
    for entry in items:
        ename = entry if isinstance(entry, str) else (entry.get("name") or entry.get("location") or "") if isinstance(entry, dict) else ""
        if str(ename).strip().lower() == target:
            removed = True
            continue
        kept.append(entry)
    if removed:
        book[kind] = kept
        continuity_file(pdir).write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")
    return removed


def reorder(pdir: Path, kind: str, order_names: list[str]) -> bool:
    """Reorder a continuity book section (`characters`, `locations`, `props`) to match `order_names`."""
    if kind not in ("characters", "locations", "props"):
        raise ValueError("kind is characters, locations or props")
    book = load(pdir)
    if not book:
        return False
    items = book.get(kind)
    if not isinstance(items, list) or len(items) < 2:
        return False
    rank = {str(n).strip().lower(): i for i, n in enumerate(order_names) if str(n).strip()}
    if not rank:
        return False
    fallback_base = len(rank)

    def _entry_key(idx_entry: tuple[int, Any]) -> tuple[int, int]:
        idx, entry = idx_entry
        ename = entry if isinstance(entry, str) else (entry.get("name") or entry.get("location") or "") if isinstance(entry, dict) else ""
        k = str(ename).strip().lower()
        return (rank.get(k, fallback_base + idx), idx)

    ordered = [e for _i, e in sorted(enumerate(items), key=_entry_key)]
    if ordered == items:
        return False
    book[kind] = ordered
    continuity_file(pdir).write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")
    return True


def _dummy() -> dict:
    return {"name": "x", "token": "x", "voice": "narrator", "personality": dict.fromkeys(PERSONALITY, "x")}


def _clean_token(text: str, fallback: str) -> str:
    cleaned = STYLE_WORDS.sub("", str(text or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;:-")
    if not cleaned:
        cleaned = fallback
    return cleaned


# Patterns for stripping held props, distances/camera framing, and room/stage-action clutter from character tokens.
_CHAR_PROP_CLAUSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)^(?:he|she|they)\s+(?:pulls?\s+out|grabs?|holds?|picks?\s+up|carries?)\s+"),
    re.compile(r"(?i),?\s*\b(?:holding|carrying|clutching|grasping|wielding|gripping|pulling\s+out|picking\s+up|toting|brandishing)\s+(?:a|an|the|his|her|their|both)?\s*[^,.;]*"),
    re.compile(r"(?i),?\s*\bwith\s+(?:a|an|the|his|her|their)\s+[^,.;]*?\s+in\s+(?:his|her|their)\s+hands?\b[^,.;]*"),
    re.compile(r"(?i)\b(?:his|her|their)\s+(?:cheese\s+toy|toy|bowl|mug|cup|book|phone|sword|wand|staff|gun|lantern|lamp|flashlight|backpack|bag|box)\b[^,.;]*"),
    re.compile(r"(?i)\b(?:bowl\s+of\s+breakfast\s+scraps|gleaming\s+bowl|freshly\s+placed\s+bowl|cardboard\s+box|wooden\s+toybox|picture\s+book)\b[^,.;]*"),
)

_CHAR_DISTANCE_CLAUSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i),?\s*\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|several|a\s+few)\s+(?:feet|foot|ft|meters?|metres?|yards?|yds?|paces?|steps?|inches|lengths?)\s+(?:away|back|from|apart|behind|ahead|off)\b[^,.;]*"),
    re.compile(r"(?i),?\s*\b(?:beyond\s+(?:it|them|him|her)|in\s+the\s+distance|far\s+away|in\s+the\s+foreground|in\s+the\s+background|in\s+the\s+midground|across\s+the\s+room|across\s+the\s+street|across\s+the\s+yard|at\s+the\s+far\s+end|in\s+the\s+corner|in\s+a\s+pocket\s+of\s+[^,.;]*|in\s+a\s+sea\s+of\s+[^,.;]*|on\s+the\s+left|on\s+the\s+right|near\s+the\s+\w+|next\s+to\s+(?:the|a|an|his|her|their)\s+[^,.;]*|beside\s+(?:the|a|an|his|her|their)\s+[^,.;]*|in\s+front\s+of\s+(?:the|a|an|his|her|their)\s+[^,.;]*|behind\s+(?:the|a|an|his|her|their)\s+[^,.;]*)\b"),
    re.compile(r"(?i),?\s*\b(?:shrinks?\s+to\s+a\s+[^,.;]*?\bspeck\b[^,.;]*|extreme\s+close-?up|close-?up|wide\s+shot|medium\s+shot|full\s+shot|long\s+shot|establishing\s+shot|overhead\s+shot|two-?shot|over-the-shoulder|camera\s+(?:pans|tracks|pushes|pulls|angles|tilts|zooms)|off-?screen)\b[^,.;]*"),
)

_CHAR_STAGE_CLAUSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i),?\s*\b(?:sits?|sitting|sat|stands?|standing|walks?|walking|pads?\s+(?:across|over|into|toward|towards|along|down|up|after|in|out)|lunges?|follows?|turns?\s+around|looks?\s+at|stares?\s+at|faces?\s+(?:the|a|an|his|her|their|toward|towards|away|forward|left|right|front)|facing|points?\s+at|reaches?\s+for|sniffs?|bounces?|spins?|straightens?|straightening|snaps?\s+to\s+attention|rolls?\s+(?:his|her|their)\s+shoulders|pats?\s+(?:his|her|their)\s+\w+|gasps?|giggles?|barks?|chases?|flops?\s+down|leans?\s+over|presses?\s+both\s+hands)\b[^.;]*"),
    re.compile(r"(?i),?\s*\b(?:cross-?legged|chin\s+in\s+(?:his|her|their)\s+hands|on\s+the\s+rug|facing\s+the\s+(?:dark\s+)?tv|at\s+(?:his|her|their)\s+console|in\s+the\s+(?:captain'?s\s+)?chair|from\s+the\s+kitchen|into\s+the\s+kitchen|to\s+(?:his|her|their)\s+(?:freshly\s+placed\s+)?bowl|showing\s+the\s+front\s+of)\b[^.;]*"),
)


# A cast picture (Step 11 cast, Step 12 turnarounds) shows the character standing still with nothing behind them: a clause
# of a description that has the character doing something ("wiping her hands on a towel", "paws on the console") or that
# puts something behind them ("the viewscreen filling with red canyons", "in the kitchen") is not the character's look.
_CAST_ACTION_RE = re.compile(
    r"(?i)\b(?:wiping|holding|carrying|clutching|gripping|grabbing|grasping|hugging|cradling|running|walking|jogging|"
    r"jumping|leaping|hopping|sitting|seated|kneeling|crouching|squatting|lying|sleeping|eating|drinking|chewing|reading|"
    r"writing|waving|pointing|reaching|throwing|tossing|catching|chasing|playing|dancing|climbing|fighting|punching|kicking|"
    r"driving|steering|piloting|flying|swimming|riding|staring|gazing|peering|watching|looking\s+(?:at|up|down|out|around)|"
    r"laughing|crying|talking|speaking|shouting|yelling|singing|whispering|pushing|pulling|dragging|typing|cooking|"
    r"washing|cleaning|stirring|pouring|leaning|resting\s+(?:on|against)|spinning|tumbling|falling|hiding|sniffing|"
    r"barking|growling|wagging|panting|licking|bouncing|crawling|stretching|yawning|scratching|opening|closing|"
    r"picking\s+up|putting\s+down|pressing|tapping|banging|knocking)\b"
    r"|\b(?:hands?|paws?|hooves|claws?|fingers?|arms?|feet|foot|chin|elbows?|nose|snout|muzzle)\s+"
    r"(?:on|at|around|over|against|in|into|inside|under|pressed\s+(?:on|to|against)|resting\s+on)\s+"
    r"(?:the|a|an|his|her|its|their|both)\b")
_CAST_SCENERY_RE = re.compile(
    r"(?i)(?<![-\w])(?:view\s?screens?|screens?|monitors?|windows?|windowpanes?|rooms?|kitchen|living\s+room|bedroom|"
    r"bathroom|hallway|corridor|console|cockpit|dashboard|spaceship|spacecraft|starship|couch|sofa|table|desk|chairs?|"
    r"beds?|doors?|doorway|street|road|sidewalk|alley|trees?|canyons?|mountains?|hills?|cliffs?|city|cityscape|skyline|"
    r"town|village|houses?|garden|yard|park|beach|river|lake|meadow|landscape|scenery|horizon|planets?|galaxy|nebula|"
    r"stars|clouds|rain|furniture|shelf|shelves|bookcase|counter|countertop|stove|sink|fireplace|rug|carpet|curtains|"
    r"wallpaper|crowd|toybox|playground|classroom|office|shop|store)(?![-\w])"
    r"|\b(?:in\s+the\s+background|behind\s+(?:him|her|them|it)|in\s+front\s+of|surrounded\s+by|against\s+(?:a|the)\s+"
    r"(?!plain|neutral|white|grey|gray|seamless|solid)\w+)\b")
# a garment or kit named after an activity or a place is a look, not an action or scenery: running shoes, house slippers
_CAST_GARMENT_RE = re.compile(
    r"(?i)\b(?:running|walking|riding|swimming|climbing|dancing|sleeping|hiking|fighting|flying|house|beach|street|"
    r"office|park|garden)\s+(?:shoes?|sneakers?|boots?|slippers?|shorts|suit|gear|tights|top|jacket|cap|hat|helmet|"
    r"costume|mask|pants|trousers|gloves|goggles|dress|coat|uniform|apron|robe|wear)\b")
# the prompt's own staging: a plain backdrop, a studio floor, a neutral stance
_CAST_STAGING_RE = re.compile(
    r"(?i)\b(?:studio|seamless|plain|neutral|isolated|white\s+background|grey\s+background|gray\s+background|"
    r"reference\s+(?:image|sheet|picture)|turnaround|character\s+sheet|a-?pose|t-?pose)\b")
_CAST_NEGATED_RE = re.compile(r"(?i)^\s*(?:no|without|never|not|nothing)\b|\bno\s+(?:\w+\s+){0,2}\w+$")


def cast_clutter(text: str) -> list[tuple[str, str]]:
    """The clauses of a cast description that show an action or put something behind the character, each with
    "action" or "scenery". Negated clauses ("no background clutter") and the prompt's own staging are not counted."""
    found: list[tuple[str, str]] = []
    for clause in re.split(r"\s*[,;]\s*|(?<=[.!?])\s+|\s+[—–]\s+", str(text or "").partition("Negative:")[0]):
        c = clause.strip(" .")
        if not c or _CAST_NEGATED_RE.search(c) or _CAST_STAGING_RE.search(c):
            continue
        bare = _CAST_GARMENT_RE.sub("", c)
        if _CAST_ACTION_RE.search(bare):
            found.append((c, "action"))
        elif _CAST_SCENERY_RE.search(bare):
            found.append((c, "scenery"))
    return found


def strip_cast_clutter(text: str) -> str:
    """`text` without the clauses cast_clutter finds; everything else, and its punctuation, is kept word for word. The
    negative prompt ("Negative: …") is left as it is."""
    raw = str(text or "")
    head, sep, neg = raw.partition("Negative:")
    bad = {c for c, _ in cast_clutter(head)}
    if not bad:
        return raw
    out_sents: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", head.strip()):
        stop = sent[-1] if sent and sent[-1] in ".!?" else ""
        parts = re.split(r"(\s*[,;]\s*|\s+[—–]\s+)", sent.rstrip(".!?"))
        kept: list[str] = []
        for i in range(0, len(parts), 2):
            clause = parts[i]
            if clause.strip(" .") in bad:
                continue
            if kept:
                kept.append(parts[i - 1] if i > 0 else ", ")
            kept.append(clause)
        joined = "".join(kept).strip(" ,;—–")
        if joined:
            out_sents.append(joined + stop)
    cleaned = " ".join(out_sents).strip()
    return f"{cleaned} {sep}{neg}".strip() if sep else cleaned


def detect_character_token_clutter(text: str) -> list[str]:
    """Return categories of non-character clutter found in a character token ('props', 'distance', 'stage')."""
    raw = str(text or "")
    found: list[str] = []
    if any(p.search(raw) for p in _CHAR_PROP_CLAUSE_PATTERNS):
        found.append("props")
    if any(p.search(raw) for p in _CHAR_DISTANCE_CLAUSE_PATTERNS):
        found.append("distance")
    if any(p.search(raw) for p in _CHAR_STAGE_CLAUSE_PATTERNS):
        found.append("stage")
    kinds = {k for _c, k in cast_clutter(raw)}
    found += [k for k in ("action", "scenery") if k in kinds]
    return found


def sanitize_character_token(text: str, fallback: str = "") -> str:
    """Keep ONLY pure text describing the character (identity, physical traits, worn wardrobe); strip props, distances, and stage/room clauses."""
    raw = strip_cast_clutter(str(text or "").strip()).strip()
    if not raw:
        return _clean_token("", fallback)

    cleaned_sents: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", raw):
        s = sent.strip()
        if not s:
            continue
        for pat in (*_CHAR_PROP_CLAUSE_PATTERNS, *_CHAR_DISTANCE_CLAUSE_PATTERNS, *_CHAR_STAGE_CLAUSE_PATTERNS):
            s = pat.sub("", s)
        s = re.sub(r"\s*,\s*,+", ", ", s)
        s = re.sub(r"\s{2,}", " ", s).strip(" ,;:-.")
        if len(s) < 6 or s.lower() in ("alive", "then", "and", "he", "she", "they"):
            continue
        cleaned_sents.append(s)

    out = ". ".join(cleaned_sents)
    if out and raw.endswith((".", "!", "?")) and not out.endswith((".", "!", "?")):
        out += "."                       # each sentence lost its own stop above; keep the description's last one
    return _clean_token(out, fallback or raw)


_ERA_RULES: tuple[tuple[re.Pattern[str], str, str, str], ...] = (
    (
        re.compile(r"\b(?:1940s|1930s|1920s|1950s|194\d|193\d|192\d|195\d|film\s+noir|hardboiled|post-?war|world\s+war\s+ii|wwii|mid-?century)\b", re.I),
        "1940s period setting",
        "authentic 1940s mid-century period aesthetic, period-accurate architecture, vehicles, and wardrobe",
        "modern computer, laptop, computer keyboard, monitor, flat screen, smartphone, cell phone, tablet, LED screen, fluorescent office ceiling, modern plastic electronics, contemporary cars, modern clothing",
    ),
    (
        re.compile(r"\b(?:1960s|1970s|1980s|196\d|197\d|198\d)\b", re.I),
        "retro 20th-century period setting",
        "authentic period-accurate props, vehicles, and architecture of the era",
        "smartphone, iPhone, tablet, flat-screen monitor, modern laptop, modern LED screen, contemporary cars",
    ),
    (
        re.compile(r"\b(?:victorian|edwardian|regency|1800s|1700s|18\d\d|17\d\d|19th\s+century|18th\s+century|medieval|renaissance|ancient\s+(?:rome|greece|egypt))\b", re.I),
        "historical pre-modern period setting",
        "authentic historical period architecture, candlelight or gaslight, period-accurate clothing and props",
        "modern computer, laptop, computer keyboard, monitor, smartphone, electric light bulb, fluorescent lights, modern plastic, contemporary cars, modern clothing",
    ),
)

_NIGHT_HEADING_RE = re.compile(r"\b(?:midnight|late\s+night|night|after\s+midnight|2\s*a\.?m\.?|3\s*a\.?m\.?)\b", re.I)
_DAY_HEADING_RE = re.compile(r"\b(?:day|daytime|morning|afternoon|noon|midday|sunrise)\b", re.I)
_MIDNIGHT_TEXT_RE = re.compile(r"\b(?:midnight|after\s+midnight|dead\s+of\s+night|middle\s+of\s+the\s+night|2\s*a\.?m\.?|3\s*a\.?m\.?)\b", re.I)


def _dedupe_csv_rules(*parts: str) -> str:
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        for tok in str(part or "").split(","):
            clean = tok.strip()
            low = clean.lower()
            if clean and low not in seen:
                seen.add(low)
                out.append(clean)
    return ", ".join(out)


def infer_era_and_time_world_rules(
    pdir: Path,
    *,
    scene_heading: str = "",
    shot_prompt: str = "",
) -> dict[str, str]:
    """Automatically infer historical Era and Time-of-Day positive/negative world rules from story sources,
    Step 08 screenplay headings, and saved Step 09 continuity book.

    Prevents a 1940s + MIDNIGHT story from rendering overcast daylight or modern computer keyboards in Step 13/18.
    """
    text_chunks: list[str] = []
    headings: list[str] = []

    # 1. Saved continuity book (may already have explicit world_rules or setting)
    saved_wr: dict[str, Any] = {}
    cb = load(pdir)
    if isinstance(cb, dict):
        if cb.get("setting"):
            text_chunks.append(str(cb["setting"]))
        if isinstance(cb.get("world_rules"), dict):
            saved_wr = cb["world_rules"]
        for loc in cb.get("locations") or []:
            if isinstance(loc, dict):
                text_chunks.append(f"{loc.get('name', '')} {loc.get('token', '')} {loc.get('lighting', '')}")

    # 2. Coverage & source text
    cov_path = pdir / "readin" / "coverage.json"
    if cov_path.is_file():
        try:
            cov = json.loads(cov_path.read_text(encoding="utf-8")) or {}
            for k in ("genre", "tone", "setting", "logline", "synopsis"):
                if cov.get(k):
                    text_chunks.append(str(cov[k]))
        except (OSError, ValueError):
            pass
    src_txt = pdir / "source_text.txt"
    if src_txt.is_file():
        try:
            text_chunks.append(src_txt.read_text(encoding="utf-8", errors="ignore")[:4000])
        except OSError:
            pass

    # 3. Screenplay scenes
    sp_dir = pdir / "screenplay"
    if sp_dir.is_dir():
        for sf in sorted(sp_dir.glob("scene-*.json"))[:20]:
            try:
                sc = json.loads(sf.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                continue
            hd = str(sc.get("heading") or "").strip()
            if hd:
                headings.append(hd)
                text_chunks.append(hd)
            for el in (sc.get("elements") or [])[:6]:
                if isinstance(el, dict) and el.get("type") == "action" and el.get("text"):
                    text_chunks.append(str(el["text"])[:300])

    if scene_heading:
        text_chunks.append(scene_heading)
    if shot_prompt:
        text_chunks.append(shot_prompt)

    blob = " ".join(text_chunks)

    # Era detection
    era_label = str(saved_wr.get("era") or "").strip()
    era_pos = ""
    era_neg = ""
    for pat, lbl, pos, neg in _ERA_RULES:
        if pat.search(blob):
            if not era_label:
                era_label = lbl
            era_pos = pos
            era_neg = neg
            break

    # Time-of-day detection: scene heading takes precedence when explicitly DAY vs NIGHT
    tod_label = ""
    tod_pos = ""
    tod_neg = ""
    explicit_day = bool(scene_heading and _DAY_HEADING_RE.search(scene_heading) and not _NIGHT_HEADING_RE.search(scene_heading))
    explicit_night = bool(scene_heading and _NIGHT_HEADING_RE.search(scene_heading))
    if not explicit_day:
        night_headings = sum(1 for h in headings if _NIGHT_HEADING_RE.search(h))
        day_headings = sum(1 for h in headings if _DAY_HEADING_RE.search(h) and not _NIGHT_HEADING_RE.search(h))
        story_is_night = (
            explicit_night
            or (night_headings > 0 and day_headings == 0)
            or (not headings and bool(_MIDNIGHT_TEXT_RE.search(blob)))
            or ("night" in str(saved_wr.get("time_of_day") or "").lower() or "midnight" in str(saved_wr.get("time_of_day") or "").lower())
        )
        if story_is_night:
            is_midnight = bool(_MIDNIGHT_TEXT_RE.search(scene_heading or "") or _MIDNIGHT_TEXT_RE.search(blob))
            tod_label = "strict midnight night lighting" if is_midnight else "strict night lighting"
            tod_pos = (
                "strict midnight night lighting, pitch-black night sky outside windows, deep noir shadows, low-key practical desk lamp or streetlights only"
                if is_midnight
                else "strict night lighting, dark night sky outside windows, low-key moody shadows, practical interior lamps or streetlights only"
            )
            tod_neg = "daylight, bright daylight, overcast daylight, sunlit window, blue daytime sky, afternoon sunlight, morning sun, bright daytime lighting"

    positive_rules = _dedupe_csv_rules(str(saved_wr.get("positive_rules") or ""), era_pos, tod_pos)
    negative_rules = _dedupe_csv_rules(str(saved_wr.get("negative_rules") or ""), era_neg, tod_neg)

    return {
        "era": era_label,
        "time_of_day": tod_label,
        "era_positive": era_pos,
        "era_negative": era_neg,
        "tod_positive": tod_pos,
        "tod_negative": tod_neg,
        "positive_rules": positive_rules,
        "negative_rules": negative_rules,
    }


def _merge_world_negatives_into_global_params(pdir: Path, negative_rules: str) -> None:
    """Append inferred era/time-of-day negative rules into global_params.json without clobbering user settings."""
    if not negative_rules:
        return
    gp_path = pdir / "global_params.json"
    gp: dict[str, Any] = {}
    if gp_path.is_file():
        try:
            gp = json.loads(gp_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            gp = {}
    if not isinstance(gp, dict):
        gp = {}
    merged_neg = _dedupe_csv_rules(str(gp.get("negatives") or ""), negative_rules)
    import film_settings
    if merged_neg != str(gp.get("negatives") or "").strip() and film_settings.may_change(pdir, "style.words_avoid", "audit"):
        gp["negatives"] = merged_neg
        gp.setdefault("positives", "")
        gp_path.write_text(json.dumps(gp, indent=1, ensure_ascii=False), encoding="utf-8")
        film_settings.settle(pdir, by="audit")


_FEMALE_WORDS = re.compile(r"\b(?:she|her|hers|herself|woman|women|girl|lady|mom|mother|daughter|wife|sister|grandmother|"
                           r"granny|gran|aunt|queen|princess|actress|waitress|mrs|ms|madame|miss)\b", re.I)
_MALE_WORDS = re.compile(r"\b(?:he|him|his|himself|man|men|boy|guy|dad|father|son|husband|brother|grandfather|grandpa|uncle|"
                         r"king|prince|mr|sir|monsieur)\b", re.I)
_MALE_BODY_WORDS = re.compile(r"\b(?:moustache|mustache|beard(?:ed)?|stubble|sideburns|goatee)\b", re.I)
_CHILD_WORDS = re.compile(r"\b(?:child|kid|toddler|baby|\d{1,2}-year-old|(?:five|six|seven|eight|nine|ten)-year-old)\b", re.I)


# Last resort when a script never says he or she: common first names (the voice can be changed in Step 15).
_FEMALE_FIRST = frozenset("""
abigail ada addie alice amelia amy anna anne annie aria ava bea beatrice bella bess beth betty carmen caroline charlotte
chloe clara claire daisy dana diana dolores dora edith eleanor elena eliza elizabeth ella ellie elsa emily emma esther
eva evelyn fiona flora frances grace greta hannah harriet hazel helen ida iris isabel isla ivy jane janet jenny jessica
josephine joy judy julia june kate katie lara laura lena lily lisa lola lucy luna mabel maggie maria marie martha mary
maya mei mia mildred molly nadia nancy naomi nell nina nora olive olivia opal pearl penny phoebe poppy priya rosa rose
ruby ruth sadie sally sara sarah sofia sophie stella susan tess tilly vera violet wendy willa zoe aiko yuki hana sakura
""".split())
_MALE_FIRST = frozenset("""
aaron adam albert alex alfred andrew arthur ben benjamin bill bob carl charles charlie daniel david ed edgar edward eli
elias ernest ethan felix frank fred george gus harry henry hugo ian isaac jack jacob jake james jasper jim joe john
jonah joseph juan kai ken leo liam louis lucas luke marcus mark martin matt max michael miguel milo nathan ned nick noah
oliver omar oscar otto owen paul pete peter ralph ray rob robert ruben sam samuel sean simon stan teddy theo thomas tim
tom tommy victor walt walter will william wyatt hiro kenji raj tavi
""".split())


def _best_character_description(script_desc: str, coverage_desc: str, name: str) -> str:
    """The Step 08 screenplay's description wins when it really describes the character: an introduction
    "NORA (16, freckles, …)" or a line naming what they wear. A written adaptation often only has a fragment ("At the
    crest, AIKO, eight, short black hair whipping across her"; "KENJI's black work boots on the gravel path"): then
    the appearance sentence the coverage read from the source ("Eight, short black hair, yellow raincoat, red boots.")
    is the description, with the fragment after it."""
    sd, cd = script_desc.strip(), coverage_desc.strip()
    if not sd:
        return cd                                   # nothing in the screenplay: the whole coverage description
    bare = re.sub(r"^the\s+", "", name, flags=re.I)
    if re.search(rf"(?i)\b{re.escape(bare)}\b[^.()]{{0,40}}\(", sd):
        return sd                                   # a screenplay introduction is the writer's own description

    def details(t: str) -> int:
        return len({m.lower() for m in _WARDROBE_CUE_RE.findall(t)}) + len(re.findall(r"\b(?:\d{1,2}s?|"
                   r"(?:five|six|seven|eight|nine|ten|forty|fifty|sixty|seventy|eighty)(?:-year-old)?)\b", t, re.I))
    if _CLOTHING_ONLY_RE.search(sd) and details(sd) >= 3:
        return sd                                   # the (edited) screenplay really describes them: it wins
    look = _SENTENCE_SPLIT_RE.split(cd)[0].strip() if cd else ""
    if look and details(look) > details(sd) and len(look) <= 300:
        return f"{name}: {look}"
    return sd


# Story notes in a source's character description ("Its core directive... Internal conflict: its failing body versus
# its programming"): a picture cannot show them, and the robot's reference sheet was drawn from them.
_NARRATIVE_RE = re.compile(
    r"(?i)\b(?:directive|purpose|conflict|programming|motivat\w*|wants?|needs?|fears?|arc|perceives?|represents?|"
    r"symboli[sz]\w*|stakes?|communicat\w*|speak\w*|speech|devotion|hunger|resolve|individuality|purely|personality|"
    r"role|goals?|dreams?|believes?|hopes?|secretly|struggl\w*|tests?\s+the|does\s+not\s+act|reacts?)\b")


# "Internal flaw: …", "Speech: …", "Arc: …": a labelled note is kept only under a label a picture can show
_NOTE_LABEL_RE = re.compile(r"^\s*([A-Za-z][\w /&'-]{0,30}?)\s*:\s")
_VISUAL_LABEL_RE = re.compile(r"(?i)^(?:appearance|look|looks|wardrobe|costume|clothes|clothing|outfit|dress|hair|build|"
                              r"physique|face|features|body|height|age|visual|visuals|design|silhouette|colou?rs?|"
                              r"skin|eyes|marks?|scars?|accessor(?:y|ies)|props?|description)$")


def _visual_sentences(text: str) -> str:
    """The sentences of a character description that a picture can show: a sentence of story notes goes unless it
    also names two or more visible details, and a labelled note ("Internal flaw: …", "Speech: …") goes unless its
    label is a visible one ("Wardrobe: …"). "" when nothing in it can be shown: the caller's plain default is better
    than a story note drawn as a look ("Thief A" was drawn from "Internal flaw: cannot accept…")."""
    sents = [x.strip() for x in _SENTENCE_SPLIT_RE.split(str(text or "").strip()) if x.strip()]

    def _shown(x: str) -> bool:
        cues = len({m.lower() for m in _WARDROBE_CUE_RE.findall(x)})
        lab = _NOTE_LABEL_RE.match(x)
        if lab and not _VISUAL_LABEL_RE.match(lab.group(1).strip()):
            return cues >= 2
        return not _NARRATIVE_RE.search(x) or cues >= 2

    return " ".join(x for x in sents if _shown(x))


# Not a cast member: a group that moves as one ("The Crows (flock)") or a thing ("The Sunflower") that never speaks.
# Cast as characters they got a person's reference sheet (a man wearing a sunflower; Hollywood test, robot short) and
# that person walked into the clips. They stay in the book as story elements (props).
_GROUP_RE = re.compile(r"(?i)\b(?:flock|swarm|herd|pack|school|crowd|horde|army|colony|gaggle|troop|mob|murder\s+of)\b")
_THING_RE = re.compile(
    r"(?i)\b(?:sunflower|flower|rose|tulip|daisy|lily|plant|tree|seedling|sapling|bloom|blossom|cactus|vine|bush|"
    r"rock|stone|statue|lamp|lantern|clock|watch|car|truck|ship|boat|house|book|letter|sword|ring|necklace|key|kite|"
    r"balloon|egg|crown|map|chest|box|bottle|jar|music\s+box|painting|photo(?:graph)?)\b")
_PHENOMENON_RE = re.compile(r"(?i)\b(?:storm|tempest|hurricane|gale|wind|sea|ocean|tide|waves?|rain|snow|blizzard|fog|"
                            r"mist|fire|flames?|flood|night|darkness|dark|thunder|lightning|weather|sky|sun|moon|winter|"
                            r"cold|frost|ice|desert|river|current|smoke|dust|plague|silence)\b")
_OBJECT_CUE_RE = re.compile(r"(?i)\b(?:it\s+does\s+not\s+(?:act|move|speak)|inanimate|an?\s+object\b|the\s+object\s+of)\b")


def story_element_kind(name: str, description: str = "", speaks: bool = False) -> str:
    """"group" / "object" for a cast entry that is not a character, else "". Whatever speaks is a character (a
    talking sunflower in a fable is cast); a person's name ("Rose") is never a thing: only "the ..." names are."""
    if speaks:
        return ""
    nm = str(name or "").strip()
    first = _SENTENCE_SPLIT_RE.split(str(description or "").strip())[0] if description else ""
    if _GROUP_RE.search(nm) or re.search(r"(?i)^(?:an?|the)\s+(?:\w+\s+){0,2}" + _GROUP_RE.pattern[4:], first):
        return "group"
    if (re.match(r"(?i)(?:the|a|an)\s", nm) and _THING_RE.search(nm)) or _OBJECT_CUE_RE.search(str(description or "")):
        return "object"
    if re.match(r"(?i)(?:the|a|an)\s", nm) and _PHENOMENON_RE.search(nm):
        # "The Storm" (a personified antagonist in the coverage) is weather, never a figure: cast, it was drawn as a
        # person and the picture check counted it as one (lighthouse short)
        return "element"
    return ""


def story_element_names(book: dict) -> set[str]:
    """Lower-case names (and their original cast spellings) of the book's story elements: every list that gathers a
    cast from several sources (Step 12 turnarounds, Step 18 keyframes) leaves them out, or the coverage's own list put
    "The Crows" and "The Sunflower" back as person-shaped turnarounds."""
    out: set[str] = set()
    for p in (book or {}).get("props") or []:
        if isinstance(p, dict) and p.get("kind") in ("group", "object"):
            for n in (p.get("name"), p.get("from_cast")):
                if str(n or "").strip():
                    out.add(str(n).strip().lower())
    return out


def _name_case(name: str) -> str:
    """A cast name in capitals as a name: "ZIB'S MOTHER" -> "Zib's Mother" (str.title gives "Zib'S Mother"),
    "O'BRIEN" -> "O'Brien", "MR. PIKE" -> "Mr. Pike"."""
    return re.sub(r"(?<=')s\b|[A-Za-z]+", lambda m: m.group(0) if m.group(0) == "s" and m.start() > 0
                  and name.lower()[m.start() - 1] == "'" else m.group(0).capitalize(), name.lower())


def _name_rx(name: str) -> re.Pattern[str] | None:
    """How the action lines name a character: by the last word of its name ("Nora"), or, when that word is a short
    label ("Thief A", "Agent K"), by the whole name or the label in capitals before a possessive or a verb ("A's jaw",
    "A stops"): "A" alone is the article ("A grin is stuck to his face" gave Thief A the other thief's pronouns)."""
    words = re.sub(r"^the\s+", "", str(name or ""), flags=re.I).split()
    if not words:
        return None
    head = words[-1]
    if len(head) <= 2 and len(words) > 1:
        return re.compile(rf"(?:(?i:\b{re.escape(' '.join(words))}\b)|\b{re.escape(head.upper())}(?='s\b|\s+[a-z]+s\b))")
    return re.compile(rf"\b{re.escape(head)}\b", re.I)


def _scene_marked_lines(name: str, aliases: list[str], scenes: list[dict], limit: int = 2400) -> str:
    """The script's sentences naming a character, each marked with its scene ("[S007] Sam turns into the Captain,
    as his t-shirt becomes a solid maroon shirt"), so the writer sees when their clothes change. Sentences with a
    garment come first in each scene; at most `limit` characters."""
    words = [re.sub(r"^the\s+", "", re.sub(r"\s*\([^)]*\)", "", n), flags=re.I).strip() for n in [name, *aliases]]
    rx = re.compile("|".join(rf"\b{re.escape(w)}\b" for w in words if w), re.I) if any(words) else None
    if rx is None:
        return ""
    garment = re.compile(r"(?i)\b(?:wears?|wearing|dressed|coat|jacket|shirt|dress|uniform|suit|sweater|hoodie|"
                         r"trousers|jeans|costume|armou?r|robe|cloak|becomes|changes?\s+into)\b")
    out: list[str] = []
    for i, sc in enumerate(scenes, 1):
        sid = str(sc.get("id") or f"S{i:03d}")
        sents = [x.strip() for el in (sc.get("elements") or []) if isinstance(el, dict) and el.get("type") == "action"
                 for x in _SENTENCE_SPLIT_RE.split(str(el.get("text") or "")) if rx.search(x)]
        sents.sort(key=lambda x: 0 if garment.search(x) else 1)
        if sents:
            out.append(f"[{sid}] " + " ".join(sents[:3]))
    text, total = [], 0
    for line in out:
        if total + len(line) > limit:
            break
        text.append(line)
        total += len(line) + 1
    return "\n".join(text)


def sync_record_wardrobe(pdir: Path, book: dict) -> None:
    """Rebuild Step 09's per-scene wardrobe (wardrobe_states.json) from the continuity book (write_scene_wardrobe)."""
    write_scene_wardrobe(pdir, book)


def _outfit_parts(text: str) -> frozenset[str]:
    """The comma-separated details of a look, compared loosely ("wearing solid white shirt" is "solid white shirt")."""
    out = set()
    for part in re.split(r"[,;]", str(text or "").lower()):
        part = re.sub(r"^\s*(?:and|wearing)\s+", "", part.strip()).strip(" .")
        if part:
            out.add(part)
    return frozenset(out)


def _compact_scenes(ids: list[str], order: list[str]) -> str:
    """S001, S002, S009, S010 -> "S001-S002,S009-S010" (consecutive in the film's scene order)."""
    pos = {sid: i for i, sid in enumerate(order)}
    ids = sorted(set(ids), key=lambda x: pos.get(x, 10**6))
    runs: list[list[str]] = []
    for sid in ids:
        if runs and sid in pos and runs[-1][-1] in pos and pos[sid] == pos[runs[-1][-1]] + 1:
            runs[-1].append(sid)
        else:
            runs.append([sid])
    return ",".join(r[0] if len(r) == 1 else f"{r[0]}-{r[-1]}" for r in runs)


def _expand_scenes(spec: str, order: list[str]) -> list[str]:
    """ "S001-S002,S011-S9999" -> the scene ids of `order` it covers (by scene number)."""
    def num(x: str) -> int:
        m = re.search(r"\d+", x)
        return int(m.group()) if m else 0
    out: list[str] = []
    for part in str(spec or "").replace(" ", "").split(","):
        if not part:
            continue
        a, _, b = part.partition("-")
        lo, hi = num(a), num(b) if b else num(a)
        out += [sid for sid in order if lo and lo <= num(sid) <= hi and sid not in out]
        if not b and part.upper() not in out and lo and not any(num(x) == lo for x in order):
            out.append(part.upper())
    return out


def _with_late_outfits(pdir: Path, book: dict) -> dict:
    """The book with cast_records.late_outfit applied to its records (a copy; the book is not changed), from the
    screenplay's scene-marked lines: a book written before that rule gets its outfit rows right without being
    written again (the dog in his vest at home)."""
    import cast_records
    chars = [c for c in book.get("characters") or [] if isinstance(c, dict)]
    if not any(isinstance(c.get("record"), dict) and c["record"].get("outfit") and not c["record"].get("outfits")
               and not c.get("manual") for c in chars):
        return book
    try:
        scenes, _ = _load_authoritative_scenes(pdir)
    except (OSError, ValueError, ContinuityError):
        return book
    out = []
    for c in chars:
        rec = c.get("record") if isinstance(c.get("record"), dict) else None
        if rec and not c.get("manual"):
            new = cast_records.late_outfit(rec, _scene_marked_lines(str(c.get("name") or ""), list(c.get("aliases") or []), scenes))
            if new is not rec:
                c = {**c, "record": new}
        out.append(c)
    return {**book, "characters": out}


def scene_wardrobe(pdir: Path, book: dict | None = None, old: dict | None = None) -> dict[str, list[dict]]:
    """One row per distinct outfit of every Step 09 character, in the order the outfits first appear:
    {name: [{"scenes": "S001-S002,S009-S010", "location": "", "wardrobe": <look>, "source": "continuity"}, ...]}.
    A scene's look is, first, an outfit set by hand on Step 11 / 12 for that scene (a row of the old file without a
    source, or the "hand" scenes of a rebuilt row: later steps do not write back into Step 09), then its cast-lock token
    (Step 09 Scene Continuity Locks), then the character's base token. Scenes with the same look share a row; a look that
    only adds details to another ("red yarn hair") is the same outfit and keeps the fuller text. A character with no
    scene locks and no hand outfits keeps its cast records' outfit changes. Rows of names Step 09 does not have stay."""
    import cast_lock
    import cast_records
    book = book if book is not None else load(pdir)
    old = old if isinstance(old, dict) else {}
    lock = cast_lock.load(pdir)
    log_rows = [x for x in book.get("scene_log") or [] if isinstance(x, dict) and x.get("scene")]
    order = [str(x["scene"]) for x in log_rows]
    for sid in sorted(lock):
        if sid not in order:
            order.append(sid)
    present: dict[str, set[str]] = {}
    where = {str(x["scene"]): str(x.get("location") or "").lower() for x in log_rows}
    for x in log_rows:
        for n in x.get("characters") or []:
            present.setdefault(str(n).strip().lower(), set()).add(str(x["scene"]))
    records = cast_records.wardrobe_states(_with_late_outfits(pdir, book))
    names = {str(c.get("name") or "").strip().lower() for c in book.get("characters") or [] if isinstance(c, dict)}
    out: dict[str, list[dict]] = {}
    for c in book.get("characters") or []:
        if not isinstance(c, dict) or not str(c.get("name") or "").strip():
            continue
        name = str(c["name"]).strip()
        base = str(c.get("token") or "").strip()
        locked = {sid: str(((v.get("characters") or {}).get(k) or {}).get("token") or "").strip()
                  for sid, v in lock.items() if isinstance(v, dict)
                  for k in (v.get("characters") or {}) if str(k).strip().lower() == name.lower()}
        locked = {sid: t for sid, t in locked.items() if t}
        hand: dict[str, tuple[str, str]] = {}                 # scene -> (look, location) set by hand
        for row in next((v for k, v in old.items() if str(k).lower() == name.lower() and isinstance(v, list)), []):
            if not isinstance(row, dict) or not str(row.get("wardrobe") or "").strip():
                continue
            text, loc = str(row["wardrobe"]).strip(), str(row.get("location") or "").strip()
            if row.get("source") == "continuity":
                sids = [str(x) for x in row.get("hand") or []]
            elif row.get("source"):
                continue                                      # record rows are rebuilt from the records
            else:
                sids = _expand_scenes(str(row.get("scenes") or ""), order)
                if not sids and loc:
                    sids = [sid for sid in order if loc.lower() in where.get(sid, "")]
            for sid in sids:
                hand[sid] = (text, loc)
                if sid not in order:
                    order.append(sid)
        if not locked and not hand:
            rec_rows = next((v for k, v in records.items() if str(k).lower() == name.lower()), None)
            if rec_rows:
                out[name.lower()] = [{**r, "source": "record"} for r in rec_rows]
            continue
        scenes = [sid for sid in order if sid in present.get(name.lower(), set()) or sid in locked or sid in hand]
        groups: list[dict] = []
        for sid in scenes:
            text = (hand.get(sid) or ("", ""))[0] or locked.get(sid) or base
            if not text:
                continue
            parts = _outfit_parts(text)
            g = next((g for g in groups if parts <= g["parts"] or g["parts"] <= parts), None)
            if g is None:
                g = {"text": text, "parts": parts, "scenes": [], "hand": [], "locs": set()}
                groups.append(g)
            elif g["parts"] < parts:
                g["text"], g["parts"] = text, parts
            g["scenes"].append(sid)
            if sid in hand:
                g["hand"].append(sid)
                g["locs"].add(hand[sid][1])
        rows = []
        for g in groups:
            row = {"scenes": _compact_scenes(g["scenes"], order), "location": "", "wardrobe": g["text"], "source": "continuity"}
            if g["hand"]:
                row["hand"] = g["hand"]
                if len(g["hand"]) == len(g["scenes"]) and len(g["locs"]) == 1:
                    row["location"] = next(iter(g["locs"]))
            rows.append(row)
        if rows:
            out[name.lower()] = rows
    for k, v in old.items():                                  # rows under a name Step 09 does not have (an alias)
        if str(k).lower() not in names and str(k).lower() not in out and isinstance(v, list):
            out[k] = v
    return out


def _safe_slug(name: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in str(name).lower()).strip("_") or "char"


def write_scene_wardrobe(pdir: Path, book: dict | None = None) -> bool:
    """Write scene_wardrobe() to wardrobe_states.json when it differs (the old file is kept as .bak). Outfit pictures
    (assets/turnarounds/<name>_outfit<N>_*) are numbered by row, so each follows its outfit to its new number; a picture
    of an outfit that is gone moves to turnarounds/_old_outfits/. Returns True when the file changed."""
    book = book if book is not None else load(pdir)
    if not book.get("characters"):
        return False
    f = step_home.data_file(pdir, "wardrobe_states.json")
    try:
        old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        old = {}
    old = old if isinstance(old, dict) else {}
    rows = scene_wardrobe(pdir, book, old)
    if old == rows:
        return False
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.is_file():
        f.with_name(f.name + ".bak").write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    f.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    import step_layout
    t_dir = step_layout.project_path(pdir) / "assets" / "turnarounds"
    if t_dir.is_dir():
        old_by = {str(k).lower(): v for k, v in old.items() if isinstance(v, list)}
        for name, new_rows in rows.items():
            prev = [x for x in old_by.get(name.lower(), []) if isinstance(x, dict) and str(x.get("wardrobe") or "").strip()]
            safe = _safe_slug(name)
            moves: list[tuple[Path, str]] = []
            for i, row in enumerate(prev, start=1):
                parts = _outfit_parts(row.get("wardrobe"))
                j = next((n for n, r in enumerate(new_rows, start=1)
                          if parts <= _outfit_parts(r["wardrobe"]) or _outfit_parts(r["wardrobe"]) <= parts), 0)
                for src in t_dir.glob(f"{safe}_outfit{i}_*"):
                    rest = src.name[len(f"{safe}_outfit{i}_"):]
                    moves.append((src, f"{safe}_outfit{j}_{rest}" if j else ""))
            staged = []
            for src, dst in moves:                       # two steps, so outfit2 -> outfit1 and outfit1 -> outfit2 both work
                tmp = src.with_name(src.name + ".moving")
                src.replace(tmp)
                staged.append((tmp, dst))
            for tmp, dst in staged:
                target = t_dir / dst if dst else None
                if target is None or target.exists():
                    old_dir = t_dir / "_old_outfits"
                    old_dir.mkdir(exist_ok=True)
                    tmp.replace(old_dir / tmp.name[: -len(".moving")])
                else:
                    tmp.replace(target)
    return True


def _lines_about(name: str, scenes: list[dict], others: list[str] | None = None) -> str:
    """The action lines that mention a character, for its pronouns: from its name to the next other cast member's
    name, and the next sentence when it starts with a pronoun, unless that sentence named someone else too ("A yanks
    it free from B's grip. His fingers release" is B's "His")."""
    rx = _name_rx(name)
    orx = [r for r in (_name_rx(o) for o in (others or []) if o and o.lower() != str(name).lower()) if r]
    out = []
    for s in scenes or []:
        for el in s.get("elements") or []:
            t = str((el or {}).get("text") or "") if isinstance(el, dict) else ""
            if not (rx and el.get("type") in ("action", None) and rx.search(t)):
                continue
            sents = _SENTENCE_SPLIT_RE.split(t)
            for i, sent in enumerate(sents):
                m = rx.search(sent)
                if not m:
                    continue
                part = sent[m.start():]
                cut = [o.search(part, m.end() - m.start()) for o in orx]
                cut = [c.start() for c in cut if c]
                out.append(part[:min(cut)] if cut else part)
                if not cut and i + 1 < len(sents) and re.match(r"(?i)(?:he|she|his|her|they)\b", sents[i + 1]):
                    out.append(sents[i + 1])
    return " ".join(out)[:4000]


_AGE_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
              "ten": 10, "eleven": 11, "twelve": 12}


def _age_after_name(text: str, name: str) -> int | None:
    """The age written right after a name: "AIKO, eight," / "NORA (16, …" / "Sam, a 5-year-old"."""
    bare = re.sub(r"^the\s+", "", name or "", flags=re.I)
    if not bare:
        return None
    m = re.search(rf"(?i)\b{re.escape(bare)}\b(?:\s+[A-Z][\w'.-]*){{0,2}}\s*[,(]\s*(?:an?\s+|aged\s+)?"
                  r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b", text)
    if not m:
        return None
    v = m.group(1).lower()
    return int(v) if v.isdigit() else _AGE_WORDS.get(v)


def _voice_from_text(desc: str, context: str = "", name: str = "") -> str:
    """female / male / child, weighing all the evidence at once: whole pronoun/noun words in the description, the
    source's coverage description and the lines about the character; a sentence that opens "He …"/"She …" (x3, its
    subject); a beard or moustache (x3); and a common first name (x3). One slip ("His patched oilskin" about Hana)
    no longer decides it, and "a hand on her shoulder" in Gus's line (Rosa's shoulder) is outweighed."""
    text = f"{desc} {context}"
    lead_f = len(re.findall(r"(?:^|[.!?]\s+)(?:She|Her)\b", text))
    lead_m = len(re.findall(r"(?:^|[.!?]\s+)(?:He|His)\b", text))
    f = len(_FEMALE_WORDS.findall(text)) + 2 * lead_f
    m = len(_MALE_WORDS.findall(text)) + 2 * lead_m + 3 * len(_MALE_BODY_WORDS.findall(text))
    first = (re.findall(r"[a-z]+", re.sub(r"^the\s+", "", (name or "").lower())) or [""])[0]
    if first in _FEMALE_FIRST:
        f += 3
    elif first in _MALE_FIRST:
        m += 3
    voice = "female" if f > m else "male"
    age = _age_after_name(f"{desc} {context}", name)
    if (_CHILD_WORDS.search(desc) or (age is not None and age <= 12)) and "child" in VOICE_MAP:
        voice = "child"
    return voice if voice in VOICE_MAP else "narrator"


def _opening_set_description(scene: dict, cast: list[str], limit: int = 400) -> str:
    """How the script describes a place: the opening action sentences of the first scene there, up to the first one
    that names a character ("Rows of white wooden beehives on a sunny lavender hillside."). Empty when the scene opens
    on a character."""
    heads = {re.sub(r"^the\s+", "", c, flags=re.I).split()[-1].lower() for c in cast if c.strip()}
    out: list[str] = []
    for el in scene.get("elements") or []:
        if not isinstance(el, dict):
            continue
        if el.get("type") not in ("action", None):
            break
        for sent in _SENTENCE_SPLIT_RE.split(str(el.get("text") or "").strip()):
            words = {re.sub(r"'s$", "", w.lower()) for w in re.findall(r"[A-Za-z']+", sent)}   # "AIKO's" names Aiko
            if not sent or words & heads or re.search(r"\b[A-Z]{3,}\s*\(", sent):
                return " ".join(out)[:limit].strip()
            out.append(sent.strip())
            if len(" ".join(out)) >= limit:
                return " ".join(out)[:limit].strip()
    return " ".join(out)[:limit].strip()


# "(POV)" / "(V.O.)" / "(CONT'D)" are notes about the camera or the line, not part of a name: "Thief A (POV)" never
# matched the shot list's "Thief A", whose keyframes then had no look for him (a claymation film)
_NAME_NOTE_RE = re.compile(r"\s*\((?:v\.o\.?|o\.s\.?|o\.c\.?|cont'd|contd|off-screen|off screen|voice over|voice-over|"
                           r"pov|p\.o\.v\.?|filtered|on phone|on radio|over radio|on tv|on screen|pre-lap|prelap|"
                           r"into phone)\)\s*", re.I)


def _cast_name(raw_name: Any) -> str:
    return _NAME_NOTE_RE.sub(" ", str(raw_name or "")).strip()


# Plain outfits for a character the story never describes: solid colours (no patterns that flicker), each distinct.
_DEFAULT_OUTFITS = (
    ("charcoal grey", "solid charcoal grey wool overcoat, solid white crew-neck t-shirt, solid dark blue jeans, solid black leather boots"),
    ("burgundy", "solid burgundy hooded sweatshirt, solid black cargo trousers, solid grey canvas sneakers"),
    ("tan", "solid tan canvas work jacket, solid navy blue t-shirt, solid brown chinos, solid brown leather boots"),
    ("forest green", "solid forest green field jacket, solid cream henley shirt, solid khaki trousers, solid dark brown boots"),
    ("mustard", "solid mustard yellow knit sweater, solid dark grey trousers, solid black shoes"),
    ("light blue", "solid light blue button-up shirt, solid charcoal waistcoat, solid black trousers, solid black shoes"),
)
_DEFAULT_HAIR = ("short dark brown hair", "close-cropped black hair", "short sandy blond hair", "wavy auburn hair",
                 "shoulder-length black hair", "short chestnut-brown hair")


def default_outfit(name: str, taken: str = "") -> str:
    """Plain solid-colour clothes for a person the story never dresses, in a colour the rest of the cast does not wear."""
    seed = sum(ord(ch) for ch in str(name or ""))
    low_taken = str(taken or "").lower()
    return next((o for _k, (col, o) in sorted(enumerate(_DEFAULT_OUTFITS), key=lambda t: (t[0] - seed) % 6)
                 if col not in low_taken), _DEFAULT_OUTFITS[seed % 6][1])


def default_hair(name: str, taken: str = "", *, older: bool = False) -> str:
    """A hairstyle for a person the story never gives one, distinct from the rest of the cast (`taken`): a missing
    hairstyle drifted shot to shot (the fox short's girl: ponytail, headband, white hair)."""
    if older:
        return "short grey hair"
    seed = sum(ord(ch) for ch in str(name or ""))
    low_taken = str(taken or "").lower()
    return next((h for _k, h in sorted(enumerate(_DEFAULT_HAIR), key=lambda t: (t[0] - seed) % 6)
                 if h.split()[-2] not in low_taken), _DEFAULT_HAIR[seed % 6])


def default_look(name: str, voice: str, context: str = "", taken: str = "", *, outfit: bool = True) -> str:
    """A plain look for a person the story never describes (a point-of-view hero), so every picture shows the same
    one: age and sex from the story, solid-colour clothes and hair the rest of the cast (`taken`) does not wear.
    "" for anything but a man, a woman or a child (a creature or a voice is not designed blind)."""
    v = str(voice or "").lower()
    if v not in ("male", "female", "child", "boy", "girl"):
        return ""
    try:
        from studio_app import turnaround_sheet
        if turnaround_sheet.is_non_humanoid(name, context[:160]):     # its own description, not the story
            return ""                                   # a fox with a voice is still a fox
    except Exception:  # noqa: BLE001
        pass
    ctx = str(context or "")
    low_taken = str(taken or "").lower()
    age = _age_after_name(ctx, name) if "_age_after_name" in globals() else None
    kid_name = re.search(r"(?i)\b(?:girl|boy|child|kid)\b", str(name or ""))
    if v in ("child", "boy", "girl") or (age is not None and age <= 12) or kid_name:
        kid_word = kid_name.group(0).lower() if kid_name else ""
        who = "a girl" if v == "girl" or v == "female" or kid_word == "girl" else \
            "a boy" if v in ("boy", "male") or kid_word == "boy" else "a child"
        who = f"{who} of about {age}" if age else f"{who} of about nine"
    else:
        sex = "woman" if v == "female" else "man"
        dec = re.search(r"(?i)\b((?:early|mid|late)[- ]?)?(twenties|thirties|forties|fifties|sixties|seventies|eighties)\b",
                        ctx[:400])
        if age:
            band = "in his" if sex == "man" else "in her"
            who = f"a {sex} {band} {max(20, age // 10 * 10)}s"
        elif dec:
            who = f"a {sex} in {'his' if sex == 'man' else 'her'} {(dec.group(1) or '').replace('-', ' ')}{dec.group(2).lower()}"
            older = dec.group(2).lower() in ("sixties", "seventies", "eighties")
        elif re.search(r"(?i)\b(?:old|elderly|aged|grey-haired|white-haired|grand(?:father|mother|pa|ma|dad|mum|mom)|"
                        r"granny|gran|grandparent|elder)\b", f"{name} {ctx[:600]}"):
            who = f"an older {sex} in {'his' if sex == 'man' else 'her'} sixties"
            older = True
        else:
            who = f"a {sex} in {'his' if sex == 'man' else 'her'} thirties"
    seed = sum(ord(ch) for ch in str(name or ""))
    hair = default_hair(name, taken, older=locals().get("older", False))
    clothes = next((o for _k, (col, o) in sorted(enumerate(_DEFAULT_OUTFITS), key=lambda t: (t[0] - seed) % 6)
                    if col not in low_taken), _DEFAULT_OUTFITS[seed % 6][1])
    shown = _name_case(name) if str(name).isupper() else name
    return f"{shown}, {who}, average build, {hair}" + (f", {clothes}." if outfit else ".")


def bootstrap_from_readin(pdir: Path) -> dict:
    """Instantly build a valid, style-neutral continuity book from the authoritative Step 08 screenplay (falling back to readin/)."""
    rd = pdir / "readin"
    cov: dict[str, Any] = {}
    try:
        cov = json.loads((rd / "coverage.json").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        cov = {}

    scenes, from_step06 = _load_authoritative_scenes(pdir)
    removed_cast = _load_cast_removed(pdir)

    # Gather canonical cast names from Step 08 screenplay speakers + coverage names (ignoring removed & offscreen-only entries).
    cov_by_key: dict[str, dict] = {}
    ordered_names: list[str] = []
    seen_lower: set[str] = set()

    def _register_name(raw_name: str) -> None:
        clean = _cast_name(raw_name)
        if not clean or _OFFSCREEN_NAME_RE.search(clean) or _DEVICE_VOICE_RE.match(clean):
            return
        k = clean.lower()
        # "GRANDFATHER" (the speaker) is coverage's "The Grandfather": one character (fox short had two)
        bare_k = re.sub(r"^the\s+", "", k)
        if k in removed_cast or k in seen_lower or bare_k in seen_lower or f"the {bare_k}" in seen_lower:
            return
        seen_lower.add(k)
        seen_lower.add(bare_k)
        # Prefer Title Case for ALL-CAPS screenplay speaker tags
        display = _name_case(clean) if clean.isupper() and len(clean) > 2 else clean
        ordered_names.append(display)

    script_speakers = {_cast_name(el.get("character")).lower() for s in scenes for el in (s.get("elements") or [])
                       if isinstance(el, dict) and el.get("type") == "dialogue" and el.get("character")}
    for c in cov.get("characters", []) or []:
        if not isinstance(c, dict) or not str(c.get("name", "")).strip():
            continue
        nm = str(c["name"]).strip()
        # "The Meticulous Thief (Thief A)": the script calls them "THIEF A" (speaker tags, the shot list): one
        # character, named as the script names them (two cast entries each got a look in a claymation film)
        alias = re.match(r"^(.+?)\s*\(([^()]{2,40})\)\s*$", nm)
        if alias and alias.group(2).strip().lower() in script_speakers:
            cov_by_key[nm.lower()] = c
            nm = alias.group(2).strip()
        cov_by_key[nm.lower()] = c
        cov_by_key.setdefault(_cast_name(nm).lower(), c)
        _register_name(nm)

    for s in scenes:
        for el in s.get("elements") or []:
            if isinstance(el, dict) and el.get("type") == "dialogue" and el.get("character"):
                for who in cast_records.cue_names(str(el["character"])):    # a line said together: each speaker
                    _register_name(who)
        if not from_step06:
            blk = s.get("block") or {}
            for cname in blk.get("characters", []) or []:
                _register_name(str(cname))

    script_aliases: dict[str, list[str]] = {}
    # Characters introduced in CAPITALS in action lines ("A small RED FOX trots in"): the cast of an action-only script
    # (no speaker tags), and of scripts imported before the importer read them into coverage.
    try:
        import screenplay_import as _si
        for intro in _si.action_character_intros(scenes):
            # "THIEF A's gloved hand": the scan reads "THIEF"; a part of a cast name already known is that character
            iw = set(re.findall(r"[a-z0-9']+", intro.lower()))
            if any(iw < set(re.findall(r"[a-z0-9']+", n.lower())) for n in ordered_names):
                continue
            # "the GARDEN ROBOT" is coverage's "The Robot": the same character, under a fuller name (robot short)
            wider = [n for n in ordered_names
                     if (nw := set(re.findall(r"[a-z0-9']+", n.lower())) - {"the", "a", "an"}) and nw < iw]
            if len(wider) == 1:
                script_aliases.setdefault(wider[0].lower(), []).append(intro)
                continue
            _register_name(intro)
    except Exception as e:                                    # never block the book on this extra pass
        print(f"continuity: action-line cast scan skipped ({e})", file=sys.stderr)

    # Extract authoritative visual & wardrobe descriptions straight from the Step 08 screenplay action lines!
    script_descs = _extract_script_descriptions(scenes, ordered_names, script_aliases)

    chars_by_key: dict[str, dict] = {}
    for name in ordered_names:
        k = name.lower()
        cov_entry = cov_by_key.get(k, {})
        # Step 08 screenplay descriptions ALWAYS win over stale readin/coverage.json descriptions!
        desc = _visual_sentences(_best_character_description(script_descs.get(k, ""),
                                                             str(cov_entry.get("description") or ""), name)) \
            or str(cov_entry.get("role") or f"{name}, recurring character")
        # read the description from the name on: in "Her father WALTER (50s…)" the "Her" is someone else
        bare = re.sub(r"^the\s+", "", name, flags=re.I)
        nm_at = re.search(rf"(?i)\b{re.escape(bare)}\b", desc)
        voice = _voice_from_text(desc[nm_at.start():] if nm_at else desc,
                                 f"{cov_entry.get('description') or ''} {_lines_about(name, scenes, ordered_names)}", name)
        if voice not in VOICE_MAP:
            voice = "narrator"
        bare_name = re.sub(r"^the\s+", "", name, flags=re.I).lower()
        clean_tok = sanitize_character_token(desc, f"A normal {bare_name}")
        if clean_tok.strip().lower() in (name.lower(), bare_name):
            clean_tok = f"A normal {bare_name}"
        chars_by_key[k] = {
            "name": name,
            "token": clean_tok,
            "voice": voice,
            "personality": {
                "temperament": str(cov_entry.get("role") or "expressive, consistent"),
                "motivation": "follows the story arc",
                "speech": "natural dialogue",
                "mannerisms": "characteristic posture and gestures",
                "movement": "clear, purposeful movement",
            },
        }

    # Deduplicate cast spellings (e.g. "Jack Marlowe" and "Jack") so Step 09/11/12 never create two turnarounds
    # for the same character.
    try:
        import character_identity as _ci_mod
        if len(chars_by_key) > 1:
            overrides = _ci_mod.load_identity_overrides(pdir)
            raw_names = [v["name"] for v in chars_by_key.values()]
            groups = _ci_mod.group_cast_names(raw_names, overrides=overrides, known_names=sorted(removed_cast))
            merged_chars: dict[str, dict] = {}
            for g in groups:
                members = [chars_by_key[n.lower()] for n in [g["name"], *g["aliases"]] if n.lower() in chars_by_key]
                if not members:
                    continue
                # Prefer the entry with the richest non-generic token/description
                best = max(members, key=lambda m: (not str(m.get("token") or "").lower().startswith("a normal "), len(str(m.get("token") or ""))))
                # Prefer a full multi-word name if present (e.g. "Jack Marlowe" over bare "Jack") for clarity in Step 09
                full_name = max([m["name"] for m in members], key=lambda nm: (len(nm.split()), len(nm)))
                entry = dict(best)
                entry["name"] = full_name
                merged_chars[full_name.lower()] = entry
            if merged_chars:
                chars_by_key = merged_chars
    except Exception:
        pass

    # groups and things that never speak are story elements, not cast (see story_element_kind)
    speakers = {who.lower()
                for sc in scenes for el in (sc.get("elements") or [])
                if isinstance(el, dict) and el.get("type") == "dialogue"
                for who in cast_records.cue_names(str(el.get("character") or ""))}
    elements: list[dict] = []
    for k in list(chars_by_key):
        ent = chars_by_key[k]
        cov_entry = cov_by_key.get(k, {})
        bare = re.sub(r"\s*\([^)]*\)", "", ent["name"]).strip().lower()
        kind = story_element_kind(ent["name"], str(cov_entry.get("description") or ent.get("token") or ""),
                                  speaks=bool({k, bare, re.sub(r"^the\s+", "", bare)} & speakers))
        if kind and len(chars_by_key) > 1:                   # never empty the cast
            elements.append({"name": re.sub(r"\s*\((?:flock|swarm|group|herd|crowd)\)", "", ent["name"], flags=re.I).strip(),
                             "token": _visual_sentences(str(cov_entry.get("description") or "")) or ent["name"],
                             "kind": kind, "from_cast": ent["name"]})
            del chars_by_key[k]

    locs_by_key: dict[str, dict] = {}
    props_by_key: dict[str, dict] = {e["name"].lower(): e for e in elements}
    for s in scenes:
        heading = str(s.get("heading") or "").strip()
        if heading:
            m = re.match(r"^(?:INT\.\/EXT\.|EXT\.\/INT\.|INT\.|EXT\.)\s*(.+?)(?:\s*-\s*(.+))?$", heading, re.I)
            loc_name = (m.group(1).strip() if m else heading)[:80]
            if loc_name and loc_name.lower() not in locs_by_key:
                tod = (m.group(2).strip() if m and m.group(2) else "")
                loc_entry: dict[str, Any] = {
                    "name": loc_name,
                    "token": _clean_token(f"{loc_name}, {tod}" if tod else loc_name, loc_name),
                }
                if tod and _NIGHT_HEADING_RE.search(tod):
                    loc_entry["lighting"] = (
                        "strict midnight night lighting, pitch-black night sky outside windows, deep shadows, practical lamps only"
                        if _MIDNIGHT_TEXT_RE.search(tod)
                        else "strict night lighting, dark night sky outside windows, low-key shadows, practical lamps only"
                    )
                set_desc = _opening_set_description(s, ordered_names)
                if set_desc:
                    loc_entry["description"] = set_desc
                locs_by_key[loc_name.lower()] = loc_entry
        if not from_step06:
            blk = s.get("block") or {}
            for pname in blk.get("props", []) or []:
                pn = str(pname).strip()
                if pn and pn.lower() not in props_by_key:
                    props_by_key[pn.lower()] = {"name": pn, "token": _clean_token(pn, pn)}

    if not chars_by_key:
        raise ContinuityError("No characters found in the Step 08 screenplay or readin/coverage.json yet. Write or import a script first.")

    old = load(pdir)
    wr = infer_era_and_time_world_rules(pdir)
    base_setting = _clean_token(str(cov.get("genre") or cov.get("tone") or "story world"), "story world")
    setting_bits = [base_setting]
    if wr.get("era") and wr["era"].lower() not in base_setting.lower():
        setting_bits.append(wr["era"])
    if wr.get("time_of_day") and wr["time_of_day"].lower() not in base_setting.lower():
        setting_bits.append(wr["time_of_day"])
    # one record per character, set and prop: an id, the script's other names, the fields a picture needs; the look
    # text is built from the fields (cast_records)
    evidence: dict[str, str] = {}
    for k, ent in chars_by_key.items():
        cov_entry = cov_by_key.get(k, {})
        marked = _scene_marked_lines(ent["name"], script_aliases.get(k, []) + list(ent.get("aliases") or []), scenes)
        evidence[ent["name"].lower()] = "\n".join(x for x in (script_descs.get(k, ""), str(cov_entry.get("description") or ""),
                                                              marked) if x)
    for loc in locs_by_key.values():
        evidence[loc["name"].lower()] = " ".join(x for x in (str(loc.get("token") or ""), str(loc.get("description") or "")) if x)
    book = {
        "title": pdir.name.replace("_", " ").title(),
        "setting": _clean_token(", ".join(setting_bits), base_setting),
        "music_theme": _clean_token(str(cov.get("tone") or "cinematic score"), "cinematic score"),
        "visual_style": str(old.get("visual_style") or ""),
        "world_rules": {
            "era": wr.get("era") or "",
            "time_of_day": wr.get("time_of_day") or "",
            "positive_rules": wr.get("positive_rules") or "",
            "negative_rules": wr.get("negative_rules") or "",
        },
        "characters": list(chars_by_key.values()),
        "locations": sanitize_and_dedupe_locations(list(locs_by_key.values())),
        "props": list(props_by_key.values()) if props_by_key else (old.get("props") if isinstance(old.get("props"), list) else []),
        "style_neutral": True,
    }
    for k in ("title", "music_theme"):                       # said better by the user or the writer than by this build
        if str(old.get(k) or "").strip():
            book[k] = old[k]
    _keep_own(pdir, book, old, records=False)
    cast_records.apply(book, evidence, cast_records.default_ask(),
                       aliases={k: v for k, v in script_aliases.items()})
    sync_record_wardrobe(pdir, book)
    check(book)
    f = continuity_file(pdir)
    if f.is_file():
        shutil.copy2(f, f.with_suffix(".json.bak"))
    f.write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")
    if wr.get("negative_rules"):
        _merge_world_negatives_into_global_params(pdir, wr["negative_rules"])
    import contextlib
    with contextlib.suppress(Exception):
        from studio_app import early_prompt_audit
        early_prompt_audit.audit_step(pdir, pdir.name, 9, use_llm=False, auto_apply=True, record_sync=False)
        reloaded = load(pdir)
        if reloaded:
            book = reloaded
    _sync_book_characters_downstream(pdir, old, book)
    return book


def fake_ask(pdir: Path) -> Ask:
    def ask(prompt: str, roles, step: str, validate: Callable[[dict], None]) -> dict:
        names = sorted({n for n in re.findall(r"characters: ([^|]+)", prompt) for n in [x.strip() for x in n.split(",")] if n}) or ["MARA"]
        places = sorted({m.strip().lower() for m in re.findall(r"\d+\. (?:INT|EXT)\.? ([^|]+?) -", prompt)}) or ["the lighthouse"]
        d = {"title": pdir.name.replace("_", " ").title(), "setting": "a northern coast, today", "music_theme": "solo cello, slow",
             "characters": [{"name": n, "token": f"{n.title()}, a woman in her thirties, tall and lean, oval face, short black hair, grey eyes, "
                             "olive skin, navy wool coat, a thin scar on the chin", "voice": "female",
                             "personality": {"temperament": "quiet, stubborn", "motivation": "keep the light burning", "speech": "few words, dry",
                                             "mannerisms": "rubs the scar when thinking", "movement": "slow, sure steps"}} for n in names],
             "locations": [{"name": p, "token": f"{p}: white stone walls, narrow stairs, salt-stained windows"} for p in places],
             "props": [{"name": "the lamp", "token": "a brass oil lamp with a green glass chimney"}]}
        validate(d)
        return d
    return ask


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--engine", default="local", choices=["claude", "fcc-claude", "codex", "fcc-codex", "hf", "local", "fake"])
    ap.add_argument("--model", default=None)
    a = ap.parse_args(argv)
    from layout import project_dir
    pdir = project_dir(a.project, "book")
    if not pdir.is_dir():
        print(f"no book called {a.project}", flush=True)
        return 1
    if a.engine == "fake":
        ask = fake_ask(pdir)
    else:
        import bookkit

        def ask(prompt, roles, step, validate):
            return bookkit.llm_json(prompt, crew.system(roles, pdir, step), model=a.model, engine=a.engine, validate=validate)
    from local_runners import koboldcpp
    kobold_was_open = a.engine != "fake" and koboldcpp.is_running()
    try:
        print("Your script supervisor, casting director and production designer are writing the continuity book", flush=True)
        book = write(pdir, ask, run_ai_audit=(a.engine != "fake"),
                     written=None if a.engine == "fake" else lambda: _close_kobold(kobold_was_open))
    except (ContinuityError, RuntimeError) as e:
        print(f"The continuity book was not written: {e}", flush=True)
        return 1
    finally:
        if a.engine != "fake":
            _unload_models(kobold_was_open)
    print(f"Done: {len(book['characters'])} characters, {len(book['locations'])} locations, {len(book['props'])} props.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
