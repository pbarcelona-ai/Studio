"""Managed single-click lifecycle for the local ComfyUI server (auto-start with Studio, clean shutdown on exit)."""
from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import re
import signal
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

log = logging.getLogger("studio.comfyui")
_LOCK = threading.Lock()
_RESTART_LOCK = threading.Lock()
_MANAGED_PROC: subprocess.Popen[Any] | None = None
_MANAGED_LOG_HANDLE: Any = None
_ATEXIT_REGISTERED = False


def _default_base_url() -> str:
    return (
        os.environ.get("COMFYUI_URL")
        or os.environ.get("COMFY_BASE_URL")
        or "http://127.0.0.1:8188"
    ).rstrip("/")


def is_comfyui_reachable(base_url: str | None = None, *, timeout: float = 0.8) -> bool:
    """Return True if ComfyUI's `/system_stats` endpoint responds with HTTP 2xx."""
    url = (base_url or _default_base_url()).rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/system_stats", timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def lost_the_card(base_url: str | None = None, *, timeout: float = 3.0) -> bool:
    """True when ComfyUI runs but answers with an internal error: after a graphics driver reset it cannot use the card
    any more and never recovers by itself. (Still starting, or not there: the connection is refused instead.)"""
    url = (base_url or _default_base_url()).rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/system_stats", timeout=timeout):
            return False
    except urllib.error.HTTPError as e:
        return e.code >= 500
    except Exception:
        return False


def _python_processes() -> list[tuple[int, str]]:
    """(process id, command line) of the Python programs running now."""
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"name like 'python%'\" | "
               "ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"]
        flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    else:
        cmd, flags = ["ps", "-eo", "pid=,args="], 0
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                             creationflags=flags, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = (ln.strip().partition(" ") for ln in out.splitlines())
    return [(int(pid), args) for pid, _, args in rows if pid.isdigit() and args]


def _stop_left_over(main_py: Path, port: int) -> bool:
    """Stop Studio's own ComfyUI left from an earlier Studio on this port. Another ComfyUI is never touched."""
    want = str(main_py).replace("\\", "/").lower()
    ours = [pid for pid, args in _python_processes()
            if want in args.replace("\\", "/").lower() and re.search(rf"--port\s+{port}\b", args)]
    for pid in ours:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)                  # on Windows this ends it at once
    if ours:
        time.sleep(1.0)
    return bool(ours)


def _resolve_comfyui_python(root: Path) -> Path | None:
    """Choose the best Python interpreter for ComfyUI (preferring Studio's active `.venv` Python)."""
    candidates: list[Path] = []
    if sys.executable:
        candidates.append(Path(sys.executable))
    if os.name == "nt":
        candidates.extend([
            root / ".venv" / "Scripts" / "python.exe",
            root / ".local_ai" / "ComfyUI" / ".venv" / "Scripts" / "python.exe",
        ])
    else:
        candidates.extend([
            root / ".venv" / "bin" / "python",
            root / ".venv" / "bin" / "python3",
            root / ".local_ai" / "ComfyUI" / ".venv" / "bin" / "python",
        ])
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _build_comfyui_env(root: Path) -> dict[str, str]:
    """Build environment variables combining ComfyUI's pre-installed site-packages with Studio's `.venv` (`gguf`)."""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    paths: list[str] = []
    if os.name == "nt":
        comfy_sp = root / ".local_ai" / "ComfyUI" / ".venv" / "Lib" / "site-packages"
        studio_sp = root / ".venv" / "Lib" / "site-packages"
        for p in (comfy_sp, studio_sp):
            if p.is_dir():
                paths.append(str(p))
    else:
        for base in (root / ".local_ai" / "ComfyUI" / ".venv" / "lib", root / ".venv" / "lib"):
            if base.is_dir():
                for sp in sorted(base.glob("python*/site-packages")):
                    if sp.is_dir():
                        paths.append(str(sp))
    existing = env.get("PYTHONPATH", "").strip()
    if existing:
        paths.append(existing)
    if paths:
        env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


# Where ComfyUI finds the models Studio downloads (Neon/models/...). Written at every start, from the model packs' own
# folder names, so a new pack's folder is never missed; .local_ai/ is not in git. ComfyUI's own extra_model_paths.yaml
# (if the user has one) still loads too: a folder listed twice is read once.
MODEL_PATHS_FILE = Path(".local_ai") / "ComfyUI" / "studio_model_paths.yaml"
_SD_CLI_KINDS = ("clip", "clip_gguf", "text_encoders", "diffusion_models", "unet", "unet_gguf", "vae")
_BASE_FOLDERS = {                       # ComfyUI folder kind -> Neon/models sub-folder(s)
    "checkpoints": ["checkpoints"], "clip": ["text_encoders"], "clip_gguf": ["text_encoders"],
    "text_encoders": ["text_encoders"], "clip_vision": ["clip_vision"], "configs": ["configs"],
    "controlnet": ["controlnet"], "diffusion_models": ["diffusion_models"], "unet": ["diffusion_models"],
    "unet_gguf": ["diffusion_models"], "embeddings": ["embeddings"], "loras": ["loras"],
    "upscale_models": ["upscale_models"], "latent_upscale_models": ["latent_upscale_models"], "vae": ["vae"],
}
_SAFE_DIR = re.compile(r"^[a-z0-9_]{1,64}$")


def model_folders(root: Path) -> dict[str, list[str]]:
    """ComfyUI folder kind -> Neon/models sub-folders: the usual ones, models/sd_cli for the GGUF picture models,
    and every folder a model pack downloads into (packs/*.json "models"[].dir)."""
    folders = {k: list(v) for k, v in _BASE_FOLDERS.items()}
    for kind in _SD_CLI_KINDS:
        folders[kind].append("sd_cli")
    for pack in sorted((root / "packs").glob("*.json")):
        try:
            data = json.loads(pack.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for m in (data.get("models") or []) if isinstance(data, dict) else []:
            d = str((m or {}).get("dir") or "") if isinstance(m, dict) else ""
            if _SAFE_DIR.match(d) and d not in folders:       # only plain folder names reach the file
                folders[d] = [d]
    return folders


def write_model_paths(root: Path | None = None) -> Path | None:
    """Write MODEL_PATHS_FILE for `--extra-model-paths-config`; None when it cannot be written."""
    proj_root = root or ROOT
    out = proj_root / MODEL_PATHS_FILE
    lines = ["# Written by Studio each time it starts ComfyUI (comfyui_lifecycle.write_model_paths): edits are replaced.",
             "studio_models:", f"    base_path: {(proj_root / 'models').as_posix()}/", "    is_default: true"]
    for kind, dirs in model_folders(proj_root).items():
        lines.append(f"    {kind}: |")
        lines.extend(f"        {d}/" for d in dirs)
    text = "\n".join(lines) + "\n"
    try:
        if not (out.is_file() and out.read_text(encoding="utf-8") == text):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
    except OSError:
        return None
    return out


def _parse_host_port(base_url: str) -> tuple[str, int]:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8188
    return host, port


def _is_local_host(host: str) -> bool:
    return host.lower() in ("127.0.0.1", "localhost", "::1")


def stop_managed_comfyui(*, timeout: float = 5.0) -> bool:
    """Stop the ComfyUI process if this Studio instance spawned it. Never kills an externally started server."""
    global _MANAGED_PROC, _MANAGED_LOG_HANDLE
    with _LOCK:
        proc = _MANAGED_PROC
        log_fh = _MANAGED_LOG_HANDLE
        _MANAGED_PROC = None
        _MANAGED_LOG_HANDLE = None

    stopped = False
    if proc is not None and proc.poll() is None:
        with contextlib.suppress(Exception):
            proc.terminate()
        with contextlib.suppress(Exception):
            try:
                proc.wait(timeout=timeout)
                stopped = True
            except subprocess.TimeoutExpired:
                with contextlib.suppress(Exception):
                    proc.kill()
                    proc.wait(timeout=2.0)
                stopped = True
    if log_fh is not None:
        with contextlib.suppress(Exception):
            log_fh.close()
    return stopped


def ensure_comfyui_started(
    *,
    root: Path | None = None,
    base_url: str | None = None,
    wait_ready_s: float = 0.0,
) -> dict[str, Any]:
    """Ensure the local ComfyUI server is running; spawn it silently in the background if installed and offline."""
    global _MANAGED_PROC, _MANAGED_LOG_HANDLE, _ATEXIT_REGISTERED

    url = (base_url or _default_base_url()).rstrip("/")
    if os.environ.get("STUDIO_AUTOSTART_COMFYUI", "1").strip().lower() in ("0", "false", "no", "off"):
        return {"status": "disabled", "url": url, "ready": is_comfyui_reachable(url)}

    if is_comfyui_reachable(url):
        return {"status": "already_running", "url": url, "ready": True}

    host, port = _parse_host_port(url)
    if not _is_local_host(host):
        return {"status": "remote_unreachable", "url": url, "ready": False}

    proj_root = root or ROOT
    comfy_dir = proj_root / ".local_ai" / "ComfyUI"
    main_py = comfy_dir / "main.py"
    if not main_py.is_file():
        return {"status": "not_installed", "url": url, "ready": False}

    py = _resolve_comfyui_python(proj_root)
    if py is None:
        return {"status": "no_python", "url": url, "ready": False}

    log_path = comfy_dir / "comfyui_autostart.log"

    with _RESTART_LOCK:                                   # a second caller finds it starting, and waits for it below
        if lost_the_card(url):
            log.warning("ComfyUI lost the graphics card (the driver was reset): starting it again")
            stop_managed_comfyui()
            if lost_the_card(url) and not _stop_left_over(main_py, port):
                return {"status": "lost_the_card", "url": url, "ready": False}

    with _LOCK:
        if _MANAGED_PROC is not None and _MANAGED_PROC.poll() is None:
            status = "starting"
            pid = _MANAGED_PROC.pid
        else:
            if _MANAGED_LOG_HANDLE is not None:
                with contextlib.suppress(Exception):
                    _MANAGED_LOG_HANDLE.close()
                _MANAGED_LOG_HANDLE = None
            env = _build_comfyui_env(proj_root)
            cmd = [str(py), "-X", "utf8", str(main_py), "--listen", host, "--port", str(port)]
            paths_cfg = write_model_paths(proj_root)
            if paths_cfg is not None:
                cmd += ["--extra-model-paths-config", str(paths_cfg)]
            popen_kwargs: dict[str, Any] = {
                "cwd": str(comfy_dir),
                "env": env,
                "stdin": subprocess.DEVNULL,
            }
            if os.name == "nt":
                create_no_window = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
                create_new_group = int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200))
                popen_kwargs["creationflags"] = create_no_window | create_new_group
            else:
                popen_kwargs["start_new_session"] = True

            try:
                log_fh = log_path.open("w", encoding="utf-8", errors="replace")
            except OSError:
                log_fh = None
            if log_fh is not None:
                popen_kwargs["stdout"] = log_fh
                popen_kwargs["stderr"] = subprocess.STDOUT
            else:
                popen_kwargs["stdout"] = subprocess.DEVNULL
                popen_kwargs["stderr"] = subprocess.DEVNULL

            try:
                proc = subprocess.Popen(cmd, **popen_kwargs)
            except OSError as exc:
                if log_fh is not None:
                    with contextlib.suppress(Exception):
                        log_fh.close()
                return {"status": "spawn_failed", "url": url, "ready": False, "error": str(exc)}

            _MANAGED_PROC = proc
            _MANAGED_LOG_HANDLE = log_fh
            pid = proc.pid
            status = "started"
            if not _ATEXIT_REGISTERED:
                atexit.register(stop_managed_comfyui)
                _ATEXIT_REGISTERED = True

    ready = False
    if wait_ready_s > 0.0:
        deadline = time.monotonic() + float(wait_ready_s)
        while time.monotonic() < deadline:
            if is_comfyui_reachable(url, timeout=1.0):
                ready = True
                break
            with _LOCK:
                cur = _MANAGED_PROC
            if cur is not None and cur.poll() is not None:
                return {
                    "status": "exited_early",
                    "url": url,
                    "ready": False,
                    "returncode": cur.returncode,
                    "log_path": str(log_path),
                }
            time.sleep(0.5)

    return {
        "status": status,
        "url": url,
        "pid": pid,
        "ready": ready,
        "log_path": str(log_path),
    }


if __name__ == "__main__":         # run_comfyui.bat: write the folder list and print its path
    if sys.argv[1:] == ["--write-model-paths"]:
        written = write_model_paths()
        print(written or "")
