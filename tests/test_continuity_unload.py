"""Step 08 leaves no model in memory when it is done (no model runs, nothing is closed)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import continuity_book as cb  # noqa: E402
import layout  # noqa: E402
from local_runners import gpu_lease, koboldcpp  # noqa: E402


@pytest.fixture
def models(tmp_path, monkeypatch):
    did = []
    state = {"kobold": False, "did": did, "fail": False}

    class Manager:
        def ollama_ps(self):
            return ["qwen3.8:27b", "qwen2.5vl:7b"], 26.0, None

        def evict_ollama(self, names):
            did.append(("ollama", *names))

    def stop():
        did.append("kobold closed")
        state["kobold"] = False
        return True

    def write(_pdir, _ask, *, run_ai_audit=False, written=None):
        state["kobold"] = True                                # the step's own writer loads
        if state["fail"]:
            raise RuntimeError("no reply")
        if written:
            written()
        did.append("records")
        return {"characters": [], "locations": [], "props": []}

    monkeypatch.setattr(gpu_lease, "get_default_manager", lambda: Manager())
    monkeypatch.setattr(koboldcpp, "is_running", lambda *_a, **_k: state["kobold"])
    monkeypatch.setattr(koboldcpp, "stop", stop)
    monkeypatch.setattr(layout, "project_dir", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr(cb, "write", write)
    return state


OLLAMA = ("ollama", "qwen3.8:27b", "qwen2.5vl:7b")


def test_kobold_closes_before_the_records_and_ollama_unloads_at_the_end(models):
    assert cb.main(["x", "--engine", "local"]) == 0
    assert models["did"] == ["kobold closed", "records", OLLAMA]


def test_a_kobold_that_was_open_before_stays(models):
    models["kobold"] = True
    assert cb.main(["x", "--engine", "local"]) == 0
    assert models["did"] == ["records", OLLAMA]


def test_models_are_unloaded_after_a_failure_too(models):
    models["fail"] = True
    assert cb.main(["x", "--engine", "local"]) == 1
    assert models["did"] == ["kobold closed", OLLAMA]


def test_a_test_run_touches_no_model(models):
    assert cb.main(["x", "--engine", "fake"]) == 0
    assert models["did"] == ["records"]
