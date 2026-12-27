"""Step 11 (Cast) keeps everything it saves in its own folder inside the project, <project>/steps/11_cast/:

    steps/11_cast/
        characters/<character>.json, character_index.json, references/   the character dossiers
        cast_removed.json, character_identity.json,                       the cast's data files
        character_links.json, step10_appearance_locks.json, wardrobe_states.json
        pictures/<character>_ref.png, ...                                 the cast's reference pictures
        prompts/<CHARACTER> - character prompt.txt                        every Step 11 prompt, one text file each,
                <CHARACTER> - appearance lock.txt                         named after the character (and the scenes
                <CHARACTER> - wardrobe, scenes S003-S005 at Kitchen.txt   of a wardrobe state)
                <CHARACTER> (reference).txt                               (reference_prompts.py)

Where each file goes is step_layout.OWNED (the same table for all 23 steps). A project made before this keeps its old
places until step_layout.migrate_project moves them (the Studio does it when it starts); until then the old places are
used. The character dossiers of an old project are in projects/characters/<project>/ until then.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import step_layout

from . import step_files, step_numbers

log = logging.getLogger(__name__)

CAST_DATA_FILES = ("cast_removed.json", "character_identity.json", "character_links.json", "step10_appearance_locks.json", "wardrobe_states.json")
CAST_FOLDER = f"steps/{step_files.step_folder_name(step_numbers.CAST)}"
CAST_PICTURES = f"{CAST_FOLDER}/pictures"                 # served as /file/<project>/steps/11_cast/pictures/<file>


def cast_dir(pd: Path) -> Path:
    return step_layout.project_path(pd) / CAST_FOLDER


def data_file(pd: Path, name: str) -> Path:
    """Where the project keeps a data file (step_layout.OWNED: Step 11's in steps/11_cast/). Its folder is made."""
    p = step_layout.place(step_layout.project_path(pd), (name,))
    if step_layout.project_path(pd).is_dir():
        p.parent.mkdir(parents=True, exist_ok=True)
    return p


def cast_pictures(pd: Path, *, create: bool = False) -> Path:
    d = step_layout.place(step_layout.project_path(pd), ("assets", "cast_refs"))
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def cast_pictures_url(pd: Path, slug: str, file_name: str) -> str:
    """/file/<project>/<where the cast's pictures are>/<file>."""
    return f"/file/{slug}/{cast_pictures(pd).relative_to(step_layout.project_path(pd)).as_posix()}/{file_name}"


def cast_characters(pd: Path, legacy: Path | None = None) -> Path:
    """The folder of the project's character dossiers: steps/11_cast/characters/, or `legacy` (projects/characters/
    <project>/) while the project is not moved yet."""
    new = cast_dir(pd) / "characters"
    if legacy is not None and legacy.is_dir() and not new.exists():
        return legacy
    return new


def ensure_cast_home(pd: Path, legacy_characters: Path | None = None) -> bool:
    """Move the project's files into their step folders now (step_layout.migrate_project) and write the Step 11 prompt
    files. True when something moved."""
    rep = step_layout.migrate_project(step_layout.project_path(pd), legacy_characters=legacy_characters)
    if rep["files"]:
        try:
            write_cast_prompts(pd, step_layout.project_path(pd).name, keep_existing=True)
        except Exception as e:                                 # the prompt files must never block the move
            log.warning("could not write the Step 11 prompt files of %s: %s", step_layout.project_path(pd).name, e)
    return bool(rep["files"])


# ---------------------------------------------------------------------------------------------- Step 11 prompt files

def _read(p: Path) -> object:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, ValueError):
        return None


def _scene_words(spec: object) -> str:
    s = " ".join(str(spec or "").split())
    return s if len(s) <= 40 else s[:39].rstrip(", ") + "…"


def character_prompts(pd: Path, slug: str, name: str) -> list[tuple[str, str]]:
    """(file name, prompt) of every Step 11 prompt of one character, from its dossier, appearance lock and wardrobe."""
    import character_tokens
    out: list[tuple[str, str]] = []
    ch = character_tokens.load_character(slug, name) or {}
    if isinstance(ch, dict) and str(ch.get("name") or "").strip():
        name = str(ch["name"]).strip()                     # the dossier's spelling ("GRASSHOPPER"), not the lower-case key
    if isinstance(ch, dict) and ch:
        parts = [step_files.cast_prompt_text(ch.get("description"), ch.get("visual_token"))]
        for label, key in (("Clothing", "clothing"), ("Consistency notes", "consistency_notes")):
            v = str(ch.get(key) or "").strip()
            if v:
                parts.append(f"{label}: {v}")
        out.append((f"{name} - character prompt", "\n\n".join(p for p in parts if p.strip())))
    locks = _read(data_file(pd, "step10_appearance_locks.json"))
    lock = locks.get(name.lower()) if isinstance(locks, dict) else None
    if isinstance(lock, dict) and str(lock.get("chosen") or "").strip():
        out.append((f"{name} - appearance lock", str(lock["chosen"])))
    ws = _read(data_file(pd, "wardrobe_states.json"))
    key = next((k for k in ws if k.lower() == name.lower()), None) if isinstance(ws, dict) else None
    for i, st in enumerate(ws.get(key) or [] if key else [], start=1):
        if not isinstance(st, dict) or not str(st.get("wardrobe") or "").strip():
            continue
        where = _scene_words(st.get("scenes")) or f"state {i}"
        loc = _scene_words(st.get("location"))
        title = f"{name} - wardrobe, scenes {where}" + (f" at {loc}" if loc else "")
        out.append((title, str(st["wardrobe"])))
    return [(n, t) for n, t in out if t.strip()]


def write_character_prompts(pd: Path, slug: str, name: str, *, keep_existing: bool = False) -> int:
    """Write one character's Step 11 prompt files and remove its outdated ones (an old '<name>.txt', a wardrobe state
    that is gone). keep_existing leaves a file that is already there as it is. Returns how many were written."""
    name = str(name or "").strip()
    if not name:
        return 0
    import character_tokens
    ch = character_tokens.load_character(slug, name)
    if isinstance(ch, dict) and str(ch.get("name") or "").strip():
        name = str(ch["name"]).strip()
    items = character_prompts(pd, slug, name)
    folder = step_files.folder(pd, step_numbers.CAST, "prompts")
    want = {step_files.file_stem(n).lower() for n, _ in items}
    mine = re.compile(r"^" + re.escape(step_files.file_stem(name)) + r"( - (character prompt|appearance lock|wardrobe, .*))?$",
                      re.IGNORECASE)
    if folder.is_dir() and not keep_existing:
        for f in folder.glob("*.txt"):
            if mine.match(f.stem) and f.stem.lower() not in want:
                f.unlink(missing_ok=True)
    elif folder.is_dir():                                     # only the bare old '<name>.txt' goes when keeping
        old = folder / (step_files.file_stem(name) + ".txt")
        if items and old.is_file():
            old.unlink(missing_ok=True)
    n = 0
    for fname, text in items:
        if keep_existing and (folder / (step_files.file_stem(fname) + ".txt")).exists():
            continue
        n += step_files.save_prompt(pd, step_numbers.CAST, fname, text) is not None
    return n


def remove_character_prompts(pd: Path, name: str) -> int:
    """Delete every Step 11 prompt file of a character that was removed from the cast."""
    folder = step_files.folder(pd, step_numbers.CAST, "prompts")
    if not folder.is_dir():
        return 0
    stem = step_files.file_stem(name).lower()
    n = 0
    for f in folder.glob("*.txt"):
        s = f.stem.lower()
        if s == stem or s.startswith(stem + " - ") or s == stem + " (reference)":
            f.unlink(missing_ok=True)
            n += 1
    return n


def write_cast_prompts(pd: Path, slug: str, *, keep_existing: bool = False) -> int:
    """Write the Step 11 prompt files of every character of the project."""
    import character_tokens
    names: dict[str, str] = {}                              # lower-case name -> name, each character once
    for c in character_tokens.list_characters(slug) or []:  # the cast index ...
        name = str(c.get("name") or "").strip() if isinstance(c, dict) else ""
        if name:
            names.setdefault(name.lower(), name)
    folder = character_tokens.get_series_dir(slug)          # ... and the dossiers themselves (an old project may lack the index)
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if f.name == "character_index.json":
            continue
        doc = _read(f)
        name = str(doc.get("name") or "").strip() if isinstance(doc, dict) else ""
        if name:
            names.setdefault(name.lower(), name)
    return sum(write_character_prompts(pd, slug, name, keep_existing=keep_existing) for name in names.values())
