"""What the user types into each step's text boxes is kept as text files and can be put back
(studio_app/field_memory.py, the /api/step_field* routes in step_files_routes.py, web/static/js/field_memory.js)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import field_memory as fm  # noqa: E402
from studio_app import step_files, step_files_routes  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

RULES = "Wardrobe, props, and world continuity rules"


def _age(p: Path, seconds: float) -> None:
    t = time.time() - seconds
    os.utime(p, (t, t))


def test_save_read_and_earlier_versions(tmp_path):
    res = fm.save_field(tmp_path, 9, RULES, "Judah always wears the red collar.", new_version=True)
    assert res == {"saved": f"steps/09_continuity/fields/{RULES}.txt", "kept_earlier": False}
    assert (tmp_path / res["saved"]).read_text(encoding="utf-8") == "Judah always wears the red collar."
    # more typing in the same go replaces the file and keeps no version
    assert fm.save_field(tmp_path, 9, RULES, "Judah always wears the red collar. Mom has a blue coat.")["kept_earlier"] is False
    _age(tmp_path / res["saved"], 120)
    # typing in the box again later keeps what was there as an earlier version
    assert fm.save_field(tmp_path, 9, RULES, "My new rules", new_version=True)["kept_earlier"] is True
    got = fm.read_field(tmp_path, 9, RULES)
    assert got["text"] == "My new rules" and got["name"] == RULES
    assert [v["text"] for v in got["earlier"]] == ["Judah always wears the red collar. Mom has a blue coat."]
    # the same text again, an empty box, or a box of only spaces changes nothing
    assert fm.save_field(tmp_path, 9, RULES, "My new rules", new_version=True)["kept_earlier"] is False
    assert fm.save_field(tmp_path, 9, RULES, "   \n", new_version=True) == {"saved": "", "kept_earlier": False}
    assert fm.read_field(tmp_path, 9, RULES)["text"] == "My new rules"
    assert fm.read_field(tmp_path, 9, "Never typed") is None
    lst = fm.list_fields(tmp_path, 9)
    assert [(f["name"], f["earlier"], f["preview"]) for f in lst] == [(RULES, 1, "My new rules")]
    assert fm.list_fields(tmp_path, 10) == []
    # the folder shows in the step folder's listing as its own kind
    assert [f["name"] for f in step_files.list_files(tmp_path, 9, "fields")] == [f"{RULES}.txt"]


def test_only_the_newest_ten_earlier_versions_are_kept(tmp_path):
    path = tmp_path / "steps" / step_files.step_folder_name(2) / "fields" / "Positive prompt.txt"
    for i in range(14):
        fm.save_field(tmp_path, 2, "Positive prompt", f"version {i}", new_version=True)
        _age(path, (20 - i) * 60)                                    # each one saved a minute after the last
    earlier = fm.read_field(tmp_path, 2, "Positive prompt")["earlier"]
    assert len(earlier) == fm.KEEP_EARLIER
    assert [v["text"] for v in earlier][:2] == ["version 12", "version 11"]   # newest first


def test_names_and_limits(tmp_path):
    fm.save_field(tmp_path, 14, 'S001 shot 2: camera/motion?', "slow push in")
    assert (tmp_path / "steps" / "14_shots" / "fields" / "S001 shot 2 camera motion.txt").is_file()
    assert fm.read_field(tmp_path, 14, 'S001 shot 2: camera/motion?')["text"] == "slow push in"
    fm.save_field(tmp_path, 14, "../../escape", "x")                  # a name can never leave the folder
    assert not (tmp_path / "escape.txt").exists() and (tmp_path / "steps" / "14_shots" / "fields" / "escape.txt").is_file()
    with pytest.raises(ValueError):
        fm.save_field(tmp_path, 14, " ", "x")
    with pytest.raises(ValueError):
        fm.save_field(tmp_path, 99, "box", "x")
    with pytest.raises(ValueError):
        fm.save_field(tmp_path, 14, "box", "x" * (fm.MAX_CHARS + 1))
    fm.save_field(tmp_path, 14, "crlf", "a\r\nb")
    assert fm.read_field(tmp_path, 14, "crlf")["text"] == "a\nb"


def test_routes(tmp_path, monkeypatch):
    pd = tmp_path / "demo"
    pd.mkdir()
    monkeypatch.setattr(step_files_routes, "project_dir", lambda s, kind="book": pd)
    out = step_files_routes._step_field_save(Request(body={"project": "demo", "step": 9, "name": RULES, "text": "rules v1", "new_version": True}))
    assert out["status"] == "ok" and out["saved"].endswith(f"{RULES}.txt")
    lst = step_files_routes._step_fields(Request(query={"project": ["demo"], "step": ["9"]}))
    assert lst["folder"] == "steps/09_continuity/fields" and [f["name"] for f in lst["fields"]] == [RULES]
    one = step_files_routes._step_field(Request(query={"project": ["demo"], "step": ["9"], "name": [RULES]}))
    assert one["field"]["text"] == "rules v1"
    assert step_files_routes._step_field(Request(query={"project": ["demo"], "step": ["9"], "name": ["other"]}))["field"] is None
    for bad in ({"project": "demo", "step": 9, "name": "", "text": "x"}, {"project": "demo", "step": 0, "name": "a", "text": "x"},
                {"project": "../x", "step": 9, "name": "a", "text": "x"}, {"project": "demo", "step": 9, "name": "a", "text": ["x"]},
                {"project": "demo", "step": 9, "name": "a", "text": "x" * (fm.MAX_CHARS + 1)}):
        with pytest.raises(PlanError):
            step_files_routes._step_field_save(Request(body=bad))
    with pytest.raises(PlanError):
        step_files_routes._step_field(Request(query={"project": ["demo"], "step": ["9"]}))
    from studio_app import handler  # noqa: F401
    from studio_app.api import has_route
    assert has_route("GET", "/api/step_fields") and has_route("GET", "/api/step_field") and has_route("POST", "/api/step_field_save")


def test_every_text_box_of_the_steps_has_its_own_name():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/field_memory.js" defer></script>' in html
    assert html.index("/static/js/step_files.js") < html.index("/static/js/field_memory.js")
    labelled = set(re.findall(r'<label[^>]*\bfor="([^"]+)"', html))
    first_step = html.index('data-step="1"')
    for m in re.finditer(r"<textarea([^>]*)>", html):
        if m.start() < first_step:
            continue
        a = m.group(1)
        i = re.search(r'id="([^"]+)"', a)
        assert "aria-label" in a or "readonly" in a or (i and i.group(1) in labelled), a[:120]
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    for name in ('`Continuity book ${kind.replace(/s$/, "")} ${item.name || ""}`', "`${c.name} in ${s.id} continuity`",
                 "`Description of ${c.name}`", "`Description of ${loc.name}`", "`${sc.id} shot ${s.n || idx + 1} camera and motion`",
                 "`${sc.id} shot ${s.n || idx + 1} subject and action`", "`${sc.id} sound effects cue`"):
        assert name in js, name


JS = ROOT / "tests" / "js"


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_typing_is_kept_and_put_back_in_a_browser():
    r = subprocess.run(["node", "fieldmemory.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["headerButtons"] == 2                                      # one "📝 Typed text" per step
    assert out["savedAfterTyping"] == {"step": 9, "name": RULES, "text": "Judah wears the red collar", "new_version": True}
    assert out["savesWhileTyping"] == 1                                   # one save after the typing stops
    assert out["aiFillSaved"] is False                                    # text the page put in is not kept
    assert out["chipShown"] is True and out["chipAfterBox"] is True
    assert out["menuEntries"] == ["Last typed", "Earlier"]
    assert out["afterPutBack"] == "Judah wears the red collar" and out["changeFired"] is True
    assert out["unnamedSaved"] is False and out["readOnlySaved"] is False
    assert out["stepList"] == [RULES] and out["stepListPutBack"] == "first rules"


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_real_page_keeps_step_08_rules(server, book):
    from conftest import TOKEN
    r = subprocess.run(["node", "fieldmemory_live.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True,
                       text=True, encoding="utf-8", timeout=90)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    errors = [e for e in out["errors"] if "Not implemented" not in e]
    assert errors == [], out
    assert out["headerButtons"] >= 20                                  # every step has "📝 Typed text"
    saved = book / "steps" / "09_continuity" / "fields" / f"{RULES}.txt"
    assert saved.read_text(encoding="utf-8") == "Judah always wears the red collar."
    assert out["chipShown"] is True and out["file"] == f"File: steps/09_continuity/fields/{RULES}.txt", out
    assert out["afterPutBack"] == "Judah always wears the red collar."
