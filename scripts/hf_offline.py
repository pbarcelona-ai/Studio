"""Offline-first Hugging Face cache helper so cached local models never hit the network."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _hf_hub_cache_dir() -> Path:
    env_cache = os.environ.get("HF_HUB_CACHE", "").strip()
    if env_cache:
        return Path(env_cache)
    hf_home = os.environ.get("HF_HOME", "").strip()
    if hf_home:
        return Path(hf_home) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def is_cached_locally(repo_id: str) -> bool:
    """Return True when `repo_id` already has at least one local snapshot on disk."""
    if not repo_id or "/" not in repo_id:
        return False
    cache_dir = _hf_hub_cache_dir()
    model_dir = cache_dir / f"models--{repo_id.replace('/', '--')}"
    snaps = model_dir / "snapshots"
    if not snaps.is_dir():
        return False
    try:
        return any(p.is_dir() and any(p.iterdir()) for p in snaps.iterdir())
    except OSError:
        return False


def hf_load_kwargs(repo_id: str, **extra: Any) -> dict[str, Any]:
    """Return kwargs for `from_pretrained(..., **hf_load_kwargs(repo_id))` pinning `local_files_only=True`
    whenever `repo_id` is already cached or `STUDIO_OFFLINE=1` / `HF_HUB_OFFLINE=1` is active."""
    kwargs = dict(extra)
    offline = (
        os.environ.get("STUDIO_OFFLINE", "").strip().lower() in ("1", "true", "yes")
        or os.environ.get("HF_HUB_OFFLINE", "").strip().lower() in ("1", "true", "yes")
    )
    if offline or is_cached_locally(repo_id):
        kwargs.setdefault("local_files_only", True)
    return kwargs
