"""Prompt writing in the llama.cpp chat (Steps 13 and 18): the brief, reading a pasted reply back, and the routes.
No KoboldCpp is started."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import shot_list  # noqa: E402
from local_runners import koboldcpp  # noqa: E402
from studio_app import mcp_routes, prompt_chat  # noqa: E402
from studio_app.api import HttpError, Request  # noqa: E402

STYLE = "bold comic-book ink print, halftone dots"


def _shot(n, action):
    return {"n": n, "type": "WS", "lens_mm": 24, "height": "eye", "angle": "straight", "movement": "static",
            "composition": "Wide field, stone at right.", "lighting": "Golden low sun.", "blocking": "", "action": action,
            "expression": "", "dialogue": "", "sound": "", "seconds": 3.0, "transition": "cut", "priority": 1,
            "characters": ["RED FOX"], "props": ["the stone"], "source": "ai"}


@pytest.fixture()
def film(tmp_path, monkeypatch):
    pd = tmp_path / "film"
    (pd / "shots").mkdir(parents=True)
    shot_list.save(pd, {"scenes": [
        {"id": "S001", "heading": "EXT. FIELD - DAY", "shots": [_shot(1, "The fox trots in."), _shot(2, "The fox sniffs the stone.")]},
        {"id": "S002", "heading": "EXT. FIELD - DUSK", "shots": [_shot(1, "The panther waits.")]},
    ]})
    (pd / "keyframes_v2.json").write_text(json.dumps({"prompts": {"S001-01": "old prompt"}, "locked": ["S002-01"]}), encoding="utf-8")
    (pd / "project_rules.json").write_text(json.dumps({"body": "- No people anywhere.", "rev": 1}), encoding="utf-8")
    monkeypatch.setattr(prompt_chat, "_context", lambda slug, d: {
        "style_prefix": STYLE, "style_negatives": "3D CGI, text",
        "cast_profiles": {"red fox": {"name": "RED FOX", "token": "small red fox, white-tipped tail"}},
        "locations": {"field": {"name": "the open field", "token": "golden grass meadow"}},
        "props_map": {"stone": {"name": "the stone", "token": "flat gray stone"}}})
    return pd


def test_brief_has_everything_the_writer_knows(film):
    b = prompt_chat.brief("film", film, 18, "Fox Film")
    for part in ('"Fox Film"', STYLE, "Never show: 3D CGI, text", "- No people anywhere.", "- RED FOX: small red fox",
                 "- the open field: golden grass meadow", "- the stone: flat gray stone", "SHOTS (3 in 2 scenes)",
                 "S001: EXT. FIELD - DAY", "[S001-02] WS 24mm eye static, 3.0s | RED FOX | the stone | The fox sniffs the stone.",
                 "[S001-01] the prompt", "number of shots and scenes"):
        assert part in b, part
    b13 = prompt_chat.brief("film", film, 13)
    assert "[S001-01] Composition: ... | Lighting: ... | Action: ..." in b13 and "[S001-01] the prompt" not in b13
    with pytest.raises(ValueError, match="Step 13 or Step 18"):
        prompt_chat.brief("film", film, 6)


def test_brief_needs_a_shot_list(tmp_path):
    with pytest.raises(ValueError, match="no shot list"):
        prompt_chat.brief("x", tmp_path, 18)


def test_reply_lines_are_read_loosely_and_remarks_ignored():
    reply = ("Sure! Here are the prompts:\n"
             "[S001-01] A fox in golden grass.\n"
             "- **[S001-02]** The fox sniffs the stone.\n"
             "S002-01: The panther waits in shadow.\n"
             "[S001-01] A better fox prompt.\n"           # a later line for the same shot wins
             "[S001-03]\n"                                # no text: ignored
             "Let me know if you want changes.")
    assert prompt_chat.parse_reply(reply, 18) == [("S001-01", "A better fox prompt."), ("S001-02", "The fox sniffs the stone."),
                                                  ("S002-01", "The panther waits in shadow.")]
    fields = prompt_chat.parse_reply("[S001-01] Composition: Tight on the fox | **Lighting:** Cold blue | Mood: grim\n", 13)
    assert fields == [("S001-01", {"composition": "Tight on the fox", "lighting": "Cold blue"})]   # unknown labels are dropped
    assert prompt_chat.parse_reply("[S001-01] no labels here", 13) == []
    assert prompt_chat.parse_reply("[S1000-100] Scene 1000, shot 100.", 18) == [("S1000-100", "Scene 1000, shot 100.")]


def test_keyframes_reply_becomes_keyframe_prompts(film):
    reply = "[S001-01] A fox in golden grass.\n[S001-02] " + STYLE + ", fox at the stone.\n[S002-01] Panther.\n[S009-09] Nope."
    before = (film / "keyframes_v2.json").read_text(encoding="utf-8")
    dry = prompt_chat.apply("film", film, 18, reply, dry_run=True)
    assert (film / "keyframes_v2.json").read_text(encoding="utf-8") == before            # Check writes nothing
    assert [a["id"] for a in dry["applied"]] == ["S001-01", "S001-02"] and dry["applied"][0]["before"] == "old prompt"
    assert {s["id"]: s["why"] for s in dry["skipped"]} == {"S002-01": "keyframe is locked", "S009-09": "no such shot in the shot list"}
    prompt_chat.apply("film", film, 18, reply)
    meta = json.loads((film / "keyframes_v2.json").read_text(encoding="utf-8"))
    assert meta["prompts"]["S001-01"] == f"{STYLE}, A fox in golden grass."               # style words put in front
    assert meta["prompts"]["S001-02"] == f"{STYLE}, fox at the stone."                    # not doubled
    assert "S002-01" not in meta["prompts"] and meta["locked"] == ["S002-01"]
    assert meta["user_edited"] == ["S001-01", "S001-02"]                                  # automatic syncs keep them


def test_shots_reply_changes_only_the_given_fields(film, monkeypatch):
    reply = "[S001-02] Lighting: Cold blue dusk | Action: The fox freezes at the stone.\n[S002-01] Composition: Tight on the eyes"
    dry = prompt_chat.apply("film", film, 13, reply, dry_run=True)
    assert dry["applied"][0] == {"id": "S001-02", "before": {"lighting": "Golden low sun.", "action": "The fox sniffs the stone."},
                                 "after": {"lighting": "Cold blue dusk", "action": "The fox freezes at the stone."}}
    assert shot_list.load(film)["scenes"][0]["shots"][1]["lighting"] == "Golden low sun."
    import continuity_sync
    synced = []
    monkeypatch.setattr(continuity_sync, "sync_shot_edit", lambda pd, slug, **kw: synced.append((slug, kw["scene_id"], kw["shot_n"], sorted(kw["fields"]))))
    res = prompt_chat.apply("film", film, 13, reply)
    assert [a["id"] for a in res["applied"]] == ["S001-02", "S002-01"] and res["skipped"] == []
    assert synced == [("film", "S001", 2, ["action", "lighting"]), ("film", "S002", 1, ["composition"])]   # Step 18 follows
    shots = shot_list.load(film)["scenes"]
    assert shots[0]["shots"][1]["lighting"] == "Cold blue dusk" and shots[0]["shots"][1]["action"] == "The fox freezes at the stone."
    assert shots[0]["shots"][1]["composition"] == "Wide field, stone at right."            # not given: kept
    assert shots[1]["shots"][0]["composition"] == "Tight on the eyes"
    with pytest.raises(ValueError, match="no shot lines"):
        prompt_chat.apply("film", film, 13, "Nothing useful here.")

    def broken(pd, slug, **kw):
        raise OSError("disk full")
    monkeypatch.setattr(continuity_sync, "sync_shot_edit", broken)                  # a failed sync does not stop the batch
    res = prompt_chat.apply("film", film, 13, "[S001-01] Lighting: Noon\n[S001-02] Lighting: Night")
    assert [a["id"] for a in res["applied"]] == ["S001-01", "S001-02"] and "disk full" in res["applied"][0]["note"]
    assert shot_list.load(film)["scenes"][0]["shots"][1]["lighting"] == "Night"


def test_apply_route(film, monkeypatch):
    import layout
    monkeypatch.setattr(layout, "find_dir", lambda slug: film)
    call = lambda body: mcp_routes.api_prompt_chat_apply(Request(body=body))
    res = call({"project": "film", "step": 18, "text": "[S001-01] New fox.", "dry_run": True})
    assert res["status"] == "ok" and res["dry_run"] is True and res["applied"][0]["id"] == "S001-01"
    for body, msg in (({"project": "../x", "step": 18, "text": "a"}, "bad project"), ({"project": "film", "step": "x", "text": "a"}, "step"),
                      ({"project": "film", "step": 18, "text": "  "}, "paste"), ({"project": "film", "step": 6, "text": "[S001-01] a"}, "Step 13"),
                      ({"project": "film", "step": 18, "text": "x" * (prompt_chat.REPLY_MAX + 1)}, "too long")):
        with pytest.raises(HttpError) as e:
            call(body)
        assert e.value.code == 400 and msg in str(e.value), body


def test_chat_button_on_steps_12_and_17_sends_the_brief(film, monkeypatch, tmp_path):
    import layout
    exe = tmp_path / "koboldcpp.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("KOBOLDCPP_BIN", str(exe))
    monkeypatch.setattr(layout, "find_dir", lambda slug: film)
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: None)
    monkeypatch.setattr(koboldcpp, "base_url", lambda: "http://127.0.0.1:9")
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/W")
    monkeypatch.setattr(koboldcpp, "open_chat", lambda d: pytest.fail("Steps 13 / 18 must not send the screenplay"))
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp_chat", "project": "film", "step": 18}))
    assert res["brief"] == 18 and res["how"] == "message" and res["file"] == "prompt_brief_step18.md"
    assert res["url"].startswith("http://127.0.0.1:9/lcpp/?q=I+am+making+the+film") and res["url"].endswith("#/")
    assert (film / "exports" / "prompt_brief_step18.md").read_text(encoding="utf-8").startswith("I am making the film")
    monkeypatch.setattr(koboldcpp, "LINK_MAX", 10)                                   # too long: an empty chat and the file
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp_chat", "project": "film", "step": "13"}))
    assert res["how"] == "attach" and res["url"] == "http://127.0.0.1:9/lcpp/?new_chat=true#/" and res["file"] == "prompt_brief_step13.md"
    shot_list.path(film).unlink()                                                     # no shot list: a clear 400
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp_chat", "project": "film", "step": 18}))
    assert e.value.code == 400 and "Step 13" in str(e.value)
