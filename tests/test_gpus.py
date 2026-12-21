"""Which model can run where: memory lookups and the reasons a combination is refused."""
import pytest

from studio_app import gpus
from studio_app.common import PlanError


@pytest.fixture(autouse=True)
def no_local_gpu(monkeypatch):
    monkeypatch.setattr(gpus, "local_gpus", lambda: [])
    monkeypatch.setattr(gpus, "all_gpus", lambda: [])
    monkeypatch.delenv("HF_TOKEN", raising=False)


def test_gpu_memory_known_and_unknown():
    assert gpus.gpu_memory("kaggle", "NvidiaTeslaT4") == (15, False)
    assert gpus.gpu_memory("kaggle", "NvidiaH100") == (80, True)
    assert gpus.gpu_memory("huggingface", "ZeroGPU") == (None, None)


def test_local_gpu_memory_and_ampere_flag(monkeypatch):
    monkeypatch.setattr(gpus, "local_gpus", lambda: [("RTX 4090", 24, "8.9")])
    assert gpus.gpu_memory("computer", "local") == (24, True)
    monkeypatch.setattr(gpus, "local_gpus", lambda: [("gfx1100", 24, "gfx1100")])
    assert gpus.gpu_memory("computer", "local") == (24, None)


def test_upscaler_needs_ampere_and_memory(monkeypatch):
    assert "Ampere" in gpus.model_blocker("upscale_flashvsr", "kaggle", "NvidiaTeslaT4")
    assert gpus.model_blocker("upscale_flashvsr", "kaggle", "NvidiaL4") is None
    assert gpus.model_blocker("upscale_seedvr2_7b", "kaggle", "NvidiaTeslaT4") is None          # 15 GB >= its 12 GB minimum
    monkeypatch.setattr(gpus, "gpu_memory", lambda service, gpu: (4, True))
    assert "at least 8 GB" in gpus.model_blocker("upscale_seedvr2_3b", "kaggle", "NvidiaL4")
    assert "no public Hugging Face Space" in gpus.model_blocker("upscale_x2", "huggingface", "ZeroGPU")


def test_image_to_video_and_space_only_models():
    assert gpus.model_blocker("ltx_video_i2v", "kaggle", "NvidiaTeslaT4") is None
    assert "Hugging Face Space" in gpus.model_blocker("pika_h3_flex_i2v", "kaggle", "NvidiaTeslaT4")
    assert gpus.model_blocker("pika_h3_flex_i2v", "huggingface", "ZeroGPU") is None


def test_tpu_rules():
    assert gpus.model_blocker("tpu_wan", "computer", "local") == "TPU runs are only offered through Kaggle"
    assert gpus.model_blocker("tpu_wan", "kaggle", "NvidiaTeslaT4") == "needs the TPU v5e-8 accelerator"
    assert gpus.model_blocker("ltx_video", "kaggle", "TpuV5E8") == "needs a CUDA GPU, not a TPU"


def test_gated_model_needs_a_token(monkeypatch):
    assert "HF_TOKEN" in gpus.model_blocker("sd35_medium", "computer", "local")
    monkeypatch.setenv("HF_TOKEN", "x")
    assert gpus.model_blocker("sd35_medium", "computer", "local") is None
    assert "Hugging Face token" in gpus.model_blocker("sd35_medium", "kaggle", "NvidiaTeslaT4")


def test_blockers_table_is_consistent():
    table = gpus.blockers()
    assert table["upscale_flashvsr"]["kaggle"]["NvidiaTeslaT4"]
    assert "NvidiaL4" not in table["upscale_flashvsr"]["kaggle"]


def test_suggestions_validate_input():
    with pytest.raises(PlanError, match="choose a look"):
        gpus.suggestions("nonsense", "kaggle", "NvidiaTeslaT4")
    from studio_app import gpus as g
    import model_advisor
    look = next(iter(model_advisor.LOOKS))
    with pytest.raises(PlanError, match="where to run"):
        g.suggestions(look, "kaggle", "NoSuchGpu")
    out = g.suggestions(look, "kaggle", "NvidiaTeslaT4")
    assert out["service"] == "kaggle" and "steps" in out


def test_cloud_api_service_memory_and_blocker(monkeypatch):
    assert gpus.gpu_memory("cloud_api", "fast") == (80, True)
    import run_cloud_api
    monkeypatch.setattr(run_cloud_api, "load_api_keys", lambda: {})
    assert "FAL_KEY" in gpus.gpu_blocker("cloud_api", "fast")
    monkeypatch.setattr(run_cloud_api, "load_api_keys", lambda: {"fal": "key123"})
    assert gpus.gpu_blocker("cloud_api", "fast") is None


def test_apple_silicon_local_gpu_on_darwin(monkeypatch):
    # Undo fixture monkeypatch for local_gpus
    monkeypatch.undo()
    monkeypatch.setattr(gpus.sys, "platform", "darwin")
    apple_gpu = {"name": "Apple M3 Pro", "vendor": "Apple", "gb": 18.0, "shared": True, "cap": "MPS", "nvidia_ready": False, "rocm_ready": False, "mps_ready": True}
    monkeypatch.setattr(gpus, "all_gpus", lambda: [apple_gpu])
    assert gpus.local_gpus() == [("Apple M3 Pro", 18.0, "MPS")]



def test_suggestions_for_this_computer_follow_what_is_on_it(monkeypatch):
    """2026-12-20: the Suggested Models card offered Qwen 2.5 72B, FLUX.1-dev and Wan 2.1 here, and removed models as choices."""
    from studio_app import gpus as g, model_inventory
    inv = {"columns": [{"models": [{"id": "flux2_klein_4b"}, {"id": "wan2gp"}, {"id": "pika_h3_flex"}, {"id": "kokoro"},
                                   {"id": "engine:realesrgan"}]}]}
    monkeypatch.setattr(model_inventory, "inventory", lambda: inv)
    monkeypatch.setattr(g, "_ollama_writers", lambda timeout=1.5: ["qwen3.8:27b"])
    monkeypatch.setattr(g, "gpu_blocker", lambda *a: None)
    monkeypatch.setattr(g, "model_blocker", lambda m, *a: g.RETIRED_HERE.get(m))
    monkeypatch.setattr(g, "gpu_memory", lambda *a: (24, ""))
    st = g.suggestions("live_action", "computer", "local")["steps"]
    assert st["screenplay"]["pick"]["model"] == "ollama:qwen3.8:27b"
    assert st["keyframe"]["pick"]["model"] == "flux2_klein_4b" and st["video_i2v"]["pick"]["model"] == "wan2gp"
    every = {i["model"] for s in st.values() for i in ([s["pick"]] if s.get("pick") else []) + s["alternatives"]}
    assert not every & set(g.RETIRED_HERE)
    # 2026-12-21: this computer suggests what Downloaded models lists; FLUX.1-dev is not on it, so it is not offered
    assert not any(a["model"] == "flux1_dev" for a in st["keyframe"]["alternatives"])
    assert st["upscale"]["pick"]["model"] == "upscale_x2"                     # the downloaded upscaler before the others


def test_suggestions_for_this_computer_match_the_downloaded_models(monkeypatch):
    """2026-12-21: Suggested Models did not match Downloaded models: it suggested qwen4 (too big for the GPU), said no
    text-to-video model was here (Wan2GP and Pika were) and left out the downloaded picture packs and FlashVSR."""
    from studio_app import gpus as g, model_inventory
    cols = {"t2i": ["flux2_klein_4b", "sd_cli:flux2-klein-9b", "pack:image-krea2"], "t2v": ["wan2gp", "pika_h3_flex", "still"],
            "i2v": ["wan2gp", "pika_h3_flex", "pika_h3_flex_turbo", "still"], "sound": ["kokoro"],
            "polish": ["engine:realesrgan", "engine:flashvsr"]}
    inv = {"columns": [{"id": c, "models": [{"id": m, "label": m.upper(), "state": "ready"} for m in ms]} for c, ms in cols.items()],
           "too_big": [{"id": "ollama:qwen4:latest"}]}
    monkeypatch.setattr(model_inventory, "inventory", lambda: inv)
    monkeypatch.setattr(g, "_ollama_writers", lambda timeout=1.5: ["qwen4:latest", "qwen3.8:27b"])
    monkeypatch.setattr(g, "gpu_blocker", lambda *a: None)
    monkeypatch.setattr(g, "model_blocker", lambda m, *a: g.RETIRED_HERE.get(m))
    monkeypatch.setattr(g, "gpu_memory", lambda *a: (24, ""))
    st = g.suggestions("live_action", "computer", "local")["steps"]
    def models(step):
        s = st[step]
        return [i["model"] for i in ([s["pick"]] if s.get("pick") else []) + s["alternatives"]]
    assert models("screenplay") == ["ollama:qwen3.8:27b"]                       # qwen4 is too big for this GPU
    assert set(models("keyframe")) == {"flux2_klein_4b", "sd_cli:flux2-klein-9b", "pack:image-krea2"}
    assert models("video_t2v")[0] == "wan2gp" and "pika_h3_flex" in models("video_t2v") and "still" not in models("video_t2v")
    assert not st["video_t2v"].get("note_soft")
    i2v = models("video_i2v")
    assert i2v[0] == "wan2gp" and i2v.count("wan2gp") == 1 and "pika_h3_flex_turbo" in i2v
    assert set(models("upscale")) == {"upscale_x2", "upscale_flashvsr"}           # held as engine:realesrgan, engine:flashvsr
    for step in ("screenplay", "keyframe", "image", "video_i2v", "video_t2v", "dialogue", "narration", "upscale"):
        s = st[step]                                    # a step with a downloaded model offers nothing that is not here
        assert all(i["downloaded"] for i in [s["pick"], *s["alternatives"]] if not i.get("blocked")), step


def test_a_runner_model_held_by_a_downloaded_one_is_not_said_to_run_on_its_space():
    """pika_h3_flex_i2v runs on this computer with the downloaded Pika H3 Flex (run_local_model.LOCAL_APP_I2V): the
    suggestion's reason no longer says "runs on public HF Space" there (2026-12-21)."""
    import run_local_model
    from studio_app import gpus
    assert run_local_model.LOCAL_APP_I2V["pika_h3_flex_i2v"] == gpus._HELD_AS["pika_h3_flex_i2v"] == "pika_h3_flex"
    from pathlib import Path
    src = Path(gpus.__file__).read_text(encoding="utf-8")
    assert 'replace("runs on public HF Space", f"runs on this computer with the downloaded' in src
    assert gpus._HELD_NAMES["pika_h3_flex"] == "Pika H3 Flex"
