"""Neural processing unit (NPU) support: detection, readiness and speech recognition on the NPU.

Studio uses the NPU when it can and falls back to the CPU / GPU paths when it cannot. The NPU is used only for
work that runs well there and would otherwise take the CPU: Whisper speech recognition (captions, the filler
cutter, media understanding). The GPU stays free for pictures and video.

"Can" means all three of:
  1. an NPU is present (Intel AI Boost / Core Ultra, AMD XDNA, Qualcomm Hexagon - found through the OS),
  2. the OpenVINO GenAI runtime is installed in Studio's Python (`openvino-genai`) and lists an "NPU" device,
  3. a Whisper model converted to OpenVINO IR is on disk: $NEON_OV_WHISPER_DIR, or
     .local_ai/models/openvino/whisper-<size>-int8-ov (e.g. OpenVINO/whisper-small-int8-ov from Hugging Face).

Nothing is installed or downloaded here. Set NEON_NPU=0 to never use the NPU.
"""
from __future__ import annotations

import functools
import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
OV_MODEL_ROOT = REPO_ROOT / ".local_ai" / "models" / "openvino"
CACHE_DIR = OV_MODEL_ROOT / "npu_cache"
_NPU_NAME_WORDS = ("npu", "ai boost", "neural", "xdna", "ryzen ai", "hexagon")

_pipes: dict[tuple[str, bool], Any] = {}
_pipe_lock = threading.Lock()      # one NPU, one model compile / inference at a time


def enabled() -> bool:
    return os.environ.get("NEON_NPU", "1").strip().lower() not in ("0", "false", "no", "off")


@functools.lru_cache(maxsize=1)
def hardware_npu() -> str:
    """The NPU's name as the OS reports it, or "" when there is none. Cached: asked once per process."""
    try:
        if sys.platform == "win32":
            ps = shutil.which("powershell") or shutil.which("pwsh")
            if not ps:
                return ""
            r = subprocess.run(
                [ps, "-NoProfile", "-NonInteractive", "-Command",
                 "Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='ComputeAccelerator'\" | "
                 "Where-Object { $_.Status -eq 'OK' } | ForEach-Object { $_.Name }"],
                capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20,
            )
            for name in (r.stdout or "").splitlines():
                if any(w in name.strip().lower() for w in _NPU_NAME_WORDS):
                    return name.strip()
            return ""
        if sys.platform.startswith("linux"):
            accel = Path("/sys/class/accel")
            if accel.is_dir() and any(accel.iterdir()):
                return "NPU (/dev/accel)"
    except (OSError, subprocess.SubprocessError) as e:
        log.debug("NPU detection failed: %s", e)
    return ""


@functools.lru_cache(maxsize=1)
def runtime_devices() -> tuple[str, ...]:
    """Devices OpenVINO can use ("CPU", "GPU", "NPU"), or () when OpenVINO is not installed."""
    try:
        import openvino as ov  # type: ignore[import-not-found,unused-ignore]
        return tuple(str(d) for d in ov.Core().available_devices)
    except Exception as e:     # not installed, or a broken driver: the NPU is simply not used
        log.debug("OpenVINO unavailable: %s", e)
        return ()


def _genai() -> Any | None:
    try:
        import openvino_genai  # type: ignore[import-not-found,unused-ignore]
        return openvino_genai
    except Exception:
        return None


def whisper_model_dir(model_size: str = "small") -> Path | None:
    """An OpenVINO IR Whisper model folder for `model_size`, or None."""
    env = os.environ.get("NEON_OV_WHISPER_DIR", "").strip()
    cands = [Path(env)] if env else []
    size = model_size.strip().lower()
    cands += [OV_MODEL_ROOT / f"whisper-{size}-{q}-ov" for q in ("int8", "fp16", "int4")]
    for c in cands:
        if (c / "openvino_encoder_model.xml").is_file():
            return c
    return None


def status(model_size: str = "small") -> dict[str, Any]:
    """What the NPU can do right now, and what is missing - for /api/gpu_profile and the UI."""
    hw = hardware_npu()
    devices = runtime_devices()
    genai = _genai() is not None
    model = whisper_model_dir(model_size)
    ready = enabled() and "NPU" in devices and genai and model is not None
    missing: list[str] = []
    if not hw and "NPU" not in devices:
        missing.append("no NPU found")
    if not devices or not genai:
        missing.append("OpenVINO GenAI not installed (pip install openvino-genai)")
    elif "NPU" not in devices:
        missing.append("OpenVINO does not see the NPU (update the NPU driver)")
    if model is None:
        missing.append(f"no OpenVINO Whisper model in {OV_MODEL_ROOT} (e.g. OpenVINO/whisper-{model_size}-int8-ov)")
    if not enabled():
        missing.append("turned off with NEON_NPU=0")
    return {"present": bool(hw) or "NPU" in devices, "name": hw or ("NPU" if "NPU" in devices else ""),
            "runtime_devices": list(devices), "whisper_model": str(model) if model else "",
            "speech_ready": ready, "used_for": ["speech recognition"] if ready else [], "missing": missing}


def _pipeline(model_dir: Path, word_timestamps: bool) -> Any:
    og = _genai()
    if og is None:
        raise RuntimeError("openvino-genai is not installed")
    cls = getattr(og, "WhisperPipeline", None) or getattr(og, "ASRPipeline", None)
    if cls is None:
        raise RuntimeError("this openvino-genai has no Whisper pipeline")
    key = (str(model_dir), word_timestamps)
    if key not in _pipes:
        # Compiling Whisper for the NPU takes 40-60 s; CACHE_DIR keeps the compiled blob so later runs load it.
        props: dict[str, Any] = {}
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            props["CACHE_DIR"] = str(CACHE_DIR)
        except OSError:
            pass
        if word_timestamps:
            props["word_timestamps"] = True
        try:
            _pipes[key] = cls(str(model_dir), "NPU", **props)
        except Exception:
            if "CACHE_DIR" not in props:
                raise
            props.pop("CACHE_DIR")      # a build that refuses the cache option still runs, just compiles each time
            _pipes[key] = cls(str(model_dir), "NPU", **props)
    return _pipes[key]


def _load_16k_mono(audio_path: Path) -> Any:
    """16 kHz mono float32 samples as a numpy array (4 bytes a sample; a Python list would take ~32)."""
    import numpy as np
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg not found")
    p = subprocess.run([ff, "-v", "error", "-i", str(audio_path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=600)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError("ffmpeg could not decode the audio")
    return np.frombuffer(p.stdout, dtype=np.float32)


def _first(seq: Any) -> list[Any]:
    """OpenVINO returns per-input lists (`chunks[0]`) in newer builds and a flat list in older ones."""
    if not seq:
        return []
    head = seq[0]
    return list(head) if isinstance(head, (list, tuple)) else list(seq)


def transcribe(audio_path: Path, model_size: str = "small", *, words: bool = True,
               initial_prompt: str | None = None, language: str | None = None) -> list[dict[str, Any]]:
    """Whisper on the NPU. words=True: [{word, start, end}]; False: [{start, end, text}] segments.

    Raises RuntimeError when the NPU cannot do it (not ready, unsupported op on this driver, no word timings);
    callers fall back to the CPU / GPU path.
    """
    if not enabled():
        raise RuntimeError("NPU turned off (NEON_NPU=0)")
    if "NPU" not in runtime_devices():
        raise RuntimeError("no NPU device in OpenVINO")
    model_dir = whisper_model_dir(model_size)
    if model_dir is None:
        raise RuntimeError("no OpenVINO Whisper model on disk")
    speech = _load_16k_mono(audio_path)
    kw: dict[str, Any] = {"return_timestamps": True}
    if words:
        kw["word_timestamps"] = True
    if initial_prompt:
        kw["initial_prompt"] = initial_prompt
    if language:
        kw["language"] = f"<|{language.strip('<|>')}|>"
        kw["task"] = "transcribe"
    try:
        with _pipe_lock:
            pipe = _pipeline(model_dir, words)
            try:
                result = pipe.generate(speech, **kw)
            except TypeError:          # builds that only take a list of floats
                result = pipe.generate(speech.tolist() if hasattr(speech, "tolist") else list(speech), **kw)
    except Exception as e:
        raise RuntimeError(f"NPU Whisper failed: {e}") from e
    if words:
        out = [{"word": str(getattr(w, "text", getattr(w, "word", ""))).strip(),
                "start": round(float(getattr(w, "start_ts", 0.0)), 3), "end": round(float(getattr(w, "end_ts", 0.0)), 3)}
               for w in _first(getattr(result, "words", None))]
        out = [w for w in out if w["word"]]
        if not out:
            raise RuntimeError("NPU Whisper returned no word timings")
        return out
    segs = [{"start": round(float(getattr(c, "start_ts", 0.0)), 2), "end": round(float(getattr(c, "end_ts", 0.0)), 2),
             "text": str(getattr(c, "text", "")).strip()} for c in _first(getattr(result, "chunks", None))]
    return [s for s in segs if s["text"]]
