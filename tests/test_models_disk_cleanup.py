"""Tests for unused model detection and safe deletion in studio_app.apps_routes."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from local_runners import model_packs  # noqa: E402
from studio_app import apps_routes  # noqa: E402
from studio_app.api import HttpError, Request  # noqa: E402


def test_hf_resolve_url_encodes_non_ascii_filenames() -> None:
    url = model_packs._hf_resolve_url("org/my-repo", "loras/镜头转换.safetensors")
    url.encode("ascii")  # must not raise UnicodeEncodeError
    assert url.endswith("/org/my-repo/resolve/main/loras/%E9%95%9C%E5%A4%B4%E8%BD%AC%E6%8D%A2.safetensors")


def test_scan_models_disk_identifies_orphans_and_vram_exceeded(tmp_path: Path) -> None:
    mdir = tmp_path / "models"
    (mdir / "checkpoints").mkdir(parents=True)
    (mdir / "loras").mkdir(parents=True)
    (mdir / "checkpoints" / "heavy_48g.safetensors").write_bytes(b"x" * 2048)
    (mdir / "loras" / "orphan_unused.safetensors").write_bytes(b"y" * 1024)
    (mdir / "checkpoints" / "small_8g.safetensors").write_bytes(b"z" * 1024)

    catalog = {
        "heavy_pack": {
            "min_vram_gb": 48,
            "models": [{"dir": "checkpoints", "name": "heavy_48g.safetensors"}],
        },
        "small_pack": {
            "min_vram_gb": 8,
            "models": [{"dir": "checkpoints", "name": "small_8g.safetensors"}],
        },
    }

    with (
        patch.object(apps_routes, "_models_root", return_value=mdir),
        patch.object(apps_routes.config, "ROOT", tmp_path),
        patch.object(apps_routes.gpus, "gpu_profile", return_value={"vram_gb": 12.0}),
        patch.object(apps_routes.model_packs, "load_pack_catalog", return_value=catalog),
        patch.object(apps_routes, "_aggregate_pack_hardware", return_value={}),
    ):
        scan = apps_routes._scan_models_disk()

    by_name = {f["name"]: f for f in scan["files"]}
    assert by_name["orphan_unused.safetensors"]["unused"] is True
    assert "Not referenced" in by_name["orphan_unused.safetensors"]["reason"]
    assert by_name["heavy_48g.safetensors"]["unused"] is True
    assert "Exceeds 12 GB GPU VRAM" in by_name["heavy_48g.safetensors"]["reason"]
    assert by_name["small_8g.safetensors"]["unused"] is False
    assert scan["unused_count"] == 2


def test_delete_models_removes_unused_and_blocks_traversal(tmp_path: Path) -> None:
    mdir = tmp_path / "models"
    (mdir / "loras").mkdir(parents=True)
    victim = mdir / "loras" / "orphan.safetensors"
    victim.write_bytes(b"a" * 4096)
    outside = tmp_path / "secret.safetensors"
    outside.write_bytes(b"keep")

    with (
        patch.object(apps_routes, "_models_root", return_value=mdir),
        patch.object(apps_routes.config, "ROOT", tmp_path),
        patch.object(apps_routes.gpus, "gpu_profile", return_value={"vram_gb": 12.0}),
        patch.object(apps_routes.model_packs, "load_pack_catalog", return_value={}),
        patch.object(apps_routes, "_aggregate_pack_hardware", return_value={}),
    ):
        with pytest.raises(HttpError):
            apps_routes._delete_models(Request(body={"paths": ["../secret.safetensors"]}))
        assert outside.is_file()

        res = apps_routes._delete_models(Request(body={"delete_unused": True}))
        assert res["ok"] is True
        assert res["deleted"] == ["loras/orphan.safetensors"]
        assert not victim.exists()
        assert not (mdir / "loras").exists()  # empty subdir cleaned up


def test_delete_all_unused_keeps_the_built_in_image_engine_files(tmp_path: Path) -> None:
    """No model pack lists the FLUX.2 klein files that ComfyUI's GGUF workflow and sd-cli load by name, so
    "Delete All Unused" deleted models/sd_cli and Single Prompts fell back to Gemini."""
    mdir = tmp_path / "models"
    (mdir / "sd_cli").mkdir(parents=True)
    kept = [mdir / "sd_cli" / n for n in ("flux-2-klein-4b-Q8_0.gguf", "Qwen3-4B-Instruct-2507-UD-Q4_K_XL.gguf", "flux2_ae.safetensors")]
    for f in kept:
        f.write_bytes(b"k" * 1024)
    orphan = mdir / "sd_cli" / "something_else.gguf"
    orphan.write_bytes(b"o" * 1024)

    with (
        patch.object(apps_routes, "_models_root", return_value=mdir),
        patch.object(apps_routes.config, "ROOT", tmp_path),
        patch.object(apps_routes.gpus, "gpu_profile", return_value={"vram_gb": 24.0}),
        patch.object(apps_routes.model_packs, "load_pack_catalog", return_value={}),
        patch.object(apps_routes, "_aggregate_pack_hardware", return_value={}),
    ):
        scan = apps_routes._scan_models_disk()
        assert {f["name"]: f["unused"] for f in scan["files"]} == {f.name: False for f in kept} | {orphan.name: True}
        res = apps_routes._delete_models(Request(body={"delete_unused": True}))
    assert res["deleted"] == ["sd_cli/something_else.gguf"]
    assert all(f.is_file() for f in kept)
