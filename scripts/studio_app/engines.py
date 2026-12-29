"""The extra engines that run on this computer: one catalog, one installer and one way to run them, for Create Anything and the Pipeline.

Each engine is a small program in scripts/engine_workers/ that runs in an environment of its own (.local_ai/engines/<env>/, made
with uv), so an engine's old package versions cannot break Studio or another engine. Model files go to the Hugging Face cache or to
.local_ai/<tool>/, once. A job is a JSON file; the worker writes one result per item, so a crash still reports what was made.

GET  /api/engines?kind=              every engine: kind, label, licence, installed or not, download size
POST /api/engine_install {engine}    install one (async: true -> a render job)"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import gpu_line

from . import procs, render_jobs
from .api import Request, route
from .common import PlanError
from .config import ROOT
from .log import get_logger

log = get_logger("engines")

LOCAL_AI = ROOT / ".local_ai"
WORKERS = ROOT / "scripts" / "engine_workers"
PYTHON = "3.11"
TORCH = ("torch==2.8.0+cu128", "torchaudio==2.8.0+cu128", "torchvision==0.23.0+cu128")      # the CUDA 12.8 build the RTX 50 cards need
TORCH_INDEX = "https://download.pytorch.org/whl/cu128"
NC = "non-commercial use only"

# env -> the packages of one environment. Pins are versions that are known to work together with the torch above.
ENVS: dict[str, tuple[str, ...]] = {
    "chatterbox": ("chatterbox-tts==0.1.7", "soundfile", "setuptools<81"),           # its watermarker needs pkg_resources
    "qwen_tts": ("qwen-tts==0.1.1", "soundfile"),
    "media": ("diffusers==0.30.3", "transformers==4.43.4", "accelerate==0.34.2", "huggingface_hub<0.26", "numpy<2", "scipy", "soundfile",
              "safetensors", "spandrel==0.4.2", "imageio[ffmpeg]", "controlnet-aux==0.0.10", "insightface==2.1", "onnxruntime",
              "opencv-python", "sentencepiece", "protobuf", "matplotlib"),
    "mmaudio": ("-e", "{local_ai}/MMAudio", "soundfile"),
    "seedvr2": ("-r", "{local_ai}/SeedVR2/requirements.txt", "imageio[ffmpeg]"),
}
# tool folder -> (repository, version): programs an engine runs from source
REPOS = {
    "MMAudio": ("https://github.com/hkchengrex/MMAudio.git", "974010a026c731054592d8f777218bd9d85a6c24"),
    "SeedVR2": ("https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler.git", "v2.5.23"),
    "InstantID": ("https://github.com/instantX-research/InstantID.git", "2145b67f9607da6234702063692330185f374486"),
}
_SDXL = ("stabilityai/stable-diffusion-xl-base-1.0", ["*.json", "*.txt", "*fp16.safetensors"], "")
# engine -> what it is. models: (repository, file patterns, folder under .local_ai/ or "" for the Hugging Face cache);
# files: (address, path under .local_ai/). longest: the most seconds of sound made in one go (30 when not given). gb: about how much the models take to download.
ENGINES: dict[str, dict[str, Any]] = {
    "chatterbox_turbo": dict(kind="voice", label="Chatterbox-Turbo", env="chatterbox", worker="chatterbox_turbo", vram=6, gb=4, licence="MIT",
                             models=[("ResembleAI/chatterbox-turbo", None, "")], note="understands tags like [chuckle], [sigh], [laugh]"),
    "qwen3_tts": dict(kind="voice", label="Qwen3-TTS", env="qwen_tts", worker="qwen3_tts", vram=8, gb=5, licence="Apache-2.0",
                      models=[("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", None, "")], note="natural voices that follow acting directions"),
    "mmaudio": dict(kind="sfx", label="MMAudio: from your words", env="mmaudio", worker="mmaudio", vram=10, gb=7, licence=NC, repos=["MMAudio"]),
    "mmaudio_video": dict(kind="sfx", label="MMAudio: matches what is seen in the video", env="mmaudio", worker="mmaudio", vram=10, gb=7,
                          licence=NC, repos=["MMAudio"], needs_video=True),
    "audioldm2": dict(kind="sfx", label="AudioLDM 2", env="media", worker="audioldm2", vram=8, gb=5, licence=NC,
                      models=[("cvssp/audioldm2", ["*.json", "*.txt", "*.model", "*.safetensors"], "")]),
    "musicgen": dict(kind="music", label="MusicGen", env="media", worker="musicgen", vram=6, gb=3, licence=NC,
                     models=[("facebook/musicgen-small", ["*.json", "*.txt", "*.model", "model.safetensors"], "")]),
    "ace_step": dict(kind="music", label="ACE-Step 1.5 (full pieces, 48 kHz stereo)", env="ACE-Step-1.5", worker="acestep", vram=14, gb=10, licence="MIT", longest=240,
                     models=[("ACE-Step/Ace-Step1.5", None, "ACE-Step-1.5/checkpoints")]),
    "realesrgan": dict(kind="upscale", label="Real-ESRGAN 2x (simple, quick)", env="media", worker="realesrgan", vram=4, gb=0.1, licence="BSD-3",
                       files=[("https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth",
                               "engines/models/RealESRGAN_x2plus.pth")]),
    "seedvr2_3b": dict(kind="upscale", label="SeedVR2 3B 2x (sharpest detail, slow)", env="seedvr2", worker="seedvr2", vram=20, gb=8,
                       licence="Apache-2.0", repos=["SeedVR2"],
                       models=[("numz/SeedVR2_comfyUI", ["seedvr2_ema_3b_fp16.safetensors", "ema_vae_fp16.safetensors"], "SeedVR2/models/SEEDVR2")]),
    "flashvsr": dict(kind="upscale", label="FlashVSR 2x (fast AI detail)", env="Wan2GP", worker="flashvsr", vram=14, gb=5, licence="Apache-2.0 (its program: Wan2GP's license)",
                     models=[("DeepBeepMeep/Wan2.1", ["FlashVSR/FlashVSR_v1.1_*"], "Wan2GP/ckpts")]),
    "pose": dict(kind="picture", label="Copy the pose (OpenPose + SDXL)", env="media", worker="sdxl_control", vram=12, gb=11, licence="OpenRAIL++",
                 models=[_SDXL, ("xinsir/controlnet-openpose-sdxl-1.0", ["config.json", "diffusion_pytorch_model.safetensors"], ""),
                         ("lllyasviel/Annotators", ["body_pose_model.pth", "hand_pose_model.pth", "facenet.pth"], "")]),
    "instantid": dict(kind="picture", label="Keep the face (InstantID + SDXL)", env="media", worker="sdxl_control", vram=14, gb=12,
                      licence="face model: " + NC, repos=["InstantID"],
                      models=[_SDXL, ("InstantX/InstantID", ["ControlNetModel/*", "ip-adapter.bin"], ""),
                              ("DIAMONIK7777/antelopev2", ["*.onnx"], "engines/models/insightface/models/antelopev2")]),
    "syncnet": dict(kind="check", label="Lip-sync check (SyncNet)", env="LatentSync", worker="lipsync_score", vram=3, gb=0.15, licence="OpenRAIL++",
                    models=[("ByteDance/LatentSync-1.6", ["auxiliary/syncnet_v2.model", "auxiliary/sfd_face.pth"], "engines/models/syncnet/checkpoints")],
                    note="tells whether a real face says the line you hear"),
}
PROGRAM_ENVS = {"Wan2GP": "Wan2GP", "ACE-Step-1.5": "ACE-Step 1.5", "LatentSync": "LatentSync 1.6"}      # engines that run inside a program of its own, in .local_ai/<name>/.venv
QWEN_VOICES = {"Ryan": "Ryan (man, lively)", "Aiden": "Aiden (man, American)", "Serena": "Serena (woman, warm)", "Vivian": "Vivian (woman, bright)",
               "Uncle_Fu": "Uncle Fu (older man)", "Dylan": "Dylan (young man)", "Eric": "Eric (man, husky)",
               "Ono_Anna": "Ono Anna (woman, Japanese)", "Sohee": "Sohee (woman, Korean)"}
LIPSYNC_VRAM = {"latentsync": 18.0, "musetalk": 8.0, "liveportrait": 8.0, "wav2lip": 6.0}      # GB
_INSTALL = threading.Lock()                                # one install at a time: several engines share an environment


# ---------------------------------------------------------------- installed or not
def _env_python(env: str) -> Path:
    base = LOCAL_AI / env / ".venv" if env in PROGRAM_ENVS else LOCAL_AI / "engines" / env
    return base / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _ready_mark(engine: str) -> Path:
    return LOCAL_AI / "engines" / f"{engine}.ready"


def ready(engine: str) -> bool:
    e = ENGINES.get(engine)
    return bool(e) and _ready_mark(engine).is_file() and _env_python(e["env"]).is_file()


def listing(kind: str = "") -> list[dict[str, Any]]:
    """The engines (of one kind) for a pull-down. The label says if it still has to be installed; the licences are in Help > About
    (model_licences)."""
    out = []
    for k, e in ENGINES.items():
        if kind and e["kind"] != kind:
            continue
        here = ready(k)
        label = e["label"] + ("" if here else f" - not installed, about {e['gb']:g} GB")
        out.append({"id": k, "kind": e["kind"], "label": label, "ready": here, "licence": e["licence"], "gb": e["gb"], "note": e.get("note", "")})
    return out


# ---------------------------------------------------------------- install
def _uv() -> str:
    uv = shutil.which("uv") or shutil.which("uv", path=str(Path.home() / ".local" / "bin"))
    if not uv:
        raise PlanError("uv is not installed: see the Setup tab")
    return uv


def _stream(argv: list[str], *, timeout: float, env: dict[str, str] | None = None, cwd: Path | None = None, on_line=None) -> tuple[int, list[str]]:
    """Run a program, stoppable by the job's Stop button. (exit code, its last lines)"""
    tail: deque[str] = deque(maxlen=12)
    p = subprocess.Popen(argv, cwd=str(cwd or ROOT), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", **procs.group_kwargs())
    render_jobs.set_canceller(lambda: procs.stop_group(p.pid, hard=True))
    late = threading.Timer(timeout, lambda: procs.stop_group(p.pid, hard=True))
    late.daemon = True
    late.start()
    try:
        assert p.stdout is not None
        for line in p.stdout:                              # a progress bar's \r also ends a line here
            line = line.strip()
            if not line or (on_line and on_line(line)):
                continue
            if "it/s]" not in line and "B/s]" not in line:
                tail.append(line[:300])
        code = p.wait()
    finally:
        late.cancel()
        render_jobs.set_canceller(None)
    render_jobs.check_cancelled()
    return code, list(tail)


def _sh(argv: list[Any], what: str, timeout: float = 7200) -> None:
    """Run one install step; its last lines are the reason when it fails."""
    code, tail = _stream([str(a) for a in argv], timeout=timeout)
    if code != 0:
        raise PlanError(f"{what} failed: {' | '.join(tail)[-500:]}")


def _make_env(env: str) -> None:
    if env in PROGRAM_ENVS:
        if not _env_python(env).is_file():
            raise PlanError(f"This engine runs inside {PROGRAM_ENVS[env]}: install {PROGRAM_ENVS[env]} first (it belongs in {LOCAL_AI / env})")
        return
    base, uv = LOCAL_AI / "engines" / env, _uv()
    packages = [p.format(local_ai=LOCAL_AI.as_posix()) for p in ENVS[env]]
    recipe = json.dumps([PYTHON, TORCH, packages])
    mark = base / ".studio_env"
    if mark.is_file() and mark.read_text(encoding="utf-8") == recipe and _env_python(env).is_file():
        return
    py = str(_env_python(env))
    _sh([uv, "venv", "-q", "--clear", "--python", PYTHON, "--seed", base], "Making the environment")
    _sh([uv, "pip", "install", "-q", "--python", py, *TORCH, "--index-url", TORCH_INDEX], "Installing PyTorch")
    with tempfile.TemporaryDirectory(prefix="studio-env-") as td:
        pins = Path(td) / "overrides.txt"                  # an engine that asks for an older torch keeps the one this GPU needs
        pins.write_text("\n".join(TORCH), encoding="utf-8")
        _sh([uv, "pip", "install", "-q", "--python", py, "--overrides", pins, "--extra-index-url", TORCH_INDEX,
             "--index-strategy", "unsafe-best-match", *packages], "Installing its packages")
    mark.write_text(recipe, encoding="utf-8")


def install(engine: str) -> dict[str, Any]:
    """Everything an engine needs: its program, environment and model files. Safe to run again: finished parts are kept."""
    e = ENGINES.get(engine)
    if not e:
        raise PlanError("unknown engine")
    if ready(engine):
        return {"status": "ok", "engine": engine, "already": True}
    while not _INSTALL.acquire(timeout=1):
        render_jobs.check_cancelled()
        render_jobs.report(phase="waiting", progress=0.02, label="Waiting for the other install to finish")
    try:
        return {"status": "ok", "engine": engine, "already": True} if ready(engine) else _install(engine, e)
    finally:
        _INSTALL.release()


def _install(engine: str, e: dict[str, Any]) -> dict[str, Any]:
    t = time.time()
    (LOCAL_AI / "engines").mkdir(parents=True, exist_ok=True)
    render_jobs.report(phase="install", progress=0.05, label=f"Installing {e['label']} (once only, about {e['gb']:g} GB)")
    for name in e.get("repos", []):
        repo, version = REPOS[name]
        if not (LOCAL_AI / name / ".git").exists():
            with tempfile.TemporaryDirectory(prefix=f"{name}-", dir=LOCAL_AI, ignore_cleanup_errors=True) as td:      # moved when whole
                _sh(["git", "clone", "-q", repo, Path(td) / name], f"Downloading {name}")
                _sh(["git", "-C", Path(td) / name, "checkout", "-q", version], f"Choosing {name}'s version")
                try:
                    os.replace(Path(td) / name, LOCAL_AI / name)
                except OSError as err:
                    raise PlanError(f"{LOCAL_AI / name} is in the way or in use: move it, then install again ({err.strerror})") from err
    render_jobs.report(phase="install", progress=0.15, label="Installing its packages")
    _make_env(e["env"])
    render_jobs.report(phase="install", progress=0.4, label=f"Downloading the models (about {e['gb']:g} GB)")
    res = _worker(e["env"], "prefetch", {"items": [{"engine": engine}], "models": e.get("models", []), "files": e.get("files", []),
                                         "mmaudio": e["worker"] == "mmaudio"}, timeout=4 * 3600)
    if not res[0]["ok"]:
        raise PlanError(f"The models of {e['label']} could not be downloaded: {res[0]['error']}")
    for name in [k for k, x in ENGINES.items() if k == engine or (e["worker"] == "mmaudio" and x["worker"] == "mmaudio")]:      # both MMAudio modes share their files
        _ready_mark(name).write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
    log.info("installed %s in %.0f s", engine, time.time() - t)
    return {"status": "ok", "engine": engine, "seconds": round(time.time() - t)}


# ---------------------------------------------------------------- run
def _worker(env: str, worker: str, job: dict[str, Any], timeout: float) -> list[dict[str, Any]]:
    """Run one worker on a job. [{ok, error, ...}], one per item, in order."""
    items = job["items"]

    def line(text: str) -> bool:                           # "@@ 2/5 Speaking" from the worker moves the progress bar
        if not text.startswith("@@ "):
            return False
        try:
            n, label = text[3:].split(" ", 1)
            i, total = (int(x) for x in n.split("/"))
        except ValueError:
            return False
        render_jobs.report(phase=worker, progress=min(0.95, 0.1 + 0.85 * i / max(1, total)), step=min(i + 1, total), total=total, label=label)
        return True

    with tempfile.TemporaryDirectory(prefix="studio-eng-", ignore_cleanup_errors=True) as td:
        job_file, done_file = Path(td) / "job.json", Path(td) / "done.json"
        job_file.write_text(json.dumps({**job, "local_ai": str(LOCAL_AI)}), encoding="utf-8")
        env_vars = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV")}
        env_vars |= {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
                     "HF_HUB_DISABLE_TELEMETRY": "1"}
        code, tail = _stream([str(_env_python(env)), str(WORKERS / f"{worker}.py"), str(job_file), str(done_file)], timeout=timeout,
                             env=env_vars, cwd=LOCAL_AI / env if env in PROGRAM_ENVS else Path(td), on_line=line)
        try:
            done = json.loads(done_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            done = []
    why = " | ".join(tail)[-400:] or f"it stopped (exit {code})"
    return [done[i] if i < len(done) else {"ok": False, "error": why} for i in range(len(items))]


def _line_words(key: str) -> tuple[str, str]:
    """(kind, words) of an engine in the line for the card."""
    name = key.partition(":")[2]
    if key.startswith("ollama:"):
        return "write", f"Working with {name}"
    if key.startswith("lipsync:") or key in LIPSYNC_VRAM:
        return "lips", f"Lip-sync with {name or key}"
    if (ENGINES.get(key) or {}).get("kind") == "check":
        return "check", "Checking the lip-sync"
    if key.startswith("t2v:"):
        return "video", f"Making a clip with {name}"
    return "draw", str((ENGINES.get(key) or {}).get("label") or key)


@contextmanager
def on_gpu(key: str, vram_gb: float):
    """The GPU for one engine: waits for its turn (gpu_line.py), and makes Ollama and ComfyUI give back the memory they only
    hold. Without that a large engine spills into the computer's own memory and takes many times as long."""
    kind, what = _line_words(key)
    with gpu_line.turn(what, kind=kind, model=key, share=key.startswith("ollama:")) as t:
        try:
            from local_runners.gpu_lease import acquire_media_lease
            acquire_media_lease(media_vram_gb=vram_gb, model_key=key, free_comfyui=vram_gb >= 8 and t["changed"])
        except Exception as err:  # noqa: BLE001           best effort: the engine still runs, more slowly
            log.debug("GPU lease skipped: %s", err)
        yield


def run(engine: str, items: list[dict[str, Any]], *, timeout: float = 3600, **settings: Any) -> list[dict[str, Any]]:
    """Run an installed engine on one or more items (its model loads once). Each item names its "out" file."""
    e = ENGINES.get(engine)
    if not e:
        raise PlanError("unknown engine")
    if not ready(engine):
        raise PlanError(f"{e['label']} is not installed yet: pick it and press Install (about {e['gb']:g} GB, once only).")
    for it in items:
        Path(it["out"]).parent.mkdir(parents=True, exist_ok=True)
    with on_gpu(engine, float(e["vram"])):
        render_jobs.report(phase=engine, progress=0.08, label=f"Loading {e['label']}")
        res = _worker(e["env"], e["worker"], {"engine": engine, "items": items, **settings}, timeout)
    for it, r in zip(items, res):
        if r.get("ok") and not (Path(it["out"]).is_file() and Path(it["out"]).stat().st_size > 100):
            r.update(ok=False, error="it made no file")
    return res


def measure(engine: str, items: list[dict[str, Any]], *, timeout: float = 1800) -> list[dict[str, Any]]:
    """run() for an engine that looks at files and makes none."""
    e = ENGINES[engine]
    if not ready(engine):
        raise PlanError(f"{e['label']} is not installed yet")
    with on_gpu(engine, float(e["vram"])):
        return _worker(e["env"], e["worker"], {"engine": engine, "items": items, "tool": str(LOCAL_AI / e["env"]), "models": str(LOCAL_AI / "engines" / "models" / engine)}, timeout)


def run_one(engine: str, item: dict[str, Any], **settings: Any) -> dict[str, Any]:
    """run() for a single item; a failure is a PlanError with the reason."""
    r = run(engine, [item], **settings)[0]
    if not r["ok"]:
        raise PlanError(f"{ENGINES[engine]['label']} failed: {r.get('error') or 'no reason given'}")
    return r


@route("GET", "/api/engines")
def _engines(r: Request):
    return {"engines": listing(str(r.q("kind") or ""))}


@route("POST", "/api/engine_install")
def _engine_install(r: Request):
    engine = str(r.body.get("engine") or "")
    if engine not in ENGINES:
        raise PlanError("unknown engine")
    if r.body.get("async"):
        return render_jobs.submit_render_job(f"install:{engine}", lambda: install(engine))
    return install(engine)
