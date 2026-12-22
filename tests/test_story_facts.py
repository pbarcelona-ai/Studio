"""#11: the input's facts are locked. Each fact must be backed by the input's own words; the continuity book gets the
input's colours back; what the input says is not there is taken out; the lines are read from the text itself."""
import json

import pytest

import story_facts

INPUT = ('Rainy Saturday morning. Tommy, a 5 year old boy with messy brown hair, a solid brown shirt, jeans and white socks, '
         'sits on the floor. Judah, his big black dog with no collar, lies beside him. Tommy turns to the camera. '
         'Tommy: "Hi! My name is Tommy, and this is my dog, Judah!" Mom is at the counter, wearing a cardigan. '
         'Mom: "Sure Tommy, let me get your spaceship for you."')


def fake_writer(prompt, system):
    assert "INPUT:" in prompt and "never add" in system
    return {"characters": [
        {"name": "TOMMY", "facts": [{"text": "solid brown shirt", "quote": "a solid brown shirt, jeans and white socks"},
                                    {"text": "red cape", "quote": "Tommy wears a red cape"}]},           # not in the input
        {"name": "Judah", "facts": [{"text": "no collar", "quote": "his big black dog with no collar"}]},
        {"name": "Mom", "facts": [{"text": "wearing a cardigan", "quote": "Mom is at the counter, wearing a cardigan"}]}],
        "ending": {"text": "made up", "quote": "they all fly to Mars"}}


@pytest.fixture()
def demo(book):
    (book / "source_text.txt").write_text(INPUT, encoding="utf-8")
    doc = json.loads((book / "demo.json").read_text())
    doc["characters"] = [
        {"name": "TOMMY", "token": "Tommy, 5-year-old boy, messy brown hair. Wearing a solid maroon shirt, solid black trousers."},
        {"name": "JUDAH", "token": "Judah, young black dog, shiny black coat, solid red collar, floppy ears"},
        {"name": "MOM", "token": "Mom, adult woman, solid black apron"}]
    (book / "demo.json").write_text(json.dumps(doc))
    return book


def test_only_facts_backed_by_the_input_are_kept(demo):
    doc = story_facts.build(demo, fake_writer)
    tommy = next(c for c in doc["characters"] if c["name"] == "TOMMY")
    assert [f["text"] for f in tommy["facts"]] == ["solid brown shirt"]               # the made-up cape is gone
    assert doc["ending"] == {}                                                          # not in the input
    assert doc["lines"] == [{"speaker": "Tommy", "text": "Hi! My name is Tommy, and this is my dog, Judah!"},
                            {"speaker": "Mom", "text": "Sure Tommy, let me get your spaceship for you."}]


def test_the_input_wins_over_the_continuity_book(demo):
    story_facts.build(demo, fake_writer)
    found = {(x["character"], x["kind"]) for x in story_facts.check_book(demo)}
    assert found == {("TOMMY", "colour"), ("JUDAH", "absent"), ("MOM", "missing")}
    rep = story_facts.restore_book(demo)
    assert len(rep["fixed"]) == 3 and rep["left"] == []
    chars = {c["name"]: c["token"] for c in json.loads((demo / "demo.json").read_text())["characters"]}
    assert "solid brown shirt" in chars["TOMMY"] and "maroon" not in chars["TOMMY"]
    assert "collar" not in chars["JUDAH"] and "floppy ears" in chars["JUDAH"]
    assert chars["MOM"].endswith("wearing a cardigan")
    assert story_facts.check_book(demo) == []


def test_the_facts_are_read_once_per_input(demo):
    calls = []
    story_facts.build(demo, lambda p, s: calls.append(1) or {})
    story_facts.build(demo, lambda p, s: calls.append(1) or {})
    assert calls == [1]
    (demo / "source_text.txt").write_text(INPUT + " The end.", encoding="utf-8")
    story_facts.build(demo, lambda p, s: calls.append(1) or {})
    assert calls == [1, 1]


def test_no_writer_still_locks_the_lines(demo):
    def down(p, s):
        raise RuntimeError("no local server")
    doc = story_facts.build(demo, down)
    assert len(doc["lines"]) == 2 and doc["characters"] == []
