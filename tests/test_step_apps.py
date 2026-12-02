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
EXPECTED = {6: "trelby", 7: "krita,darktable", 9: "krita", 10: "blender,krita", 11: "blender,krita", 12: "blender,krita",
            15: "audacity", 16: "audacity", 17: "krita,blender,comfyui", 18: "comfyui", 19: "kdenlive",
            20: "kdenlive,subtitle_edit", 21: "audacity", 22: "kdenlive,subtitle_edit,handbrake"}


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
    for m in re.finditer(r'<div class="v2-app-bar" role="toolbar" aria-label="Open an app for step (\d+)" data-apps="([a-z_,]+)" hidden></div>', html):
        n = int(m.group(1))
        found[n] = m.group(2)
        # inside its own step panel, right after the heading block
        panel = html.rindex('<section class="step-panel"', 0, m.start())
        assert f'data-step="{n}"' in html[panel:panel + 120]
    assert found == EXPECTED
    known = {"blender", "krita", "darktable", "trelby", "audacity", "kdenlive", "subtitle_edit", "handbrake", "comfyui"}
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
    assert out["bar12"] == ["Blender"] and out["bar12Hidden"] is False            # Krita not installed
    assert out["bar22"] == [] and out["bar22Hidden"] is True                      # HandBrake CLI only, Kdenlive missing
    assert out["bar17"] == ["Blender", "ComfyUI ↗"]
    assert out["launch"] == {"tool": "blender", "project": "demo"}
    assert out["status12"] == "Blender is opening previs_s016.blend."
    assert out["comfyCalls"] == 1 and out["winUrl"] == "http://127.0.0.1:8188" and out["status17"].startswith("ComfyUI is open")
    assert out["errStatus"].startswith("Could not open Blender: boom")
