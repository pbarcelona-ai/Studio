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


def parse_trelby(trelby_path: Path) -> list[dict]:
    """Parse a Trelby (.trelby) script file into a list of scene dicts (falling back to Fountain if plain text)."""
    text = trelby_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    has_trelby_markers = any(ln.startswith(("..\\", ".\\", "..", "._", ".:", ".(", ".>")) for ln in lines[:120])
    if not has_trelby_markers:
        return parse_fountain(trelby_path)

    scenes: list[dict] = []
    current_scene: dict | None = None
    current_character: str | None = None
    pending_note = ""

    for raw in lines:
        if not raw or raw.startswith("#"):
            continue
        if len(raw) < 2 or raw[0] != ".":
            continue
        tag, body = raw[:2], raw[2:].strip()
        if not body:
            continue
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


def ingest_script_with_backflow(pdir: Path, script_path: Path) -> dict:
    """Ingest an `.fdx`, `.fountain`, or `.trelby` script directly into Step 06 and backflow Steps 01–05."""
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

    # Step 06: Save every scene into screenplay/scene-SNNN.json and readin/screenplay.json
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

    # Step 05: Backflow scenes, acts, and beat sheet into adaptation.json + readin/beats.json
    beat_sync = ad.sync_beats_from_screenplay(pdir)
    plan = ad.load(pdir) or {}
    runtime_min = float(plan.get("runtime_minutes") or max(0.5, len(saved_ids) * 0.5))

    # Step 04: Backflow runtime scope into production.json
    prod = production.load(pdir)
    prod["target_minutes"] = round(max(0.5, runtime_min), 1)
    production.save(pdir, prod)

    # Step 03: Backflow coverage & logline into readin/coverage.json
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
            "characters": f"Speaking cast ({len(char_counts)}): {top_chars}.",
            "dialogue": "Direct dialogue imported verbatim from source script.",
        },
        "characters": [
            {"name": ch, "lines": cnt, "role": "Cast"}
            for ch, cnt in sorted(char_counts.items(), key=lambda x: -x[1])
        ],
        "locations": locations,
        "scene_count": len(saved_ids),
        "synced_from_screenplay": True,
    }
    (rd_dir / "coverage.json").write_text(json.dumps(cov_doc, indent=2), encoding="utf-8")

    # Step 02: Backflow readable script text into chapters/chapter-001.txt + chapters.json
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

    import contextlib

    with contextlib.suppress(Exception):
        from studio_app import workflow_sync

        workflow_sync.auto_cascade_sync(pdir, pdir.name, 6, force=True, include_bidirectional=True)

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
