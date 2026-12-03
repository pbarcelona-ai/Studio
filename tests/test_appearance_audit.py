"""Tests for Step 10 simplified description sync, Step 11 automatic per-character appearance audit & Resolve Decisions, and 3-panel sheet deletion."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import character_tokens  # noqa: E402
from studio_app import early_prompt_audit, routes_get, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402


def test_book_simplified_description_flows_to_cast(tmp_path: Path, monkeypatch):
    slug = "demo_simplify_flow"
    pd = tmp_path / "projects" / "books" / slug
    pd.mkdir(parents=True)
    char_root = tmp_path / "projects" / "characters"
    monkeypatch.setattr(character_tokens, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(character_tokens, "CHARACTERS_ROOT", char_root)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": pd)

    long_old = "TOMMY, five, messy brown hair, solid brown t-shirt, blue jeans, white socks, sits cross-legged on the rug facing the TV."
    character_tokens.save_character({
        "name": "Tommy",
        "series": slug,
        "visual_token": long_old,
        "description": long_old,
        "clothing": "old shirt",
    })
    (pd / f"{slug}.json").write_text(
        json.dumps({"characters": [{"name": "Tommy", "token": long_old, "voice": "child", "personality": {}}]}),
        encoding="utf-8",
    )

    # User simplifies ONLY `description` in Step 10 Cast while leaving `visual_token` untouched in the form
    simplified = "5-year-old boy, messy brown hair, solid brown t-shirt, blue jeans, white socks."
    routes_post._ch_save({
        "character": {
            "name": "Tommy",
            "series": slug,
            "visual_token": long_old,
            "description": simplified,
        }
    })

    # Step 10 dossier updated BOTH description & visual_token and cleared stale clothing
    ch = character_tokens.load_character(slug, "Tommy")
    assert ch is not None
    assert ch["description"] == simplified
    assert ch["visual_token"] == simplified
    assert (ch.get("clothing") or "") == ""

    # Step 11 Turnarounds immediately receives ONLY the simplified description
    turns = routes_get._v2_turnarounds(Request(query={"project": [slug]}))
    tommy_card = next(c for c in turns["characters"] if c["name"].lower() == "tommy")
    assert tommy_card["desc"] == simplified.rstrip(".")


def test_turnarounds_automatic_per_character_audit_and_one_by_one_resolve(tmp_path: Path, monkeypatch):
    slug = "demo_step10_audit"
    pd = tmp_path / "projects" / "books" / slug
    (pd / "screenplay").mkdir(parents=True)
    char_root = tmp_path / "projects" / "characters"
    monkeypatch.setattr(character_tokens, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(character_tokens, "CHARACTERS_ROOT", char_root)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": pd)

    # Step 06 Screenplay
    (pd / "screenplay" / "scene-S001.json").write_text(
        json.dumps({
            "scene": "S001",
            "heading": "INT. BRIDGE - DAY",
            "elements": [
                {"type": "action", "text": 'TOMMY wears a solid maroon shirt with a gold "C", solid black trousers, solid black boots.'},
                {"type": "action", "text": "JUDAH is a black dog wearing a solid red collar and a solid blue vest with a silver badge."},
                {"type": "action", "text": "KIBBLE is a soldier action figure in solid green fatigues and solid black boots."},
            ],
            "edited": True,
        }),
        encoding="utf-8",
    )

    # Step 08 Continuity Book: Tommy has OLD gold tunic, Judah has no collar, Kibble matches!
    (pd / f"{slug}.json").write_text(
        json.dumps({
            "characters": [
                {"name": "Tommy", "token": "5-year-old boy in solid gold tunic, solid black trousers, black boots.", "voice": "child", "personality": {}},
                {"name": "Judah", "token": "Big black Labrador dog in solid blue vest, no collar.", "voice": "male", "personality": {}},
                {"name": "Kibble", "token": "Soldier action figure in solid green fatigues and solid black boots.", "voice": "male", "personality": {}},
            ],
            "locations": [],
            "props": [],
        }),
        encoding="utf-8",
    )

    # Step 10 Cast: user simplified Tommy & Judah; Kibble matches Step 08 & Step 06
    tommy_s08 = "5-year-old boy, messy brown hair, solid maroon shirt with gold C, black trousers, black boots."
    judah_s08 = "Big black dog, shiny coat, solid red collar, solid blue vest with silver badge."
    kibble_s08 = "Soldier action figure in solid green fatigues and solid black boots."
    for nm, desc in (("Tommy", tommy_s08), ("Judah", judah_s08), ("Kibble", kibble_s08)):
        character_tokens.save_character({"name": nm, "series": slug, "visual_token": desc, "description": desc})

    # 1. Run Step 11 automatic cross-step appearance audit
    rep = early_prompt_audit.audit_step(pd, slug, 11, use_llm=False, auto_apply=False, record_bidirectional=False)
    assert rep["ok"] is True
    assert rep["checked_characters"] == 3
    # Tommy and Judah have discrepancies (one item per character); Kibble matches and is NOT flagged
    flagged_targets = [it["target"] for it in rep["issues"]]
    assert "character:Tommy" in flagged_targets
    assert "character:Judah" in flagged_targets
    assert "character:Kibble" not in flagged_targets
    assert rep["ambiguous_count"] == 2
    for it in rep["issues"]:
        assert it["needs_user_decision"] is True
        assert len(it["options"]) >= 2
        assert "Step 10 (Cast" in it["current_text"] and "Step 08 (Continuity Book)" in it["current_text"]

    # 2. Resolve Tommy first (one character at a time) choosing Step 08's simplified appearance
    r_tommy = early_prompt_audit.resolve_audit_decision(
        pd,
        slug,
        step_num=11,
        target="character:Tommy",
        replacement_text=tommy_s08,
        option_label="Use Step 10 (Cast) Appearance",
        record_bidirectional=False,
    )
    assert r_tommy["ok"] is True
    assert r_tommy["report"]["ambiguous_count"] == 1  # Judah still pending!

    # Step 08 Continuity Book & Step 10 dossier now both match Tommy's chosen simplified appearance
    cb_after_tommy = json.loads((pd / f"{slug}.json").read_text(encoding="utf-8"))
    tommy_cb = next(c for c in cb_after_tommy["characters"] if c["name"] == "Tommy")
    assert tommy_cb["token"] == tommy_s08

    # 3. Resolve Judah next
    r_judah = early_prompt_audit.resolve_audit_decision(
        pd,
        slug,
        step_num=11,
        target="character:Judah",
        replacement_text=judah_s08,
        option_label="Use Step 10 (Cast) Appearance",
        record_bidirectional=False,
    )
    assert r_judah["ok"] is True
    assert r_judah["report"]["ambiguous_count"] == 0

    # 4. Re-running Step 11 audit now finds 0 pending discrepancies!
    rep2 = early_prompt_audit.audit_step(pd, slug, 11, use_llm=False, auto_apply=False, record_bidirectional=False)
    assert rep2["ambiguous_count"] == 0


def test_turnarounds_delete_3panel_sheet(tmp_path: Path, monkeypatch):
    slug = "demo_del_sheet"
    pd = tmp_path / "books" / slug
    t_dir = pd / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    sheet_png = t_dir / "tommy_sheet.png"
    sheet_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 200)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)

    res = routes_post._v2_turnaround_delete(
        Request(body={"project": slug, "character": "Tommy", "outfit_id": "default", "view": "sheet"})
    )
    assert res["status"] == "ok" and res["removed"] == 1
    assert not sheet_png.exists()
