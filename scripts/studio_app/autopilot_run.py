"""Make Full Film (1-Click Autopilot): every step from Step 04 to Step 23 run by one background job of the Studio.

POST /api/v2_autopilot_run  {project, cfg, look_recipe?, writer?, text_model?}   starts it (or returns the run of that project)
GET  /api/v2_autopilot_run?project=                                              the run of that project, if there is one

The page used to run these steps itself: it asked for one picture, clip or step, waited, then asked for the next. When its tab
was in the background, Edge slowed it down or put it to sleep, and nothing new started until the user looked at the tab again
(gaps of 30 to 50 minutes between clips that take 2 to 4). Now the Studio goes through the steps, so the film keeps being made
whatever the page does. The page only shows the job: its stage (stage: {pct, text}) and its log (log: [lines]).

The steps and their rules are those of the page before (studio_v2.js launchV2AutopilotFilm), unchanged: each step calls the
same route with the same request, and what was not fatal there is not fatal here. Stop (the job's cancel) ends it between
steps and stops what runs now.

Each step is audited as its 🔍 Audit button does, with its fixes applied (auto_apply). Nothing waits for the user: every
finding the audit did not fix itself gets its recommended fix, the first option, the one ⚖️ Resolve Decisions selects
(a decision with no option keeps its text, as that window's first choice does). A step's text is audited once it is written and before anything is drawn
from it (Steps 12, 13, 18 and 19 are audited before their pictures and clips are made, so the fixes reach them). An audit
that fails is noted and the run goes on. After the audits the local writer is unloaded, so the renders have the GPU.
A step is not audited again when its saved audit is newer than every text file of that step and of the steps before it
(the audit checks a step against them) and than the audit code: its findings were already found and fixed. Pictures and
clips do not count.

GET  /api/v2_autopilot_settings?project=                                         the window's choices this project saved
POST /api/v2_autopilot_settings  {project, cfg}                                  saves them (each change, and at start)

cfg: {look, lengthMin, voiceEngine, visualEngine, dialect, scoreMood, kfLimit, rating, restart} from the Make Full Film window.
A run records each step it finished without a warning (<project>/autopilot_progress.json); the next run resumes at the
first step not recorded and does not do a recorded one again. restart: true (Force restart, never saved) clears the record
and runs every step. GET /api/v2_autopilot_settings also returns progress: {done, next, started}. The project
keeps the last choices (<project>/autopilot_settings.json), so the window opens with them.
look_recipe: {positives, negatives, motion_cadence} of the look (V2_STYLE_RECIPES in the page). writer: {engine, claude_model}.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import film_settings

from . import clip_batch, render_jobs
from .api import Request, dispatch, route
from .common import PlanError

log = logging.getLogger(__name__)

_LOCK = threading.Lock()
_RUNNING: dict[str, str] = {}          # project -> the job id of its run
MAX_SETS = 0                           # Step 13 plates one run makes; 0 = every place of the story (a 7th place used to get
                                       # no set picture, and its keyframes invented a new room each shot)


class StepFailed(RuntimeError):
    """A route answered with an error; the run stops here (the page showed "Autopilot paused on error")."""


# ---------------------------------------------------------------- the job's own record: stage and log
_WARNED = threading.local()                  # warnings said in this run's thread (a step with one is not recorded as done)


def _say(text: str) -> None:
    if "⚠" in text or "✗" in text:
        _WARNED.n = getattr(_WARNED, "n", 0) + 1
    render_jobs.log_line(text)


# ---------------------------------------------------------------- where a run left off
PROGRESS_FILE = "autopilot_progress.json"
# the run's steps, in order: a step finished without a warning is recorded, and the next run (Resume) skips it
STEPS: tuple[tuple[str, str], ...] = (
    ("04", "Step 04: book & chapters"), ("02", "Step 02: style & length"), ("08", "Steps 05–08: screenplay"),
    ("09", "Step 09: continuity book"), ("10", "Step 10: props & backdrops"), ("11", "Step 11: cast"),
    ("12", "Step 12: character turnarounds"), ("13", "Step 13: set plates"), ("14", "Step 14: shot list"),
    ("16", "Steps 15–16: voices & dialogue"), ("17", "Step 17: score"), ("18", "Step 18: keyframes"),
    ("19", "Step 19: video clips"), ("20", "Step 20: lip-sync"), ("17fx", "Step 17: sound effects"),
    ("21", "Step 21: edit"), ("22", "Step 22: mix"), ("23", "Final check & Step 23: the film"))
_LABEL = dict(STEPS)


def load_progress(slug: str) -> dict[str, str]:
    """{step key: when it finished} of this project's runs; {} when none was recorded (or it cannot be read)."""
    import json
    try:
        doc = json.loads((_project(slug) / PROGRESS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    done = doc.get("done") if isinstance(doc, dict) else None
    return {str(k): str(v) for k, v in done.items() if k in _LABEL} if isinstance(done, dict) else {}


def _save_progress(slug: str, done: dict[str, str]) -> None:
    import json
    path = _project(slug) / PROGRESS_FILE
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"done": done}, indent=1), encoding="utf-8")
    tmp.replace(path)


def progress_summary(slug: str) -> dict[str, Any]:
    """What the window shows: the steps done, and the step a Resume starts at ("" when every step is done)."""
    done = load_progress(slug)
    nxt_key, nxt = next(((key, label) for key, label in STEPS if key not in done), ("", ""))
    return {"done": [k for k, _ in STEPS if k in done], "next": nxt, "next_key": nxt_key, "started": bool(done)}


class _Progress:
    """The record of one run. todo(key): False (and says so) for a step an earlier run finished; done(key): records it,
    unless a warning was said since its todo (a failed picture or clip: the next run does that step again, and the
    step itself skips what it already made)."""

    def __init__(self, slug: str, restart: bool) -> None:
        self.slug = slug
        if restart:
            try:
                _save_progress(slug, {})
            except OSError as e:
                log.warning("autopilot progress of %s not cleared: %s", slug, e)
            _say("↻ Force restart: every step runs again.")
        self.done_map = load_progress(slug)
        self._warns = 0
        if self.done_map and not restart:
            nxt = next((label for key, label in STEPS if key not in self.done_map), "")
            _say(f"↻ Resuming where the last run left off: {nxt}." if nxt else
                 "↻ Every step was done in an earlier run: nothing to make again (choose Force restart to make the film again).")

    def todo(self, key: str) -> bool:
        step = _WHOLE.get(key)
        if step and _locked(self.slug, step):
            _say(f"  🔒 {_LABEL[key]}: approved by you, left as it is.")
            _apply_waiting(self.slug, key)
            return False
        if key in self.done_map:
            _say(f"  ✓ {_LABEL[key]}: done in an earlier run, skipped.")
            _apply_waiting(self.slug, key)
            return False
        self._warns = getattr(_WARNED, "n", 0)
        return True

    def done(self, key: str) -> None:
        if getattr(_WARNED, "n", 0) != self._warns:
            _say(f"  ↻ {_LABEL[key]} had a problem (above): the next run does it again.")
            return
        self.done_map[key] = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            _save_progress(self.slug, self.done_map)
        except OSError as e:
            log.warning("autopilot progress of %s not saved: %s", self.slug, e)
        _apply_waiting(self.slug, key)


# a phase that only changes its own step: skipped once the user approved it. The others are gone through (a missing line,
# keyframe or clip is still made), with nothing already there rewritten: the routes refuse it (step_lock_routes).
_WHOLE = {"02": 2, "10": 10, "11": 11, "12": 12, "13": 13, "17": 17, "17fx": 17, "20": 20, "21": 21, "22": 22}


def _locked(slug: str, step: int) -> bool:
    import step_lock
    return step_lock.is_locked(_project(slug), step)


def _apply_waiting(slug: str, key: str) -> None:
    """The changes a step kept for the later steps until it is approved (upstream_policy: a character's look and voice
    from Step 09 into the Step 11 files) are made when the autopilot finishes the step, as Approve & Next does on the
    page. Before this the autopilot never made them: they waited in forward_pending.json for good."""
    from . import upstream_policy
    step = int(re.match(r"\d+", key).group(0)) if re.match(r"\d+", key) else 0
    if not step:
        return
    try:
        pd = _project(slug)
        if not upstream_policy.load_pending(pd):
            return
        with upstream_policy.approving(step):
            got = upstream_policy.apply_approved(pd, slug, step)
        if got.get("applied"):
            _say(f"  ✓ {got['applied']} waiting change(s) of Step {step:02d} and before made in the later steps.")
    except Exception as e:  # noqa: BLE001  (a waiting change must not stop the film)
        log.warning("waiting changes of %s step %s: %s", slug, key, e)


def _stage(pct: int, text: str) -> None:
    render_jobs.set_stage(pct, text)
    render_jobs.log_line("▸ " + text)


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """One route of the Studio, in this process. Raises StepFailed with the route's error; Cancelled when Stop came."""
    render_jobs.check_cancelled()
    parts = urlsplit(path)
    req = Request(query=parse_qs(parts.query), body=dict(body or {}))
    code, out = dispatch(method, parts.path, req)
    render_jobs.check_cancelled()
    if code == 423:                                 # approved by the user: left as it is (step_lock_routes)
        _say(f"  🔒 {out.get('error') or 'approved and locked'} Left as it is.")
        return {}
    if code != 200:
        err = out.get("error") if isinstance(out, dict) else ""
        raise StepFailed(str(err or f"{parts.path} answered {code}"))
    return out


def _quiet(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """A call whose failure the page ignored. Stop still stops."""
    try:
        return _call(method, path, body)
    except StepFailed:
        return None


def _wait_for_studio_job() -> None:
    """Wait for the Studio's script job (Read it in, shot list) to end; StepFailed when it failed (waitForStudioJob)."""
    reason, idle = "", 0
    seen = 0
    while True:
        if render_jobs.is_cancelled():
            _quiet("POST", "/api/stop", {})
            raise render_jobs.Cancelled("Cancelled")
        time.sleep(1.2)
        lg = _quiet("GET", f"/api/log?since={seen}") or {}
        seen = int(lg.get("next") or seen)
        lines = [str(x or "") for x in lg.get("lines") or []]
        for t in lines:
            if re.search(r"stopped|could not|was not made|failed", t, re.I) and not re.match(r"\s*Stopped\. Fix the problem", t, re.I):
                reason = t.strip()
        if lines:
            _say("  " + lines[-1][:120])
        if not lg.get("running") and not (lg.get("queued") or 0) > 0:
            idle += 1
            if idle >= 2:
                code = lg.get("exit_code")
                if isinstance(code, int) and code != 0:
                    raise StepFailed(reason or f"{lg.get('current') or 'the background job'} failed (exit code {code})")
                return
        else:
            idle = 0


def _scene_key(x: Any) -> str:
    m = re.search(r"(\d+)", str(x or ""))
    return str(int(m.group(1))) if m else str(x or "").lower()


def _clip_ready(s: dict[str, Any]) -> bool:
    return bool(s.get("has_image") or s.get("clip_source") == "text")


def _round_half(n: float) -> float:
    return max(0.5, round(n * 2) / 2)


# Step 12's 360-degree ring (turnaround_sheet.RING_VIEWS), in the order the page's "Draw the missing views" draws it:
# each view after the one it is turned from (the left side goes 315, 270, then 225), the back before the rear 3/4 (a
# four-legged animal's rear 3/4 is turned from its back). Only the first four were drawn before, so the rear and left
# views were never made and the back failed (it is turned from the rear 3/4, which did not exist).
TURN_VIEWS = (("front", "Front View"), ("three_quarter", "3/4 Angle"), ("profile", "Profile"), ("back", "Back View"),
              ("back_three_quarter", "Rear 3/4 View"), ("three_quarter_left", "3/4 Angle (left)"),
              ("profile_left", "Profile (left)"), ("back_three_quarter_left", "Rear 3/4 View (left)"))


def _turnarounds_of(slug: str, tc: dict[str, Any], look: str, visual: str) -> None:
    """Step 12 for one character: the missing views of each outfit, then its missing 3-Panel Pro Sheet (as the buttons do)."""
    name = str(tc["name"])
    desc = str(tc.get("desc") or tc.get("description") or "")
    outfits = [o for o in tc.get("outfits") or [] if isinstance(o, dict)] or [{}]
    for of in outfits:
        oid = str(of.get("id") or "default")
        label = f"{name} ({of.get('scenes')})" if len(outfits) > 1 and of.get("scenes") else name
        views = of.get("views") if isinstance(of.get("views"), dict) else {}
        drawn = {vk for vk, v in views.items() if isinstance(v, dict) and v.get("has_image")}
        has_front = "front" in drawn
        for vk, vlabel in TURN_VIEWS:
            if vk in drawn:
                continue
            if vk != "front" and not has_front:
                break                                   # the other views are drawn from the front view
            _say(f"  Rendering Step 12 {vlabel} for {label}…")
            try:
                res = _call("POST", "/api/v2_turnaround_render", {"project": slug, "character": name, "outfit_id": oid, "view": vk,
                                                                  "desc": desc, "wardrobe": of.get("wardrobe") or "", "look": look,
                                                                  "engine": visual}) or {}
            except StepFailed as e:
                # the views after it are turned from it (as the page, the ring of this outfit stops here)
                _say(f"  ⚠ {vlabel} of {label} not made: {e}")
                left = [lb for v, lb in TURN_VIEWS if v not in drawn and v != vk]
                if left:
                    _say(f"    ↳ not drawn either (turned from it): {', '.join(left)}")
                break
            drawn.add(vk)
            drawn.update(str(x) for x in (res.get("also_saved") or []) if isinstance(res, dict))
            has_front = has_front or vk == "front"
        if not has_front or (of.get("sheet") or {}).get("has_image"):
            continue
        _say(f"  Rendering Step 12 3-Panel Pro Sheet for {label}…")
        try:
            _call("POST", "/api/v2_turnaround_sheet", {"project": slug, "character": name, "outfit_id": oid, "sheet_mode": "auto",
                                                       "desc": desc, "wardrobe": of.get("wardrobe") or "", "look": look,
                                                       "engine": visual})
        except StepFailed as e:
            _say(f"  ⚠ 3-Panel Pro Sheet of {label} not made: {e}")


# ---------------------------------------------------------------- the audits of each step
def _free_gpu() -> None:
    """The audits leave the local writer (about 17 GB) in Ollama: unload it, so the next render has the graphics card."""
    try:
        from local_runners.gpu_lease import get_default_manager
        mgr = get_default_manager()
        names, _gb, _warning = mgr.ollama_ps()
        if names:
            mgr.evict_ollama(names)
    except Exception as e:                       # Ollama not running: nothing to unload
        log.debug("could not unload the Ollama models: %s", e)


_TEXT_FILES = (".json", ".txt", ".md", ".fountain")
_SHARED_FILES = ("readin", "production.json")        # read by the audits, kept outside the step folders


def _project(slug: str) -> Any:
    from layout import project_dir
    return project_dir(slug, "book")


def _aspect(slug: str) -> str:
    """The project's aspect ratio (production.json, set in Step 02): 16:9, 9:16, 1:1 or 4:3."""
    try:
        import production
        a = str(production.load(_project(slug)).get("aspect") or "16:9")
        return a if a in production.ASPECTS else "16:9"
    except Exception:  # noqa: BLE001 - no settings yet: the film default
        return "16:9"


def _newest_text(slug: str, upto: int) -> float:
    """When a text file of Steps 01..upto (or one the audits share) last changed. Pictures and clips do not count."""
    import step_layout
    root = os.fspath(_project(slug))
    tops = [os.path.join(root, "steps", step_layout.step_folder(n)) for n in range(1, upto + 1)]
    tops += [os.path.join(root, f) for f in _SHARED_FILES]
    newest = 0.0
    for top in tops:
        if os.path.isfile(top):
            newest = max(newest, Path(top).stat().st_mtime)
            continue
        for folder, _dirs, files in os.walk(top):
            for f in files:
                if f.endswith(_TEXT_FILES):
                    try:
                        newest = max(newest, (Path(folder) / f).stat().st_mtime)
                    except OSError:
                        pass
    return newest


def _saved_report(slug: str, step: int) -> dict[str, Any]:
    from . import early_prompt_audit
    rep = (early_prompt_audit.load_reports(_project(slug)).get("steps") or {}).get(str(step))
    return rep if isinstance(rep, dict) else {}


# the checks themselves: an audit made before they changed (a new cast check) has not looked for what they look for now
_AUDIT_CODE = ("studio_app/early_prompt_audit.py", "studio_app/step_standards.py", "studio_app/prompt_review.py",
               "studio_app/shot_continuity_audit.py", "studio_app/turnaround_sheet.py", "continuity_book.py",
               "story_standards.py", "look_guard.py")


def _audit_code_changed() -> float:
    scripts = Path(__file__).resolve().parents[1]
    return max([(scripts / f).stat().st_mtime for f in _AUDIT_CODE if (scripts / f).is_file()] or [0.0])


def _fresh_report(slug: str, step: int) -> dict[str, Any] | None:
    """The step's saved audit when nothing it checks, and none of the checks, changed since it ran, else None."""
    rep = _saved_report(slug, step)
    at = rep.get("audited_at")
    if not isinstance(at, (int, float)) or at <= 0:
        return None
    return rep if at >= max(_newest_text(slug, step), _audit_code_changed()) else None


def _stamp(slug: str, step: int) -> None:
    """The step's audit and its fixes are done now: the files its fixes wrote are not a change for the next run."""
    from . import early_prompt_audit
    rep = _saved_report(slug, step)
    if rep:
        rep["audited_at"] = round(time.time(), 2)
        early_prompt_audit.save_step_report(_project(slug), step, rep)


def _audit(slug: str, *steps: int) -> bool:
    """The 🔍 Audit of each step, with its fixes applied; one that fails is noted and the run goes on (Stop still stops).
    A step whose saved audit is still current is not audited again. True when an audit ran."""
    ran = False
    for step in steps:
        saved = _fresh_report(slug, step)
        if saved is not None:
            applied, _failed = _apply_recommended(slug, step, saved)    # one left waiting by an earlier audit
            if applied:
                _stamp(slug, step)
            when = time.strftime("%H:%M", time.localtime(float(saved["audited_at"])))
            _say(f"  ✓ Step {step:02d}: audited at {when} and nothing changed since: not audited again"
                 + (f" ({applied} recommended fix(es) applied)." if applied else "."))
            continue
        _say(f"  🔍 Auditing Step {step:02d}…")
        ran = True
        try:
            rep = _call("POST", "/api/v2_early_prompt_audit", {"project": slug, "step": step, "use_llm": True, "auto_apply": True,
                                                               "record_sync": True}) or {}
        except StepFailed as e:
            _say(f"  ⚠ Step {step:02d} audit not run: {e}")
            continue
        _say("  " + _audit_summary(f"Step {step:02d} audit", rep, _apply_recommended(slug, step, rep)))
        _stamp(slug, step)
    if ran:
        _free_gpu()
    return ran


_SCOPE_KEYS = {"target_minutes": "film.length_minutes", "aspect": "film.aspect", "faithfulness": "film.faithfulness", "tier": "film.quality"}


def _pending(it: dict[str, Any]) -> bool:
    """A finding the audit did not fix that has a fix to choose: a decision, or a finding with options."""
    return not it.get("fixed") and bool(it.get("ambiguous") or it.get("needs_user_decision") or it.get("options"))


def _apply_recommended(slug: str, step: int, rep: dict[str, Any]) -> tuple[int, int]:
    """Each pending finding resolved with its recommended fix, through the route ⚖️ Resolve Decisions uses. A finding
    whose fix cannot be applied is noted. How a character, a prop or a set looks is the user's: those findings are left
    waiting (look_guard). Returns (applied, failed)."""
    import look_guard
    import step_lock
    if step_lock.audit_only_reports(_project(slug), step):
        n = sum(1 for i in rep.get("issues") or [] if isinstance(i, dict) and _pending(i))
        if n:
            _say(f"    🔒 Step {step:02d} is approved: {n} suggestion(s) wait for you, nothing was changed.")
        return 0, 0
    applied = failed = 0
    waiting: list[str] = []
    for it in [i for i in rep.get("issues") or [] if isinstance(i, dict) and _pending(i)]:
        if it.get("look") or look_guard.waits(step, it.get("field")):
            waiting.append(str(it.get("character") or it.get("target") or it.get("field") or "?").split(":", 1)[-1])
            continue
        opts = [o for o in it.get("options") or [] if isinstance(o, dict)]
        best = opts[0] if opts else {}
        text = str(best.get("replacement_text") or "").strip()
        body = {"project": slug, "step": step, "target": it.get("target") or "", "scene_id": it.get("scene_id") or "",
                "line_index": it["line_index"] if isinstance(it.get("line_index"), int) else -1,
                "field": it.get("field") or it.get("element_type") or "", "issue": it.get("issue") or "",
                "replacement_text": text, "option_label": str(best.get("label") or "Kept as written (no fix offered)"),
                "keep_original": not text, "record_sync": True, "auto": True}
        key = _SCOPE_KEYS.get(str(it.get("field") or it.get("target") or "")) if step == 6 and text else None
        if key and not film_settings.may_change(_project(slug), key, "audit"):
            _say(f"    🔒 {film_settings.refusal(_project(slug), key)}. The audit suggested {text}.")
            continue
        try:
            _call("POST", "/api/v2_early_audit_resolve", body)
            applied += 1
        except StepFailed as e:
            failed += 1
            _say(f"    ⚠ Step {step:02d}: fix for \"{str(it.get('issue') or '')[:80]}\" not applied: {e}")
    if waiting:
        _say(f"    ⚖ Step {step:02d}: {len(waiting)} suggested description change(s) wait for you, nothing was changed "
             f"({', '.join(dict.fromkeys(waiting))}). Open Step {step:02d} and press Resolve Decisions.")
    return applied, failed


def _audit_summary(title: str, rep: dict[str, Any], resolved: tuple[int, int] = (0, 0)) -> str:
    issues = [i for i in rep.get("issues") or [] if isinstance(i, dict)]
    if not issues:
        return f"✓ {title}: no findings."
    fixed = int(rep.get("fixes_applied") or 0)
    applied, failed = resolved
    notes = len(issues) - fixed - applied - failed
    return (f"✓ {title}: {len(issues)} finding(s), {fixed} fixed by the audit, {applied} recommended fix(es) applied"
            + (f", {failed} could not be applied" if failed else "") + (f", {notes} note(s) with no fix" if notes > 0 else "") + ".")


def _props_and_backdrops(slug: str, q: str, visual: str) -> None:
    """Step 10 as its buttons: Pull from Script (what the user deleted stays away), the audit with its fixes, then a
    picture for each prop and backdrop that has none (an imported photo is converted as it is). One that fails is noted
    and the run goes on."""
    try:
        got = _call("POST", "/api/v2_props_backdrops_extract", {"project": slug}) or {}
        c = got.get("counts") or {}
        _say(f"  ✓ {int(c.get('props') or 0)} prop(s) and {int(c.get('backdrops') or 0)} backdrop(s) listed from the script.")
    except StepFailed as e:
        _say(f"  ⚠ Step 10 props & backdrops not pulled from the script: {e}")
    _audit(slug, 10)
    items = (_quiet("GET", f"/api/v2_props_backdrops?{q}") or {}).get("items") or []
    for it in [i for i in items if isinstance(i, dict) and i.get("name") and not i.get("image_url")]:
        kind = str(it.get("kind") or "prop")
        _say(f"  Rendering Step 10 {'backdrop' if kind == 'backdrop' else 'prop'} {it['name']}…")
        try:
            _call("POST", "/api/v2_prop_backdrop_render", {"project": slug, "id": it.get("id") or "", "name": it["name"],
                                                            "kind": kind, "use_ref": bool(it.get("ref_url")), "engine": visual})
        except StepFailed as e:
            _say(f"  ⚠ {it['name']} not made: {e}")


def _rating_name(r: Any) -> str:
    import production
    return production.RATINGS.get(str(r or ""), str(r or "?"))


def _cast_lineup(slug: str) -> dict[str, Any]:
    """Step 12's line-up: the cast at their true sizes from Step 08's sizes (size_scale.py), the reference the
    pictures of crowded shots take their sizes from. A line-up that cannot be made is noted (ℹ): it does not redo
    the step."""
    rep = _quiet("POST", "/api/v2_cast_lineup", {"project": slug}) or {}
    if rep.get("scaled"):
        _say("  ✓ Step 12: cast line-up at true sizes: " + ", ".join(
            f"{f['name']} {f['height_m'] * 100:.0f} cm" for f in rep.get("sizes") or []) + ".")
        for x in rep.get("left_out") or []:
            _say(f"  ℹ Step 12 line-up: {x['name']} left out ({x['why']}).")
    else:
        _say(f"  ℹ Step 12: no line-up at true sizes ({rep.get('message') or rep.get('status') or 'no answer'}).")
    return rep


def _check_sizes(slug: str) -> dict[str, Any]:
    """Every character, prop and place of the screenplay gets a real-world size: the screenplay's own, the rest from
    a web search, checked (item_sizes.py; nobody is there to write them in). What the audit fixed and what it could
    not are reported. It never stops the run."""
    rep = _quiet("POST", "/api/v2_item_sizes", {"project": slug, "web": True}) or {}
    items = rep.get("items") or []
    if not items:
        _say("  ℹ Step 08: no sizes were found for the screenplay's characters, props and places.")
        return rep
    _say(f"  ✓ Step 08: sizes for {len(items)} characters, props and places (web: {', '.join(rep.get('web') or []) or 'not reached'}).")
    for f in rep.get("findings") or []:
        # ℹ, not ⚠: a size note does not make the step run again (_Progress.done)
        _say(f"  {'✓' if f.get('fixed') else 'ℹ'} Step 08 sizes: {f['issue']}")
    return rep


def _check_screenplay(slug: str) -> dict[str, Any]:
    """Buried scene headings get their own scenes, a missing ending is written from the input (screenplay_check.py),
    and what is left (lines said otherwise, or missing inside the story) is listed."""
    rep = _quiet("POST", "/api/v2_screenplay_check", {"project": slug, "fix": True}) or {}
    for x in rep.get("split") or []:
        _say(f"  ✓ Step 08: {x.get('scene')}: the heading {x.get('heading')} " + (f"now starts {x['new_scene']}." if x.get("new_scene") else "is now the scene's heading."))
    for x in (rep.get("written") or {}).get("added") or []:
        _say(f"  ✓ Step 08: the end of the story was missing: written as {', '.join(x.get('scenes') or [])} from the input (please read it).")
    back = (rep.get("put_back") or {}).get("placed") or []
    if back:
        _say(f"  ✓ Step 08: {len(back)} line(s) of the input the screenwriter left out are said again: "
             + "; ".join(f"{x['scene']}: \"{x['text'][:40]}\"" for x in back[:6]) + (" …" if len(back) > 6 else ""))
    for x in (rep.get("forms") or {}).get("split") or []:
        _say(f"  ✓ Step 08: {x['name']} is {x['look']} in {x['scenes']}: written as a character of its own there, "
             f"{x['as']}.")
    missing = [m for m in rep.get("missing_lines") or [] if not m.get("reworded")]
    if missing:
        _say(f"  ⚠ Step 08: {len(missing)} line(s) of the input are not in the screenplay: " + "; ".join(f"\"{m['text'][:50]}\"" for m in missing[:6]))
    # the gate (#22): a heading still buried, the end still missing, or new scenes nobody has read stop the run
    written = (rep.get("written") or {}).get("added") or []
    left_end = [g for g in (rep.get("written") or {}).get("left") or [] if g.get("ending")]
    if not rep.get("step_locked") and (rep.get("buried_headings") or written or left_end):
        why = (["scene headings are still inside other scenes: " + ", ".join(b["scene"] for b in rep["buried_headings"])]
               if rep.get("buried_headings") else [])
        why += [f"the end of the story was written as {', '.join(x['scenes'])}: read it" for x in written]
        why += ["the end of the story is missing and could not be written: " + "; ".join(f"\"{ln['text'][:40]}\"" for ln in g["lines"][:3])
                for g in left_end]
        raise StepFailed("Step 08 needs you: " + "; ".join(why) + ". Approve the screenplay in Step 08, then run Make Full Film again.")
    return rep


def _keep_input_facts(slug: str) -> None:
    """Where the continuity book differs from the input's facts (how each character looks and dresses: story_facts.py).
    Only said: the Step 09 audit suggests the input's words, and the user accepts them."""
    rep = _quiet("POST", "/api/v2_story_facts", {"project": slug}) or {}
    for x in rep.get("conflicts") or []:
        _say(f"  ⚠ {x.get('character')}: the book has {x.get('book')} where the input says {x.get('input')} (\"{x.get('quote')}\").")


def _merge_cast(slug: str) -> None:
    """One cast file per person and the book's names in the shot list (studio_app/cast_merge.py)."""
    rep = _quiet("POST", "/api/v2_cast_merge", {"project": slug}) or {}
    for m in rep.get("moved") or []:
        _say(f"  ✓ Cast: {m.get('name')} is {m.get('into')} (one cast sheet per person).")
    if rep.get("shot_names_changed"):
        _say(f"  ✓ Cast: {rep['shot_names_changed']} shot(s) now name the cast as the continuity book does.")
    for x in rep.get("stale_locks") or []:
        _say(f"  ⚠ {x.get('scene')}: the locked look of {x.get('character')} was made from an older cast description and is not used.")


def _approve_continuity(slug: str, again: bool = False) -> None:
    """Approve the Step 09 continuity book as it is now (the shot list is written only from an approved book). A refusal
    stops the run with its reason: without the approval Step 14 cannot start."""
    try:
        _call("POST", "/api/continuity_approve", {"project": slug})
    except StepFailed as e:
        raise StepFailed(f"Step 09 continuity book could not be approved: {e}") from e
    _say("  ✓ Continuity book approved again (Steps 10–13 changed it)." if again else "  ✓ Continuity book locked & approved.")


def _keyframe_audits(slug: str) -> None:
    """Before the keyframes: Step 18's own audit and the shot continuity audit (props that stay, surfaces, scale). When
    Step 18 is still current, so is the continuity audit: nothing it reads has changed."""
    if not _audit(slug, 18):
        _say("  ✓ Shot continuity: nothing changed since its audit: not audited again.")
        return
    _say("  🔍 Auditing shot continuity & scale (all scenes)…")
    try:
        rep = _call("POST", "/api/v2_shot_continuity_audit", {"project": slug, "use_llm": True, "record_sync": True,
                                                              "source_step": 18}) or {}
        _say("  " + _audit_summary("Shot continuity audit", rep, _apply_recommended(slug, 14, rep)))
        for st in (13, 18):                      # its report is saved as Step 14's; its fixes (Step 14 shots, Step 18
            _stamp(slug, st)                     # prompts) are part of this audit, not a change for the next run
    except StepFailed as e:
        _say(f"  ⚠ Shot continuity audit not run: {e}")
    _free_gpu()


def _stop_on_attention(slug: str, kind: str, step: str, before: str, failed: list[str] | None = None) -> None:
    """Stop the run after the keyframes (or clips) when one still fails its checks after the automatic retries, could
    not be checked, or could not be made (`failed`): these steps go wrong most, and a wrong picture is never animated.
    The user looks at each in the step, makes it again or accepts it (the step's attention panel), and presses
    Continue autopilot: the step runs again (only what is missing is made) and the run goes on."""
    bad = ((_quiet("GET", f"/api/v2_attention?project={slug}") or {}).get(kind)) or []
    bad += [{"id": i, "problems": ["could not be made"]} for i in failed or [] if i not in {b["id"] for b in bad}]
    if not bad:
        return
    for b in bad[:12]:
        _say(f"  ✗ {b['id']}: " + "; ".join(b.get("problems") or ["failed its check"]))
    if len(bad) > 12:
        _say(f"  … and {len(bad) - 12} more (all listed in {step}).")
    raise StepFailed(f"{len(bad)} {kind[:-1]}(s) need you in {step} (listed above): open {step}, make each again or "
                     f"accept it, then press Continue autopilot. Stopped before {before}.")


def _plate_audit(slug: str) -> None:
    """After the keyframes: the plate consistency audit (Step 12 characters and Step 13 sets against the keyframes). Not
    run again while its last report is newer than every file of Steps 12, 13 and 18 (pictures included)."""
    import step_layout
    last = _project(slug) / "qa" / "plate_audit.json"
    if last.is_file():
        at = last.stat().st_mtime
        root = os.fspath(_project(slug))
        newest = max([(Path(d) / f).stat().st_mtime for n in (11, 12, 18)
                      for d, _sub, files in os.walk(os.path.join(root, "steps", step_layout.step_folder(n))) for f in files
                      if (Path(d) / f) != Path(os.fspath(last))] or [0.0])
        if at >= newest:
            _say("  ✓ Plate consistency: audited at " + time.strftime("%H:%M", time.localtime(at))
                 + " and no character, set or keyframe changed since: not audited again.")
            return
    _say("  🔍 Auditing plate consistency (characters & sets against the keyframes)…")
    try:
        rep = _call("POST", "/api/v2_plate_audit", {"project": slug}) or {}
        warns = [w for w in rep.get("warnings") or [] if w]
        _say(f"  ✓ Plate consistency audit: {len(rep.get('sheets') or [])} contact sheet(s)"
             + (f", {len(warns)} warning(s)." if warns else ", no warnings."))
        for w in warns[:10]:
            _say(f"    ↳ {w if isinstance(w, str) else w.get('message') or w}")
    except StepFailed as e:
        _say(f"  ⚠ Plate consistency audit not run: {e}")
    _free_gpu()


# ---------------------------------------------------------------- the engines (#1, #23)
# Part B defaults: what each step uses when the project has no pick of its own (all local)
DEFAULT_ENGINES = {"voice": "qwen3_tts", "score": "ace_step", "foley": "mmaudio_video"}
_NO_SCORE = ("", "none", "no score", "silent", "off")     # no background music unless the user asks for it


def _yours(slug: str, key: str) -> Any:
    """A setting of the film when the user set it (File, Film Settings, or in its step); None: the run picks."""
    try:
        pd = _project(slug)
    except (PlanError, ValueError):                    # no project: nothing was set
        return None
    return film_settings.value(pd, key) if film_settings.set_by(pd, key) == "user" else None


def _with_step17_music(slug: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """The music mood picked in Step 17 counts when this window names none."""
    mood = str(_yours(slug, "sound.music_mood") or "").strip()
    return cfg if str(cfg.get("scoreMood") or "").strip() or mood.lower() in _NO_SCORE else {**cfg, "scoreMood": mood}


def _finish_clips(slug: str) -> None:
    """Step 20, when the user set it up: the clips enlarged and without flicker. Not fatal: the clips stay as they were."""
    size, model, steady = (_yours(slug, k) for k in ("polish.upscale_size", "polish.upscale_model", "polish.deflicker"))
    if size is None and model is None and steady is None:
        return
    body = {"project": slug, "engine": str(model or "none"), "target": str(size or "none"), "deflicker": bool(steady)}
    if body["engine"] == "none" and body["target"] == "none" and not body["deflicker"]:
        return
    _stage(88, "Step 20: Finishing the clips (size and flicker, as you set them)…")
    try:
        up = _call("POST", "/api/v2_upscale_run", body) or {}
        for f in up.get("failed") or []:
            _say(f"  ⚠ {f.get('shot_id')} was not finished: {f.get('error')}")
        _say(f"  ✓ {len(up.get('upscaled') or [])} clip(s) finished.")
    except StepFailed as e:
        _say(f"  ⚠ The clips were not enlarged: {e}")


def pick_engines(slug: str, cfg: dict[str, Any], *, picks: dict[str, str] | None = None,
                 ready: Any = None) -> dict[str, str]:
    """The voice, score and effects engines of this run: the project's Step 03 picks (steps 16 and 17) first, then
    the Make Full Film window, then the defaults above when installed. The film has no background music unless the
    user asks for it: a mood in the Make Full Film window, or a music engine picked for Step 17."""
    from studio_app import engines, step_numbers
    ready = ready or engines.ready
    if picks is None:
        picks = (_quiet("GET", f"/api/v2_step_models?project={slug}") or {}).get("step_models") or {}

    def kind_of(e: str) -> str:
        return str((engines.ENGINES.get(e) or {}).get("kind") or "")

    voice_pick = str(picks.get(str(step_numbers.DIALOGUE)) or picks.get(str(step_numbers.VOICES)) or "")
    voice = voice_pick if kind_of(voice_pick) == "voice" or voice_pick in ("kokoro", "indextts2", "piper") else ""
    voice = voice or str(cfg.get("voiceEngine") or "")
    if not voice and ready(DEFAULT_ENGINES["voice"]):
        voice = DEFAULT_ENGINES["voice"]
    sound_pick = str(picks.get(str(step_numbers.SCORE)) or "")
    music, effects = (str(_yours(slug, k) or "") for k in ("sound.music_model", "sound.foley_model"))       # as picked in Step 17
    score = sound_pick if kind_of(sound_pick) == "music" else music if kind_of(music) == "music" else (
        DEFAULT_ENGINES["score"] if ready(DEFAULT_ENGINES["score"]) else "")
    foley = sound_pick if kind_of(sound_pick) == "sfx" else effects if kind_of(effects) == "sfx" else (
        DEFAULT_ENGINES["foley"] if ready(DEFAULT_ENGINES["foley"]) else "")
    if str(cfg.get("scoreMood") or "").strip().lower() in _NO_SCORE and kind_of(sound_pick) != "music":
        score = "none"
    return {"voice": voice, "score": score, "foley": foley}


def _score_text(slug: str, mood: str) -> str:
    """The words the music engine scores from: the mood and the film's own tone, never a lyric (instrumental)."""
    tone = ""
    try:
        import adaptation
        from layout import project_dir as pdir
        tone = str((adaptation.load(pdir(slug, "book")) or {}).get("logline") or "").strip()
    except Exception:  # noqa: BLE001 - no plan: the mood alone
        tone = ""
    return f"Instrumental film score, {mood or 'cinematic'}" + (f", for a film that is {tone[:160]}" if tone else "") + \
        ", no vocals, no lyrics."


# ---------------------------------------------------------------- the steps
def run(slug: str, cfg: dict[str, Any], look_recipe: dict[str, Any] | None = None, writer: dict[str, Any] | None = None,
        text_model: str = "") -> dict[str, Any]:
    q = f"project={slug}"
    look = str(cfg.get("look") or "")
    visual = str(cfg.get("visualEngine") or "local")
    kf_limit = int(cfg.get("kfLimit") or 12)
    cfg = _with_step17_music(slug, cfg)
    dialect, mood = str(cfg.get("dialect") or ""), str(cfg.get("scoreMood") or "")
    eng = pick_engines(slug, cfg)
    voice = eng["voice"]
    w = {k: v for k, v in (writer or {}).items() if k in ("engine", "claude_model") and v}
    w = w if w.get("engine") else {}

    # 1. Step 04: the book read and split. A step an earlier run finished is skipped (Resume); Force restart runs them all.
    pg = _Progress(slug, bool(cfg.get("restart")))
    chapters: list[dict[str, Any]] = []
    if pg.todo('04'):
        _stage(8, "Step 04: Reading book & splitting chapters…")
        ch = _quiet("GET", f"/api/chapters?{q}")
        if ch and (ch.get("chapters") or []):
            chapters = ch["chapters"]
            _say(f"  ✓ {len(chapters)} chapter(s) already ready.")
        else:
            ing = _call("POST", "/api/v2_ingest_book", {"project": slug})
            _say(f"  ✓ Book read & split into {(ing or {}).get('chapters') or 1} chapter(s).")
            ch2 = _quiet("GET", f"/api/chapters?{q}")
            if ch2 and isinstance(ch2.get("chapters"), list):
                chapters = ch2["chapters"]
        _audit(slug, 4)
        pg.done('04')
    else:
        chapters = list(((_quiet("GET", f"/api/chapters?{q}") or {}).get("chapters")) or [])

    minutes = float(cfg.get("lengthMin") or 0)
    pd = _project(slug)
    if minutes <= 0 and film_settings.set_by(pd, "film.length_minutes") == "user":
        minutes = float(film_settings.value(pd, "film.length_minutes"))
        _say(f"  ✓ Length: {minutes:g} min, as you set it.")
    if minutes <= 0:
        words = sum(float(c.get("words") or 0) for c in chapters if isinstance(c, dict))
        if words > 0:
            minutes = min(180.0, _round_half(_round_half(words / 145) * 0.7))
            _say(f"  ✓ Auto length matched book ({int(words):,} words → ~{minutes:g} min).")

    # 2. Step 02: style and length
    length = f"{minutes:g} min" if minutes > 0 else "auto"
    if pg.todo('02'):
        _stage(16, f"Step 02: Locking visual style ({look}) & target length ({length})…")
        recipe = look_recipe or {}
        _call("POST", "/api/global_params", {"project": slug, "look": look,
                                             "words_from": "look",
                                             **{k: recipe[k] for k in ("positives", "negatives", "motion_cadence") if recipe.get(k)},
                                             **({"target_minutes": minutes} if minutes > 0 else {})})
        _audit(slug, 2)
        pg.done('02')
    rating = str(cfg.get("rating") or "keep").strip().lower()
    if rating not in ("keep", "auto", ""):        # the window's rating overrides Step 05 and the story's audience
        got = _call("POST", "/api/production_rating", {"project": slug, "rating": rating}) or {}
        _say(f"  ✓ Rating: {_rating_name(got.get('rating'))} (chosen in this window; the Step 06 audit does not change it).")

    # 3. Steps 05-08
    if pg.todo('08'):
        _stage(26, "Steps 05–08: Checking coverage, beats & screenplay…")
        sp = _quiet("GET", f"/api/screenplay?{q}")
        if not sp or not (sp.get("scenes") or []):
            _say(f"  Writing coverage, beats & screenplay (target: {length})…")
            _call("POST", "/api/read_it_in", {"project": slug, **w, **({"minutes": minutes} if minutes > 0 else {})})
            _wait_for_studio_job()
        else:
            _say(f"  ✓ Screenplay ready ({len(sp['scenes'])} scenes).")
        if rating in ("keep", "auto", ""):            # a project whose coverage came before this: its audience's rating
            got = _quiet("POST", "/api/production_rating", {"project": slug, "rating": "keep"}) or {}
            if got:
                why = "your choice in Step 05" if got.get("from") == "user" else (got.get("story_why") or "the default")
                _say(f"  ✓ Rating: {_rating_name(got.get('rating'))} ({why}).")
        _audit(slug, 5, 6, 7, 8)
        _check_screenplay(slug)
        _check_sizes(slug)
        pg.done('08')

    # 4. Step 09: continuity book
    if pg.todo('09'):
        _stage(38, "Step 09: Building & approving continuity book…")
        cb = _quiet("GET", f"/api/continuity_book?{q}")
        if not cb or not (cb.get("book") or {}).get("characters"):
            _call("POST", "/api/continuity_bootstrap", {"project": slug})
        _keep_input_facts(slug)               # first: the audit suggests the input's words from the facts read here
        _audit(slug, 9)
        _approve_continuity(slug)
        pg.done('09')

        # Step 10: the props and dynamic backdrops the script names, each with its picture (it was only audited, so a new
    # film had none: the keyframes had no locked prop or sky to follow)
    if pg.todo('10'):
        _stage(40, "Step 10: Pulling props & dynamic backdrops from the script…")
        _props_and_backdrops(slug, q, visual)
        pg.done('10')

    if pg.todo('11'):
        _stage(42, "Step 11: Syncing cast dossiers…")
        _quiet("GET", f"/api/characters?{q}")
        _merge_cast(slug)
        _audit(slug, 11, 12)
        pg.done('11')

    # Step 12: every outfit of every character: its eight views (the front first: the others are turned from it), then its
    # 3-Panel Pro Sheet (close-up | front | back). Pictures that exist are kept. One that fails is noted and the run goes on.
    if pg.todo('12'):
        _stage(44, "Step 12: Generating character turnarounds & 3-Panel Pro Sheets…")
        try:
            turn = _call("GET", f"/api/v2_turnarounds?{q}") or {}
            for tc in turn.get("characters") or []:
                if tc.get("name"):
                    _turnarounds_of(slug, tc, look, visual)
        except StepFailed as e:
            _say(f"  ⚠ Step 12 turnaround step note: {e}")
        _cast_lineup(slug)
        pg.done('12')

    # Step 13: a plate for each place of the story
    if pg.todo('13'):
        _stage(46, "Step 13: Generating static set plates…")
        _audit(slug, 13)
        try:
            book = (_call("GET", f"/api/continuity_book?{q}") or {}).get("book") or {}
            hidden = _quiet("GET", f"/api/v2_sets_hidden?{q}") or {}
            have = hidden.get("set_images") or {}
            gone = {str(x or "").lower() for x in hidden.get("deleted") or []}
            seen: set[str] = set()
            made = 0
            for loc in book.get("locations") or []:
                if MAX_SETS and made >= MAX_SETS:
                    break
                name = (loc if isinstance(loc, str) else str(loc.get("name") or "")).strip()
                low = name.lower()
                if not name or low in gone or low in seen:
                    continue
                seen.add(low)
                stem = re.sub(r"^_+|_+$", "", re.sub(r"[^a-z0-9]+", "_", low))
                if have.get(low) or have.get(stem):
                    continue
                desc = str(loc.get("description") or loc.get("token") or "") if isinstance(loc, dict) else ""
                light = str(loc.get("lighting") or "") if isinstance(loc, dict) else ""
                _say(f"  Rendering Step 13 set plate for {name}…")
                _call("POST", "/api/v2_set_render", {"project": slug, "name": name, "view_id": "main", "view_label": "Establishing View",
                                                     "description": desc, "lighting": light, "engine": visual})
                made += 1
        except StepFailed as e:
            _say(f"  ⚠ Step 13 set plate step note: {e}")
        pg.done('13')

    # 5. Step 14: shot list
    if pg.todo('14'):
        _stage(48, "Step 14: Checking & approving shot list…")
        # Steps 10-13 change the book (audit fixes, cast dossiers, outfits, sets) and a change takes the Step 09 approval
        # away; the shot list is written from the book as it is now, so the run approves it again first
        _approve_continuity(slug, again=True)
        sl = _quiet("GET", f"/api/shot_list?{q}")
        if not sl or not ((sl.get("list") or {}).get("scenes") or []):
            cur = _quiet("GET", "/api/log?since=0") or {}
            if cur.get("running") or (cur.get("queued") or 0) > 0:
                _say("  Waiting for active background job to finish before starting shot list…")
                _wait_for_studio_job()
            _say("  Generating shot list…")
            _call("POST", "/api/shot_list", {"project": slug, "queue": True, **w})
            _wait_for_studio_job()
        _merge_cast(slug)                            # the shot writer names CAPTAIN SAM as well as SAM
        sync = (_quiet("POST", "/api/v2_shot_sync", {"project": slug}) or {}).get("issues") or []
        if sync and _locked(slug, 14):
            _say(f"  🔒 Step 14 is approved, but it does not match the screenplay ({len(sync)} problem(s)): it is not written again.")
        elif sync:                                   # written from an older screenplay, or it lost scenes or lines: written again
            # first from the writer's saved scenes (a changed scene is written again; a line left out is put in a shot, a
            # reference to another shot taken out: seconds, not the half hour of every scene again), then all of it, once
            _say(f"  ↻ The shot list does not match the screenplay ({len(sync)} problem(s)); writing it again from the screenplay…")
            for force in (False, True):
                _call("POST", "/api/shot_list", {"project": slug, "queue": True, "force": force, **w})
                _wait_for_studio_job()
                _merge_cast(slug)
                if not (_quiet("POST", "/api/v2_shot_sync", {"project": slug}) or {}).get("issues"):
                    break
        _audit(slug, 14, 3)
        _call("POST", "/api/shot_list_approve", {"project": slug})     # refused (the run stops) if it still does not film the screenplay
        _say("  ✓ Shot list ready & approved.")
        pg.done('14')

    # 6. Steps 15-16: voices and the spoken lines (only the scenes of the shots this run draws)
    if pg.todo('16'):
        _stage(58, f"Steps 15–16: Casting voices ({dialect}) & rendering dialogue via {voice}…")
        _call("POST", "/api/redo_audio", {"project": slug, "mode": "dialogue", "dialect": dialect})
        scenes: set[str] | None = None
        if kf_limit < 9999:
            kfs = _quiet("GET", f"/api/v2_keyframes?{q}")
            if kfs:
                shots = [{**sh, "_scene": sc.get("id") or sc.get("scene") or ""} for sc in kfs.get("scenes") or [] for sh in sc.get("shots") or []]
                keep = [s for s in shots if _clip_ready(s) or s.get("locked")] + [s for s in shots if not _clip_ready(s) and not s.get("locked")][:kf_limit]
                scenes = {_scene_key(s.get("_scene") or str(s.get("id") or "").split("-")[0]) for s in keep}
        dlg = _call("GET", f"/api/v2_dialogue?{q}") or {}
        lines = [ln for ln in dlg.get("lines") or [] if scenes is None or _scene_key(ln.get("scene") or str(ln.get("id") or "").split("-")[0]) in scenes]
        todo = [ln for ln in lines if not ln.get("has_audio")]
        per = 20 if voice == "indextts2" else 4                 # IndexTTS loads a large model once per request
        for i in range(0, len(todo), per):
            batch = todo[i:i + per]
            _say(f"  Rendering dialogue lines {i + 1}–{min(i + per, len(todo))} of {len(todo)}…")
            res = _call("POST", "/api/v2_dialogue_render", {"project": slug, "dialect": dialect, "engine": voice, "lines": batch}) or {}
            for f in res.get("failed") or []:
                _say(f"  ⚠ {f.get('id')} was not rendered: {f.get('error')}")
        _say(f"  ✓ Spoken dialogue ready ({len(lines)} line(s) scoped to rendered shots).")
        _audit(slug, 15, 16)
        pg.done('16')

    # 7. Step 17: the score, by a music model, or none (#1: the preview synth is never the film's score). The effects
    # are made after the clips (MMAudio watches them).
    if pg.todo('17'):
        if eng["score"] == "none":
            _stage(70, "Step 17: No score (the film plays without music).")
        elif eng["score"]:
            _stage(70, f"Step 17: Scoring the film ({mood or 'cinematic'}) with {eng['score']}…")
            _call("POST", "/api/v2_sound_design_render", {"project": slug, "kind": "score", "mood": mood,
                                                          "engine": eng["score"], "prompt": _score_text(slug, mood)})
            _say("  ✓ Score rendered.")
        else:
            _say("  ⚠ No music model is installed (ACE-Step or MusicGen in Models & Hardware): the film has no score.")
        _audit(slug, 17)
        pg.done('17')

    # 8. Step 18: keyframes (skipping drawn, locked and From text shots)
    kf_failed = nf = 0
    kf_failed_ids: list[str] = []
    aspect = _aspect(slug)                           # the project's frame (Step 02), not always 16:9: Steps 18 and 23 use it
    if pg.todo('18'):
        _stage(80, f"Step 18: Rendering storyboard keyframes (up to {'all' if kf_limit == 9999 else kf_limit} shots)…")
        _keyframe_audits(slug)                       # before the keyframes are asked for: their prompts carry the fixes
        kf = _call("GET", f"/api/v2_keyframes?{q}") or {}
        shots = [sh for sc in kf.get("scenes") or [] for sh in sc.get("shots") or []]
        todo_kf = [s for s in shots if not s.get("has_image") and not s.get("locked") and s.get("clip_source") != "text"][:kf_limit]
        for i, sh in enumerate(todo_kf, start=1):
            _say(f"  Rendering keyframe {sh.get('id')} ({i}/{len(todo_kf)}) via {visual}…")
            render_jobs.set_stage(80 + round(5 * (i - 1) / max(1, len(todo_kf))), f"Step 18: keyframe {i} of {len(todo_kf)} ({sh.get('id')})")
            try:
                _call("POST", "/api/v2_keyframe_render", {"project": slug, "id": sh.get("id"), "prompt": sh.get("prompt"), "aspect_ratio": aspect,
                                                           "engine": visual, "fix_findings": True})
            except StepFailed as e:
                kf_failed += 1
                kf_failed_ids.append(str(sh.get("id")))
                _say(f"  ⚠ Keyframe {sh.get('id')} failed ({e}) — continuing queue.")
        _say("  ✓ Keyframes ready" + (f" ({kf_failed} failed — re-run to resume)." if kf_failed else "."))
        _plate_audit(slug)
        _stop_on_attention(slug, "keyframes", "Step 18", "video", kf_failed_ids)   # a wrong picture is never animated (#3)
        pg.done('18')

    # 8b. Step 19: the clips
    if pg.todo('19'):
        _stage(85, "Step 19: Making the video clips…")
        _audit(slug, 19)
        vids = clip_batch.render_all(slug, text_model, stage=(85, 88))
        if vids.get("skipped"):
            _say(f"  ↻ Resuming: skipping {vids['skipped']} already-rendered video clip(s).")
        for f in vids.get("fallbacks") or []:
            _say(f"    ↳ {f['id']}: used animatic ({f['reason']})")
        for f in vids.get("failed") or []:
            _say(f"  ⚠ Video clip {f['id']} failed ({f['error']})")
        nf = len(vids.get("failed") or [])
        _say(f"  ✓ Video clips ready: {len(vids.get('done') or [])} made" + (f" ({nf} failed — re-run to resume)." if nf else "."))
        _stop_on_attention(slug, "clips", "Step 19", "the edit",     # a clip that failed its checks is not cut in (#19)
                           [str(f.get("id")) for f in vids.get("failed") or [] if f.get("id")])
        pg.done('19')

    # 8c. Step 20: lip-sync, not fatal
    if pg.todo('20'):
        _stage(88, "Step 20: Lip-syncing speaking shots (engine chosen by style)…")
        try:
            ls = _call("POST", "/api/v2_lipsync_run", {"project": slug, "mode": str(_yours(slug, "polish.lipsync") or "auto")}) or {}
            for f in ls.get("failed") or []:
                _say(f"  ⚠ {f.get('shot_id')} was not lip-synced: {f.get('error')}")
            for f in ls.get("prompt_driven") or []:
                _say(f"  ↳ {f.get('shot_id')}: mouth driven by the motion prompt ({f.get('reason')})")
            skipped = len(ls.get("skipped") or [])
            _say(f"  ✓ Lip-sync: {len(ls.get('synced') or [])} shot(s) synced" + (f", {skipped} skipped (wide or unsuited shots)." if skipped else "."))
        except StepFailed as e:
            _say(f"  ⚠ Lip-sync skipped: {e}")
        _finish_clips(slug)
        _audit(slug, 20, 21)
        pg.done('20')

    # 8d. Step 17 effects: MMAudio listens to the clips themselves, so the sounds land on what is seen (#1)
    if pg.todo('17fx'):
        if eng["foley"]:
            _stage(89, f"Step 17: Sound effects from the clips ({eng['foley']})…")
            try:
                _call("POST", "/api/v2_sound_design_render", {"project": slug, "kind": "foley", "engine": eng["foley"],
                                                              "prompt": "the sounds of what is on screen, no music, no voices"})
                _say("  ✓ Effects track rendered.")
            except StepFailed as e:
                _say(f"  ⚠ Effects not made: {e}")
        else:
            _say("  ⚠ No effects model is installed (MMAudio in Models & Hardware): the film has no effects track.")
        pg.done('17fx')

    # 8e. Step 21: the edit list, built again from this run's shot list, lines and sounds (Step 21 kept an old run's cut)
    if pg.todo('21'):
        _stage(89, "Step 21: Assembling the edit…")
        try:
            _call("POST", "/api/edl_edit", {"project": slug, "op": "reassemble"})
            _say("  ✓ Edit assembled from the shot list.")
        except StepFailed as e:
            _say(f"  ⚠ The edit was not assembled: {e}")
        pg.done('21')

    # 9. Step 22: the mix
    if pg.todo('22'):
        _stage(90, "Step 22: Mixing Dialogue, Foley & Score stems…")
        _call("POST", "/api/v2_audio_mix_render", {"project": slug, "normalize_lufs": True,         # the film's own levels
                                                    "score": eng["score"] not in ("", "none")})
        _say("  ✓ Master audio mixed.")
        _audit(slug, 22)
        pg.done('22')

    # 10. Step 23: the film, after the final check (#21): clips, lines in their shots, words on screen, loudness
    if pg.todo('23'):
        _stage(94, "Final check: clips, lines, words on screen and loudness…")
        pre = _call("POST", "/api/v2_preflight", {"project": slug}) or {}
        if pre.get("problems"):
            for p in pre["problems"][:15]:
                _say(f"  ✗ {p.get('shot') or 'film'}: {p.get('text')}")
            raise StepFailed(f"The final check found {len(pre['problems'])} problem(s) (listed above; all in qa/preflight.json). "
                             "Fix them and run Make Full Film again; the film was not made.")
        _say(f"  ✓ Final check passed ({(pre.get('checked') or {}).get('text_frames', 0)} frames read for words on screen, "
             f"mix at {(pre.get('checked') or {}).get('lufs')} LUFS).")
        _stage(96, f"Step 23: Assembling {aspect} Master Cinema MP4…")
        _call("POST", "/api/v2_export_make", {"project": slug, "target": "master_mp4"})
        _audit(slug, 23)
        _stage(100, "🎉 Full Film Complete! Opening Cinema Premiere (Step 23)…")
        pg.done('23')

    return {"status": "ok", "project": slug, "keyframes_failed": kf_failed, "clips_failed": nf}


def _run_safely(slug: str, *args: Any) -> dict[str, Any]:
    """run(), with a route's error logged as the page did ("Autopilot paused on error") before the job ends as an error."""
    import step_lock
    try:
        with step_lock.automatic():                 # nobody is at the page: a step the user approved is left as it is
            return run(slug, *args)
    except StepFailed as e:
        _say(f"❌ Autopilot paused on error: {e}")
        render_jobs.set_stage(-1, "⚠️ Autopilot paused — see log below")
        raise
    except render_jobs.Cancelled:
        _say("✓ Stopped cleanly. All completed steps were saved — you can edit or resume from any step.")
        render_jobs.set_stage(-1, "⏹ Autopilot stopped cleanly — completed work saved")
        raise


def _descriptor(rec: dict[str, Any], **extra: Any) -> dict[str, Any]:
    jid = rec["job_id"]
    return {"status": rec["status"], "job_id": jid, "label": rec["label"], "poll_url": f"/api/v2_render_job?id={jid}",
            "cancel_url": "/api/v2_render_job_cancel", **extra}


@route("GET", "/api/v2_autopilot_run")
def _status(r: Request) -> dict[str, Any]:
    slug = r.q("project", "").strip()
    with _LOCK:
        rec = render_jobs.get_render_job(_RUNNING.get(slug, ""))
    return {"running": bool(rec and rec["status"] in ("queued", "running")), **(_descriptor(rec) if rec else {})}


SETTINGS_FILE = "autopilot_settings.json"
# the window's fields: name -> type the value is kept as (anything else is not saved)
_SETTINGS = {"look": str, "lengthMin": float, "voiceEngine": str, "visualEngine": str, "dialect": str, "scoreMood": str,
             "kfLimit": int, "rating": str}


# the window's fields that are settings of the film
_FILM_KEYS = {"look": "style.look", "lengthMin": "film.length_minutes", "voiceEngine": "make_film.voice_model",
              "visualEngine": "make_film.picture_model", "dialect": "voices.dialect", "scoreMood": "make_film.music",
              "kfLimit": "make_film.keyframes"}


def _settings_path(slug: str) -> Path:
    from bookkit import SLUG_RE
    from layout import project_dir
    if not SLUG_RE.match(slug):
        raise PlanError("not a project name")
    d = project_dir(slug, "book")
    if not d.is_dir():
        raise PlanError(f"no project {slug}")
    return d / SETTINGS_FILE


def clean_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """The window's known fields, of their type; a value that is not of it (or too long) is dropped."""
    out: dict[str, Any] = {}
    for k, kind in _SETTINGS.items():
        v = cfg.get(k)
        if v is None or isinstance(v, bool):
            continue
        try:
            v = kind(v)
        except (TypeError, ValueError):
            continue
        if isinstance(v, str) and (not v or len(v) > 80):
            continue
        out[k] = v
    return out


def load_settings(slug: str) -> dict[str, Any]:
    try:
        import json
        doc = json.loads(_settings_path(slug).read_text(encoding="utf-8"))
    except (OSError, ValueError, PlanError):
        doc = {}
    out = clean_settings(doc) if isinstance(doc, dict) else {}
    try:                                               # the film's settings (File, Film Settings) are what the window shows
        pd = _settings_path(slug).parent
        film = film_settings.entries(pd)
    except PlanError:
        return out
    for field, key in _FILM_KEYS.items():
        e = film.get(key)
        if isinstance(e, dict) and e.get("set_by") != "default":
            out.update(clean_settings({field: e.get("value")}))
    return out


def save_settings(slug: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Keep the window's choices in the project (merged with what it kept: a partial save changes only its fields)."""
    import json
    path = _settings_path(slug)
    keep = {**load_settings(slug), **clean_settings(cfg)}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(keep, indent=2), encoding="utf-8")
    tmp.replace(path)
    look = film_settings.value(_settings_path(slug).parent, "style.look")
    film_settings.settle(path.parent, by="user")
    if film_settings.value(_settings_path(slug).parent, "style.look") != look:       # another look brings its own words
        for key in ("style.words_use", "style.words_avoid", "style.motion"):
            film_settings.release(_settings_path(slug).parent, key)
    return keep


@route("GET", "/api/v2_autopilot_settings")
def _settings_get(r: Request) -> dict[str, Any]:
    slug = r.q("project", "").strip()
    return {"project": slug, "settings": load_settings(slug) if slug else {}, "progress": progress_summary(slug) if slug else {}}


@route("POST", "/api/v2_autopilot_settings")
def _settings_post(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    cfg = r.body.get("cfg")
    if not slug or not isinstance(cfg, dict):
        raise PlanError("project and cfg are required")
    if str(cfg.get("lengthMin", "")).strip() in ("0", "0.0"):        # Auto was picked: the length is Studio's to work out again
        film_settings.release(_settings_path(slug).parent, "film.length_minutes")
    return {"project": slug, "settings": save_settings(slug, cfg)}


@route("POST", "/api/v2_autopilot_run")
def _start(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    cfg = r.body.get("cfg")
    if not slug or not isinstance(cfg, dict):
        raise PlanError("project and cfg are required")
    try:
        save_settings(slug, cfg)                       # the next Make Full Film window opens with these choices
    except (OSError, PlanError) as e:
        log.warning("autopilot settings of %s not saved: %s", slug, e)
    args = (cfg, r.body.get("look_recipe") if isinstance(r.body.get("look_recipe"), dict) else {},
            r.body.get("writer") if isinstance(r.body.get("writer"), dict) else {}, str(r.body.get("text_model") or ""))
    with _LOCK:
        rec = render_jobs.get_render_job(_RUNNING.get(slug, ""))
        if rec and rec["status"] in ("queued", "running"):            # one run per project: the page joins it
            return _descriptor(rec, already_running=True)

        def job() -> dict[str, Any]:
            try:
                return _run_safely(slug, *args)
            finally:
                with _LOCK:
                    if _RUNNING.get(slug) == desc["job_id"]:
                        _RUNNING.pop(slug, None)

        desc = render_jobs.submit_render_job(f"autopilot:{slug}", job)
        _RUNNING[slug] = desc["job_id"]
    return desc
