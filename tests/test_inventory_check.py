"""When Studio starts it takes the inventory of the downloaded models and compares it with the last start's
(studio_app/inventory_check.py); the page tells the user to restart Studio when models were added or removed, in a dialog
that closes with its OK button (web/static/js/inventory_check.js)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studio_app import inventory_check as ic
from studio_app.api import Request

ROOT = Path(__file__).resolve().parents[1]
JS = Path(__file__).parent / "js"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    """Each test starts as Studio does: nothing checked yet."""
    monkeypatch.setattr(ic, "_STATE", {"checked": False, "version": 0, "changed": False, "added": [], "removed": [],
                                       "first": False, "seen": False, "pending": None})


def _inv(*ids, partial=()):
    return {"columns": [{"id": "t2v", "models": [{"id": i, "label": i.upper(), "state": "ready"} for i in ids]
                         + [{"id": p, "label": p, "state": "partial"} for p in partial]},
                        {"id": "i2v", "models": [{"id": i, "label": i.upper(), "state": "ready"} for i in ids]}]}


def test_the_first_start_saves_the_list_and_tells_nothing(tmp_path, monkeypatch):
    from studio_app import model_inventory
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv("wan2gp", "pika_h3_flex"))
    f = tmp_path / "models_inventory.json"
    res = ic.check(f)
    assert res["checked"] and not res["changed"] and res["first"]
    assert json.loads(f.read_text(encoding="utf-8"))["models"] == {"wan2gp": "WAN2GP", "pika_h3_flex": "PIKA_H3_FLEX"}


def test_a_model_added_or_removed_since_the_last_start_is_told_until_ok(tmp_path, monkeypatch):
    from studio_app import model_inventory
    f = tmp_path / "models_inventory.json"
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv("wan2gp", "sdxl"))
    ic.check(f)
    # a model downloaded only in part does not count as on this computer
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv("wan2gp", "pika_h3_flex_turbo", partial=("ltx25",)))
    assert not ic.check(f)["changed"]                                    # seen once: checked again before telling
    res = ic.check(f)
    assert res["changed"] and res["added"] == ["PIKA_H3_FLEX_TURBO"] and res["removed"] == ["SDXL"]
    got = ic._get(Request())
    assert got == {"checked": True, "version": 1, "changed": True, "added": ["PIKA_H3_FLEX_TURBO"], "removed": ["SDXL"], "first": False}
    ic._ok(Request(body={}))
    assert ic._get(Request())["changed"] is False                       # seen: not shown again for this start
    assert not ic.check(f)["changed"]                                    # the next start: nothing new


def test_a_model_added_while_studio_runs_raises_the_version(tmp_path, monkeypatch):
    import threading
    from studio_app import model_inventory
    f = tmp_path / "models_inventory.json"
    have = ["wan2gp"]
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv(*have))
    monkeypatch.setattr(ic, "snapshot_file", lambda: f)
    ic.check()
    v0 = ic._get(Request())["version"]
    have.append("pika_h3_flex")                                          # downloaded while Studio runs
    stop = ic.start(every=0.05)
    try:
        for _ in range(100):
            if ic._get(Request())["version"] > v0:
                break
            threading.Event().wait(0.05)
    finally:
        stop.set()
    got = ic._get(Request())
    assert got["version"] == v0 + 1 and got["changed"] and got["added"] == ["PIKA_H3_FLEX"]


def test_a_model_missing_for_one_check_only_is_no_change(tmp_path, monkeypatch):
    """ComfyUI or Ollama answering late once (as at start) never brings up the restart dialog (2026-12-21)."""
    from studio_app import model_inventory
    f = tmp_path / "models_inventory.json"
    have = ["wan2gp", "pack:image"]
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv(*have))
    ic.check(f)
    have.remove("pack:image")
    assert not ic.check(f)["changed"]
    have.append("pack:image")
    assert not ic.check(f)["changed"] and not ic.check(f)["changed"]
    assert ic._get(Request())["version"] == 0 and not ic._get(Request())["changed"]
    assert set(json.loads(f.read_text(encoding="utf-8"))["models"]) == {"wan2gp", "pack:image"}


def test_the_models_of_ollama_not_answering_are_kept_not_removed(tmp_path, monkeypatch):
    """Ollama slow or not started: its models are unknown, not deleted (the popup kept coming back, 2026-12-21)."""
    from studio_app import model_inventory
    f = tmp_path / "models_inventory.json"
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv("wan2gp", "ollama:qwen3.8:27b"))
    ic.check(f)
    monkeypatch.setattr(model_inventory, "inventory", lambda: {**_inv("wan2gp"), "unanswered": ["ollama:"]})
    for _ in range(3):
        assert not ic.check(f)["changed"]
    assert "ollama:qwen3.8:27b" in json.loads(f.read_text(encoding="utf-8"))["models"]
    # Ollama answers without it: really deleted, told after the second check
    monkeypatch.setattr(model_inventory, "inventory", lambda: _inv("wan2gp"))
    ic.check(f)
    assert ic.check(f)["removed"] == ["OLLAMA:QWEN3.8:27B"]


def test_the_inventory_says_when_ollama_did_not_answer(monkeypatch):
    from studio_app import describe_routes, model_inventory as mi
    monkeypatch.setattr(describe_routes, "vision_models", lambda: (False, []))
    mi._vision()
    assert mi._ANSWERED.ollama is False
    monkeypatch.setattr(describe_routes, "vision_models", lambda: (True, []))
    mi._vision()
    assert mi._ANSWERED.ollama is True


def test_a_failed_inventory_never_stops_studio(tmp_path, monkeypatch):
    from studio_app import model_inventory
    def boom():
        raise OSError("disk gone")
    monkeypatch.setattr(model_inventory, "inventory", boom)
    res = ic.check(tmp_path / "x.json")
    assert res["checked"] and not res["changed"]


def test_the_list_is_kept_outside_the_install_folder():
    assert ROOT not in ic.snapshot_file().parents


def test_studio_starts_the_check_and_the_page_has_the_dialog():
    server = (ROOT / "scripts" / "studio_app" / "server.py").read_text(encoding="utf-8")
    assert "inventory_check.start()" in server
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="invCheckDlg"' in page and 'id="invCheckOk"' in page
    assert page.index("/static/js/inventory_check.js") > page.index("/static/js/core.js")


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
@pytest.mark.parametrize("case", ["changed", "same"])
def test_the_dialog_lists_the_changes_and_ok_closes_it(case):
    r = subprocess.run(["node", "inventorycheck.js", case], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    # asked until checked; then every section of Models & Hardware read again (Downloaded models + frames, Suggested Models)
    assert out["asks"] >= 2 and out["reread"] == 1 and out["suggested"] == 1
    if case == "same":
        assert not out["opened"] and out["later"]["reread"] == 1          # nothing new: nothing read again, no dialog
        return
    assert out["opened"] and out["added"] == ["Pika H3 Flex Turbo"] and out["removed"] == ["SDXL"] and out["addedShown"]
    assert out["restart"] and out["ok"] == "OK"
    assert out["closed"] and out["toldSeen"]
    # a model deleted while Studio runs: every section read again and the dialog shown again
    later = out["later"]
    assert later["reread"] == 2 and later["suggested"] == 2 and later["opened"]
    assert later["removed"] == ["Wan2GP"] and not later["addedShown"]
