"""POST routes of the JSON API (uploads are streamed by handler.py instead)."""
import functools
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import threading
from pathlib import Path
from typing import Callable, Any

import character_tokens
import detect_scene_changes
import film_settings
import gpu_line
import look_guard
import redo_audio
import setup_check
from bookkit import SLUG_RE
from layout import project_dir as pdir     # a name -> its folder (books/, characters/ or prompts/); see layout.py

from .api import HttpError, Request, route
from .log import get_logger
from . import audit_log, reference_prompts, step_files, step_numbers, turnaround_prompts, turnaround_sheet, upstream_policy

log = get_logger("routes_post")
from .adapt import adaptation_edit, budget_data, cast_lock_edit, grading_edit, screenplay_edit
from .chapters import chapter_edit_action
from .export import credits_set, export_step, share_create, share_revoke
from .cleanup import cleanup_delete, trash_files
from . import keyframe_busy
from .common import SETS_VIEWS_LOCK, write_whole, PlanError, resolve_project_file
from .config import ADULT_FLAG, ENV_PATH, PROJECTS, ROOT
import studio_paths  # noqa: E402  (the projects and books folders the user chose)
from .direction import animatic_step, creative_direction, creative_direction_get, new_scene, upscale_step, voice_cast
from .gallery import save_rating
from .generation import clean_stages
from .jobs import JOB
from .kaggle_cleanup import AUTO_CLEAN_OFF, delete_notebooks, kaggle_cleanup_delete, recreate_notebooks
from .kaggle_runs import fetch_step, kernel_output, kernel_ref
from .llm import describe_image, enhance_prompt, review_result
from .media import film_step
from .overview import setup_status
from .planner import build_plan, chapter_shots, estimate
from .projects import save_global_params
from .scenes import prompt_revert, prompt_save, prompt_suggest
from .single_prompts import build_story_prompt, expand_idea, face_check_step, open_folder
from .steps import default_engine, shell_form
from .path import feedback_keep, path_confirm, shot_move_action
from .takes import critic_action, pick_take, reset_storyboard, retake, review_action
from studio_app import step_home

STARTED = {"started": 1}
GRAPH_INLINE_MAX = 16000   # a longer film graph goes to FFmpeg in a file: Windows commands stop at 32,767 characters

_LAST_MEDIA_DEBUG: dict[str, Any] = {}


def _record_media_debug(info: dict[str, Any]) -> None:
    _LAST_MEDIA_DEBUG.clear()
    _LAST_MEDIA_DEBUG.update(info)


def get_last_media_debug() -> dict[str, Any]:
    return dict(_LAST_MEDIA_DEBUG)


def _start(steps, body):
    """Start a job, or queue it behind the running one when the page asks (queue: true). Returns the answer for the page."""
    from .resume import busy_elsewhere
    why = busy_elsewhere()
    if why:
        raise PlanError(why)
    ahead = JOB.start(steps, body, queue=bool(body.get("queue")))
    return {"started": len(steps), "queued": ahead}


def _need_idle():
    if JOB.running:
        raise PlanError("a job is running; wait for it to finish first")


@route("POST", "/api/plan")
def _plan(r: Request):
    steps = build_plan(r.body)
    return {"steps": [{"label": s["label"], "cmd": shell_form(s)} for s in steps],
            "warnings": [w for s in steps for w in (s.get("warnings") or [])]}     # e.g. a prompt longer than the model reads


@route("POST", "/api/run")
def _run(r: Request):
    steps = build_plan(r.body, commit=True)       # prompt mode writes its rows here, not when previewing
    return _start(steps, r.body)


@route("POST", "/api/stop")
def _stop(r: Request):
    JOB.stop()
    return {"stopping": True}


@route("POST", "/api/chapter_shots")
def _chapter_shots(r: Request):
    return chapter_shots(r.body.get("project", ""), r.body)


@route("POST", "/api/adaptation_edit")
def _adaptation_edit(r: Request):
    _need_idle()
    return adaptation_edit(r.body)


@route("POST", "/api/cast_lock")
def _cast_lock(r: Request):
    _need_idle()
    return cast_lock_edit(r.body)


@route("POST", "/api/export")
def _export(r: Request):
    return _start([export_step(r.body)], r.body)


@route("POST", "/api/share")
def _share(r: Request):
    return share_create(r.body)


@route("POST", "/api/share_revoke")
def _share_revoke(r: Request):
    return share_revoke(r.body)


@route("POST", "/api/credits")
def _credits(r: Request):
    _need_idle()
    return credits_set(r.body)


@route("POST", "/api/grading")
def _grading(r: Request):
    _need_idle()
    return grading_edit(r.body)


@route("POST", "/api/screenplay_edit")
def _screenplay_edit(r: Request):
    _need_idle()
    return screenplay_edit(r.body)


@route("POST", "/api/v2_beats_sync_from_screenplay")
def _v2_beats_sync_from_screenplay(r: Request):
    """Reverse-sync Step 08 screenplay scenes back into Step 07 Story Outline & Beat Sheet."""
    import adaptation

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("pick a project first")
    pd = pdir(slug, "book")
    res = adaptation.sync_beats_from_screenplay(pd)
    if not res.get("synced"):
        raise PlanError("No screenplay scenes found in Step 08 to sync into Step 07.")
    return {"status": "ok", **res}


@route("POST", "/api/budget")
def _budget(r: Request):
    return budget_data(r.body)


@route("POST", "/api/chapter_edit")
def _chapter_edit(r: Request):
    _need_idle()                        # a running step reads the chapter files
    return chapter_edit_action(r.body)


@route("POST", "/api/retake")
def _retake(r: Request):
    return retake(r.body)


@route("POST", "/api/review")
def _review(r: Request):
    return review_action(r.body)


@route("POST", "/api/critic")
def _critic(r: Request):
    return critic_action(r.body)


@route("POST", "/api/pick_take")
def _pick_take(r: Request):
    return pick_take(r.body)


@route("POST", "/api/estimate")
def _estimate(r: Request):
    return {"text": estimate(r.body)}


@route("POST", "/api/setup_save")
def _setup_save(r: Request):
    try:
        saved = setup_check.save(r.body)
    except ValueError as e:
        raise PlanError(str(e)) from e
    return {"saved": saved, **setup_status()}


@route("POST", "/api/setup_test")
def _setup_test(r: Request):
    return setup_check.test_kaggle(path=ENV_PATH)


@route("POST", "/api/prompt_suggest")
def _prompt_suggest(r: Request):
    return {"suggestions": prompt_suggest(r.body)}


@route("POST", "/api/clip_length")
def _clip_length(r: Request):
    from .cliplen import clip_length_action
    return clip_length_action(r.body)


@route("POST", "/api/get_results")
def _get_results(r: Request):
    from .results import results_steps
    steps, opt = results_steps(r.body)
    out = _start(steps, opt)
    return {**out, "runs": [s["label"] for s in steps]}


@route("POST", "/api/match_pictures")
def _match_pictures(r: Request):
    from .old_pictures import match_all
    return match_all(r.body)


@route("POST", "/api/auto_assign_pictures")
def _auto_assign(r: Request):
    from .old_pictures import auto_assign
    return auto_assign(r.body)


@route("POST", "/api/assign_picture")
def _assign_picture(r: Request):
    from .old_pictures import assign_picture
    return assign_picture(r.body)


@route("POST", "/api/swap_pictures")
def _swap_pictures(r: Request):
    from .old_pictures import swap_pictures
    return swap_pictures(r.body)


@route("POST", "/api/sessions")
def _sessions_post(r: Request):
    from .resume import sessions_action
    return sessions_action(r.body)


@route("POST", "/api/path_confirm")
def _path_confirm(r: Request):
    return path_confirm(r.body)


@route("POST", "/api/shot_move")
def _shot_move(r: Request):
    return shot_move_action(r.body)


@route("POST", "/api/feedback_keep")
def _feedback_keep(r: Request):
    return feedback_keep(r.body)


@route("POST", "/api/storyboard_reset")
def _storyboard_reset(r: Request):
    return reset_storyboard(r.body)


@route("POST", "/api/prompt_save")
def _prompt_save(r: Request):
    return prompt_save(r.body)


@route("POST", "/api/prompt_revert")
def _prompt_revert(r: Request):
    return prompt_revert(r.body)


@route("POST", "/api/trash_files")
def _trash_files(r: Request):
    _need_idle()
    b = r.body
    return trash_files(str(b.get("project", "")), str(b.get("folder", "")), [str(n) for n in b.get("names", [])])


@route("POST", "/api/cleanup_delete")
def _cleanup_delete(r: Request):
    _need_idle()
    return cleanup_delete(r.body.get("categories") or [])


@route("POST", "/api/kaggle_cleanup_delete")
def _kaggle_cleanup_delete(r: Request):
    return kaggle_cleanup_delete()


@route("POST", "/api/adult_models")
def _adult_models(r: Request):
    """Show (and allow) or hide (and refuse) the adult-content models. Kept in a flag file next to the Studio so it survives a restart."""
    if r.body.get("enabled"):
        ADULT_FLAG.touch()
    else:
        ADULT_FLAG.unlink(missing_ok=True)
    return {"enabled": ADULT_FLAG.exists()}


@route("POST", "/api/auto_cleanup")
def _auto_cleanup(r: Request):
    if r.body.get("on"):
        AUTO_CLEAN_OFF.unlink(missing_ok=True)
    else:
        AUTO_CLEAN_OFF.parent.mkdir(parents=True, exist_ok=True)
        AUTO_CLEAN_OFF.touch()
    return {"on": not AUTO_CLEAN_OFF.exists()}


@route("POST", "/api/recreate_notebooks")
def _recreate_notebooks(r: Request):
    return recreate_notebooks()


@route("POST", "/api/delete_notebooks")
def _delete_notebooks(r: Request):
    return delete_notebooks()


@route("POST", "/api/kernel_output")
def _kernel_output(r: Request):
    try:
        return kernel_output(kernel_ref(r.body.get("ref")))
    except subprocess.TimeoutExpired as e:
        raise PlanError("Kaggle download timed out; try again") from e


@route("POST", "/api/make_film")
def _make_film(r: Request):
    slug, selection, step = film_step(r.body)
    (pdir(slug) / "films" / "_selection.json").write_text(json.dumps(selection, indent=1))
    JOB.start([step], r.body)
    return {"clips": len(selection["clips"])}


@route("POST", "/api/new_scene")
def _new_scene(r: Request):
    return new_scene(r.body)


@route("POST", "/api/creative_direction")
def _creative_direction(r: Request):
    return creative_direction(r.body)


@route("POST", "/api/creative_direction_get")
def _creative_direction_get(r: Request):
    return creative_direction_get(r.body)


@route("POST", "/api/voice_cast")
def _voice_cast(r: Request):
    return voice_cast(r.body)


@route("POST", "/api/upscale")
def _upscale(r: Request):
    return _start([upscale_step(r.body)], r.body)


@route("POST", "/api/face_check")
def _face_check(r: Request):
    return _start([face_check_step(r.body)], r.body)


@route("POST", "/api/make_animatic")
def _make_animatic(r: Request):
    return _start([animatic_step(r.body)], r.body)


@route("POST", "/api/fetch")
def _fetch(r: Request):
    return _start([fetch_step(r.body)], r.body)


@route("POST", "/api/open_reference_folder")
def _open_reference_folder(r: Request):
    return {"folder": open_folder(r.body.get("series"), r.body.get("name", ""))}


@route("POST", "/api/describe_image")
def _describe_image(r: Request):
    try:
        return describe_image(r.body)
    except RuntimeError as e:
        raise PlanError(str(e)) from e


@route("POST", "/api/review_result")
def _review_result(r: Request):
    try:
        return review_result(r.body)
    except RuntimeError as e:
        raise PlanError(str(e)) from e


@route("POST", "/api/expand")
def _expand(r: Request):
    return {"prompts": expand_idea(r.body)}


@route("POST", "/api/build_story_prompt")
def _build_story_prompt(r: Request):
    return build_story_prompt(r.body)


@route("POST", "/api/enhance_prompt")
def _enhance_prompt(r: Request):
    return enhance_prompt(r.body)


@route("POST", "/api/global_params")
def _global_params(r: Request):
    project = r.body.get("project", "")
    if not project:
        raise HttpError(400, "project is required")
    hm = r.body.get("hybrid_mode")
    save_global_params(
        project,
        r.body.get("positives") if "positives" in r.body else None,
        r.body.get("negatives") if "negatives" in r.body else None,
        look=str(r.body.get("look", "") or ""),
        motion_cadence=str(r.body.get("motion_cadence", "") or ""),
        hybrid_mode=hm if isinstance(hm, dict) else None,
        target_minutes=r.body.get("target_minutes"),
        words_by="default" if r.body.get("words_from") == "look" and film_settings.actor() == "user" else "",
    )
    try:                                                   # steps/02_style/prompts/Look - <look> style prompt.txt
        step_files.save_style_prompt(pdir(project, "book"))
    except (OSError, ValueError) as e:
        log.warning("could not save the Step 02 style prompt file: %s", e)
    return {"saved": True}


@route("POST", "/api/rate")
def _rate(r: Request):
    return save_rating(r.body.get("key", ""), r.body.get("stars", 0), r.body.get("keep", False))


@route("POST", "/api/extract_frame")
def _extract_frame(r: Request):
    """Extract one frame of a video as a PNG next to it (OpenCV)."""
    project, video = r.body.get("project", ""), r.body.get("video", "")
    frame, model = r.body.get("frame", 16), r.body.get("model", "wan")
    if not project or not video:
        raise HttpError(400, "project and video are required")
    if not SLUG_RE.match(project):
        raise HttpError(400, "bad project name")
    if not isinstance(frame, int) or not 0 <= frame < 10**7:
        raise HttpError(400, "bad frame number")
    base = (pdir(project) / "videos").resolve()
    video_path = (base / str(model) / str(video)).resolve()
    if base not in video_path.parents:
        raise HttpError(400, "bad video path")
    if not video_path.is_file():
        raise HttpError(404, "video not found")
    output_path = video_path.parent / f"{video_path.stem}_frame{frame:04d}.png"
    try:
        import cv2
    except ImportError:
        raise HttpError(500, "OpenCV (cv2) not installed") from None
    cap = cv2.VideoCapture(str(video_path))
    try:
        if not cap.isOpened():
            raise HttpError(500, "could not open video")
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
        ok, img = cap.read()
    finally:
        cap.release()
    if not ok:
        raise HttpError(500, f"could not read frame {frame}")
    cv2.imwrite(str(output_path), img)
    if not output_path.exists():
        raise HttpError(500, "frame extraction failed - output not created")
    return {"success": True, "frame_path": str(output_path)}


def _inside_projects(path: Path, what: str) -> Path:
    try:
        path.resolve().relative_to(PROJECTS.resolve())
    except ValueError:
        raise HttpError(403, f"{what} must be within projects/") from None
    return path


@route("POST", "/api/copy_file")
def _copy_file(r: Request):
    """Copy a file to a destination within projects/."""
    source, dest = r.body.get("source", ""), r.body.get("dest", "")
    if not source or not dest:
        raise HttpError(400, "source and dest are required")
    src_path = _inside_projects(resolve_project_file(source), "source")
    dest_path = Path(dest)
    if not dest_path.is_absolute():
        dest_path = ROOT / dest_path
    _inside_projects(dest_path, "dest")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_path, dest_path)
    return {"success": True, "dest": str(dest_path)}


# ---- /api/characters {action: ...}
def _ch_archetype(name: str):
    try:
        return character_tokens.CharacterArchetype(name)
    except ValueError:
        raise HttpError(400, f"unknown archetype: {name}") from None


def _book_slug(b: dict) -> str:
    project = str(b.get("project", "")).strip()
    if not SLUG_RE.match(project) or not pdir(project).is_dir():
        raise PlanError("unknown project")
    return project


def _ch_save(b):
    import continuity_sync

    char = dict(b.get("character", {}) or {})
    series = str(char.get("series") or b.get("series") or "").strip()
    cname = str(char.get("name") or "").strip()
    prev = character_tokens.load_character(series, cname) if (series and cname) else None

    prev_vt = str((prev or {}).get("visual_token") or "").strip()
    prev_desc = str((prev or {}).get("description") or "").strip()
    cur_vt = str(char.get("visual_token") or "").strip()
    cur_desc = str(char.get("description") or "").strip()

    # Keep visual_token & description aligned when the user edits/simplifies one of them in Step 11 Cast
    vt_changed = cur_vt != prev_vt
    desc_changed = cur_desc != prev_desc
    if desc_changed and not vt_changed and cur_desc:
        char["visual_token"] = cur_desc
        cur_vt = cur_desc
        char["clothing"] = ""
    elif vt_changed and not desc_changed and cur_vt:
        char["description"] = cur_vt
        cur_desc = cur_vt
        char["clothing"] = ""
    elif desc_changed and cur_desc:
        char["clothing"] = ""

    char["stages"] = clean_stages(char.get("stages"))
    saved_path = str(character_tokens.save_character(char))
    sync_report: dict[str, Any] = {"updated_steps": [], "changes": [], "preserved": []}
    if series and cname and SLUG_RE.match(series) and pdir(series, "book").is_dir():
        old_tok = prev_desc or prev_vt
        new_tok = cur_desc or cur_vt
        old_v = str((prev or {}).get("voice") or "")
        new_v = str(char.get("voice") or "")
        sync_report = continuity_sync.sync_character_profile(
            pdir(series, "book"),
            series,
            name=cname,
            old_token=old_tok,
            new_token=new_tok,
            old_voice=old_v,
            new_voice=new_v,
            source_step="cast",
        )
        _cast_prompt_file(series, cname, cur_desc, cur_vt)
    return {"saved": True, "path": saved_path, "sync_report": sync_report}


def _cast_prompt_file(series: str, name: str, desc: str, token: str) -> None:
    """The character's prompts in steps/11_cast/prompts/: '<character> - character prompt.txt' (its description, look,
    clothing and consistency notes), '<character> - appearance lock.txt' and one '<character> - wardrobe, scenes ...txt'
    per wardrobe state (step_home.write_character_prompts). desc/token are already saved in the dossier."""
    if not (series and name and SLUG_RE.match(series)) or not pdir(series, "book").is_dir():
        return
    try:
        step_home.write_character_prompts(pdir(series, "book"), series, name)
    except (OSError, ValueError) as e:
        log.warning("could not write the Step 11 prompt files of %s: %s", name, e)


def _ch_use_reference(b):
    return {"updated": character_tokens.use_reference(b.get("series", ""), b.get("name", ""), b.get("path", ""))}


def _ch_add_reference(b):
    return {"updated": character_tokens.add_reference_image(b.get("series", ""), b.get("name", ""), b.get("image_path", ""))}


def _ch_update_lora(b):
    return {"updated": character_tokens.update_lora_info(b.get("series", ""), b.get("name", ""), b.get("lora_repo", ""),
                                                         b.get("trigger_word", ""), b.get("base_model", ""))}


def _cast_removed_update(slug: str, name: str, *, add: bool) -> None:
    slug = str(slug or "").strip()
    key = str(name or "").strip().lower()
    if not slug or not key or not SLUG_RE.match(slug):
        return
    pd = pdir(slug, "book")
    if not pd.is_dir():
        return
    rf = step_home.data_file(pd, "cast_removed.json")
    existing: set[str] = set()
    if rf.is_file():
        try:
            doc = json.loads(rf.read_text(encoding="utf-8")) or {}
            if isinstance(doc, dict) and isinstance(doc.get("removed"), list):
                existing = {str(x).strip().lower() for x in doc["removed"] if str(x or "").strip()}
        except Exception:
            existing = set()
    if add:
        existing.add(key)
    else:
        # bringing a character back clears every spelling it was removed under ("The Panther" when "Panther" is added),
        # since the cast hides a whole character when any of its spellings is on this list
        import character_identity
        ov = character_identity.load_identity_overrides(pd)
        known = sorted(existing | {key})
        ck = character_identity.canonical_character_key(key, known_names=known, overrides=ov)
        existing = {x for x in existing
                    if x != key and character_identity.canonical_character_key(x, known_names=known, overrides=ov) != ck}
    tmp = rf.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"removed": sorted(existing)}, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(rf)


def _ch_create(b):
    """Step 11 Add Character. A name typed here is a character of its own, even when it reads like a title of someone in
    the cast ("Pilot Sam" beside "Sam"): the user chose to add it, so it gets an identity link to itself ("__self__")
    before it is saved. Without one, save_character took it for Sam, wrote nothing, and the page was told it was
    created. A character that still is not saved is an error, not "created"."""
    series = str(b.get("series", "")).strip()
    name = str(b.get("name", "")).strip()
    if not name:
        raise PlanError("character name is required")
    pd = character_tokens.project_of(character_tokens.slugify(series)) if series else None
    if pd is not None:
        same_as = character_tokens.cast_member_of(series, name)
        if same_as is None or same_as.strip().lower() != name.lower():
            import character_identity
            character_identity.save_identity_override(pd, name, "__self__")
            log.info("cast: %r added by hand as a character of its own (was read as %r)", name, same_as)
    char = character_tokens.create_character_from_description(series, name, b.get("description", ""), b.get("visual_token", ""))
    if b.get("archetype"):
        char["archetype"] = str(b.get("archetype")).strip()
    if b.get("style_override") is not None:
        char["style_override"] = str(b.get("style_override") or "").strip()
    _cast_removed_update(series, name, add=False)
    saved = character_tokens.save_character(char)
    if saved.name != f"{character_tokens.slugify(name)}.json" or not saved.is_file():
        raise PlanError(f"{name} was not added: Studio reads it as {saved.stem}, who is already in the cast")
    _cast_prompt_file(series, name, char.get("description", ""), char.get("visual_token", ""))
    return {"created": True, "character": char, "path": str(saved)}


def _ch_delete(b):
    return {"deleted": character_tokens.delete_character(b.get("series", ""), b.get("name", ""))}


@route("POST", "/api/v2_cast_groups")
def _v2_cast_groups(r: Request):
    """One Step 11 tile per character: group the names the page gathered ("Panther", "The Panther", "Panther (Antagonist)")
    with character_identity.group_cast_names, which the project's manual identity links also steer. Reads only.

    Body: project, names (every spelling found), saved (the names that have a dossier). Returns groups
    [{key, name, aliases}] without the characters removed from the cast, whatever spelling they were removed under."""
    import character_identity
    import continuity_book

    slug = str(r.body.get("project") or "").strip()
    if not slug or not SLUG_RE.match(slug):
        raise PlanError("unknown project")
    names = r.body.get("names")
    saved = r.body.get("saved") or []
    if not isinstance(names, list) or not isinstance(saved, list) or len(names) > 2000:
        raise PlanError("names must be a list of at most 2000 names")
    names = [str(n).strip()[:200] for n in names if isinstance(n, str) and n.strip()]
    pd = pdir(slug, "book")
    overrides = character_identity.load_identity_overrides(pd) if pd.is_dir() else {}
    removed = sorted(continuity_book._load_cast_removed(pd)) if pd.is_dir() else []
    known = names + removed
    removed_keys = {character_identity.canonical_character_key(n, known_names=known, overrides=overrides) for n in removed}
    groups = character_identity.group_cast_names(names, overrides=overrides, known_names=removed,
                                                 saved={str(s).strip().lower() for s in saved if isinstance(s, str)})
    return {"groups": [g for g in groups if g["key"] not in removed_keys]}


@route("POST", "/api/v2_cast_delete")
def _v2_cast_delete(r: Request):
    """Remove a character from Step 11 Cast across dossiers, continuity book, coverage, cast locks, wardrobe states, and cast exclusion list."""
    import continuity_book

    slug = str(r.body.get("project") or r.body.get("series") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not SLUG_RE.match(slug):
        raise PlanError("unknown project")
    if not name:
        raise PlanError("character name is required")

    target = name.lower()
    removed_from: list[str] = []

    # 1. Delete saved dossier (if any)
    if character_tokens.delete_character(slug, name):
        removed_from.append("dossier")

    pd = pdir(slug, "book")
    if pd.is_dir():
        step_home.remove_character_prompts(pd, name)            # steps/11_cast/prompts/<character> - ....txt
        # 2. Remove from Step 09 Continuity Book (<book>.json)
        try:
            if continuity_book.remove(pd, "characters", name):
                removed_from.append("continuity_book")
        except Exception as e:
            log.debug("continuity_book.remove failed for %s: %s", name, e)

        # 3. Remove from Step 05 coverage.json
        cov_path = pd / "readin" / "coverage.json"
        if cov_path.is_file():
            try:
                cov = json.loads(cov_path.read_text(encoding="utf-8")) or {}
                if isinstance(cov, dict) and isinstance(cov.get("characters"), list):
                    kept = []
                    dropped = False
                    for entry in cov["characters"]:
                        ename = entry.get("name", "") if isinstance(entry, dict) else str(entry or "")
                        if str(ename).strip().lower() == target:
                            dropped = True
                            continue
                        kept.append(entry)
                    if dropped:
                        cov["characters"] = kept
                        tmp = cov_path.with_suffix(".json.tmp")
                        tmp.write_text(json.dumps(cov, indent=1, ensure_ascii=False), encoding="utf-8")
                        tmp.replace(cov_path)
                        removed_from.append("coverage")
            except Exception as e:
                log.debug("coverage.json character removal failed: %s", e)

        # 4. Remove from cast_lock.json
        cl_path = pd / "cast_lock.json"
        if cl_path.is_file():
            try:
                cl = json.loads(cl_path.read_text(encoding="utf-8")) or {}
                scenes = cl.get("scenes") if isinstance(cl, dict) else None
                if isinstance(scenes, dict):
                    changed = False
                    for sc_data in scenes.values():
                        if isinstance(sc_data, dict) and isinstance(sc_data.get("characters"), dict):
                            del_keys = [k for k in sc_data["characters"] if str(k).strip().lower() == target]
                            for dk in del_keys:
                                del sc_data["characters"][dk]
                                changed = True
                    if changed:
                        tmp = cl_path.with_suffix(".json.tmp")
                        tmp.write_text(json.dumps(cl, indent=1, ensure_ascii=False), encoding="utf-8")
                        tmp.replace(cl_path)
                        removed_from.append("cast_lock")
            except Exception as e:
                log.debug("cast_lock.json character removal failed: %s", e)

        # 5. Remove from wardrobe_states.json
        ws_path = step_home.data_file(pd, "wardrobe_states.json")
        if ws_path.is_file():
            try:
                ws = json.loads(ws_path.read_text(encoding="utf-8")) or {}
                if isinstance(ws, dict):
                    del_keys = [k for k in ws if str(k).strip().lower() == target]
                    if del_keys:
                        for dk in del_keys:
                            del ws[dk]
                        tmp = ws_path.with_suffix(".json.tmp")
                        tmp.write_text(json.dumps(ws, indent=1, ensure_ascii=False), encoding="utf-8")
                        tmp.replace(ws_path)
                        removed_from.append("wardrobe_states")
            except Exception as e:
                log.debug("wardrobe_states.json character removal failed: %s", e)

        # 6. Record in cast_removed.json so screenplay/derived scans don't resurrect the deleted character
        _cast_removed_update(slug, name, add=True)
        removed_from.append("cast_removed")

    return {"deleted": True, "name": name, "removed_from": removed_from}


def _ch_archetypes(b):
    return {"archetypes": [{"value": a.value, "label": a.value.replace("_", " ").title()} for a in character_tokens.CharacterArchetype]}


def _ch_archetype_fields(b):
    return {"fields": character_tokens.get_archetype_fields(_ch_archetype(b.get("archetype", "")))}


def _ch_valid_values(b):
    field = b.get("field", "")
    return {"field": field, "values": character_tokens.get_valid_values(field)}


def _ch_sync(b):
    """Copy the cast of a project's Step 09 Continuity (steps/09_continuity/<book>.json) into the series chosen on the page. Adds only, unless overwrite is set (dry_run counts)."""
    project, series = _book_slug(b), str(b.get("series", "")).strip()
    if not series:
        raise PlanError("pick a series first")
    res = character_tokens.sync_from_book(project, series, overwrite=bool(b.get("overwrite")), dry_run=bool(b.get("dry_run")))
    if not res["continuity"]:
        raise PlanError(f"{project} has no Step 09 Continuity cast yet ({project}.json), so there is nothing to sync: "
                        f"run Step 09 Continuity first.")
    return {**res, "count": res["added"]}


def _ch_send_to_book(b):
    """Copy the ticked series characters into the book's continuity book file (the reverse of sync). dry_run only counts."""
    project, series, names = _book_slug(b), str(b.get("series", "")).strip(), b.get("names")
    if not series or not isinstance(names, list) or not names or len(names) > 300 or not all(isinstance(n, str) and n.strip() for n in names):
        raise PlanError("pick a series and tick at least one character")
    try:
        res = character_tokens.send_to_book(project, series, [n.strip() for n in names], dry_run=bool(b.get("dry_run")))
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not res["found"]:
        raise PlanError(f"{project} has no continuity book file ({project}.json) yet: write it first with the Continuity book step on the Import tab.")
    return res


def _ch_validate(b):
    name = b.get("archetype", "")
    errors = character_tokens.validate_character(b.get("character", {}), _ch_archetype(name) if name else None)
    return {"valid": not errors, "errors": errors}


def _ch_template(b):
    return {"template": character_tokens.create_character_template(_ch_archetype(b.get("archetype", "")), b.get("name", ""), b.get("series", ""))}


_CHARACTER_POST = {"save": _ch_save, "use_reference": _ch_use_reference, "add_reference": _ch_add_reference, "update_lora": _ch_update_lora,
                   "create": _ch_create, "delete": _ch_delete, "archetypes": _ch_archetypes, "archetype_fields": _ch_archetype_fields,
                   "valid_values": _ch_valid_values, "sync": _ch_sync, "send_to_book": _ch_send_to_book, "validate": _ch_validate,
                   "template": _ch_template}


@route("POST", "/api/characters")
def _characters(r: Request):
    action = r.body.get("action", "")
    fn = _CHARACTER_POST.get(action)
    if fn is None:
        raise HttpError(400, f"unknown action: {action}")
    return fn(r.body)


def _run_book_ingest_sync(slug: str, src_path: Path) -> dict:
    """Run scripts/book_ingest.py synchronously to create source_text.txt, chapters/, and chapters.json for a book."""
    import sys

    ingest_script = ROOT / "scripts" / "book_ingest.py"
    if not ingest_script.is_file():
        raise PlanError("book_ingest.py not found")
    proc = subprocess.run(
        [sys.executable, str(ingest_script), slug, str(src_path)],
        cwd=str(ROOT / "scripts"),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "book_ingest failed").strip()[-350:]
        raise PlanError(f"Could not read & split book: {err}")
    pd = pdir(slug, "book")
    chap_count = 0
    cj = pd / "chapters.json"
    if cj.is_file():
        try:
            chap_count = len((json.loads(cj.read_text(encoding="utf-8")) or {}).get("chapters") or [])
        except Exception as e:
            log.debug("chapters.json read failed: %s", e)
    return {"slug": slug, "chapters": chap_count, "read": cj.is_file()}


@route("POST", "/api/save_story")
def _save_story(r: Request):
    from bookkit import slugify

    filename = str(r.body.get("filename") or "").strip()
    text = str(r.body.get("text") or "").strip()
    if not filename:
        filename = "my_story.txt"
    if not filename.endswith(".txt"):
        filename += ".txt"
    safe_name = "".join(c for c in filename if c.isalnum() or c in "._- ")
    if not safe_name or safe_name.startswith("."):
        safe_name = "my_story.txt"

    books_dir = studio_paths.bases(ROOT)[2]
    books_dir.mkdir(parents=True, exist_ok=True)
    target = books_dir / safe_name
    target.write_text(text, encoding="utf-8")

    slug = slugify(Path(safe_name).stem)
    ingest_info = _run_book_ingest_sync(slug, target)
    return {
        "saved": True,
        "slug": slug,
        "filename": safe_name,
        "path": studio_paths.to_rel(target, ROOT),
        "bytes": len(text),
        "chapters": ingest_info.get("chapters", 0),
        "read": ingest_info.get("read", False),
    }


@route("POST", "/api/v2_ingest_book")
def _v2_ingest_book(r: Request):
    """Read & split an uploaded or books/-folder book into chapters/ + chapters.json immediately."""
    from bookkit import slugify

    raw_proj = str(r.body.get("project") or r.body.get("filename") or "").strip()
    if not raw_proj:
        raise PlanError("project or filename is required")
    slug = slugify(Path(raw_proj).stem if "." in raw_proj else raw_proj)
    pd = pdir(slug, "book")

    src_file = None
    if r.body.get("filename"):
        cand = studio_paths.bases(ROOT)[2] / Path(str(r.body["filename"])).name
        if cand.is_file():
            src_file = cand
    if src_file is None and (pd / "source").is_dir():
        for p in sorted((pd / "source").iterdir()):
            if p.is_file() and p.suffix.lower() in (".pdf", ".epub", ".docx", ".txt", ".md", ".html", ".fdx", ".fountain", ".fntn", ".trelby"):
                src_file = p
                break
    if src_file is None and studio_paths.bases(ROOT)[2].is_dir():
        for p in sorted(studio_paths.bases(ROOT)[2].iterdir()):
            if p.is_file() and slugify(p.stem) == slug:
                src_file = p
                break
    if src_file is None:
        raise PlanError(f"Could not find source book file for '{slug}'. Save or upload the book in Step 01 first.")

    import screenplay_import

    # a screenplay saved as .txt / .pdf / .docx is imported word for word too, not unwrapped into prose and rewritten
    script_file = src_file if src_file.suffix.lower() in screenplay_import.SCRIPT_SUFFIXES \
        else screenplay_import.screenplay_text_file(pd, src_file)
    if script_file is not None:
        res = screenplay_import.ingest_script_with_backflow(pd, script_file)
        return {"status": "ok", "slug": slug, **res, "source": src_file.name}

    info = _run_book_ingest_sync(slug, src_file)
    return {"status": "ok", **info, "source": src_file.name}


@route("POST", "/api/redo_audio")
def _redo_audio(r: Request):
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    if not pd.is_dir():
        raise PlanError(f"project not found: {slug}")
    mode = redo_audio.canonical_mode(str(r.body.get("mode") or "dialogue"))
    dialect = (str(r.body.get("dialect") or "").strip().lower()) or None
    narrator_voice = r.body.get("narrator_voice")
    incoming_cast = r.body.get("cast")
    rows = r.body.get("rows")

    # Load existing voice_cast.json, merge incoming cast, and apply dialect mapping
    vc_path = pd / "voice_cast.json"
    vc_data: dict[str, Any] = {}
    if vc_path.is_file():
        try:
            vc_data = json.loads(vc_path.read_text(encoding="utf-8")) or {}
        except Exception:
            vc_data = {}
    merged_cast = dict(vc_data.get("cast") or {})
    if isinstance(incoming_cast, dict):
        for k, v in incoming_cast.items():
            if str(k).strip() and str(v or "").strip():
                merged_cast[str(k).strip()] = str(v).strip()
    if dialect in redo_audio.DIALECT_MAP:
        merged_cast = {k: redo_audio.map_voice_dialect(v, dialect) for k, v in merged_cast.items()}
    vc_data["cast"] = merged_cast
    vc_data["mode"] = mode
    if dialect:
        vc_data["dialect"] = dialect
    vc_path.write_text(json.dumps(vc_data, indent=2), encoding="utf-8")
    film_settings.settle(pd)

    # If audio_shots.csv exists, also reconfigure CSVs non-destructively; otherwise return cleanly
    has_csv = (pd / "audio_shots.csv").is_file() or (pd / "audio_shots.master.csv").is_file()
    if has_csv:
        try:
            res = redo_audio.apply_audio_reconfiguration(
                pd,
                mode=mode,
                narrator_voice=narrator_voice,
                cast=merged_cast or None,
                dialect=dialect,
                rows=rows,
            )
            res["cast"] = merged_cast
            res["dialect"] = dialect or vc_data.get("dialect") or "american"
            res["csv_updated"] = True
            return {"status": "ok", "result": res}
        except Exception as e:
            raise PlanError(str(e)) from e

    return {
        "status": "ok",
        "result": {
            "mode": mode,
            "dialect": dialect or vc_data.get("dialect") or "american",
            "cast": merged_cast,
            "csv_updated": False,
            "note": "Voice cast & dialect saved to voice_cast.json (will apply automatically when audio shots are generated).",
        },
    }


@route("POST", "/api/redo_storyline")
def _redo_storyline(r: Request):
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    scenes = r.body.get("scenes") or []
    changes = detect_scene_changes.detect_changed_scenes(pd)
    return {"status": "ok", "project": slug, "scenes": scenes, "changes": changes}


@route("POST", "/api/gemini_omni_key")
def _gemini_omni_key(r: Request):
    import run_gemini_omni

    key = str(r.body.get("api_key") or "").strip()
    if not key:
        raise PlanError("api_key is required")
    run_gemini_omni.save_gemini_api_key(key)
    return {"saved": True, "configured": True, "sdk_installed": run_gemini_omni.sdk_available()}


@route("POST", "/api/gemini_omni_generate")
def _gemini_omni_generate(r: Request):
    import run_gemini_omni

    prompt = str(r.body.get("prompt") or "").strip()
    if not prompt:
        raise PlanError("prompt is required")
    slug = str(r.body.get("project") or "").strip()
    shot_num = int(r.body.get("shot") or 1)
    duration = int(r.body.get("duration") or 10)
    resolution = str(r.body.get("resolution") or "720p")
    aspect_ratio = str(r.body.get("aspect_ratio") or "16:9")
    previous_interaction_id = (r.body.get("previous_interaction_id") or "").strip() or None
    first_frame = (r.body.get("first_frame") or "").strip() or None
    last_frame = (r.body.get("last_frame") or "").strip() or None
    ref_images = r.body.get("reference_images") or []
    strip_audio = bool(r.body.get("strip_audio"))

    if slug:
        out_dir = pdir(slug, "book") / "videos" / "gemini_omni_12_flash"
    else:
        out_dir = PROJECTS / "prompts" / "gemini_omni" / "videos"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"shot-{shot_num:03d}.mp4"

    try:
        res = run_gemini_omni.generate_omni_video(
            prompt=prompt,
            output_path=out_path,
            aspect_ratio=aspect_ratio,
            duration=duration,
            resolution=resolution,
            first_frame=first_frame,
            last_frame=last_frame,
            reference_images=ref_images,
            strip_audio=strip_audio,
            previous_interaction_id=previous_interaction_id,
        )
    except Exception as e:
        raise PlanError(run_gemini_omni.sanitize_error(e)) from e

    # Persist interaction_id sidecar so conversational turn-by-turn edits work seamlessly
    if res.get("interaction_id"):
        idx_path = out_dir / "interactions.json"
        idx: dict[str, Any] = {}
        if idx_path.is_file():
            try:
                idx = json.loads(idx_path.read_text(encoding="utf-8")) or {}
            except Exception:
                idx = {}
        idx[f"shot-{shot_num:03d}"] = {
            "interaction_id": res["interaction_id"],
            "prompt": prompt,
            "resolution": res["resolution"],
            "duration": res["duration"],
        }
        idx_path.write_text(json.dumps(idx, indent=2), encoding="utf-8")

    return res


@route("POST", "/api/v2_dialogue_save")
def _v2_dialogue_save(r: Request):
    """Save edited dialogue text, voice, emotion, speed, delivery notes, and selected engine to dialogue_lines.json."""
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    dl_path = pd / "dialogue_lines.json"
    existing_doc: dict[str, Any] = {}
    if dl_path.is_file():
        try:
            existing_doc = json.loads(dl_path.read_text(encoding="utf-8")) or {}
        except Exception:
            existing_doc = {}
    raw_existing = existing_doc.get("lines")
    existing: dict[str, Any] = raw_existing if isinstance(raw_existing, dict) else {}
    engine = str(r.body.get("engine") or existing_doc.get("engine") or "").strip()
    incoming = r.body.get("lines")
    if isinstance(incoming, list):
        for item in incoming:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            lid = str(item["id"]).strip()
            raw_prev = existing.get(lid)
            prev: dict[str, Any] = raw_prev if isinstance(raw_prev, dict) else {}
            existing[lid] = {
                **prev,
                "text": str(item.get("text") if "text" in item else prev.get("text", "")).strip(),
                "note": str(item.get("note") if "note" in item else prev.get("note", "")).strip(),
                "voice": str(item.get("voice") if "voice" in item else prev.get("voice", "")).strip(),
                "gemini_voice": str(item.get("gemini_voice") if "gemini_voice" in item else prev.get("gemini_voice", "")).strip(),
                "kokoro_voice": str(item.get("kokoro_voice") if "kokoro_voice" in item else prev.get("kokoro_voice", "")).strip(),
                "kokoro_blend": str(item.get("kokoro_blend") if "kokoro_blend" in item else prev.get("kokoro_blend", "")).strip(),
                "macos_voice": str(item.get("macos_voice") if "macos_voice" in item else prev.get("macos_voice", "")).strip(),
                "qwen_voice": str(item.get("qwen_voice") if "qwen_voice" in item else prev.get("qwen_voice", "")).strip(),
                "persona": str(item.get("persona") if "persona" in item else prev.get("persona", "")).strip(),
                "emotion": str(item.get("emotion") if "emotion" in item else prev.get("emotion", "natural")).strip(),
                "speed": max(0.5, min(1.8, float((item.get("speed") if item.get("speed") is not None else prev.get("speed")) or 1.0))),
            }
    elif isinstance(r.body.get("id"), str) and r.body["id"].strip():
        lid = r.body["id"].strip()
        raw_prev = existing.get(lid)
        prev = raw_prev if isinstance(raw_prev, dict) else {}
        existing[lid] = {
            **prev,
            "text": str(r.body.get("text") if "text" in r.body else prev.get("text", "")).strip(),
            "note": str(r.body.get("note") if "note" in r.body else prev.get("note", "")).strip(),
            "voice": str(r.body.get("voice") if "voice" in r.body else prev.get("voice", "")).strip(),
            "gemini_voice": str(r.body.get("gemini_voice") if "gemini_voice" in r.body else prev.get("gemini_voice", "")).strip(),
            "kokoro_voice": str(r.body.get("kokoro_voice") if "kokoro_voice" in r.body else prev.get("kokoro_voice", "")).strip(),
            "kokoro_blend": str(r.body.get("kokoro_blend") if "kokoro_blend" in r.body else prev.get("kokoro_blend", "")).strip(),
            "macos_voice": str(r.body.get("macos_voice") if "macos_voice" in r.body else prev.get("macos_voice", "")).strip(),
            "qwen_voice": str(r.body.get("qwen_voice") if "qwen_voice" in r.body else prev.get("qwen_voice", "")).strip(),
            "persona": str(r.body.get("persona") if "persona" in r.body else prev.get("persona", "")).strip(),
            "emotion": str(r.body.get("emotion") if "emotion" in r.body else prev.get("emotion", "natural")).strip(),
            "speed": max(0.5, min(1.8, float((r.body.get("speed") if r.body.get("speed") is not None else prev.get("speed")) or 1.0))),
        }
    dl_path.write_text(json.dumps({"engine": engine, "lines": existing}, indent=2), encoding="utf-8")
    return {"status": "ok", "saved": len(existing), "engine": engine}


VOICE_LIBRARY_DIR = PROJECTS / "characters" / "_voice_library"


def _voice_library_load() -> dict:
    """Load the global cross-film character voice library from projects/characters/_voice_library/library.json."""
    lib_file = VOICE_LIBRARY_DIR / "library.json"
    if lib_file.is_file():
        try:
            data = json.loads(lib_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as e:
            log.debug("voice library load failed: %s", e)
    return {}


def _voice_library_save_entry(character: str, entry: dict, src_wav: Path | None = None) -> dict:
    """Persist a character's voice profile and/or baseline WAV to the global cross-film voice library."""
    from datetime import UTC, datetime

    VOICE_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    lib = _voice_library_load()
    key = next((k for k in lib if k.lower() == character.lower()), character)
    cur = dict(lib.get(key) or {})
    cur.update({k: v for k, v in entry.items() if v is not None})
    cur["character"] = key
    cur["updated_at"] = datetime.now(UTC).isoformat()

    safe_char = "".join(c if c.isalnum() else "_" for c in key.lower()).strip("_") or "speaker"
    if src_wav and src_wav.is_file() and src_wav.stat().st_size > 100:
        lib_wav = VOICE_LIBRARY_DIR / f"{safe_char}.wav"
        shutil.copyfile(src_wav, lib_wav)
        cur["wav_file"] = f"{safe_char}.wav"

    lib[key] = cur
    (VOICE_LIBRARY_DIR / "library.json").write_text(json.dumps(lib, indent=2), encoding="utf-8")
    return cur


def _norm_voice_char(name: str) -> str:
    """Normalize a screenplay speaker name by stripping parenthetical tags like (V.O.), (O.S.), (CONT'D)."""
    import re as _re

    return _re.sub(r"\s*\([^)]*\)\s*", " ", str(name or "")).strip().lower()


def _apply_voice_profile_to_character(
    pd: Path,
    slug: str,
    character: str,
    incoming_fields: dict[str, Any],
    *,
    vdata: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int, dict[str, Any]]:
    """Save a character's voice profile into voice_cast.json and propagate it to EVERY dialogue line
    spoken by that character across all scenes (preserving each line's emotion/tone and delivery note)."""
    vc_path = pd / "voice_cast.json"
    if vdata is None:
        vdata = {}
        if vc_path.is_file():
            try:
                vdata = json.loads(vc_path.read_text(encoding="utf-8")) or {}
            except Exception:
                vdata = {}
    raw_cast = vdata.get("cast")
    cast: dict[str, Any] = raw_cast if isinstance(raw_cast, dict) else {}
    raw_profiles = vdata.get("profiles")
    profiles: dict[str, Any] = raw_profiles if isinstance(raw_profiles, dict) else {}

    target_norm = _norm_voice_char(character)
    existing_key = next(
        (k for k in profiles if k.lower() == character.lower() or _norm_voice_char(k) == target_norm),
        character,
    )
    raw_prof = profiles.get(existing_key)
    prof: dict[str, Any] = dict(raw_prof) if isinstance(raw_prof, dict) else {}
    for field in ("gemini_voice", "kokoro_voice", "kokoro_blend", "macos_voice", "qwen_voice", "persona"):
        if field in incoming_fields and incoming_fields[field] is not None:
            prof[field] = str(incoming_fields[field]).strip()
    if incoming_fields.get("speed") is not None:
        try:
            prof["speed"] = max(0.5, min(1.8, float(incoming_fields["speed"])))
        except (TypeError, ValueError):
            pass
    if prof.get("kokoro_voice"):
        cast_key = next(
            (k for k in cast if k.lower() == character.lower() or _norm_voice_char(k) == target_norm),
            character,
        )
        cast[cast_key] = str(prof["kokoro_voice"]).strip()
    profiles[existing_key] = prof
    vdata["cast"] = cast
    vdata["profiles"] = profiles
    vc_path.write_text(json.dumps(vdata, indent=2), encoding="utf-8")

    # Propagate profile to every dialogue line spoken by this character, WITHOUT touching each line's emotion/tone or note
    dl_path = pd / "dialogue_lines.json"
    ddata: dict[str, Any] = {}
    if dl_path.is_file():
        try:
            ddata = json.loads(dl_path.read_text(encoding="utf-8")) or {}
        except Exception:
            ddata = {}
    raw_saved_lines = ddata.get("lines")
    saved_lines: dict[str, Any] = raw_saved_lines if isinstance(raw_saved_lines, dict) else {}

    updated_count = 0
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for sp_file in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sp_file.read_text(encoding="utf-8")) or {}
            except Exception as e:
                log.debug("skipping unreadable scene %s: %s", sp_file.name, e)
                continue
            sc_id = str(sc.get("scene") or sp_file.stem.replace("scene-", ""))
            idx = 0
            for el in sc.get("elements") or []:
                if not isinstance(el, dict) or el.get("type") != "dialogue":
                    continue
                idx += 1
                el_char = str(el.get("character") or "").strip()
                if el_char.lower() != character.lower() and _norm_voice_char(el_char) != target_norm:
                    continue
                lid = f"{sc_id}-{idx:02d}"
                raw_cur = saved_lines.get(lid)
                cur: dict[str, Any] = dict(raw_cur) if isinstance(raw_cur, dict) else {}
                for field in ("gemini_voice", "kokoro_voice", "kokoro_blend", "macos_voice", "qwen_voice", "persona"):
                    if field in prof:
                        cur[field] = prof[field]
                if "speed" in prof:
                    cur["speed"] = prof["speed"]
                if prof.get("kokoro_voice"):
                    cur["voice"] = prof["kokoro_voice"]
                # Preserve per-line emotion/tone and delivery note untouched!
                saved_lines[lid] = cur
                updated_count += 1

    ddata["lines"] = saved_lines
    dl_path.write_text(json.dumps(ddata, indent=2), encoding="utf-8")
    return prof, updated_count, vdata


@route("POST", "/api/v2_voice_profile_apply")
def _v2_voice_profile_apply(r: Request):
    """Save a character's voice profile (voice, blend, persona, speed) for ALL scenes while leaving per-line emotion/tone untouched."""
    slug = str(r.body.get("project") or "").strip()
    character = str(r.body.get("character") or "").strip()
    if not slug or not character:
        raise PlanError("project and character are required")

    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    prof, updated_count, _vdata = _apply_voice_profile_to_character(pd, slug, character, r.body)

    # Also save character voice profile to global cross-film library for future films
    _voice_library_save_entry(character, {**prof, "source_project": slug})
    return {"status": "ok", "character": character, "profile": prof, "updated_lines": updated_count}


@route("POST", "/api/v2_dialogue_upload")
def _v2_dialogue_upload(r: Request):
    """Save a user-uploaded custom audio take (base64 WAV/MP3/M4A/AIFF) for a single dialogue line."""
    import tempfile

    slug = str(r.body.get("project") or "").strip()
    lid = str(r.body.get("id") or "").strip()
    b64 = str(r.body.get("audio_base64") or "").strip()
    filename = str(r.body.get("filename") or "take.wav").strip()
    if not slug or not lid or not b64:
        raise PlanError("project, id, and audio_base64 are required")
    safe_id = "".join(c for c in lid if c.isalnum() or c in "-_")
    if not safe_id:
        raise PlanError("invalid line id")
    from studio_app import upload_validation

    raw, _audio_ext = upload_validation.decode_verified_base64(b64, kind="audio", min_bytes=64)

    pd = pdir(slug, "book")
    out_dir = pd / "audio" / "dialogue"
    out_dir.mkdir(parents=True, exist_ok=True)
    wav_path = out_dir / f"{safe_id}.wav"

    if raw[:4] == b"RIFF":
        wav_path.write_bytes(raw)
    else:
        suffix = Path(filename).suffix or ".mp3"
        afconvert_bin = shutil.which("afconvert")
        ffmpeg_bin = shutil.which("ffmpeg")
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            tf.write(raw)
            tmp_in = Path(tf.name)
        try:
            if afconvert_bin:
                subprocess.run([afconvert_bin, "-f", "WAVE", "-d", "LEI16@24000", str(tmp_in), str(wav_path)], stdin=subprocess.DEVNULL, check=True, timeout=30)
            elif ffmpeg_bin:
                subprocess.run([ffmpeg_bin, "-y", "-i", str(tmp_in), str(wav_path)], stdin=subprocess.DEVNULL, check=True, timeout=30)
            else:
                wav_path.write_bytes(raw)
        finally:
            tmp_in.unlink(missing_ok=True)

    return {"status": "ok", "id": safe_id, "audio_url": f"/file/{slug}/audio/dialogue/{safe_id}.wav"}


@route("POST", "/api/v2_voice_baseline_set")
def _v2_voice_baseline_set(r: Request):
    """Lock a rendered dialogue take or uploaded audio clip as a character's permanent voice baseline (or clear it)."""
    import tempfile

    slug = str(r.body.get("project") or "").strip()
    character = str(r.body.get("character") or "").strip()
    if not slug or not character:
        raise PlanError("project and character are required")

    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    vc_path = pd / "voice_cast.json"
    vdata: dict[str, Any] = {}
    if vc_path.is_file():
        try:
            vdata = json.loads(vc_path.read_text(encoding="utf-8")) or {}
        except Exception:
            vdata = {}
    raw_baselines = vdata.get("baselines")
    baselines: dict[str, Any] = raw_baselines if isinstance(raw_baselines, dict) else {}
    existing_key = next((k for k in baselines if k.lower() == character.lower()), character)

    if r.body.get("clear"):
        old = baselines.pop(existing_key, None)
        if isinstance(old, dict) and old.get("file"):
            try:
                (pd / str(old["file"])).unlink(missing_ok=True)
            except OSError:
                pass
        cleared_list = list(vdata.get("cleared_baselines") or [])
        if existing_key.lower() not in [c.lower() for c in cleared_list]:
            cleared_list.append(existing_key)
        vdata["cleared_baselines"] = cleared_list
        vdata["baselines"] = baselines
        vc_path.write_text(json.dumps(vdata, indent=2), encoding="utf-8")
        return {"status": "ok", "character": existing_key, "cleared": True}

    safe_char = "".join(c if c.isalnum() else "_" for c in character.lower()).strip("_") or "speaker"
    ref_dir = pd / "audio" / "voice_refs"
    ref_dir.mkdir(parents=True, exist_ok=True)
    rel_file = f"audio/voice_refs/{safe_char}.wav"
    dest_wav = pd / rel_file

    from_line = str(r.body.get("from_line_id") or "").strip()
    b64 = str(r.body.get("audio_base64") or "").strip()
    source_label = ""
    sample_text = str(r.body.get("text") or "").strip()

    if from_line:
        safe_id = "".join(c for c in from_line if c.isalnum() or c in "-_")
        src_wav = pd / "audio" / "dialogue" / f"{safe_id}.wav"
        if not src_wav.is_file():
            raise PlanError(f"Line {safe_id} has not been rendered yet — render or play it first.")
        shutil.copyfile(src_wav, dest_wav)
        source_label = safe_id
    elif b64:
        from studio_app import upload_validation

        filename = str(r.body.get("filename") or "baseline.wav").strip()
        raw, _audio_ext = upload_validation.decode_verified_base64(b64, kind="audio", min_bytes=64)
        if raw[:4] == b"RIFF":
            dest_wav.write_bytes(raw)
        else:
            suffix = Path(filename).suffix or ".mp3"
            afconvert_bin = shutil.which("afconvert")
            ffmpeg_bin = shutil.which("ffmpeg")
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
                tf.write(raw)
                tmp_in = Path(tf.name)
            try:
                if afconvert_bin:
                    subprocess.run([afconvert_bin, "-f", "WAVE", "-d", "LEI16@24000", str(tmp_in), str(dest_wav)], stdin=subprocess.DEVNULL, check=True, timeout=30)
                elif ffmpeg_bin:
                    subprocess.run([ffmpeg_bin, "-y", "-i", str(tmp_in), str(dest_wav)], stdin=subprocess.DEVNULL, check=True, timeout=30)
                else:
                    dest_wav.write_bytes(raw)
            finally:
                tmp_in.unlink(missing_ok=True)
        source_label = filename
    else:
        raise PlanError("Provide either from_line_id or audio_base64 to set a character voice baseline.")

    # Collect voice profile settings from the request, falling back to the source line's saved settings
    profile_fields: dict[str, Any] = {}
    if from_line:
        dl_path = pd / "dialogue_lines.json"
        if dl_path.is_file():
            try:
                dl_doc = json.loads(dl_path.read_text(encoding="utf-8")) or {}
                src_line_cfg = (dl_doc.get("lines") or {}).get(from_line)
                if isinstance(src_line_cfg, dict):
                    for fld in ("gemini_voice", "kokoro_voice", "kokoro_blend", "macos_voice", "qwen_voice", "persona", "speed"):
                        if src_line_cfg.get(fld) is not None and src_line_cfg.get(fld) != "":
                            profile_fields[fld] = src_line_cfg[fld]
            except Exception as e:
                log.debug("dialogue_lines.json read for baseline profile failed: %s", e)
    for fld in ("gemini_voice", "kokoro_voice", "kokoro_blend", "macos_voice", "qwen_voice", "persona", "speed"):
        if fld in r.body and r.body[fld] is not None:
            profile_fields[fld] = r.body[fld]

    # Save & automatically propagate the baselined character's voice profile to every line of that character across all scenes
    prof, updated_lines, vdata = _apply_voice_profile_to_character(
        pd, slug, existing_key, profile_fields, vdata=vdata
    )

    # Also persist this baseline WAV & metadata into the global cross-film voice library
    _voice_library_save_entry(
        existing_key,
        {
            **prof,
            "source": source_label,
            "source_project": slug,
            "text": sample_text,
        },
        src_wav=dest_wav,
    )

    baselines[existing_key] = {
        "file": rel_file,
        "source": source_label,
        "text": sample_text,
        "saved_to_library": True,
        "source_project": slug,
        "profile": prof,
    }
    cleared_list = [c for c in (vdata.get("cleared_baselines") or []) if c.lower() != existing_key.lower()]
    vdata["cleared_baselines"] = cleared_list
    vdata["baselines"] = baselines
    vc_path.write_text(json.dumps(vdata, indent=2), encoding="utf-8")
    return {
        "status": "ok",
        "character": existing_key,
        "profile": prof,
        "updated_lines": updated_lines,
        "baseline": {
            "file": rel_file,
            "source": source_label,
            "text": sample_text,
            "saved_to_library": True,
            "source_project": slug,
            "profile": prof,
            "audio_url": f"/file/{slug}/{rel_file}",
        },
    }


def _macos_voice_for_kokoro(voice_id: str, dialect: str = "american") -> str:
    """Map Kokoro voice IDs to distinct built-in macOS speech voices for instant local preview/render."""
    v = (voice_id or "").lower()
    is_uk = v.startswith("b") or dialect == "british"
    is_fem = v.startswith("af_") or v.startswith("bf_")
    if is_uk:
        if is_fem:
            return {"bf_emma": "Serena", "bf_alice": "Kate", "bf_isabella": "Martha", "bf_lily": "Serena"}.get(v, "Serena")
        return {"bm_fable": "Daniel", "bm_george": "Oliver", "bm_lewis": "Arthur", "bm_daniel": "Daniel"}.get(v, "Daniel")
    if is_fem:
        return {"af_bella": "Samantha", "af_sarah": "Allison", "af_nicole": "Ava", "af_heart": "Samantha"}.get(v, "Samantha")
    return {"am_puck": "Alex", "am_michael": "Tom", "am_adam": "Aaron", "am_eric": "Fred", "am_onyx": "Alex"}.get(v, "Samantha" if is_fem else "Alex")


def _gemini_voice_for_kokoro(voice_id: str) -> str:
    """Map Kokoro voice IDs to distinct Gemini prebuilt neural voices."""
    v = (voice_id or "").lower()
    mapping = {
        "am_puck": "Puck",
        "am_michael": "Charon",
        "am_adam": "Fenrir",
        "am_eric": "Orus",
        "am_onyx": "Charon",
        "bm_fable": "Puck",
        "bm_george": "Charon",
        "bm_lewis": "Orus",
        "bm_daniel": "Fenrir",
        "af_bella": "Aoede",
        "af_sarah": "Kore",
        "af_nicole": "Leda",
        "af_heart": "Zephyr",
        "bf_emma": "Aoede",
        "bf_alice": "Kore",
        "bf_isabella": "Leda",
        "bf_lily": "Zephyr",
    }
    if v in mapping:
        return mapping[v]
    return "Aoede" if (v.startswith("af_") or v.startswith("bf_")) else "Puck"


def _write_wav_bytes(wav_path: Path, raw: bytes, sample_rate: int = 24000):
    """Write WAV bytes directly if already RIFF/WAVE, otherwise wrap raw 16-bit mono PCM in a WAV header."""
    import wave

    if raw[:4] == b"RIFF":
        wav_path.write_bytes(raw)
        return
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(raw)


def _render_line_gemini_tts(text: str, voice_id: str, dialect: str, emotion: str, note: str, wav_path: Path, persona: str = "", gemini_voice: str = "", character: str = "", ref_wav_path: Path | None = None, accent_override: str = "") -> str:
    """Render one spoken line with Gemini Neural TTS using a locked voice baseline WAV (if set), deterministic per-character seed & low temperature.

    `accent_override` (e.g. "native Spanish") replaces the English accent, for dubbing into another language.
    """
    import base64
    import hashlib
    import urllib.error
    import urllib.request
    import run_gemini_omni

    api_key = run_gemini_omni.get_gemini_api_key()
    if not api_key:
        raise PlanError("Gemini API key is not configured. Save your key in Step 03 (or ~/.zshrc) first.")

    g_voice = (gemini_voice or "").strip() or _gemini_voice_for_kokoro(voice_id)
    accent = accent_override.strip() or ("British English (RP)" if (voice_id.lower().startswith("b") or dialect == "british") else "American English")

    # Deterministic per-character seed so the same character keeps a consistent vocal timbre across every line & scene
    seed_key = f"{(character or 'speaker').strip().lower()}:{g_voice}:{persona.strip().lower()}:{accent}"
    char_seed = (int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:8], 16) % 2147483646) + 1

    # Structured Director's Notes prompt (keeps vocal identity anchored while honoring per-scene tone/direction)
    profile_desc = persona.strip() if persona.strip() else f"consistent {accent} voice actor"
    tone_desc = emotion if (emotion and emotion != "natural") else "natural, steady"
    has_ref = bool(ref_wav_path and ref_wav_path.is_file() and ref_wav_path.stat().st_size > 100)
    ref_bytes = ref_wav_path.read_bytes() if has_ref and ref_wav_path else b""

    dir_lines = [
        "# AUDIO PROFILE",
        f"Character: {(character or 'Speaker').strip()}",
        f"Voice Identity: {profile_desc}",
        f"Accent: {accent}",
        "",
        "# DIRECTOR'S NOTES",
        f"Maintain the exact same vocal pitch, age, and timbre for {(character or 'Speaker').strip()} across all lines.",
        f"Scene Tone: {tone_desc}",
    ]
    if has_ref:
        dir_lines.insert(6, "Match the exact voice pitch, age, timbre, and cadence of the attached baseline audio reference clip.")
    if note:
        dir_lines.append(f"Delivery Note: {note}")
    dir_lines.extend(["", "# TRANSCRIPT (speak ONLY the line below, nothing else)", text])
    prompt = "\n".join(dir_lines)

    models = ("gemini-2.5-flash-preview-tts", "gemini-3.1-flash-tts-preview", "gemini-3.8-flash-tts")
    last_err = None

    # Path 1: Official google-genai SDK (when installed in this Python environment)
    if run_gemini_omni.sdk_available():
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        # Try with inline baseline audio reference first if available, then fall back to text-only seeded call
        content_variants: list[Any] = []
        if has_ref and ref_bytes:
            content_variants.append([types.Part.from_bytes(data=ref_bytes, mime_type="audio/wav"), prompt])
        content_variants.append(prompt)

        for contents_arg in content_variants:
            used_ref = isinstance(contents_arg, list)
            for model_name in models:
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=contents_arg,
                        config=types.GenerateContentConfig(
                            temperature=0.2,
                            seed=char_seed,
                            response_modalities=["AUDIO"],
                            speech_config=types.SpeechConfig(
                                voice_config=types.VoiceConfig(
                                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=g_voice)
                                )
                            ),
                        ),
                    )
                    for part in getattr(resp, "parts", None) or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            raw = inline.data
                            if isinstance(raw, str):
                                raw = base64.b64decode(raw)
                            _write_wav_bytes(wav_path, raw, sample_rate=24000)
                            ref_tag = "+baseline" if used_ref else ""
                            return f"{g_voice} ({model_name}{ref_tag}, seed={char_seed})"
                except Exception as e:
                    last_err = e
                    continue

    # Path 2: Zero-dependency HTTPS REST fallback (works inside .venv without google-genai installed)
    rest_variants = []
    if has_ref and ref_bytes:
        rest_variants.append((True, [
            {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(ref_bytes).decode("ascii")}},
            {"text": prompt},
        ]))
    rest_variants.append((False, [{"text": prompt}]))

    for used_ref, parts in rest_variants:
        payload = json.dumps({
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.2,
                "seed": char_seed,
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": g_voice}
                    }
                },
            },
        }).encode("utf-8")

        for model_name in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for cand in data.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        inline = part.get("inlineData") or part.get("inline_data") or {}
                        b64 = inline.get("data")
                        if b64:
                            _write_wav_bytes(wav_path, base64.b64decode(b64), sample_rate=24000)
                            ref_tag = "+baseline" if used_ref else ""
                            return f"{g_voice} ({model_name}{ref_tag}, seed={char_seed})"
            except urllib.error.HTTPError as e:
                try:
                    body = e.read().decode("utf-8", errors="ignore")[:300]
                except Exception:
                    body = str(e)
                last_err = RuntimeError(f"HTTP {e.code}: {body}")
                continue
            except Exception as e:
                last_err = e
                continue

    raise PlanError(f"Gemini Neural TTS failed: {run_gemini_omni.sanitize_error(last_err) if last_err else 'no audio returned'}")


def find_kokoro_python() -> str:
    """Return path to a Python executable that has `kokoro` installed (current venv first, then PATH / ~/.zshrc)."""
    import importlib.util
    import os
    import re
    import sys

    if importlib.util.find_spec("kokoro"):
        return sys.executable

    candidates: list[str] = []
    # 1. Check `kokoro` binary on current PATH or paths exported in ~/.zshrc / ~/.zprofile
    search_dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    for prof in (".zshrc", ".zprofile", ".bash_profile", ".bashrc"):
        p = Path.home() / prof
        try:
            if not p.is_file():
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r"(/[^\s:'\"$]+/(?:bin|py3bin))", txt):
                d = m.group(1)
                if d not in search_dirs:
                    search_dirs.append(d)
        except OSError:
            continue

    def _safe_exec(path: Path) -> bool:
        try:
            return path.is_file() and os.access(path, os.X_OK)
        except OSError:
            return False

    for d in search_dirs:
        kb = Path(d) / "kokoro"
        if _safe_exec(kb):
            try:
                first = kb.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
                if first.startswith("#!"):
                    interp = first[2:].strip().split()[0]
                    if _safe_exec(Path(interp)) and interp not in candidates:
                        candidates.append(interp)
            except Exception as e:
                log.debug("kokoro entry read failed for %s: %s", kb, e)
        for pyname in ("python3", "python"):
            pyb = Path(d) / pyname
            if _safe_exec(pyb) and str(pyb) not in candidates:
                candidates.append(str(pyb))

    for extra in ("/Applications/oss-cad-suite/py3bin/python3", "/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
        if _safe_exec(Path(extra)) and extra not in candidates:
            candidates.append(extra)

    for py in candidates:
        if py == sys.executable:
            continue
        try:
            r = subprocess.run(
                [py, "-c", "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('kokoro') else 1)"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=4,
            )
            if r.returncode == 0:
                return py
        except Exception as e:
            log.debug("kokoro probe failed for %s: %s", py, e)
            continue
    return ""


def _render_line_kokoro(text: str, voice_id: str, dialect: str, speed: float, wav_path: Path, blend_voice: str = "") -> str:
    """Render one spoken line locally using Kokoro-82M (in-process if in .venv, else via detected Kokoro Python)."""
    import sys

    py = find_kokoro_python()
    if not py:
        raise PlanError("Kokoro-82M is not installed yet. Click '⬇ Install Kokoro-82M' on the Kokoro card above to install it.")

    base_vid = (voice_id or "").strip() or ("bm_fable" if dialect == "british" else "am_puck")
    blend = (blend_voice or "").strip()
    vid = f"{base_vid},{blend}" if (blend and blend != base_vid) else base_vid
    # Kokoro voice ids start with their language: a/b English, e es, f fr, h hi, i it, j ja, p pt-BR, z zh.
    first = base_vid[:1].lower()
    lang = first if (re.match(r"^[abefhijpz][fm]_", base_vid.lower()) or first == "b") else "a"

    if py == sys.executable:
        import numpy as np
        from kokoro import KPipeline

        pipe = KPipeline(lang_code=lang)
        chunks = []
        for _, _, audio in pipe(text, voice=vid, speed=speed):
            if audio is not None:
                chunks.append(np.asarray(audio, dtype=np.float32))
        if not chunks:
            raise PlanError("Kokoro-82M returned empty audio for this line.")
        pcm = np.clip(np.concatenate(chunks), -1.0, 1.0)
        pcm16 = (pcm * 32767.0).astype(np.int16).tobytes()
        _write_wav_bytes(wav_path, pcm16, sample_rate=24000)
        return vid

    # Subprocess render using the detected external Python where Kokoro is installed
    script = (
        "import sys, wave, numpy as np\n"
        "from kokoro import KPipeline\n"
        "lang, vid, spd, text, out_path = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4], sys.argv[5]\n"
        "pipe = KPipeline(lang_code=lang)\n"
        "chunks = [np.asarray(a, dtype=np.float32) for _, _, a in pipe(text, voice=vid, speed=spd) if a is not None]\n"
        "if not chunks:\n"
        "    raise SystemExit('empty audio')\n"
        "pcm = (np.clip(np.concatenate(chunks), -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()\n"
        "with wave.open(out_path, 'wb') as wf:\n"
        "    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(24000); wf.writeframes(pcm)\n"
    )
    proc = subprocess.run(
        [py, "-c", script, lang, vid, str(speed), text, str(wav_path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0 or not wav_path.is_file():
        err = (proc.stderr or proc.stdout or "Kokoro synthesis failed").strip()[-300:]
        raise PlanError(f"Kokoro-82M render failed: {err}")
    return vid


@route("POST", "/api/v2_install_engine")
def _v2_install_engine(r: Request):
    """User-approved in-app installer for optional local engines/packages into Studio's Python environment."""
    import sys

    engine = str(r.body.get("engine") or "").strip().lower()
    if not r.body.get("approved"):
        raise PlanError("User approval is required before installing packages.")
    pkg_map = {
        "kokoro": ["kokoro", "soundfile"],
        "gemini-sdk": ["google-genai"],
        "huggingface": ["gradio_client", "huggingface_hub"],
        "pillow": ["pillow"],
        "ffmpeg": ["imageio-ffmpeg"],
    }
    pkgs = pkg_map.get(engine)
    if not pkgs:
        raise PlanError(f"Unknown installable engine: {engine}")

    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-U", *pkgs],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "pip install failed").strip()[-400:]
        raise PlanError(f"Could not install {', '.join(pkgs)}: {err}")
    return {"status": "ok", "engine": engine, "packages": pkgs, "installed": True}


def _character_ref_wav(pd: Path, character: str) -> Path | None:
    """The character's locked voice baseline WAV: this film's voice_cast.json first, else the cross-film voice
    library (unless the baseline was cleared for this film). None when there is none."""
    if not character:
        return None
    cleared_set: set[str] = set()
    vc_file = pd / "voice_cast.json"
    if vc_file.is_file():
        try:
            vdoc = json.loads(vc_file.read_text(encoding="utf-8")) or {}
            bmap = vdoc.get("baselines") or {}
            cleared_set = {str(c).lower() for c in (vdoc.get("cleared_baselines") or [])}
            bkey = next((k for k in bmap if k.lower() == character.lower()), "")
            if bkey and isinstance(bmap[bkey], dict) and bmap[bkey].get("file"):
                cand_ref = pd / str(bmap[bkey]["file"])
                if cand_ref.is_file() and cand_ref.stat().st_size > 100:
                    return cand_ref
        except Exception as e:
            log.debug("voice_cast baselines read failed: %s", e)
    if character.lower() in cleared_set:
        return None
    glib = _voice_library_load()
    gkey = next((k for k in glib if k.lower() == character.lower()), "")
    if gkey and isinstance(glib[gkey], dict) and glib[gkey].get("wav_file"):
        cand_lib = VOICE_LIBRARY_DIR / str(glib[gkey]["wav_file"])
        if cand_lib.is_file() and cand_lib.stat().st_size > 100:
            return cand_lib
    return None


def _indextts2_paths() -> tuple[Path, Path] | None:
    """(repo dir, venv python) of the local IndexTTS 2 checkout, or None (see external_tools.find_indextts2)."""
    import external_tools

    return external_tools.find_indextts2()


# One process renders every line of a request: the model (about 4 GB, plus a 0.6B emotion model) loads once.
# argv: job file (JSON {version, model_dir, lines: [{ref, text, out, emo, lang}]}), result file (JSON list, rewritten
# after every line so a crash still reports the lines that were made).
_INDEXTTS2_SCRIPT = (
    "import json, sys\n"
    "spec = json.load(open(sys.argv[1], encoding='utf-8'))\n"
    "md = spec['model_dir']\n"
    "v25 = spec['version'] == '2.5'\n"
    "if v25:\n"
    "    from indextts.infer_v2_5 import IndexTTS2\n"
    "    tts = IndexTTS2(cfg_path=md + '/config.yaml', model_dir=md, use_bf16=True, use_qwen_emo=True)\n"
    "else:\n"
    "    from indextts.infer_v2 import IndexTTS2\n"
    "    tts = IndexTTS2(cfg_path=md + '/config.yaml', model_dir=md, use_fp16=True, use_cuda_kernel=False, use_deepspeed=False)\n"
    "done = []\n"
    "for j in spec['lines']:\n"
    "    kw = dict(spk_audio_prompt=j['ref'], text=j['text'], output_path=j['out'], verbose=False)\n"
    "    if v25:\n"
    "        kw['lang'] = j.get('lang') or 'EN'\n"
    "    if j.get('emo'):\n"
    "        kw.update(use_emo_text=True, emo_text=j['emo'], emo_alpha=0.6, use_random=False)\n"
    "    try:\n"
    "        tts.infer(**kw)\n"
    "        done.append({'out': j['out'], 'ok': True})\n"
    "    except Exception as e:\n"
    "        done.append({'out': j['out'], 'ok': False, 'error': type(e).__name__ + ': ' + str(e)})\n"
    "    json.dump(done, open(sys.argv[2], 'w', encoding='utf-8'))\n"
)
_INDEXTTS2_VRAM_GB = 10.0      # 2.5 in bf16 with its emotion model; the lease frees Ollama / ComfyUI memory if needed


def _indextts2_emo(emotion: str, note: str) -> str:
    """The line's emotion and delivery note as the emotion text IndexTTS reads ("" for a neutral line)."""
    return ", ".join(x for x in ((emotion if emotion and emotion != "natural" else ""), note) if x).strip()


def _render_lines_indextts2(jobs: list[dict[str, Any]], *, timeout: float | None = None) -> list[dict[str, Any]]:
    """Render several lines with IndexTTS in one process. jobs: [{text, ref_wav (Path), emotion, note, wav_path (Path),
    character, lang}]. Returns [{ok, voice_used | error}] in the same order. Raises PlanError if nothing could run."""
    found = _indextts2_paths()
    if not found:
        raise PlanError("IndexTTS 2 is not set up on this computer: set INDEXTTS_DIR, or put an index-tts checkout with its checkpoints/ in .local_ai/index-tts.")
    for j in jobs:
        ref = j.get("ref_wav")
        if ref is None or not Path(ref).is_file():
            raise PlanError(f"IndexTTS 2 clones a voice: lock a baseline voice WAV for {j.get('character') or 'this character'} in Step 15 first.")
    repo, py = found
    import external_tools
    model_dir, version = external_tools.indextts_model_dir(repo)
    if timeout is None:                 # measured on an RTX 5090 Laptop GPU: about 20 s to load, 5-10 s a line
        timeout = 300.0 + 120.0 * len(jobs)
    lines = []
    for j in jobs:
        Path(j["wav_path"]).parent.mkdir(parents=True, exist_ok=True)
        lines.append({"ref": str(Path(j["ref_wav"]).resolve()), "text": j["text"], "out": str(Path(j["wav_path"]).resolve()),
                      "emo": _indextts2_emo(j.get("emotion", ""), j.get("note", "")), "lang": j.get("lang") or "EN"})
    import tempfile
    with gpu_line.turn(f"Recording {len(jobs)} line{'s' if len(jobs) != 1 else ''}", kind="sound", model=f"indextts{version}"):
        try:                                            # free VRAM (Ollama / ComfyUI) the same way the other local engines do
            from local_runners.gpu_lease import acquire_media_lease
            acquire_media_lease(media_vram_gb=_INDEXTTS2_VRAM_GB, model_key=f"indextts{version}")
        except Exception as e:                          # best effort: IndexTTS still runs (more slowly if memory is short)  # noqa: BLE001
            log.debug("IndexTTS GPU lease skipped: %s", e)
        with tempfile.TemporaryDirectory() as td:
            job_file, res_file = Path(td) / "jobs.json", Path(td) / "done.json"
            job_file.write_text(json.dumps({"version": version, "model_dir": str(model_dir), "lines": lines}), encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": str(repo), "PYTHONIOENCODING": "utf-8"}
            try:
                proc = subprocess.run([str(py), "-c", _INDEXTTS2_SCRIPT, str(job_file), str(res_file)], cwd=str(repo), env=env,
                                      stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                      timeout=timeout)
                tail = (proc.stderr or proc.stdout or "").strip()[-300:]
            except subprocess.TimeoutExpired:
                tail = f"IndexTTS took longer than {int(timeout)} s"
            try:
                done = {d["out"]: d for d in json.loads(res_file.read_text(encoding="utf-8"))}
            except (OSError, ValueError):
                done = {}
    if not done:
        raise PlanError(f"IndexTTS 2 render failed: {tail or 'no output'}")
    out = []
    for j, ln in zip(jobs, lines):
        d = done.get(ln["out"])
        wav = Path(j["wav_path"])
        if d and d.get("ok") and wav.is_file() and wav.stat().st_size > 100:
            out.append({"ok": True, "voice_used": f"indextts{version} clone of {Path(j['ref_wav']).name}" + (f" ({ln['emo']})" if ln["emo"] else "")})
        else:
            out.append({"ok": False, "error": (d or {}).get("error") or tail or "not rendered"})
    return out


def _render_line_indextts2(text: str, ref_wav: Path | None, emotion: str, note: str, wav_path: Path, character: str = "", lang: str = "EN") -> str:
    """Render one line locally with IndexTTS: zero-shot clone of the character's baseline WAV, with the line's emotion
    and delivery note steering the performance (emotion-from-text). Several lines: _render_lines_indextts2."""
    res = _render_lines_indextts2([{"text": text, "ref_wav": ref_wav, "emotion": emotion, "note": note, "wav_path": wav_path,
                                    "character": character, "lang": lang}])[0]
    if not res["ok"]:
        raise PlanError(f"IndexTTS 2 render failed: {res['error']}")
    return res["voice_used"]


@route("POST", "/api/v2_dialogue_render")
def _v2_dialogue_render(r: Request):
    """Render one or more dialogue lines to WAV files using the selected engine: gemini-tts, kokoro, indextts2 or macos-say."""
    import tempfile

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    out_dir = pd / "audio" / "dialogue"
    out_dir.mkdir(parents=True, exist_ok=True)

    items = r.body.get("lines")
    if not isinstance(items, list) or not items:
        if r.body.get("id") and r.body.get("text"):
            items = [r.body]
        else:
            raise PlanError("lines (or id + text) required")

    dialect = str(r.body.get("dialect") or "american").strip().lower()
    engine = str(r.body.get("engine") or "macos-say").strip().lower()
    from studio_app import engines as extra_engines, pipeline_engines

    if engine not in ("gemini-tts", "kokoro", "macos-say", "indextts2", *pipeline_engines.VOICE_ENGINES):
        engine = "macos-say"
    if bool(r.body.get("async", False)):                # the engines that load a model for minutes report their progress
        from studio_app import render_jobs

        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(f"dialogue:{slug}", lambda: _v2_dialogue_render(Request(query=r.query, body=sync_body)))
    if engine == "indextts2" and not _indextts2_paths():
        raise PlanError("IndexTTS 2 is not set up on this computer: set INDEXTTS_DIR, or put an index-tts checkout with its checkpoints/ in .local_ai/index-tts.")

    say_bin = shutil.which("say") if engine == "macos-say" else None
    afconvert_bin = shutil.which("afconvert") if engine == "macos-say" else None
    avail = set()
    if engine == "macos-say":
        if not say_bin:
            raise PlanError("Local scratch speech ('say') is unavailable on this machine; choose Gemini Neural TTS or Kokoro-82M.")
        try:
            out = subprocess.check_output([say_bin, "-v", "?"], stdin=subprocess.DEVNULL, text=True, timeout=5)
            for ln in out.splitlines():
                parts = ln.strip().split()
                if parts:
                    avail.add(parts[0])
        except Exception as e:
            log.debug("say -v probe failed: %s", e)

    rendered = []
    indextts_jobs: list[dict[str, Any]] = []
    extra_jobs: list[tuple[str, str, float, dict[str, Any]]] = []      # (line id, voice, speed, job item) for engines.py
    line_texts: dict[str, str] = {}                 # what each line is recorded from (dialogue_record: its text, its shot)
    line_who: dict[str, str] = {}                   # ...and who says it (the lip-sync's speaker, Gemini C2)
    for item in items:
        lid = str(item.get("id") or "").strip()
        character = str(item.get("character") or "").strip()
        raw_text = str(item.get("text") or "").strip()
        if not lid or not raw_text:
            continue
        line_texts["".join(c for c in lid if c.isalnum() or c in "-_")] = raw_text
        line_who["".join(c for c in lid if c.isalnum() or c in "-_")] = character
        import screenplay as _sp_mod
        if _sp_mod.is_stage_direction_only(raw_text, character):
            continue
        text = _sp_mod.strip_stage_directions(raw_text)
        if not text:
            continue
        safe_id = "".join(c for c in lid if c.isalnum() or c in "-_")
        if not safe_id:
            continue
        voice_id = str(item.get("kokoro_voice") or item.get("voice") or "").strip()
        gemini_voice = str(item.get("gemini_voice") or "").strip()
        kokoro_blend = str(item.get("kokoro_blend") or "").strip()
        explicit_macos = str(item.get("macos_voice") or "").strip()
        persona = str(item.get("persona") or "").strip()
        emotion = str(item.get("emotion") or "natural").strip()
        note = str(item.get("note") or "").strip()
        speed = max(0.5, min(1.8, float(item.get("speed") or 1.0)))
        wav_path = out_dir / f"{safe_id}.wav"

        # Check if this character has a locked voice baseline WAV in voice_cast.json or the global cross-film library
        ref_wav = _character_ref_wav(pd, character)
        if engine == "gemini-tts":
            voice_used = _render_line_gemini_tts(text, voice_id, dialect, emotion, note, wav_path, persona=persona, gemini_voice=gemini_voice, character=character, ref_wav_path=ref_wav)
        elif engine == "kokoro":
            voice_used = _render_line_kokoro(text, voice_id, dialect, speed, wav_path, blend_voice=kokoro_blend)
        elif engine == "indextts2":
            if ref_wav is None or not ref_wav.is_file():
                raise PlanError(f"IndexTTS 2 clones a voice: lock a baseline voice WAV for {character or 'this character'} in Step 15 first.")
            indextts_jobs.append({"id": safe_id, "text": text, "ref_wav": ref_wav, "emotion": emotion, "note": note,
                                  "wav_path": wav_path, "character": character, "lang": str(item.get("lang") or "EN")})
            continue                       # rendered together below: the model loads once for all the lines
        elif engine in pipeline_engines.VOICE_ENGINES:
            qwen_voice = str(item.get("qwen_voice") or "").strip() or pipeline_engines.qwen_voice_for(voice_id)
            job = pipeline_engines.voice_item(engine, text, wav_path, voice=qwen_voice, ref=ref_wav, emotion=emotion, note=note)
            extra_jobs.append((safe_id, job.get("voice") or (f"copy of {ref_wav.name}" if ref_wav else "Chatterbox's own voice"), speed, job))
            continue
        else:
            assert say_bin is not None
            rate = int(round(185 * speed))
            mac_voice = explicit_macos or _macos_voice_for_kokoro(voice_id, dialect)
            if avail and mac_voice not in avail:
                if (voice_id.lower().startswith("b") or dialect == "british") and "Daniel" in avail:
                    mac_voice = "Daniel"
                elif "Samantha" in avail:
                    mac_voice = "Samantha"
                else:
                    mac_voice = ""
            with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as tf:
                aiff_path = Path(tf.name)
            try:
                cmd = [say_bin, "-r", str(rate), "-o", str(aiff_path)]
                if mac_voice:
                    cmd.extend(["-v", mac_voice])
                cmd.append(text)
                subprocess.run(cmd, stdin=subprocess.DEVNULL, check=True, timeout=30)
                if afconvert_bin:
                    subprocess.run([afconvert_bin, "-f", "WAVE", "-d", "LEI16@48000", str(aiff_path), str(wav_path)], stdin=subprocess.DEVNULL, check=True, timeout=20)
                else:
                    shutil.copyfile(aiff_path, wav_path)
            finally:
                aiff_path.unlink(missing_ok=True)
            voice_used = mac_voice or "system-default"

        rendered.append({
            "id": safe_id,
            "audio_url": f"/file/{slug}/audio/dialogue/{safe_id}.wav",
            "voice_used": voice_used,
        })

    failed: list[dict[str, str]] = []
    if indextts_jobs:
        for job, res in zip(indextts_jobs, _render_lines_indextts2(indextts_jobs)):
            if res["ok"]:
                rendered.append({"id": job["id"], "audio_url": f"/file/{slug}/audio/dialogue/{job['id']}.wav", "voice_used": res["voice_used"]})
            else:
                failed.append({"id": job["id"], "error": res["error"]})
        if not rendered:
            raise PlanError(f"IndexTTS 2 render failed: {failed[0]['error']}")
    if extra_jobs:
        for (lid, voice_used, speed, job), res in zip(extra_jobs, extra_engines.run(engine, [x[-1] for x in extra_jobs])):
            if res["ok"]:
                pipeline_engines.set_speed(Path(job["out"]), speed)
                rendered.append({"id": lid, "audio_url": f"/file/{slug}/audio/dialogue/{lid}.wav", "voice_used": voice_used})
            else:
                failed.append({"id": lid, "error": res["error"]})
        if not rendered:
            raise PlanError(f"{extra_engines.ENGINES[engine]['label']} render failed: {failed[0]['error']}")

    # Remember the project's chosen TTS engine in dialogue_lines.json so Step 16 reopens with it selected
    if rendered:
        dl_path = pd / "dialogue_lines.json"
        dl_cur: dict[str, Any] = {}
        if dl_path.is_file():
            try:
                dl_cur = json.loads(dl_path.read_text(encoding="utf-8")) or {}
            except Exception:
                dl_cur = {}
        if not isinstance(dl_cur, dict):
            dl_cur = {}
        dl_cur["engine"] = engine
        if dialect:
            dl_cur["dialect"] = dialect
        dl_cur.setdefault("lines", {})
        try:
            dl_path.write_text(json.dumps(dl_cur, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            log.debug("dialogue_lines.json engine save failed: %s", e)

    from studio_app import dialogue_record
    dialogue_record.record(pd, [(x["id"], line_texts.get(x["id"], ""), line_who.get(x["id"], ""))
                                for x in rendered if x["id"] in line_texts])
    out: dict[str, Any] = {"status": "ok", "engine": engine, "rendered": rendered}
    if failed:
        out["failed"] = failed
    return out


_STOCK_FOLEY_PROMPTS = {
    "space_adventure": {
        "starship bridge hum, cockpit console telemetry chimes, and clean sci-fi instrumentation.",
        "starship bridge hum, cockpit console chimes, space ambiance",
    },
    "spaceship_voices": {
        "a low spaceship hum and distant voices in background",
        "low warm spaceship cabin hum with muffled distant crew voices murmuring in the background.",
    },
    "rainy_home": {
        "steady rain pattering on a living room window, individual droplets on glass, and soft distant thunder.",
        "rain pattering on window, warm indoor room ambiance",
    },
    "soft_rain_room": {
        "subtle muffled distant rain outside a quiet cozy room (not hitting the window), gentle soft indoor room tone.",
    },
    "cosmic_storm": {
        "sweeping atmospheric wind gusts, sparkling ice-ring crystal chimes, and deep planetary resonance.",
        "atmospheric wind gusts, shimmering ice particles, planetary rumble",
    },
    "action_launch": {
        "building rocket engine roar, heavy sub-bass ignition rumble, and rising thruster turbine whine.",
        "rockets burning, spaceship hull shaking, heavy ignition rumble",
    },
    "forest_nature": {
        "gentle evening breeze with rhythmic distant night crickets and quiet outdoor air.",
        "evening breeze and gentle outdoor ambient air",
    },
    "silent": {
        "silent (no ambient sfx or foley).",
        "silent",
    },
}


def _parse_custom_foley_layers(prompt: str) -> tuple[list[str], float]:
    """Parse a free-text SFX description into acoustic synthesis layers and a gain multiplier."""
    low = " ".join(str(prompt or "").strip().lower().split())
    if not low:
        return [], 1.0
    if any(w in low for w in ("no sound", "no sfx", "muted", "mute only")) or low in ("silent", "silence", "none", "mute"):
        return ["silent"], 0.0

    # Volume / intensity modifier (ignore "distant" when it only modifies "voices"/"thunder")
    low_no_distant_src = low.replace("distant voices", "").replace("distant voice", "").replace("distant thunder", "")
    gain = 1.0
    if any(w in low_no_distant_src for w in ("very quiet", "barely audible", "whisper", "very subtle", "ultra soft")):
        gain = 0.25
    elif any(w in low_no_distant_src for w in ("subtle", "soft", "quiet", "gentle", "distant", "faint", "muffled", "low volume", "light")):
        gain = 0.38
    elif any(w in low_no_distant_src for w in ("loud", "heavy", "intense", "booming", "roaring", "strong")):
        gain = 1.30

    layers: list[str] = []
    if any(w in low for w in ("fireplace", "hearth", "campfire", "fire", "crackl", "flame", "ember")):
        layers.append("fireplace")
    if any(w in low for w in ("rain", "drizzle", "downpour", "shower", "droplet", "patter")):
        if any(w in low for w in ("window", "glass", "tap", "hitting")) and not any(w in low for w in ("not hitting", "no window", "no glass")):
            layers.append("window_rain")
        else:
            layers.append("soft_rain")
    if any(w in low for w in ("thunder", "lightning")) and "no thunder" not in low:
        layers.append("thunder")
    if any(w in low for w in ("ocean", "wave", "surf", "beach", "sea", "tide")):
        layers.append("ocean")
    if any(w in low for w in ("river", "stream", "brook", "waterfall", "water", "fountain", "splash")):
        layers.append("water_stream")
    if any(w in low for w in ("wind", "breeze", "gust", "howl", "blizzard", "whoosh", "storm")):
        layers.append("wind")
    if any(w in low for w in ("footstep", "footsteps", "walking", "steps", "boots", "gravel", "crunch", "march")):
        layers.append("footsteps")
    if any(w in low for w in ("clock", "tick", "ticking", "watch")):
        layers.append("clock")
    if any(w in low for w in ("heartbeat", "heart beat", "pulse")):
        layers.append("heartbeat")
    if any(w in low for w in ("door", "knock", "creak", "wood")):
        layers.append("door_knock")
    if any(w in low for w in ("cricket", "cicada", "insect", "night")):
        layers.append("crickets")
    if any(w in low for w in ("bird", "birds", "chirp", "songbird", "morning", "forest", "meadow", "park", "garden")):
        layers.append("birds")
    if any(w in low for w in ("chime", "bell", "crystal", "sparkle", "magic", "shimmer", "ice ring", "fairy")):
        layers.append("chimes")
    if any(w in low for w in ("rocket", "launch", "thruster", "ignition", "jet", "explosion", "rumble", "earthquake", "shake")):
        layers.append("rocket_rumble")
    if any(w in low for w in ("spaceship", "starship", "bridge", "cockpit", "engine hum", "reactor", "cabin hum", "ship hum", "low hum", "hull hum")):
        layers.append("cabin_hum")
    if any(w in low for w in ("voice", "voices", "chatter", "murmur", "talking", "crowd", "crew", "intercom", "comms", "pa system")):
        layers.append("distant_voices")
    if any(w in low for w in ("telemetry", "sonar", "radar", "beep", "console")):
        layers.append("telemetry")
    if any(w in low for w in ("room", "indoor", "cozy", "home", "house", "library", "hall", "office", "ambient")):
        layers.append("room_tone")

    if not layers:
        layers.append("warm_ambience")
    return layers, gain


# Longest Step 17 score / foley stem the local synthesisers write (they stream to disk, so length costs only time).
# It was 30 s, so a 90 s film got a 30 s stem that the Step 22 mix looped three times.
_SYNTH_MAX_SECONDS = 600


def _synth_custom_text_foley_wav(wav_path: Path, prompt: str, duration: int = 10) -> list[str]:
    """Synthesize a custom multi-layer stereo foley soundscape directly from the user's text description."""
    import math
    import random
    import struct
    import wave

    sr = 48000
    dur = max(4, min(_SYNTH_MAX_SECONDS, int(duration or 10)))
    n = sr * dur
    layers, gain = _parse_custom_foley_layers(prompt)
    if layers == ["silent"] or gain <= 0.0:
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(n * 4))
        return ["silent"]

    rng = random.Random(hash("custom:" + prompt.strip().lower()) & 0xFFFFFFFF)
    layer_set = set(layers)
    lp1_l = lp1_r = lp2_l = lp2_r = 0.0
    hp_prev_l = hp_prev_r = 0.0
    frames = bytearray()

    # Pre-schedule transient events (crackles, droplets, birds, chimes, footsteps, knocks)
    events: list[tuple[float, str, float, float, float]] = []  # (t, kind, freq, decay, pan)
    if "fireplace" in layer_set:
        for _ in range(int(dur * 7)):
            events.append((rng.uniform(0.1, dur - 0.1), "crackle", rng.uniform(1400.0, 4200.0), rng.uniform(55.0, 120.0), rng.uniform(0.25, 0.75)))
    if "window_rain" in layer_set:
        for _ in range(int(dur * 6)):
            events.append((rng.uniform(0.1, dur - 0.2), "ping", rng.uniform(950.0, 2100.0), rng.uniform(30.0, 55.0), rng.uniform(0.15, 0.85)))
    if "chimes" in layer_set:
        for _ in range(int(dur * 2.5)):
            f = rng.choice([880.0, 1046.5, 1318.5, 1567.98, 2093.0])
            events.append((rng.uniform(0.2, dur - 0.4), "ping", f, rng.uniform(3.0, 6.0), rng.uniform(0.15, 0.85)))
    if "birds" in layer_set:
        for _ in range(int(dur * 1.4)):
            events.append((rng.uniform(0.3, dur - 0.4), "bird", rng.uniform(2200.0, 3600.0), 14.0, rng.uniform(0.1, 0.9)))
    if "footsteps" in layer_set:
        t_step = 0.35
        side = 0
        while t_step < dur - 0.3:
            events.append((t_step, "step", rng.uniform(110.0, 165.0), 26.0, 0.42 if side % 2 == 0 else 0.58))
            t_step += rng.uniform(0.46, 0.56)
            side += 1
    if "clock" in layer_set:
        t_ck = 0.25
        tick_i = 0
        while t_ck < dur - 0.15:
            events.append((t_ck, "tick", 1950.0 if tick_i % 2 == 0 else 1550.0, 95.0, 0.5))
            t_ck += 0.5
            tick_i += 1
    if "door_knock" in layer_set:
        for kt in (0.7, 1.05, 1.4, dur * 0.6, dur * 0.6 + 0.35):
            if kt < dur - 0.2:
                events.append((kt, "step", 155.0, 32.0, 0.5))
    events.sort(key=lambda x: x[0])
    ev_idx = 0
    active: list[tuple[float, str, float, float, float]] = []

    # Pre-schedule muffled distant conversational utterances (natural phrases + pauses, 3 distinct speakers)
    # Each phrase: (t_start, t_end, base_f0, syl_rate, pan, amp, formant_f)
    voice_phrases: list[tuple[float, float, float, float, float, float, float]] = []
    if "distant_voices" in layer_set:
        speakers = [
            (118.0, 4.2, 0.28, 0.13, 540.0),   # Low male voice softly left
            (196.0, 4.9, 0.72, 0.11, 760.0),   # Soft female voice softly right
            (138.0, 3.8, 0.48, 0.09, 620.0),   # Distant corridor voice center
        ]
        for sp_idx, (f0, srate, span, samp, ff) in enumerate(speakers):
            cursor = 0.35 + sp_idx * 0.85 + rng.uniform(0.0, 0.45)
            while cursor < dur - 0.6:
                plen = rng.uniform(0.9, 2.3)
                voice_phrases.append((cursor, min(dur - 0.2, cursor + plen), f0 * rng.uniform(0.94, 1.06), srate * rng.uniform(0.9, 1.12), span, samp, ff))
                cursor += plen + rng.uniform(0.7, 2.1)
    v_lp_l = v_lp_r = v_lp2_l = v_lp2_r = 0.0

    norm_scale = gain / math.sqrt(max(1, len(layer_set)))
    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.5) * min(1.0, (dur - t) / 0.5)
        sig_l = sig_r = 0.0

        while ev_idx < len(events) and events[ev_idx][0] <= t:
            active.append(events[ev_idx])
            ev_idx += 1

        nl, nr = rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)
        lp1_l = lp1_l * 0.84 + nl * 0.16
        lp1_r = lp1_r * 0.84 + nr * 0.16
        lp2_l = lp2_l * 0.92 + lp1_l * 0.08
        lp2_r = lp2_r * 0.92 + lp1_r * 0.08
        hp_l = nl - hp_prev_l
        hp_r = nr - hp_prev_r
        hp_prev_l, hp_prev_r = nl, nr

        if "soft_rain" in layer_set:
            sig_l += lp1_l * 0.16
            sig_r += lp1_r * 0.16
        if "window_rain" in layer_set:
            sig_l += (lp1_l * 0.34 + hp_l * 0.02)
            sig_r += (lp1_r * 0.34 + hp_r * 0.02)
        if "thunder" in layer_set:
            th = 0.20 * max(0.0, math.sin(2 * math.pi * 0.13 * t - 0.9)) * (lp2_l * 1.4 + 0.5 * math.sin(2 * math.pi * 46.0 * t))
            sig_l += th
            sig_r += th * 0.92
        if "fireplace" in layer_set:
            flick = 0.75 + 0.25 * math.sin(2 * math.pi * 0.7 * t)
            sig_l += lp2_l * 0.35 * flick
            sig_r += lp2_r * 0.35 * flick
        if "ocean" in layer_set:
            wave_env = 0.18 + 0.42 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.16 * t)) ** 2
            sig_l += lp1_l * wave_env
            sig_r += lp1_r * wave_env * 0.94
        if "water_stream" in layer_set:
            babble = 0.22 + 0.08 * math.sin(2 * math.pi * 1.3 * t)
            sig_l += lp1_l * babble
            sig_r += lp1_r * babble
        if "wind" in layer_set:
            sw = 0.25 + 0.25 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.21 * t))
            wh = 0.07 * sw * math.sin(2 * math.pi * (290.0 + 70.0 * math.sin(2 * math.pi * 0.14 * t)) * t)
            sig_l += lp1_l * sw + wh * 0.8
            sig_r += lp1_r * sw + wh * 1.1
        if "crickets" in layer_set:
            gate = 1.0 if (t % 0.9) < 0.26 else 0.0
            pulse = 0.5 + 0.5 * math.sin(2 * math.pi * 24.0 * t)
            cr = 0.09 * gate * pulse * math.sin(2 * math.pi * 4100.0 * t)
            sig_l += cr * 0.65
            sig_r += cr * 1.05
        if "heartbeat" in layer_set:
            hb_t = t % 0.95
            lub = 0.32 * math.exp(-hb_t * 22.0) * math.sin(2 * math.pi * 58.0 * hb_t)
            dub = 0.22 * math.exp(-max(0.0, hb_t - 0.22) * 26.0) * math.sin(2 * math.pi * 50.0 * max(0.0, hb_t - 0.22)) if hb_t > 0.22 else 0.0
            sig_l += lub + dub
            sig_r += lub + dub
        if "rocket_rumble" in layer_set:
            ramp = min(1.0, 0.3 + 0.7 * (t / dur))
            sig_l += lp2_l * 0.72 * ramp + 0.22 * ramp * math.sin(2 * math.pi * 42.0 * t)
            sig_r += lp2_r * 0.72 * ramp + 0.22 * ramp * math.sin(2 * math.pi * 42.0 * t)
        if "cabin_hum" in layer_set:
            # Deep smooth warm spaceship hull/reactor hum + soft ventilation air (zero beeps)
            lfo = 0.88 + 0.12 * math.sin(2 * math.pi * 0.17 * t)
            hum = (
                0.22 * math.sin(2 * math.pi * 55.0 * t)
                + 0.12 * math.sin(2 * math.pi * 82.41 * t)
                + 0.06 * math.sin(2 * math.pi * 110.0 * t)
            ) * lfo
            sig_l += hum + lp2_l * 0.16
            sig_r += hum * 0.96 + lp2_r * 0.16
        if "distant_voices" in layer_set:
            vl_raw = vr_raw = 0.0
            for vt0, vt1, vf0, vsrate, vpan, vamp, vff in voice_phrases:
                if vt0 <= t <= vt1:
                    dt_v = t - vt0
                    plen_v = max(0.2, vt1 - vt0)
                    phr_env = min(1.0, dt_v / 0.12) * min(1.0, (vt1 - t) / 0.18)
                    # Natural syllable cadence with slight vowel variation
                    syl_phase = dt_v * vsrate
                    syl_env = max(0.0, math.sin(math.pi * (syl_phase % 1.0))) ** 1.6
                    # Gentle pitch contour (slight rise/fall over each phrase)
                    pitch = vf0 * (1.0 + 0.09 * math.sin(2 * math.pi * (dt_v / plen_v) * 1.2) + 0.03 * math.sin(2 * math.pi * 5.2 * dt_v))
                    # Soft vocal-tract formant harmonic blend + faint whispered consonant air
                    voiced = (
                        0.45 * math.sin(2 * math.pi * pitch * t)
                        + 0.35 * math.sin(2 * math.pi * (pitch * 2.0) * t)
                        + 0.28 * math.sin(2 * math.pi * vff * t) * math.sin(2 * math.pi * pitch * t)
                        + 0.14 * lp1_l * (0.5 + 0.5 * math.sin(2 * math.pi * 11.0 * dt_v))
                    )
                    v_sig = vamp * phr_env * syl_env * voiced
                    vl_raw += v_sig * (1.0 - vpan)
                    vr_raw += v_sig * vpan
            # Double low-pass muffle so voices sit smoothly behind walls / in the distance
            v_lp_l = v_lp_l * 0.78 + vl_raw * 0.22
            v_lp_r = v_lp_r * 0.78 + vr_raw * 0.22
            v_lp2_l = v_lp2_l * 0.72 + v_lp_l * 0.28
            v_lp2_r = v_lp2_r * 0.72 + v_lp_r * 0.28
            sig_l += v_lp2_l * 1.45
            sig_r += v_lp2_r * 1.45
        if "telemetry" in layer_set:
            cyc = t % 1.8
            if 0.25 < cyc < 0.38:
                be = math.sin(math.pi * (cyc - 0.25) / 0.13)
                bp = 0.14 * be * math.sin(2 * math.pi * 987.77 * t)
                sig_l += bp * 0.7
                sig_r += bp
        if "room_tone" in layer_set or "warm_ambience" in layer_set:
            sig_l += lp2_l * 0.10
            sig_r += lp2_r * 0.10

        if active:
            keep = []
            for st_t, ekind, efreq, edec, epan in active:
                dt = t - st_t
                if dt < 0.55:
                    if ekind == "crackle":
                        v = 0.18 * math.exp(-dt * edec) * (nl if epan < 0.5 else nr)
                    elif ekind == "bird":
                        chirp_f = efreq + 650.0 * math.sin(2 * math.pi * 16.0 * dt)
                        v = 0.10 * math.exp(-dt * edec) * math.sin(2 * math.pi * chirp_f * dt)
                    elif ekind == "step":
                        v = 0.26 * math.exp(-dt * edec) * (0.6 * math.sin(2 * math.pi * efreq * dt) + 0.4 * lp1_l)
                    elif ekind == "tick":
                        v = 0.14 * math.exp(-dt * edec) * math.sin(2 * math.pi * efreq * dt)
                    else:
                        v = 0.11 * math.exp(-dt * edec) * math.sin(2 * math.pi * efreq * dt)
                    sig_l += v * (1.0 - epan)
                    sig_r += v * epan
                    keep.append((st_t, ekind, efreq, edec, epan))
            active = keep

        sig_l = max(-0.95, min(0.95, sig_l * norm_scale * env))
        sig_r = max(-0.95, min(0.95, sig_r * norm_scale * env))
        frames.extend(struct.pack("<hh", int(sig_l * 32767), int(sig_r * 32767)))

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return layers


def _synth_foley_wav(wav_path: Path, prompt: str, preset: str, duration: int = 10) -> list[str]:
    """Synthesize a distinct stereo foley soundscape. Custom user text overrides the pulldown preset."""
    import math
    import random
    import struct
    import wave

    sr = 48000
    dur = max(4, min(_SYNTH_MAX_SECONDS, int(duration or 10)))
    n = sr * dur
    mode = (preset or "silent").strip().lower()
    clean_prompt = " ".join(str(prompt or "").strip().lower().split())

    # Custom text overrides the pulldown whenever mode=="custom" OR user typed non-stock custom text
    if mode == "spaceship_voices":
        return _synth_custom_text_foley_wav(wav_path, prompt or "a low spaceship hum and distant voices in background", dur)
    if mode.startswith(("story_", "lib_")):
        eff_p = prompt.strip()
        if not eff_p and mode.startswith("lib_"):
            found_lib = next((x for x in _sfx_library_load() if x.get("id") == mode), None)
            if found_lib:
                eff_p = str(found_lib.get("prompt") or "")
        return _synth_custom_text_foley_wav(wav_path, eff_p or mode.replace("_", " "), dur)
    stock_set = _STOCK_FOLEY_PROMPTS.get(mode, set())
    if mode == "custom" or (clean_prompt and mode not in ("silent", "none", "mute") and clean_prompt not in stock_set):
        return _synth_custom_text_foley_wav(wav_path, prompt, dur)

    if mode in ("silent", "none", "mute"):
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(n * 4))
        return ["silent"]
    rng = random.Random(hash(mode + ":" + prompt) & 0xFFFFFFFF)

    lp1_l = lp1_r = lp2_l = lp2_r = 0.0
    frames = bytearray()

    # Pre-generate random droplet / crackle / crystal event timestamps so each preset has rich, distinct texture
    events = sorted(rng.uniform(0.2, dur - 0.3) for _ in range(int(dur * 6)))
    ev_idx = 0
    active_pings: list[tuple[float, float, float, float]] = []  # (start_t, freq, decay, pan)

    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.6) * min(1.0, (dur - t) / 0.6)
        sig_l = sig_r = 0.0

        while ev_idx < len(events) and events[ev_idx] <= t:
            et = events[ev_idx]
            ev_idx += 1
            if mode == "rainy_home":
                # Water droplets on glass + occasional soft hearth pop
                active_pings.append((et, rng.uniform(900.0, 2200.0), rng.uniform(28.0, 55.0), rng.uniform(0.15, 0.85)))
            elif mode == "cosmic_storm":
                # Sparkling ice-ring crystal chimes
                f = rng.choice([1046.5, 1318.5, 1567.98, 2093.0, 2637.02])
                active_pings.append((et, f, rng.uniform(3.5, 7.0), rng.uniform(0.1, 0.9)))
            elif mode == "forest_nature":
                # Cricket chirps
                active_pings.append((et, rng.uniform(3800.0, 4400.0), 18.0, rng.uniform(0.1, 0.9)))

        if mode == "rainy_home":
            # Steady warm rain patter (filtered stereo noise) + soft distant thunder swell + glass droplets
            nl, nr = rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)
            lp1_l = lp1_l * 0.72 + nl * 0.28
            lp1_r = lp1_r * 0.72 + nr * 0.28
            thunder = 0.14 * max(0.0, math.sin(2 * math.pi * 0.11 * t - 1.0)) * (math.sin(2 * math.pi * 44.0 * t) + 0.6 * math.sin(2 * math.pi * 58.0 * t))
            sig_l += lp1_l * 0.42 + thunder
            sig_r += lp1_r * 0.42 + thunder * 0.92
        elif mode == "soft_rain_room":
            # Exact same warm stereo rain as rainy_home, slightly muffled and much lower volume (zero glass taps, zero sine tones/beeps)
            nl, nr = rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)
            lp1_l = lp1_l * 0.80 + nl * 0.20
            lp1_r = lp1_r * 0.80 + nr * 0.20
            sig_l += lp1_l * 0.095
            sig_r += lp1_r * 0.095
        elif mode == "cosmic_storm":
            # Sweeping stereo howling wind (LFO-modulated resonant noise) + deep planetary sub-drone + ice chimes
            nl, nr = rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)
            sweep = 0.06 + 0.14 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.18 * t))
            lp1_l = lp1_l * (1.0 - sweep) + nl * sweep
            lp1_r = lp1_r * (1.0 - sweep) + nr * sweep
            wind_whistle = 0.12 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.22 * t)) * math.sin(2 * math.pi * (310.0 + 95.0 * math.sin(2 * math.pi * 0.14 * t)) * t)
            sub = 0.14 * math.sin(2 * math.pi * 52.0 * t)
            sig_l += lp1_l * 0.55 + wind_whistle * 0.7 + sub
            sig_r += lp1_r * 0.55 + wind_whistle * 1.1 + sub
        elif mode == "action_launch":
            # Building rocket roar (heavy low-passed rumble + rising turbine whine + ignition crackle)
            ramp = min(1.0, 0.25 + 0.75 * (t / dur))
            nl, nr = rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)
            lp1_l = lp1_l * 0.91 + nl * 0.09
            lp1_r = lp1_r * 0.91 + nr * 0.09
            lp2_l = lp2_l * 0.85 + lp1_l * 0.15
            lp2_r = lp2_r * 0.85 + lp1_r * 0.15
            roar = 0.75 * ramp
            turbine = 0.10 * ramp * math.sin(2 * math.pi * (120.0 + 380.0 * (t / dur)) * t)
            sub = 0.28 * ramp * math.sin(2 * math.pi * (36.0 + 18.0 * ramp) * t)
            sig_l += lp2_l * roar + sub + turbine * 0.9
            sig_r += lp2_r * roar + sub + turbine * 1.1
        elif mode == "forest_nature":
            # Gentle evening breeze + rhythmic cricket chorus
            nl, nr = rng.uniform(-1.0, 1.0), rng.uniform(-1.0, 1.0)
            lp1_l = lp1_l * 0.95 + nl * 0.05
            lp1_r = lp1_r * 0.95 + nr * 0.05
            breeze = 0.25 + 0.15 * math.sin(2 * math.pi * 0.15 * t)
            chirp_gate = 1.0 if (t % 0.9) < 0.28 else 0.0
            chirp_pulse = 0.5 + 0.5 * math.sin(2 * math.pi * 24.0 * t)
            crickets = 0.11 * chirp_gate * chirp_pulse * math.sin(2 * math.pi * 4150.0 * t)
            sig_l += lp1_l * breeze + crickets * 0.6
            sig_r += lp1_r * breeze + crickets * 1.1
        else:
            # space_adventure: Clean starship bridge hum + dual-tone sonar/telemetry chimes (NO rain)
            lfo = 0.82 + 0.18 * math.sin(2 * math.pi * 0.35 * t)
            hum = (0.20 * math.sin(2 * math.pi * 65.41 * t) + 0.11 * math.sin(2 * math.pi * 98.0 * t) + 0.05 * math.sin(2 * math.pi * 130.81 * t)) * lfo
            sig_l += hum
            sig_r += hum * 0.94
            cyc = t % 1.8
            if 0.25 < cyc < 0.40:
                be = math.sin(math.pi * (cyc - 0.25) / 0.15)
                f = [784.0, 987.77, 1174.66][int(t / 1.8) % 3]
                bp = 0.18 * be * math.sin(2 * math.pi * f * t)
                sig_l += bp * 0.65
                sig_r += bp
            elif 0.44 < cyc < 0.54:
                be = math.sin(math.pi * (cyc - 0.44) / 0.10)
                bp = 0.13 * be * math.sin(2 * math.pi * 1567.98 * t)
                sig_l += bp
                sig_r += bp * 0.65

        # Mix active transient pings (droplets / crystal chimes)
        if active_pings:
            keep = []
            for st, f, dec, pan in active_pings:
                dt = t - st
                if dt < 0.7:
                    amp = 0.11 * math.exp(-dt * dec)
                    v = amp * math.sin(2 * math.pi * f * dt)
                    sig_l += v * (1.0 - pan)
                    sig_r += v * pan
                    keep.append((st, f, dec, pan))
            active_pings = keep

        sig_l = max(-0.95, min(0.95, sig_l * env))
        sig_r = max(-0.95, min(0.95, sig_r * env))
        frames.extend(struct.pack("<hh", int(sig_l * 32767), int(sig_r * 32767)))

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return [mode]


def _synth_score_wav(wav_path: Path, mood: str, duration: int = 12):
    """Synthesize a distinctly orchestrated stereo score preview per mood (tempo, rhythm, instruments, and harmony)."""
    import math
    import struct
    import wave

    sr = 48000
    dur = max(6, min(_SYNTH_MAX_SECONDS, int(duration or 12)))
    n = sr * dur
    m = (mood or "wonder").strip().lower()
    if m in ("none", "silent", "mute"):
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(n * 4))
        return
    import array
    import random

    rng = random.Random(hash("score:" + m) & 0xFFFFFFFF)
    pcm = array.array("h", [0]) * (n * 2)
    lp_l = lp_r = 0.0
    brush_lp = 0.0
    two_pi = 2.0 * math.pi

    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.7) * min(1.0, (dur - t) / 0.9)
        sig_l = sig_r = 0.0

        if m == "noir":
            # Smoky 1940s jazz noir (72 BPM, 8-bar evolving progression — warm upright bass, Rhodes chords,
            # subtle brushed ride, and lyrical muted flugelhorn with proper phase-modulated vibrato).
            noir_bars = [
                (73.42, (174.61, 220.00, 261.63, 329.63), (293.66, 329.63, 349.23, 329.63)),  # Dm9
                (98.00, (174.61, 220.00, 246.94, 329.63), (329.63, 293.66, 261.63, 246.94)),  # G13
                (65.41, (164.81, 196.00, 246.94, 293.66), (261.63, 293.66, 329.63, 293.66)),  # Cmaj9
                (55.00, (155.56, 196.00, 220.00, 261.63), (246.94, 220.00, 207.65, 220.00)),  # A7b9
                (73.42, (174.61, 220.00, 261.63, 329.63), (349.23, 329.63, 293.66, 261.63)),  # Dm9
                (58.27, (155.56, 196.00, 233.08, 293.66), (293.66, 261.63, 233.08, 220.00)),  # Bb9
                (82.41, (164.81, 196.00, 233.08, 293.66), (261.63, 246.94, 220.00, 196.00)),  # Em7b5
                (55.00, (155.56, 196.00, 233.08, 277.18), (220.00, 246.94, 261.63, 220.00)),  # A7alt
            ]
            beat_dur = 60.0 / 72.0  # 0.8333s per quarter note
            bar_dur = beat_dur * 4.0
            bar_idx = int(t / bar_dur) % len(noir_bars)
            bar_t = t % bar_dur
            root_f, chord_fs, mel_fs = noir_bars[bar_idx]

            # Warm acoustic upright bass (soft attack, woody fundamental + muted 2nd harmonic)
            beat_idx = int(bar_t / beat_dur) % 4
            bt = bar_t % beat_dur
            walk_mult = (1.0, 1.189, 1.335, 1.498)[beat_idx]
            bf = root_f * walk_mult
            bass_env = min(1.0, bt / 0.025) * math.exp(-bt * 2.1)
            bass = 0.24 * bass_env * (
                math.sin(two_pi * bf * t)
                + 0.30 * math.sin(two_pi * bf * 2.0 * t)
                + 0.10 * math.sin(two_pi * bf * 3.0 * t)
            )

            # Warm smoky Rhodes chord voicing (soft attack on bar 1 & beat 3)
            ch_t = bar_t % (beat_dur * 2.0)
            ch_env = min(1.0, ch_t / 0.06) * math.exp(-ch_t * 0.65)
            pad_l = pad_r = 0.0
            for ci_n, cf in enumerate(chord_fs):
                ph = two_pi * cf * t
                voice_v = math.sin(ph) + 0.18 * math.sin(ph * 2.0) * math.exp(-ch_t * 2.5)
                if ci_n % 2 == 0:
                    pad_l += voice_v * 0.065
                    pad_r += voice_v * 0.048
                else:
                    pad_l += voice_v * 0.048
                    pad_r += voice_v * 0.065
            pad_l *= ch_env
            pad_r *= ch_env

            # Muted jazz brass / flugelhorn slow legato phrase (proper phase-modulated vibrato, zero FM chirp)
            phr_dur = beat_dur * 2.0
            phr_idx = int(bar_t / phr_dur) % 2
            pt = bar_t % phr_dur
            hf = mel_fs[(bar_idx + phr_idx) % len(mel_fs)]
            h_env = min(1.0, pt / 0.18) * math.exp(-max(0.0, pt - 0.35) * 0.95) * (0.85 if phr_idx == 0 else 0.55)
            h_phase = two_pi * hf * t + 0.08 * math.sin(two_pi * 4.6 * t)
            horn = 0.11 * h_env * (
                math.sin(h_phase)
                + 0.42 * math.sin(2.0 * h_phase)
                + 0.18 * math.sin(3.0 * h_phase)
                + 0.07 * math.sin(4.0 * h_phase)
            )

            # Subtle brushed jazz snare/ride swish (very gentle warm air)
            sw_env = math.exp(-((bt) * 6.0)) * 0.5 + math.exp(-(max(0.0, bt - beat_dur * 0.66) * 9.0)) * 0.35
            raw_n = rng.uniform(-1.0, 1.0)
            brush_lp = brush_lp * 0.72 + raw_n * 0.28
            brush = (raw_n - brush_lp) * 0.022 * sw_env

            raw_l = bass + pad_l + horn * 0.85 + brush * 0.7
            raw_r = bass * 0.96 + pad_r + horn * 1.15 + brush * 1.1
            # Warm 1-pole low-pass filter (~3.2 kHz warmth) to eliminate any digital harshness
            lp_l = lp_l * 0.65 + raw_l * 0.35
            lp_r = lp_r * 0.65 + raw_r * 0.35
            sig_l = lp_l
            sig_r = lp_r

        elif m == "thriller":
            # Tense 132 BPM pulsing bass ostinato + tight rhythmic clockwork tick + suspended minor tension
            pulse_t = (t * 4.4) % 1.0
            root = [65.41, 65.41, 61.74, 58.27][int(t / 2.0) % 4]
            ost = 0.26 * math.exp(-pulse_t * 7.5) * (math.sin(two_pi * root * t) + 0.5 * math.sin(two_pi * root * 2.0 * t))
            tick_t = (t * 2.2) % 1.0
            tick = 0.08 * math.exp(-tick_t * 38.0) * math.sin(two_pi * 1760.0 * t)
            sw = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(two_pi * 0.18 * t))
            tens = 0.10 * sw * (math.sin(two_pi * 261.63 * t) + 0.85 * math.sin(two_pi * 277.18 * t))
            sig_l = ost + tick * 1.1 + tens * 0.85
            sig_r = ost * 0.95 + tick * 0.7 + tens * 1.15

        elif m == "drama":
            # Emotional cello + gentle piano arpeggios in D minor -> Bb -> F -> C
            drama_chords = [
                (73.42, 146.83, 220.00, 293.66, 349.23),
                (58.27, 116.54, 174.61, 233.08, 293.66),
                (87.31, 174.61, 220.00, 261.63, 349.23),
                (65.41, 130.81, 196.00, 261.63, 329.63),
            ]
            ci = int(t / 2.4) % len(drama_chords)
            ch = drama_chords[ci]
            v_mod = 0.07 * math.sin(two_pi * 4.8 * t)
            cello = 0.20 * (math.sin(two_pi * ch[0] * t + v_mod) + 0.45 * math.sin(two_pi * ch[1] * t + v_mod))
            p_step = int(t / 0.6) % 4
            pt = t % 0.6
            pf = ch[1 + p_step]
            piano = 0.16 * min(1.0, pt / 0.015) * math.exp(-pt * 3.8) * (math.sin(two_pi * pf * t) + 0.3 * math.sin(two_pi * pf * 2.0 * t))
            sig_l = cello * 1.05 + piano * 0.85
            sig_r = cello * 0.95 + piano * 1.10

        elif m == "horror":
            # Deep sub-bass dread drone + dissonant detuned tritone cluster + sparse eerie metallic hit
            sub = 0.24 * math.sin(two_pi * 41.20 * t) + 0.14 * math.sin(two_pi * 43.65 * t)
            w_mod = 0.35 * math.sin(two_pi * 0.31 * t)
            cluster = 0.10 * (0.4 + 0.6 * math.sin(two_pi * 0.14 * t)) * (
                math.sin(two_pi * 220.0 * t + w_mod)
                + math.sin(two_pi * 233.08 * t)
                + 0.8 * math.sin(two_pi * 311.13 * t)
            )
            hit_t = t % 3.7
            hit = 0.18 * math.exp(-hit_t * 2.1) * (math.sin(two_pi * 523.25 * t) + 0.6 * math.sin(two_pi * 740.0 * t))
            sig_l = sub + cluster * 1.15 + hit * 0.65
            sig_r = sub + cluster * 0.80 + hit * 1.20

        elif m == "action":
            # Driving 136 BPM percussive hits + aggressive low brass fifths + rapid 16th-note pulse
            act_chords = [(82.41, 123.47, 164.81), (73.42, 110.0, 146.83), (98.0, 146.83, 196.0), (87.31, 130.81, 174.61)]
            ch = act_chords[int(t / 1.76) % len(act_chords)]
            p16 = (t * 4.53) % 1.0
            ost = 0.28 * math.exp(-p16 * 8.0) * (math.sin(two_pi * ch[0] * t) + 0.55 * math.sin(two_pi * ch[1] * t))
            kick_t = t % 0.44
            kick = 0.30 * math.exp(-kick_t * 14.0) * math.sin(two_pi * (80.0 - 40.0 * min(1.0, kick_t * 12.0)) * kick_t)
            stab_t = t % 1.76
            stab = 0.16 * math.exp(-stab_t * 3.0) * (math.sin(two_pi * ch[2] * t) + 0.5 * math.sin(two_pi * ch[2] * 1.5 * t))
            sig_l = ost + kick + stab * 0.9
            sig_r = ost * 0.95 + kick + stab * 1.1

        elif m == "comedy":
            # Bouncy jaunty pizzicato bass + staccato woodwind/marimba melody
            mel = [392.0, 440.0, 493.88, 523.25, 493.88, 440.0, 392.0, 329.63, 349.23, 392.0, 440.0, 392.0]
            bass = [130.81, 196.0, 146.83, 196.0, 164.81, 196.0]
            step = int(t * 4.2)
            st = (t * 4.2) - step
            mf = mel[step % len(mel)]
            bf = bass[(step // 2) % len(bass)]
            marimba = 0.21 * math.exp(-st * 12.0) * (math.sin(two_pi * mf * t) + 0.25 * math.sin(two_pi * mf * 4.0 * t))
            bt = (t * 2.1) % 1.0
            pizz = 0.24 * math.exp(-bt * 9.5) * math.sin(two_pi * bf * t)
            pan = 0.35 + 0.3 * (step % 2)
            sig_l = pizz + marimba * (1.0 - pan)
            sig_r = pizz + marimba * pan

        elif m == "romance":
            # Lush slow 6/8 warm piano + soaring legato strings in F Major
            rom_chords = [
                (87.31, 174.61, 220.00, 261.63, 349.23),   # F
                (73.42, 146.83, 220.00, 261.63, 329.63),   # Dm7
                (116.54, 174.61, 233.08, 293.66, 349.23),  # Bb
                (65.41, 130.81, 196.00, 261.63, 329.63),   # C
            ]
            ci = int(t / 2.4) % len(rom_chords)
            ch = rom_chords[ci]
            v_mod = 0.08 * math.sin(two_pi * 5.0 * t)
            strings = 0.14 * (
                math.sin(two_pi * ch[1] * t + v_mod)
                + 0.85 * math.sin(two_pi * ch[2] * t + v_mod)
                + 0.75 * math.sin(two_pi * ch[4] * t + v_mod)
            )
            arp_step = int(t / 0.4) % 4
            at = t % 0.4
            pf = ch[1 + arp_step]
            piano = 0.14 * min(1.0, at / 0.015) * math.exp(-at * 4.5) * math.sin(two_pi * pf * t)
            sig_l = strings * 0.95 + piano * 1.1
            sig_r = strings * 1.05 + piano * 0.85

        elif m == "epic":
            # Driving 120 BPM orchestral ostinato + bold brass fifths + deep timpani hits
            chords = [(110.0, 164.81, 220.0, 329.63), (87.31, 130.81, 174.61, 261.63), (130.81, 196.0, 261.63, 392.0), (98.0, 146.83, 196.0, 293.66)]
            ci = int(t / 2.0) % len(chords)
            ch = chords[ci]
            # 8th-note pulsing bass ostinato (4 pulses/sec)
            pulse_t = (t * 4.0) % 1.0
            ost_env = math.exp(-pulse_t * 5.5)
            ost = 0.28 * ost_env * (math.sin(2 * math.pi * ch[0] * t) + 0.45 * math.sin(2 * math.pi * ch[0] * 2.0 * t))
            # Brass swell (rich odd+even harmonics)
            br_swell = 0.5 + 0.5 * math.sin(2 * math.pi * 0.25 * t)
            brass = 0.14 * br_swell * (math.sin(2 * math.pi * ch[2] * t) + 0.5 * math.sin(2 * math.pi * ch[2] * 2.0 * t) + 0.25 * math.sin(2 * math.pi * ch[3] * t))
            # Timpani boom on beat 1 of every bar (every 2s)
            bar_t = t % 2.0
            timp = 0.34 * math.exp(-bar_t * 6.5) * math.sin(2 * math.pi * (62.0 - 14.0 * min(1.0, bar_t * 3.0)) * bar_t)
            sig_l = ost + brass * 0.9 + timp
            sig_r = ost * 0.95 + brass * 1.1 + timp

        elif m == "playful":
            # Upbeat 145 BPM bouncy pizzicato bass + staccato xylophone/glockenspiel melody
            mel = [523.25, 659.25, 783.99, 659.25, 880.0, 783.99, 659.25, 587.33, 523.25, 587.33, 659.25, 783.99, 1046.5, 783.99, 659.25, 523.25]
            bass = [130.81, 196.0, 146.83, 196.0, 164.81, 196.0, 146.83, 130.81]
            step = int(t * 4.8)
            st = (t * 4.8) - step
            mf = mel[step % len(mel)]
            bf = bass[(step // 2) % len(bass)]
            # Bright wooden xylophone plink
            xylo = 0.22 * math.exp(-st * 14.0) * (math.sin(2 * math.pi * mf * t) + 0.35 * math.sin(2 * math.pi * mf * 3.0 * t))
            # Bouncy pizzicato string pluck
            bt = (t * 2.4) % 1.0
            pizz = 0.26 * math.exp(-bt * 9.0) * (math.sin(2 * math.pi * bf * t) + 0.4 * math.sin(2 * math.pi * bf * 2.0 * t))
            pan = 0.35 + 0.3 * (step % 2)
            sig_l = pizz + xylo * (1.0 - pan)
            sig_r = pizz + xylo * pan

        elif m == "cozy":
            # Gentle 3/4 waltz music-box / warm electric piano
            waltz_chords = [(174.61, 261.63, 349.23, 440.0), (130.81, 196.0, 261.63, 329.63), (146.83, 220.0, 293.66, 349.23), (116.54, 174.61, 233.08, 293.66)]
            bar = int(t / 1.8) % len(waltz_chords)
            beat = int((t % 1.8) / 0.6)  # 0, 1, 2 (3/4 waltz)
            bt = (t % 0.6)
            ch = waltz_chords[bar]
            if beat == 0:
                # Warm bass note on beat 1
                v = 0.26 * math.exp(-bt * 3.2) * (math.sin(2 * math.pi * ch[0] * t) + 0.25 * math.sin(2 * math.pi * ch[0] * 2.0 * t))
                sig_l += v
                sig_r += v
            else:
                # Soft Rhodes chord on beats 2 & 3
                ce = math.exp(-bt * 4.5)
                v = 0.14 * ce * (math.sin(2 * math.pi * ch[1] * t) + math.sin(2 * math.pi * ch[2] * t) + 0.8 * math.sin(2 * math.pi * ch[3] * t))
                sig_l += v * 0.9
                sig_r += v * 1.05
            # Delicate music-box twinkle
            mb_step = int(t / 0.6)
            mb_f = ch[1 + (mb_step % 3)] * 2.0
            mb = 0.10 * math.exp(-bt * 6.0) * math.sin(2 * math.pi * mb_f * t)
            sig_l += mb * 1.1
            sig_r += mb * 0.8

        elif m == "mysterious":
            # Dark minor drone + eerie glass-harmonica (proper phase-modulated vibrato) + sparse echoing bell
            v_mod = 0.12 * math.sin(two_pi * 4.5 * t)
            drone = 0.22 * math.sin(two_pi * 55.0 * t) + 0.14 * math.sin(two_pi * 82.41 * t)
            eerie = 0.12 * (0.5 + 0.5 * math.sin(two_pi * 0.19 * t)) * math.sin(two_pi * 311.13 * t + v_mod)
            # Sparse echoing metallic bell every 2.8s
            bell_t = t % 2.8
            bell_f = [440.0, 466.16, 392.0, 329.63][int(t / 2.8) % 4]
            bell = 0.18 * math.exp(-bell_t * 1.8) * (math.sin(two_pi * bell_f * t) + 0.3 * math.sin(two_pi * bell_f * 2.756 * t))
            sig_l = drone + eerie * 1.1 + bell * 0.7
            sig_r = drone * 0.95 + eerie * 0.7 + bell * 1.1

        else:
            # wonder: Lush sweeping orchestral strings + celesta sparkles in C Major
            wonder_chords = [(130.81, 261.63, 329.63, 392.00, 493.88), (110.00, 220.00, 261.63, 329.63, 392.00), (87.31, 174.61, 220.00, 261.63, 329.63), (98.00, 196.00, 246.94, 293.66, 392.00)]
            clen = dur / len(wonder_chords)
            ci = min(len(wonder_chords) - 1, int(t / clen))
            ct = t - ci * clen
            c_env = min(1.0, ct / 0.45) * min(1.0, (clen - ct) / 0.45)
            ch5 = wonder_chords[ci]
            for idx, f in enumerate(ch5):
                w = 0.14 if idx == 0 else 0.085
                sig_l += w * c_env * math.sin(2 * math.pi * f * t)
                sig_r += w * c_env * math.sin(2 * math.pi * (f * 1.003) * t)
            arp_step = int(t * 2.5)
            arp_t = (t * 2.5) - arp_step
            arp_f = ch5[1 + (arp_step % (len(ch5) - 1))] * 2.0
            arp = 0.09 * math.exp(-arp_t * 5.0) * math.sin(2 * math.pi * arp_f * t)
            sig_l += arp * 0.85
            sig_r += arp * 1.15

        sig_l = max(-0.95, min(0.95, sig_l * env))
        sig_r = max(-0.95, min(0.95, sig_r * env))
        j = i * 2
        pcm[j] = int(sig_l * 32767)
        pcm[j + 1] = int(sig_r * 32767)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


@route("POST", "/api/v2_sound_design_save")
def _v2_sound_design_save(r: Request):
    """Save Step 17 SFX mode, master Foley/Score settings, and per-scene SFX/Score cues to sound_design_v2.json."""
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    sd_path = pd / "sound_design_v2.json"
    cur: dict[str, Any] = {}
    if sd_path.is_file():
        try:
            cur = json.loads(sd_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    if r.body.get("sfx_mode"):
        cur["sfx_mode"] = str(r.body["sfx_mode"]).strip()
    if isinstance(r.body.get("foley"), dict):
        raw_foley = cur.get("foley")
        cur["foley"] = {**(raw_foley if isinstance(raw_foley, dict) else {}), **r.body["foley"]}
    if isinstance(r.body.get("score"), dict):
        raw_score = cur.get("score")
        cur["score"] = {**(raw_score if isinstance(raw_score, dict) else {}), **r.body["score"]}
    if isinstance(r.body.get("scenes"), dict):
        raw_sc = cur.get("scenes")
        sc_map: dict[str, Any] = dict(raw_sc) if isinstance(raw_sc, dict) else {}
        for sid, sinfo in r.body["scenes"].items():
            if isinstance(sinfo, dict):
                raw_s = sc_map.get(str(sid))
                sc_map[str(sid)] = {**(raw_s if isinstance(raw_s, dict) else {}), **sinfo}
        cur["scenes"] = sc_map
    sd_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    film_settings.settle(pd)
    try:                                                   # steps/17_score_foley/prompts/<what> - <title>.txt
        step_files.save_sound_prompts(pd, cur)
    except OSError as e:
        log.warning("could not save the Step 17 prompt files: %s", e)
    return {"status": "ok", "saved": cur}


@route("POST", "/api/v2_sound_design_render")
def _v2_sound_design_render(r: Request):
    """Render or upload Step 17 master Foley/Score OR a specific scene's Foley WAV."""
    import math
    import tempfile
    import wave

    slug = str(r.body.get("project") or "").strip()
    kind = str(r.body.get("kind") or "foley").strip().lower()
    scene_id = "".join(c for c in str(r.body.get("scene") or "").strip() if c.isalnum() or c in "-_")
    if not slug:
        raise PlanError("project is required")
    if kind not in ("foley", "score"):
        raise PlanError("kind must be 'foley' or 'score'")

    if bool(r.body.get("async", False)):
        from studio_app import render_jobs

        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(f"sound:{slug}:{kind}", lambda: _v2_sound_design_render(Request(query=r.query, body=sync_body)))

    pd = pdir(slug, "book")
    sub = "foley" if kind == "foley" else "score"
    out_dir = pd / "audio" / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"scene_{scene_id}.wav" if scene_id else f"{sub}_master.wav"
    wav_path = out_dir / fname
    rel_url = f"/file/{slug}/audio/{sub}/{fname}"

    b64 = str(r.body.get("audio_base64") or "").strip()
    if b64:
        from studio_app import upload_validation

        filename = str(r.body.get("filename") or f"{sub}.wav").strip()
        raw, _audio_ext = upload_validation.decode_verified_base64(b64, kind="audio", min_bytes=64)
        if raw[:4] == b"RIFF":
            wav_path.write_bytes(raw)
        else:
            suffix = Path(filename).suffix or ".mp3"
            afconvert_bin = shutil.which("afconvert")
            ffmpeg_bin = shutil.which("ffmpeg")
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
                tf.write(raw)
                tmp_in = Path(tf.name)
            try:
                if afconvert_bin:
                    subprocess.run([afconvert_bin, "-f", "WAVE", "-d", "LEI16@48000", str(tmp_in), str(wav_path)], stdin=subprocess.DEVNULL, check=True, timeout=30)
                elif ffmpeg_bin:
                    subprocess.run([ffmpeg_bin, "-y", "-i", str(tmp_in), str(wav_path)], stdin=subprocess.DEVNULL, check=True, timeout=30)
                else:
                    wav_path.write_bytes(raw)
            finally:
                tmp_in.unlink(missing_ok=True)
        return {"status": "ok", "kind": kind, "audio_url": rel_url, "source": filename}

    prompt = str(r.body.get("prompt") or "").strip()
    # Whole-film stems default to the planned Step 14 runtime so they play through once instead of looping.
    planned = int(math.ceil(sum(_shotlist_seconds(pd).values()))) if not scene_id else 0
    duration = int(r.body.get("duration") or planned or (10 if kind == "foley" else 12))
    synth_layers: list[str] = []
    sound_engine = str(r.body.get("engine") or "local_synth").strip()
    # silence only when it is asked for: the preset starts on "silent", and typed words override it
    quiet = prompt.lower().startswith("silent") or (not prompt and "silent" in (r.body.get("preset"), {"none": "silent"}.get(str(r.body.get("mood")))))
    if sound_engine != "local_synth" and not quiet:
        from studio_app import pipeline_engines

        if sound_engine == "mmaudio_video" and kind == "foley":      # it watches the rendered clips of the scene, or of the film
            key = _norm_scene_key(scene_id) if scene_id else ""
            seen = [(p, s) for p, s in _film_timeline(pd) if p.suffix.lower() == ".mp4" and (not key or _norm_scene_key(p.stem.split("-", 1)[0].upper()) == key)]
            pipeline_engines.sound_for_clips(prompt, seen, wav_path)
        else:
            pipeline_engines.make_sound(sound_engine, prompt, wav_path, float(duration), kind="sfx" if kind == "foley" else "music")
    elif kind == "foley":
        preset = str(r.body.get("preset") or "silent").strip()
        synth_layers = _synth_foley_wav(wav_path, prompt, preset, duration)
    else:
        mood = str(r.body.get("mood") or "wonder").strip()
        _synth_score_wav(wav_path, mood, duration)

    # Save settings alongside render
    sd_path = pd / "sound_design_v2.json"
    cur: dict[str, Any] = {}
    if sd_path.is_file():
        try:
            cur = json.loads(sd_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    if scene_id:
        sc_map = dict(cur.get("scenes") or {})
        sc_map[scene_id] = {
            **(sc_map.get(scene_id) or {}),
            "sfx_cue": prompt,
            "sfx_preset": str(r.body.get("preset") or ""),
        }
        cur["scenes"] = sc_map
    else:
        cur[kind] = {
            **(cur.get(kind) or {}),
            "prompt": prompt,
            "duration": duration,
            "engine": sound_engine,
            ("preset" if kind == "foley" else "mood"): str(r.body.get("preset") or r.body.get("mood") or ""),
        }
    sd_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    film_settings.settle(pd)
    # Report the length actually written, not the length requested (the synthesisers clamp it).
    try:
        with wave.open(str(wav_path), "rb") as wf_out:
            duration = round(wf_out.getnframes() / float(wf_out.getframerate() or 1), 2)
    except (OSError, wave.Error, EOFError) as e:
        log.debug("could not read back %s: %s", wav_path.name, e)
    return {"status": "ok", "kind": kind, "scene": scene_id, "audio_url": rel_url, "duration": duration, "layers": synth_layers}


SFX_LIBRARY_DIR = PROJECTS / "characters" / "_sfx_library"


def _sfx_library_load() -> list[dict[str, str]]:
    """Load reusable cross-story SFX presets saved by the user."""
    lib_file = SFX_LIBRARY_DIR / "presets.json"
    if lib_file.is_file():
        try:
            data = json.loads(lib_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [x for x in data if isinstance(x, dict) and x.get("id") and x.get("prompt")]
        except Exception as e:
            log.debug("sfx library load failed: %s", e)
    return []


def _sfx_library_save(label: str, prompt: str, source_project: str = "") -> dict[str, str]:
    """Save or update a reusable cross-story SFX preset in the shared library."""
    clean_lbl = str(label or "").strip()[:60]
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        raise PlanError("Enter an SFX description first.")
    if not clean_lbl:
        clean_lbl = clean_prompt[:36].rstrip(" ,.;:")
    safe_id = "lib_" + ("".join(c if c.isalnum() else "_" for c in clean_lbl.lower()).strip("_")[:28] or "custom")
    entry = {
        "id": safe_id,
        "label": clean_lbl,
        "prompt": clean_prompt,
        "group": "Reusable Library",
        "source_project": source_project,
    }
    SFX_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    items = [x for x in _sfx_library_load() if x.get("id") != safe_id]
    items.insert(0, entry)
    (SFX_LIBRARY_DIR / "presets.json").write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def _auto_scene_sfx_profile(heading: str, hint: str) -> tuple[str, str, str]:
    """Derive (preset_id, sfx_cue, score_mood) dynamically from a scene's actual heading & action."""
    low = (heading + " " + hint).lower()
    if any(w in low for w in ("launch", "blast", "liftoff", "ignition", "thruster", "rocket")):
        return "action_launch", "Rockets burning, spaceship hull shaking, heavy ignition rumble", "epic"
    if any(w in low for w in ("tavern", "inn", "hearth", "fireplace", "campfire", "pub", "feast")):
        return "story_hearth", "Crackling warm fireplace, soft distant voices murmuring, cozy wooden room", "cozy"
    if any(w in low for w in ("ocean", "sea", "ship deck", "harbor", "beach", "waves", "surf", "pirate", "sail")):
        return "story_ocean", "Rolling ocean waves, gentle sea breeze, distant gulls", "wonder"
    if any(w in low for w in ("spaceship", "starship", "cockpit", "bridge", "airlock", "space station", "orbit")):
        return "spaceship_voices", "A low spaceship hum and distant voices in background", "wonder"
    if any(w in low for w in ("ring", "ice", "geyser", "crater", "titan", "enceladus", "saturn", "blizzard", "glacier")):
        return "cosmic_storm", "Atmospheric wind gusts, shimmering ice particles, planetary rumble", "mysterious"
    if any(w in low for w in ("rain", "storm", "thunder")):
        return "soft_rain_room", "Subtle muffled distant rain outside a quiet cozy room, gentle soft indoor room tone", "cozy"
    if any(w in low for w in ("forest", "woods", "meadow", "park", "garden", "trail", "jungle", "tree", "river", "stream")):
        return "forest_nature", "Gentle breeze through trees, soft distant birds and quiet woodland air", "playful"
    if any(w in low for w in ("market", "street", "alley", "crowd", "village", "town", "station", "hall", "plaza")):
        return "story_crowd", "Soft distant crowd voices murmuring, occasional footsteps, natural open ambiance", "wonder"
    if any(w in low for w in ("living room", "kitchen", "bedroom", "home", "house", "library", "study", "office", "attic")):
        return "story_quiet_room", "Quiet cozy indoor room tone, soft distant ambient air, subtle wood creaks", "cozy"
    if heading.strip().upper().startswith("EXT."):
        return "forest_nature", "Gentle outdoor breeze and soft natural open air", "wonder"
    return "story_quiet_room", "Quiet indoor room ambiance, subtle warm air", "cozy"


def _auto_scene_sfx_cue(heading: str, hint: str) -> str:
    """Derive the default Step 17 scene SFX cue description from the scene's actual setting."""
    return _auto_scene_sfx_profile(heading, hint)[1]


def build_story_sfx_presets(pd: Path, slug: str) -> list[dict[str, str]]:
    """Build dynamic Step 17 SFX presets determined from the current story + reusable cross-story library."""
    presets: list[dict[str, str]] = [
        {"id": "custom", "label": "✏️ Custom (Override with Text)", "prompt": "", "group": "Core"},
        {"id": "silent", "label": "🔇 Silent (No SFX)", "prompt": "Silent (no ambient SFX or foley).", "group": "Core"},
    ]
    seen_ids: set[str] = {"custom", "silent"}
    seen_prompts: set[str] = set()

    def _add(pid: str, label: str, prompt: str, group: str) -> None:
        norm_p = " ".join(prompt.strip().lower().split())
        if pid in seen_ids or (norm_p and norm_p in seen_prompts):
            return
        seen_ids.add(pid)
        if norm_p:
            seen_prompts.add(norm_p)
        presets.append({"id": pid, "label": label, "prompt": prompt, "group": group})

    # 1. Story-specific presets derived from THIS book's actual screenplay scenes & locations
    sp_dir = pd / "screenplay"
    story_buckets: dict[str, tuple[str, str]] = {}  # preset_id -> (label, prompt)
    loc_names: list[str] = []
    if sp_dir.is_dir():
        for sp_file in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sp_file.read_text(encoding="utf-8")) or {}
            except Exception as e:
                log.debug("skipping unreadable scene %s in build_story_sfx_presets: %s", sp_file.name, e)
                continue
            heading = str(sc.get("heading") or "").strip()
            actions = [str(el.get("text") or "").strip() for el in (sc.get("elements") or []) if isinstance(el, dict) and el.get("type") == "action"]
            hint = (" ".join(actions))[:200]
            pid, cue, _mood = _auto_scene_sfx_profile(heading, hint)
            # Clean readable location name from heading (e.g. "INT. COZY TAVERN - NIGHT" -> "Cozy Tavern")
            loc_lbl = heading
            for pfx in ("INT./EXT.", "EXT./INT.", "INT.", "EXT."):
                if loc_lbl.upper().startswith(pfx):
                    loc_lbl = loc_lbl[len(pfx):].strip()
                    break
            if " - " in loc_lbl:
                loc_lbl = loc_lbl.split(" - ", 1)[0].strip()
            loc_title = loc_lbl.title()[:32] if loc_lbl else pid.replace("_", " ").title()
            if loc_title and loc_title.lower() not in [x.lower() for x in loc_names]:
                loc_names.append(loc_title)
            if pid not in story_buckets:
                story_buckets[pid] = (f"📖 {loc_title}", cue)

    # Also inspect saved per-scene custom cues in sound_design_v2.json so user's story cues are reusable across scenes
    sd_path = pd / "sound_design_v2.json"
    if sd_path.is_file():
        try:
            sd = json.loads(sd_path.read_text(encoding="utf-8")) or {}
            for _sid, sinfo in (sd.get("scenes") or {}).items():
                if isinstance(sinfo, dict):
                    c_txt = str(sinfo.get("sfx_cue") or "").strip()
                    c_pre = str(sinfo.get("sfx_preset") or "").strip()
                    if c_txt and c_pre and c_pre not in ("custom", "silent") and c_pre not in story_buckets:
                        story_buckets[c_pre] = (f"📖 {c_txt[:34]}", c_txt)
        except Exception as e:
            log.debug("sound_design_v2.json read for presets failed: %s", e)

    for pid, (lbl, cue) in story_buckets.items():
        _add(pid, lbl, cue, "This Story")

    # 2. User-saved Reusable SFX Library (shared across all stories!)
    for item in _sfx_library_load():
        _add(
            str(item["id"]),
            f"📚 {item.get('label') or item['id']}",
            str(item["prompt"]),
            "Reusable Library",
        )

    # 3. Genre-neutral universal fallbacks (always useful for any story; no forced space-only presets)
    _add("soft_rain_room", "Soft Distant Rain & Quiet Room", "Subtle muffled distant rain outside a quiet cozy room (not hitting the window), gentle soft indoor room tone.", "Universal")
    _add("rainy_home", "Rain on Window & Cozy Room", "Steady rain pattering on a living room window, individual droplets on glass, and soft distant thunder.", "Universal")
    _add("forest_nature", "Quiet Night & Nature Breeze", "Gentle evening breeze with rhythmic distant night crickets and quiet outdoor air.", "Universal")
    _add("story_hearth", "Cozy Fireplace & Distant Voices", "Crackling warm fireplace, soft distant voices murmuring, cozy wooden room.", "Universal")
    return presets


@route("POST", "/api/v2_sound_preset_save")
def _v2_sound_preset_save(r: Request):
    """Save a custom SFX preset to the reusable cross-story SFX library."""
    slug = str(r.body.get("project") or "").strip()
    label = str(r.body.get("label") or "").strip()
    prompt = str(r.body.get("prompt") or "").strip()
    saved = _sfx_library_save(label, prompt, source_project=slug)
    if slug and SLUG_RE.match(slug) and label:             # steps/17_score_foley/prompts/<preset>.txt
        step_files.save_prompt(pdir(slug, "book"), step_numbers.SCORE, label, prompt)
    presets = build_story_sfx_presets(pdir(slug, "book"), slug) if slug else []
    return {"status": "ok", "saved": saved, "presets": presets}


@route("POST", "/api/v2_sound_sfx_propagate")
def _v2_sound_sfx_propagate(r: Request):
    """Save a scene's SFX (cue, preset, score mood, and WAV audio) and propagate it to every scene
    that shares the same SFX description."""
    slug = str(r.body.get("project") or "").strip()
    source_scene = "".join(c for c in str(r.body.get("source_scene") or "").strip() if c.isalnum() or c in "-_")
    if not slug or not source_scene:
        raise PlanError("project and source_scene are required")

    sfx_cue = str(r.body.get("sfx_cue") if r.body.get("sfx_cue") is not None else "").strip()
    has_match_cue = "match_cue" in r.body and r.body.get("match_cue") is not None
    match_cue = str(r.body.get("match_cue") if has_match_cue else sfx_cue).strip()
    sfx_preset = str(r.body.get("sfx_preset") or "space_adventure").strip()
    score_mood = str(r.body.get("score_mood") or "").strip()
    duration = int(r.body.get("duration") or 8)
    render_source = bool(r.body.get("render_source", False))

    def _norm(s: str) -> str:
        return " ".join(str(s or "").strip().lower().split())

    norm_match = _norm(match_cue)
    norm_sfx = _norm(sfx_cue)
    match_keys = {k for k in (norm_match, norm_sfx) if k}
    match_empty = (norm_match == "" and norm_sfx == "")

    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    sd_path = pd / "sound_design_v2.json"
    cur: dict[str, Any] = {}
    if sd_path.is_file():
        try:
            cur = json.loads(sd_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    raw_sc = cur.get("scenes")
    sc_map: dict[str, Any] = dict(raw_sc) if isinstance(raw_sc, dict) else {}

    # Discover all scenes in screenplay and find every scene sharing the same SFX description
    matched_scenes: list[str] = [source_scene]
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for sp_file in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sp_file.read_text(encoding="utf-8")) or {}
            except Exception as e:
                log.debug("skipping unreadable scene %s: %s", sp_file.name, e)
                continue
            sc_id = str(sc.get("scene") or sp_file.stem.replace("scene-", ""))
            if sc_id in matched_scenes:
                continue
            heading = str(sc.get("heading") or "")
            actions = [str(el.get("text") or "").strip() for el in (sc.get("elements") or []) if isinstance(el, dict) and el.get("type") == "action"]
            hint = (" ".join(actions))[:180]
            raw_ov = sc_map.get(sc_id)
            ov: dict[str, Any] = raw_ov if isinstance(raw_ov, dict) else {}
            eff_cue = str(ov["sfx_cue"]) if "sfx_cue" in ov else _auto_scene_sfx_cue(heading, hint)
            eff_norm = _norm(eff_cue)
            if (match_empty and eff_norm == "") or (match_keys and eff_norm in match_keys):
                matched_scenes.append(sc_id)

    # Ensure source WAV exists (render once if missing or if preset/text was changed before propagating)
    foley_dir = pd / "audio" / "foley"
    foley_dir.mkdir(parents=True, exist_ok=True)
    src_wav = foley_dir / f"scene_{source_scene}.wav"
    if render_source or not (src_wav.is_file() and src_wav.stat().st_size > 100):
        _synth_foley_wav(src_wav, sfx_cue, sfx_preset, duration)

    audio_urls: dict[str, str] = {}
    for sid in matched_scenes:
        raw_prev = sc_map.get(sid)
        prev: dict[str, Any] = dict(raw_prev) if isinstance(raw_prev, dict) else {}
        prev["sfx_cue"] = sfx_cue
        prev["sfx_preset"] = sfx_preset
        if score_mood:
            prev["score_mood"] = score_mood
        sc_map[sid] = prev

        dest_wav = foley_dir / f"scene_{sid}.wav"
        if sid != source_scene and src_wav.is_file() and src_wav.stat().st_size > 100:
            shutil.copyfile(src_wav, dest_wav)
        if dest_wav.is_file() and dest_wav.stat().st_size > 100:
            audio_urls[sid] = f"/file/{slug}/audio/foley/scene_{sid}.wav"

    cur["scenes"] = sc_map
    sd_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return {
        "status": "ok",
        "source_scene": source_scene,
        "updated_scenes": matched_scenes,
        "count": len(matched_scenes),
        "sfx_cue": sfx_cue,
        "sfx_preset": sfx_preset,
        "score_mood": score_mood,
        "audio_urls": audio_urls,
    }


def _inspect_keyframe_physics(png_path: Path, shot_prompt: str, api_key: str) -> dict:
    """Use Gemini Vision to inspect a generated keyframe for solid-object clipping, interpenetration, floating/gravity errors, or fused anatomy."""
    import base64
    import urllib.request

    if not api_key or not png_path.is_file() or png_path.stat().st_size < 200:
        return {"passed": True, "issues": []}

    qa_prompt = (
        "You are a strict VFX & Animation Physics Supervisor inspecting a film storyboard keyframe.\n"
        "Inspect the image carefully for ANY violation of solid-object physics:\n"
        "1. Solid objects passing through, clipping into, or intersecting other solid objects (arms, hands, legs, heads, dog tails, toys, furniture, chairs, walls, rugs, doors).\n"
        "2. Fused or merged anatomy/objects (toys merged into arms/hands, extra limbs, duplicate tails, deformed fingers/paws).\n"
        "3. Gravity / contact violations (people, dogs, furniture, or props floating above the floor/rug without support, unless explicitly in zero-gravity space).\n"
        "Ignore intentional ghosts/holograms if mentioned in the prompt.\n"
        f"Shot context: {shot_prompt}\n\n"
        'Reply ONLY with strict JSON: {"passed": true, "issues": []} or {"passed": false, "issues": ["short specific description of each physics/clipping error"]}.'
    )
    b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")
    payload = json.dumps({
        "contents": [{
            "parts": [
                {"inlineData": {"mimeType": "image/png", "data": b64}},
                {"text": qa_prompt},
            ]
        }],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }).encode("utf-8")

    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for cand in data.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    txt = (part.get("text") or "").strip()
                    if txt:
                        parsed = json.loads(txt)
                        issues = [str(x).strip() for x in (parsed.get("issues") or []) if str(x).strip()]
                        return {"passed": bool(parsed.get("passed", not issues)), "issues": issues}
        except Exception as e:
            log.debug("keyframe physics check failed on %s: %s", model_name, e)
            continue
    return {"passed": True, "issues": []}


def _inspect_keyframe_local_qa(png_path: Path) -> dict[str, Any]:
    """Local visual QA fallback checking black frame / corrupt image when running offline without Gemini Vision."""
    from qa.visual_qa import _is_frame_black

    if not png_path.is_file() or png_path.stat().st_size < 100:
        return {"passed": False, "issues": ["Generated image file is missing or empty"]}
    if _is_frame_black(png_path):
        return {"passed": False, "issues": ["Black frame detected in generated keyframe"]}
    return {"passed": True, "issues": []}


def _synthesize_local_preview_png(prompt: str, out_png: Path, aspect_ratio: str = "16:9", ref_images: list[Path] | None = None) -> str:
    """Deterministic local PIL storyboard frame synthesizer when sd-cli/ComfyUI binaries are not running on the host."""
    import hashlib
    from PIL import Image, ImageDraw

    w, h = (768, 768) if aspect_ratio == "1:1" else ((576, 1024) if aspect_ratio == "9:16" else (1024, 576))
    digest = hashlib.sha256(prompt.encode("utf-8")).digest()
    c1 = (30 + digest[0] % 80, 45 + digest[1] % 80, 75 + digest[2] % 95)
    c2 = (80 + digest[3] % 90, 60 + digest[4] % 90, 110 + digest[5] % 90)
    img = Image.new("RGB", (w, h), c1)
    draw = ImageDraw.Draw(img)
    for y in range(0, h, 4):
        t = y / float(max(1, h - 1))
        r_c = int(c1[0] * (1 - t) + c2[0] * t)
        g_c = int(c1[1] * (1 - t) + c2[1] * t)
        b_c = int(c1[2] * (1 - t) + c2[2] * t)
        draw.rectangle([0, y, w, min(h, y + 4)], fill=(r_c, g_c, b_c))

    # Overlay reference thumbnail if provided
    for idx, rp in enumerate((ref_images or [])[:2]):
        try:
            if rp and rp.is_file():
                with Image.open(rp) as rim:
                    thumb = rim.convert("RGB").resize((96, 96))
                    img.paste(thumb, (24 + idx * 108, 24))
        except (OSError, ValueError):
            continue

    draw.rectangle([24, h - 110, w - 24, h - 24], fill=(15, 23, 42))
    short = " ".join(prompt.split())[:110]
    draw.text((38, h - 85), f"LOCAL GPU STORYBOARD · {aspect_ratio}", fill=(245, 158, 11))
    draw.text((38, h - 60), short, fill=(248, 250, 252))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return "local_storyboard_synth"


def _inspect_keyframe_free_first(
    png_path: Path,
    prompt: str,
    req_engine: str,
    api_key: str,
    ref_image: Path | None = None,
) -> dict[str, Any]:
    """Run 100% free-first visual QA: local sanity -> free Ollama Vision QA -> Gemini ONLY if engine=='gemini'."""
    from studio_app import local_vision_qa

    sanity = _inspect_keyframe_local_qa(png_path)
    if not sanity.get("passed"):
        return {**sanity, "engine": "local_sanity"}

    # Always prefer free local Ollama Vision QA when running locally or in auto mode
    if req_engine != "gemini":
        ollama_qa = local_vision_qa.inspect_keyframe_with_ollama(png_path, prompt, ref_image=ref_image)
        if ollama_qa is not None:
            return ollama_qa
        return {**sanity, "engine": "local_sanity"}

    # Paid Gemini Vision QA ONLY when user explicitly chose engine="gemini"
    if api_key:
        gqa = _inspect_keyframe_physics(png_path, prompt, api_key)
        return {**gqa, "engine": "gemini_vision"}
    return {**sanity, "engine": "local_sanity"}


# Create Anything's names for FLUX 3 Image Klein (the inventory's "run" for the image-flux3 pack)
FLUX3_MODEL_NAMES = {"flux3-image-klein", "pack:image-flux3"}
_FLUX3_ASPECTS = ("1:1", "4:3", "3:4", "3:2", "2:3", "5:4", "4:5", "16:9")


def flux3_aspect(aspect_ratio: str) -> str:
    """The Create Image app's aspect nearest to a wanted one (it has no 9:16: 2:3 is nearest)."""
    try:
        w, h = (float(x) for x in str(aspect_ratio).split(":", 1))
        want = w / h
    except (ValueError, ZeroDivisionError):
        return "1:1"
    import math
    return min(_FLUX3_ASPECTS, key=lambda a: abs(math.log((float(a.split(":")[0]) / float(a.split(":")[1])) / want)))


# Create Anything's names for Z-Image-Turbo run through the Z-Image app (model pack "image"): about 14 s a picture on a 24 GB
# card, against about 40 s through the movie runner's notebook (full test 01, projects/prompts/ft01_images/REPORT.md)
ZIMAGE_MODEL_NAMES = {"z-image-turbo", "pack:image"}
_ZIMAGE_SIDES = (768, 1024, 1280, 1536)


def zimage_size(aspect_ratio: str) -> tuple[int, int]:
    """The Z-Image app's width and height nearest to a wanted aspect, about a megapixel (16:9 -> 1280 x 768)."""
    import math
    try:
        w, h = (float(x) for x in str(aspect_ratio).split(":", 1))
        want = w / h
    except (ValueError, ZeroDivisionError):
        want = 1.0
    pairs = [(a, b) for a in _ZIMAGE_SIDES for b in _ZIMAGE_SIDES]
    return min(pairs, key=lambda p: (round(abs(math.log(p[0] / p[1] / want)), 3), abs(math.log(p[0] * p[1] / 1024 ** 2))))


def _try_comfyui_image(
    prompt: str,
    out_png: Path,
    aspect_ratio: str = "16:9",
    ref_images: list[Path] | None = None,
    view: str = "",
    angle_move: str = "",
    *,
    seed: int = -1,
    init_strength: float | None = None,
    init_image: Path | None = None,
    require_ref: bool = False,
    extra_negative: str = "",
    single_subject: bool | None = None,
    prefer_angles: bool = False,
    model: str = "",  # Explicit model override
) -> str:
    """Run ComfyUI locally: `apps/angles` for angle shifts, GGUF FLUX.2 Klein (multi-ref) / Z-Image Turbo, or `apps/z-image`."""
    import shutil
    import tempfile
    from local_runners.comfyui_gguf_workflows import (
        GGUF_MODEL_SPECS,
        build_flux2_klein_gguf_workflow,
        build_z_image_gguf_workflow,
        compute_flux2_dimensions,
        ready_gguf_models,
        resolve_gguf_model_files,
    )
    from local_runners.comfyui_lifecycle import ensure_comfyui_started
    from local_runners.comfyui_runner import ComfyUIRunner
    from local_runners.sd_cli_runner import compute_dimensions

    runner = ComfyUIRunner()
    if not runner.is_installed():
        boot = ensure_comfyui_started(root=ROOT, base_url=getattr(runner, "base_url", None), wait_ready_s=45.0)
        if not boot.get("ready") and not runner.is_installed():
            return ""
    models_root = ROOT / "models"

    def _app_ready(app_name: str) -> tuple[Path, dict[str, Any]] | None:
        ad = ROOT / "apps" / app_name
        if not (ad / "app.json").is_file():
            return None
        mf = json.loads((ad / "app.json").read_text(encoding="utf-8"))
        for m in mf.get("models") or []:
            fname = Path(str(m.get("file") or "")).name
            mdir = str(m.get("dir") or "")
            if fname and not (models_root / mdir / fname).is_file():
                return None
        return ad, mf

    # 1. Identity-locked multi-angle rotation via Qwen-Image-Edit for Step 12 views, Step 18 camera-angle changes,
    # or when ComfyUI Qwen-Edit is explicitly chosen as the step's default model.
    valid_refs = [p for p in (ref_images or []) if p and p.is_file() and p.stat().st_size > 100]
    _profile_from_3q = view == "profile" and bool(valid_refs) and valid_refs[0].name.endswith("_three_quarter.png")
    if valid_refs and (angle_move or view == "three_quarter" or _profile_from_3q):
        ready = _app_ready("angles")
        if ready is not None:
            ad, _ = ready
            move_val = angle_move or "\u5c06\u955c\u5934\u5411\u53f3\u65cb\u8f6c45\u5ea6 Rotate the camera 45 degrees to the right."
            with tempfile.TemporaryDirectory(prefix="studio-comfy-angle-") as tmp_:
                res = runner.run({
                    "app_dir": str(ad),
                    "values": {"image": str(valid_refs[0]), "move": move_val, "details": prompt, "seed": seed},
                    "output_dir": tmp_,
                })
                produced = Path(str(res.get("output_path") or ""))
                if produced.is_file() and produced.stat().st_size > 100:
                    out_png.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(produced, out_png)
                    return "comfyui:angles"
        if angle_move:
            # Do not fall through to non-angle generation when an explicit angle shift was requested
            return ""

    # 2. Local GGUF workflows (FLUX.2 Klein multi-ref OR Z-Image Turbo text-to-image) via ComfyUI-GGUF
    gguf_ready = ready_gguf_models(models_root=models_root, require_ref_support=bool(valid_refs))
    if model:
        # Filter by explicit model if provided
        gguf_ready = [m for m in gguf_ready if model.lower() in m.lower() or m.lower() in model.lower()]
        if model.strip().lower() in FLUX3_MODEL_NAMES and valid_refs:
            # FLUX 3 Image Klein with reference pictures: the Character 3 app (three pictures on ReferenceMultiLatent).
            # Before, Create Image ran and the pictures were dropped without a word (full test 02a, 2026-12-17).
            ready_c3 = _app_ready("character-3")
            if ready_c3 is None:
                return ""
            if len(valid_refs) > 3:
                log.warning("FLUX 3 Image Klein takes 3 reference pictures: %s left out",
                            ", ".join(p.name for p in valid_refs[3:]))
            three = (valid_refs[:3] * 3)[:3]                       # fewer than 3: the first ones again
            ad, _ = ready_c3
            with tempfile.TemporaryDirectory(prefix="studio-comfy-flux3-refs-") as tmp_:
                res = runner.run({
                    "app_dir": str(ad),
                    "values": {"photo1": str(three[0]), "photo2": str(three[1]), "photo3": str(three[2]), "scene": prompt,
                               "aspect": flux3_aspect(aspect_ratio), "resolution": 1, "steps": 16, "seed": seed},
                    "output_dir": tmp_,
                })
                produced = Path(str(res.get("output_path") or ""))
                if produced.is_file() and produced.stat().st_size > 100:
                    out_png.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(produced, out_png)
                    return "comfyui:flux3-image-klein+refs"
            return ""
        if model.strip().lower() in FLUX3_MODEL_NAMES:
            # FLUX 3 Image Klein (model pack image-flux3): its Create Image app, the prompt as typed (no upsampler)
            ready_f3 = _app_ready("create-image")
            if ready_f3 is None:
                return ""
            ad, _ = ready_f3
            with tempfile.TemporaryDirectory(prefix="studio-comfy-flux3-") as tmp_:
                res = runner.run({
                    "app_dir": str(ad),
                    "values": {"prompt": prompt, "expand": False, "aspect": flux3_aspect(aspect_ratio), "resolution": 1, "seed": seed},
                    "output_dir": tmp_,
                })
                produced = Path(str(res.get("output_path") or ""))
                if produced.is_file() and produced.stat().st_size > 100:
                    out_png.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(produced, out_png)
                    return "comfyui:flux3-image-klein"
            return ""
        if model.strip().lower() in ZIMAGE_MODEL_NAMES and not gguf_ready:
            # Z-Image-Turbo: its GGUF workflow when downloaded (gguf_ready above), else the Z-Image app (model pack "image")
            ready_zi = _app_ready("z-image")
            if ready_zi is None:
                return ""
            ad, _ = ready_zi
            zw, zh = zimage_size(aspect_ratio)
            with tempfile.TemporaryDirectory(prefix="studio-comfy-zimage-") as tmp_:
                res = runner.run({
                    "app_dir": str(ad),
                    "values": {"prompt": prompt, "width": zw, "height": zh, "steps": 8, "seed": seed},
                    "output_dir": tmp_,
                })
                produced = Path(str(res.get("output_path") or ""))
                if produced.is_file() and produced.stat().st_size > 100:
                    out_png.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(produced, out_png)
                    return "comfyui:z-image-turbo"
            return ""
        if not gguf_ready:
            # a model ComfyUI has no GGUF workflow for (FLUX.1 Dev / Schnell / Kontext): sd-cli makes it, never Z-Image in its place
            return ""
    if gguf_ready and runner.has_node("UnetLoaderGGUF") and runner.has_node("CLIPLoaderGGUF"):
        for chosen in gguf_ready:
            files = resolve_gguf_model_files(chosen, models_root=models_root)
            spec = GGUF_MODEL_SPECS[chosen]
            if files is None:
                continue
            try:
                w, h = compute_flux2_dimensions(aspect_ratio)
                is_single = (aspect_ratio == "1:1") if single_subject is None else bool(single_subject)
                neg_prompt = (
                    "multiple views, turnaround sheet, character sheet, grid, collage, split screen, multiple people, duplicate figure, text, watermark"
                    if is_single
                    else "multiple views, turnaround sheet, character sheet, grid, collage, split screen, text, watermark"
                )
                if extra_negative.strip():
                    neg_prompt = f"{neg_prompt}, {extra_negative.strip()}"

                uploaded_refs: list[str] = []
                if valid_refs and spec.get("supports_ref_images"):
                    for rp in valid_refs[:_ref_cap()]:
                        uploaded_refs.append(runner.upload_image(rp))

                effective_init = (
                    init_image
                    if (init_image and init_image.is_file() and init_image.stat().st_size > 100)
                    else (valid_refs[0] if (valid_refs and init_strength is not None) else None)
                )
                uploaded_init: str | None = None
                eff_denoise = 1.0
                # For 4-step FLUX.2 Klein with ReferenceMultiLatent, high-strength style conversion (>= 0.55)
                # works far better starting from EmptyFlux2LatentImage (full 4 steps) instead of double-locking
                # the raw photo latent with only 2 partial denoise steps. Tight edits (< 0.55) keep VAEEncode init.
                same_as_ref = bool(
                    uploaded_refs
                    and effective_init is not None
                    and valid_refs
                    and effective_init.resolve() == valid_refs[0].resolve()
                )
                use_init_latent = (
                    init_strength is not None
                    and effective_init is not None
                    and not (spec["kind"] == "flux2" and same_as_ref and float(init_strength) >= 0.55)
                )
                if use_init_latent and effective_init is not None and init_strength is not None:
                    uploaded_init = runner.upload_image(effective_init)
                    eff_denoise = max(0.05, min(1.0, float(init_strength)))

                if spec["kind"] == "flux2":
                    wf = build_flux2_klein_gguf_workflow(
                        prompt=prompt,
                        unet_name=files["unet"],
                        clip_name=files["clip"],
                        vae_name=files["vae"],
                        width=w,
                        height=h,
                        steps=int(spec["steps"]),
                        cfg=float(spec["cfg"]),
                        seed=seed,
                        ref_image_names=uploaded_refs,
                        init_image_name=uploaded_init,
                        denoise=eff_denoise,
                        negative_prompt=neg_prompt,
                    )
                else:
                    wf = build_z_image_gguf_workflow(
                        prompt=prompt,
                        unet_name=files["unet"],
                        clip_name=files["clip"],
                        vae_name=files["vae"],
                        width=w,
                        height=h,
                        steps=int(spec["steps"]),
                        cfg=float(spec["cfg"]),
                        seed=seed,
                        init_image_name=uploaded_init,
                        denoise=eff_denoise,
                    )

                with tempfile.TemporaryDirectory(prefix="studio-comfy-gguf-") as tmp_:
                    res = runner.run_workflow(
                        wf,
                        output_dir=Path(tmp_),
                        app_id=f"gguf-{chosen}",
                        model_cache_key=f"{chosen}:{files['unet']}:{files['clip']}:{files['vae']}",
                        min_vram_gb=float(spec.get("vram_gb") or 6.0),
                        declared_nodes=["9"],
                    )
                    produced = Path(str(res.get("output_path") or ""))
                    if produced.is_file() and produced.stat().st_size > 100:
                        out_png.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(produced, out_png)
                        return f"comfyui:{chosen}"
            except Exception as exc:
                log.warning("ComfyUI GGUF model %s failed (%s); trying next GGUF model", chosen, exc)
        if model:
            return ""                                # a model picked by name failed: say so, never Z-Image in its place

    if require_ref and valid_refs:
        # Never fall through to text-only z-image when reference images are required
        return ""

    # 3. Legacy safetensors `apps/z-image` text-to-image fallback
    ready_z = _app_ready("z-image")
    if ready_z is None:
        return ""
    app_dir, _ = ready_z
    w, h = compute_dimensions(1024, aspect_ratio)
    with tempfile.TemporaryDirectory(prefix="studio-comfy-") as tmp_:
        res = runner.run({
            "app_dir": str(app_dir),
            "values": {"prompt": prompt, "width": w, "height": h, "steps": 8, "seed": seed},
            "output_dir": tmp_,
        })
        produced = Path(str(res.get("output_path") or ""))
        if produced.is_file() and produced.stat().st_size > 100:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(produced, out_png)
            return "comfyui:z-image"
    return ""


_REF_CAP = threading.local()


def _ref_cap() -> int:
    """How many reference pictures the image model gets: 4, or 5 while a Step 18 keyframe carries its Blender layout
    as the last picture (`_ref_limit`)."""
    return int(getattr(_REF_CAP, "n", 4))


@contextlib.contextmanager
def _ref_limit(n: int):
    old = getattr(_REF_CAP, "n", None)
    _REF_CAP.n = max(1, int(n))
    try:
        yield
    finally:
        if old is None:
            del _REF_CAP.n
        else:
            _REF_CAP.n = old


def _try_sd_cli_image(
    prompt: str,
    out_png: Path,
    aspect_ratio: str = "16:9",
    model_id: str | None = None,
    ref_images: list[Path] | None = None,
    seed: int = -1,
    init_strength: float | None = None,
    init_image: Path | None = None,
    mask_image: Path | None = None,
    prefer_edit: bool = False,
    require_ref: bool = False,
    extra_negative: str = "",
    single_subject: bool | None = None,
    prefer_angles: bool = False,
) -> str:
    """Run local `sd-cli` with the best installed free model on disk (FLUX.1 Kontext Dev / FLUX.2 Klein 9B / 4B)."""
    from local_runners.sd_cli_runner import MODEL_CATALOG, SdCliRunner

    runner = SdCliRunner()
    if not runner.is_installed():
        return ""
    valid_refs = [p for p in (ref_images or []) if p and p.is_file() and p.stat().st_size > 100]
    explicit = (model_id or "").removeprefix("sd_cli:").strip()
    candidates: list[str]
    if explicit:
        candidates = [explicit]
    else:
        if valid_refs:
            try:
                ref_ready = runner.ready_models(require_ref_support=True, prefer_edit=prefer_edit)
            except TypeError:
                ref_ready = runner.ready_models(require_ref_support=True)
        else:
            ref_ready = []
        if require_ref and valid_refs and not ref_ready:
            return ""
        all_ready = runner.ready_models()
        ready = list(dict.fromkeys([*ref_ready, *all_ready])) if not require_ref else list(ref_ready)
        if not ready:
            return ""
        # Respect per-step default model saved in <project>/step_models.json when installed,
        # while keeping remaining ready models as automatic fallbacks if one crashes.
        step_pref = _infer_step_default_model(out_png)
        if step_pref and step_pref in ready:
            candidates = [step_pref, *(m for m in ready if m != step_pref)]
        else:
            candidates = ready

    is_single = (aspect_ratio == "1:1") if single_subject is None else bool(single_subject)
    neg_prompt = (
        "multiple views, turnaround sheet, character sheet, grid, collage, split screen, multiple people, duplicate figure, text, watermark"
        if is_single
        else "multiple views, turnaround sheet, character sheet, grid, collage, split screen, text, watermark"
    )
    if extra_negative.strip():
        neg_prompt = f"{neg_prompt}, {extra_negative.strip()}"

    last_err: Exception | None = None
    for chosen in candidates:
        spec: dict[str, Any] = {
            "model": chosen,
            "prompt": prompt,
            "negative_prompt": neg_prompt,
            "aspect_ratio": aspect_ratio,
            "seed": seed,
            "output_path": str(out_png),
        }
        if valid_refs:
            spec["ref_images"] = [str(p) for p in valid_refs[:_ref_cap()]]
        effective_init = init_image if (init_image and init_image.is_file() and init_image.stat().st_size > 100) else (valid_refs[0] if valid_refs else None)
        entry_kind = str((MODEL_CATALOG.get(chosen) or {}).get("kind") or "")
        same_as_ref = bool(
            valid_refs
            and effective_init is not None
            and effective_init.resolve() == valid_refs[0].resolve()
        )
        # Match _try_comfyui_image: for 4-step FLUX.2 Klein (and FLUX.1 Kontext) with -r reference conditioning,
        # high-strength style conversion (>= 0.55) MUST start from pure noise (full steps) instead of double-locking
        # the raw photographic latent with -i + --strength (which leaves only ~2 denoise steps and outputs the raw photo).
        use_init_latent = (
            init_strength is not None
            and effective_init is not None
            and not (entry_kind in ("flux2", "flux_kontext") and same_as_ref and float(init_strength) >= 0.55)
        )
        if use_init_latent and effective_init is not None and init_strength is not None:
            spec["init_image"] = str(effective_init)
            spec["strength"] = float(init_strength)
        if mask_image is not None and mask_image.is_file() and mask_image.stat().st_size > 100:
            spec["mask_image"] = str(mask_image)
        try:
            res = runner.run(spec)
            if out_png.is_file() and out_png.stat().st_size > 100:
                return f"sd_cli:{res.get('model') or chosen}"
        except Exception as exc:
            last_err = exc
            log.warning("sd-cli model %s failed (%s); trying next fallback if available", chosen, exc)
            if getattr(exc, "winerror", None) == 4551 or "Application Control policy" in str(exc):
                raise
    if last_err is not None:
        raise last_err
    return ""


def _succinct_image_prompt(prompt: str) -> str:
    """A still picture's prompt without repeated sentences and video camera-motion phrases. Never cut for its length: a
    950-character limit here took the end off the cast sheets' prompts (2026-12-26)."""
    text = re.sub(r"\s+", " ", str(prompt or "")).strip()
    if not text:
        return ""
    # Strip camera-motion phrases (camera movement belongs in Step 19 video prompts, not still images)
    text = re.sub(r",?\s*\b(?:pan|tilt|truck|dolly|push in|pull out|crane|tracking|handheld)\s+camera\s+movement\b", "", text, flags=re.IGNORECASE)
    # Deduplicate repeated sentences/clauses while preserving order
    seen: set[str] = set()
    kept: list[str] = []
    for seg in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = seg.strip()
        if not s:
            continue
        norm = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
        if not norm or norm in seen:
            continue
        seen.add(norm)
        kept.append(s)
    return " ".join(kept)


def _render_keyframe_local_or_gemini(
    prompt: str,
    out_png: Path,
    aspect_ratio: str = "16:9",
    ref_images: list[Path] | None = None,
    engine: str = "auto",
    *,
    view: str = "",
    angle_move: str = "",
    seed: int = -1,
    init_strength: float | None = None,
    init_image: Path | None = None,
    mask_image: Path | None = None,
    prefer_edit: bool = False,
    require_ref: bool = False,
    bypass_cache: bool = False,
    fresh_seed: bool = False,
    extra_negative: str = "",
    as_typed: bool = False,
    formula: str = "",
    model: str = "",  # Explicit model override (e.g., "flux2_klein_4b", "sdxl", "qwen_image_21", etc.)
) -> str:
    """Route Step 12/18 image generation through Local-GPU runners first (ComfyUI -> sd-cli), then Gemini API, never caching placeholders."""
    import hashlib
    from local_runners.asset_cache import asset_cache_enabled, compute_cache_key, get_default_asset_cache
    import run_gemini_omni

    # as_typed (Single Prompts): the prompt goes to the model as typed, only its spacing tidied: no sentences dropped as
    # repeats, no camera words removed
    prompt = (_succinct_image_prompt(prompt) if not as_typed
              else re.sub(r"\s+", " ", str(prompt or "")).strip())
    # Every picture prompt is held to its Prompt Library formula here, as it is sent: an edit of a picture to Image to
    # Image, everything else to Text to Image (`formula` says so when the arguments do not). Recorded, not changed.
    from studio_app import prompt_formulas
    is_edit = bool(prefer_edit or init_image or mask_image or angle_move)
    follows = prompt_formulas.report(prompt, formula or ("i2i" if is_edit else "t2i"), negative=extra_negative)
    if follows["message"]:
        log.info("prompt of %s: %s", out_png.name, follows["message"])
    from studio_app import item_edits
    if avoid := item_edits.of_picture(out_png).get("avoid", "").strip():      # the words the user wants kept out of this item
        extra_negative = ", ".join(x for x in (extra_negative.strip(), avoid) if x)
    from studio_app import picture_qa
    if fix := picture_qa.fix_of(out_png):                       # made again by the film's run: what was wrong with the one before
        prompt = picture_qa.with_fix(prompt, fix)
        extra_negative = ", ".join(x for x in (extra_negative.strip(), str(fix.get("avoid") or "")) if x)
    eng = _keyframe_engine(out_png, str(engine or "auto").strip().lower())
    ref_fingerprints: list[str] = []
    ref_digests: list[str] = []
    for rp in (ref_images or []):
        if rp and rp.is_file():
            try:
                digest = hashlib.sha256(rp.read_bytes()).hexdigest()[:16]
                ref_fingerprints.append(f"{rp}:{digest}")
                ref_digests.append(digest)
            except OSError:
                ref_fingerprints.append(str(rp))

    init_digest = ""
    if init_image and init_image.is_file():
        try:
            init_digest = hashlib.sha256(init_image.read_bytes()).hexdigest()[:16]
        except OSError:
            init_digest = str(init_image)
    mask_digest = ""
    if mask_image and mask_image.is_file():
        try:
            mask_digest = hashlib.sha256(mask_image.read_bytes()).hexdigest()[:16]
        except OSError:
            mask_digest = str(mask_image)

    from studio_app import made_from
    # Every image render is deterministic from its inputs (prompt, reference image bytes, mask/init bytes,
    # aspect ratio, view, angle, negative prompt) unless fresh_seed=True (explicit Re-roll) is requested.
    effective_seed = int(seed)
    if fresh_seed:                                             # chosen here, not in the runner: the record names it
        import random
        effective_seed = random.randint(1, 2_000_000_000)
    elif effective_seed < 0:
        det_h = hashlib.sha256()
        det_blob = json.dumps(
            {
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "view": view,
                "angle_move": angle_move,
                "init_strength": init_strength,
                "prefer_edit": bool(prefer_edit),
                "extra_negative": extra_negative,
                "refs": ref_digests,
                "init": init_digest,
                "mask": mask_digest,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        det_h.update(det_blob.encode("utf-8", errors="ignore"))
        effective_seed = (int.from_bytes(det_h.digest()[:4], "little") % 2_000_000_000) + 1

    cache_inputs = {
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "engine": eng,
        "seed": effective_seed,
        "init_strength": init_strength,
        "init_image": init_digest,
        "mask_image": mask_digest,
        "angle_move": angle_move,
        "prefer_edit": prefer_edit,
        "extra_negative": extra_negative,
        "refs": ref_digests or ref_fingerprints,
    }
    picked = _infer_step_default_model(out_png)
    if picked:                          # another model draws another picture: never the saved one of the model before
        cache_inputs["model_pick"] = picked
    if asset_cache_enabled() and not bypass_cache:
        cache = get_default_asset_cache()
        ckey = compute_cache_key("v2_image_render", "1.0", cache_inputs, output_path=str(out_png))
        hit = cache.try_restore(ckey, out_png)
        if hit and hit.get("model") != "local_storyboard_synth" and out_png.is_file():
            made_from.drawn(out_png, effective_seed, prompt)
            return f"cache:{hit.get('model') or eng}"

    api_key = run_gemini_omni.get_gemini_api_key()
    prefer_local = eng not in ("gemini", "cloud")

    _record_media_debug(
        {
            "prompt": prompt,
            "prompt_formula": follows,
            "extra_negative": extra_negative,
            "aspect_ratio": aspect_ratio,
            "engine": eng,
            "seed": effective_seed,
            "prefer_local": prefer_local,
            "prefer_edit": bool(prefer_edit),
            "init_strength": init_strength,
            "view": view,
            "angle_move": angle_move,
            "ref_images": [str(p.name) for p in (ref_images or []) if p],
            "out_png": str(out_png.name),
        }
    )

    model_used = ""
    if prefer_local:
        step_pref = _infer_step_default_model(out_png)
        wants_comfy_pref = step_pref in ("comfyui", "comfyui:angles", "pack:image-qwen-edit")
        if not model and step_pref.lower() in FLUX3_MODEL_NAMES | ZIMAGE_MODEL_NAMES:
            # an image pack picked for the step (Step 03 or Models & Hardware): FLUX 3 Image Klein or Z-Image-Turbo draw
            # through their ComfyUI apps, by name, as in Create Anything (the pick was otherwise ignored)
            model = step_pref
            wants_comfy_pref = True

        def _run_comfy() -> str:
            try:
                return _try_comfyui_image(
                    prompt,
                    out_png,
                    aspect_ratio,
                    ref_images=ref_images,
                    view=view,
                    angle_move=angle_move,
                    seed=effective_seed,
                    init_strength=init_strength,
                    init_image=init_image,
                    require_ref=require_ref,
                    extra_negative=extra_negative,
                    single_subject=(aspect_ratio == "1:1"),
                    prefer_angles=wants_comfy_pref,
                    model=model,  # Pass explicit model
                )
            except TypeError:
                return _try_comfyui_image(
                    prompt,
                    out_png,
                    aspect_ratio,
                    ref_images=ref_images,
                    view=view,
                    angle_move=angle_move,
                    model=model,  # Pass explicit model
                )

        def _run_sd() -> str:
            return _try_sd_cli_image(
                prompt,
                out_png,
                aspect_ratio,
                model_id=model,  # Pass explicit model if provided
                ref_images=ref_images,
                seed=effective_seed,
                init_strength=init_strength,
                init_image=init_image,
                mask_image=mask_image,
                prefer_edit=prefer_edit,
                require_ref=require_ref,
                extra_negative=extra_negative,
                single_subject=(aspect_ratio == "1:1"),
            )

        # Route priority:
        # - Explicit step default `comfyui` -> try ComfyUI (Qwen-Edit / GGUF) first, then sd-cli fallback
        # - Explicit angle_move or character rotation -> try ComfyUI `apps/angles` (Qwen-Image-Edit) first, then sd-cli
        # - Reference images or native --mask -> try sd-cli first (if available), automatically falling back to ComfyUI
        has_valid_refs = any(p and p.is_file() and p.stat().st_size > 100 for p in (ref_images or []))
        has_mask = bool(mask_image and mask_image.is_file() and mask_image.stat().st_size > 100)
        wants_comfy_angles = bool(angle_move or view in ("three_quarter", "profile")) and has_valid_refs and eng != "sd_cli"
        prefer_sd_for_refs = (
            (has_valid_refs or has_mask)
            and not wants_comfy_angles
            and not wants_comfy_pref
            and eng != "comfyui"
        )
        attempts = (_run_comfy, _run_sd) if (eng == "comfyui" or wants_comfy_pref) else (
            (_run_sd, _run_comfy) if (eng == "sd_cli" or prefer_sd_for_refs) else (_run_comfy, _run_sd)
        )
        sd_blocked_policy = False
        if step_pref.startswith("pack:"):              # a model added on Models & Hardware draws with its own workflow
            from . import model_add
            # a text-only app (Krea 2, MOSS-Image) draws only pictures made from words: one drawn from reference
            # pictures, masked, turned or started from another picture stays on the usual engines below
            from_pictures = has_valid_refs or has_mask or bool(angle_move) or bool(
                init_image and init_image.is_file() and init_image.stat().st_size > 100)
            if model_add.step_app_for(step_pref) and (not from_pictures or model_add.step_app_takes_image(step_pref)):
                model_used = model_add.step_render(step_pref, prompt, out_png, negative=extra_negative, seed=effective_seed,
                                                   aspect_ratio=aspect_ratio, ref_image=next(
                                                       (rp for rp in (ref_images or []) if rp and rp.is_file()), None))
        for fn in attempts if not model_used else ():
            try:
                model_used = fn()
                if model_used:
                    break
            except Exception as e:
                if getattr(e, "winerror", None) == 4551 or "Application Control policy" in str(e):
                    sd_blocked_policy = True
                log.warning("local image runner %s failed: %s", fn.__name__, e)

        if not model_used:
            if api_key and eng == "auto":
                model_used = _render_keyframe_gemini(prompt, out_png, aspect_ratio=aspect_ratio, ref_images=ref_images)
            elif sd_blocked_policy:
                raise PlanError(
                    "Local sd-cli was blocked by Windows Application Control and the local ComfyUI engine could not be reached "
                    "at http://127.0.0.1:8188 (check .local_ai/ComfyUI/comfyui_autostart.log or restart Studio)."
                )
            elif eng in ("local", "computer", "comfyui", "sd_cli"):
                raise PlanError(
                    "Local GPU image generation failed on ComfyUI (http://127.0.0.1:8188) and sd-cli. "
                    "Verify ComfyUI is running and the model pack is installed, or switch backend in Step 03 if you want external AI."
                )
            else:
                model_used = _synthesize_local_preview_png(prompt, out_png, aspect_ratio=aspect_ratio, ref_images=ref_images)
    else:
        model_used = _render_keyframe_gemini(prompt, out_png, aspect_ratio=aspect_ratio, ref_images=ref_images)

    if asset_cache_enabled() and out_png.is_file() and model_used and model_used != "local_storyboard_synth":
        cache = get_default_asset_cache()
        ckey = compute_cache_key("v2_image_render", "1.0", cache_inputs, output_path=str(out_png))
        cache.store(ckey, out_png, tool_name="v2_image_render", model=model_used)
    made_from.drawn(out_png, effective_seed, prompt)
    return model_used


def _render_keyframe_gemini(prompt: str, out_png: Path, aspect_ratio: str = "16:9", ref_images: list[Path] | None = None) -> str:
    """Generate a storyboard keyframe or turnaround PNG using Gemini Image Generation, attaching existing character reference images for visual consistency."""
    import base64
    import urllib.error
    import urllib.request
    import run_gemini_omni

    api_key = run_gemini_omni.get_gemini_api_key()
    if not api_key:
        raise PlanError("Gemini API key is not configured. Save your GEMINI_API_KEY in Step 03 first.")

    valid_refs: list[bytes] = []
    for rp in (ref_images or [])[:_ref_cap()]:
        try:
            if rp and rp.is_file() and rp.stat().st_size > 100:
                valid_refs.append(rp.read_bytes())
        except OSError:
            continue

    ref_clause = (
        "- REFERENCE IDENTITY LOCK: Match the EXACT face, hair, eyes, skin tone, age, and body proportions of the character(s) shown in the attached reference image(s). Apply ONLY the requested camera angle, pose, or explicit wardrobe change.\n"
        if valid_refs else ""
    )
    frame_hint = "square 1:1 SINGLE standalone character portrait (ONLY ONE figure in frame, NO multi-view sheet, NO collage, NO split panels, NO duplicate figures)" if aspect_ratio == "1:1" else "widescreen 16:9 film storyboard keyframe"
    full_prompt = (
        f"Generate a single clean cinematic {frame_hint} with NO text, NO captions, NO watermarks.\n"
        "STRICT CONTINUITY & SOLID-OBJECT PHYSICS RULES:\n"
        f"{ref_clause}"
        "- SOLID-OBJECT PHYSICS & ANATOMICAL INTEGRITY (CRITICAL): Strictly obey real-world solid-object physics, gravity, and depth occlusion. "
        "NO solid object may ever pass through, clip into, intersect, or fuse with another solid object. "
        "Arms, hands, fingers, heads, legs, feet, dog paws, dog tails, stuffed toys, chairs, tables, rugs, walls, and doors must be cleanly separated with realistic physical contact shadows resting ON surfaces (never floating, never merging, never clipping through limbs or furniture — unless explicitly described as a ghost/hologram).\n"
        "- WARDROBE LOCK: Keep every character's exact specified singular clothing (exact solid colors, exact top, bottoms, and footwear). Do NOT add stripes, patterns, or color changes that were not specified.\n"
        "- LOCATION LOCK: Keep the exact specified room/location, background props, and lighting consistent across every shot of this scene.\n\n"
        f"{prompt}"
    )
    models = ("gemini-2.5-flash-image", "gemini-3.1-flash-image-preview", "gemini-3.1-flash-lite-image")
    first_err: Exception | None = None
    last_err: Exception | None = None

    def _record_err(err: Exception) -> None:
        nonlocal first_err, last_err
        last_err = err
        msg = str(err)
        is_404 = "404" in msg or "NOT_FOUND" in msg
        if first_err is None or (("404" in str(first_err) or "NOT_FOUND" in str(first_err)) and not is_404):
            first_err = err

    if run_gemini_omni.sdk_available():
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        variants: list[tuple[int, Any]] = []
        if valid_refs:
            parts = [types.Part.from_bytes(data=b, mime_type="image/png") for b in valid_refs]
            parts.append(full_prompt)
            variants.append((len(valid_refs), parts))
        variants.append((0, full_prompt))

        for nrefs, contents_arg in variants:
            for m in models:
                try:
                    resp = client.models.generate_content(
                        model=m,
                        contents=contents_arg,
                        config=types.GenerateContentConfig(
                            response_modalities=["IMAGE"],
                            image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
                        ),
                    )
                    for part in getattr(resp, "parts", None) or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            raw = inline.data
                            if isinstance(raw, str):
                                raw = base64.b64decode(raw)
                            out_png.write_bytes(raw)
                            return f"{m}+ref({nrefs})" if nrefs else m
                except Exception as e:
                    _record_err(e)
                    continue

    rest_variants = []
    if valid_refs:
        rparts: list[dict[str, Any]] = [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b).decode("ascii")}} for b in valid_refs]
        rparts.append({"text": full_prompt})
        rest_variants.append((len(valid_refs), rparts))
    rest_variants.append((0, [{"text": full_prompt}]))

    for nrefs, rparts in rest_variants:
        payload = json.dumps({
            "contents": [{"parts": rparts}],
            "generationConfig": {
                "responseModalities": ["IMAGE", "TEXT"],
            },
        }).encode("utf-8")

        for m in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for cand in data.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        inline = part.get("inlineData") or part.get("inline_data") or {}
                        b64 = inline.get("data")
                        if b64:
                            out_png.write_bytes(base64.b64decode(b64))
                            return f"{m}+ref({nrefs})" if nrefs else m
            except urllib.error.HTTPError as e:
                try:
                    body = e.read().decode("utf-8", errors="ignore")[:300]
                except Exception:
                    body = str(e)
                _record_err(RuntimeError(f"HTTP {e.code}: {body}"))
                continue
            except Exception as e:
                _record_err(e)
                continue

    err_to_show = first_err or last_err
    raise PlanError(f"Keyframe image generation failed: {run_gemini_omni.sanitize_error(err_to_show) if err_to_show else 'no image returned'}")


def _load_project_cast_profiles(slug: str, pd: Path) -> list[dict[str, str]]:
    """Collect character names and descriptions for identity grouping and twin/non-twin checks."""
    import character_tokens

    chars: dict[str, dict[str, str]] = {}

    def _add(name: Any, desc: Any = "", prefer: bool = False) -> None:
        clean = str(name or "").strip()
        if not clean:
            return
        k = clean.lower()
        d = str(desc or "").strip()
        if k not in chars:
            chars[k] = {"name": clean, "desc": d}
        elif d and (prefer or not chars[k]["desc"]):
            chars[k]["desc"] = d

    for cb_file in (pd / f"{slug}.json", pd / "continuity.json"):
        if cb_file.is_file():
            try:
                cb = json.loads(cb_file.read_text(encoding="utf-8")) or {}
                for c in cb.get("characters") or []:
                    if isinstance(c, dict):
                        _add(c.get("name"), c.get("token") or c.get("description") or "")
                break
            except Exception as e:
                log.debug("continuity cast profile read failed (%s): %s", cb_file.name, e)
    cov_path = pd / "readin" / "coverage.json"
    if cov_path.is_file():
        try:
            cov = json.loads(cov_path.read_text(encoding="utf-8")) or {}
            for c in cov.get("characters") or []:
                if isinstance(c, dict):
                    _add(c.get("name"), c.get("description") or c.get("role") or "")
                elif isinstance(c, str):
                    _add(c)
        except Exception as e:
            log.debug("coverage cast profile read failed: %s", e)
    try:
        for ch in character_tokens.list_characters(slug) or []:
            if isinstance(ch, dict) and ch.get("name"):
                full_ch = character_tokens.load_character(slug, str(ch["name"])) or ch
                combined = ". ".join(
                    p.rstrip(". ")
                    for p in (
                        str(full_ch.get("visual_token") or full_ch.get("token") or "").strip(),
                        str(full_ch.get("description") or "").strip(),
                        str(full_ch.get("consistency_notes") or "").strip(),
                    )
                    if p
                )
                _add(ch["name"], combined, prefer=True)
    except Exception as e:
        log.debug("character_tokens cast profile read failed: %s", e)
    return list(chars.values())


def _find_character_turnaround_refs(
    pd: Path,
    char_name: str,
    prefer_outfit: str = "",
    exclude_path: Path | None = None,
    limit: int = 3,
    *,
    known_names: list[str] | None = None,
    overrides: dict[str, str] | None = None,
) -> list[Path]:
    """Find existing generated turnaround PNGs for a character and all same-canonical-identity variants."""
    import character_identity

    t_dir = pd / "assets" / "turnarounds"
    if not t_dir.is_dir():
        return []
    ov = overrides if overrides is not None else character_identity.load_identity_overrides(pd)
    refs = character_identity.find_canonical_character_refs(
        t_dir,
        char_name,
        prefer_outfit=prefer_outfit,
        exclude_path=exclude_path,
        known_names=known_names,
        overrides=ov,
        limit=limit,
    )
    return [p for p, _src in refs]


END_FRAME_ENGINES = ("wan2gp", "wan2gp_standard")        # the Step 19 engines that animate from a start to an end keyframe


def _video_uses_end_frame(pd: Path) -> bool:
    """True when the project's Step 19 pick animates to an end keyframe (Wan2GP). Auto starts with LTX (ComfyUI), which
    does not, so no end picture is drawn for it."""
    from studio_app import routes_get

    pick = str(routes_get._read_step_models(pd).get(str(step_numbers.VIDEO)) or "").strip().lower()
    pick = {"pack:video-wan2": "wan2gp"}.get(pick, pick)
    return any(pick == e or pick.startswith(e + ":") for e in END_FRAME_ENGINES)


def _keyframe_model_is_klein4b(pd: Path, out_png: Path, engine: str) -> bool:
    """The Step 18 picture is drawn by FLUX.2 Klein 4B (the render's engine, else the project's Step 18 pick)."""
    from studio_app import routes_get

    pick = engine.strip().lower()
    if pick in ("", "auto", "local", "computer", "comfyui"):
        pick = str(routes_get._read_step_models(pd).get(str(step_numbers.KEYFRAMES)) or "").strip().lower()
    return pick in ("flux2-klein-4b", "pack:image-flux2-klein") or "klein-4b" in pick or "klein_4b" in pick


def _size_guide_model_ok(pd: Path, shot_id: str, engine: str = "") -> bool:
    """The model that draws this shot follows the size guide: FLUX.2 Klein 4B does not (it put the boy behind the ottoman,
    2026-12-27), and it is the one that draws when nothing is picked."""
    out_png = pd / "keyframes" / f"{shot_id}.png"
    pick = engine.strip().lower()
    if pick in ("", "auto", "local", "computer"):
        pick = _infer_step_default_model(out_png).lower() or "flux2-klein-4b"
    return "klein-4b" not in pick and "klein_4b" not in pick


def _render_compiled_keyframe(r: Request, slug: str, pd: Path, shot_id: str, prompt: str, out_png: Path,
                              rel_url: str, found: list[Any]) -> dict[str, Any] | None:
    """Step 18 with the compiled prompt (shot_compiler): the approved pictures carry identity, the prompt names each
    picture's role and says only what the shot adds. No previous keyframe is chained in (a wrong leg was copied from
    shot to shot), the prompt is never cut, and the shot's end keyframe (`<shot>.end.png`) is rendered after it from
    the start keyframe, for Step 19. None when the shot is not in the shot list (the legacy builder takes it)."""
    from studio_app import crowd_passes, keyframe_context, keyframe_store, made_from, shot_compiler, shot_layout

    kf_ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    # the shot laid out in its set's 3D room (Step 18's Shot setup, shot_setup.py): the camera, everyone's place and size, one
    # moment each and the view of each character. None when the set has no 3D room: drawn the usual way below.
    import shot_setup
    setup = shot_setup.for_render(pd, slug, shot_id, r.body, kf_ctx)
    plan = shot_compiler.plan_shot(pd, slug, shot_id, ctx=kf_ctx, changes=setup["changes"] if setup else None)
    if plan is None:
        return None
    if setup is not None:
        prompt = plan["prompt"]          # the setup's words (its moments, no blocking): the card's stored prompt is the old one
    # three or more characters: drawn in two passes, the rest added at their true sizes (crowd_passes.py)
    crowded = crowd_passes.applies(pd, list(plan["cast"]), r.body, shot_id) and setup is None
    # the keyframe model draws; the edit model (Step 18's Edit model, or the shot's own) fixes what the check finds
    edit_id = crowd_passes.edit_model(pd, shot_id, r.body)
    edit_ok = bool(edit_id) and crowd_passes.edit_ready(edit_id) and r.body.get("edit_fix") is not False
    fix_note: dict[str, Any] = {}
    refs: list[Path] = list(plan["refs"])
    labels = " ".join(str(x.get("label") or "") for x in plan["roles"] if x.get("label"))
    # your own prompt keeps its words; the picture roles go in front when it does not name them
    sent = prompt if (not labels or re.search(r"(?i)\bimage\s+1\b", prompt)) else f"{labels} {prompt}"
    sent = cast_records_strip(sent)
    # the shot laid out in 3D (Blender): where each one stands, how big, sitting or standing, the camera. It goes in
    # as the last picture, named as a sketch to copy places and sizes from only (as the start image it was ignored
    # with reference pictures, and without them FLUX.2 klein painted its grey blocks; robot film 2026-12-11)
    # the set's picture with the cast in it at their true sizes (size_guide.py) instead of the empty set, once the user
    # has given the set its scale in Step 13
    guide = None
    if setup is not None:
        # the 3D guide is image 1 in the place of the empty set: the keyframe redraws it
        guide = setup["guide"]
        if any(x.get("role") == "set" for x in plan["roles"]):
            sent, refs = size_guide_apply(sent, refs, plan["roles"], guide, str(plan.get("set") or "set"))
        else:
            sent, refs = f"{shot_setup.QWEN_LEAD} {sent}", [Path(guide["path"]), *refs]
    elif r.body.get("size_guide") is not False and _size_guide_model_ok(pd, shot_id, str(r.body.get("engine") or "")):
        from studio_app import size_guide
        try:
            guide = size_guide.make(pd, plan, shot_id)
        except Exception as e:  # noqa: BLE001  the shot is drawn without it
            log.warning("Step 18 %s: no size guide: %s", shot_id, e)
        if guide is not None:
            sent, refs = size_guide.apply(sent, refs, plan["roles"], guide, str(plan.get("set") or "set"))
            crowded = False                 # everyone is in the guide already: one drawing, not the two passes
    use_layout = r.body.get("use_blender_layout") if guide is None else False      # one guide, not two
    if use_layout is None:      # on unless turned off for this render or for the Studio (STUDIO_SHOT_LAYOUTS=0)
        use_layout = os.environ.get("STUDIO_SHOT_LAYOUTS", "1").strip().lower() not in ("0", "false", "no", "off")
        # ...and off where the grey sketch does more harm than good (Gemini B2): FLUX.2 Klein 4B copies its blocks into
        # the picture, and with three or more pictures already (cast, props, set) one more crowds out the cast
        if use_layout and (crowded or len(refs) >= 3 or _keyframe_model_is_klein4b(pd, out_png, str(r.body.get("engine") or ""))):
            use_layout = False
    # the ComfyUI graph takes 4 pictures: there the layout goes in only when the plan leaves room
    room = len(refs) < 4 or "comfyui" not in (str(r.body.get("engine") or "auto").strip().lower(), _infer_step_default_model(out_png))
    layout = _shot_layout_picture(pd, shot_id, plan) if (bool(use_layout) and room) else None
    if layout is not None:
        n_lay = len(refs) + 1
        set_n = next((int(x["image"]) for x in plan["roles"] if x.get("role") == "set"), 0)
        lay_label = shot_layout.layout_label(n_lay, set_n)
        refs.append(layout)
        last = next((x.get("label") for x in reversed(plan["roles"]) if x.get("label")), "")
        k = sent.find(last) if last else -1
        sent = (sent[:k + len(last)] + " " + lay_label + sent[k + len(last):]) if k >= 0 else f"{lay_label} {sent}"
    fresh_seed = bool(r.body.get("fresh_seed", False))
    seed = -1 if fresh_seed else int(keyframe_context.compute_scene_seed(slug, plan["scene_id"] or shot_id))
    aspect = str(r.body.get("aspect_ratio") or "16:9")
    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    style_negatives = str(kf_ctx.get("style_negatives") or "")

    def draw(text: str, out: Path, images: list[Path], sd: int, fresh: bool) -> str:
        if setup is not None and setup["model"] == "qwen_edit" and images:
            # Qwen-Image-Edit paints over the guide (image 1) with up to two character pictures
            import random as _r
            sd = sd if sd >= 0 else _r.randint(1, 2_000_000_000)
            words = shot_setup.qwen_prompt(text) if not text.startswith(shot_setup.QWEN_LEAD) else text
            crowd_passes.qwen_edit(images[0], list(images[1:3]), words, out, sd)
            made_from.drawn(out, sd, words)
            return "qwen-image-edit-2509 (shot setup)"
        with _ref_limit(max(4, len(images))):
            return _render_keyframe_local_or_gemini(
                text, out, aspect_ratio=aspect, ref_images=images, engine=req_engine, seed=sd, bypass_cache=fresh,
                fresh_seed=fresh, extra_negative=style_negatives, as_typed=True)

    shot_entry = _shot_entry(pd, shot_id)
    import random
    pics = crowd_passes.pictures_of(plan, list(plan["cast"]))

    def edit_fixer(png: Path, names: list[str]):
        """The edit model's fix of `png` for the cast `names` (None without a ready edit model)."""
        if not edit_ok:
            return None

        def fix(faults: list[str]) -> None:
            before = made_from.drawn_with(png)
            fix_note.update(crowd_passes.fix(pd, png, names, faults, random.randint(0, 2**31 - 1), pictures=pics,
                                             model=edit_id), faults=faults, model=edit_id)
            if before:                         # still that drawing, corrected
                made_from.drawn(png, before["seed"], before["sent_prompt"])
        return fix

    def retries(n: int) -> int:                # the edit is one more try than the draws asked for
        return 0 if r.body.get("cast_retry") is False else n + (1 if edit_ok else 0)

    crowd: dict[str, Any] = {}
    if crowded:
        seed = seed if seed >= 0 else random.randint(1, 2_000_000_000)
        try:
            crowd = crowd_passes.draw(
                pd, slug, shot_id, out_png, list(plan["cast"]), ctx=kf_ctx, render=draw, plan=plan,
                seed=seed,
                check=lambda png, names, again, n: _cast_checked_picture(
                    pd, png, names, part_shot=_is_part_shot(shot_entry), again=again, tries=retries(n),
                    edit_fix=edit_fixer(png, names)))
        except Exception as e:  # noqa: BLE001  the shot is drawn the usual way
            log.warning("Step 18 %s: two-pass drawing failed: %s", shot_id, e)
            crowd = {"passed": False, "why": str(e)[-300:]}
    if crowd.get("passed"):
        model_used, cast_qa = str(crowd["model"]), dict(crowd["qa"])
    else:
        if crowd:
            log.info("Step 18 %s: two passes did not pass (%s); drawn in one", shot_id, crowd.get("why"))
        model_used = draw(sent, out_png, refs, seed, fresh_seed)
        cast_qa = _cast_checked_picture(
            pd, out_png, list(plan["cast"]), part_shot=_is_part_shot(shot_entry),
            again=lambda: draw(sent, out_png, refs, -1, True),
            again_patched=lambda faults: draw(_patched_prompt(pd, sent, faults), out_png, refs, -1, True),
            tries=retries(2), edit_fix=edit_fixer(out_png, list(plan["cast"])))
    if cast_qa.get("fixed_by") == "edit" and edit_id:
        model_used = f"{model_used} + {edit_id} (fix)"
    crowd_note = ({k: crowd.get(k) for k in ("passed", "pass1", "added", "prompts", "lineup", "why")} if crowd else {})

    # the end keyframe: where the shot arrives (Step 19 animates from the start picture to it)
    end_info: dict[str, Any] = {"rendered": False}
    end_png = out_png.with_name(f"{shot_id}.end.png")
    # only a video model that animates to an end picture uses it (Wan2GP): for LTX, MiniMax H3 or Pika it was a second
    # picture drawn and checked for every shot and never seen (Gemini B3). end_frame=true asks for it all the same.
    want_end = r.body.get("end_frame")
    if want_end is None:
        want_end = _video_uses_end_frame(pd)
    if bool(want_end):
        end_plan = shot_compiler.plan_end(pd, slug, shot_id, out_png, ctx=kf_ctx)
        if end_plan is not None:
            try:
                draw(end_plan["prompt"], end_png, list(end_plan["refs"]), seed, fresh_seed)
                end_qa = _cast_checked_picture(
                    pd, end_png, list(end_plan["cast"]), part_shot=_is_part_shot(shot_entry),
                    again=lambda: draw(end_plan["prompt"], end_png, list(end_plan["refs"]), -1, True),
                    tries=0 if r.body.get("cast_retry") is False else 1)
                end_info = {"rendered": end_png.is_file(), "prompt": end_plan["prompt"],
                            "references": [str(x) for x in end_plan["refs"]],
                            "image_url": f"/file/{slug}/keyframes/{end_png.name}",
                            "cast_check": {k: end_qa.get(k) for k in ("ran", "passed", "problems", "rerenders")}}
                # an end picture that is the start picture again pins the clip still (Wan holds both ends):
                # it is kept only when the shot visibly changes, else Step 19 animates from the start alone
                changed = shot_compiler.changed_share(out_png, end_png) if end_png.is_file() else 0.0
                end_info["changed_share"] = round(changed, 3)
                if end_png.is_file() and changed < shot_compiler.END_MIN_CHANGE:
                    end_png.unlink(missing_ok=True)
                    end_info.update(rendered=False, dropped="the end picture is the start picture again "
                                                            f"({changed:.1%} of it changed)")
            except Exception as e:  # noqa: BLE001  the start keyframe stands; Step 19 animates from it alone
                log.warning("Step 18 %s: end keyframe failed: %s", shot_id, e)
                end_info = {"rendered": False, "error": str(e)[-300:]}
    elif end_png.is_file():
        end_png.unlink(missing_ok=True)       # a stale end picture would steer a clip of a changed shot

    drawn = made_from.drawn_with(out_png)      # of several tries, the one that was kept
    sent, seed = str(drawn.get("sent_prompt") or sent), int(drawn.get("seed", seed))
    setup_note: dict[str, Any] = {}
    if setup is not None:
        # is each character where it was put, and the same character as its picture (the local vision model)
        looked = shot_setup._file_digest(out_png)           # the picture the checks look at (another tool may replace it)
        checks = shot_setup.identity_checks(pd, out_png, setup["res"]) if out_png.is_file() else []
        setup_note = {"camera": setup["res"]["cam"].get("label"), "model": setup["model"], "guide": str(guide["path"]),
                      "checks": checks, "picture": looked}
        shot_setup.update(pd, lambda d: d["shots"].setdefault(shot_id, {}).update(checks=checks, checks_for=looked, kept=None))
    keyframe_store.record_render(pd, shot_id, {
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "prompt": prompt,
        "sent_prompt": sent,
        "prompt_mode": "compiled",
        "model": model_used,
        "engine": req_engine,
        "seed": seed,
        "references": [str(x) for x in refs],
        "sources": made_from.sources(pd, plan["refs"], plan["roles"]),      # also those a size guide put into one picture
        "roles": [{k: v for k, v in x.items() if k != "path"} for x in plan["roles"]],
        "characters": plan["cast"],
        "layout": str(layout) if layout is not None else "",
        "size_guide": str(guide["path"]) if guide is not None else "",
        "rendered_with_findings": [p for p, _ in found],
        "cast_check": {k: cast_qa.get(k) for k in ("ran", "off", "passed", "problems", "figures", "rerenders", "model",
                                                   "fixed_by")},
        "end_frame": end_info,
        "crowd_passes": crowd_note,
        "edit_model": edit_id,
        "edit_fix": fix_note,
        "shot_setup": setup_note,
    })
    if _is_monochrome_project(str(kf_ctx.get("look") or ""), str(kf_ctx.get("style_prefix") or ""), pd):
        _enforce_monochrome_png(out_png)
        if end_png.is_file():
            _enforce_monochrome_png(end_png)
    return {
        "status": "ok", "id": shot_id, "image_url": rel_url, "model": model_used, "prompt": prompt,
        "sent_prompt": sent, "prompt_mode": "compiled", "refs_used": len(refs),
        "roles": [{k: v for k, v in x.items() if k != "path"} for x in plan["roles"]],
        "resolved_characters": plan["cast"], "seed_used": seed, "continuity_mode": "references",
        "cast_check": {k: cast_qa.get(k) for k in ("ran", "passed", "problems", "rerenders", "fixed_by")},
        "end_frame": end_info,
        "crowd_passes": crowd_note,
        "edit_model": edit_id,
        "edit_fix": fix_note,
        "layout_url": f"/file/{slug}/{'/'.join(shot_layout.LAYOUT_DIR)}/{layout.name}" if layout is not None else "",
    }


def _shot_layout_picture(pd: Path, shot_id: str, plan: dict[str, Any]) -> Path | None:
    """The shot's Blender layout picture (rendered now when missing or out of date), or None when Blender is not
    installed, the shot has nobody and nothing to place, or the render failed: the keyframe is then drawn without it."""
    from studio_app import shot_layout

    try:
        spec = shot_layout.layout_spec(pd, plan)
        if not spec["items"]:
            return None
        spec["shot_id"] = shot_id
        return shot_layout.ensure_layouts(pd, {shot_id: spec}).get(shot_id)
    except Exception as e:  # noqa: BLE001  the keyframe is drawn without a layout
        log.warning("Step 18 %s: no Blender layout (%s)", shot_id, e)
        return None


def size_guide_apply(sent: str, refs: list[Path], roles: list[dict[str, Any]], guide: dict[str, Any], place: str):
    from studio_app import size_guide
    return size_guide.apply(sent, refs, roles, guide, place)


def cast_records_strip(text: str) -> str:
    import cast_records
    return cast_records.strip_notes(text)


@route("POST", "/api/v2_keyframe_render")
@keyframe_busy.one_at_a_time("Drawing the keyframe")
def _v2_keyframe_render(r: Request):
    """Generate or upload a storyboard keyframe PNG in <project>/keyframes/<shot_id>.png."""

    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    if not slug or not shot_id:
        raise PlanError("project and id are required")

    pd = pdir(slug, "book")
    kf_dir = pd / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    out_png = kf_dir / f"{shot_id}.png"
    rel_url = f"/file/{slug}/keyframes/{shot_id}.png"

    # Refuse to overwrite a locked keyframe
    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    if shot_id in (meta.get("locked") or []):
        raise PlanError(f"Keyframe {shot_id} is locked. Unlock it first before re-rolling or replacing it.")

    # Persist the prompt sent (and its text file). It is marked as yours only when it differs from what the builder
    # makes for the shot: a Render of the built prompt must not shield it from later rebuilds.
    from studio_app import keyframe_context, keyframe_store, prompt_review

    prompt = str(r.body.get("prompt") or "").strip()
    is_render = bool(prompt) and not str(r.body.get("image_base64") or "").strip()
    if not str(r.body.get("image_base64") or "").strip():
        from studio_app import card_shots
        card_shot = _shot_entry(pd, shot_id) or {}
        if card_shots.card_kind(card_shot):   # black, fade or title: a card in the look, never the image model (#5)
            card_shots.render_png(pd, card_shot, out_png)
            keyframe_store.record_render(pd, shot_id, {"model": "card", "card": card_shots.card_kind(card_shot)})
            return {"status": "ok", "id": shot_id, "image_url": rel_url, "model": "card", "card": card_shots.card_kind(card_shot)}
    names = prompt_review.character_names(pd, slug) if is_render else []
    import step_lock
    if step_lock.is_automatic() and step_lock.is_locked(pd, step_numbers.KEYFRAMES):
        # Make Full Film draws a missing picture of an approved Step 18 from the prompt as it was approved
        r.body.update(fix_findings=False, allow_findings=True)
    found = prompt_review.problems(prompt, names) if is_render else []
    if is_render:                             # a stored prompt naming someone who is not in the shot (#5)
        in_shot = list((_shot_entry(pd, shot_id) or {}).get("characters") or [])
        extra = prompt_review.outsiders(prompt, names, in_shot)
        if extra and bool(r.body.get("fix_findings", False)):
            prompt = prompt_review.drop_outsiders(prompt, extra)
            extra = prompt_review.outsiders(prompt, names, in_shot)
        if extra:
            found.append((f"names {', '.join(extra)}, who {'is' if len(extra) == 1 else 'are'} not in this shot: the model "
                          "would draw them with no reference picture. Add them to the shot in Step 14 or take them out of "
                          "the prompt", extra[0]))
    if found and bool(r.body.get("fix_findings", False)):
        prompt = prompt_review.fix_prompt(prompt, names) or prompt
        found = prompt_review.problems(prompt, names)
    follows: dict[str, Any] = {}
    if is_render:
        # the Text to Image formula: a gap is reported, never fixed here (Step 18's audit adds what the project knows;
        # a prompt changed here would count as yours and be left out of later rebuilds), and never stops the render
        from studio_app import prompt_formulas
        shot = _shot_entry(pd, shot_id) or {}
        skip = () if shot.get("characters") or not shot else ("action",)
        follows = prompt_formulas.report(prompt, "t2i", skip=skip)
    if prompt:
        keyframe_store.set_prompt(pd, meta, shot_id, prompt,
                                  default=keyframe_context.default_prompt_for(slug, pd, shot_id))
        keyframe_store.save(pd, meta, [shot_id])
    # A prompt the picture checks find wrong (a character twice, movement) is not rendered unless you say so: those
    # are the prompts that drew two foxes. allow_findings renders it anyway; fix_findings fixes it first.
    if found and not bool(r.body.get("allow_findings", False)):
        raise PlanError(f"{shot_id}'s prompt needs fixing first: " + "; ".join(p for p, _ in found)
                        + ". Click 🩹 Fix prompt, or render it as it is.")

    b64 = str(r.body.get("image_base64") or "").strip()
    if b64:
        from studio_app import upload_validation

        raw, _img_ext = upload_validation.decode_verified_base64(b64, kind="image", min_bytes=64)
        out_png.write_bytes(raw)
        ref = reference_prompts.generate_in_background(pd, step_numbers.KEYFRAMES, shot_id, out_png,
                                                       subject=f"shot {shot_id}", purpose="a storyboard keyframe")
        return {"status": "ok", "id": shot_id, "image_url": rel_url, "model": "uploaded", "reference_prompt": ref}

    if not prompt:
        raise PlanError("prompt is required to generate a keyframe")

    if bool(r.body.get("async", False)):
        from studio_app import render_jobs

        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(
            f"keyframe:{slug}:{shot_id}",
            lambda: _v2_keyframe_render(Request(query=r.query, body=sync_body)),
        )

    if str(r.body.get("engine") or "") in ("pose", "instantid"):
        from studio_app import pipeline_engines

        return pipeline_engines.keyframe(str(r.body["engine"]), slug, pd, shot_id, prompt, out_png, str(r.body.get("aspect_ratio") or "16:9"))

    # The compiled keyframe (shot_compiler): reference pictures by role, a short prompt, the end keyframe after it.
    # prompt_mode "legacy" keeps the old builder (scene anchors, the reference legend, the 2,000-character cut).
    if str(r.body.get("prompt_mode") or "compiled").strip().lower() != "legacy":
        compiled = _render_compiled_keyframe(r, slug, pd, shot_id, prompt, out_png, rel_url, found)
        if compiled is not None:
            return {**compiled, "prompt_formula": follows}

    # Collect Step 12 character turnarounds, Step 11 cast photos, Step 13 set plate,
    # pinned Scene Anchor, and same-scene previous keyframe continuity using the shared Step 18 context builder.
    from studio_app import keyframe_context

    saved_prompts_map: dict[str, Any] = dict(meta.get("prompts") or {})
    raw_anchors = meta.get("anchors") or {}
    anchors_map: dict[str, str] = (
        {str(k): str(v) for k, v in raw_anchors.items() if str(k).strip() and str(v).strip()}
        if isinstance(raw_anchors, dict)
        else {}
    )
    sc_id = shot_id.split("-")[0] if "-" in shot_id else ""
    use_anchor = bool(r.body.get("use_anchor", True))
    anchor_shot_id = anchors_map.get(sc_id, "") if use_anchor else ""

    raw_strength = r.body.get("init_strength")
    user_strength: float | None = None
    if raw_strength is not None and str(raw_strength).strip().lower() not in ("", "auto", "none"):
        try:
            user_strength = float(raw_strength)
        except (TypeError, ValueError):
            user_strength = None

    fresh_seed = bool(r.body.get("fresh_seed", False))

    sl_data: dict[str, Any] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_data = json.loads(sl_path.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.debug("shotlist.json read failed: %s", e)

    kf_ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    ref_pack = keyframe_context.collect_render_references(
        kf_ctx,
        shot_id,
        prompt,
        sl_data,
        kf_dir,
        saved_prompts_map,
        anchor_shot_id=anchor_shot_id,
        user_strength=user_strength,
    )
    ref_imgs: list[Path] = ref_pack["ref_imgs"]
    init_image: Path | None = ref_pack["init_image"]
    init_strength: float | None = ref_pack["init_strength"]
    seed_to_use: int = -1 if fresh_seed else int(ref_pack["scene_seed"])
    prev_shot_ref: str = ref_pack["prev_shot_ref"]
    anchor_shot_ref: str = ref_pack["anchor_shot_ref"]
    continuity_mode: str = ref_pack["continuity_mode"]
    continuity_prefix: str = ref_pack["continuity_prefix"]
    ref_legend: str = ref_pack["ref_legend"]
    char_refs_used: list[dict[str, str]] = ref_pack["char_refs_used"]
    style_negatives: str = ref_pack["style_negatives"]

    # Optional Blender 3D true-scale blocking/depth guide lock (Step 18 spatial proportion lock)
    blender_guide_note = ""
    if bool(r.body.get("use_blender_guide", True)):
        from local_runners import blender_runner

        blk_png, _dep_png = blender_runner.find_existing_shot_guide(pd, shot_id)
        if blk_png is not None and blk_png not in ref_imgs:
            ref_imgs = [*ref_imgs, blk_png]
            blender_guide_note = (
                f"[3D SPATIAL SCALE LOCK: Image {len(ref_imgs)} is a true-scale 3D Blender blocking plate for this exact shot. "
                "Strictly preserve the relative heights, positions, camera perspective, and furniture placement shown in that 3D guide.] "
            )

    # The shot description goes FIRST with its own budget, the reference / continuity guidance after it. The old
    # order (guidance + shot, then cut to 950 chars) meant the model received only the reference legend and never the
    # shot's style, composition, action or blocking.
    shot_txt = _succinct_image_prompt(prompt)
    guide_txt = _succinct_image_prompt(f"{ref_legend}{blender_guide_note}{continuity_prefix}")
    final_prompt = f"{shot_txt}\n{guide_txt}" if guide_txt else shot_txt
    # On interior shots mentioning rain/streaks/rivulets, collapse repeated rain-streak tokens
    # so CFG=1 models (FLUX.2 Klein) do NOT bleed droplets onto the camera lens, TV, or floor
    # and do NOT invent extra windows where hallways belong.
    if "DRY INDOOR ROOM & ARCHITECTURE LOCK" in continuity_prefix:
        final_prompt = re.sub(
            r"\bwith rain streaks running down its panes\b",
            "showing gray rainy overcast daylight outdoors",
            final_prompt,
            flags=re.IGNORECASE,
        )
        final_prompt = re.sub(
            r"\brain runs down the glass in steady rivulets[^.]*",
            "gray overcast rainy weather is visible outdoors beyond the existing windowpane while the room interior stays completely dry",
            final_prompt,
            flags=re.IGNORECASE,
        )
        final_prompt = re.sub(
            r"\brain[- ]streaked\b|\brain streaks\b|\bsteady rivulets\b",
            "overcast rainy",
            final_prompt,
            flags=re.IGNORECASE,
        )
    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    use_edit_model = continuity_mode in ("same_angle", "incremental") or init_strength is not None
    suggested_angle_move = str(ref_pack.get("suggested_angle_move") or "") if continuity_mode == "scene_cut" else ""
    model_used = _render_keyframe_local_or_gemini(
        final_prompt,
        out_png,
        aspect_ratio=str(r.body.get("aspect_ratio") or "16:9"),
        ref_images=ref_imgs,
        engine=req_engine,
        angle_move=suggested_angle_move,
        seed=seed_to_use,
        init_strength=init_strength,
        init_image=init_image,
        prefer_edit=use_edit_model,
        bypass_cache=fresh_seed,
        # Without fresh_seed the renderer turns seed=-1 into a seed hashed from the prompt, so every "re-roll"
        # repeated the same image.
        fresh_seed=fresh_seed,
        extra_negative=style_negatives,
        formula="t2i",               # a keyframe, also when it starts from the shot before it
    )

    # Free-First Visual QA (local sanity -> free local Ollama Vision QA -> Gemini ONLY if engine=="gemini")
    import run_gemini_omni
    api_key = run_gemini_omni.get_gemini_api_key() if req_engine == "gemini" else ""
    qa_ref_img = init_image or (ref_imgs[0] if ref_imgs else None)
    qa = _inspect_keyframe_free_first(out_png, prompt, req_engine, api_key, ref_image=qa_ref_img)
    physics_repaired = False
    if not qa.get("passed") and qa.get("issues"):
        issues_str = "; ".join(qa["issues"][:4])
        repair_prompt = (
            f"PHYSICS REPAIR PASS: The first attached image has solid-object physics / clipping error(s): {issues_str}.\n"
            "Redraw this EXACT same shot with the exact same camera angle, room layout, lighting, character faces, and clothing, "
            "but COMPLETELY FIX every clipping, floating, or merged-object error listed above so all solid objects (arms, hands, heads, tails, toys, furniture, floor) "
            "rest naturally with proper physical contact and occlusion.\n\n"
            f"Original shot description: {prompt}"
        )
        try:
            repair_refs = [out_png] + [p for p in ref_imgs if p != out_png][:3]
            model_used = _render_keyframe_local_or_gemini(
                repair_prompt,
                out_png,
                aspect_ratio=str(r.body.get("aspect_ratio") or "16:9"),
                ref_images=repair_refs,
                engine=req_engine,
                seed=seed_to_use,
                init_strength=0.45,
                init_image=out_png,
                prefer_edit=True,
                extra_negative=style_negatives,
            )
            physics_repaired = True
            qa = _inspect_keyframe_free_first(out_png, prompt, req_engine, api_key, ref_image=qa_ref_img)
        except Exception as e:
            log.debug("physics repair pass failed: %s", e)

    # the cast check: who is in the picture against the cast records (an extra person, a missing character, a fox of
    # the wrong colour); a faulty keyframe is made again with a new seed, up to twice
    shot_entry = _shot_entry(pd, shot_id)
    cast_qa = _cast_checked_picture(
        pd, out_png, list(ref_pack["resolved_characters"]), part_shot=_is_part_shot(shot_entry),
        again=lambda: _render_keyframe_local_or_gemini(
            final_prompt, out_png, aspect_ratio=str(r.body.get("aspect_ratio") or "16:9"), ref_images=ref_imgs,
            engine=req_engine, angle_move=suggested_angle_move, seed=-1, init_strength=init_strength,
            init_image=init_image, prefer_edit=use_edit_model, bypass_cache=True, fresh_seed=True,
            extra_negative=style_negatives, formula="t2i"),
        again_patched=lambda faults: _render_keyframe_local_or_gemini(
            _patched_prompt(pd, final_prompt, faults), out_png, aspect_ratio=str(r.body.get("aspect_ratio") or "16:9"),
            ref_images=ref_imgs, engine=req_engine, angle_move=suggested_angle_move, seed=-1, init_strength=init_strength,
            init_image=init_image, prefer_edit=use_edit_model, bypass_cache=True, fresh_seed=True,
            extra_negative=style_negatives, formula="t2i"),
        tries=0 if r.body.get("cast_retry") is False else 2)

    from studio_app import made_from
    drawn = made_from.drawn_with(out_png)          # of several tries, the one that was kept
    final_prompt, seed_to_use = str(drawn.get("sent_prompt") or final_prompt), int(drawn.get("seed", seed_to_use))
    keyframe_store.record_render(pd, shot_id, {     # keyframes/<shot>.render.json: what made this picture
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "prompt": prompt,
        "sent_prompt": final_prompt,
        "physics_repaired": physics_repaired,
        "model": model_used,
        "engine": req_engine,
        "seed": seed_to_use,
        "init_image": str(init_image) if init_image else "",
        "init_strength": init_strength,
        "continuity_mode": continuity_mode,
        "references": [str(p) for p in ref_imgs],
        "characters": ref_pack["resolved_characters"],
        "rendered_with_findings": [p for p, _ in found],
        "cast_check": {k: cast_qa.get(k) for k in ("ran", "off", "passed", "problems", "figures", "rerenders", "model")},
    })
    if _is_monochrome_project(str(ref_pack.get("look") or ""), str(ref_pack.get("style_prefix") or ""), pd):
        _enforce_monochrome_png(out_png)
    return {
        "status": "ok",
        "id": shot_id,
        "image_url": rel_url,
        "model": model_used,
        "prompt_formula": follows,
        "prompt": prompt,                   # the prompt saved and used (fixed first when fix_findings was asked)
        "refs_used": len(ref_imgs),
        "char_refs_used": char_refs_used,
        "set_ref_used": ref_pack.get("set_ref_used"),
        "resolved_characters": ref_pack["resolved_characters"],
        "prev_shot_ref": prev_shot_ref,
        "anchor_shot_ref": anchor_shot_ref,
        "primary_ref_id": ref_pack["primary_ref_id"],
        "seed_used": seed_to_use,
        "init_strength_used": init_strength,
        "continuity_mode": continuity_mode,
        "qa_engine": qa.get("engine") or "local_sanity",
        "physics_passed": bool(qa.get("passed", True)),
        "physics_repaired": physics_repaired,
        "physics_issues": qa.get("issues") or [],
        "continuity_issues": qa.get("continuity_issues") or [],
        "cast_check": {k: cast_qa.get(k) for k in ("ran", "passed", "problems", "rerenders")},
    }


@route("POST", "/api/v2_keyframe_anchor")
def _v2_keyframe_anchor(r: Request):
    """Pin or clear a Scene Anchor (Master Plate) keyframe in keyframes_v2.json to eliminate chain drift."""
    slug = str(r.body.get("project") or "").strip()
    sc_id = "".join(c for c in str(r.body.get("scene") or "").strip() if c.isalnum() or c in "-_")
    shot_id = "".join(c for c in str(r.body.get("shot_id") or r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    if not slug or not sc_id:
        raise PlanError("project and scene are required")

    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    if shot_id:
        cand = pd / "keyframes" / f"{shot_id}.png"
        if not (cand.is_file() and cand.stat().st_size > 200):
            raise PlanError(f"Render keyframe {shot_id} first before pinning it as the Scene Anchor.")

    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    raw_anchors = meta.get("anchors")
    anchors: dict[str, str] = dict(raw_anchors) if isinstance(raw_anchors, dict) else {}
    if shot_id:
        anchors[sc_id] = shot_id
    else:
        anchors.pop(sc_id, None)
    meta["anchors"] = anchors
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"status": "ok", "scene": sc_id, "anchor_shot_id": anchors.get(sc_id, "")}


@route("POST", "/api/v2_keyframe_clone_edit")
@keyframe_busy.one_at_a_time("Clone and edit")
def _v2_keyframe_clone_edit(r: Request):
    """Clone a previous shot or Scene Anchor into <shot_id>.png, optionally applying a low-strength targeted action edit."""
    import shutil
    from studio_app import keyframe_context

    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    source_id = "".join(c for c in str(r.body.get("source_id") or "").strip() if c.isalnum() or c in "-_")
    edit_inst = str(r.body.get("edit_instruction") or "").strip()
    apply_edit = bool(r.body.get("apply_edit", True))
    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    try:
        strength = max(0.18, min(0.85, float(r.body.get("strength") or 0.38)))
    except (TypeError, ValueError):
        strength = 0.38

    if not slug or not shot_id:
        raise PlanError("project and id are required")

    pd = pdir(slug, "book")
    kf_dir = pd / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    out_png = kf_dir / f"{shot_id}.png"

    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    if shot_id in (meta.get("locked") or []):
        raise PlanError(f"Keyframe {shot_id} is locked. Unlock it first before cloning over it.")

    sc_id = shot_id.split("-")[0] if "-" in shot_id else ""
    sh_num = int(shot_id.split("-")[1]) if ("-" in shot_id and shot_id.split("-")[1].isdigit()) else 0

    # Auto-pick source frame: explicit source_id -> previous rendered shot -> pinned scene anchor
    src_png: Path | None = None
    if source_id:
        cand = kf_dir / f"{source_id}.png"
        if cand.is_file() and cand.stat().st_size > 200:
            src_png = cand
    if src_png is None and sc_id and sh_num > 1:
        for pn in range(sh_num - 1, 0, -1):
            cid = f"{sc_id}-{pn:02d}"
            cand = kf_dir / f"{cid}.png"
            if cand.is_file() and cand.stat().st_size > 200:
                source_id = cid
                src_png = cand
                break
    if src_png is None and sc_id:
        raw_anchors = meta.get("anchors")
        if isinstance(raw_anchors, dict):
            aid = str(raw_anchors.get(sc_id) or "").strip()
            if aid and aid != shot_id:
                cand = kf_dir / f"{aid}.png"
                if cand.is_file() and cand.stat().st_size > 200:
                    source_id = aid
                    src_png = cand
    if src_png is None:
        raise PlanError("No rendered previous shot or Scene Anchor found in this scene to clone from.")

    shutil.copy2(src_png, out_png)
    rel_url = f"/file/{slug}/keyframes/{shot_id}.png"
    if not apply_edit or not edit_inst:
        return {
            "status": "ok",
            "id": shot_id,
            "source_id": source_id,
            "image_url": rel_url,
            "model": f"cloned:{source_id}",
            "strength_used": 0.0,
        }

    sl_data: dict[str, Any] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_data = json.loads(sl_path.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.debug("shotlist.json read failed in clone_edit: %s", e)

    base_prompt = str(r.body.get("prompt") or (meta.get("prompts") or {}).get(shot_id) or edit_inst).strip()
    kf_ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    ref_pack = keyframe_context.collect_render_references(
        kf_ctx,
        shot_id,
        f"{base_prompt}. {edit_inst}",
        sl_data,
        kf_dir,
        dict(meta.get("prompts") or {}),
    )
    # Put cloned source frame as Image 1 (and init_image), followed by up to 3 character turnarounds
    char_turnarounds = [p for p in ref_pack["ref_imgs"] if p != src_png and p != out_png][:3]
    clone_refs = [out_png] + char_turnarounds
    turn_note = (
        " Additional attached images are the locked Step 12 character turnarounds — match their exact faces and outfits."
        if char_turnarounds
        else ""
    )
    clone_prompt = (
        f"LOCKED-CAMERA CLONE & TARGETED ACTION EDIT (cloned from {source_id}):\n"
        f"Image 1 is the EXACT locked camera frame from {source_id}.{turn_note}\n"
        "Keep the ENTIRE background, walls, windows, furniture positions, props, camera angle, and lighting PIXEL-CONSISTENT with Image 1.\n"
        f"Apply ONLY this character/action update for {shot_id}: {edit_inst}\n\n"
        f"Shot context: {base_prompt}"
    )
    model_used = _render_keyframe_local_or_gemini(
        clone_prompt,
        out_png,
        aspect_ratio="16:9",
        ref_images=clone_refs,
        engine=req_engine,
        seed=int(ref_pack["scene_seed"]),
        init_strength=strength,
        init_image=out_png,
        prefer_edit=True,
        bypass_cache=True,
        extra_negative=ref_pack["style_negatives"],
    )
    return {
        "status": "ok",
        "id": shot_id,
        "source_id": source_id,
        "image_url": rel_url,
        "model": model_used,
        "strength_used": strength,
        "char_refs_used": ref_pack["char_refs_used"],
    }


@route("POST", "/api/v2_keyframe_mask_inpaint")
@keyframe_busy.one_at_a_time("Painting over part of the keyframe")
def _v2_keyframe_mask_inpaint(r: Request):
    """Pixel-locked masked inpainting for a Step 18 keyframe using Canvas Studio box/lasso regions.

    Generates the requested edit with the keyframe + Step 12 turnarounds, then alpha-composites
    ONLY inside the feathered mask onto the original PNG so outside background pixels stay 100% identical.
    """
    import tempfile
    from PIL import Image, ImageDraw, ImageFilter
    from studio_app import keyframe_context

    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    inpaint_prompt = str(r.body.get("prompt") or "").strip()
    regions = r.body.get("regions") or []
    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    try:
        strength = max(0.25, min(0.95, float(r.body.get("strength") or 0.72)))
    except (TypeError, ValueError):
        strength = 0.72
    try:
        raw_feather = r.body.get("feather_px")
        feather_px = max(0, min(64, int(18 if raw_feather is None else raw_feather)))
    except (TypeError, ValueError):
        feather_px = 18

    if not slug or not shot_id or not inpaint_prompt:
        raise PlanError("project, id, and prompt are required for masked inpainting")
    if not isinstance(regions, list) or not regions:
        raise PlanError("Draw at least one Box or Lasso region on Canvas Studio before running Masked Inpaint.")

    pd = pdir(slug, "book")
    kf_dir = pd / "keyframes"
    out_png = kf_dir / f"{shot_id}.png"
    if not (out_png.is_file() and out_png.stat().st_size > 200):
        raise PlanError(f"Keyframe {shot_id} does not exist yet.")

    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    if shot_id in (meta.get("locked") or []):
        raise PlanError(f"Keyframe {shot_id} is locked. Unlock it first before inpainting.")

    orig_im = Image.open(out_png).convert("RGBA")
    w, h = orig_im.size

    # Build normalized-coordinate mask from Canvas Studio box/lasso regions
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    drawn_any = False
    for reg in regions:
        if not isinstance(reg, dict):
            continue
        rtype = str(reg.get("type") or "").lower()
        if rtype == "box" and isinstance(reg.get("bbox"), dict):
            bb = reg["bbox"]
            x0 = int(max(0.0, min(1.0, float(bb.get("x", 0.0)))) * w)
            y0 = int(max(0.0, min(1.0, float(bb.get("y", 0.0)))) * h)
            bw = int(max(0.0, min(1.0, float(bb.get("width", 0.0)))) * w)
            bh = int(max(0.0, min(1.0, float(bb.get("height", 0.0)))) * h)
            if bw > 2 and bh > 2:
                draw.rectangle([x0, y0, min(w, x0 + bw), min(h, y0 + bh)], fill=255)
                drawn_any = True
        elif rtype == "lasso" and isinstance(reg.get("points"), list) and len(reg["points"]) >= 3:
            pts = [
                (
                    int(max(0.0, min(1.0, float(pt.get("x", 0.0)))) * w),
                    int(max(0.0, min(1.0, float(pt.get("y", 0.0)))) * h),
                )
                for pt in reg["points"]
                if isinstance(pt, dict)
            ]
            if len(pts) >= 3:
                draw.polygon(pts, fill=255)
                drawn_any = True

    if not drawn_any:
        raise PlanError("Marked mask region is too small. Draw a larger Box or Lasso area on the canvas.")

    raw_mask = mask.copy()
    if feather_px > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(radius=feather_px))

    # Render candidate edit into a temp file using original keyframe + native --mask + character turnarounds
    sl_data: dict[str, Any] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_data = json.loads(sl_path.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.debug("shotlist.json read failed in mask_inpaint: %s", e)

    kf_ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    ref_pack = keyframe_context.collect_render_references(
        kf_ctx, shot_id, inpaint_prompt, sl_data, kf_dir, dict(meta.get("prompts") or {})
    )
    extra_refs = [p for p in ref_pack["ref_imgs"] if p != out_png][:3]
    inpaint_refs = [out_png] + extra_refs
    full_prompt = (
        f"MASKED REGION INPAINT ON KEYFRAME ({shot_id}):\n"
        "Image 1 is the exact locked keyframe. Keep the exact lighting, camera perspective, color grading, and style of Image 1. "
        f"Inside the edited region, seamlessly render: {inpaint_prompt}"
    )

    with tempfile.TemporaryDirectory(prefix="neon-inpaint-") as tmp_:
        cand_png = Path(tmp_) / f"{shot_id}_cand.png"
        cand_mask = Path(tmp_) / f"{shot_id}_mask.png"
        # Save binary grayscale mask for native sd-cli `--mask` diffusion inpainting
        raw_mask.save(cand_mask, format="PNG")
        model_used = _render_keyframe_local_or_gemini(
            full_prompt,
            cand_png,
            aspect_ratio="16:9",
            ref_images=inpaint_refs,
            engine=req_engine,
            seed=int(ref_pack["scene_seed"]),
            init_strength=strength,
            init_image=out_png,
            mask_image=cand_mask,
            prefer_edit=True,
            bypass_cache=True,
            extra_negative=ref_pack["style_negatives"],
        )
        gen_im = Image.open(cand_png).convert("RGBA")
        if gen_im.size != (w, h):
            gen_im = gen_im.resize((w, h), Image.Resampling.LANCZOS)
        # Composite ONLY inside feathered mask — every outside pixel stays 100% pixel-identical!
        composited = Image.composite(gen_im, orig_im, mask).convert("RGB")
        composited.save(out_png, format="PNG")

    return {
        "status": "ok",
        "id": shot_id,
        "image_url": f"/file/{slug}/keyframes/{shot_id}.png",
        "model": f"mask_inpaint:{model_used}",
        "native_mask_used": True,
        "regions_applied": len(regions),
        "char_refs_used": ref_pack["char_refs_used"],
    }


@route("POST", "/api/v2_keyframe_angle_shift")
@keyframe_busy.one_at_a_time("Render Angle")
def _v2_keyframe_angle_shift(r: Request):
    """Generate a new camera angle of the Scene Anchor / previous shot / Step 13 Set Plate via ComfyUI `apps/angles` (Qwen-Image-Edit) with free local Kontext/FLUX.2 fallback."""
    from studio_app import keyframe_context

    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    move_key = str(r.body.get("move") or "rotate_left_45").strip().lower()
    details = str(r.body.get("details") or r.body.get("prompt") or "").strip()
    source_id = "".join(c for c in str(r.body.get("source_id") or "").strip() if c.isalnum() or c in "-_")
    req_engine = str(r.body.get("engine") or "auto").strip().lower()

    if not slug or not shot_id:
        raise PlanError("project and id are required")
    move_entry = keyframe_context.ANGLES_CAMERA_MOVES.get(move_key)
    if not move_entry:
        raise PlanError(f"Unknown camera move '{move_key}'")
    move_label, move_value = move_entry

    pd = pdir(slug, "book")
    kf_dir = pd / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    out_png = kf_dir / f"{shot_id}.png"

    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    if shot_id in (meta.get("locked") or []):
        raise PlanError(f"Keyframe {shot_id} is locked. Unlock it first.")

    sc_id = shot_id.split("-")[0] if "-" in shot_id else ""
    sh_num = int(shot_id.split("-")[1]) if ("-" in shot_id and shot_id.split("-")[1].isdigit()) else 0

    sl_data: dict[str, Any] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_data = json.loads(sl_path.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.debug("shotlist.json read failed in angle_shift: %s", e)

    kf_ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    heading = ""
    shots: dict[str, dict[str, Any]] = {}
    for sc in sl_data.get("scenes") or []:
        if str(sc.get("id") or sc.get("scene") or "") == sc_id:
            heading = str(sc.get("heading") or "")
            shots = {f"{sc_id}-{int(x.get('n') or i):02d}": x for i, x in enumerate(sc.get("shots") or [], 1) if isinstance(x, dict)}
            break

    def _set_of(sid: str) -> Path | None:
        return keyframe_context.match_location_context(kf_ctx, heading, shots.get(sid))[1]

    # Pick source room/frame: explicit source_id -> pinned Scene Anchor -> previous rendered shot -> Step 13 Set Plate
    src_png: Path | None = None
    src_label = ""
    if source_id:
        cand = kf_dir / f"{source_id}.png"
        if cand.is_file() and cand.stat().st_size > 200:
            src_png, src_label = cand, source_id
    if src_png is None and sc_id:
        raw_anchors = meta.get("anchors")
        if isinstance(raw_anchors, dict):
            aid = str(raw_anchors.get(sc_id) or "").strip()
            if aid and aid != shot_id and _set_of(aid) == _set_of(shot_id):
                cand = kf_dir / f"{aid}.png"
                if cand.is_file() and cand.stat().st_size > 200:
                    src_png, src_label = cand, f"Anchor {aid}"
    if src_png is None and sc_id and sh_num > 1:
        for pn in range(sh_num - 1, 0, -1):
            cid = f"{sc_id}-{pn:02d}"
            cand = kf_dir / f"{cid}.png"
            if cand.is_file() and cand.stat().st_size > 200 and _set_of(cid) == _set_of(shot_id):
                src_png, src_label = cand, cid
                break
    if src_png is None and heading:
        set_p = _set_of(shot_id)
        if set_p and set_p.is_file():
            src_png, src_label = set_p, f"Set Plate ({set_p.stem})"
    if src_png is None:
        raise PlanError("Render a Step 13 Set Plate or an earlier keyframe in this scene first before shifting camera angle.")

    ref_pack = keyframe_context.collect_render_references(
        kf_ctx, shot_id, details, sl_data, kf_dir, dict(meta.get("prompts") or {})
    )
    extra_chars = [p for p in ref_pack["ref_imgs"] if p != src_png and p != out_png][:3]
    angle_refs = [src_png] + extra_chars

    angle_prompt = (
        f"CAMERA ANGLE SHIFT ({move_label}) OF THE EXACT SAME ROOM & CHARACTERS FROM {src_label}: "
        f"{move_value} Keep the EXACT SAME room layout, wall colors, furniture, lighting, and character identities/outfits from Image 1. "
        f"{details}"
    ).strip()

    model_used = _render_keyframe_local_or_gemini(
        angle_prompt,
        out_png,
        aspect_ratio="16:9",
        ref_images=angle_refs,
        engine=req_engine,
        angle_move=move_value,
        seed=int(ref_pack["scene_seed"]),
        prefer_edit=True,
        bypass_cache=True,
        extra_negative=ref_pack["style_negatives"],
    )
    return {
        "status": "ok",
        "id": shot_id,
        "source": src_label,
        "move": move_key,
        "move_label": move_label,
        "image_url": f"/file/{slug}/keyframes/{shot_id}.png",
        "model": model_used,
        "char_refs_used": ref_pack["char_refs_used"],
    }


_LOCAL_MODEL_DOWNLOADS: dict[str, dict[str, Any]] = {}


def get_local_model_download_status() -> dict[str, dict[str, Any]]:
    return {k: dict(v) for k, v in _LOCAL_MODEL_DOWNLOADS.items()}


@route("POST", "/api/v2_step_sync")
def _v2_step_sync(r: Request):
    """Automatically or manually cascade a step's sync to the later steps that depend on it."""
    from studio_app import workflow_sync

    slug = str(r.body.get("project") or "").strip()
    step = int(r.body.get("step") or 1)
    force = bool(r.body.get("force", False))
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    return workflow_sync.auto_cascade_sync(
        pd,
        slug,
        step,
        force=force,
    )


@route("POST", "/api/v2_workflow_sync_event")
def _v2_workflow_sync_event(r: Request):
    """Handle workflow sync events: `modify` (queue the later steps) or `tool_done` (a queued step was redone)."""
    from studio_app import workflow_sync

    slug = str(r.body.get("project") or "").strip()
    action = str(r.body.get("action") or "").strip().lower()
    if not slug or action not in ("modify", "tool_done"):
        raise PlanError("project and a valid action (modify, tool_done) are required")

    pd = pdir(slug, "book")
    step_num = int(r.body.get("step") or 1)
    if action == "tool_done":
        tool_label = str(r.body.get("tool_label") or "").strip()
        return {"status": "ok", "queue": workflow_sync.mark_tool_performed(pd, slug, step_num, tool_label=tool_label)}

    summary = str(r.body.get("summary") or f"Modified Step {step_num:02d}").strip()
    raw_origin = r.body.get("origin_step")
    raw_down = r.body.get("downstream_steps")
    doc = workflow_sync.record_modification(
        pd, slug, step_num, summary, origin_step=int(raw_origin) if raw_origin else step_num,
        explicit_downstream=[int(x) for x in raw_down] if isinstance(raw_down, list) else None)
    return {"status": "ok", "queue": doc}


def _infer_step_default_model(out_path: Path) -> str:
    """Resolve the user's selected default local model for the pipeline step owning `out_path`."""
    low = out_path.as_posix().lower()
    from studio_app import item_edits
    if mine := item_edits.of_picture(out_path).get("model"):          # the item's own model (the pop-up of Make Full Film)
        return mine
    step_num = ""
    for part, step in (("/assets/props/", step_numbers.PROPS), ("/assets/cast_refs/", step_numbers.CAST), (f"/{step_home.CAST_PICTURES}/", step_numbers.CAST),
                       ("/turnarounds/", step_numbers.TURNAROUNDS), ("/assets/sets/", step_numbers.SETS),
                       ("/keyframes/", step_numbers.KEYFRAMES), ("/videos/", step_numbers.VIDEO)):
        if part in low:
            step_num = str(step)
            break
    folder = re.search(r"/steps/(\d\d)_[^/]+/", low)          # the picture's own step folder: steps/13_static_sets/sets/den.png
    if not step_num and folder and int(folder.group(1)) in (step_numbers.PROPS, step_numbers.CAST, step_numbers.TURNAROUNDS,
                                                            step_numbers.SETS, step_numbers.KEYFRAMES, step_numbers.VIDEO):
        step_num = str(int(folder.group(1)))
    if not step_num:
        return ""
    if step_num == str(step_numbers.KEYFRAMES):         # a shot's own pick on its card (keyframes_v2.json shot_models)
        sid = out_path.name.split(".")[0]
        try:
            meta = json.loads((out_path.parent.parent / "keyframes_v2.json").read_text(encoding="utf-8"))
            own = str((((meta.get("shot_models") or {}).get(sid) or {}).get("draw")) or "").strip()
            if own and own != "auto":
                return own
        except (OSError, ValueError, AttributeError):
            pass
    doc: Any = {}
    import step_layout
    for parent in list(out_path.parents)[:4]:
        # the picks are in steps/03_hardware: beside the project folder they were never found, and the picked model
        # (FLUX.2 Klein 9B) was shown on the page while 4B drew every keyframe (2026-12-27)
        sm_path = step_layout.project_path(parent) / "step_models.json"
        if sm_path.is_file():
            try:
                doc = json.loads(sm_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return ""
            break
    picks = [doc if isinstance(doc, dict) else {}]             # the project's own picks only
    steps = [step_num] + ([str(step_numbers.CAST)] if step_num == str(step_numbers.TURNAROUNDS) else [])      # turnarounds fall back to the cast's model
    val = next((v for d in picks for k in steps if (v := str(d.get(k) or "").strip())), "")
    if val == "auto":                                         # the project picked Auto: no default applies
        return ""
    return {
        "pack:image-z-image-turbo": "z-image-turbo",
        "pack:image": "z-image-turbo",                       # the Z-Image pack's real id (the line above never matched)
        "pack:image-flux3": "flux3-image-klein",
        "pack:image-flux2-klein": "flux2-klein-4b",
        "pack:image-qwen-edit": "comfyui",
        "pack:video-wan2": "wan2gp",
        "pack:video-pika-h3": "pika_h3_flex",                 # a pick made when Step 19 offered the pack, not its engines
        "pack:video-ltx25-uncensored": "ltx25_uncensored",
    }.get(val, val)


def _keyframe_engine(out_png: Path, engine: str) -> str:
    """The engine of a Step 18 picture: the model picked in Step 18 wins over the backend picked in Step 03."""
    pick = _infer_step_default_model(out_png) if "/keyframes/" in out_png.as_posix().lower() else ""
    if pick == "gemini" and engine in ("auto", "local", "computer"):
        return "gemini"
    return "local" if pick and pick != "gemini" and engine in ("gemini", "cloud") else engine


_STEP_MODELS_LOCK = threading.Lock()


@route("POST", "/api/v2_keyframe_shot_model")
def _v2_keyframe_shot_model(r: Request):
    """A shot's own model on its Step 18 card: {project, id, kind: "draw" | "edit", model} ("" or "step": the step's
    pick). Returns the shot's picks and what Step 18 will do with it."""
    from studio_app import crowd_passes, keyframe_store
    slug = str(r.body.get("project") or "").strip()
    sid = "".join(c for c in str(r.body.get("id") or "") if c.isalnum() or c in "-_")
    kind = str(r.body.get("kind") or "").strip()
    model = str(r.body.get("model") or "").strip()
    if not slug or not sid:
        raise PlanError("project and id are required")
    if kind == "edit" and model not in ("", "step", crowd_passes.OFF, *crowd_passes.EDIT_MODELS):
        raise PlanError(f"unknown edit model {model}")
    pd = pdir(slug, "book")
    try:
        picks = keyframe_store.set_shot_model(pd, sid, kind, model)
    except ValueError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", "id": sid, "models": picks}


@route("POST", "/api/v2_step_models")
def _v2_step_models_save(r: Request):
    """A step's model pick, kept in the open project only (<project>/steps/03_hardware/step_models.json; "auto" is kept
    there too). There is no Studio-wide pick: the shared .studio_step_overrides.json is retired (2026-12-20)."""
    slug = str(r.body.get("project") or "").strip()
    step = str(r.body.get("step") or "").strip()
    model_id = str(r.body.get("model_id") or "").strip()
    if not step:
        raise PlanError("step is required")

    from . import routes_get

    def _update_json_map(path: Path) -> dict[str, str]:
        doc: dict[str, str] = {}
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8")) or {}
                if isinstance(raw, dict):
                    doc = {str(k): str(v) for k, v in raw.items()}
            except (OSError, ValueError):
                doc = {}
        if not model_id or model_id == "auto":
            doc[step] = "auto"
        else:
            doc[step] = model_id
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        return doc

    if not slug:
        raise PlanError("open a project first: a step's model pick is kept in that project")
    pd = pdir(slug, "book")                    # a project's pick stays in that project: the others keep their own
    with _STEP_MODELS_LOCK:                    # two picks at once (Models & Hardware ticks) never lose one
        _update_json_map(pd / "step_models.json")
        film_settings.settle(pd)
    return {"status": "ok", "step": step, "model_id": model_id or "auto", "step_models": routes_get._read_step_models(pd)}


@route("POST", "/api/v2_hardware")
def _v2_hardware_save(r: Request):
    """Step 03: where this project runs, kept in the project (steps/03_hardware/hardware.json)."""
    from . import routes_get
    slug = str(r.body.get("project") or "").strip()
    hw = str(r.body.get("hardware") or "").strip()
    if not slug:
        raise PlanError("open a project first")
    if hw not in routes_get.HARDWARE_CHOICES:
        raise PlanError(f"hardware must be one of {', '.join(routes_get.HARDWARE_CHOICES)}")
    f = pdir(slug, "book") / "hardware.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"hardware": hw}, indent=2), encoding="utf-8")
    film_settings.settle(pdir(slug, "book"))
    return {"status": "ok", "hardware": hw}


@route("POST", "/api/v2_local_consistency_download")
def _v2_local_consistency_download(r: Request):
    """Download free open-weight GGUF consistency models (flux1-kontext-dev / flux2-klein-9b) into models/sd_cli/ in the background."""
    import threading
    import urllib.request
    from local_runners.sd_cli_runner import SdCliRunner

    model_id = str(r.body.get("model_id") or "").strip()
    runner = SdCliRunner()
    catalog = {m["id"]: m for m in runner.describe_consistency_models()}
    if model_id not in catalog:
        raise PlanError(f"Unknown free consistency model '{model_id}'")

    info = catalog[model_id]
    if info["ready"]:
        return {"status": "ready", "model_id": model_id, "message": f"{info['label']} is already installed."}

    cur_job = _LOCAL_MODEL_DOWNLOADS.get(model_id)
    if cur_job and cur_job.get("state") == "downloading":
        return {"status": "downloading", "model_id": model_id, "job": dict(cur_job)}

    missing = list(info.get("missing_files") or [])
    if not missing:
        return {"status": "ready", "model_id": model_id}

    job_state: dict[str, Any] = {
        "model_id": model_id,
        "state": "downloading",
        "current_file": str(missing[0]["file"]),
        "files_done": 0,
        "files_total": len(missing),
        "bytes_done": 0,
        "bytes_total": 0,
        "pct": 0,
        "error": "",
    }
    _LOCAL_MODEL_DOWNLOADS[model_id] = job_state

    def _worker() -> None:
        dest_dir = runner.models_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        try:
            for idx, item in enumerate(missing):
                fname = str(item["file"])
                url = str(item["url"])
                dest = dest_dir / fname
                tmp_dest = dest_dir / f"{fname}.part"
                job_state["current_file"] = fname
                job_state["files_done"] = idx
                req = urllib.request.Request(url, headers={"User-Agent": "PistachiosStudio/2.0"})
                with urllib.request.urlopen(req, timeout=120) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    job_state["bytes_total"] = total
                    done = 0
                    with open(tmp_dest, "wb") as fh:
                        while True:
                            chunk = resp.read(1024 * 1024)
                            if not chunk:
                                break
                            fh.write(chunk)
                            done += len(chunk)
                            job_state["bytes_done"] = done
                            if total > 0:
                                job_state["pct"] = min(99, int(((idx + done / total) / len(missing)) * 100))
                tmp_dest.replace(dest)
            job_state["files_done"] = len(missing)
            job_state["pct"] = 100
            job_state["state"] = "done"
        except Exception as exc:
            job_state["state"] = "error"
            job_state["error"] = str(exc)

    threading.Thread(target=_worker, name=f"dl-{model_id}", daemon=True).start()
    return {"status": "started", "model_id": model_id, "job": dict(job_state)}


@route("POST", "/api/v2_keyframe_sync_prompts")
def _v2_keyframe_sync_prompts(r: Request):
    """Rebuild & persist Step 18 prompts from latest Steps 02-14 for one scene or all unlocked scenes."""
    from studio_app import keyframe_context

    slug = str(r.body.get("project") or "").strip()
    target_scene = str(r.body.get("scene") or "").strip()
    if not slug:
        raise PlanError("project is required")

    pd = pdir(slug, "book")
    sl_path = pd / "shots" / "shotlist.json"
    if not sl_path.is_file():
        raise PlanError("No shotlist.json found — generate Step 14 Shot List first.")

    res = keyframe_context.sync_unlocked_prompts(
        slug,
        pd,
        target_scene=target_scene,
        # The page asks first: your edited prompts are replaced only when you say so (replace_edited).
        overwrite_user_edited=bool(r.body.get("replace_edited", False)),
    )
    return {
        "status": "ok",
        "updated": res["updated"],
        "skipped_locked": res["skipped_locked"],
        "skipped_user_edited": res["skipped_user_edited"],
        "scene": target_scene or "ALL",
    }


@route("POST", "/api/v2_prompt_fix")
def _v2_prompt_fix(r: Request):
    """Fix picture prompts the prompt review finds wrong (a character twice, movement, something that is not there):
    one Step 18 shot (`shot`, optionally its unsaved `prompt` text), one scene (`scene`), or every prompt of `step`.
    A fixed keyframe prompt is saved as yours (no rebuild replaces it); locked keyframes are left alone."""
    from studio_app import keyframe_store, prompt_review

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    try:
        step = step_files.check_step(int(r.body.get("step") or step_numbers.KEYFRAMES))
    except (TypeError, ValueError) as e:
        raise PlanError(f"Invalid step: {r.body.get('step')!r}") from e
    if step not in prompt_review.IMAGE_STEPS:
        raise PlanError(f"Step {step:02d} has no picture prompts to fix.")
    pd = pdir(slug, "book")
    shot = "".join(c for c in str(r.body.get("shot") or "").strip() if c.isalnum() or c in "-_")
    scene = "".join(c for c in str(r.body.get("scene") or "").strip() if c.isalnum() or c in "-_")
    if shot:
        if step != step_numbers.KEYFRAMES:
            raise PlanError("shot is only for Step 18 keyframes")
        meta = keyframe_store.load(pd)
        text = str(r.body.get("prompt") or (meta.get("prompts") or {}).get(shot) or "").strip()
        if not text:
            raise PlanError(f"{shot} has no prompt to fix.")
        names = prompt_review.character_names(pd, slug)
        found = prompt_review.problems(text, names, step)
        if not found:
            return {"status": "ok", "shot": shot, "prompt": text, "changed": False, "problems": []}
        fixed = prompt_review.fix_prompt(text, names, step)
        try:
            prompt_review.apply_fix(pd, step, f"{shot}.txt", fixed)
        except ValueError as e:
            raise PlanError(str(e)) from e
        return {"status": "ok", "shot": shot, "prompt": fixed, "changed": fixed != text,
                "problems": [p for p, _ in found], "left": [p for p, _ in prompt_review.problems(fixed, names, step)]}
    with audit_log.running(r.body.get("audit_run"), f"Fixing the Step {step:02d} prompts" + (f" of {scene}" if scene else "")):
        res = prompt_review.fix_all(pd, slug, step, scene=scene)
        audit_log.say(f"Fixed {len(res['fixed'])} prompt(s); {len(res['left'])} finding(s) left.")
    return {"status": "ok", "step": step, "scene": scene or "ALL", "fixed": res["fixed"], "skipped": res["skipped"],
            "left": res["left"]}


@route("POST", "/api/v2_shot_continuity_audit")
def _v2_shot_continuity_audit(r: Request):
    """Audit shot-to-shot continuity, prop persistence, grounded surfaces, and character/prop scale; feed fixes to Step 18 and the sync queue."""
    from studio_app import audit_models, early_prompt_audit, shot_continuity_audit

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    asked_from = upstream_policy.step_number(r.body.get("source_step"))     # its audit model is that step's
    with (audit_log.running(r.body.get("audit_run"), "Shot continuity audit"),
          audit_models.using(pd, asked_from or step_numbers.SHOTS)):
        res = shot_continuity_audit.run_project_shot_continuity_audit(
            pd,
            slug,
            target_scene=str(r.body.get("scene") or "").strip(),
            use_llm=bool(r.body.get("use_llm", True)),
            record_sync=bool(r.body.get("record_sync", True)),
            source_step=asked_from,
        )
        if not res.get("ok"):
            audit_log.say(str(res.get("error") or "Shot continuity audit failed."))
            raise PlanError(str(res.get("error") or "Shot continuity audit failed."))
        step12_rep = early_prompt_audit.format_shot_audit_report(res)
        early_prompt_audit.add_prompt_review(pd, slug, step_numbers.KEYFRAMES, step12_rep,   # each keyframe prompt
                                             use_llm=bool(r.body.get("use_llm", True)))
        early_prompt_audit.save_step_report(pd, 14, step12_rep)
    return {"status": "ok", **res, "issues": step12_rep.get("issues", []), "report": step12_rep}


@route("POST", "/api/v2_early_prompt_audit")
def _v2_early_prompt_audit(r: Request):
    """Run early-stage AI/deterministic prompt continuity audit for Steps 5, 6, 7, 8, 9, 12, 14, or 'all'."""
    from studio_app import early_prompt_audit

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    raw_step = r.body.get("step", "all")
    use_llm = bool(r.body.get("use_llm", True))
    auto_apply = bool(r.body.get("auto_apply", True))
    record_sync_on = bool(r.body.get("record_sync", True))
    target_scene = str(r.body.get("scene") or "").strip()

    title = ("Audit of every early step" if str(raw_step).strip().lower() == "all"
             else f"Step {str(raw_step).strip().zfill(2)} audit")
    with audit_log.running(r.body.get("audit_run"), title):
        res = _early_audit(pd, slug, raw_step, use_llm, auto_apply, record_sync_on, target_scene)
    if not res.get("ok"):
        raise PlanError(str(res.get("error") or "Early prompt audit failed."))
    return {"status": "ok", **res}


def _early_audit(pd, slug, raw_step, use_llm, auto_apply, record_sync_on, target_scene) -> dict:
    from studio_app import early_prompt_audit

    if str(raw_step).strip().lower() == "all":
        res = early_prompt_audit.audit_all_early_steps(
            pd,
            slug,
            target_scene=target_scene,
            use_llm=use_llm,
            auto_apply=auto_apply,
            record_sync=record_sync_on,
        )
    else:
        try:
            step_num = int(raw_step)
        except (TypeError, ValueError) as e:
            raise PlanError(f"Invalid step: {raw_step!r}") from e
        res = early_prompt_audit.audit_step(
            pd,
            slug,
            step_num,
            target_scene=target_scene,
            use_llm=use_llm,
            auto_apply=auto_apply,
            record_sync=record_sync_on,
        )
    if not res.get("ok"):
        audit_log.say(str(res.get("error") or "Early prompt audit failed."))
    return res


@route("POST", "/api/v2_early_audit_resolve")
def _v2_early_audit_resolve(r: Request):
    """Apply a user's resolution choice for a [Needs Decision] early-audit finding directly to the project."""
    from studio_app import early_prompt_audit

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    try:
        step_num = int(r.body.get("step", 8))
    except (TypeError, ValueError) as e:
        raise PlanError("step must be a number") from e
    pd = pdir(slug, "book")
    import step_lock
    if r.body.get("auto") and step_lock.audit_only_reports(pd, step_num):
        # the autopilot never applies a fix to a locked step or story; the user can still choose one by hand
        return {"status": "ok", "ok": True, "skipped": "the step is approved and locked (or the story is the user's own screenplay)"}
    if r.body.get("auto") and look_guard.waits(step_num, r.body.get("field")):
        return {"status": "ok", "ok": True, "skipped": "how a character, prop or set looks waits for the user"}
    res = early_prompt_audit.resolve_audit_decision(
        pd,
        slug,
        step_num=step_num,
        target=str(r.body.get("target") or "").strip(),
        scene_id=str(r.body.get("scene_id") or "").strip(),
        line_index=int(r.body.get("line_index", -1)),
        field=str(r.body.get("field") or "").strip(),
        issue_text=str(r.body.get("issue") or "").strip(),
        replacement_text=str(r.body.get("replacement_text") or ""),
        keep_original=bool(r.body.get("keep_original", False)),
        option_label=str(r.body.get("option_label") or "").strip(),
        record_sync=bool(r.body.get("record_sync", True)),
        auto=bool(r.body.get("auto")),
    )
    if not res.get("ok"):
        raise PlanError(str(res.get("error") or "Could not apply resolution."))
    return {"status": "ok", **res}


@route("POST", "/api/v2_keyframe_prompts_save")
def _v2_keyframe_prompts_save(r: Request):
    """Save edited Step 18 keyframe prompts to keyframes_v2.json without regenerating images."""
    slug = str(r.body.get("project") or "").strip()
    incoming = r.body.get("prompts")
    if not slug or not isinstance(incoming, dict):
        raise PlanError("project and prompts dict are required")
    from studio_app import keyframe_context, keyframe_store

    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    meta = keyframe_store.load(pd)
    ctx = None
    saved, mine = [], []
    before = dict(meta.get("prompts") or {})
    unchanged = 0
    for sid, txt in incoming.items():
        clean_id = "".join(c for c in str(sid).strip() if c.isalnum() or c in "-_")
        if not clean_id:
            continue
        # "Save All Prompts" sends every shot of every scene: a box whose text is what is already saved keeps its status
        # (yours stays yours; a built one is not turned into yours, so later Step 02-14 changes still reach it).
        if clean_id in before and str(before.get(clean_id) or "").strip() == str(txt or "").strip():
            unchanged += 1
            if clean_id in {str(x) for x in (meta.get("user_edited") or [])}:
                mine.append(clean_id)
            continue
        # The page sends every box of the scene: only one that differs from the built prompt is marked as yours, so
        # "Save Prompts Only" no longer shields every untouched prompt of the scene from later rebuilds.
        ctx = ctx or keyframe_context.load_keyframe_project_context(slug, pd)
        keyframe_store.set_prompt(pd, meta, clean_id, str(txt or ""),
                                  default=keyframe_context.default_prompt_for(slug, pd, clean_id, ctx))
        saved.append(clean_id)
        if clean_id in {str(x) for x in (meta.get("user_edited") or [])}:
            mine.append(clean_id)
    if saved:
        keyframe_store.save(pd, meta, saved)    # and each as steps/18_keyframes/prompts/<shot> - keyframe, <…>.txt
    return {"status": "ok", "saved": len(saved), "unchanged": unchanged, "yours": mine}


@route("POST", "/api/v2_keyframe_edit")
@keyframe_busy.one_at_a_time("Editing the keyframe")
def _v2_keyframe_edit(r: Request):
    """Apply an ordered cascade of modification boxes to an existing unlocked Step 18 keyframe image."""
    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    raw_edits = r.body.get("edits")
    if isinstance(raw_edits, list):
        edits = [str(x).strip() for x in raw_edits if str(x or "").strip()]
    else:
        single = str(r.body.get("edit_instruction") or "").strip()
        edits = [single] if single else []
    base_prompt = str(r.body.get("prompt") or "").strip()
    if not slug or not shot_id or not edits:
        raise PlanError("project, id, and at least one modification box are required")

    pd = pdir(slug, "book")
    out_png = pd / "keyframes" / f"{shot_id}.png"
    if not out_png.is_file():
        raise PlanError(f"Keyframe {shot_id} has not been generated yet. Generate it first before modifying.")

    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    if shot_id in (meta.get("locked") or []):
        raise PlanError(f"Keyframe {shot_id} is locked. Unlock it first before modifying.")

    from studio_app import keyframe_context

    sl_data: dict[str, Any] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_data = json.loads(sl_path.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.debug("shotlist.json read failed in keyframe_edit: %s", e)
    kf_ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    ref_pack = keyframe_context.collect_render_references(
        kf_ctx, shot_id, base_prompt, sl_data, pd / "keyframes", dict(meta.get("prompts") or {})
    )
    extra_turnaround_refs = [p for p in ref_pack["ref_imgs"] if p != out_png][:3]
    edit_refs = [out_png] + extra_turnaround_refs
    extra_ref_note = (
        " Additional attached images are the locked Step 12 character turnaround references — preserve those exact faces and outfits."
        if extra_turnaround_refs else ""
    )

    cascade_lines = "\n".join(f"{i}. {txt}" for i, txt in enumerate(edits, start=1))
    edit_prompt = (
        f"TARGETED CASCADED IMAGE EDIT ON EXISTING KEYFRAME ({shot_id}):\n"
        f"Image 1 is the current keyframe.{extra_ref_note} Keep EVERYTHING in Image 1 identical — "
        "exact same camera angle, composition, room layout, lighting, character faces, proportions, and clothing — "
        f"and apply ONLY these ordered modifications:\n{cascade_lines}\n\n"
        f"Original shot context: {base_prompt}"
    )
    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    model_used = _render_keyframe_local_or_gemini(
        edit_prompt,
        out_png,
        aspect_ratio="16:9",
        ref_images=edit_refs,
        engine=req_engine,
        init_strength=0.48,
        init_image=out_png,
        prefer_edit=True,
        extra_negative=ref_pack["style_negatives"],
    )

    # Free-First Visual QA on edited image (local sanity -> free Ollama Vision -> Gemini only if explicitly chosen)
    import run_gemini_omni
    api_key = run_gemini_omni.get_gemini_api_key() if req_engine == "gemini" else ""
    qa = _inspect_keyframe_free_first(out_png, f"{base_prompt}. {'; '.join(edits)}", req_engine, api_key)

    # Persist the ordered cascade of modification boxes until the user clicks Lock
    pending = dict(meta.get("pending_edits") or {})
    pending[shot_id] = edits
    if base_prompt:
        prompts = dict(meta.get("prompts") or {})
        prompts.setdefault(shot_id, base_prompt)
        meta["prompts"] = prompts
    meta["pending_edits"] = pending
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return {
        "status": "ok",
        "id": shot_id,
        "image_url": f"/file/{slug}/keyframes/{shot_id}.png",
        "model": model_used,
        "pending_edits": edits,
        "physics_passed": bool(qa.get("passed", True)),
        "physics_issues": qa.get("issues") or [],
    }


def _merge_edits_into_prompt(base_prompt: str, edits: list[str]) -> str:
    """Cleanly incorporate applied visual edits into the shot's canonical prompt when the keyframe is locked.
    The local writer does it; Gemini only when STUDIO_ALLOW_CLOUD_AI=1 and the local writer did not answer (before, any
    saved Gemini key sent every locked shot's prompt to Google); otherwise the edits are appended as they are."""
    import urllib.request
    import bookkit

    if not edits:
        return base_prompt
    merge_inst = (
        "Rewrite the following film storyboard shot prompt so it seamlessly incorporates all of the approved visual modifications below. "
        "Keep all locked wardrobe colors, character details, and location locks intact. Return ONLY the single updated prompt paragraph, no quotes or commentary.\n\n"
        f"ORIGINAL PROMPT:\n{base_prompt}\n\n"
        "APPROVED MODIFICATIONS TO INCORPORATE:\n- " + "\n- ".join(edits)
    )
    try:
        model = bookkit.default_local_model()
        if model:
            txt = bookkit.local_chat([{"role": "user", "content": merge_inst}], model, max_tokens=1200,
                                     temperature=0.2, timeout=180).strip().strip('"')
            if len(txt) > 20:
                return txt
    except Exception as e:  # noqa: BLE001 - no local writer: the deterministic merge below
        log.debug("prompt edit merge by the local writer failed: %s", e)
    api_key = ""
    if bookkit.cloud_fallback_allowed():
        import run_gemini_omni
        api_key = run_gemini_omni.get_gemini_api_key()
    if api_key:
        payload = json.dumps({
            "contents": [{"parts": [{"text": merge_inst}]}],
            "generationConfig": {"temperature": 0.2},
        }).encode("utf-8")
        for m in ("gemini-2.5-flash", "gemini-2.0-flash"):
            try:
                req = urllib.request.Request(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                    data=payload,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for cand in data.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        txt = (part.get("text") or "").strip()
                        if txt and len(txt) > 20:
                            return txt
            except Exception as e:
                log.debug("prompt edit merge failed on %s: %s", m, e)
                continue
    # Clean deterministic fallback if API call unavailable
    return (base_prompt.rstrip(". ") + ". Refinements: " + "; ".join(edits) + ".").strip()


@route("POST", "/api/v2_keyframe_lock")
def _v2_keyframe_lock(r: Request):
    """Lock or unlock an individual Step 18 keyframe in keyframes_v2.json; when locking, merges any pending visual edits into the shot prompt."""
    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    locked = bool(r.body.get("locked", True))
    current_prompt = str(r.body.get("prompt") or "").strip()
    if not slug or not shot_id:
        raise PlanError("project and id are required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    meta_path = pd / "keyframes_v2.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except Exception:
            meta = {}
    cur = [str(x) for x in (meta.get("locked") or []) if str(x) != shot_id]
    updated_prompt = ""
    if locked:
        cur.append(shot_id)
        pending = dict(meta.get("pending_edits") or {})
        saved_edits = pending.pop(shot_id, None) or []
        req_edits = [str(x).strip() for x in (r.body.get("edits") or []) if str(x or "").strip()] if isinstance(r.body.get("edits"), list) else []
        edits = req_edits if req_edits else saved_edits
        if edits:
            prompts = dict(meta.get("prompts") or {})
            base = current_prompt or str(prompts.get(shot_id) or "")
            updated_prompt = _merge_edits_into_prompt(base, edits)
            prompts[shot_id] = updated_prompt
            meta["prompts"] = prompts
        meta["pending_edits"] = pending
    meta["locked"] = sorted(cur)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"status": "ok", "id": shot_id, "locked": locked, "updated_prompt": updated_prompt, "pending_edits": []}


@route("POST", "/api/v2_keyframe_delete")
@keyframe_busy.one_at_a_time("Deleting the keyframe")
def _v2_keyframe_delete(r: Request):
    """Delete an individual unlocked Step 18 keyframe PNG so it is not used as a reference."""
    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "").strip() if c.isalnum() or c in "-_")
    if not slug or not shot_id:
        raise PlanError("project and id are required")
    pd = pdir(slug, "book")
    meta_path = pd / "keyframes_v2.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
            if shot_id in (meta.get("locked") or []):
                raise PlanError(f"Keyframe {shot_id} is locked. Unlock it first before deleting.")
        except PlanError:
            raise
        except Exception as e:
            log.debug("keyframes_v2.json lock check failed: %s", e)
    png = pd / "keyframes" / f"{shot_id}.png"
    removed = False
    if png.is_file():
        png.unlink(missing_ok=True)
        removed = True
    return {"status": "ok", "id": shot_id, "removed": removed}


@route("POST", "/api/v2_wardrobe_states_save")
def _v2_wardrobe_states_save(r: Request):
    """Save scene/location-specific wardrobe states for a character and sync real-time across Steps 09, 12, 14, and 18."""
    import continuity_sync

    slug = str(r.body.get("project") or "").strip()
    character = str(r.body.get("character") or "").strip()
    states = r.body.get("states")
    if not slug or not character or not isinstance(states, list):
        raise PlanError("project, character, and states list are required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    ws_path = step_home.data_file(pd, "wardrobe_states.json")
    cur: dict[str, Any] = {}
    if ws_path.is_file():
        try:
            cur = json.loads(ws_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    key = next((k for k in cur if k.lower() == character.lower()), character)
    prev_states = list(cur.get(key) or []) if isinstance(cur.get(key), list) else []
    clean_states = []
    for st in states:
        if not isinstance(st, dict):
            continue
        w = str(st.get("wardrobe") or "").strip()
        sc = str(st.get("scenes") or "").strip()
        loc = str(st.get("location") or "").strip()
        if w or sc or loc:
            clean_states.append({"scenes": sc, "location": loc, "wardrobe": w})
    cur[key] = clean_states
    ws_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")

    # Surgically sync ONLY the wardrobe entries that were added or modified
    prev_by_scene = {
        str(st.get("scenes") or "").strip().lower(): str(st.get("wardrobe") or "").strip()
        for st in prev_states if isinstance(st, dict)
    }
    sync_report: dict[str, Any] = {"updated_steps": [], "changes": [], "preserved": []}
    for st in clean_states:
        sc_spec = st["scenes"]
        new_w = st["wardrobe"]
        old_w = prev_by_scene.get(sc_spec.lower(), "")
        if new_w and new_w != old_w:
            r_sync = continuity_sync.sync_scene_wardrobe(
                pd,
                slug,
                character=key,
                scene_spec=sc_spec,
                location=st["location"],
                wardrobe_text=new_w,
                old_wardrobe=old_w,
                source_step="cast",
            )
            for fld in ("updated_steps", "changes", "preserved"):
                for item in r_sync.get(fld) or []:
                    if item not in sync_report[fld]:
                        sync_report[fld].append(item)
    try:                                                   # steps/11_cast/prompts/<character> - wardrobe, scenes ....txt
        step_home.write_character_prompts(pd, slug, key)
    except (OSError, ValueError) as e:
        log.warning("could not write the Step 11 prompt files of %s: %s", key, e)
    return {"status": "ok", "character": key, "states": clean_states, "sync_report": sync_report}


@route("POST", "/api/v2_turnaround_text_save")
def _v2_turnaround_text_save(r: Request):
    """Save a Step 12 description typed by the user. No outfit_index: the character's description (its Step 11 cast
    file, which Step 12 shows). outfit_index: that outfit's look in wardrobe_states.json, kept as set by hand (Step
    08's rebuild keeps a hand outfit for its scenes), then the outfits are regrouped (an outfit made the same as
    another joins it, and its pictures move with it)."""
    import continuity_book
    slug = str(r.body.get("project") or "").strip()
    character = str(r.body.get("character") or "").strip()
    text = re.sub(r"\s+", " ", str(r.body.get("text") or "")).strip()
    raw_idx = r.body.get("outfit_index")
    if not slug or not character or not text:
        raise PlanError("project, character and text are required")
    pd = pdir(slug, "book")
    if raw_idx is None or raw_idx == "" or int(raw_idx) < 0:
        ch = character_tokens.load_character(slug, character)
        if not isinstance(ch, dict):
            ch = character_tokens.create_character_from_description(slug, character, text, text)
        ch["description"] = text
        ch["visual_token"] = text
        ch["clothing"] = ""
        # Step 12 shows description, clothing and notes as one text, so the typed text is all three: old notes left
        # in were added back after it ("Sam, red hair. a five-year-old boy, brown hair ...")
        ch["consistency_notes"] = text
        character_tokens.save_character(ch)
        return {"status": "ok", "character": character, "desc": text}
    idx = int(raw_idx)
    ws_path = step_home.data_file(pd, "wardrobe_states.json")
    cur: dict[str, Any] = {}
    if ws_path.is_file():
        try:
            cur = json.loads(ws_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            cur = {}
    key = next((k for k in cur if k.lower() == character.lower()), "")
    rows = list(cur.get(key) or []) if key else []
    if not 0 <= idx < len(rows) or not isinstance(rows[idx], dict):
        raise PlanError("outfit index out of range")
    row = rows[idx]
    rows[idx] = {"scenes": str(row.get("scenes") or ""), "location": str(row.get("location") or ""), "wardrobe": text}
    cur[key] = rows
    ws_path.write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        continuity_book.write_scene_wardrobe(pd)
    except (OSError, ValueError) as e:
        log.warning("could not regroup the outfits of %s: %s", key, e)
    return {"status": "ok", "character": key, "outfit_index": idx, "wardrobe": text}


@route("POST", "/api/v2_wardrobe_state_delete")
def _v2_wardrobe_state_delete(r: Request):
    """Delete a wardrobe change state for a character (syncs back to Step 11 wardrobe_states.json & removes its Step 12 turnaround PNGs)."""
    slug = str(r.body.get("project") or "").strip()
    character = str(r.body.get("character") or "").strip()
    idx = int(r.body.get("outfit_index", -1))
    if not slug or not character or idx < 0:
        raise PlanError("project, character, and outfit_index (>= 0) are required")

    pd = pdir(slug, "book")
    ws_path = step_home.data_file(pd, "wardrobe_states.json")
    cur: dict[str, Any] = {}
    if ws_path.is_file():
        try:
            cur = json.loads(ws_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    key = next((k for k in cur if k.lower() == character.lower()), "")
    states = list(cur.get(key) or []) if key else []
    if idx >= len(states):
        raise PlanError("wardrobe state index out of range")

    removed = states.pop(idx)
    if states:
        cur[key] = states
    elif key:
        cur.pop(key, None)
    ws_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")

    # Remove the deleted outfit's PNGs and shift higher outfit indices down so remaining turnarounds stay aligned
    safe = "".join(c if c.isalnum() else "_" for c in character.lower()).strip("_") or "char"
    t_dir = pd / "assets" / "turnarounds"
    if t_dir.is_dir():
        del_num = idx + 1
        for v in (*turnaround_sheet.RING_VIEWS, "sheet", "views", "expressions"):
            (t_dir / f"{safe}_outfit{del_num}_{v}.png").unlink(missing_ok=True)
        for old_num in range(del_num + 1, len(states) + 2):
            for v in (*turnaround_sheet.RING_VIEWS, "sheet", "views", "expressions"):
                src = t_dir / f"{safe}_outfit{old_num}_{v}.png"
                dst = t_dir / f"{safe}_outfit{old_num - 1}_{v}.png"
                if src.is_file():
                    src.replace(dst)

    import continuity_sync
    sync_report: dict[str, Any] = {"updated_steps": [], "changes": [], "preserved": []}
    if isinstance(removed, dict) and str(removed.get("scenes") or "").strip():
        sync_report = continuity_sync.sync_scene_wardrobe(
            pd,
            slug,
            character=key or character,
            scene_spec=str(removed.get("scenes") or ""),
            location=str(removed.get("location") or ""),
            wardrobe_text="",
            old_wardrobe=str(removed.get("wardrobe") or ""),
            source_step="cast",
        )
    try:                                                   # steps/11_cast/prompts/<character> - wardrobe, scenes ....txt
        step_home.write_character_prompts(pd, slug, character)
    except (OSError, ValueError) as e:
        log.warning("could not write the Step 11 prompt files of %s: %s", character, e)
    return {"status": "ok", "character": character, "removed": removed, "remaining": len(states), "sync_report": sync_report}




def _ring_picture(t_dir: Path, safe: str, outfit_id: str, view: str) -> Path | None:
    """This outfit's own picture of a view (outfit1 also under the plain name); None when not drawn."""
    names = [f"{safe}_{view}.png"] if outfit_id == "default" else [f"{safe}_{outfit_id}_{view}.png"]
    if outfit_id in ("default", "outfit1"):
        names += [f"{safe}_outfit1_{view}.png", f"{safe}_{view}.png"]
    return next((t_dir / n for n in names if (t_dir / n).is_file() and (t_dir / n).stat().st_size > 100), None)


# The views drawn from the front picture with their angle stated (the rest are turned from a neighbour). The left
# 3/4 and side were turned three times in a row and a woman's loose waves became a sleek bob by 225 degrees; drawn
# like the right side, they keep the front's hair.
DRAWN_VIEWS = ("three_quarter", "profile", "back", "three_quarter_left", "profile_left")
_LEFT_OF = {"three_quarter_left": "three_quarter", "profile_left": "profile"}


def _turn_ring_view(pd: Path, t_dir: Path, safe: str, outfit_id: str, view: str, out_png: Path, char_name: str,
                    *, fresh: bool = False, engine: str = "", plan_only: bool = False, desc: str = "",
                    quadruped: bool = False, clothed: bool = False, hand_details: str = "") -> str:
    """Draw a view of the 360-degree turnaround by turning its neighbour 45 degrees with the Angles app
    (turnaround_sheet.RING_SOURCE). The back is turned from the rear 3/4, or twice from the side view (the rear 3/4 is
    kept) when the rear 3/4 is not drawn. The 3/4 and side views keep their own path (it reads the description too).
    "" when this view is not turned this way (front, 3/4, side; no neighbour; an engine other than ComfyUI; no Angles
    pack): the caller draws it as before. A new view with no neighbour raises, naming the view to draw first."""
    import hashlib
    import shutil
    import tempfile
    from local_runners.comfyui_runner import ComfyUIRunner
    if view in ("front", "three_quarter", "profile") or engine.strip().lower() in ("sd_cli", "gemini", "cloud"):
        return ""
    drawn_left = view in _LEFT_OF and not quadruped     # drawn by the caller (an animal's left side may be mirrored)
    # The left side is the right side mirrored when nothing on the character is written or worn on one side: the
    # three turns from the front went too far on Rex (a dog's long body) and drifted in colour. With lettering
    # (Mom's CHEF apron) a mirror would reverse it, so the left side is turned instead.
    right_of = {"three_quarter_left": "three_quarter", "profile_left": "profile", "back_three_quarter_left": "back_three_quarter"}
    # Only a four-legged animal: a person's or figure's clothes carry one-sided details the drawing model adds
    # unasked (Max's front has a flag patch on one sleeve, a chevron on the other and a collar pin: mirrored, the
    # 315 view lost the flag patch), so their left side is turned.
    if view in right_of and quadruped and turnaround_sheet.mirror_safe(desc):
        right = _ring_picture(t_dir, safe, outfit_id, right_of[view])
        if right is not None:
            if plan_only:
                return f"The {turnaround_sheet.VIEW_WORDS[right_of[view]]} mirrored (left and right swapped); nothing is drawn."
            from PIL import Image, ImageOps
            with Image.open(right) as im:
                ImageOps.mirror(im.convert("RGB")).save(out_png)
            turnaround_prompts.forget(pd, out_png)
            return f"mirrored from the {turnaround_sheet.VIEW_WORDS[right_of[view]]}"
    # A four-legged animal: the Angles turns went too far or not far enough on Rex's long body, so its side and back
    # views are drawn by Klein from the front view (the caller), and the rear 3/4 is the back turned 45 degrees
    # towards the side (the left side is then mirrored).
    # Dressed (Rex's blue vest), Klein drew the back without the vest: the rear views are then turned with Angles
    # from the side view, which keeps the clothes; on a dog Angles turns short, so two turns make the rear 3/4 and a
    # third the back.
    if drawn_left or (quadruped and view == "back" and not clothed):
        return ""
    steps: list[tuple[str, str]] = []                   # (direction, view saved after this turn; "" = not kept)
    src_view, direction = (("back", "left") if quadruped and not clothed and view == "back_three_quarter"
                           else turnaround_sheet.RING_SOURCE[view])
    src = _ring_picture(t_dir, safe, outfit_id, src_view)
    if quadruped and clothed and view in ("back_three_quarter", "back"):
        rear = _ring_picture(t_dir, safe, outfit_id, "back_three_quarter") if view == "back" else None
        if rear is not None:
            src_view, src, steps = "back_three_quarter", rear, [("right", "back")]
        else:
            src_view, src = "profile", _ring_picture(t_dir, safe, outfit_id, "profile")
            steps = [("right", ""), ("right", "back_three_quarter")] + ([("right", "back")] if view == "back" else [])
            if src is None:
                raise PlanError(f"Draw the {turnaround_sheet.VIEW_WORDS['profile']} of {char_name} first: the "
                                f"{turnaround_sheet.VIEW_WORDS[view]} is that view turned.")
    elif src is None and view == "back" and not quadruped:
        src_view, src = "profile", _ring_picture(t_dir, safe, outfit_id, "profile")
        steps = [("right", "back_three_quarter"), ("right", "back")]
    elif src is not None:
        steps = [(direction, view)]
    if src is None:
        if view == "back":
            return ""                                   # no side view either: drawn from the front as before
        raise PlanError(f"Draw the {turnaround_sheet.VIEW_WORDS[src_view]} of {char_name} first: the "
                        f"{turnaround_sheet.VIEW_WORDS[view]} is that view turned 45 degrees.")
    details = hand_details or "Full body standing figure, the same character with the same clothes, plain light-gray studio backdrop."
    if not hand_details and not turnaround_sheet.is_non_humanoid(char_name, desc):   # the hair said, as the front shows it
        hair = turnaround_sheet.front_hair(_ring_picture(t_dir, safe, outfit_id, "front") or Path())
        if hair:
            details = ("Full body standing figure, the same character with the same clothes and exactly the same hair: "
                       f"{hair}. Plain light-gray studio backdrop.")
    if plan_only:                                       # the prompt shown under the picture; nothing is drawn
        # shown in English: the app also gets the Chinese camera command its LoRA was trained on (TURN_MOVES)
        froms = [src_view] + [v for _w, v in steps[:-1]]
        return "\n".join(f"Turned from the {turnaround_sheet.VIEW_WORDS[v_from] if v_from else 'view before'} (Angles app): "
                          f"Rotate the camera 45 degrees to the {way}. {details}"
                          for (way, _v), v_from in zip(steps, froms))
    ad = ROOT / "apps" / "angles"
    try:
        mf = json.loads((ad / "app.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mf = None
    models_root = ROOT / "models"
    if not mf or any(not (models_root / str(m.get("dir") or "") / Path(str(m.get("file") or "")).name).is_file()
                     for m in mf.get("models") or []):
        if view == "back":
            return ""
        raise PlanError(f"The {turnaround_sheet.VIEW_WORDS[view]} needs the Angles app (model pack image-qwen-edit): "
                        "install it on the Models page.")
    runner = ComfyUIRunner()
    if not runner.is_installed():
        from local_runners.comfyui_lifecycle import ensure_comfyui_started
        ensure_comfyui_started(root=ROOT, base_url=getattr(runner, "base_url", None), wait_ready_s=45.0)
    seed = -1 if fresh else (int.from_bytes(hashlib.sha256(src.read_bytes()).digest()[:4], "little") % 2_000_000_000) + 1

    def _turn(start: Path, moves: list[tuple[str, str]], seed_: int) -> None:
        with tempfile.TemporaryDirectory(prefix="studio-ring-") as tmp_:
            cur = start
            for i, (way, saved_view) in enumerate(moves):
                res = runner.run({"app_dir": str(ad), "output_dir": str(Path(tmp_) / str(i)),
                                  "values": {"image": str(cur), "move": turnaround_sheet.TURN_MOVES[way], "details": details, "seed": seed_}})
                cur = Path(str(res.get("output_path") or ""))
                if not (cur.is_file() and cur.stat().st_size > 100):
                    raise PlanError(f"The Angles app did not draw the {turnaround_sheet.VIEW_WORDS[saved_view or view]} of {char_name}.")
                if not saved_view:                      # a turn on the way, not kept
                    continue
                dst = out_png if saved_view == view else out_png.with_name(out_png.name[: -len(f"_{view}.png")] + f"_{saved_view}.png")
                shutil.copy2(cur, dst)
                # colours back to a view drawn straight from the front (each turn drifts a little, three turns made a
                # green uniform grey at 225 degrees): an animal or machine to the front view, its coat looks the same
                # all round; a person's rear 3/4 to the back view, which shows what it shows (a person's back is not
                # its front: Mom's white blouse behind a black apron)
                if turnaround_sheet.is_non_humanoid(char_name, desc):
                    ref = _ring_picture(t_dir, safe, outfit_id, "front")
                elif saved_view in ("back_three_quarter", "back_three_quarter_left"):
                    ref = _ring_picture(t_dir, safe, outfit_id, "back")
                else:
                    ref = None
                if ref is not None and ref != dst:
                    try:
                        turnaround_sheet.match_figure_colours(dst, ref)
                    except Exception as e:              # an unreadable picture keeps the turn as drawn
                        log.warning("could not match the colours of %s: %s", dst.name, e)
                turnaround_prompts.forget(pd, dst)

    _turn(src, steps, seed)
    return "comfyui:angles (turned 45 degrees" + {1: "", 2: " twice"}.get(len(steps), f" {len(steps)} times") + ")"


def _linked_face_refs(pd: Path, t_dir: Path, char_name: str, cast_names: list[str],
                      overrides: dict[str, str]) -> list[tuple[Path, str]]:
    """[(picture, source)] of the first character linked to char_name in Step 11 (cast_ids.links) that has a turnaround
    picture, for its face; [] when it is linked to nobody or they have no picture yet."""
    import cast_ids
    import character_identity
    try:
        linked = cast_ids.links(pd).get(str(char_name).lower()) or []
    except (OSError, ValueError, TypeError) as e:
        log.debug("character links of %s: %s", char_name, e)
        return []
    for other in linked:
        refs = character_identity.find_canonical_character_refs(t_dir, other, known_names=cast_names, overrides=overrides, limit=1)
        if refs:
            return [(refs[0][0], f"{other} (linked in Step 11)")]
    return []


@route("POST", "/api/v2_turnaround_render")
def _v2_turnaround_render(r: Request):
    """Generate or upload a character turnaround view (front, three_quarter, profile) per outfit state in assets/turnarounds/."""

    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    view = str(r.body.get("view") or "front").strip().lower()
    outfit_id = "".join(c for c in str(r.body.get("outfit_id") or "default").strip().lower() if c.isalnum() or c in "_-") or "default"
    if not slug or not char_name or view not in turnaround_sheet.RING_VIEWS:
        raise PlanError(f"project, character, and a valid view ({', '.join(turnaround_sheet.RING_VIEWS)}) are required")

    pd = pdir(slug, "book")
    safe = "".join(c if c.isalnum() else "_" for c in char_name.lower()).strip("_") or "char"
    t_dir = pd / "assets" / "turnarounds"
    t_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{safe}_{view}.png" if outfit_id == "default" else f"{safe}_{outfit_id}_{view}.png"
    out_png = t_dir / fname
    rel_url = f"/file/{slug}/assets/turnarounds/{fname}"

    b64 = str(r.body.get("image_base64") or "").strip()
    if b64:
        from studio_app import upload_validation

        raw, _img_ext = upload_validation.decode_verified_base64(b64, kind="image", min_bytes=64)
        out_png.write_bytes(raw)
        turnaround_prompts.forget(pd, out_png)
        ref_name = f"{char_name} ({view.replace('_', ' ')}{'' if outfit_id == 'default' else ', ' + outfit_id})"
        ref = reference_prompts.generate_in_background(pd, step_numbers.TURNAROUNDS, ref_name, out_png,
                                                       subject=char_name, purpose=f"the {view.replace('_', ' ')} view of a character turnaround")
        return {"status": "ok", "character": char_name, "outfit_id": outfit_id, "view": view, "image_url": rel_url, "model": "uploaded",
                "reference_prompt": ref}

    if bool(r.body.get("async", False)):
        from studio_app import render_jobs

        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(
            f"turnaround:{slug}:{char_name}:{view}",
            lambda: _v2_turnaround_render(Request(query=r.query, body=sync_body)),
        )

    hand = turnaround_prompts.hand(pd, char_name, outfit_id, view)   # the prompt typed on Step 12, sent as it is
    # an insect's back keeps its own path (drawn from its side view with its own words: the jumping legs)
    insect_back = view == "back" and turnaround_sheet.is_insect(char_name, str(r.body.get("desc") or ""), "")
    prompt_only_ring = bool(r.body.get("prompt_only", False))
    # The back is drawn from the front picture with its angle stated ("rotated 180 degrees ... from directly behind"),
    # never turned: turned 45 degrees at a time by the Angles app it was not always 180 degrees from the front (a
    # dressed dog's back stayed a rear 3/4 on every seed, also when the turn was told where to end); drawn, it was
    # straight behind with its vest on the first try.
    drawn_back = view == "back"
    # A prompt typed on a turned view (the rear 3/4 views, an animal's left side) draws that view anew from the front
    # picture with the typed words, instead of turning its neighbour (2027-01-01, the user's choice). Left empty, the
    # view is turned as before.
    draw_anew = bool(hand) and view != "front" and not insect_back
    if draw_anew:
        head, words = turnaround_prompts.split_turn(hand["prompt"])     # an older save kept the "Turned from ..." lines
        if head and words.strip():
            hand = {**hand, "prompt": words}
    turned = "" if insect_back or drawn_back or draw_anew else _turn_ring_view(pd, t_dir, safe, outfit_id, view, out_png, char_name,
                                                    fresh=bool(r.body.get("fresh_seed", False)),
                                                    engine=str(r.body.get("engine") or ""), plan_only=prompt_only_ring,
                                                    hand_details=turnaround_prompts.ring_details(hand["prompt"]) if hand else "",
                                                    desc=f"{r.body.get('desc') or ''}, {r.body.get('wardrobe') or ''}",
                                                    quadruped=turnaround_sheet.is_quadruped(
                                                        char_name, f"{r.body.get('desc') or ''}, {r.body.get('wardrobe') or ''}", ""),
                                                    clothed=outfit_id != "default" and "covers the back" in
                                                    turnaround_sheet.worn_from_behind(str(r.body.get("wardrobe") or "")))
    if turned and prompt_only_ring:
        return {"status": "ok", "prompt_only": True, "prompts": [{"prompt": turned, "negative": ""}]}
    if turned:
        return {"status": "ok", "character": char_name, "outfit_id": outfit_id, "view": view, "image_url": rel_url,
                "model": turned, "refs_used": 1,
                # the back turned twice from the side also saves the rear 3/4 on the way
                "also_saved": ["back_three_quarter"] if view == "back" and ("twice" in turned or "times" in turned) else [],
                "character_control": {"reference_source": f"{char_name} ({turnaround_sheet.VIEW_WORDS[turnaround_sheet.RING_SOURCE[view][0]]})",
                                      "reference_reason": "ring_turn"}}

    desc = str(r.body.get("desc") or "").strip()
    wardrobe = str(r.body.get("wardrobe") or "").strip()
    if wardrobe.lower() == "no clothing or accessories":     # cast_records.NO_OUTFIT: nothing worn, nothing to draw
        wardrobe = ""                                       # ("Wearing: no clothing" puts clothing in the picture)
    look = str(r.body.get("look") or "").strip()
    if not look:
        try:
            look = _resolve_set_film_style(pd)[0]
        except Exception:
            look = ""
    if not look:
        look = "pixar_3d"
    # Honor per-character visual style override (mixed-media films) if saved on Step 11 dossier
    char_style_override = str(r.body.get("style_override") or "").strip()
    saved_ch: dict[str, Any] | None = None
    try:
        loaded_ch = character_tokens.load_character(slug, char_name)
        if isinstance(loaded_ch, dict):
            saved_ch = loaded_ch
            if not char_style_override and str(loaded_ch.get("style_override") or "").strip():
                char_style_override = str(loaded_ch["style_override"]).strip()
    except Exception as e:
        log.debug("style_override lookup failed: %s", e)
    effective_look = char_style_override or look
    import character_types_registry as ctr
    style_obj = ctr.get_style(effective_look) or {}
    look_desc = str(style_obj.get("positives") or effective_look)
    style_neg = str(style_obj.get("negatives") or "")
    is_mono_turn = _is_monochrome_project(effective_look, look_desc, pd)
    if is_mono_turn:
        look_desc = f"{look_desc}, strict black and white monochrome film noir, grayscale silver-halide photography, zero color"
        style_neg = _dedupe_csv(", ".join(x for x in (style_neg, _MONO_NEG_GUARD) if x))
    view_desc = {
        # the angle as a number: a view whose angle is written out comes out at it
        "front": "straight-on 0-degree front view facing the camera",
        "three_quarter": "45-degree three-quarter view, the body turned 45 degrees from the front",
        "profile": "strict 90-degree side profile view",
        "three_quarter_left": "315-degree three-quarter view, the body turned 45 degrees from the front the other way",
        "profile_left": "strict 270-degree side profile view, the other side",
        "back": "180-degree back view seen from directly behind, facing straight away from the camera",
        # drawn only from a typed prompt (otherwise turned from the side view with the Angles app)
        "back_three_quarter": "135-degree rear three-quarter view, the body turned 135 degrees from the front, seen mostly from behind",
        "back_three_quarter_left": "225-degree rear three-quarter view, the body turned 135 degrees from the front the other way, "
                                   "seen mostly from behind",
    }[view]

    import character_identity
    import hashlib
    import tempfile

    cast_profiles = _load_project_cast_profiles(slug, pd)
    cast_names = [c["name"] for c in cast_profiles]
    if char_name not in cast_names:
        cast_names.append(char_name)
    overrides = character_identity.load_identity_overrides(pd)
    canon_id = character_identity.canonical_character_key(char_name, known_names=cast_names, overrides=overrides)
    canon_label = canon_id.replace("_", " ").upper()

    # 3/4 Angle and Side Profile MUST use THIS card/outfit's Front View image as their primary visual reference
    front_candidates = (
        [t_dir / f"{safe}_{outfit_id}_front.png", t_dir / f"{safe}_front.png"]
        if outfit_id != "default"
        else [t_dir / f"{safe}_front.png", t_dir / f"{safe}_outfit1_front.png"]
    )
    front_ref = next((p for p in front_candidates if p.is_file() and p.stat().st_size > 100), None)

    ref_imgs: list[Path] = []
    ref_source = ""
    ref_reason = "new_distinct_character"
    twin_allowed_with: list[str] = []
    likeness = "is explicitly described as a twin of"
    other_non_twin: list[dict[str, str]] = []
    other_front_pngs: list[tuple[str, Path]] = []

    if view in DRAWN_VIEWS or draw_anew:
        if front_ref is None:
            raise PlanError(f"Generate or upload the Front View of {char_name} first — 3/4 Angle and Side Profile require the Front View as a visual reference.")
        tq_name = "three_quarter_left" if view in _LEFT_OF else "three_quarter"      # the 270 view is drawn from the 315
        tq_candidates = (
            [t_dir / f"{safe}_{outfit_id}_{tq_name}.png", t_dir / f"{safe}_{tq_name}.png"]
            if outfit_id != "default"
            else [t_dir / f"{safe}_{tq_name}.png", t_dir / f"{safe}_outfit1_{tq_name}.png"]
        )
        # a four-legged animal's side view is drawn from the front view, not turned from the 3/4: the Angles turn went
        # past 90 degrees on Rex's long body (his rump showed); a dog seen side-on is a common picture for Klein
        side_from_3q = view in ("profile", "profile_left") and not turnaround_sheet.is_quadruped(char_name, f"{desc}, {wardrobe}", "")
        tq_ref = next((p for p in tq_candidates if p.is_file() and p.stat().st_size > 100), None) if side_from_3q else None
        # a four-legged animal: the front view leads (the pose), the view beside it comes second so its clothes keep
        # their cut (Rex's vest became a harness side-on when only the front was given)
        quad_next = None
        if not side_from_3q and view in ("profile", "profile_left", "back"):
            near = ({"profile": ["three_quarter"], "profile_left": ["three_quarter_left"]}.get(view)
                    or ["back_three_quarter", "profile", "three_quarter"])
            quad_next = next((p for v in near if (p := _ring_picture(t_dir, safe, outfit_id, v)) is not None), None)
        if tq_ref is not None:
            ref_imgs = [tq_ref, front_ref]
            ref_source = f"{char_name} (3/4 View -> Profile)"
        elif quad_next is not None:
            ref_imgs = [front_ref, quad_next]
            ref_source = f"{char_name} (Front View + {quad_next.stem.rsplit('_', 1)[-1]})"
        else:
            ref_imgs = [front_ref]
            ref_source = f"{char_name} (Front View)"
        ref_reason = "front_view_angle_rotation"
    else:
        # 1a. Explicit Step 09 uploaded cast reference photo for THIS exact character slug takes top priority
        #     so uploading a real photo for e.g. "Security Officer Max" is never overridden by another variant ("max_front.png").
        canon_refs: list[tuple[Path, str]] = []
        cast_ref_dir = step_home.cast_pictures(pd)
        if cast_ref_dir.is_dir():
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                exact_ref = cast_ref_dir / f"{safe}_ref{ext}"
                if exact_ref.is_file() and exact_ref.stat().st_size > 100:
                    canon_refs = [(exact_ref, f"{char_name} (Step 11 Reference)")]
                    ref_reason = "uploaded_cast_photo_restyle"
                    break

        # 1b. Same-character identity lock: if ANY picture already exists for this character
        #     (another outfit OR a costume/scene variant like CAPTAIN TOMMY <-> TOMMY, FIRST OFFICER JUDAH <-> JUDAH),
        #     use it as the visual reference so the character keeps the exact same face/body across all costumes/scenes.
        if not canon_refs:
            canon_refs = character_identity.find_canonical_character_refs(
                t_dir,
                char_name,
                prefer_outfit=outfit_id,
                exclude_path=out_png,
                known_names=cast_names,
                overrides=overrides,
                limit=1,
            )
        # 1c. Canonical-slug Step 09 uploaded cast reference photo fallback
        if not canon_refs and cast_ref_dir.is_dir() and canon_id != safe:
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                cand_p = cast_ref_dir / f"{canon_id}_ref{ext}"
                if cand_p.is_file() and cand_p.stat().st_size > 100:
                    canon_refs = [(cand_p, f"{char_name} (Step 11 Reference)")]
                    ref_reason = "uploaded_cast_photo_restyle"
                    break
        # 1d. A character the user linked in Step 11 as another form of one ("CAPTAIN SAM" linked to "SAM"): with no
        #     picture of its own yet, it takes the face of the linked one's picture and wears its own card's clothes.
        #     Unlinked, a titled character is a character of its own and never borrows a face (2027-01-01, the user's rule).
        if not canon_refs:
            linked_refs = _linked_face_refs(pd, t_dir, char_name, cast_names, overrides)
            if linked_refs:
                canon_refs = linked_refs
        if canon_refs:
            ref_imgs = [p for p, _src in canon_refs]
            ref_source = canon_refs[0][1]
            if ref_reason != "uploaded_cast_photo_restyle":
                ref_reason = "same_character_costume_change"
        else:
            # 2. Separate character with a different canonical name:
            #    ONLY allowed to look alike if descriptions explicitly state they are twins!
            twin_ref_path: Path | None = None
            twin_ref_name = ""
            seen_other_canon: set[str] = set()
            for other in cast_profiles:
                oname = other["name"]
                ocanon = character_identity.canonical_character_key(oname, known_names=cast_names, overrides=overrides)
                if ocanon == canon_id:
                    continue
                alike = character_identity.said_to_look_like(desc, oname, cast_names)     # "identical to JUDAH except ..."
                is_twin = alike or character_identity.explicit_twin_relationship(char_name, desc, oname, other.get("desc", ""))
                if is_twin:
                    twin_allowed_with.append(oname)
                    if twin_ref_path is None:
                        t_refs = character_identity.find_canonical_character_refs(
                            t_dir, oname, known_names=cast_names, overrides=overrides, limit=1,
                        )
                        if t_refs:
                            twin_ref_path, twin_ref_name = t_refs[0]
                            if alike:
                                likeness = "is described on the character's card as looking like"
                elif ocanon not in seen_other_canon:
                    seen_other_canon.add(ocanon)
                    other_non_twin.append(other)
                    o_refs = character_identity.find_canonical_character_refs(
                        t_dir, oname, known_names=cast_names, overrides=overrides, limit=1,
                    )
                    if o_refs and o_refs[0][0].name.endswith("_front.png"):
                        other_front_pngs.append((oname, o_refs[0][0]))

            if twin_ref_path is not None:
                ref_imgs = [twin_ref_path]
                ref_source = f"{twin_ref_name} (explicit twin)" if "twin" in likeness else twin_ref_name
                ref_reason = "explicit_twin"


    if outfit_id != "default":          # an outfit that is a whole look is drawn alone (turnaround_sheet.outfit_subject)
        desc, wardrobe = turnaround_sheet.outfit_subject(desc, wardrobe)
    clean_desc = turnaround_sheet.sanitize_turnaround_subject(desc, wardrobe)
    archetype_str = str((saved_ch or {}).get("archetype") or "") if isinstance(saved_ch, dict) else ""
    if view == "back" and front_ref is not None and turnaround_sheet.is_insect(char_name, clean_desc or desc, archetype_str):
        # an insect's front view holds the model to the eyes and head: its side view shows the wings and hind legs
        side = next((p for v in ("profile", "three_quarter")
                     if (p := front_ref.with_name(front_ref.name.replace("_front.png", f"_{v}.png"))).is_file()
                     and p.stat().st_size > 100), None)
        if side is not None:
            ref_imgs, ref_source = [side], f"{char_name} (Side View)"
    is_non_human = turnaround_sheet.is_non_humanoid(char_name, clean_desc or desc, archetype_str)
    import cast_records as _cr
    is_toy = _cr.is_toy(clean_desc or desc) or _record_of(pd, char_name)[1] == "toy"
    if is_non_human or is_toy:                  # a toy has no skin or groomed hair: those words drew a grown man
        look_desc = turnaround_sheet.style_without_people(look_desc) or look_desc
    species_desc = clean_desc or desc
    _anat_front, _anat_back, anat_neg = turnaround_sheet.anatomy_clauses(char_name, species_desc, archetype_str)
    # A character with a cast record is drawn from its fields alone (head, face, limbs, how it moves): the generic
    # species clause contradicted them ("a mechanical head with lens or sensor eyes" for a one-lens robot drew two eyes)
    # The description on the page (Step 11 / Step 12, what the person sees and edits) is what is drawn. The record's text
    # is used only when the page sent none: the record is written with the continuity book and goes stale when the
    # description is edited later (the cast came out from the old prompts). Its kind still sets the pose.
    rec_look = _record_look(pd, char_name) if outfit_id == "default" else ""   # a scene outfit keeps its wardrobe
    if rec_look:
        rec, rec_kind = _record_of(pd, char_name)
        undressed = rec_kind in ("animal", "creature") and not str(rec.get("outfit") or "").strip()
        if not desc:
            clean_desc = rec_look
        elif undressed and wardrobe:              # the sent wardrobe was joined onto the description: take it off again
            clean_desc = turnaround_sheet.sanitize_turnaround_subject(desc, "")
            species_desc = clean_desc or desc
            _anat_front, _anat_back, anat_neg = turnaround_sheet.anatomy_clauses(char_name, species_desc, archetype_str)
        if rec_kind not in ("animal", "creature"):
            _anat_front = "full body standing upright, neutral pose, centered, plain light grey studio backdrop"
        else:
            # "standing upright" drew a panther as a man. An animal keeps the pose of its species, and is dressed only
            # when its record has an outfit (the fox came out in a suit its record and front view do not have)
            if not (is_non_human and not turnaround_sheet.is_machine(char_name, species_desc, archetype_str)):
                _anat_front = "full body, natural standing pose of its kind, centered, plain light grey studio backdrop"
            if undressed:
                wardrobe = ""
    if is_toy and clean_desc and "not a real person" not in clean_desc:
        clean_desc = f"{clean_desc}. A small toy with a toy's proportions and materials, not a real person"
    wardrobe_clause = f" Wearing: {wardrobe}." if (wardrobe and wardrobe.lower() not in (clean_desc or "").lower()) else ""
    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    distinct_cues, distinct_neg = (
        character_identity.build_distinct_character_cues(char_name, clean_desc or desc, other_non_twin, attempt=0)
        if (view == "front" and not ref_imgs and not is_non_human)
        else ("", "")
    )
    other_names_txt = ", ".join(o["name"] for o in other_non_twin[:6])

    # The hair as the front picture shows it: every other view is drawn from that picture, so its hair wins over the
    # description's ("hair pulled back" drew a bun at 270 degrees on a woman whose front view has loose waves)
    picture_hair = (turnaround_sheet.front_hair(front_ref)
                    if view != "front" and not is_non_human and front_ref is not None else "")

    def _build_turnaround_prompt(extra_distinct: str) -> str:
        distinct_clause = f" Distinctive individual features: {extra_distinct}." if extra_distinct else ""
        subj_desc = turnaround_sheet.without_hair(clean_desc or desc) if picture_hair else (clean_desc or desc)
        if view == "back":
            # The front view says what the character looks like; the words say only what is seen from behind. The
            # front view of another outfit is the reference when this one has none: then the outfit is named too.
            other_outfit = outfit_id != "default" and front_ref is not None and front_ref.name != f"{safe}_{outfit_id}_front.png"
            details = turnaround_sheet.extract_back_subject(wardrobe, clothed=not is_non_human) if other_outfit and wardrobe else ""
            if rec_look and not details:
                rec, kind = _record_of(pd, char_name)
                if kind in ("animal", "creature"):      # "solid black coat": the front view alone drew a spotted panther
                    details = turnaround_sheet.seen_from_behind(rec.get("hair") or "", rec.get("features") or "")
            if is_non_human and outfit_id != "default" and wardrobe:      # what the animal wears (Rex's vest)
                worn = turnaround_sheet.worn_from_behind(wardrobe)
                if worn and worn.lower() not in details.lower():
                    details = f"{details}, {worn}" if details else worn
            if not details and not is_non_human:       # an apron or front lettering drawn onto the back (Mom's CHEF apron)
                details = turnaround_sheet.front_only_from_behind(subj_desc)
            return turnaround_sheet.back_view_prompt(char_name, species_desc, archetype_str, details=details)
        if req_engine in ("gemini", "cloud"):
            if ref_imgs and view in DRAWN_VIEWS:
                ref_note = f" Using the attached Front View reference image of {char_name}, keep the EXACT SAME face, hair, body, and clothing, rendered as ONE single figure from a {view_desc}."
            elif ref_imgs and ref_reason == "uploaded_cast_photo_restyle":
                restyle_hint = str(style_obj.get("restyle_prompt") or f"Complete style transformation into {look_desc}")
                ref_note = (
                    f" UPLOADED REFERENCE PHOTO STYLE TRANSFORMATION: {restyle_hint}. "
                    f"Translate the person/subject shown in Image 1 ({char_name}) — preserving their recognizable likeness, hairstyle, glasses/accessories, and outfit — "
                    f"completely into the film's stylized visual look ({look_desc}, NOT a raw photograph), rendered as ONE single full-body figure from a {view_desc}."
                )
            elif ref_imgs and ref_reason == "same_character_costume_change":
                ref_note = (
                    f" CHARACTER IDENTITY LOCK: The attached image shows this EXACT SAME character ({canon_label}). "
                    f"Preserve their EXACT SAME face, head shape, eyes, nose, hair/fur, skin tone, age, and body proportions unchanged, "
                    f"and apply ONLY the costume/outfit/scene appearance described below, rendered as ONE single figure from a {view_desc}."
                )
            elif ref_imgs and ref_reason == "explicit_twin":
                ref_note = (
                    f" EXPLICIT TWIN LIKENESS: {char_name} {likeness} {ref_source}. "
                    f"Preserve the twin facial likeness from the attached reference image while applying {char_name}'s exact described outfit and details, rendered as ONE single figure from a {view_desc}."
                )
            elif other_names_txt:
                ref_note = f" Distinct face, hair, and build.{distinct_clause}"
            else:
                ref_note = distinct_clause
            return (
                f"Solo full-body {view_desc} of {char_name}: {subj_desc}.{ref_note}{wardrobe_clause} {_anat_front}. {look_desc}, soft even studio lighting."
            )

        # Keep local positive prompts concise and free of "turnaround sheet / grid / duplicate" words (CFG=1 models ignore "NO"!)
        if ref_imgs and view in DRAWN_VIEWS:
            insect_cue = " Strictly 6 jointed legs planted on the floor, 2 antennae, horizontal insect body." if turnaround_sheet.is_insect(char_name, subj_desc, archetype_str) else ""
            return (
                f"Same character ({char_name}) from reference, rotated to solo full-body {view_desc} "
                f"facing {'right' if view in _LEFT_OF else 'left'}: {subj_desc}.{wardrobe_clause}{insect_cue} {_anat_front}. {look_desc}, soft even studio lighting."
            )
        if ref_imgs and ref_reason == "uploaded_cast_photo_restyle":
            restyle_hint = str(style_obj.get("restyle_prompt") or f"Complete style transformation into {look_desc}")
            if is_non_human:
                return (
                    f"{restyle_hint}. Transform the animal/creature in Image 1 ({char_name}) completely into this stylized look — "
                    f"preserving its natural species anatomy, markings, and proportions while converting every surface into {look_desc} "
                    f"(NOT a real-world photograph, NOT a humanoid or bipedal figure). {subj_desc}.{wardrobe_clause} "
                    f"Solo full-body {view_desc}, {_anat_front}, soft even studio lighting."
                )
            return (
                f"{restyle_hint}. Transform the person/subject in Image 1 ({char_name}) completely into this stylized character look — "
                f"preserving their recognizable likeness, hairstyle, expression, glasses/accessories, and outfit while converting every surface into {look_desc} "
                f"(NOT a real-world photograph, NOT realistic human skin). {subj_desc}.{wardrobe_clause} "
                f"Solo full-body {view_desc}, {_anat_front}, soft even studio lighting."
            )
        if ref_imgs and ref_reason == "same_character_costume_change":
            return (
                f"Keep the exact same character ({canon_label}) from the reference image — identical face, head shape, eyes, nose, hair/fur, skin tone, age, and body proportions, and {look_desc} style — "
                f"now shown as a solo full-body {view_desc} wearing ONLY this new costume and scene appearance, replacing the clothing and accessories from the reference image: "
                f"{subj_desc}.{wardrobe_clause} {_anat_front}, soft even studio lighting."
            )
        if ref_imgs and ref_reason == "explicit_twin":
            return (
                f"Show the twin character ({char_name}) keeping the same twin facial likeness and {look_desc} style from the reference image, "
                f"as a solo full-body {view_desc} with this exact outfit and details: {subj_desc}.{wardrobe_clause} "
                f"{_anat_front}, soft even studio lighting."
            )
        if turnaround_sheet.is_insect(char_name, subj_desc, archetype_str):
            subj_kind = "natural insect"
            eff_view = "entomological slight three-quarter front view, low horizontal insect body parallel to the ground with all six jointed legs planted flat on the floor (front legs reaching forward on the ground)" if view == "front" else view_desc
            return (
                f"Full-body studio reference illustration of one single {subj_kind} ({char_name}), {eff_view}. "
                f"{subj_desc}.{distinct_clause}{wardrobe_clause} {_anat_front}. Style: {look_desc}. Soft even studio lighting."
            )
        if turnaround_sheet.is_quadruped(char_name, subj_desc, archetype_str):
            subj_kind = "wild quadruped animal"
            eff_view = "full-body front-facing standing pose with all four legs and torso clearly visible" if view == "front" else view_desc
            return (
                f"Full-body studio reference illustration of one single {subj_kind} ({char_name}), {eff_view}. "
                f"{subj_desc}.{distinct_clause}{wardrobe_clause} {_anat_front}. Style: {look_desc}. Soft even studio lighting."
            )
        return (
            f"A solo full-body studio portrait of one single character ({char_name}), {view_desc}. "
            f"{subj_desc}.{distinct_clause}{wardrobe_clause} {_anat_front}. Style: {look_desc}. Soft even studio lighting."
        )

    prompt = _build_turnaround_prompt(distinct_cues)
    if picture_hair:
        prompt = f"{prompt.rstrip()} Exactly the same hair as the reference image: {picture_hair}."
    import world_rules
    mine = world_rules.quietly(pd, world_rules.TURNAROUNDS, names=[char_name])       # the user's rules about this character
    if mine["say"]:
        prompt = f"{prompt.rstrip()} {mine['say']}."
    combined_neg = ", ".join(x for x in (distinct_neg, style_neg, anat_neg, mine["avoid"]) if x)
    if hand:                                     # typed on Step 12: its words and its Negative line, nothing added
        prompt, combined_neg = hand["prompt"], hand["negative"]
    if r.body.get("prompt_only"):                # Step 12 shows it under the picture (turnaround_prompts.py)
        return {"prompts": [{"prompt": prompt if hand else _succinct_image_prompt(prompt), "negative": combined_neg}]}
    used_prompt = prompt
    try:          # steps/12_turnaround/prompts/<character> <view> - turnaround render prompt.txt (the prompt actually drawn)
        view_words = view.replace("_", " ") + ("" if outfit_id == "default" else f" {outfit_id}")
        step_files.save_titled_prompt(pd, step_numbers.TURNAROUNDS, f"{char_name} {view_words}", "turnaround render prompt",
                                      prompt + (f"\n\nNegative: {combined_neg}" if combined_neg else ""))
    except (OSError, ValueError) as e:
        log.warning("could not save the Step 12 prompt file of %s: %s", char_name, e)
    fresh_seed = bool(r.body.get("fresh_seed", False))
    # Deterministic seed tied to character identity, outfit, style, view, description, and reference image bytes
    # so the same input images always produce the same turnaround unless fresh_seed=True (explicit Re-roll).
    ref_digests = "|".join(
        hashlib.sha256(p.read_bytes()).hexdigest()[:12]
        for p in ref_imgs
        if p and p.is_file()
    )
    seed_blob = f"{slug}:{canon_id}:{safe}:{outfit_id}:{effective_look}:{view}:{clean_desc or desc}:{ref_digests}"
    char_seed = -1 if fresh_seed else ((int.from_bytes(hashlib.sha256(seed_blob.encode("utf-8", errors="ignore")).digest()[:4], "little") % 2_000_000_000) + 1)
    must_use_ref = bool(ref_imgs) and (view in DRAWN_VIEWS or draw_anew
                                       or ref_reason in ("same_character_costume_change", "explicit_twin"))
    model_used = _render_keyframe_local_or_gemini(
        prompt, out_png, aspect_ratio="1:1", ref_images=ref_imgs, engine=req_engine,
        view=view, seed=char_seed, init_strength=None,
        require_ref=must_use_ref,
        bypass_cache=fresh_seed,
        fresh_seed=fresh_seed,
        extra_negative=combined_neg,
    )
    # a drawn back is checked too: seen from directly behind, or drawn again with other seeds (the last one is kept)
    if view == "back" and out_png.is_file() and turnaround_sheet.is_straight_back(out_png) is False:
        for k in (1, 2):
            model_used = _render_keyframe_local_or_gemini(
                prompt, out_png, aspect_ratio="1:1", ref_images=ref_imgs, engine=req_engine,
                view=view, seed=-1 if char_seed < 0 else (char_seed + 7919 * k) % 2_000_000_000 + 1, init_strength=None,
                require_ref=must_use_ref, bypass_cache=True, fresh_seed=fresh_seed, extra_negative=combined_neg,
            )
            if turnaround_sheet.is_straight_back(out_png) is not False:
                model_used = f"{model_used}; seen from directly behind after {k + 1} tries"
                break
        else:
            log.warning("the back of %s is not seen from directly behind after 3 tries", char_name)
            model_used = f"{model_used}; NOT seen from directly behind after 3 tries: draw it again or upload a back view"

    # Non-twin distinctness verification: if a new distinct character's Front View came out
    # looking too similar to an existing non-twin cast member, automatically retry once with
    # stronger facial differentiation and keep whichever render is more visually distinct.
    distinctness: dict[str, Any] = {}
    if view == "front" and not ref_imgs and other_front_pngs and out_png.is_file() and not hand:
        distinctness = character_identity.check_non_twin_distinctness(out_png, other_front_pngs, threshold=0.86)
        if not distinctness.get("distinct", True):
            first_bytes = out_png.read_bytes()
            first_sim = float(distinctness.get("max_similarity", 1.0))
            retry_cues, retry_neg = character_identity.build_distinct_character_cues(char_name, desc, other_non_twin, attempt=1)
            retry_prompt = _build_turnaround_prompt(retry_cues)
            if mine["say"]:
                retry_prompt = f"{retry_prompt.rstrip()} {mine['say']}."
            retry_seed = (char_seed + 7919) % 2_000_000_000 if char_seed >= 0 else -1
            with tempfile.TemporaryDirectory(prefix="neon-distinct-") as tmp_dir:
                retry_png = Path(tmp_dir) / out_png.name
                try:
                    retry_model = _render_keyframe_local_or_gemini(
                        retry_prompt, retry_png, aspect_ratio="1:1", ref_images=None, engine=req_engine,
                        view=view, seed=retry_seed, init_strength=None,
                        require_ref=False, bypass_cache=True, extra_negative=retry_neg,
                    )
                    if retry_png.is_file() and retry_png.stat().st_size > 100:
                        retry_check = character_identity.check_non_twin_distinctness(retry_png, other_front_pngs, threshold=0.86)
                        if float(retry_check.get("max_similarity", 1.0)) < first_sim:
                            out_png.write_bytes(retry_png.read_bytes())
                            model_used = retry_model
                            used_prompt, combined_neg = retry_prompt, retry_neg
                            distinctness = {**retry_check, "diversified_retry": True}
                        else:
                            out_png.write_bytes(first_bytes)
                            distinctness["diversified_retry"] = True
                except Exception as e:
                    log.debug("non-twin diversify retry failed: %s", e)
                    out_png.write_bytes(first_bytes)

    # an animal's coat looks the same all round: a view drawn from the front view keeps its colours (Klein gave
    # Rex's black coat a brown sheen side-on)
    if (view != "front" and front_ref is not None and out_png.is_file()
            and turnaround_sheet.is_non_humanoid(char_name, clean_desc or desc, archetype_str)):
        try:
            turnaround_sheet.match_figure_colours(out_png, front_ref)
        except Exception as e:
            log.warning("could not match the colours of %s: %s", out_png.name, e)
    if is_mono_turn:
        _enforce_monochrome_png(out_png)
        _enforce_monochrome_dir(t_dir)            # older colour turnarounds from before the B&W lock
    turnaround_prompts.keep(pd, out_png, [{"prompt": used_prompt if hand else _succinct_image_prompt(used_prompt),
                                           "negative": combined_neg}], model_used)

    return {
        "status": "ok",
        "character": char_name,
        "outfit_id": outfit_id,
        "view": view,
        "image_url": rel_url,
        "model": model_used,
        "refs_used": len(ref_imgs),
        "character_control": {
            "canonical_id": canon_id,
            "canonical_label": canon_label,
            "reference_source": ref_source,
            "reference_reason": ref_reason,
            "twin_allowed_with": twin_allowed_with,
            "distinctness": distinctness,
        },
    }


@route("POST", "/api/v2_character_identity_link")
def _v2_character_identity_link(r: Request):
    """Save or clear a manual same-character identity link for Step 12/18 character control."""
    import character_identity

    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    target_base = str(r.body.get("target_base") or "").strip()
    if not slug or not char_name:
        raise PlanError("project and character are required")
    pd = pdir(slug, "book")
    links = character_identity.save_identity_override(pd, char_name, target_base)
    return {"status": "ok", "character": char_name, "target_base": target_base or "auto", "links": links}


def _load_sets_state(pd: Path) -> tuple[list[str], list[str]]:
    """Load Step 13 (order, deleted) lists from sets_state.json / sets_deleted.json."""
    deleted: list[str] = []
    order: list[str] = []
    for fname in ("sets_deleted.json", "sets_state.json"):
        p = pd / fname
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8")) or {}
            if not isinstance(data, dict):
                continue
            raw_del = data.get("deleted")
            if isinstance(raw_del, list):
                for x in raw_del:
                    k = str(x).strip().lower()
                    if k and k not in deleted:
                        deleted.append(k)
            raw_ord = data.get("order")
            if isinstance(raw_ord, list):
                order = [str(x).strip().lower() for x in raw_ord if str(x).strip()]
        except Exception as e:
            log.debug("%s read failed: %s", fname, e)
    del_set = set(deleted)
    order = [x for x in order if x not in del_set]
    return order, deleted


def _save_sets_state(pd: Path, order: list[str], deleted: list[str]) -> tuple[list[str], list[str]]:
    """Persist Step 13 set order & deleted list cleanly (deduped, contiguous)."""
    pd.mkdir(parents=True, exist_ok=True)
    clean_del: list[str] = []
    for x in deleted:
        k = str(x).strip().lower()
        if k and k not in clean_del:
            clean_del.append(k)
    del_set = set(clean_del)
    clean_ord: list[str] = []
    for x in order:
        k = str(x).strip().lower()
        if k and k not in del_set and k not in clean_ord:
            clean_ord.append(k)
    (pd / "sets_state.json").write_text(
        json.dumps({"order": clean_ord, "deleted": clean_del}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (pd / "sets_deleted.json").write_text(
        json.dumps({"deleted": clean_del}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return clean_ord, clean_del


def _sync_continuity_location_order(pd: Path, slug: str, order: list[str]) -> None:
    """Keep Continuity Book location order aligned with Step 13's set numbering."""
    import continuity_book

    continuity_book.reorder(pd, "locations", order)
    legacy_cb = pd / f"{slug}.json"
    if legacy_cb.is_file() and order:
        try:
            cb = json.loads(legacy_cb.read_text(encoding="utf-8")) or {}
            locs = cb.get("locations")
            if isinstance(locs, list) and len(locs) >= 2:
                rank = {n: i for i, n in enumerate(order)}
                base = len(rank)
                ordered = [
                    e for _i, e in sorted(
                        enumerate(locs),
                        key=lambda pair: (
                            rank.get(
                                str(pair[1] if isinstance(pair[1], str) else (pair[1].get("name") or pair[1].get("location") or "") if isinstance(pair[1], dict) else "").strip().lower(),
                                base + pair[0],
                            ),
                            pair[0],
                        ),
                    )
                ]
                if ordered != locs:
                    cb["locations"] = ordered
                    legacy_cb.write_text(json.dumps(cb, indent=1, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            log.debug("legacy continuity book location reorder failed: %s", e)


@route("POST", "/api/v2_set_delete")
def _v2_set_delete(r: Request):
    """Delete a location/set from Step 13, persist hidden status, remove set images, and renumber remaining sets."""
    import continuity_book

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    key = name.lower()
    step_files.remove_prompt(pd, step_numbers.SETS, name)

    # 1. Remove from continuity book (continuity.json / <slug>.json) if present
    removed_from_cb = continuity_book.remove(pd, "locations", name)
    legacy_cb = pd / f"{slug}.json"
    if legacy_cb.is_file():
        try:
            cb = json.loads(legacy_cb.read_text(encoding="utf-8")) or {}
            locs = cb.get("locations")
            if isinstance(locs, list):
                kept = [
                    x for x in locs
                    if str(x if isinstance(x, str) else (x.get("name") or x.get("location") or "") if isinstance(x, dict) else "").strip().lower() != key
                ]
                if len(kept) != len(locs):
                    cb["locations"] = kept
                    legacy_cb.write_text(json.dumps(cb, indent=1, ensure_ascii=False), encoding="utf-8")
                    removed_from_cb = True
        except Exception as e:
            log.debug("legacy continuity book location delete failed: %s", e)

    # 2. Persist in sets_state.json / sets_deleted.json & remove from order so remaining sets auto-renumber 1..N
    order, deleted = _load_sets_state(pd)
    req_order = r.body.get("order")
    if isinstance(req_order, list) and req_order:
        order = [str(x).strip().lower() for x in req_order if str(x).strip()]
    if key not in deleted:
        deleted.append(key)
    order = [x for x in order if x != key]
    order, deleted = _save_sets_state(pd, order, deleted)
    _sync_continuity_location_order(pd, slug, order)

    # 3. Remove any rendered set asset images matching this location slug
    safe = "".join(c if c.isalnum() else "_" for c in key).strip("_")
    removed_images = 0
    sets_dir = pd / "assets" / "sets"
    if safe and sets_dir.is_dir():
        for p in sets_dir.glob(f"{safe}*.png"):
            if p.is_file():
                p.unlink(missing_ok=True)
                removed_images += 1

    return {
        "status": "ok",
        "name": name,
        "removed_from_continuity": removed_from_cb,
        "removed_images": removed_images,
        "deleted": deleted,
        "order": order,
    }


@route("POST", "/api/v2_set_order")
def _v2_set_order(r: Request):
    """Save Step 13 set order (supports inserting a set at a 1-based set number or reordering) and auto-renumber."""
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    order, deleted = _load_sets_state(pd)

    req_order = r.body.get("order")
    if isinstance(req_order, list):
        order = [str(x).strip().lower() for x in req_order if str(x).strip()]

    insert_name = str(r.body.get("insert_name") or "").strip()
    raw_pos = r.body.get("position")
    if insert_name:
        ikey = insert_name.lower()
        deleted = [x for x in deleted if x != ikey]
        order = [x for x in order if x != ikey]
        if isinstance(raw_pos, (int, float)) or (isinstance(raw_pos, str) and raw_pos.strip().isdigit()):
            idx = max(0, min(len(order), int(raw_pos) - 1))
        else:
            idx = len(order)
        order.insert(idx, ikey)

    order, deleted = _save_sets_state(pd, order, deleted)
    _sync_continuity_location_order(pd, slug, order)
    return {"status": "ok", "order": order, "deleted": deleted}


@route("POST", "/api/v2_set_save")
def _v2_set_save(r: Request):
    """Save Step 13 location/set details to disk and sync real-time to Step 09 Continuity Book, Step 14, and Step 18."""
    import continuity_sync

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    description = str(r.body.get("description") or "").strip()
    lighting = str(r.body.get("lighting") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    custom_path = pd / "sets_custom.json"
    cur: dict[str, Any] = {}
    if custom_path.is_file():
        try:
            raw = json.loads(custom_path.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                cur = raw
        except Exception as e:
            log.debug("sets_custom.json read failed: %s", e)
    k = name.lower()
    raw_prev_entry = cur.get(k)
    prev_entry: dict[str, Any] = raw_prev_entry if isinstance(raw_prev_entry, dict) else {}
    old_desc = str(prev_entry.get("description") or "")
    reserve_2d_gaps = bool(r.body.get("reserve_2d_gaps", prev_entry.get("reserve_2d_gaps", False)))
    gap_notes = str(r.body.get("gap_notes") if "gap_notes" in r.body else prev_entry.get("gap_notes", "")).strip()
    cur[k] = {
        "name": name,
        "description": description,
        "lighting": lighting,
        "reserve_2d_gaps": reserve_2d_gaps,
        "gap_notes": gap_notes,
    }
    custom_path.write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
    step_files.save_prompt(pd, step_numbers.SETS, name, step_files.set_prompt_text(description, lighting))   # steps/13_static_sets/prompts/<set>.txt

    sync_report = continuity_sync.sync_location_change(
        pd,
        slug,
        name=name,
        old_desc=old_desc,
        new_desc=description,
        lighting=lighting,
        source_step="locations",
    )
    return {
        "status": "ok",
        "name": name,
        "description": description,
        "lighting": lighting,
        "reserve_2d_gaps": reserve_2d_gaps,
        "gap_notes": gap_notes,
        "sync_report": sync_report,
    }


def _safe_set_slug(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(name or "").lower()).strip("_") or "set"


def _safe_view_id(raw_id: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(raw_id or "").lower()).strip("_") or "main"


def _one_list_change_at_a_time(fn: Callable[..., Any]) -> Callable[..., Any]:
    """A route that reads sets_views.json, changes it and saves it, with no other change in between."""
    @functools.wraps(fn)
    def run(*a: Any, **k: Any) -> Any:
        with SETS_VIEWS_LOCK:
            return fn(*a, **k)
    return run


def _load_sets_views_doc(pd: Path) -> dict[str, Any]:
    vp = pd / "sets_views.json"
    if vp.is_file():
        try:
            doc = json.loads(vp.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and isinstance(doc.get("sets"), dict):
                return doc
        except Exception as e:
            log.debug("sets_views.json read failed: %s", e)
    return {"sets": {}}


def _save_sets_views_doc(pd: Path, doc: dict[str, Any]) -> None:
    pd.mkdir(parents=True, exist_ok=True)
    write_whole(pd / "sets_views.json", json.dumps(doc, indent=2, ensure_ascii=False))


def list_lost_set_pictures(pd: Path) -> list[str]:
    """Pictures of set views that are on disc while the list says the view has none: conversions running at the same time
    each saved the list as it was when they began, and dropped each other's (2026-12-26). They are listed again.
    A picture the user deleted has no file, so it never comes back."""
    found: list[str] = []
    with SETS_VIEWS_LOCK:
        doc = _load_sets_views_doc(pd)
        for key, rec in doc["sets"].items():
            for v in (rec.get("views") or []) if isinstance(rec, dict) else []:
                if not isinstance(v, dict) or v.get("converted_image") or v.get("id") in (None, "", "main"):
                    continue
                rel = f"assets/sets/{_safe_set_slug(str(rec.get('name') or key))}__view_{v['id']}.png"
                if (pd / rel).is_file() and (pd / rel).stat().st_size > 100:
                    v["converted_image"] = rel
                    found.append(rel)
        if found:
            _save_sets_views_doc(pd, doc)
            log.info("set pictures on disc listed again: %s", ", ".join(found))
    return found


def _ensure_set_view_entry(doc: dict[str, Any], set_name: str, view_id: str = "main", view_label: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
    """Ensure `<set_name>` and `<view_id>` exist inside `sets_views.json`."""
    sets_map: dict[str, Any] = doc.setdefault("sets", {})
    key = set_name.strip().lower()
    srec = sets_map.get(key)
    if not isinstance(srec, dict):
        srec = {"name": set_name.strip(), "baseline_view_id": "", "baseline_snapshot": "", "views": []}
        sets_map[key] = srec
    views_list: list[dict[str, Any]] = srec.setdefault("views", [])
    # Always ensure primary "main" view exists first
    if not any(isinstance(v, dict) and v.get("id") == "main" for v in views_list):
        views_list.insert(0, {"id": "main", "label": "Establishing View", "notes": "", "ref_image": "", "converted_image": ""})
    vid = _safe_view_id(view_id)
    found: dict[str, Any] | None = None
    for v in views_list:
        if isinstance(v, dict) and v.get("id") == vid:
            found = v
            break
    if found is None:
        found = {
            "id": vid,
            "label": view_label.strip() or ("Establishing View" if vid == "main" else vid.replace("_", " ").title()),
            "notes": "",
            "ref_image": "",
            "converted_image": "",
        }
        views_list.append(found)
    elif view_label.strip():
        found["label"] = view_label.strip()
    return srec, found


_ENV_STYLE_DROP_RE = re.compile(
    r"\b("
    r"eyes?|eyebrows?|eyelashes?|pupils?|faces?|facial|mouths?|noses?|ears?|smiles?|"
    # "hand-sculpted / hand-painted / hand-made" is a craft, not a hand: dropping it took the only clay words out of
    # a claymation set plate, which came out photoreal
    r"hair|hairpieces?|hands?(?![- ](?:sculpted|made|painted|crafted|drawn|built|carved|cut|knitted|stitched|inked|"
    r"tinted|lettered|stop|animated|molded|moulded|formed|shaped))|fingers?(?!-?print)|legs?|arms?|limbs?|anatomy|skin|"
    r"characters?|minifigures?|actors?|humans?|people|persons?|figures?|figurines?|"
    r"puppets?|dolls?|creatures?|sprites?|costumes?|wardrobes?|clothing|outfits?"
    r")\b",
    re.IGNORECASE,
)


def _sanitize_style_for_environment(style_pos: str) -> str:
    """Strip character/anatomy clauses (e.g. 'large expressive eyes', 'minifigure face') so empty set plates never hallucinate eyes or characters."""
    raw = str(style_pos or "").strip()
    if not raw:
        return ""
    kept = [part.strip() for part in raw.split(",") if part.strip() and not _ENV_STYLE_DROP_RE.search(part)]
    if kept:
        return ", ".join(kept)
    return "stylized animated feature film environment art, cohesive materials, warm global illumination"


def _resolve_set_film_style(pd: Path) -> tuple[str, str, str, bool]:
    """Return `(look_id, style_pos, style_neg, is_photorealistic)` honoring Step 02 global_params.json positives/negatives."""
    import character_types_registry as ctr

    look = "pixar_3d"
    gp_pos = ""
    gp_neg = ""
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp = json.loads(gp_path.read_text(encoding="utf-8")) or {}
            raw_hm = gp.get("hybrid_mode")
            hm: dict[str, Any] = raw_hm if isinstance(raw_hm, dict) else {}
            if hm.get("enabled"):
                look = str(hm.get("world_style") or "live_action")
            else:
                gp_pos = str(gp.get("positives") or "").strip()
                gp_neg = str(gp.get("negatives") or "").strip()
                explicit_look = str(gp.get("look") or "").strip()
                if explicit_look:
                    look = explicit_look
                else:
                    pl = gp_pos.lower()
                    nl = gp_neg.lower()
                    if "live action" in pl and "photorealistic" not in nl:
                        look = "live_action"
                    elif "claymation" in pl or "plasticine" in pl:
                        look = "claymation"
                    elif "anime" in pl or "cel shading" in pl:
                        look = "anime"
                    elif "watercolour" in pl or "watercolor" in pl:
                        look = "watercolour"
                    elif "comic" in pl or "halftone" in pl:
                        look = "comic_ink"
                    elif "felt" in pl or "wool" in pl:
                        look = "felt"
                    elif "noir" in pl or "black-and-white" in pl:
                        look = "noir"
                    elif "ukiyo" in pl or "woodblock" in pl:
                        look = "ukiyo_e"
                    elif "2d cartoon" in pl or "mid-century" in pl:
                        look = "midcentury_2d"
                    else:
                        look = "pixar_3d"
        except Exception as e:
            log.debug("global_params.json read failed in _resolve_set_film_style: %s", e)
    st = ctr.get_style(look)
    raw_pos = gp_pos or str((st or {}).get("positives") or "cinematic wide establishing shot, 35mm lens, warm practical lighting")

    style_pos = _dedupe_csv(_sanitize_style_for_environment(raw_pos))
    style_neg = _dedupe_csv(gp_neg or str((st or {}).get("negatives") or ""))
    is_photo = look == "live_action" and "photorealistic" not in style_neg.lower()
    return look, style_pos, style_neg, is_photo


_MONO_LOOK_RE = re.compile(r"\b(?:noir[\s_-]*bw|film[\s_-]*noir[\s_-]*bw|film[\s_-]*noir|noir|black[\s_-]*and[\s_-]*white|b&w|b_w|monochrome|grayscale|silver[\s_-]*halide)\b", re.I)
_MONO_NEG_GUARD = "color, full color, colorful, vibrant colors, red, blue, green, yellow, orange, sepia, warm tint, colored skin, colored lighting, chromatic"


def _is_monochrome_project(look: str = "", style_pos: str = "", pd: Path | None = None) -> bool:
    """True when the project's active look, production.json, or Step 02 global_params specifies strict B&W / Film Noir monochrome."""
    blob = f"{look} {style_pos}"
    if pd is not None:
        gp_path = pd / "global_params.json"
        if gp_path.is_file():
            try:
                gp = json.loads(gp_path.read_text(encoding="utf-8")) or {}
                blob += f" {gp.get('look', '')} {gp.get('style', '')} {gp.get('positives', '')}"
            except (OSError, ValueError):
                pass
        for _cand in (pd / "production.json",):
            if _cand.is_file():
                try:
                    _pc = json.loads(_cand.read_text(encoding="utf-8")) or {}
                    blob += f" {_pc.get('look', '')} {_pc.get('style', '')}"
                except (OSError, ValueError):
                    pass
        try:
            import production as _prod_mono
            prod_cfg = _prod_mono.load(pd) or {}
            blob += f" {prod_cfg.get('look', '')} {prod_cfg.get('style', '')} {prod_cfg.get('master', '')}"
            blob += " " + " ".join(str(st.get("id", "")) for st in (prod_cfg.get("styles") or []) if isinstance(st, dict))
        except Exception:
            pass
        # The owner's world rules (Step 09 project_rules.json): "No color" / "black-and-white only" locks B&W too.
        rules_path = pd / "project_rules.json"
        if rules_path.is_file():
            try:
                rules_body = str((json.loads(rules_path.read_text(encoding="utf-8")) or {}).get("body") or "")
                if _NO_COLOR_RULE_RE.search(rules_body):
                    return True
            except (OSError, ValueError, AttributeError):
                pass
    low = blob.lower()
    if "color noir" in low or "neo-noir color" in low or "neo noir color" in low or "full color" in low:
        return False
    return bool(_MONO_LOOK_RE.search(blob))


_NO_COLOR_RULE_RE = re.compile(r"\b(?:no\s+colou?rs?|zero\s+colou?r|black[\s-]*and[\s-]*white\s+only|strictly\s+(?:black[\s-]*and[\s-]*white|monochrome|grayscale|greyscale))\b", re.I)


def _enforce_monochrome_dir(folder: Path, min_spread: int = 12) -> int:
    """Grey every PNG in `folder` that still carries colour (made before the B&W lock, or by another route).
    Returns how many files were converted."""
    fixed = 0
    if not folder.is_dir():
        return 0
    try:
        from PIL import Image
    except ImportError:
        return 0
    for png in sorted(folder.glob("*.png")):
        try:
            with Image.open(png) as im:
                small = im.convert("RGB").resize((48, 48))
                spread = max((max(px) - min(px)) for px in small.getdata())
        except Exception:
            continue
        if spread > min_spread and _enforce_monochrome_png(png):
            fixed += 1
    return fixed


def _enforce_monochrome_png(png_path: Path) -> bool:
    """Convert a rendered PNG to true 3-channel grayscale (R == G == B) so B&W Film Noir renders have zero color leaks."""
    if not (png_path.is_file() and png_path.stat().st_size > 100):
        return False
    try:
        from PIL import Image, ImageOps
        with Image.open(png_path) as im:
            gray = ImageOps.grayscale(im).convert("RGB")
            gray.save(png_path, format="PNG")
        return True
    except Exception as e:
        log.debug("monochrome PNG conversion skipped for %s: %s", png_path.name, e)
        return False


def _enforce_monochrome_mp4(mp4_path: Path) -> bool:
    """Desaturate a rendered MP4 to strict monochrome (hue=s=0) so B&W Film Noir videos have zero color leaks."""
    if not (mp4_path.is_file() and mp4_path.stat().st_size > 1024):
        return False
    tmp_bw = mp4_path.with_name(f".tmp_bw_{mp4_path.stem}_{os.getpid()}.mp4")
    try:
        import post_tools as _pt_bw
        from studio_app import clip_file
        ffmpeg = _pt_bw._ffmpeg_bin()
        cmd = [
            ffmpeg, "-v", "error", "-y", "-i", str(mp4_path),
            "-vf", "hue=s=0",
            *clip_file.KEEP, "-c:a", "copy",
            str(tmp_bw),
        ]
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        if proc.returncode == 0 and tmp_bw.is_file() and tmp_bw.stat().st_size > 1024:
            tmp_bw.replace(mp4_path)
            return True
    except Exception as e:
        log.debug("monochrome MP4 conversion skipped for %s: %s", mp4_path.name, e)
    finally:
        tmp_bw.unlink(missing_ok=True)
    return False


def _dedupe_csv(s: str) -> str:
    """Deduplicate comma-separated prompt/negative clauses while preserving order."""
    seen: set[str] = set()
    out: list[str] = []
    for part in str(s or "").split(","):
        p = part.strip()
        k = p.lower()
        if p and k not in seen:
            seen.add(k)
            out.append(p)
    return ", ".join(out)


def _plain_place_words(heading: str) -> str:
    """The set as plain words for a video prompt ("EXT. JUNIPER STATION PLATFORM - NIGHT" -> "exterior juniper station
    platform, night"): a heading in capitals is drawn as a sign ("GSRV" over the station)."""
    from .keyframe_context import _plain_place
    return _plain_place(heading)


_PEOPLE_WORDS_RE = re.compile(
    r"(?i)(?:,?\s*(?:and|with)\s+)?(?:,\s*)?\b(?:(?:a\s+few|a\s+couple\s+of|some|several|many|a\s+few\s+late|lots\s+of)\s+)?"
    r"(?:(?:bustling|busy|cheering|milling|noisy|late|lone)\s+)?"
    r"(?:crowds?|people|onlookers|spectators|shoppers|visitors|passers-?by|customers|patrons|townsfolk|villagers)\b"
    r"(?:\s+(?:at|in|on|by|near|along)\s+the\s+[\w-]+)?")


def _without_people(text: str) -> str:
    """A set plate is the empty set: people words are taken out of its description, because the 4-step picture model
    draws every noun it is given and ignores the negative prompt ("…striped tents, a Ferris wheel and crowds")."""
    t = _PEOPLE_WORDS_RE.sub("", str(text or ""))
    t = re.sub(r"(?i)\b(?:a|an)\s+(?:bustling|busy)\s+", "a ", t)
    return re.sub(r"\s+([,.])", r"\1", re.sub(r"\s{2,}", " ", t)).strip()


def _shot_entry(pd: Path, shot_id: str) -> dict[str, Any]:
    """The shot of shots/shotlist.json with this id ("S001-04"), or {}."""
    try:
        data = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}
    for sc in data.get("scenes") or []:
        for idx, sh in enumerate(sc.get("shots") or [], 1):
            if f"{sc.get('id')}-{int(sh.get('n') or idx):02d}" == shot_id:
                return sh
    return {}


def _is_part_shot(sh: dict[str, Any]) -> bool:
    """An insert or extreme close-up, or a shot that frames only part of someone ("hand only"): whole characters are
    not expected in it."""
    from studio_app import keyframe_context
    return str(sh.get("type") or "").upper() in keyframe_context._PART_SHOTS or bool(sh.get("framing"))


def _cast_checked_picture(pd: Path, png: Path, names: list[str], *, part_shot: bool, again, tries: int = 2,
                          again_patched=None, edit_fix=None) -> dict[str, Any]:
    """The cast check of a picture just rendered (studio_app.cast_check): when it finds a fault, the picture is made
    anew up to `tries` times and the one with the fewest faults is kept. The first retry is `again()` (a fresh seed);
    later ones are `again_patched(faults)` when given: the prompt with a line per fault (prompt_rules.patch): on film 2 a
    new seed fixed one of three faulty shots (two Bixes) and left the others. Each fault and what fixed it goes to
    prompt_library/_lessons.jsonl. STUDIO_CAST_CHECK=0 turns it off.
    `edit_fix(faults)`: the edit model fixes the picture itself (an extra figure out, a missing one in from the
    cast's line-up); given, it is the first retry, before any drawing anew."""
    if os.environ.get("STUDIO_CAST_CHECK", "1").strip().lower() in ("0", "false", "no", "off"):
        return {"ran": False, "off": True, "passed": True, "problems": [], "rerenders": 0}
    from studio_app import cast_check
    qa = cast_check.check_picture(pd, png, names, part_shot=part_shot)
    first_faults = list(qa.get("problems") or [])
    best = (len(qa["problems"]), png.read_bytes() if png.is_file() else b"", qa, "first")
    seen: list[str] = list(first_faults)
    done = 0
    while qa.get("ran") and not qa.get("passed") and done < tries:
        done += 1
        k = done - (1 if edit_fix is not None else 0)          # the draws after the edit
        how = ("edit" if (edit_fix is not None and done == 1) else
               "prompt patch" if (k >= 2 and again_patched is not None) else "new seed")
        try:
            if how == "edit":
                edit_fix(list(qa.get("problems") or []))
            elif how == "prompt patch":
                again_patched(list(dict.fromkeys(seen)))
            else:
                again()
        except Exception as e:  # noqa: BLE001 - a failed re-render keeps the first picture
            log.debug("cast check re-render failed: %s", e)
            break
        qa = cast_check.check_picture(pd, png, names, part_shot=part_shot)
        seen += list(qa.get("problems") or [])
        if len(qa["problems"]) < best[0]:
            best = (len(qa["problems"]), png.read_bytes(), qa, how)
    if best[1] and png.is_file() and png.read_bytes() != best[1]:
        png.write_bytes(best[1])
    if done:
        _log_lesson(pd, png, first_faults, best[3] if not best[2].get("problems") else "",
                    list(best[2].get("problems") or []), done)
    qa = dict(best[2])
    qa["rerenders"] = done
    qa["fixed_by"] = best[3] if best[3] != "first" else ""
    return qa


def _log_lesson(pd: Path, png: Path, faults: list[str], fixed_by: str, left: list[str], tries: int) -> None:
    """A fault/fix pair for prompt_library/_lessons.jsonl: fixes that keep working become prompt rules."""
    try:
        dst = Path(__file__).resolve().parents[2] / "prompt_library" / "_lessons.jsonl"
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "project": pd.name, "picture": png.name,
                                "faults": faults, "fixed_by": fixed_by, "left": left, "tries": tries},
                               ensure_ascii=False) + "\n")
    except OSError as e:
        log.debug("lesson not logged: %s", e)


def _patched_prompt(pd: Path, prompt: str, faults: list[str]) -> str:
    """The prompt with one line per fault the cast check found (prompt_rules.patch), from the project's cast."""
    import prompt_rules
    try:
        import continuity_book
        cast = [c for c in (continuity_book.load(pd) or {}).get("characters") or [] if isinstance(c, dict)]
    except Exception:  # noqa: BLE001 - no book: patch lines without sizes
        cast = []
    return prompt_rules.patch(prompt, faults, prompt_rules.facts_from_book(cast))


def _set_record_text(pd: Path, name: str, desc: str) -> str:
    """The set's record text (cast_records: place, layout, fixtures, surfaces, palette) in place of the stored
    description, which is the scene's opening paragraph with its people in it (seven people on the robot short's
    rooftop). A description the person typed for this render is kept."""
    try:
        import cast_records
        import continuity_book
        locs = (continuity_book.load(pd) or {}).get("locations") or []
        ent = cast_records.find([x for x in locs if isinstance(x, dict)], name)
    except Exception:  # noqa: BLE001 - no book: the description as given
        return desc
    if not ent or ent.get("manual") or not isinstance(ent.get("record"), dict):
        return desc
    stored = {str(ent.get("description") or "").strip(), str(ent.get("token") or "").strip(), ""}
    return str(ent.get("token") or desc) if desc.strip() in stored else desc


def _render_set_view_plate(
    slug: str,
    pd: Path,
    name: str,
    *,
    view_id: str = "main",
    view_label: str = "",
    view_notes: str = "",
    desc: str = "",
    lighting: str = "",
    reserve_2d_gaps: bool = False,
    gap_notes: str = "",
    req_engine: str = "auto",
    use_ref: bool = True,
    use_baseline: bool = True,
    style_strength: float | None = None,
    fresh_seed: bool = False,
) -> dict[str, Any]:
    """Core Step 13 set/view renderer supporting imported photo style-conversion AND baselined view anchoring."""
    desc = _set_record_text(pd, name, desc)
    safe = _safe_set_slug(name)
    vid = _safe_view_id(view_id)
    doc = _load_sets_views_doc(pd)
    srec, vrec = _ensure_set_view_entry(doc, name, vid, view_label=view_label)
    if view_notes:
        vrec["notes"] = view_notes

    out_rel = f"assets/sets/{safe}.png" if vid == "main" else f"assets/sets/{safe}__view_{vid}.png"
    out_png = pd / out_rel
    out_png.parent.mkdir(parents=True, exist_ok=True)

    _look, style_pos, style_neg, is_photo = _resolve_set_film_style(pd)
    is_mono_set = _is_monochrome_project(_look, style_pos, pd)
    if is_mono_set:
        style_pos = _dedupe_csv(f"{style_pos}, strict black and white monochrome film noir, grayscale silver-halide photography")
        style_neg = _dedupe_csv(", ".join(x for x in (style_neg, _MONO_NEG_GUARD) if x))

    # Enforce Step 09 Era & Time-of-Day World Rules on Step 13 static set plates
    world_rules: dict[str, str] = {}
    try:
        import continuity_book as _cb_mod
        world_rules = _cb_mod.infer_era_and_time_world_rules(pd, scene_heading=name, shot_prompt=f"{desc} {lighting}")
    except Exception:
        world_rules = {}
    import world_rules as user_rules                       # the user's own rules, those that apply to this place
    mine = user_rules.quietly(pd, user_rules.SETS, place=name)
    if mine["avoid"]:
        style_neg = _dedupe_csv(", ".join(x for x in (style_neg, mine["avoid"]) if x))
    if not lighting and world_rules.get("tod_positive"):
        lighting = world_rules["tod_positive"]
    if world_rules.get("negative_rules"):
        style_neg = _dedupe_csv(", ".join(x for x in (style_neg, world_rules["negative_rules"]) if x))
    style_neg = _dedupe_csv(", ".join(x for x in (style_neg, "garbled text, misspelled neon sign, gibberish letters, horizontal glitch streaks") if x))

    # Check for imported reference photo on THIS view
    ref_rel = str(vrec.get("ref_image") or "").strip()
    ref_img: Path | None = None
    if use_ref and ref_rel:
        cand_r = pd / ref_rel
        if cand_r.is_file() and cand_r.stat().st_size > 100:
            ref_img = cand_r

    # Check for pinned Baseline image on THIS location
    base_rel = str(srec.get("baseline_snapshot") or "").strip()
    base_vid = str(srec.get("baseline_view_id") or "").strip()
    baseline_img: Path | None = None
    if use_baseline and base_rel:
        cand_b = pd / base_rel
        if cand_b.is_file() and cand_b.stat().st_size > 100:
            baseline_img = cand_b

    # Assemble visual references + img2img anchor + style-conversion / baseline-lock prompt
    ref_imgs: list[Path] = []
    init_img: Path | None = None
    init_strength: float | None = None
    directives: list[str] = []

    if ref_img is not None:
        ref_imgs.append(ref_img)
        init_img = ref_img
        if is_photo:
            init_strength = float(style_strength) if style_strength is not None else 0.52
            directives.append(
                f"Faithful rendering of the exact image in Image {len(ref_imgs)}, preserving the exact subject, shapes, colors, background, and camera framing of Image {len(ref_imgs)} unchanged."
            )
        else:
            # Real-world photo -> stylized film (e.g. 3D Pixar / 2D / claymation) conversion!
            # CRITICAL: Keep the prompt 100% subject-agnostic (NO room/cabinet/window/furniture nouns and NO
            # negative-list nouns in the positive prompt, because 4-step FLUX.2 at cfg=1.0 will draw mentioned nouns!).
            init_strength = float(style_strength) if style_strength is not None else 0.72
            directives.append(
                f"{style_pos}. Stylized animated movie rendering of the exact image in Image {len(ref_imgs)}. "
                f"Re-render only the exact subject, shapes, surfaces, colors, background, and composition already visible in Image {len(ref_imgs)} "
                f"entirely in {style_pos}, with smooth stylized surfaces, soft rounded bevelled edges, and clean animated film shading. "
                f"Keep the exact background, framing, and empty areas of Image {len(ref_imgs)} completely unchanged."
            )
            style_neg = ", ".join(x for x in (style_neg, "raw photograph, unstyled real photo, camera snapshot, added objects, extra furniture, extra props, room interior added") if x)

    if baseline_img is not None and (ref_img is None or baseline_img.resolve() != ref_img.resolve()):
        ref_imgs.append(baseline_img)
        if init_img is None:
            # Re-running the baselined view itself uses tight img2img lock; another view of the same location uses baseline as style/room reference
            if base_vid == vid:
                init_img = baseline_img
                init_strength = float(style_strength) if style_strength is not None else 0.48
                directives.append(
                    f"LOCKED BASELINE REFINEMENT (Image {len(ref_imgs)}): Refine this set view while keeping the EXACT architecture, color palette, materials, lighting mood, and visual style of the baselined image (Image {len(ref_imgs)})."
                )
            else:
                directives.append(
                    f"SAME-LOCATION BASELINE CONTINUITY (Image {len(ref_imgs)} is the baselined view '{base_vid}' of {name}): "
                    f"Match the EXACT same wall colors, flooring, furniture design, materials, lighting temperature, and film art style as Image {len(ref_imgs)}, shown from the new view '{vrec.get('label') or vid}'."
                )
        else:
            directives.append(
                f"BASELINE STYLE & PALETTE LOCK (Image {len(ref_imgs)} is the baselined view of {name}): "
                f"Convert Image 1's architecture into the EXACT color palette, wall/floor materials, lighting, and film art style established in Image {len(ref_imgs)}."
            )

    view_lbl = str(vrec.get("label") or "").strip()
    view_desc = str(vrec.get("notes") or "").strip()
    from .keyframe_context import _plain_place
    # plain words: a set name in capitals is painted as a sign ("HILLSIDE APIARY" lettered across the plate)
    view_heading = f"{_plain_place(name)} — {view_lbl}" if (view_lbl and vid != "main") else _plain_place(name)
    if ref_img is not None:
        # When converting an imported photo, convert the image AS-IS into the target art style
        # WITHOUT following the old pre-import text prompt or mentioning unrelated nouns.
        bits: list[str] = list(directives)
    else:
        ref_facts = ""
        try:
            from .reference_lookup import lookup_visual_facts
            if len(desc) < 180:
                ref_facts = lookup_visual_facts(name, kind="habitat")
        except Exception:
            ref_facts = ""
        # the look first: a CFG-1 model weighs the start of a prompt most, and a style line at the end lost to
        # "brushed-steel walls" (a photoreal vault in a claymation film)
        bits = list(directives) + [
            style_pos,
            view_heading,
            view_desc,
            _without_people(desc),
            "A deserted, unoccupied set, as before anyone arrives",
            f"Period accuracy: {world_rules['era_positive']}" if world_rules.get("era_positive") else "",
            mine["say"],
            f"Real-world reference: {ref_facts}" if ref_facts else "",
            f"Lighting: {lighting}" if lighting else "",
        ]
    if reserve_2d_gaps:
        # names nobody: "open foreground space for characters" drew seven people (two with rifles) onto the robot
        # short's rooftop plate, and every keyframe used it as the background (CFG 1 draws each noun it reads)
        gap_notes = re.sub(r"(?i)\b(?:characters?|people|persons?|figures?|actors?|cast)\b", "", str(gap_notes or "")).strip(" ,;")
        gap_clause = (
            f"Keep clear empty open space ({gap_notes})."
            if gap_notes
            else "Keep clear empty open foreground space."
        )
        bits.append(gap_clause)
        style_neg = ", ".join(x for x in (style_neg, "people, characters, person, crowd") if x)
    else:
        style_neg = ", ".join(x for x in (style_neg, "people, characters, person, crowd") if x)

    prompt = ". ".join(b.rstrip(". ") for b in bits if b)
    model_used = _render_keyframe_local_or_gemini(
        prompt,
        out_png,
        aspect_ratio="16:9",
        ref_images=ref_imgs if ref_imgs else None,
        engine=req_engine,
        seed=-1,
        init_strength=init_strength,
        init_image=init_img,
        prefer_edit=bool(ref_imgs),
        bypass_cache=True,
        fresh_seed=fresh_seed,
        extra_negative=style_neg,
    )
    # a set plate is the empty set: the cast check finds people in it (sixteen on the robot short's rooftop) and the
    # plate is made again with a new seed, keeping the one with the fewest
    cast_qa = _cast_checked_picture(
        pd, out_png, [], part_shot=False,
        again=lambda: _render_keyframe_local_or_gemini(
            prompt, out_png, aspect_ratio="16:9", ref_images=ref_imgs if ref_imgs else None, engine=req_engine,
            seed=-1, init_strength=init_strength, init_image=init_img, prefer_edit=bool(ref_imgs), bypass_cache=True,
            fresh_seed=True, extra_negative=style_neg),
        tries=1)
    vrec["cast_check"] = {k: cast_qa.get(k) for k in ("ran", "passed", "problems", "rerenders")}

    if is_mono_set:
        _enforce_monochrome_png(out_png)

    vrec["converted_image"] = out_rel
    with SETS_VIEWS_LOCK:                                 # drawing took a while: other views were saved meanwhile
        doc = _load_sets_views_doc(pd)
        _srec, now = _ensure_set_view_entry(doc, name, vid, view_label=view_label)
        now.update({"converted_image": out_rel, "cast_check": vrec["cast_check"], **({"notes": view_notes} if view_notes else {})})
        _save_sets_views_doc(pd, doc)

    return {
        "status": "ok",
        "name": name,
        "view_id": vid,
        "view_label": vrec.get("label") or view_lbl,
        "image_url": f"/file/{slug}/{out_rel}",
        "converted_url": f"/file/{slug}/{out_rel}",
        "ref_url": f"/file/{slug}/{ref_rel}" if ref_img else "",
        "used_ref_photo": bool(ref_img),
        "used_baseline": bool(baseline_img),
        "baseline_view_id": base_vid if baseline_img else "",
        "rel_path": f"projects/books/{slug}/{out_rel}",
        "model": model_used,
        "reserve_2d_gaps": reserve_2d_gaps,
    }


@route("POST", "/api/v2_set_render")
def _v2_set_render(r: Request):
    """Generate or style-convert a Step 13 establishing set plate / view (honoring imported ref photos & pinned baselines)."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    from studio_app import set_views
    angle = str(r.body.get("view_id") or "").strip()
    if angle in set_views.ANGLES and not set_views._view(pd, name, angle).get("ref_image"):     # a camera angle is made
        made = set_views.make(pd, name, angle)                                                  # from the set's picture
        url = f"/file/{slug}/{made['rel']}"
        return {"status": "ok", "name": name, "view_id": angle, "view_label": made["label"], "image_url": url,
                "converted_url": url, "model": made["model"]}
    raw_ss = r.body.get("style_strength")
    style_strength: float | None = None
    if raw_ss is not None and str(raw_ss).strip() != "":
        try:
            style_strength = max(0.25, min(0.95, float(raw_ss)))
        except (TypeError, ValueError):
            style_strength = None
    return _render_set_view_plate(
        slug,
        pd,
        name,
        view_id=str(r.body.get("view_id") or "main").strip(),
        view_label=str(r.body.get("view_label") or "").strip(),
        view_notes=str(r.body.get("view_notes") or "").strip(),
        desc=str(r.body.get("description") or "").strip(),
        lighting=str(r.body.get("lighting") or "").strip(),
        reserve_2d_gaps=bool(r.body.get("reserve_2d_gaps", False)),
        gap_notes=str(r.body.get("gap_notes") or "").strip(),
        req_engine=str(r.body.get("engine") or "auto").strip().lower(),
        use_ref=bool(r.body.get("use_ref", True)),
        use_baseline=bool(r.body.get("use_baseline", True)),
        style_strength=style_strength,
        fresh_seed=bool(r.body.get("fresh_seed", False)),
    )


@route("POST", "/api/v2_set_view_save")
@_one_list_change_at_a_time
def _v2_set_view_save(r: Request):
    """Add, update, or delete a named view on a Step 13 location (for multi-view sets like living room / kitchen)."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = pdir(slug, "book")
    doc = _load_sets_views_doc(pd)
    raw_vid = str(r.body.get("view_id") or "").strip()
    label = str(r.body.get("label") or "").strip()
    notes = str(r.body.get("notes") or "").strip()
    delete_flag = bool(r.body.get("delete", False))

    vid = _safe_view_id(raw_vid or label or "view")
    srec, vrec = _ensure_set_view_entry(doc, name, vid, view_label=label)

    if delete_flag:
        if vid == "main":
            raise PlanError("The primary Establishing View cannot be deleted.")
        srec["views"] = [v for v in (srec.get("views") or []) if v.get("id") != vid]
        if srec.get("baseline_view_id") == vid:
            srec["baseline_view_id"] = ""
            srec["baseline_snapshot"] = ""
        for rel_k in ("ref_image", "converted_image"):
            rel = str(vrec.get(rel_k) or "").strip()
            if rel:
                (pd / rel).unlink(missing_ok=True)
        _save_sets_views_doc(pd, doc)
        return {"status": "ok", "deleted": vid, "name": name}

    if label:
        vrec["label"] = label
    if "notes" in r.body:
        vrec["notes"] = notes
    _save_sets_views_doc(pd, doc)
    return {"status": "ok", "name": name, "view": vrec}


@route("POST", "/api/v2_set_ref_upload")
def _v2_set_ref_upload(r: Request):
    """Import a reference photo and associate it with a Step 13 location + view; optionally convert it into the film's style right away."""

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    b64 = str(r.body.get("image_base64") or "").strip()
    if not slug or not name or not b64:
        raise PlanError("project, set name, and image_base64 are required")
    from studio_app import upload_validation

    raw, detected_ext = upload_validation.decode_verified_base64(b64, kind="image", min_bytes=64)
    ext = detected_ext if detected_ext in (".png", ".jpg", ".webp") else ".png"

    pd = pdir(slug, "book")
    safe = _safe_set_slug(name)
    raw_vid = str(r.body.get("view_id") or "").strip()
    view_label = str(r.body.get("view_label") or "").strip()
    vid = _safe_view_id(raw_vid or view_label or "main")

    refs_dir = pd / "assets" / "sets" / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    # Remove any old extension variants for this view's ref photo
    for old_ext in (".png", ".jpg", ".jpeg", ".webp"):
        old_p = refs_dir / f"{safe}_{vid}_ref{old_ext}"
        if old_p.is_file():
            old_p.unlink(missing_ok=True)
    ref_rel = f"assets/sets/refs/{safe}_{vid}_ref{ext}"
    (pd / ref_rel).write_bytes(raw)
    from studio_app import reference_clean        # caption bars and credits cut off, published art reported (#7)
    ref_check = reference_clean.clean(pd / ref_rel, str(r.body.get("file_name") or ""))

    with SETS_VIEWS_LOCK:
        doc = _load_sets_views_doc(pd)
        _srec, vrec = _ensure_set_view_entry(doc, name, vid, view_label=view_label)
        vrec["ref_image"] = ref_rel
        if r.body.get("view_notes"):
            vrec["notes"] = str(r.body.get("view_notes") or "").strip()
        _save_sets_views_doc(pd, doc)

    out: dict[str, Any] = {
        "status": "ok",
        "name": name,
        "view_id": vid,
        "view_label": vrec.get("label") or view_label,
        "ref_url": f"/file/{slug}/{ref_rel}",
        "ref_rel": ref_rel,
        "reference_check": ref_check,
    }

    if bool(r.body.get("convert_now", False)):
        raw_ss = r.body.get("style_strength")
        style_strength: float | None = None
        if raw_ss is not None and str(raw_ss).strip() != "":
            try:
                style_strength = max(0.25, min(0.95, float(raw_ss)))
            except (TypeError, ValueError):
                style_strength = None
        conv = _render_set_view_plate(
            slug,
            pd,
            name,
            view_id=vid,
            view_label=str(vrec.get("label") or ""),
            view_notes="",
            desc="",
            lighting="",
            reserve_2d_gaps=bool(r.body.get("reserve_2d_gaps", False)),
            gap_notes=str(r.body.get("gap_notes") or "").strip(),
            req_engine=str(r.body.get("engine") or "auto").strip().lower(),
            use_ref=True,
            use_baseline=False,
            style_strength=style_strength,
        )
        out["converted_url"] = conv["converted_url"]
        out["model"] = conv["model"]
        out["used_baseline"] = conv["used_baseline"]

    # Automatically run image-to-text on the imported picture to update the set's prompt/description
    from studio_app import set_vision_sync

    if bool(r.body.get("auto_describe", True)):
        try:
            vision_sync = set_vision_sync.sync_baselined_set_from_image(
                pd,
                slug,
                name,
                pd / ref_rel,
                view_id=vid,
                reconcile_shots=bool(r.body.get("reconcile_shots", True)),
            )
            out["vision_sync"] = vision_sync
            if vision_sync.get("ok"):
                out["description"] = vision_sync.get("description", "")
                out["lighting"] = vision_sync.get("lighting", "")
        except Exception as e:
            log.debug("Auto image-to-text on set import skipped for %s: %s", name, e)
    vs = out.get("vision_sync")
    out["reference_prompt"] = reference_prompts.from_vision(           # the Step 13 reference prompt window
        pd, step_numbers.SETS, set_reference_name(name, vid, str(vrec.get("label") or view_label)), pd / ref_rel, vs,
        step_files.set_prompt_text(vs.get("description"), vs.get("lighting")) if isinstance(vs, dict) else "")

    # The later steps that use it follow when this step is approved
    try:
        out["import_sync"] = set_vision_sync.record_import_sync(pd, slug, kind="set", name=name, source_step=step_numbers.SETS)
    except Exception as e:
        log.debug("Sync queue on set import skipped for %s: %s", name, e)
    return out


def set_reference_name(name: str, view_id: str, view_label: str = "") -> str:
    """The reference prompt name of a set view: the set's name for its main view, else 'Kitchen (window side)'."""
    if view_id in ("", "main"):
        return name
    return f"{name} ({view_label or view_id.replace('_', ' ')})"


@route("POST", "/api/v2_set_ref_delete")
@_one_list_change_at_a_time
def _v2_set_ref_delete(r: Request):
    """Remove the imported reference photo from a Step 13 location view without deleting the view."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    vid = _safe_view_id(str(r.body.get("view_id") or "main"))
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = pdir(slug, "book")
    doc = _load_sets_views_doc(pd)
    _srec, vrec = _ensure_set_view_entry(doc, name, vid)
    rel = str(vrec.get("ref_image") or "").strip()
    if rel:
        (pd / rel).unlink(missing_ok=True)
    vrec["ref_image"] = ""
    _save_sets_views_doc(pd, doc)
    reference_prompts.remove(pd, step_numbers.SETS, set_reference_name(name, vid, str(vrec.get("label") or "")))
    return {"status": "ok", "name": name, "view_id": vid}


@route("POST", "/api/v2_set_image_delete")
@_one_list_change_at_a_time
def _v2_set_image_delete(r: Request):
    """Delete ONLY the generated/converted set plate image for one Step 13 view without deleting the set, view, or imported reference photo."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    vid = _safe_view_id(str(r.body.get("view_id") or "main"))
    if not slug or not name:
        raise PlanError("project and set name are required")

    pd = pdir(slug, "book")
    safe = _safe_set_slug(name)
    doc = _load_sets_views_doc(pd)
    srec, vrec = _ensure_set_view_entry(doc, name, vid)

    removed = 0
    targets: list[Path] = []
    conv_rel = str(vrec.get("converted_image") or "").strip()
    if conv_rel:
        targets.append(pd / conv_rel)
    sets_dir = pd / "assets" / "sets"
    base_stem = safe if vid == "main" else f"{safe}__view_{vid}"
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        targets.append(sets_dir / f"{base_stem}{ext}")

    seen: set[Path] = set()
    for p in targets:
        try:
            rp = p.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            if p.is_file():
                p.unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue

    vrec["converted_image"] = ""
    cleared_baseline = False
    if str(srec.get("baseline_view_id") or "") == vid:
        snap_rel = str(srec.get("baseline_snapshot") or "").strip()
        if snap_rel:
            (pd / snap_rel).unlink(missing_ok=True)
        srec["baseline_view_id"] = ""
        srec["baseline_snapshot"] = ""
        cleared_baseline = True

    _save_sets_views_doc(pd, doc)
    return {
        "status": "ok",
        "name": name,
        "view_id": vid,
        "removed": removed,
        "cleared_baseline": cleared_baseline,
    }


@route("POST", "/api/v2_set_baseline")
def _v2_set_baseline(r: Request):
    """Pin any Step 13 view as the location's Baseline image (snapshotted so future re-runs & other views lock to it), or clear baseline."""
    import shutil

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    raw_vid = str(r.body.get("view_id") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")

    pd = pdir(slug, "book")
    safe = _safe_set_slug(name)
    with SETS_VIEWS_LOCK:
        doc = _load_sets_views_doc(pd)
        srec, _main = _ensure_set_view_entry(doc, name, "main")

        # Clear baseline when view_id is empty
        if not raw_vid:
            old_snap = str(srec.get("baseline_snapshot") or "").strip()
            if old_snap:
                (pd / old_snap).unlink(missing_ok=True)
            srec["baseline_view_id"] = ""
            srec["baseline_snapshot"] = ""
            _save_sets_views_doc(pd, doc)
            return {"status": "ok", "name": name, "baseline_view_id": "", "baseline_url": ""}

        vid = _safe_view_id(raw_vid)
        srec, vrec = _ensure_set_view_entry(doc, name, vid)

        # Prefer the view's converted film-style plate (fallback to legacy assets/sets/<safe>.png for main, or imported ref)
        src_path: Path | None = None
        for cand_rel in (
            str(vrec.get("converted_image") or "").strip(),
            f"assets/sets/{safe}.png" if vid == "main" else f"assets/sets/{safe}__view_{vid}.png",
            str(vrec.get("ref_image") or "").strip(),
        ):
            if cand_rel:
                p = pd / cand_rel
                if p.is_file() and p.stat().st_size > 100:
                    src_path = p
                    break

        if src_path is None:
            raise PlanError(f"Generate or import an image for view '{vrec.get('label') or vid}' before setting it as baseline.")

        snap_rel = f"assets/sets/{safe}_baseline.png"
        snap_path = pd / snap_rel
        snap_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, snap_path)

        srec["baseline_view_id"] = vid
        srec["baseline_snapshot"] = snap_rel
        _save_sets_views_doc(pd, doc)

    vision_sync: dict[str, Any] = {"ok": False, "updated_steps": []}
    if bool(r.body.get("auto_analyze", True)):
        try:
            from studio_app import set_vision_sync
            vision_sync = set_vision_sync.sync_baselined_set_from_image(
                pd,
                slug,
                name,
                snap_path,
                reconcile_shots=bool(r.body.get("reconcile_shots", True)),
            )
        except Exception as e:
            log.debug("Auto set vision sync skipped for %s: %s", name, e)

    return {
        "status": "ok",
        "name": name,
        "baseline_view_id": vid,
        "baseline_label": vrec.get("label") or vid,
        "baseline_url": f"/file/{slug}/{snap_rel}",
        "vision_sync": vision_sync,
    }


@route("POST", "/api/v2_set_analyze_sync")
def _v2_set_analyze_sync(r: Request):
    """Run image-to-text analysis on a Step 13 baselined (or active) set image and feed it back to Steps 09, 13, 14, and 18."""
    from studio_app import set_vision_sync

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")

    pd = pdir(slug, "book")
    safe = _safe_set_slug(name)
    doc = _load_sets_views_doc(pd)
    srec, main_v = _ensure_set_view_entry(doc, name, "main")

    # Resolve the best visual set plate to analyze (prefer pinned baseline -> converted main -> legacy file -> imported ref)
    img_path: Path | None = None
    for cand_rel in (
        str(srec.get("baseline_snapshot") or "").strip(),
        str(main_v.get("converted_image") or "").strip(),
        f"assets/sets/{safe}_baseline.png",
        f"assets/sets/{safe}.png",
        str(main_v.get("ref_image") or "").strip(),
    ):
        if cand_rel:
            p = pd / cand_rel
            if p.is_file() and p.stat().st_size > 100:
                img_path = p
                break
    if img_path is None:
        raise PlanError(f"No baselined or rendered set image found for '{name}'. Import or generate a set plate first.")

    res = set_vision_sync.sync_baselined_set_from_image(
        pd,
        slug,
        name,
        img_path,
        reconcile_shots=bool(r.body.get("reconcile_shots", True)),
    )
    if not res.get("ok"):
        raise PlanError(str(res.get("error") or "Could not analyze set image."))
    return {"status": "ok", "name": name, "image_analyzed": img_path.name, **res}


@route("POST", "/api/v2_set_restore")
def _v2_set_restore(r: Request):
    """Unhide a previously deleted Step 13 set name when the user explicitly re-adds it."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and set name are required")
    pd = pdir(slug, "book")
    order, deleted = _load_sets_state(pd)
    key = name.lower()
    deleted = [x for x in deleted if x != key]
    order, deleted = _save_sets_state(pd, order, deleted)
    return {"status": "ok", "name": name, "deleted": deleted, "order": order}


@route("POST", "/api/v2_turnarounds_sync_descriptions")
def _v2_turnarounds_sync_descriptions(r: Request):
    """Pull latest authoritative character descriptions from Steps 08–11 into Step 11 dossiers & Step 09 continuity book for Step 12."""
    import continuity_book

    slug = str(r.body.get("project") or "").strip()
    if not slug or not SLUG_RE.match(slug):
        raise PlanError("unknown project")
    pd = pdir(slug, "book")
    if not pd.is_dir():
        raise PlanError(f"project '{slug}' not found")

    removed_cast = continuity_book._load_cast_removed(pd)

    # 1. Load Step 09 Continuity Book & mtime
    import character_identity

    id_overrides = character_identity.load_identity_overrides(pd)
    cb_path = continuity_book.continuity_file(pd)
    cb_mtime = cb_path.stat().st_mtime if cb_path.is_file() else 0.0
    cb_doc = continuity_book.load(pd)
    cb_by_key: dict[str, dict[str, Any]] = {}
    cb_by_canonical: dict[str, dict[str, Any]] = {}
    for c in cb_doc.get("characters") or []:
        if isinstance(c, dict) and str(c.get("name") or "").strip():
            nm = str(c["name"]).strip()
            if nm.lower() not in removed_cast:
                cb_by_key[nm.lower()] = c
                ckey = character_identity.canonical_character_key(nm, overrides=id_overrides)
                if ckey and ckey not in cb_by_canonical:
                    cb_by_canonical[ckey] = c

    # 2. Load Step 08 Screenplay extracted descriptions as fallback / baseline
    scenes, _from_step06 = continuity_book._load_authoritative_scenes(pd)
    existing_dossiers: dict[str, tuple[dict[str, Any], float]] = {}
    for entry in character_tokens.list_characters(slug) or []:
        nm = str(entry.get("name") if isinstance(entry, dict) else entry or "").strip()
        if not nm or nm.lower() in removed_cast:
            continue
        full_ch = character_tokens.load_character(slug, nm)
        if not isinstance(full_ch, dict):
            continue
        d_path = character_tokens.get_character_path(slug, nm)
        d_mtime = d_path.stat().st_mtime if d_path.is_file() else 0.0
        existing_dossiers[nm.lower()] = (full_ch, d_mtime)

    all_names: list[str] = []
    seen: set[str] = set()
    for src_name in [str(c["name"]).strip() for c in cb_by_key.values()] + [str(d["name"]).strip() for d, _ in existing_dossiers.values()]:
        if src_name and src_name.lower() not in seen and src_name.lower() not in removed_cast:
            seen.add(src_name.lower())
            all_names.append(src_name)

    script_descs = continuity_book._extract_script_descriptions(scenes, all_names)

    updated_names: list[str] = []
    cb_changed = False
    for name in all_names:
        key = name.lower()
        ckey = character_identity.canonical_character_key(name, overrides=id_overrides)
        cb_entry = cb_by_key.get(key) or cb_by_canonical.get(ckey)
        is_exact_cb = key in cb_by_key
        cb_tok = str((cb_entry or {}).get("token") or "").strip()
        dossier_pair = existing_dossiers.get(key)
        dossier, d_mtime = dossier_pair if dossier_pair else (None, 0.0)
        script_tok = str(script_descs.get(key) or script_descs.get(ckey) or "").strip()

        # Pick the most authoritative, freshest description across Step 09 Continuity Book, Step 11 Cast Dossier, and Step 08 Screenplay.
        dos_vt = str((dossier or {}).get("visual_token") or "").strip()
        dos_desc = str((dossier or {}).get("description") or "").strip()
        # A dossier's user-edited description counts as rich only when it differs from bare name/slug
        dos_best = dos_desc if (dos_desc and len(dos_desc) > len(dos_vt) and dos_vt.lower() in (key, key.replace(" ", "_"))) else (dos_vt or dos_desc)

        best_desc = ""
        if cb_tok and (not dossier or cb_mtime >= d_mtime or not dos_best or not is_exact_cb):
            best_desc = cb_tok
        elif dos_best and d_mtime > cb_mtime:
            best_desc = dos_best
        else:
            best_desc = cb_tok or script_tok or dos_best

        if not best_desc or look_guard.is_advice(best_desc):       # an instruction is never copied to a cast card
            continue

        # Sync Step 11 dossier (both visual_token & description, clearing stale clothing so Step 12 never concatenates old outfits)
        if dossier is not None:
            needs_save = (
                str(dossier.get("visual_token") or "").strip() != best_desc
                or str(dossier.get("description") or "").strip() != best_desc
                or bool(str(dossier.get("clothing") or "").strip())
            )
            if needs_save:
                dossier["visual_token"] = best_desc
                dossier["description"] = best_desc
                dossier["clothing"] = ""
                character_tokens.save_character(dossier)
                updated_names.append(name)
        else:
            new_ch = character_tokens.create_character_from_description(slug, name, best_desc, best_desc)
            character_tokens.save_character(new_ch)
            updated_names.append(name)

        # Keep Step 09 Continuity Book aligned if Step 11 exact dossier was newer
        if is_exact_cb and cb_entry is not None and cb_tok != best_desc:
            cb_entry["token"] = best_desc
            cb_changed = True

    held: dict[str, Any] = {}
    if cb_changed and cb_doc and upstream_policy.may_write(step_numbers.TURNAROUNDS, step_numbers.CONTINUITY, held, "character tokens in the continuity book", pd=pd):
        cb_path.write_text(json.dumps(cb_doc, indent=1, ensure_ascii=False), encoding="utf-8")

    return {"status": "ok", "updated": len(updated_names), "characters": updated_names, "held_back": held.get("held_back", [])}


@route("POST", "/api/v2_turnaround_delete")
def _v2_turnaround_delete(r: Request):
    """Delete one individual turnaround image or 3-panel Pro Sheet so it is no longer used as a visual reference."""
    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    view = str(r.body.get("view") or "").strip().lower()
    outfit_id = "".join(c for c in str(r.body.get("outfit_id") or "default").strip().lower() if c.isalnum() or c in "_-") or "default"
    if not slug or not char_name or view not in (*turnaround_sheet.RING_VIEWS, "sheet", "views", "expressions"):
        raise PlanError("project, character, and valid view are required")

    pd = pdir(slug, "book")
    safe = "".join(c if c.isalnum() else "_" for c in char_name.lower()).strip("_") or "char"
    t_dir = pd / "assets" / "turnarounds"
    removed = 0
    targets = [t_dir / (f"{safe}_{view}.png" if outfit_id == "default" else f"{safe}_{outfit_id}_{view}.png")]
    if outfit_id == "outfit1":
        targets.append(t_dir / f"{safe}_{view}.png")
    elif outfit_id == "default":               # outfit 1's sheets are drawn as <safe>_outfit1_views.png
        targets.append(t_dir / f"{safe}_outfit1_{view}.png")
    for p in targets:
        if p.is_file():
            p.unlink(missing_ok=True)
            turnaround_prompts.forget(pd, p)
            removed += 1
    return {"status": "ok", "character": char_name, "outfit_id": outfit_id, "view": view, "removed": removed}


@route("POST", "/api/v2_postprod_save")
def _v2_postprod_save(r: Request):
    """Save Steps 20-22 polish, timeline, and audio mix settings to postprod_v2.json."""
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    pd.mkdir(parents=True, exist_ok=True)
    pp_path = pd / "postprod_v2.json"
    cur: dict[str, Any] = {}
    if pp_path.is_file():
        try:
            cur = json.loads(pp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    for section in ("polish", "timeline", "mix"):
        if isinstance(r.body.get(section), dict):
            cur[section] = {**(cur.get(section) or {}), **r.body[section]}
    pp_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    film_settings.settle(pd)
    return {"status": "ok", "saved": cur}


def _detect_local_lipsync_engines() -> dict[str, bool]:
    """Check which local GPU lip-sync runners are truly ready (code + required checkpoints) under .local_ai/."""
    from studio_app import lipsync_router

    local_ai = ROOT / ".local_ai"
    ls_dir = local_ai / "LatentSync"
    w2l_ready = lipsync_router.wav2lip_ready(local_ai / "Wav2Lip")
    ls_code = ls_dir.is_dir() and (ls_dir / "scripts" / "inference.py").is_file()
    ls_unet = (ls_dir / "checkpoints" / "latentsync_unet.pt").is_file() and (ls_dir / "checkpoints" / "latentsync_unet.pt").stat().st_size > 1_000_000
    ls_whisper = (ls_dir / "checkpoints" / "whisper" / "tiny.pt").is_file() and (ls_dir / "checkpoints" / "whisper" / "tiny.pt").stat().st_size > 100_000
    return {
        "latentsync": ls_code and ls_unet and ls_whisper,
        "latentsync_code_present": ls_code,
        "latentsync_missing_ckpt": ls_code and not (ls_unet and ls_whisper),
        # LivePortrait has no audio input: Studio drives its lips with a Wav2Lip pass, so it needs both installed
        "liveportrait": w2l_ready and lipsync_router.liveportrait_ready(local_ai / "LivePortrait"),
        "wav2lip": w2l_ready,
        "musetalk": (local_ai / "MuseTalk" / "scripts" / "inference.py").is_file()
        and (local_ai / "MuseTalk" / "models" / "musetalkV15" / "unet.pth").is_file(),
    }


def _lipsync_python(tool_dir: Path) -> str:
    """Resolve the best Python interpreter for a local lip-sync checkout."""
    for cand in (
        tool_dir / ".venv" / "Scripts" / "python.exe",
        tool_dir / ".venv" / "bin" / "python",
        tool_dir / "venv" / "Scripts" / "python.exe",
        tool_dir / "venv" / "bin" / "python",
        ROOT / ".gpu_envs" / "latentsync" / "Scripts" / "python.exe",
        ROOT / ".gpu_envs" / "latentsync" / "bin" / "python",
    ):
        if cand.is_file():
            return str(cand)
    return sys.executable


def _infer_two_shot_speaker_side(speaker: str, characters: list[str], blocking_blob: str) -> str:
    """Infer 'left' or 'right' screen side for the speaking character in a two-shot from Step 14 blocking/composition.
    Returns '' when not a two-shot or when side cannot be inferred reliably."""
    if not speaker or len(characters) < 2:
        return ""
    blob = str(blocking_blob or "").lower()
    sp_low = speaker.strip().lower()
    sp_first = sp_low.split()[0] if sp_low else ""
    if not sp_first:
        return ""
    # Check explicit directional phrasing near the speaker's name (e.g. "Clara on the right", "right: Clara")
    for side in ("left", "right"):
        if re.search(rf"\b{re.escape(sp_first)}\b[^.;,\n]{{0,45}}\b{side}\b", blob):
            return side
        if re.search(rf"\b{side}\b[^.;,\n]{{0,30}}\b{re.escape(sp_first)}\b", blob):
            return side
    # If the OTHER character is explicitly placed on one side, speaker is on the opposite side
    other_names = [str(c).strip().lower().split()[0] for c in characters if str(c).strip().lower().split()[0] != sp_first]
    for oth in other_names:
        if not oth:
            continue
        if re.search(rf"\b{re.escape(oth)}\b[^.;,\n]{{0,45}}\bleft\b", blob) or re.search(rf"\bleft\b[^.;,\n]{{0,30}}\b{re.escape(oth)}\b", blob):
            return "right"
        if re.search(rf"\b{re.escape(oth)}\b[^.;,\n]{{0,45}}\bright\b", blob) or re.search(rf"\bright\b[^.;,\n]{{0,30}}\b{re.escape(oth)}\b", blob):
            return "left"
    return ""


def _probe_video_meta(video_path: Path) -> tuple[float, int, int]:
    """Return (duration_sec, width, height) for a video file using ffprobe (0.0, 0, 0 on failure)."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not video_path.is_file():
        return 0.0, 0, 0
    try:
        out = subprocess.check_output(
            [
                ffprobe, "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "json", str(video_path),
            ],
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=15,
        )
        info = json.loads(out) or {}
        dur = float((info.get("format") or {}).get("duration") or 0.0)
        st0 = (info.get("streams") or [{}])[0]
        return dur, int(st0.get("width") or 0), int(st0.get("height") or 0)
    except Exception:
        return 0.0, 0, 0


def _splice_lipsync_into_full_clip(
    orig_mp4: Path,
    synced_mp4: Path,
    out_mp4: Path,
    *,
    crop_box: tuple[int, int, int, int] | None = None,
) -> bool:
    """The lip-synced part laid over the clip it was made from (over the speaker's `crop_box` when there is one): the clip
    goes on after the speech, and keeps its frames, frame rate, colours and sound (clip_file.put_back)."""
    from studio_app import clip_file
    try:
        clip_file.put_back(orig_mp4, synced_mp4, out_mp4, box=crop_box)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        log.warning("the lip-synced part of %s could not be put back: %s", orig_mp4.name, e)
        out_mp4.unlink(missing_ok=True)
        return False
    return True


def _speaking_shot_pairs(pd: Path, shot_filter: str = "") -> list[dict[str, Any]]:
    """Pair each rendered speaking shot's MP4 clip with its scheduled Step 16 dialogue WAV(s), speaker, and two-shot side."""
    slots = _rendered_timeline_slots(pd)
    dlg_dir = pd / "audio" / "dialogue"
    all_wavs = sorted(dlg_dir.glob("*.wav")) if dlg_dir.is_dir() else []
    if not slots or not all_wavs:
        return []
    scheduled = _schedule_dialogue_for_timeline(pd, all_wavs)
    if not scheduled:
        return []

    # Load speaker names per (scene_key, line_idx) from screenplay/scene-*.json
    line_speakers: dict[tuple[str, int], str] = {}
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for sp_f in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sp_f.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                continue
            sc_k = _norm_scene_key(str(sc.get("scene") or sp_f.stem.replace("scene-", "")))
            l_idx = 0
            for el in sc.get("elements") or []:
                if isinstance(el, dict) and el.get("type") == "dialogue":
                    l_idx += 1
                    line_speakers[(sc_k, l_idx)] = str(el.get("character") or "").strip()

    # Load shot characters & blocking/composition from shots/shotlist.json
    shot_info_map: dict[str, dict[str, Any]] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_doc = json.loads(sl_path.read_text(encoding="utf-8")) or {}
            for sc in sl_doc.get("scenes") or []:
                if not isinstance(sc, dict):
                    continue
                sc_id = str(sc.get("id") or "").upper()
                for idx_s, sh in enumerate(sc.get("shots") or [], start=1):
                    if not isinstance(sh, dict):
                        continue
                    try:
                        n = int(sh.get("n") or idx_s)
                    except (TypeError, ValueError):
                        n = idx_s
                    shot_info_map[f"{sc_id}-{n:02d}"] = sh
        except (OSError, ValueError):
            pass

    from studio_app import dialogue_record
    recorded = dialogue_record.load(pd)

    # Map each scheduled dialogue WAV to the rendered shot slot covering its start time
    by_shot: dict[str, list[Path]] = {}
    for wav_p, t_start in scheduled:
        matched = next((sl for sl in slots if sl["start"] - 0.05 <= t_start < sl["end"]), None)
        if matched is None:
            continue
        by_shot.setdefault(matched["shot_id"], []).append(wav_p)

    vid_dir = pd / "videos"
    pairs: list[dict[str, Any]] = []
    for sl in slots:
        sid = sl["shot_id"]
        if shot_filter and sid.upper() != shot_filter.upper():
            continue
        wavs = by_shot.get(sid) or []
        if not wavs:
            continue
        mp4 = vid_dir / f"{sid}.mp4"
        if not (mp4.is_file() and mp4.stat().st_size > 100):
            continue
        w_sc, w_idx = _parse_dialogue_stem(wavs[0].stem)
        sh_meta = shot_info_map.get(sid) or {}
        chars = [str(c).strip() for c in (sh_meta.get("characters") or []) if str(c).strip()]
        # who said the line when it was recorded, else who says it in the screenplay at that place now (a line moved
        # or renumbered since gave the mouth to the other character; Gemini C2), else the shot's one character
        speaker = (str((recorded.get(wavs[0].stem) or {}).get("speaker") or "").strip()
                   or line_speakers.get((w_sc, w_idx), "") or (chars[0] if len(chars) == 1 else ""))
        blk_blob = f"{sh_meta.get('composition', '')} {sh_meta.get('blocking', '')} {sh_meta.get('action', '')}"
        side = _infer_two_shot_speaker_side(speaker, chars, blk_blob)
        pairs.append({
            "shot_id": sid,
            "video": mp4,
            "wavs": wavs,
            "seconds": sl["seconds"],
            "speaker": speaker,
            "characters": chars,
            "is_two_shot": len(chars) >= 2,
            "speaker_side": side,
        })
    return pairs


_LIPSYNC_SIDES = ("auto", "left", "center", "right", "full", "none")


def _lipsync_saved_targets(pd: Path) -> dict[str, dict[str, Any]]:
    """Step 20 per-shot speaker targets the person chose ({shot_id: {"side": ..., "box": [x, y, w, h]}}), saved in
    postprod_v2.json polish.speaker_targets so a re-run keeps them."""
    pp = pd / "postprod_v2.json"
    try:
        cur = json.loads(pp.read_text(encoding="utf-8")) if pp.is_file() else {}
    except (OSError, ValueError):
        cur = {}
    raw = ((cur or {}).get("polish") or {}).get("speaker_targets") or {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}


def _clean_speaker_box(box: Any) -> list[float] | None:
    """[x, y, w, h] as fractions of the frame (0-1), at least 15% wide and tall; None when not a usable box."""
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if not (0 <= x < 1 and 0 <= y < 1 and 0.15 <= w <= 1 and 0.15 <= h <= 1):
        return None
    return [round(x, 4), round(y, 4), round(min(w, 1 - x), 4), round(min(h, 1 - y), 4)]


def _lipsync_target_for(sid: str, pair: dict[str, Any], body: dict[str, Any], saved: dict[str, dict[str, Any]]) -> tuple[str, list[float] | None]:
    """Which part of the frame LatentSync should animate for shot `sid`: the request's per-shot choice
    (speaker_targets[sid]), then the saved one, then the request's global speaker_side, then the side inferred from
    Step 14 blocking. 'full' (or no side) animates the whole frame (LatentSync then picks the largest face)."""
    raw_targets = body.get("speaker_targets")
    req_targets: dict[str, Any] = raw_targets if isinstance(raw_targets, dict) else {}
    for src in (req_targets.get(sid), saved.get(sid)):
        if isinstance(src, dict):
            box = _clean_speaker_box(src.get("box"))
            side = str(src.get("side") or "auto").strip().lower()
            if box:
                return "box", box
            if side in ("left", "center", "right", "full", "none"):
                return side, None
    glob = str(body.get("speaker_side") or "").strip().lower()
    if glob in ("left", "center", "right", "full"):
        return glob, None
    return str(pair.get("speaker_side") or "").strip().lower(), None


def _find_speakers(pd: Path, pairs: list[dict[str, Any]], body: dict[str, Any]) -> None:
    """Before lip-sync: whose mouth is moved? With more people in the shot the engine takes the largest face, which gave the line
    to the wrong one. Yours goes first, then what is seen in the clip, then what the shot list says; still unknown: the shot is
    not synced and says so (pair["stop"]: status, engine, "", "", 0, reason)."""
    from studio_app import clip_watch, film_qa, lipsync_router, render_jobs
    saved = _lipsync_saved_targets(pd)
    slug = str(body.get("project") or "")
    moved = {str(s["shot_id"]) for s in lipsync_router.plan(slug, pd, pairs)["shots"] if s["action"] == "sync"}      # the others are not synced anyway: too small, or no mouth
    for n, pair in enumerate(pairs, 1):
        sid, who = str(pair["shot_id"]), str(pair.get("speaker") or "")
        side, box = _lipsync_target_for(sid, {}, body, saved)
        if side == "none":
            pair["stop"] = ("skipped", "", "", "", 0, "you chose not to lip-sync this shot")
        if side or box or not pair.get("is_two_shot") or sid not in moved:
            continue
        render_jobs.report(phase="lipsync", progress=0.0, step=n, total=len(pairs), label=f"Looking for {who or 'the speaker'} in {sid}")
        seen = clip_watch.side_of(pd, pair["video"], who, film_qa.people(pd, pair.get("characters") or [])) if who else "unsure"
        if seen in ("left", "center", "right"):
            pair["speaker_side"] = seen
        elif seen == "away":
            pair["stop"] = ("skipped", "", "", "", 0, f"{who}'s mouth is not to be seen in this shot: the line plays over it")
        elif not pair.get("speaker_side"):
            pair["stop"] = ("failed", "", "", "", 0, f"choose where {who or 'the speaker'} is: {len(pair.get('characters') or [])} people are in this shot, and the wrong mouth could be moved")


def _lipsync_crop_rect(ow: int, oh: int, side: str, box: list[float] | None) -> tuple[int, int, int, int]:
    """(x, y, w, h) in pixels, even-sized, for a speaker side ('left' / 'center' / 'right': 55% of the width, full
    height) or a fractional face box."""
    if box:
        x, y, w, h = box
        cw = max(64, (int(ow * w) // 2) * 2)
        chh = max(64, (int(oh * h) // 2) * 2)
        cx = min(max(0, (int(ow * x) // 2) * 2), ow - cw)
        cy = min(max(0, (int(oh * y) // 2) * 2), oh - chh)
        return cx, cy, cw, chh
    cw = (int(ow * 0.55) // 2) * 2
    if side == "left":
        cx = 0
    elif side == "center":
        cx = ((ow - cw) // 4) * 2
    else:
        cx = max(0, ((ow - cw) // 2) * 2)
    return cx, 0, cw, oh


_QUEUE_SHOT_RE = re.compile(r"^S\d{3}-\d{2}$")


def parse_scene_range(spec: str) -> set[int] | None:
    """Scene numbers from a Step 19 batch range: "3-5", "1,4,7-8", "S003-S005". None = every scene; PlanError if bad."""
    txt = str(spec or "").strip().upper().replace(" ", "")
    if not txt or txt in ("ALL", "*"):
        return None
    out: set[int] = set()
    for part in txt.split(","):
        m = re.fullmatch(r"S?(\d{1,3})(?:-S?(\d{1,3}))?", part)
        if not m:
            raise PlanError(f"bad scene range {spec!r}: use e.g. 3-5 or 1,4,7-8")
        lo = int(m.group(1))
        hi = int(m.group(2) or lo)
        if lo < 1 or hi < lo or hi - lo > 999:
            raise PlanError(f"bad scene range {spec!r}")
        out.update(range(lo, hi + 1))
    return out


@route("POST", "/api/v2_video_queue")
def _v2_video_queue(r: Request):
    """Step 19 feature-length batch checkpoint (steps/.../render_queue.json): survives a reload or a server restart.
    {project, action: "get"|"save"|"clear", scenes?, pending?, done?, failed?: [{id, error, tries}]}"""
    slug = str(r.body.get("project") or "").strip()
    pd = pdir(slug, "book")
    if not slug or not Path(pd).is_dir():
        raise PlanError("pick a book first")
    q_path = pd / "render_queue.json"
    action = str(r.body.get("action") or "get").strip().lower()
    if action == "clear":
        with contextlib.suppress(OSError):
            q_path.unlink()
        return {"ok": True, "queue": None}
    if action == "save":
        def _ids(key: str) -> list[str]:
            vals = r.body.get(key) or []
            return [str(v).upper() for v in vals if isinstance(v, str) and _QUEUE_SHOT_RE.match(v.upper())][:5000] if isinstance(vals, list) else []
        failed: list[dict[str, Any]] = []
        for f in (r.body.get("failed") or [])[:5000] if isinstance(r.body.get("failed"), list) else []:
            if isinstance(f, dict) and _QUEUE_SHOT_RE.match(str(f.get("id") or "").upper()):
                try:
                    tries = max(0, min(99, int(f.get("tries") or 1)))
                except (TypeError, ValueError):
                    tries = 1
                failed.append({"id": str(f["id"]).upper(), "error": str(f.get("error") or "")[:300], "tries": tries})
        scenes = str(r.body.get("scenes") or "").strip()[:80]
        parse_scene_range(scenes)                                   # validate
        doc = {"scenes": scenes, "pending": _ids("pending"), "done": _ids("done"), "failed": failed,
               "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
        q_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = q_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
        os.replace(tmp, q_path)
        return {"ok": True, "queue": doc}
    if action != "get":
        raise PlanError(f"unknown queue action {action!r}")
    saved: Any = None
    if q_path.is_file():
        try:
            saved = json.loads(q_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = None
    return {"ok": True, "queue": saved if isinstance(saved, dict) else None}


@route("POST", "/api/v2_lipsync_targets")
def _v2_lipsync_targets(r: Request):
    """Step 20 speaking shots with their speaker, cast, inferred side and saved target, for the two-shot speaker
    selector. With "shot_id" and "side" (auto | left | center | right | full) and/or "box" ([x, y, w, h] fractions)
    it saves that shot's target first."""
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    sid_set = str(r.body.get("shot_id") or "").strip()
    if sid_set:
        if not re.fullmatch(r"S\d{3}-\d{2}", sid_set):
            raise PlanError("shot_id looks like S001-01")
        side = str(r.body.get("side") or "auto").strip().lower()
        if side not in _LIPSYNC_SIDES:
            raise PlanError("side is auto, left, center, right, full or none")
        box = _clean_speaker_box(r.body.get("box")) if r.body.get("box") is not None else None
        if r.body.get("box") is not None and box is None:
            raise PlanError("box is [x, y, w, h] as fractions of the frame (each 0-1, at least 0.15 wide and tall)")
        pp = pd / "postprod_v2.json"
        try:
            cur = json.loads(pp.read_text(encoding="utf-8")) if pp.is_file() else {}
        except (OSError, ValueError):
            cur = {}
        pol = dict((cur or {}).get("polish") or {})
        targets = dict(pol.get("speaker_targets") or {})
        if side == "auto" and not box:
            targets.pop(sid_set, None)
        else:
            targets[sid_set] = {"side": side, **({"box": box} if box else {})}
        pol["speaker_targets"] = targets
        cur = dict(cur or {})
        cur["polish"] = pol
        pp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    saved = _lipsync_saved_targets(pd)
    shots = []
    for pair in _speaking_shot_pairs(pd):
        sid = pair["shot_id"]
        kf = pd / "keyframes" / f"{sid}.png"
        shots.append({
            "shot_id": sid,
            "speaker": pair.get("speaker", ""),
            "characters": pair.get("characters", []),
            "is_two_shot": bool(pair.get("is_two_shot")),
            "inferred_side": pair.get("speaker_side", ""),
            "side": str((saved.get(sid) or {}).get("side") or "auto"),
            "box": (saved.get(sid) or {}).get("box"),
            "keyframe_url": f"/file/{slug}/keyframes/{sid}.png" if kf.is_file() else "",
        })
    return {"status": "ok", "shots": shots}


def _tool_error_line(out: str, limit: int = 300) -> str:
    """The line of a tool's output that says what went wrong (the last "SomethingError: …" or "Exception: …"),
    not the last 300 characters, which cut a traceback mid-word ("ssor.affine_transform(frame)")."""
    lines = [ln.strip() for ln in str(out or "").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if re.match(r"^[\w.]*(?:Error|Exception|Exit|Interrupt)\b.*", ln) or ln.lower().startswith(("error", "fatal")):
            return ln[:limit]
    return (lines[-1] if lines else "no output")[:limit]


def _run_latentsync_clip(tool_dir: Path, in_mp4: Path, in_wav: Path, out_mp4: Path, *, steps: int = 20,
                        guidance: float = 1.5, seed: int | None = None) -> None:
    """Execute LatentSync 1.6 local diffusion lip-sync on one (video, audio) pair (Step 20 auto mode passes the
    style's inference steps, guidance = lips_expression, and a fixed seed)."""
    py = _lipsync_python(tool_dir)
    unet_cfg = tool_dir / "configs" / "unet" / "stage2_512.yaml"
    if not unet_cfg.is_file():
        unet_cfg = tool_dir / "configs" / "unet" / "stage2.yaml"
    ckpt = tool_dir / "checkpoints" / "latentsync_unet.pt"
    if not ckpt.is_file():
        raise PlanError(f"LatentSync checkpoint missing: expected {ckpt}")
    cmd = [
        py,
        "-m", "scripts.inference",
        "--unet_config_path", str(unet_cfg),
        "--inference_ckpt_path", str(ckpt),
        "--inference_steps", str(int(steps)),
        "--guidance_scale", f"{float(guidance):g}",
        *(["--seed", str(int(seed))] if seed is not None else []),
        "--enable_deepcache",
        "--video_path", str(in_mp4),
        "--audio_path", str(in_wav),
        "--video_out_path", str(out_mp4),
    ]
    proc = subprocess.run(cmd, cwd=str(tool_dir), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0 or not (out_mp4.is_file() and out_mp4.stat().st_size > 100):
        raise PlanError(f"LatentSync failed on {in_mp4.name}: {_tool_error_line(proc.stderr or proc.stdout)}")


def _lipsync_record(pd: Path, mode: str, synced: list[str], shots: dict[str, Any] | None = None) -> None:
    """Record lip-sync state in postprod_v2.json (polish.lipsync_mode / lipsync_done / lipsync_shots)."""
    pp_path = pd / "postprod_v2.json"
    cur: dict[str, Any] = {}
    if pp_path.is_file():
        try:
            cur = json.loads(pp_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            cur = {}
    pol = dict(cur.get("polish") or {})
    pol["lipsync_mode"] = mode
    pol["lipsync_done"] = sorted(set(pol.get("lipsync_done") or []) | set(synced))
    if shots:
        pol["lipsync_shots"] = {**(pol.get("lipsync_shots") or {}), **shots}
    cur["polish"] = pol
    pp_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    from studio_app import made_from
    made_from.lip_synced(pd, synced, shots, mode)


def _lipsync_auto(slug: str, pd: Path, pairs: list[dict[str, Any]], body: dict[str, Any]) -> dict[str, Any]:
    """Step 20 auto mode (story_flow_requirements.md STEP 20): each speaking shot is routed by the film's style and
    the shot (lipsync_router): its engine and parameters, 25 fps / 16 kHz prep, pauses-split segments, one speaker per
    pass, the style finisher, captions and a QC report."""
    from studio_app import clip_file
    from studio_app import lipsync_router, render_jobs

    saved_targets = _lipsync_saved_targets(pd)

    def crop(sid: str, pair: dict[str, Any], src: Path, out: Path) -> tuple[Path, Any]:
        side, box = _lipsync_target_for(sid, pair, body, saved_targets)
        if side not in ("left", "center", "right") and not box:
            return src, None
        _d, ow, oh = _probe_video_meta(src)
        if ow < 320 or oh < 240:
            return src, None
        cx, cy, cw, chh = _lipsync_crop_rect(ow, oh, side, box)
        ff = shutil.which("ffmpeg")
        if not ff:
            return src, None
        c = subprocess.run([ff, "-y", "-v", "error", "-i", str(src), "-vf", f"crop={cw}:{chh}:{cx}:{cy}",
                            *clip_file.WORK, "-an", str(out)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        if c.returncode == 0 and out.is_file() and out.stat().st_size > 100:
            return out, (cx, cy, cw, chh)
        return src, None

    def wav2lip(video: Path, wav: Path, out: Path) -> None:
        lipsync_router.run_wav2lip(ROOT, video, wav, out, sys.executable)

    def splice(full: Path, synced: Path, out: Path, box: Any) -> bool:
        return _splice_lipsync_into_full_clip(full, synced, out, crop_box=box)

    backup_dir = pd / "videos" / "pre_lipsync"
    backup_dir.mkdir(parents=True, exist_ok=True)
    res = lipsync_router.run_auto(
        ROOT, slug, pd, pairs, latentsync=_run_latentsync_clip, wav2lip=wav2lip, py=sys.executable,
        splice=splice, crop=crop, backup_dir=backup_dir, report=render_jobs.report, check=render_jobs.check_cancelled,
    )
    try:
        scheduled = _schedule_dialogue_for_timeline(pd, sorted((pd / "audio" / "dialogue").glob("*.wav")))
        lipsync_router.write_timeline_captions(pd, scheduled or [])
    except Exception as e:  # noqa: BLE001  captions are a by-product: the synced clips stand without them
        log.info("Step 20 captions not written: %s", e)
    shots = {x["shot_id"]: {k: x[k] for k in ("status", "engine", "fallback_from", "finisher", "segments", "error")}
             for x in res["results"]}
    _lipsync_record(pd, "auto", res["synced"], shots)
    if not res["synced"] and res["failed"]:
        raise PlanError(f"Lip-sync failed on all {len(res['failed'])} shot(s): {res['failed'][0]['error']}")
    return {
        "status": "ok",
        "mode": "auto",
        "look": res["plan"]["look"],
        "synced": res["synced"],
        "failed": res["failed"],
        "skipped": res["skipped"],
        "prompt_driven": res["prompt"],
        "total_speaking_shots": len(pairs),
    }


@route("POST", "/api/v2_lipsync_plan")
def _v2_lipsync_plan(r: Request):
    """Step 20 plan without running anything: each speaking shot's engine, parameters, finisher and preflight."""
    from studio_app import lipsync_router

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    doc = lipsync_router.plan(slug, pd, _speaking_shot_pairs(pd))
    lipsync_router.write_plan(pd, doc)
    doc["engines"] = lipsync_router.local_engines(ROOT)
    return doc


@route("POST", "/api/v2_lipsync_run")
def _v2_lipsync_run(r: Request):
    """Execute real local lip-sync (LatentSync / MuseTalk / LivePortrait / Wav2Lip) on speaking shots in Step 20."""
    from studio_app import clip_file
    from studio_app import engines as extra_engines

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    mode = str(r.body.get("mode") or "auto").strip().lower()
    shot_filter = str(r.body.get("shot_id") or "").strip()

    if bool(r.body.get("async", False)):
        from studio_app import render_jobs

        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(
            f"lipsync:{slug}:{shot_filter or 'all'}",
            lambda: _v2_lipsync_run(Request(query=r.query, body=sync_body)),
        )

    if mode in ("off", "none"):
        return {"status": "ok", "mode": mode, "synced": [], "skipped": 0, "message": "Lip-sync mode is Off."}

    pd = pdir(slug, "book")
    pairs = _speaking_shot_pairs(pd, shot_filter=shot_filter)
    if not pairs and shot_filter:
        raise PlanError(f"Shot {shot_filter} has no Step 19 video clip with a Step 16 dialogue line to sync.")
    if not pairs:
        # A film with no spoken line in its rendered shots (a silent short, or dialogue only in shots not rendered
        # yet) has nothing to sync: that is a finished Step 20, not an error that stops Autopilot.
        return {"status": "ok", "mode": mode, "synced": [], "failed": [], "skipped": 0, "total_speaking_shots": 0,
                "message": "No rendered shot has a dialogue line, so there is nothing to lip-sync. Lines in shots "
                           "not rendered yet are synced when those shots are rendered."}

    _find_speakers(pd, pairs, r.body)
    if mode == "auto":
        return _lipsync_auto(slug, pd, pairs, r.body)

    engines = _detect_local_lipsync_engines()
    chosen = mode
    if chosen == "gemini_native":
        chosen = "latentsync" if engines["latentsync"] else ("liveportrait" if engines["liveportrait"] else ("wav2lip" if engines["wav2lip"] else "latentsync"))
    if not engines.get(chosen):
        raise PlanError(
            f"Local lip-sync runner '{chosen}' is not installed under .local_ai/ "
            f"(expected .local_ai/LatentSync/scripts/inference.py + checkpoints/latentsync_unet.pt). "
            f"Install LatentSync 1.6 into .local_ai/LatentSync and click Run Lip-Sync again."
        )

    from studio_app import render_jobs

    saved_targets = _lipsync_saved_targets(pd)
    backup_dir = pd / "videos" / "pre_lipsync"
    backup_dir.mkdir(parents=True, exist_ok=True)
    synced: list[str] = []
    failed: list[dict[str, str]] = []
    local_ai = ROOT / ".local_ai"

    for idx, pair in enumerate(pairs, start=1):
        render_jobs.check_cancelled()
        sid = pair["shot_id"]
        if pair.get("stop"):
            if pair["stop"][0] == "failed":
                failed.append({"shot_id": sid, "error": pair["stop"][-1]})
            continue
        in_mp4: Path = pair["video"]
        in_wav: Path = pair["wavs"][0]
        render_jobs.report(
            phase="lipsync",
            progress=round((idx - 1) / max(1, len(pairs)), 3),
            step=idx,
            total=len(pairs),
            label=f"Lip-syncing {sid} ({chosen})",
            timing="",
        )
        # Preserve original pre-lipsync clip once so it's reversible
        bak = backup_dir / in_mp4.name
        if not bak.is_file():
            shutil.copy2(in_mp4, bak)
        tmp_raw = in_mp4.parent / f".tmp_ls_raw_{sid}_{os.getpid()}.mp4"
        tmp_crop = in_mp4.parent / f".tmp_ls_crop_{sid}_{os.getpid()}.mp4"
        tmp_out = in_mp4.parent / f".tmp_ls_{sid}_{os.getpid()}.mp4"
        try:
            eff_side, eff_box = _lipsync_target_for(sid, pair, r.body, saved_targets)
            crop_box: tuple[int, int, int, int] | None = None
            ls_input = in_mp4
            if eff_side in ("left", "center", "right") or eff_box:
                _od, ow, oh = _probe_video_meta(in_mp4)
                ffmpeg_bin = shutil.which("ffmpeg")
                if ffmpeg_bin and ow >= 320 and oh >= 240:
                    cx, cy, cw, chh = _lipsync_crop_rect(ow, oh, eff_side, eff_box)
                    c_proc = subprocess.run(
                        [ffmpeg_bin, "-y", "-v", "error", "-i", str(in_mp4), "-vf", f"crop={cw}:{chh}:{cx}:{cy}",
                         *clip_file.WORK, "-an", str(tmp_crop)],
                        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
                    )
                    if c_proc.returncode == 0 and tmp_crop.is_file() and tmp_crop.stat().st_size > 100:
                        ls_input = tmp_crop
                        crop_box = (cx, cy, cw, chh)

            if chosen == "latentsync":
                with extra_engines.on_gpu(chosen, extra_engines.LIPSYNC_VRAM[chosen]):
                    _run_latentsync_clip(local_ai / "LatentSync", ls_input, in_wav, tmp_raw)
                # Splice lip-synced segment back into full original clip duration (and composite two-shot ROI if cropped)
                if not _splice_lipsync_into_full_clip(in_mp4, tmp_raw, tmp_out, crop_box=crop_box):
                    if tmp_raw.is_file():
                        tmp_raw.replace(tmp_out)
            else:
                # Wav2Lip alone, or LivePortrait moving the clip's own lips to a Wav2Lip driving pass (it has no
                # audio input); both run in a private temp folder (lipsync_router), on the speaker's crop if one is set
                from studio_app import lipsync_router

                run = {"wav2lip": lipsync_router.run_wav2lip, "liveportrait": lipsync_router.run_liveportrait,
                       "musetalk": lambda root, v, a, o, py: lipsync_router.run_musetalk(root, v, a, o, 0, py)}[chosen]
                try:
                    with extra_engines.on_gpu(chosen, extra_engines.LIPSYNC_VRAM[chosen]):
                        run(ROOT, ls_input, in_wav, tmp_raw, sys.executable)
                except RuntimeError as e:
                    raise PlanError(str(e)) from e
                if not _splice_lipsync_into_full_clip(in_mp4, tmp_raw, tmp_out, crop_box=crop_box):
                    tmp_raw.replace(tmp_out)
            if tmp_out.is_file() and tmp_out.stat().st_size > 100:
                tmp_out.replace(in_mp4)
                synced.append(sid)
        except Exception as e:
            failed.append({"shot_id": sid, "error": str(e)})
        finally:
            tmp_raw.unlink(missing_ok=True)
            tmp_crop.unlink(missing_ok=True)
            tmp_out.unlink(missing_ok=True)

    # Record lip-sync state in postprod_v2.json
    if synced:
        _lipsync_record(pd, chosen, synced)

    if not synced and failed:
        raise PlanError(f"Lip-sync failed on all {len(failed)} shot(s): {failed[0]['error']}")

    return {
        "status": "ok",
        "mode": chosen,
        "synced": synced,
        "failed": failed,
        "total_speaking_shots": len(pairs),
    }


_MIX_RATE = 48000
_MIX_MAX_DIALOGUE_FILES = 20
_MIX_DIALOGUE_GAP_S = 0.35


def _norm_scene_key(raw: str) -> str:
    """Normalize scene identifiers ('S001', '001', '1', 'scene-001') to a canonical numeric key ('1') or lowercase stem."""
    s = str(raw or "").strip()
    m = re.search(r"(\d+)", s)
    if m:
        return str(int(m.group(1)))
    return s.lower()


def _parse_dialogue_stem(stem: str) -> tuple[str, int]:
    """Parse dialogue WAV stem like 'S001-02' or '1-02' into (normalized_scene_key, line_index)."""
    m = re.match(r"^(.+?)-(\d+)$", str(stem or "").strip())
    if not m:
        return ("", 0)
    return (_norm_scene_key(m.group(1)), int(m.group(2)))


def _load_screenplay_dialogue_texts(pd: Path) -> dict[tuple[str, int], str]:
    """Map (normalized_scene_key, 1-based line_idx) -> spoken text from screenplay/scene-*.json."""
    out: dict[tuple[str, int], str] = {}
    sp_dir = pd / "screenplay"
    if not sp_dir.is_dir():
        return out
    for sp_file in sorted(sp_dir.glob("scene-*.json")):
        try:
            sc = json.loads(sp_file.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            continue
        sc_key = _norm_scene_key(str(sc.get("scene") or sp_file.stem.replace("scene-", "")))
        idx = 0
        for el in sc.get("elements") or []:
            if not isinstance(el, dict) or el.get("type") != "dialogue":
                continue
            idx += 1
            out[(sc_key, idx)] = str(el.get("text") or "").strip()
    return out


def _rendered_timeline_slots(pd: Path) -> list[dict[str, Any]]:
    """Return rendered shots in exact cut order with [start, end] timecodes and shotlist dialogue metadata."""
    timeline = _film_cut(pd)
    if not timeline:
        return []
    shot_meta: dict[str, dict[str, Any]] = {}
    scene_shot_counts: dict[str, int] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl = json.loads(sl_path.read_text(encoding="utf-8")) or {}
            for sc in (sl.get("scenes") or []) if isinstance(sl, dict) else []:
                if not isinstance(sc, dict):
                    continue
                sc_id = str(sc.get("id") or "").upper()
                sc_key = _norm_scene_key(sc_id)
                shots = [sh for sh in (sc.get("shots") or []) if isinstance(sh, dict)]
                scene_shot_counts[sc_key] = len(shots)
                for idx, sh in enumerate(shots, start=1):
                    try:
                        n = int(sh.get("n") or idx)
                    except (TypeError, ValueError):
                        n = idx
                    sid = f"{sc_id}-{n:02d}"
                    shot_meta[sid] = {
                        "scene_key": sc_key,
                        "dialogue": str(sh.get("dialogue") or "").strip(),
                    }
        except (OSError, ValueError):
            pass

    slots: list[dict[str, Any]] = []
    cur = 0.0
    for c in timeline:
        secs = c["seconds"]
        sid = c["path"].stem.upper()
        if slots and slots[-1]["shot_id"] == sid:            # a shot split in two and still in one piece: one slot
            slots[-1]["end"] += secs
            slots[-1]["seconds"] += secs
            cur += secs
            continue
        meta = shot_meta.get(sid) or {}
        sc_key = meta.get("scene_key") or _norm_scene_key(sid.split("-", 1)[0])
        slots.append({
            "shot_id": sid,
            "scene_key": sc_key,
            "start": cur,
            "end": cur + secs,
            "seconds": secs,
            "trim_in": c["trim_in"],
            "dialogue": str(meta.get("dialogue") or ""),
            "scene_total_shots": scene_shot_counts.get(sc_key, 0),
        })
        cur += secs
    return slots


def _schedule_dialogue_for_timeline(pd: Path, dlg_files: list[Path]) -> list[tuple[Path, float]]:
    """Scope dialogue WAVs strictly to rendered shots and compute their exact start timecode (seconds).

    Returns [] when no rendered timeline exists yet (caller falls back to sequential preview mixing).
    """
    import math

    slots = _rendered_timeline_slots(pd)
    if not slots:
        return []

    by_scene: dict[str, list[dict[str, Any]]] = {}
    for sl in slots:
        by_scene.setdefault(sl["scene_key"], []).append(sl)

    # Also read all shots per scene from shotlist.json so we know if a line matches an UNRENDERED shot
    all_scene_shots: dict[str, list[dict[str, Any]]] = {}
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl_doc = json.loads(sl_path.read_text(encoding="utf-8")) or {}
            for sc in (sl_doc.get("scenes") or []) if isinstance(sl_doc, dict) else []:
                if not isinstance(sc, dict):
                    continue
                sc_id = str(sc.get("id") or "").upper()
                sc_key = _norm_scene_key(sc_id)
                for idx, sh in enumerate(sc.get("shots") or [], start=1):
                    if not isinstance(sh, dict):
                        continue
                    try:
                        n = int(sh.get("n") or idx)
                    except (TypeError, ValueError):
                        n = idx
                    all_scene_shots.setdefault(sc_key, []).append({
                        "shot_id": f"{sc_id}-{n:02d}",
                        "dialogue": str(sh.get("dialogue") or "").strip(),
                    })
        except (OSError, ValueError):
            pass

    rendered_by_id = {sl["shot_id"]: sl for sl in reversed(slots)}        # a split shot's line is in its first part
    line_texts = _load_screenplay_dialogue_texts(pd)
    # each line's own shot (#9): the shot it was recorded for, else the shot that speaks it now (shot_sync.line_shots);
    # the fuzzy matching below is only for a line neither knows
    import shot_sync
    from studio_app import dialogue_record
    try:
        known = {(_norm_scene_key(k[0]), k[1]): v for k, v in shot_sync.line_shots(pd).items()}
    except Exception as e:  # noqa: BLE001 - no screenplay or shot list: the old matching
        log.debug("line shots: %s", e)
        known = {}
    for lid, rec in dialogue_record.load(pd).items():
        sk, li = _parse_dialogue_stem(lid)
        if sk and rec.get("shot") and (sk, li) not in known:
            known[(sk, li)] = str(rec["shot"]).upper()

    # Group candidate dialogue files by scene
    files_by_scene: dict[str, list[tuple[int, Path]]] = {}
    for df in dlg_files:
        sc_key, l_idx = _parse_dialogue_stem(df.stem)
        if sc_key and sc_key in by_scene:
            files_by_scene.setdefault(sc_key, []).append((l_idx, df))

    def _norm_words(txt: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", txt.lower()) if len(w) > 2}

    scheduled: list[tuple[Path, float]] = []
    for sc_key, sc_slots in by_scene.items():
        sc_files = sorted(files_by_scene.get(sc_key) or [], key=lambda x: x[0])
        if not sc_files:
            continue

        full_shots = all_scene_shots.get(sc_key) or []
        shots_with_dlg = [sh for sh in full_shots if sh.get("dialogue")]
        scene_start = sc_slots[0]["start"]
        scene_end = sc_slots[-1]["end"]
        scene_dur = max(0.5, scene_end - scene_start)

        if shots_with_dlg:
            # Match each dialogue line to the exact shot in this scene that carries it
            shot_cursor: dict[str, float] = {}
            for l_idx, df in sc_files:
                own = known.get((sc_key, l_idx))
                if own:
                    if own in rendered_by_id:
                        slot = rendered_by_id[own]
                        t0 = max(slot["start"], shot_cursor.get(own, slot["start"]))
                        scheduled.append((df, t0))
                        shot_cursor[own] = t0 + _MIX_DIALOGUE_GAP_S
                    continue                      # its shot is not in the cut: the line is not either
                l_txt = line_texts.get((sc_key, l_idx), "")
                l_words = _norm_words(l_txt)
                best_sid = ""
                best_score = 0.0
                if l_txt:
                    l_low = " ".join(l_txt.lower().split())
                    for sh in shots_with_dlg:
                        sh_low = " ".join(sh["dialogue"].lower().split())
                        if l_low and (l_low in sh_low or sh_low in l_low):
                            score = 1.0
                        else:
                            sh_w = _norm_words(sh_low)
                            score = (len(l_words & sh_w) / max(1, len(l_words))) if l_words and sh_w else 0.0
                        if score > best_score:
                            best_score = score
                            best_sid = sh["shot_id"]
                if best_sid and best_score >= 0.35:
                    if best_sid not in rendered_by_id:
                        continue  # belongs to an unrendered shot in this scene -> omit!
                    slot = rendered_by_id[best_sid]
                    t0 = max(slot["start"], shot_cursor.get(best_sid, slot["start"]))
                    scheduled.append((df, t0))
                    shot_cursor[best_sid] = t0 + _MIX_DIALOGUE_GAP_S
                else:
                    # Unmatched line: keep only if within rendered prefix of scene
                    total_sc_shots = max(len(full_shots), len(sc_slots))
                    max_lines = max(1, math.ceil(len(sc_files) * len(sc_slots) / max(1, total_sc_shots)))
                    pos = [p for _, p in sc_files].index(df)
                    if pos >= max_lines:
                        continue
                    slot = sc_slots[min(len(sc_slots) - 1, int(pos * len(sc_slots) / max(1, max_lines)))]
                    t0 = max(slot["start"], shot_cursor.get(slot["shot_id"], slot["start"]))
                    scheduled.append((df, t0))
                    shot_cursor[slot["shot_id"]] = t0 + _MIX_DIALOGUE_GAP_S
        else:
            # Shots have no dialogue text metadata: scope proportionally to rendered shots in this scene
            total_sc_shots = max(len(full_shots), sc_slots[0].get("scene_total_shots") or 0, len(sc_slots))
            max_lines = len(sc_files) if len(sc_slots) >= total_sc_shots else max(1, math.ceil(len(sc_files) * len(sc_slots) / max(1, total_sc_shots)))
            kept = sc_files[:max_lines]
            step = scene_dur / max(1, len(kept))
            for idx_k, (_l_idx, df) in enumerate(kept):
                scheduled.append((df, scene_start + idx_k * step))

    scheduled.sort(key=lambda item: item[1])
    return scheduled


def _mix_dialogue_files(pd: Path) -> list[Path]:
    """The Step 16 dialogue WAVs included in the Step 22 mix.

    When rendered shots exist (e.g. First 12 Shots), scopes strictly to dialogue belonging to those rendered shots;
    when no shots are rendered yet, returns up to _MIX_MAX_DIALOGUE_FILES in sorted order.
    """
    dlg_dir = pd / "audio" / "dialogue"
    all_wavs = sorted(dlg_dir.glob("*.wav")) if dlg_dir.is_dir() else []
    if not all_wavs:
        return []
    if _film_timeline(pd):
        return [p for p, _t in _schedule_dialogue_for_timeline(pd, all_wavs)]
    return all_wavs[:_MIX_MAX_DIALOGUE_FILES]


def _read_stereo_48k(path: Path) -> tuple[list[float], list[float]]:
    """Read a 16-bit PCM WAV as stereo (left, right) float lists at _MIX_RATE (48 kHz) with linear resampling."""
    import array
    import wave

    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw != 2 or not raw:
        return [], []
    arr = array.array("h")
    arr.frombytes(raw)
    inv = 1.0 / 32768.0
    if ch == 1:
        left = [v * inv for v in arr]
        right = list(left)
    else:
        left = [arr[i] * inv for i in range(0, len(arr) - (ch - 1), ch)]
        right = [arr[i + 1] * inv for i in range(0, len(arr) - (ch - 1), ch)]
    if sr != _MIX_RATE and left:
        ratio = sr / float(_MIX_RATE)
        out_n = max(1, int(round(len(left) / ratio)))
        max_idx = len(left) - 1
        rs_l: list[float] = [0.0] * out_n
        rs_r: list[float] = [0.0] * out_n
        for i in range(out_n):
            pos = i * ratio
            i0 = int(pos)
            if i0 >= max_idx:
                rs_l[i] = left[max_idx]
                rs_r[i] = right[max_idx]
            else:
                frac = pos - i0
                rs_l[i] = left[i0] + (left[i0 + 1] - left[i0]) * frac
                rs_r[i] = right[i0] + (right[i0 + 1] - right[i0]) * frac
        return rs_l, rs_r
    return left, right


def _read_mono_22k(path: Path) -> list[float]:
    """Compatibility helper returning mono floats at _MIX_RATE."""
    left, right = _read_stereo_48k(path)
    return [(l + r) * 0.5 for l, r in zip(left, right)]


_UNDER_SPEECH_DB = 10.0        # effects and music together stay this far below a line while it is spoken
_DUCK_RAMP_S = 0.15


def _under_speech(lines: list[tuple[int, list[float]]], total: int, voice: float, effects: tuple[list[float], float],
                  music: tuple[list[float], float], duck_to: float) -> tuple[Any, Any]:
    """(effects, music) gain per sample: lowered for the whole of each line, with soft edges, and as far as that line
    needs to be understood. Loud effects used to be 2 dB above the voice."""
    import array
    import math

    fx, mus = array.array("f", [1.0]) * total, array.array("f", [1.0]) * total
    ramp = int(_DUCK_RAMP_S * _MIX_RATE)

    def power(track: tuple[list[float], float], a: int, b: int) -> float:
        src, gain = track
        n = len(src)
        some = range(a, b, 4)                                # every fourth sample tells the level well enough
        return sum(src[i % n] ** 2 for i in some) * gain * gain / len(some) if n else 0.0

    for start, line in lines:
        loud = [k for k, v in enumerate(line) if abs(v) > 0.01]
        if not loud:
            continue
        a, b = start + loud[0], min(total, start + loud[-1] + 1)
        if b <= a:
            continue
        spoken = [line[k] ** 2 for k in loud]
        room = math.sqrt(sum(spoken) / len(spoken)) * voice * 10.0 ** (-_UNDER_SPEECH_DB / 20.0)
        under = math.sqrt(power(effects, a, b) * 0.75 ** 2 + power(music, a, b) * duck_to ** 2)
        more = min(1.0, room / under) if under > 0 else 1.0
        low_fx, low_mus = 0.75 * more, duck_to * more
        for i in range(max(0, a - ramp), min(total, b + ramp)):
            part = 1.0 - max(a - i, i - b + 1, 0) / ramp
            fx[i] = min(fx[i], 1.0 - (1.0 - low_fx) * part)
            mus[i] = min(mus[i], 1.0 - (1.0 - low_mus) * part)
    return fx, mus


def _mix_stems_to_wav(
    pd: Path,
    dlg_files: list[Path],
    out_wav: Path,
    *,
    dlg_db: float = 0.0,
    foley_db: float = -3.0,
    score_db: float = -6.0,
    ducking: bool = True,
    use_score: bool = True,
) -> int:
    """Mix dialogue (placed at exact rendered shot timecodes when a timeline exists) over stereo Foley & Score
    into a 48 kHz 16-bit Stereo WAV. Returns the length in stereo frames. use_score=False leaves the score out even
    when an earlier run's score_master.wav is still on disk (a film made without music)."""
    import array
    import wave

    timeline = _film_timeline(pd)
    scheduled = _schedule_dialogue_for_timeline(pd, dlg_files) if timeline else []

    if timeline:
        film_secs = sum(secs for _, secs in timeline)
    else:
        film_secs = sum(_shotlist_seconds(pd).values())
    film_len = int(round(film_secs * _MIX_RATE))

    import edl
    try:
        cut_gain = edl.gains(pd) if timeline else {}               # the timeline editor's volumes, on top of Step 22's
    except (edl.EditError, KeyError, TypeError, ValueError):
        cut_gain = {}
    cut_slots = _rendered_timeline_slots(pd) if cut_gain else []

    def _shot_gain(track: str, at: float) -> float:
        sl = next((x for x in reversed(cut_slots) if x["start"] <= at + 1e-6), None)
        return float((cut_gain.get(track) or {}).get(sl["shot_id"], 1.0)) if sl else 1.0

    # Build dialogue mono track (centered in stereo mix) at exact timecodes or sequential preview
    dlg_len_est = max(film_len, _MIX_RATE * 4)
    placed: list[tuple[int, list[float]]] = []
    if timeline and scheduled:
        cursor = 0
        gap_samples = int(_MIX_RATE * _MIX_DIALOGUE_GAP_S)
        for dlg_file, start_sec in scheduled:
            try:
                dl, dr = _read_stereo_48k(dlg_file)
                mono = [(l + r) * 0.5 for l, r in zip(dl, dr)]
            except Exception as e:
                log.debug("skipping dialogue file %s: %s", dlg_file.name, e)
                continue
            if not mono:
                continue
            louder = _shot_gain("voice", start_sec)
            if louder != 1.0:
                mono = [v * louder for v in mono]
            start_samp = max(int(round(start_sec * _MIX_RATE)), cursor)
            if film_len > 0 and start_samp >= film_len:
                continue  # never spill dialogue past the end of the rendered cut
            placed.append((start_samp, mono))
            cursor = start_samp + len(mono) + gap_samples
        max_end = max((s + len(m) for s, m in placed), default=0)
        dlg_track = [0.0] * min(max_end, film_len if film_len > 0 else max_end)
        for start_samp, mono in placed:
            end_samp = min(len(dlg_track), start_samp + len(mono))
            for k in range(end_samp - start_samp):
                dlg_track[start_samp + k] += mono[k]
    elif not timeline:
        dlg_track = []
        gap = [0.0] * int(_MIX_RATE * _MIX_DIALOGUE_GAP_S)
        for dlg_file in dlg_files:
            try:
                dl, dr = _read_stereo_48k(dlg_file)
                if dl:
                    placed.append((len(dlg_track), [(l + r) * 0.5 for l, r in zip(dl, dr)]))
                    dlg_track.extend(placed[-1][1])
                    dlg_track.extend(gap)
            except Exception as e:
                log.debug("skipping dialogue file %s: %s", dlg_file.name, e)
                continue
    else:
        dlg_track = []

    foley_dir = pd / "audio" / "foley"
    foley_file = foley_dir / "foley_master.wav"
    score_file = pd / "audio" / "score" / "score_master.wav"
    master_fol_l, master_fol_r = _read_stereo_48k(foley_file) if foley_file.is_file() else ([], [])
    score_l, score_r = _read_stereo_48k(score_file) if (use_score and score_file.is_file()) else ([], [])

    # Discover Step 17 per-scene custom SFX WAVs (audio/foley/scene_<id>.wav) keyed by normalized scene key
    scene_sfx_files: dict[str, Path] = {}
    if foley_dir.is_dir():
        for sf in sorted(foley_dir.glob("scene_*.wav")):
            if sf.stat().st_size > 100:
                sc_raw = sf.stem[len("scene_"):]
                scene_sfx_files[_norm_scene_key(sc_raw)] = sf

    if timeline and film_len > 0:
        total_len = film_len
    else:
        total_len = max(len(dlg_track), len(master_fol_l), len(score_l), dlg_len_est)
        total_len = min(total_len, _MIX_RATE * max(120, int(film_len / _MIX_RATE) + 2))

    # Sounds Pika made with a clip and the user kept (Step 19): they play during their shot in place of the Step 17 effects
    from studio_app import clip_sound
    own_sound = clip_sound.of_timeline(pd, timeline)

    # Build scene-aligned stereo foley bus when per-scene custom SFX exist and a timeline is present
    if timeline and (scene_sfx_files or own_sound or cut_gain) and total_len > 0:
        foley_l = [0.0] * total_len
        foley_r = [0.0] * total_len
        slots = _rendered_timeline_slots(pd)
        scene_audio_cache: dict[str, tuple[list[float], list[float]]] = {}
        for sl in slots:
            s0 = max(0, min(total_len, int(round(sl["start"] * _MIX_RATE))))
            s1 = max(s0, min(total_len, int(round(sl["end"] * _MIX_RATE))))
            sc_k = sl["scene_key"]
            loop_from = s0
            if sl["shot_id"] in own_sound:
                try:
                    own_l, own_r = _read_stereo_48k(own_sound[sl["shot_id"]])
                except Exception as e:
                    log.warning("Step 22: the kept sound of %s cannot be read: %s", sl["shot_id"], e)
                    own_l, own_r = [], []
                skip = int(round(sl["trim_in"] * _MIX_RATE))     # a clip trimmed at its start: its sound too
                own_l, own_r = own_l[skip:], own_r[skip:]
                if own_l:
                    n_own = min(len(own_l), s1 - s0)       # once, not looped: silence if the shot was made longer since
                    g_own = float((cut_gain.get("video") or {}).get(sl["shot_id"], 1.0))
                    foley_l[s0:s0 + n_own] = [v * g_own for v in own_l[:n_own]]
                    foley_r[s0:s0 + n_own] = [v * g_own for v in own_r[:n_own]]
                    continue
            g_fx = float((cut_gain.get("effects") or {}).get(sl["shot_id"], 1.0))
            if sc_k in scene_sfx_files:
                if sc_k not in scene_audio_cache:
                    try:
                        scene_audio_cache[sc_k] = _read_stereo_48k(scene_sfx_files[sc_k])
                    except Exception:
                        scene_audio_cache[sc_k] = ([], [])
                src_l, src_r = scene_audio_cache[sc_k]
            else:
                src_l, src_r = master_fol_l, master_fol_r
                if not scene_sfx_files:                    # the master runs on under the film, as it does without kept sounds
                    loop_from = 0
            if src_l:
                n_src = len(src_l)
                for idx_s in range(s0, s1):
                    si = (idx_s - loop_from) % n_src
                    foley_l[idx_s] = src_l[si] * g_fx
                    foley_r[idx_s] = src_r[si] * g_fx
    else:
        foley_l, foley_r = master_fol_l, master_fol_r

    g_dlg = 10.0 ** (dlg_db / 20.0)
    g_fol = 10.0 ** (foley_db / 20.0)
    g_sco = 10.0 ** (score_db / 20.0)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    pcm = array.array("h", [0]) * (total_len * 2)
    n_dlg = len(dlg_track)
    n_fol = len(foley_l)
    n_sco = len(score_l)
    duck_to = 10.0 ** (-cut_gain["duck_db"] / 20.0) if "duck_db" in cut_gain else 0.45
    music_gain = cut_gain.get("music") or {}
    spans = [(int(round(x["start"] * _MIX_RATE)), float(music_gain.get(x["shot_id"].split("-")[0], 1.0))) for x in cut_slots]
    span, g_mus = 0, 1.0
    low_fx, low_mus = _under_speech(placed if ducking else [], total_len, g_dlg, (foley_l, g_fol), (score_l, g_sco), duck_to)
    for i in range(total_len):
        while span < len(spans) and i >= spans[span][0]:
            g_mus = spans[span][1]
            span += 1
        d = dlg_track[i] * g_dlg if i < n_dlg else 0.0
        if n_fol:
            fi = i % n_fol
            fg = g_fol * low_fx[i]
            fl = foley_l[fi] * fg
            fr = foley_r[fi] * fg
        else:
            fl = fr = 0.0
        if n_sco:
            si = i % n_sco
            sg = g_sco * low_mus[i] * g_mus
            sl_v = score_l[si] * sg
            sr_v = score_r[si] * sg
        else:
            sl_v = sr_v = 0.0
        vl = d + fl + sl_v
        vr = d + fr + sr_v
        if vl > 0.96:
            vl = 0.96
        elif vl < -0.96:
            vl = -0.96
        if vr > 0.96:
            vr = 0.96
        elif vr < -0.96:
            vr = -0.96
        j = i * 2
        pcm[j] = int(vl * 32767)
        pcm[j + 1] = int(vr * 32767)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(_MIX_RATE)
        wf.writeframes(pcm.tobytes())
    return total_len


@route("POST", "/api/v2_audio_mix_render")
def _v2_audio_mix_render(r: Request):
    """Mix Dialogue + Foley + Score WAV stems into audio/mix/master_mix.wav using saved dB levels."""
    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    def level(name: str, key: str) -> Any:                 # what is not sent is the film's own setting
        return r.body[name] if name in r.body else film_settings.value(pd, key)

    dlg_db = float(level("dialogue_db", "mix.dialogue_db"))
    foley_db = float(level("foley_db", "mix.effects_db"))
    score_db = float(level("score_db", "mix.music_db"))
    ducking = bool(level("ducking", "mix.ducking"))
    lufs = float(level("lufs", "mix.loudness"))
    use_score = bool(r.body.get("score", True))        # false: no background music, whatever score file is on disk

    # Save mix settings
    pp_path = pd / "postprod_v2.json"
    cur: dict[str, Any] = {}
    if pp_path.is_file():
        try:
            cur = json.loads(pp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            cur = {}
    cur["mix"] = {"dialogue_db": dlg_db, "foley_db": foley_db, "score_db": score_db, "ducking": ducking, "lufs": int(lufs),
                  "score": use_score}
    pp_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    film_settings.settle(pd)

    dlg_files = _mix_dialogue_files(pd)
    foley_dir = pd / "audio" / "foley"
    foley_file = foley_dir / "foley_master.wav"
    has_scene_foley = foley_dir.is_dir() and any(p.stat().st_size > 100 for p in foley_dir.glob("scene_*.wav"))
    from studio_app import clip_sound
    kept = clip_sound.of_timeline(pd, _film_timeline(pd))
    has_foley = foley_file.is_file() or has_scene_foley or bool(kept)
    score_file = pd / "audio" / "score" / "score_master.wav"
    if not dlg_files and not has_foley and not (use_score and score_file.is_file()):
        raise PlanError("No audio tracks found yet. Render at least one Dialogue line (Step 16) or Score/Foley track (Step 17) first.")

    out_dir = pd / "audio" / "mix"
    out_wav = out_dir / "master_mix.wav"
    total_len = _mix_stems_to_wav(pd, dlg_files, out_wav, dlg_db=dlg_db, foley_db=foley_db, score_db=score_db, ducking=ducking,
                                  use_score=use_score)

    lufs_info: dict[str, Any] = {}
    if bool(r.body.get("normalize_lufs", False)):
        import audio_first_clock
        target_lufs = lufs
        norm_tmp = out_dir / "master_mix_norm.wav"
        norm_res = audio_first_clock.normalize_to_lufs(out_wav, norm_tmp, target_lufs=target_lufs)
        if norm_res.get("ok") and norm_tmp.is_file():
            norm_tmp.replace(out_wav)
            lufs_info = {
                "normalized": True,
                "target_lufs": target_lufs,
                "before_lufs": norm_res.get("before_lufs"),
                "after_lufs": norm_res.get("after_lufs"),
                "true_peak_db": norm_res.get("after_true_peak_db"),
            }

    return {
        "status": "ok",
        "audio_url": f"/file/{slug}/audio/mix/master_mix.wav",
        "duration_sec": round(total_len / float(_MIX_RATE), 1),
        "sample_rate": _MIX_RATE,
        "channels": 2,
        "stems": {"dialogue_files": len(dlg_files), "foley": has_foley, "scene_foley": has_scene_foley, "clip_sounds": sorted(kept), "score": score_file.is_file()},
        "lufs_master": lufs_info,
    }


_EXPORT_SETTINGS = {"crossfade": "export.crossfade", "burn_captions": "export.captions", "caption_style": "export.caption_style",
                    "silence_cut": "export.cut_silence", "filler_cut": "export.cut_fillers", "auto_reframe": "export.reframe"}


def _export_settings(pd: Path, body: dict[str, Any]) -> None:
    """The export choices: one that was sent is kept as the film's setting, one that was not is taken from it (Make Full
    Film sends none, and used to leave out the captions the user had chosen)."""
    for field, key in _EXPORT_SETTINGS.items():
        if field not in body:
            body[field] = film_settings.value(pd, key)
        elif film_settings.store_file(pd) and body[field] != film_settings.value(pd, key):
            film_settings.put(pd, key, body[field])


@route("POST", "/api/v2_export_make")
def _v2_export_make(r: Request):
    """Generate dynamic deliverables for the active book: fountain screenplay, EDL, WAV stems ZIP, or assembled MP4."""
    import zipfile

    slug = str(r.body.get("project") or "").strip()
    target = str(r.body.get("target") or "").strip().lower()
    if not slug or not target:
        raise PlanError("project and target are required")
    pd = pdir(slug, "book")
    _export_settings(pd, r.body)
    exp_dir = pd / "exports"
    exp_dir.mkdir(parents=True, exist_ok=True)

    if target == "fountain":
        sp_dir = pd / "screenplay"
        lines = [f"Title: {slug.replace('_', ' ').title()}", "Credit: Adapted by Pistachio's Studio", ""]
        if sp_dir.is_dir():
            for sf in sorted(sp_dir.glob("scene-*.json")):
                try:
                    sc = json.loads(sf.read_text(encoding="utf-8")) or {}
                except Exception as e:
                    log.debug("skipping unreadable scene %s: %s", sf.name, e)
                    continue
                if sc.get("heading"):
                    lines.append(str(sc["heading"]).upper())
                    lines.append("")
                for el in sc.get("elements") or []:
                    if not isinstance(el, dict):
                        continue
                    if el.get("type") == "dialogue":
                        lines.append(str(el.get("character") or "SPEAKER").upper())
                        if el.get("note"):
                            lines.append(f"({el['note']})")
                        lines.append(str(el.get("text") or ""))
                        lines.append("")
                    elif el.get("text"):
                        lines.append(str(el["text"]))
                        lines.append("")
        out = exp_dir / f"{slug}.fountain"
        out.write_text("\n".join(lines), encoding="utf-8")
        return {"status": "ok", "target": target, "download_url": f"/download/{slug}/exports/{slug}.fountain"}

    if target == "edl":
        def _tc(s: float) -> str:
            f = int(round(s * 24))
            return f"{f // 86400:02d}:{f // 1440 % 60:02d}:{f // 24 % 60:02d}:{f % 24:02d}"

        edl_lines = [f"TITLE: {slug.upper()}", "FCM: NON-DROP FRAME", ""]
        planned = _shotlist_seconds(pd)
        cur_sec = 0.0
        for idx, c in enumerate(_the_cut(pd, planned) or [{"shot": s, "seconds": n, "trim_in": 0.0, "fade": 0.0} for s, n in planned.items()], start=1):
            dur, t_in = c["seconds"] - c["fade"], c["trim_in"]
            edl_lines.append(f"{idx:03d}  AX       V     C        {_tc(t_in)} {_tc(t_in + dur)} {_tc(cur_sec)} {_tc(cur_sec + dur)}")
            edl_lines.append(f"* FROM CLIP NAME: {c['shot']}")
            cur_sec += dur
        out = exp_dir / "timeline.edl"
        out.write_text("\n".join(edl_lines), encoding="utf-8")
        return {"status": "ok", "target": target, "download_url": f"/download/{slug}/exports/timeline.edl"}

    if target in ("otio", "kdenlive"):
        import external_tools

        res = external_tools.export_otio_and_kdenlive(pd, slug)
        chosen = res["kdenlive_path"] if target == "kdenlive" else res["otio_path"]
        return {
            "status": "ok",
            "target": target,
            "clips": res["clip_count"],
            "used_otio_lib": res["used_otio_lib"],
            "download_url": f"/download/{slug}/exports/{chosen.name}",
            "otio_url": f"/download/{slug}/exports/{res['otio_path'].name}",
            "kdenlive_url": f"/download/{slug}/exports/{res['kdenlive_path'].name}",
        }

    if target == "stems_zip":
        out = exp_dir / "audio_stems.zip"
        # name in the ZIP -> file. Each step keeps its own folder now (step_layout), so audio/ alone misses them.
        wavs: dict[str, Path] = {}
        for sub, folder in (("", pd / "audio"), *((f"{x}/", pd / "audio" / x) for x in ("dialogue", "score", "foley", "sfx", "mix"))):
            for w in sorted(folder.rglob("*.wav")) if folder.is_dir() else []:
                wavs.setdefault(sub + w.relative_to(folder).as_posix(), w)
        from studio_app import clip_sound
        kept = clip_sound.of_timeline(pd, _film_timeline(pd))
        if not wavs and not kept:
            raise PlanError("No rendered WAV stems found yet. Render dialogue (Step 16) or Score/Foley (Step 17) first.")
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, w in wavs.items():
                zf.write(w, arcname=name)
            for w in kept.values():
                zf.write(w, arcname=f"clip_sound/{w.name}")
        return {"status": "ok", "target": target, "files": len(wavs) + len(kept), "download_url": f"/download/{slug}/exports/audio_stems.zip"}

    if target in ("master_mp4", "shorts_9x16"):
        from . import film_assembly, pipeline_engines, render_jobs

        if r.body.get("async"):
            body = {k: v for k, v in r.body.items() if k != "async"}
            return render_jobs.submit_render_job(f"film:{slug}", lambda: _v2_export_make(Request(query=r.query, body=body)))
        runtime = str(r.body.get("runtime") or "ffmpeg").strip().lower()
        if runtime not in film_assembly.RUNTIMES:
            raise PlanError("unknown runtime: pick FFmpeg, Remotion, HyperFrames or Blender")
        try:
            crossfade = max(0.0, min(film_assembly.MAX_CROSSFADE, float(r.body.get("crossfade") or 0)))
        except (TypeError, ValueError) as e:
            raise PlanError("the crossfade must be a number of seconds") from e
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise PlanError("ffmpeg is required to assemble MP4 video cuts.")
        films_dir = pd / "films"
        films_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = films_dir / ("shorts_9x16.mp4" if target == "shorts_9x16" else "master_cut.mp4")

        mix_wav = pd / "audio" / "mix" / "master_mix.wav"
        film = _film_cut(pd)
        timeline = [(c["path"], c["seconds"]) for c in film]
        as_cut = {"starts": [c["trim_in"] for c in film], "fades": [c["fade"] for c in film]}
        if not timeline:
            raise PlanError("No video clips (Step 19) or storyboard keyframes (Step 18) rendered yet to assemble.")

        # Every input is normalised to one size, frame rate and pixel format before the concat filter: the concat
        # demuxer used before broke on mixed Wan (832x480 @ 16 fps) and animatic (1280x720 @ 24 fps) clips.
        # Step 20's 4K target makes a 4K film; its other choices make a 1080p one.
        width, height = (3840, 2160) if pipeline_engines.polish_wanted(pd)["target"] == "4k" else (1920, 1080)
        # pixel art keeps its hard edges here too (Step 20 did, and then the join blurred them)
        sharp = ":flags=neighbor" if pipeline_engines.scale_flags(pd) == "neighbor" else ""
        if target == "shorts_9x16":
            width, height = height, width
            norm = f"scale={width}:{height}:force_original_aspect_ratio=increase{sharp},crop={width}:{height}"
        else:
            norm = f"scale={width}:{height}:force_original_aspect_ratio=decrease{sharp},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        # FFmpeg runs in the project folder and names its files from there: a long film's full paths alone
        # would pass the Windows command limit (32,767 characters).
        def _arg(p: Path) -> str:
            try:
                return p.resolve().relative_to(pd.resolve()).as_posix()
            except ValueError:
                return str(p)

        cmd = [ffmpeg, "-y", "-v", "error"]
        chains: list[str] = []
        for idx, (path, secs) in enumerate(timeline):
            if path.suffix.lower() == ".png":
                cmd.extend(["-loop", "1", "-t", f"{secs:.3f}", "-i", _arg(path)])
                trim = ""
            else:
                cmd.extend(["-i", _arg(path)])
                # Hold each clip to its planned length (Wan rounds up to 4n+1 frames; older takes ran 4 s) so the
                # cut keeps the Step 14 / Step 21 timecodes and stays in step with the score.
                trim = f"trim=duration={secs:.3f},setpts=PTS-STARTPTS,"
            chains.append(f"[{idx}:v]{trim}{norm},fps=24,setsar=1,{film_assembly.COLOUR}[v{idx}]")
        n = len(timeline)
        has_mix = mix_wav.is_file()
        if has_mix:
            cmd.extend(["-i", _arg(mix_wav)])  # every input must precede the filter graph and output options
        graph = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vout]"
        graph_file = films_dir / f".graph_{out_mp4.stem}.txt"
        if len(graph) > GRAPH_INLINE_MAX:  # a long film's graph is read from a file (FFmpeg 7 and newer), as film_assembly does
            graph_file.write_text(graph, encoding="utf-8")
            cmd.extend(["-/filter_complex", _arg(graph_file)])
        else:
            cmd.extend(["-filter_complex", graph])
        cmd.extend(["-map", "[vout]"])
        if has_mix:
            # Pad the mix with silence so the picture, not the audio, decides where the film ends.
            cmd.extend(["-map", f"{n}:a:0", "-af", "apad", "-shortest", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k"])
        tmp_mp4 = films_dir / f".tmp_{out_mp4.name}"
        cmd.extend(["-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-r", "24", "-movflags", "+faststart", _arg(tmp_mp4)])
        try:
            if runtime != "ffmpeg" or crossfade or any(as_cut["starts"]) or any(as_cut["fades"]):
                film_assembly.assemble(runtime, timeline, tmp_mp4, size=(width, height), norm=norm, crossfade=crossfade,
                                       mix=mix_wav if has_mix else None, **as_cut)
            else:
                try:
                    proc = subprocess.run(cmd, cwd=pd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                          timeout=1800 if height <= 1920 and width <= 1920 else 7200)
                except OSError as e:                       # e.g. WinError 206: the command is still too long for Windows
                    raise PlanError(f"FFmpeg could not be started for the film ({n} clips): {e}") from e
                if proc.returncode != 0:
                    raise PlanError(f"Assembling the film failed: {proc.stderr[-300:]}")
            if tmp_mp4.is_file() and tmp_mp4.stat().st_size > 0:
                tmp_mp4.replace(out_mp4)
        finally:
            tmp_mp4.unlink(missing_ok=True)
            graph_file.unlink(missing_ok=True)

        import post_tools
        if target == "shorts_9x16" and bool(r.body.get("auto_reframe")):
            master_cand = films_dir / "master_cut.mp4"
            if master_cand.is_file():
                rf_res = post_tools.auto_reframe({"input_path": str(master_cand), "output_path": str(out_mp4), "target_aspect": "portrait",
                                                   "target_width": width, "target_height": height})
                if not rf_res.get("success", False):
                    log.debug("auto_reframe fallback: %s", rf_res.get("error"))

        # Each jump cut keeps only some ranges of the film; captions timed on the uncut mix are moved onto them.
        kept_passes: list[list[dict[str, float]]] = []
        if bool(r.body.get("silence_cut")) and out_mp4.is_file():
            sc_tmp = films_dir / f".tmp_sc_{out_mp4.name}"
            sc_res = post_tools.silence_cutter({"input_path": str(out_mp4), "output_path": str(sc_tmp), "mode": "remove"})
            if sc_res.get("success") and sc_tmp.is_file() and sc_tmp.stat().st_size > 0:
                sc_tmp.replace(out_mp4)
                kept_passes.append(sc_res.get("speech_segments") or [])
            else:
                sc_tmp.unlink(missing_ok=True)

        fillers_removed = 0
        if bool(r.body.get("filler_cut")) and out_mp4.is_file():
            fc_tmp = films_dir / f".tmp_fc_{out_mp4.name}"
            fc_res = post_tools.filler_cutter({
                "input_path": str(out_mp4), "output_path": str(fc_tmp), "mode": "remove",
                "language": str(r.body.get("filler_language") or "en"),
            })
            if fc_res.get("success") and fc_tmp.is_file() and fc_tmp.stat().st_size > 0:
                fc_tmp.replace(out_mp4)
                kept_passes.append(fc_res.get("speech_segments") or [])
                fillers_removed = int(fc_res.get("cut_count") or 0)
            else:
                fc_tmp.unlink(missing_ok=True)
                if not fc_res.get("success"):
                    log.warning("filler cut skipped for %s: %s", slug, fc_res.get("error"))

        captions_burned = 0
        caption_style = str(r.body.get("caption_style") or "safe")
        if bool(r.body.get("burn_captions")) and out_mp4.is_file():
            import audio_first_clock
            clock_json = pd / "exports" / "captions" / "audio_first_clock.json"
            if clock_json.is_file():
                try:
                    cues = (json.loads(clock_json.read_text(encoding="utf-8")) or {}).get("cues") or []
                except Exception:
                    cues = []
            else:
                cues = audio_first_clock.build_audio_first_clock(slug, pd, use_whisper=False).get("cues") or []
            for kept in kept_passes:
                if kept:
                    cues = audio_first_clock.remap_cues_to_kept(cues, kept)
            if cues:
                cap_tmp = films_dir / f".tmp_cap_{out_mp4.name}"
                burn_res = audio_first_clock.burn_safe_captions_mp4(
                    out_mp4, cap_tmp, cues, is_vertical=(target == "shorts_9x16"), style=caption_style,
                )
                if burn_res.get("ok") and cap_tmp.is_file() and cap_tmp.stat().st_size > 0:
                    cap_tmp.replace(out_mp4)
                    captions_burned = int(burn_res.get("cues_burned") or len(cues))
                else:
                    cap_tmp.unlink(missing_ok=True)

        return {
            "status": "ok",
            "target": target,
            "captions_burned": captions_burned,
            "caption_style": caption_style if captions_burned else "",
            "fillers_removed": fillers_removed,
            "video_url": f"/file/{slug}/films/{out_mp4.name}",
            "download_url": f"/download/{slug}/films/{out_mp4.name}",
        }

    if target == "pitch_pptx":
        import studio_exports_office
        return studio_exports_office.export_pitch_deck_pptx(slug, pd)

    if target == "prod_xlsx":
        import studio_exports_office
        return studio_exports_office.export_production_sheet_xlsx(slug, pd)

    raise PlanError(f"Unknown export target: {target}")


def _deterministic_video_seed(
    prompt: str,
    ref_images: list[Path] | None = None,
    *,
    duration: float = 4.0,
    extra: str = "",
) -> int:
    """Compute a reproducible 31-bit seed for video synthesis from prompt, reference image bytes, and duration."""
    import hashlib

    ref_digests: list[str] = []
    for rp in (ref_images or []):
        if rp and rp.is_file():
            try:
                ref_digests.append(hashlib.sha256(rp.read_bytes()).hexdigest()[:16])
            except OSError:
                ref_digests.append(str(rp))
    blob = json.dumps(
        {
            "prompt": str(prompt or "").strip(),
            "duration": float(duration),
            "refs": ref_digests,
            "extra": extra,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    h = hashlib.sha256(blob.encode("utf-8", errors="ignore")).digest()
    return (int.from_bytes(h[:4], "little") % 2_000_000_000) + 1


def _move_runner_clip(res: Any, out_mp4: Path) -> bool:
    """Move a runner's self-named output clip to `out_mp4`. True when `out_mp4` now holds that clip."""
    src = Path(str((res or {}).get("output_path") or "")) if isinstance(res, dict) else Path("")
    if src.suffix.lower() != ".mp4" or not src.is_file():
        return False
    if src.resolve() != out_mp4.resolve():
        src.replace(out_mp4)
    return out_mp4.is_file()


_WGP_LEFTOVER_RE = re.compile(r"_seed\d+", re.I)


def _sweep_wan2gp_leftovers(vid_dir: Path) -> int:
    """Delete Wan2GP's self-named `*_seed<N>*.mp4` copies left beside the shot clips (`S001-01.mp4`) by older
    renders; they doubled the disk use of every project. Shot clips themselves never carry `_seed`."""
    removed = 0
    with contextlib.suppress(OSError):
        for p in vid_dir.glob("*.mp4"):
            if _WGP_LEFTOVER_RE.search(p.stem):
                with contextlib.suppress(OSError):
                    p.unlink()
                    removed += 1
    return removed


def _run_wan2gp_clip(wgp: Any, spec: dict[str, Any], out_mp4: Path, on_progress: Any = None) -> bool:
    """Run Wan2GP into a private temp folder beside `out_mp4`, move its final clip to `out_mp4` and remove the
    folder, so no `*_seed*.mp4` intermediates are left next to the shot clips."""
    tmp_dir = out_mp4.parent / f".wgp_{out_mp4.stem}_{os.getpid()}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        res = wgp.run({**spec, "output_dir": str(tmp_dir)}, on_progress=on_progress)
        return _move_runner_clip(res, out_mp4)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _hero_prop_motion_clause(pd: Path, text: str, *, limit: int = 2) -> tuple[str, list[str]]:
    """The Step 10 hero props a shot's motion prompt names, as one short continuity clause for Step 19.

    Image-to-video takes only the keyframe as a picture, so the locked prop look rides in the prompt instead: a shot that
    says "the watch" gets "the watch is the Pocket Watch: ornate brass, period-accurate ..." and Wan stops turning it into
    a modern wristwatch mid-clip. Returns (clause, prop names); ('', []) when none match."""
    doc: dict[str, Any] = {}
    p = pd / "props_backdrops.json"
    if p.is_file():
        try:
            doc = json.loads(p.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            doc = {}
    low = f" {str(text or '').lower()} "
    items = [it for it in (doc.get("items") or []) if isinstance(it, dict) and str(it.get("kind") or "prop") == "prop"]
    heads: dict[str, int] = {}
    for it in items:
        words = re.findall(r"[a-z0-9]+", str(it.get("name") or "").lower())
        if words:
            heads[words[-1]] = heads.get(words[-1], 0) + 1
    clauses: list[str] = []
    names: list[str] = []
    for it in items:
        name = str(it.get("name") or "").strip()
        words = re.findall(r"[a-z0-9]+", name.lower())
        if not words:
            continue
        full_hit = re.search(rf"\b{re.escape(' '.join(words))}\b", low)
        head_hit = len(words[-1]) >= 3 and heads.get(words[-1]) == 1 and re.search(rf"\b{re.escape(words[-1])}e?s?\b", low)
        if not (full_hit or head_hit):
            continue
        desc = re.sub(r"^\s*hero story prop:\s*", "", str(it.get("prompt") or ""), flags=re.I)
        desc = re.sub(r",?\s*clean neutral framing with no people or characters", "", desc, flags=re.I)
        desc = re.sub(r"\s{2,}", " ", desc).strip(" ,.")
        if desc.lower().startswith(name.lower()):
            desc = desc[len(name):].strip(" ,.:-")
        clauses.append(f"the {words[-1]} stays the same {name}" + (f" ({desc})" if desc and desc.lower() != name.lower() else "")
                       + ", unchanged in shape and design for the whole clip")
        names.append(name)
        if len(names) >= limit:
            break
    return ("Prop continuity: " + "; ".join(clauses) + ".") if clauses else "", names


def _strip_negated_terms(prompt: str, negative: str) -> tuple[str, list[str]]:
    """Remove words the person put in the negative motion prompt from the positive one.

    Distilled 4-step Lightning models run at CFG ~1, where the negative prompt has little pull: the only reliable
    way to keep 'wings' out of a shot is not to say 'wings' (or 'angelic', 'feathered') in the positive prompt."""
    removed: list[str] = []
    txt = str(prompt or "")
    for term in [t.strip() for t in str(negative or "").split(",") if t.strip()]:
        words = term.split()
        if len(words) == 1:
            stem = term.lower()
            if len(stem) > 4 and stem.endswith("s"):
                stem = stem[:-1]
            if len(stem) < 3:
                continue
            pat = re.compile(rf"\b{re.escape(stem)}\w*\b", re.I)
        else:
            pat = re.compile(rf"\b{re.escape(term)}\b", re.I)
        if pat.search(txt):
            removed.append(term)
            txt = pat.sub("", txt)
    if removed:
        txt = re.sub(r"\b(?:with|and|of|a|an|the)\s+(?=[,.;:]|$)", "", txt, flags=re.I)
        txt = re.sub(r"\s*([,;:])\s*(?:[,;:]\s*)+", r"\1 ", txt)
        txt = re.sub(r"\s+([,.;:])", r"\1", txt)
        txt = re.sub(r"\b([Aa])n\s+(?=[b-df-hj-np-tv-z])", r"\1 ", txt)   # "An angelic woman" -> "A woman"
        txt = re.sub(r"\s{2,}", " ", txt).strip(" ,;:-")
    return txt, removed


def _shotlist_seconds(pd: Path) -> dict[str, float]:
    """Planned on-screen seconds per shot id (`S001-01`) from Step 14 `shots/shotlist.json`."""
    out: dict[str, float] = {}
    sl_path = pd / "shots" / "shotlist.json"
    try:
        sl = json.loads(sl_path.read_text(encoding="utf-8")) if sl_path.is_file() else {}
    except (OSError, ValueError):
        return out
    for sc in (sl.get("scenes") or []) if isinstance(sl, dict) else []:
        if not isinstance(sc, dict):
            continue
        sc_id = str(sc.get("id") or "")
        for idx, sh in enumerate(sc.get("shots") or [], start=1):
            if not isinstance(sh, dict):
                continue
            try:
                secs = float(sh.get("seconds") or 0)
                n = int(sh.get("n") or idx)
            except (TypeError, ValueError):
                continue
            if secs > 0 and sc_id:
                out[f"{sc_id}-{n:02d}"] = secs
    # a shot lasts at least as long as the lines recorded for it (Gemini C4: a 3-second shot with a 4-second line cut
    # the line off or let it run over the next shot)
    for sid, need in _spoken_seconds(pd).items():
        if sid in out and need > out[sid]:
            out[sid] = round(need, 2)
    return out


LINE_TAIL = 0.35          # seconds a shot runs on after its last recorded line


def _spoken_seconds(pd: Path) -> dict[str, float]:
    """{shot id: seconds its recorded lines need}: the Step 16 WAVs of each shot (dialogue_record), one after the other,
    and LINE_TAIL after the last."""
    import wave

    from studio_app import dialogue_record

    out: dict[str, float] = {}
    d_dir = pd / "audio" / "dialogue"
    for lid, rec in dialogue_record.load(pd).items():
        shot = str((rec or {}).get("shot") or "").upper()
        wav_p = d_dir / f"{lid}.wav"
        if not shot or not wav_p.is_file():
            continue
        try:
            with wave.open(str(wav_p), "rb") as w:
                secs = w.getnframes() / float(w.getframerate() or 1)
        except (OSError, EOFError, wave.Error):
            continue
        out[shot] = out.get(shot, LINE_TAIL) + secs
    return out


_SHOT_ID_RE = re.compile(r"^S\d+-\d+$", re.IGNORECASE)


def _film_timeline(pd: Path) -> list[tuple[Path, float]]:
    """The film's shots in the order of the Step 21 cut: `(media, seconds on screen)`; see _film_cut."""
    return [(c["path"], c["seconds"]) for c in _film_cut(pd)]


_PREVIEW = threading.local()          # .cut: the shots the preview film (preview_film.py) lays its sound on, in its own thread


def _film_cut(pd: Path) -> list[dict[str, Any]]:
    """The film as it is cut: {"path", "seconds", "trim_in", "fade"} per clip, its Step 19 clip when rendered, else its
    Step 18 keyframe held for the time. The order, lengths, trims, splits, deleted shots and dissolves are those of the
    timeline editor's current cut (edl.film_cut; the film used to ignore it); without one, the shots in Step 14 order.
    `seconds` run until the next clip starts, `fade` is how long this clip still lies under the next one. Files that are
    not `<shot id>.mp4/.png` are ignored."""
    if getattr(_PREVIEW, "cut", None):
        return [dict(c) for c in _PREVIEW.cut]
    clips: dict[str, Path] = {}
    for vdir in (pd / "videos" / "gemini_omni_12_flash", pd / "videos"):  # cloud takes win over local ones
        if vdir.is_dir():
            for v in sorted(vdir.glob("*.mp4")):
                if _SHOT_ID_RE.match(v.stem) and v.stat().st_size > 100:
                    clips.setdefault(v.stem.upper(), v)
    stills: dict[str, Path] = {}
    kf_dir = pd / "keyframes"
    if kf_dir.is_dir():
        for k in sorted(kf_dir.glob("*.png")):
            if _SHOT_ID_RE.match(k.stem) and k.stat().st_size > 100:
                stills[k.stem.upper()] = k
    planned = _shotlist_seconds(pd)
    cut = _the_cut(pd, planned) if planned else None
    if cut is None:
        cut = [{"shot": sid, "seconds": planned.get(sid, 3.0), "trim_in": 0.0, "fade": 0.0}
               for sid in list(planned) or sorted(set(clips) | set(stills))]
    media = {**stills, **clips}
    out = [{**c, "path": media[c["shot"]]} for c in cut if c["shot"] in media]
    for c, nxt in zip(out, [*out[1:], None]):
        c["fade"] = min(c["fade"], c["seconds"] / 2, nxt["seconds"] / 2) if nxt else 0.0
    for c in out:
        c["seconds"] = round(c["seconds"] - c["fade"], 3)
    return out


def _the_cut(pd: Path, planned: dict[str, float]) -> list[dict[str, Any]] | None:
    """The timeline editor's current cut, or None when there is none (or it cannot be used: the shot list is then the cut)."""
    import edl
    try:
        return edl.film_cut(pd, planned)
    except (edl.EditError, KeyError, TypeError, ValueError) as e:
        log.warning("the cut of %s cannot be used, the film follows the shot list: %s", pd.name, e)
        return None


_WAN_TECH_PHRASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcamera\s+pushes\s+in\b", re.I), "slowly moving closer"),
    (re.compile(r"\bcamera\s+pulls\s+back\b", re.I), "slowly pulling back"),
    (re.compile(r"\bcamera\s+pans\s+(left|right|across|slowly)\b", re.I), r"view gliding \1"),
    (re.compile(r"\bcamera\s+pans\b", re.I), "view gliding smoothly"),
    (re.compile(r"\bcamera\s+tilts\s+(up|down)\b", re.I), r"view tilting \1"),
    (re.compile(r"\bcamera\s+tilts\b", re.I), "view gently tilting"),
    (re.compile(r"\bcamera\s+(?:holds?\s+steady|is\s+locked|stays?\s+still|static)\b", re.I), "steady locked framing"),
    (re.compile(r"\bcamera\s+tracks?\b", re.I), "smoothly following"),
    (re.compile(r"\bcamera\s+follows?\b", re.I), "smoothly following"),
    (re.compile(r"\b(?:tracking|dolly|crane|handheld|establishing|cinematic|medium|wide|close[\s-]*up)\s+shots?\b", re.I), "continuous motion"),
)

_WAN_STRIP_TOKENS_RE = re.compile(
    r"\b(?:S\d{2,4}(?:-\d{1,3})?|scene\s*\d+|shot\s*\d+|shots?|camera|cameras|dslr|tripod|gimbal|dolly|crane|"
    r"(?:\d{2,3}\s*mm\s+|(?:wide|wide-angle|long|telephoto|macro|zoom|prime|anamorphic|fisheye|portrait)[\s-]+)lens(?:es)?|"
    r"\d{2,3}\s*mm|WS|MLS|MS|MCU|CU|ECU|LS|ELS|OTS|POV|TWO-SHOT)\b",
    re.I,
)
# a bare "lens" is a thing in the story (the robot's "single optical lens", the lighthouse's "Fresnel lens"): kept.
# Stripped, the robot lost its one eye and the video model gave it a pair of binocular eyes (robot short)


# The whole negated clause, to the end of its sentence: stopping at the first comma turned "no other people, animals or
# objects enter, appear or vanish. No text, signs or watermarks." into "animals or objects enter, appear or vanish.
# , signs or watermarks." — the opposite instruction (Hollywood test: a grey panel and lettering grew in the clip).
_MOTION_NEGATION_TRAP_RE = re.compile(
    r"(?:,\s*|;\s*|\b)(?:with\s+)?(?:no|without|never\s+(?:add|show|draw|grow)|zero)\s+"
    r"([a-z][^.;!\n—–]{1,140}?)(?=[.;!\n—–]|$)",
    re.I,
)


def _extract_negations_from_motion_prompt(prompt: str) -> tuple[str, str]:
    """Strip positive-prompt negation traps (e.g. 'no wings', 'without extra people') from Wan2GP motion prompts
    and move those nouns cleanly into the separate negative_prompt so 4-step models don't draw them."""
    extracted: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        clause = m.group(1)
        head, sep, rest = clause.partition(",")
        if sep and not re.search(r"\b(?:or|nor|and)\b", rest, re.I):
            # not a list ("no wings, flowing tail visible"): only the first part is negated; the rest stays
            phrase = " ".join(head.split()).strip(" ,.;:-")
            if phrase:
                extracted.append(phrase)
            return ", " + rest.strip()
        phrase = " ".join(clause.split()).strip(" ,.;:-")
        if phrase and phrase.lower() not in ("vertical bounce", "bounce", "jumping", "lifting", "reversing", "text", "sound", "cuts"):
            extracted.append(phrase)
        elif phrase:
            extracted.append(phrase)
        return ""

    cleaned = str(prompt or "")
    for _ in range(6):                     # a kept remainder may hold the next negation ("no wings, without extras")
        nxt = _MOTION_NEGATION_TRAP_RE.sub(_repl, cleaned)
        if nxt == cleaned:
            break
        cleaned = nxt
    cleaned = re.sub(r"([.!?])\s*[—–]\s*", r"\1 ", cleaned)              # "No smile—determined." -> ". determined."
    cleaned = re.sub(r"\s+([.;:,!?])", r"\1", cleaned)                  # "grounded ." -> "grounded."
    cleaned = re.sub(r"([.!?])(?:\s*[.;,])+", r"\1", cleaned)            # "once. ." / "once.;" -> "once."
    cleaned = re.sub(r"([.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), cleaned)
    cleaned = re.sub(r"\s*([,;:])\s*(?:[,;:]\s*)+", r"\1 ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;:-")
    return cleaned, _dedupe_csv(", ".join(extracted))


def _build_motion_negative_prompt(prompt: str, user_neg: str = "", extracted_neg: str = "") -> str:
    """Assemble a clean negative motion prompt for Wan2GP / WanDiffusers, adding targeted physics & anti-hallucination guards."""
    parts = [user_neg, extracted_neg]
    low = f"{prompt} {user_neg}".lower()
    if re.search(r"\b(?:train|locomotive|steam\s+engine|railcar|tram|trolley)\b", low):
        parts.append("jumping train, bouncing train, train lifting off tracks, flying train, oscillating back and forth, reversing direction")
    if re.search(r"\b(?:clock|watch|pocket\s+watch|cylinder|box|desk|lamp|doorway)\b", low):
        parts.append("man emerging from clock, person coming out of object, morphing object into person, unexpected figure appearing")
    parts.append("morphing, deformed fingers, extra limbs, gibberish text, watermark, glitch streaks")
    return _dedupe_csv(", ".join(p for p in parts if p))


# Framing words a sentence still needs, said without "shot" or a code ("tightens from MS to near-CU over the shot's
# duration" was cut to "tightens from to near- over the 's duration").
_WAN_FRAMING_WORDS: tuple[tuple[re.Pattern[str], str], ...] = (
    # reword, never delete: stripping "camera" and "shot" left "One continuous locked- ." and "a 12-second
    # Pixar-Disney Storybook 3D ." in the Diner test's prompts
    (re.compile(r"\b(continuous|single|one|unbroken)\s+locked[- ](?:off[- ])?camera\s+shot\b", re.I),
     r"\1 take with steady locked framing"),
    (re.compile(r"\blocked[- ](?:off[- ])?camera\b", re.I), "steady locked framing"),
    (re.compile(r"\bshot'?s\b(?=\s+(?:duration|length|end|start|beginning))", re.I), "clip's"),
    (re.compile(r"\b(continuous|single|one|unbroken)\s+shot\b", re.I), r"\1 take"),
    (re.compile(r"\bTWO[\s-]SHOT\b", re.I), "two-person framing"),
    (re.compile(r"\bECU\b"), "extreme close-up"),
    (re.compile(r"\bMCU\b"), "medium close-up"),
    (re.compile(r"\bCU\b"), "close-up"),
    (re.compile(r"\bMLS\b"), "knee-up framing"),
    (re.compile(r"\bMS\b"), "waist-up framing"),
    (re.compile(r"\bELS\b"), "very wide framing"),
    (re.compile(r"\b(?:LS|WS)\b"), "wide framing"),
    (re.compile(r"\bOTS\b"), "over-the-shoulder framing"),
    (re.compile(r"\bPOV\b"), "first-person view"),
    (re.compile(r"\bnear-\s*close-up\b", re.I), "near close-up"),
    (re.compile(r"\bcamera\s+(move|movement)\b", re.I), r"\1"),
    (re.compile(r"\bshot\b(?!\s*\d)", re.I), "clip"),
    (re.compile(r"\bshots\b", re.I), "clips"),
)


def _sanitize_wan2gp_motion_prompt(prompt: str) -> str:
    """Strip technical production tokens (S001, 'shot', 'camera', lens sizes, framing codes) from local Wan2GP
    motion prompts so 4-step Lightning models don't hallucinate guns ('shot'), blowtorches, or DSLR cameras."""
    txt = str(prompt or "").strip()
    if not txt:
        return "Subtle natural movement, gentle atmospheric motion, steady locked framing."
    for pat, repl in _WAN_TECH_PHRASES:
        txt = pat.sub(repl, txt)
    for pat, repl in _WAN_FRAMING_WORDS:
        txt = pat.sub(repl, txt)
    txt = _WAN_STRIP_TOKENS_RE.sub("", txt)
    # Clean leftover punctuation gaps from stripped tokens
    txt = re.sub(r"(?:^|(?<=[.!?]))\s*[,;:]\s*", " ", txt)       # a sentence that now starts with ", "
    txt = re.sub(r"\s*([,;:])\s*(?:[,;:]\s*)+", r"\1 ", txt)
    txt = re.sub(r"\(\s*\)", "", txt)
    txt = re.sub(r"\s{2,}", " ", txt).strip(" ,;:-")
    return txt or "Subtle natural movement, gentle atmospheric motion, steady locked framing."


def _select_keyframe_to_video_engine(
    prof: dict[str, Any],
    *,
    wan2gp_ready: bool,
    comfyui_ready: bool,
    wan_diffusers_ready: bool = False,
) -> tuple[str, str]:
    """Automatically select between ComfyUI and Wan2GP (or diffusers/animatic) for keyframe-to-video
    based on the computer's detected GPU hardware profile.

    - High-VRAM GPU (CUDA/ROCm >= 20 GB, e.g. RTX 4090/5090): prefers ComfyUI (LTX-2.5 / full pipeline),
      falling back to Wan2GP, then WanDiffusers.
    - Mid-VRAM GPU (CUDA/ROCm 12-19 GB, or Apple Silicon MPS >= 24 GB): prefers Wan2GP (quantized low-VRAM
      offload), falling back to ComfyUI (if CUDA/ROCm >= 16 GB), then WanDiffusers.
    - Low-VRAM (< 12 GB), CPU-only, or 8 GB Mac (`mac_8g_lite`): selects `local_animatic` to avoid OOM.
    """
    backend = str(prof.get("backend") or "cpu").lower()
    vram = float(prof.get("vram_gb") or 0.0)
    tier = str(prof.get("tier") or "cpu").lower()
    gpu_name = str(prof.get("name") or backend.upper())

    if tier == "mac_8g_lite" or backend == "cpu" or not prof.get("supports_local_video", False):
        return "local_animatic", f"Hardware ({gpu_name}, {vram:.0f} GB {backend}) → Local FFmpeg Animatic (avoids OOM)"

    # High-VRAM workstation GPU (>= 20 GB CUDA/ROCm): prefer ComfyUI, fallback to Wan2GP
    if backend in ("cuda", "rocm") and vram >= 20.0:
        if comfyui_ready:
            return "comfyui", f"High-VRAM GPU ({gpu_name}, {vram:.0f} GB) → ComfyUI"
        if wan2gp_ready:
            return "wan2gp", f"High-VRAM GPU ({gpu_name}, {vram:.0f} GB; ComfyUI offline) → Wan2GP"
        if wan_diffusers_ready:
            return "wan_diffusers", f"High-VRAM GPU ({gpu_name}, {vram:.0f} GB) → Wan Diffusers"
        return "local_animatic", f"No local video runner installed/running ({gpu_name}) → Local FFmpeg Animatic"

    # Mid-VRAM GPU (12-19 GB CUDA/ROCm) or Apple Silicon MPS (>= 24 GB unified memory): prefer Wan2GP
    if wan2gp_ready:
        return "wan2gp", f"Mid-VRAM / Unified GPU ({gpu_name}, {vram:.0f} GB {backend}) → Wan2GP (memory-efficient offload)"
    if comfyui_ready and backend in ("cuda", "rocm") and vram >= 16.0:
        return "comfyui", f"Mid-VRAM GPU ({gpu_name}, {vram:.0f} GB; Wan2GP not installed) → ComfyUI"
    if wan_diffusers_ready and vram >= 16.0:
        return "wan_diffusers", f"Mid-VRAM GPU ({gpu_name}, {vram:.0f} GB) → Wan Diffusers"
    return "local_animatic", f"No compatible local video runner ready ({gpu_name}, {vram:.0f} GB) → Local FFmpeg Animatic"


def _move_comfyui_video_output(res: Any, out_mp4: Path) -> bool:
    """Extract the first .mp4/.webm clip from a ComfyUIRunner result and atomically move it to `out_mp4`."""
    if not isinstance(res, dict):
        return False
    cands: list[Path] = []
    if res.get("output_path"):
        cands.append(Path(str(res["output_path"])))
    for item in res.get("outputs") or []:
        if isinstance(item, dict) and item.get("path"):
            cands.append(Path(str(item["path"])))
        elif isinstance(item, (str, Path)):
            cands.append(Path(str(item)))
    for src in cands:
        if src.suffix.lower() in (".mp4", ".webm", ".mov") and src.is_file() and src.stat().st_size > 100:
            if src.resolve() != out_mp4.resolve():
                src.replace(out_mp4)
            return out_mp4.is_file()
    return False


@route("POST", "/api/v2_video_render")
def _v2_video_render(r: Request):
    """Synthesize a Step 19 shot video clip using WanDiffusersRunner, Wan2GPRunner, ComfyUIRunner, or local FFmpeg motion animatic."""
    slug = str(r.body.get("project") or "").strip()
    shot_id = "".join(c for c in str(r.body.get("id") or "S001-01").strip() if c.isalnum() or c in "-_")
    if not slug or not shot_id:
        raise PlanError("project and shot id are required")

    if bool(r.body.get("async", False)):
        # Local video models take minutes per clip: run as a background job the page polls via poll_url
        # (/api/v2_render_job), so a long render never hits a browser request timeout.
        from studio_app import render_jobs

        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(
            f"video:{slug}:{shot_id}",
            lambda: _v2_video_render(Request(query=r.query, body=sync_body)),
        )

    res = _render_clip(r, slug, shot_id)
    from studio_app import lipsync_router, made_from
    lipsync_router.forget_before(pdir(slug, "book"), shot_id)
    made_from.clip_made(pdir(slug, "book"), shot_id, res)
    return res


def _render_clip(r: Request, slug: str, shot_id: str) -> dict[str, Any]:
    """The clip of one shot, made and checked."""
    from studio_app import made_from
    import random
    from local_runners.comfyui_runner import ComfyUIRunner
    from local_runners.wan2gp_runner import Wan2GPRunner
    from local_runners.wan_diffusers_runner import WanDiffusersRunner
    import post_tools
    from .gpus import gpu_profile

    pd = pdir(slug, "book")
    vid_dir = pd / "videos"
    vid_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = vid_dir / f"{shot_id}.mp4"
    rel_url = f"/file/{slug}/videos/{shot_id}.mp4"
    from local_runners import pika_flex
    from studio_app import clip_sound, clip_source
    if clip_source.chosen(slug, pd, shot_id, r.body.get("source")) == "text":
        return clip_source.render_text(r, slug, pd, shot_id)

    kf_png = pd / "keyframes" / f"{shot_id}.png"
    from studio_app import card_shots
    card_shot = _shot_entry(pd, shot_id) or {}
    if card_shots.card_kind(card_shot):           # a black, fade or title card is held, never animated by a model (#5)
        if not kf_png.is_file():
            card_shots.render_png(pd, card_shot, kf_png)
        secs = float(r.body.get("duration") or 0) or _shotlist_seconds(pd).get(shot_id, 3.0)
        card_shots.render_clip(kf_png, secs, out_mp4)
        return {"status": "ok", "id": shot_id, "video_url": rel_url, "model": "card", "card": card_shots.card_kind(card_shot)}
    if not kf_png.is_file():       # it used to make up a clip with a small text model, and a stand-in keyframe beside it
        raise PlanError(f"{shot_id} has no keyframe yet: make it in Step 18, or set it to From text in Step 19 when nobody is in the shot")
    # The shot's end keyframe (Step 18, `<shot>.end.png`): Wan 2.2 then animates from the start picture to the end
    # picture instead of inventing where the shot goes. use_end_frame=false animates from the start picture only.
    kf_end_png = pd / "keyframes" / f"{shot_id}.end.png"
    end_frame = str(kf_end_png) if (bool(r.body.get("use_end_frame", True)) and kf_png.is_file()
                                    and kf_end_png.is_file() and kf_end_png.stat().st_size > 100) else None
    # The shot's planned length from Step 14 unless the caller gives one, so the cut runs to the planned runtime.
    try:
        req_dur = float(r.body.get("duration") or 0)
    except (TypeError, ValueError):
        req_dur = 0.0
    duration = round(max(1.0, min(30.0, req_dur or _shotlist_seconds(pd).get(shot_id, 4.0))), 2)
    # The video prompt: the caller's, else the shot's beat-by-beat motion prompt (its action, cast, camera move from
    # Step 14). Before, a render without a prompt sent "Cinematic shot <id>" and Wan invented the motion.
    from studio_app import video_prompt_audit
    beat = _beat_motion_prompt(pd, shot_id, duration)
    caller_prompt = str(r.body.get("prompt") or "").strip()
    caller_neg = str(r.body.get("negative_prompt") or "").strip()
    vp_path = pd / "video_prompts.json"
    vp_map: dict[str, Any] = {}
    if vp_path.is_file():
        try:
            vp_map = json.loads(vp_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            vp_map = {}
    if not isinstance(vp_map, dict):
        vp_map = {}
    prev_vp = vp_map.get(shot_id)
    saved_neg = str(prev_vp.get("negative_prompt") or "").strip() if isinstance(prev_vp, dict) else ""
    if caller_prompt or ("negative_prompt" in r.body):
        vp_map[shot_id] = {
            "prompt": caller_prompt or (prev_vp.get("prompt", "") if isinstance(prev_vp, dict) else str(prev_vp or "")),
            "negative_prompt": caller_neg if "negative_prompt" in r.body else saved_neg,
        }
        try:
            vp_path.write_text(json.dumps(vp_map, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    eff_user_neg = caller_neg if "negative_prompt" in r.body else saved_neg
    prompt = caller_prompt or beat["prompt"]
    # Every video prompt is audited and fixed before the model sees it: no cuts, extra people, text or sound cues;
    # a scene lock (only the shot's characters, once each) and physics detail for the shot's motion.
    prompt_audit: dict[str, Any] | None = None
    if r.body.get("audit", True) is not False:
        prompt_audit = video_prompt_audit.audit_video_prompt(
            prompt, characters=beat["characters"], duration=duration, camera=beat["camera"], silent=True,
            motion_text=beat["action"] if prompt == beat["prompt"] else None,
            identities=video_prompt_audit.cast_identities(pd, beat["characters"], shot_id.split("-")[0]),
            speaking=video_prompt_audit.has_speech(beat.get("dialogue")),
            motion_kinds=beat.get("motion") if prompt == beat["prompt"] else None)
        if prompt_audit and prompt_audit.get("prompt"):
            prompt = str(prompt_audit["prompt"]).strip() or prompt
    prompt_no_traps, extracted_neg = _extract_negations_from_motion_prompt(prompt)
    wan_prompt = _sanitize_wan2gp_motion_prompt(prompt_no_traps)
    wan_neg_prompt = _build_motion_negative_prompt(prompt, eff_user_neg, extracted_neg)
    import look_negative
    from studio_app import cast_check
    # At CFG ~1 (4-step Lightning) the negative prompt barely pulls: also take the person's negated words out of
    # the positive prompt, so "wings" in the negative box is never asked for by "angelic, winged" in the positive.
    wan_prompt, neg_terms_removed = _strip_negated_terms(wan_prompt, ", ".join(p for p in (eff_user_neg, extracted_neg) if p))
    if not wan_prompt:
        wan_prompt = "Subtle natural movement, gentle atmospheric motion, steady locked framing."
    # Hero prop continuity lock (Step 10 plates): the named props keep their locked look through the clip.
    prop_clause, hero_props_locked = _hero_prop_motion_clause(pd, f"{prompt} {beat.get('action', '')}")
    if prop_clause and prop_clause.lower() not in wan_prompt.lower():
        wan_prompt = f"{wan_prompt.rstrip('. ')}. {prop_clause}"
    try:
        motion_cfg = float(r.body["motion_cfg"]) if r.body.get("motion_cfg") not in (None, "") else None
    except (TypeError, ValueError):
        raise PlanError("motion_cfg must be a number (1.0-8.0)") from None
    if motion_cfg is not None and not 1.0 <= motion_cfg <= 8.0:
        raise PlanError("motion_cfg must be between 1.0 and 8.0")
    # Lightning (4-step, distilled for CFG 1) at CFG 2 against Studio's own guard negatives carved flat dark
    # rectangles and black bands into clips (Hollywood test, Juniper S001-02: same seed and prompt, CFG 2 banded,
    # CFG 1 clean). Those guards already work at CFG 1 (their words are kept out of the positive prompt above), so
    # CFG goes above 1 only for a negative the person wrote, or a CFG they set. None: the runner picks.
    wgp_cfg = motion_cfg if motion_cfg is not None else (None if str(eff_user_neg or "").strip() else 1.0)
    _sweep_wan2gp_leftovers(vid_dir)
    # steps/19_video/prompts/<shot> - video motion, <what happens>.txt: the prompt the model was given.
    step_files.save_titled_prompt(pd, step_numbers.VIDEO, shot_id, step_files.video_prompt_title(pd, shot_id), wan_prompt)
    prof = gpu_profile()
    engine = str(r.body.get("engine") or "auto").strip().lower()
    wan_standard = engine == "wan2gp_standard"        # the 30-step Wan 2.2, not the 4-step Lightning one
    if wan_standard:
        engine = "wan2gp"
    auto_engine = engine in ("", "auto")
    engine_selection_reason = ""
    if auto_engine:
        step_vid_pref = _infer_step_default_model(out_mp4)
        if step_vid_pref:
            engine = step_vid_pref.lower()
            engine_selection_reason = f"Step 19 default preference → {engine}"
        else:
            engine, engine_selection_reason = _select_keyframe_to_video_engine(
                prof,
                wan2gp_ready=Wan2GPRunner().is_installed(),
                comfyui_ready=ComfyUIRunner().is_installed(),
                wan_diffusers_ready=WanDiffusersRunner().is_installed(),
            )
    fresh_seed = bool(r.body.get("fresh_seed", False))
    raw_seed = r.body.get("seed")
    if fresh_seed:
        vid_seed = random.randint(1, 2_000_000_000)
    elif raw_seed is not None and int(raw_seed) >= 0:
        vid_seed = int(raw_seed)
    else:
        vid_seed = _deterministic_video_seed(prompt, [kf_png] if kf_png.is_file() else None, duration=duration, extra=engine)

    if engine in ("wan_diffusers", "wan2gp", "comfyui") and prof.get("tier") == "mac_8g_lite":
        raise PlanError(
            f"Local video engine '{engine}' is gated off on 8 GB Apple Silicon Mac (mac_8g_lite). "
            "Select 'Local FFmpeg Motion Animatic' or run on the 48 GB Windows RTX 5090 PC."
        )

    runner_used = ""
    keep_sound, sound_note = False, ""                # Pika only: its sound kept as the shot's effects (clip_sound)
    fallback_reason = ""
    from studio_app import render_jobs             # progress + Cancel when this runs as a background job (async)
    try:
        from studio_app import clip_qc, model_add
        if engine.startswith("pack:") and model_add.step_app_for(engine):     # a video model added on Models & Hardware
            runner_used = model_add.step_render(engine, wan_prompt, out_mp4, negative=wan_neg_prompt, seed=vid_seed,
                                                aspect_ratio="16:9", ref_image=kf_png if kf_png.is_file() else None)
        elif engine == "comfyui":
            comfy = ComfyUIRunner()
            if comfy.is_installed():
                render_jobs.set_canceller(comfy.cancel)
                app_dir = ROOT / "apps" / ("video" if kf_png.is_file() else "video-t2v")
                if app_dir.is_dir():
                    # whole seconds, never fewer than the shot has (12 s came back as 10, 4.4 s as 4)
                    c_inputs: dict[str, Any] = {
                        "prompt": wan_prompt,
                        "duration": clip_qc.seconds_asked(app_dir, duration),
                        "enhance": False,
                        "aspect": "16:9 (Widescreen)",
                        "seed": vid_seed,
                        # the look's negative, never the app's built-in "cartoon, childish" (#15)
                        "negative": look_negative.negative_for(cast_check.project_look(pd), wan_neg_prompt),
                    }
                    if kf_png.is_file():
                        c_inputs["image"] = str(kf_png)
                    c_res = comfy.run({
                        "app_dir": str(app_dir),
                        "inputs": c_inputs,
                        "output_dir": str(vid_dir),
                        "profile": prof,
                    }, on_progress=render_jobs.report)
                    if _move_comfyui_video_output(c_res, out_mp4):
                        runner_used = "comfyui"
            # In auto mode, if ComfyUI didn't produce a clip (e.g. LTX pack not installed), seamlessly try Wan2GP
            if not runner_used and auto_engine and Wan2GPRunner().is_installed():
                wgp = Wan2GPRunner()
                render_jobs.set_canceller(wgp.cancel)
                if _run_wan2gp_clip(wgp, {
                    "model_id": wgp.i2v_model_id(standard=wan_standard) if kf_png.is_file() else "wan2gp:wan21-t2v-1.3b",
                    "prompt": wan_prompt,
                    "negative_prompt": wan_neg_prompt,
                    "image_start": str(kf_png) if kf_png.is_file() else None,
                    "image_end": end_frame,
                    "seed": vid_seed,
                    "duration_seconds": float(duration),
                    "profile": prof,
                    "guidance_scale": wgp_cfg,
                }, out_mp4, on_progress=render_jobs.report):
                    runner_used = "wan2gp"
                    engine_selection_reason = f"{engine_selection_reason} (fallback → Wan2GP)"
        elif engine == "wan_diffusers":
            w_runner = WanDiffusersRunner()
            if w_runner.is_installed():
                render_jobs.set_canceller(w_runner.cancel)
                op = "image_to_video" if kf_png.is_file() else "text_to_video"
                tmp_wan = vid_dir / f".tmp_{shot_id}_{os.getpid()}.mp4"
                try:
                    w_runner.run({
                        "operation": op,
                        "prompt": wan_prompt,
                        "negative_prompt": wan_neg_prompt,
                        "reference_image_path": str(kf_png) if kf_png.is_file() else None,
                        "duration_seconds": float(duration),
                        "seed": vid_seed,
                        "output_path": str(tmp_wan),
                        "profile": prof,
                    }, on_progress=render_jobs.report)
                    if tmp_wan.is_file() and tmp_wan.stat().st_size > 100:
                        tmp_wan.replace(out_mp4)
                        runner_used = "wan_diffusers"
                finally:
                    tmp_wan.unlink(missing_ok=True)
        elif engine == "wan2gp":
            wgp = Wan2GPRunner()
            if wgp.is_installed():
                render_jobs.set_canceller(wgp.cancel)
                # Wan2GP saves under its own file name: move its clip to `<shot>.mp4`. Without that the check below
                # finds no `<shot>.mp4` (or a stale one) and replaces the motion clip with a still animatic.
                if _run_wan2gp_clip(wgp, {
                    "model_id": wgp.i2v_model_id(standard=wan_standard) if kf_png.is_file() else "wan2gp:wan21-t2v-1.3b",
                    "prompt": wan_prompt,
                    "negative_prompt": wan_neg_prompt,
                    "image_start": str(kf_png) if kf_png.is_file() else None,
                    "image_end": end_frame,
                    "seed": vid_seed,
                    "duration_seconds": float(duration),
                    "profile": prof,
                    "guidance_scale": wgp_cfg,
                }, out_mp4, on_progress=render_jobs.report):
                    runner_used = "wan2gp"
        elif engine in pika_flex.ENGINES:
            keep_sound = r.body.get("keep_sound") is True
            if keep_sound:
                wan_prompt = clip_sound.prompt_with_sound(wan_prompt, clip_sound.note_of(pd, shot_id))
                step_files.save_titled_prompt(pd, step_numbers.VIDEO, shot_id, step_files.video_prompt_title(pd, shot_id), wan_prompt)
            sound_note = clip_source.pika_clip(engine, kf_png, wan_prompt, out_mp4, seconds=duration, seed=vid_seed, profile=prof,
                                               sound_for=(pd, shot_id) if keep_sound else None)
            runner_used = engine
        if not runner_used and not auto_engine and engine != "local_animatic":
            raise PlanError(f"{engine} made no clip: it is not installed or not running. Pick another image to video model")
    except Exception as e:
        render_jobs.check_cancelled()              # stopped from the page: no animatic in its place
        if not auto_engine:
            raise
        # In auto mode, if ComfyUI failed (e.g. LTX pack not installed) and Wan2GP is installed, try Wan2GP before animatic!
        if engine == "comfyui" and Wan2GPRunner().is_installed():
            try:
                wgp = Wan2GPRunner()
                render_jobs.set_canceller(wgp.cancel)
                if _run_wan2gp_clip(wgp, {
                    "model_id": wgp.i2v_model_id(standard=wan_standard) if kf_png.is_file() else "wan2gp:wan21-t2v-1.3b",
                    "prompt": wan_prompt,
                    "negative_prompt": wan_neg_prompt,
                    "image_start": str(kf_png) if kf_png.is_file() else None,
                    "image_end": end_frame,
                    "seed": vid_seed,
                    "duration_seconds": float(duration),
                    "profile": prof,
                    "guidance_scale": wgp_cfg,
                }, out_mp4, on_progress=render_jobs.report):
                    runner_used = "wan2gp"
                    engine_selection_reason = f"{engine_selection_reason} (ComfyUI fallback → Wan2GP)"
            except Exception as e2:
                render_jobs.check_cancelled()
                fallback_reason = f"comfyui failed ({str(e)[-120:]}); wan2gp failed ({str(e2)[-120:]})"
                log.warning("Step 19 %s: %s; using the local animatic", shot_id, fallback_reason)
                runner_used = ""
        if not runner_used and not fallback_reason:
            # "auto" promised a playable clip: fall back to the animatic and say why.
            fallback_reason = f"{engine} failed: {str(e)[-200:]}"
            log.warning("Step 19 %s: %s; using the local animatic", shot_id, fallback_reason)
            runner_used = ""
    finally:
        render_jobs.set_canceller(None)
    render_jobs.check_cancelled()

    if not runner_used:
        if not kf_png.is_file():
            _synthesize_local_preview_png(prompt, kf_png, aspect_ratio="16:9")
        ffmpeg = post_tools._ffmpeg_bin()
        frames = max(24, int(round(duration * 24)))
        tmp_anim = vid_dir / f".tmp_{shot_id}_{os.getpid()}.mp4"
        cmd = [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-loop",
            "1",
            "-i",
            str(kf_png),
            "-t",
            str(duration),
            "-vf",
            # Gentle push-in so a still keyframe still reads as a shot rather than a frozen frame.
            "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
            f"zoompan=z='min(zoom+0.0010,1.10)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24",
            "-c:v",
            "libx264",
            "-crf",
            "12",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "24",
            "-movflags",
            "+faststart",
            str(tmp_anim),
        ]
        try:
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
            if proc.returncode != 0:
                raise PlanError(f"Local motion clip synthesis failed: {proc.stderr[-250:]}")
            if tmp_anim.is_file() and tmp_anim.stat().st_size > 0:
                tmp_anim.replace(out_mp4)
        finally:
            tmp_anim.unlink(missing_ok=True)
        runner_used = "local_animatic"
    if not keep_sound:
        clip_sound.drop(pd, shot_id)               # the sound of the clip this one replaces

    from studio_app import clip_file
    if out_mp4.is_file():
        clip_file.label(out_mp4)                   # Wan and the still pictures' clips say nothing of their colours

    if _is_monochrome_project(pd=pd):
        _enforce_monochrome_mp4(out_mp4)

    negative_prompt_note = ""
    if runner_used == "wan2gp" and eff_user_neg and kf_png.is_file() and not wan_standard:
        from local_runners.wan2gp_runner import LIGHTNING_NEG_CFG
        if "lightning" in Wan2GPRunner().i2v_model_id(standard=False):
            used_cfg = wgp_cfg if wgp_cfg is not None else LIGHTNING_NEG_CFG
            negative_prompt_note = (
                f"4-step Lightning normally runs at CFG 1.0, where a negative prompt has almost no effect. This clip used "
                f"CFG {used_cfg:g} so your negative motion prompt counts"
                + (f", and '{', '.join(neg_terms_removed)}' was taken out of the motion prompt" if neg_terms_removed else "")
                + ". If those things still appear, raise Motion CFG (2.5-3.5) or render with the 30-step Wan 2.2 engine, "
                  "which honours negative prompts fully.")

    # the look's finisher on every clip, not only the lip-synced ones (#17): claymation on twos, the pixel grid, grain
    if out_mp4.is_file() and runner_used:
        from studio_app import lipsync_router
        fin = lipsync_router.style_route(cast_check.project_look(pd)).finisher
        tmp_fin = out_mp4.with_name(f".fin_{shot_id}.mp4")
        try:
            if lipsync_router.finish(out_mp4, tmp_fin, fin):
                tmp_fin.replace(out_mp4)
                lipsync_router.mark_finished(pd, shot_id, fin)
        except Exception as e:  # noqa: BLE001 - an unfinished clip is still a clip
            log.warning("the look finisher of %s failed: %s", shot_id, e)
        finally:
            tmp_fin.unlink(missing_ok=True)

    # the cast check on frames across the clip (a fox that turns red, a girl who becomes a woman, a second fox): a
    # faulty clip is made once more with a new seed, and the one with fewer faults is kept
    cast_qa: dict[str, Any] = {"ran": False, "passed": True, "problems": []}
    if (os.environ.get("STUDIO_CAST_CHECK", "1").strip().lower() not in ("0", "false", "no", "off")
            and out_mp4.is_file() and r.body.get("cast_check", True) is not False):
        from studio_app import cast_check
        part = _is_part_shot(_shot_entry(pd, shot_id))
        in_clip = cast_check.with_keyframe(pd, shot_id, list(beat["characters"]))
        cast_qa = cast_check.check_clip(pd, out_mp4, in_clip, part_shot=part)
        from studio_app import clip_qc            # the picture itself: short, frozen or black (#19), no vision model needed
        # a shot longer than the app makes is not made twice in vain: the step's check says it (film_qa._length)
        most = clip_qc.longest(ROOT / "apps" / "video") if runner_used == "comfyui" else duration
        pic = clip_qc.check_shot(pd, shot_id, out_mp4, min(duration, most), _shot_entry(pd, shot_id))
        if pic:
            cast_qa = {**cast_qa, "ran": True, "passed": False, "problems": list(cast_qa.get("problems") or []) + pic}
        if cast_qa.get("ran") and not cast_qa.get("passed") and r.body.get("cast_retry", True) is not False:
            first = out_mp4.with_name(f"{shot_id}.first.mp4")
            shutil.copy2(out_mp4, first)
            sound, first_sound = clip_sound.path(pd, shot_id), clip_sound.path(pd, f".first_{shot_id}")
            if keep_sound and sound.is_file():
                shutil.copy2(sound, first_sound)
            try:
                again = _v2_video_render(Request(query=r.query, body={**r.body, "fresh_seed": True, "seed": None,
                                                                      "cast_retry": False, "async": False}))
            except Exception as e:  # noqa: BLE001 - a failed re-render keeps the first clip
                log.debug("cast check clip re-render failed: %s", e)
                again = None
            qa2 = (again or {}).get("cast_check") or {}
            if again and len(qa2.get("problems") or []) < len(cast_qa["problems"]):
                first.unlink(missing_ok=True)
                first_sound.unlink(missing_ok=True)
                again["cast_check"] = {**qa2, "rerenders": 1, "first_problems": cast_qa["problems"]}
                return again
            shutil.move(str(first), str(out_mp4))
            clip_sound.drop(pd, shot_id)
            if first_sound.is_file():
                first_sound.replace(sound)
            cast_qa = {**cast_qa, "rerenders": 1, "second_problems": qa2.get("problems") or []}
    from studio_app import attention              # a clip that still fails is listed for the user (#3, #19)
    attention.record_clip(pd, shot_id, list(cast_qa.get("problems") or []) if cast_qa.get("ran") and not cast_qa.get("passed") else [],
                          ran=bool(cast_qa.get("ran")))

    return {
        "status": "ok",
        "id": shot_id,
        "video_url": rel_url,
        "cast_check": {k: cast_qa.get(k) for k in ("ran", "passed", "problems", "rerenders", "first_problems",
                                                    "second_problems") if k in cast_qa},
        "negative_prompt_note": negative_prompt_note,
        "notes": [sound_note] if sound_note else [],
        "sound_url": clip_sound.url(slug, pd, shot_id),
        "negative_terms_removed": neg_terms_removed,
        "hero_props_locked": hero_props_locked,
        "motion_cfg": wgp_cfg,
        "end_frame_used": bool(end_frame) and runner_used == "wan2gp",
        "engine": runner_used,
        "model_used": Wan2GPRunner().i2v_model_id(standard=wan_standard) if runner_used == "wan2gp" else
                      made_from.app_model(ROOT / "apps" / ("video" if kf_png.is_file() else "video-t2v")) or runner_used if runner_used == "comfyui" else runner_used,
        "engine_selection_reason": engine_selection_reason,
        "hardware_tier": str(prof.get("tier") or ""),
        "duration": duration,
        "seed_used": vid_seed,
        "motion_prompt_used": wan_prompt,
        "negative_motion_prompt_used": wan_neg_prompt,
        "fallback_reason": fallback_reason,
        "prompt": prompt,
        "prompt_audit": ({"findings": prompt_audit["findings"], "physics": prompt_audit["physics"],
                          "summary": video_prompt_audit.summary(prompt_audit)} if prompt_audit else None),
    }


@route("POST", "/api/character_types_custom")
def _character_types_custom(r: Request):
    """Create or update a custom visual style or custom character archetype."""
    import character_types_registry as ctr
    import production

    kind = str(r.body.get("kind") or "style").strip().lower()
    try:
        if kind == "archetype":
            saved = ctr.save_custom_archetype(r.body)
        else:
            saved = ctr.save_custom_style(r.body)
            production.refresh_styles()
    except ValueError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", "kind": kind, "saved": saved, "registry": ctr.registry_payload()}


@route("POST", "/api/v2_character_ref_upload")
def _v2_character_ref_upload(r: Request):
    """Upload a Step 11 reference picture for a cast member and make it available to Step 12, Step 18, and Single Prompts."""
    import character_identity

    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    b64 = str(r.body.get("image_base64") or "").strip()
    if not slug or not char_name or not b64:
        raise PlanError("project, character, and image_base64 are required")
    from studio_app import upload_validation

    raw, _img_ext = upload_validation.decode_verified_base64(b64, kind="image", min_bytes=64)

    pd = pdir(slug, "book")
    safe = character_identity.safe_char_slug(char_name)
    ref_dir = step_home.cast_pictures(pd)
    ref_dir.mkdir(parents=True, exist_ok=True)
    ref_png = ref_dir / f"{safe}_ref.png"
    ref_png.write_bytes(raw)

    # Also copy into Step 12 Front View if none exists yet (or explicitly requested), unless convert_now will generate the stylized Front View
    t_dir = pd / "assets" / "turnarounds"
    t_dir.mkdir(parents=True, exist_ok=True)
    front_png = t_dir / f"{safe}_front.png"
    convert_now = bool(r.body.get("convert_now", False))
    seeded_front = False
    if not convert_now and (bool(r.body.get("set_as_front", False)) or not (front_png.is_file() and front_png.stat().st_size > 100)):
        front_png.write_bytes(raw)
        seeded_front = True
        if _is_monochrome_project(pd=pd):
            _enforce_monochrome_png(front_png)    # a colour photo seeded as a B&W project's Front View

    # Register in character dossier JSON
    repo_root = pd.parent.parent.parent
    rel_repo = ref_png.relative_to(repo_root).as_posix()
    existing = character_tokens.load_character(slug, char_name)
    if isinstance(existing, dict):
        refs_list = [str(x) for x in (existing.get("reference_images") or []) if str(x) != rel_repo]
        refs_list.insert(0, rel_repo)
        existing["reference_images"] = refs_list
        character_tokens.save_character(existing)

    out: dict[str, Any] = {
        "status": "ok",
        "character": char_name,
        "image_url": f"/file/{slug}/assets/cast_refs/{safe}_ref.png",
        "ref_url": f"/file/{slug}/assets/cast_refs/{safe}_ref.png",
        "rel_path": rel_repo,
        "seeded_front": seeded_front,
    }

    if convert_now:
        import character_types_registry as ctr

        req_style = str(r.body.get("style_id") or r.body.get("target_style") or "").strip()
        if not req_style and isinstance(existing, dict):
            req_style = str(existing.get("style_override") or "").strip()
        book_look, book_pos, book_neg, _book_is_photo = _resolve_set_film_style(pd)
        using_book_default = not req_style
        if not req_style:
            req_style = book_look or "pixar_3d"
        st = ctr.get_style(req_style) or ctr.get_style("pixar_3d") or {"id": req_style, "name": req_style, "positives": book_pos or req_style, "negatives": book_neg}
        eff_pos = book_pos if (using_book_default and book_pos) else str(st.get("positives") or st.get("name") or req_style)
        eff_neg = book_neg if (using_book_default and book_neg) else str(st.get("negatives") or "")

        raw_ss = r.body.get("style_strength")
        eff_strength: float = 0.75
        if raw_ss is not None and str(raw_ss).strip() != "":
            try:
                eff_strength = max(0.35, min(0.95, float(raw_ss)))
            except (TypeError, ValueError):
                eff_strength = 0.75

        restyle_base = str(st.get("restyle_prompt") or f"Complete style transformation into {st['name']} style: {eff_pos}")
        # Convert the imported photo AS-IS into the target art style WITHOUT following the original character prompt
        # or introducing unrelated nouns into the positive prompt.
        prompt = (
            f"{eff_pos}. {restyle_base}. Stylized animated movie rendering of Image 1 AS-IS — "
            f"re-render only the exact subject, framing, pose, expression, features, colors, clothing, and background already visible in Image 1 "
            f"entirely in {st['name']} stylized animated art, with smooth stylized materials and clean animated film shading. "
            "Keep the exact framing, pose, and background of Image 1 unchanged."
        )
        req_engine = str(r.body.get("engine") or "auto").strip().lower()
        model_used = _render_keyframe_local_or_gemini(
            prompt,
            front_png,
            aspect_ratio="1:1",
            ref_images=[ref_png],
            engine=req_engine,
            view="front",
            seed=-1,
            init_strength=eff_strength,
            init_image=ref_png,
            require_ref=True,
            bypass_cache=True,
            extra_negative=eff_neg,
        )
        out["converted_url"] = f"/file/{slug}/assets/turnarounds/{safe}_front.png"
        out["model"] = model_used
        out["style_id"] = str(st.get("id") or req_style)
        out["style_name"] = str(st.get("name") or req_style)
        out["seeded_front"] = True

    # Automatically run image-to-text on the imported photo to update the character's prompt/description & continuity token
    from studio_app import set_vision_sync

    if bool(r.body.get("auto_describe", True)):
        try:
            vision_sync = set_vision_sync.sync_character_from_imported_image(
                pd,
                slug,
                char_name,
                ref_png,
            )
            out["vision_sync"] = vision_sync
            if vision_sync.get("ok"):
                out["description"] = vision_sync.get("description", "")
                out["token"] = vision_sync.get("token", "")
        except Exception as e:
            log.debug("Auto image-to-text on character import skipped for %s: %s", char_name, e)
    vs = out.get("vision_sync")
    out["reference_prompt"] = reference_prompts.from_vision(           # the Step 11 reference prompt window
        pd, step_numbers.CAST, char_name, ref_png, vs,
        step_files.cast_prompt_text(vs.get("description"), vs.get("token")) if isinstance(vs, dict) else "")

    # The later steps that use it follow when this step is approved
    try:
        out["import_sync"] = set_vision_sync.record_import_sync(pd, slug, kind="character", name=char_name, source_step=step_numbers.CAST)
    except Exception as e:
        log.debug("Sync queue on character import skipped for %s: %s", char_name, e)

    return out


@route("POST", "/api/v2_character_ref_delete")
def _v2_character_ref_delete(r: Request):
    """Remove an uploaded Step 11 cast reference picture."""
    import character_identity

    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    if not slug or not char_name:
        raise PlanError("project and character are required")
    pd = pdir(slug, "book")
    safe = character_identity.safe_char_slug(char_name)
    ref_dir = step_home.cast_pictures(pd)
    removed = 0
    if ref_dir.is_dir():
        for p in ref_dir.glob(f"{safe}_ref.*"):
            if p.is_file():
                p.unlink(missing_ok=True)
                removed += 1
    existing = character_tokens.load_character(slug, char_name)
    if isinstance(existing, dict):
        existing["reference_images"] = [
            str(x) for x in (existing.get("reference_images") or [])
            if f"{safe}_ref." not in str(x)
        ]
        character_tokens.save_character(existing)
    reference_prompts.remove(pd, step_numbers.CAST, char_name)
    return {"status": "ok", "character": char_name, "removed": removed}


@route("POST", "/api/v2_turnaround_restyle")
def _v2_turnaround_restyle(r: Request):
    """One-click restyle of an existing Step 12 Front View into any visual style using FLUX.2-klein-4B reference conditioning."""
    import character_identity
    import character_types_registry as ctr

    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    style_id = str(r.body.get("style_id") or r.body.get("target_style") or "").strip()
    outfit_id = "".join(c for c in str(r.body.get("outfit_id") or "default").strip().lower() if c.isalnum() or c in "_-") or "default"
    if not slug or not char_name:
        raise PlanError("project and character are required")

    pd = pdir(slug, "book")
    if not style_id:
        book_look, _sp, _sn, _ip = _resolve_set_film_style(pd)
        style_id = book_look or "pixar_3d"
    st = ctr.get_style(style_id)
    if not st:
        raise PlanError(f"Unknown visual style: {style_id}")

    safe = character_identity.safe_char_slug(char_name)
    t_dir = pd / "assets" / "turnarounds"
    fname = f"{safe}_front.png" if outfit_id == "default" else f"{safe}_{outfit_id}_front.png"
    target_png = t_dir / fname
    if not (target_png.is_file() and target_png.stat().st_size > 100):
        # Fall back to legacy base front view
        alt = t_dir / f"{safe}_front.png"
        if alt.is_file() and alt.stat().st_size > 100:
            target_png = alt
            fname = alt.name
        else:
            raise PlanError(f"Generate or upload a Front View of {char_name} first before restyling.")

    # Copy original front view to temp ref so we can overwrite target_png cleanly
    import tempfile

    req_engine = str(r.body.get("engine") or "auto").strip().lower()
    restyle_base = str(st.get("restyle_prompt") or f"Complete style transformation into {st['name']} style: {st['positives']}")
    saved_ch = character_tokens.load_character(slug, char_name)
    ch_desc = str((saved_ch or {}).get("description") or (saved_ch or {}).get("token") or "") if isinstance(saved_ch, dict) else ""
    ch_arch = str((saved_ch or {}).get("archetype") or "") if isinstance(saved_ch, dict) else ""
    pos_front_anat, _pos_back_anat, _anat_neg = turnaround_sheet.anatomy_clauses(char_name, ch_desc, ch_arch)
    if turnaround_sheet.is_non_humanoid(char_name, ch_desc, ch_arch):
        prompt = (
            f"{restyle_base}. Transform the animal/creature in Image 1 ({char_name}) completely into {st['name']} style — "
            "preserve its natural species anatomy, body posture, markings, and proportions into stylized animated illustration "
            "(NOT a real-world photograph, NOT a humanoid or bipedal figure). "
            f"{pos_front_anat}, no text or numbers."
        )
    else:
        prompt = (
            f"{restyle_base}. Transform the person/character in Image 1 ({char_name}) completely into {st['name']} style — "
            "translate their recognizable likeness, hairstyle, expression, glasses/accessories, and exact outfit into stylized animated character design "
            "(NOT a real-world photograph, NOT realistic human skin or camera photography). "
            "Centered full-body straight-on front-facing view standing alone head to toe on a clean solid light-gray studio backdrop, no text or numbers."
        )
    # Prefer the character's uploaded Step 09 reference photo when explicitly requested or when target front view is missing
    cast_ref_dir = step_home.cast_pictures(pd)
    uploaded_cast_ref = next(
        (cast_ref_dir / f"{safe}_ref{ext}" for ext in (".png", ".jpg", ".jpeg", ".webp") if (cast_ref_dir / f"{safe}_ref{ext}").is_file()),
        None,
    )
    source_img = uploaded_cast_ref if (bool(r.body.get("use_cast_ref", False)) and uploaded_cast_ref is not None) else target_png
    with tempfile.TemporaryDirectory(prefix="neon-restyle-") as tmp_dir:
        src_ref = Path(tmp_dir) / "source_front.png"
        src_ref.write_bytes(source_img.read_bytes())
        model_used = _render_keyframe_local_or_gemini(
            prompt,
            target_png,
            aspect_ratio="1:1",
            ref_images=[src_ref],
            engine=req_engine,
            view="front",
            seed=-1,
            require_ref=True,
            bypass_cache=True,
            extra_negative=str(st.get("negatives") or ""),
        )
    if _is_monochrome_project(str(st.get("id") or ""), str(st.get("positives") or ""), pd):
        _enforce_monochrome_png(target_png)
    turnaround_prompts.keep(pd, target_png, [{"label": f"Restyle to {st['name']}", "prompt": _succinct_image_prompt(prompt),
                                              "negative": str(st.get("negatives") or "")}], model_used)
    return {
        "status": "ok",
        "character": char_name,
        "outfit_id": outfit_id,
        "style_id": st["id"],
        "style_name": st["name"],
        "image_url": f"/file/{slug}/assets/turnarounds/{fname}",
        "model": model_used,
    }


@route("POST", "/api/v2_render_job_cancel")
def _v2_render_job_cancel(r: Request):
    """Stop a background render job (`async: true`): its running model is stopped and the job ends as "cancelled"."""
    from studio_app import render_jobs

    jid = str(r.body.get("id") or r.body.get("job_id") or "").strip()
    if not jid:
        raise PlanError("id is required")
    if render_jobs.get_render_job(jid) is None:
        raise HttpError(404, f"unknown render job: {jid}")
    return {"status": "ok", "job_id": jid, "cancelled": render_jobs.cancel_render_job(jid)}


@route("POST", "/api/v2_single_prompt_render")
def _ref_label(path: Path) -> str:
    """The name a reference picture's file gives it ("Bix.png" -> "Bix", "tin_truck.png" -> "tin truck"), or "" for a
    machine name (an upload's ref_<stamp>_<n>, a render's single_<stamp>, shot-0001, a hash)."""
    stem = re.sub(r"[_-]+", " ", path.stem).strip()
    if not stem or re.search(r"\d{3,}|[0-9a-f]{8,}", stem, re.I) \
            or re.fullmatch(r"(ref|single|image|img|shot|keyframe|frame|picture|photo)( \d+)?", stem, re.I):
        return ""
    return stem


def _v2_single_prompt_render(r: Request):
    """Direct reference-aware Single Prompt generator (Image or Video) using a cast reference photo or uploaded image."""
    import time as _time
    import character_types_registry as ctr
    import post_tools
    from local_runners.comfyui_runner import ComfyUIRunner
    from local_runners.wan2gp_runner import Wan2GPRunner
    from local_runners.wan_diffusers_runner import WanDiffusersRunner
    from .gpus import gpu_profile

    set_name = "".join(c if (c.isalnum() or c == "_") else "_" for c in str(r.body.get("set") or "my_prompts").strip().lower()).strip("_") or "my_prompts"
    prompt_raw = str(r.body.get("prompt") or "").strip()
    if not prompt_raw:
        raise PlanError("Enter a prompt first.")
    mode = str(r.body.get("mode") or "image").strip().lower()
    if mode not in ("image", "video"):
        raise PlanError("mode must be 'image' or 'video'")
    if bool(r.body.get("async", False)):
        # A video takes minutes: run it as a background job; the page polls /api/v2_render_job for the steps
        # ("[3/8] Denoising ...") and can stop it with /api/v2_render_job_cancel.
        from studio_app import render_jobs
        sync_body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job(f"single:{mode}", lambda: _v2_single_prompt_render(Request(query=r.query, body=sync_body)))
    from studio_app import render_jobs
    aspect_ratio = str(r.body.get("aspect_ratio") or r.body.get("aspect") or ("16:9" if mode == "video" else "1:1")).strip()
    neg_raw = str(r.body.get("negative_prompt") or r.body.get("negative") or "").strip()
    style_id = str(r.body.get("style_id") or "").strip()
    duration = max(2, min(16, int(r.body.get("duration") or r.body.get("duration_sec") or 4)))
    # "local" by default: this computer only. With "auto" a failed local render went to Gemini without a word whenever a
    # Gemini key was saved (it did, after the FLUX.2 klein files were deleted). Now the local error is shown instead.
    req_engine = str(r.body.get("engine") or "local").strip().lower()
    model_id = str(r.body.get("model") or "").strip()  # Explicit model override
    from local_runners import pika_flex
    pika_runner: ComfyUIRunner | None = None
    if mode == "video" and req_engine in pika_flex.ENGINES:       # say what is missing now, not after the start picture is made
        if gpu_profile().get("backend", "cuda") != "cuda":
            raise PlanError(f"{pika_flex.name(req_engine)} needs an NVIDIA graphics card.")
        pika_runner = ComfyUIRunner(timeout=pika_flex.RUN_TIMEOUT_S)
        why = pika_flex.problem(req_engine, pika_runner)
        if why:
            raise PlanError(why)

    set_dir = studio_paths.projects_dir(ROOT) / "prompts" / set_name
    set_dir.mkdir(parents=True, exist_ok=True)
    if not (set_dir / "promptset.json").exists():      # mark it a prompt set, so the ticked models can run in it too
        (set_dir / "promptset.json").write_text(json.dumps({"type": "prompts"}), encoding="utf-8")
    # plus a short random tag: two renders in one second (one per prompt line) wrote the same file name
    import uuid as _uuid
    stamp = _time.strftime("%Y%m%d_%H%M%S") + "_" + _uuid.uuid4().hex[:6]
    # The Seed box when it is filled in; otherwise a new seed each click. seed=-1 alone made the seed from the prompt
    # text, so Generate again gave the same picture (ComfyUI even returned it from its cache in 0 s).
    try:
        seed_req = int(str(r.body.get("seed") if r.body.get("seed") is not None else "").strip() or -1)
    except ValueError:
        seed_req = -1
    fresh = seed_req < 0

    # Resolve one or more reference images from uploaded base64(s) AND/OR cast/set reference path(s)
    ref_pngs: list[Path] = []
    refs_dir = set_dir / "refs"

    def _save_b64_ref(raw_b64: str, idx: int) -> None:
        from studio_app import upload_validation

        s = str(raw_b64 or "").strip()
        if not s:
            return
        raw, _img_ext = upload_validation.decode_verified_base64(s, kind="image", min_bytes=64)
        refs_dir.mkdir(parents=True, exist_ok=True)
        rp = refs_dir / f"ref_{stamp}_{idx}.png"
        rp.write_bytes(raw)
        ref_pngs.append(rp)

    def _add_rel_ref(rel_str: str) -> None:
        s = str(rel_str or "").strip()
        if not s:
            return
        cand = studio_paths.from_rel(s, ROOT).resolve()
        proj_root = studio_paths.projects_dir(ROOT).resolve()
        try:
            cand.relative_to(proj_root)
        except ValueError as e:
            raise PlanError("reference image must be inside projects/") from e
        if not (cand.is_file() and cand.stat().st_size > 100):
            raise PlanError(f"reference image not found: {s}")
        if cand not in ref_pngs:
            ref_pngs.append(cand)

    if r.body.get("image_base64"):
        _save_b64_ref(str(r.body["image_base64"]), 0)
    for idx_ex, ex_b64 in enumerate(r.body.get("extra_images_base64") or [], start=1):
        _save_b64_ref(str(ex_b64), idx_ex)
    if r.body.get("ref_path"):
        _add_rel_ref(str(r.body["ref_path"]))
    for rp_str in r.body.get("ref_paths") or []:
        _add_rel_ref(str(rp_str))

    ref_png: Path | None = ref_pngs[0] if ref_pngs else None

    st = ctr.get_style(style_id) if style_id else None
    style_pos = str(st.get("positives") or "") if st else ""
    style_neg = str(st.get("negatives") or "") if st else ""
    motion_cadence = str(st.get("motion_cadence") or "") if st else ""

    full_neg = ", ".join(x for x in (neg_raw, style_neg) if x)
    # Apply anatomical constraints based on prompt content
    from . import anatomical_constraints as anat
    full_neg = anat.build_anatomical_negatives(prompt_raw, full_neg)
    if len(ref_pngs) > 1:
        # Say which picture is which (by its file name, e.g. "Bix.png"): unnamed, FLUX.2 klein guessed and drew two Bixes or
        # gave the truck's look to the wrong subject (full test 02a, 2026-12-17)
        named = [_ref_label(p) for p in ref_pngs]
        which = ", ".join(f"image {i} is {n}" if n else f"image {i}" for i, n in enumerate(named, 1))
        img_prompt = (
            f"Use the {len(ref_pngs)} attached reference images ({which}). Keep each one's exact look, colours, outfit, "
            f"proportions and details from its image, each appearing once. "
            f"{prompt_raw}"
        )
    elif ref_png is not None:
        img_prompt = (
            "Keep the exact same character/subject identity, face, hair, clothing details, and proportions from the attached reference image. "
            f"{prompt_raw}"
        )
    else:
        img_prompt = prompt_raw
    if style_pos:
        img_prompt = f"{img_prompt}. Style: {style_pos}"

    img_dir = set_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    out_img = img_dir / f"single_{stamp}.png"
    img_url = f"/file/{set_name}/images/{out_img.name}"

    if mode == "image":
        from studio_app import prompt_formulas
        # the prompt goes to the model as typed; what its formula misses is said beside the picture
        follows = prompt_formulas.report(img_prompt, "i2i" if ref_pngs else "t2i", negative=full_neg)
        model_used = _render_keyframe_local_or_gemini(
            img_prompt,
            out_img,
            aspect_ratio=aspect_ratio,
            ref_images=ref_pngs if ref_pngs else None,
            engine=req_engine,
            seed=seed_req,
            fresh_seed=fresh,
            require_ref=bool(ref_pngs),
            bypass_cache=True,
            extra_negative=full_neg,
            as_typed=True,                 # Single Prompts: never cut or shorten what was typed
            formula="i2i" if ref_pngs else "t2i",
            model=model_id,  # Pass explicit model from request
        )
        rel_img_path = f"projects/prompts/{set_name}/images/{out_img.name}"
        prov_path = out_img.with_name(out_img.name + ".render.json")
        prov_doc = {
            "mode": "image",
            "set": set_name,
            "file": out_img.name,
            "rel_path": rel_img_path,
            "prompt": prompt_raw,
            "effective_prompt": img_prompt,
            "negative_prompt": full_neg,
            "model": model_used,
            "engine": req_engine,
            "style_id": style_id,
            "aspect_ratio": aspect_ratio,
            "seed": seed_req,
            "fresh_seed": fresh,
            "references": [studio_paths.to_rel(rp, ROOT) for rp in ref_pngs if rp.is_file()],
            "timestamp": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
        }
        try:
            prov_path.write_text(json.dumps(prov_doc, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            log.debug("single prompt provenance write failed: %s", e)
        return {
            "status": "ok",
            "mode": "image",
            "set": set_name,
            "url": img_url,
            "image_url": img_url,
            "rel_path": rel_img_path,
            "provenance_path": f"{rel_img_path}.render.json",
            "model": model_used,
            "style_id": style_id,
            "used_reference": bool(ref_pngs),
            "reference_count": len(ref_pngs),
            # the start picture of a Text to Video clip: the clip's own audit says it, with that formula
            "warnings": ([f"Prompt auditor: {follows['message']}"]
                         if follows["message"] and r.body.get("prompt_formula") != "t2v" else []),
            "prompt_formula": follows,
        }

    # Mode == "video": build or reuse opening frame from reference image(s) + prompt, then animate
    use_ref_directly = bool(r.body.get("use_ref_as_start_frame", False)) and ref_png is not None
    start_frame: Path
    start_frame_url = ""
    img_model = ""
    if use_ref_directly and ref_png is not None:
        start_frame = ref_png
    else:
        render_jobs.report(phase="picture", progress=0.01, step=None, total=None, label="Making the start picture", timing="")
        img_model = _render_keyframe_local_or_gemini(
            img_prompt,
            out_img,
            aspect_ratio=aspect_ratio,
            ref_images=ref_pngs if ref_pngs else None,
            engine=req_engine,
            seed=seed_req,
            fresh_seed=fresh,
            require_ref=bool(ref_pngs),
            bypass_cache=True,
            extra_negative=full_neg,
            as_typed=True,                 # Single Prompts: never cut or shorten what was typed
        )
        start_frame = out_img
        start_frame_url = img_url
    render_jobs.check_cancelled()                  # Cancel while the picture was made: stop before the video

    vid_dir = set_dir / "videos"
    vid_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = vid_dir / f"single_{stamp}.mp4"
    vid_url = f"/file/{set_name}/videos/{out_mp4.name}"
    vid_prompt = f"{prompt_raw}. Motion cadence: {motion_cadence}" if motion_cadence else prompt_raw
    # Automatic prompt audit (video_prompt_audit): no cuts, sound cues or filler; a scene lock (only what is in the
    # start picture, nothing new appears) and physics detail for the motion the typed prompt describes.
    from studio_app import video_prompt_audit
    # Pika makes the sound too and reads long prompts, so its sound cues stay and nothing is shortened.
    vid_audit = video_prompt_audit.audit_video_prompt(
        vid_prompt, duration=float(duration), silent=pika_runner is None, motion_text=prompt_raw,
        token_budget=None if pika_runner else video_prompt_audit.TOKEN_BUDGET,
        # Image to Video animates your picture; Text to Video makes its start picture first (also when another engine
        # made it, and the page says so)
        formula="t2v" if not use_ref_directly or r.body.get("prompt_formula") == "t2v" else "i2v", look=style_pos)
    vid_prompt = vid_audit["prompt"]
    # Wan's umT5 text encoder reads 512 tokens: a longer prompt is not cut here, but the model ignores its end, so say so
    from .single_prompts import approx_tokens
    vid_tokens = approx_tokens(vid_prompt)
    vid_warnings = ([f"⚠ This prompt is about {vid_tokens} tokens; the video model (Wan) reads only 512, "
                     "so it ignores the end of the prompt. Shorten it to be sure every word shapes the motion."] if vid_tokens > 512 else [])
    # The Seed box when it is filled in, else a new seed each click. (It was made from the prompt and the picture, so the
    # box did nothing and Image to Video gave the same clip again.)
    import random
    vid_seed = random.randint(1, 2_000_000_000) if fresh else seed_req
    prof = gpu_profile()
    runner_used = ""
    wan_failures: list[str] = []

    if pika_runner is not None:
        # Picked by name: a failure is shown as one, never replaced by the zoom over the still picture
        vid_warnings = []
        i2v_name = pika_flex.name(req_engine)
        made_s = pika_flex.clip_seconds(duration, req_engine)
        if made_s != duration:
            lo_s, hi_s = pika_flex.seconds_range(req_engine)
            vid_warnings.append(f"⚠ {i2v_name} makes clips of {lo_s} to {hi_s} seconds: this one is {made_s} s, not {duration} s.")
        if full_neg:
            vid_warnings.append(f"⚠ {i2v_name} has no negative prompt: the negative words were not used.")
        duration = made_s
        try:
            render_jobs.set_canceller(pika_runner.cancel)
            pika_flex.make_clip(req_engine, pika_runner, picture=start_frame, prompt=vid_prompt, seconds=duration, seed=vid_seed,
                                out_mp4=out_mp4, profile=prof, on_progress=render_jobs.report)
            runner_used = req_engine
        except Exception as e:
            render_jobs.check_cancelled()
            log.warning("single prompt %s failed: %s", req_engine, e)
            raise PlanError(f"{i2v_name} could not make the clip: {str(e)[-600:]}") from e
        finally:
            render_jobs.set_canceller(None)
    elif prof.get("tier") != "mac_8g_lite":
        if req_engine in ("auto", "wan_diffusers", "local"):
            try:
                w_runner = WanDiffusersRunner()
                if w_runner.is_installed():
                    render_jobs.set_canceller(w_runner.cancel)
                    w_runner.run({
                        "operation": "image_to_video",
                        "prompt": vid_prompt,
                        "reference_image_path": str(start_frame),
                        "duration_seconds": float(duration),
                        "seed": vid_seed,
                        "output_path": str(out_mp4),
                        "profile": prof,
                    }, on_progress=render_jobs.report)
                    if out_mp4.is_file() and out_mp4.stat().st_size > 100:
                        runner_used = "wan_diffusers"
                elif req_engine == "wan_diffusers":
                    # asked for by name but not installed: say so (the clip silently became a zoom over the still)
                    wan_failures.append("wan_diffusers: not installed (torch + diffusers are missing from the Studio's Python)")
            except Exception as e:
                render_jobs.check_cancelled()
                log.warning("single prompt wan_diffusers failed: %s", e)
                wan_failures.append(f"wan_diffusers: {str(e)[-300:]}")
            finally:
                render_jobs.set_canceller(None)
        if not runner_used and req_engine in ("auto", "wan2gp", "local"):
            try:
                wgp = Wan2GPRunner()
                if wgp.is_installed():
                    render_jobs.set_canceller(wgp.cancel)
                    # Wan2GP names its own file: _run_wan2gp_clip runs it in a temp folder and moves its clip to
                    # out_mp4, so no `*_seed*.mp4` copy is left beside it.
                    _run_wan2gp_clip(wgp, {
                        "model_id": wgp.i2v_model_id(),
                        "prompt": vid_prompt,
                        "negative_prompt": full_neg,
                        "image_start": str(start_frame),
                        "seed": vid_seed,
                        "duration_seconds": float(duration),
                        "profile": prof,
                        # CFG > 1 on Lightning only for a negative the person typed: the style's own negatives at
                        # CFG 2 carve dark rectangles into the clip (see _v2_video_render)
                        "guidance_scale": None if str(neg_raw or "").strip() else 1.0,
                    }, out_mp4, on_progress=render_jobs.report)
                    if out_mp4.is_file() and out_mp4.stat().st_size > 100:
                        runner_used = "wan2gp"
                elif req_engine == "wan2gp":
                    wan_failures.append("Wan2GP: not installed (.local_ai/Wan2GP is missing)")
            except Exception as e:
                render_jobs.check_cancelled()          # stopped from the page: no animatic in its place
                log.warning("single prompt wan2gp failed: %s", e)
                wan_failures.append(f"Wan2GP: {str(e)[-300:]}")
            finally:
                render_jobs.set_canceller(None)

    render_jobs.check_cancelled()
    if not runner_used or not out_mp4.is_file():
        # Smooth camera Ken Burns / gentle push-in animatic fallback using FFmpeg so a playable MP4 is always returned
        ffmpeg = post_tools._ffmpeg_bin()
        frames = duration * 24
        vf = (
            f"scale=1280:720:force_original_aspect_ratio=decrease,"
            f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
            f"zoompan=z='min(zoom+0.0012,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=24"
        )
        cmd = [
            ffmpeg, "-v", "error", "-y",
            "-i", str(start_frame),
            "-t", str(duration),
            "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
            str(out_mp4),
        ]
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise PlanError(f"Video synthesis failed: {proc.stderr[-250:]}")
        runner_used = "local_i2v_animatic"

    # Per-clip provenance beside the clip (like the image's .render.json): seed, style, prompt, model, start picture.
    rel_vid_path = f"projects/prompts/{set_name}/videos/{out_mp4.name}"
    try:
        out_mp4.with_name(out_mp4.name + ".render.json").write_text(json.dumps({
            "mode": "video", "set": set_name, "file": out_mp4.name, "rel_path": rel_vid_path,
            "prompt": prompt_raw, "effective_prompt": vid_prompt, "negative_prompt": full_neg,
            "model": runner_used, "image_model": img_model, "engine": req_engine, "style_id": style_id,
            "aspect_ratio": aspect_ratio, "duration": duration, "seed": vid_seed,
            "start_frame": studio_paths.to_rel(start_frame, ROOT) if start_frame.is_file() else "",
            "references": [studio_paths.to_rel(rp, ROOT) for rp in ref_pngs if rp.is_file()],
            "timestamp": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
        }, indent=2, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError) as e:
        log.debug("single prompt video provenance write failed: %s", e)

    return {
        "status": "ok",
        "mode": "video",
        "set": set_name,
        "provenance_path": f"{rel_vid_path}.render.json",
        "url": vid_url,
        "video_url": vid_url,
        "start_frame_url": start_frame_url,
        "image_model": img_model,
        "model": runner_used,
        "style_id": style_id,
        "duration": duration,
        "warnings": (vid_warnings if runner_used in ("wan_diffusers", "wan2gp", *pika_flex.ENGINES) else
                     # the animatic is a slow zoom over the start picture: say why Wan did not make the clip (a crash
                     # such as Wan2GP's half-update went unnoticed, as the render still "succeeded")
                     [f"⚠ Wan did not make this clip, so it is a slow zoom over the start picture. {f}"
                      for f in (wan_failures or ["No local video engine ran for this request."])])
                    + [f"Prompt auditor: {x['message']} (“{x['words']}”)" if x.get("words") else f"Prompt auditor: {x['message']}"
                       for x in vid_audit["findings"] if not x.get("fixed")],
        "prompt": vid_prompt,
        "prompt_audit": {"findings": vid_audit["findings"], "physics": vid_audit["physics"],
                         "summary": video_prompt_audit.summary(vid_audit)},
        "used_reference": bool(ref_pngs),
        "reference_count": len(ref_pngs),
    }


def _one_canvas(prompt: str, refs: list[Path], out_png: Path, *, engine: str, seed_key: str, want: int,
                tries: int = 3) -> tuple[str, list[tuple[int, int]], int]:
    """A reference sheet drawn in one 21:9 picture (views share their details), redrawn with another seed until it
    holds `want` separate figures. Returns (model, figure spans, tries used)."""
    import hashlib


    model, spans = "", []
    for i in range(tries):
        seed = (int.from_bytes(hashlib.sha256(f"{seed_key}:{i}".encode()).digest()[:4], "little") % 2_000_000_000) + 1
        model = _render_keyframe_local_or_gemini(prompt, out_png, aspect_ratio="21:9", ref_images=refs, engine=engine,
                                                 seed=seed, bypass_cache=True, require_ref=True, as_typed=True)
        spans = turnaround_sheet.split_views(out_png, want)
        if len(spans) >= want:
            return model, spans, i + 1
    return model, spans, tries


def _record_look(pd: Path, name: str) -> str:
    """The look of a character with a cast record, from its fields (cast_records.compile_token); "" without one."""
    import cast_records

    rec, _kind = _record_of(pd, name)
    return cast_records.compile_token(rec) if rec and rec.get("who") else ""


def _record_of(pd: Path, name: str) -> tuple[dict[str, Any], str]:
    """(the character's cast record, its kind: person / machine / creature / animal) from the continuity book."""
    import cast_records
    import continuity_book

    ent = cast_records.find([c for c in (continuity_book.load(pd) or {}).get("characters") or [] if isinstance(c, dict)],
                            name) or {}
    rec = ent.get("record") if isinstance(ent.get("record"), dict) else {}
    return rec, str(rec.get("kind") or "person")


def _front_view(pd: Path, name: str, outfit_id: str = "default") -> tuple[Path, str, str]:
    import character_identity

    safe = character_identity.safe_char_slug(name)
    # the outfit id becomes part of a file name: letters, digits, _ and - only (no "..", no slashes)
    outfit_id = "".join(c for c in str(outfit_id or "").strip().lower() if c.isalnum() or c in "_-") or "default"
    tag = "" if outfit_id == "default" else f"_{outfit_id}"
    t_dir = pd / "assets" / "turnarounds"
    # outfit 1's front is often the plain <safe>_front.png (drawn before outfits were numbered): Mom's sheets stopped here
    front = _ring_picture(t_dir, safe, outfit_id, "front") or t_dir / f"{safe}{tag}_front.png"
    if not (front.is_file() and front.stat().st_size > 100):
        raise PlanError(f"Render or upload the front view of {name} first: every other view is drawn from it.")
    return front, safe, tag


@route("POST", "/api/v2_turnaround_views")
def _v2_turnaround_views(r: Request):
    """Step 12: the three-quarter, side and back views drawn in ONE canvas from the approved front view, so every view
    shares the same details (the requirement's "generated in one canvas"), then cut apart into
    `<char>_three_quarter.png`, `<char>_profile.png` and `<char>_back.png` (only the views not drawn yet: a drawn view
    is never replaced); the canvas is `<char>_views.png`."""

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("character") or "").strip()
    if not slug or not name:
        raise PlanError("project and character are required")
    pd = pdir(slug, "book")
    front, safe, tag = _front_view(pd, name, str(r.body.get("outfit_id") or "default"))
    t_dir = front.parent
    _rec, kind = _record_of(pd, name)
    sheet = t_dir / f"{safe}{tag}_views.png"
    hand = turnaround_prompts.hand(pd, name, str(r.body.get("outfit_id") or "default"), "canvas")
    prompt = hand["prompt"] if hand else turnaround_sheet.one_canvas_prompt(name, kind)
    # every main view drawn: the picture is built from them (exact, no drawing); drawn in one pass, Rex got two
    # tails, an extra ear and no side view
    oid = tag.lstrip("_") or "default"
    drawn = [(v, pth) for v in turnaround_sheet.RING_VIEWS if (pth := _ring_picture(t_dir, safe, oid, v)) is not None]
    if all(v in dict(drawn) for v in turnaround_sheet.VIEW_ORDER):
        if r.body.get("prompt_only"):
            return {"prompts": [{"prompt": f"Built from the {len(drawn)} views already drawn, in turning order; nothing is drawn."}]}
        turnaround_sheet.compose_ring_sheet([pth for _v, pth in drawn], sheet)
        turnaround_prompts.forget(pd, sheet)
        return {"status": "ok", "character": name, "model": "built from the drawn views", "tries": 0,
                "figures": len(drawn), "views": {}, "sheet_url": f"/file/{slug}/assets/turnarounds/{sheet.name}",
                "message": ""}
    if r.body.get("prompt_only"):
        return {"prompts": [{"prompt": prompt}]}
    model, spans, used = _one_canvas(prompt, [front], sheet, engine=str(r.body.get("engine") or "auto").lower(),
                                     seed_key=f"{slug}:{safe}{tag}:views", want=4)
    saved: dict[str, str] = {}
    if len(spans) >= 4:
        for view, img in zip(turnaround_sheet.VIEW_ORDER, turnaround_sheet.crop_views(sheet, spans)):
            if view == "front":
                continue                          # the approved front view stays the identity
            if _ring_picture(t_dir, safe, tag.lstrip("_") or "default", view) is not None:
                continue                          # a view already drawn is kept: the canvas wrote over Bits's views
            dest = t_dir / f"{safe}{tag}_{view}.png"
            img.save(dest)
            turnaround_prompts.keep(pd, dest, [{"label": "Cut from the one canvas, drawn with", "prompt": prompt}], model)
            saved[view] = f"/file/{slug}/assets/turnarounds/{dest.name}"
    turnaround_prompts.keep(pd, sheet, [{"prompt": prompt}], model)
    try:
        step_files.save_titled_prompt(pd, step_numbers.TURNAROUNDS, f"{name} views{tag.replace('_', ' ')}",   # "BITS views outfit2"
                                      "one-canvas turnaround prompt", prompt)
    except (OSError, ValueError) as e:
        log.warning("could not save the Step 12 views prompt of %s: %s", name, e)
    return {"status": "ok" if saved else "incomplete", "character": name, "model": model, "tries": used,
            "figures": len(spans), "views": saved, "sheet_url": f"/file/{slug}/assets/turnarounds/{sheet.name}",
            "message": "" if saved else f"The canvas held {len(spans)} views instead of 4 after {used} tries: "
                                        "draw it again or upload the views."}


@route("POST", "/api/v2_expression_sheet")
def _v2_expression_sheet(r: Request):
    """Step 11: the character's expression & pose sheet in one canvas from the approved front view
    (`<char>_expressions.png`): four expressions of a person's head, three full-body poses of anything else."""

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("character") or "").strip()
    if not slug or not name:
        raise PlanError("project and character are required")
    pd = pdir(slug, "book")
    front, safe, tag = _front_view(pd, name, str(r.body.get("outfit_id") or "default"))
    _rec, kind = _record_of(pd, name)
    out = front.parent / f"{safe}{tag}_expressions.png"
    rec_desc = ", ".join(str(_rec.get(k) or "") for k in ("who", "build", "face", "features") if _rec.get(k))
    kind = turnaround_sheet.expression_kind(kind, name, rec_desc or str(r.body.get("desc") or ""))
    prompt = turnaround_sheet.expression_sheet_prompt(name, kind)
    hand = turnaround_prompts.hand(pd, name, str(r.body.get("outfit_id") or "default"), "expressions")
    if hand and kind not in ("quadruped", "person"):   # one prompt (a person or animal has one per figure)
        prompt = hand["prompt"]
    if r.body.get("prompt_only"):
        if kind == "person":                    # what is drawn: each figure on its own
            return {"prompts": [{"label": n_, "prompt": turnaround_sheet.person_expression_prompt(name, e_)}
                                for n_, e_ in turnaround_sheet.PERSON_EXPRESSIONS]}
        if kind == "quadruped":
            return {"prompts": [{"prompt": turnaround_sheet.quadruped_pose_prompt(name, p_)}
                                for p_ in turnaround_sheet.QUADRUPED_POSES]}
        return {"prompts": [{"prompt": prompt}]}
    want = turnaround_sheet.expression_sheet_count(kind)
    if kind in ("quadruped", "person"):
        import hashlib
        import tempfile
        # each pose drawn on its own, then set side by side: three dogs in one pass lost a paw, grew a tail and dropped
        # the collar (Rex)
        wears = ""
        try:
            rows = json.loads((step_home.cast_dir(pd) / "wardrobe_states.json").read_text(encoding="utf-8")).get(safe) or []
            idx = int(tag.lstrip("_outfit") or 1) - 1 if tag else 0
            row = rows[idx] if 0 <= idx < len(rows) else {}
            wears = turnaround_sheet.worn_from_behind(str(row.get("wardrobe") or "")).split(";")[0].replace(", seen from behind", "")
            wears = wears.removeprefix("wearing ").strip()
        except (OSError, ValueError, AttributeError):
            pass
        model, pieces = "", []
        with tempfile.TemporaryDirectory(prefix="studio-poses-") as tmp_:
            if kind == "person":                        # four heads, each drawn on its own (Sam's sheet lost one)
                prompts = [turnaround_sheet.person_expression_prompt(name, e) for _n, e in turnaround_sheet.PERSON_EXPRESSIONS]
            else:
                prompts = [turnaround_sheet.quadruped_pose_prompt(name, p_, wears) for p_ in turnaround_sheet.QUADRUPED_POSES]
            ref = front
            if kind == "person":                        # framed head and shoulders, so the heads come out framed so
                ref = turnaround_sheet.head_and_shoulders(front, Path(tmp_) / "head.png")
            for i, one_prompt in enumerate(prompts):
                one = Path(tmp_) / f"pose{i}.png"
                side = (_ring_picture(front.parent, safe, tag.lstrip("_") or "default", "profile")
                        if i == 0 and kind == "quadruped" else None)
                if side is not None:                    # standing side-on is the drawn 90-degree view: used as it is
                    pieces.append(side)                 # (Klein drew it with crossed front legs)
                    continue
                seed = (int.from_bytes(hashlib.sha256(f"{slug}:{safe}{tag}:pose{i}".encode()).digest()[:4], "little")
                        % 2_000_000_000) + 1
                model = _render_keyframe_local_or_gemini(one_prompt, one,
                                                         aspect_ratio="1:1" if kind == "quadruped" else "3:4", ref_images=[ref],
                                                         engine=str(r.body.get("engine") or "auto").lower(), seed=seed,
                                                         bypass_cache=True, require_ref=True, as_typed=True)
                if one.is_file() and one.stat().st_size > 100:
                    pieces.append(one)
            if pieces:
                turnaround_sheet.compose_ring_sheet(pieces, out)
        prompt = "\n".join(prompts)
        turnaround_prompts.keep(pd, out, [{"prompt": prompt}], model)
        return {"status": "ok" if len(pieces) >= want else "incomplete", "character": name, "kind": kind,
                "sheet": "expressions" if kind == "person" else "poses", "model": model, "tries": 1, "figures": len(pieces),
                "image_url": f"/file/{slug}/assets/turnarounds/{out.name}"}
    model, spans, used = _one_canvas(prompt, [front], out, engine=str(r.body.get("engine") or "auto").lower(),
                                     seed_key=f"{slug}:{safe}{tag}:expressions", want=want)
    turnaround_prompts.keep(pd, out, [{"prompt": prompt}], model)
    return {"status": "ok" if len(spans) >= want else "incomplete", "character": name, "kind": kind,
            "sheet": "expressions" if kind == "person" else "poses", "model": model, "tries": used,
            "figures": len(spans), "image_url": f"/file/{slug}/assets/turnarounds/{out.name}"}


@route("POST", "/api/v2_cast_lineup")
def _v2_cast_lineup(r: Request):
    """Step 12: the scale line-up, the cast side by side on one ground line at their true relative size
    (`assets/turnarounds/cast_lineup.png`). With the screenplay's sizes (Step 08, item_sizes.py) it is measured, not
    drawn: every character's front view scaled to its real height (size_scale.lineup); {"names": [...]} makes the
    line-up of a group (lineup_<names>.png). Without sizes, the image model draws it (up to 4)."""
    import cast_records
    import continuity_book
    import character_identity
    import item_sizes
    import size_scale

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    t_dir = pd / "assets" / "turnarounds"
    if item_sizes.load(pd).get("items"):
        cast = [str(c.get("name")) for c in (continuity_book.load(pd) or {}).get("characters") or []
                if isinstance(c, dict) and c.get("name")]
        group = [str(n) for n in r.body.get("names") or [] if str(n).strip()]
        got = size_scale.lineup(pd, group or cast, t_dir, None if group else t_dir / "cast_lineup.png")
        if got.get("status") == "ok":
            name = Path(got["path"]).name
            return {"status": "ok", "scaled": True, "characters": [f["name"] for f in got["figures"]],
                    "figures": len(got["figures"]), "sizes": got["figures"], "left_out": got["left_out"],
                    "image_url": f"/file/{slug}/assets/turnarounds/{name}"}
        if group:                                     # a group's line-up is never the whole cast drawn by a model
            return {"status": "skipped", "scaled": False, "message": got.get("message") or "", "left_out": got.get("left_out") or []}
    names, heights, refs = [], [], []
    for c in (continuity_book.load(pd) or {}).get("characters") or []:
        if not isinstance(c, dict) or len(refs) >= 4:
            continue
        front = t_dir / f"{character_identity.safe_char_slug(str(c.get('name') or ''))}_front.png"
        if not (front.is_file() and front.stat().st_size > 100):
            continue
        rec = c.get("record") if isinstance(c.get("record"), dict) else {}
        names.append(str(c.get("name")))
        heights.append(cast_records.clean_field(rec.get("build") or ""))
        refs.append(front)
    if len(refs) < 2:
        return {"status": "skipped", "message": "A line-up needs the front views of at least 2 characters."}
    out = t_dir / "cast_lineup.png"
    prompt = turnaround_sheet.lineup_prompt(names, heights)
    model, spans, used = _one_canvas(prompt, refs, out, engine=str(r.body.get("engine") or "auto").lower(),
                                     seed_key=f"{slug}:lineup:{'|'.join(names)}", want=len(refs))
    return {"status": "ok" if len(spans) >= len(refs) else "incomplete", "characters": names, "model": model,
            "tries": used, "figures": len(spans), "image_url": f"/file/{slug}/assets/turnarounds/{out.name}"}


@route("POST", "/api/v2_turnaround_sheet")
def _v2_turnaround_sheet(r: Request):
    """Generate a 4:3 3-Panel Pro Character Sheet (Front Close-Up Portrait | Full Body Front | Full Body Back)
    by rendering each panel as a clean, anatomically constrained single-subject studio view (reusing existing Step 12 Front View
    when available) and stitching them into a crisp 1600x1200 4:3 sheet with Pillow to prevent limb bleeding & stray props."""
    import tempfile

    import character_identity
    import character_types_registry as ctr

    slug = str(r.body.get("project") or "").strip()
    char_name = str(r.body.get("character") or "").strip()
    if not slug or not char_name:
        raise PlanError("project and character are required")
    outfit_id = "".join(c for c in str(r.body.get("outfit_id") or "default").strip().lower() if c.isalnum() or c in "_-") or "default"
    desc = str(r.body.get("desc") or "").strip()
    wardrobe = str(r.body.get("wardrobe") or "").strip()
    if wardrobe.lower() == "no clothing or accessories":     # cast_records.NO_OUTFIT: nothing worn, nothing to draw
        wardrobe = ""                                       # ("Wearing: no clothing" puts clothing in the picture)
    sheet_mode = str(r.body.get("sheet_mode") or "auto").strip().lower()
    req_engine = str(r.body.get("engine") or "auto").strip().lower()

    pd = pdir(slug, "book")
    safe = character_identity.safe_char_slug(char_name)
    t_dir = pd / "assets" / "turnarounds"
    t_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{safe}_sheet.png" if outfit_id == "default" else f"{safe}_{outfit_id}_sheet.png"
    out_png = t_dir / fname

    # Resolve style: explicit style_id -> sheet_mode -> character style_override -> hybrid_mode -> book look
    look = str(r.body.get("style_id") or "").strip()
    gp_doc: dict[str, Any] = {}
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp_doc = json.loads(gp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            gp_doc = {}
    raw_hm_sh = gp_doc.get("hybrid_mode")
    hm: dict[str, Any] = raw_hm_sh if isinstance(raw_hm_sh, dict) else {}

    full_ch = character_tokens.load_character(slug, char_name)
    archetype_str = str(full_ch.get("archetype") or "") if isinstance(full_ch, dict) else ""
    if not look:
        if sheet_mode == "realistic":
            look = str(hm.get("live_style") or "live_action")
        elif sheet_mode == "2d":
            look = str(hm.get("cartoon_style") or "vintage_1940s_2d")
        elif isinstance(full_ch, dict) and str(full_ch.get("style_override") or "").strip():
            look = str(full_ch["style_override"]).strip()
        elif hm.get("enabled"):
            look = str(hm.get("cartoon_style") or "vintage_1940s_2d")
        else:
            look = str(r.body.get("look") or gp_doc.get("look") or "live_action")

    st = ctr.get_style(look)
    style_pos = str((st or {}).get("positives") or "photorealistic studio portrait")
    style_neg = str((st or {}).get("negatives") or "")

    # Gather best available reference image (Step 11 uploaded photo -> Step 12 Front View)
    cast_ref_path: Path | None = None
    cast_ref_dir = step_home.cast_pictures(pd)
    if cast_ref_dir.is_dir():
        for cand in sorted(cast_ref_dir.glob(f"{safe}_ref.*")):
            if cand.is_file() and cand.stat().st_size > 100:
                cast_ref_path = cand
                break
    front_view_path: Path | None = None
    for cand in (t_dir / f"{safe}_{outfit_id}_front.png", t_dir / f"{safe}_front.png"):
        if cand.is_file() and cand.stat().st_size > 100:
            front_view_path = cand
            break

    own_front = front_view_path is not None and front_view_path.name == f"{safe}_{outfit_id}_front.png"
    # this outfit's own front view first: the Step 11 photo shows the main outfit and drew a mix of both on a second one
    base_ref = front_view_path if own_front else (cast_ref_path or front_view_path)
    desc, wardrobe = turnaround_sheet.outfit_subject(desc, wardrobe)    # Rex's outfit1 sheet drew collar and vest
    clean_subject = turnaround_sheet.sanitize_turnaround_subject(desc, wardrobe)
    subject = f"{char_name} ({clean_subject})" if clean_subject else char_name
    quad = turnaround_sheet.is_quadruped(char_name, clean_subject or desc, archetype_str)
    insect = turnaround_sheet.is_insect(char_name, clean_subject or desc, archetype_str)
    pos_front_anat, _pos_back_anat, anat_neg = turnaround_sheet.anatomy_clauses(char_name, clean_subject or desc, archetype_str)
    insect_extra_neg = "8 legs, 4 pairs of legs, spider legs, extra legs, 4 antennae, extra antennae" if insect else ""
    import world_rules
    mine = world_rules.quietly(pd, world_rules.TURNAROUNDS, names=[char_name])       # the user's rules about this character
    panel_neg = ", ".join(x for x in (style_neg, anat_neg, insect_extra_neg, mine["avoid"]) if x)

    fresh_seed = bool(r.body.get("fresh_seed", False))
    canon_key = character_identity.canonical_character_key(char_name, overrides=character_identity.load_identity_overrides(pd))

    prompt_only = bool(r.body.get("prompt_only"))
    panel_prompts: list[dict[str, str]] = []

    # Render each panel cleanly as a single isolated 1:1 subject (triggers single_subject=True across all runners,
    # eliminating multi-panel negative-prompt conflicts, limb bleeding across panels, and stray screenplay props).
    def _render_panel_with_qa(
        panel_prompt: str,
        panel_out: Path,
        refs: list[Path] | None,
        *,
        panel_view: str,
        panel_label: str,
        panel_key: str,
        check_qa: bool,
        panel_aspect: str = "9:16",
    ) -> tuple[str, str]:
        if mine["say"] and mine["say"] not in panel_prompt:
            panel_prompt = f"{panel_prompt.rstrip()} {mine['say']}."
        shown = {"label": panel_label, "prompt": _succinct_image_prompt(panel_prompt), "negative": panel_neg}
        panel_prompts.append(shown)
        if prompt_only:
            return "", ""
        panel_seed = (
            -1
            if fresh_seed
            else turnaround_sheet.deterministic_panel_seed(
                slug, canon_key or safe, outfit_id, look, panel_key, refs, subject
            )
        )
        used = _render_keyframe_local_or_gemini(
            panel_prompt,
            panel_out,
            aspect_ratio=panel_aspect,
            ref_images=refs if refs else None,
            engine=req_engine,
            view=panel_view,
            seed=panel_seed,
            require_ref=bool(refs),
            bypass_cache=fresh_seed,
            fresh_seed=fresh_seed,
            extra_negative=panel_neg,
        )
        qa_note = ""
        if check_qa and panel_out.is_file():
            ok, issue = turnaround_sheet.check_panel_anatomy_ollama(
                panel_out, char_name, quadruped=quad, insect=insect, panel_label=panel_label
            )
            if not ok:
                qa_note = f"{panel_label} re-rolled ({issue})"
                retry_prompt = f"{panel_prompt} Strictly centered single isolated subject with exact natural limb count and bare studio floor."
                shown["prompt"] = _succinct_image_prompt(retry_prompt)
                retry_seed = ((panel_seed + 7919) % 2_000_000_000) + 1 if panel_seed > 0 else -1
                used = _render_keyframe_local_or_gemini(
                    retry_prompt,
                    panel_out,
                    aspect_ratio=panel_aspect,
                    ref_images=refs if refs else None,
                    engine=req_engine,
                    view=panel_view,
                    seed=retry_seed,
                    require_ref=bool(refs),
                    bypass_cache=True,
                    extra_negative=panel_neg,
                )
        return used, qa_note

    qa_notes: list[str] = []
    models_used: list[str] = []
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp_dir = Path(tmp_s)
        p_portrait = tmp_dir / "panel1_portrait.png"
        p_front = tmp_dir / "panel2_front.png"
        p_back = tmp_dir / "panel3_back.png"

        # Panel 2 (Center): Full Body Front View — reuse approved Step 12 Front View directly when in auto mode!
        if front_view_path is not None and sheet_mode == "auto" and not r.body.get("style_id"):
            shutil.copy2(front_view_path, p_front)
            models_used.append("reused_front_view")
            panel_prompts.append({"label": "Full Body Front", "prompt": "(the Front View above, used as it is)"})
        else:
            front_ref_clause = (
                f"Keep the exact same character ({char_name}) from the reference image — identical face, hair, body proportions, and outfit — "
                if base_ref
                else f"Solo character portrait of {subject}: "
            )
            prompt_front = (
                f"{front_ref_clause}{pos_front_anat}. "
                f"Subject details: {subject}. Style: {style_pos}. Soft even studio lighting."
            )
            m_front, q_front = _render_panel_with_qa(
                prompt_front,
                p_front,
                [base_ref] if base_ref else None,
                panel_view="front",
                panel_label="Full Body Front",
                panel_key="front",
                check_qa=True,
            )
            models_used.append(m_front)
            if q_front:
                qa_notes.append(q_front)

        # Panel 1 (Left): Front Close-Up Portrait (conditioned on a tight head-and-shoulders crop of Panel 2 / base_ref
        # so the edit model actually frames a close-up portrait instead of repeating the full-body standing view!)
        src_for_portrait = p_front if p_front.is_file() else base_ref
        if src_for_portrait is not None and src_for_portrait.is_file():
            p_portrait_ref = turnaround_sheet.make_portrait_reference_crop(src_for_portrait, tmp_dir / "panel1_portrait_ref.png")
            portrait_ref = [p_portrait_ref]
        else:
            portrait_ref = None
        portrait_subj = turnaround_sheet.extract_portrait_subject(subject)
        if insect:
            prompt_portrait = (
                f"Keep the exact same insect ({char_name}) from the reference image — preserve the exact same shell colors, halftone shading, black ink linework, head shape, compound eyes, and {style_pos} style — "
                "tight zoomed-in head-only close-up portrait showing only the head, large black compound eyes, mouthparts, and two slender antennae with generous studio margin above the antennae tips, cropped cleanly below the chin/mouthparts, facing straight forward at camera, "
                f"exact same neutral light-gray studio backdrop as the reference image, soft even studio lighting. Subject details: {portrait_subj}."
            )
        elif turnaround_sheet.is_non_humanoid(char_name, subject, archetype_str):
            prompt_portrait = (
                f"Keep the exact same animal/creature ({char_name}) from the reference image — identical head, eyes, ears/antennae, fur/coat markings, and {style_pos} style — "
                "framed as a tight head-and-shoulders close-up portrait showing head, face, neck, and upper chest ONLY (cropped at upper chest, no legs or tail), facing straight forward at camera, "
                f"empty plain solid neutral light-gray studio backdrop, soft even studio lighting. Subject details: {portrait_subj}."
            )
        else:
            prompt_portrait = (
                f"Keep the exact same character ({char_name}) from the reference image — identical face, eyes, hair, expression, collar, and {style_pos} style — "
                "framed as a tight head-and-shoulders close-up portrait from mid-chest up facing straight forward at camera, "
                f"empty plain solid neutral light-gray studio backdrop, soft even studio lighting. Subject details: {portrait_subj}."
            )
        m_port, q_port = _render_panel_with_qa(
            prompt_portrait,
            p_portrait,
            portrait_ref,
            panel_view="front",
            panel_label="Close-Up Portrait",
            panel_key="portrait",
            check_qa=insect,
        )
        models_used.append(m_port)
        if q_port:
            qa_notes.append(q_port)

        # Panel 3 (Right): Full Body Back View (conditioned on Panel 2 so hair, silhouette, and outfit back match 100%,
        # omitting front-chest logos/emblems so they aren't stamped onto the back of the shirt).
        # For insects, prefer the existing profile/3-quarter view as reference so the edit model does not
        # lock onto the front-facing eyes and head from Panel 2.
        # the Back View above, used as it is, as the front panel is (a sheet drawn on its own lost the pilot's cap);
        # not drawn yet: drawn with the back view's own prompt, word for word
        back_view_path = _ring_picture(t_dir, safe, outfit_id, "back")
        reuse_back = back_view_path is not None and sheet_mode == "auto" and not r.body.get("style_id")
        back_ref = [p_front] if p_front.is_file() else ([base_ref] if base_ref else None)
        if insect and front_view_path is not None and "_front.png" in front_view_path.name:
            for _alt_suffix in ("_profile.png", "_three_quarter.png"):
                _alt_p = front_view_path.with_name(front_view_path.name.replace("_front.png", _alt_suffix))
                if _alt_p.is_file():
                    back_ref = [_alt_p]
                    break
        prompt_back = ""
        if not reuse_back:
            try:
                same = _v2_turnaround_render(Request(query={}, body={
                    "project": slug, "character": char_name, "outfit_id": outfit_id, "view": "back",
                    "desc": str(r.body.get("desc") or ""), "wardrobe": str(r.body.get("wardrobe") or ""),   # as the page sends them
                    "look": r.body.get("look") or "", "engine": req_engine, "prompt_only": True}))
                prompt_back = str(((same.get("prompts") or [{}])[0]).get("prompt") or "")
            except Exception as e:  # noqa: BLE001 - the sheet's own back words still draw a back
                log.warning("the back view prompt of %s could not be worked out for the sheet: %s", char_name, e)
        if reuse_back:
            shutil.copy2(back_view_path, p_back)
            models_used.append("reused_back_view")
            panel_prompts.append({"label": "Full Body Back", "prompt": "(the Back View above, used as it is)"})
        else:
            prompt_back = prompt_back or turnaround_sheet.back_view_prompt(
                char_name, clean_subject or desc, archetype_str, style=style_pos,
                details=turnaround_sheet.extract_back_subject(
                    subject, clothed=not turnaround_sheet.is_non_humanoid(char_name, clean_subject or desc, archetype_str)),
            )
            m_back, q_back = _render_panel_with_qa(
                prompt_back,
                p_back,
                back_ref,
                panel_view="front",
                panel_label="Full Body Back",
                panel_key="back",
                check_qa=True,
                panel_aspect="1:1" if insect else "9:16",
            )
            models_used.append(m_back)
            if q_back:
                qa_notes.append(q_back)

        if prompt_only:
            return {"prompts": panel_prompts}
        turnaround_sheet.compose_3panel_sheet([p_portrait, p_front, p_back], out_png)
        if _is_monochrome_project(str(look or ""), "", pd):
            _enforce_monochrome_png(out_png)

    model_used = next((m for m in models_used if m and m not in ("reused_front_view", "reused_back_view")),
                      models_used[0] if models_used else "local")
    turnaround_prompts.keep(pd, out_png, panel_prompts, model_used)
    return {
        "status": "ok",
        "character": char_name,
        "outfit_id": outfit_id,
        "style_id": look,
        "sheet_url": f"/file/{slug}/assets/turnarounds/{fname}",
        "rel_path": f"projects/books/{slug}/assets/turnarounds/{fname}",
        "used_reference": bool(base_ref),
        "reused_front_view": bool(front_view_path is not None and sheet_mode == "auto" and not r.body.get("style_id")),
        "qa_notes": qa_notes,
        "model": model_used,
    }


@route("POST", "/api/v2_keyframe_hybrid_pass")
@keyframe_busy.one_at_a_time("The hybrid pass")
def _v2_keyframe_hybrid_pass(r: Request):
    """Two-Pass 2D-Meets-Realism Keyframe Renderer:
    - pass_num=1: Render Live-Action Plate with planned empty spaces (FREE SPACE gaps) -> keyframes/<sid>_pass1.png
    - pass_num=2: Lock Pass 1 + composite 2D cartoon cast sheets via multi-ref FLUX.2-klein-4B -> keyframes/<sid>.png"""
    import character_types_registry as ctr

    slug = str(r.body.get("project") or "").strip()
    shot_id = str(r.body.get("id") or "").strip()
    pass_num = int(r.body.get("pass_num") or 1)
    if not slug or not shot_id or pass_num not in (1, 2):
        raise PlanError("project, id, and pass_num (1 or 2) are required")

    pd = pdir(slug, "book")
    kf_dir = pd / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    pass1_png = kf_dir / f"{shot_id}_pass1.png"
    final_png = kf_dir / f"{shot_id}.png"

    prompt_raw = str(r.body.get("prompt") or "").strip()
    gap_notes = str(r.body.get("gap_notes") or "").strip()
    placement_notes = str(r.body.get("placement_notes") or "").strip()
    cartoon_refs_rel = [str(x).strip() for x in (r.body.get("cartoon_refs") or []) if str(x).strip()]
    live_refs_rel = [str(x).strip() for x in (r.body.get("live_refs") or []) if str(x).strip()]
    req_engine = str(r.body.get("engine") or "auto").strip().lower()

    gp_doc: dict[str, Any] = {}
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp_doc = json.loads(gp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            gp_doc = {}
    raw_hm_sh = gp_doc.get("hybrid_mode")
    hm: dict[str, Any] = raw_hm_sh if isinstance(raw_hm_sh, dict) else {}
    cartoon_style_id = str(r.body.get("cartoon_style") or hm.get("cartoon_style") or "vintage_1940s_2d").strip()
    live_st = ctr.get_style(str(hm.get("live_style") or "live_action"))
    cartoon_st = ctr.get_style(cartoon_style_id)

    def _resolve_book_refs(rels: list[str]) -> list[Path]:
        out_p: list[Path] = []
        for rel in rels:
            cand = (pd / rel.lstrip("/")).resolve()
            if not cand.is_file():
                cand = studio_paths.from_rel(rel, ROOT).resolve()
            if cand.is_file() and cand.stat().st_size > 100 and cand not in out_p:
                out_p.append(cand)
        return out_p

    if pass_num == 1:
        live_refs = _resolve_book_refs(live_refs_rel)
        live_pos = str((live_st or {}).get("positives") or "cinematic 35mm live-action film still, warm practical lighting")
        gap_txt = gap_notes or "the empty chair to the right, the open table foreground, and the open air above"
        p1_prompt = (
            f"PASS 1 LIVE-ACTION PLATE ONLY (NO CARTOONS YET): {prompt_raw}. "
            f"Style: {live_pos}. "
            f"IMPORTANT: Keep clear empty spaces reserved where 2D cartoon characters will be added in Pass 2: {gap_txt}. "
            "Do NOT draw any 2D cartoons or animated creatures in this pass."
        )
        model_used = _render_keyframe_local_or_gemini(
            p1_prompt,
            pass1_png,
            aspect_ratio="16:9",
            ref_images=live_refs if live_refs else None,
            engine=req_engine,
            seed=-1,
            require_ref=bool(live_refs),
            bypass_cache=True,
            extra_negative="cartoon, 2D animated character, illustration, anime, cgi monster",
        )
        return {
            "status": "ok",
            "pass_num": 1,
            "id": shot_id,
            "pass1_url": f"/file/{slug}/keyframes/{shot_id}_pass1.png",
            "model": model_used,
        }

    # pass_num == 2: Lock Pass 1 + composite 2D cartoon characters from their sheets into the empty gaps
    if not (pass1_png.is_file() and pass1_png.stat().st_size > 200):
        raise PlanError(f"Run Pass 1 (Live Plate with Gaps) for {shot_id} first before bringing the 2D cast in.")

    c_refs = _resolve_book_refs(cartoon_refs_rel)
    all_refs = [pass1_png, *c_refs]
    c_pos = str((cartoon_st or {}).get("positives") or "vintage 1940s hand-drawn 2D cartoon style, clean ink line art, flat muted colours, soft painted shading")
    place_txt = placement_notes or gap_notes or "the planned empty spaces in the live-action scene, reacting naturally to the live actor"
    p2_prompt = (
        "PASS 2 HYBRID COMPOSITE: Keep the exact camera angle, lighting, real-world set, and photorealistic human actor from the first reference image (Pass 1 live plate) 100% locked and unchanged. "
        f"Add the hand-drawn 2D cartoon characters from the remaining reference sheets into the empty spaces: {place_txt}. "
        f"The added characters MUST stay strictly in {c_pos} with grounded contact shadows and warm bounce light matching the live room, while the real actor and environment remain 100% photorealistic live action. "
        f"Scene action: {prompt_raw}"
    )
    model_used = _render_keyframe_local_or_gemini(
        p2_prompt,
        final_png,
        aspect_ratio="16:9",
        ref_images=all_refs,
        engine=req_engine,
        seed=-1,
        require_ref=True,
        bypass_cache=True,
        extra_negative="turning the real person into a cartoon, turning 2D characters photorealistic, changing the background or camera framing",
    )
    return {
        "status": "ok",
        "pass_num": 2,
        "id": shot_id,
        "image_url": f"/file/{slug}/keyframes/{shot_id}.png",
        "pass1_url": f"/file/{slug}/keyframes/{shot_id}_pass1.png",
        "cartoon_ref_count": len(c_refs),
        "model": model_used,
    }


@route("POST", "/api/v2_hybrid_video_prompts")
def _v2_hybrid_video_prompts(r: Request):
    """Generate ready-to-paste Two-Pass Hybrid Video Prompts (Pass 1 Real Plate with Gaps + Pass 2 Bring 2D Cast In,
    animated on twos) formatted for Seedance 2.5 / Wan / Kling / Claude following 2D_Realism_Tutorial.pdf."""
    import character_types_registry as ctr

    slug = str(r.body.get("project") or "").strip()
    scene_id = str(r.body.get("scene_id") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")

    gp_doc: dict[str, Any] = {}
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp_doc = json.loads(gp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            gp_doc = {}
    raw_hm_sh = gp_doc.get("hybrid_mode")
    hm: dict[str, Any] = raw_hm_sh if isinstance(raw_hm_sh, dict) else {}
    cartoon_style_id = str(r.body.get("cartoon_style") or hm.get("cartoon_style") or "vintage_1940s_2d").strip()
    c_st = ctr.get_style(cartoon_style_id) or {}
    c_style_line = str(c_st.get("positives") or "vintage 1940s hand-drawn 2D cartoon style, clean ink line art, flat muted colours, soft painted shading")
    on_twos = bool(hm.get("animate_on_twos", True))

    # Load shots from shotlist.json
    sl_path = pd / "shots" / "shotlist.json"
    scenes: list[dict[str, Any]] = []
    if sl_path.is_file():
        try:
            scenes = (json.loads(sl_path.read_text(encoding="utf-8")) or {}).get("scenes") or []
        except Exception:
            scenes = []

    target_scene: dict[str, Any] | None = None
    for sc in scenes:
        if isinstance(sc, dict) and (not scene_id or str(sc.get("id") or sc.get("scene")) == scene_id):
            target_scene = sc
            break

    heading = str((target_scene or {}).get("heading") or "Scene Location")
    shots = list((target_scene or {}).get("shots") or [])[:6]
    total_sec = int(round(sum(float(s.get("seconds") or 3.0) for s in shots if isinstance(s, dict)) or 12))

    # Classify cast into Live-Action vs 2D Cartoon based on Step 11 style_override
    live_cast: list[str] = []
    cartoon_cast: list[str] = []
    seen_names: set[str] = set()
    for ch in character_tokens.list_characters(slug) or []:
        if not isinstance(ch, dict) or not ch.get("name"):
            continue
        full_ch = character_tokens.load_character(slug, str(ch["name"])) or ch
        cname = str(full_ch["name"]).strip()
        if cname.lower() in seen_names:
            continue
        seen_names.add(cname.lower())
        ov = str(full_ch.get("style_override") or "").strip().lower()
        if ov in ("live_action", "realistic", "noir", "vintage_16mm"):
            live_cast.append(cname)
        elif ov:
            cartoon_cast.append(cname)
        else:
            cartoon_cast.append(cname)

    if not live_cast:
        live_cast = ["Lead Actor"]
    if not cartoon_cast:
        cartoon_cast = ["Cartoon Companion"]

    gap_notes = str(r.body.get("gap_notes") or "").strip()
    if not gap_notes:
        gap_notes = ", ".join(f"clear empty space for @{c.lower().replace(' ', '_')}" for c in cartoon_cast[:4])

    shot_lines_p1: list[str] = []
    shot_lines_p2: list[str] = []
    for i, sh in enumerate(shots or [{"type": "MS", "lens_mm": 35, "movement": "slow push-in", "lighting": "warm practical light", "action": "reacting warmly to the room"}], start=1):
        stype = str(sh.get("type") or "MS")
        lens = sh.get("lens_mm") or 35
        move = str(sh.get("movement") or "static")
        light = str(sh.get("lighting") or "warm cinematic practical light")
        act = str(sh.get("action") or sh.get("composition") or "").strip()
        shot_lines_p1.append(
            f"Shot {i} ({stype}, {lens}mm, {move}, {light}): {live_cast[0]} performs naturally in {heading} ({act}). Keep clear empty space reserved: {gap_notes}. No 2D characters yet."
        )
        tags = ", ".join(f"@{c.lower().replace(' ', '_')}" for c in cartoon_cast[:4])
        shot_lines_p2.append(
            f"Shot {i} (LOCK camera, cut, lighting & {live_cast[0]} exactly as in @video1): Add {tags} into the reserved empty spaces reacting to {live_cast[0]} ({act})."
        )

    pass1_prompt = (
        f"=== PASS 1: REAL LIVE-ACTION VIDEO WITH GAPS ({total_sec}s, {len(shot_lines_p1)} shots) ===\n"
        f"References: @image1 = Realistic 3-Panel Sheet ({', '.join(live_cast)}) · @image2 = Live-Action Set ({heading})\n\n"
        f"Cinematic 35mm live-action scene ({total_sec} seconds) in {heading}. "
        f"Keep clear empty spaces in every shot where 2D cartoons will be added later ({gap_notes}).\n"
        + "\n".join(shot_lines_p1)
    )
    twos_note = "animated strictly on twos (12 fps)" if on_twos else "smooth hand-drawn cadence"
    pass2_prompt = (
        f"=== PASS 2: BRING THE 2D CAST IN (LOCKED TO @video1) ===\n"
        f"References: @video1 = Pass 1 Raw Live-Action Clip · 2D Sheets: {', '.join('@' + c.lower().replace(' ', '_') for c in cartoon_cast)}\n\n"
        f"Keep EVERY shot, cut timing, camera move, lighting, and {live_cast[0]} EXACTLY as in @video1 (zero changes to the real footage). "
        f"Composite the 2D characters into the empty spaces. They MUST stay strictly in {c_style_line}, {twos_note}, reacting naturally to {live_cast[0]} with grounded contact shadows:\n"
        + "\n".join(shot_lines_p2)
    )
    return {
        "status": "ok",
        "project": slug,
        "scene_id": str((target_scene or {}).get("id") or scene_id or "S001"),
        "cartoon_style": cartoon_style_id,
        "live_cast": live_cast,
        "cartoon_cast": cartoon_cast,
        "pass1_prompt": pass1_prompt,
        "pass2_prompt": pass2_prompt,
    }


@route("POST", "/api/v2_plate_audit")
def _v2_plate_audit_post(r: Request):
    """Build per-plate consistency contact sheets (`qa/plate_sheets/plate_*.jpg`) comparing every approved Step 12/13 plate against all Step 18 keyframes that used it."""
    import plate_audit

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    with audit_log.running(r.body.get("audit_run"), "Plate consistency audit"):
        res = plate_audit.audit_project_plates(slug, pd)
        audit_log.say(f"{len(res.get('sheets') or [])} plate sheet(s) built, {len(res.get('warnings') or [])} warning(s).")
        from studio_app import attention          # the sheets are for the eye; the cast check's failures fail the audit (#3)
        bad = attention.keyframes(pd)
        res["needs_attention"] = bad
        res["ok"] = not bad
        if bad:
            audit_log.say(f"{len(bad)} keyframe(s) failed the cast check: " + "; ".join(f"{b['id']}: {', '.join(b['problems'][:2])}" for b in bad[:8]))
    return res


@route("POST", "/api/v2_beat_motion_prompt")
def _v2_beat_motion_prompt(r: Request):
    """Build a structured beat-by-beat timed Step 19 animation prompt (0.0-Xs beats + ESSENTIAL SEQUENCE + STYLE LOCK + AUDIO Foley cues),
    then audit it (video_prompt_audit: scene lock and physics; sound cues kept unless `silent`)."""
    from studio_app import video_prompt_audit

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    res = _beat_motion_prompt(pd, str(r.body.get("shot_id") or "").strip(), r.body.get("duration"),
                              style_id=r.body.get("style_id"), action=r.body.get("action"), audio_cue=r.body.get("audio_cue"))
    audit = video_prompt_audit.audit_video_prompt(res["prompt"], characters=res["characters"], duration=res["duration"],
                                                  camera=res["camera"], silent=bool(r.body.get("silent", False)),
                                                  motion_text=res["action"], token_budget=None,
                                                  motion_kinds=res.get("motion"))
    return {
        "status": "ok",
        "project": slug,
        "shot_id": res["shot_id"],
        "style_id": res["style_id"],
        "style_name": res["style_name"],
        "duration": res["duration"],
        "prompt": audit["prompt"],
        "prompt_audit": {"findings": audit["findings"], "physics": audit["physics"], "summary": video_prompt_audit.summary(audit)},
    }


def _sl_move_phrase(shot: dict) -> str:
    """The shot's camera move with the story reason for it (shot_list.move_phrase): a move a video model is told why
    it makes ("push in, toward Sam as he spots the comet") follows the subject, a bare "push in" drifts."""
    import shot_list
    return shot_list.move_phrase(shot)


def _beat_motion_prompt(pd: Path, shot_id: str, duration: Any = None, *, style_id: Any = None, action: Any = None,
                        audio_cue: Any = None) -> dict[str, Any]:
    """The beat-by-beat motion prompt for one shot from shots/shotlist.json (its action, characters, camera move, props).
    Returns {"prompt", "shot_id", "style_id", "style_name", "duration", "characters", "camera", "action"}."""
    import character_types_registry as ctr

    gp_doc: dict[str, Any] = {}
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp_doc = json.loads(gp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            gp_doc = {}
    style_id = str(style_id or gp_doc.get("look") or "pixar_3d").strip()
    st = ctr.get_style(style_id) or {}
    style_name = str(st.get("name") or style_id)
    motion_cadence = str(st.get("motion_cadence") or "smooth 24-fps cinema animation with grounded physics and zero morphing")
    style_neg = str(st.get("negatives") or "morphing, extra limbs, duplicate characters, text, watermark")

    # Find matching shot in shotlist.json
    target_scene: dict[str, Any] | None = None
    target_shot: dict[str, Any] | None = None
    sl_path = pd / "shots" / "shotlist.json"
    if sl_path.is_file():
        try:
            sl = json.loads(sl_path.read_text(encoding="utf-8")) or {}
            for sc in sl.get("scenes") or []:
                if not isinstance(sc, dict):
                    continue
                sc_id = str(sc.get("id") or sc.get("scene") or "S001")
                for idx, sh in enumerate(sc.get("shots") or [], start=1):
                    if not isinstance(sh, dict):
                        continue
                    sid = f"{sc_id}-{int(sh.get('n') or idx):02d}"
                    if (shot_id and sid.upper() == shot_id.upper()) or (not shot_id and target_shot is None):
                        target_scene = sc
                        target_shot = sh
                        shot_id = sid
                        break
                if target_shot is not None:
                    break
        except Exception as e:
            log.debug("failed reading shotlist for beat prompt: %s", e)

    try:
        dur = max(3.0, min(15.0, float(duration or (target_shot or {}).get("seconds") or 6.0)))
    except (TypeError, ValueError):
        dur = 6.0
    heading = str((target_scene or {}).get("heading") or "Scene Location")
    chars = [str(c) for c in ((target_shot or {}).get("characters") or []) if c]
    try:
        from studio_app.keyframe_context import offscreen_in_shot
        if not (target_shot or {}).get("cast_by_user"):                       # the user's own pick stays
            chars = [c for c in chars if not offscreen_in_shot(target_shot, c)]   # kept out of frame by the shot itself
    except Exception as e:  # noqa: BLE001
        log.debug("offscreen check skipped: %s", e)
    try:
        import cast_records
        import continuity_book
        chars = cast_records.cast_only((continuity_book.load(pd) or {}).get("characters") or [], chars)
    except Exception as e:  # noqa: BLE001
        log.debug("cast filter skipped: %s", e)
    # no character in the shot: no stand-in "main subject" who "settles weight" (Wan drew a stranger beside the Diner's
    # empty spacecraft)
    char_str = (chars[0] if len(chars) == 1 else ", ".join(chars[:-1]) + " and " + chars[-1]) if chars else ""
    cam_move = str((target_shot or {}).get("movement") or "locked camera").strip()
    action = str(action or (target_shot or {}).get("action") or (target_shot or {}).get("composition") or "performs the key story beat smoothly").strip().rstrip(".")
    expr = str((target_shot or {}).get("expression") or ((target_scene or {}).get("breakdown") or {}).get("performance")
               or "a natural expressive reaction").strip().rstrip(".")   # the scene's acting notes when the shot has none
    if re.match(r"(?i)^\s*(?:n/?a|none|no\s+one|nobody|no\s+characters?|[-—–]+)\b", expr) or (not chars and
                                                                                         expr == "a natural expressive reaction"):
        expr = ""
    props = [str(p) for p in ((target_shot or {}).get("props") or []) if p]
    prop_str = f", preserving {', '.join(props)}" if props else ""

    t1 = round(dur * 0.22, 1)
    t2 = round(dur * 0.55, 1)
    t3 = round(dur * 0.80, 1)
    cam_rule = (
        "One continuous locked-camera shot with zero unintended pan, tilt, or zoom."
        if cam_move.lower() in ("", "static", "locked", "locked camera")
        else f"One continuous shot with smooth, controlled camera move: {_sl_move_phrase(target_shot or {}) or cam_move}. No jump cuts."
    )
    foley_hint = str(audio_cue or f"subtle natural ambient room tone for {heading.lower()}, crisp grounded footsteps/prop Foley matching physical contact. No music or extra dialogue.").strip()

    prompt_text = (
        f"Animate the uploaded keyframe ({shot_id or 'shot'}) into a {dur:.1f}-second {style_name} shot. "
        f"Use the uploaded image as the exact opening frame. Preserve {char_str + ', wardrobe, ' if chars else ''}lighting, "
        f"{_plain_place_words(heading)}{prop_str}. "
        f"{cam_rule}\n\n"
        f"0.0–{t1:.1f} seconds — ANTICIPATION & SETUP\n"
        + (f"{char_str} {'hold' if len(chars) > 1 else 'holds'} the opening composition, {'settle' if len(chars) > 1 else 'settles'} weight naturally, and {'begin' if len(chars) > 1 else 'begins'} the clear anticipation cue before main movement.\n\n"
           if chars else "The opening composition holds still for a beat before the main movement.\n\n") +
        f"{t1:.1f}–{t2:.1f} seconds — PRIMARY ACTION\n"
        f"{action}. Keep hands, feet, and solid props physically grounded with zero sliding, clipping, or shape drift.\n\n"
        f"{t2:.1f}–{t3:.1f} seconds — FOLLOW-THROUGH & REACTION\n"
        f"Complete the motion cleanly.{f' Expression: {expr}.' if expr else ''} Secondary motion {'(hair, fabric, props)' if chars else '(dust, smoke, props)'} settles naturally under gravity.\n\n"
        f"{t3:.1f}–{dur:.1f} seconds — FINAL HOLD\n"
        f"Hold the clean, readable ending pose so the cut lands cleanly on the beat.\n\n"
        f"ESSENTIAL SEQUENCE: opening pose locked → anticipation → {action} → natural reaction & settle → clean hold.\n"
        f"STYLE & CONSISTENCY RULES: {motion_cadence}. Avoid: {style_neg}, cuts, camera glitches, extra people, teleporting props, text, or watermarks.\n"
        f"AUDIO: {foley_hint}"
    )
    return {
        "prompt": prompt_text,
        "shot_id": shot_id or "S001-01",
        "style_id": style_id,
        "style_name": style_name,
        "duration": dur,
        "characters": chars,
        "camera": cam_move,
        "action": action,
        # spoken words in this shot (none: mouths stay closed; the fox short's silent fox seemed to talk)
        "dialogue": str((target_shot or {}).get("dialogue") or "").strip(),
        # what moves, as the shot list says (shot_list.MOTION_KINDS); None for an older shot list without it
        "motion": (list((target_shot or {}).get("motion") or [])
                   if isinstance((target_shot or {}).get("motion"), list) else None),
    }


@route("POST", "/api/v2_audio_first_clock")
def _v2_audio_first_clock(r: Request):
    """Build Audio-First Clock word timings, frame-snapped cut timings, and Reels/Shorts safe-zone captions."""
    import audio_first_clock

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    fps = int(r.body.get("fps") or 24)
    use_whisper = bool(r.body.get("use_whisper", True))
    return audio_first_clock.build_audio_first_clock(slug, pd, fps=fps, use_whisper=use_whisper)


@route("POST", "/api/v2_caption_proofread")
def _v2_caption_proofread(r: Request):
    """Apply interactive Caption Proofread find-and-replace rules (e.g. `Cloud -> Claude`) and regenerate `safe_captions.srt`."""
    import audio_first_clock

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    cap_dir = pd / "exports" / "captions"
    clock_json = cap_dir / "audio_first_clock.json"
    if not clock_json.is_file():
        clock_data = audio_first_clock.build_audio_first_clock(slug, pd, use_whisper=False)
    else:
        clock_data = json.loads(clock_json.read_text(encoding="utf-8")) or {}

    replacements = r.body.get("replacements")
    if not isinstance(replacements, dict):
        find_w = str(r.body.get("find") or "").strip()
        rep_w = str(r.body.get("replace") or "").strip()
        replacements = {find_w: rep_w} if find_w else {}

    updated_cues, changed = audio_first_clock.apply_caption_proofread(clock_data.get("cues") or [], replacements)
    clock_data["cues"] = updated_cues
    clock_data["cue_count"] = len(updated_cues)
    cap_dir.mkdir(parents=True, exist_ok=True)
    clock_json.write_text(json.dumps(clock_data, indent=2), encoding="utf-8")
    srt_path = cap_dir / "safe_captions.srt"
    srt_path.write_text(audio_first_clock.cues_to_srt(updated_cues), encoding="utf-8")
    return {
        "status": "ok",
        "project": slug,
        "changed_cues": changed,
        "cue_count": len(updated_cues),
        "cues": updated_cues,
        "srt_url": f"/file/{slug}/exports/captions/safe_captions.srt",
    }


@route("POST", "/api/v2_lufs_normalize")
def _v2_lufs_normalize(r: Request):
    """Measure and normalize Step 22's master audio mix to broadcast/social loudness (default -14 LUFS, 48 kHz)."""
    import audio_first_clock

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    mix_wav = pd / "audio" / "mix" / "master_mix.wav"
    if not mix_wav.is_file():
        raise PlanError("No Step 22 master_mix.wav found yet. Mix your audio stems first.")
    target_lufs = float(r.body.get("target_lufs", -14.0))
    tmp_out = pd / "audio" / "mix" / "master_mix_lufs.wav"
    res = audio_first_clock.normalize_to_lufs(mix_wav, tmp_out, target_lufs=target_lufs)
    if not res.get("ok") or not tmp_out.is_file():
        raise PlanError(str(res.get("error") or "LUFS normalization failed"))
    tmp_out.replace(mix_wav)
    return {
        "status": "ok",
        "project": slug,
        "audio_url": f"/file/{slug}/audio/mix/master_mix.wav",
        "target_lufs": target_lufs,
        "before_lufs": res.get("before_lufs"),
        "after_lufs": res.get("after_lufs"),
        "after_true_peak_db": res.get("after_true_peak_db"),
        "sample_rate": res.get("sample_rate", 48000),
    }


@route("POST", "/api/v2_dub_render")
def _v2_dub_render(r: Request):
    """Dub the Step 16 dialogue into another language and mix it like Step 22 into audio/mix/dub_<lang>.wav.

    body: project, language (es, fr, pt-BR ...), engine (kokoro | gemini-tts), llm_engine + model (the translator,
    as for subtitle translation), max_speed (how much a long take may be sped up, 1.0-1.6).
    Each dubbed line is fitted to the length of the original line, so the track lines up with the picture and the
    Export card can add it as an extra audio track.
    """
    import bookkit
    import dub_film
    import export_film

    from .routes_get import _v2_dialogue

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    language = str(r.body.get("language") or "").strip()
    if not export_film.LANG_RE.match(language):
        raise PlanError(f"{language!r} is not a language code (for example es or pt-BR)")
    engine = str(r.body.get("engine") or "kokoro").strip().lower()
    if engine not in dub_film.DUB_ENGINES:
        raise PlanError(f"engine must be one of {', '.join(dub_film.DUB_ENGINES)}")
    llm_engine = str(r.body.get("llm_engine") or default_engine()).strip()   # local unless the user picks a cloud writer
    if llm_engine not in bookkit.ENGINES:
        raise PlanError("llm_engine must be one of " + ", ".join(bookkit.ENGINES))
    llm_model = str(r.body.get("model") or "").strip() or None
    try:
        max_speed = max(1.0, min(1.6, float(r.body.get("max_speed") or 1.4)))
    except (TypeError, ValueError) as e:
        raise PlanError("max_speed must be a number between 1.0 and 1.6") from e
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise PlanError("ffmpeg is required to fit the dubbed lines to the picture.")
    if engine == "kokoro":
        try:
            dub_film.kokoro_voice_for(language)
        except dub_film.DubError as e:
            raise PlanError(str(e)) from e

    pd = pdir(slug, "book")
    dlg_files = _mix_dialogue_files(pd)
    if not dlg_files:
        raise PlanError("No dialogue rendered yet. Render the Step 16 dialogue lines first.")
    view = _v2_dialogue(Request(query={"project": [slug]}))
    by_id = {str(ln.get("id")): ln for ln in (view.get("lines") or []) if isinstance(ln, dict)}
    dialect = str(view.get("dialect") or "american")

    plan: list[dict[str, Any]] = []
    for f in dlg_files:
        line = by_id.get(f.stem) or {}
        plan.append({
            "file": f,
            "line": line,
            "text": str(line.get("text") or "").strip(),
            "seconds": dub_film.wav_seconds(f),
            "character": str(line.get("character") or ""),
        })
    to_translate = [p for p in plan if p["text"] and p["seconds"] > 0]
    if not to_translate:
        raise PlanError("None of the rendered dialogue files match a Step 16 line with text to translate.")

    sys_msg = "You translate film dialogue for dubbing. Output JSON only."

    def _llm(prompt: str, check):
        return bookkit.llm_json(prompt, sys_msg, model=llm_model, engine=llm_engine, validate=check, temperature=0.2)

    try:
        translations = dub_film.translate_lines(to_translate, language, _llm)
    except (dub_film.DubError, RuntimeError, ValueError) as e:
        raise PlanError(f"Translating the dialogue failed: {e}") from e
    for p, tr in zip(to_translate, translations, strict=True):
        p["translation"] = tr

    out_dir = pd / "audio" / "dub" / language
    out_dir.mkdir(parents=True, exist_ok=True)
    accent = f"native {dub_film.language_name(language)}"
    dub_files: list[Path] = []
    report: list[dict[str, Any]] = []
    for p in plan:
        src: Path = p["file"]
        fitted = out_dir / src.name
        if not p.get("translation"):
            # No text to translate (an uploaded take without a Step 16 line): keep the original take in place.
            shutil.copyfile(src, fitted)
            dub_files.append(fitted)
            report.append({"id": src.stem, "kept_original": True})
            continue
        line = p["line"]
        raw = out_dir / f"_{src.stem}.take.wav"
        try:
            if engine == "kokoro":
                voice = dub_film.kokoro_voice_for(language, str(line.get("kokoro_voice") or line.get("voice") or ""))
                voice_used = _render_line_kokoro(p["translation"], voice, dialect, float(line.get("speed") or 1.0), raw)
            else:
                voice_used = _render_line_gemini_tts(
                    p["translation"], str(line.get("voice") or ""), dialect, str(line.get("emotion") or "natural"),
                    str(line.get("note") or ""), raw, persona=str(line.get("persona") or ""),
                    gemini_voice=str(line.get("gemini_voice") or ""), character=p["character"],
                    ref_wav_path=_character_ref_wav(pd, p["character"]), accent_override=accent,
                )
            fit = dub_film.fit_to_length(ffmpeg, raw, fitted, p["seconds"], max_speed=max_speed)
        except dub_film.DubError as e:
            raise PlanError(f"Dubbing line {src.stem} failed: {e}") from e
        finally:
            raw.unlink(missing_ok=True)
        dub_files.append(fitted)
        report.append({"id": src.stem, "character": p["character"], "text": p["text"], "translation": p["translation"],
                       "voice": voice_used, **fit})

    mix: dict[str, Any] = {}
    pp_path = pd / "postprod_v2.json"
    if pp_path.is_file():
        try:
            raw_mix = (json.loads(pp_path.read_text(encoding="utf-8")) or {}).get("mix")
            mix = raw_mix if isinstance(raw_mix, dict) else {}
        except (OSError, ValueError) as e:
            log.debug("postprod_v2.json unreadable, dub uses default mix levels: %s", e)
    out_wav = pd / "audio" / "mix" / f"dub_{language}.wav"
    total = _mix_stems_to_wav(
        pd, dub_files, out_wav,
        dlg_db=float(mix.get("dialogue_db", 0.0)), foley_db=float(mix.get("foley_db", -3.0)),
        score_db=float(mix.get("score_db", -6.0)), ducking=bool(mix.get("ducking", True)),
        use_score=bool(mix.get("score", True)),        # a dub keeps the film's choice of no background music
    )
    overflow = [x["id"] for x in report if x.get("overflow")]
    rel = f"audio/mix/dub_{language}.wav"
    (out_dir / "dub.json").write_text(json.dumps({
        "language": language, "engine": engine, "llm_engine": llm_engine, "max_speed": max_speed,
        "lines": report, "overflow": overflow, "mix": rel,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "status": "ok",
        "project": slug,
        "language": language,
        "language_name": dub_film.language_name(language),
        "engine": engine,
        "lines_dubbed": sum(1 for x in report if not x.get("kept_original")),
        "lines_kept": sum(1 for x in report if x.get("kept_original")),
        "overflow": overflow,
        "duration_sec": round(total / float(_MIX_RATE), 1),
        "audio_url": f"/file/{slug}/{rel}",
        "audio_track": {"lang": language, "file": rel},
    }


@route("POST", "/api/v2_editing_style_analyze")
def _v2_editing_style_analyze(r: Request):
    """Analyze 1-3 reference MP4 videos (uploaded base64, local path, or permitted URL via yt-dlp) into Editing Style Guide.md."""
    import re
    import editing_style_analyzer as esa

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    ref_dir = pd / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)

    video_paths: list[Path] = []
    # 1. Uploaded video file via base64
    b64 = str(r.body.get("video_base64") or "").strip()
    if b64:
        from studio_app import upload_validation

        raw, _vid_ext = upload_validation.decode_verified_base64(b64, kind="video", min_bytes=128)
        raw_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(r.body.get("filename") or "reference.mp4")).strip("_") or "reference.mp4"
        if not raw_name.lower().endswith((".mp4", ".mov", ".mkv", ".webm")):
            raw_name += ".mp4"
        up_path = ref_dir / raw_name
        up_path.write_bytes(raw)
        video_paths.append(up_path)
        reference_prompts.generate_in_background(pd, step_numbers.TIMELINE, up_path.name, up_path,
                                                 purpose="the film's editing style (cuts, pacing, camera, colour)")

    # 2. Permitted URL via yt-dlp
    ref_url = str(r.body.get("url") or "").strip()
    if ref_url:
        try:
            dl_path = esa.download_reference_url(ref_url, ref_dir)
            video_paths.append(dl_path)
            reference_prompts.generate_in_background(pd, step_numbers.TIMELINE, Path(dl_path).name, Path(dl_path),
                                                     purpose="the film's editing style (cuts, pacing, camera, colour)")
        except Exception as e:
            raise PlanError(f"Reference download failed: {e}") from e

    # 3. Existing local MP4s in references/ (or explicit local_path)
    loc_p = str(r.body.get("local_path") or "").strip()
    if loc_p and Path(loc_p).is_file():
        video_paths.append(Path(loc_p))
    if not video_paths:
        video_paths = sorted(p for p in ref_dir.glob("*") if p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"))
    if not video_paths:
        raise PlanError("Upload a reference MP4 video or paste a permitted video URL to analyze.")

    use_whisper = bool(r.body.get("use_whisper", False))
    try:
        return esa.analyze_reference_videos(slug, pd, video_paths, use_whisper=use_whisper)
    except Exception as e:
        raise PlanError(f"Editing style analysis failed: {e}") from e


@route("POST", "/api/v2_humanize_script")
def _v2_humanize_script(r: Request):
    """Run the Dialogue & Narration Humanizer pass across Step 08 screenplay / Step 16 spoken dialogue."""
    import script_humanizer

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    apply_changes = bool(r.body.get("apply", True))
    dialogue_only = bool(r.body.get("dialogue_only", False))
    return script_humanizer.humanize_project_screenplay(
        slug, pd, apply_changes=apply_changes, dialogue_only=dialogue_only
    )


@route("POST", "/api/v2_code_drawn_render")
def _v2_code_drawn_render(r: Request):
    """Render a deterministic code-drawn title card / explainer clip (MP4 + HTML twin) for Step 21/23."""
    import code_drawn_templates

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    raw_bullets = r.body.get("bullets")
    if isinstance(raw_bullets, str):
        bullets = [ln.strip() for ln in raw_bullets.splitlines() if ln.strip()]
    elif isinstance(raw_bullets, list):
        bullets = [str(x).strip() for x in raw_bullets if str(x).strip()]
    else:
        bullets = []
    try:
        return code_drawn_templates.render_code_drawn_clip(
            slug,
            pd,
            template_id=str(r.body.get("template_id") or "cinema_title_card").strip(),
            title=str(r.body.get("title") or "").strip(),
            subtitle=str(r.body.get("subtitle") or "").strip(),
            bullets=bullets,
            aspect=str(r.body.get("aspect") or "16:9").strip(),
            duration=float(r.body.get("duration") or 4.0),
            fps=int(r.body.get("fps") or 30),
        )
    except Exception as e:
        raise PlanError(f"Code-drawn animation render failed: {e}") from e


@route("POST", "/api/v2_blender_previs")
def _v2_blender_previs(r: Request):
    """Step 14: Render headless Blender 5.4 3D previs stills, .blend/.glb, and optional camera-move MP4 animatic."""
    from local_runners import blender_runner

    slug = str(r.body.get("project") or "").strip()
    scene_id = str(r.body.get("scene_id") or r.body.get("scene") or "S001").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    try:
        res = blender_runner.render_scene_previs(
            pd,
            slug,
            scene_id,
            render_animatic=bool(r.body.get("render_animatic", False)),
        )
    except (RuntimeError, ValueError) as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/v2_blender_depth_guide")
def _v2_blender_depth_guide(r: Request):
    """Step 18: Render true-scale 3D Blocking PNG + Normalized Depth Map PNG for a shot (or all shots in a scene)."""
    from local_runners import blender_runner

    slug = str(r.body.get("project") or "").strip()
    shot_id = str(r.body.get("shot_id") or r.body.get("id") or "").strip()
    scene_id = str(r.body.get("scene") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    try:
        if shot_id:
            res = blender_runner.render_shot_depth_guide(pd, slug, shot_id)
            return {"status": "ok", **res}
        sid = scene_id or "S001"
        ctx = blender_runner._load_project_scene_context(pd, sid)
        guides = []
        for idx, sh in enumerate(ctx["shots"][:12], start=1):
            n = int(sh.get("n") or idx)
            guides.append(blender_runner.render_shot_depth_guide(pd, slug, f"{sid}-{n:02d}"))
        return {"status": "ok", "scene": sid, "count": len(guides), "guides": guides}
    except (RuntimeError, ValueError) as e:
        raise PlanError(str(e)) from e


@route("POST", "/api/v2_shot_layouts")
def _v2_shot_layouts(r: Request):
    """Step 18: lay out the shots in 3D (Blender, one run for all of them): where each character and prop stands, how
    big, and the camera, from the shot list and the book. The keyframe renders use these pictures; this route makes
    them ahead (the film test calls it before Step 18) and shows them. Body: project, shots (optional list of ids) or
    scene (its shots only)."""
    from local_runners import blender_runner
    from studio_app import shot_layout

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    if blender_runner.find_blender_executable() is None:
        raise PlanError("Blender is not installed: put it in .local_ai/blender/ or set BLENDER_BIN")
    want = [str(x) for x in (r.body.get("shots") or []) if str(x).strip()]
    scene = str(r.body.get("scene") or "").strip()
    ids = want or [sid for sid in shot_layout.all_shot_ids(pd) if not scene or sid.startswith(scene + "-")]
    specs = shot_layout.specs_for(pd, slug, ids)
    done = shot_layout.ensure_layouts(pd, specs)
    base = f"/file/{slug}/{'/'.join(shot_layout.LAYOUT_DIR)}"
    return {"status": "ok", "count": len(done),
            "layouts": {sid: f"{base}/{p.name}" for sid, p in done.items()},
            "skipped": [sid for sid in ids if sid not in done]}


def _set_text(pd: Path, name: str) -> tuple[str, str]:
    """(description, light) of a Step 13 set, for a request that gives only its name. The exact name
    first, then the same place spelled another way ("the open field", "OPEN FIELD"); the user's own text in Step 13
    before the Step 09 book."""
    import continuity_book

    rows: list[tuple[str, str, str]] = []
    try:
        own = json.loads((pd / "sets_custom.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        own = {}
    for key, rec in (own.items() if isinstance(own, dict) else ()):
        if isinstance(rec, dict):
            rows.append((str(rec.get("name") or key), str(rec.get("description") or ""), str(rec.get("lighting") or "")))
    for loc in (continuity_book.load(pd) or {}).get("locations") or []:
        if isinstance(loc, dict) and loc.get("name"):
            rows.append((str(loc["name"]), str(loc.get("token") or loc.get("description") or ""), ""))
    norm = continuity_book._normalize_location_key
    for same in (lambda n: n.strip().lower() == name.strip().lower(), lambda n: norm(n) == norm(name)):
        hit = next((r for r in rows if same(r[0]) and r[1]), None)
        if hit:
            return hit[1], hit[2]
    return "", ""


@route("POST", "/api/v2_blender_set_angles")
def _v2_blender_set_angles(r: Request):
    """Step 13: Render multi-angle consistent 3D set plates (Wide, Reverse, Corner, OTS, Top-Down) from one 3D room."""
    from local_runners import blender_runner

    slug = str(r.body.get("project") or "").strip()
    set_name = str(r.body.get("set_name") or r.body.get("name") or "").strip()
    if not slug or not set_name:
        raise PlanError("project and set_name are required")
    pd = pdir(slug, "book")
    desc = str(r.body.get("description") or "").strip()
    lighting = str(r.body.get("lighting") or "").strip()
    if not desc:
        desc, saved_light = _set_text(pd, set_name)
        lighting = lighting or saved_light
    try:
        res = blender_runner.render_set_multi_angle(pd, slug, set_name, description=desc, lighting=lighting)
    except (RuntimeError, ValueError) as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/v2_blender_title_card")
def _v2_blender_title_card(r: Request):
    """Step 19/21: Render a 3D animated extruded bevelled title card (PNG + MP4) via standalone Blender."""
    from local_runners import blender_runner

    slug = str(r.body.get("project") or "").strip()
    title = str(r.body.get("title") or slug).strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    try:
        res = blender_runner.render_3d_title_card(
            pd,
            slug,
            title=title,
            subtitle=str(r.body.get("subtitle") or "").strip(),
            style=str(r.body.get("style") or "space_orbit").strip(),
            duration_s=float(r.body.get("duration_s") or 3.0),
            render_video=bool(r.body.get("render_video", True)),
        )
    except (RuntimeError, ValueError) as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


@route("POST", "/api/v2_blender_cast_guides")
def _v2_blender_cast_guides(r: Request):
    """Steps 11 & 12: Render true-scale 3D Cast Height Lineup and 4-angle Character Turnaround Guides via standalone Blender."""
    from local_runners import blender_runner

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    pd = pdir(slug, "book")
    try:
        res = blender_runner.render_cast_scale_turnaround_guides(
            pd,
            slug,
            character_name=str(r.body.get("character") or "").strip(),
            include_turnarounds=bool(r.body.get("include_turnarounds", True)),
        )
    except (RuntimeError, ValueError) as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", **res}


_RAW_STYLE_TOKEN_RE = re.compile(r"\b(?:comic_ink|pixar_3d|pixar_disney|live_action|cyberpunk_3d|travel_poster|claymation)\b", re.IGNORECASE)


def _clean_prompt_fragment(text: str) -> str:
    """Clean raw style IDs, tilde measurements, and duplicate punctuation from visual prompt fragments."""
    s = _RAW_STYLE_TOKEN_RE.sub("", str(text or ""))
    s = re.sub(r"~(?=\d)", "", s)
    s = re.sub(r"[.;,\s]+$", "", re.sub(r"\s{2,}", " ", s)).strip()
    return s


def _assemble_visual_prompt(
    *,
    subject: str,
    setting: str,
    style: str,
    composition: str,
    lighting: str,
    mood: str,
    constraints: str,
) -> str:
    """Assemble a visual prompt strictly as [Subject] + [setting] + [style] + [composition] + [lighting] + [mood] + [constraints]."""
    slots = [_clean_prompt_fragment(x) for x in (subject, setting, style, composition, lighting, mood, constraints)]
    return ", ".join(x for x in slots if x)


def _render_prop_or_backdrop_plate(
    slug: str,
    pd: Path,
    name: str,
    *,
    kind: str = "prop",
    item_id: str = "",
    prompt_override: str = "",
    use_ref: bool = True,
    req_engine: str = "auto",
    style_strength: float | None = None,
    seed: int | None = None,
    fresh_seed: bool = False,
) -> dict[str, Any]:
    """Generate or style-convert a Step 10 Prop or Dynamic Backdrop visual plate."""
    from studio_app import props_backdrops

    safe = props_backdrops.safe_item_slug(str(item_id or name).strip())
    resolved_kind = props_backdrops.classify_kind(name, kind)
    _style_lbl, style_pos, style_neg, is_photo = _resolve_set_film_style(pd)

    # Check if an imported reference photo exists for this prop/backdrop
    cur_data = props_backdrops.load_props_backdrops(pd, slug, auto_extract=False)
    cur_item: dict[str, Any] = {}
    for it in cur_data.get("items") or []:
        if str(it.get("id") or "") == safe or props_backdrops.norm_item_key(str(it.get("name") or "")) == props_backdrops.norm_item_key(name):
            cur_item = it
            break

    ref_rel = str(cur_item.get("ref_image") or "").strip()
    ref_img: Path | None = None
    if use_ref and ref_rel and (pd / ref_rel).is_file() and (pd / ref_rel).stat().st_size > 64:
        ref_img = pd / ref_rel

    props_dir = pd / "assets" / "props"
    props_dir.mkdir(parents=True, exist_ok=True)
    out_rel = f"assets/props/{safe}.png"
    out_png = pd / out_rel

    ref_imgs: list[Path] = []
    init_img: Path | None = None
    init_strength = 0.0

    if ref_img is not None:
        # Convert the imported photo AS-IS into the Step 02 film art style with a strictly
        # subject-agnostic prompt — NEVER inject old text prompts or unrelated room/object nouns!
        ref_imgs.append(ref_img)
        init_img = ref_img
        init_strength = style_strength if style_strength is not None else 0.68
        prompt = (
            f"Stylized animated movie rendering of the exact image in Image 1: {style_pos}. "
            "STRICT AS-IS CONVERSION: Convert ONLY what is actually present in Image 1 into this exact illustrated film style — "
            "preserve the exact subject, silhouette, proportions, framing, surface texture, and original color palette of Image 1. "
            "Do NOT add extra objects, surrounding rooms, walls, furniture, people, or background elements that are not in Image 1."
        )
        eff_neg = ", ".join(
            x
            for x in (
                style_neg,
                "photorealistic, raw photograph, DSLR photo, camera snapshot, people, characters, extra objects, clutter, added furniture, eyes, faces, stickers, decals",
            )
            if x
        )
    else:
        item_prompt = _clean_prompt_fragment(str(prompt_override or cur_item.get("prompt") or "").strip())
        clean_name = _clean_prompt_fragment(name)
        low_ip = item_prompt.lower()
        is_already_full = bool(
            item_prompt
            and (
                "no watermarks" in low_ip
                or "illustration paper background" in low_ip
                or "single isolated object only" in low_ip
                or "expansive scenic environment" in low_ip
            )
        )
        if is_already_full:
            prompt = item_prompt
        else:
            subj = f"{clean_name}: {item_prompt}" if (item_prompt and clean_name.lower() not in low_ip) else (item_prompt or clean_name)
            eff_style = _clean_prompt_fragment(style_pos) or "cinematic illustration"
            if resolved_kind == "backdrop":
                prompt = _assemble_visual_prompt(
                    subject=subj,
                    setting="expansive outdoor/architectural environment",
                    style=eff_style,
                    composition="wide establishing frame, deep foreground-to-background perspective",
                    lighting="natural atmospheric directional lighting",
                    mood="grounded, immersive",
                    constraints="empty scenic vista only, no people, no foreground characters, no text, no watermarks",
                )
            else:
                is_2d_ink = (not is_photo) and any(
                    k in f"{_style_lbl} {eff_style}".lower()
                    for k in ("comic", "ink", "2d", "watercolor", "storybook", "anime", "ukiyo", "poster", "cel")
                )
                is_white_subj = "white" in subj.lower()
                prop_setting = (
                    ("clean flat light warm-gray illustration paper background" if is_white_subj else "clean flat white illustration paper background")
                    if is_2d_ink
                    else ("clean stylized neutral gray background" if not is_photo else "clean neutral studio background")
                )
                prop_lighting = (
                    "bold black ink outlines, graphic-novel cel shading, crisp highlights"
                    if is_2d_ink
                    else ("clean stylized animated lighting" if not is_photo else "even soft studio key light with subtle contact shadow")
                )
                prop_constraints = (
                    "2D hand-inked illustration of a single isolated object only, no photorealism, no 3D clay, no people, no hands, no text, no watermarks"
                    if is_2d_ink
                    else "single isolated object only, no people, no hands, no characters, no text, no watermarks"
                )
                prompt = _assemble_visual_prompt(
                    subject=f"{subj}",
                    setting=prop_setting,
                    style=eff_style,
                    composition="centered full-object view, crisp silhouette",
                    lighting=prop_lighting,
                    mood="clear, natural",
                    constraints=prop_constraints,
                )
        low_nm = f"{clean_name} {item_prompt}".lower()
        extra_neg_parts: list[str] = []
        if resolved_kind == "prop":
            if "shadow" in low_nm and "no shadow" not in low_nm and "no hard shadow" not in low_nm:
                extra_neg_parts.append("panther, cat, feline, animal, creature, body, standing animal, whiskers")
            if "tuft" in low_nm or "fur" in low_nm:
                extra_neg_parts.append("starburst, explosion, comic burst, animal, fox, cat, tail, body, creature, flower, coral, feather, quill, bird, leaf, yarn, string")
            if "stalk" in low_nm:
                extra_neg_parts.append("broad green leaves, leafy branch, branched twig, oval leaves, multiple stems, tree, bush, flower")
        import world_rules
        mine = world_rules.quietly(pd, world_rules.PROPS, names=[name]) if resolved_kind == "prop" \
            else world_rules.quietly(pd, world_rules.SETS, place=name)
        if mine["say"]:
            prompt = f"{prompt.rstrip(' .')}. {mine['say']}."
        eff_neg = ", ".join(
            x
            for x in (
                style_neg,
                mine["avoid"],
                "people, characters, person, crowd, hands, eyes, googly eyes, faces, anthropomorphic, watermark, text",
                *extra_neg_parts,
            )
            if x
        )

    aspect = "16:9" if resolved_kind == "backdrop" else "1:1"
    if seed is not None and int(seed) > 0:
        eff_seed = int(seed)
    elif fresh_seed:
        eff_seed = -1
    else:
        import hashlib
        digest = hashlib.sha256(f"{slug}:{safe}:{prompt}".encode("utf-8", "replace")).hexdigest()
        eff_seed = (int(digest[:8], 16) % 2_000_000_000) + 1
    model_used = _render_keyframe_local_or_gemini(
        prompt,
        out_png,
        aspect_ratio=aspect,
        ref_images=ref_imgs if ref_imgs else None,
        engine=req_engine,
        seed=eff_seed,
        init_strength=init_strength,
        init_image=init_img,
        prefer_edit=bool(ref_imgs),
        bypass_cache=True,
        fresh_seed=fresh_seed,
        extra_negative=eff_neg,
    )
    if _is_monochrome_project(pd=pd):
        _enforce_monochrome_png(out_png)

    updated_item = props_backdrops.update_item_assets(
        pd,
        slug,
        name=name,
        kind=resolved_kind,
        item_id=safe,
        image_rel=out_rel,
    )
    return {
        "status": "ok",
        "item": updated_item,
        "image_url": f"/file/{slug}/{out_rel}",
        "converted_url": f"/file/{slug}/{out_rel}",
        "used_ref_photo": bool(ref_img),
        "model": model_used,
    }


@route("POST", "/api/v2_generate_asset_prompt")
def _v2_generate_asset_prompt(r: Request):
    """Generate a detailed, local-GPU-ready visual prompt for a background, prop, wardrobe/cast or set (Ollama/local LLM
    first). A keyframe's prompt (`shot`) is not written by an AI: it is built from Steps 02-14."""
    import contextlib

    import bookkit

    slug = str(r.body.get("project") or "").strip()
    kind = str(r.body.get("kind") or "prop").strip().lower()
    name = str(r.body.get("name") or "").strip()
    current_prompt = str(r.body.get("current_prompt") or "").strip()
    context = str(r.body.get("context") or "").strip()
    req_engine = str(r.body.get("engine") or "local").strip().lower()
    if not name and not current_prompt:
        raise PlanError("name or current_prompt is required")
    if kind == "keyframe":
        # A keyframe's prompt is what Steps 02-14 say about its shot, put together by the prompt builder: no AI. The AI
        # writer knew every character of the film but not who is in the shot, and wrote them all into it.
        from studio_app import keyframe_context
        shot_id = "".join(ch for ch in str(r.body.get("shot") or "").strip() if ch.isalnum() or ch in "-_")
        if not slug or not shot_id:
            raise PlanError("project and shot are required to write a keyframe prompt")
        built = keyframe_context.default_prompt_for(slug, pdir(slug, "book"), shot_id)
        if not built:
            raise PlanError(f"{shot_id} is not in the Step 14 shot list: generate or fix the shot list first.")
        return {"status": "ok", "prompt": built, "engine": "Steps 02-14", "shot": shot_id}

    style_lbl, style_pos, _style_neg, is_photo = ("", "", "", False)
    continuity_desc = ""
    if slug:
        pd = pdir(slug, "book")
        with contextlib.suppress(Exception):
            style_lbl, style_pos, _style_neg, is_photo = _resolve_set_film_style(pd)
        with contextlib.suppress(Exception):
            import continuity_book
            from studio_app import props_backdrops

            def _is_generated_boilerplate(text: str) -> bool:
                low = text.lower()
                n_low = name.lower()
                style_frag = _clean_prompt_fragment(style_pos).lower()[:35]
                return bool(
                    low.startswith(n_low + ", clean flat")
                    or low.startswith(n_low + ":")
                    or (style_frag and len(style_frag) > 12 and style_frag in low)
                    or "illustration paper background" in low
                    or "single isolated object only" in low
                    or "single isolated element" in low
                    or "flat dark cast shadow silhouette on the ground (" in low
                    or "flat elongated dark gray-black cast shadow" in low
                    or "flat translucent dark gray-black cast shadow" in low
                    or "empty pale sandy dirt ground with a single flat" in low
                    or "small loose detached clumps of soft animal fur only (" in low
                    or "delicate loose wisps of soft" in low
                    or "small pinched lock of soft" in low
                    or "irregular fluffy clump of shed soft" in low
                    or "single dried golden-tan leafless" in low
                    or "single straight unbranched dry golden-tan" in low
                    or "no watermarks" in low
                    or "no photorealism" in low
                )

            cb = continuity_book.load(pd) or {}
            nk = props_backdrops.norm_item_key(name)
            for sec in ("props", "locations", "characters"):
                for entry in cb.get(sec) or []:
                    if isinstance(entry, dict) and props_backdrops.norm_item_key(str(entry.get("name") or "")) == nk:
                        cand_cb = str(entry.get("token") or entry.get("description") or "").strip()
                        if cand_cb and not _is_generated_boilerplate(cand_cb):
                            continuity_desc = cand_cb
                        break
                if continuity_desc:
                    break
            if not continuity_desc and kind in ("prop", "backdrop"):
                pb = props_backdrops.load_props_backdrops(pd, slug, auto_extract=False)
                for entry in pb.get("items") or []:
                    if isinstance(entry, dict) and props_backdrops.norm_item_key(str(entry.get("name") or "")) == nk:
                        cand_p = str(entry.get("prompt") or "").strip()
                        if cand_p and not _is_generated_boilerplate(cand_p):
                            continuity_desc = cand_p
                        break

    story_ctx = ""
    if slug and not continuity_desc:
        with contextlib.suppress(Exception):
            import continuity_book as _cb_mod
            _cb = _cb_mod.load(pd) or {}
            loc_names = [str(e.get("name") or "").strip() for e in (_cb.get("locations") or []) if isinstance(e, dict) and str(e.get("name") or "").strip()]
            char_names = [str(e.get("name") or "").strip() for e in (_cb.get("characters") or []) if isinstance(e, dict) and str(e.get("name") or "").strip()]
            parts_ctx = []
            if loc_names:
                parts_ctx.append(f"Locations: {', '.join(loc_names[:3])}")
            if char_names:
                parts_ctx.append(f"Characters: {', '.join(char_names[:4])}")
            proj_json = pd / f"{slug}.json"
            if proj_json.is_file():
                pj = json.loads(proj_json.read_text(encoding="utf-8", errors="replace"))
                if isinstance(pj, dict):
                    logline = str(pj.get("logline") or pj.get("premise") or "").strip()
                    if logline:
                        parts_ctx.append(f"Story: {logline[:180]}")
                    scene_snippets = []
                    nk_words = [w for w in name.lower().split() if len(w) > 2 and w not in ("the", "and", "old")]
                    for sc in (pj.get("scenes") or []):
                        if not isinstance(sc, dict):
                            continue
                        sc_txt = " ".join(str(sc.get(k) or "") for k in ("location", "action", "visual", "description", "summary")).strip()
                        if sc_txt and (any(w in sc_txt.lower() for w in nk_words) or not scene_snippets):
                            scene_snippets.append(sc_txt[:220])
                            if any(w in sc_txt.lower() for w in nk_words):
                                break
                    if scene_snippets:
                        parts_ctx.append(f"Scene Context: {scene_snippets[0]}")
            story_ctx = "; ".join(parts_ctx)

    merged_ctx = "; ".join(x for x in (_clean_prompt_fragment(continuity_desc), _clean_prompt_fragment(context)) if x)

    low_nm_req = name.lower()
    if kind == "prop" and "shadow" in low_nm_req and "no shadow" not in low_nm_req and "no hard shadow" not in low_nm_req:
        prop_guide = (
            "Subject: top-down bird's-eye view looking straight down at flat pale sandy dirt ground with an elongated dark grey-black cast shadow silhouette "
            "(curved back, pointed ears, long curved tail silhouette shape) projected flat across the sand from off-screen sunlight (NEVER draw a standing body); "
            "Setting: clean pale sandy dirt ground only; Composition: overhead top-down view of empty ground with cast shadow; Lighting: soft diffused shadow boundary; "
            "Mood: tense, natural; Constraints: cast shadow on empty dirt ground only, no text, no watermarks."
        )
    elif kind == "prop" and ("tuft" in low_nm_req or "fur" in low_nm_req):
        bg_hint = "clean flat light warm-gray illustration paper background" if "white" in low_nm_req else "clean flat white illustration paper background"
        color_req = "pure bright white " if "white" in low_nm_req else ""
        prop_guide = (
            f"Subject: ONE single small pinched clump of shed soft {color_req}animal fur fluff matching the story animal (irregular soft fur clump, NOT a radial starburst, NOT a ring, NOT a feather); "
            f"Setting: {bg_hint}; Composition: centered single-clump view; Lighting: style-matched shading; "
            "Mood: clear, natural; Constraints: single isolated fur clump only, no text, no watermarks."
        )
    else:
        prop_guide = (
            "Subject: unambiguous physical form, material, color, and scale matching the story setting (if grass/prairie stalk, keep it a slender wild grass stalk, not corn); "
            "Setting: contrasting clean flat illustration paper background; Composition: centered full-object view; "
            "Lighting: style-matched shading; Mood: clear, natural; Constraints: single isolated element only, no people, no hands, no text, no watermarks."
        )

    kind_guide = {
        "backdrop": "Subject: empty scenic environment with exact terrain/foliage/landmarks (strip non-visual script notes like dissolve/sound/Sc numbers); Setting: outdoor/architectural vista; Composition: wide establishing shot with depth; Lighting: natural/practical atmospheric light; Mood: story-matched; Constraints: no people, no foreground characters, no text, no watermarks.",
        "prop": prop_guide,
        "cast": "Subject: character species/age/build/face/hair/eyes and exact solid-color worn wardrobe (top to footwear); Setting: clean neutral studio backdrop; Composition: centered character sheet view; Lighting: even soft key + rim light; Mood: authentic to character; Constraints: no held props, no background clutter, no text.",
        "wardrobe": "Subject: worn costume breakdown with exact solid colors and fabric textures; Setting: clean neutral studio backdrop; Composition: full outfit view; Lighting: even studio light; Mood: character-matched; Constraints: no extra accessories or text.",
        "set": "Subject: ONLY the exact environment, terrain, natural features, or interior described in Asset Name and Source Continuity Details (NEVER invent buildings, houses, rooms, furniture, or artificial lights that are not requested); Setting: natural or built environment matching the scene itself (NEVER a film set, diorama, or studio backdrop); Composition: wide establishing view of the actual scene; Lighting: natural or scene-appropriate lighting only; Mood: story-matched; Constraints: no people, no characters, no text.",
        "keyframe": "Subject: character pose/expression, wardrobe, and action; Setting: scene location; Composition: 16:9 cinematic storyboard framing with foreground-to-background depth; Lighting: concrete scene lighting; Mood: emotional beat; Constraints: no text, no watermarks.",
        "video": "Subject: clear motion action; Setting: consistent scene location; Composition & Camera Movement: MUST specify exact camera trajectory through the scene with zero ambiguity (start framing -> exact movement direction, height, and speed -> end framing); Lighting: consistent scene light; Mood: scene tone; Constraints: 4-6s single continuous shot, no text.",
    }.get(kind, "Follow [Subject], [setting], [style], [composition], [lighting], [mood], [constraints] (no text).")
    # The story-flow requirements of the asset's step (story_standards.py): material, depth, landmarks, anchors, ...
    std_step = {"prop": step_numbers.PROPS, "backdrop": step_numbers.PROPS, "cast": step_numbers.CAST,
                "wardrobe": step_numbers.CAST, "set": step_numbers.SETS, "keyframe": step_numbers.KEYFRAMES,
                "video": step_numbers.VIDEO}.get(kind)
    if std_step:
        import story_standards
        kind_guide = f"{kind_guide} {story_standards.brief(std_step)}"
        if kind == "video":                         # Step 20 syncs the speaking shots: shoot them so it can
            kind_guide = f"{kind_guide} {story_standards.brief(step_numbers.POLISH)}"

    ref_facts = ""
    if name and kind in ("set", "backdrop", "cast", "prop"):
        with contextlib.suppress(Exception):
            from .reference_lookup import lookup_visual_facts
            lookup_kind = "creature" if kind == "cast" else ("habitat" if kind in ("set", "backdrop") else "general")
            ref_facts = lookup_visual_facts(name, kind=lookup_kind)

    llm_prompt = (
        "Write ONE fresh, detailed, standalone visual prompt strictly in this exact order:\n"
        "[Subject], [setting], [style], [composition], [lighting], [mood], [constraints]\n"
        "Every element must be specified with ZERO ambiguity (exact physical shape, material, color).\n"
        "Preserve EVERY color, material, and object word from Asset Name (e.g. if Asset Name says 'white', you MUST include 'white').\n"
        "STRICT FAITHFULNESS: Describe ONLY what is actually part of Asset Name, Source Continuity Details, and Real-World Reference Facts. NEVER invent unrequested buildings, houses, rooms, furniture, film-set/diorama framing, or artificial lights.\n"
        "Use commas ONLY between parts (never '+' or ';'). Describe ONLY what should appear in the image—do not name forbidden animals/objects inside the positive prompt.\n"
        f"Asset Type: {kind}\n"
        f"Asset Name: {_clean_prompt_fragment(name) or 'Untitled'}\n"
        f"Visual Style: {_clean_prompt_fragment(style_pos) or style_lbl or 'cinematic realism'}\n"
        f"Slot Requirements: {kind_guide}\n"
        + (f"Real-World Reference Facts (use for accurate anatomy/habitat): {ref_facts}\n" if ref_facts else "")
        + (f"Story World Context: {story_ctx}\n" if story_ctx else "")
        + (f"Source Continuity Details (MUST preserve): {merged_ctx}\n" if merged_ctx else "")
        + (f"Reference Concept: {_clean_prompt_fragment(current_prompt)}\n" if (not name and current_prompt) else "")
        + 'Reply with ONLY valid JSON: {"prompt": "one comma-separated prompt following [Subject], [setting], [style], [composition], [lighting], [mood], [constraints] (40-100 words), no raw style IDs, no text, no watermarks"}'
    )
    sys_msg = "You write crisp, concrete visual prompts for local Stable Diffusion / FLUX / Wan models strictly following [Subject] + [setting] + [style] + [composition] + [lighting] + [mood] + [constraints]. Output JSON only."

    def _chk(d):
        if not isinstance(d, dict) or not str(d.get("prompt") or "").strip():
            raise ValueError("prompt is required")

    engines = ["local"] if req_engine in ("local", "ollama", "computer", "auto") else [req_engine, "local"]
    local_model_name = str(r.body.get("model") or "").strip()
    if not local_model_name and "local" in engines:
        with contextlib.suppress(Exception):
            from local_runners.ollama_lifecycle import ensure_ollama_started
            from .llm import local_llm_status

            st_llm = local_llm_status()
            avail_models = [str(m).strip() for m in (st_llm.get("models") or []) if str(m).strip()]
            if not avail_models and not st_llm.get("ready"):
                boot_ol = ensure_ollama_started(root=ROOT, wait_ready_s=8.0)
                if boot_ol.get("status") in ("started", "already_running"):
                    st_llm = local_llm_status(force=True)
                    avail_models = [str(m).strip() for m in (st_llm.get("models") or []) if str(m).strip()]
            if avail_models:
                local_model_name = avail_models[0]
    for eng in engines:
        try:
            call_model = local_model_name if eng == "local" else None
            if eng == "local" and not call_model:
                # Try Ollama vision/text JSON helper which probes /api/tags directly
                from . import set_vision_sync
                parsed, ollama_eng = set_vision_sync._call_ollama_vision_json(f"{sys_msg}\n\n{llm_prompt}", None, timeout=45.0)
                if isinstance(parsed, dict) and str(parsed.get("prompt") or "").strip():
                    return {"status": "ok", "prompt": str(parsed["prompt"]).strip(), "engine": ollama_eng or "ollama"}
                continue
            res = bookkit.llm_json(llm_prompt, sys_msg, model=call_model, engine=eng, validate=_chk, temperature=0.0)
            out_p = str(res["prompt"]).strip()
            if out_p:
                return {"status": "ok", "prompt": out_p, "engine": eng}
        except Exception as exc:
            log.warning("_v2_generate_asset_prompt(%s) engine=%s failed: %s", name or kind, eng, exc)
            continue

    is_2d_ink = (not is_photo) and any(
        k in f"{style_lbl} {style_pos}".lower()
        for k in ("comic", "ink", "2d", "watercolor", "storybook", "anime", "ukiyo", "poster", "cel")
    )
    subj_fb = _clean_prompt_fragment(name or current_prompt)
    if merged_ctx:
        subj_fb = f"{subj_fb}: {merged_ctx}"
    low_subj = subj_fb.lower()
    is_shadow = (
        kind == "prop"
        and "shadow" in low_subj
        and "no shadow" not in low_subj
        and "no hard shadow" not in low_subj
    )
    is_tuft = kind == "prop" and ("tuft" in low_subj or "fur" in low_subj)
    is_stalk = kind == "prop" and "stalk" in low_subj
    is_white_subj = kind == "prop" and "white" in low_subj
    extra_const = ""
    if is_shadow:
        # Omit animal nouns from positive prompt (cfg=1.0 ignores negative_prompt) and provide a dirt ground plane.
        subj_fb = "empty pale sandy dirt ground with a single flat dark gray-black cast shadow silhouette stretched diagonally across the dirt, soft diffused shadow edges, overhead angled view"
        extra_const = ", cast shadow on empty ground only"
    elif is_tuft:
        # Describe an irregular fluffy clump without 'base'/'fanned'/'tapered'/'feathery' (which draw stems/feathers).
        if "white" in low_subj:
            subj_fb = "irregular fluffy clump of shed soft white animal fur fluff, overlapping soft curled fur fibers with soft fuzzy edges"
        elif "red-orange" in low_subj or "orange" in low_subj:
            subj_fb = "irregular fluffy clump of shed soft red-orange animal fur fluff, overlapping soft curled fur fibers with soft fuzzy edges"
        else:
            subj_fb = f"irregular fluffy clump of shed soft animal fur fluff ({subj_fb}), overlapping soft curled fur fibers with soft fuzzy edges"
        extra_const = ", loose fur fluff clump only"
    elif is_stalk:
        subj_fb = f"single straight unbranched dry golden-tan tallgrass stalk with thin brittle stem ({subj_fb})"
        extra_const = ", single dry unbranched grass stem only"
    elif kind == "backdrop":
        # Strip non-visual script/audio/continuity clauses (stopping at comma/semicolon/period) and weather triggers like 'lightning-split'
        subj_fb = re.sub(r"\blightning-split\b", "split", subj_fb, flags=re.IGNORECASE)
        subj_fb = re.sub(r"\((?:dissolve|fade|cut)[^)]*\)", "", subj_fb, flags=re.IGNORECASE)
        subj_fb = re.sub(r"\b(?:time has passed since|all sound and movement|matching)\b[^,.;]*[,.;]?", "", subj_fb, flags=re.IGNORECASE)
        subj_fb = re.sub(r"\s{2,}", " ", subj_fb).strip(" ,.;:")

    prop_setting_fb = (
        (
            "pale sandy dirt ground surface viewed from above"
            if is_shadow
            else ("clean flat light warm-gray illustration paper background" if is_white_subj else "clean flat white illustration paper background")
        )
        if is_2d_ink
        else ("clean stylized neutral gray background" if not is_photo else "clean neutral studio background")
    )
    prop_light_fb = (
        "bold black ink outlines, graphic-novel cel shading, crisp highlights"
        if is_2d_ink
        else ("clean stylized animated lighting" if not is_photo else "even soft studio key light with subtle contact shadow")
    )
    prop_const_fb = (
        f"2D hand-inked illustration of a single isolated object only{extra_const}, no photorealism, no 3D clay, no people, no hands, no text, no watermarks"
        if is_2d_ink
        else f"single isolated object only{extra_const}, no people, no hands, no text, no watermarks"
    )
    comp_fb = (
        "camera starts at wide eye-level framing, tracks smoothly forward at steady pace through the scene, and ends on a medium close-up of the subject"
        if kind == "video"
        else ("wide establishing frame with depth" if kind == "backdrop" else "centered full-object view, crisp silhouette")
    )
    # Deterministic fallback following [Subject] + [setting] + [style] + [composition] + [lighting] + [mood] + [constraints]
    fallback_prompt = _assemble_visual_prompt(
        subject=subj_fb,
        setting="expansive scenic environment" if kind in ("backdrop", "video") else prop_setting_fb,
        style=_clean_prompt_fragment(style_pos) or style_lbl or "cinematic illustration",
        composition=comp_fb,
        lighting="natural atmospheric directional light" if kind in ("backdrop", "video") else prop_light_fb,
        mood="immersive, grounded" if kind in ("backdrop", "video") else "clear, natural",
        constraints="no people, no foreground characters, no text, no watermarks" if kind == "backdrop" else prop_const_fb,
    )
    return {"status": "ok", "prompt": fallback_prompt, "engine": "deterministic"}


@route("POST", "/api/v2_props_backdrops_extract")
def _v2_props_backdrops_extract(r: Request):
    """Step 02: Pull Props & Dynamic Backdrops from script, beats, shot list, and Continuity Book."""
    from studio_app import props_backdrops

    slug = str(r.body.get("project") or "").strip()
    if not slug:
        raise PlanError("project is required")
    bring_back = r.body.get("bring_back") or []        # names the user deleted and wants listed again
    if not isinstance(bring_back, list):
        raise PlanError("bring_back must be a list of names")
    pd = pdir(slug, "book")
    return props_backdrops.extract_props_and_backdrops_from_script(
        pd,
        slug,
        merge_existing=bool(r.body.get("merge_existing", True)),
        bring_back=[str(x) for x in bring_back],
    )


@route("POST", "/api/v2_prop_backdrop_save")
def _v2_prop_backdrop_save(r: Request):
    """Step 02: Add, update, or delete a Prop or Dynamic Backdrop and sync its prompt downstream."""
    from studio_app import props_backdrops

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    item_id = str(r.body.get("id") or "").strip()
    delete = bool(r.body.get("delete", False))
    if not slug or (not name and not item_id):
        raise PlanError("project and item name are required")
    pd = pdir(slug, "book")
    raw_scenes = r.body.get("scenes")
    scenes: list[str] | None = None
    if isinstance(raw_scenes, list):
        scenes = [str(x).strip() for x in raw_scenes if str(x).strip()]
    elif isinstance(raw_scenes, str):
        scenes = [x.strip() for x in re.split(r"[,;\s]+", raw_scenes) if x.strip()]
    prompt = str(r.body.get("prompt") or "").strip()
    out = props_backdrops.save_prop_backdrop_item(
        pd,
        slug,
        name=name,
        kind=str(r.body.get("kind") or "prop").strip().lower(),
        prompt=prompt,
        home_room=str(r.body.get("home_room") or "").strip(),
        state=str(r.body.get("state") or "").strip(),
        scenes=scenes,
        item_id=item_id,
        delete=delete,
    )
    if name:                                               # steps/10_props/prompts/<prop>.txt
        if delete:
            step_files.remove_prompt(pd, step_numbers.PROPS, name)
        else:
            step_files.save_prompt(pd, step_numbers.PROPS, name, prompt)
    return out


@route("POST", "/api/v2_prop_backdrop_render")
def _v2_prop_backdrop_render(r: Request):
    """Step 02: Generate a stylized Prop/Backdrop plate from its prompt or re-convert an imported photo as-is."""
    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    if not slug or not name:
        raise PlanError("project and item name are required")
    pd = pdir(slug, "book")
    raw_ss = r.body.get("style_strength")
    style_strength: float | None = None
    if raw_ss is not None and str(raw_ss).strip() != "":
        try:
            style_strength = max(0.25, min(0.95, float(raw_ss)))
        except (TypeError, ValueError):
            style_strength = None
    return _render_prop_or_backdrop_plate(
        slug,
        pd,
        name,
        kind=str(r.body.get("kind") or "prop").strip().lower(),
        item_id=str(r.body.get("id") or "").strip(),
        prompt_override=str(r.body.get("prompt") or "").strip(),
        use_ref=bool(r.body.get("use_ref", True)),
        req_engine=str(r.body.get("engine") or "auto").strip().lower(),
        style_strength=style_strength,
        fresh_seed=bool(r.body.get("fresh_seed", False)),
    )


@route("POST", "/api/v2_prop_backdrop_upload")
def _v2_prop_backdrop_upload(r: Request):
    """Step 02: Import a photo for a Prop or Dynamic Backdrop, convert as-is, run image-to-text, and queue the later steps."""
    from studio_app import props_backdrops, set_vision_sync, upload_validation

    slug = str(r.body.get("project") or "").strip()
    name = str(r.body.get("name") or "").strip()
    b64 = str(r.body.get("image_base64") or "").strip()
    if not slug or not name or not b64:
        raise PlanError("project, item name, and image_base64 are required")

    raw, detected_ext = upload_validation.decode_verified_base64(b64, kind="image", min_bytes=64)
    ext = detected_ext if detected_ext in (".png", ".jpg", ".webp") else ".png"

    pd = pdir(slug, "book")
    kind = props_backdrops.classify_kind(name, str(r.body.get("kind") or ""))
    safe = str(r.body.get("id") or props_backdrops.safe_item_slug(name)).strip()

    refs_dir = pd / "assets" / "props" / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    for old_ext in (".png", ".jpg", ".jpeg", ".webp"):
        old_p = refs_dir / f"{safe}_ref{old_ext}"
        if old_p.is_file():
            old_p.unlink(missing_ok=True)
    ref_rel = f"assets/props/refs/{safe}_ref{ext}"
    (pd / ref_rel).write_bytes(raw)
    from studio_app import reference_clean        # caption bars and credits cut off, published art reported (#7)
    ref_check = reference_clean.clean(pd / ref_rel, str(r.body.get("file_name") or ""))

    item = props_backdrops.update_item_assets(
        pd,
        slug,
        name=name,
        kind=kind,
        item_id=safe,
        ref_rel=ref_rel,
    )
    out: dict[str, Any] = {
        "status": "ok",
        "item": item,
        "name": name,
        "kind": kind,
        "ref_url": f"/file/{slug}/{ref_rel}",
        "ref_rel": ref_rel,
        "reference_check": ref_check,
    }

    if bool(r.body.get("convert_now", True)):
        raw_ss = r.body.get("style_strength")
        style_strength: float | None = None
        if raw_ss is not None and str(raw_ss).strip() != "":
            try:
                style_strength = max(0.25, min(0.95, float(raw_ss)))
            except (TypeError, ValueError):
                style_strength = None
        conv = _render_prop_or_backdrop_plate(
            slug,
            pd,
            name,
            kind=kind,
            item_id=safe,
            use_ref=True,
            req_engine=str(r.body.get("engine") or "auto").strip().lower(),
            style_strength=style_strength,
        )
        out["converted_url"] = conv["converted_url"]
        out["image_url"] = conv["image_url"]
        out["model"] = conv["model"]
        out["item"] = conv["item"]

    # Automatically run image-to-text on the imported photo to update the prop/backdrop prompt across Steps 10 & 18
    if bool(r.body.get("auto_describe", True)):
        try:
            vision_sync = set_vision_sync.sync_prop_or_backdrop_from_imported_image(
                pd,
                slug,
                name,
                pd / ref_rel,
                kind=kind,
                item_id=safe,
            )
            out["vision_sync"] = vision_sync
            if vision_sync.get("ok"):
                out["prompt"] = vision_sync.get("prompt", "")
        except Exception as e:
            log.debug("Auto image-to-text on prop/backdrop import skipped for %s: %s", name, e)
    vs = out.get("vision_sync")
    out["reference_prompt"] = reference_prompts.from_vision(           # the Step 10 reference prompt window
        pd, step_numbers.PROPS, name, pd / ref_rel, vs, (vs or {}).get("prompt", "") if isinstance(vs, dict) else "")

    # The later steps that use it follow when this step is approved
    try:
        out["import_sync"] = set_vision_sync.record_import_sync(pd, slug, kind=kind, name=name, source_step=step_numbers.PROPS)
    except Exception as e:
        log.debug("Sync queue on prop/backdrop import skipped for %s: %s", name, e)

    return out



