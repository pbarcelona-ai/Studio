"""API routes for the Studio Menu Bar: Named Projects (New/Open/Save/Save As), Undo/Redo, Manual, About, and Exit."""
from __future__ import annotations

import project_manager

from .api import Request, route
from .common import PlanError


@route("GET", "/api/studio/projects")
def _list_projects(r: Request):
    return {"status": "ok", **project_manager.list_projects()}


@route("POST", "/api/studio/project/new")
def _new_project(r: Request):
    try:
        res = project_manager.new_project(
            str(r.body.get("name") or ""),
            book_source=str(r.body.get("book_source") or ""),
            story_text=str(r.body.get("story_text") or ""),
            story_format=str(r.body.get("story_format") or "Short Film"),
            story_genre=str(r.body.get("story_genre") or "Drama"),
            story_tone=str(r.body.get("story_tone") or "Cinematic & Grounded"),
        )
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/studio/project/open")
def _open_project(r: Request):
    try:
        res = project_manager.open_project(str(r.body.get("slug") or r.body.get("project") or ""))
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/studio/file/open")
def _open_any_file(r: Request):
    try:
        res = project_manager.open_any_file(
            str(r.body.get("filename") or ""),
            str(r.body.get("content_b64") or ""),
        )
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


def _run_tk_dialog(code: str, *args: str) -> tuple[bool, str]:
    """Run a small tkinter file dialog in a subprocess (main-thread safe). Returns (ok, chosen_path)."""
    import subprocess
    import sys

    try:
        proc = subprocess.run(
            [sys.executable, "-c", code, *args],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except Exception:
        return False, ""
    if proc.returncode != 0:
        return False, ""
    return True, proc.stdout.strip()


@route("POST", "/api/studio/file/browse")
def _browse_and_open_file(r: Request):
    """Open a native file picker defaulting to the `books/` directory, then open/create the project."""
    project_manager.BOOKS_LIB.mkdir(parents=True, exist_ok=True)
    picker_code = (
        "import sys, tkinter as tk, tkinter.filedialog as fd; "
        "root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True); "
        "p = fd.askopenfilename("
        "initialdir=sys.argv[1], "
        "title=\"Open Studio File\", "
        "filetypes=["
        "(\"Studio Files\", \"*.pstudio *.pdf *.epub *.docx *.odt *.rtf *.txt *.md *.html *.htm *.fountain *.fdx *.trelby\"), "
        "(\"Studio Project (*.pstudio)\", \"*.pstudio\"), "
        "(\"Scripts (*.fdx;*.fountain;*.trelby)\", \"*.fdx *.fountain *.trelby\"), "
        "(\"Books & Documents\", \"*.pdf *.epub *.docx *.odt *.rtf *.txt *.md *.html *.htm\"), "
        "(\"All Files\", \"*.*\")"
        "]); "
        "root.destroy(); "
        "print(p or '', end='')"
    )
    ok, chosen = _run_tk_dialog(picker_code, str(project_manager.BOOKS_LIB))
    if not ok:
        return {"status": "ok", "fallback": True}
    if not chosen:
        return {"status": "ok", "cancelled": True}
    try:
        res = project_manager.open_local_file(chosen)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", "cancelled": False, **res}


@route("POST", "/api/studio/project/browse_open")
def _browse_open_project(r: Request):
    """Open a native `.pstudio` file picker defaulting to the `projects/` directory."""
    import layout

    layout.PROJECTS.mkdir(parents=True, exist_ok=True)
    picker_code = (
        "import sys, tkinter as tk, tkinter.filedialog as fd; "
        "root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True); "
        "p = fd.askopenfilename("
        "initialdir=sys.argv[1], "
        "title=\"Open Studio Project\", "
        "filetypes=[(\"Pistachio's Studio Project (*.pstudio)\", \"*.pstudio\"), (\"All Files\", \"*.*\")]"
        "); "
        "root.destroy(); "
        "print(p or '', end='')"
    )
    ok, chosen = _run_tk_dialog(picker_code, str(layout.PROJECTS))
    if not ok:
        return {"status": "ok", "fallback": True}
    if not chosen:
        return {"status": "ok", "cancelled": True}
    try:
        res = project_manager.open_local_file(chosen)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", "cancelled": False, **res}


@route("POST", "/api/studio/project/browse_save_as")
def _browse_save_project_as(r: Request):
    """Open a native Save As dialog defaulting to the `projects/` directory."""
    from pathlib import Path

    import layout

    src = str(r.body.get("source_slug") or r.body.get("project") or "").strip()
    if not src:
        raise PlanError("Open a project first before using Save As.")
    raw_step = r.body.get("last_step")
    last_step = int(raw_step) if raw_step is not None and str(raw_step).isdigit() else None

    layout.PROJECTS.mkdir(parents=True, exist_ok=True)
    picker_code = (
        "import sys, tkinter as tk, tkinter.filedialog as fd; "
        "root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True); "
        "p = fd.asksaveasfilename("
        "initialdir=sys.argv[1], "
        "initialfile=sys.argv[2], "
        "defaultextension='.pstudio', "
        "title=\"Save Project As\", "
        "filetypes=[(\"Pistachio's Studio Project (*.pstudio)\", \"*.pstudio\")]"
        "); "
        "root.destroy(); "
        "print(p or '', end='')"
    )
    ok, chosen = _run_tk_dialog(picker_code, str(layout.PROJECTS), f"{src}_copy.pstudio")
    if not ok:
        return {"status": "ok", "fallback": True}
    if not chosen:
        return {"status": "ok", "cancelled": True}
    new_name = Path(chosen).stem.replace("_", " ").strip() or Path(chosen).stem
    try:
        res = project_manager.save_project_as(src, new_name, last_step=last_step)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", "cancelled": False, **res}


@route("POST", "/api/studio/project/save")
def _save_project(r: Request):
    slug = str(r.body.get("slug") or r.body.get("project") or "")
    label = str(r.body.get("label") or "Manual Save")
    raw_step = r.body.get("last_step")
    last_step = int(raw_step) if raw_step is not None and str(raw_step).isdigit() else None
    book_source = str(r.body.get("book_source") or "").strip() or None
    try:
        res = project_manager.save_project(slug, label=label, last_step=last_step, book_source=book_source)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/studio/project/save_as")
def _save_project_as(r: Request):
    src = str(r.body.get("source_slug") or r.body.get("project") or "")
    new_name = str(r.body.get("new_name") or r.body.get("name") or "")
    raw_step = r.body.get("last_step")
    last_step = int(raw_step) if raw_step is not None and str(raw_step).isdigit() else None
    try:
        res = project_manager.save_project_as(src, new_name, last_step=last_step)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/studio/project/undo")
def _undo_project(r: Request):
    slug = str(r.body.get("slug") or r.body.get("project") or "")
    try:
        res = project_manager.undo_project(slug)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/studio/project/redo")
def _redo_project(r: Request):
    slug = str(r.body.get("slug") or r.body.get("project") or "")
    try:
        res = project_manager.redo_project(slug)
    except project_manager.ProjectError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("GET", "/api/studio/manual")
def _manual(r: Request):
    return {
        "status": "ok",
        "markdown": project_manager.load_manual_markdown(),
        "about": project_manager.about_info(),
    }


@route("GET", "/api/studio/about")
def _about(r: Request):
    from . import model_licences
    return {"status": "ok", **project_manager.about_info(), "model_licences": model_licences.listing()}


@route("POST", "/api/studio/shutdown")
def _shutdown(r: Request):
    """Cleanly stop running jobs, managed ComfyUI, and the local Studio HTTP server (File → Exit)."""
    from . import server

    stop_jobs = bool(r.body.get("stop_jobs", True))
    scheduled = server.request_shutdown(stop_jobs=stop_jobs)
    return {
        "status": "ok",
        "shutting_down": True,
        "server_scheduled": scheduled,
        "message": "Pistachio's Studio is shutting down cleanly. You may safely close this browser tab.",
    }
