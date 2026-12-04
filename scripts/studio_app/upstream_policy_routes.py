"""The BiDir Helper's setting for the server, and Approve & Next while it is off (see upstream_policy.py).

GET  /api/bidir_helper                    {"enabled": bool}
POST /api/bidir_helper {enabled}          keep the setting the page's View menu shows; returns {"enabled": bool}
POST /api/v2_step_approved {project, step}
     The user approved `step` with the BiDir Helper off. In this order:
       1. the step and every earlier step still in the sync queue are done (nothing behind it stays flagged);
       2. the step's forward cascade runs (workflow_sync.auto_cascade_sync, never back into earlier steps), then the
          changes made in this step (and in earlier steps) that waited for an approval reach the later steps that use
          them (upstream_policy.apply_approved);
       3. the later steps that use the step's data are put in the queue for a look.
     Returns {"queue", "updated_steps", "preserved", "held_back", "applied", "cascade"}.
"""
from __future__ import annotations

from layout import project_dir as pdir

from . import upstream_policy
from .api import Request, route
from .common import PlanError


@route("GET", "/api/bidir_helper")
def _bidir_helper_get(r: Request):
    return {"enabled": upstream_policy.enabled()}


@route("POST", "/api/bidir_helper")
def _bidir_helper_set(r: Request):
    on = r.body.get("enabled")
    if not isinstance(on, bool):
        raise PlanError("enabled must be true or false")
    return {"enabled": upstream_policy.set_enabled(on)}


@route("POST", "/api/v2_step_approved")
def _v2_step_approved(r: Request):
    from . import step_numbers, workflow_sync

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
        cascade = workflow_sync.auto_cascade_sync(pd, slug, step, include_bidirectional=False)
        applied = upstream_policy.apply_approved(pd, slug, step)
        queue = workflow_sync.record_modification(
            pd, slug, step, f"Step {step:02d} approved — check the steps that use it", origin_step=step)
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
        "cascade": {k: cascade.get(k) for k in ("downstream_steps", "keyframes_updated", "ai_steps_needed")},
    }
