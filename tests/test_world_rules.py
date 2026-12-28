"""The user's World Rules (Step 09) reach the prompts of the pictures they are about (2026-12-28: they reached none)."""
from __future__ import annotations

import json

import pytest

import continuity_book
import crew
import world_rules as wr

BOOK = {"characters": [{"name": "TOMMY"}, {"name": "CAPTAIN TOMMY"}, {"name": "Eve", "aliases": ["The Pilot"]}],
        "locations": [{"name": "Kitchen"}, {"name": "Bridge"}], "props": [{"name": "Red Kite"}]}


@pytest.fixture
def film(tmp_path, monkeypatch):
    monkeypatch.setattr(continuity_book, "load", lambda pd: BOOK)

    def rules(*lines):
        crew.write_rules(tmp_path, "\n".join(lines), crew.read_rules(tmp_path)["rev"])
        return tmp_path
    return rules


def test_a_rule_about_a_character_goes_where_the_character_is(film):
    pd = film("- Wardrobe: The Pilot wears a green scarf.", "Eve never wears red")
    assert wr.for_picture(pd, 12, names=["Eve"]) == {"say": "The Pilot wears a green scarf", "avoid": "Eve wears red"}
    assert wr.for_picture(pd, 18, names=["Eve", "TOMMY"], place="INT. KITCHEN - DAY")["say"] == "The Pilot wears a green scarf"
    for step, names in ((12, ["TOMMY"]), (18, ["TOMMY"]), (13, []), (10, ["Red Kite"])):
        assert wr.for_picture(pd, step, names=names, place="Kitchen") == {"say": "", "avoid": ""}


def test_captain_tommy_is_not_tommy(film):
    pd = film("Captain Tommy has a beard")
    assert wr.for_picture(pd, 12, names=["CAPTAIN TOMMY"])["say"] == "Captain Tommy has a beard"
    assert wr.for_picture(pd, 12, names=["TOMMY"])["say"] == ""


def test_places_props_and_the_whole_world(film):
    pd = film("The kitchen has blue tiles", "The Red Kite is made of paper", "It is 1938. No cars or phones.")
    assert wr.for_picture(pd, 13, place="KITCHEN") == {"say": "The kitchen has blue tiles. It is 1938", "avoid": "cars or phones"}
    assert wr.for_picture(pd, 13, place="Bridge")["say"] == "It is 1938"
    assert wr.for_picture(pd, 10, names=["Red Kite"]) == {"say": "The Red Kite is made of paper", "avoid": ""}
    assert "paper" in wr.for_picture(pd, 18, names=["TOMMY"], place="EXT. BRIDGE", text="Tommy holds the red kite")["say"]
    assert "paper" not in wr.for_picture(pd, 18, names=["TOMMY"], place="EXT. BRIDGE", text="Tommy waves")["say"]


def test_a_rule_about_the_cuts_is_for_the_writers_and_the_page_says_so(film):
    pd = film("- Props: Track handheld items and vehicles across consecutive cuts.", "Eve never wears red")
    assert wr.for_picture(pd, 18, names=["Eve"], text="x")["say"] == ""
    use = wr.report(pd)
    assert use[0]["used"].startswith("read by the writers") and "Step 12 pictures of Eve" in use[1]["used"] and use[1]["how"]


def test_the_rules_are_in_the_real_keyframe_and_set_prompts(film, monkeypatch, tmp_path):
    from studio_app import routes_post as rp
    from studio_app.api import Request
    monkeypatch.setattr(continuity_book, "load", continuity_book.load.__wrapped__ if hasattr(continuity_book.load, "__wrapped__") else lambda pd: BOOK)
    pd = film("The kitchen has blue tiles", "No cars or phones")
    sent = []

    def draw(prompt, out, **kw):
        sent.append((prompt, kw.get("extra_negative") or ""))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"x" * 200)
        return "test"
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": pd)
    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", draw)
    monkeypatch.setattr(rp, "_cast_checked_picture", lambda *a, **k: {})
    (pd / "continuity.json").write_text(json.dumps(BOOK), encoding="utf-8")
    code = rp._v2_set_render(Request(body={"project": "demo", "name": "Kitchen", "view_id": "main", "description": "a small kitchen"}))
    assert code["status"] == "ok"
    assert "The kitchen has blue tiles" in sent[0][0] and "cars or phones" in sent[0][1]
