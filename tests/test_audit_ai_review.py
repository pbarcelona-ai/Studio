"""A model picked for a step that has only built-in checks reads what the step saved and reports (audit_ai_review.py)."""
import json

import pytest

import step_layout
from studio_app import audit_ai_review, audit_models, early_prompt_audit, step_files, step_standards


@pytest.fixture
def pd(tmp_path):
    (tmp_path / "demo").mkdir()
    p = step_layout.project_path(tmp_path / "demo")
    (p / "source_text.txt").write_text("Judah is a big black dog.", encoding="utf-8")
    return p


def _save(pd, step, name, text):
    f = step_files.step_dir(pd, step) / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def _pick(pd, **picks):
    (pd / "step_models.json").write_text(json.dumps(picks), encoding="utf-8")


@pytest.fixture
def ai(monkeypatch):
    asked = []

    def answer(prompt, **_k):
        asked.append(prompt)
        return ({"findings": [
            {"file": "cast/judah.json", "quote": 'a small "white" cat', "issue": "Judah is a black dog.",
             "suggestion": "a big black dog", "severity": "critical"},
            {"file": "cast/judah.json", "quote": "words that are not there", "issue": "Made up."}, "junk"]}, "ollama:small:1")
    monkeypatch.setattr(early_prompt_audit, "_call_ai_json", answer)
    return asked


def test_a_picked_model_reports_and_changes_nothing(pd, ai):
    _save(pd, 11, "cast/judah.json", json.dumps({"look": 'a small "white" cat'}))
    _pick(pd, **{"11audit": "small:1"})
    before = {f: f.read_bytes() for f in step_files.step_dir(pd, 11).rglob("*") if f.is_file()}
    rep = early_prompt_audit.audit_step(pd, "demo", 11)
    found = [i for i in rep["issues"] if i["issue"].startswith("AI review")]
    assert len(found) == 1 and found[0]["field"] == "cast/judah.json" and found[0]["severity"] == "critical"
    assert "a big black dog" in found[0]["issue"] and not found[0]["fixed"] and not found[0]["ambiguous"]
    assert rep["engine"] == "ollama:small:1" and rep["issues_count"] == len(rep["issues"])
    assert "big black dog" in ai[0] and "AI review (small:1): 1 finding(s)." in rep["message"]
    assert all(f.read_bytes() == b for f, b in before.items())


def test_no_pick_or_no_ai_wanted_asks_no_model(pd, ai):
    _save(pd, 11, "cast/judah.json", '{"look": "a dog"}')
    early_prompt_audit.audit_step(pd, "demo", 11)
    _pick(pd, **{"11audit": "small:1"})
    early_prompt_audit.audit_step(pd, "demo", 11, use_llm=False)
    assert ai == []


def test_what_was_not_read_is_said(pd, ai, monkeypatch):
    assert "no saved text" in audit_ai_review.review(pd, 15)["blind_spots"][0]
    _save(pd, 15, "voice_cast.json", json.dumps({"a": "x" * 60}))
    monkeypatch.setattr(audit_ai_review, "PART_CHARS", 20)
    monkeypatch.setattr(audit_ai_review, "MAX_PARTS", 2)
    monkeypatch.setattr(early_prompt_audit, "_call_ai_json", lambda *a, **k: ({}, "deterministic"))
    out = audit_ai_review.review(pd, 15)
    assert out["parts"] == 2 and "first 2 of" in out["blind_spots"][0] and "no usable answer for 2 of 2" in out["blind_spots"][1]


def test_a_failed_review_keeps_the_steps_own_audit(pd, monkeypatch):
    _pick(pd, **{"15audit": "small:1"})
    monkeypatch.setattr(audit_ai_review, "review", lambda *a: 1 / 0)
    rep = early_prompt_audit.audit_step(pd, "demo", 15)
    assert rep["ok"] and "it failed" in rep["blind_spots"][0]


def test_settings_and_typed_boxes_are_not_read(pd):
    _pick(pd, **{"3audit": "small:1"})
    _save(pd, 3, "fields/Box.txt", "typed words")
    _save(pd, 3, "hardware.json", '{"run": "computer"}')
    assert [n for n, _ in audit_ai_review.step_texts(pd, 3)] == ["hardware.json"]


def test_an_audit_model_is_not_an_unknown_engine(pd):
    _pick(pd, **{"18audit": "qwen3.8:27b", "19": "no_such_engine"})
    issues = step_standards.audit(pd, "demo", 3)["issues"]
    assert len(issues) == 1 and "no_such_engine" in issues[0]["issue"]
    assert audit_models.pick(pd, 18) == "qwen3.8:27b"
