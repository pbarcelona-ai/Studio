"""Each step's audit uses the model picked under its model pull-down (audit_models.py): kept per project and per step, seen
by the checks that run in thread pools, and replaced by the local writer when it does not answer."""
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

import bookkit
import step_layout
from studio_app import audit_models, early_prompt_audit, llm, routes_get, routes_post, shot_continuity_audit, step_numbers
from studio_app.audit_log import map_in_run

ROOT = Path(__file__).resolve().parents[1]


def _request(body=None, **query):
    return SimpleNamespace(body=body or {}, q=lambda k, d=None: query.get(k, d))


@pytest.fixture
def pd(tmp_path, monkeypatch):
    (tmp_path / "demo").mkdir()
    p = step_layout.project_path(tmp_path / "demo")
    monkeypatch.delenv("NEON_SKIP_EARLY_AUDIT_LLM", raising=False)
    monkeypatch.setattr(bookkit, "free_gpu_for_writer", lambda: False)
    monkeypatch.setattr(bookkit, "default_local_model", lambda: "writer:1")
    for mod in (audit_models, routes_post, routes_get):
        monkeypatch.setattr(mod, "pdir", lambda slug, kind="book": p)
    return p


@pytest.fixture
def asked(monkeypatch):
    """The models asked, in order; those named in asked.silent do not answer."""
    seen = SimpleNamespace(models=[], silent=set())

    def chat(messages, model, **_kw):
        seen.models.append(model)
        if model in seen.silent:
            raise RuntimeError("model not found")
        return '{"ok": true}'
    monkeypatch.setattr(bookkit, "local_chat", chat)
    return seen


def _pick(step, model):
    return routes_post._v2_step_models_save(_request({"project": "demo", "step": audit_models.key(step), "model_id": model}))


def test_a_pick_is_saved_read_and_cleared_without_touching_the_steps_own_model(pd):
    routes_post._v2_step_models_save(_request({"project": "demo", "step": "18", "model_id": "flux2-klein-9b"}))
    _pick(18, "small:1")
    assert audit_models.pick(pd, 18) == "small:1" and audit_models.pick(pd, 14) == ""
    assert routes_get._read_step_models(pd)["18"] == "flux2-klein-9b"
    _pick(18, "auto")
    assert audit_models.pick(pd, 18) == ""


def test_only_the_picked_step_uses_its_model_and_pool_threads_see_it(pd, asked):
    _pick(18, "small:1")
    with audit_models.using(pd, 18), ThreadPoolExecutor(max_workers=2) as pool:
        got = map_in_run(pool, lambda i: early_prompt_audit._call_ai_json(f"q{i}")[1], range(3))
    assert got == ["ollama:small:1"] * 3
    with audit_models.using(pd, 14):
        assert early_prompt_audit._call_ai_json("q")[1] == "ollama:writer:1"
    assert audit_models.current() == ""


def test_the_writer_answers_when_the_picked_model_does_not(pd, asked):
    _pick(18, "gone:1")
    asked.silent.add("gone:1")
    with audit_models.using(pd, 18):
        assert early_prompt_audit._call_ai_json("q") == ({"ok": True}, "ollama:writer:1")
    assert asked.models[0] == "gone:1" and asked.models[-1] == "writer:1"


def test_a_picked_writer_that_fails_is_not_asked_a_second_time(pd, asked, monkeypatch):
    from studio_app import set_vision_sync
    monkeypatch.setattr(set_vision_sync, "_call_ollama_vision_json", lambda *a, **k: ({"ok": True}, "ollama:eyes"))
    _pick(18, "writer:1")
    asked.silent.add("writer:1")
    with audit_models.using(pd, 18):
        picked_calls = len(asked.models)
        assert early_prompt_audit._call_ai_json("q")[1] == "ollama:eyes"
    with audit_models.using(pd, 14):
        before = len(asked.models)
        early_prompt_audit._call_ai_json("q")
    assert before - picked_calls == len(asked.models) - before      # as many tries as the writer alone gets


def test_audit_step_runs_under_its_own_steps_pick(pd, monkeypatch):
    _pick(18, "small:1")
    seen = {}
    monkeypatch.setattr(early_prompt_audit, "add_standards_review", lambda *a, **k: None)
    monkeypatch.setattr(early_prompt_audit, "add_prompt_review",
                        lambda pd_, slug, step, rep, **k: seen.__setitem__(step, audit_models.current()))
    for step in (17, 18):
        assert early_prompt_audit.audit_step(pd, "demo", step)["ok"]
    assert seen == {17: "", 18: "small:1"}


@pytest.mark.parametrize(("source", "want"), [(18, "eighteen:1"), (None, "fourteen:1")])
def test_the_continuity_audit_uses_the_pick_of_the_step_it_was_started_from(pd, monkeypatch, source, want):
    _pick(18, "eighteen:1")
    _pick(14, "fourteen:1")
    seen = []

    def run(*_a, **_k):
        seen.append(audit_models.current())
        return {"ok": True}
    monkeypatch.setattr(shot_continuity_audit, "run_project_shot_continuity_audit", run)
    monkeypatch.setattr(early_prompt_audit, "format_shot_audit_report", lambda res: {"issues": []})
    monkeypatch.setattr(early_prompt_audit, "add_prompt_review", lambda *a, **k: seen.append(audit_models.current()))
    monkeypatch.setattr(early_prompt_audit, "save_step_report", lambda *a, **k: None)
    routes_post._v2_shot_continuity_audit(_request({"project": "demo", "source_step": source}))
    assert seen == [want, want]


def test_the_list_names_every_step_and_the_models_here(pd, monkeypatch):
    monkeypatch.setattr(llm, "local_llm_status", lambda: {"models": ["small:1", "koboldcpp/Big-Q4"], "reason": ""})
    _pick(18, "small:1")
    out = audit_models._v2_audit_models(_request(project="demo"))
    assert out["auto"] == "writer:1" and len(out["steps"]) == step_numbers.LAST
    assert out["steps"]["18"] == {"ai": True, "pick": "small:1"} and out["steps"]["2"] == {"ai": False, "pick": ""}
    assert out["models"] == [{"id": "small:1", "label": "small:1"},
                             {"id": "koboldcpp/Big-Q4", "label": "Big-Q4 (KoboldCpp)"}]
    assert audit_models._v2_audit_models(_request())["steps"]["18"]["pick"] == ""


def test_a_damaged_picks_file_means_automatic(pd):
    _pick(18, "small:1")
    f = pd / "step_models.json"
    for text in ("{broken", "[1, 2]"):
        f.write_text(text, encoding="utf-8")
        assert audit_models.pick(pd, 18) == ""


def test_the_page_places_the_list_when_a_step_is_opened():
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert "window.studioAuditModels.place()" in js[js.index("header.appendChild(wrap);"):][:200]
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert page.index("/static/js/studio_v2.js") < page.index("/static/js/audit_models.js")


@pytest.mark.skipif(not shutil.which("node") or not (ROOT / "tests/js/node_modules/jsdom").is_dir(), reason="needs node and jsdom")
def test_the_list_under_each_steps_model_pull_down():
    r = subprocess.run(["node", str(ROOT / "tests" / "js" / "auditmodels.js")], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout.strip().splitlines()[-1])
    two, shots, keys = d["first"]
    assert not two["disabled"] and two["value"] == "auto"
    assert two["options"] == ["Built-in checks (no AI)", "qwen4:latest", "qwen3.8:27b"]
    assert d["old"]["disabled"] and d["old"]["options"] == ["Built-in checks (no AI)"]
    assert shots["value"] == "auto" and shots["options"][0] == "Auto (qwen4:latest)" and not shots["disabled"]
    assert keys["value"] == "qwen3.8:27b"
    assert d["saved"] == [{"project": "demo", "step": "2audit", "model_id": "qwen3.8:27b"},
                          {"project": "demo", "step": "14audit", "model_id": "qwen3.8:27b"},
                          {"project": "demo", "step": "14audit", "model_id": "auto"},
                          {"project": "demo", "step": "18audit", "model_id": "qwen4:latest"}]
    assert not d["before"] and d["under"] == [True] * 3 and d["kept"] == "qwen4:latest"
    assert d["afterFail"] == "qwen3.8:27b" and "disk full" in d["alerts"][0]
    assert d["two"][1]["value"] == "gone:1b" and "gone:1b (not found)" in d["two"][1]["options"]
    assert d["two"][2]["value"] == "auto"
    assert d["back"][2]["value"] == "qwen3.8:27b"
    assert all(s["disabled"] for s in d["none"])


def test_the_studio_server_answers_the_list(server, monkeypatch):
    monkeypatch.setattr(llm, "local_llm_status", lambda: {"models": ["small:1"], "reason": ""})
    status, out = server.api("GET", "/api/v2_audit_models?project=")
    assert status == 200 and out["models"][0]["id"] == "small:1" and out["steps"]["18"]["ai"]
