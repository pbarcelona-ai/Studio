"""One folder per pipeline step for what the user saves there: prompts as text files, pictures and videos.

    <project>/steps/<NN>_<step id>/prompts/<name>.txt     e.g. steps/10_cast/prompts/The Panther.txt
    <project>/steps/<NN>_<step id>/pictures/<name>.png    e.g. steps/12_locations/pictures/Kitchen.png
    <project>/steps/<NN>_<step id>/videos/<name>.mp4      e.g. steps/19_video/videos/S001-04.mp4
    <project>/steps/<NN>_<step id>/fields/<box>.txt       what the user typed into the step's text boxes (field_memory.py)

A prompt file is named after what it describes (the character, set, prop or shot) and holds only the prompt text, so
it can be read and edited in any text editor. Saving a prompt again replaces its file. A prompt of something with an id
(a shot, a scene, a turnaround view) gets a descriptive title after the id, '<id> - <title>.txt', e.g.
'S001-04 - keyframe, MCU Tommy waves at the kitchen window.txt'; saving it again under a new title replaces the earlier
file of that id (save_titled_prompt). Prompts saved by step:
    07 style        'Look - <look> style prompt.txt'             positives, negatives and motion of the look
    09 props        '<prop>.txt'                                  10 cast  '<character>.txt'
    11 turnarounds  '<character> <view> - turnaround render prompt.txt'
    12 sets         '<set>.txt'
    17 score & SFX  'Master score - music prompt.txt', 'Master foley - sound effects prompt.txt',
                    '<scene> - sound effect cue.txt', '<scene> - music cue.txt', sound-library prompts '<label>.txt'
    18 keyframes    '<shot> - keyframe, <shot type and what happens>.txt'
    19 video        '<shot> - video motion, <shot type and what happens>.txt'
    any step        '<name> (reference).txt': what a reference picture shows (reference_prompts.py)
The page's "📥 Import prompt" button on a prompt box (web/static/js/prompt_import.js) puts one of them in the box. The page's Save and Open
buttons of each step use that step's folder (web/static/js/step_files.js); the routes are in step_files_routes.py.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any

from . import step_numbers
import step_layout  # noqa: E402  (a project folder keeps its step folders)

log = logging.getLogger("studio.step_files")

KINDS = ("prompts", "pictures", "videos", "fields")
PICTURE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXTS = (".mp4", ".webm", ".mov")
PROMPT_EXTS = (".txt",)
EXTS = {"prompts": PROMPT_EXTS, "pictures": PICTURE_EXTS, "videos": VIDEO_EXTS, "fields": PROMPT_EXTS}

_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WINDOWS_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])$", re.I)
MAX_NAME = 100


def check_step(step: object) -> int:
    """The step number as an int, or ValueError when it is not one of the pipeline's steps."""
    try:
        n = int(str(step).strip())
    except (TypeError, ValueError):
        raise ValueError(f"bad step {step!r}") from None
    if not 1 <= n <= step_numbers.LAST:
        raise ValueError(f"bad step {step!r}: use 1-{step_numbers.LAST}")
    return n


def check_kind(kind: object) -> str:
    k = str(kind or "").strip().lower()
    if k not in KINDS:
        raise ValueError(f"bad kind {kind!r}: use one of {', '.join(KINDS)}")
    return k


def step_folder_name(step: int) -> str:
    """'10_cast': the step's number and id from step_numbers.STEPS."""
    n = check_step(step)
    sid = next(s[1] for s in step_numbers.STEPS if s[0] == n)
    return f"{n:02d}_{sid}"


def step_dir(pd: Path, step: int, *, create: bool = False) -> Path:
    """<project>/steps/<NN>_<id>, with its prompts/, pictures/, videos/ and fields/ folders when create is True."""
    d = pd / "steps" / step_folder_name(step)
    if create:
        for k in KINDS:
            (d / k).mkdir(parents=True, exist_ok=True)
    return d


def folder(pd: Path, step: int, kind: str, *, create: bool = False) -> Path:
    """<project>/steps/<NN>_<id>/<kind>; made when create is True."""
    f = step_dir(pd, step) / check_kind(kind)
    if create:
        f.mkdir(parents=True, exist_ok=True)
    return f


def file_stem(name: object, fallback: str = "untitled") -> str:
    """A readable, safe file name (no extension) for what a file describes: 'The Panther', 'S001-04', 'Kitchen (night)'."""
    s = _BAD_CHARS.sub(" ", str(name or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")[:MAX_NAME].strip(" .")
    if not s:
        s = fallback
    if _WINDOWS_RESERVED.match(s):
        s = "_" + s
    return s


def _write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_prompt(pd: Path, step: int, name: object, text: object) -> Path | None:
    """Write the prompt to <step folder>/prompts/<name>.txt (replacing an older one). An empty prompt writes nothing."""
    body = str(text or "").strip()
    if not body:
        return None
    path = folder(pd, step, "prompts", create=True) / (file_stem(name) + ".txt")
    _write_text(path, body + "\n")
    return path


def save_titled_prompt(pd: Path, step: int, key: object, title: object, text: object) -> Path | None:
    """Save the prompt of `key` (a shot id, a scene, a character view, ...) as '<key> - <title>.txt', and remove any
    earlier file of the same key ('<key>.txt' or '<key> - <other title>.txt'). An empty prompt writes nothing."""
    k = file_stem(key, "")
    if not k or not str(text or "").strip():
        return None
    t = " ".join(str(title or "").split())
    name = file_stem(f"{k} - {t}" if t else k)
    path = save_prompt(pd, step, name, text)
    if path is not None:
        for old in folder(pd, step, "prompts").glob("*.txt"):
            if old != path and (old.stem == k or old.stem.startswith(k + " - ")):
                try:
                    old.unlink()
                except OSError as e:
                    log.warning("could not remove the older prompt file %s: %s", old, e)
    return path


def _words(text: object, n: int = 8) -> str:
    w = str(text or "").replace("\n", " ").split()
    return " ".join(w[:n]).rstrip(".,;:") + ("…" if len(w) > n else "")


def shot_title(pd: Path, shot_id: object) -> str:
    """'MCU Tommy waves at the kitchen window': a shot's type and what happens in it, from the Step 13 shot list."""
    sid = str(shot_id or "").strip()
    m = re.match(r"^(.*)-(\d+)$", sid)
    data = _read_json(step_layout.project_path(pd) / "shots" / "shotlist.json")
    if not m or not isinstance(data, dict):
        return ""
    for sc in data.get("scenes") or []:
        if not isinstance(sc, dict) or str(sc.get("id") or sc.get("scene") or "") != m.group(1):
            continue
        for i, sh in enumerate(sc.get("shots") or [], start=1):
            if isinstance(sh, dict) and int(sh.get("n") or i) == int(m.group(2)):
                what = sh.get("composition") or sh.get("action") or sc.get("heading") or ""
                return " ".join(x for x in (str(sh.get("type") or "").strip(), _words(what)) if x)
        return _words(sc.get("heading") or "")
    return ""


def keyframe_prompt_title(pd: Path, shot_id: object) -> str:
    t = shot_title(pd, shot_id)
    return f"keyframe, {t}" if t else "keyframe"


def video_prompt_title(pd: Path, shot_id: object) -> str:
    t = shot_title(pd, shot_id)
    return f"video motion, {t}" if t else "video motion"


def style_prompt_text(gp: object) -> str:
    """The Step 07 look's prompt file: its positive and negative words and its motion cadence."""
    g = gp if isinstance(gp, dict) else {}
    parts = [(lbl, str(g.get(k) or "").strip()) for lbl, k in (("Positives", "positives"), ("Negatives", "negatives"),
                                                                ("Motion", "motion_cadence"))]
    return "\n\n".join(f"{lbl}: {v}" for lbl, v in parts if v)


def save_style_prompt(pd: Path) -> Path | None:
    """Write the project's Step 07 look (global_params.json) as 'Look - <look> style prompt.txt'."""
    gp = _read_json(step_layout.project_path(pd) / "global_params.json")
    if not isinstance(gp, dict):
        return None
    look = str(gp.get("look") or "").replace("_", " ").strip()
    return save_titled_prompt(pd, step_numbers.STYLE, "Look", f"{look} style prompt" if look else "style prompt",
                              style_prompt_text(gp))


def save_sound_prompts(pd: Path, doc: object) -> int:
    """Write Step 17's prompts (sound_design_v2.json): the master score and foley prompts and each scene's cues."""
    d = doc if isinstance(doc, dict) else {}
    n = 0
    for key, title, txt in _sound_prompts(d):
        n += save_titled_prompt(pd, step_numbers.SCORE, key, title, txt) is not None
    return n


def _sound_prompts(d: dict) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    score, foley = d.get("score"), d.get("foley")
    if isinstance(score, dict):
        out.append(("Master score", "music prompt", str(score.get("prompt") or "")))
    if isinstance(foley, dict):
        out.append(("Master foley", "sound effects prompt", str(foley.get("prompt") or "")))
    for sid, sc in (d.get("scenes") or {}).items() if isinstance(d.get("scenes"), dict) else []:
        if isinstance(sc, dict):
            out.append((str(sid), "sound effect cue", str(sc.get("sfx_cue") or sc.get("sfx_prompt") or "")))
            out.append((f"{sid} music", "music cue", str(sc.get("score_cue") or sc.get("score_prompt") or "")))
    return [(k, t, x) for k, t, x in out if x.strip()]


def cast_prompt_text(description: object, look: object) -> str:
    """A character's prompt file text: its description, and its look (visual token) when that says something else."""
    desc, tok = str(description or "").strip(), str(look or "").strip()
    if desc and tok and tok != desc:
        return f"{desc}\n\nLook: {tok}"
    return desc or tok


def set_prompt_text(description: object, lighting: object) -> str:
    """A set's prompt file text: its description, and its lighting."""
    desc, light = str(description or "").strip(), str(lighting or "").strip()
    return desc + (f"\n\nLighting: {light}" if light else "")


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _saved_prompts(pd: Path, slug: str, step: int) -> list[tuple[str, str]]:
    """(name, prompt) of what the step has saved in its own data files, for fill_in."""
    out: list[tuple[str, str]] = []
    if step == step_numbers.PROPS:
        data = _read_json(pd / "props_backdrops.json")
        items = data.get("items") if isinstance(data, dict) else None
        for it in items if isinstance(items, list) else []:
            if isinstance(it, dict):
                out.append((str(it.get("name") or ""), str(it.get("prompt") or "")))
    elif step == step_numbers.SETS:
        data = _read_json(pd / "sets_custom.json")
        for v in data.values() if isinstance(data, dict) else []:
            if isinstance(v, dict):
                out.append((str(v.get("name") or ""), set_prompt_text(v.get("description"), v.get("lighting"))))
    elif step == step_numbers.KEYFRAMES:
        data = _read_json(pd / "keyframes_v2.json")
        prompts = data.get("prompts") if isinstance(data, dict) else None
        for sid, txt in prompts.items() if isinstance(prompts, dict) else []:
            out.append((f"{sid} - {keyframe_prompt_title(pd, sid)}", str(txt or "")))
    elif step == step_numbers.STYLE:
        gp = _read_json(pd / "global_params.json")
        if isinstance(gp, dict):
            look = str(gp.get("look") or "").replace("_", " ").strip()
            out.append((f"Look - {look} style prompt" if look else "Look - style prompt", style_prompt_text(gp)))
    elif step == step_numbers.SCORE:
        doc = _read_json(pd / "sound_design_v2.json")
        out += [(f"{k} - {t}", x) for k, t, x in _sound_prompts(doc if isinstance(doc, dict) else {})]
    return [(n.strip(), t) for n, t in out if n.strip() and t.strip()]


def fill_in(pd: Path, slug: str, step: int) -> int:
    """Write the prompts the step saved before it had a prompts folder, as text files. A file that is already there is
    kept as it is (it may hold newer edits). Returns how many files were written."""
    n = 0
    if check_step(step) == step_numbers.CAST:              # '<character> - character prompt.txt', ... (step_home.py)
        if not slug:
            return 0
        from . import step_home
        try:
            return step_home.write_cast_prompts(pd, slug, keep_existing=True)
        except Exception as e:
            log.warning("could not write the Step 10 prompt files of %s: %s", slug, e)
            return 0
    try:
        items = _saved_prompts(pd, slug, check_step(step))
    except Exception as e:                                  # an unreadable data file must not block the folder
        log.warning("could not read the saved prompts of step %s in %s: %s", step, pd, e)
        return 0
    have = {p.stem for p in folder(pd, step, "prompts").glob("*.txt")}
    for name, text in items:
        stem = file_stem(name)
        key = stem.split(" - ", 1)[0]
        if stem in have or (" - " in stem and any(h == key or h.startswith(key + " - ") for h in have)):
            continue                                        # already there (maybe under an older title, or edited)
        save_prompt(pd, step, name, text)
        have.add(stem)
        n += 1
    return n


def remove_prompt(pd: Path, step: int, name: object) -> bool:
    """Delete the prompt file of something that was deleted. True when there was one."""
    path = folder(pd, step, "prompts") / (file_stem(name) + ".txt")
    if path.is_file():
        path.unlink()
        return True
    return False


def read_prompt(pd: Path, step: int, file_name: str) -> str:
    """The text of one prompt file of the step, by its file name as list_files gives it."""
    return _inside(folder(pd, step, "prompts"), file_name, PROMPT_EXTS).read_text(encoding="utf-8", errors="replace")


def list_files(pd: Path, step: int, kind: str) -> list[dict[str, object]]:
    """The step folder's files of this kind, newest first: [{name, size, mtime, rel}] (rel: path under the project)."""
    f = folder(pd, step, kind)
    if not f.is_dir():
        return []
    out = []
    for p in f.iterdir():
        if p.is_file() and p.suffix.lower() in EXTS[kind]:
            st = p.stat()
            out.append({"name": p.name, "size": st.st_size, "mtime": int(st.st_mtime),
                        "rel": p.relative_to(pd).as_posix()})
    out.sort(key=lambda d: (-int(d["mtime"]), str(d["name"]).lower()))
    return out


def kind_for_ext(ext: str) -> str | None:
    """'pictures' or 'videos' for a media file extension, else None."""
    e = ext.lower()
    return next((k for k in ("pictures", "videos") if e in EXTS[k]), None)


def unique_path(f: Path, stem: str, ext: str) -> Path:
    """<stem><ext> in f, or '<stem> (2)<ext>', '<stem> (3)<ext>' ... when taken, so a saved picture never replaces another."""
    p = f / f"{stem}{ext}"
    i = 2
    while p.exists():
        p = f / f"{stem} ({i}){ext}"
        i += 1
    return p


def save_media(pd: Path, step: int, name: object, data: bytes | Path, ext: str) -> Path:
    """Write a picture or video (its bytes, or a file to copy) into the step's pictures/ or videos/ folder under a free name."""
    kind = kind_for_ext(ext)
    if kind is None:
        raise ValueError(f"not a picture or video: {ext!r}")
    stem = file_stem(name, "picture" if kind == "pictures" else "video")
    path = unique_path(folder(pd, step, kind, create=True), stem, ext.lower())
    tmp = path.with_name(path.name + ".tmp")
    if isinstance(data, Path):
        shutil.copyfile(data, tmp)
    else:
        tmp.write_bytes(data)
    os.replace(tmp, path)
    return path


def _inside(base: Path, file_name: str, exts: tuple[str, ...]) -> Path:
    """base/file_name, only when it is a file directly in base with one of these extensions."""
    name = str(file_name or "")
    if not name or name != Path(name).name or name in (".", ".."):
        raise ValueError(f"bad file name {file_name!r}")
    p = base / name
    if p.suffix.lower() not in exts or not p.is_file() or p.resolve().parent != base.resolve():
        raise ValueError(f"no such file {file_name!r}")
    return p
