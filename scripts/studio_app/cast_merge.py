"""One character per person, across the cast files and the shot list.

A screenplay names the same person in several ways: a role title ("CAPTAIN TOMMY", "SECURITY OFFICER KIBBLE"), a
bracket note ("KIBBLE (SHRINKING TO TOY)") or an off-screen cue ("DAD (OFFSTAGE)", "MOM (HEARD ONLY)"). Studio made a
cast file, a turnaround and a face for each: Tommy and Judah had 19 cast files for 5 characters, Kibble (a 12-inch toy)
was drawn as an adult soldier from the sentence "He pulls out KIBBLE, an adult soldier action figure", and Dad, who
never appears, got a turnaround. The continuity book (Step 09) holds the real cast; this makes every later step use it:

- cast files that are another name of a book character are moved to steps/11_cast/characters/_merged/ (kept);
- the shot list's character names become the book's names, and off-screen cues leave the shot (they are not drawn).

A costume (the captain's uniform) is the character's wardrobe for those scenes, not another character. Pictures and
clips already made are not touched; Step 12 and Step 18 draw from the merged cast the next time they run.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import character_tokens
import shot_list
from bookkit import SLUG_RE
from layout import project_dir

from .api import Request, route
from .common import PlanError

log = logging.getLogger(__name__)


def run(slug: str, pd: Path | None = None) -> dict[str, Any]:
    """Merge the project's cast variants and the shot list's names. Safe to repeat: a second run changes nothing."""
    pd = pd or project_dir(slug, "book")
    report: dict[str, Any] = {"moved": [], "shot_names_changed": 0}
    report["moved"] = character_tokens.merge_cast_variants(slug).get("moved") or []
    import cast_lock
    report["stale_locks"] = cast_lock.stale_locks(pd)       # looks locked from an older cast description: not used
    p = shot_list.path(pd)
    if p.is_file():
        import json
        try:
            before = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            log.warning("cast merge: the shot list of %s is unreadable: %s", slug, e)
            return report
        if isinstance(before, dict) and before.get("scenes"):
            old = [list(sh.get("characters") or []) for sc in before.get("scenes") or [] for sh in sc.get("shots") or []]
            after = shot_list.cast_names_merged(pd, json.loads(json.dumps(before)))
            new = [list(sh.get("characters") or []) for sc in after.get("scenes") or [] for sh in sc.get("shots") or []]
            changed = sum(1 for a, b in zip(old, new) if a != b)
            if changed:
                shot_list.save(pd, after)
            report["shot_names_changed"] = changed
    return report


@route("POST", "/api/v2_cast_merge")
def _merge(r: Request) -> dict[str, Any]:
    """Step 11: one cast file per person and the book's names in the shot list (see the module notes)."""
    slug = str(r.body.get("project") or "").strip()
    if not slug or not SLUG_RE.match(slug) or not project_dir(slug, "book").is_dir():
        raise PlanError("unknown project")
    rep = run(slug)
    return {"status": "ok", **rep}
