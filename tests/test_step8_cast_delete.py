"""Tests for Step 08 Cast character deletion across dossiers, continuity book, coverage, locks, and turnarounds."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from studio_app import routes_get, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402


def test_v2_cast_delete_removes_character_everywhere_and_hides_from_cast_and_turnarounds(tmp_path: Path, monkeypatch):
    slug = "demo_cast_del"
    pd = tmp_path / "books" / slug
    (pd / "readin").mkdir(parents=True)
    (pd / "screenplay").mkdir(parents=True)

    # Seed Step 07 continuity book, Step 03 coverage, cast_lock, wardrobe_states, and screenplay speaker
    (pd / f"{slug}.json").write_text(
        json.dumps({
            "characters": [
                {"name": "Tommy", "token": "5yo boy", "voice": "child", "personality": {}},
                {"name": "Ghost Extra", "token": "background extra", "voice": "male", "personality": {}},
            ],
            "locations": [],
            "props": [],
        }),
        encoding="utf-8",
    )
    (pd / "readin" / "coverage.json").write_text(
        json.dumps({"characters": [{"name": "Tommy"}, {"name": "Ghost Extra"}]}),
        encoding="utf-8",
    )
    (pd / "cast_lock.json").write_text(
        json.dumps({"scenes": {"S001": {"characters": {"Ghost Extra": {"token": "extra"}, "Tommy": {"token": "boy"}}}}}),
        encoding="utf-8",
    )
    (pd / "wardrobe_states.json").write_text(
        json.dumps({"Ghost Extra": [{"scenes": "S001", "wardrobe": "hat"}], "Tommy": []}),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-S001.json").write_text(
        json.dumps({
            "heading": "INT. ROOM - DAY",
            "elements": [
                {"type": "dialogue", "character": "Ghost Extra", "text": "Hello!"},
                {"type": "dialogue", "character": "Tommy", "text": "Hi!"},
            ],
        }),
        encoding="utf-8",
    )

    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_post.character_tokens, "delete_character", lambda s, n: True)
    monkeypatch.setattr(routes_get.character_tokens, "list_series", lambda: [slug])
    monkeypatch.setattr(routes_get.character_tokens, "list_characters", lambda s: ["Tommy"])

    res = routes_post._v2_cast_delete(Request(body={"project": slug, "name": "Ghost Extra"}))
    assert res["deleted"] is True
    assert set(res["removed_from"]) >= {"dossier", "continuity_book", "coverage", "cast_lock", "wardrobe_states", "cast_removed"}

    # Continuity book, coverage, cast_lock, and wardrobe_states no longer contain Ghost Extra
    cb = json.loads((pd / f"{slug}.json").read_text(encoding="utf-8"))
    assert [c["name"] for c in cb["characters"]] == ["Tommy"]
    cov = json.loads((pd / "readin" / "coverage.json").read_text(encoding="utf-8"))
    assert [c["name"] for c in cov["characters"]] == ["Tommy"]
    cl = json.loads((pd / "cast_lock.json").read_text(encoding="utf-8"))
    assert list(cl["scenes"]["S001"]["characters"].keys()) == ["Tommy"]
    ws = json.loads((pd / "wardrobe_states.json").read_text(encoding="utf-8"))
    assert "Ghost Extra" not in ws

    # GET /api/characters?action=list exposes removed exclusion list
    listed = routes_get._ch_list(Request(query={"action": ["list"], "series": [slug]}))
    assert "ghost extra" in listed["removed"]

    # Step 10 turnarounds also excludes the removed character even though they appear in screenplay dialogue
    turns = routes_get._v2_turnarounds(Request(query={"project": [slug]}))
    names = [c["name"].lower() for c in turns["characters"]]
    assert "tommy" in names and "ghost extra" not in names

    # Re-creating the character clears them from cast_removed.json
    monkeypatch.setattr(
        routes_post.character_tokens,
        "create_character_from_description",
        lambda s, n, d, t: {"series": s, "name": n, "description": d, "visual_token": t},
    )
    monkeypatch.setattr(routes_post.character_tokens, "save_character", lambda ch: pd / "char.json")
    routes_post._ch_create({"series": slug, "name": "Ghost Extra", "description": "Back again"})
    listed2 = routes_get._ch_list(Request(query={"action": ["list"], "series": [slug]}))
    assert "ghost extra" not in listed2["removed"]
