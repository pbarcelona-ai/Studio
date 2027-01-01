"""POST /api/v2_units {units?}: the units Studio shows lengths in (units.py). With "units" ("metric" or "imperial") the choice
is saved for the whole of Studio; the answer is {"units": the choice}."""
from __future__ import annotations

from typing import Any

import units

from .api import Request, route
from .common import PlanError


@route("POST", "/api/v2_units")
def _units(r: Request) -> dict[str, Any]:
    want = r.body.get("units")
    if want is None:
        return {"status": "ok", "units": units.choice()}
    try:
        return {"status": "ok", "units": units.set_choice(str(want))}
    except ValueError as e:
        raise PlanError(str(e)) from None
