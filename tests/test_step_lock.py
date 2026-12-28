"""Once a step is approved only the user changes it (step_lock.py, step_lock_routes.py): audits suggest, rewrites are asked
for first, other steps stay out, and Make Full Film leaves it alone."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import continuity_book
import screenplay
import step_lock
from studio_app import autopilot_run, early_prompt_audit, generation, step_lock_routes, upstream_policy
from studio_app.api import Request, dispatch
from test_early_prompt_audit_and_shot_edit import _seed_project

ROOT = Path(__file__).resolve().parents[1]


def post(path, **body):
    return dispatch("POST", path, Request(body={"project": "demo", **body}))


@pytest.mark.parametrize("path, body, steps", [
    ("/api/v2_humanize_script", {}, [8]),
    ("/api/screenplay_edit", {"action": "rewrite_scene", "scene": "S001"}, [8]),
    ("/api/continuity_bootstrap", {}, [9]),
    ("/api/v2_props_backdrops_extract", {}, [10]),
    ("/api/v2_cast_merge", {}, [11, 14]),
    ("/api/v2_set_analyze_sync", {}, [13]),
    ("/api/v2_keyframe_sync_prompts", {}, [18]),
    ("/api/v2_prompt_fix", {"step": 14}, [14]),
    ("/api/shot_list", {}, [14]),
    ("/api/read_it_in", {}, [5, 6, 7, 8]),
])
def test_a_rewrite_of_a_locked_step_is_refused_with_its_steps(film, path, body, steps):
    for n in steps:
        step_lock.lock(film, n)
    code, out = post(path, **body)
    assert code == 423 and out["locked_steps"] == steps and "locked" in out["error"]


def test_every_guarded_route_exists():
    from studio_app import api, handler  # noqa: F401
    assert set(step_lock_routes.REWRITES) | set(step_lock_routes.UNATTENDED) <= set(api.ROUTES["POST"])
    for script in step_lock_routes.SCRIPTS:
        assert (ROOT / "scripts" / script).is_file(), script


def test_the_users_choice_goes_through_and_make_full_films_does_not(film):
    step_lock.lock(film, 2)
    step_lock_routes.guard("/api/global_params", {"project": "demo"})
    with step_lock.automatic(), pytest.raises(step_lock_routes.LockedError):
        step_lock_routes.guard("/api/global_params", {"project": "demo"})


def test_approving_step_8_records_the_approval_and_locks_it(film):
    import adaptation
    screenplay.clear_approval(film)
    code, out = post("/api/v2_step_approved", step=8)
    assert code == 200 and not out["note"] and "8" in out["locks"]
    assert screenplay.status(film, adaptation.load(film))["approved"]
    screenplay.clear_approval(film)                                # as the user's own edit does
    assert step_lock.is_locked(film, 8)
    code, out = post("/api/v2_step_lock", step=8, locked=False)
    assert code == 200 and "8" not in out["locks"] and not step_lock.is_locked(film, 8)


def test_what_changed_and_back_to_the_approved_text(film):
    book = continuity_book.load(film)
    step_lock.lock(film, 9)
    f = next(p for p in (Path(str(film)) / "steps").rglob("*.json") if p.parent.name.startswith("09") and "Eve" in p.read_text(encoding="utf-8"))
    approved = f.read_text(encoding="utf-8")
    book["characters"][0]["token"] = "a man with a hat"
    f.write_text(json.dumps(book), encoding="utf-8")
    got = step_lock.changes(film, 9)
    assert any("a man with a hat" in t for x in got["files"] for t in x["added"])
    code, out = post("/api/v2_step_restore", step=9)
    assert code == 200 and out["restored"] and f.read_text(encoding="utf-8") == approved
    assert step_lock.is_locked(film, 9)


def test_another_step_stays_out_of_a_locked_one_even_when_approved(film):
    step_lock.lock(film, 14)
    rep: dict = {}
    assert not upstream_policy.may_write(9, 14, rep, "x", pd=film) and "locked" in rep["held_back"][0]
    with upstream_policy.approving(9):
        assert not upstream_policy.may_write(9, 14, {}, "x", pd=film)
    assert upstream_policy.may_write(14, 14, {}, "x", pd=film)     # the user's own edit of the step


FIXES = [
    (5, {"fixes": [{"field": "logline", "issue": "weak", "fixed_text": "A NEW LOGLINE", "severity": "major"}]}),
    (8, {"fixes": [{"scene_id": "S001", "line_index": 0, "issue": "contradiction", "fixed_text": "A NEW LINE", "severity": "major"}]}),
    (9, {"fixes": [{"section": "characters", "name": "TOMMY", "issue": "style", "fixed_token": "A NEW BOY", "severity": "major"}]}),
]


@pytest.mark.parametrize("step", [5, 6, 7, 8, 9, 14])
def test_an_audit_of_a_locked_step_changes_no_text(tmp_path, monkeypatch, step):
    pd = _seed_project(tmp_path)
    step_lock.lock(pd, step)
    texts = lambda: {p: p.read_bytes() for p in (Path(str(pd)) / "steps").rglob("*") if p.is_file()}  # noqa: E731
    before = texts()
    monkeypatch.setattr(early_prompt_audit, "_call_ai_json", lambda *a, **k: (dict(FIXES).get(step, {}), "fake"))
    rep = early_prompt_audit.audit_step(pd, "test_book", step, use_llm=True, auto_apply=True, record_sync=False)
    after = texts()
    assert [str(p) for p in before if after.get(p) != before[p]] == []
    assert rep["step_locked"]


def test_make_full_film_skips_a_locked_step(film, monkeypatch):
    monkeypatch.setattr(autopilot_run, "_project", lambda slug: film)
    said: list[str] = []
    monkeypatch.setattr(autopilot_run, "_say", said.append)
    step_lock.lock(film, 11)
    rep = {"issues": [{"issue": "x", "ambiguous": True, "needs_user_decision": True, "options": [{"label": "a", "replacement_text": "b"}]}]}
    assert autopilot_run._apply_recommended("demo", 11, rep) == (0, 0)


def test_a_life_stage_that_is_plain_text_is_kept_and_does_not_stop_the_save():
    assert generation.clean_stages(["Full-grown Pilot", " ", {"label": "young", "chapters": "1-2", "token": "x"}])[0] == "Full-grown Pilot"


@pytest.mark.skipif(not shutil.which("node") or not (ROOT / "tests/js/node_modules/jsdom").is_dir(), reason="needs node and jsdom")
def test_the_page_asks_before_it_unlocks():
    r = subprocess.run(["node", str(ROOT / "tests" / "js" / "steplock.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["refused"] == {"status": 423, "unlocks": 0}
    assert out["agreed"] == {"status": 200, "unlocks": 1, "sent": 2}
    assert "Approved" in out["line8"] and "Not locked" in out["line9"] and out["pill8"]
