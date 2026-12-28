"""File, Film Settings: every setting of the film in one window (scripts/film_settings.py keeps them in its .pstudio file).

GET  /api/film_settings?project              {"file", "settings": [{key, label, step, value, default, set_by, conflict, ...}]}
POST /api/film_settings {project, key, value}        the user's choice
POST /api/film_settings {project, key, reset: true}  back to the default
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import film_settings
from bookkit import SLUG_RE
from layout import project_dir

from . import workflow_sync
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("film_settings")


def _project(slug: str) -> Path:
    if not slug or not SLUG_RE.match(slug):
        raise PlanError("open a project first")
    pd = project_dir(slug, "book")
    if not pd.is_dir() or film_settings.store_file(pd) is None:
        raise PlanError(f"{slug} has no .pstudio file: save the project first (File, Save)")
    return pd


@route("GET", "/api/film_settings")
def _film_settings(r: Request) -> dict[str, Any]:
    return film_settings.view(_project(r.q("project").strip()))


@route("POST", "/api/film_settings")
def _film_settings_save(r: Request) -> dict[str, Any]:
    slug, key = str(r.body.get("project") or "").strip(), str(r.body.get("key") or "").strip()
    pd = _project(slug)
    try:
        s = film_settings.setting(key)
        before = film_settings.value(pd, key)
        if r.body.get("reset"):
            entry = film_settings.reset(pd, key)
        elif "value" in r.body:
            entry = film_settings.put(pd, key, r.body["value"], by="user")
        else:
            raise PlanError("send a value, or reset")
    except film_settings.SettingError as e:
        raise PlanError(str(e)) from e
    if s.step and entry["value"] != before:                # the later steps that used it need a look
        try:
            workflow_sync.record_modification(pd, slug, s.step, f"{s.label} changed to {entry['value']}")
        except (OSError, ValueError) as e:
            log.warning("the steps after %s were not marked: %s", key, e)
    return {**film_settings.view(pd), "saved": key}
