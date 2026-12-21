"""Tests for per-step Free Local Engines model selection and persistence (step_models.json)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import routes_get, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402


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

        # Back to "auto": kept in the project as "auto" (so Studio's default does not apply), and no override is read
        routes_post._v2_step_models_save(Request(body={"project": "demo_book", "step": "10", "model_id": "auto"}))
        doc = json.loads((pd / "step_models.json").read_text(encoding="utf-8"))
        assert doc["10"] == "auto"
        assert "10" not in routes_get._v2_step_models(Request(query={"project": "demo_book"}))["step_models"]
        assert doc["18"] == "flux2-klein-9b"

    # _infer_step_default_model resolves step from output path across Steps 2, 12, 13, 18, 19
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


def test_no_studio_wide_pick_applies_to_a_project(tmp_path: Path) -> None:
    """2026-12-20: a pick stays in the project that made it; the old shared file no longer applies to any project."""
    routes_get._GLOBAL_STEP_MODELS_FILE.write_text(json.dumps({"18": "comfyui", "19": "wan2gp"}), encoding="utf-8")
    shot = tmp_path / "keyframes" / "S001-01.png"
    assert routes_post._infer_step_default_model(shot) == ""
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


def test_a_pick_in_one_project_never_changes_another(tmp_path: Path) -> None:
    """2026-12-20: 'project specific settings shall be placed in the respective project folder'. A pick used to be written
    to the shared .studio_step_overrides.json too, and every project without its own pick followed it."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    dirs = {"a": a, "b": b}
    routes_get._GLOBAL_STEP_MODELS_FILE.write_text(json.dumps({"18": "comfyui"}), encoding="utf-8")
    with (patch.object(routes_post, "pdir", side_effect=lambda s, k="book": dirs[s]),
          patch.object(routes_get, "pdir", side_effect=lambda s, k="book": dirs[s])):
        routes_post._v2_step_models_save(Request(body={"project": "a", "step": "11", "model_id": "flux2-klein-9b"}))
        routes_post._v2_step_models_save(Request(body={"project": "a", "step": "18", "model_id": "auto"}))
        assert json.loads(routes_get._GLOBAL_STEP_MODELS_FILE.read_text(encoding="utf-8")) == {"18": "comfyui"}
        assert routes_get._v2_step_models(Request(query={"project": "a"}))["step_models"] == {"11": "flux2-klein-9b"}
        assert routes_get._v2_step_models(Request(query={"project": "b"}))["step_models"] == {}      # nothing shared
        with pytest.raises(PlanError, match="open a project first"):
            routes_post._v2_step_models_save(Request(body={"step": "18", "model_id": "comfyui"}))
    # Auto in the project: Studio's default does not draw its keyframes either
    assert routes_post._infer_step_default_model(a / "keyframes" / "S001-01.png") == ""


def test_each_project_once_gets_the_shared_picks_it_was_using(tmp_path: Path) -> None:
    root = tmp_path / "projects"
    for name, own in (("a", {"11": "mine"}), ("b", None)):
        (root / name / "steps" / "03_hardware").mkdir(parents=True)
        (root / name / "project.json").write_text("{}", encoding="utf-8")
        if own:
            (root / name / "steps" / "03_hardware" / "step_models.json").write_text(json.dumps(own), encoding="utf-8")
    shared = {"11": "krea", "19": "wan2gp"}
    assert sorted(routes_get.give_projects_their_step_models(root, shared)) == ["a", "b"]
    read = lambda n: json.loads((root / n / "steps" / "03_hardware" / "step_models.json").read_text(encoding="utf-8"))
    assert read("a") == {"11": "mine", "19": "wan2gp"}                      # its own pick wins
    assert read("b") == shared
    assert routes_get.give_projects_their_step_models(root, {"5": "x"}) == []   # once


def test_the_hardware_choice_is_kept_per_project(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    dirs = {"a": a, "b": b}
    with (patch.object(routes_post, "pdir", side_effect=lambda s, k="book": dirs[s]),
          patch.object(routes_get, "pdir", side_effect=lambda s, k="book": dirs[s])):
        routes_post._v2_hardware_save(Request(body={"project": "a", "hardware": "kaggle"}))
        assert routes_get._v2_hardware(Request(query={"project": "a"}))["hardware"] == "kaggle"
        assert routes_get._v2_hardware(Request(query={"project": "b"}))["hardware"] == ""
        import pytest
        with pytest.raises(Exception):
            routes_post._v2_hardware_save(Request(body={"project": "a", "hardware": "mars"}))


def test_each_step_lists_its_installed_models_and_marks_the_one_in_use(tmp_path: Path, monkeypatch) -> None:
    """2026-12-20: 'the model pull-down in each step needs to have the selection of models for that step available, the
    one in use shall be highlighted in green'."""
    from studio_app import llm
    pd = tmp_path / "p"
    pd.mkdir()
    monkeypatch.setattr(llm, "local_llm_status", lambda force=False: {"ready": True, "models": ["qwen4:latest", "koboldcpp/Q-27B"]})
    monkeypatch.setattr(routes_get, "model_pack_choices", lambda: ([{"id": "pack:image-krea2", "label": "Krea 2", "ready": True},
                                                                    {"id": "pack:image-big", "label": "Big", "ready": False}],
                                                                   [{"id": "pack:video-pika", "label": "Pika", "ready": True}]))
    (pd / "step_models.json").write_text(json.dumps({"11": "pack:image-krea2", "4": "claude|opus"}), encoding="utf-8")
    with patch.object(routes_get, "pdir", return_value=pd):
        plan = routes_get.build_step_hardware_plan("p")["steps"]
    ids = lambda n: [o["id"] for o in plan[n]["options"]]
    assert "local|qwen4:latest" in ids("4") and "claude|opus" in ids("4") and plan["4"]["effective"] == "claude|opus"
    assert plan["5"]["auto_engine"] in ("local|koboldcpp/Q-27B", "claude|sonnet")     # Auto names its model
    assert "pack:image-krea2" in ids("11") and "pack:image-big" not in ids("11")      # installed models only
    assert plan["11"]["effective"] == "pack:image-krea2"
    assert "pack:video-pika" in ids("19")
    js = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert 'const inUse = o.id === info.effective;' in js and 'opt.className = "v2-step-hw-inuse";' in js
    assert 'const [eng, model] = String(effectiveId).split("|");' in js


def test_the_autopilot_pick_is_the_model_the_step_will_run(monkeypatch):
    """2026-12-20: Step 08's badge said Qwen 2.5 72B, a model this computer does not have."""
    from studio_app import routes_get as rg
    from studio_app.api import Request
    monkeypatch.setattr(rg, "build_step_hardware_plan", lambda slug: {"steps": {"8": {
        "effective": "local|qwen3.8:27b", "effective_label": "qwen3.8:27b (this computer)", "override": "local|qwen3.8:27b"}}})
    r = rg._autopilot_recommend(Request(query={"step": ["screenplay"], "hardware": ["computer"], "project": ["p"]}))
    assert r["label"] == "qwen3.8:27b (this computer)" and r["why"] == "your pick for this project" and r["from_plan"]
    r = rg._autopilot_recommend(Request(query={"step": ["screenplay"], "hardware": ["kaggle_t4"]}))
    assert r["label"] == "Claude (Screenplay)"                         # elsewhere: the advisor's suggestion


def test_step_19_offers_pika_by_name_and_an_old_pack_pick_draws_with_pika(tmp_path, monkeypatch) -> None:
    # Step 03 listed the raw pack "video-pika-h3"; Step 19 knew no engine of that name, so Pika never drew a clip
    from studio_app import routes_get, routes_post
    from local_runners import pika_flex
    monkeypatch.setattr(pika_flex, "missing_files", lambda e: [])
    monkeypatch.setattr(pika_flex, "_adult_enabled", lambda: False)
    opts = routes_get._app_video_engines(True)
    assert [o["id"] for o in opts] == ["pika_h3_flex", "pika_h3_flex_turbo"] and all(o["ready"] for o in opts)
    assert opts[1]["label"].startswith("Pika H3 Flex Turbo")
    assert all(e in pika_flex.ENGINES for e in ("pika_h3_flex", "pika_h3_flex_turbo"))
    monkeypatch.setattr(pika_flex, "missing_files", lambda e: [{"gb": 1}] if e == "pika_h3_flex_turbo" else [])
    assert [o["id"] for o in routes_get._app_video_engines(False)] == ["pika_h3_flex"]
    # a pick saved as the pack still draws with Pika
    (tmp_path / "step_models.json").write_text('{"19": "pack:video-pika-h3"}', encoding="utf-8")
    assert routes_post._infer_step_default_model(tmp_path / "videos" / "S001-01.mp4") == "pika_h3_flex"
