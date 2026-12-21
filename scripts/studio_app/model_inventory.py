"""What is downloaded on this computer, sorted by what it makes: the Models & Hardware tab's "Downloaded models" card.

The columns are Create Anything's frames, in its order (Text to Image, Image to Text, Image to Image, Text to Video, Video to
Text, Image to Video), then Sound and Clean-up, which Create Anything has no frame for. A model is listed when its files are
here: the Hugging Face cache (the movie runner's models, matched by the repositories make_video.py / make_image.py /
make_audio.py name), the model packs in models/, the engines in .local_ai/ (installed once, marked ready), Wan2GP's ckpts/ and
Ollama's vision models. A model that needs more GPU memory than this computer has is left out, and named in "too_big" so
the page can drop it from its other lists too.

Everything here reads files and Ollama's list of models: it never loads a model, starts a program or touches the GPU.
"""
from __future__ import annotations

import importlib.util
import os
import re
import threading
from pathlib import Path
from typing import Any

from .api import Request, route
from .config import ADULT_MODELS, AUDIO_KINDS, I2V_MODELS, IMAGE_MODELS, ROOT, SPACE_ONLY_MODELS, UPSCALE_MODELS, VIDEO_MODELS, adult_enabled
from .log import get_logger

log = get_logger("model_inventory")

SCRIPTS = ROOT / "scripts"
COLUMNS = (("t2i", "Text to Image"), ("i2t", "Image to Text"), ("i2i", "Image to Image"), ("t2v", "Text to Video"),
           ("v2t", "Video to Text"), ("i2v", "Image to Video"), ("sound", "Sound"), ("polish", "Clean-up"))

# ---------------------------------------------------------------- the Hugging Face cache
_HEAD = re.compile(r'^(?:MODELS\["([a-z0-9_]+)"\]\s*=|"([a-z0-9_]+)":\s*(?:dict\(|_\w+\())', re.M)
_END = re.compile(r'^(?:_?[A-Za-z][A-Za-z0-9_]* = |def |for |print\()', re.M)       # the next top-level statement ends a model
_REPO = re.compile(r'["\']([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*)["\']')
_FILE = re.compile(r'\.(?:safetensors|gguf|pth|bin|ckpt|json|txt|py|csv|mp4|png|onnx)$', re.I)
_TITLE = re.compile(r'title="([^"]+)"')
_OPTIONAL = re.compile(r'ip-adapter', re.I)                     # loaded only when a character picture is given
# models whose script names no repository: the one its package downloads on first use
_IMPLICIT = {"kokoro": ["hexgrad/Kokoro-82M"], "chatterbox_turbo": ["ResembleAI/chatterbox-turbo"]}


def hub_dir() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    home = Path(os.environ["HF_HOME"]) if os.environ.get("HF_HOME") else Path.home() / ".cache" / "huggingface"
    return home / "hub"


def cached_repos(hub: Path | None = None) -> set[str]:
    """Lower-case "org/name" of every repository with a snapshot in the cache."""
    hub = hub or hub_dir()
    out: set[str] = set()
    try:
        for d in hub.iterdir():
            snaps = d / "snapshots"
            if d.name.startswith("models--") and snaps.is_dir() and any(snaps.iterdir()):
                out.add(d.name[len("models--"):].replace("--", "/").lower())
    except OSError:
        pass
    return out


def script_models(path: Path) -> dict[str, dict[str, Any]]:
    """{model: {"repos": the repositories its block names, "title"}} of one make_*.py, read as text: importing those scripts
    writes notebooks."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    heads = list(_HEAD.finditer(text))
    out: dict[str, dict[str, Any]] = {}
    for i, m in enumerate(heads):
        body = text[m.start(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        end = _END.search(body, 1)
        if end:
            body = body[:end.start()]
        repos = [r for r in _REPO.findall(body) if not _FILE.search(r) and not _OPTIONAL.search(r)]
        title = _TITLE.search(body)
        out.setdefault(m.group(1) or m.group(2), {"repos": repos, "title": title.group(1) if title else ""})
    return out


def downloaded(repos: list[str], cached: set[str]) -> bool:
    need = {r.lower() for r in repos}
    return bool(need) and need <= cached


# ---------------------------------------------------------------- one listed model
def _entry(mid: str, label: str, where: str, *, need_gb: float | None = None, gb: float | None = None, note: str = "",
           pick: str = "", state: str = "ready", missing_gb: float = 0.0, pack: str = "", run: str = "") -> dict[str, Any]:
    """pick: the Models-tab checkbox list it is ticked in ("vmodel" / "imodel" / "audio"), "" when it has none.
    run: the model name /api/v2_single_prompt_render takes ("model"), for Create Anything's picture pull-downs; "" when none."""
    return {"id": mid, "label": label, "where": where, "need_gb": need_gb, "gb": gb, "note": note, "pick": pick,
            "state": state, "missing_gb": round(missing_gb, 1), "pack": pack, "run": run}


def _vram_gb() -> tuple[float | None, str]:
    try:
        from . import gpus
        gb = gpus.gpu_memory("computer", "local")[0]
        return (float(gb) if gb else None), gpus.local_gpu_label()
    except Exception as e:                                   # no GPU found, or nvidia-smi missing
        log.debug("GPU memory unknown: %s", e)
        return None, ""


def _packs() -> list[dict[str, Any]]:
    """[{id, title, apps, need_gb, gb, missing, missing_gb}] of every model pack."""
    try:
        from local_runners import model_packs

        from . import apps_routes
        catalog = model_packs.load_pack_catalog(apps_routes._packs_root())
        root = apps_routes._models_root()
        hw = apps_routes._aggregate_pack_hardware()
    except Exception as e:
        log.debug("model packs unreadable: %s", e)
        return []
    out = []
    for pid, p in sorted(catalog.items()):
        models = list(p.get("models") or [])
        miss = [m for m in models if not (root / str(m.get("dir") or "") / str(m.get("name") or Path(str(m.get("file") or "")).name)).is_file()]
        title = str(p.get("title") or pid)
        out.append({"id": pid, "title": PACK_NAMES.get(pid, title) if title == pid else title, "apps": list(p.get("apps") or []),
                    "need_gb": float(p.get("min_vram_gb") or hw.get(pid, {}).get("min_vram_gb") or 0.0) or None,
                    "gb": float(p.get("download_gb") or 0.0), "files": len(models), "missing": len(miss),
                    "columns": tuple(p.get("columns") or ()),                           # a model added on the page says its own
                    "missing_gb": sum(float(m.get("gb") or 0.0) for m in miss)})
    return out


def _engines() -> dict[str, dict[str, Any]]:
    try:
        from . import engines
        return {k: {**e, "ready": engines.ready(k)} for k, e in engines.ENGINES.items()}
    except Exception as e:
        log.debug("engines unreadable: %s", e)
        return {}


_ANSWERED = threading.local()            # the sources that answered while inventory() ran (Ollama: _vision)


def _vision() -> list[dict[str, Any]]:
    _ANSWERED.ollama = False
    try:
        from .describe_routes import vision_models
        running, found = vision_models()
        _ANSWERED.ollama = bool(running)
        return found
    except Exception as e:
        log.debug("Ollama vision models unknown: %s", e)
        return []


def _wan2gp() -> tuple[bool, set[str]]:
    """(Wan2GP is installed, its catalogue models whose files are in ckpts/)."""
    try:
        from local_runners.wan2gp_runner import WAN2GP_CATALOG, Wan2GPRunner
        r = Wan2GPRunner()
        if not r.is_installed():
            return False, set()
        return True, {m for m in WAN2GP_CATALOG if r.has_model_files(m)}
    except Exception as e:
        log.debug("Wan2GP unknown: %s", e)
        return False, set()


def _pika(engine: str = "pika_h3_flex") -> tuple[float, float]:
    """(GB of the engine's files still to download, GPU memory it needs) for an app engine of pika_flex (Pika, LTX-2.5 uncensored)."""
    try:
        from local_runners import pika_flex
        miss = pika_flex.missing_files(engine)
        return sum(float(m.get("gb") or 0) for m in miss), float(pika_flex.manifest(engine).get("min_vram_gb") or 0)
    except Exception as e:
        log.debug("%s unknown: %s", engine, e)
        return 0.0, 0.0


def _pika_seconds(engine: str) -> str:
    """The clip lengths an app engine of pika_flex makes ("5-15 s"), from the runner itself (the page said 5-12 s; the runner makes 5-15)."""
    try:
        from local_runners import pika_flex
        lo, hi = pika_flex.seconds_range(engine)
        return f"{lo}-{hi} s"
    except Exception:          # noqa: BLE001  no runner (a test or a tool)
        return "5-15 s"


def _sd_cli() -> list[dict[str, Any]]:
    """The GGUF picture models of models/sd_cli/ that are ready (sd-cli, or ComfyUI-GGUF for FLUX.2 klein): [{id, label, vram_gb}]."""
    try:
        from local_runners.sd_cli_runner import MODEL_CATALOG, SdCliRunner
        out = []
        for mid in SdCliRunner().ready_models():
            e = MODEL_CATALOG.get(mid) or {}
            if not e.get("label"):              # the older sd-cli entries (SDXL, SD 1.5 fine-tunes): the movie runner lists them
                continue
            label = re.sub(r"\s*\((?:GGUF|Installed|12B GGUF)\)", "", str(e.get("label") or mid))
            out.append({"id": mid, "label": label, "vram_gb": float(e.get("vram_gb") or 0) or None})
        return out
    except Exception as e:
        log.debug("sd-cli models unknown: %s", e)
        return []


# pack -> the columns its apps fill (packs with no entry: none of Create Anything's frames)
PACK_COLUMNS = {"image": ("t2i",), "image-flux3": ("t2i", "i2i"), "image-krea2": ("t2i",), "image-moss": ("t2i",),
                "image-qwen-edit": ("i2i",), "audio": ("sound",), "upscale": ("polish",),
                "video-ltx25": ("t2v", "i2v"), "video-ltx25-uncensored": ("t2v",), "video-h3": ("t2v", "i2v"),
                "video-wan": ("i2v",), "video-wan-camera": ("i2v",), "video-wan-effects": ("i2v",), "video-scail": ("i2v",)}
ADULT_PACKS = {"video-ltx25-uncensored"}
# pack -> the name the page shows (the catalogue's titles are its ids)
PACK_NAMES = {"image": "Z-Image", "image-flux3": "FLUX 3 apps", "image-krea2": "Krea 2 styles", "image-moss": "MOSS-Image",
              "image-qwen-edit": "Qwen-Image Edit (angles, relight, zooms)", "audio": "Music and sound-effect apps",
              "upscale": "Upscale and background apps", "video-ltx25": "LTX-2.5 video apps", "video-ltx25-uncensored": "LTX-2.5 uncensored",
              "video-h3": "MiniMax H3 video apps", "video-pika-h3": "Pika H3 Flex", "video-scail": "SCAIL recast",
              "video-wan": "Wan motion transfer", "video-wan-camera": "Wan camera moves", "video-wan-effects": "Wan effects"}
ENGINE_COLUMNS = {"picture": "i2i", "voice": "sound", "sfx": "sound", "music": "sound", "upscale": "polish"}


OLLAMA_SPILLS = "bigger than the GPU: Ollama runs part of it on the CPU (slower)"
OLLAMA_RAM_SHARE = 0.7                   # of the system RAM, what a model may take next to Windows and Studio


def ollama_need_gb(gb: float | None, vram: float | None) -> float | None:
    """The GPU memory an Ollama model needs to be offered. Ollama runs a model bigger than the card by keeping part of it
    in system RAM (slower, but it works: qwen4, 37 GB, is the default writer on a 24 GB card with 64 GB of RAM), so a
    model is too big only when it fits neither: then its size is returned (more than the card), else None."""
    if not gb or not vram or gb <= vram:
        return None
    try:
        from .gpus import system_ram_gb
        ram = float(system_ram_gb() or 0)
    except Exception:  # noqa: BLE001 - RAM unknown: judge by the card alone
        ram = 0.0
    return None if gb <= vram + ram * OLLAMA_RAM_SHARE else gb


def inventory() -> dict[str, Any]:
    vram, gpu = _vram_gb()
    adult = adult_enabled()
    cached = cached_repos()
    cols: dict[str, list[dict[str, Any]]] = {c: [] for c, _ in COLUMNS}
    too_big: list[dict[str, Any]] = []

    def add(col: str, e: dict[str, Any]) -> None:
        if vram and e.get("need_gb") and e["need_gb"] > vram:
            if not any(t["id"] == e["id"] for t in too_big):
                too_big.append({"id": e["id"], "label": e["label"], "need_gb": e["need_gb"]})
            return
        cols[col].append(e)

    # the built-in picture model of Create Anything (stable-diffusion.cpp with the GGUF)
    if "unsloth/flux.2-klein-4b-gguf" in cached:
        klein = _entry("flux2_klein_builtin", "FLUX.2 klein (built-in)", "Hugging Face cache", need_gb=6,
                       note="Create Anything's default picture model; follows reference pictures")
        add("t2i", klein)
        add("i2i", klein)

    # the GGUF picture models (FLUX.2 klein 9B, FLUX.1 Dev / Schnell / Kontext): Create Anything runs them by name ("run")
    for g in _sd_cli():
        if g["id"] == "flux2-klein-4b":          # the built-in one above
            continue
        add("t2i", _entry(f"sd_cli:{g['id']}", g["label"], "models/sd_cli (sd-cli / ComfyUI)", need_gb=g["vram_gb"], run=g["id"],
                          note="follows reference pictures" if "klein" in g["id"] or "kontext" in g["id"] else ""))

    # the movie runner's models (the Models tab's Video / Image / Audio lists)
    vids, imgs, auds = (script_models(SCRIPTS / f) for f in ("make_video.py", "make_image.py", "make_audio.py"))
    repos = lambda table, k: (table.get(k) or {}).get("repos") or []          # noqa: E731
    title = lambda table, k: (table.get(k) or {}).get("title") or k           # noqa: E731
    for m in VIDEO_MODELS:
        if (m in ADULT_MODELS and not adult) or m in SPACE_ONLY_MODELS or not downloaded(repos(vids, m), cached):
            continue
        add("i2v" if m in I2V_MODELS else "t2v", _entry(m, title(vids, m), "Hugging Face cache", pick="vmodel"))
    for m in IMAGE_MODELS:
        if (m in ADULT_MODELS and not adult) or not downloaded(repos(imgs, m), cached):
            continue
        add("t2i", _entry(m, title(imgs, m), "Hugging Face cache", pick="imodel"))
    eng = _engines()
    for k in AUDIO_KINDS:
        if downloaded(_IMPLICIT.get(k) or repos(auds, k), cached) or (eng.get(k) or {}).get("ready"):
            add("sound", _entry(k, title(auds, k), "Hugging Face cache", pick="audio"))
    for k, (label, _mem, least, _amp) in UPSCALE_MODELS.items():
        if downloaded(repos(vids, k), cached):
            add("polish", _entry(k, label, "Hugging Face cache", need_gb=float(least) or None, pick="upscale"))

    # the animators Create Anything's video frames pick (Image to Video, and Text to Video's first group)
    w2gp, w2gp_files = _wan2gp()
    if importlib.util.find_spec("diffusers") and "wan-ai/wan2.2-ti2v-5b-diffusers" in cached:
        e = _entry("wan_diffusers", "Wan 2.2 image-to-video (diffusers)", "Hugging Face cache", need_gb=16)
        add("i2v", e)
        add("t2v", e)
    if w2gp:
        e = _entry("wan2gp", "Wan2GP image-to-video", "Wan2GP", need_gb=12,
                   note="4-step Lightning model" if "wan2gp:wan22-i2v-lightning" in w2gp_files else "")
        add("i2v", e)
        add("t2v", e)
    pika_missing, pika_need = _pika()
    for k, label in (("pika_h3_flex", "Pika H3 Flex"), ("pika_h3_flex_turbo", "Pika H3 Flex Turbo")):
        e = _entry(k, label, "ComfyUI (model pack video-pika-h3)", need_gb=pika_need or None, pack="video-pika-h3",
                   note=f"makes its own sound, {_pika_seconds(k)}; Step 19 can pick it", state="partial" if pika_missing else "ready",
                   missing_gb=pika_missing)
        add("i2v", e)
        add("t2v", e)
    if adult:
        ltx_missing, ltx_need = _pika("ltx25_uncensored")
        e = _entry("ltx25_uncensored", "LTX-2.5 uncensored (adult)", "ComfyUI (model pack video-ltx25-uncensored)", need_gb=ltx_need or None,
                   pack="video-ltx25-uncensored", note=f"makes its own sound, {_pika_seconds('ltx25_uncensored')}; Step 19 can pick it", state="partial" if ltx_missing else "ready",
                   missing_gb=ltx_missing)
        add("i2v", e)
        add("t2v", e)
    still = _entry("still", "Animated still (no AI model)", "FFmpeg", note="slow push-in over the picture")
    add("i2v", still)
    add("t2v", still)

    # the engines (installed once from the page that uses them)
    for k, e in eng.items():
        col = ENGINE_COLUMNS.get(str(e.get("kind")))
        if col and e["ready"] and not any(x["id"] == k for x in cols[col]):          # not listed twice (the movie runner's own)
            add(col, _entry(f"engine:{k}", str(e["label"]), "engine", need_gb=float(e.get("vram") or 0) or None, gb=float(e.get("gb") or 0) or None))

    # the vision models Create Anything's Image to Text and Video to Text frames read with
    for v in _vision():
        gb = round(float(v.get("gb") or 0), 1) or None
        e = _entry(f"ollama:{v['id']}", str(v["id"]), "Ollama", need_gb=ollama_need_gb(gb, vram), gb=gb,
                   note=OLLAMA_SPILLS if gb and vram and gb > vram else "")
        add("i2t", e)
        add("v2t", e)
    if "systran/faster-whisper-small" in cached:
        add("v2t", _entry("whisper", "Whisper (speech)", "Hugging Face cache", note="writes down what is said"))

    # the model packs, when every file is here
    for p in _packs():
        if p["missing"] or not p["files"] or (p["id"] in ADULT_PACKS) or p["id"] == "video-pika-h3":
            continue                             # Pika and LTX-2.5 uncensored are listed above, as the engines they are
        for col in PACK_COLUMNS.get(p["id"]) or p.get("columns") or ():
            # Text to Image runs these by name: FLUX 3 Image Klein (its Create Image app), Z-Image-Turbo (the Z-Image app)
            run = {"image-flux3": "flux3-image-klein", "image": "z-image-turbo"}.get(p["id"], "") if col == "t2i" else ""
            title = {"image-flux3": "FLUX 3 Image Klein", "image": "Z-Image-Turbo"}.get(p["id"], p["title"]) if run else p["title"]
            add(col, _entry(f"pack:{p['id']}", title, f"model pack {p['id']}", need_gb=p["need_gb"],
                            gb=round(p["gb"], 1) or None, run=run,
                            note=f"{len(p['apps'])} app(s)" if p["apps"] else ""))

    # what does not fit, downloaded or not, so the page lists it nowhere (the packs it offers to download included)
    if vram:
        known = {t["id"] for t in too_big}
        big = [(f"pack:{p['id']}", p["title"], p["need_gb"]) for p in _packs()]
        big += [(f"engine:{k}", str(e["label"]), float(e.get("vram") or 0)) for k, e in eng.items()]
        big += [(k, label, float(least)) for k, (label, _m, least, _a) in UPSCALE_MODELS.items()]
        big += [(k, k, pika_need) for k in ("pika_h3_flex", "pika_h3_flex_turbo")]
        big += [(f"sd_cli:{g['id']}", g["label"], float(g["vram_gb"] or 0)) for g in _sd_cli()]
        too_big += [{"id": i, "label": lab, "need_gb": need} for i, lab, need in big if need and need > vram and i not in known]

    # a source that did not answer this time (Ollama slow or not started yet): its models are unknown, not gone
    # (inventory_check keeps them as they were, so a slow Ollama never reads as models deleted)
    unanswered = [] if getattr(_ANSWERED, "ollama", True) else ["ollama:"]
    return {"gpu": gpu, "vram_gb": vram, "columns": [{"id": c, "title": t, "models": cols[c]} for c, t in COLUMNS],
            "too_big": too_big, "unanswered": unanswered}


@route("GET", "/api/models/inventory")
def _inventory(_r: Request) -> dict[str, Any]:
    return inventory()
