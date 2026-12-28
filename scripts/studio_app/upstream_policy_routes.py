"""Approve & Next (see upstream_policy.py).

POST /api/v2_step_approved {project, step}
     The user approved `step`. In this order:
       1. the step and every earlier step still in the sync queue are done (nothing behind it stays flagged);
       2. the step's forward cascade runs (workflow_sync.auto_cascade_sync, never back into earlier steps), then the
          changes made in this step (and in earlier steps) that waited for an approval reach the later steps that use
          them (upstream_policy.apply_approved);
       3. the later steps that use the step's data are put in the queue for a look;
       4. the step's own approval is recorded (the screenplay, the continuity book) and the step is locked: from now on
          only the user changes it (step_lock.py).
     Returns {"queue", "updated_steps", "preserved", "held_back", "applied", "cascade", "locks", "note"}.
"""
from __future__ import annotations

from layout import project_dir as pdir

from . import step_numbers, upstream_policy
import step_lock

from .api import Request, route
from .common import PlanError


def _record_approval(slug: str, step: int) -> str:
    """The approval other steps ask for: Step 08's (shots are written only from an approved script) and Step 09's. The
    page's Approve & Next never recorded the script's, so its lock was never on. Returns why it could not be, or ""."""
    from .api import dispatch
    call = {step_numbers.SCREENPLAY: ("/api/screenplay_edit", {"project": slug, "action": "approve"}),
            step_numbers.CONTINUITY: ("/api/continuity_approve", {"project": slug})}.get(step)
    if call is None:
        return ""
    code, out = dispatch("POST", call[0], Request(body=call[1]))
    return "" if code == 200 else str(out.get("error") or "")


@route("POST", "/api/v2_step_approved")
def _v2_step_approved(r: Request):
    from . import step_lock_routes, workflow_sync

    slug = str(r.body.get("project") or "").strip()
    step = upstream_policy.step_number(r.body.get("step"))
    if not slug or not step:
        raise PlanError(f"project and step (1-{step_numbers.LAST}) are required")
    pd = pdir(slug, "book")
    if not pd.is_dir():
        raise PlanError(f"no project {slug!r}")

    workflow_sync.approve_through(pd, slug, step)
    with upstream_policy.approving(step):
        # the cascade rebuilds unlocked keyframe prompts first; the user's own waiting edits then go on top of them
        cascade = workflow_sync.auto_cascade_sync(pd, slug, step)
        applied = upstream_policy.apply_approved(pd, slug, step)
        queue = workflow_sync.record_modification(
            pd, slug, step, f"Step {step:02d} approved — check the steps that use it", origin_step=step)
    note = _record_approval(slug, step)
    step_lock.lock(pd, step)
    from . import film_run
    checked = film_run.after_approval(pd, slug, step)
    updated = list(applied["updated_steps"])
    if cascade.get("keyframes_updated"):
        updated.append(f"Step {step_numbers.KEYFRAMES:02d} (Storyboard Keyframes: {cascade['keyframes_updated']} prompt(s) rebuilt)")
    if not queue.get("items"):
        queue = workflow_sync.load_queue(pd)
    return {
        "status": "ok",
        "step": step,
        "queue": queue,
        "updated_steps": updated,
        "preserved": applied["preserved"],
        "held_back": applied["held_back"] + list(cascade.get("held_back") or []),
        "applied": applied["applied"],
        "note": note,
        "check": checked,
        **step_lock_routes.view(pd),
        "cascade": {k: cascade.get(k) for k in ("downstream_steps", "keyframes_updated", "ai_steps_needed")},
    }
