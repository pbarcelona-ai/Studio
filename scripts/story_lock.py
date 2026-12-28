"""What kind of input the user gave, and whether the story is locked (#10).

Studio used to treat every input the same way: a finished screenplay went through the critique-and-revise loop and the
Step 05-08 audits auto-applied their "fixes" to it (a film's screenplay got 40), as if it were a one-line idea.

  readin/input_kind.json   {"kind": "screenplay" | "prose" | "idea", "words": N}

- screenplay: used word for word. Read it in only writes notes; nothing about the story is rewritten.
- prose (a treatment, a story, a book): adapted into a screenplay (under the input's locked facts, story_facts.py).
- idea (a line or two): Studio has to invent the story; the user approves the screenplay it writes.

The story is locked when the input is a screenplay or once the screenplay is approved: from then on the Step 05-08
audits report without changing anything, and the autopilot never applies their fixes. The user can still edit by hand
or resolve a finding themselves.
"""
from __future__ import annotations

import json
from pathlib import Path

IDEA_MAX_WORDS = 60
STORY_STEPS = (5, 6, 7, 8)


def _file(pd: Path) -> Path:
    import step_layout
    return step_layout.project_path(pd) / "readin" / "input_kind.json"


def classify(screenplay_only: bool, text: str) -> str:
    """screenplay, idea (at most IDEA_MAX_WORDS words) or prose."""
    if screenplay_only:
        return "screenplay"
    return "idea" if len(str(text or "").split()) <= IDEA_MAX_WORDS else "prose"


def record(pd: Path, kind: str, words: int) -> None:
    f = _file(pd)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"kind": kind, "words": int(words)}), encoding="utf-8")


def kind(pd: Path) -> str:
    try:
        return str((json.loads(_file(pd).read_text(encoding="utf-8")) or {}).get("kind") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def locked(pd: Path) -> bool:
    """True when the story may no longer be changed by a model: the input is a screenplay, or the user approved the
    screenplay Studio wrote."""
    if kind(pd) == "screenplay":
        return True
    import step_lock
    if 8 in step_lock.load(pd):                 # approved, and still locked after the user's own edits
        return True
    try:
        import adaptation
        import screenplay
        return bool(screenplay.status(pd, adaptation.load(pd)).get("approved"))
    except Exception:  # noqa: BLE001 - no plan or screenplay yet: nothing to lock
        return False
