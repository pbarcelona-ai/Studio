"""Add a model (Models & Hardware): scripts/studio_app/model_add.py."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from studio_app import apps_routes, config, model_add as ma
from studio_app.common import PlanError

WF = {
    "3": {"class_type": "KSampler", "inputs": {"seed": 42, "steps": 4, "model": ["10", 0], "positive": ["6", 0], "negative": ["7", 0]},
          "_meta": {"title": "KSampler"}},
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
    "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "a cat", "clip": ["11", 0]}, "_meta": {"title": "Positive"}},
    "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry", "clip": ["11", 0]}, "_meta": {"title": "CLIP Text Encode"}},
    "10": {"class_type": "UNETLoader", "inputs": {"unet_name": "newmodel_fp8.safetensors", "weight_dtype": "default"}},
    "11": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "flux2"}},
    "12": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "x"}, "_meta": {"title": "Save Image"}},
}


@pytest.fixture
def roots(tmp_path, monkeypatch):
    for d in ("apps", "packs", "models"):
        (tmp_path / d).mkdir()
    monkeypatch.setattr(apps_routes, "_apps_root", lambda: tmp_path / "apps")
    monkeypatch.setattr(apps_routes, "_packs_root", lambda: tmp_path / "packs")
    monkeypatch.setattr(apps_routes, "_models_root", lambda: tmp_path / "models")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    (tmp_path / "models.md").write_text("# Models\n", encoding="utf-8")
    monkeypatch.setattr(ma, "ollama_models", lambda: [])
    return tmp_path


def test_a_link_an_org_name_and_an_ollama_name_are_told_apart():
    assert ma.parse_ref("https://huggingface.co/Org/Model-X/tree/main") == {"kind": "hf", "repo": "Org/Model-X"}
    assert ma.parse_ref("Org/Model-X") == {"kind": "hf", "repo": "Org/Model-X"}
    assert ma.parse_ref("qwen3:14b") == {"kind": "ollama", "name": "qwen3:14b"}
    assert ma.parse_ref("hf.co/org/Writer-GGUF:Q4_K_M")["kind"] == "ollama"
    with pytest.raises(PlanError):
        ma.parse_ref("")


def _info(task, files, tags=(), gated=False):
    return SimpleNamespace(pipeline_tag=task, tags=list(tags) + ["license:apache-2.0"], gated=gated,
                           siblings=[SimpleNamespace(rfilename=f, size=int(g * 1e9)) for f, g in files])


def test_a_picture_model_is_checked_against_this_gpu(monkeypatch):
    monkeypatch.setattr(ma, "_vram_gb", lambda: 24.0)
    out = ma.check_hf("org/pic", _info("text-to-image", [("model_fp8.safetensors", 9.0), ("vae/vae.safetensors", 0.3), ("README.md", 0)]))
    assert out["kind"] == "image" and out["fits"] and out["weights_gb"] == 9.0 and "Steps 10-13" in out["steps"]
    assert "workflow" in out["note"] and out["license"] == "apache-2.0"
    big = ma.check_hf("org/big", _info("text-to-image", [("model_bf16.safetensors", 32.0)]))
    assert not big["fits"] and "more than this GPU" in big["note"]


def test_a_gguf_writer_is_pulled_at_q8_or_the_best_quantisation_that_fits(monkeypatch):
    monkeypatch.setattr(ma, "_vram_gb", lambda: 24.0)
    out = ma.check_hf("org/W-GGUF", _info("text-generation", [("W-Q4_K_M.gguf", 9.0), ("W-Q8_0.gguf", 17.0), ("W-F16.gguf", 32.0)]))
    assert out["ollama"] == "hf.co/org/W-GGUF:Q8_0" and out["fits"]
    small = ma.check_hf("org/B-GGUF", _info("text-generation", [("B-Q4_K_M.gguf", 18.0), ("B-Q8_0.gguf", 34.0), ("B-BF16.gguf", 64.0)]))
    assert small["ollama"] == "hf.co/org/B-GGUF:Q4_K_M"                    # Q8_0 does not fit 24 GB
    none = ma.check_hf("org/W", _info("text-generation", [("model.safetensors", 16.0)]))
    assert none["ollama"] == "" and "GGUF" in none["note"]


def test_the_workflow_roles_and_files_are_found():
    info = ma.read_workflow(json.dumps(WF))
    assert [r["node"] for r in info["roles"]["prompt"]] == ["6"] and [r["node"] for r in info["roles"]["negative"]] == ["7"]
    assert info["roles"]["seed"][0]["node"] == "3" and info["roles"]["width"][0]["value"] == 1024
    assert {(f["name"], f["dir"]) for f in info["files"]} == {("newmodel_fp8.safetensors", "diffusion_models"),
                                                             ("qwen_3_4b.safetensors", "text_encoders"), ("flux2-vae.safetensors", "vae")}
    assert info["outputs"] == [{"node": "9", "type": "image", "label": "Save Image"}] and not info["problems"]
    with pytest.raises(PlanError, match="Export \\(API\\)"):
        ma.read_workflow(json.dumps({"nodes": [], "links": []}))


def test_saved_it_is_a_pack_the_steps_offer_and_draw_with(roots, monkeypatch):
    files = ma.match_files(ma.read_workflow(WF)["files"], [{"file": "split/newmodel_fp8.safetensors", "gb": 9.0}], "org/pic")
    assert [f["state"] for f in files] == ["download", "missing", "missing"]
    r = ma.save({"name": "New Model", "kind": "image", "repo": "org/pic", "workflow": json.dumps(WF), "roles": {"negative": "7.text"},
                 "files": [{"repo": "org/pic", "file": "split/newmodel_fp8.safetensors", "dir": "diffusion_models", "gb": 9.0},
                           {"repo": "org/enc", "file": "qwen_3_4b.safetensors", "dir": "text_encoders", "gb": 8.0}]})
    assert r["pack"] == "image-user-new-model" and r["inputs"] == ["prompt", "negative", "width", "height", "seed"]
    app = json.loads((roots / "apps" / "user-new-model" / "app.json").read_text(encoding="utf-8"))
    assert app["inputs"][0]["bind"] == [{"node": "6", "field": "text"}] and app["outputs"][0]["node"] == "9"
    from local_runners import pantry
    assert pantry.validate_app(roots / "apps" / "user-new-model") == []
    from studio_app import routes_get
    images, _ = routes_get.model_pack_choices()
    assert any(p["id"] == "pack:image-user-new-model" and not p["ready"] for p in images)
    assert ma.added()["packs"][0]["missing_gb"] == 17.0
    with pytest.raises(PlanError, match="added before"):
        ma.save({"name": "New Model", "workflow": json.dumps(WF), "files": [{"repo": "a/b", "file": "x.safetensors"}]})

    seen = {}

    class Runner:
        def run(self, spec, on_progress=None):
            seen.update(spec["values"])
            made = Path(spec["output_dir"]) / "out.png"
            from PIL import Image
            Image.new("RGB", (8, 8)).save(made)
            return {"output_path": str(made)}
    import local_runners.comfyui_runner as cr
    monkeypatch.setattr(cr, "ComfyUIRunner", Runner)
    out = roots / "shot.png"
    assert ma.step_render("pack:image-user-new-model", "a fox", out, negative="text", seed=7, aspect_ratio="16:9") == "pack:image-user-new-model"
    assert out.is_file() and seen["prompt"] == "a fox" and seen["seed"] == 7 and seen["width"] > seen["height"]
    assert ma.step_render("pack:image-none", "a fox", out) == ""              # a pack without a step app: the usual engines

    (roots / "models" / "diffusion_models").mkdir()
    (roots / "models" / "diffusion_models" / "newmodel_fp8.safetensors").write_bytes(b"x" * 10)
    res = ma.remove({"kind": "pack", "id": "image-user-new-model", "delete_files": True})
    assert res["removed"] == "image-user-new-model" and not (roots / "apps" / "user-new-model").exists()
    assert not (roots / "models" / "diffusion_models" / "newmodel_fp8.safetensors").exists()
    log = (roots / "models.md").read_text(encoding="utf-8")
    assert "added `New Model`" in log and "removed `New Model`" in log


def test_a_gguf_clip_loader_reads_text_encoders_and_a_file_name_cannot_leave_models(roots):
    wf = dict(WF, **{"13": {"class_type": "DualCLIPLoaderGGUF", "inputs": {"clip_name1": "t5-q8.gguf", "clip_name2": "clip_l.safetensors"}}})
    dirs = {f["name"]: f["dir"] for f in ma.read_workflow(wf)["files"]}
    assert dirs["t5-q8.gguf"] == "text_encoders" and dirs["clip_l.safetensors"] == "text_encoders"
    for bad in ("../../evil.safetensors", "C:/x.safetensors", "notes.txt"):
        with pytest.raises(PlanError):
            ma.save({"name": "Bad", "workflow": json.dumps(WF), "files": [{"repo": "a/b", "file": "x.safetensors", "name": bad}]})


def test_only_models_added_here_can_be_removed_here(roots):
    from studio_app.api import HttpError
    with pytest.raises(HttpError):
        ma.remove({"kind": "pack", "id": "image-krea2"})


JS = Path(__file__).parent / "js"


@pytest.mark.skipif(not __import__("shutil").which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_the_card_checks_pulls_reads_a_workflow_saves_downloads_and_removes():
    import subprocess
    r = subprocess.run(["node", "modeladd.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["listed"] and out["pullShown"] and out["pulled"] and out["workflowShown"] and out["savedNote"] and out["download"]
    assert out["promptRole"] == "6.text" and out["saved"] == {"roles": {"prompt": "6.text", "negative": "none", "seed": "none",
        "width": "none", "height": "none", "image": "none"}, "files": ["m.safetensors"], "output": "9"}
    assert out["remove"] == {"kind": "pack", "id": "image-user-pic", "delete_files": True}
