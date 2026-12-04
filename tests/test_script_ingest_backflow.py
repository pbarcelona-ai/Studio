"""Tests for Step 01 script ingestion (.fdx, .fountain, .trelby) with Step 06 -> Steps 01-05 backflow."""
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

    # Step 06 screenplay scenes
    s1 = screenplay.load_scene(pdir, "S001")
    s2 = screenplay.load_scene(pdir, "S002")
    assert s1 is not None and s1["heading"] == "INT. MEADOW - DAY"
    assert s2 is not None and s2["heading"] == "EXT. BURROW - DAY"

    # Step 05 adaptation + beats
    adapt = json.loads((pdir / "adaptation" / "adaptation.json").read_text(encoding="utf-8"))
    beats = json.loads((pdir / "readin" / "beats.json").read_text(encoding="utf-8"))
    assert len(adapt["scenes"]) == 2
    assert beats["acts"][0]["beats"][0]["name"].startswith("S001")

    # Step 04 production runtime
    prod = json.loads((pdir / "production.json").read_text(encoding="utf-8"))
    assert prod["target_minutes"] >= 0.5

    # Step 03 coverage
    cov = json.loads((pdir / "readin" / "coverage.json").read_text(encoding="utf-8"))
    assert cov["scene_count"] == 2
    assert any(c["name"] == "FOX" for c in cov["characters"])

    # Step 02 chapters + Step 01 project/source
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
