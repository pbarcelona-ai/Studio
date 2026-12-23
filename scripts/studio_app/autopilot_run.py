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

cfg: {look, lengthMin, voiceEngine, visualEngine, dialect, scoreMood, kfLimit} from the Make Full Film window. The project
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

from . import clip_batch, render_jobs
from .api import Request, dispatch, route
from .common import PlanError

log = logging.getLogger(__name__)

_LOCK = threading.Lock()
_RUNNING: dict[str, str] = {}          # project -> the job id of its run
MAX_SETS = 6                           # Step 13 plates made by one run (as before)


class StepFailed(RuntimeError):
    """A route answered with an error; the run stops here (the page showed "Autopilot paused on error")."""


# ---------------------------------------------------------------- the job's own record: stage and log
def _say(text: str) -> None:
    render_jobs.log_line(text)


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
               "story_standards.py")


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


def _pending(it: dict[str, Any]) -> bool:
    """A finding the audit did not fix that has a fix to choose: a decision, or a finding with options."""
    return not it.get("fixed") and bool(it.get("ambiguous") or it.get("needs_user_decision") or it.get("options"))


def _apply_recommended(slug: str, step: int, rep: dict[str, Any]) -> tuple[int, int]:
    """Each pending finding resolved with its recommended fix, through the route ⚖️ Resolve Decisions uses. A finding
    whose fix cannot be applied is noted. Returns (applied, failed)."""
    applied = failed = 0
    for it in [i for i in rep.get("issues") or [] if isinstance(i, dict) and _pending(i)]:
        opts = [o for o in it.get("options") or [] if isinstance(o, dict)]
        best = opts[0] if opts else {}
        text = str(best.get("replacement_text") or "").strip()
        body = {"project": slug, "step": step, "target": it.get("target") or "", "scene_id": it.get("scene_id") or "",
                "line_index": it["line_index"] if isinstance(it.get("line_index"), int) else -1,
                "field": it.get("field") or it.get("element_type") or "", "issue": it.get("issue") or "",
                "replacement_text": text, "option_label": str(best.get("label") or "Kept as written (no fix offered)"),
                "keep_original": not text, "record_sync": True}
        try:
            _call("POST", "/api/v2_early_audit_resolve", body)
            applied += 1
        except StepFailed as e:
            failed += 1
            _say(f"    ⚠ Step {step:02d}: fix for \"{str(it.get('issue') or '')[:80]}\" not applied: {e}")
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


def _plate_audit(slug: str) -> dict[str, Any] | None:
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
    rep: dict[str, Any] | None = None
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
    return rep


# ---------------------------------------------------------------- the steps
def run(slug: str, cfg: dict[str, Any], look_recipe: dict[str, Any] | None = None, writer: dict[str, Any] | None = None,
        text_model: str = "") -> dict[str, Any]:
    q = f"project={slug}"
    look = str(cfg.get("look") or "")
    visual = str(cfg.get("visualEngine") or "local")
    kf_limit = int(cfg.get("kfLimit") or 12)
    dialect, voice, mood = str(cfg.get("dialect") or ""), str(cfg.get("voiceEngine") or ""), str(cfg.get("scoreMood") or "none")
    try:
        import json as _json
        _sm_f = _project(slug) / "step_models.json"
        if _sm_f.is_file():
            _sm = _json.loads(_sm_f.read_text(encoding="utf-8")) or {}
            if not voice and isinstance(_sm.get("16"), dict) and _sm["16"].get("engine"):
                voice = str(_sm["16"]["engine"])
            if visual in ("", "auto") and isinstance(_sm.get("18"), dict) and _sm["18"].get("engine"):
                visual = str(_sm["18"]["engine"])
            if not text_model and isinstance(_sm.get("19"), dict) and _sm["19"].get("engine"):
                text_model = str(_sm["19"]["engine"])
    except Exception:
        pass
    try:
        import production as _prod
        film_aspect = str(_prod.load(_project(slug)).get("aspect") or "16:9")
    except Exception:
        film_aspect = "16:9"
    w = {k: v for k, v in (writer or {}).items() if k in ("engine", "claude_model") and v}
    w = w if w.get("engine") else {}

    # 1. Step 04: the book read and split
    _stage(8, "Step 04: Reading book & splitting chapters…")
    chapters: list[dict[str, Any]] = []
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

    minutes = float(cfg.get("lengthMin") or 0)
    if minutes <= 0:
        words = sum(float(c.get("words") or 0) for c in chapters if isinstance(c, dict))
        if words > 0:
            minutes = min(180.0, _round_half(_round_half(words / 145) * 0.7))
            _say(f"  ✓ Auto length matched book ({int(words):,} words → ~{minutes:g} min).")

    # 2. Step 02: style and length
    length = f"{minutes:g} min" if minutes > 0 else "auto"
    _stage(16, f"Step 02: Locking visual style ({look}) & target length ({length})…")
    recipe = look_recipe or {}
    _call("POST", "/api/global_params", {"project": slug, "look": look,
                                         **{k: recipe[k] for k in ("positives", "negatives", "motion_cadence") if recipe.get(k)},
                                         **({"target_minutes": minutes} if minutes > 0 else {})})
    _audit(slug, 2)

    # 3. Steps 05-08
    _stage(26, "Steps 05–08: Checking coverage, beats & screenplay…")
    sp = _quiet("GET", f"/api/screenplay?{q}")
    if not sp or not (sp.get("scenes") or []):
        _say(f"  Writing coverage, beats & screenplay (target: {length})…")
        _call("POST", "/api/read_it_in", {"project": slug, **w, **({"minutes": minutes} if minutes > 0 else {})})
        _wait_for_studio_job()
    else:
        _say(f"  ✓ Screenplay ready ({len(sp['scenes'])} scenes).")
    _audit(slug, 5, 6, 7, 8)

    # 4. Step 09: continuity book
    _stage(38, "Step 09: Building & approving continuity book…")
    cb = _quiet("GET", f"/api/continuity_book?{q}")
    if not cb or not (cb.get("book") or {}).get("characters"):
        _call("POST", "/api/continuity_bootstrap", {"project": slug})
    _audit(slug, 9)
    _approve_continuity(slug)

    # Step 10: the props and dynamic backdrops the script names, each with its picture (it was only audited, so a new
    # film had none: the keyframes had no locked prop or sky to follow)
    _stage(40, "Step 10: Pulling props & dynamic backdrops from the script…")
    _props_and_backdrops(slug, q, visual)

    _stage(42, "Step 11: Syncing cast dossiers…")
    _quiet("GET", f"/api/characters?{q}")
    _audit(slug, 11, 12)

    # Step 12: every outfit of every character: its eight views (the front first: the others are turned from it), then its
    # 3-Panel Pro Sheet (close-up | front | back). Pictures that exist are kept. One that fails is noted and the run goes on.
    _stage(44, "Step 12: Generating character turnarounds & 3-Panel Pro Sheets…")
    try:
        turn = _call("GET", f"/api/v2_turnarounds?{q}") or {}
        for tc in turn.get("characters") or []:
            if tc.get("name"):
                _turnarounds_of(slug, tc, look, visual)
    except StepFailed as e:
        _say(f"  ⚠ Step 12 turnaround step note: {e}")

    # Step 13: a plate for each place (at most MAX_SETS a run)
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

    # 5. Step 14: shot list
    _stage(48, "Step 14: Checking & approving shot list…")
    # Steps 10-13 change the book (audit fixes, cast dossiers, outfits, sets) and a change takes the Step 09 approval
    # away; the shot list is written from the book as it is now, so the run approves it again first
    _approve_continuity(slug, again=True)
    sl = _quiet("GET", f"/api/shot_list?{q}")
    sl_stale = False
    try:
        import shot_list as _sl_mod
        sl_stale, stale_why = _sl_mod.is_stale_against_screenplay(_project(slug))
        if sl_stale:
            _say(f"  ↻ Shot list is stale ({stale_why}) — regenerating from current screenplay…")
    except Exception:
        sl_stale = False
    if sl_stale or not sl or not ((sl.get("list") or {}).get("scenes") or []):
        cur = _quiet("GET", "/api/log?since=0") or {}
        if cur.get("running") or (cur.get("queued") or 0) > 0:
            _say("  Waiting for active background job to finish before starting shot list…")
            _wait_for_studio_job()
        _say("  Generating shot list…")
        _call("POST", "/api/shot_list", {"project": slug, "queue": True, **w})
        _wait_for_studio_job()
    _audit(slug, 14, 3)
    _quiet("POST", "/api/shot_list_approve", {"project": slug})
    _say("  ✓ Shot list ready & approved.")

    # 6. Steps 15-16: voices and the spoken lines (only the scenes of the shots this run draws)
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
    try:
        from . import routes_post as _rp
        adj = _rp._sync_shot_durations_to_dialogue(_project(slug))
        if adj:
            _say(f"  ⏱ Audio-first clock adjusted {adj} shot duration(s) to fit spoken dialogue.")
            _quiet("POST", "/api/shot_list_approve", {"project": slug})
    except Exception as e:
        log.debug("audio-first shot duration sync skipped: %s", e)
    _audit(slug, 15, 16)

    # 7. Step 17: synchronized scene foley (background music disabled unless explicitly requested)
    _stage(70, "Step 17: Generating synchronized per-scene Foley SFX…")
    _call("POST", "/api/v2_sound_design_render", {"project": slug, "kind": "scene_sfx_all"})
    if mood and mood.lower() not in ("none", "off", "silent"):
        _call("POST", "/api/v2_sound_design_render", {"project": slug, "kind": "score", "mood": mood, "disallow_preview_synth": True})
    else:
        _call("POST", "/api/v2_sound_design_render", {"project": slug, "kind": "score", "mood": "none"})
    _say("  ✓ Per-scene Foley SFX rendered (background score off).")
    _audit(slug, 17)

    # 8. Step 18: keyframes (skipping drawn, locked and From text shots)
    _stage(80, f"Step 18: Rendering storyboard keyframes (up to {'all' if kf_limit == 9999 else kf_limit} shots)…")
    _keyframe_audits(slug)                       # before the keyframes are asked for: their prompts carry the fixes
    kf = _call("GET", f"/api/v2_keyframes?{q}") or {}
    shots = [sh for sc in kf.get("scenes") or [] for sh in sc.get("shots") or []]
    todo_kf = [s for s in shots if not s.get("has_image") and not s.get("locked") and s.get("clip_source") != "text"][:kf_limit]
    kf_failed = 0
    for i, sh in enumerate(todo_kf, start=1):
        _say(f"  Rendering keyframe {sh.get('id')} ({i}/{len(todo_kf)}) via {visual}…")
        render_jobs.set_stage(80 + round(5 * (i - 1) / max(1, len(todo_kf))), f"Step 18: keyframe {i} of {len(todo_kf)} ({sh.get('id')})")
        try:
            _call("POST", "/api/v2_keyframe_render", {"project": slug, "id": sh.get("id"), "prompt": sh.get("prompt"), "aspect_ratio": film_aspect,
                                                       "engine": visual, "fix_findings": True})
        except StepFailed as e:
            kf_failed += 1
            _say(f"  ⚠ Keyframe {sh.get('id')} failed ({e}) — continuing queue.")
    _say("  ✓ Keyframes ready" + (f" ({kf_failed} failed — re-run to resume)." if kf_failed else "."))
    pa = _plate_audit(slug)
    if isinstance(pa, dict) and pa.get("passed") is False and pa.get("needs_attention_shots") and cfg.get("stopOnFailedQc", True):
        bad = ", ".join(str(x) for x in pa["needs_attention_shots"][:8])
        raise StepFailed(f"Step 18 keyframe QC failed on {len(pa['needs_attention_shots'])} shot(s) ({bad}) — fix keyframes before video.")

    # 8b. Step 19: the clips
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

    # 8c. Step 20: lip-sync, not fatal
    _stage(88, "Step 20: Lip-syncing speaking shots (engine chosen by style)…")
    try:
        ls = _call("POST", "/api/v2_lipsync_run", {"project": slug, "mode": "auto"}) or {}
        for f in ls.get("failed") or []:
            _say(f"  ⚠ {f.get('shot_id')} was not lip-synced: {f.get('error')}")
        for f in ls.get("prompt_driven") or []:
            _say(f"  ↳ {f.get('shot_id')}: mouth driven by the motion prompt ({f.get('reason')})")
        skipped = len(ls.get("skipped") or [])
        _say(f"  ✓ Lip-sync: {len(ls.get('synced') or [])} shot(s) synced" + (f", {skipped} skipped (wide or unsuited shots)." if skipped else "."))
    except StepFailed as e:
        _say(f"  ⚠ Lip-sync skipped: {e}")
    # Step 21: rebuild EDL timeline from current shotlist, dialogue, and foley
    _quiet("POST", "/api/edl_edit", {"project": slug, "op": "reassemble"})
    _audit(slug, 20, 21)

    # 9. Step 22: the mix
    _stage(90, "Step 22: Mixing Dialogue & Foley stems…")
    use_score = bool(mood and mood.lower() not in ("none", "off", "silent"))
    _call("POST", "/api/v2_audio_mix_render", {"project": slug, "dialogue_db": 0, "foley_db": -3, "score_db": -6 if use_score else -96, "ducking": True})
    _say("  ✓ Master audio mixed.")
    _audit(slug, 22)

    # 10. Step 23: the film
    _stage(96, "Step 23: Assembling 16:9 Master Cinema MP4…")
    _call("POST", "/api/v2_export_make", {"project": slug, "target": "master_mp4"})
    _audit(slug, 23)
    _stage(100, "🎉 Full Film Complete! Opening Cinema Premiere (Step 23)…")
    return {"status": "ok", "project": slug, "keyframes_failed": kf_failed, "clips_failed": nf}


def _run_safely(slug: str, *args: Any) -> dict[str, Any]:
    """run(), with a route's error logged as the page did ("Autopilot paused on error") before the job ends as an error."""
    try:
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
             "kfLimit": int}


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
        return {}
    return clean_settings(doc) if isinstance(doc, dict) else {}


def save_settings(slug: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Keep the window's choices in the project (merged with what it kept: a partial save changes only its fields)."""
    import json
    path = _settings_path(slug)
    keep = {**load_settings(slug), **clean_settings(cfg)}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(keep, indent=2), encoding="utf-8")
    tmp.replace(path)
    return keep


@route("GET", "/api/v2_autopilot_settings")
def _settings_get(r: Request) -> dict[str, Any]:
    slug = r.q("project", "").strip()
    return {"project": slug, "settings": load_settings(slug) if slug else {}}


@route("POST", "/api/v2_autopilot_settings")
def _settings_post(r: Request) -> dict[str, Any]:
    slug = str(r.body.get("project") or "").strip()
    cfg = r.body.get("cfg")
    if not slug or not isinstance(cfg, dict):
        raise PlanError("project and cfg are required")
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
