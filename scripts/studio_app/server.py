"""Start-up: choose a port, make the HTTP server, print the link, run until Ctrl-C."""
import argparse
import sys
import socket
import threading
import time
import urllib.parse
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

import setup_check

from .handler import Handler
from .jobs import JOB
from .kaggle_cleanup import start_auto_cleanup
from .log import get_logger
from .session import SESSION

log = get_logger("server")
_ACTIVE_SERVER: ThreadingHTTPServer | None = None


def request_shutdown(*, stop_jobs: bool = True, delay_s: float = 0.25) -> bool:
    """Schedule clean shutdown of the active Studio HTTP server and managed child processes."""
    srv = _ACTIVE_SERVER

    def _do_shutdown() -> None:
        time.sleep(delay_s)
        if stop_jobs and JOB.running:
            try:
                JOB.stop()
            except Exception as e:
                log.debug("JOB.stop during shutdown: %s", e)
        try:
            from local_runners.comfyui_lifecycle import stop_managed_comfyui

            stop_managed_comfyui()
        except Exception as e:
            log.debug("stop_managed_comfyui during shutdown: %s", e)
        SESSION.remove()
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception as e:
                log.debug("srv.shutdown failed: %s", e)

    if srv is None:
        return False
    threading.Thread(target=_do_shutdown, daemon=True, name="studio-shutdown").start()
    return True


class StudioServer(ThreadingHTTPServer):
    request_queue_size = 128          # the page fetches a dozen files at once; the default backlog of 5 resets connections
    daemon_threads = True             # allow immediate clean exit on Ctrl+C even if browser tabs keep sockets open
    # On Windows SO_REUSEADDR lets a second Studio bind a port the first one is listening on: both then answered on
    # 8765 and requests went to either (2026-12-10). Windows binds exclusively, so the second one moves to 8766.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(preferred_ports, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    """The first port in `preferred_ports` that is free (0 = any free port). Bound to localhost only."""
    for port in preferred_ports:
        try:
            return StudioServer((host, port), Handler)
        except OSError:
            continue
    raise SystemExit("no free port found")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--new-session", action="store_true", help="Force new session (don't reuse existing)")
    ap.add_argument("--project", default="", help="Project slug or .pstudio file path to open on launch")
    a = ap.parse_args(argv)
    setup_check.load_saved_env()                 # keys saved from the Setup window (a variable already in the environment wins)

    if a.new_session:
        SESSION.remove()
        SESSION.reset()

    from . import step_numbers
    try:                                          # once: saved step numbers and step folders in today's numbering
        moved = step_numbers.migrate_all()        # (first, so the files below go into the renumbered folders)
        for proj, what in moved.items():
            print(f"{proj}: step numbers moved to the new numbering ({len(what)} change(s))", flush=True)
    except Exception as e:                       # noqa: BLE001 - never stop Studio from starting
        log.warning("step numbers: migration skipped: %s", e)

    try:                                          # every project has its .pstudio file (Open / Resume list only those)
        import project_manager
        for pf in project_manager.ensure_all_pstudio():
            print(f"project file made: {pf}", flush=True)
    except Exception as e:                       # noqa: BLE001 - never stop Studio from starting
        log.warning("project files (.pstudio) not checked: %s", e)

    try:                                          # each step's files into its own folder, <project>/steps/<NN>_<step>/
        import layout
        import step_layout
        for rep in step_layout.migrate_all(layout.PROJECTS, layout.CHARACTERS):
            print(f"{rep['project']}: moved {rep['files']} file(s) into its step folders", flush=True)
    except Exception as e:                        # never keep the Studio from starting
        log.warning("moving files into the step folders failed: %s", e)

    try:                                          # once: each project keeps its own step model picks
        from . import routes_get
        for proj in routes_get.give_projects_their_step_models():
            print(f"{proj}: now keeps its own step model picks", flush=True)
    except Exception as e:                        # noqa: BLE001 - never stop Studio from starting
        log.warning("step models: could not give the projects their own picks: %s", e)

    global _ACTIVE_SERVER
    ports = ([SESSION.port] if SESSION.port else []) + list(range(a.port, a.port + 20))
    srv = make_server(ports)
    _ACTIVE_SERVER = srv
    SESSION.save(srv.server_port)

    open_slug = ""
    if str(a.project or "").strip():
        raw_proj = str(a.project).strip()
        if raw_proj.lower().endswith(".pstudio") or Path(raw_proj).is_file():
            import project_manager
            open_slug = project_manager.read_pstudio_file(raw_proj)["slug"]
        else:
            open_slug = raw_proj

    url = f"http://127.0.0.1:{srv.server_port}/?t={SESSION.token}"
    if open_slug:
        url += f"&project={urllib.parse.quote(open_slug)}"
    print(f"Pistachio's Studio running. Open: {url}\nCtrl-C to stop.", flush=True)
    log.info("listening on 127.0.0.1:%s", srv.server_port)

    try:                                          # the downloaded models, compared with the last start (the page asks)
        from . import inventory_check
        inventory_check.start()
    except Exception as e:                        # noqa: BLE001 - never stop Studio from starting
        log.warning("model inventory at start not started: %s", e)

    # Single-click auto-start for the local ComfyUI image engine (non-blocking background boot)
    from local_runners.comfyui_lifecycle import ensure_comfyui_started, stop_managed_comfyui
    comfy_state = ensure_comfyui_started(wait_ready_s=0.0)
    if comfy_state.get("status") == "started":
        print(f"Local ComfyUI starting in background ({comfy_state.get('url')})...", flush=True)
        log.info("autostarted ComfyUI pid=%s url=%s log=%s", comfy_state.get("pid"), comfy_state.get("url"), comfy_state.get("log_path"))
    elif comfy_state.get("status") == "already_running":
        log.info("local ComfyUI already running at %s", comfy_state.get("url"))

    # Auto-start local Ollama server if installed and not already running (non-blocking)
    from local_runners.ollama_lifecycle import ensure_ollama_started, stop_managed_ollama
    ollama_state = ensure_ollama_started(wait_ready_s=0.0)
    if ollama_state.get("status") == "started":
        print(f"Local Ollama starting in background ({ollama_state.get('url')})...", flush=True)
        log.info("autostarted Ollama pid=%s url=%s log=%s", ollama_state.get("pid"), ollama_state.get("url"), ollama_state.get("log_path"))
    elif ollama_state.get("status") == "already_running":
        log.info("local Ollama already running at %s", ollama_state.get("url"))

    import studio_index

    def after_jobs():                            # after the last job of a queue: Kaggle clean-up, and the search index sees the new pictures
        start_auto_cleanup()
        studio_index.rebuild_in_background()
    JOB.on_finish = after_jobs
    start_auto_cleanup()
    studio_index.rebuild_in_background()         # derived from the folders; a missing or old index is simply rebuilt
    from .resume import on_startup
    on_startup()                                 # a job from the last session that is still running: follow it
    if not a.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        SESSION.remove()
        srv.server_close()
        if JOB.running:                          # the job keeps going on its own; the next Studio follows it (jobs.py, resume.py)
            print("\nstopped. A job is still running on its own: start the Studio again to follow it, or stop it there.", flush=True)
        else:
            print("\nstopped", flush=True)
    finally:
        if not JOB.running:
            stop_managed_comfyui()
            stop_managed_ollama()


if __name__ == "__main__":
    main()
