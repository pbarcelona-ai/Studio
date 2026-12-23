"""Managed lifecycle for the local Ollama server (auto-start with Studio, clean shutdown on exit)."""
from __future__ import annotations

import atexit
import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

from .gpu_lease import resolve_ollama_url

ROOT = Path(__file__).resolve().parents[2]

_LOCK = threading.Lock()
_MANAGED_PROC: subprocess.Popen[Any] | None = None
_MANAGED_LOG_HANDLE: Any = None
_ATEXIT_REGISTERED = False


def is_ollama_reachable(base_url: str | None = None, *, timeout: float = 0.8) -> bool:
    """Return True if Ollama's `/api/tags` endpoint responds with HTTP 2xx."""
    url = resolve_ollama_url(base_url).rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _resolve_ollama_binary() -> Path | None:
    """Locate the local `ollama` CLI executable if installed."""
    which_hit = shutil.which("ollama")
    if which_hit and Path(which_hit).is_file():
        return Path(which_hit)
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("ProgramFiles", "")
        for cand in (
            Path(local_app) / "Programs" / "Ollama" / "ollama.exe" if local_app else None,
            Path(prog_files) / "Ollama" / "ollama.exe" if prog_files else None,
        ):
            if cand is not None and cand.is_file():
                return cand
    else:
        for cand in (Path("/usr/local/bin/ollama"), Path("/opt/homebrew/bin/ollama")):
            if cand.is_file():
                return cand
    return None


def _parse_host_port(base_url: str) -> tuple[str, int]:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 11434
    return host, port


def _is_local_host(host: str) -> bool:
    return host.lower() in ("127.0.0.1", "localhost", "::1")


def stop_managed_ollama(*, timeout: float = 5.0) -> bool:
    """Stop the Ollama server process if this Studio session started it."""
    global _MANAGED_PROC, _MANAGED_LOG_HANDLE
    with _LOCK:
        proc = _MANAGED_PROC
        log_fh = _MANAGED_LOG_HANDLE
        _MANAGED_PROC = None
        _MANAGED_LOG_HANDLE = None
    if proc is None:
        return False
    stopped = False
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2.0)
        stopped = True
    except Exception:
        stopped = False
    finally:
        if log_fh is not None:
            with contextlib.suppress(Exception):
                log_fh.close()
    return stopped


def ensure_ollama_started(
    *,
    root: Path | None = None,
    base_url: str | None = None,
    wait_ready_s: float = 0.0,
) -> dict[str, Any]:
    """Ensure local Ollama is running (`ollama serve`) without stealing an existing instance. STUDIO_OLLAMA_AUTOSTART=0
    never starts one (the tests: their "nothing listens here" address became a live Ollama, started there by a route,
    and every later test that counted on no Ollama saw its models)."""
    global _MANAGED_PROC, _MANAGED_LOG_HANDLE, _ATEXIT_REGISTERED
    repo_root = (root or ROOT).resolve()
    url = resolve_ollama_url(base_url).rstrip("/")

    if is_ollama_reachable(url):
        return {"status": "already_running", "url": url}
    if os.environ.get("STUDIO_OLLAMA_AUTOSTART") == "0":
        return {"status": "autostart_off", "url": url}

    host, port = _parse_host_port(url)
    if not _is_local_host(host):
        return {"status": "unreachable_remote", "url": url}

    exe = _resolve_ollama_binary()
    if exe is None:
        return {"status": "not_installed", "url": url}

    log_dir = repo_root / ".local_ai" if (repo_root / ".local_ai").is_dir() else repo_root
    log_path = log_dir / "ollama_autostart.log"

    with _LOCK:
        if is_ollama_reachable(url):
            return {"status": "already_running", "url": url}
        if _MANAGED_PROC is None or _MANAGED_PROC.poll() is not None:
            env = os.environ.copy()
            env.setdefault("OLLAMA_HOST", f"{host}:{port}")
            log_fh = log_path.open("a", encoding="utf-8", errors="replace")
            kwargs: dict[str, Any] = {
                "cwd": str(repo_root),
                "env": env,
                "stdout": log_fh,
                "stderr": subprocess.STDOUT,
                "stdin": subprocess.DEVNULL,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            else:
                kwargs["start_new_session"] = True
            _MANAGED_PROC = subprocess.Popen([str(exe), "serve"], **kwargs)
            _MANAGED_LOG_HANDLE = log_fh
            if not _ATEXIT_REGISTERED:
                atexit.register(stop_managed_ollama)
                _ATEXIT_REGISTERED = True
        pid = _MANAGED_PROC.pid if _MANAGED_PROC is not None else None

    if wait_ready_s > 0.0:
        deadline = time.monotonic() + wait_ready_s
        while time.monotonic() < deadline:
            if is_ollama_reachable(url):
                return {"status": "started", "url": url, "pid": pid, "log_path": str(log_path)}
            with _LOCK:
                proc_dead = _MANAGED_PROC is not None and _MANAGED_PROC.poll() is not None
            if proc_dead:
                return {"status": "failed", "url": url, "pid": pid, "log_path": str(log_path)}
            time.sleep(0.25)

    return {"status": "started", "url": url, "pid": pid, "log_path": str(log_path)}
