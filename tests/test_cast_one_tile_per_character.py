"""One Step 10 tile and one Step 11 card per character: "Panther", "The Panther" and "PANTHER (ANTAGONIST)" are the same
character (character_identity.group_cast_names, POST /api/v2_cast_groups, GET /api/v2_turnarounds), while distinct
characters, possessives and manual "keep apart" links stay separate."""
from __future__ import annotations

import step_layout
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import character_identity  # noqa: E402
from studio_app import routes_get, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402


def test_spellings_of_one_character_are_one_group():
    groups = character_identity.group_cast_names(["PANTHER", "The Panther", "Panther (Antagonist)", "Tommy", "TOMMY",
                                                  "Tommy's Mom", "Mr. Smith", "Mrs. Smith"])
    by_key = {g["key"]: g for g in groups}
    assert list(by_key) == ["panther", "tommy", "tommy_s_mom", "mr_smith", "mrs_smith"]
    assert by_key["panther"]["name"] == "Panther"                       # shown in normal case, not the screenplay's capitals
    assert by_key["panther"]["aliases"] == ["The Panther", "Panther (Antagonist)"]
    assert by_key["tommy"] == {"key": "tommy", "name": "Tommy", "aliases": []}     # a case repeat is no alias


def test_saved_dossier_keeps_its_name_and_manual_link_keeps_apart():
    g = character_identity.group_cast_names(["Panther", "The Panther"], saved={"the panther"})
    assert g == [{"key": "panther", "name": "The Panther", "aliases": ["Panther"]}]
    apart = character_identity.group_cast_names(["Panther", "Black Panther"], overrides={"black panther": "__self__"})
    assert [x["name"] for x in apart] == ["Panther", "Black Panther"]
    assert character_identity.group_cast_names(["", "  "]) == []


def _book(tmp_path: Path, monkeypatch) -> Path:
    pd = step_layout.project_path(tmp_path / "books" / "jungle")
    (pd / "readin").mkdir(parents=True)
    (pd / "screenplay").mkdir()
    (pd / "jungle.json").write_text(json.dumps({"characters": [{"name": "The Panther", "token": "sleek black panther"},
                                                                  {"name": "Mowgli", "token": "small boy"}]}), encoding="utf-8")
    (pd / "readin" / "coverage.json").write_text(json.dumps({"characters": [{"name": "Panther (Antagonist)", "role": "villain"}]}),
                                                 encoding="utf-8")
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps({"elements": [
        {"type": "dialogue", "character": "PANTHER", "text": "Run."}, {"type": "dialogue", "character": "MOWGLI", "text": "No."}]}),
        encoding="utf-8")
    (pd / "wardrobe_states.json").write_text(json.dumps({"The Panther": [{"scenes": "S001", "wardrobe": "wet fur"}]}), encoding="utf-8")
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_get.character_tokens, "list_characters", lambda s: [])
    return pd


def test_cast_groups_route(tmp_path, monkeypatch):
    pd = _book(tmp_path, monkeypatch)
    res = routes_post._v2_cast_groups(Request(body={"project": "jungle", "saved": [],
                                                    "names": ["The Panther", "Mowgli", "Panther (Antagonist)", "PANTHER", "MOWGLI"]}))
    assert [(g["name"], g["aliases"]) for g in res["groups"]] == [("PANTHER".title(), ["The Panther", "Panther (Antagonist)"]),
                                                                    ("Mowgli", [])]
    # the tile's ✂ button: a name kept independent gets its own tile
    character_identity.save_identity_override(pd, "Panther (Antagonist)", "__self__")
    res = routes_post._v2_cast_groups(Request(body={"project": "jungle", "names": ["The Panther", "Panther (Antagonist)", "PANTHER"]}))
    assert [(g["name"], g["aliases"]) for g in res["groups"]] == [("Panther", ["The Panther"]), ("Panther (Antagonist)", [])]
    (pd / "character_identity.json").unlink()
    # removed under one spelling: the whole character is gone, whatever spelling another source uses
    (pd / "cast_removed.json").write_text(json.dumps({"removed": ["the panther"]}), encoding="utf-8")
    res = routes_post._v2_cast_groups(Request(body={"project": "jungle", "names": ["PANTHER", "Mowgli"]}))
    assert [g["name"] for g in res["groups"]] == ["Mowgli"]
    for bad in ({"project": "../x", "names": []}, {"project": "jungle", "names": "Panther"}, {"project": "jungle", "names": ["a"] * 2001}):
        with pytest.raises(PlanError):
            routes_post._v2_cast_groups(Request(body=bad))


def test_turnarounds_list_one_card_per_character(tmp_path, monkeypatch):
    _book(tmp_path, monkeypatch)
    turns = routes_get._v2_turnarounds(Request(query={"project": ["jungle"]}))
    cards = {c["name"]: c for c in turns["characters"]}
    assert sorted(cards) == ["Mowgli", "Panther"]
    assert cards["Panther"]["aliases"] == ["The Panther", "Panther (Antagonist)"]
    assert cards["Panther"]["desc"] == "sleek black panther"                       # the book's description, from an alias
    assert cards["Panther"]["outfits"][-1]["wardrobe"] == "wet fur"                # wardrobe states saved under an alias


def test_bringing_back_clears_every_removed_spelling(tmp_path, monkeypatch):
    pd = _book(tmp_path, monkeypatch)
    (pd / "cast_removed.json").write_text(json.dumps({"removed": ["the panther", "panther (antagonist)", "mowgli"]}), encoding="utf-8")
    routes_post._cast_removed_update("jungle", "Panther", add=False)
    assert json.loads((pd / "cast_removed.json").read_text(encoding="utf-8"))["removed"] == ["mowgli"]


def test_page_merges_tiles_and_deletes_every_spelling():
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    cast = js[js.index("async function loadV2Cast()"):]
    assert 'rawCallApi("/api/v2_cast_groups"' in cast[:cast.index("// 5. Load per-character")]
    assert 'for (const nm of [c.name, ...(c.aliases || [])]) await callApi("/api/v2_cast_delete"' in cast
    assert '"Also called: " + c.aliases.join(", ")' in cast
    assert 'callApi("/api/v2_character_identity_link", { project: slug, character: al, target_base: "__self__" })' in cast


def test_turnarounds_take_the_cast_from_continuity_not_the_book(tmp_path, monkeypatch):
    pd = _book(tmp_path, monkeypatch)
    (pd / "readin" / "coverage.json").write_text(json.dumps({"characters": [
        {"name": "Panther (Antagonist)", "role": "villain"}, {"name": "Old Narrator", "role": "only in the book"}]}), encoding="utf-8")
    names = sorted(c["name"] for c in routes_get._v2_turnarounds(Request(query={"project": ["jungle"]}))["characters"])
    assert names == ["Mowgli", "Panther"]                    # the book-only narrator is not cast; the Panther spelling still joins
    (pd / "jungle.json").unlink()                            # no Step 08 cast yet: the read-in still offers its characters
    names = sorted(c["name"] for c in routes_get._v2_turnarounds(Request(query={"project": ["jungle"]}))["characters"])
    assert "Old Narrator" in names
