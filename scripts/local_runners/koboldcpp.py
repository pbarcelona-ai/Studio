"""KoboldCpp: a one-file local language-model server, used by the "local" writer for the screenplay (Step 6) and prompt writing.

How Studio uses it:
- Pick the writer "local" and a model named ``koboldcpp/<model file name>`` (the model box lists them). local_chat in bookkit.py
  sends that request here instead of to Ollama.
- If KoboldCpp is not running, Studio starts it with that model (``.local_ai/koboldcpp/koboldcpp.exe``, models in
  ``.local_ai/models/llm/*.gguf``) and waits until it answers. Loaded Ollama models are unloaded first so both do not hold the GPU.
- Before a local render (Wan2GP, ComfyUI, sd-cli, IndexTTS), gpu_lease.acquire_media_lease calls stop() when the model and the
  render would not fit in the GPU together. KoboldCpp cannot unload its model, so the program is closed; the next writing
  request starts it again.

- KoboldCpp runs in one mode at a time, since the writer alone fills most of a 24 GB GPU: "writer" (the language model),
  "image" (its Stable UI page /sdui, with Z-Image-Turbo) or "music" (its Music UI page /musicui, with ACE-Step 1.5). Opening a
  page of another mode restarts it in that mode; the next writing request switches it back to the writer.

Settings (environment): KOBOLDCPP_BIN (the program), KOBOLDCPP_MODELS (the model folder), KOBOLDCPP_PORT (default 5001),
KOBOLDCPP_CONTEXT (context size, default 16384), KOBOLDCPP_IMAGE_MODELS and KOBOLDCPP_MUSIC_MODELS (the image and music
model folders, default .local_ai/models/image and .local_ai/models/music; image models are also found in the Hugging Face cache).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCAL_AI_DIR = REPO_ROOT / ".local_ai"
PREFIX = "koboldcpp/"                     # model names that go to KoboldCpp (KoboldCpp itself reports "koboldcpp/<name>")
MIN_REPLY_TOKENS = 8192                   # room for a thinking model's reasoning plus a whole scene or shot list
START_TIMEOUT_S = 300.0                   # loading a 16 GB model from disk can take a few minutes the first time
_STATE_FILE = "studio_kobold.json"        # {"pid", "model", "port"} of the KoboldCpp Studio started
_LOCK_FILE = "starting.lock"


class KoboldStartError(RuntimeError):
    """KoboldCpp could not be started or found; trying the same request again cannot help."""


def port() -> int:
    try:
        return int(os.environ.get("KOBOLDCPP_PORT", "") or 5001)
    except ValueError:
        return 5001


def base_url() -> str:
    return f"http://127.0.0.1:{port()}"


def chat_url() -> str:
    return base_url() + "/v1/chat/completions"


def home_dir() -> Path:
    return LOCAL_AI_DIR / "koboldcpp"


def models_dir() -> Path:
    env = os.environ.get("KOBOLDCPP_MODELS", "").strip()
    return Path(env) if env else LOCAL_AI_DIR / "models" / "llm"


def find_executable() -> Path | None:
    """The KoboldCpp program: KOBOLDCPP_BIN, then .local_ai/koboldcpp/, then PATH."""
    env = os.environ.get("KOBOLDCPP_BIN", "").strip()
    cands = [Path(env)] if env else []
    names = ("koboldcpp.exe", "koboldcpp-nocuda.exe", "koboldcpp-oldpc.exe") if sys.platform == "win32" else (
        "koboldcpp-linux-x64", "koboldcpp-mac-arm64", "koboldcpp")
    cands += [home_dir() / n for n in names]
    for c in cands:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    found = shutil.which("koboldcpp")
    return Path(found) if found else None


def model_files() -> list[Path]:
    """The .gguf language models KoboldCpp can load (vision projector files are left out), largest first."""
    d = models_dir()
    try:
        files = [p for p in d.glob("*.gguf") if p.is_file() and not p.name.lower().startswith(("mmproj", "imatrix"))]
    except OSError:
        return []
    return sorted(files, key=lambda p: (-p.stat().st_size, p.name))


def model_names() -> list[str]:
    """The names to choose in the model box: koboldcpp/<file name without .gguf>."""
    return [PREFIX + p.stem for p in model_files()]


def is_kobold_model(model: str | None) -> bool:
    return str(model or "").strip().lower().startswith(PREFIX)


def _model_file(model: str) -> Path:
    """The .gguf file for a koboldcpp/<name> model; a bare koboldcpp/ picks the largest one."""
    want = str(model).strip()[len(PREFIX):].strip()
    files = model_files()
    if not files:
        raise KoboldStartError(f"KoboldCpp has no model: put a .gguf language model in {models_dir()}")
    if not want:
        return files[0]
    for p in files:
        if p.stem.lower() == want.lower() or p.name.lower() == want.lower():
            return p
    raise KoboldStartError(f"KoboldCpp model {want!r} was not found in {models_dir()} (there: {', '.join(p.stem for p in files)})")


def _get_json(url: str, timeout: float) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def loaded_model(timeout: float = 1.5) -> str:
    """The model KoboldCpp is serving ("koboldcpp/<name>"), or "" when no KoboldCpp answers on its port. /api/v1/model is
    KoboldCpp's own endpoint, so another server on the same port does not count."""
    try:
        data = _get_json(base_url() + "/api/v1/model", timeout)
    except (OSError, ValueError, urllib.error.URLError):
        return ""
    name = str((data or {}).get("result") or "") if isinstance(data, dict) else ""
    return name if name.lower().startswith(PREFIX) else ""


def server_info(timeout: float = 1.5) -> dict[str, Any]:
    """KoboldCpp's /api/extra/version ({"result": "KoboldCpp", "llm", "txt2img", "music", ...}), or {} when no KoboldCpp answers."""
    try:
        data = _get_json(base_url() + "/api/extra/version", timeout)
    except (OSError, ValueError, urllib.error.URLError):
        return {}
    return data if isinstance(data, dict) and data.get("result") == "KoboldCpp" else {}


def is_running(timeout: float = 1.5) -> bool:
    return bool(server_info(timeout))


def running_mode(timeout: float = 1.5) -> str:
    """"writer", "image" or "music" for the running KoboldCpp ("" when none runs)."""
    info = server_info(timeout)
    if not info:
        return ""
    return "writer" if info.get("llm") else "music" if info.get("music") else "image" if info.get("txt2img") else "other"


# ------------------------------------------------------------------------------------------------- image and music modes
MODES = ("writer", "image", "music")
MODE_PAGES = {"writer": "/", "image": "/sdui", "music": "/musicui"}


def _hf_hub() -> Path:
    env = os.environ.get("HF_HUB_CACHE", "").strip()
    if env:
        return Path(env)
    home = os.environ.get("HF_HOME", "").strip()
    return (Path(home) if home else Path.home() / ".cache" / "huggingface") / "hub"


def _first(patterns: list[tuple[Path, str]]) -> Path | None:
    for base, pat in patterns:
        try:
            found = sorted(p for p in base.glob(pat) if p.is_file())
        except OSError:
            continue
        if found:
            return found[0]
    return None


def image_dir() -> Path:
    env = os.environ.get("KOBOLDCPP_IMAGE_MODELS", "").strip()
    return Path(env) if env else LOCAL_AI_DIR / "models" / "image"


def music_dir() -> Path:
    env = os.environ.get("KOBOLDCPP_MUSIC_MODELS", "").strip()
    return Path(env) if env else LOCAL_AI_DIR / "models" / "music"


def image_files() -> dict[str, Path | None]:
    """Z-Image-Turbo for the Stable UI: the model, its Qwen3-4B text encoder and its VAE. From .local_ai/models/image, else
    models/sd_cli (sd-cli's copies of the same encoder and VAE), else the Hugging Face cache."""
    d, sd, hub = image_dir(), REPO_ROOT / "models" / "sd_cli", _hf_hub()
    return {
        "sdmodel": _first([(d, "z_image_turbo*.gguf"), (sd, "z_image_turbo*.gguf"),
                           (hub, "models--leejet--Z-Image-Turbo-GGUF/snapshots/*/z_image_turbo-*.gguf")]),
        "sdllm": _first([(d, "Qwen3-4B*.gguf"), (sd, "Qwen3-4B*.gguf"), (hub, "models--unsloth--Qwen3-4B-Instruct-2507-GGUF/snapshots/*/Qwen3-4B-*.gguf")]),
        "sdvae": _first([(d, "ae.safetensors"), (sd, "ae.safetensors"),
                         (hub, "models--Comfy-Org--z_image_turbo/snapshots/*/split_files/vae/ae.safetensors")]),
    }


def music_files() -> dict[str, Path | None]:
    """ACE-Step 1.5 for the Music UI (huggingface.co/koboldcpp/music): its 5 Hz language model, text embeddings, diffusion
    model and VAE, in .local_ai/models/music (KoboldCpp's ace-step-sftturboXL-10GB set: 4B BF16 language model, 0.6B BF16
    embeddings, XL sft-turbo Q8_0 diffusion model, BF16 VAE; about 14.5 GB on disk)."""
    d = music_dir()
    return {
        "musicllm": _first([(d, "acestep-5Hz-lm-*.gguf")]),
        "musicembeddings": _first([(d, "*Qwen3-Embedding*.gguf")]),
        "musicdiffusion": _first([(d, "acestep-v15-*.gguf")]),
        "musicvae": _first([(d, "ace-vae*.gguf")]),
    }


def files_for(mode: str) -> dict[str, Path]:
    """The model files a mode needs, or KoboldStartError naming the missing ones."""
    files = image_files() if mode == "image" else music_files() if mode == "music" else {}
    missing = [k for k, v in files.items() if v is None]
    if missing:
        where = image_dir() if mode == "image" else music_dir()
        raise KoboldStartError(f"KoboldCpp's {mode} mode is missing {', '.join(missing)}: put the files in {where}")
    return {k: v for k, v in files.items() if v is not None}


def mode_ready(mode: str) -> bool:
    try:
        files_for(mode)
        return True
    except KoboldStartError:
        return False


def _read_state() -> dict[str, Any]:
    try:
        data = json.loads((home_dir() / _STATE_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(state: dict[str, Any]) -> None:
    try:
        home_dir().mkdir(parents=True, exist_ok=True)
        (home_dir() / _STATE_FILE).write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def model_gb() -> float:
    """About how much GPU memory the running KoboldCpp holds: its model file plus ~3 GB of context in writer mode, the size
    Studio recorded when it started the image or music mode. 0 when it is not running."""
    info = server_info()
    if not info:
        return 0.0
    if not info.get("llm"):
        gb = _read_state().get("gb")
        return float(gb) if isinstance(gb, (int, float)) and gb > 0 else 8.0
    name = loaded_model()
    try:
        size = _model_file(name).stat().st_size
    except (RuntimeError, OSError):
        size = max((p.stat().st_size for p in model_files()), default=0)
    return round(size / 2**30 + 3.0, 2)


def _free_gpu_for_llm() -> None:
    """Unload Ollama's loaded models and ask ComfyUI to free its memory before KoboldCpp loads (best effort)."""
    try:
        from local_runners.gpu_lease import get_default_manager
        mgr = get_default_manager()
        names, _gb, _warn = mgr.ollama_ps()
        if names:
            mgr.evict_ollama(names)
        mgr.free_comfyui()
    except Exception:          # noqa: BLE001 - freeing memory is a courtesy; KoboldCpp can still start without it
        pass


def _argv(exe: Path, model: Path | None, preload: Path | None = None, mode: str = "writer",
          files: dict[str, Path] | None = None) -> list[str]:
    try:
        ctx = int(os.environ.get("KOBOLDCPP_CONTEXT", "") or 16384)
    except ValueError:
        ctx = 16384
    argv = [str(exe)] + (["--model", str(model)] if mode == "writer" else [])
    argv += ["--port", str(port()), "--host", "127.0.0.1", "--skiplauncher", "--quiet"]
    if mode == "writer":
        argv += ["--contextsize", str(ctx), "--gpulayers", "999", "--quantkv", "q8_0",
                 # the model's own chat template; thinking off, so replies are the JSON Studio asks for, without minutes of reasoning
                 "--jinja", "--jinjathink", "false"]
    else:                                                    # image / music: only that part is loaded (no language model)
        for flag, path in (files or {}).items():
            argv += [f"--{flag}", str(path)]
        if mode == "music":
            argv.append("--musiclowvram")                    # ACE-Step unloads its models between songs
    if "nocuda" not in exe.name.lower() and sys.platform != "darwin":
        argv.append("--usecuda")
    if preload is not None:
        argv += ["--preloadstory", str(preload)]          # a story the writing page loads when it opens
    return argv


def _popen_kwargs() -> dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def start(model: str | None = None, wait: bool = True, timeout: float = START_TIMEOUT_S, preload: Path | None = None,
          mode: str = "writer") -> dict[str, Any]:
    """Start KoboldCpp with a model (koboldcpp/<name>; blank = the largest) and optionally a story for its page to load, or in
    the "image" / "music" mode with that mode's files. Returns {"started", "pid", "model"}.

    Only one process starts it: the others wait for it to answer (the screenplay runs several scenes at once).
    """
    exe = find_executable()
    if exe is None:
        raise KoboldStartError(f"KoboldCpp is not installed: put koboldcpp.exe in {home_dir()}")
    if mode not in MODES:
        raise KoboldStartError(f"unknown KoboldCpp mode {mode!r}")
    files = files_for(mode) if mode != "writer" else {}
    mfile = _model_file(model or PREFIX) if mode == "writer" else None
    label = PREFIX + mfile.stem if mfile else f"{mode}:{files.get('sdmodel', files.get('musicdiffusion', Path('?'))).stem}"
    gb = round(sum(f.stat().st_size for f in files.values()) / 2**30 + 2.0, 2) if files else 0.0
    home_dir().mkdir(parents=True, exist_ok=True)
    lock = home_dir() / _LOCK_FILE
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            stale = time.time() - lock.stat().st_mtime > timeout
        except OSError:
            stale = True
        if stale:
            lock.unlink(missing_ok=True)
            return start(model, wait, timeout, preload, mode)
        if wait:
            _wait_ready(timeout)                          # someone else is starting it
        return {"started": False, "pid": _read_state().get("pid"), "model": label}
    try:
        os.close(fd)
        _free_gpu_for_llm()
        log_path = home_dir() / "koboldcpp.log"
        with open(log_path, "wb") as log_f:           # this run's output only (shown when it stops while loading)
            proc = subprocess.Popen(_argv(exe, mfile, preload, mode, files), cwd=str(home_dir()), stdin=subprocess.DEVNULL, stdout=log_f,
                                    stderr=subprocess.STDOUT, **_popen_kwargs())
        _write_state({"pid": proc.pid, "model": label, "mode": mode, "gb": gb, "port": port(), "started": time.time()})
        if wait:
            _wait_ready(timeout, proc)
        return {"started": True, "pid": proc.pid, "model": label}
    finally:
        lock.unlink(missing_ok=True)


def _wait_ready(timeout: float, proc: subprocess.Popen | None = None) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if is_running(timeout=2.0):
            return
        if proc is not None and proc.poll() is not None:
            tail = ""
            try:
                tail = (home_dir() / "koboldcpp.log").read_text(encoding="utf-8", errors="replace")[-400:]
            except OSError:
                pass
            raise KoboldStartError(f"KoboldCpp stopped while loading the model (exit {proc.returncode}). {tail.strip()}")
        time.sleep(1.0)
    raise KoboldStartError(f"KoboldCpp did not answer on {base_url()} within {timeout:.0f} seconds")


def ensure_running(model: str) -> str:
    """Make sure KoboldCpp serves this model (start it, or restart it with another model) and return its chat URL."""
    want = PREFIX + _model_file(model).stem
    named = bool(str(model).strip()[len(PREFIX):].strip())     # a bare "koboldcpp/" takes whatever model is loaded
    have = loaded_model()
    if have and named and have.lower() != want.lower():          # another model was asked for by name: reload
        stop()
        have = ""
    if not have and is_running():                                 # running in the image or music mode: back to the writer
        stop()
    if not have:
        start(model, wait=True)
    return chat_url()


def ensure_mode(mode: str) -> str:
    """Make sure KoboldCpp runs in this mode (restarting it from another mode) and return the address of that mode's page."""
    if mode == "writer":
        ensure_running(PREFIX)
    else:
        files_for(mode)                                           # say what is missing before closing anything
        if running_mode() != mode:
            if is_running():
                stop()
            start(mode=mode, wait=True)
    return base_url() + MODE_PAGES.get(mode, "/")


def stop(timeout: float = 15.0) -> bool:
    """Close KoboldCpp so its GPU memory is free. True when it was running and is now gone.

    The process Studio started is ended with its child processes; a KoboldCpp the user started themselves is closed too
    (on Windows by program name), since it would otherwise hold the GPU during a render."""
    if not is_running():
        return False
    pid = _read_state().get("pid")
    exe = find_executable()
    if sys.platform == "win32":
        if isinstance(pid, int) and pid > 0:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15)
        if is_running(timeout=1.0):
            for name in {exe.name if exe else "koboldcpp.exe", "koboldcpp.exe", "koboldcpp-nocuda.exe", "koboldcpp-oldpc.exe"}:
                subprocess.run(["taskkill", "/IM", name, "/T", "/F"], capture_output=True, timeout=15)
    else:
        import signal
        if isinstance(pid, int) and pid > 0:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (OSError, ProcessLookupError):
                pass
        if is_running(timeout=1.0) and shutil.which("pkill"):
            subprocess.run(["pkill", "-f", "koboldcpp"], capture_output=True, timeout=15)
    end = time.time() + timeout
    while time.time() < end and is_running(timeout=1.0):
        time.sleep(0.5)
    gone = not is_running(timeout=1.0)
    if gone:
        _write_state({})
    return gone


LINK_MAX = 60000          # KoboldCpp's web server refuses a request line over 64 KB; longer stories are preloaded instead
STORY_FILE = "screenplay_kobold.json"


def story_for(project_dir: Path) -> tuple[str, dict[str, Any]]:
    """(title, a KoboldAI Lite save file) holding the project's screenplay in Fountain format as the story, with the
    logline and the characters in Memory so the model keeps to them when it continues or rewrites a scene."""
    import screenplay_export
    title, scenes, plan = screenplay_export.load(project_dir)
    names = sorted({str(c).strip() for s in plan.get("scenes", []) for c in (s.get("characters") or []) if str(c).strip()})
    memory = f'[This is the screenplay of "{title}", in Fountain format.'
    if plan.get("logline"):
        memory += f" Logline: {str(plan['logline']).strip()}"
    if names:
        memory += f" Characters: {', '.join(names)}."
    memory += " Keep the same characters, tone and screenplay format when you continue it.]"
    return title, {"gamestarted": True, "prompt": screenplay_export.to_fountain(title, scenes), "memory": memory,
                   "authorsnote": "", "anotetemplate": "", "actions": [], "actions_metadata": {}, "worldinfo": [],
                   "wifolders_d": {}, "wifolders_l": []}


def share_code(story: dict[str, Any]) -> str:
    """The story as KoboldAI Lite's share links carry it (?s=): JSON, LZMA ("alone" format), then base64url without padding."""
    import base64
    import lzma
    data = lzma.compress(json.dumps(story, ensure_ascii=True).encode("ascii"), format=lzma.FORMAT_ALONE, preset=9)
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def open_story(project_dir: Path) -> dict[str, Any]:
    """Open the project's screenplay in KoboldCpp's own writing page. Returns {"url", "title", "file", "how"}.

    The story is also saved as exports/screenplay_kobold.json (Lite's Load button reads it). A screenplay that fits in a
    link is handed over in the address (?s=), with KoboldCpp started if needed: if the page already holds another story,
    Lite asks before replacing it. A longer one is preloaded by restarting KoboldCpp with --preloadstory; Lite loads it
    when the page has no unsaved story of its own."""
    title, story = story_for(project_dir)
    out = project_dir / "exports" / STORY_FILE
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    code = share_code(story)
    if len(code) <= LINK_MAX:
        ensure_running(PREFIX)
        return {"url": f"{base_url()}/?s={code}", "title": title, "file": out.name, "how": "link"}
    keep = loaded_model()
    if is_running():
        stop()
    start(keep or PREFIX, wait=True, preload=out)
    return {"url": base_url() + "/", "title": title, "file": out.name, "how": "preload"}


def chat_message(title: str, story: dict[str, Any], scene_count: int) -> str:
    """The first message of a llama.cpp chat: what the screenplay is, a short task, and the screenplay itself."""
    return (f'{story["memory"].strip("[]")}\n\nBelow is the whole screenplay ({scene_count} scenes). Read it, then reply with one '
            f'line only: the title and the number of scenes. After that, wait for my questions or rewrite requests.\n\n'
            f'{story["prompt"]}')


def open_chat(project_dir: Path) -> dict[str, Any]:
    """Open the llama.cpp chat page that KoboldCpp also serves (/lcpp/) with the project's screenplay in its first message.
    Returns {"url", "title", "file", "how"}.

    The page sends ?q= as a new chat's first message, so the model has read the screenplay before you ask anything. The
    screenplay is also written as exports/screenplay.fountain; one too long for the address ("attach") opens a new chat,
    and the Studio page tells the user to attach that file with the chat's Add files button."""
    import screenplay_export
    title, story = story_for(project_dir)
    screenplay_export.export(project_dir, ("fountain",))
    import re
    n = len(re.findall(r" #\d+#$", story["prompt"], re.M))         # Fountain scene headings end with their number: "#n#"
    return {**open_chat_text(chat_message(title, story, n), "screenplay.fountain"), "title": title}


def open_chat_text(message: str, file_name: str) -> dict[str, Any]:
    """Start the writer if needed and return the llama.cpp chat address that sends `message` as a new chat's first message
    ({"url", "file", "how": "message"}), or, when it is too long for the address, an empty new chat ("how": "attach": the
    page tells the user to attach exports/<file_name>, which the caller has written)."""
    import urllib.parse
    q = urllib.parse.quote_plus(message)
    ensure_running(PREFIX)
    if len(q) <= LINK_MAX:
        return {"url": f"{base_url()}/lcpp/?q={q}#/", "file": file_name, "how": "message"}
    return {"url": f"{base_url()}/lcpp/?new_chat=true#/", "file": file_name, "how": "attach"}


def status() -> dict[str, Any]:
    """For the Studio page: installed?, running?, which model, and the models it can load."""
    exe = find_executable()
    return {"installed": exe is not None, "path": str(exe) if exe else "", "running_model": loaded_model(),
            "models": model_names(), "url": base_url(), "models_dir": str(models_dir()),
            "image_ready": mode_ready("image"), "music_ready": mode_ready("music")}
