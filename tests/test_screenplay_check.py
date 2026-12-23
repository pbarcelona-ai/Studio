"""#12: a buried scene heading becomes its own scene (or the scene's real heading), a missing ending is written from the
input in its place and the approval is cleared, and a line said otherwise inside the story is only reported."""
import json

import pytest

import adaptation
import screenplay
import screenplay_check
import story_facts

INPUT = ('Tommy sits on the floor. Tommy: "Hi! My name is Tommy!" They fly to the Moon. Judah: "Woof, the Moon is cheese!" '
         'The ship lands back home. Mom: "Lunch time!" Tommy: "Bye! See you on our next adventure!"')


@pytest.fixture()
def film(book):
    (book / "source_text.txt").write_text(INPUT, encoding="utf-8")
    plan = {"version": 1, "clip_seconds": 4, "runtime_minutes": 1, "acts": [], "cut": [], "logline": "", "premise": "", "ending": 'Mom calls "Lunch time!" and Tommy waves.', "scenes": [
        {"id": "S001", "title": "Living room", "clips": 2, "seconds": 8, "chapters": [1], "location": "living room", "summary": "s"},
        {"id": "S002", "title": "Moon", "clips": 4, "seconds": 16, "chapters": [1], "location": "bridge", "summary": "s"}]}
    adaptation.save(book, plan)
    screenplay.save_scene(book, "S001", {"heading": "INT. LIVING ROOM - DAY", "elements": [
        {"type": "action", "text": "Tommy sits on the floor."},
        {"type": "dialogue", "character": "TOMMY", "text": "Hi! My name is Tommy!"},
        {"type": "action", "text": "INT. STARSHIP BRIDGE - CONTINUOUS"},
        {"type": "action", "text": "The bridge hums."}]}, edited=False)
    screenplay.save_scene(book, "S002", {"heading": "INT. LIVING ROOM - DAY", "elements": [
        {"type": "action", "text": "INT. STARSHIP BRIDGE - CONTINUOUS"},
        {"type": "action", "text": "The Moon fills the screen."},
        {"type": "dialogue", "character": "JUDAH", "text": "Woof! Cheese up there!"}]}, edited=False)
    screenplay.approve(book, adaptation.load(book))
    story_facts.build(book, lambda p, s: {})
    return book


def test_buried_headings_become_scenes(film):
    assert [x["scene"] for x in screenplay_check.buried_headings(film)] == ["S001", "S002"]
    fixed = screenplay_check.split_headings(film)["fixed"]
    plan = adaptation.load(film)
    assert [s["id"] for s in plan["scenes"]] == ["S001", "S003", "S002"]
    assert screenplay.load_scene(film, "S003")["heading"] == "INT. STARSHIP BRIDGE - CONTINUOUS"
    assert screenplay.load_scene(film, "S002")["heading"] == "INT. STARSHIP BRIDGE - CONTINUOUS"     # the real heading
    assert all("INT." not in e["text"] for sid in ("S001", "S002", "S003") for e in screenplay.load_scene(film, sid)["elements"])
    assert {f.get("new_scene") for f in fixed} >= {"S003"}
    assert screenplay_check.buried_headings(film) == []
    assert not screenplay.status(film, adaptation.load(film))["approved"]


def test_a_missing_ending_is_written_from_the_input(film):
    missing = screenplay_check.missing_lines(film)
    assert [m["text"] for m in missing if not m["reworded"]] == ["Lunch time!", "Bye! See you on our next adventure!"]
    assert [m["text"] for m in missing if m["reworded"]] == ["Woof, the Moon is cheese!"]      # said otherwise: reported only
    seen = {}

    def writer(prompt, role):
        seen["prompt"] = prompt
        return {"scenes": [{"heading": "INT. LIVING ROOM - DAY", "elements": [
            {"type": "action", "text": "The ship lands back home."},
            {"type": "dialogue", "character": "MOM", "text": "Lunch time!"},
            {"type": "dialogue", "character": "TOMMY", "text": "Bye! See you on our next adventure!"}]}]}
    out = screenplay_check.write_missing(film, writer)
    assert "The ship lands back home" in seen["prompt"] and '"Lunch time!"' in seen["prompt"]
    assert out["left"] == []
    new = out["added"][0]["scenes"][0]
    assert [s["id"] for s in adaptation.load(film)["scenes"]][-1] == new
    assert screenplay_check.missing_lines(film) == [m for m in screenplay_check.missing_lines(film) if m["reworded"]]
    assert not screenplay.status(film, adaptation.load(film))["approved"]


def test_no_writer_leaves_the_gap_for_the_user(film):
    def down(prompt, role):
        raise RuntimeError("no local server")
    out = screenplay_check.write_missing(film, down)
    assert out["added"] == [] and len(out["left"]) == 1


def test_a_line_the_screenwriter_left_out_is_said_again_in_its_place(book):
    """The story's own lines are kept: one left out inside a scene, and the story's first line, are put back word for
    word by their speaker next to the lines around them; a line said in other words stays as written."""
    (book / "source_text.txt").write_text(
        'Sam: "Rex, are you ready?" Rex: "Woof, always!" Sam: "Then let us go to the Moon!" '
        'Max: "I do not feel so good." Dot: "That will pass, Max." Rex: "The Moon is made of cheese!"', encoding="utf-8")
    adaptation.save(book, {"version": 1, "clip_seconds": 4, "runtime_minutes": 1, "acts": [], "cut": [], "logline": "",
                           "premise": "", "ending": "", "scenes": [
        {"id": "S001", "title": "Room", "clips": 2, "seconds": 8, "chapters": [1], "location": "room", "summary": "s", "characters": ["SAM", "REX"]},
        {"id": "S002", "title": "Ship", "clips": 2, "seconds": 8, "chapters": [1], "location": "ship", "summary": "s", "characters": ["SAM", "DOT"]}]})
    screenplay.save_scene(book, "S001", {"heading": "INT. ROOM - DAY", "elements": [
        {"type": "action", "text": "Sam grabs a box."},
        {"type": "dialogue", "character": "REX", "text": "Woof, always!"},
        {"type": "dialogue", "character": "CAPTAIN SAM", "text": "Then let us go to the Moon!"}]}, edited=False)
    screenplay.save_scene(book, "S002", {"heading": "INT. SHIP - DAY", "elements": [
        {"type": "dialogue", "character": "DOT", "text": "That will pass, Max."},
        {"type": "dialogue", "character": "REX", "text": "The Moon is made from cheddar cheese!"}]}, edited=False)
    screenplay.approve(book, adaptation.load(book))
    story_facts.build(book, lambda p, s: {})

    out = screenplay_check.put_back_lines(book)
    assert [(x["scene"], x["text"]) for x in out["placed"]] == [("S001", "Rex, are you ready?"), ("S001", "I do not feel so good.")]
    s1 = [(e.get("character"), e["text"]) for e in screenplay.load_scene(book, "S001")["elements"]]
    assert s1[1] == ("CAPTAIN SAM", "Rex, are you ready?")          # the speaker as the screenplay names them
    assert s1[-1] == ("MAX", "I do not feel so good.")              # after the line before it in the story
    assert "MAX" in adaptation.load(book)["scenes"][0]["characters"]
    assert [e["text"] for e in screenplay.load_scene(book, "S002")["elements"]][1] == "The Moon is made from cheddar cheese!"
    assert [m for m in screenplay_check.missing_lines(book) if not m["reworded"]] == []
    assert not screenplay.status(book, adaptation.load(book))["approved"]
    assert screenplay_check.put_back_lines(book) == {"placed": [], "left": []}     # nothing twice


def test_a_toy_that_becomes_a_man_is_a_character_of_its_own(book):
    """Max the action figure is a real man aboard the ship: from the change on he is HUMAN MAX in the action and the
    cues (never in what is said), until the story is back in the room; the scene casts follow; nothing twice."""
    adaptation.save(book, {"version": 1, "clip_seconds": 4, "runtime_minutes": 1, "acts": [], "cut": [], "logline": "",
                           "premise": "", "ending": "", "scenes": [
        {"id": f"S00{i}", "title": "t", "clips": 1, "seconds": 4, "chapters": [1], "location": loc, "summary": "s",
         "characters": ["Sam", "Max"]} for i, loc in ((1, "room"), (2, "ship"), (3, "ship"), (4, "room"))]})
    scenes = {
        "S001": ("INT. ROOM - DAY", [{"type": "action", "text": "Sam pulls out MAX, a tin soldier action figure."}]),
        "S002": ("INT. SHIP - SPACE", [{"type": "action", "text": "Max stretches, suddenly a real crew member. He salutes."},
                                       {"type": "dialogue", "character": "MAX", "text": "Reporting for duty!"}]),
        "S003": ("INT. SHIP - SPACE", [{"type": "action", "text": "MAX, a tall man in a red uniform, steers."},
                                       {"type": "dialogue", "character": "SAM", "text": "Hold on, Max!"}]),
        "S004": ("INT. ROOM - DAY", [{"type": "action", "text": "Max lies on the rug beside Sam."}]),
    }
    for sid, (h, els) in scenes.items():
        screenplay.save_scene(book, sid, {"heading": h, "elements": els}, edited=False)

    out = screenplay_check.split_forms(book)
    assert out["split"] == [{"name": "Max", "as": "Human Max", "kind": "person", "look": "a tall man in a red uniform",
                             "scenes": "S002-S003"}]
    s2 = screenplay.load_scene(book, "S002")["elements"]
    assert s2[0]["text"] == ("Max stretches, suddenly a real crew member. Now HUMAN MAX, a tall man in a red uniform. "
                             "He salutes.")
    assert s2[1]["character"] == "HUMAN MAX"
    s3 = screenplay.load_scene(book, "S003")["elements"]
    assert s3[0]["text"].startswith("HUMAN MAX, a tall man") and s3[1]["text"] == "Hold on, Max!"   # said as written
    assert screenplay.load_scene(book, "S004")["elements"][0]["text"] == "Max lies on the rug beside Sam."
    casts = {s["id"]: s["characters"] for s in adaptation.load(book)["scenes"]}
    assert casts["S002"] == ["Sam", "Max", "Human Max"] and casts["S003"] == ["Sam", "Human Max"]
    assert casts["S004"] == ["Sam", "Max"]
    assert screenplay_check.split_forms(book) == {"split": []}
