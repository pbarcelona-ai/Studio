"""Bi-directional Studio workflow sync queue and step dependency tracker.

Tracks whenever a user modifies an earlier or later step after downstream or upstream
work already exists, persists the exact ordered queue of steps that must be re-run
and approved in `<project>/workflow_sync_queue.json`, and enforces a two-phase
completion rule per step:
  1. ``needs_run``     -> User must go to that step and run its tool.
  2. ``needs_approve`` -> Tool finished; banner tells user to click the Approve button.
  3. ``done``          -> Approved; advances to the next required step until back at origin.

The queue clears ONLY when every required step has been both run AND approved.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from studio_app import step_numbers, upstream_policy

log = logging.getLogger("studio.workflow_sync")

_ACTIONS: dict[int, str] = {   # what the sync banner asks the user to do in each step
    1: "Save or re-ingest your updated story source in Step 01",
    2: "Review and save chapter splits in Step 02",
    3: "Regenerate Coverage & Logline in Step 03",
    4: "Confirm and save Format & Runtime Scope in Step 04",
    5: "Regenerate, sync from screenplay, or save Story Outline & Beat Sheet in Step 05",
    6: "Update or regenerate the Screenplay in Step 06",
    7: "Click '💾 Apply Style to Book' in Step 07",
    8: "Click '💾 Save Continuity' or 'Rebuild Continuity Book' in Step 08",
    9: "Click 'Pull from Script' or '💾 Save' on an edited prop or backdrop in Step 09",
    10: "Click '🔄 Sync from Book', '📷 Import Photo', or '💾 Save' on a character in Step 10",
    11: "Update affected Character Turnarounds in Step 11 by clicking '✨ Generate' / '↺ Re-roll', '🎨 Restyle', or '📷' upload on any character view",
    12: "Update affected Static Set Plates in Step 12 by clicking '🎨 Generate / Re-convert', '📷 Import Photo', or '📌 Set Baseline' on any set card",
    13: "Click 'Regenerate Shot List' or '💾 Save' on an edited shot in Step 13",
    14: "Confirm your compute settings in Step 14",
    15: "Review and save Voice Casting in Step 15",
    16: "Re-render affected Spoken Dialogue lines in Step 16",
    17: "Re-render affected Score or Foley SFX cues in Step 17",
    18: "Click 'Sync Scene/All Prompts' and re-render affected Keyframes in Step 18",
    19: "Re-synthesize affected Video Clips in Step 19",
    20: "Re-run Polish / Lip-Sync on updated clips in Step 20",
    21: "Rebuild the Sequence Timeline in Step 21",
    22: "Re-render the Master Audio Stem Mix in Step 22",
    23: "Re-export your final Premiere video in Step 23",
}

STEP_CATALOG: dict[int, dict[str, str]] = {
    num: {"short": short, "title": ttl, "action": _ACTIONS[num]} for num, _id, short, ttl, _ph in step_numbers.STEPS
}

# Dependency map: when `source_step` is modified, which earlier (`upstream`) and later (`downstream`)
# steps must be re-run (downstream steps are automatically filtered to steps already built on disk).
_S = step_numbers
DEPENDENCY_MAP: dict[int, dict[str, tuple[int, ...]]] = {
    _S.INGEST: {"upstream": (), "downstream": (_S.CHAPTERS, _S.COVERAGE, _S.OUTLINE, _S.SCREENPLAY, _S.CONTINUITY, _S.PROPS, _S.CAST, _S.TURNAROUNDS, _S.SETS, _S.SHOTS, _S.DIALOGUE, _S.SCORE, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.MIX, _S.PREMIERE)},
    _S.CHAPTERS: {"upstream": (), "downstream": (_S.COVERAGE, _S.OUTLINE, _S.SCREENPLAY, _S.CONTINUITY, _S.SHOTS, _S.DIALOGUE, _S.SCORE, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.COVERAGE: {"upstream": (), "downstream": (_S.OUTLINE, _S.SCREENPLAY, _S.CONTINUITY, _S.SHOTS, _S.KEYFRAMES)},
    _S.SCOPE: {"upstream": (), "downstream": (_S.OUTLINE, _S.SCREENPLAY, _S.SHOTS, _S.KEYFRAMES)},
    _S.OUTLINE: {"upstream": (), "downstream": (_S.SCREENPLAY, _S.CONTINUITY, _S.SETS, _S.SHOTS, _S.DIALOGUE, _S.SCORE, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.SCREENPLAY: {"upstream": (_S.OUTLINE,), "downstream": (_S.CONTINUITY, _S.PROPS, _S.CAST, _S.SETS, _S.SHOTS, _S.VOICES, _S.DIALOGUE, _S.SCORE, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.MIX, _S.PREMIERE)},
    _S.STYLE: {"upstream": (), "downstream": (_S.CONTINUITY, _S.PROPS, _S.CAST, _S.TURNAROUNDS, _S.SETS, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.CONTINUITY: {"upstream": (), "downstream": (_S.PROPS, _S.CAST, _S.TURNAROUNDS, _S.SETS, _S.SHOTS, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.PROPS: {"upstream": (_S.CONTINUITY,), "downstream": (_S.SHOTS, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.CAST: {"upstream": (_S.CONTINUITY,), "downstream": (_S.TURNAROUNDS, _S.SHOTS, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.TURNAROUNDS: {"upstream": (_S.CAST,), "downstream": (_S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.SETS: {"upstream": (_S.CONTINUITY,), "downstream": (_S.SHOTS, _S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.SHOTS: {"upstream": (_S.CONTINUITY,), "downstream": (_S.KEYFRAMES, _S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.VOICES: {"upstream": (), "downstream": (_S.DIALOGUE, _S.MIX, _S.PREMIERE)},
    _S.DIALOGUE: {"upstream": (_S.SCREENPLAY,), "downstream": (_S.TIMELINE, _S.MIX, _S.PREMIERE)},
    _S.SCORE: {"upstream": (_S.CONTINUITY,), "downstream": (_S.MIX, _S.PREMIERE)},
    _S.KEYFRAMES: {"upstream": (_S.SHOTS,), "downstream": (_S.VIDEO, _S.TIMELINE, _S.PREMIERE)},
    _S.VIDEO: {"upstream": (_S.KEYFRAMES,), "downstream": (_S.POLISH, _S.TIMELINE, _S.PREMIERE)},
    _S.POLISH: {"upstream": (), "downstream": (_S.TIMELINE, _S.PREMIERE)},
    _S.TIMELINE: {"upstream": (), "downstream": (_S.MIX, _S.PREMIERE)},
    _S.MIX: {"upstream": (), "downstream": (_S.PREMIERE,)},
}


def resolve_transitive_upstream(
    pd: Path,
    slug: str,
    seed_steps: list[int],
    source_step: int,
) -> tuple[list[int], dict[int, int]]:
    """Expand upstream dependencies transitively (e.g. 18 -> 13 -> 8).

    Returns ``(sorted_upstream_steps, child_by_parent_step)`` where ``child_by_parent_step[8] = 13``
    explains *why* Step 8 was pulled in (Step 13 depends on Step 8).
    """
    visited: set[int] = set()
    child_by_parent: dict[int, int] = {}
    queue: list[int] = []
    for s in seed_steps:
        si = int(s)
        if 1 <= si < source_step and si not in visited:
            visited.add(si)
            queue.append(si)

    while queue:
        cur = queue.pop(0)
        for parent in DEPENDENCY_MAP.get(cur, {}).get("upstream", ()):
            pi = int(parent)
            if 1 <= pi < cur and pi not in visited:
                if step_has_existing_artifacts(pd, slug, pi):
                    visited.add(pi)
                    child_by_parent[pi] = cur
                    queue.append(pi)

    return sorted(visited), child_by_parent


def format_action_plan(items: list[dict[str, Any]], origin_step: int) -> dict[str, Any]:
    """Build a human-readable ordered roadmap listing every step the user must perform and approve."""
    pending = [it for it in items if isinstance(it, dict) and it.get("status") != "done"]
    if not pending:
        return {"plan_chain": "", "plan_lines": []}
    chain = " ➔ ".join(f"Step {int(it['step']):02d} ({it['title']})" for it in pending)
    lines: list[str] = []
    for idx, it in enumerate(pending, start=1):
        st_num = int(it["step"])
        dep_note = str(it.get("dep_note") or "").strip()
        prefix = "Return to " if st_num == origin_step and idx == len(pending) and len(pending) > 1 else ""
        why = f" [{dep_note}]" if dep_note else ""
        lines.append(
            f"{idx}. {prefix}Step {st_num:02d} ({it['title']}){why}: {it['action']}, then click Approve & Next."
        )
    return {"plan_chain": chain, "plan_lines": lines}


def _has_files(directory: Path, pattern: str = "*", min_bytes: int = 100) -> bool:
    if not directory.is_dir():
        return False
    return any(p.is_file() and p.stat().st_size >= min_bytes for p in directory.glob(pattern))


def step_has_existing_artifacts(pd: Path, slug: str, step: int) -> bool:
    """Return True if the project already has generated work on disk for `step`."""
    if step == 1:
        return (pd / "source_text.txt").is_file() or _has_files(pd / "source", "*", min_bytes=1)
    if step == 2:
        return (pd / "chapters.json").is_file() or _has_files(pd / "chapters", "*", min_bytes=1)
    if step == 3:
        return (pd / "readin" / "coverage.json").is_file()
    if step == 4:
        return (pd / "adaptation" / "adaptation.json").is_file()
    if step == 5:
        return (pd / "adaptation" / "adaptation.json").is_file() or (pd / "adaptation" / "treatment.md").is_file()
    if step == 6:
        return _has_files(pd / "screenplay", "scene-*.json", min_bytes=2)
    if step == 7:
        return (pd / "global_params.json").is_file()
    if step == 8:
        return (pd / f"{slug}.json").is_file() or (pd / "continuity.json").is_file()
    if step == 9:
        return (pd / "props_backdrops.json").is_file() or _has_files(pd / "assets" / "props", "*.png")
    if step == 10:
        import character_tokens
        try:
            return bool(character_tokens.list_characters(slug))
        except Exception:
            return (pd / "cast_lock.json").is_file()
    if step == 11:
        return _has_files(pd / "assets" / "turnarounds", "*.png")
    if step == 12:
        return _has_files(pd / "assets" / "sets", "*.png") or (pd / "sets_views.json").is_file()
    if step == 13:
        return (pd / "shots" / "shotlist.json").is_file()
    if step == 15:
        return (pd / "voice_cast.json").is_file()
    if step == 16:
        return _has_files(pd / "audio" / "dialogue", "*.wav")
    if step == 17:
        return _has_files(pd / "audio" / "foley", "*.wav") or _has_files(pd / "audio" / "score", "*.wav")
    if step == 18:
        return _has_files(pd / "keyframes", "*.png")
    if step == 19:
        return _has_files(pd / "videos", "*.mp4") or _has_files(pd / "clips", "*.mp4")
    if step == 20:
        return _has_files(pd / "polish", "*.mp4")
    if step == 21:
        return (pd / "edit" / "timeline.json").is_file() or _has_files(pd / "edit", "*.mp4")
    if step == 22:
        return _has_files(pd / "audio" / "mix", "*.wav") or (pd / "audio" / "master_mix.wav").is_file()
    if step == 23:
        return _has_files(pd / "exports", "*.mp4")
    return False


def _queue_path(pd: Path) -> Path:
    return pd / "workflow_sync_queue.json"


def _empty_queue() -> dict[str, Any]:
    return {
        "active": False,
        "origin_step": 0,
        "change_summary": "",
        "updated_at": 0,
        "items": [],
    }


def load_queue(pd: Path) -> dict[str, Any]:
    p = _queue_path(pd)
    if p.is_file():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and isinstance(doc.get("items"), list):
                # Keep action instructions in sync with latest STEP_CATALOG button labels
                for it in doc["items"]:
                    if isinstance(it, dict) and it.get("step") is not None:
                        meta = STEP_CATALOG.get(int(it["step"]))
                        if meta:
                            it["action"] = meta["action"]
                            it["title"] = meta["title"]
                            it["short"] = meta["short"]
                return doc
        except Exception as e:
            log.debug("workflow_sync_queue.json read failed: %s", e)
    return _empty_queue()


def save_queue(pd: Path, doc: dict[str, Any]) -> dict[str, Any]:
    pd.mkdir(parents=True, exist_ok=True)
    doc["updated_at"] = int(time.time())
    pending = [it for it in (doc.get("items") or []) if isinstance(it, dict) and it.get("status") != "done"]
    doc["active"] = bool(pending)
    if not doc["active"]:
        doc["items"] = []
    _queue_path(pd).write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return doc


def _make_item(step: int, reason: str, *, direction: str) -> dict[str, Any]:
    meta = STEP_CATALOG.get(step, {"short": f"{step:02d}", "title": f"Step {step:02d}", "action": f"Re-run Step {step:02d}"})
    return {
        "step": step,
        "short": meta["short"],
        "title": meta["title"],
        "action": meta["action"],
        "reason": reason,
        "direction": direction,
        "status": "needs_run",
    }


def _compute_modification_queue(
    pd: Path,
    slug: str,
    source_step: int,
    summary: str,
    *,
    origin_step: int | None = None,
    include_upstream: bool = False,
    explicit_upstream: list[int] | None = None,
    explicit_downstream: list[int] | None = None,
) -> dict[str, Any]:
    """Compute the merged transitive queue for a modification without writing to disk."""
    rules = DEPENDENCY_MAP.get(source_step, {"upstream": (), "downstream": ()})
    doc = load_queue(pd)

    prev_origin = int(doc.get("origin_step") or 0) if doc.get("active") else 0
    eff_origin = max(prev_origin, int(origin_step or source_step))

    seed_upstream: list[int] = []
    if explicit_upstream is not None:
        seed_upstream = [int(s) for s in explicit_upstream if 1 <= int(s) < source_step]
    elif include_upstream:
        for us in rules["upstream"]:
            if step_has_existing_artifacts(pd, slug, us):
                seed_upstream.append(us)

    if not upstream_policy.enabled():
        seed_upstream = []            # BiDir Helper off: a later step never puts an earlier step in the queue

    # Always expand upstream transitively (e.g. 18 -> 13 -> 8)
    req_upstream, child_by_parent = resolve_transitive_upstream(pd, slug, seed_upstream, source_step)

    req_downstream: list[int] = []
    if explicit_downstream is not None:
        req_downstream = [int(s) for s in explicit_downstream if source_step < int(s) <= step_numbers.LAST]
    else:
        for ds in rules["downstream"]:
            if step_has_existing_artifacts(pd, slug, ds):
                req_downstream.append(ds)
    if upstream_policy.forward_waits():
        req_downstream = []           # BiDir Helper off: later steps are only marked once this step is approved

    existing_by_step: dict[int, dict[str, Any]] = {}
    for it in doc.get("items") or []:
        if isinstance(it, dict) and isinstance(it.get("step"), int):
            existing_by_step[int(it["step"])] = dict(it)

    # Prevent infinite ping-pong loops (e.g. Step 8 -> Step 10 -> Step 8):
    # During an active sync pass, never re-open any upstream step (< source_step)
    # that is already done OR when source_step itself is already in the active queue.
    if doc.get("active"):
        if source_step in existing_by_step:
            req_upstream = []
        else:
            req_upstream = [
                us for us in req_upstream
                if (existing_by_step.get(us) or {}).get("status") != "done"
            ]

    to_add: list[tuple[int, str, str]] = []
    for us in req_upstream:
        dep_child = child_by_parent.get(us)
        note = f"Step {dep_child:02d} depends on Step {us:02d}" if dep_child else f"Required upstream of Step {source_step:02d}"
        to_add.append((us, "upstream", note))
    if req_upstream and source_step not in req_downstream:
        to_add.append((source_step, "return", f"Return to where you made the change (Step {source_step:02d})"))
    for ds in req_downstream:
        to_add.append((ds, "downstream", f"Depends on Step {source_step:02d}"))

    if not to_add:
        return doc

    clean_summary = str(summary or f"Modified Step {source_step:02d}").strip()
    for st_num, direction, dep_note in to_add:
        prev = existing_by_step.get(st_num)
        if prev is None or prev.get("status") == "done":
            item = _make_item(st_num, clean_summary, direction=direction)
            item["dep_note"] = dep_note
            existing_by_step[st_num] = item
        else:
            prev["status"] = "needs_run"
            prev["reason"] = clean_summary
            if dep_note:
                prev["dep_note"] = dep_note

    sorted_items = [existing_by_step[k] for k in sorted(existing_by_step.keys())]
    doc["active"] = any(it.get("status") != "done" for it in sorted_items)
    doc["origin_step"] = eff_origin
    doc["change_summary"] = clean_summary
    doc["items"] = sorted_items
    return doc


def preview_modification(
    pd: Path,
    slug: str,
    source_step: int,
    summary: str,
    *,
    origin_step: int | None = None,
    include_upstream: bool = False,
    explicit_upstream: list[int] | None = None,
    explicit_downstream: list[int] | None = None,
) -> dict[str, Any]:
    """Read-only preview of the full transitive step chain & roadmap for the popup dialog."""
    doc = _compute_modification_queue(
        pd,
        slug,
        source_step,
        summary,
        origin_step=origin_step,
        include_upstream=include_upstream,
        explicit_upstream=explicit_upstream,
        explicit_downstream=explicit_downstream,
    )
    plan = format_action_plan(doc.get("items") or [], int(doc.get("origin_step") or source_step))
    return {"queue": doc, **plan}


def record_modification(
    pd: Path,
    slug: str,
    source_step: int,
    summary: str,
    *,
    origin_step: int | None = None,
    include_upstream: bool = False,
    explicit_upstream: list[int] | None = None,
    explicit_downstream: list[int] | None = None,
) -> dict[str, Any]:
    """Compute required transitive upstream & downstream steps after a modification and persist to disk."""
    doc = _compute_modification_queue(
        pd,
        slug,
        source_step,
        summary,
        origin_step=origin_step,
        include_upstream=include_upstream,
        explicit_upstream=explicit_upstream,
        explicit_downstream=explicit_downstream,
    )
    if not doc.get("items"):
        return doc
    return save_queue(pd, doc)


def mark_tool_performed(pd: Path, slug: str, step_num: int, tool_label: str = "") -> dict[str, Any]:
    """Transition a queued step from `needs_run` -> `needs_approve` once the user runs its required tool."""
    doc = load_queue(pd)
    if not doc.get("active"):
        return doc
    changed = False
    for it in doc.get("items") or []:
        if isinstance(it, dict) and int(it.get("step") or 0) == int(step_num):
            if it.get("status") == "needs_run":
                it["status"] = "needs_approve"
                if tool_label:
                    it["last_tool"] = tool_label
                changed = True
            break
    return save_queue(pd, doc) if changed else doc


def approve_step(pd: Path, slug: str, step_num: int) -> dict[str, Any]:
    """Mark a queued step as `done` when the user clicks Approve & Next.

    Pressing Approve & Next is an explicit user approval: whether the step was
    `needs_run` (user reviewed and no discrete edit was needed) or `needs_approve`,
    mark it `done`, clear any AI-sync badge for it, and advance without triggering
    any new bidirectional cascade.
    """
    doc = load_queue(pd)
    if not doc.get("active"):
        return {"queue": doc, "advanced": False, "blocked_needs_run": False, "completed": False, "next_step": 0}

    advanced = False
    origin_step = int(doc.get("origin_step") or 0)

    for it in doc.get("items") or []:
        if isinstance(it, dict) and int(it.get("step") or 0) == int(step_num):
            if str(it.get("status") or "needs_run") != "done":
                it["status"] = "done"
                advanced = True
            break

    ai_req = doc.get("ai_sync_required")
    if isinstance(ai_req, dict) and str(int(step_num)) in ai_req:
        ai_req.pop(str(int(step_num)), None)
        advanced = True

    pending = [it for it in (doc.get("items") or []) if isinstance(it, dict) and it.get("status") != "done"]
    completed = advanced and len(pending) == 0
    if completed:
        doc["active"] = False

    if advanced:
        doc = save_queue(pd, doc)

    next_step = int(pending[0]["step"]) if pending else (origin_step if completed else 0)
    return {
        "queue": doc,
        "advanced": advanced,
        "blocked_needs_run": False,
        "required_action": "",
        "completed": completed,
        "next_step": next_step,
        "origin_step": origin_step,
    }


def approve_through(pd: Path, slug: str, step_num: int) -> dict[str, Any]:
    """Approve & Next on `step_num` while the BiDir Helper is off: the pipeline moves forward in order, so this step
    and every earlier step still in the queue are done (an earlier step never stays flagged behind a later approval)."""
    doc = load_queue(pd)
    changed = False
    for it in doc.get("items") or []:
        if isinstance(it, dict) and 0 < int(it.get("step") or 0) <= int(step_num) and it.get("status") != "done":
            it["status"] = "done"
            changed = True
    ai_req = doc.get("ai_sync_required")
    if isinstance(ai_req, dict):
        for k in [k for k in ai_req if str(k).isdigit() and int(k) <= int(step_num)]:
            ai_req.pop(k, None)
            changed = True
    return save_queue(pd, doc) if changed else doc


def summarize_banner_state(doc: dict[str, Any], current_step: int) -> dict[str, Any]:
    """Compute exact user-facing top-banner instructions for the current step."""
    items = [it for it in (doc.get("items") or []) if isinstance(it, dict)]
    pending = [it for it in items if it.get("status") != "done"]
    if not doc.get("active") or not pending:
        return {"active": False}

    target = pending[0]
    t_step = int(target["step"])
    t_status = str(target.get("status") or "needs_run")
    done_count = len(items) - len(pending)
    origin_step = int(doc.get("origin_step") or t_step)
    origin_meta = STEP_CATALOG.get(origin_step, {"short": f"{origin_step:02d}", "title": f"Step {origin_step:02d}"})

    # If the user is currently on a later pending step that is already `needs_approve`, honor that step too
    cur_item = next((it for it in pending if int(it["step"]) == int(current_step)), None)
    if cur_item is not None and int(cur_item["step"]) == t_step:
        if t_status == "needs_approve":
            next_after = pending[1] if len(pending) > 1 else None
            next_desc = (
                f"Step {next_after['step']:02d} ({next_after['title']})"
                if next_after
                else f"complete sync & return to Step {origin_step:02d} ({origin_meta['title']})"
            )
            return {
                "active": True,
                "phase": "needs_approve",
                "target_step": t_step,
                "origin_step": origin_step,
                "progress_text": f"Step {done_count + 1} of {len(items)}",
                "headline": f"✅ Step {t_step:02d} ({target['title']}) Updated — Click the Approval Button!",
                "instruction": f"Scroll down and click the 'Approve & Next' button at the bottom of Step {t_step:02d} to proceed to {next_desc}.",
                "reason": str(target.get("reason") or doc.get("change_summary") or ""),
                "items": items,
            }
        return {
            "active": True,
            "phase": "needs_run",
            "target_step": t_step,
            "origin_step": origin_step,
            "progress_text": f"Step {done_count + 1} of {len(items)}",
            "headline": f"⚡ Action Required on Step {t_step:02d}: {target['title']}",
            "instruction": f"{target['action']}. Once finished, click the Approval button at the bottom to move to the next required step.",
            "reason": str(target.get("reason") or doc.get("change_summary") or ""),
            "items": items,
        }

    return {
        "active": True,
        "phase": "go_to_step",
        "target_step": t_step,
        "origin_step": origin_step,
        "progress_text": f"Step {done_count + 1} of {len(items)}",
        "headline": f"🔄 Bi-Directional Update Required — Go to Step {t_step:02d} ({target['title']})",
        "instruction": f"Because of '{doc.get('change_summary') or target.get('reason')}', go to Step {t_step:02d} ({target['title']}), {target['action'].lower()}, and then click the Approval button to work back to Step {origin_step:02d}.",
        "reason": str(target.get("reason") or doc.get("change_summary") or ""),
        "items": items,
    }


def auto_cascade_sync(
    pd: Path,
    slug: str,
    origin_step: int,
    *,
    force: bool = False,
    include_bidirectional: bool = True,
) -> dict[str, Any]:
    """Deterministically propagate updates from `origin_step` to all dependent upstream and downstream steps."""
    import contextlib

    step = max(1, min(step_numbers.LAST, int(origin_step or 1)))
    dep = DEPENDENCY_MAP.get(step, {"upstream": (), "downstream": ()})
    if not upstream_policy.enabled():
        include_bidirectional = False  # BiDir Helper off: never cascade back into earlier steps
    if include_bidirectional:
        upstream_steps, _ = resolve_transitive_upstream(pd, slug, list(dep.get("upstream", ())), step)
    else:
        upstream_steps = []
    downstream_steps = [
        int(st)
        for st in dep.get("downstream", ())
        if force or step_has_existing_artifacts(pd, slug, int(st))
    ]
    waiting: list[int] = []
    if upstream_policy.forward_waits():  # BiDir Helper off: later steps follow when this step is approved
        waiting, downstream_steps = downstream_steps, []
    affected = sorted({step, *upstream_steps, *downstream_steps})

    keyframes_updated = 0
    held: dict[str, Any] = {}
    if (step in (_S.STYLE, _S.CONTINUITY, _S.PROPS, _S.CAST, _S.TURNAROUNDS, _S.SETS, _S.SHOTS, _S.KEYFRAMES) or _S.KEYFRAMES in affected) \
            and upstream_policy.may_write(step, _S.KEYFRAMES, held, "its unlocked keyframe prompts were not rebuilt"):
        with contextlib.suppress(Exception):
            from studio_app import keyframe_context

            # Never your edited prompts: a step sync rebuilds only the prompts the builder made (Step 18's own
            # "Sync prompts" buttons ask before they replace yours).
            kf_res = keyframe_context.sync_unlocked_prompts(slug, pd, overwrite_user_edited=False)
            keyframes_updated = int(kf_res.get("updated") or 0)

    # Bump per-step sync versions in workflow_sync_queue.json so UI auto-reloads stale steps on entry
    ai_step_labels = {
        3: "Coverage & Logline (AI)",
        5: "Story Outline (AI)",
        6: "Screenplay (AI)",
        _S.CONTINUITY: "Continuity Book (AI)",
        _S.SHOTS: "Shot List (AI)",
    }
    ai_steps_needed = [
        {
            "step": st,
            "title": ai_step_labels[st],
            "reason": f"Step {step:02d} changed — click Sync & Rebuild in Step {st:02d} (uses AI)",
        }
        for st in affected
        if st > step and st in ai_step_labels
    ]

    doc = load_queue(pd)
    versions = doc.get("step_versions")
    if not isinstance(versions, dict):
        versions = {}
    now_ts = int(time.time() * 1000)
    for st in affected:
        versions[str(st)] = now_ts
    doc["step_versions"] = versions
    ai_req = doc.get("ai_sync_required")
    if not isinstance(ai_req, dict):
        ai_req = {}
    # Always clear the current step's own AI-sync banner once it is synced/approved
    ai_req.pop(str(step), None)
    for item in ai_steps_needed:
        ai_req[str(item["step"])] = item["reason"]
    doc["ai_sync_required"] = ai_req
    doc["last_auto_sync"] = {
        "origin_step": step,
        "upstream": upstream_steps,
        "downstream": downstream_steps,
        "keyframes_updated": keyframes_updated,
        "ai_steps_needed": ai_steps_needed,
        "at": now_ts,
    }
    save_queue(pd, doc)

    return {
        "status": "ok",
        "origin_step": step,
        "upstream_steps": upstream_steps,
        "downstream_steps": downstream_steps,
        "synced_steps": affected,
        "keyframes_updated": keyframes_updated,
        "ai_steps_needed": ai_steps_needed,
        "ai_sync_required": ai_req,
        "step_versions": versions,
        "held_back": held.get("held_back", []),
        "waiting_for_approval": waiting,
    }
