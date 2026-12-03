"""Prompt writing in the llama.cpp chat (KoboldCpp's /lcpp/ page), Steps 13 and 18.

brief() writes the chat's first message: what Studio's own writer knows about the film (style recipe, world rules, locked
character looks, sets, props) and every shot with its id, plus the exact answer format. The user asks the model for prompts
in the chat, then pastes its reply into the step's "Paste the chat's reply" box; apply() puts each line into its shot:

- Step 18 (keyframes): "[S001-01] prompt" lines become that shot's keyframe prompt in keyframes_v2.json, with the film's
  style words in front (the chat is told to leave style out), marked as edited by the user so automatic syncs keep them.
  Locked keyframes are left alone.
- Step 13 (shots): "[S001-01] Composition: ... | Lighting: ... | Action: ..." lines change those fields of the shot through
  shot_list.edit_shot (which checks them) and continuity_sync.sync_shot_edit (which updates that shot's unlocked Step 18
  prompt), as the Step 13 editor does; fields not given stay as they are.

apply(..., dry_run=True) reports what would change without writing anything, for the page's Check button.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from studio_app import step_numbers

STEPS = (step_numbers.SHOTS, step_numbers.KEYFRAMES)
SHOT_ID_RE = re.compile(r"^\s*(?:[-*>•]\s*)?\**\[?\s*(S\d{3,}-\d{2,})\s*\]?\**\s*[:.\-–—]?\s*(.*)$", re.I)
SHOT_FIELDS = ("composition", "lighting", "action", "blocking", "expression", "angle")   # what Step 13 lines may change
PROMPT_MAX = 2000                                           # one keyframe prompt (Studio's own are about 1-1.5 k)
REPLY_MAX = 200_000                                         # a pasted reply
_TRIM = {"action": 220, "composition": 220, "lighting": 140}


def shot_id(scene_id: str, n: int) -> str:
    """The id Step 18 uses for a shot: scene id and two-digit shot number, e.g. S001-01."""
    return f"{scene_id}-{int(n):02d}"


def _cut(text: Any, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 3].rsplit(" ", 1)[0] + "..."


def _shots(pd: Path) -> list[tuple[str, dict, dict]]:
    """(id, scene, shot) for every shot of the film, in order."""
    import shot_list
    out = []
    for sc in shot_list.load(pd).get("scenes") or []:
        for sh in sc.get("shots") or []:
            out.append((shot_id(str(sc.get("id") or ""), int(sh.get("n") or 0)), sc, sh))
    return out


def _context(slug: str, pd: Path) -> dict[str, Any]:
    from studio_app import keyframe_context
    return keyframe_context.load_keyframe_project_context(slug, pd)


def _kf_meta(pd: Path) -> dict[str, Any]:
    try:
        d = json.loads((pd / "keyframes_v2.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def brief(slug: str, pd: Path, step: int, title: str = "") -> str:
    """The chat's first message for Step 13 (shot descriptions) or Step 18 (keyframe prompts)."""
    if step not in STEPS:
        raise ValueError("prompt writing in the chat is for Step 13 or Step 18")
    shots = _shots(pd)
    if not shots:
        raise ValueError("this project has no shot list yet: make it in Step 13 first")
    import crew
    ctx = _context(slug, pd)
    rules = crew.read_rules(pd).get("body", "").strip()
    lines = [f'I am making the film "{title or slug}" in Pistachio\'s Studio. Help me write '
             + ("the keyframe image prompts (Step 18): each prompt becomes one still picture that is later animated."
                if step == step_numbers.KEYFRAMES else "the shot descriptions of the shot list (Step 13): composition, lighting and action of each shot."),
             "", "STYLE (Studio adds these words to every picture itself, so do not repeat them):",
             _cut(ctx.get("style_prefix"), 400)]
    if ctx.get("style_negatives"):
        lines.append("Never show: " + _cut(ctx["style_negatives"], 200))
    if rules:
        lines += ["", "WORLD RULES:", _cut(rules, 1200)]
    cast = ctx.get("cast_profiles") or {}
    if cast:
        lines += ["", "CHARACTERS (describe each one exactly like this, every time they appear):"]
        lines += [f"- {p.get('name') or k}: {_cut(p.get('token'), 320)}" for k, p in cast.items() if isinstance(p, dict)]
    sets = ctx.get("locations") or {}
    if sets:
        lines += ["", "SETS:"] + [f"- {p.get('name') or k}: {_cut(p.get('token'), 220)}" for k, p in sets.items() if isinstance(p, dict)]
    props = ctx.get("props_map") or {}
    if props:
        lines += ["", "PROPS:"] + [f"- {p.get('name') or k}: {_cut(p.get('token'), 140)}" for k, p in list(props.items())[:30] if isinstance(p, dict)]
    lines += ["", f"SHOTS ({len(shots)} in {len({s[1].get('id') for s in shots})} scenes). Each line: [id] camera, length | who | props | what happens | framing"]
    last_scene = None
    for sid, sc, sh in shots:
        if sc.get("id") != last_scene:
            last_scene = sc.get("id")
            lines.append(f"{sc.get('id')}: {sc.get('heading', '')}")
        cam = f"{sh.get('type', '')} {sh.get('lens_mm', '')}mm {sh.get('height', '')} {sh.get('movement', '')}, {sh.get('seconds', '')}s"
        lines.append(f"[{sid}] {cam} | {', '.join(sh.get('characters') or []) or 'nobody'} | {', '.join(sh.get('props') or []) or '-'}"
                     f" | {_cut(sh.get('action'), _TRIM['action'])} | {_cut(sh.get('composition'), _TRIM['composition'])}")
    lines += ["", "HOW TO ANSWER: whenever I ask for " + ("prompts" if step == step_numbers.KEYFRAMES else "shot descriptions")
              + ", write one line per shot in exactly this form, with nothing else on the line, so Studio can read it back:"]
    if step == step_numbers.KEYFRAMES:
        lines += ["[S001-01] the prompt",
                  "A keyframe prompt describes one frozen moment: who is in frame and their pose and expression, the setting, "
                  "the framing and lens, and the light. 40 to 90 words. No camera movement, sound, dialogue or style words."]
    else:
        lines += ["[S001-01] Composition: ... | Lighting: ... | Action: ...",
                  "Leave out a field to keep it as it is. You may also give Blocking:, Expression: or Angle:."]
    lines += ["", "First reply with one line only: the number of shots and scenes you see. Then wait for my requests."]
    return "\n".join(lines)


def _parse_fields(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in re.split(r"\s+\|\s+", text.replace("**", "")):     # markdown bold around a label ("**Lighting:**")
        m = re.match(r"\s*([A-Za-z]+)\s*:\s*(.+)$", part.strip())
        if m and m.group(1).lower() in SHOT_FIELDS and m.group(2).strip():
            out[m.group(1).lower()] = " ".join(m.group(2).split())[:600]
    return out


def parse_reply(text: str, step: int) -> list[tuple[str, Any]]:
    """[(shot id, prompt text or {field: text})] from a pasted chat reply, in order; a later line for the same shot wins.
    Lines without a shot id are ignored (the model's own remarks)."""
    found: dict[str, Any] = {}
    for line in str(text or "")[:REPLY_MAX].splitlines():
        m = SHOT_ID_RE.match(line)
        if not m:
            continue
        sid, body = m.group(1).upper(), m.group(2).strip().strip("*").strip()
        if not body:
            continue
        if step == step_numbers.KEYFRAMES:
            found[sid] = " ".join(body.split())[:PROMPT_MAX]
        else:
            fields = _parse_fields(body)
            if fields:
                found[sid] = fields
    return list(found.items())


def apply(slug: str, pd: Path, step: int, text: str, dry_run: bool = False) -> dict[str, Any]:
    """Put a pasted chat reply into the shots. Returns {"applied": [{"id", "before", "after"}], "skipped": [{"id", "why"}],
    "dry_run"}. Nothing is written when dry_run is true."""
    if step not in STEPS:
        raise ValueError("prompt writing in the chat is for Step 13 or Step 18")
    items = parse_reply(text, step)
    if not items:
        raise ValueError("no shot lines found: each line must start with a shot id such as [S001-01]")
    known = {sid: (sc, sh) for sid, sc, sh in _shots(pd)}
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    if step == step_numbers.KEYFRAMES:
        meta = _kf_meta(pd)
        prompts = dict(meta.get("prompts") or {})
        locked = {str(x) for x in (meta.get("locked") or [])}
        style = str(_context(slug, pd).get("style_prefix") or "").strip().rstrip(",. ")
        for sid, body in items:
            if sid not in known:
                skipped.append({"id": sid, "why": "no such shot in the shot list"})
            elif sid in locked:
                skipped.append({"id": sid, "why": "keyframe is locked"})
            else:
                new = body if not style or body.lower().startswith(style.lower()) else f"{style}, {body}"
                applied.append({"id": sid, "before": prompts.get(sid, ""), "after": new})
        if applied and not dry_run:
            edited = {str(x) for x in (meta.get("user_edited") or [])}
            for a in applied:
                prompts[a["id"]] = a["after"]
                edited.add(a["id"])
            meta["prompts"] = prompts
            meta["user_edited"] = sorted(edited)
            path = pd / "keyframes_v2.json"
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            tmp.replace(path)
    else:
        import continuity_sync
        import shot_list
        for sid, fields in items:
            if sid not in known:
                skipped.append({"id": sid, "why": "no such shot in the shot list"})
                continue
            sc, sh = known[sid]
            before = {k: sh.get(k, "") for k in fields}
            if dry_run:
                applied.append({"id": sid, "before": before, "after": fields})
                continue
            try:
                shot_list.edit_shot(pd, str(sc["id"]), int(sh["n"]), fields)
            except (shot_list.ShotListError, ValueError) as e:
                skipped.append({"id": sid, "why": str(e)})
                continue
            applied.append({"id": sid, "before": before, "after": fields})
            # as the Step 13 editor does (/api/shot_edit): pass the edit on to that shot's unlocked Step 18 keyframe prompt
            try:
                continuity_sync.sync_shot_edit(pd, slug, scene_id=str(sc["id"]), shot_n=int(sh["n"]), fields=fields)
            except Exception as e:      # noqa: BLE001 - the shot is saved; say its keyframe prompt did not follow
                applied[-1]["note"] = f"saved, but its Step 18 prompt was not updated ({e})"
    return {"applied": applied, "skipped": skipped, "dry_run": bool(dry_run), "step": step}
