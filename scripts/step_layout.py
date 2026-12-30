"""Every step keeps what it makes in its own folder inside the project: <project>/steps/<NN>_<pill name>/ (step_numbers.folder_name).

OWNED lists what belongs to which step (a file or folder, by its old place in the project). The code keeps writing
paths the old way (pd / "screenplay" / "scene-S001.json"); a project folder from layout.project_dir() is a ProjectDir,
whose "/" sends each owned path to its step folder:

    pd / "screenplay"                     -> <project>/steps/08_script/screenplay
    pd / "keyframes_v2.json"              -> <project>/steps/18_keyframes/keyframes_v2.json
    pd / "assets" / "turnarounds"         -> <project>/steps/12_turnaround/turnarounds
    pd / "readin" / "coverage.json"       -> <project>/steps/05_coverage/coverage.json
    pd / "project.json"                   -> <project>/project.json          (not owned by one step: stays)

A project made before this still has the old places until migrate_project() moves them (the Studio does it for every
project when it starts, studio_app/server.py; `python scripts/step_layout.py [project]` does it by hand, and
`--undo` puts it back).
Until then an old place that exists is used as it is ("prefer what exists"), so nothing is ever looked for in an empty
new folder. Links to old places (/file/<project>/keyframes/S001-01.png) are served from the new ones (handler.py), and
migrate_project rewrites the project's JSON files that name a moved path inside the project.
"""
from __future__ import annotations

import fnmatch
import functools
import json
import logging
import os
import re
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger("studio.step_layout")

# (old place, step, new place inside the step folder; "{name}" = the old place's last part)
OWNED: tuple[tuple[str, int, str], ...] = (
    ("source", 1, "{name}"), ("source_text.txt", 1, "{name}"), ("sources.json", 1, "{name}"),
    ("chapters", 4, "{name}"), ("chapters.json", 4, "{name}"),
    ("readin/coverage.json", 5, "{name}"), ("readin/critique.json", 5, "{name}"),
    ("readin/development.json", 6, "{name}"), ("production.json", 6, "{name}"),
    ("readin/beats.json", 7, "{name}"), ("adaptation", 7, "{name}"),
    ("screenplay", 8, "{name}"), ("readin/screenplay.json", 8, "screenplay_draft.json"), ("sizes.json", 8, "{name}"), ("sizes_user.json", 8, "{name}"),
    ("global_params.json", 2, "{name}"),
    ("cast_lock.json", 9, "{name}"), ("project_rules.json", 9, "{name}"),
    ("{project}.json", 9, "{name}"), ("{project}.json.bak", 9, "{name}"),
    ("props_backdrops.json", 10, "{name}"), ("assets/props", 10, "props"),
    ("cast_removed.json", 11, "{name}"), ("character_identity.json", 11, "{name}"), ("character_links.json", 11, "{name}"),
    ("step10_appearance_locks.json", 11, "{name}"), ("wardrobe_states.json", 11, "{name}"),
    ("assets/cast_refs", 11, "pictures"),
    ("assets/turnarounds", 12, "turnarounds"),
    ("sets_custom.json", 13, "{name}"), ("sets_deleted.json", 13, "{name}"), ("sets_state.json", 13, "{name}"),
    ("sets_views.json", 13, "{name}"), ("assets/sets", 13, "sets"),
    ("shots", 14, "{name}"), ("assets/previs", 14, "previs"),
    ("step_models.json", 3, "{name}"), ("hardware.json", 3, "{name}"),
    ("voice_cast.json", 15, "{name}"), ("audio/voice_refs", 15, "voice_refs"),
    ("dialogue_lines.json", 16, "{name}"), ("audio/dialogue", 16, "dialogue"),
    ("sound_design_v2.json", 17, "{name}"), ("audio/score", 17, "score"), ("audio/foley", 17, "foley"),
    ("audio/sfx", 17, "sfx"),
    ("keyframes", 18, "{name}"), ("keyframes_v2.json", 18, "{name}"), ("qa", 18, "{name}"),
    ("videos", 19, "{name}"),
    ("postprod_v2.json", 20, "{name}"), ("lipsync", 20, "{name}"),
    ("edit", 21, "{name}"),
    ("audio/mix", 22, "mix"),
    ("films", 23, "{name}"), ("exports", 23, "{name}"), ("marketing", 23, "{name}"),
)
# places an earlier version of OWNED used inside the step folders -> where they go now (migrate_project moves them)
FORMER: tuple[tuple[str, str], ...] = (
    ("steps/06_scope/adaptation.json", "steps/07_outline/adaptation/adaptation.json"),
    ("steps/07_outline/treatment.md", "steps/07_outline/adaptation/treatment.md"),
)
NO_MOVE_ENV = "STUDIO_NO_STEP_MOVE"     # set (tests do) to keep migrate_all from moving anything
MANIFEST = "steps/_moved.json"          # what migrate_project moved, so --undo can put it back
_PARTS = [(tuple(old.split("/")), step, new) for old, step, new in OWNED]
_PREFIXES = {p[:i] for p, _s, _n in _PARTS for i in range(1, len(p))}   # ("assets",), ("readin",), ("audio",), ...
_lock = threading.RLock()


@functools.lru_cache(maxsize=None)
def step_folder(step: int) -> str:
    """'08_script': the step's folder name, as its pill (studio_app/step_numbers.folder_name)."""
    from studio_app import step_numbers
    return step_numbers.folder_name(step)


def _match(root: Path, parts: tuple[str, ...]):
    """The OWNED entry that parts start with: (n parts matched, step, new place) or None."""
    for pat, step, new in _PARTS:
        if len(parts) >= len(pat) and all(fnmatch.fnmatchcase(parts[i].lower(),
                                                              pat[i].replace("{project}", root.name).lower())
                                          for i in range(len(pat))):
            return len(pat), step, new
    return None


def _has(p: Path) -> bool:
    """p is there with something in it (an empty folder made in advance does not count)."""
    if p.is_dir():
        return any(p.iterdir())
    return p.exists()


def place(root: Path, parts: tuple[str, ...], *, prefer_old: bool = True) -> Path:
    """Where the project's file `parts` (its old place, split) is: in its step folder, or the old place while a project
    that is not moved yet still has it there."""
    root = Path(root)
    m = _match(root, parts)
    if not m:
        return root.joinpath(*parts)
    n, step, new = m
    base_new = root / "steps" / step_folder(step) / new.replace("{name}", parts[n - 1])
    if prefer_old:
        base_old = root.joinpath(*parts[:n])
        if base_old.exists() and not _has(base_new):
            return base_old.joinpath(*parts[n:])
    if root.is_dir() and not base_new.parent.is_dir():   # the step folder, so writing pd / "chapters.json" just works
        try:
            base_new.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return base_new.joinpath(*parts[n:])


def rel_place(root: Path, rel: str) -> str:
    """A path under the project given the old way ('keyframes/S001-01.png') -> where it is now, relative to the project."""
    parts = tuple(p for p in re.split(r"[\\/]+", rel) if p not in ("", "."))
    if not parts or ".." in parts:
        return rel
    return place(root, parts).relative_to(Path(root)).as_posix()


def rel_old(root: Path, rel: str) -> str:
    """The other way round: 'steps/18_keyframes/keyframes/S001-01.png' -> 'keyframes/S001-01.png' (for a project that
    is not moved yet). A path that is not in a step folder comes back unchanged."""
    parts = tuple(p for p in re.split(r"[\\/]+", rel) if p not in ("", "."))
    if len(parts) < 3 or parts[0] != "steps" or ".." in parts:
        return rel
    for pat, step, new in _PARTS:
        last = pat[-1].replace("{project}", Path(root).name)
        if any(c in last for c in "*?["):
            continue
        head = ("steps", step_folder(step)) + tuple(new.replace("{name}", last).split("/"))
        if parts[:len(head)] == head:
            return "/".join(pat[:-1] + (last,) + parts[len(head):])
    return rel


def glob(root: Path, pattern: str) -> list[Path]:
    """root.glob(pattern) for a pattern written the old way ('keyframes/S???-??.png'): its fixed leading folders are
    looked up in the step folders first."""
    parts = [p for p in re.split(r"[\\/]+", pattern) if p]
    fixed: list[str] = []
    while parts and not any(c in parts[0] for c in "*?[") and len(parts) > 1:
        fixed.append(parts.pop(0))
    base = place(Path(root), tuple(fixed)) if fixed else Path(root)
    if not parts:
        return [base] if base.exists() else []
    if not any(c in parts[0] for c in "*?[") and len(parts) == 1:
        p = place(Path(root), tuple(fixed + parts))
        return [p] if p.exists() else []
    return list(base.glob("/".join(parts))) if base.is_dir() else []


_Base = type(Path())


class ProjectDir(_Base):
    """A project's folder (or an unfinished part of an owned path, such as pd / "assets"): "/" and joinpath send owned
    paths to their step folders. Everything derived in other ways (.parent, .resolve(), ...) is a plain Path."""

    def with_segments(self, *pathsegments):
        return _Base(*pathsegments)

    @classmethod
    def of(cls, root: Path, prefix: tuple[str, ...] = ()) -> "ProjectDir":
        root = _Base(root)
        d = cls(place(root, prefix) if prefix else root)
        d._proot, d._pprefix = root, prefix
        return d

    def __truediv__(self, key):
        return self.joinpath(key)

    def joinpath(self, *keys):
        keys = [os.fspath(k) for k in keys]
        root, prefix = getattr(self, "_proot", _Base(self)), getattr(self, "_pprefix", ())
        if not keys or any(Path(k).is_absolute() or Path(k).drive for k in keys):
            return _Base(self, *keys)
        parts = list(prefix)
        for k in keys:
            parts += [p for p in re.split(r"[\\/]+", k) if p not in ("", ".")]
        parts_t = tuple(parts)
        if not parts_t or ".." in parts_t:
            return _Base(self, *keys)
        if parts_t in _PREFIXES:                         # pd / "assets": wait for the next part
            return ProjectDir.of(root, parts_t)
        return place(root, parts_t)

    def __reduce__(self):
        return (_Base, (str(self),))


def project_path(p) -> Path:
    """p (a str or Path of a project folder) as a ProjectDir, so owned paths under it go to their step folders."""
    if isinstance(p, ProjectDir) or p is None:
        return p
    return ProjectDir.of(_Base(p))


# --------------------------------------------------------------------------------------------- moving old projects

def _old_places(root: Path) -> list[tuple[Path, Path]]:
    """(old place, new place) of every owned path the project still has in its old place."""
    out: list[tuple[Path, Path]] = []
    for pat, step, new in _PARTS:
        pat_s = [x.replace("{project}", root.name) for x in pat]
        parent = root.joinpath(*pat_s[:-1])
        if not parent.is_dir():
            continue
        for old in parent.iterdir():
            if fnmatch.fnmatchcase(old.name.lower(), pat_s[-1].lower()) and not _is_owned_child(root, old):
                to = root / "steps" / step_folder(step) / new.replace("{name}", old.name)
                out.append((old, to))
    return out


def _is_owned_child(root: Path, p: Path) -> bool:
    return p.is_relative_to(root / "steps")


def _move(src: Path, dst: Path) -> int:
    """Move a file or folder; into an existing folder file by file (a file already there wins). Returns files moved."""
    if src.is_file():
        if dst.exists():
            return 0
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return 1
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return sum(1 for f in dst.rglob("*") if f.is_file())
    n = 0
    for f in sorted(src.rglob("*")):
        if f.is_file():
            n += _move(f, dst / f.relative_to(src))
    for d in sorted((p for p in src.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    try:
        src.rmdir()
    except OSError:
        pass
    return n


def _rewrite_links(root: Path, moved: list[tuple[str, str]]) -> int:
    """In the project's JSON files, a moved path named inside the project ('.../<project>/keyframes/S001.png',
    '/file/<project>/keyframes/S001.png') is rewritten to its new place. Bare relative names are left: they are found
    through ProjectDir. History snapshots are not changed."""
    if not moved:
        return 0
    sep = r"(?:\\\\|\\|/)"                    # '/', '\' or a JSON-escaped '\\'
    pats = []
    for old, new in sorted(moved, key=lambda m: -len(m[0])):
        body = sep.join(re.escape(x) for x in old.split("/"))
        pats.append((re.compile(r"(?<=" + re.escape(root.name) + r")(" + sep + r")" + body
                                + r"(?=" + sep + r"|\"|$)"), new))
    n = 0
    for f in list(root.rglob("*.json")):
        rel = f.relative_to(root).parts
        if rel and rel[0] == "history" or f.name == "_moved.json":
            continue
        try:
            s = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        t = s
        for rx, new in pats:
            t = rx.sub(lambda m, new=new: m.group(1) + new.replace("/", m.group(1)), t)
        if t != s:
            f.write_text(t, encoding="utf-8")
            n += 1
    return n


def migrate_project(root: Path, *, legacy_characters: Path | None = None) -> dict:
    """Move every owned path of the project from its old place into its step folder. Safe to run again: a file already
    in the step folder is kept, and the old one is left where it is. Returns {"moved": [...], "files": n}."""
    root = _Base(root)
    report = {"project": root.name, "moved": [], "files": 0}
    if not root.is_dir() or not (root / "project.json").is_file() and not any(root.glob("*.json")):
        return report
    with _lock:
        pairs = _old_places(root)
        pairs += [(root / f, root / t) for f, t in FORMER if (root / f).is_file()]
        if legacy_characters is not None and legacy_characters.is_dir():
            pairs.append((legacy_characters, root / "steps" / step_folder(11) / "characters"))
        if not pairs:
            return report
        man_path = root / MANIFEST
        try:
            manifest = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {"moves": []}
        except (OSError, ValueError):
            manifest = {"moves": []}
        moved_rel: list[tuple[str, str]] = []
        for old, new in pairs:
            n = _move(old, new)
            if n or not old.exists():
                old_s = old.as_posix() if not old.is_relative_to(root) else old.relative_to(root).as_posix()
                new_rel = new.relative_to(root).as_posix()
                manifest["moves"].append({"from": old_s, "to": new_rel, "files": n,
                                          "at": datetime.now().isoformat(timespec="seconds")})
                report["moved"].append({"from": old_s, "to": new_rel, "files": n})
                report["files"] += n
                if old.is_relative_to(root):
                    moved_rel.append((old_s, new_rel))
        for d in ("assets", "audio", "readin", "adaptation"):         # folders left empty by the moves
            try:
                (root / d).rmdir()
            except OSError:
                pass
        man_path.parent.mkdir(parents=True, exist_ok=True)
        man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        report["links_rewritten"] = _rewrite_links(root, moved_rel)
    if report["files"]:
        log.info("moved %d file(s) of %s into its step folders", report["files"], root.name)
    return report


def undo_migration(root: Path) -> int:
    """Put back what migrate_project moved (the manifest's moves, newest first). Links stay as rewritten: the old links
    keep working (handler.py) and the new ones are found through ProjectDir. Returns files moved back."""
    root = _Base(root)
    man_path = root / MANIFEST
    if not man_path.is_file():
        return 0
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    n = 0
    for mv in reversed(manifest.get("moves") or []):
        to, frm = str(mv.get("to") or ""), str(mv.get("from") or "")
        if not to or not frm or ".." in Path(to).parts or ".." in Path(frm).parts or Path(to).is_absolute():
            log.warning("skipping a move in %s that leaves the project: %s -> %s", man_path, frm, to)
            continue
        src = root / to
        dst = Path(frm) if Path(frm).is_absolute() else root / frm     # absolute: the old characters/<project> folder
        if src.exists():
            n += _move(src, dst)
    man_path.unlink()
    return n


def all_projects(projects_root: Path) -> list[Path]:
    out = []
    for base in (projects_root, projects_root / "books"):
        if base.is_dir():
            out += [d for d in base.iterdir() if d.is_dir() and d.name not in ("books", "characters", "prompts", "regression")
                    and not d.name.startswith(("_", ".")) and (d / "project.json").is_file()]
    return out


def migrate_all(projects_root: Path, characters_root: Path | None = None) -> list[dict]:
    reports = []
    if os.environ.get(NO_MOVE_ENV):
        return reports
    for d in all_projects(projects_root):
        try:
            legacy = characters_root / d.name if characters_root is not None else None
            r = migrate_project(d, legacy_characters=legacy)
            if r["files"]:
                reports.append(r)
        except Exception as e:                       # one project that cannot move must not stop the Studio
            log.warning("could not move the files of %s into its step folders: %s", d.name, e)
    return reports


if __name__ == "__main__":
    import argparse
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import layout
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project", nargs="?", help="a project name; all projects when left out")
    ap.add_argument("--undo", action="store_true", help="put the files back where they were")
    a = ap.parse_args()
    dirs = [layout.project_dir(a.project)] if a.project else all_projects(layout.PROJECTS)
    for d in dirs:
        d = _Base(d)
        if a.undo:
            print(d.name, "moved back:", undo_migration(d))
        else:
            print(json.dumps(migrate_project(d, legacy_characters=layout.CHARACTERS / d.name), indent=2))
