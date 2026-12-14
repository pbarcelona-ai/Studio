"""BiDir Helper off: the pipeline only moves forward, one approval at a time (studio_app/upstream_policy.py).

- A later step never rewrites an earlier one (continuity_sync.py, props_backdrops.py, set_vision_sync.py, ...).
- An edit changes only its own step; what it would change in later steps waits until that step's Approve & Next
  (POST /api/v2_step_approved, upstream_policy_routes.py).
- Approving a step leaves no earlier step flagged in the sync queue (pill 9 does not turn red when Step 13 is approved).
- An audit checks its own step against itself and earlier steps, never a later step (early_prompt_audit.py,
  shot_continuity_audit.py).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import character_tokens
import continuity_sync as cs
from studio_app import early_prompt_audit, props_backdrops, upstream_policy, upstream_policy_routes, workflow_sync
from studio_app import step_numbers as S

from test_continuity_sync import _seed_full_book

SLUG = "saturn_book"


class _Post:
    def __init__(self, body):
        self.body = body


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _approve(pd: Path, step: int, monkeypatch) -> dict:
    """Approve & Next on `step` with the helper off, as the page does."""
    monkeypatch.setattr(upstream_policy_routes, "pdir", lambda s, kind="book": pd)
    return upstream_policy_routes._v2_step_approved(_Post({"project": SLUG, "step": step}))


def _texts(paths):
    return {p: p.read_text(encoding="utf-8") for p in paths}


# ----- the rule --------------------------------------------------------------------------------------------------

def test_setting_and_rule():
    assert upstream_policy.enabled() is False                                  # off until it is turned on
    assert upstream_policy.step_number("cast") == 10 and upstream_policy.step_number("10") == 10
    assert upstream_policy.step_number(S.KEYFRAMES) == 18 and upstream_policy.step_number("nope") == 0
    assert upstream_policy.step_number(True) == 0 and upstream_policy.step_number(99) == 0
    rep: dict = {}
    assert upstream_policy.may_write("cast", S.CAST, rep)                       # its own step: at once
    assert upstream_policy.may_write("", S.COVERAGE, rep)                       # unknown source: as before
    assert not upstream_policy.may_write("cast", S.CONTINUITY, rep, "Tommy in the continuity book")
    assert rep["held_back"] == ["Step 08 (Continuity & World Rules) left as it was: Tommy in the continuity book — "
                                "Step 10 does not change earlier steps while the BiDir Helper is off"]
    assert not upstream_policy.may_write("cast", S.KEYFRAMES, rep, "Tommy in the keyframe prompts")   # later: waits
    assert rep["deferred"] == ["Step 18 (Storyboard Keyframes): Tommy in the keyframe prompts — waits until you approve Step 10"]
    with upstream_policy.approving(10):
        assert upstream_policy.may_write("cast", S.KEYFRAMES)                   # approved: forward goes ahead
        assert not upstream_policy.may_write("cast", S.CONTINUITY)              # ...but never backward
        assert not upstream_policy.may_write("shots", S.KEYFRAMES)              # Step 13 is not approved yet
        assert not upstream_policy.forward_waits()
    assert upstream_policy.forward_waits()
    upstream_policy.set_enabled(True)
    assert upstream_policy.enabled() and upstream_policy.may_write("cast", S.CONTINUITY)
    assert upstream_policy.may_write("cast", S.KEYFRAMES) and not upstream_policy.forward_waits()
    upstream_policy.set_enabled(False)
    assert not upstream_policy.enabled()
    upstream_policy.setting_file().write_text("{broken", encoding="utf-8")   # unreadable: off
    assert not upstream_policy.enabled()


# ----- edits change their own step; Approve & Next moves them forward ----------------------------------------------

def _tommy(tmp_path, monkeypatch):
    pd = _seed_full_book(tmp_path)
    monkeypatch.setattr(character_tokens, "CHARACTERS_ROOT", tmp_path / "projects" / "characters")
    character_tokens.save_character({"name": "Tommy", "series": SLUG, "visual_token": "5-year-old boy in brown t-shirt"})
    return pd


def _edit_tommy_in_cast(pd):
    character_tokens.save_character({"name": "Tommy", "series": SLUG,            # the Cast save writes its own dossier
                                     "visual_token": "5-year-old boy in striped red sweater"})
    return cs.sync_character_profile(pd, SLUG, name="Tommy", old_token="5-year-old boy in brown t-shirt",
                                     new_token="5-year-old boy in striped red sweater", source_step="cast")


def test_a_cast_edit_waits_for_approval_then_moves_forward_only(tmp_path, monkeypatch):
    pd = _tommy(tmp_path, monkeypatch)
    earlier = _texts([pd / "readin" / "coverage.json", *cs._continuity_paths(pd, SLUG)])
    later = _texts([pd / "shots" / "shotlist.json", pd / "keyframes_v2.json"])

    rep = _edit_tommy_in_cast(pd)
    assert _texts(earlier) == earlier and _texts(later) == later                 # nothing outside Step 10 changed
    assert any(h.startswith("Step 03 (Coverage & Logline) left as it was") for h in rep["held_back"])
    assert any(h.startswith("Step 08 (Continuity & World Rules) left as it was") for h in rep["held_back"])
    assert any(d.startswith("Step 13 (Shot List & Cinematography)") for d in rep["deferred"])
    assert any(d.startswith("Step 18 (Storyboard Keyframes)") for d in rep["deferred"])
    assert [e["source"] for e in upstream_policy.load_pending(pd)] == [S.CAST]
    assert not workflow_sync.load_queue(pd).get("items")                         # no pill flagged by the edit

    res = _approve(pd, S.CAST, monkeypatch)                                       # Approve & Next on Step 10
    assert res["applied"] == 1 and upstream_policy.load_pending(pd) == []
    assert any(u.startswith("Step 18 (Storyboard Keyframes") for u in res["updated_steps"])
    assert "striped red sweater" in _json(pd / "keyframes_v2.json")["prompts"]["S001-01"]
    assert "Locked close-up" in _json(pd / "keyframes_v2.json")["prompts"]["S005-02"]   # locked keyframe kept
    assert _texts(earlier) == earlier                                             # earlier steps still untouched
    steps = [it["step"] for it in res["queue"].get("items") or [] if it.get("status") != "done"]
    assert steps and all(s > S.CAST for s in steps)                               # only later steps are flagged


@pytest.mark.bidir_on
def test_with_the_helper_on_the_cast_edit_reaches_every_step_at_once(tmp_path, monkeypatch):
    pd = _tommy(tmp_path, monkeypatch)
    rep = _edit_tommy_in_cast(pd)
    assert "Step 03 (Coverage)" in rep["updated_steps"] and "Step 18 (Storyboard Keyframes)" in rep["updated_steps"]
    assert not rep.get("held_back") and not rep.get("deferred") and upstream_policy.load_pending(pd) == []
    cov = _json(pd / "readin" / "coverage.json")
    assert next(c for c in cov["characters"] if c["name"] == "Tommy")["description"] == "5-year-old boy in striped red sweater"


def test_a_screenplay_edit_waits_for_approval_and_never_touches_the_outline(tmp_path, monkeypatch):
    pd = _seed_full_book(tmp_path)
    outline = _texts([pd / "adaptation" / "adaptation.json"])
    rep = cs.sync_scene_edit(pd, SLUG, scene_id="S001", heading="INT. GARAGE - NIGHT",
                             elements=[{"type": "dialogue", "character": "Grandpa", "text": "Hi."}], source_step="screenplay")
    assert any("Step 05" in h for h in rep["held_back"])
    assert _json(pd / "shots" / "shotlist.json")["scenes"][0]["heading"] == "INT. KITCHEN - DAY"   # Step 13 waits
    assert not any(ln["character"] == "Grandpa" for ln in _json(pd / "dialogue_lines.json")["lines"])   # Step 16 waits
    _approve(pd, S.SCREENPLAY, monkeypatch)
    assert _json(pd / "shots" / "shotlist.json")["scenes"][0]["heading"] == "INT. GARAGE - NIGHT"
    assert any(ln["character"] == "Grandpa" for ln in _json(pd / "dialogue_lines.json")["lines"])
    assert _texts(outline) == outline


def test_a_shot_edit_reaches_its_keyframe_only_when_step_13_is_approved(tmp_path, monkeypatch):
    pd = _seed_full_book(tmp_path)
    before = _json(pd / "keyframes_v2.json")["prompts"]["S005-01"]
    sl = _json(pd / "shots" / "shotlist.json")
    sl["scenes"][1]["shots"][0]["composition"] = "Tommy kneels beside the glowing porthole"
    (pd / "shots" / "shotlist.json").write_text(json.dumps(sl), encoding="utf-8")
    rep = cs.sync_shot_edit(pd, SLUG, scene_id="S005", shot_n=1, fields={"composition": "x"})
    assert rep["deferred"] and _json(pd / "keyframes_v2.json")["prompts"]["S005-01"] == before
    _approve(pd, S.SHOTS, monkeypatch)
    assert _json(pd / "keyframes_v2.json")["prompts"]["S005-01"] != before


def test_a_set_and_a_prop_leave_the_continuity_book_alone(tmp_path, monkeypatch):
    pd = _seed_full_book(tmp_path)
    books = _texts(cs._continuity_paths(pd, SLUG))
    rep = cs.sync_location_change(pd, SLUG, name="Kitchen", old_desc="", new_desc="a red kitchen", source_step="locations")
    assert any("Step 08" in h for h in rep["held_back"])
    res = props_backdrops.sync_item_prompt_to_continuity_and_keyframes(pd, SLUG, "Red Kite", "a red diamond kite")
    assert res["continuity_updated"] is False and any("Step 08" in h for h in res["held_back"])
    _approve(pd, S.SETS, monkeypatch)                                             # approving never reaches back
    assert _texts(books) == books


def test_the_cascade_waits_for_approval_and_never_goes_back(tmp_path, monkeypatch):
    pd = tmp_path / "demo"
    pd.mkdir()
    calls = []
    from studio_app import keyframe_context
    monkeypatch.setattr(keyframe_context, "sync_unlocked_prompts", lambda *a, **k: calls.append(a) or {"updated": 3})
    res = workflow_sync.auto_cascade_sync(pd, "demo", S.CAST, force=True)        # an edit in Step 10
    assert calls == [] and res["upstream_steps"] == [] and res["downstream_steps"] == []
    assert S.KEYFRAMES in res["waiting_for_approval"]
    res = workflow_sync.auto_cascade_sync(pd, "demo", S.VIDEO, force=True)       # Step 19 never rebuilds Step 18
    assert calls == [] and res["upstream_steps"] == []
    with upstream_policy.approving(S.CAST):
        res = workflow_sync.auto_cascade_sync(pd, "demo", S.CAST, force=True)
    assert len(calls) == 1 and res["keyframes_updated"] == 3 and res["upstream_steps"] == []


# ----- the sync queue and the red pills ----------------------------------------------------------------------------

def test_an_edit_flags_nothing_and_approving_a_later_step_clears_every_earlier_one(tmp_path, monkeypatch):
    pd = _seed_full_book(tmp_path)
    doc = workflow_sync.record_modification(pd, SLUG, S.CONTINUITY, "Updated continuity book", include_upstream=True)
    assert not doc.get("items")                                                   # an edit alone flags no pill
    # The queue test_project1 had: a Step 08 change left Steps 09-13 flagged; Step 13 is approved
    items = [dict(workflow_sync._make_item(n, "Updated continuity book", direction="downstream")) for n in (9, 10, 11, 12, 13, 18)]
    workflow_sync.save_queue(pd, {"origin_step": 8, "items": items, "ai_sync_required": {"9": "x", "13": "y", "18": "z"}})
    res = _approve(pd, S.SHOTS, monkeypatch)
    pending = [it["step"] for it in res["queue"]["items"] if it.get("status") != "done"]
    assert pending and min(pending) > S.SHOTS                                     # pill 9 is not flagged
    assert set(workflow_sync.load_queue(pd).get("ai_sync_required") or {}) <= {"18"} | {str(n) for n in pending}


def test_nothing_queues_an_earlier_step_while_off(tmp_path):
    pd = _seed_full_book(tmp_path)
    with upstream_policy.approving(S.KEYFRAMES):
        doc = workflow_sync.record_modification(pd, SLUG, S.KEYFRAMES, "keyframe edit", explicit_upstream=[S.SHOTS, S.CONTINUITY])
    assert all(it["step"] > S.SHOTS for it in doc.get("items") or [])
    prev = workflow_sync.preview_modification(pd, SLUG, S.KEYFRAMES, "x", explicit_upstream=[S.SHOTS])
    assert not prev["plan_lines"]


# ----- audits look back, never forward ----------------------------------------------------------------------------

def test_audits_read_only_their_own_and_earlier_steps(tmp_path, monkeypatch):
    pd = _seed_full_book(tmp_path)
    (pd / "sets_custom.json").write_text(json.dumps({"kitchen": {"description": "a red kitchen"}}), encoding="utf-8")
    plan = _json(pd / "adaptation" / "adaptation.json")
    plan["scenes"][0]["summary"] = "Tommy eats lunch while Judah waits by the"     # cut off: the audit flags it
    (pd / "adaptation" / "adaptation.json").write_text(json.dumps(plan), encoding="utf-8")

    read: list[str] = []
    real_read = early_prompt_audit._read_json
    monkeypatch.setattr(early_prompt_audit, "_read_json", lambda p: read.append(Path(p).name) or real_read(p))
    import screenplay
    def _no_screenplay(*a, **k):
        raise AssertionError("the Step 05 audit read the Step 06 screenplay")
    monkeypatch.setattr(screenplay, "load_scene", _no_screenplay)
    prompts: list[str] = []
    monkeypatch.setattr(early_prompt_audit, "_call_ai_json", lambda prompt, **k: prompts.append(prompt) or ({}, "test"))

    r5 = early_prompt_audit.audit_step(pd, SLUG, 5, use_llm=False, auto_apply=True, record_bidirectional=False)
    assert any("truncation" in it.get("issue", "") for it in r5["issues"])
    assert _json(pd / "adaptation" / "adaptation.json")["scenes"][0]["summary"].endswith("by the")
    r6 = early_prompt_audit.audit_step(pd, SLUG, 6, use_llm=True, auto_apply=False, record_bidirectional=False)
    r8 = early_prompt_audit.audit_step(pd, SLUG, 8, use_llm=True, auto_apply=False, record_bidirectional=False)
    assert "sets_custom.json" not in read                                         # Step 12 is later than 06 and 08
    assert not any("Step 12" in b for b in r6.get("blind_spots", []) + r8.get("blind_spots", []))
    assert prompts and not any("a red kitchen" in p for p in prompts)


def test_the_step_13_audit_leaves_step_18_until_step_13_is_approved(tmp_path, monkeypatch):
    from studio_app import shot_continuity_audit
    pd = _seed_full_book(tmp_path)
    sl = _json(pd / "shots" / "shotlist.json")
    sl["scenes"][0]["shots"][0].update(props=["empty coat hook"], action="The bare hook, holding a beat",
                                       composition="INSERT on the brass coat hook, with the tan coat hanging on it")
    (pd / "shots" / "shotlist.json").write_text(json.dumps(sl), encoding="utf-8")
    kf_before = (pd / "keyframes_v2.json").read_text(encoding="utf-8")
    res = shot_continuity_audit.run_project_shot_continuity_audit(pd, SLUG, use_llm=False, record_bidirectional=True)
    assert res["fixes_applied"] >= 1 and res["keyframes_updated"] == 0
    assert (pd / "keyframes_v2.json").read_text(encoding="utf-8") == kf_before    # Step 18 untouched by a Step 13 audit
    assert any("Step 18" in d for d in res["deferred"])
    assert "coat hanging" not in _json(pd / "shots" / "shotlist.json")["scenes"][0]["shots"][0]["composition"]
    _approve(pd, S.SHOTS, monkeypatch)
    assert (pd / "keyframes_v2.json").read_text(encoding="utf-8") != kf_before    # rebuilt from the fixed shot list


# ----- routes and page ---------------------------------------------------------------------------------------------

def test_routes_and_page(server):
    status, data = server.api("GET", "/api/bidir_helper")
    assert status == 200 and data == {"enabled": False}
    assert server.api("POST", "/api/bidir_helper", {"enabled": True})[1] == {"enabled": True}
    assert upstream_policy.enabled() is True
    assert server.api("POST", "/api/bidir_helper", {"enabled": "yes"})[0] == 400
    assert server.api("POST", "/api/bidir_helper", {"enabled": False})[1] == {"enabled": False}
    assert server.api("POST", "/api/v2_step_approved", {"project": "demo", "step": 0})[0] == 400
    assert server.api("POST", "/api/v2_step_approved", {"project": "", "step": 8})[0] == 400

    js = (Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert 'rawCallApi("/api/bidir_helper", { enabled: !!enabled })' in js
    assert "setTimeout(() => tellServerBiDirHelper(isV2BiDirHelperEnabled()), 0);" in js
    assert 'rawCallApi("/api/v2_step_approved", { project: slug, step: stepNum })' in js
    assert "if (slug && !isV2BiDirHelperEnabled()) {" in js and "await approveV2StepForward(slug, approvedStep);" in js
    assert "if (!helperOn && Number(it.step) < currentStep) return;" in js        # no red pill behind you
    assert "if (!isV2BiDirHelperEnabled()) return false;   // helper off" in js     # no upstream proposals
    assert "affectedStepNums: [7]" not in js and "affectedStepNums: [12]" not in js
    assert "⏳ Later steps update when you click Approve & Next" in js
    assert 'callApi("/api/v2_shot_continuity_audit", { project: slug, scene: curSc, record_bidirectional: true, source_step: 18,' in js
    assert js.count("Step 11 turnarounds follow when you click Approve & Next") == 2   # a Step 10 save does not redraw Step 11


def test_waiting_changes_are_found_after_a_restart():
    """A fresh Studio has not loaded the sync modules yet: an approval then dropped the waiting changes."""
    import subprocess
    code = ("import sys; sys.path.insert(0, 'scripts'); from studio_app import upstream_policy as u; assert not u._DEFERRABLE; "
            "names = ('continuity_sync.sync_character_profile', 'studio_app.props_backdrops.sync_item_prompt_to_continuity_and_keyframes'); "
            "assert all(u._deferrable(n) for n in names); assert u._deferrable('os.system') is None")
    res = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr[-800:]


def test_every_waiting_function_is_in_a_module_the_approval_loads():
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    marked = {".".join(f.relative_to(scripts).with_suffix("").parts) for f in [*scripts.glob("*.py"), *scripts.glob("studio_app/*.py")]
              if "\n@forward_on_approve(" in f.read_text(encoding="utf-8")}
    assert marked == set(upstream_policy._SYNC_MODULES)
