#!/usr/bin/env python3
"""Register the `.pstudio` file extension & Studio icon in Windows Explorer (HKCU, no admin required),
and optionally generate `.pstudio` files for existing projects in `projects/books/`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import layout  # noqa: E402
import project_manager  # noqa: E402


def _pythonw_exe() -> str:
    for rel in (
        ROOT / ".venv" / "Scripts" / "pythonw.exe",
        ROOT / ".venv-dev" / "Scripts" / "pythonw.exe",
        ROOT / "runtime" / "python" / "pythonw.exe",
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv-dev" / "Scripts" / "python.exe",
    ):
        if rel.is_file():
            return str(rel)
    return sys.executable


def generate_existing_pstudio_files() -> list[Path]:
    created: list[Path] = []
    if not layout.PROJECTS.is_dir():
        return created
    for d in sorted(layout.PROJECTS.iterdir()):
        if not d.is_dir() or d.name in layout.RESERVED_PROJECT_SUBDIRS or not layout.SLUG_RE.match(d.name):
            continue
        manifest = project_manager._read_manifest(d, d.name)
        pf = project_manager.write_pstudio_file(d, manifest)
        created.append(pf)
    return created


def register_windows_association() -> None:
    if sys.platform != "win32":
        return
    import ctypes
    import winreg

    ico = ROOT / "studio.ico"
    if not ico.is_file():
        raise FileNotFoundError(f"Missing Studio icon at {ico}")

    prog_id = "PistachiosStudio.Project"
    py = _pythonw_exe()
    launcher = ROOT / "scripts" / "open_pstudio.py"
    cmd = f'"{py}" "{launcher}" "%1"'

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\.pstudio") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, prog_id)
        winreg.SetValueEx(k, "Content Type", 0, winreg.REG_SZ, "application/x-pistachios-studio-project")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Pistachio's Studio Project")

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}\DefaultIcon") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{ico}",0')

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)

    # Notify Windows Explorer to refresh file icons & associations immediately
    SHCNE_ASSOCCHANGED = 0x08000000
    SHCNF_IDLIST = 0x0000
    ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-generate", action="store_true", help="Skip generating .pstudio files for existing projects")
    args = ap.parse_args(argv)

    if sys.platform == "win32":
        register_windows_association()
        print("Registered .pstudio file association and Studio icon in HKCU\\Software\\Classes.")

    if not args.no_generate:
        files = generate_existing_pstudio_files()
        print(f"Generated/updated {len(files)} .pstudio file(s) in {layout.PROJECTS}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
