"""The film pipeline's steps, numbered as the page shows them, and the one-time move of saved projects to that numbering.

STEPS is the one list of the guided pipeline: the step panels of web/index.html, the step pills, the Goto Step dialog
(menubar.js), V2_STEPS in studio_v2.js and workflow_sync.STEP_CATALOG must match it (tests/test_step_numbers.py
checks them). Python code names a step by its constant (SHOTS, KEYFRAMES, ...) instead of a bare number.

Numbering scheme 2 (2026-12): "Visual Props & Dynamic Backdrops" moved out of Step 08 into its own Step 09, so the old
Steps 09-22 became 10-23. migrate_all() moves the step numbers that projects saved under scheme 1 (step_models.json,
workflow_sync_queue.json, early_audit_reports.json, project.json "last_step") once, and leaves
projects/step_numbers.json so it never runs twice. Projects made after that are already in scheme 2.
"""
from __future__ import annotations

import json
import os
import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger("studio.step_numbers")

SCHEME = 3

# (number, id, pill label, title, phase)
STEPS: tuple[tuple[int, str, str, str, int], ...] = (
    (1, "ingest", "01 Ingest", "Story Ingest & Source", 1),
    (2, "look", "02 Style", "Art Direction & Style Recipe", 1),
    (3, "hardware", "03 Hardware", "Hardware & Where to Run", 1),
    (4, "chapters", "04 Chapters", "Check & Split Chapters", 2),
    (5, "coverage", "05 Coverage", "Coverage & Logline", 2),
    (6, "format", "06 Scope", "Format & Runtime Scope", 2),
    (7, "structure", "07 Outline", "Story Outline & Beat Sheet", 2),
    (8, "screenplay", "08 Script", "Screenplay Editor", 2),
    (9, "continuity", "09 Continuity", "Continuity & World Rules", 3),
    (10, "props", "10 Props", "Visual Props & Dynamic Backdrops", 3),
    (11, "cast", "11 Cast", "Cast & Characters", 3),
    (12, "lookdev", "12 Turnaround", "Look Development & Turnarounds", 3),
    (13, "locations", "13 Static Sets", "Static Sets", 3),
    (14, "shots", "14 Shots", "Shot List & Cinematography", 4),
    (15, "voices", "15 Voices", "Voice Casting & Dialects", 5),
    (16, "dialogue", "16 Dialogue", "Spoken Dialogue Delivery", 5),
    (17, "score", "17 Score & Foley", "Score & Foley Sound Design", 5),
    (18, "keyframes", "18 Keyframes", "Storyboard Keyframes", 6),
    (19, "video", "19 Video", "Motion & Video Synthesis", 6),
    (20, "polish", "20 Polish", "Lip-Sync & Polish", 6),
    (21, "timeline", "21 Timeline", "Sequence Timeline Assembly", 7),
    (22, "mix", "22 Audio Mix", "Stem Audio Mix", 7),
    (23, "premiere", "23 Premiere", "Premiere & Export", 7),
)
LAST = len(STEPS)
PHASES = {1: "Setup", 2: "Story & Script", 3: "Cast & World", 4: "Camera", 5: "Audio & Voices",
          6: "Visuals & Motion", 7: "Post & Premiere"}

(INGEST, STYLE, HARDWARE, CHAPTERS, COVERAGE, SCOPE, OUTLINE, SCREENPLAY, CONTINUITY, PROPS, CAST, TURNAROUNDS, SETS,
 SHOTS, VOICES, DIALOGUE, SCORE, KEYFRAMES, VIDEO, POLISH, TIMELINE, MIX, PREMIERE) = range(1, LAST + 1)

# Scheme 2 -> 3 (2026-12-19): Style and Hardware moved to the front, as Steps 02 and 03, so the old Steps 02-06 became
# 04-08 and 08-13 became 09-14; 15-23 kept their numbers.
SCHEME2_TO_3 = {1: 1, 2: 4, 3: 5, 4: 6, 5: 7, 6: 8, 7: 2, 8: 9, 9: 10, 10: 11, 11: 12, 12: 13, 13: 14, 14: 3,
                **{n: n for n in range(15, 24)}}
_SCHEME2_IDS = ("ingest", "chapters", "coverage", "format", "structure", "screenplay", "look", "continuity", "props",
                "cast", "lookdev", "locations", "shots", "hardware", "voices", "dialogue", "score", "keyframes", "video",
                "polish", "timeline", "mix", "premiere")

_MARKER = "step_numbers.json"
# Scheme 1 -> 2. Pipeline steps: 9..22 moved up one. The early prompt audit's own ids were older still (7 = the
# Continuity Book, 10 = Turnarounds, 12 = Shot List, 17 = its Keyframes view): scheme-2 numbers here (8, 11, 13, 18),
# taken on to scheme 3 afterwards like every other number.
_AUDIT_IDS = {7: 8, 10: 11, 12: 13, 17: 18}
_PROPS_2 = 9                                  # Props in scheme 2


def folder_name(n: int) -> str:
    """The step's folder inside the project, named as its pill: '12 Turnaround' -> '12_turnaround', '13 Static Sets' ->
    '13_static_sets', '17 Score & Foley' -> '17_score_foley'. The step ids (STEPS[1]) stay what the code keys on."""
    for num, _sid, pill, *_ in STEPS:
        if num == n:
            words = pill.split(" ", 1)[1] if " " in pill else pill
            return f"{num:02d}_" + re.sub(r"[^a-z0-9]+", "_", words.lower()).strip("_")
    raise ValueError(f"no step {n}")


def _folder_aliases() -> dict[str, str]:
    """Every earlier name of a step folder -> its name today: '<NN>_<id>' of scheme 2 ('11_lookdev') and of scheme 3
    before the folders took the pill names ('12_lookdev', 2026-12-20). No earlier name is a name of today."""
    now = {sid: folder_name(n) for n, sid, *_ in STEPS}
    al = {f"{i:02d}_{sid}": now[sid] for i, sid in enumerate(_SCHEME2_IDS, 1)}
    al.update({f"{n:02d}_{sid}": now[sid] for n, sid, *_ in STEPS})
    return {k: v for k, v in al.items() if k != v}


def title(n: int) -> str:
    """'Step 14: Shot List & Cinematography'."""
    for num, _id, _short, ttl, _ph in STEPS:
        if num == n:
            return f"Step {num:02d}: {ttl}"
    raise ValueError(f"no pipeline step {n}")


def from_scheme1(n: int) -> int:
    """A pipeline step number saved under scheme 1, in scheme 2's numbering."""
    n = int(n)
    return n + 1 if 9 <= n <= 22 else n


def from_scheme2(n: int) -> int:
    """A pipeline step number saved under scheme 2, in today's numbering (Style 07 -> 02, Hardware 14 -> 03)."""
    n = int(n)
    return SCHEME2_TO_3.get(n, n)


def _renumber_text(text: str, fn=from_scheme1) -> str:
    """'Step 12 changed' -> the same words with the step's number in the new scheme (also 'Steps 06-08')."""
    def one(m: re.Match) -> str:
        return f"{fn(int(m.group(1))):0{len(m.group(1))}d}"
    return re.sub(r"\b(Steps?\s+)(\d{1,2})((?:\s*(?:-|–|,|and|to)\s*\d{1,2})*)\b",
                  lambda m: m.group(1) + one(re.match(r"(\d+)", m.group(2)))
                  + re.sub(r"\d{1,2}", lambda t: f"{fn(int(t.group(0))):0{len(t.group(0))}d}", m.group(3)), text)


def _read(p: Path) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(p: Path, data: Any) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _num(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _migrate_step_models(p: Path, fn=from_scheme1) -> bool:
    """{"<step>": model}: step_models.json, and Studio's own .studio_step_overrides.json."""
    d = _read(p)
    if not isinstance(d, dict) or not d:
        return False
    out = {}
    for k, v in d.items():
        n = _num(k)
        if n is None:
            out[k] = v
        elif fn is from_scheme1 and n == 8:
            out[str(_PROPS_2)] = v           # the props' picture model was chosen on old Step 08 (props lived there)
        else:
            out[str(fn(n))] = v
    _write(p, out)
    return True


def _migrate_queue(p: Path, fn=from_scheme1) -> bool:
    d = _read(p)
    if not isinstance(d, dict):
        return False
    from studio_app import workflow_sync
    final = fn is from_scheme2
    if _num(d.get("origin_step")):
        d["origin_step"] = fn(d["origin_step"])
    if isinstance(d.get("change_summary"), str):
        d["change_summary"] = _renumber_text(d["change_summary"], fn)
    for it in d.get("items") or []:
        if isinstance(it, dict) and _num(it.get("step")):
            it["step"] = fn(it["step"])
            for k in ("last_tool", "reason", "dep_note"):      # their "Step NN" words move with the number
                if isinstance(it.get(k), str):
                    it[k] = _renumber_text(it[k], fn)
            if final:                          # the labels of today's numbering
                it.update({k: v for k, v in workflow_sync.STEP_CATALOG.get(it["step"], {}).items()
                           if k in ("short", "title", "action")})
    for key in ("step_versions", "ai_sync_required"):        # {"<step>": a time, or the banner's message}
        vers = d.get(key)
        if isinstance(vers, dict):
            d[key] = {(str(fn(n)) if (n := _num(k)) is not None else k): (_renumber_text(v, fn) if isinstance(v, str) else v)
                      for k, v in vers.items()}
    _write(p, d)
    return True


def _migrate_audits(p: Path, fn=from_scheme1) -> bool:
    d = _read(p)
    if not isinstance(d, dict) or not isinstance(d.get("steps"), dict):
        return False
    from studio_app import early_prompt_audit
    steps = {}
    for k, rep in d["steps"].items():
        n = _num(k)
        new = (_AUDIT_IDS.get(n, n) if fn is from_scheme1 else fn(n)) if n is not None else None
        if isinstance(rep, dict) and new is not None:
            rep["step"] = new
            if fn is from_scheme2 and new in early_prompt_audit.STEP_LABELS:
                rep["label"] = early_prompt_audit.STEP_LABELS[new]
        steps[str(new) if new is not None else k] = rep
    d["steps"] = steps
    _write(p, d)
    return True


def _migrate_manifest(p: Path, fn=from_scheme1) -> bool:
    d = _read(p)
    if not isinstance(d, dict) or not _num(d.get("last_step")):
        return False
    d["last_step"] = fn(d["last_step"])
    _write(p, d)
    return True


def _rename_step_folders(pd: Path) -> list[str]:
    """Step folders under an earlier name -> today's (scheme 2 '07_look' and '<NN>_<id>' '02_look' -> '02_style').
    Two passes through temporary names, as old and new names overlap. A folder whose new name is already taken gives
    its files to it (a file already there wins) and keeps the rest under steps/_scheme2_leftover/."""
    sdir = pd / "steps"
    if not sdir.is_dir():
        return []
    alias = _folder_aliases()
    today = {folder_name(n) for n, *_ in STEPS}
    import shutil
    sdir = Path(os.fspath(sdir))               # a plain path: a ProjectDir would route the names below
    moving = [(d, alias[d.name]) for d in sdir.iterdir() if d.is_dir() and d.name in alias]
    # a move cut short earlier left its folders under their temporary names: finish them too
    moving_tmp = [(d, d.name[len("_renumber_"):]) for d in sdir.iterdir()
                  if d.is_dir() and d.name.startswith("_renumber_") and d.name[len("_renumber_"):] in today]
    staged = [(d.name, d, sdir / t) for d, t in moving_tmp]
    for d, target in moving:                   # each folder on its own: one that is in use does not stop the others
        tmp = sdir / f"_renumber_{target}"
        try:
            d.rename(tmp)
            staged.append((d.name, tmp, sdir / target))
        except OSError as e:
            log.warning("step numbers: %s is in use, moved at the next start: %s", d, e)
    done = []
    for old_name, tmp, dst in staged:
        try:
            if not dst.exists():
                tmp.rename(dst)
            else:                              # the new folder is there already (made empty in advance): fill it in
                for child in list(tmp.iterdir()):
                    if not (dst / child.name).exists():
                        shutil.move(str(child), str(dst / child.name))
                if any(tmp.iterdir()):
                    left = sdir / "_scheme2_leftover"
                    left.mkdir(exist_ok=True)
                    tmp.rename(left / old_name)
                else:
                    tmp.rmdir()
            done.append(f"steps/{old_name} -> steps/{dst.name}")
        except OSError as e:
            log.warning("step numbers: could not finish moving %s to %s: %s", tmp, dst, e)
    man = sdir / "_moved.json"                 # step_layout's record of what it moved, for --undo: today's folder names
    if done and man.is_file():
        try:
            text = man.read_text(encoding="utf-8")
            rx = re.compile(r"(?<![0-9])(" + "|".join(map(re.escape, alias)) + r")(?=[/\\\"])")
            man.write_text(rx.sub(lambda m: alias[m.group(1)], text), encoding="utf-8")
        except OSError as e:
            log.warning("step numbers: could not update %s: %s", man, e)
    return done


def _rewrite_step_paths(pd: Path) -> int:
    """Paths the project's JSON files keep ('steps/11_lookdev/turnarounds/x.png', also with '\\' or an escaped '\\\\')
    to the renamed folders. No earlier folder name is one of today's, so this is safe to run again. History is left."""
    old = _folder_aliases()
    rx = re.compile(r"(steps(?:/|\\\\|\\))(" + "|".join(map(re.escape, old)) + r")(?=/|\\|\"|$)")
    n = 0
    for f in Path(os.fspath(pd)).rglob("*.json"):
        if "history" in f.relative_to(pd).parts[:1] or f.name in ("_moved.json", _MARKER):
            continue
        try:
            s = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        t = rx.sub(lambda m: m.group(1) + old[m.group(2)], s)
        if t != s:
            try:
                f.write_text(t, encoding="utf-8")
                n += 1
            except OSError as e:
                log.warning("step numbers: could not update the paths in %s: %s", f, e)
    return n


_FILES = (("step_models.json", _migrate_step_models), ("workflow_sync_queue.json", _migrate_queue),
          ("early_audit_reports.json", _migrate_audits), ("project.json", _migrate_manifest))


def migrate_project(pd: Path, from_scheme: int = 1) -> list[str]:
    """Move one project folder's saved step numbers (and, from scheme 2, its step folders) to today's numbering.
    Returns what changed."""
    pd = Path(os.fspath(pd))                   # a plain path: ProjectDir would send step_models.json to its step folder
    changed: list[str] = []
    passes = ([from_scheme1] if from_scheme < 2 else []) + ([from_scheme2] if from_scheme < 3 else [])
    for fn in passes:
        if fn is from_scheme2:
            try:
                changed += _rename_step_folders(pd)
                if (k := _rewrite_step_paths(pd)):
                    changed.append(f"{k} file(s) with step folder paths")
            except OSError as e:
                log.warning("step numbers: could not rename the step folders of %s: %s", pd, e)
        files = [(pd / n, f) for n, f in _FILES]
        sm = sorted(pd.glob("steps/*_hardware/step_models.json")) + sorted(pd.glob("steps/*_look/step_models.json"))
        files += [(x, _migrate_step_models) for x in sm]
        for path, f in files:
            if path.is_file():
                try:
                    if f(path, fn) and path.name not in changed:
                        changed.append(path.name)
                except OSError as e:
                    log.warning("step numbers: could not update %s: %s", path, e)
    return changed


def migrate_all(projects_root: Path | None = None, dirs: list[Path] | None = None,
                overrides: Path | None = None) -> dict[str, list[str]]:
    """Move every project to today's numbering once (the marker in the projects folder records the scheme it is in).
    Safe to call at every start; called before step_layout moves files into the step folders."""
    import layout
    import step_layout
    if projects_root is None and os.environ.get(step_layout.NO_MOVE_ENV):
        return {}                          # tests set it: the real projects folder (and its marker) is never touched
    root = Path(projects_root) if projects_root else layout.PROJECTS
    marker = root / _MARKER
    doc = _read(marker)
    have = int(doc.get("scheme") or 0) if isinstance(doc, dict) else 0
    if not root.is_dir():
        return {}
    projects = dirs if dirs is not None else step_layout.all_projects(root)
    done: dict[str, list[str]] = {}
    if have >= SCHEME:                     # moved already: only finish step folders a move left behind (one in use then,
        for pd in projects:                # or one an older Studio still running made under its old name)
            try:
                if pd.is_dir() and (changed := _rename_step_folders(Path(os.fspath(pd)))):
                    _rewrite_step_paths(pd)
                    done[pd.name] = changed
            except OSError as e:
                log.warning("step numbers: could not check the step folders of %s: %s", pd, e)
        return done
    from_scheme = have if have >= 1 else 1
    for pd in projects:
        if pd.is_dir():
            changed = migrate_project(pd, from_scheme)
            if changed:
                done[pd.name] = changed
    # Studio's own step -> model choices: on a real start only (a test passing its own projects folder never touches it)
    ov = overrides if overrides is not None else (
        Path(__file__).resolve().parents[2] / ".studio_step_overrides.json" if projects_root is None else None)
    if ov is not None and ov.is_file():
        for fn in ([from_scheme1] if from_scheme < 2 else []) + [from_scheme2]:
            _migrate_step_models(ov, fn)
    _write(marker, {"scheme": SCHEME, "note": "Steps: 01 Ingest, 02 Style, 03 Hardware, 04-08 story, 09-13 cast & "
                                              "world, 14 Shots, 15-23 unchanged (scheme 3, 2026-12-19)"})
    if done:
        log.info("step numbers: moved %d project(s) to the new numbering", len(done))
    return done
