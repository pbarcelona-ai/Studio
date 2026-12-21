"""File > Data Folders: the user chooses where Studio keeps projects and books (studio_paths.py keeps the choice).

GET  /api/data_folders           the folders in use, the saved choice, whether one was made, a suggestion, a move waiting
POST /api/data_folders           {projects, books}: save the choice; Studio uses the folders at once (nothing is moved)
POST /api/data_folders/browse    {start}: the computer's own folder chooser (the page cannot read a folder's full path)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import studio_paths

from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("data_folders")


def state() -> dict:
    d = studio_paths._read()
    in_use = {"projects": str(studio_paths.PROJECTS), "books": str(studio_paths.BOOKS)}
    saved = {"projects": str(d.get("projects") or ""), "books": str(d.get("books") or "")}
    chosen = studio_paths.chosen()
    return {"in_use": in_use, "saved": saved, "chosen": chosen, "suggested": studio_paths.suggested(),
            # opened by itself only at the first use of Studio: once shown, never again (the File menu still opens it)
            "ask": not chosen and not studio_paths.asked() and os.environ.get("STUDIO_ASK_FOLDERS", "1") != "0",
            "settings_file": str(studio_paths.settings_file()), "install": str(studio_paths.ROOT),
            }


# The chooser opens over the browser: a hidden owner window opened behind it (2026-12-20, "Browse does not work"). The owner
# is a 1-pixel always-on-top window that takes the focus, and the chooser is opened on it, so it is on top too.
_PICK = r"""
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk()
r.title(sys.argv[2])
r.geometry("1x1+200+200")
r.attributes("-topmost", True)
r.attributes("-alpha", 0.0)
r.deiconify(); r.lift(); r.update()
try:
    import ctypes
    hwnd = int(r.wm_frame(), 16)
    ctypes.windll.user32.AllowSetForegroundWindow(-1)
    ctypes.windll.user32.SetForegroundWindow(hwnd)
except Exception:
    pass
r.focus_force(); r.update()
p = filedialog.askdirectory(parent=r, initialdir=sys.argv[1] or None, title=sys.argv[2], mustexist=False)
r.destroy()
print(p or "")
"""


def browse(start: str, title: str) -> str:
    """The folder the user picks in the system's chooser ("" when cancelled). Runs in its own process: tkinter wants the
    main thread, and the server's request threads are not."""
    start_dir = start if start and Path(start).expanduser().exists() else str(Path(start).expanduser().parent) if start else ""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)          # ASFW_ANY: the chooser may come to the front
        except Exception:  # noqa: BLE001
            pass
    try:
        r = subprocess.run([sys.executable, "-c", _PICK, start_dir, title[:80] or "Choose a folder"], capture_output=True,
                           text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PlanError(f"the folder chooser did not open: {e}; type the folder instead") from e
    if r.returncode != 0:
        log.debug("folder chooser: %s", r.stderr[-300:])
        raise PlanError("the folder chooser is not available here (tkinter): type the folder instead")
    return str(Path(r.stdout.strip())) if r.stdout.strip() else ""


@route("GET", "/api/data_folders")
def _get(_r: Request):
    return state()


@route("POST", "/api/data_folders")
def _save(r: Request):
    projects, books = str(r.body.get("projects") or "").strip(), str(r.body.get("books") or "").strip()
    bad = studio_paths.check_choice(projects, books)
    if bad:
        raise PlanError("; ".join(bad))
    f = studio_paths.save_choice(projects, books)
    studio_paths.use_now(projects, books)
    try:
        import project_manager
        project_manager.ensure_all_pstudio()
    except Exception as e:  # noqa: BLE001
        log.warning("project files (.pstudio) not checked: %s", e)
    log.info("projects folder %s, books folder %s (saved in %s)", studio_paths.PROJECTS, studio_paths.BOOKS, f)
    return state()


@route("POST", "/api/data_folders/asked")
def _asked(_r: Request):
    studio_paths.mark_asked()
    return {"ok": True}


@route("POST", "/api/data_folders/browse")
def _browse(r: Request):
    return {"path": browse(str(r.body.get("start") or ""), str(r.body.get("title") or ""))}
