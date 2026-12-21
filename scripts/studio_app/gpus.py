"""What each GPU/service can run: memory checks, blockers, suggestions."""
import logging
import os
import re
import subprocess
import sys as _real_sys
from typing import Any


class _SysProxy:
    def __getattr__(self, name: str) -> Any:
        return getattr(_real_sys, name)


sys: Any = _SysProxy()
import hf_spaces
import model_advisor
import run_local_model

from .common import PlanError

log = logging.getLogger(__name__)
from .config import ADULT_MODELS, AUDIO_KINDS, GPUS, I2V_MODELS, IMAGE_MODELS, KAGGLE_GPU_GB, KAGGLE_PRE_AMPERE, RETIRED_HERE, SPACE_ONLY_MODELS, UPSCALE_MODELS, VIDEO_MODELS, adult_enabled


# Set to True once a TPU notebook started from the command line really gets a TPU. On Oct 27, 2026 two such runs were
# accepted by Kaggle (enable_tpu=true, machine_shape=TpuV5E8) but the sessions had no TPU: no /dev/accel* devices,
# CPU-only JAX, and 0.00 h of the 20 h weekly TPU quota used.
TPU_CLI_WORKS = True
TPU_CLI_NOTE = ("Kaggle did not attach a TPU to notebooks started from the command line (tested twice, 0 h of TPU quota used; "
                "TPUs may also just have been busy). Try the notebook in the Kaggle web page, or retest later")


_ALL_GPUS = None


def all_gpus():
    """Every GPU this computer has, any maker (run_local_model.detect_gpus), asked once."""
    global _ALL_GPUS
    if _ALL_GPUS is None:
        _ALL_GPUS = run_local_model.detect_gpus()
    return _ALL_GPUS


def legacy_cloud_enabled() -> bool:
    """True only when STUDIO_LEGACY_CLOUD=1 opts back into Kaggle/HF Spaces/Cloud API UI."""
    return os.environ.get("STUDIO_LEGACY_CLOUD", "").strip() == "1"


def local_gpus():
    """The GPUs the models can run on here [(name, GB, compute capability or AMD gfx name)]: NVIDIA (Linux/Windows), AMD with ROCm (Linux), or Apple Silicon (MPS);
    [] if none (or unsupported system)."""
    u = run_local_model.usable(all_gpus())
    if sys.platform.startswith("linux"):
        return [(g["name"], g["gb"], g["cap"]) for g in u]
    if sys.platform == "win32":
        return [(g["name"], g["gb"], g["cap"]) for g in u if g.get("nvidia_ready")]
    if sys.platform == "darwin":
        return [(g["name"], g["gb"], g["cap"]) for g in u if g.get("mps_ready")]
    return []


def local_is_amd():
    u = run_local_model.usable(all_gpus())
    return bool(u) and bool(u[0].get("rocm_ready")) and not u[0].get("nvidia_ready")


def local_is_mps():
    u = run_local_model.usable(all_gpus())
    return bool(u) and bool(u[0].get("mps_ready")) and not u[0].get("nvidia_ready")


def system_ram_gb() -> float:
    """Installed system RAM in GB (1 decimal), dispatching on sys.platform; 0.0 if unreadable."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=3).stdout.strip()
            return round(int(out) / 2**30, 1) if out else 0.0
        if sys.platform == "win32":
            import ctypes

            windll = getattr(ctypes, "windll", None)
            if windll is None:
                return 0.0

            class _Mem(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            m = _Mem()
            m.dwLength = ctypes.sizeof(_Mem)
            if windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return round(float(m.ullTotalPhys) / 2**30, 1)
            return 0.0
        return round((os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) / 2**30, 1)
    except (AttributeError, OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def gpu_profile() -> dict[str, Any]:
    """Structured local hardware profile for runner routing and UI tiering (5090 48 GB PC vs 8 GB Mac vs CPU)."""
    ram_gb = system_ram_gb()
    legacy = legacy_cloud_enabled()
    u = run_local_model.usable(all_gpus())
    if not u:
        return {"platform": sys.platform, "backend": "cpu", "name": local_gpu_label(), "vram_gb": 0.0, "ram_gb": ram_gb, "compute_cap": "",
                "is_blackwell": False, "tier": "cpu", "supports_local_video": False, "supports_local_images": False,
                "default_image_backend": "none", "default_video_backend": "none", "legacy_cloud": legacy}
    g = u[0]
    vram = float(g.get("gb") or 0.0)
    cap = str(g.get("cap") or "")
    if g.get("nvidia_ready"):
        blackwell = run_local_model.is_blackwell_gpu(g["name"], cap)
        tier = "full_48g" if vram >= 40 else ("standard_gpu" if vram >= 12 else "low_vram")
        return {"platform": sys.platform, "backend": "cuda", "name": g["name"], "vram_gb": vram, "ram_gb": ram_gb, "compute_cap": cap,
                "is_blackwell": blackwell, "tier": tier, "supports_local_video": vram >= 12, "supports_local_images": True,
                "default_image_backend": "comfyui", "default_video_backend": "comfyui" if vram >= 20 else "wan2gp",
                "legacy_cloud": legacy}
    if g.get("mps_ready"):
        tier = "mac_8g_lite" if vram < 16 else "standard_gpu"
        return {"platform": sys.platform, "backend": "mps", "name": g["name"], "vram_gb": vram, "ram_gb": ram_gb, "compute_cap": "MPS",
                "is_blackwell": False, "tier": tier, "supports_local_video": vram >= 24, "supports_local_images": True,
                "default_image_backend": "sd_cli", "default_video_backend": "wan2gp" if vram >= 24 else "none",
                "legacy_cloud": legacy}
    return {"platform": sys.platform, "backend": "rocm", "name": g["name"], "vram_gb": vram, "ram_gb": ram_gb, "compute_cap": cap,
            "is_blackwell": False, "tier": "standard_gpu" if vram >= 16 else "low_vram",
            "supports_local_video": vram >= 16, "supports_local_images": True,
            "default_image_backend": "comfyui", "default_video_backend": "comfyui" if vram >= 16 else "none",
            "legacy_cloud": legacy}


def local_gpu_label():
    """The GPU's real name and memory, whatever its maker, e.g. 'Intel Iris Plus Graphics 645 (1.5 GB shared)'."""
    g = all_gpus()
    if not g:
        return "No graphics processor found"
    return run_local_model.gpu_text(g[0]) + (f" + {len(g) - 1} more" if len(g) > 1 else "")


def gpu_blocker(service, gpu):
    if service == "computer":
        return run_local_model.gpu_problem(all_gpus())
    if service == "cloud_api":
        import run_cloud_api
        keys = run_cloud_api.load_api_keys()
        if not keys.get("fal") and not keys.get("replicate"):
            return "set FAL_KEY or REPLICATE_API_TOKEN in your environment or ~/.pistachios_studio/cloud_keys.json to use the Cloud API"
        return None
    return TPU_CLI_NOTE if gpu.startswith("Tpu") and not TPU_CLI_WORKS else None


def gpu_memory(service, gpu):
    """(GB, Ampere or newer) of the chosen GPU, or (None, None) when it is not known."""
    if service == "cloud_api":
        return 80, True
    if service == "computer" and local_gpus():
        name, gb, cap = local_gpus()[0]
        try:
            return gb, float(cap) >= 8.0
        except ValueError:
            return gb, None
    if service == "kaggle" and gpu in KAGGLE_GPU_GB:
        return KAGGLE_GPU_GB[gpu], gpu not in KAGGLE_PRE_AMPERE
    return None, None


def suggestions(look, service, gpu):
    """The models the Studio suggests for every step of this look, for this service and GPU (model_advisor.suggest)."""
    if not model_advisor.is_known_style(look):
        raise PlanError("choose a look (a style from the list)")
    if service not in GPUS or gpu not in [g for g, _ in GPUS[service]]:
        raise PlanError("choose where to run (Models tab)")
    gpu_why = gpu_blocker(service, gpu)
    blk_fn = lambda m: gpu_why or model_blocker(m, service, gpu)  # noqa: E731
    gb = gpu_memory(service, gpu)[0]
    out = model_advisor.suggest(look, blocker=blk_fn, gpu_gb=gb)
    top_models = model_advisor.top_models_for_style(look, blocker=blk_fn, gpu_gb=gb, limit=5)
    if service not in ("kaggle", "computer", "cloud_api"):            # keyframes are made by these runners
        out["keyframe"]["alternatives"] = ([dict(out["keyframe"]["pick"], blocked="")] if out["keyframe"]["pick"] else []) + out["keyframe"]["alternatives"]
        out["keyframe"]["pick"] = None
        out["keyframe"]["note"] = "keyframes are made on Kaggle, this computer, or Cloud API: choose one of them in the Models tab to use them"
        for step, what in (("video_i2v", "animating keyframes"), ("upscale", "upscaling")):
            if not out[step]["pick"]:
                out[step]["note"] = f"{what} runs on Kaggle, this computer, or Cloud API: choose one of them in the Models tab"
    if service == "computer":
        _on_this_computer(out)
    return {"look": look, "service": service, "gpu": gpu, "gpu_problem": gpu_why or "", "steps": out, "top_models": top_models}


# What the Suggested Models card's model ids are called in the Downloaded models list (model_inventory)
_HELD_NAMES = {"pika_h3_flex": "Pika H3 Flex"}       # how a held model is named in a reason
_HELD_AS = {"pika_h3_flex_i2v": "pika_h3_flex", "upscale_seedvr2_3b": "seedvr2_3b", "upscale_flashvsr": "flashvsr",
            "upscale_x2": "realesrgan"}
# the Suggested Models step -> the Downloaded models column of models that can do it (models_downloaded.js STEP_COLUMN)
_STEP_COLUMN = {"image": "t2i", "keyframe": "t2i", "video_i2v": "i2v", "video_t2v": "t2v", "upscale": "polish"}
_NOT_A_MODEL = {"still"}                        # the animated still: FFmpeg, no model to suggest
_GOES_FIRST = {"video_i2v": ("wan2gp", "Wan2GP (Lightning 4-step): Step 19's engine on this computer, keyframes animated in 4 steps")}


def _ollama_writers(timeout: float = 1.5) -> list[str]:
    """The Ollama models on this computer that can write (the picture checker qwen2.5vl is left out)."""
    import json as _json
    import urllib.request as _rq
    from .local_vision_qa import ollama_base_url
    try:
        with _rq.urlopen(f"{ollama_base_url()}/api/tags", timeout=timeout) as resp:
            names = [m.get("name", "") for m in _json.loads(resp.read().decode("utf-8")).get("models", [])]
    except Exception as e:  # noqa: BLE001 - Ollama not running: no local writers to list
        log.debug("suggestions: Ollama not reachable: %s", e)
        return []
    writers = [n for n in names if n and not re.search(r"(?i)vl|vision|embed|llava", n)]
    try:
        import bookkit
        first = bookkit.default_local_model()
    except Exception:  # noqa: BLE001 - no default known: Ollama's order
        first = ""
    return sorted(writers, key=lambda n: n != first)                   # Studio's default writer first


def _on_this_computer(out: dict) -> None:
    """The suggestions for "this computer" from what is on it (2026-12-20): models removed from it (RETIRED_HERE) are not
    listed, a downloaded model is suggested before one that is not, and the others say they download on first use. The
    screenplay step suggests the Ollama writers here instead of models this computer does not run."""
    from . import model_inventory
    try:
        inv = model_inventory.inventory()
        have = {str(m.get("id") or "").split(":", 1)[-1] for c in inv.get("columns") or [] for m in c.get("models") or []}
        big = {str(t.get("id") or "") for t in inv.get("too_big") or []}
        columns = {str(c.get("id")): list(c.get("models") or []) for c in inv.get("columns") or []}
    except Exception as e:  # noqa: BLE001 - no inventory: keep the advisor's order
        log.debug("suggestions: no inventory: %s", e)
        return
    for step, st in out.items():
        if st.get("note"):
            continue
        items = ([dict(st["pick"], blocked="")] if st.get("pick") else []) + list(st.get("alternatives") or [])
        items = [i for i in items if i["model"] not in RETIRED_HERE and i["model"] not in big]   # too big: Downloaded models leaves it out
        # every downloaded model of the step's column that the advisor does not name (Downloaded models lists it)
        named = {_HELD_AS.get(i["model"], i["model"]) for i in items}
        for m in columns.get(_STEP_COLUMN.get(step, ""), []):
            mid = str(m.get("id") or "")
            if mid in named or mid.split(":", 1)[-1] in named or mid in _NOT_A_MODEL or m.get("state") != "ready":
                continue
            items.append({"model": mid, "label": str(m.get("label") or mid), "blocked": "",
                          "why": "downloaded on this computer" + (f": {m['note']}" if m.get("note") else "")})
        if step == "screenplay":
            writers = [w for w in _ollama_writers() if f"ollama:{w}" not in big]     # a writer too big for this GPU is not offered
            if writers:
                items = [{"model": f"ollama:{w}", "label": f"{w} (this computer)", "why": "an Ollama writer on this computer: "
                          "pick it in the step's model list", "blocked": ""} for w in writers] + \
                        [dict(i, why=i["why"] + " (not on this computer: Cloud API)") for i in items]
        elif step in _GOES_FIRST and _GOES_FIRST[step][0] in have:
            mid, why = _GOES_FIRST[step]
            items = [{"model": mid, "label": why.split(":")[0], "why": why.split(": ", 1)[1], "blocked": ""}] + \
                [i for i in items if i["model"] != mid]
        for i in items:
            i["downloaded"] = i["model"].startswith("ollama:") or i["model"] in _GOES_FIRST.get(step, ("",))[:1] \
                or _HELD_AS.get(i["model"], i["model"]) in have or i["model"].split(":", 1)[-1] in have
            if i["model"] in _HELD_AS and _HELD_AS[i["model"]] in have and "HF Space" in i.get("why", ""):
                # held here: the Movies runner runs it with the downloaded model, not on its Hugging Face Space
                i["why"] = i["why"].replace("runs on public HF Space", f"runs on this computer with the downloaded {_HELD_NAMES.get(_HELD_AS[i['model']], _HELD_AS[i['model']])}")
            if not i["downloaded"] and not i["blocked"] and not i["model"].startswith(("gemini", "qwen25", "llama")) \
                    and "Cloud API" not in i["why"]:
                i["why"] += " (not downloaded yet: downloads on first use)"
        ok = [i for i in items if not i["blocked"]]
        if any(i["downloaded"] for i in ok):
            # this computer suggests what Downloaded models lists; one that is not here is suggested only when nothing is
            ok = [i for i in ok if i["downloaded"]]
            items = [i for i in items if i["downloaded"] or i["blocked"]]
        pick = ok[0] if ok else None
        st["pick"] = {k: v for k, v in pick.items() if k != "blocked"} if pick else None
        st["alternatives"] = [i for i in ok[1:]] + [i for i in items if i["blocked"]]
        if not st["pick"] and step == "video_t2v" or step == "video_t2v" and not any(i["downloaded"] for i in ok):
            st["note_soft"] = "no text to video model is kept on this computer: films animate their keyframes (Step 19)"


TPU_ONLY = {"tpu_wan", "tpu_mage_flow", "tpu_flux_jax"}      # JAX models that run only on Kaggle's TPU v5e-8


def _app_vram_gb(name: str) -> float:
    """The GPU memory a LOCAL_APP_I2V model's app needs (its app.json min_vram_gb), 0 when unknown."""
    try:
        from local_runners import pika_flex
        return float(pika_flex.manifest(run_local_model.LOCAL_APP_I2V[name]).get("min_vram_gb") or 0)
    except Exception:                     # noqa: BLE001
        return 0.0


def model_blocker(name, service, gpu):
    """Why this video/image/audio model cannot run with this service and GPU, or None if it can (it may still be untested)."""
    if service == "computer" and name in RETIRED_HERE:
        return RETIRED_HERE[name]
    if name in ADULT_MODELS and not adult_enabled():
        return "adult-content models are switched off: tick \"Show adult-content models\" in the Models tab (Advanced) to use them"
    if name in run_local_model.LOCAL_APP_I2V and service == "computer":
        # Pika H3 Flex: the movie runner runs its ComfyUI app (run_local_model.app_clips) when this GPU has the memory
        need = _app_vram_gb(name)
        have = gpu_memory("computer", "local")[0]
        if need and have and have < need:
            return f"needs about {need:g} GB of GPU memory; this computer's GPU has {have:g} GB. It runs on its public Hugging Face Space (Where to run: Hugging Face)"
        return run_local_model.app_problem(name) or None
    if name in SPACE_ONLY_MODELS and service != "huggingface":
        return "far too big for this GPU: it runs on its public Hugging Face Space (Models tab, Where to run: Hugging Face). Make the keyframes on Kaggle first"
    if service == "huggingface" and (name not in I2V_MODELS or name in hf_spaces.SPACES):
        return None if name in hf_spaces.SPACES else "no public Hugging Face Space is set up for this model (see scripts/hf_spaces.py)"
    if service == "computer" and name in run_local_model.NVIDIA_ONLY and local_is_amd():
        return "cannot run on this AMD GPU: " + run_local_model.NVIDIA_ONLY[name]
    if name in UPSCALE_MODELS:
        if service not in ("kaggle", "computer", "cloud_api"):
            return "upscales clips you already made, which only the Kaggle, This computer and Cloud API runners hand to the model (use one of them)"
        label, need, least_gb, ampere = UPSCALE_MODELS[name]
        gb, is_ampere = gpu_memory(service, gpu)
        if ampere and is_ampere is False:
            return f"{label} needs an Ampere or newer GPU (RTX 30/40/50, A100, L4); this one is older"
        if gb is not None and gb < least_gb:
            return f"{label} needs at least {least_gb} GB of GPU memory; this GPU has {gb:g} GB"
    if name in I2V_MODELS and service not in ("kaggle", "computer", "cloud_api"):
        return "starts from keyframes, which only the Kaggle, This computer and Cloud API runners hand to the model (use one of them)"
    on_tpu = gpu.startswith("Tpu")
    if name in TPU_ONLY:
        if service != "kaggle":
            return "TPU runs are only offered through Kaggle"
        if on_tpu:
            return gpu_blocker(service, gpu)
        return "needs the TPU v5e-8 accelerator"
    if on_tpu:
        return "needs a CUDA GPU, not a TPU"
    if name == "sd35_medium" and service == "computer":
        return None if os.environ.get("HF_TOKEN", "").strip() else "gated model: set HF_TOKEN (a Hugging Face token that has accepted its licence) before starting the Studio"
    if name == "sd35_medium":
        return "gated model: needs a Hugging Face token, which the command-line runs cannot pass (run the notebook on the Kaggle page with your token added as a secret)"
    return None


def blockers():
    """{model: {service: {gpu: reason}}} for every combination that cannot work (sent to the page so it can grey them out)."""
    out: dict = {}
    for name in VIDEO_MODELS + IMAGE_MODELS + AUDIO_KINDS + list(UPSCALE_MODELS):
        for service, gpus in GPUS.items():
            for g, _ in gpus:
                why = model_blocker(name, service, g)
                if why:
                    out.setdefault(name, {}).setdefault(service, {})[g] = why
    return out


def check_models(service, gpu, names):
    for n in names:
        why = model_blocker(n, service, gpu)
        if why:
            raise PlanError(f"{n} cannot run on {service} {gpu}: {why}")
