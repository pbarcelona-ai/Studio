"""The model that audits each step: picked under the step's model pull-down, kept in the project.

A pick is kept with the project's other step picks (<project>/steps/03_hardware/step_models.json) under "<step>audit",
as Step 18's edit model is under "18edit", and saved through POST /api/v2_step_models. No pick (or "auto") is the local
writer, bookkit.default_local_model(). Only models on this computer are offered: an audit never sends the story away.

GET /api/v2_audit_models?project=<slug>   {auto, models: [{id, label}], steps: {"5": {ai, pick}, ...}, reason, review}

using(pd, step) makes a step's pick the current one for the audit running in this thread. The AI checks of an audit run
in thread pools through audit_log.map_in_run, which copies the context, so they see it too.
"""
from __future__ import annotations

import contextvars
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from layout import project_dir as pdir

from . import step_numbers
from .api import Request, route

log = logging.getLogger("studio.audit_models")

# The steps whose audit always asks a model. The others are checked by Studio's own rules (step_standards.py and the word
# checks of prompt_review.py); a model picked for one of them also reads what the step saved (audit_ai_review.py).
AI_STEPS = frozenset({step_numbers.COVERAGE, step_numbers.SCOPE, step_numbers.OUTLINE, step_numbers.SCREENPLAY,
                      step_numbers.CONTINUITY, step_numbers.SHOTS, step_numbers.KEYFRAMES})

_current: contextvars.ContextVar[str] = contextvars.ContextVar("studio_audit_model", default="")


def key(step: int) -> str:
    """The name a step's audit pick is kept under in step_models.json."""
    return f"{int(step)}audit"


def _picks(pd: Path) -> dict[str, str]:
    import step_layout
    try:
        doc = json.loads((step_layout.project_path(pd) / "step_models.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    return {str(k): str(v or "").strip() for k, v in doc.items()}


def pick(pd: Path, step: int) -> str:
    """The model picked to audit this step in this project; "" for the automatic one."""
    got = _picks(pd).get(key(step), "")
    return "" if got == "auto" else got


def current() -> str:
    """The model picked for the audit running now; "" for the automatic one."""
    return _current.get()


@contextmanager
def using(pd: Path, step: int) -> Iterator[str]:
    """Audit with the step's pick until the block ends."""
    chosen = pick(pd, step)
    token = _current.set(chosen)
    try:
        yield chosen
    finally:
        _current.reset(token)


@route("GET", "/api/v2_audit_models")
def _v2_audit_models(r: Request) -> dict[str, Any]:
    import bookkit

    from .llm import local_llm_status
    slug = str(r.q("project") or "").strip()
    picks = _picks(pdir(slug, "book")) if slug else {}
    status = local_llm_status()
    steps = {}
    for n in range(1, step_numbers.LAST + 1):
        got = picks.get(key(n), "")
        steps[str(n)] = {"ai": n in AI_STEPS, "pick": "" if got == "auto" else got}
    return {"auto": bookkit.default_local_model(), "review": True, "steps": steps, "reason": str(status.get("reason") or ""),
            "models": [{"id": m, "label": m.split("/", 1)[-1] + (" (KoboldCpp)" if m.startswith("koboldcpp/") else "")}
                       for m in status.get("models") or []]}
