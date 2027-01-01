"""Pika H3 Flex in Create Anything: its apps and pack, the render route's engine, and the page's pickers (no GPU, no network)."""
import json
import re
from pathlib import Path

import pytest

from local_runners import comfyui_runner, pika_flex
from local_runners.pantry import apply_inputs, resolve_values, validate_app
from studio_app import apps_routes, routes_post
from studio_app.api import Request
from studio_app.common import PlanError

ROOT = Path(__file__).resolve().parents[1]
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 400


class FakeComfy:
    specs: list = []
    fail = ""

    def __init__(self, *a, **k):
        self.base_url = "http://127.0.0.1:8188"

    def is_installed(self):
        return True

    def has_node(self, name):
        return True

    def cancel(self):
        pass

    def run(self, spec, on_progress=None):
        if self.fail:
            raise RuntimeError(self.fail)
        type(self).specs.append(spec)
        out = Path(spec["output_dir"]) / "out-00-clip.mp4"
        out.write_bytes(b"mp4" * 100)
        return {"ok": True, "output_path": str(out)}


@pytest.fixture
def studio(monkeypatch, tmp_path):
    import studio_app.gpus as gpus

    def picture(prompt, out_png, **kw):
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(PNG)
        return "fake-klein"
    monkeypatch.setattr(routes_post, "ROOT", tmp_path)
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", picture)
    monkeypatch.setattr(comfyui_runner, "ComfyUIRunner", FakeComfy)
    monkeypatch.setattr(gpus, "gpu_profile", lambda: {"tier": "standard_gpu", "backend": "cuda", "vram_gb": 24.0})
    monkeypatch.setattr(pika_flex, "missing_files", lambda engine: [])
    monkeypatch.setattr(FakeComfy, "specs", [])
    monkeypatch.setattr(FakeComfy, "fail", "")
    return tmp_path


def render(**body):
    return routes_post._v2_single_prompt_render(Request(query={}, body={"set": "probe", "mode": "video", "prompt": "a fox runs", **body}))


@pytest.mark.parametrize("engine", pika_flex.ENGINES)
def test_the_workflow_loads_exactly_the_files_of_the_pack(engine):
    folder = pika_flex.APPS_DIR / pika_flex.ENGINES[engine]
    assert validate_app(folder) == []
    man = pika_flex.manifest(engine)
    wf = json.loads((folder / "workflow.api.json").read_text(encoding="utf-8"))
    wf = apply_inputs(man, wf, resolve_values(man, {"image": "x.png", "prompt": "hello", "duration": 7, "seed": 5}), uploaded_names={"image": "x.png"})
    for node in wf.values():                                        # every link points at a node that exists
        assert all(v[0] in wf for v in node["inputs"].values() if isinstance(v, list))
    loaded = {v for n in wf.values() for k, v in n["inputs"].items() if k in ("unet_name", "lora_name", "clip_name", "vae_name", "model_name")}
    assert loaded == {Path(m["file"]).name for m in man["models"]}
    pack = json.loads((ROOT / "packs" / f"{man['pack']}.json").read_text(encoding="utf-8"))
    assert loaded <= {m["name"] for m in pack["models"]}
    if engine == "ltx25_uncensored":                                # LTX-2.5 (apps/video's workflow with the uncensored files)
        assert wf["398:376"]["inputs"]["value"] == "hello" and wf["398:362"]["inputs"]["value"] == 7
        return
    assert wf["105:104"]["inputs"]["prompt"] == "hello" and wf["105:111"]["inputs"]["value"] == 7 and wf["105:15"]["inputs"]["noise_seed"] == 5
    sampled = wf[wf["105:16"]["inputs"]["model"][0]]                # the LoRA is in the sampled model, not left beside it
    assert "LoraLoaderModelOnly" in (sampled["class_type"], wf[sampled["inputs"]["model"][0]]["class_type"])


def test_each_model_has_its_own_schedule():
    def wf(engine):
        return json.loads((pika_flex.APPS_DIR / pika_flex.ENGINES[engine] / "workflow.api.json").read_text(encoding="utf-8"))
    flex, turbo = wf("pika_h3_flex"), wf("pika_h3_flex_turbo")
    assert len(flex["105:9"]["inputs"]["sigmas"].split(",")) == 7 and flex["105:17"]["inputs"]["sampler_name"] == "lcm"
    assert turbo["105:9"]["inputs"]["steps"] == 4 and turbo["105:135"]["inputs"]["shift_video"] == 6.0


@pytest.mark.parametrize("engine", pika_flex.ENGINES)
def test_create_anything_makes_the_clip_with_the_picked_model(studio, engine):
    res = render(engine=engine, duration=8, seed=11, prompt='a fox runs, birds singing, and says "hello"')
    spec = FakeComfy.specs[0]
    assert res["model"] == engine and res["duration"] == 8
    assert Path(spec["app_dir"]).name == pika_flex.ENGINES[engine]
    assert spec["values"]["duration"] == 8 and spec["values"]["seed"] == 11
    assert "birds singing" in spec["values"]["prompt"]              # it makes the sound: sound cues are not removed
    assert len(list((studio / "projects/prompts/probe/videos").glob("*.mp4"))) == 1


def test_a_short_length_and_negative_words_are_said_not_hidden(studio):
    res = render(engine="pika_h3_flex", duration=3, negative_prompt="blurry")
    assert res["duration"] == 5 and FakeComfy.specs[0]["values"]["duration"] == 5
    assert any("5 s, not 3 s" in w for w in res["warnings"]) and any("no negative prompt" in w for w in res["warnings"])


def test_a_failure_is_an_error_not_a_zoom_over_the_picture(studio, monkeypatch):
    monkeypatch.setattr(FakeComfy, "fail", "out of memory")
    with pytest.raises(PlanError, match="out of memory"):
        render(engine="pika_h3_flex")
    assert not list((studio / "projects/prompts/probe/videos").glob("*.mp4"))


def test_missing_files_are_said_before_anything_is_made(studio, monkeypatch):
    monkeypatch.setattr(pika_flex, "missing_files", lambda engine: [{"gb": 20.97}, {"gb": 1.96}])
    with pytest.raises(PlanError, match=r"2 files, 22\.9 GB.*video-pika-h3"):
        render(engine="pika_h3_flex")
    assert not (studio / "projects/prompts/probe").exists()


def test_not_on_a_mac(studio, monkeypatch):
    import studio_app.gpus as gpus
    monkeypatch.setattr(gpus, "gpu_profile", lambda: {"tier": "standard_gpu", "backend": "mps", "vram_gb": 32.0})
    with pytest.raises(PlanError, match="NVIDIA"):
        render(engine="pika_h3_flex_turbo")


def test_missing_files_looks_in_the_models_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_MODELS_DIR", str(tmp_path))
    rows = pika_flex.missing_files("pika_h3_flex")
    assert len(rows) == 5
    for m in rows:
        p = tmp_path / m["dir"] / Path(m["file"]).name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    assert pika_flex.missing_files("pika_h3_flex") == []
    assert [Path(m["file"]).name for m in pika_flex.missing_files("pika_h3_flex_turbo")] == ["pika_h3_flex_turbo_4step_fl2va.safetensors"]


def test_delete_all_unused_keeps_the_files():
    assert {f.lower() for f in pika_flex.model_files()} <= apps_routes._builtin_engine_files()


def test_both_pickers_offer_them():
    html = (ROOT / "web/index.html").read_text(encoding="utf-8")
    js = (ROOT / "web/static/js/create_anything.js").read_text(encoding="utf-8")
    for sel in ("caT2vModel", "caI2vModel"):
        box = re.search(rf'<select id="{sel}".*?</select>', html, re.S).group(0)
        assert all(f'value="{e}"' in box for e in pika_flex.ENGINES), sel
    named = re.search(r"const PIKA = .*", js).group(0) + re.search(r"const LTX_UC = .*", js).group(0)
    assert all(f'"{e}"' in named for e in pika_flex.ENGINES)
    assert all(re.search(rf'<option value="{e}" data-adult hidden disabled>', html) for e in pika_flex.ADULT_ENGINES)


def test_the_progress_bar_follows_the_steps_and_never_goes_back():
    seen = []
    on = pika_flex.page_progress(seen.append)
    for ev in ({"event": "preview"}, {"node": "CLIPLoader"}, {"node": "SamplerCustomAdvanced"},
               {"node": "SamplerCustomAdvanced", "step": 3, "steps": 6}, {"node": "CLIPLoader"}, {"node": "VAEDecode"}, {"progress": 1.0}):
        on(ev)
    assert seen[2] == {"phase": "generating", "step": 3, "total": 6, "progress": 0.5}
    assert [s["progress"] for s in seen] == [0.02, 0.15, 0.5, 0.5, 0.85]


# ---- LTX-2.5 uncensored: the same engine table, for adults only
def test_ltx25_uncensored_is_refused_while_adult_models_are_off(monkeypatch):
    monkeypatch.setattr(pika_flex, "_adult_enabled", lambda: False)
    assert "adult" in pika_flex.problem("ltx25_uncensored", FakeComfy())
    monkeypatch.setattr(pika_flex, "_adult_enabled", lambda: True)
    monkeypatch.setattr(pika_flex, "missing_files", lambda e: [])
    assert pika_flex.problem("ltx25_uncensored", FakeComfy()) == ""
    assert pika_flex.clip_seconds(1, "ltx25_uncensored") == 2 and pika_flex.clip_seconds(30, "ltx25_uncensored") == 10
    assert pika_flex.clip_seconds(1) == pika_flex.MIN_SECONDS                     # Pika's own range is unchanged


# ---- the movie runner: the Models tab's "pika_h3_flex_i2v" tick runs the app on this computer
def test_the_movie_runner_animates_each_keyframe_with_the_app(tmp_path, monkeypatch):
    import run_local_model as rlm
    monkeypatch.setattr(comfyui_runner, "ComfyUIRunner", FakeComfy)
    monkeypatch.setattr(pika_flex, "missing_files", lambda e: [])
    FakeComfy.specs, FakeComfy.fail = [], ""
    csv_path = tmp_path / "all_shots.csv"
    csv_path.write_text("chapter,shot,prompt,negative,width,height,frames,steps,guidance,seed\n"
                        "a,1,a fox runs,,832,480,121,,,5\na,2,a fox sleeps,,832,480,240,,,6\n", encoding="utf-8")
    kf = tmp_path / "kf"
    kf.mkdir()
    for n in (1, 2):
        (kf / f"image-{n:04d}.png").write_bytes(PNG)
    out = tmp_path / "videos"
    assert rlm.app_clips("pika_h3_flex_i2v", csv_path, range(1, 3), kf, out) == 0
    assert sorted(p.name for p in out.iterdir()) == ["shot-0001.mp4", "shot-0002.mp4"]
    assert [(s["values"]["prompt"], s["values"]["duration"], s["values"]["seed"]) for s in FakeComfy.specs] == \
        [("a fox runs", 5, 5), ("a fox sleeps", 10, 6)]                           # 121 and 240 frames at 24 fps


def test_pika_on_this_computer_needs_its_files_and_the_memory(monkeypatch):
    from studio_app import gpus
    import run_local_model as rlm
    monkeypatch.setattr(gpus, "gpu_memory", lambda s, g: (24, True))
    monkeypatch.setattr(rlm, "app_problem", lambda m: "Pika H3 Flex is not downloaded yet")
    assert "not downloaded" in gpus.model_blocker("pika_h3_flex_i2v", "computer", "local")
    monkeypatch.setattr(rlm, "app_problem", lambda m: "")
    assert gpus.model_blocker("pika_h3_flex_i2v", "computer", "local") is None
    monkeypatch.setattr(gpus, "gpu_memory", lambda s, g: (16, True))
    assert "GPU memory" in gpus.model_blocker("pika_h3_flex_i2v", "computer", "local")
    assert "Hugging Face Space" in gpus.model_blocker("pika_h3_flex_i2v", "kaggle", "NvidiaTeslaT4")     # no Kaggle notebook


# ---- ComfyUI off: Studio starts it, as for pictures (2027-01-01: the Models page greyed Pika out, "ComfyUI is not answering")
class OffComfy(FakeComfy):
    up = False

    def is_installed(self):
        return type(self).up


def test_a_comfyui_that_is_off_is_started_not_reported(monkeypatch):
    from local_runners import comfyui_lifecycle as life
    monkeypatch.setattr(pika_flex, "missing_files", lambda e: [])
    calls = []

    def ensure(base_url=None, wait_ready_s=0.0, **k):
        calls.append(wait_ready_s)
        if wait_ready_s > 0:
            OffComfy.up = True                           # ready within the wait
        return {"status": "started", "ready": wait_ready_s > 0}
    monkeypatch.setattr(life, "ensure_comfyui_started", ensure)
    OffComfy.up = False
    assert pika_flex.problem("pika_h3_flex", OffComfy(), wait_s=0.0) == ""          # the page: starting, not greyed
    assert pika_flex.problem("pika_h3_flex", OffComfy()) == ""                      # a clip: waits until it answers
    assert calls == [0.0, 90.0]


def test_a_comfyui_that_cannot_start_says_why(monkeypatch):
    from local_runners import comfyui_lifecycle as life
    monkeypatch.setattr(pika_flex, "missing_files", lambda e: [])
    OffComfy.up = False
    for status, words in (("not_installed", "not installed"), ("exited_early", "comfyui_autostart.log"),
                          ("started", "not ready in time")):
        monkeypatch.setattr(life, "ensure_comfyui_started", lambda _s=status, **k: {"status": _s, "ready": False})
        why = pika_flex.problem("pika_h3_flex", OffComfy(), wait_s=0.0 if status != "started" else 90.0)
        assert "not answering" in why and words in why, why
    monkeypatch.setattr(life, "ensure_comfyui_started", lambda **k: 1 / 0)             # no way to start it
    assert "could not start it" in pika_flex.problem("pika_h3_flex", OffComfy())
