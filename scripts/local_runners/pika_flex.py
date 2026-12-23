"""Image-to-video engines that run an app of apps/ on the local ComfyUI, for Create Anything and Step 19.

Pika H3 Flex and Pika H3 Flex Turbo (LoRAs on MiniMax H3, model pack "video-pika-h3") and LTX-2.5 uncensored (model pack
"video-ltx25-uncensored", shown and run only when adult models are switched on). Each makes a clip with its own sound.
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
# engine name (the pickers' value) -> its app folder
ENGINES = {"pika_h3_flex": "pika-h3-flex", "pika_h3_flex_turbo": "pika-h3-flex-turbo", "ltx25_uncensored": "video-uncensored"}
ADULT_ENGINES = {"ltx25_uncensored"}
MIN_SECONDS, MAX_SECONDS = 5, 15          # what Pika was released for
# engine -> (shortest, longest clip in seconds, the ComfyUI node its workflow needs)
_SPEC = {"pika_h3_flex": (MIN_SECONDS, MAX_SECONDS, "MiniMaxH3ImageToVideo"),
         "pika_h3_flex_turbo": (MIN_SECONDS, MAX_SECONDS, "MiniMaxH3ImageToVideo"),
         "ltx25_uncensored": (2, 10, "LTXVImgToVideoInplace")}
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


def name(engine: str) -> str:
    """The engine's name for messages ("Pika H3 Flex")."""
    return "LTX-2.5 uncensored" if engine == "ltx25_uncensored" else str(manifest(engine)["name"]).split(":")[0]


def seconds_range(engine: str) -> tuple[int, int]:
    """The shortest and longest clip the engine makes."""
    lo, hi, _node = _SPEC.get(engine, (MIN_SECONDS, MAX_SECONDS, ""))
    return lo, hi


def _adult_enabled() -> bool:
    try:
        from studio_app.config import adult_enabled
        return bool(adult_enabled())
    except Exception:          # noqa: BLE001        no Studio config (a test or a tool): adult engines stay off
        return False


def problem(engine: str, runner: ComfyUIRunner) -> str:
    """Why the engine cannot make a clip now, or ""."""
    label = name(engine)
    if engine in ADULT_ENGINES and not _adult_enabled():
        return f"{label} is an adult model: switch adult models on first (Models tab, Advanced)."
    missing = missing_files(engine)
    if missing:
        gb = sum(float(m["gb"]) for m in missing)
        pack = str(manifest(engine).get("pack") or PACK)
        return f"{label} is not downloaded yet ({len(missing)} files, {gb:.1f} GB): download the model pack {pack!r} first."
    if not runner.is_installed():
        return f"{label} runs on ComfyUI, which is not answering at {runner.base_url}. Start it (run_comfyui.bat) or restart the Studio."
    node = _SPEC.get(engine, (0, 0, ""))[2]
    if node and not runner.has_node(node):
        return f"{label} needs a newer ComfyUI (no {node} node): update it."
    return ""


def clip_seconds(wanted: float, engine: str = "pika_h3_flex") -> int:
    """The length the engine makes for a wanted length."""
    lo, hi = seconds_range(engine)
    return max(lo, min(hi, round(wanted)))


# ComfyUI node -> (phase shown on the page, how far the whole clip is when it starts). Sampling fills 15% to 85%.
_STAGES = {"CLIPLoader": ("loading", 0.02), "UNETLoader": ("loading", 0.1), "MiniMaxH3ImageToVideo": ("encoding", 0.05),
           "TextGenerateLTX2Prompt": ("encoding", 0.04), "LTXVImgToVideoInplace": ("encoding", 0.05),
           "SamplerCustomAdvanced": ("generating", 0.15), "VAEDecode": ("decoding", 0.85), "VAEDecodeTiled": ("decoding", 0.85),
           "VAEDecodeAudio": ("decoding", 0.93), "LTXVAudioVAEDecode": ("decoding", 0.93), "SaveVideo": ("saving", 0.97)}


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
              profile: dict[str, Any] | None = None, on_progress: ProgressCallback | None = None,
              negative_prompt: str = "") -> None:
    """Animate `picture` into `out_mp4`. Raises RuntimeError when ComfyUI fails or is cancelled."""
    lo, _hi = seconds_range(engine)
    paced_prompt = prompt
    if seconds > 0 and seconds < lo and "completes cleanly" not in prompt.lower():
        paced_prompt = f"{prompt.rstrip('. ')}. Primary action completes cleanly within {seconds:g} seconds, then holds a natural reaction."
    vals: dict[str, Any] = {"image": str(picture), "prompt": paced_prompt, "duration": clip_seconds(seconds, engine), "seed": seed}
    if negative_prompt:
        try:
            if any(isinstance(inp, dict) and inp.get("id") == "negative_prompt" for inp in (manifest(engine).get("inputs") or [])):
                vals["negative_prompt"] = negative_prompt
        except Exception:
            pass
    with tempfile.TemporaryDirectory(prefix="studio-i2v-app-") as tmp:
        res = runner.run({
            "app_dir": str(APPS_DIR / ENGINES[engine]),
            "values": vals,
            "output_dir": tmp,
            "profile": profile,
        }, on_progress=page_progress(on_progress) if on_progress else None)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(res["output_path"], out_mp4)
