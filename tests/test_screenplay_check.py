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
