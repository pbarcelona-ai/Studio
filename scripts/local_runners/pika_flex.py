"""Pika H3 Flex image-to-video for Create Anything: the apps/pika-h3-flex* workflows run on the local ComfyUI.

Both models are LoRAs on MiniMax H3 and make a clip with its own sound. Their files are the "video-pika-h3" model pack.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .base import ProgressCallback
from .comfyui_runner import ComfyUIRunner
from .model_packs import _default_models_dir

APPS_DIR = Path(__file__).resolve().parents[2] / "apps"
PACK = "video-pika-h3"
# engine name (the Create Anything pickers' value) -> its app folder
ENGINES = {"pika_h3_flex": "pika-h3-flex", "pika_h3_flex_turbo": "pika-h3-flex-turbo"}
MIN_SECONDS, MAX_SECONDS = 5, 15          # what the model was released for
RUN_TIMEOUT_S = 3600.0                    # the first clip also reads about 40 GB of weights from the disk


def manifest(engine: str) -> dict[str, Any]:
    """The engine's app.json. KeyError for an unknown engine."""
    data: dict[str, Any] = json.loads((APPS_DIR / ENGINES[engine] / "app.json").read_text(encoding="utf-8"))
    return data


def model_files() -> list[str]:
    """File names of every model the Pika engines load."""
    return sorted({Path(str(m["file"])).name for e in ENGINES for m in manifest(e)["models"]})


def missing_files(engine: str) -> list[dict[str, Any]]:
    """The engine's models that are not downloaded yet (their app.json rows)."""
    root = _default_models_dir()
    return [m for m in manifest(engine)["models"] if not (root / str(m["dir"]) / Path(str(m["file"])).name).is_file()]


def problem(engine: str, runner: ComfyUIRunner) -> str:
    """Why the engine cannot make a clip now, or ""."""
    name = manifest(engine)["name"].split(":")[0]
    missing = missing_files(engine)
    if missing:
        gb = sum(float(m["gb"]) for m in missing)
        return f"{name} is not downloaded yet ({len(missing)} files, {gb:.1f} GB): download the model pack {PACK!r} first."
    if not runner.is_installed():
        return f"{name} runs on ComfyUI, which is not answering at {runner.base_url}. Start it (run_comfyui.bat) or restart the Studio."
    if not runner.has_node("MiniMaxH3ImageToVideo"):
        return f"{name} needs a newer ComfyUI (no MiniMaxH3ImageToVideo node): update it."
    return ""


def clip_seconds(wanted: float) -> int:
    """The length the model makes for a wanted length."""
    return max(MIN_SECONDS, min(MAX_SECONDS, round(wanted)))


# ComfyUI node -> (phase shown on the page, how far the whole clip is when it starts). Sampling fills 15% to 85%.
_STAGES = {"CLIPLoader": ("loading", 0.02), "UNETLoader": ("loading", 0.1), "MiniMaxH3ImageToVideo": ("encoding", 0.05),
           "SamplerCustomAdvanced": ("generating", 0.15), "VAEDecode": ("decoding", 0.85), "VAEDecodeAudio": ("decoding", 0.93),
           "SaveVideo": ("saving", 0.97)}


def page_progress(report: ProgressCallback) -> ProgressCallback:
    """ComfyUI's events as the page's progress: its own meter counts finished nodes, so it stood near 5% until the end."""
    best = 0.0

    def on_event(ev: dict[str, Any]) -> None:
        nonlocal best
        stage = _STAGES.get(str(ev.get("node") or ""))
        if not stage:
            return
        phase, done = stage
        out: dict[str, Any] = {"phase": phase}
        step, steps = ev.get("step"), ev.get("steps")
        if phase == "generating" and step is not None and steps:
            out.update(step=step, total=steps)
            done += 0.7 * min(1.0, step / steps)
        best = max(best, done)
        report({**out, "progress": round(best, 3)})
    return on_event


def make_clip(engine: str, runner: ComfyUIRunner, *, picture: Path, prompt: str, seconds: float, seed: int, out_mp4: Path,
              profile: dict[str, Any] | None = None, on_progress: ProgressCallback | None = None) -> None:
    """Animate `picture` into `out_mp4`. Raises RuntimeError when ComfyUI fails or is cancelled."""
    with tempfile.TemporaryDirectory(prefix="studio-pika-") as tmp:
        res = runner.run({
            "app_dir": str(APPS_DIR / ENGINES[engine]),
            "values": {"image": str(picture), "prompt": prompt, "duration": clip_seconds(seconds), "seed": seed},
            "output_dir": tmp,
            "profile": profile,
        }, on_progress=page_progress(on_progress) if on_progress else None)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(res["output_path"], out_mp4)
