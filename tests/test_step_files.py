"""Each step's own folder (<project>/steps/<NN>_<id>/{prompts,pictures,videos}): prompts saved as text files named after
what they describe, pictures and videos saved there, and the page's Open / Save buttons pointed at it."""
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import routes_post, step_files, step_files_routes, step_numbers  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def test_folder_layout_and_names(tmp_path):
    assert step_files.step_folder_name(step_numbers.CAST) == "11_cast"
    assert step_files.folder(tmp_path, 13, "pictures") == tmp_path / "steps" / "13_static_sets" / "pictures"
    assert step_files.file_stem("The Panther") == "The Panther"
    assert step_files.file_stem('a/b:c*"d"?') == "a b c d"
    assert step_files.file_stem("../..") == "untitled" and step_files.file_stem("CON") == "_CON"
    assert len(step_files.file_stem("x" * 300)) == step_files.MAX_NAME
    for bad in (0, 24, "x", None):
        with pytest.raises(ValueError):
            step_files.check_step(bad)
    with pytest.raises(ValueError):
        step_files.check_kind("secrets")


def test_prompt_files_save_replace_list_read_remove(tmp_path):
    p = step_files.save_prompt(tmp_path, 11, "The Panther", "  sleek black panther  ")
    assert p == tmp_path / "steps" / "11_cast" / "prompts" / "The Panther.txt"
    assert p.read_text(encoding="utf-8") == "sleek black panther\n"
    step_files.save_prompt(tmp_path, 11, "The Panther", "a panther with green eyes")      # saving again replaces it
    assert [f["name"] for f in step_files.list_files(tmp_path, 11, "prompts")] == ["The Panther.txt"]
    assert step_files.read_prompt(tmp_path, 11, "The Panther.txt") == "a panther with green eyes\n"
    assert step_files.save_prompt(tmp_path, 11, "Mowgli", "   ") is None                   # an empty prompt writes nothing
    for bad in ("../x.txt", "The Panther.png", "nothere.txt", ""):
        with pytest.raises(ValueError):
            step_files.read_prompt(tmp_path, 11, bad)
    assert step_files.remove_prompt(tmp_path, 11, "The Panther") is True
    assert step_files.list_files(tmp_path, 11, "prompts") == []


def test_media_never_replaces_another(tmp_path):
    a = step_files.save_media(tmp_path, 13, "Kitchen", PNG, ".png")
    b = step_files.save_media(tmp_path, 13, "Kitchen", PNG, ".PNG")
    assert (a.name, b.name) == ("Kitchen.png", "Kitchen (2).png") and a.parent.name == "pictures"
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"video")
    v = step_files.save_media(tmp_path, 19, "S001-04", src, ".mp4")                       # a file is copied, not read in
    assert v == tmp_path / "steps" / "19_video" / "videos" / "S001-04.mp4" and v.read_bytes() == b"video"
    with pytest.raises(ValueError):
        step_files.save_media(tmp_path, 13, "x", b"", ".exe")


def _proj(tmp_path, monkeypatch) -> Path:
    pd = tmp_path / "demo"
    pd.mkdir()
    monkeypatch.setattr(step_files_routes, "project_dir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    return pd


def test_routes(tmp_path, monkeypatch):
    pd = _proj(tmp_path, monkeypatch)
    out = step_files_routes._step_prompt_save(Request(body={"project": "demo", "step": 10, "name": "Red Kite", "text": "a red kite"}))
    assert out["saved"] == "steps/10_props/prompts/Red Kite.txt"
    lst = step_files_routes._step_files(Request(query={"project": ["demo"], "step": ["10"], "kind": ["prompts"]}))
    assert lst["folder"] == "steps/10_props/prompts" and [f["name"] for f in lst["files"]] == ["Red Kite.txt"]
    txt = step_files_routes._step_prompt(Request(query={"project": ["demo"], "step": ["10"], "name": ["Red Kite.txt"]}))
    assert txt["text"] == "a red kite\n"

    (pd / "assets").mkdir()
    (pd / "assets" / "kite.png").write_bytes(PNG)
    res = step_files_routes._step_media_save(Request(body={"project": "demo", "step": 10, "name": "Red Kite", "url": "/file/demo/assets/kite.png?t=1"}))
    assert res == {"status": "ok", "saved": "steps/10_props/pictures/Red Kite.png", "name": "Red Kite.png", "kind": "pictures"}
    pics = step_files_routes._step_files(Request(query={"project": ["demo"], "step": ["10"], "kind": ["pictures"]}))
    assert pics["files"][0]["url"] == "/file/demo/steps/10_props/pictures/Red Kite.png"
    data = "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert step_files_routes._step_media_save(Request(body={"project": "demo", "step": 10, "name": "Kite", "data": data}))["saved"].endswith("Kite.png")

    (tmp_path / "outside.png").write_bytes(PNG)
    for bad in ({"project": "demo", "step": 10, "url": "/file/demo/../outside.png"}, {"project": "demo", "step": 10, "url": "/file/other/x.png"},
                {"project": "demo", "step": 10, "url": "/file/demo/demo.json"}, {"project": "demo", "step": 10, "data": "data:text/html;base64,PGI+"},
                {"project": "demo", "step": 10}, {"project": "../x", "step": 10, "url": "/file/demo/assets/kite.png"},
                {"project": "demo", "step": 99, "url": "/file/demo/assets/kite.png"}):
        with pytest.raises(PlanError):
            step_files_routes._step_media_save(Request(body=bad))
    with pytest.raises(PlanError):
        step_files_routes._step_prompt(Request(query={"project": ["demo"], "step": ["10"], "name": ["../../demo.json"]}))

    opened = []
    monkeypatch.setattr(step_files_routes.procs, "open_folder", lambda f: opened.append(f) or True)
    assert step_files_routes._step_folder_open(Request(body={"project": "demo", "step": 11}))["opened"] is True
    step_files_routes._step_folder_open(Request(body={"project": "demo", "step": 11, "kind": "videos"}))
    assert opened == [pd / "steps" / "11_cast", pd / "steps" / "11_cast" / "videos"]
    assert all((pd / "steps" / "11_cast" / k).is_dir() for k in step_files.KINDS)


def test_each_steps_save_writes_its_prompt_file(tmp_path, monkeypatch):
    pd = _proj(tmp_path, monkeypatch)
    prompts = lambda step: {f["name"]: step_files.read_prompt(pd, step, f["name"]) for f in step_files.list_files(pd, step, "prompts")}  # noqa: E731

    # Step 18: Save Prompts
    routes_post._v2_keyframe_prompts_save(Request(body={"project": "demo", "prompts": {"S001-04": "empty living room, sofa"}}))
    assert prompts(step_numbers.KEYFRAMES) == {"S001-04 - keyframe.txt": "empty living room, sofa\n"}   # titled (no shot list here)

    # Step 13: Save Set, then Delete
    monkeypatch.setattr("continuity_sync.sync_location_change", lambda *a, **k: {})
    routes_post._v2_set_save(Request(body={"project": "demo", "name": "Kitchen", "description": "small yellow kitchen", "lighting": "morning sun"}))
    assert prompts(step_numbers.SETS) == {"Kitchen.txt": "small yellow kitchen\n\nLighting: morning sun\n"}
    routes_post._v2_set_delete(Request(body={"project": "demo", "name": "Kitchen"}))
    assert prompts(step_numbers.SETS) == {}

    # Step 10: Save Prompt, then delete
    from studio_app import props_backdrops
    monkeypatch.setattr(props_backdrops, "save_prop_backdrop_item", lambda *a, **k: {"items": []})
    routes_post._v2_prop_backdrop_save(Request(body={"project": "demo", "name": "Red Kite", "prompt": "a red kite"}))
    assert prompts(step_numbers.PROPS) == {"Red Kite.txt": "a red kite\n"}
    routes_post._v2_prop_backdrop_save(Request(body={"project": "demo", "name": "Red Kite", "delete": True}))
    assert prompts(step_numbers.PROPS) == {}

    # Step 11: Save dossier (description and look), then the Step 11 delete
    saved: dict = {}                                        # the dossier store: what is saved is what is loaded
    monkeypatch.setattr(routes_post.character_tokens, "load_character", lambda s, n: saved.get(str(n).lower()))
    monkeypatch.setattr(routes_post.character_tokens, "save_character",
                        lambda c: saved.update({c["name"].lower(): c}) or pd / "x.json")
    monkeypatch.setattr("continuity_sync.sync_character_profile", lambda *a, **k: {})
    routes_post._ch_save({"character": {"series": "demo", "name": "The Panther", "description": "sleek black panther",
                                        "visual_token": "black panther, green eyes"}})
    cast = prompts(step_numbers.CAST)
    assert list(cast) == ["The Panther - character prompt.txt"]
    assert cast["The Panther - character prompt.txt"].startswith("sleek black panther\n\nLook: black panther, green eyes")
    monkeypatch.setattr(routes_post.character_tokens, "delete_character", lambda s, n: False)
    routes_post._v2_cast_delete(Request(body={"project": "demo", "name": "The Panther"}))
    assert prompts(step_numbers.CAST) == {}


def test_page_uses_the_step_folders():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert html.index('src="/static/js/step_files.js"') < html.index('src="/static/js/media_save_as.js"')
    js = (ROOT / "web" / "static" / "js" / "step_files.js").read_text(encoding="utf-8")
    assert '"/api/step_folder_open"' in js and '"/api/step_media_save"' in js and "/api/step_files?" in js and "/api/step_prompt?" in js
    assert 'section.step-panel[data-step] > .step-zone-header' in js            # the 📁 Step folder button in every step header
    assert re.search(r'document\.addEventListener\("click", \(e\) => \{\s*const input = e\.target;', js)   # Open / Import offer the folder first
    msa = (ROOT / "web" / "static" / "js" / "media_save_as.js").read_text(encoding="utf-8")
    assert "sf.saveMedia(el, url, stepFolderName(el, url))" in msa and "ev.shiftKey" in msa
    css = (ROOT / "web" / "static" / "css" / "studio.css").read_text(encoding="utf-8")
    assert ".step-files-dialog" in css and ".step-files-toast" in css and ".step-folder-btn" in css
    # every step panel has the header the button goes into
    assert len(re.findall(r'<section class="step-panel[^"]*" id="panel-step-\d+" data-step="\d+"[^>]*>\s*<div class="step-zone-header">', html)) == step_numbers.LAST


def test_server_routes_registered():
    from studio_app import handler  # noqa: F401  (registers every route module)
    from studio_app.api import has_route
    for m, p in (("GET", "/api/step_files"), ("GET", "/api/step_prompt"), ("POST", "/api/step_prompt_save"),
                 ("POST", "/api/step_media_save"), ("POST", "/api/step_folder_open")):
        assert has_route(m, p), p
    assert json.dumps(step_files.KINDS) == '["prompts", "pictures", "videos", "fields"]'


JS = ROOT / "tests" / "js"


@pytest.mark.skipif(not __import__("shutil").which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_open_and_save_buttons_in_a_browser():
    import subprocess
    r = subprocess.run(["node", "stepfiles.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["folderButtons"] == ["11", "13"] and out["buttonBeforeBadge"] is True                     # 📁 Step folder, kept right
    assert ["/api/step_folder_open", {"project": "demo", "step": 13, "kind": ""}] in out["calls"]
    assert out["dialogTitle"] == "Open from Step 11: Cast & Characters" and out["dialogFiles"] == ["The Panther.txt"]
    assert (out["pickedName"], out["pickedText"], out["dialogClosed"]) == ("The Panther.txt", "sleek black panther\n", True)
    assert out["emptyFolderGoesToComputer"] is True and out["outsideUntouched"] is True
    assert out["promptDefault"] == "Panther front view" and out["saved"] == "steps/11_cast/pictures/Panther front.png"
    assert ["/api/step_media_save", {"project": "demo", "step": 11, "name": "Panther front", "url": "/file/demo/assets/panther.png"}] in out["calls"]
    assert out["kinds"] == [["pictures"], ["prompts"], ["videos"], []]


def test_prompts_saved_before_the_folders_are_filled_in_once(tmp_path, monkeypatch):
    pd = _proj(tmp_path, monkeypatch)
    (pd / "props_backdrops.json").write_text(json.dumps({"items": [{"name": "Red Kite", "prompt": "a red kite"}, {"name": "Empty", "prompt": ""}]}),
                                             encoding="utf-8")
    (pd / "sets_custom.json").write_text(json.dumps({"kitchen": {"name": "Kitchen", "description": "yellow kitchen", "lighting": "dawn"}}),
                                         encoding="utf-8")
    (pd / "keyframes_v2.json").write_text(json.dumps({"prompts": {"S001-04": "empty room"}}), encoding="utf-8")
    import character_tokens
    monkeypatch.setattr(character_tokens, "list_characters", lambda s: [{"name": "Judah"}])
    monkeypatch.setattr(character_tokens, "load_character", lambda s, n: {"description": "young black dog", "visual_token": "young black dog"})

    assert step_files.fill_in(pd, "demo", step_numbers.PROPS) == 1                        # an empty prompt is skipped
    assert step_files.read_prompt(pd, step_numbers.PROPS, "Red Kite.txt") == "a red kite\n"
    # the Open list and the 📁 button fill in the other steps
    lst = step_files_routes._step_files(Request(query={"project": ["demo"], "step": ["13"], "kind": ["prompts"]}))
    assert [f["name"] for f in lst["files"]] == ["Kitchen.txt"]
    assert step_files.read_prompt(pd, 13, "Kitchen.txt") == "yellow kitchen\n\nLighting: dawn\n"
    monkeypatch.setattr(step_files_routes.procs, "open_folder", lambda f: True)
    step_files_routes._step_folder_open(Request(body={"project": "demo", "step": 18}))
    step_files_routes._step_folder_open(Request(body={"project": "demo", "step": 11}))
    assert step_files.read_prompt(pd, 18, "S001-04 - keyframe.txt") == "empty room\n"
    assert step_files.read_prompt(pd, 11, "Judah - character prompt.txt") == "young black dog\n"   # the same look is not repeated

    # a file already there (maybe edited by hand) is never replaced
    (pd / "steps" / "10_props" / "prompts" / "Red Kite.txt").write_text("my own words\n", encoding="utf-8")
    assert step_files.fill_in(pd, "demo", step_numbers.PROPS) == 0
    assert step_files.read_prompt(pd, 10, "Red Kite.txt") == "my own words\n"
    (pd / "sets_custom.json").write_text("{broken", encoding="utf-8")                      # unreadable data: nothing written, no error
    assert step_files.fill_in(pd, "demo", step_numbers.SETS) == 0
    assert step_files.cast_prompt_text("sleek", "black panther") == "sleek\n\nLook: black panther"
