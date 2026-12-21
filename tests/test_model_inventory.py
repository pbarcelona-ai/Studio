"""model_inventory.py: the Models & Hardware tab's downloaded models, sorted by function. Reads files only."""
from pathlib import Path

import pytest

from studio_app import model_inventory as mi

ROOT = Path(__file__).resolve().parents[1]


def _hub(tmp_path: Path, *repos: str) -> Path:
    hub = tmp_path / "hub"
    for r in repos:
        snap = hub / ("models--" + r.replace("/", "--")) / "snapshots" / "abc"
        snap.mkdir(parents=True)
        (snap / "config.json").write_text("{}", encoding="utf-8")
    (hub / "models--empty--repo" / "snapshots").mkdir(parents=True)          # started, nothing in it: not downloaded
    return hub


def test_cached_repos_needs_a_snapshot(tmp_path):
    assert mi.cached_repos(_hub(tmp_path, "Org/Model-A", "city96/FLUX.1-schnell-gguf")) == {"org/model-a", "city96/flux.1-schnell-gguf"}


def test_script_models_reads_text_and_stops_at_shared_constants(tmp_path):
    src = tmp_path / "make_x.py"
    src.write_text(
        'MODELS = {\n'
        '"one": dict(title="One", repo="Org/One",\n  config=\'MODEL_ID = "Org/One"\\nIP = "ostris/One-IP-Adapter"\'),\n'
        '}\n'
        'MODELS["two"] = dict(title="Two", repo="Org/Two", note="weights.safetensors")\n'
        '_SHARED = (\'GGUF_REPO = "Org/Not-Two-GGUF"\')\n'
        'MODELS["three"] = dict(MODELS["two"], title="Three", repo="Org/Three")\n', encoding="utf-8")
    got = mi.script_models(src)
    assert got["one"] == {"repos": ["Org/One", "Org/One"], "title": "One"}          # the IP-Adapter is optional
    assert got["two"]["repos"] == ["Org/Two"]                                       # not the constant defined after it
    assert got["three"]["title"] == "Three"


def test_downloaded_needs_every_repo():
    cached = {"org/a", "org/b"}
    assert mi.downloaded(["Org/A", "Org/B"], cached)
    assert not mi.downloaded(["Org/A", "Org/C"], cached)
    assert not mi.downloaded([], cached)


def test_real_scripts_parse():
    vids = mi.script_models(ROOT / "scripts" / "make_video.py")
    imgs = mi.script_models(ROOT / "scripts" / "make_image.py")
    assert vids["ltx_video"]["repos"][0] == "Lightricks/LTX-Video"
    assert "Wan-AI/Wan2.2-T2V-A14B-Diffusers" not in vids["cogvideox"]["repos"]     # the Wan constants after it are not its own
    assert imgs["flux1_schnell"]["title"].startswith("FLUX.1-schnell")


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    """An inventory with nothing on disk except what a test adds."""
    monkeypatch.setattr(mi, "hub_dir", lambda: _hub(tmp_path))
    monkeypatch.setattr(mi, "_vram_gb", lambda: (24.0, "Test GPU (24 GB)"))
    monkeypatch.setattr(mi, "_engines", lambda: {})
    monkeypatch.setattr(mi, "_vision", lambda: [])
    monkeypatch.setattr(mi, "_wan2gp", lambda: (False, set()))
    monkeypatch.setattr(mi, "_pika", lambda engine="pika_h3_flex": (24.4, 21.0) if engine.startswith("pika") else (0.0, 20.0))
    monkeypatch.setattr(mi, "_packs", lambda: [])
    monkeypatch.setattr(mi, "_sd_cli", lambda: [{"id": "flux2-klein-4b", "label": "FLUX.2 Klein 4B", "vram_gb": 8.0},
                                                 {"id": "flux2-klein-9b", "label": "FLUX.2 Klein 9B", "vram_gb": 12.0},
                                                 {"id": "flux1-dev", "label": "FLUX.1 Dev", "vram_gb": 15.5}])
    monkeypatch.setattr(mi, "adult_enabled", lambda: False)
    return monkeypatch


def test_columns_follow_create_anything(quiet):
    inv = mi.inventory()
    assert [c["title"] for c in inv["columns"]][:6] == ["Text to Image", "Image to Text", "Image to Image", "Text to Video",
                                                        "Video to Text", "Image to Video"]
    i2v = {m["id"]: m for m in next(c for c in inv["columns"] if c["id"] == "i2v")["models"]}
    assert i2v["pika_h3_flex"]["state"] == "partial" and i2v["pika_h3_flex"]["missing_gb"] == 24.4
    assert "still" in i2v


def test_too_big_is_left_out_everywhere(quiet):
    quiet.setattr(mi, "_packs", lambda: [
        {"id": "image", "title": "image", "apps": ["a"], "need_gb": 6.0, "gb": 12.0, "files": 3, "missing": 0, "missing_gb": 0.0},
        {"id": "video-h3", "title": "video-h3", "apps": [], "need_gb": 27.1, "gb": 75.0, "files": 8, "missing": 8, "missing_gb": 75.0},
        {"id": "video-ltx25", "title": "video-ltx25", "apps": [], "need_gb": 27.3, "gb": 66.0, "files": 2, "missing": 0, "missing_gb": 0.0},
    ])
    inv = mi.inventory()
    listed = {m["id"] for c in inv["columns"] for m in c["models"]}
    assert "pack:image" in listed
    assert "pack:video-ltx25" not in listed                                         # downloaded but too big: not listed
    assert {t["id"] for t in inv["too_big"]} == {"pack:video-h3", "pack:video-ltx25"}   # named, so the page drops them too


def test_no_gpu_hides_nothing(quiet):
    quiet.setattr(mi, "_vram_gb", lambda: (None, ""))
    quiet.setattr(mi, "_pika", lambda engine="pika_h3_flex": (0.0, 99.0))
    inv = mi.inventory()
    assert inv["too_big"] == []
    assert any(m["id"] == "pika_h3_flex" and m["state"] == "ready" for c in inv["columns"] for m in c["models"])


def test_page_has_the_card_and_script():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    models = page[page.index('id="panel-models"'): page.index('id="panel-prompts"')]
    assert 'id="dlModelsHost"' in models and 'id="dlModelsRefresh"' in models
    assert page.index("/static/js/models_downloaded.js") > page.index("/static/js/core.js")
    js = (ROOT / "web" / "static" / "js" / "models_downloaded.js").read_text(encoding="utf-8")
    assert '"/api/models/inventory"' in js
    for list_id in ("vmodels", "imodels", "amodels", "suggestBody", "packsVramHost"):
        assert list_id in js


def test_picture_models_carry_the_name_create_anything_runs(quiet):
    quiet.setattr(mi, "_packs", lambda: [
        {"id": "image-flux3", "title": "image-flux3", "apps": ["create-image"], "need_gb": 11.6, "gb": 17.8, "files": 5, "missing": 0, "missing_gb": 0.0},
        {"id": "image", "title": "image", "apps": ["z-image"], "need_gb": 6.2, "gb": 12.0, "files": 3, "missing": 0, "missing_gb": 0.0},
        {"id": "video-ltx25-uncensored", "title": "video-ltx25-uncensored", "apps": ["video-uncensored"], "need_gb": 20.0, "gb": 40.1,
         "files": 6, "missing": 0, "missing_gb": 0.0},
    ])
    inv = mi.inventory()
    col = lambda c: {m["id"]: m for m in next(x for x in inv["columns"] if x["id"] == c)["models"]}       # noqa: E731
    t2i = col("t2i")
    assert t2i["sd_cli:flux2-klein-9b"]["run"] == "flux2-klein-9b" and t2i["sd_cli:flux1-dev"]["run"] == "flux1-dev"
    assert "sd_cli:flux2-klein-4b" not in t2i                                       # the built-in one is the frame's default
    assert t2i["pack:image-flux3"]["run"] == "flux3-image-klein"
    assert t2i["pack:image"]["run"] == "z-image-turbo" and t2i["pack:image"]["label"] == "Z-Image-Turbo"   # its app: ~3x the runner
    assert col("i2i")["pack:image-flux3"]["run"] == ""                               # Image to Image runs its engines, not this
    listed = {m["id"] for c in inv["columns"] for m in c["models"]}
    assert "ltx25_uncensored" not in listed and "pack:video-ltx25-uncensored" not in listed     # adult models are off


def test_adult_on_lists_ltx25_uncensored_as_an_animator(quiet):
    quiet.setattr(mi, "adult_enabled", lambda: True)
    inv = mi.inventory()
    i2v = {m["id"]: m for m in next(c for c in inv["columns"] if c["id"] == "i2v")["models"]}
    assert i2v["ltx25_uncensored"]["state"] == "ready" and i2v["ltx25_uncensored"]["need_gb"] == 20.0


def test_an_ollama_model_bigger_than_the_card_is_offered_when_ram_holds_the_rest(monkeypatch):
    """qwen4 (37 GB) is the default writer on a 24 GB card with 64 GB of RAM: Ollama runs part of it on the CPU, so it is
    not "too big" and Suggested Models lists it (2026-12-21). One that fits neither is still left out."""
    from studio_app import gpus, model_inventory as mi
    monkeypatch.setattr(gpus, "system_ram_gb", lambda: 63.0)
    assert mi.ollama_need_gb(37.0, 23.9) is None                 # 23.9 + 0.7 x 63 = 68 GB
    assert mi.ollama_need_gb(17.7, 23.9) is None
    assert mi.ollama_need_gb(90.0, 23.9) == 90.0                 # fits neither the card nor the RAM
    monkeypatch.setattr(gpus, "system_ram_gb", lambda: 0.0)      # RAM unknown: the card alone decides
    assert mi.ollama_need_gb(37.0, 23.9) == 37.0
    assert mi.ollama_need_gb(None, 23.9) is None and mi.ollama_need_gb(37.0, None) is None
