"""App buttons under the step headings: external_tools.gui_executable / project_file_for, the launch route with a
project and with ComfyUI, the bars in index.html, and web/static/js/step_apps.js in jsdom."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import external_tools
from studio_app import mcp_routes
from studio_app.api import HttpError, Request

ROOT = Path(__file__).resolve().parent.parent
JS = Path(__file__).resolve().parent / "js"
EXPECTED = {2: "krita,darktable,koboldcpp_image", 8: "trelby,koboldcpp,koboldcpp_chat", 10: "krita,koboldcpp_image",
            11: "krita,koboldcpp_image", 12: "blender,krita", 13: "blender,krita,koboldcpp_image",
            14: "blender,krita,koboldcpp_chat", 16: "audacity", 17: "audacity,koboldcpp_music",
            18: "krita,blender,comfyui,koboldcpp_image,koboldcpp_chat", 19: "comfyui", 20: "kdenlive",
            21: "kdenlive,subtitle_edit", 22: "audacity", 23: "kdenlive,subtitle_edit,handbrake"}


def test_gui_executable(tmp_path):
    cli = tmp_path / "HandBrakeCLI.exe"
    cli.write_text("")
    if sys.platform == "win32":
        os.environ.setdefault("ProgramFiles", str(tmp_path / "none"))
    assert external_tools.gui_executable("handbrake", cli) is None or external_tools.gui_executable("handbrake", cli).name.lower().startswith("handbrake")
    gui = tmp_path / ("HandBrake.exe" if sys.platform == "win32" else "ghb")
    gui.write_text("")
    assert external_tools.gui_executable("handbrake", cli) == gui
    dt = tmp_path / "darktable-cli.exe"
    dt.write_text("")
    assert external_tools.gui_executable("darktable", dt) is None
    (tmp_path / ("darktable.exe" if sys.platform == "win32" else "darktable")).write_text("")
    assert external_tools.gui_executable("darktable", dt).stem == "darktable"
    blender = tmp_path / "blender.exe"
    assert external_tools.gui_executable("blender", blender) is None          # not on disk
    blender.write_text("")
    assert external_tools.gui_executable("blender", blender) == blender
    assert external_tools.gui_executable("blender", "") is None


def test_project_file_for(tmp_path):
    proj = tmp_path / "proj"
    (proj / "exports").mkdir(parents=True)
    old = proj / "exports" / "previs_s001.blend"
    new = proj / "exports" / "previs_s009.blend"
    old.write_text("a")
    new.write_text("b")
    os.utime(old, (time.time() - 100, time.time() - 100))
    (proj / ".cache").mkdir()
    (proj / ".cache" / "newest.blend").write_text("c")                       # hidden folder: ignored
    assert external_tools.project_file_for("blender", proj) == new.resolve()
    (proj / "exports" / "screenplay.trelby").write_text("x")
    assert external_tools.project_file_for("trelby", proj).name == "screenplay.trelby"
    assert external_tools.project_file_for("kdenlive", proj) is None
    assert external_tools.project_file_for("krita", proj) is None              # opens empty: no file kind
    assert external_tools.project_file_for("blender", None) is None
    outside = tmp_path / "outside.blend"
    outside.write_text("z")
    try:
        (proj / "link.blend").symlink_to(outside)
    except (OSError, NotImplementedError):
        return                                                                  # no symlink rights (Windows)
    os.utime(outside, None)
    assert external_tools.project_file_for("blender", proj) == new.resolve()   # a link out of the project is ignored


def _touch(p: Path, age_s: float = 0.0, data: bytes = b"\x89PNG" + b"x" * 300) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    t = time.time() - age_s
    os.utime(p, (t, t))
    return p


def test_each_step_opens_its_own_file(tmp_path):
    proj = tmp_path / "proj"
    sf = external_tools.step_file_for
    # Step 11 Cast: the newest front view, before the imported photos
    _touch(proj / "assets" / "cast_refs" / "fox_ref.png")
    front = _touch(proj / "assets" / "turnarounds" / "fox_front.png", 50)
    _touch(proj / "assets" / "turnarounds" / "fox_profile.png")
    assert sf("krita", 10, proj) == front.resolve()
    # Step 12: the 3-panel sheet; Step 13: the newest set; Step 18: the newest keyframe (not a hybrid pass)
    sheet = _touch(proj / "assets" / "turnarounds" / "fox_sheet.png", 80)
    assert sf("krita", 11, proj) == sheet.resolve()
    _touch(proj / "assets" / "sets" / "burrow.png", 60)
    field = _touch(proj / "assets" / "sets" / "field.png", 5)
    assert sf("krita", 12, proj) == field.resolve()
    kf = _touch(proj / "keyframes" / "S002-04.png", 3)
    _touch(proj / "keyframes" / "S002-05_pass1.png")
    assert sf("krita", 18, proj) == kf.resolve()
    # Step 17: the newer of the score and the foley master; Step 22: the master mix
    _touch(proj / "audio" / "score" / "score_master.wav", 40)
    foley = _touch(proj / "audio" / "foley" / "foley_master.wav", 10)
    mix = _touch(proj / "audio" / "mix" / "master_mix.wav", 90)
    _touch(proj / "audio" / "mix" / "stem_test.wav")
    assert sf("audacity", 17, proj) == foley.resolve() and sf("audacity", 22, proj) == mix.resolve()
    assert sf("audacity", 16, proj) is None                                  # no dialogue rendered yet: Audacity opens empty
    # Step 14 Blender: the previs scene; HandBrake on Step 23: the film
    blend = _touch(proj / "exports" / "previs_s002.blend")
    assert sf("blender", 13, proj) == blend.resolve()
    film = _touch(proj / "films" / "master_cut.mp4")
    assert sf("handbrake", 23, proj) == film.resolve()
    # no step (an older page): the app's newest file anywhere in the project, as before
    assert sf("blender", None, proj) == blend.resolve()
    assert sf("krita", None, proj) is None
    assert sf("krita", 9, None) is None


def test_trelby_gets_the_screenplay_as_a_trelby_file(tmp_path, monkeypatch):
    import screenplay_export
    proj = tmp_path / "proj"
    scene = _touch(proj / "screenplay" / "scene-001.json", 100, b"{}")
    made = []

    def fake_export(pdir, formats):
        made.append(formats)
        out = pdir / "exports" / "screenplay.trelby"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\xef\xbb\xbf#Version 3\n#Start-Script \n.\\INT. ROOM - DAY\n")
        return [out]
    monkeypatch.setattr(screenplay_export, "export", fake_export)
    f = external_tools.step_file_for("trelby", 8, proj)
    assert f == proj / "exports" / "screenplay.trelby" and made == [("trelby",)]
    assert external_tools.step_file_for("trelby", 8, proj) == f and len(made) == 1     # nothing changed: not written again
    os.utime(scene, None)                                                              # the screenplay was edited in Studio
    t = time.time() - 30
    os.utime(f, (t, t))
    stamps = json.loads((proj / "exports" / ".studio_made.json").read_text())
    stamps["screenplay.trelby"] = f.stat().st_mtime_ns                                # (as if Studio wrote it 30 s ago)
    (proj / "exports" / ".studio_made.json").write_text(json.dumps(stamps))
    external_tools.step_file_for("trelby", 8, proj)
    assert len(made) == 2                                                              # written again from the new screenplay
    f.write_bytes(f.read_bytes() + b".Saved in Trelby.\n")                             # the person saved it in Trelby
    os.utime(scene, None)
    assert external_tools.step_file_for("trelby", 8, proj) == f and len(made) == 2     # their file is opened, never overwritten
    assert f.read_bytes().endswith(b".Saved in Trelby.\n")


def test_kdenlive_gets_a_fresh_timeline(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    clip = _touch(proj / "videos" / "S001-01.mp4", 100, b"mp4")
    calls = []

    def fake_export(pdir, slug, **kw):
        calls.append(slug)
        out = pdir / "exports" / f"{slug}.kdenlive"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("<mlt/>", encoding="utf-8")
        return {"kdenlive_path": out}
    monkeypatch.setattr(external_tools, "export_otio_and_kdenlive", fake_export)
    f = external_tools.step_file_for("kdenlive", 21, proj, "demo")
    assert f.name == "demo.kdenlive" and calls == ["demo"]
    assert external_tools.step_file_for("kdenlive", 23, proj, "demo") == f and calls == ["demo"]

    def broken(pdir, slug, **kw):
        raise RuntimeError("no clips")
    monkeypatch.setattr(external_tools, "export_otio_and_kdenlive", broken)
    f.unlink()
    os.utime(clip, None)
    assert external_tools.step_file_for("kdenlive", 20, proj, "demo") is None          # could not be made: Kdenlive opens empty


@pytest.fixture
def fake_tools(tmp_path, monkeypatch):
    """Blender installed, HandBrake CLI only; Popen recorded."""
    blender = tmp_path / "blender.exe"
    blender.write_text("")
    cli = tmp_path / "HandBrakeCLI.exe"
    cli.write_text("")
    by_id = {
        "blender": {"id": "blender", "name": "Blender", "installed": True, "path": str(blender), "launchable": True},
        "handbrake": {"id": "handbrake", "name": "HandBrake", "installed": True, "path": str(cli), "launchable": True},
    }
    monkeypatch.setattr(external_tools, "detect_all_tools", lambda *a, **k: {"by_id": by_id, "tools": list(by_id.values())})
    monkeypatch.setattr(external_tools, "_win_program_roots", lambda: [])
    calls = []
    monkeypatch.setattr(external_tools.subprocess, "Popen", lambda argv, **kw: calls.append(list(argv)) or SimpleNamespace(pid=7))
    return SimpleNamespace(blender=blender, calls=calls)


def test_launch_route_opens_the_projects_file(fake_tools, book):
    blend = book / "exports" / "previs_s003.blend"
    blend.parent.mkdir(parents=True, exist_ok=True)
    blend.write_text("x")
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "blender", "project": "demo"}))
    assert res["launched"] and res["file"] == "previs_s003.blend"
    assert fake_tools.calls[-1] == [str(fake_tools.blender), str(blend.resolve())]
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "blender"}))      # no project: just the app
    assert res["file"] == "" and fake_tools.calls[-1] == [str(fake_tools.blender)]
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "blender", "project": "../x"}))
    assert e.value.code == 400
    # with the step: the file of that step (Step 14, the previs scene)
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "blender", "project": "demo", "step": 14}))
    assert res["file"] == "previs_s003.blend" and fake_tools.calls[-1][-1] == str(blend.resolve())
    for bad in ("x", 0, 99):
        with pytest.raises(HttpError) as e:
            mcp_routes.api_external_tools_launch(Request(body={"tool": "blender", "project": "demo", "step": bad}))
        assert e.value.code == 400


def test_cli_only_install_is_refused(fake_tools):
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "handbrake"}))
    assert e.value.code == 400 and "command-line" in str(e.value)
    assert fake_tools.calls == []


def test_comfyui_route(monkeypatch):
    import local_runners.comfyui_lifecycle as lc
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return {"status": "started", "url": "http://127.0.0.1:8188", "ready": True}
    monkeypatch.setattr(lc, "ensure_comfyui_started", fake)
    res = mcp_routes.api_external_tools_launch(Request(body={"tool": "comfyui"}))
    assert res["url"] == "http://127.0.0.1:8188" and res["web"] and seen["wait_ready_s"] > 0
    monkeypatch.setattr(lc, "ensure_comfyui_started", lambda **kw: {"status": "not_installed", "ready": False})
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "comfyui"}))
    assert e.value.code == 400
    monkeypatch.setattr(lc, "ensure_comfyui_started", lambda **kw: {"status": "exited_early", "ready": False})
    with pytest.raises(HttpError) as e:
        mcp_routes.api_external_tools_launch(Request(body={"tool": "comfyui"}))
    assert e.value.code == 503 and "exited_early" in str(e.value)


def test_detection_reports_gui_and_web(tmp_path):
    res = external_tools.detect_all_tools(repo_root=tmp_path)
    for t in res["tools"]:
        assert "gui" in t
        assert not t["gui"] or t["launchable"]
    assert "web" in res["by_id"]["comfyui"]


def test_bars_in_the_page():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert html.count('src="/static/js/step_apps.js"') == 1
    found = {}
    for m in re.finditer(r'<div class="v2-app-bar" role="toolbar" aria-label="Open an app for step (\d+)" data-step="(\d+)" data-apps="([a-z_,]+)" hidden></div>', html):
        n = int(m.group(1))
        assert m.group(2) == m.group(1)                                          # the button tells the server its step
        found[n] = m.group(3)
        # inside its own step panel, right after the heading block
        panel = html.rindex('<section class="step-panel"', 0, m.start())
        assert f'data-step="{n}"' in html[panel:panel + 120]
    assert found == EXPECTED
    known = {"blender", "krita", "darktable", "trelby", "audacity", "kdenlive", "subtitle_edit", "handbrake", "comfyui", "koboldcpp", "koboldcpp_chat",
             "koboldcpp_image", "koboldcpp_music"}
    assert html.count('src="/static/js/prompt_chat.js"') == 1
    for n in (14, 18):                                                        # the paste box sits in its step, after the app bar
        box = html.index(f'<details class="v2-chat-paste" data-step="{n}">')
        bar = html.index(f'data-step="{n}" data-apps=')
        assert bar < box and html.rindex('<section class="step-panel"', 0, box) == html.rindex('<section class="step-panel"', 0, bar)
        assert f'<label class="f" for="chatPaste{n}">' in html and f'id="chatPaste{n}"' in html
    assert set(",".join(EXPECTED.values()).split(",")) <= known
    js = (ROOT / "web" / "static" / "js" / "step_apps.js").read_text(encoding="utf-8")
    for app in known:
        assert re.search(rf"\b{app}: \{{ label:", js), app


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_step_apps_js():
    r = subprocess.run(["node", "stepapps.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["bar13"] == ["Blender"] and out["bar13Hidden"] is False            # Krita not installed
    assert out["bar23"] == [] and out["bar23Hidden"] is True                      # HandBrake CLI only, Kdenlive missing
    assert out["bar18"] == ["Blender", "ComfyUI ↗"]
    assert out["launch"] == {"tool": "blender", "project": "demo", "step": 14}
    assert out["status13"] == "Blender is opening previs_s016.blend."
    assert out["comfyCalls"] == 1 and out["winUrl"] == "http://127.0.0.1:8188" and out["status18"].startswith("ComfyUI is open")
    assert out["comfyBody"] == {"tool": "comfyui"}
    # KoboldCpp (Step 08) gets the project, opens the link that carries the screenplay, and says which screenplay it holds
    assert out["bar06"] == ["KoboldCpp ↗", "llama.cpp chat ↗", "Close KoboldCpp"] and out["koboldBody"] == {"tool": "koboldcpp", "project": "demo"}
    assert out["koboldUrl"] == "http://127.0.0.1:5001/?s=XQAAAA"
    assert out["status06"] == 'KoboldCpp is open in a new tab (http://127.0.0.1:5001/) with the screenplay of "Demo Film".'
    # Close KoboldCpp: hidden until it runs, shown once it is opened, and it ends KoboldCpp
    assert out["closeHiddenAtStart"] is True and out["closeShownAfterOpen"] is True
    assert out["closeCalls"] == 1 and out["closeHiddenAfterClose"] is True and out["statusClosed"].startswith("KoboldCpp is closed")
    # llama.cpp chat: same KoboldCpp, its chat page, with the screenplay sent as the first message; still one Close button
    assert out["chatBody"] == {"tool": "koboldcpp_chat", "project": "demo"} and out["chatUrl"] == "http://127.0.0.1:5001/lcpp/?q=Hi#/"
    assert out["statusChat"] == ('llama.cpp chat is open in a new tab (http://127.0.0.1:5001/lcpp/) with the screenplay of "Demo Film" '
                                 "as its first message; the model reads it, then waits for your questions.")
    assert out["closeShownAfterChat"] is True and out["closeButtons"] == 1
    assert out["errStatus"].startswith("Could not open Blender: boom")
    # Stable UI: shown when the image models are there; restarts KoboldCpp in image mode (no project sent); one Close button
    assert out["bar10"] == ["Stable UI ↗", "Close KoboldCpp"] and out["imageBody"] == {"tool": "koboldcpp_image"}
    assert out["imageUrl"] == "http://127.0.0.1:5001/sdui"
    assert out["statusImage"].startswith("Stable UI is open in a new tab (http://127.0.0.1:5001/sdui). KoboldCpp now runs in image mode")
    assert out["closeShownAfterImage"] is True
    # Music UI: hidden while its ACE-Step files are missing (music_ready false), so Step 17's bar is empty here
    assert out["bar17"] == [] and out["bar17Hidden"] is True
    # llama.cpp chat on Step 18: sends its step, so the server sends the prompt-writing brief instead of the screenplay
    assert out["briefBody"] == {"tool": "koboldcpp_chat", "project": "demo", "step": 18}
    assert out["statusBrief"] == ("llama.cpp chat is open in a new tab (http://127.0.0.1:5001/lcpp/) with the style, characters, sets "
                                  "and every shot as its first message. Ask it for prompts, then paste its reply in the box below.")


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_prompt_chat_paste_box_js():
    r = subprocess.run(["node", "promptchat.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["applyDisabledAtStart"] is True and out["emptyStatus"] == "Paste the chat's reply first."
    assert out["checkBody"] == {"project": "demo", "step": 18, "text": "[S001-01] A fox.\n[S009-09] x", "dry_run": True}
    assert out["checkStatus"] == "1 shot would change, 1 skipped. Press Apply to save." and out["applyLabel"] == "Apply to 1 shot"
    assert out["checkList"] == ["S001-01: style, A fox.", "S009-09: skipped (no such shot in the shot list)"]
    assert out["applyBody"]["dry_run"] is False and out["reloaded"] == [18]
    assert out["applyStatus"].startswith("Saved 1 shot, 1 skipped. Generate those keyframes again")
    assert out["editDisablesApply"] is True                                   # an edited reply must be checked again
    assert out["errStatus"].startswith("Could not read the reply: no shot lines")
