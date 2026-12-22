"""#10: once the story is locked (the user's screenplay, or an approved one), the Steps 05-08 audits only report and the
autopilot cannot apply their fixes; later steps' audits are not affected."""
import pytest

import story_lock
from studio_app import early_prompt_audit


@pytest.mark.parametrize("screenplay_only, text, kind", [
    (True, "INT. KITCHEN - DAY", "screenplay"),
    (False, "A boy and his dog fly a cardboard spaceship to Saturn.", "idea"),
    (False, "word " * 400, "prose"),
])
def test_the_input_kind(screenplay_only, text, kind):
    assert story_lock.classify(screenplay_only, text) == kind


@pytest.mark.parametrize("step, applies", [(8, False), (7, False), (5, False), (9, True), (14, True)])
def test_a_locked_story_is_audited_without_changes(monkeypatch, tmp_path, step, applies):
    seen = {}

    def fake(*a, **k):
        seen["auto_apply"] = k.get("auto_apply")
        return {"ok": True, "issues": []}
    for name in ("_audit_step3", "_audit_step4", "_audit_step5", "_audit_step6", "_audit_step8", "_audit_step11", "_audit_step13"):
        monkeypatch.setattr(early_prompt_audit, name, fake)
    monkeypatch.setattr(early_prompt_audit, "add_standards_review", lambda *a, **k: None)
    monkeypatch.setattr(early_prompt_audit, "add_prompt_review", lambda *a, **k: None)
    monkeypatch.setattr(story_lock, "locked", lambda pd: True)
    rep = early_prompt_audit.audit_step(tmp_path, "demo", step, use_llm=False, auto_apply=True, record_sync=False)
    assert seen["auto_apply"] is applies
    assert bool(rep.get("story_locked")) is (not applies)


def test_the_autopilot_cannot_apply_a_story_fix_to_a_locked_story(monkeypatch, server, book):
    monkeypatch.setattr(story_lock, "locked", lambda pd: True)
    called = []
    monkeypatch.setattr(early_prompt_audit, "resolve_audit_decision", lambda *a, **k: called.append(1) or {"ok": True})
    status, r = server.api("POST", "/api/v2_early_audit_resolve", {"project": "demo", "step": 8, "replacement_text": "new words", "auto": True})
    assert status == 200 and r.get("skipped") and called == []
    status, r = server.api("POST", "/api/v2_early_audit_resolve", {"project": "demo", "step": 8, "replacement_text": "new words"})
    assert status == 200 and called == [1]                                     # the user resolving it by hand still can
