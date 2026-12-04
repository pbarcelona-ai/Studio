"""Routes for each step's own folder of saved prompts, pictures and videos (see step_files.py).

GET  /api/step_files?project=&step=&kind=          the folder's files of that kind, newest first
GET  /api/step_prompt?project=&step=&name=         one saved prompt's text
POST /api/step_prompt_save {project, step, name, text}       save a prompt as <step folder>/prompts/<name>.txt
POST /api/step_media_save  {project, step, name, url | data} save a picture or video into the step's folder
POST /api/step_folder_open {project, step, kind?}            show the folder (or the step's own folder) in Explorer / Finder
GET  /api/step_fields?project=&step=                         the step's text boxes with saved text (field_memory.py)
GET  /api/step_field?project=&step=&name=                    one box's saved text and its earlier versions
POST /api/step_field_save {project, step, name, text, new_version}   save what the user typed into a box
"""
from __future__ import annotations

import base64
import binascii
from pathlib import Path
from urllib.parse import unquote, urlparse

from bookkit import SLUG_RE
from layout import project_dir

from . import field_memory, procs, step_files
from .api import Request, route
from .common import PlanError

MAX_MEDIA_BYTES = 6 * 1024 * 1024          # a data: URL must fit in one JSON request (config.MAX_JSON_BODY is 8 MB)
DATA_MIME_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
                 "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov"}


def _project(slug: object) -> tuple[str, Path]:
    s = str(slug or "").strip()
    if not SLUG_RE.match(s):
        raise PlanError("pick a project first")
    pd = project_dir(s, "book")
    if not pd.is_dir():
        raise PlanError(f"no project {s!r}")
    return s, pd


def _step(v: object) -> int:
    try:
        return step_files.check_step(v)
    except ValueError as e:
        raise PlanError(str(e)) from None


def _kind(v: object) -> str:
    try:
        return step_files.check_kind(v)
    except ValueError as e:
        raise PlanError(str(e)) from None


def _listing(slug: str, pd: Path, step: int, kind: str) -> dict:
    files = step_files.list_files(pd, step, kind)
    if kind != "prompts":
        for f in files:
            f["url"] = f"/file/{slug}/{f['rel']}"
    return {"step": step, "kind": kind, "folder": step_files.folder(pd, step, kind).relative_to(pd).as_posix(), "files": files}


@route("GET", "/api/step_files")
def _step_files(r: Request):
    slug, pd = _project(r.q("project"))
    step, kind = _step(r.q("step")), _kind(r.q("kind", "prompts"))
    if kind == "prompts":
        step_files.fill_in(pd, slug, step)                  # prompts saved before the step had this folder
    return _listing(slug, pd, step, kind)


@route("GET", "/api/step_prompt")
def _step_prompt(r: Request):
    _, pd = _project(r.q("project"))
    step = _step(r.q("step"))
    try:
        text = step_files.read_prompt(pd, step, r.q("name"))
    except ValueError as e:
        raise PlanError(str(e)) from None
    return {"name": r.q("name"), "text": text}


@route("POST", "/api/step_prompt_save")
def _step_prompt_save(r: Request):
    _, pd = _project(r.body.get("project"))
    step = _step(r.body.get("step"))
    name = str(r.body.get("name") or "").strip()
    if not name:
        raise PlanError("a name is required (the character, set, prop or shot the prompt is for)")
    path = step_files.save_prompt(pd, step, name, r.body.get("text"))
    return {"status": "ok", "saved": path.relative_to(pd).as_posix() if path else ""}


def _media_from_url(slug: str, pd: Path, url: str) -> tuple[Path, str]:
    """The file of a /file/<this project>/... picture or video the page shows."""
    path = unquote(urlparse(url).path)
    prefix = f"/file/{slug}/"
    if not path.startswith(prefix):
        raise PlanError("only this project's own pictures and videos can be saved here")
    base = pd.resolve()
    src = (base / path[len(prefix):]).resolve()
    if base not in src.parents or not src.is_file() or step_files.kind_for_ext(src.suffix) is None:
        raise PlanError("no such picture or video in this project")
    return src, src.suffix.lower()


def _media_from_data(data: str) -> tuple[bytes, str]:
    """The bytes of a data:<mime>;base64,... picture or video."""
    head, _, b64 = data.partition(",")
    mime = head[5:].split(";")[0].strip().lower() if head.startswith("data:") else ""
    if mime not in DATA_MIME_EXT or ";base64" not in head:
        raise PlanError("data must be a base64 PNG, JPEG, WebP, MP4, WebM or MOV")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise PlanError("data is not valid base64") from None
    if len(raw) > MAX_MEDIA_BYTES:
        raise PlanError("too large to send this way")
    return raw, DATA_MIME_EXT[mime]


@route("POST", "/api/step_media_save")
def _step_media_save(r: Request):
    slug, pd = _project(r.body.get("project"))
    step = _step(r.body.get("step"))
    url, data = str(r.body.get("url") or ""), str(r.body.get("data") or "")
    if url:
        src, ext = _media_from_url(slug, pd, url)
        raw: bytes | Path = src
    elif data:
        raw, ext = _media_from_data(data)
    else:
        raise PlanError("url or data is required")
    path = step_files.save_media(pd, step, r.body.get("name") or Path(urlparse(url).path).stem, raw, ext)
    kind = step_files.kind_for_ext(ext)
    return {"status": "ok", "saved": path.relative_to(pd).as_posix(), "name": path.name, "kind": kind}


@route("POST", "/api/step_folder_open")
def _step_folder_open(r: Request):
    slug, pd = _project(r.body.get("project"))
    step = _step(r.body.get("step"))
    kind = str(r.body.get("kind") or "").strip()
    if kind in ("", "prompts"):
        step_files.fill_in(pd, slug, step)            # none: the step's own folder, holding all three
    f = step_files.folder(pd, step, _kind(kind), create=True) if kind else step_files.step_dir(pd, step, create=True)
    try:
        opened = procs.open_folder(f)
    except OSError:
        opened = False
    return {"opened": bool(opened), "folder": str(f)}


@route("GET", "/api/step_fields")
def _step_fields(r: Request):
    _, pd = _project(r.q("project"))
    step = _step(r.q("step"))
    return {"step": step, "folder": step_files.folder(pd, step, field_memory.KIND).relative_to(pd).as_posix(),
            "fields": field_memory.list_fields(pd, step)}


@route("GET", "/api/step_field")
def _step_field(r: Request):
    _, pd = _project(r.q("project"))
    step = _step(r.q("step"))
    if not str(r.q("name") or "").strip():
        raise PlanError("name is required")
    return {"step": step, "field": field_memory.read_field(pd, step, r.q("name"))}


@route("POST", "/api/step_field_save")
def _step_field_save(r: Request):
    _, pd = _project(r.body.get("project"))
    step = _step(r.body.get("step"))
    text = r.body.get("text")
    if text is not None and not isinstance(text, str):
        raise PlanError("text must be a string")
    try:
        res = field_memory.save_field(pd, step, r.body.get("name"), text, new_version=bool(r.body.get("new_version")))
    except ValueError as e:
        raise PlanError(str(e)) from None
    return {"status": "ok", **res}
