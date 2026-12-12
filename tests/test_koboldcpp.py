"""KoboldCpp as Studio's local writer: model list, routing of koboldcpp/<name> models, start/stop, the Step 6 rewrite
using the chosen writer, the app button and the "local model ready" check. No real KoboldCpp is started."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bookkit  # noqa: E402
import external_tools  # noqa: E402
from local_runners import koboldcpp  # noqa: E402
from studio_app import adapt, llm, mcp_routes  # noqa: E402
from studio_app.api import HttpError, Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402


@pytest.fixture()
def kobold_home(tmp_path, monkeypatch):
    """A KoboldCpp install in a temp folder: the program, a model, a vision projector, and its own port."""
    home = tmp_path / "kobold"
    models = tmp_path / "llm"
    home.mkdir()
    models.mkdir()
    exe = home / "koboldcpp.exe"
    exe.write_bytes(b"")
    (models / "Writer-27B-Q4_K_M.gguf").write_bytes(b"x" * 2000)
    (models / "Small-4B-Q4.gguf").write_bytes(b"x" * 1000)
    (models / "mmproj-F16.gguf").write_bytes(b"x" * 3000)
    monkeypatch.setenv("KOBOLDCPP_BIN", str(exe))
    monkeypatch.setenv("KOBOLDCPP_MODELS", str(models))
    monkeypatch.setenv("KOBOLDCPP_PORT", "9")             # nothing answers there
    monkeypatch.setenv("KOBOLDCPP_IMAGE_MODELS", str(tmp_path / "image"))   # empty: the real image / music models are not seen
    monkeypatch.setenv("KOBOLDCPP_MUSIC_MODELS", str(tmp_path / "music"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setattr(koboldcpp, "home_dir", lambda: home)
    return SimpleNamespace(home=home, models=models, exe=exe)


def test_models_are_listed_largest_first_without_projectors(kobold_home):
    assert koboldcpp.model_names() == ["koboldcpp/Writer-27B-Q4_K_M", "koboldcpp/Small-4B-Q4"]
    assert koboldcpp.find_executable() == kobold_home.exe
    assert koboldcpp.is_kobold_model("koboldcpp/Small-4B-Q4") and not koboldcpp.is_kobold_model("gemma3:12b")
    assert koboldcpp._model_file("koboldcpp/") == kobold_home.models / "Writer-27B-Q4_K_M.gguf"
    with pytest.raises(koboldcpp.KoboldStartError, match="not found"):
        koboldcpp._model_file("koboldcpp/nope")
    assert koboldcpp.is_running() is False and koboldcpp.model_gb() == 0.0 and koboldcpp.stop() is False


def test_start_command_and_one_starter_at_a_time(kobold_home, monkeypatch):
    launched = []
    monkeypatch.setattr(koboldcpp, "_free_gpu_for_llm", lambda: launched.append("freed"))
    monkeypatch.setattr(koboldcpp.subprocess, "Popen", lambda argv, **kw: launched.append(argv) or SimpleNamespace(pid=77))
    res = koboldcpp.start("koboldcpp/Small-4B-Q4", wait=False)
    assert res == {"started": True, "pid": 77, "model": "koboldcpp/Small-4B-Q4"}
    argv = launched[1]
    assert launched[0] == "freed"                                     # Ollama / ComfyUI memory is freed first
    assert argv[:3] == [str(kobold_home.exe), "--model", str(kobold_home.models / "Small-4B-Q4.gguf")]
    assert argv[argv.index("--port") + 1] == "9" and argv[argv.index("--jinjathink") + 1] == "false" and "--usecuda" in argv
    assert koboldcpp._read_state()["pid"] == 77 and not (kobold_home.home / "starting.lock").exists()
    # another process is already starting it: this one does not start a second copy
    (kobold_home.home / "starting.lock").write_text("")
    launched.clear()
    assert koboldcpp.start("koboldcpp/Small-4B-Q4", wait=False)["started"] is False and launched == []


def test_ensure_running_starts_reuses_or_reloads(kobold_home, monkeypatch):
    calls = []
    loaded = {"name": ""}
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: loaded["name"])
    monkeypatch.setattr(koboldcpp, "start", lambda model=None, wait=True: calls.append(("start", model)) or loaded.update(name=model))
    monkeypatch.setattr(koboldcpp, "stop", lambda: calls.append(("stop",)) or loaded.update(name="") or True)
    assert koboldcpp.ensure_running("koboldcpp/Small-4B-Q4") == "http://127.0.0.1:9/v1/chat/completions"
    assert calls == [("start", "koboldcpp/Small-4B-Q4")]
    koboldcpp.ensure_running("koboldcpp/Small-4B-Q4")                  # already serving it
    koboldcpp.ensure_running("koboldcpp/")                             # any model will do
    assert len(calls) == 1
    koboldcpp.ensure_running("koboldcpp/Writer-27B-Q4_K_M")            # another model by name: reload
    assert calls[1:] == [("stop",), ("start", "koboldcpp/Writer-27B-Q4_K_M")]


def test_local_chat_sends_koboldcpp_models_to_koboldcpp(monkeypatch):
    sent = []
    monkeypatch.setattr(bookkit, "_chat", lambda url, h, msgs, model, max_tokens, *a: sent.append((url, model, max_tokens)) or "ok")
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: "http://127.0.0.1:5001/v1/chat/completions")
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/W")
    bookkit.local_chat([{"role": "user", "content": "hi"}], "koboldcpp/W")
    bookkit.local_chat([{"role": "user", "content": "hi"}], "gemma3:12b")
    assert sent[0] == ("http://127.0.0.1:5001/v1/chat/completions", "koboldcpp/W", koboldcpp.MIN_REPLY_TOKENS)
    assert sent[1] == (bookkit.LOCAL_LLM_URL, "gemma3:12b", bookkit.LOCAL_REPLY_TOKENS)   # room for a thinking model


def test_a_failed_start_is_not_retried(monkeypatch):
    tries = []

    def boom(model):
        tries.append(model)
        raise koboldcpp.KoboldStartError("KoboldCpp did not answer")

    monkeypatch.setattr(koboldcpp, "ensure_running", boom)
    with pytest.raises(koboldcpp.KoboldStartError):
        bookkit.llm_json("x", "y", model="koboldcpp/W", engine="local")
    assert len(tries) == 1


def test_reply_with_only_a_closing_think_tag():
    class _Resp:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self.body

    import json
    import urllib.request
    body = json.dumps({"choices": [{"message": {"content": "reasoning...</think>\n{\"a\": 1}"}}]}).encode()
    orig = urllib.request.urlopen
    urllib.request.urlopen = lambda req, timeout=0: _Resp(body)
    try:
        assert bookkit._chat("http://x/v1/chat/completions", {}, [], "m", 10, 0.5, 5, "test") == '{"a": 1}'
    finally:
        urllib.request.urlopen = orig


def test_ready_check_counts_koboldcpp_models(kobold_home, monkeypatch):
    monkeypatch.setenv("STUDIO_LOCAL_LLM", "1")
    monkeypatch.setattr(llm, "LOCAL_LLM_URL", "http://127.0.0.1:9/v1/chat/completions")       # no Ollama
    st = llm.local_llm_status(force=True)
    assert st["ready"] is True and st["models"] == ["koboldcpp/Writer-27B-Q4_K_M", "koboldcpp/Small-4B-Q4"]
    assert st["koboldcpp"]["installed"] is True
    monkeypatch.setenv("KOBOLDCPP_MODELS", str(kobold_home.home / "empty"))
    st = llm.local_llm_status(force=True)
    assert st["ready"] is False and "KoboldCpp" in st["reason"]
    llm._LOCAL_CACHE.update(at=0.0, value=None)


def test_app_list_and_open_button(kobold_home, monkeypatch, tmp_path):
    t = external_tools.detect_all_tools(repo_root=tmp_path)["by_id"]["koboldcpp"]
    assert t["installed"] and t["web"] and t["path"] == str(kobold_home.exe)
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: "http://127.0.0.1:9/v1/chat/completions")
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/Writer-27B-Q4_K_M")
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp"}))
    assert res["url"] == "http://127.0.0.1:9" and res["model"] == "koboldcpp/Writer-27B-Q4_K_M"

    def fail(model):
        raise koboldcpp.KoboldStartError("KoboldCpp stopped while loading the model")

    monkeypatch.setattr(koboldcpp, "ensure_running", fail)
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp"}))
    assert e.value.code == 400 and "stopped while loading" in str(e.value)


def test_screenplay_rewrite_uses_the_chosen_writer(tmp_path, monkeypatch):
    import adaptation as ad
    import screenplay as sp
    pd = tmp_path / "kb_demo"
    pd.mkdir()
    ad.save(pd, {"version": 1, "logline": "A fox and a panther.", "premise": "", "ending": "", "runtime_minutes": 1.0,
                 "clip_seconds": 4.0, "n_chapters": 1, "cut": [], "stale": False,
                 "acts": [{"name": "Act I", "purpose": "Setup", "share": 1.0, "seconds": 8, "first_chapter": 1, "last_chapter": 1}],
                 "scenes": [{"id": "S001", "act": "Act I", "title": "Field", "summary": "The fox sniffs.", "chapters": [1], "anchor": "",
                             "importance": 4.0, "keep": "full", "location": "field", "characters": ["FOX"], "time_of_day": "day",
                             "clips": 2, "seconds": 8}]})
    monkeypatch.setattr(adapt, "pdir", lambda slug, kind=None: pd)
    seen = []
    monkeypatch.setattr(bookkit, "llm_json", lambda prompt, system, model=None, engine="claude", validate=None, **k:
                        seen.append((engine, model)) or {"heading": "EXT. FIELD - DAY", "elements": [{"type": "action", "text": "The fox stops."}]})
    monkeypatch.setattr(sp, "save_scene", lambda *a, **k: None)
    import continuity_sync
    monkeypatch.setattr(continuity_sync, "sync_scene_edit", lambda *a, **k: {"updated_steps": [], "changes": [], "preserved": []})
    body = {"project": "kb_demo", "action": "rewrite_scene", "scene": "S001", "instructions": "tenser"}
    adapt.screenplay_edit({**body, "engine": "local", "claude_model": "koboldcpp/Writer-27B-Q4_K_M"})
    adapt.screenplay_edit(body)                                          # older pages send no writer: Claude, as before
    assert seen == [("local", "koboldcpp/Writer-27B-Q4_K_M"), ("claude", None)]
    with pytest.raises(PlanError, match="engine must be"):
        adapt.screenplay_edit({**body, "engine": "bash"})
    with pytest.raises(PlanError, match="model name"):
        adapt.screenplay_edit({**body, "engine": "local", "claude_model": "x; rm -rf"})


def _book_with_screenplay(tmp_path):
    import adaptation as ad
    import screenplay as sp
    pd = tmp_path / "kb_story"
    pd.mkdir()
    ad.save(pd, {"version": 1, "logline": "A fox outwits a panther.", "premise": "", "ending": "", "runtime_minutes": 1.0,
                 "clip_seconds": 4.0, "n_chapters": 1, "cut": [], "stale": False,
                 "acts": [{"name": "Act I", "purpose": "Setup", "share": 1.0, "seconds": 8, "first_chapter": 1, "last_chapter": 1}],
                 "scenes": [{"id": "S001", "act": "Act I", "title": "Field", "summary": "The fox sniffs.", "chapters": [1], "anchor": "",
                             "importance": 4.0, "keep": "full", "location": "field", "characters": ["FOX", "PANTHER"],
                             "time_of_day": "day", "clips": 2, "seconds": 8}]})
    sp.save_scene(pd, "S001", {"heading": "EXT. FIELD - DAY", "elements": [
        {"type": "action", "text": "The fox stops — ears up."}, {"type": "dialogue", "character": "FOX", "text": "Who's there?"}]}, edited=False)
    return pd


def test_the_screenplay_becomes_a_kobold_story_link(tmp_path):
    import base64
    import json
    import lzma
    title, story = koboldcpp.story_for(_book_with_screenplay(tmp_path))
    assert title == "Kb Story" and story["gamestarted"] is True and story["actions"] == []
    assert "EXT. FIELD - DAY #1#" in story["prompt"] and "FOX\nWho's there?" in story["prompt"]
    assert "A fox outwits a panther." in story["memory"] and "FOX, PANTHER" in story["memory"]
    code = koboldcpp.share_code(story)
    assert set(code) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))
    assert raw[0] == 0x5D                                             # LZMA "alone" header, as KoboldAI Lite's decoder reads it
    assert json.loads(lzma.decompress(raw, format=lzma.FORMAT_ALONE)) == story


def test_open_story_by_link_or_by_preload(tmp_path, monkeypatch):
    pd = _book_with_screenplay(tmp_path)
    calls = []
    monkeypatch.setattr(koboldcpp, "base_url", lambda: "http://127.0.0.1:9")
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: calls.append(("ensure", model)))
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/W")
    monkeypatch.setattr(koboldcpp, "is_running", lambda timeout=1.5: True)
    monkeypatch.setattr(koboldcpp, "stop", lambda: calls.append(("stop",)) or True)
    monkeypatch.setattr(koboldcpp, "start", lambda model=None, wait=True, preload=None: calls.append(("start", model, preload)))
    r = koboldcpp.open_story(pd)
    saved = pd / "exports" / "screenplay_kobold.json"
    assert r["how"] == "link" and r["url"].startswith("http://127.0.0.1:9/?s=") and r["file"] == saved.name
    assert calls == [("ensure", "koboldcpp/")] and "EXT. FIELD - DAY" in saved.read_text(encoding="utf-8")
    calls.clear()
    monkeypatch.setattr(koboldcpp, "LINK_MAX", 10)                   # too long for a link: restart with the story preloaded
    r = koboldcpp.open_story(pd)
    assert r == {"url": "http://127.0.0.1:9/", "title": "Kb Story", "file": saved.name, "how": "preload"}
    assert calls == [("stop",), ("start", "koboldcpp/W", saved)]
    exe = Path("koboldcpp.exe")
    assert koboldcpp._argv(exe, Path("m.gguf"), saved)[-2:] == ["--preloadstory", str(saved)]


def test_open_button_sends_the_project(tmp_path, monkeypatch, kobold_home):
    import layout
    pd = _book_with_screenplay(tmp_path)
    monkeypatch.setattr(layout, "find_dir", lambda slug, kind=None: pd if slug == "kb_story" else tmp_path / "none")
    monkeypatch.setattr(koboldcpp, "open_story", lambda d: {"url": "http://127.0.0.1:9/?s=abc", "title": "Kb Story",
                                                             "file": "screenplay_kobold.json", "how": "link"})
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/W")
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp", "project": "kb_story"}))
    assert res["url"] == "http://127.0.0.1:9/?s=abc" and res["title"] == "Kb Story" and res["how"] == "link"
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp", "project": "../x"}))
    assert e.value.code == 400

    def no_screenplay(d):
        raise ValueError("there is no screenplay yet")

    started = []
    monkeypatch.setattr(koboldcpp, "open_story", no_screenplay)
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: started.append(model))
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp", "project": "kb_story"}))
    assert res["url"] == koboldcpp.base_url() and res["title"] == "" and started == ["koboldcpp/"]


def test_close_button_route(monkeypatch, kobold_home, tmp_path):
    state = {"running": True, "stops": True}
    monkeypatch.setattr(koboldcpp, "is_running", lambda timeout=1.5: state["running"])
    monkeypatch.setattr(koboldcpp, "stop", lambda: state.update(running=not state["stops"]) or state["stops"])
    route = mcp_routes.api_koboldcpp_close
    assert route(Request(body={})) == {"status": "ok", "closed": True, "running": False}
    assert route(Request(body={}))["closed"] is False                  # not running any more: nothing to close
    state.update(running=True, stops=False)
    with pytest.raises(HttpError) as e:
        route(Request(body={}))
    assert e.value.code == 500 and "Task Manager" in str(e.value)
    # the app list says whether it is running, so the page shows the Close button only then
    state.update(running=True)
    assert external_tools.detect_all_tools(repo_root=tmp_path)["by_id"]["koboldcpp"]["running"] is True
    state.update(running=False)
    assert external_tools.detect_all_tools(repo_root=tmp_path)["by_id"]["koboldcpp"]["running"] is False


def test_llama_cpp_chat_gets_the_screenplay_as_its_first_message(tmp_path, monkeypatch):
    import urllib.parse
    pd = _book_with_screenplay(tmp_path)
    started = []
    monkeypatch.setattr(koboldcpp, "base_url", lambda: "http://127.0.0.1:9")
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: started.append(model))
    r = koboldcpp.open_chat(pd)
    assert r["how"] == "message" and r["file"] == "screenplay.fountain" and started == ["koboldcpp/"]
    assert r["url"].startswith("http://127.0.0.1:9/lcpp/?q=") and r["url"].endswith("#/")    # the page's hash routes keep ?q before #
    msg = urllib.parse.parse_qs(urllib.parse.urlsplit(r["url"]).query)["q"][0]
    assert msg.startswith('This is the screenplay of "Kb Story"') and "(1 scenes)" in msg and "one line only" in msg
    assert "EXT. FIELD - DAY #1#" in msg and "—" in msg                          # the whole screenplay, unicode intact
    assert (pd / "exports" / "screenplay.fountain").is_file()                          # what to attach when it is too long
    monkeypatch.setattr(koboldcpp, "LINK_MAX", 10)
    r = koboldcpp.open_chat(pd)
    assert r == {"url": "http://127.0.0.1:9/lcpp/?new_chat=true#/", "title": "Kb Story", "file": "screenplay.fountain", "how": "attach"}


def test_llama_cpp_chat_button_route(tmp_path, monkeypatch, kobold_home):
    import layout
    pd = _book_with_screenplay(tmp_path)
    monkeypatch.setattr(layout, "find_dir", lambda slug, kind=None: pd)
    monkeypatch.setattr(koboldcpp, "open_chat", lambda d: {"url": "http://127.0.0.1:9/lcpp/?q=x#/", "title": "Kb Story",
                                                            "file": "screenplay.fountain", "how": "message"})
    monkeypatch.setattr(koboldcpp, "open_story", lambda d: pytest.fail("the chat button must not open KoboldAI Lite"))
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/W")
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp_chat", "project": "kb_story"}))
    assert res["tool"] == "koboldcpp_chat" and res["url"] == "http://127.0.0.1:9/lcpp/?q=x#/" and res["how"] == "message"
    monkeypatch.setattr(koboldcpp, "ensure_running", lambda model: None)
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp_chat"}))           # no project: the empty chat page
    assert res["url"] == koboldcpp.base_url() + "/lcpp/" and res["title"] == ""


# ------------------------------------------------------------------------------------------- Stable UI and Music UI modes
def _mode_files(tmp_path):
    img, mus = tmp_path / "image", tmp_path / "music"
    img.mkdir(exist_ok=True)
    mus.mkdir(exist_ok=True)
    for f in ("z_image_turbo-Q4_K.gguf", "Qwen3-4B-Instruct-2507-UD-Q4_K_XL.gguf", "ae.safetensors"):
        (img / f).write_bytes(b"x" * 100)
    for f in ("acestep-5Hz-lm-4B-BF16.gguf", "Ace-Qwen3-Embedding-0.6B-BF16.gguf", "acestep-v15-xl-sftturbo50-Q8_0.gguf"):
        (mus / f).write_bytes(b"x" * 100)
    return img, mus


def test_modes_need_their_files_and_start_without_the_writer(kobold_home, monkeypatch, tmp_path):
    assert koboldcpp.mode_ready("image") is False and koboldcpp.mode_ready("music") is False
    img, mus = _mode_files(tmp_path)
    assert koboldcpp.mode_ready("image") is True
    with pytest.raises(koboldcpp.KoboldStartError, match="musicvae"):             # the VAE is still missing
        koboldcpp.files_for("music")
    (mus / "ace-vae-BF16.gguf").write_bytes(b"x" * 100)
    assert koboldcpp.mode_ready("music") is True
    launched = []
    monkeypatch.setattr(koboldcpp, "_free_gpu_for_llm", lambda: None)
    monkeypatch.setattr(koboldcpp.subprocess, "Popen", lambda argv, **kw: launched.append(argv) or SimpleNamespace(pid=78))
    res = koboldcpp.start(mode="image", wait=False)
    assert res["started"] and res["model"] == "image:z_image_turbo-Q4_K"
    argv = launched[0]
    assert "--model" not in argv and "--jinja" not in argv                         # no language model in image mode
    assert argv[argv.index("--sdmodel") + 1] == str(img / "z_image_turbo-Q4_K.gguf")
    assert argv[argv.index("--sdvae") + 1] == str(img / "ae.safetensors") and "--sdllm" in argv
    assert koboldcpp._read_state()["mode"] == "image"
    koboldcpp.start(mode="music", wait=False)
    argv = launched[1]
    assert {"--musicllm", "--musicembeddings", "--musicdiffusion", "--musicvae", "--musiclowvram"} <= set(argv)
    with pytest.raises(koboldcpp.KoboldStartError, match="unknown"):
        koboldcpp.start(mode="video", wait=False)


def test_running_mode_and_memory(kobold_home, monkeypatch):
    info = {"result": "KoboldCpp", "llm": False, "txt2img": True, "music": False}
    monkeypatch.setattr(koboldcpp, "_get_json", lambda url, timeout: info)
    assert koboldcpp.running_mode() == "image" and koboldcpp.is_running()
    koboldcpp._write_state({"mode": "image", "gb": 9.5})
    assert koboldcpp.model_gb() == 9.5                                              # recorded when the mode started
    info.update(txt2img=False, music=True)
    assert koboldcpp.running_mode() == "music"
    monkeypatch.setattr(koboldcpp, "_get_json", lambda url, timeout: {"result": "SomethingElse"})
    assert koboldcpp.running_mode() == "" and not koboldcpp.is_running()           # another server on the port does not count


def test_ensure_mode_switches_and_the_writer_comes_back(kobold_home, monkeypatch, tmp_path):
    _mode_files(tmp_path)
    (tmp_path / "music" / "ace-vae-BF16.gguf").write_bytes(b"x")
    state = {"mode": "writer"}
    calls = []
    monkeypatch.setattr(koboldcpp, "base_url", lambda: "http://127.0.0.1:9")
    monkeypatch.setattr(koboldcpp, "running_mode", lambda timeout=1.5: state["mode"])
    monkeypatch.setattr(koboldcpp, "is_running", lambda timeout=1.5: bool(state["mode"]))
    monkeypatch.setattr(koboldcpp, "loaded_model", lambda timeout=1.5: "koboldcpp/W" if state["mode"] == "writer" else "")
    monkeypatch.setattr(koboldcpp, "stop", lambda: calls.append("stop") or state.update(mode="") or True)
    def fake_start(model=None, wait=True, timeout=0, preload=None, mode="writer"):
        calls.append(f"start {mode}")
        state["mode"] = mode
    monkeypatch.setattr(koboldcpp, "start", fake_start)
    assert koboldcpp.ensure_mode("image") == "http://127.0.0.1:9/sdui"
    assert calls == ["stop", "start image"]
    assert koboldcpp.ensure_mode("image") == "http://127.0.0.1:9/sdui" and len(calls) == 2   # already in image mode
    assert koboldcpp.ensure_mode("music") == "http://127.0.0.1:9/musicui"
    assert calls[2:] == ["stop", "start music"]
    koboldcpp.ensure_running("koboldcpp/")                                          # the next writing request
    assert calls[4:] == ["stop", "start writer"] and state["mode"] == "writer"


def test_missing_mode_files_close_nothing(kobold_home, monkeypatch):
    monkeypatch.setattr(koboldcpp, "stop", lambda: pytest.fail("must not close the writer when the mode cannot start"))
    with pytest.raises(koboldcpp.KoboldStartError, match="image mode is missing"):
        koboldcpp.ensure_mode("image")


def test_stable_ui_and_music_ui_routes(kobold_home, monkeypatch):
    monkeypatch.setattr(koboldcpp, "ensure_mode", lambda mode: f"http://127.0.0.1:9/{'sdui' if mode == 'image' else 'musicui'}")
    for tool, url, how in (("koboldcpp_image", "http://127.0.0.1:9/sdui", "image"), ("koboldcpp_music", "http://127.0.0.1:9/musicui", "music")):
        res = mcp_routes.api_external_tools_launch(Request(body={"tool": tool}))
        assert res["url"] == url and res["tool"] == tool and res["how"] == how and res["launched"]
    def fail(mode):
        raise koboldcpp.KoboldStartError("KoboldCpp's music mode is missing musicvae")
    monkeypatch.setattr(koboldcpp, "ensure_mode", fail)
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "koboldcpp_music"}))
    assert e.value.code == 400 and "musicvae" in str(e.value)


def test_app_list_says_which_modes_are_ready(kobold_home, monkeypatch, tmp_path):
    monkeypatch.setattr(koboldcpp, "is_running", lambda timeout=1.5: False)
    _mode_files(tmp_path)
    kb = next(t for t in external_tools.detect_all_tools()["tools"] if t["id"] == "koboldcpp")
    assert kb["image_ready"] is True and kb["music_ready"] is False
