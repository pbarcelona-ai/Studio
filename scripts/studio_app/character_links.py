"""Step 11: each character's id and the link the user can set between two of them (cast_ids).

GET  /api/character_links?project=                       {characters: [{id, name, link}]}
POST /api/character_links {project, character, target}   target "" takes the link away
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import cast_ids
from layout import project_dir

from .api import Request, route
from .common import PlanError


def _pd(slug: str) -> Path:
    try:
        pd = project_dir(slug, "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not slug or not pd.is_dir():
        raise PlanError("pick a project first")
    return pd


@route("GET", "/api/character_links")
def _links(r: Request) -> dict[str, Any]:
    return {"characters": cast_ids.table(_pd(r.q("project").strip()))}


@route("POST", "/api/character_links")
def _link(r: Request) -> dict[str, Any]:
    pd = _pd(str(r.body.get("project") or "").strip())
    try:
        cast_ids.set_link(pd, str(r.body.get("character") or ""), str(r.body.get("target") or ""))
    except ValueError as e:
        raise PlanError(str(e)) from e
    return {"status": "ok", "characters": cast_ids.table(pd)}
