"""Every command the page sends has a route (Launch Blender Live answered "not found"), and Blender opens the step's file."""
import os
import re
from pathlib import Path

from local_runners import blender_runner
from studio_app import api, handler, mcp_routes  # noqa: F401  (handler loads every route)

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = {"installer.js"}                              # its own page, served by the installer


def test_every_command_of_the_page_has_a_route():
    server = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "scripts/studio_app").glob("*.py"))
    missing = []
    for js in (ROOT / "web/static/js").glob("*.js"):
        if js.name in INSTALLER:
            continue
        for path in set(re.findall(r"""["'`](/api/[A-Za-z0-9_/\-]+)["'`?]""", js.read_text(encoding="utf-8"))):
            if path.endswith(("/", "_")) or f'"{path}"' in server:       # the rest of the address is added to it
                continue
            if not any(api.resolve(m, path)[0] for m in ("GET", "POST")):
                missing.append(f"{js.name}: {path}")
    assert not missing


def test_blender_opens_the_steps_own_file(tmp_path, monkeypatch):
    ex = tmp_path / "exports"
    ex.mkdir()
    for i, n in enumerate(("previs_s001.blend", "previs_s002.blend", "cast_scale_lineup.blend", "set_kitchen.blend", "set_den.blend")):
        (ex / n).write_bytes(b"x")
        os.utime(ex / n, (1000 + i, 1000 + i))
    monkeypatch.setattr("layout.project_dir", lambda *a: tmp_path)
    opened = []
    monkeypatch.setattr(blender_runner, "launch_blender_live", lambda p: opened.append(p and p.name) or {"pid": 1, "port": 9876})
    for body in ({"context": "set"}, {"context": "cast"}, {"context": "keyframe", "scene_id": "S001"}, {"context": "keyframe"},
                 {"context": "keyframe", "scene_id": "S009"}):
        out = mcp_routes._mcp_blender_launch_live(api.Request(body={"project": "demo", **body}))
    assert opened == ["set_den.blend", "cast_scale_lineup.blend", "previs_s001.blend", "previs_s002.blend", None]
    assert "no 3D file yet" in out["message"]
