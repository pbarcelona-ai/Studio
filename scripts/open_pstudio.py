#!/usr/bin/env python3
"""Launcher for `.pstudio` project files (e.g. double-clicking a `.pstudio` file in Windows Explorer).

Reads the minimal `.pstudio` manifest to find the project slug, then:
- If Pistachio's Studio is already running on localhost, opens the browser directly to `?t=<token>&project=<slug>`.
- Otherwise starts `scripts/studio.py --project <slug>` in a console window so the server boots and opens that project.
"""
from __future__ import annotations

import os
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import project_manager  # noqa: E402
from studio_app.session import SESSION  # noqa: E402


def _running_session_url(slug: str) -> str | None:
    SESSION.load()
    if not SESSION.port or not SESSION.token:
        return None
    probe = f"http://127.0.0.1:{SESSION.port}/api/studio/projects?t={urllib.parse.quote(SESSION.token)}"
    try:
        with urllib.request.urlopen(probe, timeout=1.0) as resp:
            if resp.status == 200:
                return f"http://127.0.0.1:{SESSION.port}/?t={urllib.parse.quote(SESSION.token)}&project={urllib.parse.quote(slug)}"
    except Exception:
        return None
    return None


def _python_exe() -> str:
    for rel in (
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv-dev" / "Scripts" / "python.exe",
        ROOT / "runtime" / "python" / "python.exe",
    ):
        if rel.is_file():
            return str(rel)
    return sys.executable


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if not args:
        print("Usage: open_pstudio.py <path-to-file.pstudio>", file=sys.stderr)
        return 2

    info = project_manager.read_pstudio_file(args[0])
    slug = info["slug"]

    running_url = _running_session_url(slug)
    if running_url:
        webbrowser.open(running_url)
        return 0

    py = _python_exe()
    cmd = [py, "-X", "utf8", str(ROOT / "scripts" / "studio.py"), "--project", slug]
    env = {**os.environ, "PYTHONUTF8": "1", "STUDIO_PAUSE_ON_ERROR": "1"}
    if sys.platform == "win32":
        subprocess.Popen(cmd, cwd=str(ROOT), env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen(cmd, cwd=str(ROOT), env=env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
