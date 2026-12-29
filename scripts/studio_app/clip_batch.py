"""Step 19: every clip of a film made by one background job of the Studio, not by a loop in the page.

POST /api/v2_video_render_all  {project, text_model?, async?}   all shots that are ready for a clip and have none yet

The 1-Click Autopilot ran this loop in the browser: the page asked for a clip, waited, then asked for the next. When the
Studio's tab was in the background, Edge slowed the page down or put it to sleep, and no new clip started until the user
looked at the tab again (gaps of 30 to 50 minutes between clips of 2 to 4). Here the Studio itself goes through the list,
so clips keep coming whatever the page does; the page only polls the job and shows its progress.

A shot is ready when it has a keyframe or makes its clip from text (as the page's _v2ClipReady), and it is skipped when its
clip exists, so a run that stopped carries on where it was. One shot that fails does not stop the others. Only one such job
runs per project: asking again while it runs returns the job that runs.
"""
from __future__ import annotations

import logging
import threading
from typing import Any

from layout import project_dir as pdir

from . import item_edits, render_jobs
from .api import Request, route
from .common import PlanError

log = logging.getLogger(__name__)

_LOCK = threading.Lock()
_RUNNING: dict[str, str] = {}          # project -> the job id of its clip run


def clip_queue(slug: str) -> tuple[list[str], int]:
    """(the shots that need a clip, in film order; how many are ready and have one already), as the Step 18 list says."""
    from . import routes_get

    data = routes_get._v2_keyframes(Request(query={"project": [slug]}, body={}))
    shots = [sh for sc in (data.get("scenes") or []) for sh in (sc.get("shots") or []) if isinstance(sh, dict)]
    ready = [sh for sh in shots if sh.get("has_image") or sh.get("clip_source") == "text"]
    out = {i for i, e in item_edits.load(pdir(slug, "book")).items() if (e.get("values") or {}).get("left_out")}     # the user goes on without them
    todo = [str(sh.get("id") or "") for sh in ready if not sh.get("has_video") and sh.get("id") and f"clip:{sh['id']}" not in out]
    return todo, len(ready) - len(todo)


def request_of(slug: str, shot: str, text_model: str = "", fresh: bool = False) -> dict[str, Any]:
    """What is asked of /api/v2_video_render for one clip: with the user's own motion prompt and model (film_items.py)."""
    pd, mine = pdir(slug, "book"), f"clip:{shot}"
    own = (item_edits.load(pd).get(mine) or {}).get("values") or {}
    body: dict[str, Any] = {"project": slug, "id": shot, "engine": own.get("model") or "auto", "text_model": text_model}
    if own.get("prompt"):
        body["prompt"] = own["prompt"]
    if "avoid" in own:
        body["negative_prompt"] = own["avoid"]
    return {**body, **({"fresh_seed": True} if fresh else {})}


def render_all(slug: str, text_model: str = "", stage: tuple[int, int] | None = None, fresh: bool = False) -> dict[str, Any]:
    """Make every missing clip of `slug`, one after the other. Returns {done, failed: [{id, error}], fallbacks: [{id, reason}],
    skipped, total}. Stop (the job's cancel) ends it between clips and stops the clip that is being made.
    stage: (from, to) of the page's bar when Make Full Film runs it (autopilot_run.py): the bar then names the clip too.
    fresh: with a new random start (a faulty clip is made again)."""
    from . import routes_post

    todo, skipped = clip_queue(slug)
    done: list[str] = []
    failed: list[dict[str, str]] = []
    fallbacks: list[dict[str, str]] = []
    for i, shot in enumerate(todo, start=1):
        render_jobs.check_cancelled()
        render_jobs.check_paused()
        if not stage:                       # its own job: the label names the clip (Wan2GP's own progress comes after it)
            render_jobs.set_label(f"Clip {i} of {len(todo)} ({shot})")
        else:                               # inside Make Full Film: the run keeps its name, its bar names the clip
            render_jobs.set_stage(stage[0] + round((stage[1] - stage[0]) * (i - 1) / len(todo)), f"Step 19: clip {i} of {len(todo)} ({shot})")
            render_jobs.log_line(f"  Animating {shot} ({i}/{len(todo)})…")
        try:
            res = routes_post._v2_video_render(Request(query={}, body=request_of(slug, shot, text_model, fresh)))
        except render_jobs.Cancelled:
            raise
        except Exception as e:  # noqa: BLE001  one shot that fails does not stop the film
            if render_jobs.is_cancelled():
                raise render_jobs.Cancelled("Cancelled") from e
            log.warning("clip %s of %s failed: %s", shot, slug, e)
            failed.append({"id": shot, "error": str(e) or type(e).__name__})
            continue
        done.append(shot)
        reason = str((res or {}).get("fallback_reason") or "") if isinstance(res, dict) else ""
        if reason:
            fallbacks.append({"id": shot, "reason": reason})
    if not stage:
        render_jobs.set_label(f"Made {len(done)} of {len(todo)} clips")
    return {"status": "ok", "done": done, "failed": failed, "fallbacks": fallbacks, "skipped": skipped, "total": len(todo)}


@route("POST", "/api/v2_video_render_all")
def _render_all(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    text_model = str(r.body.get("text_model") or "").strip()
    if not r.body.get("async"):
        return render_all(slug, text_model)
    with _LOCK:
        running = render_jobs.get_render_job(_RUNNING.get(slug, ""))
        if running and running.get("status") in ("queued", "running"):        # one clip run per project: never two at once
            jid = running["job_id"]
            return {"status": running["status"], "job_id": jid, "label": running["label"], "already_running": True,
                    "poll_url": f"/api/v2_render_job?id={jid}", "cancel_url": "/api/v2_render_job_cancel"}

        def run() -> dict[str, Any]:
            try:
                return render_all(slug, text_model)
            finally:
                with _LOCK:
                    if _RUNNING.get(slug) == job["job_id"]:
                        _RUNNING.pop(slug, None)

        job = render_jobs.submit_render_job(f"clips:{slug}", run)
        _RUNNING[slug] = job["job_id"]
    return job
