"""Every step audit reviews each saved prompt: in a picture each character is shown once, nothing moves, and Step 18's
keyframes show the moment one scene ends and the next begins (scripts/studio_app/prompt_review.py)."""
from __future__ import annotations

import json

import step_layout
from studio_app import early_prompt_audit, prompt_review, step_files
from studio_app import step_numbers as S

NAMES = ["TOMMY", "JUDAH", "FOX"]


def test_one_of_each_character():
    dup = prompt_review.duplicate_characters
    assert dup("Tommy and Judah at the kitchen window, Tommy holding a red cup", NAMES) == []
    assert dup("two foxes sit by the den", NAMES) == ["two foxes"]
    assert dup("Tommy stands beside another Tommy", NAMES) == ["another Tommy"]
    assert dup("Judah, Judah and the rocket", NAMES) == ["Judah, Judah"]
    assert dup("Tommy looks at the reflection of Tommy in the glass", NAMES) == ["the reflection of Tommy"]
    assert dup("a reflection on the window glass, Tommy smiles", NAMES) == []          # not a second Tommy
    assert dup("FOX character sheet, front and side views", NAMES) == ["character sheet", "front and side views"]
    assert dup("both Tommy and Judah at the gate", NAMES) == []                         # two characters, each once


def test_no_movement_in_a_picture():
    mv = prompt_review.movement_words
    assert mv("Tommy stands still at the window, rain on the glass") == []
    assert mv("Tommy walks to the door, then turns around") == ["walks", "then", "turns around"]
    assert mv("camera slowly pans across the room") == ["slowly", "pans"]
    assert mv("daylight enters through the sliding glass door; shelves running along the wall, fading gradually") == []
    assert mv("Judah frozen mid-leap above the bowl") == []                            # a frozen pose is one moment
    assert mv("a frying pan on the stove, a tilted picture frame, bread rolls, autumn leaves, a toy dolly") == []
    assert mv("the camera pans left, then tilts up; he leaves the room") == ["camera pans", "then", "tilts up", "leaves the"]


def test_names_with_a_note_are_matched_by_the_name(tmp_path):
    pd = step_layout.project_path(tmp_path / "p")
    (tmp_path / "p").mkdir()
    (pd / "p.json").write_text(json.dumps({"characters": [{"name": "Kibble (shrinking to toy)"}, {"name": "KIBBLE"},
                                                          {"name": "Mom (heard only)"}]}), encoding="utf-8")
    assert prompt_review.character_names(pd, "p") == ["KIBBLE", "Mom"]


def _project(tmp_path):
    pd = step_layout.project_path(tmp_path / "demo")
    (tmp_path / "demo").mkdir()
    (pd / "shots" / "shotlist.json").parent.mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [
        {"id": "S001", "heading": "INT. KITCHEN - DAY", "shots": [{"n": 1}, {"n": 2}]},
        {"id": "S002", "heading": "EXT. GARDEN - DAY", "shots": [{"n": 1}]}]}), encoding="utf-8")
    sp = pd / "screenplay"
    sp.mkdir(parents=True)
    (sp / "scene-S001.json").write_text(json.dumps({"heading": "INT. KITCHEN - DAY", "elements": [
        {"type": "action", "text": "TOMMY sits at the kitchen table."},
        {"type": "action", "text": "JUDAH sleeps under it."}]}), encoding="utf-8")
    (sp / "scene-S002.json").write_text(json.dumps({"heading": "EXT. GARDEN - DAY", "elements": [
        {"type": "action", "text": "TOMMY in the garden."}]}), encoding="utf-8")
    book = pd / "demo.json"
    book.write_text(json.dumps({"characters": [{"name": n} for n in NAMES]}), encoding="utf-8")
    kf = {"S001-01": "Tommy and Judah in the kitchen, Tommy seated at the table, Judah asleep below",
          "S001-02": "Tommy at the kitchen table, then he runs to the door",
          "S002-01": "two Tommys under an apple tree"}
    for sid, text in kf.items():
        step_files.save_titled_prompt(pd, S.KEYFRAMES, sid, "keyframe", text)
    return pd


def test_keyframes_are_reviewed_with_the_scene_transitions(tmp_path):
    pd = _project(tmp_path)
    rep = prompt_review.review(pd, "demo", S.KEYFRAMES)
    assert rep["prompts"] == 3
    text = [i["issue"] for i in rep["issues"]]
    assert any(t.startswith("S001-02 - keyframe: describes movement") for t in text)
    assert any(t.startswith("S002-01 - keyframe: a character is in this picture more than once") for t in text)
    assert any("S002-01 opens scene S002 but does not show where it begins" in t for t in text)
    assert any("S001-02 is the last keyframe of scene S001: JUDAH is there at its end" in t for t in text)
    assert not any(t.startswith("S001-01") for t in text)                      # one still moment, all there
    assert all(i["field"].endswith(".txt") for i in rep["issues"])


def test_every_step_audit_includes_the_prompt_review(tmp_path):
    pd = _project(tmp_path)
    rep = early_prompt_audit.audit_step(pd, "demo", S.KEYFRAMES, use_llm=False)
    assert rep["ok"] and rep["prompt_review"] == {"step": 18, "prompts": 3, "issues": len(rep["issues"])} \
        and len(rep["issues"]) >= 4
    assert "Prompt review:" in rep["summary"]
    assert early_prompt_audit.audit_step(pd, "demo", 22, use_llm=False)["prompt_review"]["prompts"] == 0
    assert not early_prompt_audit.audit_step(pd, "demo", 24, use_llm=False)["ok"]
