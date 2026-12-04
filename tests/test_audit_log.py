"""Each audit writes its progress to a log the page shows in a frame while it runs (scripts/studio_app/audit_log.py)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from studio_app import audit_log, early_prompt_audit
from studio_app import step_numbers as S

from test_prompt_review import _project


def test_lines_from_the_request_and_its_threads():
    with audit_log.running("run-one-1", "Test audit"):
        audit_log.say("first")
        with ThreadPoolExecutor(2) as pool:
            assert audit_log.map_in_run(pool, lambda x: audit_log.say(f"scene {x}") or x, [1, 2]) == [1, 2]
    r = audit_log.read("run-one-1")
    text = [ln.split("] ", 1)[1] for ln in r["lines"]]
    assert text[0] == "Test audit — started" and text[-1] == "Finished."
    assert {"first", "scene 1", "scene 2"} <= set(text)
    assert r["done"] and r["ok"]
    assert audit_log.read("run-one-1", since=r["next"])["lines"] == []          # only new lines


def test_no_run_no_log_and_a_failed_run():
    audit_log.say("nowhere")                                                    # outside a run: nothing happens
    with audit_log.running("", "x") as rid:
        assert rid == ""
    with pytest.raises(RuntimeError):
        with audit_log.running("run-two-2", "Failing"):
            raise RuntimeError("boom")
    r = audit_log.read("run-two-2")
    assert r["done"] and r["ok"] is False and "error" in r["lines"][-1]
    assert audit_log.read("never-was")["known"] is False


def test_an_audit_reports_its_progress(tmp_path):
    pd = _project(tmp_path)
    with audit_log.running("run-kf-18", "Step 18 audit"):
        rep = early_prompt_audit.audit_step(pd, "demo", S.KEYFRAMES, use_llm=False)
    lines = "\n".join(audit_log.read("run-kf-18")["lines"])
    assert "Reviewing the prompts saved in Step 18" in lines
    assert "Prompt 1/3:" in lines and "Prompt 3/3:" in lines
    assert "scene transitions" in lines
    assert f"Step 18 done in" in lines and f"{len(rep['issues'])} finding(s)" in lines


def test_the_page_shows_the_log_in_a_frame():
    import json
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = Path(__file__).parent / "js"
    r = subprocess.run(["node", "auditlog.js"], cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == []
    assert out["runIdOk"] and out["frameAboveBox"] and out["linesWhileRunning"] and out["statusRunning"].startswith("Running")
    assert out["result"] == 3 and out["linesAtEnd"] == 4 and out["done"] and out["statusDone"].startswith("✓ Done")
    assert out["failedMessage"] == "No screenplay yet" and out["frames"] == 1 and out["failed"] and out["failedLine"]
    assert out["hidden"]
