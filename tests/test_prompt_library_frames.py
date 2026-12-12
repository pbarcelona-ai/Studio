"""The Prompt Library's frames (Text to Image, Text to Video, Image to Image, Image to Video) follow Create Anything's frame order,
and every template category with a frame on the Library tab is one pizazz.js draws and routes to its Create Anything frame."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
sys.path.insert(0, str(ROOT / "scripts"))

FRAMES = ["Text to Image", "Text to Video", "Image to Image", "Image to Video"]
KEYS = ["T2i", "T2v", "I2i", "I2v"]


def test_library_frames_are_in_create_anything_order():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    create = [html.index(f'id="ca{k}"') for k in KEYS]
    library = [html.index(f'id="lib{k}Frame"') for k in KEYS]
    assert create == sorted(create), "Create Anything frames out of order"
    assert library == sorted(library), "Prompt Library frames are not in Create Anything's order"
    for k, name in zip(KEYS, FRAMES):
        start = html.index(f'id="lib{k}Frame"')
        section = html[start:html.index("</section>", start)]    # the frame, formula guide included
        assert name in section[:400] and f'id="lib{k}Body"' in section, k


def test_every_framed_category_is_drawn_and_routed():
    import templates
    js = (WEB / "static" / "js" / "pizazz.js").read_text(encoding="utf-8")
    cats = dict(re.findall(r'"([A-Za-z ]+)": "lib(\w+)Body"', js[js.index("const FRAME_CATS"):][:300]))
    assert list(cats) == FRAMES
    for t in templates.TEMPLATES:
        if t["category"] in cats:
            assert t.get("group"), t["id"]
            assert t["kind"] == ("image" if t["category"] in ("Text to Image", "Image to Image") else "video"), t["id"]
    ca = (WEB / "static" / "js" / "create_anything.js").read_text(encoding="utf-8")
    assert "useTextToImage(" in ca and "useTextToVideo(" in ca and "usePictureFrame(" in ca


JS = Path(__file__).resolve().parent / "js"


import pytest  # noqa: E402


@pytest.mark.skipif(not __import__("shutil").which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_use_this_fills_the_create_anything_frame(server):
    """Open the Prompt Library from its workbench pill and press Use this: the prompt goes into the Create Anything frame of the
    same name (not the batch Prompts box), with the template's shape and length, and Create Anything opens."""
    import json
    import subprocess

    from conftest import TOKEN
    r = subprocess.run(["node", "libuse.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.stdout.strip(), r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    print(json.dumps(out, indent=1))
    assert out["libraryPanel"] == "panel-library", out
    assert out["tiles"][0] >= 9 and out["tiles"][1] >= 9 and out["tiles"][2] >= 4 and out["tiles"][3] >= 12, out
    by = {u["id"]: u for u in out["uses"]}
    import templates
    prompt = {t["id"]: t["prompt"] for t in templates.TEMPLATES}
    for tid in ("t2i_futuristic_city", "t2v_skincare", "i2v_soft_smile", "i2i_car_coastal_road"):
        u = by[tid]
        assert u.get("panel") == "panel-prompts" and u.get("box") == prompt[tid], (tid, u)
        assert u.get("batch") != prompt[tid], (tid, "went into the batch Prompts box")
    neon = by["t2v_neon_city"]                                                    # the sound sentence is in its own box
    assert "Audio" not in neon["box"] and neon["box"].endswith("magenta lighting.")
    assert neon["sfx"][0] == "distant traffic hum and light rain pattering"
    assert by["rain_noir"]["box"] == prompt["rain_noir"] and "rain" in by["rain_noir"]["sfx"][0]      # the main grid's videos too
    assert by["i2v_soft_smile"]["sfx"][1]
    assert by["t2i_futuristic_city"]["aspect"] == "21:9"
    assert by["t2v_skincare"]["format"] == "shorts" and by["t2v_skincare"]["dur"] == "6"
    assert not [e for e in out["errors"] if "pizazz" in e or "create_anything" in e or "shell" in e], out["errors"]


def test_library_reads_templates_again_after_an_edit(monkeypatch):
    """A prompt added to scripts/templates.py shows in the Prompt Library without restarting the Studio."""
    from studio_app import gallery
    gallery._templates()                                   # remember the file's current time
    monkeypatch.setattr(gallery, "_templates_mtime", -1.0)  # as if the file changed since then
    import importlib
    calls = []
    real = importlib.reload
    monkeypatch.setattr(importlib, "reload", lambda m: calls.append(m.__name__) or real(m))
    mod = gallery._templates()
    assert calls == ["templates"]
    assert any(t["category"] == "Image to Image" for t in mod.TEMPLATES)
    assert gallery._templates() is mod and calls == ["templates"]   # unchanged file: not read again
