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


# comfyui_lifecycle's status when ComfyUI did not come up -> what to say
_LOG = "see .local_ai/ComfyUI/comfyui_autostart.log"
_NOT_STARTED = {
    "started": f"it was started but was not ready in time ({_LOG})", "starting": f"it is still starting ({_LOG})",
    "exited_early": f"it was started and stopped at once ({_LOG})", "spawn_failed": "Studio could not start its program",
    "not_installed": "it is not installed in .local_ai/ComfyUI", "no_python": "its Python was not found",
    "disabled": "starting it is switched off (STUDIO_AUTOSTART_COMFYUI)", "remote_unreachable": "it is on another computer",
    "lost_the_card": "it lost the graphics card and could not be restarted",
}


def _start_comfyui(runner: ComfyUIRunner, wait_s: float) -> dict[str, Any]:
    """Start the local ComfyUI as the picture steps do (comfyui_lifecycle); {"status", "ready", ...}, {} when it cannot."""
    try:
        from .comfyui_lifecycle import ensure_comfyui_started
        return ensure_comfyui_started(base_url=runner.base_url, wait_ready_s=wait_s)
    except Exception:          # noqa: BLE001        no way to start it here: it stays "not answering"
        return {}


def problem(engine: str, runner: ComfyUIRunner, *, wait_s: float = 90.0) -> str:
    """Why the engine cannot make a clip now, or "". A ComfyUI that is not answering is started first, as the picture
    steps do: a clip waits up to wait_s seconds for it. The Models page asks with wait_s 0: ComfyUI starts in the
    background and the engine is not blocked while it starts. Before, the page greyed Pika out and a clip failed while
    ComfyUI was off or still starting, though Studio could start it."""
    label = name(engine)
    if engine in ADULT_ENGINES and not _adult_enabled():
        return f"{label} is an adult model: switch adult models on first (Models tab, Advanced)."
    missing = missing_files(engine)
    if missing:
        gb = sum(float(m["gb"]) for m in missing)
        pack = str(manifest(engine).get("pack") or PACK)
        return f"{label} is not downloaded yet ({len(missing)} files, {gb:.1f} GB): download the model pack {pack!r} first."
    if not runner.is_installed():
        st = _start_comfyui(runner, wait_s)
        if wait_s <= 0 and st.get("status") in ("started", "starting"):
            return ""                                  # starting now: ready by the time a clip is made
        if not (st.get("ready") or runner.is_installed()):
            why = _NOT_STARTED.get(str(st.get("status") or ""), "Studio could not start it")
            return (f"{label} runs on ComfyUI, which is not answering at {runner.base_url}: {why}. "
                    "Start it (run_comfyui.bat) or restart the Studio.")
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
              profile: dict[str, Any] | None = None, on_progress: ProgressCallback | None = None) -> None:
    """Animate `picture` into `out_mp4`. Raises RuntimeError when ComfyUI fails or is cancelled."""
    with tempfile.TemporaryDirectory(prefix="studio-i2v-app-") as tmp:
        res = runner.run({
            "app_dir": str(APPS_DIR / ENGINES[engine]),
            "values": {"image": str(picture), "prompt": prompt, "duration": clip_seconds(seconds, engine), "seed": seed},
            "output_dir": tmp,
            "profile": profile,
        }, on_progress=page_progress(on_progress) if on_progress else None)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(res["output_path"], out_mp4)
