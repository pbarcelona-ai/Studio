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


def test_step10_turnarounds_sync_descriptions_clears_stale_dossier_text(tmp_path: Path, monkeypatch):
    import os
    import time

    import character_tokens

    slug = "demo_step10_sync"
    pd = tmp_path / "books" / slug
    pd.mkdir(parents=True)
    char_root = tmp_path / "characters"
    monkeypatch.setattr(character_tokens, "CHARACTERS_ROOT", char_root)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": pd)

    # Seed an older Step 08 dossier containing stale "gold shirt" in `description`
    ch_path = character_tokens.save_character({
        "name": "TOMMY",
        "series": slug,
        "visual_token": "old token",
        "description": "Five-year-old boy in gold shirt, black pants, boots.",
        "clothing": "gold shirt",
    })
    old_t = time.time() - 60
    os.utime(ch_path, (old_t, old_t))

    # Seed a newer Step 07 Continuity Book with the updated maroon Captain uniform
    cb_path = pd / f"{slug}.json"
    fresh_tok = 'Tommy, 5-year-old boy in solid brown t-shirt, jeans, white socks; as Captain wears solid maroon shirt with a gold "C", solid black trousers, solid black boots.'
    cb_path.write_text(
        json.dumps({"characters": [{"name": "Tommy", "token": fresh_tok, "voice": "child", "personality": {}}], "locations": [], "props": []}),
        encoding="utf-8",
    )

    res = routes_post._v2_turnarounds_sync_descriptions(Request(body={"project": slug}))
    assert res["status"] == "ok" and res["updated"] == 1

    # Step 08 dossier now has clean synchronized visual_token & description and no stale clothing
    updated_ch = character_tokens.load_character(slug, "Tommy")
    assert updated_ch is not None
    assert updated_ch["visual_token"] == fresh_tok
    assert updated_ch["description"] == fresh_tok
    assert updated_ch["clothing"] == ""

    # Step 10 turnarounds endpoint now returns ONLY the fresh maroon-uniform description (no stale "gold shirt")
    turns = routes_get._v2_turnarounds(Request(query={"project": [slug]}))
    tommy_card = next(c for c in turns["characters"] if c["name"].lower() == "tommy")
    assert "solid maroon shirt" in tommy_card["desc"]
    assert "gold shirt" not in tommy_card["desc"]


def test_step08_sync_from_book_overwrites_description_and_preserves_refs(tmp_path: Path, monkeypatch):
    import character_tokens

    slug = "demo_cast_sync"
    proj_root = tmp_path / "projects"
    book_dir = proj_root / "books" / slug
    book_dir.mkdir(parents=True)
    char_root = proj_root / "characters"
    monkeypatch.setattr(character_tokens, "PROJECTS", proj_root)
    monkeypatch.setattr(character_tokens, "CHARACTERS_ROOT", char_root)

    # Seed existing Step 08 dossier + role/costume variant dossiers with stale gold uniform
    character_tokens.save_character({
        "name": "Tommy",
        "series": slug,
        "visual_token": "old gold uniform",
        "description": "old gold shirt, black pants",
        "clothing": "old gold shirt",
        "archetype": "child_explorer",
        "reference_images": ["ref_tommy.png"],
    })
    character_tokens.save_character({
        "name": "CAPTAIN TOMMY",
        "series": slug,
        "visual_token": "CAPTAIN TOMMY, solid gold tunic, solid black trousers",
        "description": "solid gold tunic",
    })
    character_tokens.save_character({
        "name": "TOMMY (CAPTAIN)",
        "series": slug,
        "visual_token": "TOMMY, solid gold tunic",
        "description": "",
    })

    # Seed updated Step 07 Continuity Book with new maroon Captain uniform
    fresh_tok = 'Tommy, 5-year-old boy in solid brown t-shirt, blue jeans, white socks; as Captain wears solid maroon shirt with gold "C", solid black trousers, solid black boots.'
    (book_dir / f"{slug}.json").write_text(
        json.dumps({"characters": [{"name": "Tommy", "token": fresh_tok, "voice": "child", "personality": {}}]}),
        encoding="utf-8",
    )

    rep = character_tokens.sync_from_book(slug, slug, overwrite=True)
    assert rep["updated"] == 3 and rep["added"] == 0

    for nm in ("Tommy", "CAPTAIN TOMMY", "TOMMY (CAPTAIN)"):
        ch = character_tokens.load_character(slug, nm)
        assert ch is not None
        assert ch["visual_token"] == fresh_tok
        assert ch["description"] == fresh_tok
        assert (ch.get("clothing") or "") == ""
    tommy = character_tokens.load_character(slug, "Tommy")
    assert tommy is not None
    assert tommy["archetype"] == "child_explorer"
    assert tommy["reference_images"] == ["ref_tommy.png"]


