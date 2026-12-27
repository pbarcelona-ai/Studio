"""What the user dismisses in Resolve Decisions stays dismissed, and the window opens only when it is asked for."""
import re
from pathlib import Path

import pytest

from studio_app import early_prompt_audit as epa
from studio_app import prompt_review

ROOT = Path(__file__).resolve().parents[1]
ISSUE = {"target": "Step 12 Look Development & Turnarounds", "field": "MOM back.txt", "issue": "MOM back: no plain background",
         "current_text": "a woman", "ambiguous": True, "needs_user_decision": True}


@pytest.fixture
def audited(tmp_path, monkeypatch):
    """audit(): Step 12's audit with one finding, the same one every time."""
    monkeypatch.setattr(epa, "_audit_step11", lambda *a, **k: {"ok": True, "step": 12, "issues": [dict(ISSUE)], "ambiguous_count": 1})
    for name in ("add_standards_review", "add_prompt_review"):
        monkeypatch.setattr(epa, name, lambda *a, **k: None)

    def audit():
        return epa.audit_step(tmp_path, "demo", 12, use_llm=False, auto_apply=False, record_sync=False)
    audit.pd = tmp_path
    return audit


def _dismiss(pd, **k):
    return epa.resolve_audit_decision(pd, "demo", step_num=12, target=ISSUE["target"], field=ISSUE["field"],
                                      issue_text=ISSUE["issue"], keep_original=True, record_sync=False, **k)


def test_a_dismissed_finding_does_not_come_back(audited):
    assert audited()["ambiguous_count"] == 1
    assert _dismiss(audited.pd)["ok"]
    for _ in range(2):
        rep = audited()
        assert rep["ambiguous_count"] == 0 and rep["dismissed_count"] == 1
        assert rep["issues"][0]["dismissed"] and not rep["issues"][0]["needs_user_decision"]


def test_a_different_finding_still_asks(audited, monkeypatch):
    audited()
    _dismiss(audited.pd)
    monkeypatch.setattr(epa, "_audit_step11", lambda *a, **k: {"issues": [{**ISSUE, "issue": "MOM back: two people in it"}]})
    assert audited()["issues"][0]["needs_user_decision"]


def test_autopilot_moving_on_is_not_a_dismissal(audited):
    audited()
    _dismiss(audited.pd, auto=True)
    assert audited()["ambiguous_count"] == 1


def test_the_window_opens_only_from_a_button():
    js = (ROOT / "web/static/js/studio_v2.js").read_text(encoding="utf-8")
    calls = [ln.strip() for ln in js.splitlines() if "openV2AuditDecisionModal(" in ln and "function " not in ln]
    assert len(calls) == 3, calls
    assert all("addEventListener(\"click\"" in c or c.startswith("const opened =") for c in calls), calls
    assert not re.search(r"_v2EarlyAuditCache\[`\$\{slug\}:11`\]", js)


def test_hanging_hair_is_not_movement():
    assert not prompt_review._moves("Short, dark brown, straight, falls neatly over shoulders, parting down the middle.")
    assert prompt_review._moves("The boy falls down the stairs.")
