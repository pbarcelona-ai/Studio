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
