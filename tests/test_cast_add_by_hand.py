"""Step 11 Add Character: a name typed by the user is a character of its own, even when it reads like a role title of
someone in the cast ("Pilot Max" beside "Max"). It used to be taken for that person, no file was written, and the page
was told it was created."""
import json

import pytest

import character_identity
import character_tokens
from studio_app import routes_post
from studio_app.common import PlanError

CAST = [
    {"name": "SAM", "token": "Sam, 5-year-old boy, solid brown shirt, jeans", "voice": "child"},
    {"name": "MAX", "token": "Max, 12-inch plastic action figure", "voice": "male"},
    {"name": "DOT", "token": "Dot, rag doll, red yarn hair", "voice": "female"},
]


@pytest.fixture()
def demo(book):
    doc = json.loads((book / "demo.json").read_text())
    doc["characters"] = CAST
    (book / "demo.json").write_text(json.dumps(doc))
    return book


def _files():
    return sorted(p.name for p in character_tokens.get_series_dir("demo").glob("*.json") if p.name != "character_index.json")


def test_a_hand_added_role_title_name_is_its_own_character(demo):
    for n in ("Pilot Max", "Security Officer Dot"):
        res = routes_post._ch_create({"series": "demo", "name": n, "description": "Adult, 25, 5-foot tall"})
        assert res["created"] and res["path"].endswith(f"{character_tokens.slugify(n)}.json")
    assert _files() == ["pilot_max.json", "security_officer_dot.json"]
    names = [c["name"] for c in character_tokens.list_characters("demo")]
    assert "Pilot Max" in names and "Security Officer Dot" in names


def test_it_stays_its_own_character_in_the_cast_and_the_clean_up(demo):
    routes_post._ch_create({"series": "demo", "name": "Pilot Max", "description": "x"})
    assert character_tokens.merge_cast_variants("demo")["moved"] == []
    ov = character_identity.load_identity_overrides(demo)
    groups = character_identity.group_cast_names(["MAX", "Pilot Max"], overrides=ov, known_names=[], saved=set())
    assert sorted(g["name"].lower() for g in groups) == ["max", "pilot max"]


def test_a_bracket_note_still_is_the_cast_member(demo):
    routes_post._ch_create({"series": "demo", "name": "Pilot Max", "description": "x"})
    assert character_tokens.cast_member_of("demo", "SAM (CAPTAIN)") == "SAM"
    assert character_tokens.cast_member_of("demo", "CAPTAIN SAM") == "CAPTAIN SAM"     # a title: its own character
    assert character_tokens.cast_member_of("demo", "Pilot Max") == "Pilot Max"


def test_a_name_that_is_not_saved_is_an_error_not_created(demo, monkeypatch):
    sdir = character_tokens.get_series_dir("demo")
    monkeypatch.setattr(character_tokens, "save_character", lambda c: sdir / "max.json")
    with pytest.raises(PlanError, match="was not added"):
        routes_post._ch_create({"series": "demo", "name": "Pilot Max", "description": "x"})


def test_a_blank_name_is_refused(demo):
    with pytest.raises(PlanError):
        routes_post._ch_create({"series": "demo", "name": "  "})
