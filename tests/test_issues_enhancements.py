"""Regression tests for the fixes and enhancements in issues_enhancements.md (items 2-17)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import bookkit
import character_identity as ci
from studio_app import early_prompt_audit as epa
from studio_app import props_backdrops as pb
from studio_app import routes_get as rg
from studio_app import routes_post as rp
from studio_app.common import PlanError


# --- item 2: negated terms are removed from the positive motion prompt -------------------------------------------
def test_negated_terms_leave_the_positive_prompt():
    txt, removed = rp._strip_negated_terms("An angelic woman with white wings and feathered cape walks.",
                                           "wings, feathers, angels, birds")
    assert "wing" not in txt and "feather" not in txt and "angel" not in txt
    assert txt.startswith("A woman")
    assert set(removed) >= {"wings", "feathers", "angels"}


def test_no_negative_prompt_changes_nothing():
    assert rp._strip_negated_terms("A train stops.", "") == ("A train stops.", [])


# --- item 4: aliases link a first or last name to the one full name ----------------------------------------------
def test_auto_alias_links_unique_names_only():
    links = ci.auto_alias_links(["Arthur Penn", "Clara Penn", "Tom"])
    assert links.get("arthur") == "Arthur Penn" and links.get("clara") == "Clara Penn"
    assert "penn" not in links                       # a shared surname names nobody in particular


# --- item 5: hero props come from action lines -------------------------------------------------------------------
def test_extract_hero_props_finds_the_pocket_watch():
    props = dict(pb.extract_hero_props([("S001", "Arthur winds the pocket watch."), ("S002", "He drops the watch.")]))
    assert "Pocket Watch" in props
    assert set(props["Pocket Watch"]) == {"S001", "S002"}


# --- item 9: a rewrite that adds clothes is not auto-applied -------------------------------------------------------
def test_added_garments():
    assert epa._added_garments("Arthur in a grey coat", "Arthur in a grey coat, black stockings")
    assert not epa._added_garments("Arthur in a grey coat", "Arthur wearing a gray coat")


# --- item 7: two-shot crops ------------------------------------------------------------------------------------
@pytest.mark.parametrize("side", ["left", "center", "right"])
def test_lipsync_crop_rect_stays_in_frame_and_even(side):
    x, y, w, h = rp._lipsync_crop_rect(1280, 720, side, None)
    assert x >= 0 and x + w <= 1280 and (x, w) == (x // 2 * 2, w // 2 * 2) and (y, h) == (0, 720)


def test_lipsync_crop_rect_box():
    x, y, w, h = rp._lipsync_crop_rect(1280, 720, "", [0.5, 0.1, 0.3, 0.5])
    assert (x, y) == (640, 72) and w % 2 == 0 and h % 2 == 0 and x + w <= 1280 and y + h <= 720


# --- item 12: temp upload names are never shown as the title ------------------------------------------------------
@pytest.mark.parametrize("raw,want", [("Tmpn7Cwqify", ""), ("tmpn7cwqify.txt", ""), ("The Last Train.pdf", "The Last Train"),
                                      ("The Last Train", "The Last Train")])
def test_clean_display_title(raw, want):
    assert rg._clean_display_title(raw) == want


# --- item 14: the locked prop rides in the Step 19 motion prompt --------------------------------------------------
def test_hero_prop_motion_clause(tmp_path: Path):
    (tmp_path / "props_backdrops.json").write_text(json.dumps({"items": [
        {"name": "Pocket Watch", "kind": "prop", "prompt": "Hero story prop: Pocket Watch, ornate brass case"},
        {"name": "Saturn", "kind": "backdrop", "prompt": "ringed planet"}]}), encoding="utf-8")
    clause, names = rp._hero_prop_motion_clause(tmp_path, "Arthur holds up the watch")
    assert names == ["Pocket Watch"] and "ornate brass case" in clause
    assert rp._hero_prop_motion_clause(tmp_path, "Saturn rises") == ("", [])   # backdrops are not props


# --- item 15: a framing cut never chains ---------------------------------------------------------------------------
def test_framing_tier():
    assert bookkit.framing_tier({"type": "MLS"}) == 1
    assert bookkit.framing_tier({"prompt": "ECU: an eye"}) == 3
    assert bookkit.framing_tier({"prompt": "a quiet room"}) is None


def test_apply_film_format_does_not_chain_across_a_framing_cut(tmp_path: Path):
    rows = [{"shot": "1", "prompt": "WS: the station", "continues": ""},
            {"shot": "2", "prompt": "WS: the train pulls in", "continues": "1"},
            {"shot": "3", "prompt": "CU: Arthur's face", "continues": "1"}]
    with open(tmp_path / "all_shots.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    bookkit.apply_film_format(tmp_path, chain=True)
    with open(tmp_path / "all_shots.csv", newline="", encoding="utf-8") as f:
        got = [r["chain"] for r in csv.DictReader(f)]
    assert got == ["", "1", ""]


# --- item 17: scene ranges for the batch queue ---------------------------------------------------------------------
def test_parse_scene_range():
    assert rp.parse_scene_range("3-5") == {3, 4, 5}
    assert rp.parse_scene_range("S001,S004-S005") == {1, 4, 5}
    assert rp.parse_scene_range("") is None
    with pytest.raises(PlanError):
        rp.parse_scene_range("5-3")


# --- Step 18 "Save All Prompts": a box that holds the saved text keeps its status ------------------------------------
def test_save_all_keeps_built_prompts_unmarked_and_edits_yours(tmp_path: Path, monkeypatch):
    from studio_app import keyframe_context, keyframe_store
    from studio_app.api import Request

    pd = tmp_path / "demo"
    pd.mkdir()
    monkeypatch.setattr(rp, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(keyframe_context, "load_keyframe_project_context", lambda slug, p: {})
    monkeypatch.setattr(keyframe_context, "default_prompt_for", lambda slug, p, sid, ctx=None: f"built {sid}")
    meta = {"prompts": {"S001-01": "built S001-01", "S001-02": "an older built prompt", "S002-01": "my words"},
            "user_edited": ["S002-01"]}
    keyframe_store.save(pd, meta, list(meta["prompts"]))

    out = rp._v2_keyframe_prompts_save(Request(body={"project": "demo", "prompts": {
        "S001-01": "built S001-01", "S001-02": "an older built prompt", "S002-01": "my words", "S002-02": "new edit"}}))
    assert out["saved"] == 1 and out["unchanged"] == 3
    after = keyframe_store.load(pd)
    assert set(after["user_edited"]) == {"S002-01", "S002-02"}    # the untouched outdated prompt is not made yours
    assert after["prompts"]["S002-02"] == "new edit" and after["prompts"]["S002-01"] == "my words"


def test_saved_edits_survive_an_automatic_rebuild(tmp_path: Path):
    from studio_app import keyframe_store
    meta = {"prompts": {"S001-01": "mine"}, "user_edited": ["S001-01"], "locked": ["S001-02"]}
    assert keyframe_store.kept(meta) == {"S001-01", "S001-02"}      # every automatic rebuild skips these


# --- Step 01: the drop zone says "press Import", so there is an Import button and it (not the file pick) runs the import --
def test_step1_has_an_import_button_that_runs_the_upload():
    web = Path(__file__).resolve().parents[1] / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    step1 = html[html.index('id="panel-step-1"'):html.index("<!-- STEP 02")]
    assert 'id="bStep1Import"' in step1 and 'id="file"' in step1
    assert step1.index('id="file"') < step1.index('id="bStep1Import"')
    js = (web / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    click = js[js.index('btnImport.addEventListener("click"'):]
    assert "/api/upload" in click[:3000] and "/api/v2_ingest_book" in click[:3000]
    change = js[js.index('fileInput.addEventListener("change"'):js.index('btnImport.addEventListener("click"')]
    assert "/api/upload" not in change                       # choosing a file only gets it ready
