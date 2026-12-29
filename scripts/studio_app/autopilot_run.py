"""Make Full Film: the 23 steps made in order by one background job of the Studio, and each step on its own.

POST /api/v2_autopilot_run  {project, cfg, look_recipe?, writer?, text_model?}   starts it (or returns the run of that project)
GET  /api/v2_autopilot_run?project=                                              the run of that project, if there is one
GET  /api/v2_autopilot_settings?project=                                         the window's choices this project saved
POST /api/v2_autopilot_settings  {project, cfg}                                  saves them (each change, and at start)
film_run.py has the other buttons: pause, redo or check one step, accept it as it is, the log.

One function makes a step (PHASES), whoever asks for it: Make Full Film or "Redo this step". It calls the same routes as
the step's own buttons and makes only what is missing. After it the step is checked (film_checks.py) and its report is
written (step_reports.py): what it made, what is missing, warnings, time, and the version of all it was made from.

The run starts at the first step that is not passed:
  passed, and nothing it was made from changed      left as it is
  its own files or a setting changed since          checked; gone through again only when something is missing
  a step it reads changed since                     gone through again: what is missing is made, what is there is kept
  locked by the user (step_lock.py)                 checked only
Quality (film_qa.py): what is made is then looked at. An item of a picture, sound or clip step that was not made, or is
faulty, is made again on its own, at most twice (make_film.redos), with a new random start; the faulty file is kept in
<project>/tries/. Never made again: what the user approved or locked, a file that was there before this run and opens,
text, and what cannot work at all (a missing model, a full disk).
A step that ends with an error stops the run for the user, who fixes it, makes it again or accepts it. The setting
"When a step ends with an error" (make_film.after_error) can let the run go on with the steps that do not need it.

Each step is audited as its Audit button does, with its fixes applied (auto_apply), before anything is drawn from it. A
finding the audit did not fix gets its recommended fix; how somebody or something looks waits for the user. An audit that
cannot run is a warning. A step is not audited again when its saved audit is newer than every text file of that step and
of the steps before it and than the audit code. After the audits the local writer is unloaded, so the renders have the GPU.

cfg: {look, lengthMin, voiceEngine, visualEngine, dialect, scoreMood, kfLimit, rating, afterError, redos, restart} from the Make
Full Film window. restart: true (never saved) goes through every step again; pictures and clips that exist are kept.
look_recipe: {positives, negatives, motion_cadence} of the look (V2_STYLE_RECIPES in the page). writer: {engine, claude_model}.
"""
from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import film_settings
import gpu_line
import step_reports

from . import clip_batch, film_checks, film_qa, item_edits, picture_qa, render_jobs, step_numbers
from .api import Request, dispatch, route
from .common import PlanError

log = logging.getLogger(__name__)

_LOCK = threading.Lock()
_RUNNING: dict[str, str] = {}          # project -> the job id of its run
MAX_SETS = 0                           # Step 13 plates one run makes; 0 = every place of the story (a 7th place used to get
                                       # no set picture, and its keyframes invented a new room each shot)


class StepFailed(RuntimeError):
    """A route answered with an error; the run stops here (the page showed "Autopilot paused on error")."""


# ---------------------------------------------------------------- what the run is making now
_NOW = threading.local()                     # .doing: the _Doing of this run's thread


class _Doing:
    """A step (or the steps made together) being made: its lines, what was not made, its warnings and its time."""

    def __init__(self, pd: Path, keys: tuple[str, ...], tries: dict[str, int]) -> None:
        self.pd, self.keys, self.key, self.tries = pd, keys, keys[0], tries
        self.not_made: dict[str, list[dict[str, str]]] = {k: [] for k in keys}
        self.warnings: dict[str, list[str]] = {k: [] for k in keys}
        self.seconds = dict.fromkeys(keys, 0.0)
        self.before = {k: step_reports.files(pd, step_reports.step_of(k)) for k in keys}
        self.redone: dict[str, dict[str, Any]] = {}        # item -> {"tries": files kept, "n"}
        self._since = time.monotonic()
        self.began = time.time()

    def on(self, key: str) -> None:
        now = time.monotonic()
        self.seconds[self.key] += now - self._since
        self._since = now
        if key in self.keys:
            self.key = key

    def products(self, key: str) -> list[str]:
        now = step_reports._part(key, step_reports.files(self.pd, step_reports.step_of(key)))
        return sorted(f for f, h in now.items() if self.before[key].get(f) != h)


def _doing() -> _Doing | None:
    return getattr(_NOW, "doing", None)


def _keep_line(text: str) -> None:
    """Every line of the run also goes into the film's own log, under its step."""
    pd, d = getattr(_NOW, "pd", None), _doing()
    if pd is None or not text.strip():
        return
    level = "problem" if "✗" in text or "❌" in text else "note" if "⚠" in text else "info"
    if level == "note" and d:
        d.warnings[d.key].append(text.strip().lstrip("⚠ "))
    step_reports.add_log(pd, text.strip(), d.key if d else "", level, **({"try": d.tries.get(d.key, 1)} if d else {}))


def _say(text: str) -> None:
    render_jobs.log_line(text)


def _on(key: str) -> None:
    """What follows belongs to this step (Steps 05-08 and 15-16 are made together)."""
    d = _doing()
    if d:
        d.on(key)


def _not_made(ident: str, text: str, **more: Any) -> None:
    """A thing the step should have made and did not, or made wrong: the step is completed with an error."""
    d = _doing()
    if d:
        d.not_made[d.key].append({"id": ident, "text": text, **more})
    _say(f"  ✗ {text}")


def progress_summary(slug: str) -> dict[str, Any]:
    """What the window shows: the steps done, and the step the run goes on at ("" when every step is done)."""
    pd = _project(slug)
    steps, now = step_reports.load(pd), {}
    done = [k for k in step_reports.KEYS if steps.get(k, {}).get("state") in step_reports.DONE
            and not step_reports.stale(pd, k, steps[k], now)[0]]
    nxt = next((k for k in step_reports.KEYS if k not in done), "")
    return {"done": done, "next": title(nxt) if nxt else "", "next_key": nxt, "started": bool(steps)}


def title(key: str) -> str:
    n = step_reports.step_of(key)
    return f"Step {n:02d}: " + {"17": "score", "17fx": "sound effects"}.get(key, step_numbers.STEPS[n - 1][3])


# steps left alone once the user approved them. The others are gone through (a missing line, keyframe or clip is still
# made), with nothing already there rewritten: the routes refuse it (step_lock_routes).
_WHOLE = ("02", "10", "11", "12", "13", "17", "17fx", "20", "21", "22")


def _locked(slug: str, step: int) -> bool:
    import step_lock
    return step_lock.is_locked(_project(slug), step)


def _left_alone(slug: str, key: str) -> bool:
    return key in _WHOLE and _locked(slug, step_reports.step_of(key))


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
        for x in got.get("held_back") or []:
            if "approved and locked" in x:
                _say(f"  🔒 {x}")
    except Exception as e:  # noqa: BLE001  (a waiting change must not stop the film)
        log.warning("waiting changes of %s step %s: %s", slug, key, e)


def _again() -> dict[str, Any]:
    """What is added to a request while an item is made again: a new random start (the old one gives the same picture)."""
    return {"fresh_seed": True} if getattr(_NOW, "redo", 0) else {}


def _stage(pct: int, text: str) -> None:
    render_jobs.check_paused()
    render_jobs.set_stage(pct, text)
    render_jobs.log_line("▸ " + text)


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """One route of the Studio, in this process. Raises StepFailed with the route's error; Cancelled when Stop came, Paused
    before the next thing is made when Pause was pressed."""
    render_jobs.check_cancelled()
    if method == "POST":
        render_jobs.check_paused()
    parts = urlsplit(path)
    req = Request(query=parse_qs(parts.query), body=dict(body or {}))
    import step_lock
    with step_lock.automatic():                     # nobody is at the page: what the user approved is left as it is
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
            dispatch("POST", "/api/stop", Request(body={}))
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
                                                                  "engine": visual, **_again()}) or {}
            except StepFailed as e:
                # the views after it are turned from it (as the page, the ring of this outfit stops here)
                _not_made(f"view:{name}/{oid}/{vk}", f"{vlabel} of {label} not made: {e}")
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
                                                       "engine": visual, **_again()})
        except StepFailed as e:
            _not_made(f"view:{name}/{oid}/sheet", f"3-Panel Pro Sheet of {label} not made: {e}")


# ---------------------------------------------------------------- the audits of each step
def _free_gpu() -> None:
    """The audits leave the local writer (about 17 GB) in Ollama: unload it, so the next render has the graphics card."""
    try:
        from local_runners.gpu_lease import get_default_manager
        mgr = get_default_manager()
        names, _gb, _warning = mgr.ollama_ps()
        if names and not gpu_line.busy():        # a model at work for something else is unloaded by the next render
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
    if _again():                                       # only one item is made again: its step was audited just now
        return False
    from . import film_items
    pd = _project(slug)
    mine = film_items.yours(slug, pd, steps)           # the texts the user wrote in the pop-up: no audit changes them
    try:
        return _audit_steps(slug, *steps)
    finally:
        film_items.keep(slug, pd, mine)


def _audit_steps(slug: str, *steps: int) -> bool:
    ran = False
    for step in steps:
        _on(f"{step:02d}")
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
    unsolved: list[str] = []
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
        if text and text == str(it.get("current_text") or "").strip() and not re.search(r"(?i)\b(?:keep|as written)\b", str(best.get("label") or "")):
            unsolved.append(str(it.get("target") or "?"))      # "Clarify it below" changes nothing: it was counted as mended
            continue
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
    if unsolved:
        _say(f"    ⚖ Step {step:02d}: {len(unsolved)} finding(s) without a fix wait for you ({', '.join(dict.fromkeys(unsolved))}). Open Step {step:02d} and press Resolve Decisions.")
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
        got = {} if _again() else _call("POST", "/api/v2_props_backdrops_extract", {"project": slug}) or {}
        c = got.get("counts") or {}
        if got:
            _say(f"  ✓ {int(c.get('props') or 0)} prop(s) and {int(c.get('backdrops') or 0)} backdrop(s) listed from the script.")
    except StepFailed as e:
        _not_made("list", f"props & backdrops not pulled from the script: {e}")
    _audit(slug, 10)
    items = (_quiet("GET", f"/api/v2_props_backdrops?{q}") or {}).get("items") or []
    for it in [i for i in items if isinstance(i, dict) and i.get("name") and not i.get("image_url")]:
        kind = str(it.get("kind") or "prop")
        _say(f"  Rendering Step 10 {'backdrop' if kind == 'backdrop' else 'prop'} {it['name']}…")
        try:
            _call("POST", "/api/v2_prop_backdrop_render", {"project": slug, "id": it.get("id") or "", "name": it["name"],
                                                            "kind": kind, "use_ref": bool(it.get("ref_url")) and item_edits.value(_project(slug), f"prop:{it['name']}", "use_ref") != "no", "engine": visual, **_again()})
        except StepFailed as e:
            _not_made(f"prop:{it['name']}", f"{it['name']} not made: {e}")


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
    # the gate (#22): a heading still buried, the end still missing, or new scenes nobody has read need the user
    written = (rep.get("written") or {}).get("added") or []
    left_end = [g for g in (rep.get("written") or {}).get("left") or [] if g.get("ending")]
    if not rep.get("step_locked") and (rep.get("buried_headings") or written or left_end):
        for b in rep.get("buried_headings") or []:
            _not_made(f"buried:{b['scene']}", f"a scene heading is still inside scene {b['scene']}")
        for x in written:
            _not_made(f"written:{'+'.join(x['scenes'])}", f"the end of the story was missing and was written as {', '.join(x['scenes'])}: read it")
        for g in left_end:
            _not_made("ending", "the end of the story is missing and could not be written: " + "; ".join(f"\"{ln['text'][:40]}\"" for ln in g["lines"][:3]))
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
    was = _book_approved(slug)
    try:
        _call("POST", "/api/continuity_approve", {"project": slug})
    except StepFailed as e:
        raise StepFailed(f"Step 09 continuity book could not be approved: {e}") from e
    if was and was == _book_approved(slug):
        _say("  ✓ Continuity book: approved, and nothing changed in it since.")
    else:
        _say("  ✓ Continuity book approved again (Steps 10–13 changed it)." if again else "  ✓ Continuity book locked & approved.")


def _book_approved(slug: str) -> str:
    """The fingerprint of the book that was approved last."""
    import gates
    return str((gates._load(_project(slug)).get("continuity") or {}).get("hash") or "")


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
            _not_made(f"finish:{f.get('shot_id')}", f"{f.get('shot_id')} was not finished: {f.get('error')}")
        _say(f"  ✓ {len(up.get('upscaled') or [])} clip(s) finished.")
    except StepFailed as e:
        _not_made("finish", f"the clips were not enlarged: {e}")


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
@dataclass
class _Film:
    """What a run knows: the project, the window's choices and the engines picked for it."""
    slug: str
    cfg: dict[str, Any]
    recipe: dict[str, Any] = field(default_factory=dict)
    writer: dict[str, Any] = field(default_factory=dict)
    text_model: str = ""
    again: bool = False                              # the step was asked for again (Redo, Force restart)
    changed: str = ""                                # why a finished step is gone through again ("inputs", ...)
    _shots: list[str] | None = None
    _kept: bool = False
    looking: Any = True                              # film_qa.py's want["look"]

    @property
    def aspect(self) -> str:
        """The film's shape as it is set now (Steps 18 and 23): read once at the start, it missed a change made on the way."""
        return _aspect(self.slug)

    def __post_init__(self) -> None:
        self.cfg = _with_step17_music(self.slug, self.cfg)
        self.pd = _project(self.slug)
        self.q = f"project={self.slug}"
        self.look = str(self.cfg.get("look") or "")
        self.visual = str(self.cfg.get("visualEngine") or "local")
        self.limit = int(self.cfg.get("kfLimit") or 12)
        self.dialect, self.mood = str(self.cfg.get("dialect") or ""), str(self.cfg.get("scoreMood") or "")
        self.rating = str(self.cfg.get("rating") or "keep").strip().lower()
        self.engines = pick_engines(self.slug, self.cfg)
        self.engines.update({k: m for k in ("score", "foley") if (m := item_edits.value(self.pd, k, "model"))})     # the user's own
        if item_edits.left_out(self.pd, "score"):    # the user goes on without it (film_items.py)
            self.engines["score"] = "none"
        if item_edits.left_out(self.pd, "foley"):
            self.engines["foley"] = ""
        w = {k: v for k, v in (self.writer or {}).items() if k in ("engine", "claude_model") and v}
        self.writer = w if w.get("engine") else {}

    def shots(self, keep: bool = False) -> list[str]:
        """The shots this film draws now, at most the window's limit: chosen once and kept in Step 18's report (keep), so
        a run that was stopped goes on with the same shots. Redo and Force restart choose the next ones."""
        if self._shots is None:
            shots = film_checks.shots_of(_quiet("GET", f"/api/v2_keyframes?{self.q}") or {})
            if not shots:
                return []
            rec = step_reports.load(self.pd).get("18") or {}
            was = rec.get("shots") if isinstance(rec.get("shots"), dict) else None
            ready = [s for s in shots if film_checks.drawn(s) or s.get("locked")]
            left = [str(s.get("id")) for s in shots if s not in ready]
            if was and was.get("limit") == self.limit:
                here = {str(s.get("id")) for s in shots}
                self._shots = [i for i in was.get("ids") or [] if i in here]
            elif was or (rec.get("state", "waiting") != "waiting" and not rec.get("again")):     # the limit was changed, or a film from before this
                self._shots = left[:max(0, min(self.limit, len(shots)) - len(ready))]
            else:
                self._shots = left[:self.limit]
        if keep and not self._kept:
            step_reports.update(self.pd, "18", shots={"limit": self.limit, "ids": self._shots})
            self._kept = True
        return self._shots

    def want(self) -> dict[str, Any]:
        return {"look": self.looking, "shots": self.shots, "score": self.engines["score"], "foley": self.engines["foley"], "voice": self.engines.get("voice", "")}

    def accepted(self, key: str) -> set[str]:
        return set(step_reports.accepted(self.pd, step_reports.load(self.pd).get(key) or {}))

    def minutes(self) -> float:
        """The film's length (Step 06): the window's, else the user's, else worked out from the story."""
        m = float(self.cfg.get("lengthMin") or 0)
        if m <= 0 and film_settings.set_by(self.pd, "film.length_minutes") == "user":
            m = float(film_settings.value(self.pd, "film.length_minutes"))
            _say(f"  ✓ Length: {m:g} min, as you set it.")
        if m <= 0:
            chapters = (_quiet("GET", f"/api/chapters?{self.q}") or {}).get("chapters") or []
            words = sum(float(c.get("words") or 0) for c in chapters if isinstance(c, dict))
            if words > 0:
                m = min(180.0, _round_half(_round_half(words / 145) * 0.7))
                _say(f"  ✓ Auto length matched book ({int(words):,} words → ~{m:g} min).")
        return m


def _p01_story(f: _Film) -> None:
    _stage(2, "Step 01: The story…")


def _p02_style(f: _Film) -> None:
    _stage(4, f"Step 02: Locking visual style ({f.look})…")
    _call("POST", "/api/global_params", {"project": f.slug, "look": f.look, "words_from": "look",
                                         **{k: f.recipe[k] for k in ("positives", "negatives", "motion_cadence") if f.recipe.get(k)}})
    _audit(f.slug, 2)


def _p03_hardware(f: _Film) -> None:
    _stage(6, "Step 03: Models of this film…")
    e = f.engines
    _say(f"  ✓ Pictures: {f.visual}. Voices: {e['voice'] or 'the default'}. Music: {e['score'] or 'no model installed'}. "
         f"Effects: {e['foley'] or 'no model installed'}.")


def _p04_chapters(f: _Film) -> None:
    _stage(8, "Step 04: Reading book & splitting chapters…")
    have = (_quiet("GET", f"/api/chapters?{f.q}") or {}).get("chapters") or []
    if have:
        _say(f"  ✓ {len(have)} chapter(s) already ready.")
    else:
        ing = _call("POST", "/api/v2_ingest_book", {"project": f.slug})
        _say(f"  ✓ Book read & split into {(ing or {}).get('chapters') or 1} chapter(s).")
    _audit(f.slug, 4)


def _p05_script(f: _Film) -> None:
    """Steps 05-08, made together by "Read it in"."""
    _stage(26, "Steps 05–08: Checking coverage, beats & screenplay…")
    _on("06")
    minutes = f.minutes()
    if minutes > 0:                               # the length belongs to Step 06; Step 07 and the writer work to it
        _call("POST", "/api/global_params", {"project": f.slug, "target_minutes": minutes})
    if f.rating not in ("keep", "auto", ""):      # the window's rating overrides Step 05 and the story's audience
        got = _call("POST", "/api/production_rating", {"project": f.slug, "rating": f.rating}) or {}
        _say(f"  ✓ Rating: {_rating_name(got.get('rating'))} (chosen in this window; the Step 06 audit does not change it).")
    _on("05")
    sp = _quiet("GET", f"/api/screenplay?{f.q}")
    if not sp or not (sp.get("scenes") or []):
        _say(f"  Writing coverage, beats & screenplay (target: {f'{minutes:g} min' if minutes > 0 else 'auto'})…")
        _call("POST", "/api/read_it_in", {"project": f.slug, **f.writer, **({"minutes": minutes} if minutes > 0 else {})})
        _wait_for_studio_job()
    else:
        _say(f"  ✓ Screenplay ready ({len(sp['scenes'])} scenes).")
    if f.rating in ("keep", "auto", ""):          # a project whose coverage came before this: its audience's rating
        got = _quiet("POST", "/api/production_rating", {"project": f.slug, "rating": "keep"}) or {}
        if got:
            why = "your choice in Step 05" if got.get("from") == "user" else (got.get("story_why") or "the default")
            _say(f"  ✓ Rating: {_rating_name(got.get('rating'))} ({why}).")
    _audit(f.slug, 5, 6, 7, 8)
    _on("08")
    _check_screenplay(f.slug)
    _check_sizes(f.slug)


def _p09_continuity(f: _Film) -> None:
    _stage(38, "Step 09: Building & approving continuity book…")
    cb = _quiet("GET", f"/api/continuity_book?{f.q}")
    if not cb or not (cb.get("book") or {}).get("characters"):
        _call("POST", "/api/continuity_bootstrap", {"project": f.slug})
    _keep_input_facts(f.slug)                     # first: the audit suggests the input's words from the facts read here
    _audit(f.slug, 9)
    _approve_continuity(f.slug)


def _p10_props(f: _Film) -> None:
    _stage(40, "Step 10: Pulling props & dynamic backdrops from the script…")
    _props_and_backdrops(f.slug, f.q, f.visual)


def _p11_cast(f: _Film) -> None:
    _stage(42, "Step 11: Syncing cast dossiers…")
    _quiet("GET", f"/api/characters?{f.q}")
    _merge_cast(f.slug)
    _audit(f.slug, 11, 12)


def _p12_turnarounds(f: _Film) -> None:
    """Every outfit of every character: its eight views (the front first: the others are turned from it), then its 3-Panel
    Pro Sheet (close-up | front | back)."""
    _stage(44, "Step 12: Generating character turnarounds & 3-Panel Pro Sheets…")
    turn = _call("GET", f"/api/v2_turnarounds?{f.q}") or {}
    for tc in turn.get("characters") or []:
        if tc.get("name"):
            _turnarounds_of(f.slug, tc, f.look, f.visual)
    if not _again():
        _cast_lineup(f.slug)


def _p13_sets(f: _Film) -> None:
    _stage(46, "Step 13: Generating static set plates…")
    _audit(f.slug, 13)
    book = (_call("GET", f"/api/continuity_book?{f.q}") or {}).get("book") or {}
    todo = film_checks.places_without_a_set(book, _quiet("GET", f"/api/v2_sets_hidden?{f.q}") or {})
    for p in todo[:MAX_SETS or None]:
        _say(f"  Rendering Step 13 set plate for {p['name']}…")
        try:
            _call("POST", "/api/v2_set_render", {"project": f.slug, "name": p["name"], "view_id": "main", "view_label": "Establishing View",
                                                 "description": p["description"], "lighting": p["lighting"], "engine": f.visual,
                                                 "use_ref": item_edits.value(f.pd, f"set:{p['name']}", "use_ref") != "no", **_again()})
        except StepFailed as e:
            _not_made(f"set:{p['name']}", f"{p['name']} not made: {e}")


def _p14_shots(f: _Film) -> None:
    slug = f.slug
    _stage(48, "Step 14: Checking & approving shot list…")
    # Steps 10-13 change the book (audit fixes, cast dossiers, outfits, sets) and a change takes the Step 09 approval
    # away; the shot list is written from the book as it is now, so the run approves it again first
    _approve_continuity(slug, again=True)
    sl = _quiet("GET", f"/api/shot_list?{f.q}")
    if not sl or not ((sl.get("list") or {}).get("scenes") or []):
        cur = _quiet("GET", "/api/log?since=0") or {}
        if cur.get("running") or (cur.get("queued") or 0) > 0:
            _say("  Waiting for active background job to finish before starting shot list…")
            _wait_for_studio_job()
        _say("  Generating shot list…")
        _call("POST", "/api/shot_list", {"project": slug, "queue": True, **f.writer})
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
            _call("POST", "/api/shot_list", {"project": slug, "queue": True, "force": force, **f.writer})
            _wait_for_studio_job()
            _merge_cast(slug)
            if not (_quiet("POST", "/api/v2_shot_sync", {"project": slug}) or {}).get("issues"):
                break
    _audit(slug, 14, 3)
    _call("POST", "/api/shot_list_approve", {"project": slug})     # refused (the run stops) if it still does not film the screenplay
    _say("  ✓ Shot list ready & approved.")


def _p15_voices(f: _Film) -> None:
    """Steps 15-16: voices and the spoken lines (only the scenes of the shots this run draws)."""
    slug, voice = f.slug, f.engines["voice"]
    _stage(58, f"Steps 15–16: Casting voices ({f.dialect}) & rendering dialogue via {voice}…")
    if not _again():
        _call("POST", "/api/redo_audio", {"project": slug, "mode": "dialogue", "dialect": f.dialect})
    _on("16")
    lines = film_checks.lines_wanted(_quiet("GET", f"/api/v2_keyframes?{f.q}"), _call("GET", f"/api/v2_dialogue?{f.q}") or {}, f.shots(keep=True))
    todo = [ln for ln in lines if not ln.get("has_audio")]
    per = 20 if voice == "indextts2" else 4                 # IndexTTS loads a large model once per request
    for i in range(0, len(todo), per):
        batch = todo[i:i + per]
        _say(f"  Rendering dialogue lines {i + 1}–{min(i + per, len(todo))} of {len(todo)}…")
        res = _call("POST", "/api/v2_dialogue_render", {"project": slug, "dialect": f.dialect, "engine": voice, "lines": batch}) or {}
        for x in res.get("failed") or []:
            _not_made(f"line:{x.get('id')}", f"{x.get('id')} was not rendered: {x.get('error')}")
    _say(f"  ✓ Spoken dialogue: {len(lines)} line(s) scoped to rendered shots.")
    _audit(slug, 15, 16)


def make_sound(f: _Film, kind: str) -> None:
    """The music ("score") or the sound effects ("foley"), from the user's own words and model when they gave them."""
    engine = f.engines[kind]
    if engine in ("", "none"):
        raise StepFailed("this film has no music: choose a model for it here, and it has" if engine else "no model for it is installed (Models & Hardware)")
    prompt = item_edits.value(f.pd, kind, "prompt") or (
        _score_text(f.slug, f.mood) if kind == "score" else "the sounds of what is on screen, no music, no voices")
    _call("POST", "/api/v2_sound_design_render", {"project": f.slug, "kind": kind, "engine": engine, "prompt": prompt,
                                                  **({"mood": f.mood} if kind == "score" else {})})


def _p17_score(f: _Film) -> None:
    """The music by a music model, or none (#1: the preview synth is never the film's score)."""
    engine = f.engines["score"]
    if engine == "none":
        _stage(70, "Step 17: No score (the film plays without music).")
    elif not engine:
        _stage(70, "Step 17: Score…")
        _not_made("score", "no music model is installed (ACE-Step or MusicGen in Models & Hardware): the film has no score")
    elif not f.again and not film_checks.check("17", f.slug, f.pd, _ask, f.want()):
        _stage(70, "Step 17: Score…")
        _say("  ✓ The score that is there is kept (Redo this step makes a new one).")
    else:
        _stage(70, f"Step 17: Scoring the film ({f.mood or 'cinematic'}) with {engine}…")
        make_sound(f, "score")
        _say("  ✓ Score rendered.")
    _audit(f.slug, 17)


def _p18_keyframes(f: _Film) -> None:
    _stage(80, f"Step 18: Rendering storyboard keyframes (up to {'all' if f.limit == 9999 else f.limit} shots)…")
    if not _again():
        _keyframe_audits(f.slug)                 # before the keyframes are asked for: their prompts carry the fixes
    shots = film_checks.shots_of(_call("GET", f"/api/v2_keyframes?{f.q}") or {})
    left = [s for s in shots if not film_checks.drawn(s) and not s.get("locked")]
    ids = set(f.shots(keep=True))
    todo = [s for s in left if str(s.get("id")) in ids]
    failed = 0
    for i, sh in enumerate(todo, start=1):
        render_jobs.check_paused()
        _say(f"  Rendering keyframe {sh.get('id')} ({i}/{len(todo)}) via {f.visual}…")
        render_jobs.set_stage(80 + round(5 * (i - 1) / max(1, len(todo))), f"Step 18: keyframe {i} of {len(todo)} ({sh.get('id')})")
        try:
            _call("POST", "/api/v2_keyframe_render", {"project": f.slug, "id": sh.get("id"), "prompt": sh.get("prompt"),
                                                      "aspect_ratio": f.aspect, "engine": f.visual, "fix_findings": True, **_again()})
        except StepFailed as e:
            failed += 1
            _not_made(f"keyframe:{sh.get('id')}", f"Keyframe {sh.get('id')} failed: {e}")
    _say(f"  ✓ {len(todo) - failed} of {len(todo)} keyframe(s) made.")
    if len(left) > len(todo) and not _again():
        _say(f"  ⚠ {len(left) - len(todo)} shot(s) have no keyframe yet: at most {f.limit} are drawn at a time (Redo this step draws the next ones).")
    if not _again():
        _plate_audit(f.slug)


def _p19_clips(f: _Film) -> None:
    _stage(85, "Step 19: Making the video clips…")
    _audit(f.slug, 19)
    vids = clip_batch.render_all(f.slug, f.text_model, stage=(85, 88), **({"fresh": True} if _again() else {}))
    if vids.get("skipped"):
        _say(f"  ↻ Resuming: skipping {vids['skipped']} already-rendered video clip(s).")
    for x in vids.get("fallbacks") or []:
        _say(f"    ⚠ {x['id']}: used animatic ({x['reason']})")
    for x in vids.get("failed") or []:
        _not_made(f"clip:{x.get('id')}", f"Video clip {x.get('id')} failed: {x.get('error')}")
    _say(f"  ✓ {len(vids.get('done') or [])} clip(s) made.")


def _p20_polish(f: _Film) -> None:
    kept = f.accepted("19")                      # a clip the user accepted stays accepted when its mouth or size is done
    try:
        _polish(f)
    finally:
        _still_accepted(f.pd, "19", kept)


def _still_accepted(pd: Path, key: str, ids: set[str]) -> None:
    """These items are still accepted, as their files are now."""
    from . import attention
    rec = step_reports.load(pd).get(key) or {}
    of = {i: {**v, "mark": step_reports.mark(pd, v["file"])} if i in ids else v for i, v in (rec.get("accepted_files") or {}).items()}
    if of != (rec.get("accepted_files") or {}):
        step_reports.update(pd, key, accepted_files=of)
    for sid in {i.split(":")[1] for i in ids if i.startswith("clip:")}:
        attention.accept(pd, f"clip:{sid}")


def _polish(f: _Film) -> None:
    _stage(88, "Step 20: Lip-syncing speaking shots (engine chosen by style)…")
    try:
        ls = _call("POST", "/api/v2_lipsync_run", {"project": f.slug, "mode": str(_yours(f.slug, "polish.lipsync") or "auto")}) or {}
        for x in ls.get("failed") or []:
            _not_made(f"lips:{x.get('shot_id')}", f"{x.get('shot_id')} was not lip-synced: {x.get('error')}")
        for x in ls.get("prompt_driven") or []:
            _say(f"  ↳ {x.get('shot_id')}: mouth driven by the motion prompt ({x.get('reason')})")
        skipped = len(ls.get("skipped") or [])
        _say(f"  ✓ Lip-sync: {len(ls.get('synced') or [])} shot(s) synced" + (f", {skipped} skipped (wide or unsuited shots)." if skipped else "."))
    except StepFailed as e:
        _not_made("lips", f"lip-sync not made: {e}")
    _finish_clips(f.slug)
    _audit(f.slug, 20, 21)


def _p17_effects(f: _Film) -> None:
    """MMAudio listens to the clips themselves, so the sounds land on what is seen (#1)."""
    engine = f.engines["foley"]
    _stage(89, f"Step 17: Sound effects from the clips{f' ({engine})' if engine else ''}…")
    if item_edits.left_out(f.pd, "foley"):
        _say("  ✓ No sound effects: you left them out.")
    elif engine:
        make_sound(f, "foley")
        _say("  ✓ Effects track rendered.")
    elif _yours(f.slug, "sound.foley_model"):
        _not_made("foley", "the effects model you picked is not installed: the film has no effects track")
    else:
        _say("  ⚠ No effects model is installed (MMAudio in Models & Hardware): the film has no effects track.")


def _p21_edit(f: _Film) -> None:
    """The cut on this run's shots, lines and sounds. What the user changed in it stays (edl.update)."""
    _stage(89, "Step 21: Assembling the edit…")
    _call("POST", "/api/edl_edit", {"project": f.slug, "op": "update"})
    _say("  ✓ Edit up to date with the shot list; your own cuts are kept.")


def _p22_mix(f: _Film) -> None:
    _stage(90, "Step 22: Mixing Dialogue, Foley & Score stems…")
    _call("POST", "/api/v2_audio_mix_render", {"project": f.slug, "normalize_lufs": True,         # the film's own levels
                                               "score": f.engines["score"] not in ("", "none")})
    _say("  ✓ Master audio mixed.")
    _audit(f.slug, 22)


def _p23_film(f: _Film) -> None:
    """The film, after the final check (#21): clips, lines in their shots, words on screen, loudness."""
    _stage(94, "Final check: clips, lines, words on screen and loudness…")
    pre = _call("POST", "/api/v2_preflight", {"project": f.slug}) or {}
    ok, stop = f.accepted("23"), 0
    for p in pre.get("problems") or []:
        ident = f"final:{p.get('kind') or ''}:{p.get('shot') or 'film'}"
        _not_made(ident, f"{p.get('shot') or 'film'}: {p.get('text')}")
        stop += ident not in ok
    if stop:
        _not_made("film", f"The final check found {stop} problem(s) (all in qa/preflight.json): the film was not made")
        return
    _say(f"  ✓ Final check done ({(pre.get('checked') or {}).get('text_frames', 0)} frames read for words on screen, "
         f"mix at {(pre.get('checked') or {}).get('lufs')} LUFS).")
    _stage(96, f"Step 23: Assembling {f.aspect} Master Cinema MP4…")
    _call("POST", "/api/v2_export_make", {"project": f.slug, "target": "master_mp4"})
    _audit(f.slug, 23)


# The film's steps in the order they are made: (the steps made together, what makes them). The sound effects are Step 17's
# second part, made from the clips.
PHASES: tuple[tuple[tuple[str, ...], Callable[[_Film], None]], ...] = (
    (("01",), _p01_story), (("02",), _p02_style), (("03",), _p03_hardware), (("04",), _p04_chapters),
    (("05", "06", "07", "08"), _p05_script), (("09",), _p09_continuity), (("10",), _p10_props), (("11",), _p11_cast),
    (("12",), _p12_turnarounds), (("13",), _p13_sets), (("14",), _p14_shots), (("15", "16"), _p15_voices), (("17",), _p17_score),
    (("18",), _p18_keyframes), (("19",), _p19_clips), (("20",), _p20_polish), (("17fx",), _p17_effects), (("21",), _p21_edit),
    (("22",), _p22_mix), (("23",), _p23_film))
_MADE_AGAIN = ("21", "22", "23")               # made by Studio alone and quick: a changed setting makes them again


# ---------------------------------------------------------------- one step: made, checked, reported
def _ask(path: str) -> Any:
    return _quiet("GET", path)


def _plan(f: _Film, keys: tuple[str, ...]) -> tuple[str, str]:
    """What to do with a step now: ("skip" | "check" | "run", why)."""
    steps, versions = step_reports.load(f.pd), {}
    do, why = "skip", ""
    for k in keys:
        rec = steps.get(k) or {}
        if rec.get("state") == "check":
            got = ("run" if rec.get("again") else "check", str(rec.get("reason") or ""))
        elif rec.get("state") not in step_reports.DONE:
            got = ("run", {"error": "it was completed with an error", "stopped": "it was stopped", "running": "it was stopped"}.get(str(rec.get("state")), ""))
        else:
            what, words = step_reports.stale(f.pd, k, rec, versions)
            again = what == "inputs" or (what == "settings" and k in _MADE_AGAIN)
            got = ("run" if again else "check" if what else "skip", words)
        if ("skip", "check", "run").index(got[0]) > ("skip", "check", "run").index(do):
            do, why = got
    if do == "run" and _left_alone(f.slug, keys[0]):
        return "check", "approved by you"
    return do, why


def _found(f: _Film, d: _Doing) -> None:
    """The check after the step: what is missing that the step did not say itself."""
    for k in d.keys:
        d.on(k)
        try:
            found = film_checks.check(k, f.slug, f.pd, _ask, f.want())
        except film_checks.Unknown as e:
            _say(f"  ⚠ {title(k)} could not be checked: {e}")
            continue
        if k not in film_checks.CHECKS and not (step_reports.load(f.pd).get(k) or {}).get("finished"):
            _say(f"  ⚠ {title(k)}: Studio has no check of its own for this step.")
        said = " ".join(p["text"] for p in d.not_made[k])
        for p in found:
            thing = p["id"].split(":", 1)[-1].split("/")[0]
            if not any(p["id"] == q["id"] for q in d.not_made[k]) and not (":" in p["id"] and re.search(rf"(?<!\w){re.escape(thing)}(?!\w)", said)):
                _not_made(p["id"], p["text"])
        if f.looking and k in _LOOKED_AT:
            _say(f"  Looking at what {title(k)} made…" if k != "16" else "  Listening to the recorded lines…")
        faults = film_qa.check(k, f.slug, f.pd, _ask, f.want())
        if f.looking and k in _LOOKED_AT and k != "16":
            _free_gpu()                                        # the picture model leaves the graphics card to what is made next
        for p in faults:
            if p["level"] == "note":
                if p["text"] not in d.warnings[k]:
                    _say(f"  ⚠ {p['text']}")
                continue
            more = {x: p[x] for x in ("expected", "received", "file", "fix", "avoid", "wrong") if p.get(x)}
            same = next((q for q in d.not_made[k] if q["id"] == p["id"]), None)
            if same is None:
                _not_made(p["id"], p["text"], **more)
            elif "file" in more and "file" not in same:       # an older finding (its cast check) must not hide a faulty file
                same.update(more, text=p["text"])


# ---------------------------------------------------------------- the redo rules
_LOOKED_AT = ("10", "12", "13", "16", "18", "19", "20")      # film_qa.py's level 3: picture_qa.py, clip_watch.py, lip_check.py
REDO_STEPS = ("10", "12", "13", "16", "17", "18", "19", "17fx", "22", "23")      # their products are pictures, sound and clips
_REDO_KINDS = ("prop", "view", "set", "line", "score", "foley", "keyframe", "clip", "mix", "film")
_CANNOT = re.compile(r"(?i)not installed|not set up|is missing|no space|disk|out of memory|unavailable|not ready|is not running|no .{0,20}model|"
                     r"choose|locked|approved|needs fixing first|required|final check found")


def _to_redo(f: _Film, d: _Doing) -> list[dict[str, Any]]:
    """The faults that making the item again can mend."""
    key = d.key
    if key not in REDO_STEPS or _locked(f.slug, step_reports.step_of(key)):
        return []
    ok = f.accepted(key)
    if any(p["id"].startswith("final:") and p["id"] not in ok for p in d.not_made[key]):
        return []                                              # the final check stopped the film: joining it again mends nothing
    faults = [p for p in d.not_made[key] if p["id"] not in ok and p["id"].split(":")[0] in _REDO_KINDS]
    out = []
    for p in faults:
        kind, _, item = p["id"].partition(":")
        if item_edits.is_own(f.pd, p["id"], p.get("file")):    # the user's own file, or the try they chose
            continue
        there = {"keyframe": f"keyframes/{item}.png", "clip": f"videos/{item}.mp4"}.get(kind)
        there = f.pd / there if there and not p.get("file") else None
        if there is not None and there.is_file():              # its cast check failed, and its route made it again then
            continue
        if p.get("file"):                                      # a faulty file: made now, or broken (what the user has is left alone)
            made = Path(p["file"])
            if f.again or "does not open" in p["received"] or made.stat().st_mtime >= d.began - 1:
                out.append(p)
        elif not _CANNOT.search(p["text"]):                    # not made
            out.append(p)
    why = [p["text"].rsplit(": ", 1)[-1] for p in out if not p.get("file")]
    if len(why) > 1 and len(set(why)) == 1:                    # all for the same reason: the step cannot run
        out = [p for p in out if p.get("file")]
    return out


def _set_aside(pd: Path, key: str, p: dict[str, Any], n: int) -> tuple[Path, Path]:
    """The faulty file goes to <project>/tries/step_NN/, so that the item counts as not made."""
    src = Path(p["file"])
    folder = Path(os.fspath(pd)) / "tries" / f"step_{key}"
    folder.mkdir(parents=True, exist_ok=True)
    to = folder / f"{src.stem}.{time.strftime('%Y%m%d-%H%M%S')}.try{n}{src.suffix}"
    os.replace(src, to)
    if _made_from(src).is_file():                              # what it was made from stays with it: the next try writes its own
        shutil.copy2(_made_from(src), _made_from(to))
    return src, to


def _made_from(p: Path) -> Path:
    return p.with_suffix(".render.json")


def _redo_faults(f: _Film, d: _Doing, fn: Callable[[_Film], None]) -> None:
    """The faulty items are made again; of those still faulty after it, the best try is kept, not simply the last."""
    earlier: dict[str, list[dict[str, Any]]] = {}
    _redo(f, d, fn, earlier)
    _keep_best(f, d, earlier)


def _keep_best(f: _Film, d: _Doing, earlier: dict[str, list[dict[str, Any]]]) -> None:
    """Fewer faults seen is better; with as many, the last try stays: it was told what was wrong."""
    for p in d.not_made[d.key]:
        tries = [t for t in earlier.get(p["id"], []) if t["kept"].is_file()]
        if not tries or not p.get("file"):
            continue
        now = int(p.get("wrong") or 99)                        # blank, broken or of another shape: worse than any that could be looked at
        best = min(tries, key=lambda t: t["fault"]["wrong"])
        src = Path(p["file"])
        if best["fault"]["wrong"] >= now or best["src"] != src or not src.is_file():
            continue
        _, kept = _set_aside(f.pd, d.key, p, d.redone[p["id"]]["n"] + 1)
        os.replace(best["kept"], src)                          # its time stays the same: it is known what was seen in it
        if _made_from(best["kept"]).is_file():
            os.replace(_made_from(best["kept"]), _made_from(src))
        else:
            _made_from(src).unlink(missing_ok=True)            # the last try's: not true of this picture
        picture_qa.put_seen(f.pd, src, best["seen"])
        root, tried = Path(os.fspath(f.pd)), d.redone[p["id"]]["tries"]
        tried[:] = [t for t in tried if not t.endswith(best["kept"].name)] + [kept.relative_to(root).as_posix()]
        for x in ("fix", "avoid", "wrong"):
            p.pop(x, None)
        p.update({x: v for x, v in best["fault"].items() if x != "id"})
        _say(f"  ↺ An earlier try has fewer faults and is kept: {p['text']}")


def _redo(f: _Film, d: _Doing, fn: Callable[[_Film], None], earlier: dict[str, list[dict[str, Any]]]) -> None:
    """At most twice: only the faulty items are made again, and looked at again."""
    most = max(0, min(2, int(_setting(f.pd, "make_film.redos", str(f.cfg.get("redos", 2))) or 0)))
    before: dict[str, str] = {}
    for n in range(1, most + 1):
        todo = _to_redo(f, d)
        if not todo:
            return
        got = {p["id"]: str(p.get("received") or "") for p in todo}
        if len(got) > 2 and len(set(got.values())) == 1 and "" not in got.values() and all(before.get(k) == v for k, v in got.items()):
            _say(f"  ⚠ Not made again: all {len(got)} came out the same way as before, so the cause is not in the pictures themselves.")
            return
        before = got
        render_jobs.check_paused()
        key = d.key
        _say(f"  ↻ Redo {n} of {most}: " + "; ".join(p["text"] for p in todo))
        step_reports.update(f.pd, key, doing="redo", redo=n, redos=most)
        for p in todo:
            d.redone.setdefault(p["id"], {"n": 0, "tries": []})["n"] = n
        d.not_made[key] = [p for p in d.not_made[key] if p not in todo]
        if key == "18":                                        # the shots of this run, and those whose picture is set aside
            f._shots = list(dict.fromkeys([*f.shots(), *(p["id"].partition(":")[2] for p in todo)]))
        moved: list[tuple[Path, Path]] = []
        _NOW.redo = n
        try:
            for p in todo:
                if p.get("file") and Path(p["file"]).is_file():
                    if p.get("fix"):                           # the painter is told what was wrong; the second time first of all
                        picture_qa.set_fix(f.pd, Path(p["file"]), p["fix"], str(p.get("avoid") or ""), n > 1)
                    seen = picture_qa.seen_of(f.pd, Path(p["file"]))
                    src, kept = _set_aside(f.pd, key, p, n)
                    if p.get("wrong"):
                        earlier.setdefault(p["id"], []).append({"fault": dict(p), "src": src, "kept": kept, "seen": seen})
                    moved.append((src, kept))
                    d.redone[p["id"]]["tries"].append(kept.relative_to(Path(os.fspath(f.pd))).as_posix())
            try:
                fn(f)
            except StepFailed as e:
                _not_made("stopped", str(e))
        finally:
            _NOW.redo = 0
            picture_qa.clear_fixes(f.pd)
            for src, kept in moved:                            # nothing new was made: the one before is put back
                if not src.is_file():
                    os.replace(kept, src)
                    if _made_from(kept).is_file():
                        os.replace(_made_from(kept), _made_from(src))
                    for r in d.redone.values():
                        r["tries"] = [t for t in r["tries"] if not t.endswith(kept.name)]
        _found(f, d)


def _approved_as_it_is(f: _Film, d: _Doing, k: str) -> list[dict[str, Any]]:
    """What the check finds in a step the user approved: theirs to change, so it is said and the film goes on. What is
    missing, or was made in this run, still needs them."""
    if not _locked(f.slug, step_reports.step_of(k)):
        return []

    def there(p: dict[str, Any]) -> bool:
        """Is it about something that was there before this run?"""
        kind, _, item = p["id"].partition(":")
        file = p.get("file") or {"keyframe": f.pd / "keyframes" / f"{item}.png", "clip": f.pd / "videos" / f"{item}.mp4"}.get(kind)
        if not file:
            return bool(p.get("expected"))
        try:
            return Path(os.fspath(file)).stat().st_mtime < d.began - 1
        except OSError:
            return False
    return [p for p in d.not_made[k] if there(p)]


def _report(f: _Film, d: _Doing, how: str, finished: bool) -> list[str]:
    """Write each step's report; returns the steps completed with an error."""
    bad, d_steps = [], step_reports.load(f.pd)
    d.on(d.key)
    for k in d.keys:
        rec = d_steps.get(k) or {}
        theirs = {p["id"]: p["text"] for p in _approved_as_it_is(f, d, k)}
        for p in d.not_made[k]:
            p.update(d.redone.get(p["id"], {}))
            p.pop("file", None)
        mended = [i for i in d.redone if not any(i == p["id"] for p in d.not_made[k])] if k == d.keys[-1] else []
        ok = step_reports.accepted(f.pd, rec)
        if set(theirs) - set(ok):
            _say(f"  🔒 {title(k)} is approved as it is: {len(theirs)} finding(s) in it are for you to decide, the film goes on.")
        ok = {**ok, **theirs}
        locked = how == "check" and _left_alone(f.slug, k)
        new = [] if locked else [p for p in d.not_made[k] if p["id"] not in ok]
        state = "error" if new else "accepted" if ok and d.not_made[k] else "passed"
        if not finished and not new and any(d.not_made[x] for x in d.keys if x != k):
            state = "stopped"                         # made together with the step that failed
        made = d.products(k)
        step_reports.finish(
            f.pd, k, state, finished=finished, again=False, redo=0, mended=mended, seconds=round(d.seconds[k], 1), not_made=d.not_made[k], warnings=d.warnings[k],
            products=made or (rec.get("products") or []), made_now=len(made), how=how,
            used={"steps": {x: step_reports.version(f.pd, x) for x in step_reports.NEEDS[k]},
                  "settings": step_reports.settings_of(f.pd, k),
                  "models": {"pictures": f.visual, **f.engines}},
            **({"reason": "approved by you", "accepted": ok, "accepted_files": _files_of(f.pd, k, rec, theirs)} if theirs and state == "accepted" else
               {"reason": "approved by you"} if locked else {"reason": "", "accepted": {}, "accepted_files": {}} if state == "passed" else {}))
        n_bad, n_warn = len(new), len(d.warnings[k])
        words = {"passed": "passed", "accepted": "accepted by you", "stopped": "not finished",
                 "error": f"completed with {n_bad} error{'s' if n_bad > 1 else ''}"}[state]
        step_reports.add_log(f.pd, f"{title(k)}: {words}" + (f", {n_warn} warning(s)" if n_warn else "") + f". {len(made)} file(s) made or changed.",
                             k, "problem" if state == "error" else "step", **{"try": d.tries.get(k, 1)})
        if state == "error":
            bad.append(k)
    return bad


def _files_of(pd: Path, key: str, rec: dict[str, Any], theirs: dict[str, str]) -> dict[str, Any]:
    """An item is accepted as it is now: made again, it is looked at again."""
    from . import film_items
    return {**(rec.get("accepted_files") or {}),
            **{i: {"file": rel, "mark": step_reports.mark(pd, rel)} for i, rel in film_items.files_of(pd, key, set(theirs)).items()}}


def make_step(f: _Film, keys: tuple[str, ...], how: str = "run", why: str = "") -> list[str]:
    """Make (how="run") or only check (how="check") a step and write its report. Returns the steps with an error. A check
    that finds something missing goes on to make it, unless the user approved the step."""
    fn = dict(PHASES)[keys]
    steps = step_reports.load(f.pd)
    f.again, f.changed = any((steps.get(k) or {}).get("again") for k in keys), why
    tries = {k: int((steps.get(k) or {}).get("try") or 0) + (how == "run") for k in keys}
    d = _NOW.doing = _Doing(f.pd, keys, tries)
    finished = broke = False
    try:
        for k in keys:
            step_reports.update(f.pd, k, state="running", doing="check" if how == "check" else "make", started=time.time(), changed_by_user=False, **{"try": tries[k]})
            step_reports.add_log(f.pd, f"{title(k)}: {'checked' if how == 'check' else 'made again' if tries[k] > 1 else 'started'}"
                                 + (f" ({why})" if why else ""), k, "step", **{"try": tries[k]})
        if how == "check":
            _say(f"  ↻ {title(keys[0])}: checked again ({why}).")
            finished = all((steps.get(k) or {}).get("finished", True) for k in keys)
        else:
            try:
                fn(f)
                finished = not any(p["id"] == "film" for p in d.not_made.get("23", []))
            except StepFailed as e:
                _not_made("stopped", str(e))
                broke = True
        if not broke:                            # what a step that broke off lacks is said by its error
            _found(f, d)
            if how == "run":
                _redo_faults(f, d, fn)
                finished = not any(p["id"] in ("film", "stopped") for ps in d.not_made.values() for p in ps)
        if how == "check" and any(d.not_made.values()) and not _left_alone(f.slug, keys[0]):
            ok = {k: step_reports.accepted(f.pd, steps.get(k) or {}) for k in keys}
            if any(p["id"] not in ok[k] for k in keys for p in d.not_made[k]):
                return make_step(f, keys, "run", "something is missing")
        bad = _report(f, d, how, finished)
        if how == "check" and "changed from" in why and not bad:
            _say(f"  ⚠ {why}. What was made before is kept: use Redo this step to make it with the new value.")
            step_reports.update(f.pd, keys[-1], warnings=d.warnings[keys[-1]])
        if finished:
            _apply_waiting(f.slug, keys[-1])
        step_reports.restamp(f.pd, keys if how == "run" else ())
        return bad
    except render_jobs.Cancelled:
        for k in keys:
            step_reports.update(f.pd, k, state="stopped", at=time.strftime("%Y-%m-%dT%H:%M:%S"), seconds=round(d.seconds[k], 1),
                                products=d.products(k), not_made=d.not_made[k], warnings=d.warnings[k])
        raise
    except Exception as e:                       # a fault in Studio: the step must not be left "running"
        log.exception("step %s of %s", keys, f.slug)
        for k in keys:
            step_reports.finish(f.pd, k, "error", finished=False, not_made=[{"id": "fault", "text": f"a fault in Studio: {e}"}])
        raise
    finally:
        _NOW.doing = None


@contextlib.contextmanager
def _logged(slug: str) -> Any:
    _NOW.pd = _project(slug)
    try:
        with render_jobs.tee(_keep_line):
            yield
    finally:
        _NOW.pd = None


def run(slug: str, cfg: dict[str, Any], look_recipe: dict[str, Any] | None = None, writer: dict[str, Any] | None = None,
        text_model: str = "") -> dict[str, Any]:
    """Every step from the first that is not passed. Raises StepFailed when a step needs the user."""
    with _logged(slug):
        f = _Film(slug, cfg, look_recipe or {}, writer or {}, text_model)
        if cfg.get("restart"):
            step_reports.reset(f.pd)
            _say("↻ Force restart: every step runs again.")
        go_on = _setting(f.pd, "make_film.after_error", str(cfg.get("afterError") or "pause")) == "go_on"
        first = True
        bad: list[str] = []
        waiting: set[str] = set()
        for keys, _fn in PHASES:
            render_jobs.check_cancelled()
            render_jobs.check_paused()
            needs = sorted({n for k in keys for n in step_reports.NEEDS[k] if n in waiting}, key=step_reports.KEYS.index)
            if needs:
                _say(f"⏭ {title(keys[-1])}: waits for {title(needs[0])}.")
                waiting.update(keys)
                continue
            do, why = _plan(f, keys)
            if do == "skip":
                _apply_waiting(slug, keys[-1])
                continue
            if first:
                first = False
                _say(f"↻ Starting at {title(keys[0])}" + (f": {why}." if why else "."))
            failed = make_step(f, keys, do, why)
            if failed:
                bad += failed
                waiting.update(keys)
                if not go_on:
                    break
        if first:
            _say("↻ Every step is done and nothing changed since: nothing to make again (choose Force restart to make the film again).")
        if bad:
            steps = step_reports.load(f.pd)
            faults = [p for k in bad for p in steps[k].get("not_made") or [] if p["id"] not in step_reports.accepted(f.pd, steps[k])]
            raise StepFailed(f"{', '.join(title(k) for k in bad)}: completed with {len(faults)} error(s): {faults[0]['text']}"
                             + (" (all are listed above)" if len(faults) > 1 else "")
                             + ". Fix it, make the step again or accept it as it is, then press Continue.")
        _stage(100, "🎉 Full Film Complete! Opening Cinema Premiere (Step 23)…")
        return {"status": "ok", "project": slug}


def _setting(pd: Path, key: str, default: str) -> str:
    """A setting of the film, or `default` when the film has no settings yet."""
    try:
        return str(film_settings.value(pd, key) if film_settings.set_by(pd, key) != "default" else default)
    except (OSError, ValueError, KeyError):
        return default


def run_step(slug: str, key: str, cfg: dict[str, Any], *args: Any) -> dict[str, Any]:
    """Redo this step: the same function as in Make Full Film, for one step. What exists is kept, what is missing is made."""
    keys = next(ks for ks, _fn in PHASES if key in ks)
    with _logged(slug):
        f = _Film(slug, cfg, *args)
        step_reports.reset(f.pd, keys)
        for k in keys:
            if k not in step_reports.load(f.pd):
                step_reports.update(f.pd, k, state="check", again=True)
        bad = make_step(f, keys, "run", "you asked for it")
        if bad:
            raise StepFailed(f"{', '.join(title(k) for k in bad)}: completed with errors, listed above.")
        _stage(100, f"✓ {title(keys[-1])}: done.")
        return {"status": "ok", "project": slug, "step": key}


def check_step(slug: str, step: int, cfg: dict[str, Any], keys: tuple[str, ...] = (), look: Any = False) -> dict[str, Any]:
    """Only look at a step (Approve & Next, Check), or at these parts of it: its report, with nothing made. look: True
    also looks at the pictures nobody looked at yet, which takes some seconds each (the page would wait for it); a file: at this one."""
    with _logged(slug):
        f = _Film(slug, cfg)
        f.looking = look
        out: list[str] = []
        for k in keys or step_reports.keys_of(step):
            old = step_reports.load(f.pd).get(k) or {}
            d = _NOW.doing = _Doing(f.pd, (k,), {k: int(old.get("try") or 0)})
            try:
                _found(f, d)
                out += _report(f, d, "check", finished=bool(old.get("finished", True)))
            finally:
                _NOW.doing = None
        return {"errors": out}


def _run_safely(slug: str, *args: Any, one: str = "") -> dict[str, Any]:
    """run(), or run_step() for the step `one`, with its end said in the log before the job ends."""
    import step_lock

    def end(text: str, stage: str) -> None:
        with _logged(slug):
            _say(text)
        render_jobs.set_stage(-1, stage)

    try:
        with step_lock.automatic():                 # nobody is at the page: a step the user approved is left as it is
            return run_step(slug, one, *args) if one else run(slug, *args)
    except StepFailed as e:
        end(f"❌ Paused, a step needs you: {e}", "⏸ Paused: a step needs you")
        raise
    except render_jobs.Paused:
        end("⏸ Paused. Change anything you like, then press Continue.", "⏸ Paused")
        raise
    except render_jobs.Cancelled:
        end("✓ Stopped cleanly. Everything made so far is kept: change anything you like, then press Continue.",
            "⏹ Stopped: what was made is kept")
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
             "kfLimit": int, "rating": str, "afterError": str, "redos": int}


# the window's fields that are settings of the film
_FILM_KEYS = {"look": "style.look", "lengthMin": "film.length_minutes", "voiceEngine": "make_film.voice_model",
              "visualEngine": "make_film.picture_model", "dialect": "voices.dialect", "scoreMood": "make_film.music",
              "kfLimit": "make_film.keyframes", "afterError": "make_film.after_error", "redos": "make_film.redos"}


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
    for name, key in _FILM_KEYS.items():
        e = film.get(key)
        if isinstance(e, dict) and e.get("set_by") != "default":
            out.update(clean_settings({name: e.get("value")}))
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
    return start_job(slug, lambda: _run_safely(slug, *args))


def current_job(slug: str) -> dict[str, Any] | None:
    """The run (or the one step) being made for this project now."""
    with _LOCK:
        rec = render_jobs.get_render_job(_RUNNING.get(slug, ""))
    return rec if rec and rec["status"] in ("queued", "running") else None


def start_job(slug: str, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """One run per project: a second one is answered with the first."""
    with _LOCK:
        rec = render_jobs.get_render_job(_RUNNING.get(slug, ""))
        if rec and rec["status"] in ("queued", "running"):
            return _descriptor(rec, already_running=True)

        def job() -> dict[str, Any]:
            try:
                return work()
            finally:
                with _LOCK:
                    if _RUNNING.get(slug) == desc["job_id"]:
                        _RUNNING.pop(slug, None)

        desc = render_jobs.submit_render_job(f"autopilot:{slug}", job)
        _RUNNING[slug] = desc["job_id"]
    return desc
