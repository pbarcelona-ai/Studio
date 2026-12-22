"""Import Final Draft XML (.fdx) into the Studio's screenplay format (scene-*.json).
Standard library only, works on Windows and macOS.

  python3 screenplay_import.py <project> <fdx_file>     -> projects/books/<book>/screenplay/

The .fdx format uses <Paragraph Type="..."> with Types: Scene Heading, Character, Parenthetical, Dialogue, Action, Transition.
Scene numbers are in the Number attribute of Scene Heading paragraphs.
"""

from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screenplay  # noqa: E402

# Final Draft paragraph types we handle
FD_TYPES = {
    "Scene Heading": "heading",
    "Action": "action",
    "Character": "dialogue",
    "Parenthetical": "parenthetical",
    "Dialogue": "dialogue",
    "Transition": "transition",
}


def parse_fdx(fdx_path: Path) -> list[dict]:
    """Parse a Final Draft .fdx file into a list of scenes matching the Studio's format.
    Returns: [{"heading": str, "elements": [...]}]
    """
    raw = fdx_path.read_bytes()
    if b"<!ENTITY" in raw.upper():
        raise ValueError("The .fdx file contains XML entity declarations, which are not accepted.")
    root = ET.fromstring(raw)  # noqa: S314  (entity declarations were refused above)

    # Handle potential XML namespaces in Final Draft XML
    # Register namespace if present, or use namespace-agnostic search
    ns = {"": ""}  # default namespace
    # Check for namespace in root tag
    if "}" in root.tag:
        ns_uri = root.tag.split("}")[0].strip("{")
        ns = {"fd": ns_uri}

    # Find Content element (namespace-agnostic)
    content = root.find(".//Content", ns) if ns.get("") else root.find(".//Content")
    if content is None:
        # Try with namespace prefix
        content = root.find(".//fd:Content", ns)
    if content is None:
        raise ValueError("No <Content> element found in .fdx file")

    scenes: list[dict] = []
    current_scene: dict | None = None
    current_character: str | None = None

    # Find all Paragraph elements (namespace-agnostic)
    paragraphs = content.findall("Paragraph", ns) if ns.get("") else content.findall("Paragraph")
    if not paragraphs:
        paragraphs = content.findall("fd:Paragraph", ns)

    for para in paragraphs:
        p_type = para.get("Type", "")
        number = para.get("Number", "")

        # Find Text element (namespace-agnostic)
        text_elem = para.find("Text", ns) if ns.get("") else para.find("Text")
        if text_elem is None:
            text_elem = para.find("fd:Text", ns)
        text = text_elem.text if text_elem is not None and text_elem.text else ""

        if p_type == "Scene Heading":
            # Save previous scene
            if current_scene is not None:
                scenes.append(current_scene)

            # Start new scene
            scene_num = number.strip() if number else str(len(scenes) + 1)
            current_scene = {
                "heading": text.strip(),
                "elements": [],
                "_scene_number": scene_num,
            }
            current_character = None

        elif p_type == "Character":
            # Character cue - start a dialogue element
            current_character = text.strip().upper()
            # We'll add the dialogue element when we see the Dialogue paragraph

        elif p_type == "Parenthetical":
            # Parenthetical belongs to the current character's dialogue
            if current_scene is not None and current_character:
                # Find the last dialogue element for this character and add note
                for elem in reversed(current_scene["elements"]):
                    if elem["type"] == "dialogue" and elem["character"] == current_character:
                        elem["note"] = text.strip().strip("()")
                        break

        elif p_type == "Dialogue":
            if current_scene is not None:
                if current_character:
                    current_scene["elements"].append({
                        "type": "dialogue",
                        "character": current_character,
                        "text": text.strip(),
                    })
                else:
                    # Dialogue without character - treat as action
                    current_scene["elements"].append({
                        "type": "action",
                        "text": text.strip(),
                    })
                current_character = None

        elif p_type in ("Action", "Transition"):
            if current_scene is not None:
                current_scene["elements"].append({
                    "type": "action" if p_type == "Action" else "transition",
                    "text": text.strip(),
                })
                current_character = None

    # Don't forget the last scene
    if current_scene is not None:
        scenes.append(current_scene)

    return scenes


def match_scenes_to_plan(fdx_scenes: list[dict], plan_scenes: list[dict]) -> list[tuple[str, dict]]:
    """Match imported FDX scenes to the adaptation plan's scenes by number/heading.
    Returns list of (scene_id, fdx_scene) tuples.
    """
    matches = []
    used_fdx = set()

    for plan_scene in plan_scenes:
        sid = plan_scene["id"]
        matched = None

        # Try to match by scene number first (from Number attribute in FDX)
        for i, fdx_scene in enumerate(fdx_scenes):
            if i in used_fdx:
                continue
            fdx_num = fdx_scene.get("_scene_number", "")
            if fdx_num and fdx_num.isdigit() and int(fdx_num) == int(sid[1:]):
                matched = fdx_scene
                used_fdx.add(i)
                break

        # Fallback: match by heading similarity
        if not matched:
            plan_heading = plan_scene.get("heading", "").upper().strip()
            for i, fdx_scene in enumerate(fdx_scenes):
                if i in used_fdx:
                    continue
                fdx_heading = fdx_scene.get("heading", "").upper().strip()
                if plan_heading and fdx_heading and (plan_heading in fdx_heading or fdx_heading in plan_heading):
                    matched = fdx_scene
                    used_fdx.add(i)
                    break

        # Fallback: sequential assignment
        if not matched:
            for i, fdx_scene in enumerate(fdx_scenes):
                if i not in used_fdx:
                    matched = fdx_scene
                    used_fdx.add(i)
                    break

        if matched:
            # Remove internal _scene_number before returning
            clean_scene = {k: v for k, v in matched.items() if k != "_scene_number"}
            matches.append((sid, clean_scene))

    return matches


def import_fdx(pdir: Path, fdx_path: Path) -> dict:
    """Import a .fdx file into the Studio's screenplay folder.
    Returns summary of what was imported.
    """
    import adaptation as ad

    plan = ad.load(pdir)
    if not plan or not ad.active_scenes(plan):
        return ingest_script_with_backflow(pdir, fdx_path)

    plan_scenes = ad.active_scenes(plan)

    # Parse the .fdx file
    fdx_scenes = parse_fdx(fdx_path)
    if not fdx_scenes:
        raise ValueError("No scenes found in .fdx file.")

    # Match to plan scenes
    matched = match_scenes_to_plan(fdx_scenes, plan_scenes)

    # Save each scene
    imported = 0
    errors = []
    for sid, scene_data in matched:
        try:
            screenplay.save_scene(pdir, sid, scene_data, edited=True)
            imported += 1
        except Exception as e:
            errors.append(f"{sid}: {e}")

    # Clear approval since screenplay changed
    screenplay.clear_approval(pdir)

    return {
        "imported": imported,
        "total_plan_scenes": len(plan_scenes),
        "total_fdx_scenes": len(fdx_scenes),
        "matched": len(matched),
        "errors": errors,
    }


def parse_fountain(fountain_path: Path) -> list[dict]:
    """Parse a Fountain (.fountain / .fntn) file into a list of scene dicts."""
    text = fountain_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    scenes: list[dict] = []
    current_scene: dict | None = None
    current_character: str | None = None
    expect_dialogue = False

    def is_character_name(line: str) -> bool:
        s = line.strip()
        return (
            s.isupper()
            and len(s) < 60
            and not s.endswith(".")
            and not s.endswith("?")
            and not s.endswith("!")
            and not s.startswith("(")
        )

    for raw in lines:
        line = raw.rstrip()
        if re.match(r"^(INT\.|EXT\.|INT/EXT\.|EXT/INT\.|I\.?E\.?)", line.strip().upper()):
            if current_scene:
                scenes.append(current_scene)
            heading = re.sub(r"\s*#\d+#\s*$", "", line.strip()).strip()
            current_scene = {"heading": heading, "elements": []}
            current_character = None
            expect_dialogue = False
        elif line.strip().startswith(">"):
            if current_scene:
                current_scene["elements"].append({"type": "transition", "text": line.strip()[1:].strip().upper()})
            current_character = None
            expect_dialogue = False
        elif line.strip() and not raw.startswith(" ") and not raw.startswith("\t") and current_scene and is_character_name(line):
            current_character = line.strip().upper()
            current_scene["elements"].append({"type": "dialogue", "character": current_character, "text": ""})
            expect_dialogue = True
        elif line.strip().startswith("(") and line.strip().endswith(")") and current_scene and current_character and expect_dialogue:
            if (
                current_scene["elements"]
                and current_scene["elements"][-1]["type"] == "dialogue"
                and current_scene["elements"][-1]["character"] == current_character
            ):
                current_scene["elements"][-1]["note"] = line.strip().strip("()")
            expect_dialogue = True
        elif current_scene and current_character and expect_dialogue and line.strip():
            if (
                current_scene["elements"]
                and current_scene["elements"][-1]["type"] == "dialogue"
                and current_scene["elements"][-1]["character"] == current_character
            ):
                prev_txt = current_scene["elements"][-1].get("text") or ""
                current_scene["elements"][-1]["text"] = f"{prev_txt} {line.strip()}".strip()
        elif current_scene and line.strip():
            current_scene["elements"].append({"type": "action", "text": line.strip()})
            current_character = None
            expect_dialogue = False
        elif not line.strip():
            if current_scene and expect_dialogue and current_character:
                if (
                    current_scene["elements"]
                    and current_scene["elements"][-1]["type"] == "dialogue"
                    and current_scene["elements"][-1]["character"] == current_character
                    and not current_scene["elements"][-1].get("text")
                ):
                    current_scene["elements"][-1]["type"] = "action"
                    current_scene["elements"][-1].pop("character", None)
            current_character = None
            expect_dialogue = False

    if current_scene:
        scenes.append(current_scene)
    return scenes


# Trelby's own format (fileformat.txt): after "#Start-Script" every screen line is a linebreak byte, an element byte, then
# the text. Linebreak: '>' the paragraph goes on after a space, '+' after two spaces, '&' with no space, '|' on a new line,
# '.' this is its last line. Element: '\\' scene, '.' action, '_' character, '(' parenthetical, ':' dialogue,
# '/' transition, '=' shot, '%' note, '@' act break. Trelby wraps long paragraphs, so the lines are joined before parsing.
_TRELBY_LB = {">": " ", "+": "  ", "&": "", "|": " ", ".": None}
_TRELBY_TYPES = {"\\": ".\\", ".": "..", "_": "._", "(": ".(", ":": ".:", "/": ".>", ">": ".>", "=": "..", "%": None, "@": None}


def _trelby_paragraphs(lines: list[str]) -> list[tuple[str, str]]:
    """(tag, text) per paragraph, tag in the parser's '.x' form; notes and act breaks are dropped."""
    out: list[tuple[str, str]] = []
    cur_type: str | None = None
    cur_text = ""
    for raw in lines:
        if len(raw) < 2 or raw.startswith("#") or raw[0] not in _TRELBY_LB or raw[1] not in _TRELBY_TYPES:
            continue
        lb, el, text = raw[0], raw[1], raw[2:]
        if cur_type is None:
            cur_type, cur_text = el, text
        else:
            cur_text += text
        joiner = _TRELBY_LB[lb]
        if joiner is None:
            tag = _TRELBY_TYPES[cur_type]
            if tag and cur_text.strip():
                out.append((tag, " ".join(cur_text.split())))
            cur_type, cur_text = None, ""
        else:
            cur_text += joiner
    if cur_type is not None and _TRELBY_TYPES[cur_type] and cur_text.strip():
        out.append((_TRELBY_TYPES[cur_type], " ".join(cur_text.split())))
    return out


def parse_trelby(trelby_path: Path) -> list[dict]:
    """Parse a Trelby (.trelby) script file into a list of scene dicts (falling back to Fountain if plain text)."""
    text = trelby_path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.splitlines()
    if "#Start-Script" in (ln.strip() for ln in lines):
        lines = lines[[ln.strip() for ln in lines].index("#Start-Script") + 1:]
    elif not (lines and lines[0].startswith("#Version")) and not any(ln.startswith((".\\", ">\\")) for ln in lines):
        return parse_fountain(trelby_path)              # no Trelby header and no Trelby scene line: plain Fountain text

    scenes: list[dict] = []
    current_scene: dict | None = None
    current_character: str | None = None
    pending_note = ""

    for tag, body in _trelby_paragraphs(lines):
        if current_scene is None and not scenes and tag == ".." and re.match(r"(?i)^(title|written by|by)\s*:", body):
            continue                                       # a title line above the first scene is not story action
        if tag == ".\\":
            if current_scene:
                scenes.append(current_scene)
            current_scene = {"heading": body.upper(), "elements": []}
            current_character = None
            pending_note = ""
        elif tag == "..":
            if current_scene is None:
                current_scene = {"heading": "INT. SCENE 1 - DAY", "elements": []}
            current_scene["elements"].append({"type": "action", "text": body})
            current_character = None
            pending_note = ""
        elif tag == "._":
            if current_scene is None:
                current_scene = {"heading": "INT. SCENE 1 - DAY", "elements": []}
            current_character = body.upper()
            pending_note = ""
        elif tag == ".(":
            pending_note = body.strip("()")
        elif tag == ".:":
            if current_scene is None:
                current_scene = {"heading": "INT. SCENE 1 - DAY", "elements": []}
            if current_character:
                if (
                    current_scene["elements"]
                    and current_scene["elements"][-1]["type"] == "dialogue"
                    and current_scene["elements"][-1]["character"] == current_character
                ):
                    current_scene["elements"][-1]["text"] = f"{current_scene['elements'][-1]['text']} {body}".strip()
                else:
                    el: dict[str, str] = {"type": "dialogue", "character": current_character, "text": body}
                    if pending_note:
                        el["note"] = pending_note
                        pending_note = ""
                    current_scene["elements"].append(el)
            else:
                current_scene["elements"].append({"type": "action", "text": body})
        elif tag == ".>":
            if current_scene:
                current_scene["elements"].append({"type": "transition", "text": body.upper()})
            current_character = None
            pending_note = ""

    if current_scene:
        scenes.append(current_scene)
    return scenes


def parse_script_file(script_path: Path) -> list[dict]:
    """Parse `.fdx`, `.fountain`/`.fntn`, or `.trelby` into scene dicts."""
    suf = script_path.suffix.lower()
    if suf == ".fdx":
        return parse_fdx(script_path)
    if suf == ".trelby":
        return parse_trelby(script_path)
    return parse_fountain(script_path)


# Screenplay convention: a character is introduced in CAPITALS in an action line the first time it appears
# ("A small RED FOX trots in", "a BLACK PANTHER, solid black coat"). Action-only scripts (animals, silent films) have no
# speaker tags, so these introductions are their cast. Capitalised sound cues and verbs ("SNAP.", "The birdsong STOPS",
# "the panther EXPLODES") are not introductions: a name follows an article and its head noun comes back later
# ("the fox", "the panther").
_INTRO_RE = re.compile(r"\b(?:[Aa]n?|[Tt]he)\s+(?:[a-z][a-z'-]*\s+){0,2}((?:[A-Z][A-Z'-]{2,})(?:\s+[A-Z][A-Z'-]{2,}){0,2})\b(?![a-z])")
_NOT_A_NAME = {"INSERT", "CONTINUED", "CONT'D", "CUT", "FADE", "INT", "EXT", "POV", "ANGLE", "CLOSE", "WIDE", "LATER",
               "MOMENTS", "BACK", "SCENE", "END", "THE", "AND", "SFX", "VFX", "BEAT", "SUPER", "TITLE", "MONTAGE",
               "LEFT", "RIGHT", "LENS", "CAMERA", "FRAME", "SCREEN", "SOUND", "SHOT", "TRACKING", "OFF", "O.S", "V.O"}
# A character is a living thing: it has a body. Props, places and light ("a FLAT GRAY STONE", "its black SHADOW") do not.
_BODY = (r"(?:eyes?|ears?|head|nose|snout|muzzle|paws?|tail|claws?|fur|coat|mane|chest|belly|shoulders?|haunches|flank|"
         r"hands?|arms?|legs?|feet|foot|mouth|teeth|fangs|nostrils|whiskers|wings?|beak|feathers|scales|hair|fingers?|breath)")
_BODY_RE = re.compile(rf"\b{_BODY}\b", re.I)
# what follows a capitalised verb ("SLAMS in", "ROARS to life", "BURSTS through"); never follows a name
_CAPS_VERB_AFTER = re.compile(r"\s+(?:in|out|up|down|open|shut|through|into|onto|against|past|across|back|away|off|over|"
                              r"to\s+life|around|apart|forward)\b")


# Sounds in capitals ("The vault door SLAMS shut. A dry, cracking THUD."): screenplay style for a sound cue, never a
# character. The heist short cast "Slam" and "Thud" (a He-sentence followed "A flat THUD.").
_SOUNDS = {"slam", "thud", "bang", "crash", "boom", "crack", "clang", "clank", "click", "clack", "thwack", "wham", "whack",
           "knock", "snap", "pop", "ring", "beep", "buzz", "hiss", "roar", "rumble", "screech", "squeal", "creak", "thump",
           "smash", "splash", "whoosh", "whir", "whirr", "zap", "ding", "dong", "clatter", "rattle", "shatter", "crunch",
           "scream", "shriek", "howl", "gunshot", "blast", "explosion", "thunder", "slap", "tap", "tick", "tock", "bong",
           "honk", "siren", "alarm", "chime", "thunk", "clunk", "plop", "fizz", "sizzle", "hum", "drone", "wail", "bark"}


def _is_sound(head: str, full: str) -> bool:
    """A capitalised sound cue: a sound word, or a word the script also writes in capitals as a verb (SLAMS, SLAMMED)."""
    h = head.lower().strip(".,!?'")
    if h in _SOUNDS:
        return True
    up = re.escape(h.upper())
    return bool(re.search(rf"\b{up}(?:S|ES|ED|{up[-1:]}ED|ING|{up[-1:]}ING)\b", full))


def _has_body(head: str, after_intro: str, full: str) -> bool:
    """A body part right after the introduction ("RED FOX trots in: red-orange fur, white chest"), a possessive body
    part anywhere ("the panther's paw"), or a he/she sentence straight after the introduction."""
    sentence = re.split(r"(?<=[.!?])\s+", after_intro, maxsplit=1)[0]
    if _BODY_RE.search(sentence):
        return True
    if re.search(rf"\b{re.escape(head)}(?:'s|s')\s+(?:[\w-]+,?\s+){{0,2}}?{_BODY}\b", full, re.I):
        return True
    nxt = after_intro[len(sentence):].lstrip()
    return bool(re.match(r"(?:He|She)\b", nxt))


def action_character_intros(scenes: list[dict]) -> list[str]:
    """Characters introduced in CAPITALS in the action lines of parsed scenes, in order of first appearance, as written
    ("RED FOX"). A name counts when an article comes before it (up to two lowercase words between), its last word is
    used again somewhere else in the script, and it has a body (see _has_body). Shorter and longer forms of one name
    ("LONE RED FOX", "RED FOX", "FOX") are one character, named by the form the script uses most."""
    texts = [str(el.get("text") or "") for sc in scenes or [] for el in (sc.get("elements") or [])
             if isinstance(el, dict) and el.get("type") in ("action", None)]
    full = "\n".join(texts)
    groups: list[list[str]] = []                       # each: the forms of one character, first-seen first
    rejected: set[str] = set()
    for txt in texts:
        for m in _INTRO_RE.finditer(txt):
            name = re.sub(r"\s+", " ", m.group(1)).strip(" -'")
            words = name.split()
            if not words or any(w.strip(".,") in _NOT_A_NAME for w in words):
                continue
            # "a MAN'S FACE": a possessive names a part of someone, not a character
            if any(re.search(r"'S$", w) for w in words):
                continue
            # "The GALE SLAMS in": a capitalised sound/action verb (screenplay style) after a noun, not part of a name
            if len(words) > 1 and _CAPS_VERB_AFTER.match(txt[m.end():]) and words[-1].endswith("S"):
                continue
            key = name.lower()
            if key in rejected or any(key in (f.lower() for f in g) for g in groups):
                continue
            head = words[-1].lower()
            if len(words) == 1 and _is_sound(head, full):
                rejected.add(key)
                continue
            mentions = len(re.findall(rf"\b{re.escape(head)}(?:'s|s)?\b", full, re.I))
            if mentions < 2 or not _has_body(head, txt[m.end():], full):    # a passing thing, or not a living one
                rejected.add(key)
                continue
            for g in groups:                           # one form ends with the other: the same character
                if any(key.endswith(" " + f.lower()) or f.lower().endswith(" " + key) for f in g):
                    g.append(name)
                    break
            else:
                groups.append([name])
    names = []
    for g in groups:
        multi = [f for f in g if len(f.split()) > 1] or g
        names.append(max(multi, key=lambda f: (len(re.findall(rf"\b{re.escape(f)}\b", full, re.I)), -g.index(f))))
    return names


def scene_mentions(scene: dict, names: list[str]) -> list[str]:
    """The names (from action_character_intros) whose head noun is mentioned in this scene's text."""
    blob = " ".join(str(el.get("text") or "") for el in (scene.get("elements") or []) if isinstance(el, dict))
    return [n for n in names if re.search(rf"\b{re.escape(n.split()[-1])}(?:'s|s)?\b", blob, re.I)]


def ingest_text_script_with_backflow(pdir: Path, script_path: Path, raw_text: str | None = None) -> dict:
    """Ingest a screenplay saved as .txt/.md/.pdf/.docx/.html into Step 08 and backflow Steps 01–07."""
    import sources as _sources

    text = raw_text if raw_text is not None else script_path.read_text(encoding="utf-8", errors="replace")
    parsed = _sources.parse_fountain(text)
    if not parsed:
        raise ValueError(f"No screenplay scenes found in '{script_path.name}'.")
    # Convert parse_fountain's character+dialogue+parenthetical stream into Studio's dialogue{character, text, note}
    scenes: list[dict] = []
    for sc in parsed:
        els: list[dict] = []
        pending_note = ""
        for el in sc.get("elements") or []:
            et = el.get("type")
            if et == "character":
                continue
            if et == "parenthetical":
                txt = str(el.get("text") or "").strip().strip("()")
                if els and els[-1].get("type") == "dialogue" and els[-1].get("character") == el.get("character"):
                    els[-1]["note"] = txt
                else:
                    pending_note = txt
            elif et == "dialogue":
                d_el = {"type": "dialogue", "character": str(el.get("character") or "VOICE").strip(), "text": str(el.get("text") or "").strip()}
                note = str(el.get("note") or pending_note or "").strip()
                if note:
                    d_el["note"] = note
                pending_note = ""
                els.append(d_el)
            elif et in ("action", "transition"):
                els.append({"type": et, "text": str(el.get("text") or "").strip()})
        if els:
            scenes.append({"heading": str(sc.get("heading") or "").strip(), "elements": els})
    tmp_fountain = pdir / "source" / (script_path.stem + ".fountain")
    tmp_fountain.parent.mkdir(parents=True, exist_ok=True)
    tmp_fountain.write_text(_sources.scenes_to_text(parsed), encoding="utf-8")
    res = ingest_script_with_backflow(pdir, tmp_fountain)
    # Mark script_locked so downstream steps never rewrite or expand user scripts
    pj = pdir / "project.json"
    if pj.is_file():
        try:
            doc = json.loads(pj.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                doc["script_locked"] = True
                pj.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        except (OSError, ValueError):
            pass
    return res


def ingest_script_with_backflow(pdir: Path, script_path: Path) -> dict:
    """Ingest an `.fdx`, `.fountain`, or `.trelby` script directly into Step 08 and backflow Steps 01–07."""
    import adaptation as ad
    import production

    scenes = parse_script_file(script_path)
    if not scenes:
        raise ValueError(f"No screenplay scenes found in '{script_path.name}'.")

    pdir.mkdir(parents=True, exist_ok=True)
    src_dir = pdir / "source"
    src_dir.mkdir(parents=True, exist_ok=True)
    dest_src = src_dir / script_path.name
    if script_path.resolve() != dest_src.resolve():
        dest_src.write_bytes(script_path.read_bytes())

    # Step 08: Save every scene into screenplay/scene-SNNN.json and readin/screenplay.json
    sp_dir = pdir / "screenplay"
    if sp_dir.is_dir():
        for old_sf in sp_dir.glob("scene-*.json"):
            old_sf.unlink(missing_ok=True)
    saved_ids: list[str] = []
    legacy_scenes: list[dict] = []
    script_lines: list[str] = []
    char_counts: dict[str, int] = {}
    locations: list[str] = []
    seen_locs: set[str] = set()

    # Characters introduced in CAPITALS in action lines (the whole cast of an action-only script, e.g. animals).
    intro_names = action_character_intros(scenes)
    speaking_lower = {str(el.get("character") or "").strip().lower() for sc in scenes for el in (sc.get("elements") or [])
                      if isinstance(el, dict) and el.get("type") == "dialogue"}
    silent_cast = [n for n in intro_names if n.lower() not in speaking_lower]

    for idx, sc in enumerate(scenes, start=1):
        sid = f"S{idx:03d}"
        heading = str(sc.get("heading") or f"INT. SCENE {idx} - DAY").strip()
        elems = list(sc.get("elements") or [])
        screenplay.save_scene(pdir, sid, {"heading": heading, "elements": elems}, edited=True)
        saved_ids.append(sid)

        m = re.match(r"^(?:INT\.?/EXT\.?|EXT\.?/INT\.?|INT\.?|EXT\.?)\s*(.+?)(?:\s*-\s*(.+))?$", heading, re.IGNORECASE)
        loc_name = (m.group(1).strip() if m else heading).strip()
        tod = (m.group(2).strip() if (m and m.group(2)) else "day").strip()
        if loc_name and loc_name.lower() not in seen_locs:
            seen_locs.add(loc_name.lower())
            locations.append(loc_name)

        sc_chars: list[str] = []
        script_lines.append(heading)
        for el in elems:
            et = el.get("type")
            if et == "dialogue":
                ch = str(el.get("character") or "").strip()
                txt = str(el.get("text") or "").strip()
                if ch:
                    if ch not in sc_chars:
                        sc_chars.append(ch)
                    char_counts[ch] = char_counts.get(ch, 0) + 1
                    script_lines.append(f"{ch}\n{txt}")
            elif et == "transition":
                script_lines.append(f"> {el.get('text', '')}")
            else:
                txt = str(el.get("text") or "").strip()
                if txt:
                    script_lines.append(txt)
        script_lines.append("")
        for ch in scene_mentions(sc, silent_cast):
            if ch not in sc_chars:
                sc_chars.append(ch)

        legacy_scenes.append(
            {
                "id": sid,
                "heading": heading,
                "elements": elems,
                "block": {"characters": sc_chars, "location": loc_name, "time_of_day": tod},
            }
        )

    rd_dir = pdir / "readin"
    rd_dir.mkdir(parents=True, exist_ok=True)
    (rd_dir / "screenplay.json").write_text(json.dumps({"scenes": legacy_scenes}, indent=2), encoding="utf-8")

    # Step 07: Backflow scenes, acts, and beat sheet into adaptation.json + readin/beats.json
    beat_sync = ad.sync_beats_from_screenplay(pdir)
    plan = ad.load(pdir) or {}
    runtime_min = float(plan.get("runtime_minutes") or max(0.5, len(saved_ids) * 0.5))

    # Step 06: Backflow runtime scope into production.json
    prod = production.load(pdir)
    prod["target_minutes"] = round(max(0.5, runtime_min), 1)
    production.save(pdir, prod)

    # Step 05: Backflow coverage & logline into readin/coverage.json
    raw_stem = script_path.stem.strip()
    if not raw_stem or re.fullmatch(r"tmp[a-z0-9_]{6,}", raw_stem, re.I):
        title = pdir.name.replace("_", " ").strip().title() or pdir.name
    else:
        title = raw_stem.replace("_", " ").strip().title() or pdir.name
    synopsis_parts = [str(s.get("summary") or "").strip() for s in (plan.get("scenes") or []) if str(s.get("summary") or "").strip()]
    synopsis_txt = " ".join(synopsis_parts[:6])[:900] or f"Imported screenplay ({len(saved_ids)} scenes) from {script_path.name}."
    top_chars = ", ".join(ch for ch, _ in sorted(char_counts.items(), key=lambda x: -x[1])[:5]) or "Ensemble"
    cov_doc = {
        "title": title,
        "logline": str(plan.get("logline") or f"Imported screenplay ({len(saved_ids)} scenes)."),
        "synopsis": synopsis_txt,
        "premise": f"Imported directly from {script_path.name} with {len(saved_ids)} scene(s) and {len(char_counts)} speaking character(s).",
        "verdict": "Consider",
        "verdict_reason": f"Ready script imported with {len(saved_ids)} scene(s) and {len(locations)} location(s); ready for continuity and breakdown review.",
        "coverage_notes": {
            "premise": f"Imported {script_path.suffix.lower()} script ({len(saved_ids)} scenes).",
            "structure": f"{len(plan.get('acts') or []) or 3}-act structure across {len(saved_ids)} scene(s).",
            "characters": f"Speaking cast ({len(char_counts)}): {top_chars}."
            + (f" Cast without dialogue ({len(silent_cast)}): {', '.join(silent_cast)}." if silent_cast else ""),
            "dialogue": "Direct dialogue imported verbatim from source script.",
        },
        "characters": [
            {"name": ch, "lines": cnt, "role": "Cast"}
            for ch, cnt in sorted(char_counts.items(), key=lambda x: -x[1])
        ] + [{"name": ch, "lines": 0, "role": "Cast (no dialogue)"} for ch in silent_cast],
        "locations": locations,
        "scene_count": len(saved_ids),
        "synced_from_screenplay": True,
    }
    (rd_dir / "coverage.json").write_text(json.dumps(cov_doc, indent=2), encoding="utf-8")

    # Step 04: Backflow readable script text into chapters/chapter-001.txt + chapters.json
    full_script_text = "\n".join(script_lines).strip()
    ch_dir = pdir / "chapters"
    ch_dir.mkdir(parents=True, exist_ok=True)
    ch_file = ch_dir / "chapter-001.txt"
    ch_file.write_text(full_script_text, encoding="utf-8")
    words = len(full_script_text.split())
    chapters_doc = {
        "title": title,
        "source": script_path.name,
        "chapters": [{"n": 1, "title": f"{title} (Imported Script)", "words": words, "file": "chapters/chapter-001.txt"}],
    }
    (pdir / "chapters.json").write_text(json.dumps(chapters_doc, indent=2), encoding="utf-8")
    (pdir / "source_text.txt").write_text(full_script_text, encoding="utf-8")

    # Step 01: Record project metadata
    (pdir / "project.json").write_text(
        json.dumps(
            {
                "title": title,
                "source_kind": "script",
                "script_format": script_path.suffix.lower().lstrip("."),
                "source": f"source/{script_path.name}",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    try:                                                   # the project file Open / Resume and a double-click use
        import project_manager
        project_manager.ensure_pstudio(pdir)
    except Exception as e:  # noqa: BLE001 - the import itself worked; Studio adds the file at its next start
        print(f"note: the .pstudio file was not written: {e}", file=sys.stderr)

    import contextlib

    with contextlib.suppress(Exception):
        from studio_app import workflow_sync

        workflow_sync.auto_cascade_sync(pdir, pdir.name, 8, force=True)

    return {
        "kind": "script",
        "imported": len(saved_ids),
        "scenes": len(saved_ids),
        "chapters": 1,
        "characters": list(char_counts.keys()),
        "locations": locations,
        "beat_sync": beat_sync,
        "backflow_steps": [1, 2, 3, 4, 5, 6],
        "errors": [],
    }


def import_fountain(pdir: Path, fountain_path: Path) -> dict:
    """Import a Fountain (.fountain) file into the Studio's screenplay folder."""
    import adaptation as ad

    plan = ad.load(pdir)
    if not plan or not ad.active_scenes(plan):
        return ingest_script_with_backflow(pdir, fountain_path)

    plan_scenes = ad.active_scenes(plan)
    scenes = parse_fountain(fountain_path)

    imported = 0
    errors = []
    for i, plan_scene in enumerate(plan_scenes):
        if i < len(scenes):
            try:
                screenplay.save_scene(pdir, plan_scene["id"], scenes[i], edited=True)
                imported += 1
            except Exception as e:
                errors.append(f"{plan_scene['id']}: {e}")

    screenplay.clear_approval(pdir)

    return {
        "imported": imported,
        "total_plan_scenes": len(plan_scenes),
        "total_fountain_scenes": len(scenes),
        "errors": errors,
    }


def import_trelby(pdir: Path, trelby_path: Path) -> dict:
    """Import a Trelby (.trelby) file into the Studio's screenplay folder (with backflow if no plan exists)."""
    import adaptation as ad

    plan = ad.load(pdir)
    if not plan or not ad.active_scenes(plan):
        return ingest_script_with_backflow(pdir, trelby_path)

    plan_scenes = ad.active_scenes(plan)
    scenes = parse_trelby(trelby_path)
    imported = 0
    errors = []
    for i, plan_scene in enumerate(plan_scenes):
        if i < len(scenes):
            try:
                screenplay.save_scene(pdir, plan_scene["id"], scenes[i], edited=True)
                imported += 1
            except Exception as e:
                errors.append(f"{plan_scene['id']}: {e}")

    screenplay.clear_approval(pdir)
    return {
        "imported": imported,
        "total_plan_scenes": len(plan_scenes),
        "total_trelby_scenes": len(scenes),
        "errors": errors,
    }


if __name__ == "__main__":
    from layout import project_dir

    if len(sys.argv) < 3:
        sys.exit(__doc__)

    try:
        pdir = project_dir(sys.argv[1])
        fdx_path = Path(sys.argv[2])
        result = import_fdx(pdir, fdx_path)
        print(json.dumps(result, indent=2))
    except Exception as e:
        sys.exit(str(e))
