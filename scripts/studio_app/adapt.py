"""The Adapt card: the film plan (logline, acts, scenes), the screenplay with its approval, and the budget preview."""
import shutil
from pathlib import Path

import adaptation as ad
import budget
import cast_lock
import feedback
import grade
import screenplay as sp
from bookkit import SLUG_RE, read_json
from layout import project_dir as pdir     # a name -> its folder (books/, characters/ or prompts/); see layout.py

from .common import PlanError
from .config import LEGACY, MODEL_RE
from .steps import ENGINES, requested_engine


def _book(slug) -> Path:
    slug = str(slug or "")
    if not SLUG_RE.match(slug) or slug in LEGACY or not pdir(slug).is_dir():
        raise PlanError("pick a book that has been started")
    return pdir(slug)


def summary(d: Path) -> dict:
    """A few facts for the project list and the step defaults: {exists, scenes, clips, minutes, stale, approved}."""
    plan = ad.load(d)
    if not plan:
        return {"exists": False}
    st = sp.status(d, plan)
    return {"exists": True, "chapters": len(ad.chapter_clips(plan)), "scenes": len(plan["scenes"]), "clips": ad.total_clips(plan), "minutes": ad.plan_runtime(plan)["minutes"],
            "stale": bool(plan.get("stale")), "approved": st["approved"], "written": st["written"], "total": st["total"],
            "pilot": (plan.get("pilot") or {}).get("kind", "none")}


def adaptation_data(slug) -> dict:
    d = _book(slug)
    plan = ad.load(d)
    if not plan:
        return {"exists": False, "chapters": len((read_json(d / "chapters.json", {}) or {}).get("chapters", []))}
    return {"exists": True, "plan": plan, "runtime": ad.plan_runtime(plan), "active_clips": ad.total_clips(plan),
            "screenplay": sp.status(d, plan), "chapter_clips": {str(k): v for k, v in ad.chapter_clips(plan).items()}}


def _remove_scene_files(d: Path, ids) -> None:
    for sid in ids:
        sp.scene_file(d, sid).unlink(missing_ok=True)


def adaptation_edit(b: dict) -> dict:
    """POST body: {project, action: set_clips|drop|merge|move|rename|set_pilot|discard, ...} (see adaptation.edit)."""
    d = _book(b.get("project"))
    if b.get("action") == "discard":
        shutil.rmtree(ad.adapt_dir(d), ignore_errors=True)
        sp.discard(d)
        return {"exists": False}
    plan = ad.load(d)
    if not plan:
        raise PlanError("this book has no film plan yet: run Adapt first")
    before = [s["id"] for s in plan["scenes"]]
    before_map = {str(s["id"]): dict(s) for s in plan["scenes"]}
    action = b.get("action")
    merged = None
    if action == "save_all":
        incoming = b.get("scenes")
        if not isinstance(incoming, list):
            raise PlanError("scenes list is required for save_all")
        clip_sec = float(plan.get("clip_seconds") or 4.0)
        by_id = {str(s.get("id") or ""): s for s in plan.get("scenes") or [] if isinstance(s, dict)}
        saved_count = 0
        for row in incoming:
            if not isinstance(row, dict):
                continue
            sid = str(row.get("id") or "").strip()
            sc = by_id.get(sid)
            if sc is None:
                continue
            if "title" in row:
                sc["title"] = str(row.get("title") or "").strip()[:100]
            if "summary" in row:
                sc["summary"] = str(row.get("summary") or "").strip()[:1200]
            for fld in ("scene_type", "purpose", "sequence", "goal", "conflict", "turning_point", "outcome"):
                if fld in row:
                    sc[fld] = str(row.get(fld) or "").strip()[:400]
            if "story_beats" in row and isinstance(row.get("story_beats"), list):
                sc["story_beats"] = [str(x or "").strip()[:200] for x in row["story_beats"] if str(x or "").strip()]
            if "location" in row:
                sc["location"] = str(row.get("location") or "").strip()
            if "time_of_day" in row:
                sc["time_of_day"] = str(row.get("time_of_day") or "").strip()[:60]
            if "clips" in row:
                try:
                    cval = max(1, min(500, int(row.get("clips") or 1)))
                except (TypeError, ValueError):
                    cval = int(sc.get("clips") or 1)
                sc["clips"] = cval
                sc["seconds"] = round(cval * clip_sec, 1)
            saved_count += 1
        ad.save(d, plan)
    else:
        if action == "merge":
            merged = str(b.get("id", ""))
        try:
            ad.edit(plan, str(action), b)
        except (ad.AdaptationError, ValueError, TypeError) as e:
            raise PlanError(str(e)) from e
        ad.save(d, plan)
        saved_count = 0
    _remove_scene_files(d, set(before) - {s["id"] for s in plan["scenes"]})      # scenes that are gone
    if merged:
        _remove_scene_files(d, [merged])                                         # the joined scene is a new scene: its screenplay is written again

    import continuity_sync
    sync_report: dict = {"updated_steps": [], "changes": [], "preserved": []}
    slug = str(b.get("project") or d.name)
    for sc in plan.get("scenes") or []:
        sid = str(sc.get("id") or "")
        old_sc = before_map.get(sid)
        if old_sc and old_sc != sc:
            r = continuity_sync.sync_scene_edit(d, slug, scene_id=sid, old_scene=old_sc, new_scene=sc, source_step="structure")
            for k in ("updated_steps", "changes", "preserved"):
                for item in r.get(k) or []:
                    if item not in sync_report[k]:
                        sync_report[k].append(item)
    res = adaptation_data(b.get("project"))
    res["sync_report"] = sync_report
    if action == "save_all":
        res["saved_count"] = saved_count
    return res


def screenplay_data(slug, sid: str = "") -> dict:
    d = _book(slug)
    plan = ad.load(d)
    if not plan:
        raise PlanError("this book has no film plan yet")
    scenes = []
    for s in ad.active_scenes(plan):
        if sid and s["id"] != sid:
            continue
        sc = sp.load_scene(d, s["id"])
        scenes.append({"id": s["id"], "title": s["title"], "seconds": s["seconds"], "summary": s["summary"], "act": s["act"], "screenplay": sc,
                       "dialogue_words": sp.dialogue_words(sc) if sc else 0})
    return {"scenes": scenes, "status": sp.status(d, plan), "text": sp.to_text(d, plan, [sid] if sid else None), "flags": feedback.open_flags(d)}


def _mirror_readin_screenplay(d: Path, plan: dict, saved_scenes: dict[str, tuple[str, list]]) -> None:
    """Keep readin/screenplay.json synced with Step 08 edits and clear stale pre-edit block.wardrobe."""
    import json as _json

    readin_sp_path = d / "readin" / "screenplay.json"
    if not saved_scenes or not readin_sp_path.is_file():
        return
    try:
        rd_sp = _json.loads(readin_sp_path.read_text(encoding="utf-8"))
        if isinstance(rd_sp, dict) and isinstance(rd_sp.get("scenes"), list):
            for idx0, s_plan in enumerate(ad.active_scenes(plan)):
                sid = str(s_plan.get("id") or "")
                if sid in saved_scenes and idx0 < len(rd_sp["scenes"]) and isinstance(rd_sp["scenes"][idx0], dict):
                    heading, elements = saved_scenes[sid]
                    if heading:
                        rd_sp["scenes"][idx0]["heading"] = heading
                    rd_sp["scenes"][idx0]["elements"] = elements
                    blk = rd_sp["scenes"][idx0].get("block")
                    if isinstance(blk, dict):
                        blk.pop("wardrobe", None)
            tmp_rd = readin_sp_path.with_suffix(".json.tmp")
            tmp_rd.write_text(_json.dumps(rd_sp, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp_rd.replace(readin_sp_path)
    except (OSError, ValueError):
        pass


def screenplay_edit(b: dict) -> dict:
    """POST body: {project, action: save_scene {scene, heading, elements} | approve | unapprove | rewrite_scene {scene, instructions}}"""
    d = _book(b.get("project"))
    plan = ad.load(d)
    if not plan:
        raise PlanError("this book has no film plan yet")
    action = b.get("action")
    sync_report: dict = {"updated_steps": [], "changes": [], "preserved": []}
    slug = str(b.get("project") or d.name)
    try:
        if action == "save_scene":
            sid = str(b.get("scene", ""))
            if sid not in {s["id"] for s in ad.active_scenes(plan)}:
                raise PlanError("that scene is not in the plan")
            heading = str(b.get("heading") or "")
            raw_els_single = b.get("elements")
            elements: list = raw_els_single if isinstance(raw_els_single, list) else []
            sp.save_scene(d, sid, {"heading": b.get("heading"), "elements": b.get("elements")}, edited=True)
            feedback.resolve(d, sid)                         # the scene was updated after a storyboard change: its red outline goes
            import continuity_sync
            sync_report = continuity_sync.sync_scene_edit(
                d, slug, scene_id=sid,
                heading=heading,
                elements=elements,
                source_step="screenplay",
            )
            _mirror_readin_screenplay(d, plan, {sid: (heading, elements)})
            ad.sync_beats_from_screenplay(d)
        elif action == "save_all_scenes":
            incoming = b.get("scenes")
            if not isinstance(incoming, list) or not incoming:
                raise PlanError("scenes list is required for save_all_scenes")
            valid_ids = {s["id"] for s in ad.active_scenes(plan)}
            import continuity_sync

            saved_count = 0
            saved_map: dict[str, tuple[str, list]] = {}
            for row in incoming:
                if not isinstance(row, dict):
                    continue
                sid = str(row.get("scene") or row.get("id") or "").strip()
                if not sid or sid not in valid_ids:
                    continue
                heading = str(row.get("heading") or "")
                raw_els = row.get("elements")
                elements_row: list = raw_els if isinstance(raw_els, list) else []
                sp.save_scene(d, sid, {"heading": heading, "elements": elements_row}, edited=True)
                feedback.resolve(d, sid)
                saved_map[sid] = (heading, elements_row)
                saved_count += 1
                r = continuity_sync.sync_scene_edit(
                    d, slug, scene_id=sid,
                    heading=heading,
                    elements=elements_row,
                    source_step="screenplay",
                )
                for k in ("updated_steps", "changes", "preserved"):
                    for item in r.get(k) or []:
                        if item not in sync_report[k]:
                            sync_report[k].append(item)
            _mirror_readin_screenplay(d, plan, saved_map)
            if saved_count:
                ad.sync_beats_from_screenplay(d)
        elif action == "approve":
            flagged = feedback.open_flags(d)
            if flagged:
                raise PlanError(f"The storyboard changed {sum(len(v) for v in flagged.values())} shot(s) in scene(s) {', '.join(sorted(flagged))}: "
                                "update those scenes (red outline) or press Keep it, then approve.")
            sp.approve(d, plan)
            import step_lock
            step_lock.lock(d, 8)
        elif action == "unapprove":
            import step_lock
            step_lock.unlock(d, 8)
            sp.clear_approval(d)
        elif action == "rewrite_scene":
            sid = str(b.get("scene", ""))
            instructions = str(b.get("instructions", "")).strip()
            if not sid or sid not in {s["id"] for s in ad.active_scenes(plan)}:
                raise PlanError("that scene is not in the plan")
            if not instructions:
                raise PlanError("instructions required for rewrite")
            # Rewrite the scene with the writer chosen in "Choose the AI to Write Prompts" (Claude when none is sent)
            engine = requested_engine(b)
            if engine not in ENGINES:
                raise PlanError("engine must be one of " + ", ".join(ENGINES))
            model = str(b.get("claude_model") or "").strip()
            if model and not MODEL_RE.match(model):
                raise PlanError("model name may only use letters, digits and . _ : / [ ] -")
            _rewrite_scene_with_ai(d, plan, sid, instructions, engine=engine, model=model or None)
            feedback.resolve(d, sid)                         # the scene was updated: its red outline goes
            saved_sc = sp.load_scene(d, sid) or {}
            import continuity_sync
            sync_report = continuity_sync.sync_scene_edit(
                d, slug, scene_id=sid,
                heading=str(saved_sc.get("heading") or ""),
                elements=saved_sc.get("elements") if isinstance(saved_sc.get("elements"), list) else [],
                source_step="screenplay",
            )
        else:
            raise PlanError("unknown screenplay action")
    except sp.ScreenplayError as e:
        raise PlanError(str(e)) from e
    res = screenplay_data(b.get("project"))
    res["sync_report"] = sync_report
    if action == "save_all_scenes":
        res["saved_count"] = saved_count
    return res


def _rewrite_scene_with_ai(pdir, plan, sid, instructions, engine="local", model=None):
    """Rewrite a single scene using AI with additional instructions (engine and model as llm_json takes them)."""
    import crew
    from bookkit import continuity_file, llm_json, read_json
    import screenplay as sp
    import adaptation as ad

    # Get the scene from the plan
    scenes = ad.active_scenes(plan)
    s = next((sc for sc in scenes if sc["id"] == sid), None)
    if not s:
        raise PlanError("scene not found in plan")

    # Load existing screenplay
    existing = sp.load_scene(pdir, sid)
    current_text = ""
    if existing and existing.get("elements"):
        current_text = sp.to_text(pdir, plan, [sid])

    # Load continuity for character names
    continuity = read_json(continuity_file(pdir), {})
    names = [c["name"] for c in continuity.get("characters", [])]

    # Build the AI prompt
    LOGLINE = plan["logline"]
    SYSTEM = crew.system("screenwriter", pdir, "screenplay", "Adapt the book into a screenplay, one scene at a time.")

    prompt = f"""Film: {LOGLINE}
Act: {s['act']}. Scene {sid} "{s['title']}" (about {s['seconds']:g} seconds on screen).
What happens: {s['summary']}
Place: {s.get('location') or 'unknown'}. Time: {s.get('time_of_day') or 'unknown'}. People: {', '.join(s.get('characters', [])) or 'unknown'}.
{('Recurring characters: ' + ', '.join(names)) if names else ''}

CURRENT SCREENPLAY:
{current_text if current_text else "(no screenplay yet)"}

ADDITIONAL INSTRUCTIONS FROM USER:
{instructions}

Rewrite the scene as a screenplay incorporating the additional instructions. Return ONE JSON object: {{"heading": "INT. PLACE - TIME", "elements": [
 {{"type": "action", "text": "what we SEE and HEAR, present tense, concrete and filmable"}},
 {{"type": "dialogue", "character": "NAME", "note": "optional: how it is said", "text": "the spoken line"}},
 {{"type": "transition", "text": "CUT TO:"}} ]}}
Rules: show, do not tell (thoughts become behaviour); keep to the book's events and, where you can, its own words for dialogue; all dialogue together at most about {max(10, round(s['seconds'] * 2.5 * 0.8))} words so the scene fits {s['seconds']:g} seconds; 2 to 12 elements; nothing out of place for the book's era and world; no camera angles;
a character that becomes another kind of thing for a while (a toy that comes alive as a real person, a spell, a dream version) is a character of its own from the change on, with its own name (the toy "MAX", the man "HUMAN MAX"): show the change, introduce the new one in CAPS with what it looks like, and use its name in the action and the cues until it changes back."""

    d = llm_json(prompt, SYSTEM, model=model, engine=engine, validate=sp.check_scene)
    sp.save_scene(pdir, sid, d, edited=True)


def budget_data(b: dict) -> dict:
    """POST body: {project, model, service, gpu, minutes?}"""
    d = _book(b.get("project"))
    try:
        est = budget.estimate(d, str(b.get("model") or "ltx_video_fast_i2v"), str(b.get("service") or "kaggle"), str(b.get("gpu") or "NvidiaTeslaT4"),
                              float(b["minutes"]) if b.get("minutes") else None)
    except (ad.AdaptationError, ValueError, TypeError) as e:
        raise PlanError(str(e)) from e
    return {**est, "text": budget.describe(est)}


# ------------------------------------------------------------------------------------------ locked cast, costume and location per scene
def _reference_options(
    series: str,
    name: str,
    *,
    project_dir: Path | None = None,
    known_names: list[str] | None = None,
    overrides: dict[str, str] | None = None,
) -> list[str]:
    import character_identity
    import character_tokens as ct

    out: list[str] = []
    seen: set[str] = set()
    if project_dir is not None:
        t_dir = project_dir / "assets" / "turnarounds"
        repo_root = project_dir.parent.parent.parent
        for p, _src in character_identity.find_canonical_character_refs(
            t_dir, name, known_names=known_names, overrides=overrides, limit=12,
        ):
            try:
                rel = p.relative_to(repo_root).as_posix()
            except ValueError:
                continue
            if rel not in seen:
                seen.add(rel)
                out.append(rel)
    try:
        for item in ct.reference_pictures(series, name):
            if item.get("exists") and item.get("path") and item["path"] not in seen:
                seen.add(item["path"])
                out.append(item["path"])
    except (OSError, ValueError, KeyError):
        pass
    return out


def cast_lock_data(slug) -> dict:
    """Per scene of the plan: the characters (with the description now used for them, the locked one if any, and the pictures to choose from) and the place."""
    from bookkit import character_token, continuity_file
    import character_identity
    from .config import get_character_series
    d = _book(slug)
    plan = ad.load(d)
    if not plan:
        raise PlanError("this book has no film plan yet")
    lock = cast_lock.load(d)
    cont = read_json(continuity_file(d), {}) or {}
    chars = {c["name"].lower(): c for c in cont.get("characters", []) if isinstance(c, dict) and c.get("name")}
    series = get_character_series(slug)
    repo_root = d.parent.parent.parent
    overrides = character_identity.load_identity_overrides(d)
    known_names = [c["name"] for c in chars.values()]

    place_pics: list[str] = []
    seen_place: set[str] = set()
    for pdir_cand in (d / "assets" / "sets", d / "location_refs"):
        if pdir_cand.is_dir():
            for p in sorted(pdir_cand.iterdir()):
                if p.is_file() and p.suffix.lower() in cast_lock.PICTURE:
                    rel = p.relative_to(repo_root).as_posix()
                    if rel not in seen_place:
                        seen_place.add(rel)
                        place_pics.append(rel)

    scenes = []
    for s in ad.active_scenes(plan):
        sl = lock.get(s["id"], {})
        locked_chars = sl.get("characters") or {}
        people = []
        seen_names: set[str] = set()
        raw_scene_names = [str(nm or "").strip() for nm in s.get("characters", [])] + [str(lnm or "").strip() for lnm in locked_chars]
        for raw_nm in raw_scene_names:
            if not raw_nm:
                continue
            c = chars.get(raw_nm.lower())
            cname = c["name"] if c else raw_nm
            key = cname.lower()
            if key in seen_names:
                continue
            seen_names.add(key)
            locked: dict = locked_chars.get(cname) or next(
                (v for k, v in locked_chars.items() if str(k).lower() == key),
                {},
            )
            cur_tok = character_token(c, min(s["chapters"])) if (c and s.get("chapters")) else str((c or {}).get("token") or "")
            people.append({
                "name": cname,
                "current": locked.get("token") or cur_tok,
                "locked": locked,
                "references": _reference_options(series, cname, project_dir=d, known_names=known_names, overrides=overrides),
            })

        scenes.append({"id": s["id"], "title": s["title"], "location": s.get("location", ""), "characters": people,
                       "place": {"locked": sl.get("location") or {}, "references": place_pics}})
    return {
        "scenes": scenes,
        "summary": cast_lock.summary(lock, plan),
        "series": series,
        "all_characters": [
            {
                "name": c["name"],
                "token": str(c.get("token") or ""),
                "references": _reference_options(series, c["name"], project_dir=d, known_names=known_names, overrides=overrides),
            }
            for c in chars.values()
        ],
    }


def cast_lock_remove(d: Path, plan: dict, sid: str, name: str) -> dict:
    """Step 09: take a character out of one scene. It leaves the scene's cast in the film plan, its lock in that scene,
    and the shots of that scene (when there is a shot list), so it is not drawn there; the continuity book and the
    other scenes keep it. Names compare without case. Returns what changed."""
    import shot_list

    key = str(name or "").strip().lower()
    if not key:
        raise PlanError("say which character")
    scene = next((s for s in plan.get("scenes") or [] if isinstance(s, dict) and s.get("id") == sid), None)
    if scene is None:
        raise PlanError(f"there is no scene {sid}")
    changed: list[str] = []
    before = list(scene.get("characters") or [])
    kept = [c for c in before if str(c or "").strip().lower() != key]
    if len(kept) != len(before):
        scene["characters"] = kept
        ad.save(d, plan)
        changed.append("film plan")
    locked = ((cast_lock.load(d, raw=True).get(sid) or {}).get("characters") or {})
    for lname in [n for n in locked if str(n).strip().lower() == key]:
        try:
            cast_lock.set_lock(d, plan, sid, "character", lname, "", "")
        except cast_lock.LockError as e:
            raise PlanError(str(e)) from e
        changed.append("scene lock")
    sl_file = shot_list.path(d)
    if sl_file.is_file():
        doc = read_json(sl_file, {}) or {}
        hit = False
        for sc in doc.get("scenes") or []:
            if not (isinstance(sc, dict) and sc.get("id") == sid):
                continue
            for sh in sc.get("shots") or []:
                if isinstance(sh, dict) and isinstance(sh.get("characters"), list):
                    left = [c for c in sh["characters"] if str(c or "").strip().lower() != key]
                    if len(left) != len(sh["characters"]):
                        sh["characters"] = left
                        hit = True
        if hit:
            shot_list.save(d, doc)
            changed.append("shot list")
    if not changed:
        raise PlanError(f"{name} is not in {sid}")
    return {"removed": str(name).strip(), "scene": sid, "from": changed}


def cast_lock_edit(b: dict) -> dict:
    """POST body: {project, scene, kind: character|location, name?, token?, reference?}: lock (or, with no token and reference, unlock).
    With remove: true (kind character), the character is taken out of that scene (cast_lock_remove)."""
    import continuity_sync

    d = _book(b.get("project"))
    plan = ad.load(d)
    if not plan:
        raise PlanError("this book has no film plan yet")
    if b.get("remove"):
        if str(b.get("kind") or "character") != "character":
            raise PlanError("only a character can be removed from a scene")
        report = cast_lock_remove(d, plan, str(b.get("scene", "")), str(b.get("name", "")))
        res = cast_lock_data(b.get("project"))
        res["removed"] = report
        return res
    sid = str(b.get("scene", ""))
    kind = str(b.get("kind", ""))
    cname = str(b.get("name", ""))
    new_tok = str(b.get("token", ""))
    new_ref = str(b.get("reference", ""))
    prev_lock = cast_lock.load(d)
    old_tok = str(((prev_lock.get(sid) or {}).get("characters") or {}).get(cname, {}).get("token") or "") if kind == "character" else ""
    try:
        cast_lock.set_lock(d, plan, sid, kind, cname, new_tok, new_ref)
    except cast_lock.LockError as e:
        raise PlanError(str(e)) from e

    sync_report: dict = {"updated_steps": [], "changes": [], "preserved": []}
    if kind == "character" and cname.strip():
        sync_report = continuity_sync.sync_scene_wardrobe(
            d,
            str(b.get("project") or d.name),
            character=cname,
            scene_ids=[sid],
            wardrobe_text=new_tok,
            old_wardrobe=old_tok,
            reference=new_ref,
            source_step="continuity",
        )
    res = cast_lock_data(b.get("project"))
    res["sync_report"] = sync_report
    return res


# ------------------------------------------------------------------------------------------ colour grade per scene
def grading_data(slug) -> dict:
    d = _book(slug)
    plan = ad.load(d)
    g = grade.load(d)
    return {"presets": list(grade.PRESETS), "limits": grade.LIMITS, "default": g["default"],
            "scenes": [{"id": s["id"], "title": s["title"], "grade": g["scenes"].get(s["id"], {})} for s in (ad.active_scenes(plan) if plan else [])],
            "orphans": sorted(set(g["scenes"]) - {s["id"] for s in (plan or {}).get("scenes", [])})}


def grading_edit(b: dict) -> dict:
    """POST body: {project, scene: "S003" | "default", grade: {preset, exposure, contrast, saturation, temperature, tint}} (an empty grade removes it)."""
    d = _book(b.get("project"))
    try:
        grade.set_grade(d, str(b.get("scene", "")), b.get("grade") or {})
    except grade.GradeError as e:
        raise PlanError(str(e)) from e
    return grading_data(b.get("project"))
