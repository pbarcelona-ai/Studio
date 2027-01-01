"""A downloaded model can be picked on Models & Hardware for the open project's film steps, as in Step 03's picker
(2026-12-21): GET /api/models/step_choices names the steps that really draw with each downloaded model; the page's "Use for"
boxes and Suggested Models save the pick through POST /api/v2_step_models."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studio_app import routes_get, routes_post

ROOT = Path(__file__).resolve().parents[1]
JS = Path(__file__).parent / "js"


def _plan(override19=""):
    opt = lambda i, ready=True: {"id": i, "label": i, "ready": ready}                          # noqa: E731
    return {"steps": {
        "8": {"category": "llm", "options": [opt("kokoro")], "override": ""},                 # not a model step
        "11": {"category": "image", "options": [opt("flux2-klein-4b"), opt("pack:image"), opt("pack:image-krea2")], "override": ""},
        "16": {"category": "voice", "options": [opt("kokoro"), opt("qwen3_tts", False)], "override": ""},
        "19": {"category": "video", "options": [opt("wan2gp"), opt("pika_h3_flex"), opt("local_animatic")], "override": override19}}}


def test_each_downloaded_model_lists_the_steps_that_draw_with_it(monkeypatch):
    from studio_app import model_inventory
    inv = {"columns": [{"id": "t2v", "models": [{"id": "pika_h3_flex", "state": "ready"}, {"id": "still", "state": "ready"},
                                               {"id": "ltx25", "state": "partial"}]},
                       {"id": "t2i", "models": [{"id": "flux2_klein_4b", "state": "ready"}, {"id": "pack:image", "state": "ready"},
                                                {"id": "pack:image-krea2", "state": "ready"}]},
                       {"id": "sound", "models": [{"id": "kokoro", "state": "ready"}, {"id": "qwen3_tts", "state": "ready"}]}]}
    monkeypatch.setattr(model_inventory, "inventory", lambda: inv)
    monkeypatch.setattr(routes_get, "build_step_hardware_plan", lambda slug="": _plan("pika_h3_flex"))
    got = routes_get.downloaded_step_choices("demo")["models"]
    steps = {k: [(c["step"], c["pick"]) for c in v] for k, v in got.items()}
    assert steps["pika_h3_flex"] == [(19, "pika_h3_flex")] and got["pika_h3_flex"][0]["picked"]
    assert steps["still"] == [(19, "local_animatic")]                       # the animated still is Step 19's animatic
    assert steps["flux2_klein_4b"] == [(11, "flux2-klein-4b")]
    assert steps["pack:image"] == [(11, "pack:image")]                      # Z-Image draws by name
    assert steps["pack:image-krea2"] == [(11, "pack:image-krea2")]          # Krea 2 draws with its krea-2 app
    assert steps["kokoro"] == [(16, "kokoro")]                              # not the LLM step 08
    assert steps["qwen3_tts"] == []                                         # the step's picker has it, not ready
    assert "ltx25" not in got                                               # only part downloaded
    assert routes_get.downloaded_step_choices("")["project"] == ""


def test_a_flux3_or_z_image_pick_draws_with_its_app():
    assert routes_get._step_draws_with("pack:image") and routes_get._step_draws_with("pack:image-flux3")
    assert routes_get._step_draws_with("pack:image-moss") and routes_get._step_draws_with("pack:image-krea2")
    assert not routes_get._step_draws_with("pack:image-qwen-edit")          # no step app and not drawn by name
    src = (ROOT / "scripts" / "studio_app" / "routes_post.py").read_text(encoding="utf-8")
    assert "if not model and step_pref.lower() in FLUX3_MODEL_NAMES | ZIMAGE_MODEL_NAMES:" in src


def test_a_z_image_pick_saved_as_its_pack_is_drawn_by_name(tmp_path):
    (tmp_path / "step_models.json").write_text('{"11": "pack:image", "13": "pack:image-flux3"}', encoding="utf-8")
    assert routes_post._infer_step_default_model(tmp_path / "assets" / "cast_refs" / "fox.png") == "z-image-turbo"
    assert routes_post._infer_step_default_model(tmp_path / "assets" / "sets" / "field.png") == "flux3-image-klein"


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_the_models_page_picks_a_downloaded_model_for_the_film_steps():
    r = subprocess.run(["node", "modelpicks.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["pikaBoxes"] == ["19"] and out["kokoroBoxes"] == ["15", "16"] and out["kokoroBesideLabel"]
    assert not out["disabled"]
    assert out["afterPick"] == {"19": "pika_h3_flex"} and out["pikaTicked"]
    assert out["pikaClearedAtOnce"] and out["afterSwitch"] == {"19": "wan2gp"} and out["step19Ticked"] == ["wan2gp"]
    assert out["afterUnpick"] == {"16": "kokoro"}                           # unticked: Step 19 back to Auto, Step 16 kept
    assert {"project": "demo", "step": "19", "model_id": "auto"} in out["saved"]


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_with_no_project_open_the_boxes_say_why():
    r = subprocess.run(["node", "modelpicks.js", "none"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["pikaBoxes"] == ["19"] and out["disabled"] and out["why"]


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_a_project_chosen_on_the_models_page_takes_the_picks_without_opening_it():
    """2026-12-21: the step boxes were greyed until a project was opened; the page now has its own project choice."""
    r = subprocess.run(["node", "modelpicks.js", "chosen"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["options"] == ["", "demo"] and not out["disabled"]
    assert out["afterPick"] == {"19": "pika_h3_flex"}
    assert {"project": "demo", "step": "19", "model_id": "pika_h3_flex"} in out["saved"]


def test_a_pick_in_the_steps_folder_is_the_one_that_draws(tmp_path):
    import step_layout
    pd = step_layout.project_path(tmp_path / "film")
    (tmp_path / "film/steps/03_hardware").mkdir(parents=True)
    (tmp_path / "film/steps/03_hardware/step_models.json").write_text('{"18": "flux2-klein-9b", "13": "flux1-dev", "10": "z-image-turbo", '
                                                                 '"11": "flux1-schnell"}')
    assert "13_static_sets" in (pd / "assets/sets/den.png").as_posix()
    assert routes_post._infer_step_default_model(pd / "assets/props/watch.png") == "z-image-turbo"
    assert routes_post._infer_step_default_model(pd / "assets/cast_refs/fox.png") == "flux1-schnell"
    assert routes_post._infer_step_default_model(pd / "assets/turnarounds/fox_front.png") == "flux1-schnell"     # the cast's
    assert routes_post._infer_step_default_model(pd / "keyframes/S001-01.png") == "flux2-klein-9b"
    assert routes_post._infer_step_default_model(pd / "assets/sets/den.png") == "flux1-dev"


def test_krea_2_and_moss_draw_text_only_with_their_rewriters_off(tmp_path, monkeypatch):
    """2027-01-01: Krea 2 and MOSS-Image can be picked for Steps 10-13. Each pack names its step app; both are text only,
    and a film step's prompt is drawn as written (the apps' own prompt rewriters off)."""
    from local_runners import pantry
    from studio_app import model_add
    assert model_add.step_app_for("pack:image-krea2")[1]["id"] == "krea-2"
    assert model_add.step_app_for("pack:image-moss")[1]["id"] == "moss-image"
    assert not model_add.step_app_takes_image("pack:image-krea2") and not model_add.step_app_takes_image("pack:image-moss")
    assert pantry.validate_app(ROOT / "apps" / "krea-2") == []
    wf = json.loads((ROOT / "apps" / "krea-2" / "workflow.api.json").read_text(encoding="utf-8"))
    assert not any(n["class_type"].startswith("Lora") for n in wf.values())          # no style LoRA: Krea 2 itself
    seen = {}

    class Runner:
        def run(self, spec, on_progress=None):
            seen[Path(spec["app_dir"]).name] = spec["values"]
            made = Path(spec["output_dir"]) / "out.png"
            from PIL import Image
            Image.new("RGB", (8, 8)).save(made)
            return {"output_path": str(made)}
    import local_runners.comfyui_runner as cr
    monkeypatch.setattr(cr, "ComfyUIRunner", Runner)
    for pick in ("pack:image-krea2", "pack:image-moss"):
        assert model_add.step_render(pick, "a red kite over a field", tmp_path / "set.png", seed=3, aspect_ratio="16:9") == pick
    assert seen["krea-2"]["enhance"] is False and seen["moss-image"]["rewrite"] is False
    assert seen["krea-2"]["prompt"] == "a red kite over a field" and seen["krea-2"]["width"] > seen["krea-2"]["height"]
    assert (seen["moss-image"]["width"], seen["moss-image"]["height"]) == (1280, 768)      # from its list of sizes, nearest 16:9


def test_a_picture_drawn_from_other_pictures_stays_on_the_usual_engines():
    src = (ROOT / "scripts" / "studio_app" / "routes_post.py").read_text(encoding="utf-8")
    assert ("if model_add.step_app_for(step_pref) and (not from_pictures or model_add.step_app_takes_image(step_pref)):"
            in src)
    assert "from_pictures = has_valid_refs or has_mask or bool(angle_move)" in src


def test_the_step_lists_name_the_picture_packs():
    images, videos = routes_get.model_pack_choices()
    names = {p["id"]: p["label"] for p in images}
    assert names["pack:image-krea2"] == "Krea 2" and names["pack:image-moss"] == "MOSS-Image"
    assert names["pack:image"] == "Z-Image-Turbo" and names["pack:image-flux3"] == "FLUX 3 Image Klein"
    assert {p["id"]: p["label"] for p in videos}["pack:video-wan-camera"] == "Wan camera moves"      # the Models page's name
