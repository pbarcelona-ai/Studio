"""Tests for Step 01 script ingestion (.fdx, .fountain, .trelby) with Step 08 -> Steps 01-07 backflow."""
from __future__ import annotations

import step_layout
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import screenplay  # noqa: E402
import screenplay_import  # noqa: E402


def test_ingest_fountain_populates_screenplay_and_backflows_earlier_steps(tmp_path: Path) -> None:
    pdir = step_layout.project_path(tmp_path / "fountain_film")
    script = tmp_path / "chase_script.fountain"
    script.write_text(
        "INT. MEADOW - DAY\n\n"
        "A red fox sprints across tall golden grass.\n\n"
        "FOX\n"
        "Too close!\n\n"
        "EXT. BURROW - DAY\n\n"
        "The fox dives under the grey boulder.\n",
        encoding="utf-8",
    )

    res = screenplay_import.ingest_script_with_backflow(pdir, script)
    assert res["kind"] == "script"
    assert res["scenes"] == 2
    assert res["backflow_steps"] == [1, 2, 3, 4, 5, 6]

    # Step 08 screenplay scenes
    s1 = screenplay.load_scene(pdir, "S001")
    s2 = screenplay.load_scene(pdir, "S002")
    assert s1 is not None and s1["heading"] == "INT. MEADOW - DAY"
    assert s2 is not None and s2["heading"] == "EXT. BURROW - DAY"

    # Step 07 adaptation + beats
    adapt = json.loads((pdir / "adaptation" / "adaptation.json").read_text(encoding="utf-8"))
    beats = json.loads((pdir / "readin" / "beats.json").read_text(encoding="utf-8"))
    assert len(adapt["scenes"]) == 2
    assert beats["acts"][0]["beats"][0]["name"].startswith("S001")

    # Step 06 production runtime
    prod = json.loads((pdir / "production.json").read_text(encoding="utf-8"))
    assert prod["target_minutes"] >= 0.5

    # Step 05 coverage
    cov = json.loads((pdir / "readin" / "coverage.json").read_text(encoding="utf-8"))
    assert cov["scene_count"] == 2
    assert any(c["name"] == "FOX" for c in cov["characters"])

    # Step 04 chapters + Step 01 project/source
    chaps = json.loads((pdir / "chapters.json").read_text(encoding="utf-8"))
    proj = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
    assert len(chaps["chapters"]) == 1
    assert (pdir / "chapters" / "chapter-001.txt").is_file()
    assert proj["source_kind"] == "script"
    assert (pdir / "source" / "chase_script.fountain").is_file()


def test_ingest_trelby_and_fdx_with_backflow(tmp_path: Path) -> None:
    trelby_file = tmp_path / "sample.trelby"
    trelby_file.write_text(
        "#Version 3\n"
        ".\\INT. KITCHEN - MORNING\n"
        "..Tommy pours cereal.\n"
        "._TOMMY\n"
        ".:Good morning!\n",
        encoding="utf-8",
    )
    p1 = step_layout.project_path(tmp_path / "trelby_proj")
    r1 = screenplay_import.ingest_script_with_backflow(p1, trelby_file)
    assert r1["scenes"] == 1
    sc1 = screenplay.load_scene(p1, "S001")
    assert sc1 is not None and sc1["heading"] == "INT. KITCHEN - MORNING"
    assert any(e.get("character") == "TOMMY" and e.get("text") == "Good morning!" for e in sc1["elements"])

    fdx_file = tmp_path / "sample.fdx"
    fdx_file.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<FinalDraft DocumentType="Script"><Content>'
        '<Paragraph Type="Scene Heading"><Text>EXT. YARD - DAY</Text></Paragraph>'
        '<Paragraph Type="Action"><Text>Judah wags his tail.</Text></Paragraph>'
        "</Content></FinalDraft>\n",
        encoding="utf-8",
    )
    p2 = step_layout.project_path(tmp_path / "fdx_proj")
    r2 = screenplay_import.ingest_script_with_backflow(p2, fdx_file)
    assert r2["scenes"] == 1
    sc2 = screenplay.load_scene(p2, "S001")
    assert sc2 is not None and sc2["heading"] == "EXT. YARD - DAY"


_SILENT_FDX = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<FinalDraft DocumentType="Script" Template="No" Version="5"><Content>
<Paragraph Type="Scene Heading"><Text>EXT. OPEN FIELD - DAY</Text></Paragraph>
<Paragraph Type="Action"><Text>A small RED FOX trots in: red-orange fur, white chest, a white-tipped tail and a notched left ear. A GRASSHOPPER springs up.</Text></Paragraph>
<Paragraph Type="Action"><Text>The birdsong STOPS. In the grass lies a BLACK PANTHER, solid black coat.</Text></Paragraph>
<Paragraph Type="Scene Heading"><Text>EXT. OPEN FIELD - LATER</Text></Paragraph>
<Paragraph Type="Action"><Text>SNAP. The fox looks up. The panther EXPLODES out of the grass.</Text></Paragraph>
</Content></FinalDraft>"""


def test_action_only_script_gets_its_cast_from_capitalised_introductions(tmp_path: Path) -> None:
    """An action-only .fdx (animals, no speaker tags) has a cast: the names introduced in CAPITALS in action lines.
    Sound cues and verbs in capitals (SNAP, STOPS, EXPLODES) and a thing named once (GRASSHOPPER) are not cast."""
    import continuity_book

    fdx = tmp_path / "foxandpanther.fdx"
    fdx.write_text(_SILENT_FDX, encoding="utf-8")
    scenes = screenplay_import.parse_script_file(fdx)
    assert screenplay_import.action_character_intros(scenes) == ["RED FOX", "BLACK PANTHER"]

    pdir = step_layout.project_path(tmp_path / "foxandpanther")
    screenplay_import.ingest_script_with_backflow(pdir, fdx)
    cov = json.loads((pdir / "readin" / "coverage.json").read_text(encoding="utf-8"))
    assert [c["name"] for c in cov["characters"]] == ["RED FOX", "BLACK PANTHER"]
    legacy = json.loads((pdir / "readin" / "screenplay.json").read_text(encoding="utf-8"))["scenes"]
    assert legacy[1]["block"]["characters"] == ["RED FOX", "BLACK PANTHER"]

    book = continuity_book.bootstrap_from_readin(pdir)
    by_name = {c["name"]: c["token"] for c in book["characters"]}
    assert set(by_name) == {"Red Fox", "Black Panther"}
    assert "red-orange fur" in by_name["Red Fox"]


def test_continuity_finds_the_silent_cast_of_a_script_imported_before_the_fix(tmp_path: Path) -> None:
    """Projects imported earlier have coverage.json with no characters; the continuity book still finds the cast."""
    import continuity_book

    fdx = tmp_path / "old.fdx"
    fdx.write_text(_SILENT_FDX, encoding="utf-8")
    pdir = step_layout.project_path(tmp_path / "old")
    screenplay_import.ingest_script_with_backflow(pdir, fdx)
    cov_path = pdir / "readin" / "coverage.json"
    cov = json.loads(cov_path.read_text(encoding="utf-8"))
    cov["characters"] = []
    cov_path.write_text(json.dumps(cov), encoding="utf-8")
    names = [c["name"] for c in continuity_book.bootstrap_from_readin(pdir)["characters"]]
    assert names == ["Red Fox", "Black Panther"]


def test_real_trelby_file_with_settings_block_and_wrapped_lines(tmp_path: Path) -> None:
    """A file saved by Trelby: BOM, a long settings block before "#Start-Script", paragraphs wrapped over several lines
    ('>' = continues, '.' = last line), a title line above the first scene, and capitalised props and directions."""
    cfg = "".join(f"Element/Scene/Setting{i}:{i}\n" for i in range(170))
    trelby = tmp_path / "fox_kobold.trelby"
    trelby.write_text(
        "\ufeff#Version 3\n#Begin-Config \n" + cfg + "#End-Config \n#Start-Script \n"
        "..TITLE: UNDER THE STONE'S LIP\n"
        ".\\EXT. OPEN FIELD - LATE AFTERNOON\n"
        ">.Golden grass rolls to the horizon. The sun hangs low on the\n"
        "..LEFT.\n"
        ">.A LONE RED FOX trots in from the RIGHT. It veers past a FLAT\n"
        "..GRAY STONE sitting low in the grass.\n"
        "..CLOSE ON: FOX'S NOSE\n"
        ">.The fox's nose dips to a SLIT under the stone's lip. The\n"
        "..stone sits still.\n"
        ".\\EXT. OPEN FIELD - LATER\n"
        "..The shape resolves: A BLACK PANTHER. Belly to the ground.\n"
        ">.The panther's paw settles on a stalk. The RED FOX bolts\n"
        "..LEFT.\n"
        "./CUT TO:\n",
        encoding="utf-8",
    )
    scenes = screenplay_import.parse_script_file(trelby)
    assert [s["heading"] for s in scenes] == ["EXT. OPEN FIELD - LATE AFTERNOON", "EXT. OPEN FIELD - LATER"]
    first = [e["text"] for e in scenes[0]["elements"]]
    assert first[0] == "Golden grass rolls to the horizon. The sun hangs low on the LEFT."
    assert first[1] == "A LONE RED FOX trots in from the RIGHT. It veers past a FLAT GRAY STONE sitting low in the grass."
    assert scenes[1]["elements"][-1] == {"type": "transition", "text": "CUT TO:"}
    assert screenplay_import.action_character_intros(scenes) == ["RED FOX", "BLACK PANTHER"]

    pdir = step_layout.project_path(tmp_path / "fox_kobold")
    assert screenplay_import.ingest_script_with_backflow(pdir, trelby)["scenes"] == 2


def test_a_screenplay_saved_as_text_is_imported_word_for_word(tmp_path: Path) -> None:
    """A screenplay in a .txt file (or PDF / Word) is found by its scene headings and imported like a .fountain: its
    headings, cues and lines kept, the story locked. A story in a .txt file stays prose (Gemini assessment, A3)."""
    import story_lock
    pdir = step_layout.project_path(tmp_path / "txt_film")
    script = tmp_path / "saturn.txt"
    script.write_text(
        "INT. LIVING ROOM - DAY\n\nTommy builds a rocket from a box.\n\nTOMMY\nLet's go to Saturn!\n\n"
        "INT. BRIDGE - DAY\n\nJudah wags his tail.\n\nTOMMY\nHold on, crew!\n\n"
        "INT. KITCHEN - DAY\n\nMom sets out lunch.\n\nMOM\nWelcome home, Captain.\n",
        encoding="utf-8",
    )
    out = screenplay_import.screenplay_text_file(pdir, script)
    assert out is not None and out.suffix == ".fountain"
    res = screenplay_import.ingest_script_with_backflow(pdir, out)
    assert res["scenes"] == 3
    s1 = screenplay.load_scene(pdir, "S001")
    assert s1["heading"] == "INT. LIVING ROOM - DAY"
    assert any(e.get("type") == "dialogue" and e.get("text") == "Let's go to Saturn!" for e in s1["elements"])
    assert story_lock.kind(pdir) == "screenplay"

    story = tmp_path / "story.txt"
    story.write_text("Tommy and his dog Judah build a rocket from a box and fly to Saturn. " * 40, encoding="utf-8")
    assert screenplay_import.screenplay_text_file(pdir, story) is None
