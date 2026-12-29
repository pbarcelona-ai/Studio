"""Quality assurance for lip-sync (Step 20): does the mouth match the line, and does the right one speak?

SyncNet (engine_workers/lipsync_score.py) compares a mouth's movements with the sound. Measured on six real faces with 3 s of
speech: their own line 3.8 to 7.5 (one restless face 0.9), a wrong or reversed line 0.9 to 2.6; a line moved by 0.4 s is found to
the frame. With 2 s and less wrong lines score up to 5.8: not judged. It learnt from real faces. Two animated ones after their
lip-sync: 4.4 (another line 1.8, before the lip-sync 0.6) and 1.9. So a clear match counts in every look, but a low score in a
drawn, animated or puppet film says nothing: there it is "not checked" and yours to look at.

faults: as picture_qa.py's. None: not checked (not installed, no clear face, a line too short, a look it does not know).
Kept in picture_checks.json, so that a clip is scored once.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import engines, picture_qa
from .common import PlanError
from .log import get_logger

log = get_logger("lip_check")

ENGINE = "syncnet"
CLEAR, LOW = 3.0, 1.2                   # the score of a sure match; below the second, in LONG frames, no face said the line it heard
LATE = 5                                # frames of 1/25 s: 0.2 s is seen by everyone
FACE, SHORTEST, LONG = 100, 3.0, 125    # pixels of a face, seconds of a line: smaller and shorter ones are not told apart
LIVE = ("Live-Action & Film",)          # the looks (their category) with faces such as those it learnt from


def knows(look: str) -> bool:
    """Was the scorer made for faces such as this look's? Only live-action ones."""
    import character_types_registry
    return str((character_types_registry.get_style(look) or {}).get("category") or "") in LIVE


def scores(pd: Path, clips: list[tuple[Path, Path]], look: bool = True) -> list[list[dict[str, Any]] | None]:
    """The faces of each clip, from left to right, with their scores for its line. None: not scored."""
    known = picture_qa._load(pd)["seen"]
    out: list[list[dict[str, Any]] | None] = []
    todo: list[tuple[int, str, str]] = []
    for n, (mp4, wav) in enumerate(clips):
        a, b = mp4.stat(), wav.stat()
        key, mark = f"{picture_qa._rel(pd, mp4)}#lips", f"{a.st_size}-{a.st_mtime_ns}-{wav.name}-{b.st_size}-{b.st_mtime_ns}"
        old = known.get(key) or {}
        out.append(old["saw"] if old.get("mark") == mark else None)
        if old.get("mark") != mark:
            todo.append((n, key, mark))
    if not todo or not look or not engines.ready(ENGINE):
        return out
    from . import lipsync_router
    items = [{"video": str(clips[n][0]), "wav": str(clips[n][1]), "seconds": round(lipsync_router.media_seconds(clips[n][1]), 2)} for n, _k, _m in todo]
    try:
        got = engines.measure(ENGINE, items)
    except (PlanError, OSError) as e:                       # no score is "not checked", not the end of the other checks
        log.warning("lip-sync not checked: %s", e)
        return out
    for (n, key, mark), r in zip(todo, got):
        if r.get("ok"):
            out[n] = r["faces"]
            picture_qa._put(pd, "seen", key, {"mark": mark, "model": ENGINE, "saw": r["faces"]})
    return out


def faults(faces: list[dict[str, Any]] | None, seconds: float, speaker: str, side: str, known_look: bool) -> list[picture_qa.Fault] | None:
    """What the scores of one clip say. side: where the speaker is, "" when nobody else is in the shot."""
    good = [f for f in faces or [] if f["size"] >= FACE and f["frames"] >= 70]
    if not good or seconds < SHORTEST:
        return None
    best = max(good, key=lambda f: f["score"])
    if best["score"] >= CLEAR:
        out = []
        if side in ("left", "right") and len(good) > 1 and _side(best["x"]) not in (side, "center"):
            out.append(picture_qa._fault(f"{speaker} says the line", f"the one on the {_side(best['x'])} moves the mouth to it"))
        if abs(best["offset"]) > LATE:
            out.append(picture_qa._fault("the line and the mouth together", f"the line comes {abs(best['offset']) / 25:.1f} s too {'late' if best['offset'] > 0 else 'early'}"))
        return out
    if known_look and best["score"] < LOW and best["frames"] >= LONG:
        return [picture_qa._fault("a mouth that says the line", f"a mouth that does not match it (score {best['score']:.1f}; a match has 3 or more)")]
    return None


def _side(x: float) -> str:
    return "left" if x < 0.45 else "right" if x > 0.55 else "center"
