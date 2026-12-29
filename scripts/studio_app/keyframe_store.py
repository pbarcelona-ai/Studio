"""Step 18 keyframe prompts on disk, in one place.

Each shot's prompt is kept twice: in `keyframes_v2.json` (what Render uses) and as the text file
`steps/18_keyframes/prompts/<shot> - keyframe, <what happens>.txt` (what you read and the prompt review checks).
Everything that changes a keyframe prompt goes through `save`, so the two never disagree.

A prompt is yours once you change it (Save Prompt, an edit before Render, an audit Fix you chose): its shot is in
`user_edited`. Nothing rebuilds a locked prompt or one of yours on its own: only the Sync buttons, which you click,
replace them (`kept` lists them for every automatic rebuild).
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import step_layout

from . import step_files, step_numbers

log = logging.getLogger("studio.keyframe_store")

META = "keyframes_v2.json"


def meta_path(pd: Path) -> Path:
    return step_layout.project_path(pd) / META      # steps/18_keyframes/ (a plain Path would miss it)


def load(pd: Path) -> dict[str, Any]:
    """The Step 18 data (prompts, locked, user_edited, anchors, ...); {} when there is none or it cannot be read."""
    p = meta_path(pd)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError) as e:
        log.warning("could not read %s: %s", p, e)
        return {}
    return data if isinstance(data, dict) else {}


SHOT_MODEL_KINDS = ("draw", "edit")


def shot_models(pd: Path) -> dict[str, dict[str, str]]:
    """{shot: {"draw": model, "edit": model}}: a shot's own picks on its card (the step's picks apply otherwise)."""
    raw = load(pd).get("shot_models") or {}
    return {str(s): {k: str(v) for k, v in m.items() if k in SHOT_MODEL_KINDS and v}
            for s, m in raw.items() if isinstance(m, dict)} if isinstance(raw, dict) else {}


def set_shot_model(pd: Path, sid: str, kind: str, model: str) -> dict[str, str]:
    """Pick `model` for `sid` ("draw": the keyframe model, "edit": the model that fixes and adds); "" or "step" goes
    back to the step's pick. Returns the shot's picks."""
    if kind not in SHOT_MODEL_KINDS:
        raise ValueError(f"kind is one of {', '.join(SHOT_MODEL_KINDS)}")
    meta = load(pd)
    allm = meta.get("shot_models") if isinstance(meta.get("shot_models"), dict) else {}
    mine = dict(allm.get(sid) or {})
    if model and model != "step":
        mine[kind] = model
    else:
        mine.pop(kind, None)
    if mine:
        allm[sid] = mine
    else:
        allm.pop(sid, None)
    meta["shot_models"] = allm
    save(pd, meta)
    return mine


def kept(meta: dict[str, Any]) -> set[str]:
    """The shots whose prompt no automatic rebuild may replace: the locked ones and the ones you edited."""
    return {str(x) for x in (meta.get("locked") or [])} | {str(x) for x in (meta.get("user_edited") or [])}


def save(pd: Path, meta: dict[str, Any], changed: Iterable[str] = ()) -> None:
    """Write `meta` (atomically) and the prompt text file of every shot in `changed`."""
    p = meta_path(pd)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    save_files_only(pd, meta, changed)


def set_prompt(pd: Path, meta: dict[str, Any], sid: str, text: str, *, default: str | None = None) -> bool:
    """Store `text` as the prompt of `sid` (not yet written: call `save`). It is marked as yours when it differs from
    what the prompt builder makes for the shot (`default`; None = always yours), and unmarked when it is the same.
    Returns whether the text changed."""
    text = str(text or "").strip()
    prompts = dict(meta.get("prompts") or {})
    changed = str(prompts.get(sid) or "").strip() != text
    prompts[sid] = text
    meta["prompts"] = prompts
    mine = {str(x) for x in (meta.get("user_edited") or [])}
    if default is None or text != str(default or "").strip():
        mine.add(sid)
    else:
        mine.discard(sid)
    meta["user_edited"] = sorted(mine)
    return changed


def sync_files(pd: Path) -> int:
    """Rewrite the text file of every shot whose file is missing or says something else than `keyframes_v2.json`
    (the prompt Render uses). Returns how many files were written."""
    meta = load(pd)
    prompts = meta.get("prompts") or {}
    if not isinstance(prompts, dict) or not prompts:
        return 0
    folder = step_files.folder(pd, step_numbers.KEYFRAMES, "prompts")
    have: dict[str, str] = {}
    if folder.is_dir():
        for f in folder.glob("*.txt"):
            key = f.stem.split(" - ", 1)[0]
            try:
                have[key] = f.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError):
                have[key] = ""
    stale = [str(sid) for sid, txt in prompts.items() if str(txt or "").strip() and have.get(str(sid)) != str(txt).strip()]
    if stale:
        save_files_only(pd, meta, stale)
    return len(stale)


def save_files_only(pd: Path, meta: dict[str, Any], sids: Iterable[str]) -> None:
    """Write the prompt text file of each shot in `sids` from `meta` (an empty prompt writes nothing)."""
    prompts = meta.get("prompts") or {}
    for sid in dict.fromkeys(str(s) for s in sids):
        text = str(prompts.get(sid) or "").strip()
        if not text:
            continue
        try:
            step_files.save_titled_prompt(pd, step_numbers.KEYFRAMES, sid, step_files.keyframe_prompt_title(pd, sid), text)
        except OSError as e:
            log.warning("could not write the prompt file of %s: %s", sid, e)


def record_render(pd: Path, sid: str, info: dict[str, Any]) -> None:
    """Keep what a render used (the prompt it sent, references, seed, model) next to the picture:
    `keyframes/<shot>.render.json`, so a picture can always be traced back to its prompt."""
    p = step_layout.project_path(pd) / "keyframes" / f"{sid}.render.json"
    if "sources" not in info and "references" in info:
        from . import made_from
        info = {**info, "sources": made_from.sources(pd, info["references"], info.get("roles"))}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(info, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, p)
    except OSError as e:
        log.warning("could not record the render of %s: %s", sid, e)
