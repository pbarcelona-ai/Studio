"""Studio workflow sync queue and step dependency tracker.

Tracks whenever a user modifies a step after later work already exists (the later steps are
queued when the step is approved; a later step never queues an earlier one), persists the ordered queue of steps that must be re-run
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
import re
import time
from pathlib import Path
from typing import Any

from studio_app import step_numbers, upstream_policy

log = logging.getLogger("studio.workflow_sync")

_ACTIONS: dict[int, str] = {   # what the sync banner asks the user to do in each step
    1: "Save or re-ingest your updated story source in Step 01",
    2: "Click '💾 Apply Style to Book' in Step 02",
    3: "Confirm your compute settings in Step 03",
    4: "Review and save chapter splits in Step 04",
    5: "Regenerate Coverage & Logline in Step 05",
    6: "Confirm and save Format & Runtime Scope in Step 06",
    7: "Regenerate, sync from screenplay, or save Story Outline & Beat Sheet in Step 07",
    8: "Update or regenerate the Screenplay in Step 08",
    9: "Click '💾 Save Continuity' or 'Rebuild Continuity Book' in Step 09",
    10: "Click 'Pull from Script' or '💾 Save' on an edited prop or backdrop in Step 10",
    11: "Click '🔄 Sync from Continuity', '📷 Import Photo', or '💾 Save' on a character in Step 11",
    12: "Update affected Character Turnarounds in Step 12 by clicking '✨ Generate' / '↺ Re-roll', '🎨 Restyle', or '📷' upload on any character view",
    13: "Update affected Static Set Plates in Step 13 by clicking '🎨 Generate / Re-convert', '📷 Import Photo', or '📌 Set Baseline' on any set card",
    14: "Click 'Regenerate Shot List' or '💾 Save' on an edited shot in Step 14",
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


def _has_files(directory: Path, pattern: str = "*", min_bytes: int = 100) -> bool:
    if not directory.is_dir():
        return False
    return any(p.is_file() and p.stat().st_size >= min_bytes for p in directory.glob(pattern))


def step_has_existing_artifacts(pd: Path, slug: str, step: int) -> bool:
    """Return True if the project already has generated work on disk for `step`."""
    if step == 1:
        return (pd / "source_text.txt").is_file() or _has_files(pd / "source", "*", min_bytes=1)
    if step == 4:
        return (pd / "chapters.json").is_file() or _has_files(pd / "chapters", "*", min_bytes=1)
    if step == 5:
        return (pd / "readin" / "coverage.json").is_file()
    if step == 6:
        return (pd / "adaptation" / "adaptation.json").is_file()
    if step == 7:
        return (pd / "adaptation" / "adaptation.json").is_file() or (pd / "adaptation" / "treatment.md").is_file()
    if step == 8:
        return _has_files(pd / "screenplay", "scene-*.json", min_bytes=2)
    if step == 2:
        return (pd / "global_params.json").is_file()
    if step == 9:
        return (pd / f"{slug}.json").is_file() or (pd / "continuity.json").is_file()
    if step == 10:
        return (pd / "props_backdrops.json").is_file() or _has_files(pd / "assets" / "props", "*.png")
    if step == 11:
        import character_tokens
        try:
            return bool(character_tokens.list_characters(slug))
        except Exception:
            return (pd / "cast_lock.json").is_file()
    if step == 12:
        return _has_files(pd / "assets" / "turnarounds", "*.png")
    if step == 13:
        return _has_files(pd / "assets" / "sets", "*.png") or (pd / "sets_views.json").is_file()
    if step == 14:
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


_REVIEWED_RE = re.compile(r"^Reviewed Step \d{1,2}\b")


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
                        # a queue moved to today's step numbers before the notes moved with it: "Reviewed Step NN"
                        # always names the item's own step, so it is shown with the item's number
                        lt = it.get("last_tool")
                        if isinstance(lt, str):
                            it["last_tool"] = _REVIEWED_RE.sub(f"Reviewed Step {int(it['step']):02d}", lt)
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
    explicit_downstream: list[int] | None = None,
) -> dict[str, Any]:
    """Compute the merged transitive queue for a modification without writing to disk."""
    rules = DEPENDENCY_MAP.get(source_step, {"upstream": (), "downstream": ()})
    doc = load_queue(pd)

    prev_origin = int(doc.get("origin_step") or 0) if doc.get("active") else 0
    eff_origin = max(prev_origin, int(origin_step or source_step))

    req_downstream: list[int] = []
    if explicit_downstream is not None:
        req_downstream = [int(s) for s in explicit_downstream if source_step < int(s) <= step_numbers.LAST]
    else:
        for ds in rules["downstream"]:
            if step_has_existing_artifacts(pd, slug, ds):
                req_downstream.append(ds)
    if upstream_policy.forward_waits():
        req_downstream = []           # later steps are only marked once this step is approved

    existing_by_step: dict[int, dict[str, Any]] = {}
    for it in doc.get("items") or []:
        if isinstance(it, dict) and isinstance(it.get("step"), int):
            existing_by_step[int(it["step"])] = dict(it)

    to_add: list[tuple[int, str, str]] = []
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


def record_modification(
    pd: Path,
    slug: str,
    source_step: int,
    summary: str,
    *,
    origin_step: int | None = None,
    explicit_downstream: list[int] | None = None,
) -> dict[str, Any]:
    """Compute the later steps that need a look after a modification and persist them to disk."""
    doc = _compute_modification_queue(
        pd,
        slug,
        source_step,
        summary,
        origin_step=origin_step,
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


def approve_through(pd: Path, slug: str, step_num: int) -> dict[str, Any]:
    """Approve & Next on `step_num`: the pipeline moves forward in order, so this step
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


def auto_cascade_sync(
    pd: Path,
    slug: str,
    origin_step: int,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Deterministically propagate updates from `origin_step` to the later steps that depend on it."""
    import contextlib

    step = max(1, min(step_numbers.LAST, int(origin_step or 1)))
    dep = DEPENDENCY_MAP.get(step, {"upstream": (), "downstream": ()})
    downstream_steps = [
        int(st)
        for st in dep.get("downstream", ())
        if force or step_has_existing_artifacts(pd, slug, int(st))
    ]
    waiting: list[int] = []
    if upstream_policy.forward_waits():  # later steps follow when this step is approved
        waiting, downstream_steps = downstream_steps, []
    affected = sorted({step, *downstream_steps})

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
        5: "Coverage & Logline (AI)",
        7: "Story Outline (AI)",
        8: "Screenplay (AI)",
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
        "downstream": downstream_steps,
        "keyframes_updated": keyframes_updated,
        "ai_steps_needed": ai_steps_needed,
        "at": now_ts,
    }
    save_queue(pd, doc)

    return {
        "status": "ok",
        "origin_step": step,
        "downstream_steps": downstream_steps,
        "synced_steps": affected,
        "keyframes_updated": keyframes_updated,
        "ai_steps_needed": ai_steps_needed,
        "ai_sync_required": ai_req,
        "step_versions": versions,
        "held_back": held.get("held_back", []),
        "waiting_for_approval": waiting,
    }
