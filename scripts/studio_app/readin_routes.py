"""READ IT IN for the page (milestone M3): start the job, show its results (screenplay, coverage, beat sheet, treatment, crew notes) and export.

POST /api/read_it_in {project, engine, claude_model, force}   start scripts/read_it_in.py as a background job (the job log shows the progress)
GET  /api/readin?project=                                    {progress, summary, coverage, development, plan, beats, treatment, critique, script, exports}
POST /api/readin_export {project, formats: [pdf, fountain, docx, fdx, notes]}   write projects/books/<book>/exports/ and list the downloads
POST /api/readin_import {project, file}                       import screenplay from .fdx or .fountain file
  file: {name: str, content_base64: str}
"""
from __future__ import annotations

import base64
import json
import tempfile
from pathlib import Path

import read_it_in
import screenplay_export
import screenplay_import
from layout import project_dir

from . import step_numbers
from .api import Request, route
from .common import PlanError
from .log import get_logger
from .jobs import JOB
from .steps import engine_args, requested_engine

log = get_logger(__name__)


def _book(slug: str) -> Path:
    try:
        d = project_dir(str(slug or ""), "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not d.is_dir():
        raise PlanError("pick a book first")
    return d


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def exports_of(d: Path) -> list[dict]:
    ex = d / "exports"
    names = ["screenplay.pdf", "screenplay.fountain", "screenplay.docx", "screenplay.fdx", "readin_notes.pdf"]
    return [{"name": n, "url": f"/download/{d.name}/exports/{n}", "bytes": (ex / n).stat().st_size} for n in names if (ex / n).is_file()]


def readin_step(body: dict) -> dict:
    slug = str(body.get("project") or "")
    _book(slug)
    engine = requested_engine(body)
    argv = ["python3", "read_it_in.py", slug] + (["--engine", "fake"] if engine == "fake" else engine_args(body))
    if body.get("force"):
        argv.append("--force")
    raw_min = body.get("minutes") if body.get("minutes") is not None else body.get("target_minutes")
    if raw_min is not None:
        try:
            tm = float(raw_min)
            if 0.5 <= tm <= 600:
                argv.extend(["--minutes", str(round(tm, 1))])
        except (TypeError, ValueError):
            pass
    return {"label": "Read it in: from the sources to a shooting script", "argv": argv, "env": {}}


@route("POST", "/api/read_it_in")
def _start(r: Request):
    step = readin_step(r.body)
    ahead = JOB.start([step], r.body, queue=bool(r.body.get("queue")))
    return {"started": ahead == 0, "ahead": ahead}


@route("GET", "/api/readin")
def _get(r: Request):
    try:
        d = _book(r.q("project"))
    except PlanError:                                         # not a book (an imported one, or none yet): nothing to show
        return {"progress": None, "summary": None, "coverage": None, "development": None, "plan": None, "beats": None, "treatment": "",
                "critique": [], "script": "", "exports": []}
    rd = read_it_in.folder(d)
    sp = _read(rd / "screenplay.json") or {}
    script = read_it_in.script_text(sp["scenes"]) if sp.get("scenes") else ""
    treatment = (rd / "treatment.md").read_text(encoding="utf-8") if (rd / "treatment.md").is_file() else ""
    return {"progress": _read(rd / "progress.json"), "summary": _read(rd / "summary.json"), "coverage": _read(rd / "coverage.json"),
            "development": _read(rd / "development.json"), "plan": _read(rd / "plan.json"), "beats": _read(rd / "beats.json"),
            "treatment": treatment, "critique": _read(rd / "critique.json") or [], "script": script, "exports": exports_of(d)}


@route("POST", "/api/readin_export")
def _export(r: Request):
    d = _book(str(r.body.get("project") or ""))
    formats = r.body.get("formats") or list(screenplay_export.FORMATS)
    if not isinstance(formats, list) or not all(f in screenplay_export.FORMATS for f in formats):
        raise PlanError(f"formats must be some of {', '.join(screenplay_export.FORMATS)}")
    try:
        screenplay_export.export(d, tuple(formats))
    except ValueError as e:
        raise PlanError(str(e)) from e
    return {"exports": exports_of(d)}


MAX_IMPORT_SIZE = 10 * 1024 * 1024  # 10 MB


_SCREENPLAY_IMPORT_EXTS = (".fdx", ".fountain", ".fntn", ".trelby")


@route("GET", "/api/readin_import_files")
def _import_files(r: Request):
    """List .fdx/.fountain/.trelby files available for Step 08 Import, prioritizing the Step 08 folder (steps/08_script/) first."""
    import layout

    slug = str(r.q("project") or "").strip()
    d = _book(slug)
    found: list[dict] = []
    seen: set[str] = set()

    def _scan(folder: Path, location: str, rel_prefix: str) -> None:
        if not folder.is_dir():
            return
        for p in sorted(folder.iterdir()):
            if not p.is_file() or p.suffix.lower() not in _SCREENPLAY_IMPORT_EXTS:
                continue
            rp = f"{rel_prefix}/{p.name}" if rel_prefix else p.name
            if rp in seen:
                continue
            seen.add(rp)
            found.append({
                "name": p.name,
                "rel_path": rp,
                "location": location,
                "bytes": p.stat().st_size,
            })

    # Priority 1: the Step 08 folder, steps/08_script/ (matches Manual)
    sp = step_numbers.folder_name(step_numbers.SCREENPLAY)
    _scan(d / "steps" / sp, f"steps/{sp}/", f"steps/{sp}")
    # Priority 2: project exports/ and screenplay/
    _scan(d / "exports", "exports/", "exports")
    _scan(d / "screenplay", "screenplay/", "screenplay")
    # Priority 3: workspace books/
    _scan(layout.studio_paths.BOOKS, "books/", "books")
    return {"files": found}


@route("POST", "/api/readin_import")
def _import(r: Request):
    import layout

    d = _book(str(r.body.get("project") or ""))
    local_path = str(r.body.get("local_path") or "").strip()
    if local_path:
        norm = local_path.replace("\\", "/").lstrip("/")
        if norm.startswith("books/"):
            base_dir = layout.studio_paths.BOOKS.resolve()
            cand = layout.studio_paths.from_rel(norm).resolve()
        else:
            base_dir = d.resolve()
            cand = (d / norm).resolve()
        try:
            cand.relative_to(base_dir)
        except ValueError:
            raise PlanError("invalid local_path") from None
        if not cand.is_file() or cand.suffix.lower() not in _SCREENPLAY_IMPORT_EXTS:
            raise PlanError(f"screenplay file not found: {local_path}")
        suffix = cand.suffix.lower()
        if suffix == ".fdx":
            result = screenplay_import.import_fdx(d, cand)
        elif suffix == ".trelby":
            result = screenplay_import.import_trelby(d, cand)
        else:
            result = screenplay_import.import_fountain(d, cand)
        if result.get("errors"):
            raise PlanError("import completed with errors")
        import adaptation

        beat_sync = result.get("beat_sync") or adaptation.sync_beats_from_screenplay(d)
        return {**result, "beat_sync": beat_sync, "source_file": cand.name}

    file_data = r.body.get("file")
    if not file_data or not isinstance(file_data, dict):
        raise PlanError("file object required with 'name' and 'content_base64'")
    name = file_data.get("name", "")
    content_b64 = file_data.get("content_base64", "")
    if not name or not content_b64:
        raise PlanError("file must have 'name' and 'content_base64'")

    # Decode with size limit
    try:
        content = base64.b64decode(content_b64, validate=True)
    except Exception as e:
        raise PlanError("invalid base64 content") from e

    if len(content) > MAX_IMPORT_SIZE:
        raise PlanError(f"file too large (max {MAX_IMPORT_SIZE // (1024*1024)} MB)")

    suffix = Path(name).suffix.lower()
    if suffix not in (".fdx", ".fountain", ".fntn", ".trelby"):
        raise PlanError("supported formats: .fdx, .fountain, .trelby")

    # Basic content validation
    if suffix == ".fdx" and not (content.lstrip().startswith(b"<?xml") or b"<FinalDraft" in content[:512]):
        raise PlanError("invalid .fdx file: missing XML / FinalDraft header")

    safe_orig = "".join(c if (c.isalnum() or c in "._- ") else "_" for c in Path(name).name).strip() or f"screenplay{suffix}"
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / safe_orig
        tmp_path.write_bytes(content)
        if suffix == ".fdx":
            result = screenplay_import.import_fdx(d, tmp_path)
        elif suffix == ".trelby":
            result = screenplay_import.import_trelby(d, tmp_path)
        else:
            result = screenplay_import.import_fountain(d, tmp_path)

    if result.get("errors"):
        raise PlanError("import completed with errors")
    import adaptation

    beat_sync = result.get("beat_sync") or adaptation.sync_beats_from_screenplay(d)
    return {**result, "beat_sync": beat_sync}


@route("POST", "/api/v2_scope_save")
def _v2_scope_save(r: Request):
    """Persist Step 06 Format & Runtime Scope settings across production.json, global_params.json, and adaptation.json."""
    import json

    import adaptation
    import production

    from .projects import save_global_params

    slug = str(r.body.get("project") or "").strip()
    d = _book(slug)

    raw_min = r.body.get("target_minutes")
    aspect = str(r.body.get("aspect") or "").strip()
    clip_sec = r.body.get("clip_sec")
    scope_mode = str(r.body.get("scope_mode") or "").strip()

    prod = production.load(d)
    saved_min: float | None = None
    if raw_min is not None:
        try:
            tm = float(raw_min)
            if tm > 0:
                saved_min = max(0.5, min(600.0, round(tm, 1)))
                prod["target_minutes"] = saved_min
        except (TypeError, ValueError):
            pass
    if aspect and aspect in production.ASPECTS:
        prod["aspect"] = aspect
    for key in ("story_format", "story_genre", "story_tone"):
        val = str(r.body.get(key) or "").strip()
        if val:
            prod[key] = val[:80]
    production.save(d, prod)

    # Step 06 "Chain consecutive shots" (film_format.json): framing cuts never chain (bookkit.apply_film_format).
    if isinstance(r.body.get("chain"), bool):
        import bookkit
        try:
            bookkit.apply_film_format(d, chain=bool(r.body["chain"]))
        except (OSError, ValueError) as e:
            log.debug("film format chain save failed: %s", e)

    if saved_min is not None:
        save_global_params(slug, None, None, target_minutes=saved_min)

    ap = adaptation.adapt_dir(d) / "adaptation.json"
    if ap.is_file():
        try:
            plan = json.loads(ap.read_text(encoding="utf-8"))
            if isinstance(plan, dict):
                if saved_min is not None:
                    plan["runtime_minutes"] = saved_min
                if aspect:
                    plan["aspect"] = aspect
                if clip_sec is not None:
                    try:
                        cs = int(clip_sec)
                        if cs > 0:
                            plan["clip_seconds"] = cs
                    except (TypeError, ValueError):
                        pass
                if scope_mode:
                    plan["scope_mode"] = scope_mode
                ap.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            pass

    import film_settings
    if clip_sec is not None and film_settings.store_file(d):
        try:
            film_settings.put(d, "film.clip_seconds", clip_sec)
        except film_settings.SettingError as e:
            log.warning("clip length not kept: %s", e)

    return {
        "ok": True,
        "target_minutes": prod.get("target_minutes"),
        "aspect": prod.get("aspect"),
        "story_format": prod.get("story_format"),
        "story_genre": prod.get("story_genre"),
        "story_tone": prod.get("story_tone"),
    }
