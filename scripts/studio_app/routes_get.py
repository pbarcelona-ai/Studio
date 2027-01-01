"""GET routes of the JSON API."""
import os
import re
from pathlib import Path
from typing import Any
import character_tokens
import detect_scene_changes
import model_advisor
from layout import project_dir as pdir
from bookkit import SLUG_RE

from .api import HttpError, Request, route
from .log import get_logger

log = get_logger("routes_get")
from . import engines, pipeline_engines, turnaround_sheet
from .adapt import adaptation_data, cast_lock_data, grading_data, screenplay_data
from .chapters import chapter_list, chapter_text
from .export import credits_get, exports_data, shares_data
from .cleanup import cleanup_scan, files_inventory
from .common import num
from .config import ROOT
from .gallery import compare_data, library, showcase
from .generation import film_status
from .gpus import gpu_profile, suggestions
from .jobs import JOB
from .kaggle_cleanup import kaggle_cleanup_scan
from .kaggle_runs import kaggle_runs, kernel_ref, kernel_status
from .llm import clip_prompt, gallery, local_llm_status
from .media import media_inventory
from .overview import setup_status, status
from .planner import chapter_shots
from .projects import load_global_params
from .providers import providers_data
from .path import path_data
from .scenes import scene_data
from .takes import lipsync_candidates, storyboard
from studio_app import step_home
import studio_paths  # noqa: E402  (the projects and books folders the user chose)


@route("GET", "/api/scenes")
def _scenes(r: Request):
    return scene_data(r.q("project"), r.q("chapter"))


@route("GET", "/api/adaptation")
def _adaptation(r: Request):
    return adaptation_data(r.q("project"))


@route("GET", "/api/cast_lock")
def _cast_lock(r: Request):
    return cast_lock_data(r.q("project"))


@route("GET", "/api/exports")
def _exports(r: Request):
    return exports_data(r.q("project"))


@route("GET", "/api/shares")
def _shares(r: Request):
    return shares_data(r.q("project"))


@route("GET", "/api/credits")
def _credits(r: Request):
    return credits_get(r.q("project"))


@route("GET", "/api/grading")
def _grading(r: Request):
    return grading_data(r.q("project"))


@route("GET", "/api/screenplay")
def _screenplay(r: Request):
    return screenplay_data(r.q("project"), r.q("scene"))


@route("GET", "/api/chapters")
def _chapters(r: Request):
    return chapter_list(r.q("project"))


@route("GET", "/api/chapter_text")
def _chapter_text(r: Request):
    return chapter_text(r.q("project"), r.q("n"))


@route("GET", "/api/chapter_shots")
def _chapter_shots(r: Request):
    return chapter_shots(r.q("project"))


@route("GET", "/api/files")
def _files(r: Request):
    return {"folders": files_inventory(r.q("project"))}


@route("GET", "/api/cleanup_scan")
def _cleanup_scan(r: Request):
    return {"categories": cleanup_scan()}


@route("GET", "/api/lipsync_candidates")
def _lipsync_candidates(r: Request):
    return lipsync_candidates(r.q("project"), r.q("medium") == "1")


@route("GET", "/api/storyboard")
def _storyboard(r: Request):
    return storyboard(r.q("project"), num({"s": r.q("start", "1")}, "s", 1, int, 1), num({"e": r.q("end", "24")}, "e", 24, int, 1))


@route("GET", "/api/film_status")
def _film_status(r: Request):
    return film_status(r.q("project"))


@route("GET", "/api/suggest")
def _suggest(r: Request):
    return suggestions(r.q("look"), r.q("service"), r.q("gpu"))


@route("GET", "/api/media_changes")
def _media_changes(r: Request):
    """Pictures and clips that changed in a project since `since` (media_watch.py; polled by web/static/js/media_live.js)."""
    from .media_watch import media_changes
    return media_changes(r.q("project"), r.q("since"), r.q("epoch"))


@route("GET", "/api/gpu_profile")
def _gpu_profile(_r: Request):
    prof = gpu_profile()
    try:
        import npu
        prof = {**prof, "npu": npu.status()}
    except Exception as e:     # NPU detection must never break the hardware card
        prof = {**prof, "npu": {"present": False, "speech_ready": False, "missing": [f"NPU check failed: {e}"]}}
    return prof


@route("GET", "/api/media")
def _media(r: Request):
    return media_inventory(r.q("project"))


@route("GET", "/api/kaggle_runs")
def _kaggle_runs(r: Request):
    return {"runs": kaggle_runs()}


@route("GET", "/api/kaggle_cleanup_scan")
def _kaggle_cleanup_scan(r: Request):
    return kaggle_cleanup_scan()


@route("GET", "/api/kernel_status")
def _kernel_status(r: Request):
    return kernel_status(kernel_ref(r.q("ref")))


@route("GET", "/api/setup")
def _setup(r: Request):
    return setup_status()


@route("GET", "/api/local_llm")
def _local_llm(r: Request):                              # the page asks again when you open the Models tab, come back to the window, or press Check again
    return local_llm_status(force=r.q("fresh") == "1")


@route("GET", "/api/compare")
def _compare(r: Request):
    return compare_data()


@route("GET", "/api/showcase")
def _showcase(r: Request):
    return showcase()


@route("GET", "/api/library")
def _library(r: Request):
    return library()


@route("GET", "/api/gallery")
def _gallery(r: Request):
    slug = r.q("project")
    return {"items": gallery(slug) if SLUG_RE.match(slug) else []}


@route("GET", "/api/status")
def _status(r: Request):
    return status()


@route("GET", "/api/debug_media_payload")
def _debug_media_payload(r: Request):
    from . import routes_post

    return {"status": "ok", "payload": routes_post.get_last_media_debug()}


@route("GET", "/api/log")
def _log(r: Request):
    from datetime import datetime
    from pathlib import Path

    since = max(num({"since": r.q("since", "0")}, "since", 0, int, 0), 0)
    with JOB.lock:
        lines = list(JOB.lines[since:])
        nxt = len(JOB.lines)
        running = JOB.running
        current = JOB.current
        queued = len(JOB.queue)
        st = dict(getattr(JOB, "state", None) or {})

    raw_steps = st.get("steps")
    steps: list[Any] = raw_steps if isinstance(raw_steps, list) else []
    idx = int(st.get("index") or 0)
    script = ""
    if steps:
        active_step = steps[min(max(0, idx), len(steps) - 1)]
        if isinstance(active_step, dict):
            argv = active_step.get("argv") or []
            for tok in argv:
                s_tok = str(tok)
                if s_tok.endswith(".py"):
                    script = Path(s_tok).name
                    break

    started = str(st.get("started") or "")
    ended = str(st.get("ended") or "")
    elapsed_sec = 0.0
    if started:
        try:
            t0 = datetime.strptime(started, "%Y-%m-%d %H:%M:%S")
            t1 = datetime.strptime(ended, "%Y-%m-%d %H:%M:%S") if (ended and not running) else datetime.now()
            elapsed_sec = max(0.0, round((t1 - t0).total_seconds(), 1))
        except ValueError:
            elapsed_sec = 0.0

    exit_code: int | None = None
    exit_path = str(st.get("exit") or "")
    if exit_path and not running:
        try:
            exit_code = int(Path(exit_path).read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            exit_code = None

    return {
        "lines": lines,
        "next": nxt,
        "running": running,
        "current": current,
        "queued": queued,
        "project": str(st.get("project") or ""),
        "status": str(st.get("status") or ("running" if running else "idle")),
        "started": started,
        "elapsed_sec": elapsed_sec,
        "step_index": idx,
        "step_total": len(steps),
        "script": script,
        "exit_code": exit_code,
    }


@route("GET", "/api/old_pictures")
def _old_pictures(r: Request):
    from .old_pictures import old_pictures
    n = r.q("n", "")
    return old_pictures(r.q("project"), int(n) if n.isdigit() else None)


@route("GET", "/api/results")
def _results(r: Request):
    from .results import results_data
    return results_data(r.q("project"), r.q("kind", "any"))


@route("GET", "/api/sessions")
def _sessions(r: Request):
    from .resume import sessions_data
    return sessions_data(with_kernels=r.q("kernels", "") == "1")


@route("GET", "/api/path")
def _path(r: Request):
    return path_data(r.q("project"))


@route("GET", "/api/providers")
def _providers(r: Request):
    return providers_data()


@route("GET", "/api/clip_prompt")
def _clip_prompt(r: Request):
    return clip_prompt(r.q("project"), int(r.q("row", "0")))


@route("GET", "/api/global_params")
def _global_params(r: Request):
    project = r.q("project")
    if not project:
        raise HttpError(400, "project is required")
    return load_global_params(project)


# ---- /api/characters?action=...
def _archetype_or_400(name: str):
    try:
        return character_tokens.CharacterArchetype(name)
    except ValueError:
        raise HttpError(400, f"unknown archetype: {name}") from None


def _ch_list_series(r: Request):
    return {"series": character_tokens.list_series()}


def _load_cast_removed(slug: str) -> set[str]:
    import json

    slug = str(slug or "").strip()
    if not slug or not SLUG_RE.match(slug):
        return set()
    rf = step_home.data_file(pdir(slug, "book"), "cast_removed.json")
    if not rf.is_file():
        return set()
    try:
        doc = json.loads(rf.read_text(encoding="utf-8")) or {}
        items = doc.get("removed") if isinstance(doc, dict) else []
        if isinstance(items, list):
            return {str(x).strip().lower() for x in items if str(x or "").strip()}
    except Exception as e:
        log.debug("cast_removed.json read failed: %s", e)
    return set()


def _ch_list(r: Request):
    series = r.q("series")
    return {
        "series": character_tokens.list_series(),
        "characters": character_tokens.list_characters(series),
        "removed": sorted(_load_cast_removed(series)),
    }


def _ch_get(r: Request):
    return {"character": character_tokens.load_character(r.q("series"), r.q("name"))}


def _ch_tokens(r: Request):
    return {"tokens": character_tokens.get_all_character_tokens(r.q("series"))}


def _ch_sync(r: Request):
    return {"synced": character_tokens.sync_characters_from_project(r.q("project")), "series": r.q("series")}


def _ch_references(r: Request):
    series, name = r.q("series"), r.q("name")
    return {"pictures": character_tokens.reference_pictures(series, name),
            "folder": studio_paths.to_rel(character_tokens.get_reference_dir(series, name))}


def _ch_archetypes(r: Request):              # the Characters tab wants {archetype: {...}} (keys fill the dropdown)
    return {"archetypes": {a.value: {"label": a.value.replace("_", " ").title(), **character_tokens.get_archetype_fields(a)}
                           for a in character_tokens.CharacterArchetype}}


def _ch_archetype_fields(r: Request):        # and {field: {type, required}} for the chosen archetype (a * marks required ones)
    name = r.q("archetype")
    cfg = character_tokens.get_archetype_fields(_archetype_or_400(name))
    fields = {}
    for key, required in (("required_physical", True), ("optional_physical", False), ("required_fields", True), ("optional_fields", False)):
        for f in cfg.get(key, []):
            fields[f] = {"type": "string", "required": required}
    return {"archetype": name, "fields": fields}


def _ch_valid_values(r: Request):            # dropdown choices: all fields at once, or one field with ?field=
    field = r.q("field")
    if field:
        values = character_tokens.get_valid_values(field)
        return {"field": field, "values": values, "valid_values": {field: values}}
    return {"valid_values": {k: list(v) for k, v in character_tokens.VALID_VALUES.items()}}


_CHARACTER_GET = {"list_series": _ch_list_series, "list": _ch_list, "get": _ch_get, "tokens": _ch_tokens, "sync": _ch_sync,
                  "references": _ch_references, "archetypes": _ch_archetypes, "archetype_fields": _ch_archetype_fields,
                  "valid_values": _ch_valid_values}


@route("GET", "/api/characters")
def _characters(r: Request):
    action = r.q("action", "list")
    fn = _CHARACTER_GET.get(action)
    if fn is None:
        raise HttpError(400, f"unknown action: {action}")
    return fn(r)


@route("GET", "/api/storyline_changes")
def _storyline_changes(r: Request):
    slug = r.q("project")
    if not slug:
        raise HttpError(400, "project is required")
    try:
        pd = pdir(slug, "book")
    except Exception as e:
        raise HttpError(400, str(e)) from e
    return detect_scene_changes.detect_changed_scenes(pd)


@route("GET", "/api/autopilot_recommend")
def _autopilot_recommend(r: Request):
    look = r.q("look", "live_action")
    step = r.q("step", "keyframe")
    shot_type = r.q("shot_type")
    hardware = r.q("hardware")
    slug = str(r.q("project") or "").strip()
    if str(hardware or "auto").lower() in ("computer", "auto", "local", ""):
        # this computer: the model the step will run (its picker shows it in green), not a fixed suggestion
        from . import step_numbers
        num = next((n for n, sid, *_ in step_numbers.STEPS if sid == step or f"step_{n:02d}" == step), 0)
        if num >= step_numbers.CHAPTERS:                       # 01-03 are not model steps (ingest, style, hardware)
            try:
                info = build_step_hardware_plan(slug)["steps"].get(str(num)) or {}
            except Exception as e:  # noqa: BLE001 - the badge falls back to the advisor
                log.debug("autopilot badge: no hardware plan: %s", e)
                info = {}
            if info.get("effective"):
                return {"model": info["effective"], "label": info.get("effective_label") or info["effective"],
                        "why": "your pick for this project" if info.get("override") else (info.get("reason") or "chosen for this computer"),
                        "execution_target": "local", "dialect": "american", "voice_mode": "dialogue", "from_plan": True}
    return model_advisor.autopilot_recommend(look, step, shot_type, hardware)


@route("GET", "/api/gemini_omni_status")
def _gemini_omni_status(r: Request):
    import json
    import run_gemini_omni

    slug = r.q("project")
    interactions: dict[str, Any] = {}
    if slug:
        try:
            idx_path = pdir(slug, "book") / "videos" / "gemini_omni_12_flash" / "interactions.json"
            if idx_path.is_file():
                interactions = json.loads(idx_path.read_text(encoding="utf-8")) or {}
        except Exception:
            interactions = {}
    return {
        "model": run_gemini_omni.DEFAULT_MODEL,
        "configured": bool(run_gemini_omni.get_gemini_api_key()),
        "sdk_installed": run_gemini_omni.sdk_available(),
        "interactions": interactions,
    }


@route("GET", "/api/v2_voice_cast")
def _v2_voice_cast(r: Request):
    import json

    slug = r.q("project")
    if not slug:
        return {"cast": {}, "dialect": "american", "mode": "dialogue"}
    try:
        vc_path = pdir(slug, "book") / "voice_cast.json"
        if vc_path.is_file():
            data = json.loads(vc_path.read_text(encoding="utf-8")) or {}
            return {
                "cast": data.get("cast") or {},
                "dialect": data.get("dialect") or "american",
                "mode": data.get("mode") or "dialogue",
            }
    except Exception as e:
        log.debug("v2_voice_cast read failed: %s", e)
    return {"cast": {}, "dialect": "american", "mode": "dialogue"}


@route("GET", "/api/v2_dialogue")
def _v2_dialogue(r: Request):
    import json
    import screenplay

    slug = r.q("project")
    if not slug:
        return {"lines": [], "scenes": [], "dialect": "american", "cast": {}}
    pd = pdir(slug, "book")
    from studio_app import dialogue_record
    recorded = dialogue_record.load(pd)
    vc: dict[str, Any] = {}
    profiles: dict[str, Any] = {}
    baselines_raw: dict[str, Any] = {}
    cleared_baselines = set()
    dialect = "american"
    vc_path = pd / "voice_cast.json"
    vdata: dict[str, Any] = {}
    if vc_path.is_file():
        try:
            vdata = json.loads(vc_path.read_text(encoding="utf-8")) or {}
            vc = vdata.get("cast") or {}
            profiles = vdata.get("profiles") or {}
            baselines_raw = vdata.get("baselines") or {}
            cleared_baselines = {str(c).lower() for c in (vdata.get("cleared_baselines") or [])}
            dialect = vdata.get("dialect") or "american"
        except Exception as e:
            log.debug("voice_cast.json read failed: %s", e)

    from .routes_post import VOICE_LIBRARY_DIR, _norm_voice_char, _voice_library_load, find_kokoro_python
    global_lib = _voice_library_load()
    global_lib_lc = {str(k).lower(): v for k, v in global_lib.items() if isinstance(v, dict)}
    global_lib_norm = {_norm_voice_char(str(k)): v for k, v in global_lib.items() if isinstance(v, dict)}

    vc_lc = {str(k).lower(): v for k, v in vc.items()}
    vc_norm = {_norm_voice_char(str(k)): v for k, v in vc.items()}
    prof_lc = {str(k).lower(): v for k, v in profiles.items() if isinstance(v, dict)}
    prof_norm = {_norm_voice_char(str(k)): v for k, v in profiles.items() if isinstance(v, dict)}

    # Build canonical-character-key alias maps (e.g. ARTHUR <-> ARTHUR PENN) + continuity voice gender fallback
    import character_identity as _ci_dlg
    cb_voice_gender: dict[str, str] = {}
    cb_desc: dict[str, str] = {}                 # a character's book words, for casting its voice by age and sex (#18)
    qwen_taken: dict[str, str] = {}
    all_cast_names: list[str] = list(vc.keys()) + list(profiles.keys()) + list(baselines_raw.keys())
    for cb_cand in (pd / f"{slug}.json", pd / "continuity.json"):
        if cb_cand.is_file():
            try:
                cb_doc = json.loads(cb_cand.read_text(encoding="utf-8")) or {}
                for c_ent in cb_doc.get("characters") or []:
                    if isinstance(c_ent, dict) and c_ent.get("name"):
                        cn = str(c_ent["name"]).strip()
                        all_cast_names.append(cn)
                        if c_ent.get("voice"):
                            cb_voice_gender[cn.lower()] = str(c_ent["voice"]).strip().lower()
                        rec = c_ent.get("record") if isinstance(c_ent.get("record"), dict) else {}
                        cb_desc[cn.lower()] = " ".join(str(x or "") for x in (c_ent.get("voice"), rec.get("who"),
                                                                              rec.get("age"), c_ent.get("token")))
                break
            except (OSError, ValueError):
                pass
    _dlg_overrides = _ci_dlg.load_identity_overrides(pd)
    # Include screenplay speakers in known_names so ARTHUR <-> ARTHUR PENN resolves canonically
    sp_dir_pre = pd / "screenplay"
    if sp_dir_pre.is_dir():
        for sp_f in sorted(sp_dir_pre.glob("scene-*.json")):
            try:
                sc_p = json.loads(sp_f.read_text(encoding="utf-8")) or {}
                for el_p in sc_p.get("elements") or []:
                    if isinstance(el_p, dict) and el_p.get("type") == "dialogue" and el_p.get("character"):
                        all_cast_names.append(str(el_p["character"]).strip())
            except (OSError, ValueError):
                continue
    vc_canon: dict[str, Any] = {}
    for k, v in vc.items():
        ck = _ci_dlg.canonical_character_key(str(k), known_names=all_cast_names, overrides=_dlg_overrides)
        vc_canon.setdefault(ck, v)
    prof_canon: dict[str, Any] = {}
    for k, v in profiles.items():
        if isinstance(v, dict):
            ck = _ci_dlg.canonical_character_key(str(k), known_names=all_cast_names, overrides=_dlg_overrides)
            prof_canon.setdefault(ck, v)
    gender_canon: dict[str, str] = {}
    for k, g in cb_voice_gender.items():
        ck = _ci_dlg.canonical_character_key(k, known_names=all_cast_names, overrides=_dlg_overrides)
        gender_canon.setdefault(ck, g)
    baselines = {}
    for ch_name, binfo in baselines_raw.items():
        if not isinstance(binfo, dict) or not binfo.get("file"):
            continue
        bf = pd / str(binfo["file"])
        if bf.is_file() and bf.stat().st_size > 100:
            b_prof = binfo.get("profile") if isinstance(binfo.get("profile"), dict) else (prof_lc.get(ch_name.lower()) or prof_norm.get(_norm_voice_char(ch_name)) or {})
            baselines[ch_name] = {
                "file": str(binfo["file"]),
                "source": str(binfo.get("source") or "custom"),
                "text": str(binfo.get("text") or ""),
                "saved_to_library": bool(binfo.get("saved_to_library", ch_name.lower() in global_lib_lc)),
                "source_project": str(binfo.get("source_project") or slug),
                "profile": b_prof,
                "audio_url": f"/file/{slug}/{binfo['file']}",
            }

    saved: dict[str, Any] = {}
    saved_engine = ""
    dl_path = pd / "dialogue_lines.json"
    if dl_path.is_file():
        try:
            ddata = json.loads(dl_path.read_text(encoding="utf-8")) or {}
            saved = ddata.get("lines") or {}
            saved_engine = str(ddata.get("engine") or "").strip()
        except Exception as e:
            log.debug("dialogue_lines.json read failed: %s", e)

    import shutil
    import subprocess

    gemini_ready = False
    try:
        import run_gemini_omni
        gemini_ready = bool(run_gemini_omni.get_gemini_api_key())
    except Exception as e:
        log.debug("gemini_omni probe failed: %s", e)
    kokoro_py = find_kokoro_python()
    kokoro_ready = bool(kokoro_py)
    say_bin = shutil.which("say")
    macos_ready = bool(say_bin)
    macos_voices: list[dict[str, str]] = []
    if say_bin:
        try:
            out = subprocess.check_output([say_bin, "-v", "?"], text=True, timeout=5, stdin=subprocess.DEVNULL)
            for ln in out.splitlines():
                parts = ln.split()
                if len(parts) >= 2 and parts[1].startswith("en_"):
                    vname = parts[0]
                    locale = parts[1]
                    if vname not in [x["id"] for x in macos_voices]:
                        macos_voices.append({"id": vname, "label": f"{vname} ({locale})"})
        except Exception as e:
            log.debug("say -v probe failed: %s", e)
    if not saved_engine:
        saved_engine = "kokoro" if kokoro_ready else ("gemini-tts" if gemini_ready else "macos-say")

    lines = []
    scenes_seen = []
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for sp_file in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sp_file.read_text(encoding="utf-8")) or {}
            except Exception as e:
                log.debug("skipping unreadable scene %s: %s", sp_file.name, e)
                continue
            sc_id = str(sc.get("scene") or sp_file.stem.replace("scene-", ""))
            heading = str(sc.get("heading") or "")
            idx = 0
            for el in sc.get("elements") or []:
                if not isinstance(el, dict) or el.get("type") != "dialogue":
                    continue
                char = str(el.get("character") or "SPEAKER").strip()
                raw_text = str(el.get("text") or "").strip()
                if screenplay.is_stage_direction_only(raw_text, char):
                    continue
                idx += 1
                lid = f"{sc_id}-{idx:02d}"
                text = screenplay.strip_stage_directions(raw_text) or raw_text
                note = str(el.get("note") or "").strip()
                raw_ov = saved.get(lid)
                ov: dict[str, Any] = raw_ov if isinstance(raw_ov, dict) else {}
                ch_norm = _norm_voice_char(char)
                ch_canon = _ci_dlg.canonical_character_key(char, known_names=all_cast_names, overrides=_dlg_overrides)
                g_entry = global_lib_lc.get(char.lower()) or global_lib_norm.get(ch_norm) or {}
                b_entry = next(
                    (
                        bv for bk, bv in baselines.items()
                        if bk.lower() == char.lower()
                        or _norm_voice_char(bk) == ch_norm
                        or _ci_dlg.canonical_character_key(bk, known_names=all_cast_names, overrides=_dlg_overrides) == ch_canon
                    ),
                    {},
                )
                b_prof = b_entry.get("profile") if isinstance(b_entry, dict) and isinstance(b_entry.get("profile"), dict) else {}
                cp = prof_lc.get(char.lower()) or prof_norm.get(ch_norm) or prof_canon.get(ch_canon) or b_prof or g_entry or {}
                # Auto-inherit baseline WAV from global cross-film library for new films if not cleared/set yet
                if (
                    char.lower() not in {k.lower() for k in baselines}
                    and ch_norm not in {_norm_voice_char(k) for k in baselines}
                    and char.lower() not in cleared_baselines
                    and g_entry.get("wav_file")
                ):
                    lib_wav = VOICE_LIBRARY_DIR / str(g_entry["wav_file"])
                    if lib_wav.is_file() and lib_wav.stat().st_size > 100:
                        safe_ch = "".join(c if c.isalnum() else "_" for c in char.lower()).strip("_") or "speaker"
                        ref_dir = pd / "audio" / "voice_refs"
                        ref_dir.mkdir(parents=True, exist_ok=True)
                        rel_f = f"audio/voice_refs/{safe_ch}.wav"
                        dest_f = pd / rel_f
                        if not dest_f.is_file():
                            shutil.copyfile(lib_wav, dest_f)
                        baselines[char] = {
                            "file": rel_f,
                            "source": str(g_entry.get("source") or "library"),
                            "text": str(g_entry.get("text") or ""),
                            "saved_to_library": True,
                            "source_project": str(g_entry.get("source_project") or "library"),
                            "inherited_from_library": True,
                            "profile": cp,
                            "audio_url": f"/file/{slug}/{rel_f}",
                        }
                ch_gender = cb_voice_gender.get(char.lower()) or gender_canon.get(ch_canon) or ""
                ch_desc = cb_desc.get(char.lower()) or next((v for k, v in cb_desc.items() if _norm_voice_char(k) == ch_norm), "") \
                    or ch_gender
                if ch_gender == "child" or pipeline_engines.who_speaks(ch_desc)[1] == "child":
                    fallback_voice = "af_sky" if pipeline_engines.who_speaks(ch_desc)[0] == "woman" else "am_puck"
                elif ch_gender == "female" or pipeline_engines.who_speaks(ch_desc)[0] == "woman":
                    fallback_voice = "bf_emma" if dialect == "british" else "af_bella"
                else:
                    fallback_voice = "bm_fable" if dialect == "british" else "am_puck"
                voice = ov.get("voice") or vc_lc.get(char.lower()) or vc_norm.get(ch_norm) or vc_canon.get(ch_canon) or cp.get("kokoro_voice") or fallback_voice
                wav_rel = f"audio/dialogue/{lid}.wav"
                wav_path = pd / wav_rel
                has_audio = (wav_path.is_file() and wav_path.stat().st_size > 100
                             and dialogue_record.is_current(recorded.get(lid), ov.get("text", text)))   # changed: record again (#9)
                if sc_id not in scenes_seen:
                    scenes_seen.append(sc_id)
                eff_speed = ov.get("speed") if ov.get("speed") is not None else cp.get("speed", 1.0)
                lines.append({
                    "id": lid,
                    "scene": sc_id,
                    "heading": heading,
                    "character": char,
                    "text": ov.get("text", text),
                    "note": ov.get("note", note),
                    "voice": voice,
                    "gemini_voice": ov.get("gemini_voice") or cp.get("gemini_voice") or "",
                    "kokoro_voice": ov.get("kokoro_voice") or cp.get("kokoro_voice") or voice,
                    "kokoro_blend": ov.get("kokoro_blend") or cp.get("kokoro_blend") or "",
                    "macos_voice": ov.get("macos_voice") or cp.get("macos_voice") or "",
                    "qwen_voice": ov.get("qwen_voice") or cp.get("qwen_voice") or pipeline_engines.qwen_voice_cast(
                        ch_desc, str(ov.get("kokoro_voice") or cp.get("kokoro_voice") or voice), qwen_taken, ch_canon or char),
                    "persona": ov.get("persona") or cp.get("persona") or "",
                    "emotion": ov.get("emotion", "natural"),
                    "speed": float(eff_speed if eff_speed is not None else 1.0),
                    "has_audio": has_audio,
                    "audio_url": f"/file/{slug}/{wav_rel}" if has_audio else "",
                })
    return {
        "lines": lines,
        "scenes": scenes_seen,
        "dialect": dialect,
        "cast": vc,
        "profiles": profiles,
        "baselines": baselines,
        "engine": saved_engine,
        "macos_voices": macos_voices,
        "engines": {
            "gemini_tts": gemini_ready,
            "kokoro": kokoro_ready,
            "macos_say": macos_ready,
            "indextts2": _indextts2_ready(),
            **{e["id"]: e["ready"] for e in engines.listing("voice")},
        },
        "qwen_voices": [[k, v] for k, v in engines.QWEN_VOICES.items()],
    }


def _indextts2_ready() -> bool:
    """True when a local IndexTTS 2 checkout with checkpoints is found (nothing is installed here)."""
    try:
        import external_tools

        return external_tools.find_indextts2() is not None
    except Exception as e:
        log.debug("IndexTTS 2 probe failed: %s", e)
        return False


@route("GET", "/api/v2_sound_design")
def _v2_sound_design(r: Request):
    """Return Step 17 Foley & Score design state, scene cues from screenplay, and rendered track URLs."""
    import json

    slug = r.q("project")
    if not slug:
        return {"foley": {}, "score": {}, "scenes": []}
    pd = pdir(slug, "book")
    sd_path = pd / "sound_design_v2.json"
    saved: dict[str, Any] = {}
    if sd_path.is_file():
        try:
            saved = json.loads(sd_path.read_text(encoding="utf-8")) or {}
        except Exception:
            saved = {}

    from .routes_post import _auto_scene_sfx_profile, build_story_sfx_presets

    scenes = []
    raw_saved_scenes = saved.get("scenes")
    saved_scenes: dict[str, Any] = raw_saved_scenes if isinstance(raw_saved_scenes, dict) else {}
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for sp_file in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sp_file.read_text(encoding="utf-8")) or {}
            except Exception as e:
                log.debug("skipping unreadable scene %s: %s", sp_file.name, e)
                continue
            sc_id = str(sc.get("scene") or sp_file.stem.replace("scene-", ""))
            heading = str(sc.get("heading") or "")
            actions = [str(el.get("text") or "").strip() for el in (sc.get("elements") or []) if isinstance(el, dict) and el.get("type") == "action"]
            hint = " ".join(a for a in actions if a)
            auto_preset, auto_cue, auto_mood = _auto_scene_sfx_profile(heading, hint)

            raw_ov = saved_scenes.get(sc_id)
            ov: dict[str, Any] = raw_ov if isinstance(raw_ov, dict) else {}
            sc_wav = pd / "audio" / "foley" / f"scene_{sc_id}.wav"
            has_sc_wav = sc_wav.is_file() and sc_wav.stat().st_size > 100
            scenes.append({
                "scene": sc_id,
                "heading": heading,
                "hint": hint,
                "sfx_cue": ov["sfx_cue"] if "sfx_cue" in ov else "",
                "sfx_preset": ov.get("sfx_preset") or "silent",
                "score_mood": ov.get("score_mood") or auto_mood,
                "has_sfx": has_sc_wav,
                "sfx_url": f"/file/{slug}/audio/foley/scene_{sc_id}.wav" if has_sc_wav else "",
            })

    story_presets = build_story_sfx_presets(pd, slug)

    foley_wav = pd / "audio" / "foley" / "foley_master.wav"
    score_wav = pd / "audio" / "score" / "score_master.wav"
    foley_cfg = dict(saved.get("foley") or {})
    score_cfg = dict(saved.get("score") or {})

    return {
        "sfx_mode": str(saved.get("sfx_mode") or "hybrid"),
        "presets": story_presets,
        "foley": {
            "prompt": foley_cfg.get("prompt") if "prompt" in foley_cfg else "",
            "preset": foley_cfg.get("preset") or "silent",
            "duration": int(foley_cfg.get("duration") or 12),
            "engine": foley_cfg.get("engine") or "local_synth",
            "has_audio": foley_wav.is_file() and foley_wav.stat().st_size > 100,
            "audio_url": f"/file/{slug}/audio/foley/foley_master.wav" if (foley_wav.is_file() and foley_wav.stat().st_size > 100) else "",
        },
        "score": {
            "prompt": score_cfg.get("prompt") or "Sweeping cinematic orchestral strings, warm French horns, and sparkling celesta arpeggios in major key.",
            "mood": score_cfg.get("mood") or (scenes[0]["score_mood"] if scenes else "wonder"),
            "duration": int(score_cfg.get("duration") or 12),
            "engine": score_cfg.get("engine") or "local_synth",
            "has_audio": score_wav.is_file() and score_wav.stat().st_size > 100,
            "audio_url": f"/file/{slug}/audio/score/score_master.wav" if (score_wav.is_file() and score_wav.stat().st_size > 100) else "",
        },
        "scenes": scenes,
    }


@route("GET", "/api/v2_workflow_sync")
def _v2_workflow_sync(r: Request):
    """Return the persisted workflow sync queue for a project."""
    from studio_app import workflow_sync

    slug = r.q("project")
    if not slug:
        return {"queue": {"active": False, "items": []}}
    pd = pdir(slug, "book")
    return {"queue": workflow_sync.load_queue(pd)}


_GLOBAL_STEP_MODELS_FILE = ROOT / ".studio_step_overrides.json"     # retired: read once, by give_projects_their_step_models


def _read_global_step_models() -> dict[str, str]:
    import json as _json

    if _GLOBAL_STEP_MODELS_FILE.is_file():
        try:
            raw = _json.loads(_GLOBAL_STEP_MODELS_FILE.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                return {str(k): str(v).strip() for k, v in raw.items() if str(k).strip() and str(v or "").strip()}
        except (OSError, ValueError):
            pass
    return {}


def _read_step_models(pd: Path) -> dict[str, str]:
    """The project's own picks (<project>/steps/03_hardware/step_models.json). There are no Studio-wide picks: a pick
    stays in the project it was made in (2026-12-20); "auto" there means Studio chooses."""
    import json as _json

    merged: dict[str, str] = {}
    p = pd / "step_models.json"
    if p.is_file():
        try:
            raw = _json.loads(p.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                for k, v in raw.items():
                    sk = str(k).strip()
                    sv = str(v or "").strip()
                    if sk and sv:
                        merged[sk] = sv
        except (OSError, ValueError):
            pass
    return {k: v for k, v in merged.items() if v != "auto"}


def give_projects_their_step_models(projects_root: Path | None = None, shared: dict[str, str] | None = None) -> list[str]:
    """Once (2026-12-20): each project gets the Studio-wide picks it was using as its own. Until then every pick made in
    a project was also written to the shared .studio_step_overrides.json and so applied to every other project; from
    now on a project's picks stay in its folder. A marker in the projects folder keeps this from running again."""
    import json as _json
    import os as _os

    import layout
    import step_layout

    if projects_root is None and _os.environ.get(step_layout.NO_MOVE_ENV):
        return []
    root = Path(projects_root) if projects_root else layout.PROJECTS
    marker = root / "step_models_per_project.json"
    if marker.is_file() or not root.is_dir():
        return []
    if shared is None:                    # the real shared file only on a real start
        shared = _read_global_step_models() if projects_root is None else {}
    done = []
    for pd in step_layout.all_projects(root):
        f = step_layout.project_path(pd) / "step_models.json"
        try:
            own = _json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
            own = own if isinstance(own, dict) else {}
            add = {k: v for k, v in shared.items() if k not in own}
            if add:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(_json.dumps({**own, **add}, indent=2), encoding="utf-8")
                done.append(pd.name)
        except (OSError, ValueError) as e:
            log.warning("step models: could not give %s its own picks: %s", pd.name, e)
    marker.write_text(_json.dumps({"done": True, "note": "each project keeps its own step model picks (2026-12-20)",
                                   "copied_from_shared": shared}, indent=1), encoding="utf-8")
    return done


# Video packs drawn by a named engine of local_runners.pika_flex: Step 19 offers the engines (Pika H3 Flex, Flex Turbo),
# not the pack. A "pack:video-pika-h3" pick named no engine Step 19 knows, so its clips were never made with Pika.
_APP_ENGINE_PACKS = {"video-pika-h3": ("pika_h3_flex", "pika_h3_flex_turbo"), "video-ltx25-uncensored": ("ltx25_uncensored",)}


def _app_video_engines(comfy_ok: bool) -> list[dict[str, Any]]:
    """Step 19's ComfyUI app engines that are downloaded: Pika H3 Flex and Flex Turbo, and LTX-2.5 uncensored only when
    adult models are switched on. Ready when ComfyUI answers too."""
    out: list[dict[str, Any]] = []
    try:
        from local_runners import pika_flex
        for engines in _APP_ENGINE_PACKS.values():
            for e in engines:
                if e in pika_flex.ADULT_ENGINES and not pika_flex._adult_enabled():
                    continue
                if pika_flex.missing_files(e):
                    continue
                lo, hi = pika_flex.seconds_range(e)
                out.append({"id": e, "label": f"{pika_flex.name(e)} ({lo}-{hi} s, with sound)", "ready": comfy_ok})
    except Exception as e:                     # noqa: BLE001  no app manifests (a test or a tool): nothing to offer
        log.debug("app video engines not listed: %s", e)
    return out


# a bundled pack's name in a step's model list (the catalogue has ids, not titles): the model the step draws with
_PACK_PICK_NAMES = {"image": "Z-Image-Turbo", "image-flux3": "FLUX 3 Image Klein", "image-krea2": "Krea 2", "image-moss": "MOSS-Image"}


def _pack_page_name(pid: str) -> str:
    """The Models & Hardware page's name of a pack, else its id."""
    try:
        from studio_app import model_inventory
        return str(model_inventory.PACK_NAMES.get(pid) or pid)
    except ImportError:
        return pid


def model_pack_choices() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The model packs (packs/*.json) as picks: (image packs, video packs), each {"id": "pack:<id>", "label", "ready",
    "missing_gb", "summary"}; ready when every file of the pack is in models/."""
    extra_image_packs: list[dict[str, Any]] = []
    extra_video_packs: list[dict[str, Any]] = []
    try:
        from local_runners import model_packs
        from studio_app import apps_routes

        catalog = model_packs.load_pack_catalog(apps_routes._packs_root())
        models_root_dir = apps_routes._models_root()
        for pid, pdata in sorted(catalog.items()):
            models = list(pdata.get("models") or [])
            missing_gb = 0.0
            for m in models:
                fname = str(m.get("name") or Path(str(m.get("file") or "")).name)
                dest = models_root_dir / str(m.get("dir") or "") / fname
                if fname and not dest.is_file():
                    missing_gb += float(m.get("gb") or 0.0)
            entry = {
                "id": f"pack:{pid}",
                "pack_id": pid,
                "label": str(pdata.get("title") or _PACK_PICK_NAMES.get(pid) or _pack_page_name(pid)),
                "ready": missing_gb == 0.0,
                "missing_gb": round(missing_gb, 2),
                "summary": f"Model pack ({pid}) · {round(float(pdata.get('download_gb') or missing_gb), 1)} GB",
            }
            if pid.startswith("video"):
                extra_video_packs.append(entry)
            elif pid.startswith("image") and pid != "image-qwen-edit":
                extra_image_packs.append(entry)
    except Exception as e:
        log.debug("extra packs scan failed: %s", e)
    return extra_image_packs, extra_video_packs


def build_step_hardware_plan(slug: str = "") -> dict[str, Any]:
    """Compute hardware-aware automatic engine selection + sticky user overrides for every Studio step (1..23)."""
    import shutil
    from local_runners.comfyui_runner import ComfyUIRunner
    from local_runners.sd_cli_runner import SdCliRunner
    from local_runners.wan2gp_runner import Wan2GPRunner
    from local_runners.wan_diffusers_runner import WanDiffusersRunner
    from studio_app import local_vision_qa, routes_post
    from .gpus import gpu_profile as _gpu_profile

    prof = _gpu_profile()
    backend = str(prof.get("backend") or "cpu").lower()
    vram = float(prof.get("vram_gb") or 0.0)
    gpu_name = str(prof.get("name") or backend.upper())
    tier = str(prof.get("tier") or "cpu")

    overrides = _read_step_models(pdir(slug, "book")) if slug else {}

    comfy_ok = False
    wgp_ok = False
    wd_ok = False
    sd_ok = False
    ollama_ok = False
    kokoro_ok = False
    try:
        comfy_ok = ComfyUIRunner().is_installed()
    except Exception:
        pass
    try:
        wgp_ok = Wan2GPRunner().is_installed()
    except Exception:
        pass
    try:
        wd_ok = WanDiffusersRunner().is_installed()
    except Exception:
        pass
    try:
        sd_ok = SdCliRunner().is_installed()
    except Exception:
        pass
    try:
        ol = local_vision_qa.detect_ollama_vision_models(timeout=0.8)
        ollama_ok = bool(ol.get("running") or ol.get("models"))
    except Exception:
        pass
    try:
        kokoro_ok = bool(routes_post.find_kokoro_python())
    except Exception:
        pass
    ls_eng = routes_post._detect_local_lipsync_engines()

    # 1. Writing / LLM steps (1-8, 13-14)
    if ollama_ok and (vram >= 12.0 or backend == "mps"):
        llm_auto = ("local", f"Local GPU ({gpu_name}, {vram:.0f} GB) + Ollama → Local LLM")
    else:
        llm_auto = ("local" if ollama_ok else "claude", f"Hardware ({gpu_name}) → {'Local Ollama' if ollama_ok else 'Cloud LLM (Claude)'}")
    # the writer models themselves: each installed local model, each Claude model, then the other cloud writers
    # ("<engine>|<model>": the page sets its engine and model lists from it)
    try:
        from .config import CLAUDE_MODELS
        from .llm import local_llm_status
        local_models = list(local_llm_status().get("models") or [])
    except Exception:  # noqa: BLE001 - no model server: the cloud writers only
        CLAUDE_MODELS, local_models = [], []
    llm_opts = [
        *({"id": f"local|{m}", "label": f"{m.split('/', 1)[-1]} (this computer)", "ready": True} for m in local_models),
        *({"id": f"claude|{m}", "label": f"Claude {m} (cloud)", "ready": True} for m in CLAUDE_MODELS),
        {"id": "codex", "label": "Codex (cloud)", "ready": True},
        {"id": "gemini", "label": "Gemini (cloud)", "ready": True},
    ]
    if llm_auto[0] == "local" and local_models:              # Auto names the model it uses
        first = next((m for m in local_models if m.startswith("koboldcpp/")), local_models[0])
        llm_auto = (f"local|{first}", llm_auto[1])
    elif llm_auto[0] == "claude" and CLAUDE_MODELS:
        llm_auto = (f"claude|{CLAUDE_MODELS[0]}", llm_auto[1])

    # 2. Image / Visual steps (9-12, 18)
    if backend in ("cuda", "rocm") and vram >= 16.0:
        if comfy_ok:
            img_auto = ("comfyui", f"High-VRAM GPU ({gpu_name}, {vram:.0f} GB) → ComfyUI")
        elif sd_ok:
            img_auto = ("sd_cli", f"GPU ({gpu_name}, {vram:.0f} GB; ComfyUI offline) → Local sd-cli (FLUX.2)")
        else:
            img_auto = ("local", f"GPU ({gpu_name}, {vram:.0f} GB) → Local GPU")
    elif backend in ("cuda", "rocm", "mps") and sd_ok:
        img_auto = ("sd_cli", f"Hardware ({gpu_name}, {vram:.0f} GB {backend}) → Local sd-cli (FLUX.2)")
    elif comfy_ok:
        img_auto = ("comfyui", f"Hardware ({gpu_name}) → ComfyUI")
    else:
        img_auto = ("gemini", f"No local image GPU ({gpu_name}) → Cloud Gemini")
    img_opts = [
        {"id": "comfyui", "label": "ComfyUI (Local GPU)", "ready": comfy_ok},
        {"id": "sd_cli", "label": "sd-cli FLUX.2-klein (Local)", "ready": sd_ok},
        {"id": "local", "label": "Local GPU (Auto)", "ready": comfy_ok or sd_ok},
        {"id": "gemini", "label": "Google Gemini (Cloud)", "ready": True},
    ]
    # Step 18 names the models themselves: the ones that can follow the character and set pictures
    kf_models = [
        {"id": m["id"], "label": re.sub(r"\s*\((?:GGUF|Installed|12B GGUF)\)", "", str(m["label"])), "ready": bool(sd_ok and m["ready"]),
         "missing_gb": m["missing_gb"], "note": m["summary"]}
        for m in sorted(SdCliRunner().describe_consistency_models(), key=lambda m: not m["ready"])
    ]
    kf_opts = [*kf_models, *({**o, "label": "FLUX.2 Klein through ComfyUI"} if o["id"] == "comfyui" else o
                             for o in img_opts if o["id"] in ("comfyui", "gemini"))]
    image_packs, video_packs = model_pack_choices()
    # Steps 10-13 name the installed models too: the sd-cli models, the model packs, then ComfyUI and Gemini
    step_img_opts = [*(o for o in kf_models if o["ready"]), *(o for o in image_packs if o["ready"] and _step_draws_with(o["id"])),
                     *(o for o in img_opts if o["id"] in ("comfyui", "gemini") and o["ready"])]
    # the order the render itself goes by when nothing is picked
    kf_first = next(iter(SdCliRunner().ready_models(require_ref_support=True)), "") if sd_ok else ""
    kf_auto = (kf_first, f"{gpu_name}: the installed model that follows your character and set pictures") if kf_first else img_auto

    # 3. Voice / Dialogue steps (15-16)
    idx_ok = _indextts2_ready()
    tts_auto = ("kokoro", f"Local-First ({gpu_name}) → Kokoro-82M Neural") if kokoro_ok else ("gemini-tts", "Kokoro not installed → Gemini Neural TTS")
    tts_opts = [
        {"id": "kokoro", "label": "Kokoro-82M (Local Neural)", "ready": kokoro_ok},
        {"id": "indextts2", "label": "IndexTTS 2 (Local Clone)", "ready": idx_ok},
        *engines.listing("voice"),
        {"id": "gemini-tts", "label": "Gemini Neural TTS (Cloud)", "ready": True},
        {"id": "macos-say", "label": "Scratch Preview (macOS say)", "ready": bool(shutil.which("say"))},
    ]

    # 4. Score & SFX step (17)
    sfx_auto = ("local_synth", f"48 kHz Stereo Local Synth ({gpu_name})")
    sfx_opts = [
        {"id": "local_synth", "label": "48 kHz Stereo Local Synth", "ready": True},
        *engines.listing("sfx"), *engines.listing("music"),
    ]

    # 5. Video step (19) — hardware-aware Wan2GP vs ComfyUI selector
    vid_eng, vid_reason = routes_post._select_keyframe_to_video_engine(
        prof, wan2gp_ready=wgp_ok, comfyui_ready=comfy_ok, wan_diffusers_ready=wd_ok
    )
    vid_opts = [
        {"id": "comfyui", "label": "ComfyUI Video Workflow", "ready": comfy_ok},
        {"id": "wan2gp", "label": "Wan2GP (Lightning 4-step)", "ready": wgp_ok},
        {"id": "wan2gp_standard", "label": "Wan2GP Standard (30-step)", "ready": wgp_ok},
        {"id": "wan_diffusers", "label": "Wan 2.2 Diffusers", "ready": wd_ok},
        {"id": "local_animatic", "label": "Local FFmpeg Animatic", "ready": True},
        *_app_video_engines(comfy_ok),
        *(o for o in video_packs if o["ready"] and str(o.get("pack_id") or o["id"][5:]) not in _APP_ENGINE_PACKS),
    ]

    # 6. Polish & Lip-Sync step (20)
    if ls_eng.get("latentsync") and vram >= 12.0:
        lip_auto = ("latentsync", f"GPU ({gpu_name}, {vram:.0f} GB) → LatentSync 1.6 Local")
    elif ls_eng.get("liveportrait"):
        lip_auto = ("liveportrait", f"Local GPU ({gpu_name}) → LivePortrait driven by Wav2Lip")
    elif ls_eng.get("wav2lip"):
        lip_auto = ("wav2lip", f"Local ({gpu_name}) → Wav2Lip")
    else:
        lip_auto = ("off", f"No local lip-sync checkpoint ({gpu_name}) → Off")
    lip_opts = [
        {"id": "latentsync", "label": "LatentSync 1.6 (Local GPU)", "ready": bool(ls_eng.get("latentsync"))},
        {"id": "liveportrait", "label": "LivePortrait + Wav2Lip (Local, sharp lips)", "ready": bool(ls_eng.get("liveportrait"))},
        {"id": "wav2lip", "label": "Wav2Lip (Local Fast)", "ready": bool(ls_eng.get("wav2lip"))},
        {"id": "musetalk", "label": "MuseTalk 1.5 (Local GPU)", "ready": bool(ls_eng.get("musetalk"))},
        {"id": "gemini_native", "label": "Gemini Omni Native", "ready": True},
        {"id": "off", "label": "Off (Raw Motion)", "ready": True},
    ]

    # 7. Timeline / Audio Mix / Export steps (21-23)
    enc_auto = ("nvenc", f"NVIDIA CUDA ({gpu_name}) → Hardware NVENC Encode") if backend == "cuda" else ("cpu_ffmpeg", f"FFmpeg Software Encode ({gpu_name})")
    enc_opts = [
        {"id": "nvenc", "label": "NVIDIA NVENC (GPU Encode)", "ready": backend == "cuda"},
        {"id": "cpu_ffmpeg", "label": "FFmpeg libx264 (CPU)", "ready": True},
    ]

    def _entry(step_num: int, category: str, auto_pair: tuple[str, str], opts: list[dict[str, Any]]) -> dict[str, Any]:
        auto_id, reason = auto_pair
        ov = overrides.get(str(step_num), "")
        if ov == "auto":
            ov = ""
        eff = ov or auto_id
        auto_lbl = next((o["label"] for o in opts if o["id"] == auto_id), auto_id)
        eff_lbl = next((o["label"] for o in opts if o["id"] == eff), eff)
        return {
            "step": step_num,
            "category": category,
            "auto_engine": auto_id,
            "auto_label": auto_lbl,
            "reason": reason,
            "override": ov,
            "effective": eff,
            "effective_label": eff_lbl,
            "options": opts if not ov or any(o["id"] == ov for o in opts) else [*opts, {"id": ov, "label": _OLD_PICKS.get(ov, ov), "ready": True}],
        }

    _OLD_PICKS = {"local": "Local (the model in Settings)", "claude": "Claude (the model in Settings)",
                  "sd_cli": "sd-cli (its first model)"}
    steps_plan: dict[str, Any] = {}
    for s in range(1, 24):
        if s in (1, 2, 3, 4, 5, 6, 7, 8, 9, 14):
            steps_plan[str(s)] = _entry(s, "llm", llm_auto, llm_opts)
        elif s == 18:
            steps_plan[str(s)] = _entry(s, "image", kf_auto, kf_opts)
        elif s in (10, 11, 12, 13):
            steps_plan[str(s)] = _entry(s, "image", img_auto, step_img_opts or img_opts)
        elif s in (15, 16):
            steps_plan[str(s)] = _entry(s, "voice", tts_auto, tts_opts)
        elif s == 17:
            steps_plan[str(s)] = _entry(s, "audio", sfx_auto, sfx_opts)
        elif s == 19:
            steps_plan[str(s)] = _entry(s, "video", (vid_eng, vid_reason), vid_opts)
        elif s == 20:
            steps_plan[str(s)] = _entry(s, "lipsync", lip_auto, lip_opts)
        else:
            steps_plan[str(s)] = _entry(s, "encode", enc_auto, enc_opts)

    return {
        "hardware": {
            "name": gpu_name,
            "backend": backend,
            "vram_gb": vram,
            "ram_gb": float(prof.get("ram_gb") or 0.0),
            "tier": tier,
        },
        "steps": steps_plan,
    }


@route("GET", "/api/v2_step_hardware")
def _v2_step_hardware(r: Request):
    """Return hardware-aware automatic engine recommendations and sticky overrides for all 23 steps."""
    slug = str(r.q("project") or "").strip()
    return build_step_hardware_plan(slug)


# a downloaded model's id (model_inventory) -> the id a step's picker knows it by, when they differ
_PICK_ALIASES = {"still": "local_animatic", "flux2_klein_4b": "flux2-klein-4b"}
_MODEL_STEP_KINDS = ("image", "video", "voice", "audio", "lipsync")      # the steps a downloaded model can be picked for


def _step_draws_with(pick: str) -> bool:
    """A pick the step's render honours. A model pack draws only when its pack names the app it draws with ("step_app":
    an added model's, Krea 2's krea-2, MOSS-Image's moss-image) or Studio draws it by name (FLUX 3 Image Klein,
    Z-Image-Turbo, the video engines); any other pack is not offered (a pick of it would be ignored). Krea 2 and MOSS are
    text only: Steps 10-13 offer them, and a picture drawn from other pictures stays on the usual engines; Step 18 lists
    only the models that follow the character and set pictures, so not them."""
    if not pick.startswith("pack:"):
        return True
    from . import model_add, routes_post
    return pick.lower() in routes_post.FLUX3_MODEL_NAMES | routes_post.ZIMAGE_MODEL_NAMES or bool(model_add.step_app_for(pick))


def downloaded_step_choices(slug: str = "") -> dict[str, Any]:
    """For every downloaded model (model_inventory, the Models & Hardware page's Downloaded models), the film steps it can
    be picked for in this project: the steps whose picker (build_step_hardware_plan, Step 03) offers it, ready. A pick is
    the project's own (POST /api/v2_step_models), as in Step 03. {"project", "models": {inventory id: [{step, pick,
    title, picked}]}}."""
    from . import model_inventory, step_numbers
    plan = build_step_hardware_plan(slug)["steps"]
    titles = {n: f"Step {n:02d} {pill.split(' ', 1)[1] if ' ' in pill else pill}" for n, _sid, pill, *_ in step_numbers.STEPS}
    out: dict[str, list[dict[str, Any]]] = {}
    for col in model_inventory.inventory().get("columns") or []:
        for m in col.get("models") or []:
            mid = str(m.get("id") or "")
            if not mid or mid in out or m.get("state", "ready") != "ready":
                continue
            names = {mid, mid.split(":", 1)[-1], _PICK_ALIASES.get(mid, ""), _PICK_ALIASES.get(mid.split(":", 1)[-1], "")} - {""}
            choices = []
            for key, st in sorted(plan.items(), key=lambda kv: int(kv[0])):
                if st.get("category") not in _MODEL_STEP_KINDS:
                    continue
                opt = next((o for o in st.get("options") or [] if o.get("id") in names and o.get("ready")
                            and _step_draws_with(o["id"])), None)
                if opt:
                    n = int(key)
                    choices.append({"step": n, "pick": opt["id"], "title": titles.get(n, f"Step {n:02d}"),
                                    "picked": bool(slug) and st.get("override") == opt["id"]})
            out[mid] = choices
    return {"project": slug, "models": out}


@route("GET", "/api/models/step_choices")
def _model_step_choices(r: Request):
    return downloaded_step_choices(str(r.q("project") or "").strip())


@route("GET", "/api/v2_step_models")
def _v2_step_models(r: Request):
    slug = str(r.q("project") or "").strip()
    if not slug:
        return {"step_models": {}}                     # picks are kept per project only
    return {"step_models": _read_step_models(pdir(slug, "book"))}


HARDWARE_CHOICES = ("computer", "kaggle", "huggingface", "cloud_api")


def read_project_hardware(pd: Path) -> str:
    """Step 03: where this project runs ('computer', 'kaggle', ...), from <project>/steps/03_hardware/hardware.json;
    '' when the project has not chosen."""
    import json as _json
    try:
        v = str((_json.loads((pd / "hardware.json").read_text(encoding="utf-8")) or {}).get("hardware") or "")
    except (OSError, ValueError, AttributeError):
        return ""
    return v if v in HARDWARE_CHOICES else ""


@route("GET", "/api/v2_hardware")
def _v2_hardware(r: Request):
    slug = str(r.q("project") or "").strip()
    return {"hardware": read_project_hardware(pdir(slug, "book")) if slug else ""}


@route("GET", "/api/v2_local_consistency_status")
def _v2_local_consistency_status(r: Request):
    """Return live status of 100% free local consistency models (sd-cli Kontext/Klein, Ollama Vision QA, ComfyUI Angles, Video engines) and per-step defaults."""
    import json as _json
    from local_runners.comfyui_runner import ComfyUIRunner
    from local_runners.sd_cli_runner import SdCliRunner
    from studio_app import local_vision_qa, routes_post

    slug = str(r.q("project") or "").strip()
    step_models = _read_step_models(pdir(slug, "book")) if slug else {}

    sd_runner = SdCliRunner()
    sd_models = sd_runner.describe_consistency_models()
    ollama_info = local_vision_qa.detect_ollama_vision_models(timeout=1.5)

    # Check ComfyUI `apps/angles` readiness
    angles_ready = False
    angles_missing_gb = 0.0
    comfy_installed = False
    try:
        comfy_installed = ComfyUIRunner().is_installed()
        ad = ROOT / "apps" / "angles"
        if (ad / "app.json").is_file():
            mf = _json.loads((ad / "app.json").read_text(encoding="utf-8"))
            missing_models = []
            for m in mf.get("models") or []:
                fname = Path(str(m.get("file") or "")).name
                mdir = str(m.get("dir") or "")
                if fname and not (ROOT / "models" / mdir / fname).is_file():
                    missing_models.append(m)
            angles_ready = comfy_installed and len(missing_models) == 0
            angles_missing_gb = round(sum(float(m.get("gb", 0.0)) for m in missing_models), 2)
    except Exception as e:
        log.debug("angles app readiness probe failed: %s", e)

    from local_runners.wan2gp_runner import Wan2GPRunner
    from local_runners.wan_diffusers_runner import WanDiffusersRunner
    from .gpus import gpu_profile as _gpu_profile

    _hw_prof = _gpu_profile()
    _wgp_ok = False
    _wd_ok = False
    try:
        _wgp_ok = Wan2GPRunner().is_installed()
    except Exception:
        pass
    try:
        _wd_ok = WanDiffusersRunner().is_installed()
    except Exception:
        pass
    auto_vid_eng, auto_vid_reason = routes_post._select_keyframe_to_video_engine(
        _hw_prof,
        wan2gp_ready=_wgp_ok,
        comfyui_ready=comfy_installed,
        wan_diffusers_ready=_wd_ok,
    )

    video_models = [
        {
            "id": "auto",
            "label": f"Auto ({auto_vid_eng.upper()} — Best for Detected GPU)",
            "ready": True,
            "summary": auto_vid_reason,
        },
        {
            "id": "wan_diffusers",
            "label": "Wan 2.2 Multi-Segment Diffusers",
            "ready": True,
            "summary": "Local 16GB+ VRAM Wan 2.1/2.2 image-to-video synthesis.",
        },
        {
            "id": "wan2gp",
            "label": "Wan2GP Local CLI / MCP",
            "ready": True,
            "summary": "Memory-optimized Wan2GP local video synthesis for 8–24 GB GPUs.",
        },
        {
            "id": "comfyui",
            "label": "ComfyUI Video Workflow",
            "ready": comfy_installed,
            "summary": "Declarative ComfyUI local video workflow.",
        },
        {
            "id": "local_animatic",
            "label": "Local FFmpeg Motion Animatic",
            "ready": True,
            "summary": "Instant CPU/GPU Ken Burns + crossfade motion animatic (works on any machine).",
        },
    ]

    extra_image_packs, extra_video_packs = model_pack_choices()

    dl_jobs = routes_post.get_local_model_download_status()
    return {
        "sd_cli_installed": sd_runner.is_installed(),
        "sd_cli_models": sd_models,
        "video_models": video_models + extra_video_packs,
        "extra_image_packs": extra_image_packs,
        "step_models": step_models,
        "downloads": dl_jobs,
        "ollama": ollama_info,
        "comfyui": {
            "installed": comfy_installed,
            "angles_ready": angles_ready,
            "angles_missing_gb": angles_missing_gb,
        },
    }


@route("GET", "/api/v2_keyframes")
def _v2_keyframes(r: Request):
    """Return all scenes & shots from shots/shotlist.json with keyframe PNG status, turnaround refs, and accurate Steps 02-14 prompts."""
    import json
    from studio_app import keyframe_context

    slug = r.q("project")
    if not slug:
        return {"scenes": [], "look": "", "total_shots": 0, "rendered_shots": 0, "gemini_ready": False}
    pd = pdir(slug, "book")

    ctx = keyframe_context.load_keyframe_project_context(slug, pd)
    look = ctx["look"]
    hybrid_mode = ctx["hybrid_mode"]

    saved_prompts: dict[str, Any] = {}
    locked_ids: set[str] = set()
    user_edited_ids: set[str] = set()
    pending_edits_map: dict[str, Any] = {}
    anchors_map: dict[str, str] = {}
    shot_models_map: dict[str, Any] = {}
    kf_meta = pd / "keyframes_v2.json"
    if kf_meta.is_file():
        try:
            kf_doc = json.loads(kf_meta.read_text(encoding="utf-8")) or {}
            saved_prompts = kf_doc.get("prompts") or {}
            locked_ids = {str(x) for x in (kf_doc.get("locked") or [])}
            user_edited_ids = {str(x) for x in (kf_doc.get("user_edited") or [])}
            pending_edits_map = kf_doc.get("pending_edits") or {}
            if isinstance(kf_doc.get("shot_models"), dict):
                shot_models_map = kf_doc["shot_models"]
            raw_anchors = kf_doc.get("anchors") or {}
            if isinstance(raw_anchors, dict):
                anchors_map = {str(k): str(v) for k, v in raw_anchors.items() if str(k).strip() and str(v).strip()}
        except Exception as e:
            log.debug("keyframes_v2.json read failed: %s", e)

    # the models of each shot: the keyframe model draws, the edit model changes (crowded shots' pass 2, fixes)
    choices = _kf_model_choices(pd)
    draw_labels = {o["id"]: o["label"] for o in choices["draw"]}
    step_draw = choices["draw_step"]

    def draw_label(own: str) -> str:
        mid = own or step_draw
        if not mid or mid == "auto":
            return "the Step 18 keyframe model (Auto)"
        return draw_labels.get(mid, mid)

    sl_path = pd / "shots" / "shotlist.json"
    saved_vid_prompts: dict[str, Any] = {}
    vp_path = pd / "video_prompts.json"
    if vp_path.is_file():
        try:
            saved_vid_prompts = json.loads(vp_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            saved_vid_prompts = {}
    from . import clip_sound, clip_source
    clip_sources = clip_source.load(pd)
    raw_scenes: list[Any] = []
    if sl_path.is_file():
        try:
            raw_scenes = (json.loads(sl_path.read_text(encoding="utf-8")) or {}).get("scenes") or []
        except Exception as e:
            log.debug("shotlist.json read failed: %s", e)

    def _fmt_tc(sec: float) -> str:
        s = max(0.0, float(sec))
        mins = int(s // 60)
        rem = s - mins * 60
        return f"{mins:02d}:{rem:04.1f}"

    scenes = []
    total_shots = 0
    rendered_shots = 0
    cursor_sec = 0.0
    missing_set_plates: list[str] = []
    seen_missing_locs: set[str] = set()

    for sc in raw_scenes:
        if not isinstance(sc, dict):
            continue
        sc_id = str(sc.get("id") or sc.get("scene") or "S001")
        heading = str(sc.get("heading") or "")
        sc_tc_start = round(cursor_sec, 1)
        anchor_shot_id = anchors_map.get(sc_id, "")
        sc_seed = keyframe_context.compute_scene_seed(slug, sc_id)
        _sc_loc_tok, sc_set_img, sc_loc_names = keyframe_context.match_location_context(ctx, heading)
        sc_has_set_plate = bool(sc_set_img and sc_set_img.is_file())
        sc_set_plate_url = ""
        if sc_has_set_plate and sc_set_img is not None:
            try:
                sc_set_plate_url = f"/file/{slug}/{sc_set_img.relative_to(pd).as_posix()}"
            except ValueError:
                sc_set_plate_url = ""
        elif (heading or sc_loc_names) and not all(keyframe_context.picked_set(ctx, x) for x in sc.get("shots") or [{}]):
            loc_label = sc_loc_names[0] if sc_loc_names else heading
            loc_key = loc_label.lower()
            if loc_key not in seen_missing_locs:
                seen_missing_locs.add(loc_key)
                missing_set_plates.append(loc_label)

        raw_sc_shots = [sh for sh in (sc.get("shots") or []) if isinstance(sh, dict)]
        shots_out = []
        prev_sh_raw: dict[str, Any] | None = None
        prev_prompt_eff = ""
        prev_rendered_id = ""

        for idx, sh in enumerate(raw_sc_shots, start=1):
            n = int(sh.get("n") or idx)
            sid = f"{sc_id}-{n:02d}"
            stype = str(sh.get("type") or "MS")
            lens = sh.get("lens_mm") or 35
            secs = round(float(sh.get("seconds") or 4.0), 2)    # float noise: 5.199999809265137 -> 5.2
            tc_start = round(cursor_sec, 1)
            tc_end = round(cursor_sec + secs, 1)
            cursor_sec += secs
            comp = str(sh.get("composition") or "").strip()
            act = str(sh.get("action") or "").strip()

            info = keyframe_context.build_shot_keyframe_info(sh, sc_id, heading, ctx)
            default_prompt = info["default_prompt"]
            attention_notes = list(info["attention_notes"])
            # the card shows who is drawn: a character the scene check leaves out is only in its note, not a chip or a tick
            left_out = {c for c in info["characters"]
                        if any(n.startswith(f"{c} is not in this scene") for n in info.get("cast_notes") or [])}
            chars = [c for c in info["characters"] if c not in left_out]

            raw_saved = str(saved_prompts.get(sid) or "").strip()
            is_locked = sid in locked_ids
            is_user_edited = sid in user_edited_ids
            broken_saved = bool(raw_saved) and not is_locked and keyframe_context.is_saved_prompt_broken_or_stale(raw_saved, info)
            # Opening Step 18 never replaces a saved prompt: it used to swap every prompt that was not locked or marked
            # as yours for a fresh build, and the next Save or Render then wrote that over what was there. A saved
            # prompt that differs from what Steps 02-14 make now is only flagged (🔄 Sync Prompt takes the new one).
            # Only a broken old prompt the builder made ("MOM: mom") is shown healed; never one you edited.
            healed = broken_saved and not is_user_edited
            effective_prompt = default_prompt if (not raw_saved or healed) else raw_saved
            prompt_outdated = bool(raw_saved and not healed and not is_locked and raw_saved != default_prompt)

            cam_mode = "none"
            rec_strength: float | None = None
            if prev_sh_raw is not None and (keyframe_context.match_location_context(ctx, heading, prev_sh_raw)[1]
                                            == keyframe_context.match_location_context(ctx, heading, sh)[1]):
                cam_mode, rec_strength = keyframe_context.detect_camera_continuity(
                    sh, prev_sh_raw, effective_prompt, prev_prompt_eff
                )

            png_rel = f"keyframes/{sid}.png"
            png_path = pd / png_rel
            has_img = png_path.is_file() and png_path.stat().st_size > 200
            p1_rel = f"keyframes/{sid}_pass1.png"
            p1_path = pd / p1_rel
            has_p1 = p1_path.is_file() and p1_path.stat().st_size > 200
            from_text = clip_sources.get(sid) or {}
            text_ok = info["plan_cast"] == []                 # Step 19 can make it from words alone: nobody is in the shot
            by_text = text_ok and from_text.get("source") == "text"
            if has_img or not by_text:                         # a shot made from text needs no keyframe
                total_shots += 1
            if has_img:
                rendered_shots += 1

            own_models = shot_models_map.get(sid) if isinstance(shot_models_map.get(sid), dict) else {}
            last_render: dict[str, Any] = {}
            if has_img:
                try:
                    last_render = json.loads((pd / "keyframes" / f"{sid}.render.json").read_text(encoding="utf-8")) or {}
                except (OSError, ValueError):
                    last_render = {}
            d_plan: dict[str, Any] = {}
            try:
                from studio_app import crowd_passes
                d_plan = crowd_passes.drawing_plan(pd, sid, [str(c) for c in (info.get("plan_cast") or [])],
                                                   draw_label(str(own_models.get("draw") or "")), last=last_render)
                d_plan["pictures"] = [{**x, "url": _picture_url(slug, pd, f"keyframes/_crowd/{x['name']}")}
                                      for x in d_plan.get("pictures") or []]
            except Exception as e:  # noqa: BLE001  the card shows no plan rather than no shot
                log.debug("drawing plan of %s failed: %s", sid, e)
            shots_out.append({
                "id": sid,
                "scene": sc_id,
                "models": {k: str(v) for k, v in own_models.items() if k in ("draw", "edit")},
                "drawing_plan": d_plan,
                "last_model": str(last_render.get("model") or ""),
                "n": n,
                "type": stype,
                "lens_mm": lens,
                "movement": str(sh.get("movement") or "static"),
                "seconds": secs,
                "timeline_start": tc_start,
                "timeline_end": tc_end,
                "timeline_range": f"{_fmt_tc(tc_start)} – {_fmt_tc(tc_end)}",
                "action": act or comp,
                "expression": str(sh.get("expression") or "").strip(),
                "characters": chars,
                "cast_notes": info.get("cast_notes") or [],
                "cast_by_user": bool(sh.get("cast_by_user")),
                "char_refs": [c for c in info["char_refs"] if c["name"] not in left_out],
                "matched_locations": info["matched_locations"],
                "set_ref_url": info["set_ref_url"],
                "set_name": info["set_name"],
                "set_view": info["set_view"],
                "default_prompt": default_prompt,
                "legacy_prompt": info.get("legacy_prompt", ""),   # the old builder's text (prompt_mode "legacy")
                "prompt": effective_prompt,
                "prompt_outdated": prompt_outdated,
                "auto_upgraded": healed,
                "prompt_broken": broken_saved,
                "user_edited": is_user_edited,
                "camera_match_mode": cam_mode,
                "recommended_strength": rec_strength,
                "prev_rendered_id": prev_rendered_id,
                "is_anchor": bool(anchor_shot_id and anchor_shot_id == sid),
                "has_image": has_img,
                "has_video": bool((pd / "videos" / f"{sid}.mp4").is_file() and (pd / "videos" / f"{sid}.mp4").stat().st_size > 100),
                "sound_url": clip_sound.url(slug, pd, sid),
                "motion_prompt": str((saved_vid_prompts.get(sid).get("prompt") if isinstance(saved_vid_prompts.get(sid), dict) else saved_vid_prompts.get(sid)) or sh.get("action") or "").strip(),
                "negative_motion_prompt": str((saved_vid_prompts.get(sid).get("negative_prompt") if isinstance(saved_vid_prompts.get(sid), dict) else "") or "").strip(),
                "clip_source": "text" if by_text else "keyframe",
                "text_ok": text_ok,
                "text_prompt": str(from_text.get("prompt") or ""),
                "text_negative_prompt": str(from_text.get("negative_prompt") or ""),
                "text_refs": info["plan_refs"] if text_ok else [],      # approved pictures text to video does not get
                "has_pass1": has_p1,
                "pass1_url": _picture_url(slug, pd, p1_rel) if has_p1 else "",
                "locked": is_locked,
                "pending_edits": list(pending_edits_map.get(sid) or []),
                "image_url": _picture_url(slug, pd, png_rel) if has_img else "",
                "needs_attention": bool(attention_notes) and not has_img,
                "attention_reason": "; ".join(attention_notes),
            })
            prev_sh_raw = sh
            prev_prompt_eff = effective_prompt
            if has_img:
                prev_rendered_id = sid
        sc_tc_end = round(cursor_sec, 1)
        scenes.append({
            "id": sc_id,
            "heading": heading,
            "set_label": sc_loc_names[0] if sc_loc_names else "",
            "timeline_start": sc_tc_start,
            "timeline_end": sc_tc_end,
            "timeline_range": f"{_fmt_tc(sc_tc_start)} – {_fmt_tc(sc_tc_end)}",
            "timeline_seconds": round(sc_tc_end - sc_tc_start, 1),
            "scene_seed": sc_seed,
            "anchor_shot_id": anchor_shot_id,
            "has_set_plate": sc_has_set_plate,
            "set_plate_url": sc_set_plate_url,
            "shots": shots_out,
        })

    gemini_ready = False
    try:
        import run_gemini_omni
        gemini_ready = bool(run_gemini_omni.get_gemini_api_key())
    except Exception as e:
        log.debug("gemini_omni probe failed: %s", e)

    # Collect Step 12 character sheets/front views for Step 18 Two-Pass Hybrid picker
    cast_sheets: list[dict[str, Any]] = []
    t_dir = pd / "assets" / "turnarounds"
    if t_dir.is_dir():
        seen_c: set[str] = set()
        for pat, kind_lbl in (("*_sheet.png", "3-Panel Sheet"), ("*_front.png", "Front View")):
            for p in sorted(t_dir.glob(pat)):
                if p.stat().st_size <= 100:
                    continue
                cname = p.stem.rsplit("_", 1)[0].replace("_", " ").strip().upper()
                if cname in seen_c:
                    continue
                seen_c.add(cname)
                rel_book = p.relative_to(pd).as_posix()
                cast_sheets.append({
                    "name": cname,
                    "kind": kind_lbl,
                    "url": f"/file/{slug}/{rel_book}",
                    "rel_book": rel_book,
                })

    return {
        "scenes": scenes,
        "look": look,
        "hybrid_mode": hybrid_mode,
        "cast_sheets": cast_sheets,
        "end_views_used": _uses_end_view(pd),
        "cast_names": sorted({str(rec["name"]) for rec in ctx["cast_profiles"].values() if rec.get("name")}),
        "set_choices": [{"id": k, "label": keyframe_context.set_label(ctx, k)} for k in sorted(ctx["set_images"])],
        "set_plates_count": ctx["set_plates_count"],
        "missing_set_plates": missing_set_plates,
        "total_shots": total_shots,
        "rendered_shots": rendered_shots,
        "gemini_ready": gemini_ready,
        "model_choices": choices,
    }


def _uses_end_view(pd: Path) -> bool:
    """The project's Step 19 model animates to an end picture, so a shot's end view is used."""
    from . import routes_post
    return routes_post._video_uses_end_frame(pd)


def _kf_model_choices(pd: Path) -> dict[str, Any]:
    """The lists of Step 18's two pickers and of each shot's: the keyframe models (draw the first picture: the
    installed sd-cli models that follow reference pictures, and ComfyUI) and the edit models (change a drawn one)."""
    from studio_app import crowd_passes
    draw: list[dict[str, Any]] = []
    try:
        from local_runners.sd_cli_runner import SdCliRunner
        draw = [{"id": m["id"], "label": re.sub(r"\s*\((?:GGUF|Installed|12B GGUF)\)", "", str(m["label"])),
                 "ready": bool(m["ready"])} for m in SdCliRunner().describe_consistency_models()]
    except Exception as e:  # noqa: BLE001
        log.debug("keyframe models not listed: %s", e)
    draw.append({"id": "comfyui", "label": "FLUX.2 Klein through ComfyUI", "ready": True})
    picks = _read_step_models(pd)
    return {"draw": draw, "edit": crowd_passes.edit_choices(), "draw_step": picks.get("18", "auto"),
            "edit_step": picks.get(crowd_passes.EDIT_STEP, "auto"), "edit_default": crowd_passes.DEFAULT_EDIT}


def _merge_cast_spellings(pd: Path, chars: dict[str, dict[str, Any]], removed: set[str]) -> dict[str, dict[str, Any]]:
    """Merge the entries of `chars` ({lower name: {"name", "desc", "saved", ...}}) that are one character, with
    character_identity.group_cast_names (as POST /api/v2_cast_groups does for Step 11). The merged entry keeps the
    group's name (a saved dossier's first) and the first description found in its own entry, then a dossier's, then
    any; "aliases" lists the other spellings. A group whose character was removed under any spelling is dropped."""
    import character_identity

    if len(chars) < 2 and not removed:
        return chars
    overrides = character_identity.load_identity_overrides(pd)
    names = [c["name"] for c in chars.values()]
    known = names + sorted(removed)
    removed_keys = {character_identity.canonical_character_key(n, known_names=known, overrides=overrides) for n in removed}
    saved = {k for k, c in chars.items() if c.get("saved")}
    out: dict[str, dict[str, Any]] = {}
    for g in character_identity.group_cast_names(names, overrides=overrides, saved=saved, known_names=sorted(removed)):
        if g["key"] in removed_keys:
            continue
        members = [chars[n.lower()] for n in [g["name"], *g["aliases"]] if n.lower() in chars]
        dossier = next((m for m in members if m.get("saved")), None)
        name = dossier["name"] if dossier else g["name"]
        own = chars.get(name.lower()) or members[0]
        merged = {**{k: v for m in reversed(members) for k, v in m.items() if v}, **{k: v for k, v in own.items() if v}}
        merged["name"] = name
        merged["desc"] = next((m["desc"] for m in (own, dossier or own, *members) if m.get("desc")), "")
        merged["aliases"] = [n for n in [g["name"], *g["aliases"]] if n.lower() != name.lower()]
        out[name.lower()] = merged
    return out


def _picture_url(slug: str, pd: Path, rel: str) -> str:
    """The address of a project picture with the file's time in it. A picture made again keeps its file name, and a
    page that showed the old one under the same address shows it again from memory without asking (keyframes went
    back to the picture before the last render when the list was loaded again)."""
    try:
        return f"/file/{slug}/{rel}?v={(pd / rel).stat().st_mtime_ns}"
    except OSError:
        return f"/file/{slug}/{rel}"


def _one_canvas_sheets(pd: Path, slug: str, safe: str, tag: str) -> dict[str, Any]:
    """The one-canvas sheets of a character (Step 12 all views, Step 11 expressions) for the turnaround page."""
    out: dict[str, Any] = {}
    for key, stem in (("canvas", "views"), ("expressions", "expressions")):
        # outfit 1 (tag ""): drawn as <safe>_outfit1_<stem>.png, older ones as <safe>_<stem>.png
        rels = [f"assets/turnarounds/{safe}{t}_{stem}.png" for t in (["_outfit1", ""] if tag == "" else [tag])]
        rel = next((x for x in rels if (pd / x).is_file() and (pd / x).stat().st_size > 100), rels[0])
        ok = (pd / rel).is_file() and (pd / rel).stat().st_size > 100
        out[key] = {"has_image": ok, "image_url": _picture_url(slug, pd, rel) if ok else ""}
    return out


def _loose_cast_key(name) -> str:
    """A character name compared loosely: no "(notes)", no leading "the/a/an", one space, lower case."""
    k = re.sub(r"\([^)]*\)", " ", str(name or "").lower())
    k = re.sub(r"^\s*(?:the|a|an)\s+", "", k)
    return re.sub(r"\s+", " ", k).strip()


@route("GET", "/api/v2_turnarounds")
def _v2_turnarounds(r: Request):
    """Return all characters for the active book dynamically synced with Step 11 dossiers & wardrobe_states.json."""
    import json

    slug = r.q("project")
    if not slug:
        return {"characters": [], "look": "pixar_3d"}
    pd = pdir(slug, "book")

    look = "pixar_3d"
    hybrid_mode: dict[str, Any] = {}
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp_doc = json.loads(gp_path.read_text(encoding="utf-8")) or {}
            look = str(gp_doc.get("look") or look)
            if isinstance(gp_doc.get("hybrid_mode"), dict):
                hybrid_mode = gp_doc["hybrid_mode"]
        except Exception as e:
            log.debug("global_params.json read failed: %s", e)

    removed_cast = set(_load_cast_removed(slug))
    for cb_file in (pd / f"{slug}.json", pd / "continuity.json"):  # the book's story elements are not cast either
        if cb_file.is_file():
            try:
                import continuity_book as _cbk
                removed_cast |= _cbk.story_element_names(json.loads(cb_file.read_text(encoding="utf-8")) or {})
            except Exception as e:
                log.debug("continuity book %s read failed: %s", cb_file.name, e)
            break
    chars = {}
    def _add(name, desc="", prefer=False):
        clean = str(name or "").strip()
        if not clean:
            return
        k = clean.lower()
        if k in removed_cast:
            return
        if k not in chars:
            chars[k] = {"name": clean, "desc": str(desc or "").strip()}
        elif desc and (prefer or not chars[k]["desc"]):
            chars[k]["desc"] = str(desc).strip()

    for cb_file in (pd / f"{slug}.json", pd / "continuity.json"):
        if cb_file.is_file():
            try:
                cb = json.loads(cb_file.read_text(encoding="utf-8")) or {}
                for c in cb.get("characters") or []:
                    if isinstance(c, dict):
                        _add(c.get("name"), c.get("token") or c.get("description") or "")
                break
            except Exception as e:
                log.debug("continuity book %s read failed: %s", cb_file.name, e)
    # Once Step 09 Continuity has a cast it decides who is in the film: the book's read-in (Coverage) adds no one, it only
    # fills in a description for a Step 09 character, under any spelling ("Panther (Antagonist)" is "The Panther").
    continuity_keys = {_loose_cast_key(v["name"]) for v in chars.values()}
    cov_path = pd / "readin" / "coverage.json"
    if cov_path.is_file():
        try:
            cov = json.loads(cov_path.read_text(encoding="utf-8")) or {}
            for c in cov.get("characters") or []:
                cname = c.get("name") if isinstance(c, dict) else c if isinstance(c, str) else ""
                if continuity_keys and _loose_cast_key(cname) not in continuity_keys:
                    continue
                if isinstance(c, dict):
                    _add(c.get("name"), c.get("description") or c.get("role") or "")
                elif isinstance(c, str):
                    _add(c)
        except Exception as e:
            log.debug("coverage.json read failed: %s", e)
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for sf in sorted(sp_dir.glob("scene-*.json")):
            try:
                sc = json.loads(sf.read_text(encoding="utf-8")) or {}
                for el in sc.get("elements") or []:
                    if isinstance(el, dict) and el.get("type") == "dialogue" and el.get("character"):
                        _add(el["character"])
            except Exception as e:
                log.debug("skipping unreadable scene %s: %s", sf.name, e)
                continue

    # Always prefer latest Step 09 saved character dossiers (load full per-character JSON, never truncated index preview)
    try:
        for ch in character_tokens.list_characters(slug) or []:
            if isinstance(ch, dict) and ch.get("name"):
                full_ch = character_tokens.load_character(slug, str(ch["name"])) or ch
                vt = str(full_ch.get("visual_token") or full_ch.get("token") or "").strip()
                clothing = str(full_ch.get("clothing") or "").strip()
                desc = str(full_ch.get("description") or "").strip()
                notes = str(full_ch.get("consistency_notes") or "").strip()
                parts: list[str] = []
                # Prefer user's Step 09 Appearance/Wardrobe `description` cleanly when present; only fall back to `visual_token`
                # if `description` is blank (never glue stale `visual_token` onto a simplified Step 09 description).
                if desc:
                    parts.append(desc)
                elif vt:
                    parts.append(vt)
                if clothing and clothing.lower() not in " ".join(parts).lower():
                    parts.append(f"wearing {clothing}")
                if notes and notes.lower() not in " ".join(parts).lower():
                    joined_words = set(re.findall(r"[a-z0-9]+", " ".join(parts).lower()))
                    note_words = set(re.findall(r"[a-z0-9]+", notes.lower()))
                    overlap = (len(joined_words & note_words) / max(1, len(note_words))) if joined_words else 0.0
                    if overlap < 0.65:
                        parts.append(notes)
                combined = ". ".join(p.rstrip(". ") for p in parts if p)
                _add(ch["name"], combined, prefer=True)
                ck = str(ch["name"]).strip().lower()
                if ck in chars:
                    chars[ck]["archetype"] = str(full_ch.get("archetype") or "")
                    chars[ck]["style_override"] = str(full_ch.get("style_override") or "")
                    chars[ck]["saved"] = True
    except Exception as e:
        log.debug("character_tokens read failed: %s", e)

    # One card per character, as on Step 11: "Panther", "The Panther" and "PANTHER (ANTAGONIST)" are one character
    chars = _merge_cast_spellings(pd, chars, removed_cast)

    try:                                                   # one row per outfit, numbered by first scene, from Step 09
        import continuity_book as _cbw
        _cbw.write_scene_wardrobe(pd)
    except Exception as e:  # noqa: BLE001 - the file as it is still works
        log.debug("wardrobe rebuild failed: %s", e)
    # Load Step 09 per-scene/location wardrobe states
    ws_map = {}
    ws_path = step_home.data_file(pd, "wardrobe_states.json")
    if ws_path.is_file():
        try:
            raw_ws = json.loads(ws_path.read_text(encoding="utf-8")) or {}
            ws_map = {str(k).lower(): v for k, v in raw_ws.items() if isinstance(v, list)}
        except Exception as e:
            log.debug("wardrobe_states.json read failed: %s", e)

    out: list[dict[str, Any]] = []
    for item in chars.values():
        safe = "".join(c if c.isalnum() else "_" for c in item["name"].lower()).strip("_") or "char"
        ws_list = next((ws_map[n.lower()] for n in (item["name"], *item.get("aliases", ())) if ws_map.get(n.lower())), [])
        states = [st for st in ws_list if isinstance(st, dict) and str(st.get("wardrobe") or "").strip()]

        outfits = []
        if states:
            for idx, st in enumerate(states, start=1):
                sc_lbl = str(st.get("scenes") or f"Outfit {idx}").strip()
                loc_lbl = str(st.get("location") or "").strip()
                w_txt = str(st.get("wardrobe") or "").strip()
                oid = f"outfit{idx}"
                views = {}
                for v in turnaround_sheet.RING_VIEWS:
                    rel = f"assets/turnarounds/{safe}_{oid}_{v}.png"
                    p = pd / rel
                    # Fallback to legacy base filename for outfit1 if already generated
                    if not (p.is_file() and p.stat().st_size > 100) and idx == 1:
                        leg = f"assets/turnarounds/{safe}_{v}.png"
                        if (pd / leg).is_file() and (pd / leg).stat().st_size > 100:
                            rel, p = leg, pd / leg
                    ok = p.is_file() and p.stat().st_size > 100
                    views[v] = {"has_image": ok, "image_url": _picture_url(slug, pd, rel) if ok else ""}
                sh_rel = f"assets/turnarounds/{safe}_{oid}_sheet.png"
                sh_p = pd / sh_rel
                if not (sh_p.is_file() and sh_p.stat().st_size > 100) and idx == 1:
                    leg_sh = f"assets/turnarounds/{safe}_sheet.png"
                    if (pd / leg_sh).is_file() and (pd / leg_sh).stat().st_size > 100:
                        sh_rel, sh_p = leg_sh, pd / leg_sh
                sh_ok = sh_p.is_file() and sh_p.stat().st_size > 100
                outfits.append({
                    "id": oid,
                    "scenes": sc_lbl,
                    "location": loc_lbl,
                    "wardrobe": w_txt,
                    "views": views,
                    "sheet": {"has_image": sh_ok, "image_url": _picture_url(slug, pd, sh_rel) if sh_ok else ""},
                    **_one_canvas_sheets(pd, slug, safe, "" if idx == 1 else f"_{oid}"),
                })
        else:
            views = {}
            for v in turnaround_sheet.RING_VIEWS:
                rel = f"assets/turnarounds/{safe}_{v}.png"
                p = pd / rel
                ok = p.is_file() and p.stat().st_size > 100
                views[v] = {"has_image": ok, "image_url": _picture_url(slug, pd, rel) if ok else ""}
            sh_rel = f"assets/turnarounds/{safe}_sheet.png"
            sh_p = pd / sh_rel
            sh_ok = sh_p.is_file() and sh_p.stat().st_size > 100
            outfits.append({
                "id": "default",
                "scenes": "All Scenes",
                "location": "",
                "wardrobe": item["desc"],
                "views": views,
                "sheet": {"has_image": sh_ok, "image_url": _picture_url(slug, pd, sh_rel) if sh_ok else ""},
                **_one_canvas_sheets(pd, slug, safe, ""),
            })

        out.append({
            "name": item["name"],
            "aliases": list(item.get("aliases") or []),
            "slug": safe,
            "desc": item["desc"],
            "archetype": item.get("archetype", ""),
            "style_override": item.get("style_override", ""),
            "outfits": outfits,
            "views": outfits[0]["views"],
        })

    import character_identity
    t_dir = pd / "assets" / "turnarounds"
    overrides = character_identity.load_identity_overrides(pd)
    id_map = character_identity.build_cast_identity_map(out, t_dir, overrides=overrides)
    for entry in out:
        ident = dict(id_map.get(entry["name"].lower()) or {})
        ref_file = ident.pop("ref_source_file", "")
        ident["ref_source_url"] = f"/file/{slug}/assets/turnarounds/{ref_file}" if ref_file else ""
        entry["identity"] = ident
    return {"characters": out, "look": look, "hybrid_mode": hybrid_mode}



_TMP_NAME_RE = re.compile(r"\btmp[a-z0-9_]{5,}(?:\.[a-z0-9]{1,5})?\b", re.I)


def _clean_display_title(raw: str) -> str:
    """A title fit to show: temp-file names (tmpn7cwqify, tmpn7cwqify.txt) and file extensions removed; '' if nothing
    is left."""
    t = _TMP_NAME_RE.sub(" ", str(raw or ""))
    t = re.sub(r"\.(?:txt|pdf|epub|docx?|fdx|fountain|md)$", "", t.strip(), flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip(" -_:")
    return t

@route("GET", "/api/v2_postprod")
def _v2_postprod(r: Request):
    """Unified dynamic state for Steps 20 (Polish), 20 (Timeline), 21 (Audio Mix), and 22 (Premiere & Export)."""
    import json

    slug = r.q("project")
    if not slug:
        return {"project": "", "title": "", "polish": {}, "timeline": {}, "mix": {}, "exports": {}}
    pd = pdir(slug, "book")
    title = _clean_display_title(slug.replace("_", " ").title()) or slug
    # The book's own title: the coverage's, else the continuity book's. A temp upload name ("tmpn7cwqify.txt",
    # shown as "Tmpn7Cwqify") is never a title.
    for t_path in (pd / "readin" / "coverage.json", pd / f"{slug}.json"):
        if not t_path.is_file():
            continue
        try:
            doc_t = json.loads(t_path.read_text(encoding="utf-8")) or {}
            cand_t = _clean_display_title(str(doc_t.get("title") or "")) if isinstance(doc_t, dict) else ""
        except Exception as e:
            log.debug("%s title read failed: %s", t_path.name, e)
            cand_t = ""
        if cand_t:
            title = cand_t
            break

    # Discover rendered media dynamically for this book
    kf_files = sorted((pd / "keyframes").glob("*.png")) if (pd / "keyframes").is_dir() else []
    vid_files = []
    for vdir in (pd / "videos" / "gemini_omni_12_flash", pd / "videos"):
        if vdir.is_dir():
            vid_files.extend(sorted(vdir.glob("*.mp4")))
    dlg_files = sorted((pd / "audio" / "dialogue").glob("*.wav")) if (pd / "audio" / "dialogue").is_dir() else []
    foley_master = pd / "audio" / "foley" / "foley_master.wav"
    foley_dir = pd / "audio" / "foley"
    # Step 17 per-scene SFX clips (audio/foley/scene_<id>.wav): Step 22 mixes them under their scenes' shots
    scene_foley = sorted(f for f in foley_dir.glob("scene_*.wav") if f.stat().st_size > 100) if foley_dir.is_dir() else []
    score_master = pd / "audio" / "score" / "score_master.wav"
    mix_master = pd / "audio" / "mix" / "master_mix.wav"
    film_master = pd / "films" / "master_cut.mp4"
    shorts_master = pd / "films" / "shorts_9x16.mp4"
    sp_fountain = pd / "exports" / f"{slug}.fountain"
    edl_file = pd / "exports" / "timeline.edl"
    stems_zip = pd / "exports" / "audio_stems.zip"

    # Load saved polish / timeline / mix settings
    pp_path = pd / "postprod_v2.json"
    saved: dict[str, Any] = {}
    if pp_path.is_file():
        try:
            saved = json.loads(pp_path.read_text(encoding="utf-8")) or {}
        except Exception:
            saved = {}

    # Build timeline summary from shots/shotlist.json
    total_shots = 0
    total_sec = 0.0
    tl_scenes = []
    sl_path = pd / "shots" / "shotlist.json"
    saved_vid_prompts: dict[str, Any] = {}
    vp_path = pd / "video_prompts.json"
    if vp_path.is_file():
        try:
            saved_vid_prompts = json.loads(vp_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            saved_vid_prompts = {}
    if sl_path.is_file():
        try:
            sl = json.loads(sl_path.read_text(encoding="utf-8")) or {}
            for sc in sl.get("scenes") or []:
                shs = sc.get("shots") or []
                sc_sec = sum(float(s.get("seconds") or 4.0) for s in shs if isinstance(s, dict))
                total_shots += len(shs)
                total_sec += sc_sec
                tl_scenes.append({"id": str(sc.get("id") or ""), "heading": str(sc.get("heading") or ""), "shots": len(shs), "seconds": round(sc_sec, 1)})
        except Exception as e:
            log.debug("shotlist.json read failed: %s", e)

    def _furl(p, kind: str = "file") -> str:
        if not (p.is_file() and p.stat().st_size > 64):
            return ""
        rel = p.relative_to(pd).as_posix()
        return f"/{kind}/{slug}/{rel}"

    preview_video = _furl(film_master) or (_furl(vid_files[0]) if vid_files else "")
    polish_cfg = saved.get("polish") or {}
    mix_cfg = saved.get("mix") or {}
    tl_cfg = saved.get("timeline") or {}

    from . import clip_sound
    import film_settings
    from .routes_post import _EXPORT_SETTINGS, _detect_local_lipsync_engines, _film_timeline

    ls_engines = _detect_local_lipsync_engines()
    default_lip = "latentsync" if ls_engines.get("latentsync") else ("liveportrait" if ls_engines.get("liveportrait") else "latentsync")

    return {
        "project": slug,
        "title": title,
        "counts": {
            "keyframes": len(kf_files),
            "videos": len(vid_files),
            "dialogue_wavs": len(dlg_files),
            "has_foley": foley_master.is_file() or bool(scene_foley),
            "scene_foley": [f.stem[len("scene_"):] for f in scene_foley],
            "clip_sounds": sorted(clip_sound.of_timeline(pd, _film_timeline(pd))),
            "has_score": score_master.is_file(),
            "total_shots": total_shots,
            "total_seconds": round(total_sec, 1),
        },
        "polish": {
            "lipsync_mode": polish_cfg.get("lipsync_mode") or default_lip,
            "upscale_target": polish_cfg.get("upscale_target") or "1080p",
            "upscale_engine": polish_cfg.get("upscale_engine") or "none",
            "upscaled": sorted(polish_cfg.get("upscaled") or {}),
            "deflicker": bool(polish_cfg.get("deflicker", True)),
            "lipsync_engines": ls_engines,
            "lipsync_done": list(polish_cfg.get("lipsync_done") or []),
        },
        "timeline": {
            "crossfade_sec": float(film_settings.value(pd, "export.crossfade")),
            "use_keyframe_fallback": bool(tl_cfg.get("use_keyframe_fallback", True)),
            "scenes": tl_scenes,
            "master_video_url": _furl(film_master),
        },
        "mix": {
            "dialogue_db": float(mix_cfg.get("dialogue_db", 0.0)),
            "foley_db": float(mix_cfg.get("foley_db", -3.0)),
            "score_db": float(mix_cfg.get("score_db", -6.0)),
            "ducking": bool(mix_cfg.get("ducking", True)),
            "lufs": int(mix_cfg.get("lufs", -16)),
            "master_audio_url": _furl(mix_master),
        },
        "export_settings": {field: film_settings.value(pd, key) for field, key in _EXPORT_SETTINGS.items()},
        "exports": {
            "preview_video_url": preview_video,
            "master_mp4_url": _furl(film_master, "download"),
            "shorts_mp4_url": _furl(shorts_master, "download"),
            "master_audio_url": _furl(mix_master, "download"),
            "fountain_url": _furl(sp_fountain, "download"),
            "edl_url": _furl(edl_file, "download"),
            "stems_zip_url": _furl(stems_zip, "download"),
        },
    }


@route("GET", "/api/v2_wardrobe_states")
def _v2_wardrobe_states(r: Request):
    """Return per-character scene/location wardrobe states from wardrobe_states.json."""
    import json

    slug = r.q("project")
    if not slug:
        return {"states": {}}
    pd = pdir(slug, "book")
    try:                                                   # one row per outfit, numbered by first scene, from Step 09
        import continuity_book as _cbw
        _cbw.write_scene_wardrobe(pd)
    except Exception as e:  # noqa: BLE001 - the file as it is still works
        log.debug("wardrobe rebuild failed: %s", e)
    ws_path = step_home.data_file(pd, "wardrobe_states.json")
    if ws_path.is_file():
        try:
            data = json.loads(ws_path.read_text(encoding="utf-8")) or {}
            if isinstance(data, dict):
                return {"states": data}
        except Exception as e:
            log.debug("wardrobe_states.json read failed: %s", e)
    return {"states": {}}


@route("GET", "/api/v2_sets_hidden")
def _v2_sets_hidden(r: Request):
    """Return Step 13 deleted/hidden location set names and custom set ordering."""
    import json

    slug = r.q("project")
    if not slug:
        return {"deleted": [], "order": []}
    pd = pdir(slug, "book")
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
    # Remove any deleted set from order so numbering stays contiguous
    del_set = set(deleted)
    order = [x for x in order if x not in del_set]
    custom_sets: list[dict[str, Any]] = []
    cs_path = pd / "sets_custom.json"
    if cs_path.is_file():
        try:
            raw_cs = json.loads(cs_path.read_text(encoding="utf-8")) or {}
            if isinstance(raw_cs, dict):
                for k_cs, val in raw_cs.items():
                    if isinstance(val, dict) and str(k_cs).strip().lower() not in del_set:
                        custom_sets.append({
                            "name": str(val.get("name") or k_cs).strip(),
                            "description": str(val.get("description") or "").strip(),
                            "lighting": str(val.get("lighting") or "").strip(),
                            "reserve_2d_gaps": bool(val.get("reserve_2d_gaps", False)),
                            "gap_notes": str(val.get("gap_notes") or "").strip(),
                        })
        except Exception as e:
            log.debug("sets_custom.json read failed: %s", e)
    set_images: dict[str, str] = {}
    sets_img_dir = pd / "assets" / "sets"
    if sets_img_dir.is_dir():
        for sp in sorted(sets_img_dir.glob("*")):
            if sp.is_file() and sp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and sp.stat().st_size > 100:
                if "__view_" not in sp.stem.lower() and not sp.stem.lower().endswith("_baseline"):
                    set_images[sp.stem.lower()] = f"/file/{slug}/assets/sets/{sp.name}"

    # Load multi-view metadata, imported reference photos, converted plates, and pinned baselines
    set_views: dict[str, Any] = {}
    views_path = pd / "sets_views.json"
    if views_path.is_file():
        try:
            from . import routes_post, size_guide
            routes_post.list_lost_set_pictures(pd)
            raw_v = json.loads(views_path.read_text(encoding="utf-8")) or {}
            raw_sets = raw_v.get("sets") if isinstance(raw_v, dict) else {}
            if isinstance(raw_sets, dict):
                for sk, sdata in raw_sets.items():
                    if not isinstance(sdata, dict):
                        continue
                    sk_low = str(sk).strip().lower()
                    if sk_low in del_set:
                        continue
                    b_vid = str(sdata.get("baseline_view_id") or "").strip()
                    b_snap = str(sdata.get("baseline_snapshot") or "").strip()
                    b_snap_p = (pd / b_snap) if b_snap else None
                    b_url = (
                        f"/file/{slug}/{b_snap}"
                        if (b_snap_p and b_snap_p.is_file() and b_snap_p.stat().st_size > 100)
                        else ""
                    )
                    views_out: list[dict[str, Any]] = []
                    for vw in sdata.get("views") or []:
                        if not isinstance(vw, dict):
                            continue
                        vid = str(vw.get("id") or "main").strip()
                        ref_rel = str(vw.get("ref_image") or "").strip()
                        conv_rel = str(vw.get("converted_image") or "").strip()
                        ref_ok = bool(ref_rel and (pd / ref_rel).is_file() and (pd / ref_rel).stat().st_size > 100)
                        conv_ok = bool(conv_rel and (pd / conv_rel).is_file() and (pd / conv_rel).stat().st_size > 100)
                        views_out.append({
                            "id": vid,
                            "label": str(vw.get("label") or ("Establishing View" if vid == "main" else vid)).strip(),
                            "notes": str(vw.get("notes") or "").strip(),
                            "has_ref": ref_ok,
                            "ref_url": f"/file/{slug}/{ref_rel}" if ref_ok else "",
                            "ref_rel": ref_rel if ref_ok else "",
                            "has_converted": conv_ok,
                            "converted_url": f"/file/{slug}/{conv_rel}" if conv_ok else "",
                            "converted_rel": conv_rel if conv_ok else "",
                            "scale": size_guide.state(pd / conv_rel, vw) if conv_ok else "",
                            "is_baseline": bool(b_vid and vid == b_vid and b_url),
                        })
                    set_views[sk_low] = {
                        "baseline_view_id": b_vid if b_url else "",
                        "baseline_url": b_url,
                        "views": views_out,
                    }
        except Exception as e:
            log.debug("sets_views.json read failed: %s", e)

    # Also return active Step 02 film style summary so Step 13 shows what imported photos convert into
    import character_types_registry as ctr

    film_style_label = "Film Visual Style"
    gp_path = pd / "global_params.json"
    if gp_path.is_file():
        try:
            gp = json.loads(gp_path.read_text(encoding="utf-8")) or {}
            raw_hm = gp.get("hybrid_mode")
            hm: dict[str, Any] = raw_hm if isinstance(raw_hm, dict) else {}
            look_id = str(hm.get("world_style") or "live_action") if hm.get("enabled") else str(gp.get("look") or "")
            st_rec = ctr.get_style(look_id) if look_id else None
            if st_rec:
                film_style_label = str(st_rec.get("name") or st_rec.get("label") or look_id)
            elif str(gp.get("positives") or "").strip():
                film_style_label = str(gp["positives"]).strip().split(",")[0][:48]
        except Exception as e:
            log.debug("global_params style label read failed: %s", e)

    return {
        "deleted": deleted,
        "order": order,
        "custom": custom_sets,
        "set_images": set_images,
        "set_views": set_views,
        "film_style_label": film_style_label,
    }


@route("GET", "/api/character_types")
def _character_types(r: Request):
    """Return all built-in + custom visual styles (with motion cadence) and character archetypes."""
    import character_types_registry as ctr

    return ctr.registry_payload()


@route("GET", "/api/v2_cast_references")
def _v2_cast_references(r: Request):
    """Return all uploaded Step 11 cast reference images and Step 12 Front View turnarounds for a book."""
    import character_identity

    slug = r.q("project")
    if not slug:
        return {"references": []}
    pd = pdir(slug, "book")
    # The Studio's folder is the one holding projects/, not pd.parent.parent.parent: that only holds for
    # projects/books/<book>, and a project kept in projects/<name> (test_project1) got paths starting
    # "Neon/projects/...", which the renders then could not find.
    pd_real = Path(os.path.realpath(str(pd)))
    repo_root = next((p.parent for p in pd_real.parents if p.name == "projects"), ROOT.resolve())
    refs: list[dict[str, str]] = []
    seen_rel: set[str] = set()

    def _add(char_label: str, path: Path, source: str) -> None:
        if not path.is_file() or path.stat().st_size <= 100:
            return
        real = Path(os.path.realpath(str(path)))
        try:
            rel_repo = real.relative_to(repo_root).as_posix()
            rel_book = real.relative_to(pd_real).as_posix()
        except ValueError:
            return
        if rel_repo in seen_rel:
            return
        seen_rel.add(rel_repo)
        refs.append({
            "character": char_label,
            "label": f"{char_label} ({source})",
            "url": f"/file/{slug}/{rel_book}",
            "rel_path": rel_repo,
            "source": source,
            "slug": character_identity.safe_char_slug(char_label),
        })

    # 1. Step 09 uploaded cast reference images
    cast_ref_dir = step_home.cast_pictures(pd)
    if cast_ref_dir.is_dir():
        for p in sorted(cast_ref_dir.glob("*_ref.*")):
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                cname = p.stem[: -len("_ref")].replace("_", " ").strip().upper()
                _add(cname, p, "Step 11 Reference")

    # 2. Step 12 3-Panel Pro Character Sheets & Front View turnarounds
    t_dir = pd / "assets" / "turnarounds"
    if t_dir.is_dir():
        for p in sorted(t_dir.glob("*_sheet.png")):
            cname = p.stem[: -len("_sheet")].replace("__", " ").replace("_", " ").strip().upper()
            _add(cname, p, "Step 12 3-Panel Sheet")
        for p in sorted(t_dir.glob("*_front.png")):
            cname = p.stem[: -len("_front")].replace("__", " ").replace("_", " ").strip().upper()
            _add(cname, p, "Step 12 Front View")

    # 3. Step 13 Location / Set Environments (for Multi-Ref Hybrid Single Prompts)
    sets_dir = pd / "assets" / "sets"
    if sets_dir.is_dir():
        for p in sorted(sets_dir.glob("*")):
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                sname = p.stem.replace("_", " ").strip().upper()
                _add(sname, p, "Step 13 Set")

    return {"project": slug, "references": refs}


@route("GET", "/api/v2_plate_audit")
def _v2_plate_audit_get(r: Request):
    """Return cached per-plate consistency audit report (`qa/plate_audit.json`) if available."""
    import json
    slug = str(r.q("project") or "").strip()
    if not slug:
        return {"status": "ok", "project": "", "sheets": [], "missing_plates": [], "unplated_stills": [], "warnings": []}
    pd = pdir(slug, "book")
    rp = pd / "qa" / "plate_audit.json"
    if rp.is_file():
        try:
            data = json.loads(rp.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as e:
            log.debug("failed reading cached plate_audit.json: %s", e)
    return {"status": "ok", "project": slug, "passed": False, "total_rendered_stills": 0, "plate_count": 0, "sheets": [], "missing_plates": [], "unplated_stills": [], "warnings": []}


@route("GET", "/api/v2_editing_style")
def _v2_editing_style_get(r: Request):
    """Return cached Reference-Video Editing Style Guide (`references/editing_style.json`) if present."""
    import json

    slug = str(r.q("project") or "").strip()
    if not slug:
        return {"status": "ok", "project": "", "has_guide": False}
    pd = pdir(slug, "book")
    jp = pd / "references" / "editing_style.json"
    if jp.is_file():
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data["has_guide"] = True
                return data
        except Exception as e:
            log.debug("failed reading editing_style.json: %s", e)
    return {"status": "ok", "project": slug, "has_guide": False}


@route("GET", "/api/v2_code_drawn_templates")
def _v2_code_drawn_templates_get(r: Request):
    """List available deterministic 60 fps code-drawn title card and explainer templates."""
    import code_drawn_templates
    return {"status": "ok", "templates": code_drawn_templates.CODE_DRAWN_TEMPLATES}


@route("GET", "/api/v2_early_prompt_audit")
def _v2_early_prompt_audit_get(r: Request):
    """Return persisted early-stage prompt continuity audit reports for Steps 05, 06, 07, 08, 09, 12 and 14."""
    from studio_app import early_prompt_audit

    slug = str(r.q("project") or "").strip()
    if not slug:
        return {"status": "ok", "project": "", "steps": {}, "updated_at": 0.0}
    pd = pdir(slug, "book")
    data = early_prompt_audit.load_reports(pd)
    return {"status": "ok", "project": slug, **data}


@route("GET", "/api/v2_render_job")
def _v2_render_job_get(r: Request):
    """Poll status/result of an async background render job submitted with `async: true`."""
    from studio_app import render_jobs

    jid = str(r.q("id") or "").strip()
    if not jid:
        return {"status": "ok", "jobs": render_jobs.list_render_jobs()}
    rec = render_jobs.get_render_job(jid)
    if rec is None:
        raise HttpError(404, f"unknown render job: {jid}")
    return {"status": "ok", "job": rec}


@route("GET", "/api/v2_props_backdrops")
def _v2_props_backdrops_get(r: Request):
    """Step 02: List Visual Props & Dynamic Backdrops (auto-extracted from script on first load)."""
    from studio_app import props_backdrops

    slug = str(r.q("project") or "").strip()
    if not slug:
        return {"status": "ok", "project": "", "items": [], "counts": {"total": 0, "props": 0, "backdrops": 0, "with_images": 0}}
    pd = pdir(slug, "book")
    return props_backdrops.load_props_backdrops(pd, slug, auto_extract=True)




