"""Studio is local-first: no story text or picture goes to a cloud AI (Claude, Codex, Hugging Face, Gemini) unless the user
picked that engine, or set STUDIO_ALLOW_CLOUD_AI=1. Every test here runs with the network closed except for this
computer, so a hidden cloud call fails the test instead of passing quietly."""
import re
import socket
from pathlib import Path

import pytest

import bookkit
import run_gemini_omni
from studio_app import early_prompt_audit, reference_prompts, routes_post, set_vision_sync, shot_continuity_audit, steps

ROOT = Path(__file__).resolve().parents[1]
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class CloudCall(AssertionError):
    pass


@pytest.fixture
def offline(monkeypatch):
    """Only this computer can be reached; a saved Gemini key is present (as on the owner's computer). Every attempt to
    reach another computer is recorded and fails the test at the end, even when the code under test catches the error."""
    attempts: list[str] = []
    real_connect = socket.socket.connect

    def connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if str(host) not in LOCAL_HOSTS:
            attempts.append(str(host))
            raise CloudCall(f"a connection to {host} left this computer")
        return real_connect(self, address)

    def create_connection(address, *a, **k):
        if str(address[0]) not in LOCAL_HOSTS:
            attempts.append(str(address[0]))
            raise CloudCall(f"a connection to {address[0]} left this computer")
        raise OSError("no local server in the tests")

    def getaddrinfo(host, *a, **k):
        if str(host) not in LOCAL_HOSTS:
            attempts.append(str(host))
            raise CloudCall(f"{host} was looked up")
        return real_getaddrinfo(host, *a, **k)

    real_getaddrinfo = socket.getaddrinfo
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.delenv("STUDIO_ALLOW_CLOUD_AI", raising=False)
    monkeypatch.setattr(run_gemini_omni, "get_gemini_api_key", lambda *a, **k: "saved-key")
    # The local models are not running in the tests: they give no answer.
    monkeypatch.setattr(set_vision_sync, "_call_ollama_vision_json", lambda *a, **k: ({}, ""))
    monkeypatch.setattr(bookkit, "default_local_model", lambda: "")
    monkeypatch.setattr(bookkit, "free_gpu_for_writer", lambda *a, **k: None, raising=False)
    yield attempts
    assert attempts == [], f"Studio tried to reach {sorted(set(attempts))}"


def test_cloud_fallback_is_off_unless_the_user_turns_it_on(monkeypatch):
    monkeypatch.delenv("STUDIO_ALLOW_CLOUD_AI", raising=False)
    assert bookkit.cloud_fallback_allowed() is False
    for on in ("1", "true", "yes", "on"):
        monkeypatch.setenv("STUDIO_ALLOW_CLOUD_AI", on)
        assert bookkit.cloud_fallback_allowed() is True


def test_a_request_without_an_engine_runs_locally_even_when_the_local_writer_is_not_ready(monkeypatch):
    from studio_app import llm
    monkeypatch.delenv("STUDIO_DEFAULT_ENGINE", raising=False)
    monkeypatch.delenv("STUDIO_ALLOW_CLOUD_AI", raising=False)
    monkeypatch.setattr(llm, "local_llm_status", lambda *a, **k: {"ready": False})
    assert steps.default_engine() == "local"
    assert steps.requested_engine({}) == "local"
    assert steps.requested_engine({"engine": "claude"}) == "claude"      # a cloud engine the user picked still runs
    monkeypatch.setenv("STUDIO_ALLOW_CLOUD_AI", "1")
    assert steps.default_engine() == "claude"                            # the old fallback, only when allowed


def test_the_gemini_vision_fallback_sends_nothing(offline):
    assert set_vision_sync._call_gemini_vision_json("describe", None) == ({}, "")


def test_a_set_picture_the_local_model_cannot_read_is_not_sent_to_gemini(offline, tmp_path):
    png = tmp_path / "set.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 300)
    out = set_vision_sync.describe_set_image(png, "Bridge")
    assert out["ok"] is False and "local vision model" in out["error"] and "GEMINI" not in out["error"]


def test_a_reference_picture_is_not_sent_to_gemini(offline, tmp_path):
    png = tmp_path / "ref.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 300)
    out = reference_prompts.describe(png, subject="Tommy")
    assert out["ok"] is False and out["error"] == reference_prompts.NO_ENGINE


def test_the_shot_audit_is_not_sent_to_gemini(offline):
    scene = {"id": "S001", "shots": [{"id": "S001-01", "composition": "Tommy on the couch"},
                                     {"id": "S001-02", "composition": "Judah by the box"}]}
    fixes, engine = shot_continuity_audit.audit_scene_shots_llm(scene)
    assert fixes == [] and engine == ""


def test_the_early_prompt_audit_falls_back_to_the_built_in_checks(offline, monkeypatch):
    monkeypatch.delenv("NEON_SKIP_EARLY_AUDIT_LLM", raising=False)
    assert early_prompt_audit._call_ai_json("check this", timeout=1) == ({}, "deterministic")


def test_locking_a_keyframe_merges_its_edits_without_gemini(offline):
    out = routes_post._merge_edits_into_prompt("Tommy waves on the bridge.", ["make the shirt brown"])
    assert out == "Tommy waves on the bridge. Refinements: make the shirt brown."


def test_no_command_line_tool_defaults_to_a_cloud_writer():
    scripts = ROOT / "scripts"
    bad = [p.name for p in scripts.rglob("*.py")
           if re.search(r'add_argument\("--engine",\s*default="(claude|fcc-claude|codex|fcc-codex|hf)"', p.read_text(encoding="utf-8", errors="replace"))]
    assert bad == []


def test_no_web_page_call_falls_back_to_claude():
    js = ROOT / "web" / "static" / "js"
    bad = [f"{p.name}: {m.group(0)}" for p in js.glob("*.js")
           for m in re.finditer(r'\|\|\s*"claude"|engine:\s*"claude",\s*claude_model:\s*"sonnet"', p.read_text(encoding="utf-8"))]
    assert bad == []
