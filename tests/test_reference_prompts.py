"""Image-to-prompt for every imported reference, shown in the step's reference image / video prompt window
(studio_app/reference_prompts.py, reference_prompts_routes.py, the import routes in routes_post.py, reference_prompts.js)."""
from __future__ import annotations

import base64
import json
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

from studio_app import reference_prompts as rp  # noqa: E402
from studio_app import reference_prompts_routes, routes_post, set_vision_sync, step_files, step_numbers  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
PNG_B64 = "data:image/png;base64," + base64.b64encode(PNG).decode()


@pytest.fixture()
def vision(monkeypatch):
    """A fake vision model: Ollama answers with a prompt naming the picture it was shown."""
    seen = []

    def ollama(text, image, timeout=0):
        seen.append((text, Path(image)))
        return {"prompt": f"a prompt written from {Path(image).suffix} ({'video' if 'three frames' in text else 'image'})"}, "ollama:llava"
    monkeypatch.setattr(set_vision_sync, "_call_ollama_vision_json", ollama)
    monkeypatch.setattr(set_vision_sync, "_call_gemini_vision_json", lambda *a, **k: ({}, ""))
    return seen


def _wait(pd, step, name, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        rec = rp.get(pd, step, name)
        if rec and rec["status"] != "writing":
            return rec
        time.sleep(0.05)
    raise AssertionError(f"{name} still writing")


def _proj(tmp_path, monkeypatch) -> Path:
    pd = tmp_path / "demo"
    pd.mkdir()
    monkeypatch.setattr(reference_prompts_routes, "project_dir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    return pd


def test_record_list_remove_and_text_file(tmp_path):
    src = tmp_path / "assets" / "kite_ref.png"
    src.parent.mkdir()
    src.write_bytes(PNG)
    rec = rp.record(tmp_path, 9, "Red Kite", source=src, prompt="  a red kite in the wind ", engine="ollama:llava")
    assert (rec["source"], rec["media"], rec["status"], rec["prompt"]) == ("assets/kite_ref.png", "image", "ready", "a red kite in the wind")
    assert step_files.read_prompt(tmp_path, 9, "Red Kite (reference).txt") == "a red kite in the wind\n"   # beside Red Kite.txt
    assert [r["name"] for r in rp.list_step(tmp_path, 9)] == ["Red Kite"] and rp.list_step(tmp_path, 10) == []
    failed = rp.record(tmp_path, 9, "Blue Kite", source=src, error="no model")
    assert (failed["status"], failed["error"]) == ("failed", "no model")
    assert rp.remove(tmp_path, 9, "Red Kite") is True and rp.get(tmp_path, 9, "Red Kite") is None
    assert step_files.list_files(tmp_path, 9, "prompts") == [] and rp.remove(tmp_path, 9, "Red Kite") is False
    (tmp_path / rp.STORE).write_text("{broken", encoding="utf-8")                                # a broken store reads as empty
    assert rp.list_step(tmp_path, 9) == []


def test_describe_picture_and_no_engine(tmp_path, vision, monkeypatch):
    pic = tmp_path / "p.png"
    pic.write_bytes(PNG)
    res = rp.describe(pic, subject="Judah", purpose="a storyboard keyframe")
    assert res == {"ok": True, "prompt": "a prompt written from .png (image)", "engine": "ollama:llava", "error": ""}
    assert "reference picture of Judah" in vision[0][0] and "storyboard keyframe" in vision[0][0]
    monkeypatch.setattr(set_vision_sync, "_call_ollama_vision_json", lambda *a, **k: ({}, ""))
    assert rp.describe(pic)["error"] == rp.NO_ENGINE
    assert rp.describe(tmp_path / "gone.png")["ok"] is False


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_describe_video_from_three_frames(tmp_path, vision):
    vid = tmp_path / "ref.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=2",
                    "-pix_fmt", "yuv420p", str(vid)], check=True, capture_output=True)
    res = rp.describe(vid, purpose="the film's editing style")
    assert res["ok"] and res["prompt"] == "a prompt written from .png (video)"                     # the vision model saw one sheet
    assert "three frames" in vision[0][0] and not vision[0][1].exists()                           # the temporary sheet is gone
    sheet = rp.video_contact_sheet(vid, tmp_path / "sheet.png")
    from PIL import Image
    with Image.open(sheet) as im:
        assert im.width > 3 * 150 and im.height >= 80


def test_background_and_from_vision(tmp_path, vision):
    pic = tmp_path / "k.png"
    pic.write_bytes(PNG)
    pending = rp.generate_in_background(tmp_path, 18, "S001-04", pic)
    assert pending["status"] == "writing"
    assert _wait(tmp_path, 18, "S001-04")["prompt"] == "a prompt written from .png (image)"
    # an import that already ran image-to-text: recorded as it is, no second model call
    n = len(vision)
    rec = rp.from_vision(tmp_path, 10, "Judah", pic, {"ok": True, "engine": "gemini:x"}, "young black dog")
    assert (rec["prompt"], rec["engine"], len(vision)) == ("young black dog", "gemini:x", n)
    rp.from_vision(tmp_path, 10, "Mom", pic, {"ok": False}, "")                                    # it failed: describe it now
    assert _wait(tmp_path, 10, "Mom")["prompt"].startswith("a prompt written")


def test_a_failed_regenerate_keeps_the_prompt(tmp_path, vision, monkeypatch):
    pic = tmp_path / "k.png"
    pic.write_bytes(PNG)
    rp.record(tmp_path, 18, "S001-04", source=pic, prompt="the good prompt", engine="ollama:llava")
    monkeypatch.setattr(set_vision_sync, "_call_ollama_vision_json", lambda *a, **k: ({}, ""))   # the model is off now
    pending = rp.generate_in_background(tmp_path, 18, "S001-04", pic)
    assert (pending["status"], pending["prompt"]) == ("writing", "the good prompt")               # shown while it tries
    rec = _wait(tmp_path, 18, "S001-04")
    assert (rec["prompt"], rec["status"], rec["error"]) == ("the good prompt", "ready", rp.NO_ENGINE)
    assert step_files.read_prompt(tmp_path, 18, "S001-04 (reference).txt") == "the good prompt\n"
    # storing can fail (a read-only folder ...): the import still goes on
    monkeypatch.setattr(rp, "record", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    assert rp.from_vision(tmp_path, 10, "Judah", pic, {"ok": True}, "dog")["status"] == "failed"
    assert rp.generate_in_background(tmp_path, 10, "Judah", pic)["status"] == "failed"


def test_routes(tmp_path, monkeypatch, vision):
    pd = _proj(tmp_path, monkeypatch)
    (pd / "keyframes").mkdir()
    (pd / "keyframes" / "S001-04.png").write_bytes(PNG)
    rp.record(pd, 18, "S001-04", source=pd / "keyframes" / "S001-04.png", prompt="old")
    lst = reference_prompts_routes._reference_prompts(Request(query={"project": ["demo"], "step": ["18"]}))
    assert [i["name"] for i in lst["items"]] == ["S001-04"]
    out = reference_prompts_routes._reference_prompt_regen(Request(body={"project": "demo", "step": 18, "name": "S001-04"}))
    assert out["item"]["status"] == "writing" and _wait(pd, 18, "S001-04")["prompt"].startswith("a prompt written")
    saved = reference_prompts_routes._reference_prompt_save(Request(body={"project": "demo", "step": 18, "name": "S001-04", "prompt": "my edit"}))
    assert (saved["item"]["prompt"], saved["item"]["edited"]) == ("my edit", True)
    assert step_files.read_prompt(pd, 18, "S001-04 (reference).txt") == "my edit\n"
    for bad in ({"project": "demo", "step": 18, "name": "nope", "prompt": "x"}, {"project": "demo", "step": 18, "name": "S001-04", "prompt": " "},
                {"project": "../x", "step": 18, "name": "S001-04", "prompt": "x"}, {"project": "demo", "step": 40, "name": "S001-04", "prompt": "x"},
                {"project": "demo", "step": 18, "name": "S001-04", "prompt": "x" * 8001}):
        with pytest.raises(PlanError):
            reference_prompts_routes._reference_prompt_save(Request(body=bad))
    # a record whose file points outside the project cannot be regenerated
    rp.record(pd, 18, "S009-01", source="../outside.png", prompt="p")
    (tmp_path / "outside.png").write_bytes(PNG)
    with pytest.raises(PlanError):
        reference_prompts_routes._reference_prompt_regen(Request(body={"project": "demo", "step": 18, "name": "S009-01"}))


def test_every_import_writes_its_reference_prompt(tmp_path, monkeypatch, vision):
    pd = _proj(tmp_path, monkeypatch)
    # Step 18: an uploaded keyframe
    res = routes_post._v2_keyframe_render(Request(body={"project": "demo", "id": "S001-04", "image_base64": PNG_B64}))
    assert res["reference_prompt"]["status"] == "writing"
    assert _wait(pd, step_numbers.KEYFRAMES, "S001-04")["source"] == "keyframes/S001-04.png"
    # Step 11: an uploaded turnaround view
    res = routes_post._v2_turnaround_render(Request(body={"project": "demo", "character": "Judah", "view": "three_quarter",
                                                          "image_base64": PNG_B64}))
    assert res["reference_prompt"]["name"] == "Judah (three quarter)"
    assert _wait(pd, step_numbers.TURNAROUNDS, "Judah (three quarter)")["prompt"].startswith("a prompt written")
    # Step 10: a cast photo reuses the import's own image-to-text (description + look)
    monkeypatch.setattr(routes_post.character_tokens, "load_character", lambda s, n: None)
    monkeypatch.setattr(set_vision_sync, "sync_character_from_imported_image",
                        lambda *a, **k: {"ok": True, "engine": "ollama:llava", "description": "young black dog", "token": "black dog, red collar"})
    monkeypatch.setattr(set_vision_sync, "record_import_bidirectional_sync", lambda *a, **k: {"earliest_inception_step": 10})
    res = routes_post._v2_character_ref_upload(Request(body={"project": "demo", "character": "Judah", "image_base64": PNG_B64}))
    assert res["reference_prompt"]["prompt"] == "young black dog\n\nLook: black dog, red collar"
    routes_post._v2_character_ref_delete(Request(body={"project": "demo", "character": "Judah"}))
    assert rp.get(pd, step_numbers.CAST, "Judah") is None
    # Step 12: the set view name the page uses
    assert routes_post.set_reference_name("Kitchen", "main") == "Kitchen"
    assert routes_post.set_reference_name("Kitchen", "window_side") == "Kitchen (window side)"
    assert routes_post.set_reference_name("Kitchen", "w2", "Window") == "Kitchen (Window)"


def test_page_shows_the_windows():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/reference_prompts.js" defer></script>' in html
    assert 'id="v2RefVidPrompts"' in html
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    for call in ("mountRefPrompt(propRefSlot, 9, it.name, promptTa)", "mountRefPrompt(castRefSlot, 10, c.name, descTa)",
                 "mountRefPrompt(card, 18, shot.id, ta)", 'mountAll($("v2RefVidPrompts"), { step: 21 })'):
        assert call in js, call
    assert re.search(r"mountRefPrompt\(box, 11, `\$\{c\.name\} \(\$\{vk\.replace", js)
    assert re.search(r'if \(vw\.has_ref\) mountRefPrompt\(vItem, 12, \(!vw\.id \|\| vw\.id === "main"\) \? loc\.name', js)
    css = (ROOT / "web" / "static" / "css" / "studio.css").read_text(encoding="utf-8")
    assert ".ref-prompt-window" in css


def test_routes_registered():
    from studio_app import handler  # noqa: F401
    from studio_app.api import has_route
    assert has_route("GET", "/api/reference_prompts") and has_route("POST", "/api/reference_prompt_regen") \
        and has_route("POST", "/api/reference_prompt_save")
    assert json.loads(json.dumps(rp.VIDEO_EXTS)) == [".mp4", ".mov", ".webm", ".mkv"]


JS = ROOT / "tests" / "js"


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_window_in_a_browser():
    r = subprocess.run(["node", "refprompt.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["writingShown"] is True and out["writingMeta"] == "writing…"                   # shown at once, while it is written
    assert (out["title"], out["prompt"], out["meta"]) == ("🖼 Reference image prompt", "empty living room, sofa", "ollama:llava")
    assert out["emptyHidden"] is True and out["ariaLabel"] == "Reference image prompt for S001-04"
    assert out["copied"] == "empty living room, sofa"                                          # ⇩ Use as prompt
    assert out["saveCall"][1] == {"project": "demo", "step": 18, "name": "S001-04", "prompt": "my edit"} and out["afterSave"] == "edited"
    assert out["regenWriting"] is True
    assert (out["videoTitle"], out["videoPrompt"], out["videoHasUse"]) == ("🎬 Reference video prompt", "a slow dolly through a forest", False)
