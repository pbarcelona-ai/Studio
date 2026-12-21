"""Where Studio keeps the user's work: the books folder (the source books, scripts and PDFs) and the projects folder (every
project Studio makes). The user chooses both (File > Data folders, or the first run); nothing in Studio names them.

The choice is kept in the user's own settings file, outside the install folder, so a reinstall or a second copy of Studio
finds the same work:  Windows %APPDATA%/Studio/paths.json, else ~/.config/studio/paths.json  ({"projects": ..., "books": ...}).
STUDIO_PROJECTS_DIR / STUDIO_BOOKS_DIR override it for one run; STUDIO_PATHS_FILE points at another settings file (tests).
Until a choice is made, the folders are <install>/projects and <install>/books, where they always were.

Paths stored in projects and sent to the page stay logical: "projects/<...>" and "books/<...>" (to_rel / from_rel), so
they keep working when the folders are moved or chosen again.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # the install folder


def settings_file() -> Path:
    if os.environ.get("STUDIO_PATHS_FILE"):
        return Path(os.environ["STUDIO_PATHS_FILE"])
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "Studio" / "paths.json"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "studio" / "paths.json"


def _read() -> dict:
    try:
        d = json.loads(settings_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _pick(key: str, env: str) -> Path:
    raw = os.environ.get(env) or str(_read().get(key) or "")
    return Path(raw).expanduser() if raw.strip() else ROOT / key


PROJECTS = _pick("projects", "STUDIO_PROJECTS_DIR")
BOOKS = _pick("books", "STUDIO_BOOKS_DIR")


def chosen() -> bool:
    """True once the user has chosen the folders (or an override names them)."""
    d = _read()
    return bool(os.environ.get("STUDIO_PROJECTS_DIR") or d.get("projects")) and bool(os.environ.get("STUDIO_BOOKS_DIR") or d.get("books"))


def suggested() -> dict[str, str]:
    """What the folder chooser offers first: a "Studio" folder beside the install folder (dev/Neon -> dev/Studio/...)."""
    base = ROOT.parent / "Studio"
    if base.resolve() == ROOT.resolve():                       # installed in a folder already called Studio
        base = ROOT.parent / "Studio data"
    return {"projects": str(base / "projects"), "books": str(base / "books")}


def bases(root: Path | str | None = None) -> tuple[Path, Path, Path]:
    """(install folder, projects, books). root: another install folder (a script's own ROOT, a test's): its own
    projects/ and books/, as before a choice was made."""
    if root is None or Path(root).resolve() == ROOT.resolve():
        return ROOT, Path(PROJECTS), Path(BOOKS)
    return Path(root), Path(root) / "projects", Path(root) / "books"


def projects_dir(root: Path | str | None = None) -> Path:
    return bases(root)[1]


def to_rel(p: Path | str, root: Path | str | None = None) -> str:
    """A path as stored and shown: "projects/<...>", "books/<...>", else relative to the install folder, else absolute."""
    inst, projects, books = bases(root)
    p = Path(p)
    rp = p.resolve() if p.is_absolute() else (inst / p).resolve()
    for name, base in (("projects", projects), ("books", books)):
        b = Path(base).resolve()
        if rp == b or b in rp.parents:
            rest = rp.relative_to(b).as_posix()
            return name if rest == "." else f"{name}/{rest}"
    try:
        return rp.relative_to(inst.resolve()).as_posix()
    except ValueError:
        return rp.as_posix()


def from_rel(rel: str | Path, root: Path | str | None = None) -> Path:
    """The real path of a stored one: "projects/..." in the projects folder, "books/..." in the books folder."""
    inst, projects, books = bases(root)
    s = str(rel).replace("\\", "/")
    if Path(s).is_absolute():
        return Path(s)
    s = s.lstrip("/")
    for name, base in (("projects", projects), ("books", books)):
        if s == name or s.startswith(name + "/"):
            return base / s[len(name) + 1:] if s != name else base
    return inst / s


def check_choice(projects: str, books: str) -> list[str]:
    """What is wrong with a choice (empty when it can be used)."""
    problems = []
    for label, raw in (("Projects", projects), ("Books", books)):
        p = Path(str(raw or "").strip()).expanduser()
        if not str(raw or "").strip() or not p.is_absolute():
            problems.append(f"{label}: give a full folder path (e.g. {suggested()[label.lower()]})")
            continue
        r = p.resolve()
        if r == ROOT.resolve() or ROOT.resolve() in r.parents:
            problems.append(f"{label}: choose a folder outside the Studio install folder ({ROOT})")
        if p.exists() and not p.is_dir():
            problems.append(f"{label}: {p} is a file")
    if not problems:
        pr, br = Path(projects).expanduser().resolve(), Path(books).expanduser().resolve()
        if pr == br:
            problems.append("Projects and Books need two different folders")
        elif pr in br.parents or br in pr.parents:
            problems.append("one folder cannot be inside the other (projects/books already holds the book projects)")
    return problems


def mark_asked() -> None:
    """The first-use question was shown: Studio does not open it by itself again (File > Data Folders still can)."""
    f = settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    d = _read()
    if not d.get("asked"):
        d["asked"] = True
        f.write_text(json.dumps(d, indent=1), encoding="utf-8")


def asked() -> bool:
    return bool(_read().get("asked"))


def save_choice(projects: str, books: str) -> Path:
    """Keep the choice in the settings file (the folders are made). use_now switches the running Studio to it."""
    bad = check_choice(projects, books)
    if bad:
        raise ValueError("; ".join(bad))
    f = settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    d = _read()
    d.update(projects=str(Path(projects).expanduser().resolve()), books=str(Path(books).expanduser().resolve()))
    for p in (d["projects"], d["books"]):
        Path(p).mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return f


def use_now(projects: str | Path, books: str | Path) -> None:
    """Switch the running Studio to the chosen folders (no restart, nothing moved). Every loaded Studio module keeps its own
    copy of the folder paths (PROJECTS, layout.BOOKS = PROJECTS / "books", ...): each one under the old folder is pointed
    at the same place under the new one."""
    import sys
    global PROJECTS, BOOKS
    old = {"projects": Path(PROJECTS), "books": Path(BOOKS)}
    new = {"projects": Path(projects).expanduser().resolve(), "books": Path(books).expanduser().resolve()}
    for key in new:
        os.environ.pop(f"STUDIO_{key.upper()}_DIR", None)            # the choice wins from now on
    scripts = ROOT / "scripts"

    def moved(v: Path) -> Path | None:
        for key in ("projects", "books"):
            o = old[key]
            if v == o:
                return new[key]
            try:
                return new[key] / v.relative_to(o)
            except ValueError:
                continue
        return None

    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f or scripts not in Path(f).resolve().parents:
            continue
        for name, v in list(vars(mod).items()):
            if isinstance(v, Path) and name not in ("ROOT",):
                nv = moved(v)
                if nv is not None:
                    setattr(mod, name, nv)
    PROJECTS, BOOKS = new["projects"], new["books"]
