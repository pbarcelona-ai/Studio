"""Tests for per-step Free Local Engines model selection and persistence (step_models.json)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import routes_get, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402


def test_step_models_save_read_and_infer_for_image_and_video_steps(tmp_path: Path) -> None:
    pd = tmp_path / "demo_book"
    pd.mkdir(parents=True)

    with (
        patch.object(routes_post, "pdir", return_value=pd),
        patch.object(routes_get, "pdir", return_value=pd),
    ):
        r1 = routes_post._v2_step_models_save(Request(body={"project": "demo_book", "step": "10", "model_id": "flux1-kontext-dev"}))
        r2 = routes_post._v2_step_models_save(Request(body={"project": "demo_book", "step": "18", "model_id": "flux2-klein-9b"}))
        r3 = routes_post._v2_step_models_save(Request(body={"project": "demo_book", "step": "19", "model_id": "wan2gp"}))
        assert r1["status"] == "ok"
        assert r2["step_models"]["10"] == "flux1-kontext-dev"
        assert r3["step_models"]["19"] == "wan2gp"

        got = routes_get._v2_step_models(Request(query={"project": "demo_book"}))
        assert got["step_models"] == {
            "10": "flux1-kontext-dev",
            "18": "flux2-klein-9b",
            "19": "wan2gp",
        }

        # Clearing back to "auto" removes the step override
        routes_post._v2_step_models_save(Request(body={"project": "demo_book", "step": "10", "model_id": "auto"}))
        doc = json.loads((pd / "step_models.json").read_text(encoding="utf-8"))
        assert "10" not in doc
        assert doc["18"] == "flux2-klein-9b"

    # _infer_step_default_model resolves step from output path across Steps 7, 11, 12, 18, 19
    assert routes_post._infer_step_default_model(pd / "keyframes" / "S001-01.png") == "flux2-klein-9b"
    assert routes_post._infer_step_default_model(pd / "videos" / "S001-01.mp4") == "wan2gp"
    assert routes_post._infer_step_default_model(pd / "assets" / "sets" / "kitchen.png") == ""


def test_try_sd_cli_image_falls_back_when_first_model_crashes(tmp_path: Path) -> None:
    out_png = tmp_path / "keyframes" / "S001-01.png"
    out_png.parent.mkdir(parents=True)
    tried: list[str] = []

    class FakeRunner:
        def is_installed(self) -> bool:
            return True

        def ready_models(self, **_kw) -> list[str]:
            return ["flux2-klein-9b", "flux2-klein-4b"]

        def run(self, spec: dict) -> dict:
            tried.append(spec["model"])
            if spec["model"] == "flux2-klein-9b":
                raise RuntimeError("GGML_ASSERT(ggml_can_mul_mat(a, b)) failed")
            out_png.write_bytes(b"PNGDATA" * 40)
            return {"ok": True, "model": spec["model"]}

    with patch("local_runners.sd_cli_runner.SdCliRunner", return_value=FakeRunner()):
        res = routes_post._try_sd_cli_image("sunny kitchen", out_png)

    assert tried == ["flux2-klein-9b", "flux2-klein-4b"]
    assert res == "sd_cli:flux2-klein-4b"


def test_render_keyframe_respects_comfyui_step_default_with_prefer_angles(tmp_path: Path) -> None:
    pd = tmp_path / "demo_book"
    (pd / "keyframes").mkdir(parents=True)
    (pd / "step_models.json").write_text(json.dumps({"18": "comfyui"}), encoding="utf-8")
    ref_png = pd / "set.png"
    ref_png.write_bytes(b"REF" * 100)
    out_png = pd / "keyframes" / "S001-01.png"

    calls: list[dict] = []

    def fake_comfy(*_args, **kwargs):
        calls.append(kwargs)
        out_png.write_bytes(b"COMFY" * 100)
        return "comfyui:angles"

    with (
        patch.object(routes_post, "_try_comfyui_image", side_effect=fake_comfy),
        patch.object(routes_post, "_try_sd_cli_image", side_effect=AssertionError("should try ComfyUI first")),
        patch("local_runners.asset_cache.asset_cache_enabled", return_value=False),
        patch("run_gemini_omni.get_gemini_api_key", return_value=""),
    ):
        res = routes_post._render_keyframe_local_or_gemini("wide shot", out_png, ref_images=[ref_png], engine="local")

    assert res == "comfyui:angles"
    assert calls and calls[0].get("prefer_angles") is True


def _draw(monkeypatch, pd: Path, engine: str = "local", **kw) -> tuple[str, list[str]]:
    """A Step 18 picture with every real engine replaced: (the model it was drawn with, what was tried)."""
    tried: list[str] = []
    out = pd / "keyframes" / "S001-01.png"
    out.parent.mkdir(parents=True, exist_ok=True)

    def engine_of(name):
        def run(*_a, **_k):
            tried.append(name)
            out.write_bytes(name.encode() * 200)
            return name
        return run

    monkeypatch.setattr(routes_post, "_try_sd_cli_image", engine_of("sd_cli"))
    monkeypatch.setattr(routes_post, "_try_comfyui_image", engine_of("comfyui"))
    monkeypatch.setattr(routes_post, "_render_keyframe_gemini", engine_of("gemini"))
    ref = pd / "ref.png"
    ref.write_bytes(b"r" * 200)
    return routes_post._render_keyframe_local_or_gemini("a fox in a field", out, engine=engine, ref_images=[ref], **kw), tried


def test_the_keyframe_model_picked_in_step_18_decides_who_draws(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("STUDIO_ASSET_CACHE", "0")

    def pick(model: str) -> None:
        (tmp_path / "step_models.json").write_text(json.dumps({"18": model} if model else {}), encoding="utf-8")

    for model, engine, drawn in (("", "local", "sd_cli"), ("flux2-klein-4b", "local", "sd_cli"), ("comfyui", "local", "comfyui"),
                                 ("gemini", "local", "gemini"), ("", "gemini", "gemini"), ("flux2-klein-4b", "gemini", "sd_cli")):
        pick(model)
        assert _draw(monkeypatch, tmp_path, engine, bypass_cache=True) == (drawn, [drawn]), (model, engine)


def test_a_default_for_every_project_is_used_when_the_project_has_no_pick(tmp_path: Path) -> None:
    routes_get._GLOBAL_STEP_MODELS_FILE.write_text(json.dumps({"18": "comfyui", "19": "wan2gp"}), encoding="utf-8")
    shot = tmp_path / "keyframes" / "S001-01.png"
    assert routes_post._infer_step_default_model(shot) == "comfyui"
    (tmp_path / "step_models.json").write_text(json.dumps({"18": "flux2-klein-4b"}), encoding="utf-8")
    assert routes_post._infer_step_default_model(shot) == "flux2-klein-4b"
    assert routes_post._infer_step_default_model(tmp_path / "videos" / "S001-01.mp4") == ""


def test_another_model_never_gets_the_saved_picture_of_the_model_before(tmp_path: Path, monkeypatch) -> None:
    from local_runners import asset_cache

    seen: list[dict] = []
    monkeypatch.setattr(asset_cache, "asset_cache_enabled", lambda: True)
    monkeypatch.setattr(asset_cache, "compute_cache_key", lambda _t, _v, inputs, **_k: seen.append(dict(inputs)) or "k")

    class NoCache:
        def try_restore(self, *_a, **_k):
            return None

        def store(self, *_a, **_k):
            return None

    monkeypatch.setattr(asset_cache, "get_default_asset_cache", NoCache)
    _draw(monkeypatch, tmp_path)
    (tmp_path / "step_models.json").write_text(json.dumps({"18": "comfyui"}), encoding="utf-8")
    _draw(monkeypatch, tmp_path)
    assert seen[0] != seen[-1] and seen[-1]["model_pick"] == "comfyui"


def test_step_18_lists_models_by_name(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(routes_get, "pdir", lambda slug, kind="book": tmp_path)
    (tmp_path / "step_models.json").write_text(json.dumps({"18": "an-older-model"}), encoding="utf-8")
    step = routes_get.build_step_hardware_plan("demo")["steps"]["18"]
    ids = [o["id"] for o in step["options"]]
    assert {"flux2-klein-4b", "flux2-klein-9b", "flux1-kontext-dev", "flux1-schnell", "flux1-dev", "comfyui", "gemini",
            "an-older-model"} == set(ids)
    assert step["override"] == "an-older-model"                      # a pick that is no longer listed still shows
