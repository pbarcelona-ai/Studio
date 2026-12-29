"""The line for the graphics card on the page (scripts/gpu_line.py): what runs, what waits, and the warning.

GET  /api/v2_gpu_line                       {"rows": [{id, what, state, seconds, job, stop, can_stop}], "used", "total", "holds", "warning"}
POST /api/v2_gpu_line {id, action}          action: stop (out of the line, its job ends) or ahead (it is next); the same view and "said"
"""
from __future__ import annotations

from typing import Any

import gpu_line

from .api import Request, route
from .common import PlanError


@route("GET", "/api/v2_gpu_line")
def _get(_r: Request) -> dict[str, Any]:
    return gpu_line.view()


@route("POST", "/api/v2_gpu_line")
def _post(r: Request) -> dict[str, Any]:
    do = {"stop": gpu_line.stop, "ahead": gpu_line.move_ahead}.get(str(r.body.get("action") or ""))
    if do is None:
        raise PlanError("action: stop or ahead")
    said = do(str(r.body.get("id") or ""))
    return {**gpu_line.view(), "said": said}
