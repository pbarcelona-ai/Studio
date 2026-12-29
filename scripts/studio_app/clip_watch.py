"""Quality assurance, level 3 for clips: what happens in a clip (Step 19) and who talks in it (Step 20).

The local vision model that also looks at the pictures (picture_qa.py) gets pictures of the whole clip in order and writes
down what happens, without being told the plan. Tried with qwen3.8:27b on 47 clips of two films, judged by eye before: of 7 with
something that appears, vanishes or becomes another thing it gave 5 as an error and 1 as a note; of 28 good ones it failed 1.
Whether the planned action happens it could not tell (it said no to half of the good clips): that is not checked, and said so.

faults: as picture_qa.py's: [{"expected", "received", "level", "fix", "avoid"}]. None: it was not watched: "not checked", never a pass.
side_of(): where the speaker is in a shot with more people, for the lip-sync. Kept in picture_checks.json.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from . import picture_qa, render_jobs
from .log import get_logger

log = get_logger("clip_watch")
PICTURES, WIDTH = 12, 640
ROOM = 16384                            # tokens: twelve pictures and the answer
_T: dict[str, Any] = {"type": "string"}
_LIST: dict[str, Any] = {"type": "array", "items": _T, "maxItems": 4}
_shape = picture_qa._shape
WATCH = ("These pictures are one film clip, in order, evenly spaced. Say only what you see. appears_from_nothing: things or people that are suddenly there and did not come "
         "in from the edge or from behind something. vanishes: gone without leaving the picture. turns_into_something_else: a thing that changes its shape, colour or number so "
         "that it is not the same thing. Empty lists when there is none. who_moves_the_mouth: who talks (looks and side), or nobody.")
WATCHED = _shape(first_picture=_T, last_picture=_T, happens=_T, things_at_start=_LIST, things_at_end=_LIST, appears_from_nothing=_LIST, vanishes=_LIST,
                 turns_into_something_else=_LIST, who_moves_the_mouth=_T)
EXPLAIN = ("Look at the pictures again. You wrote: {}\nwhy: what you see that decides it, in one short sentence. answer: \"explained\" when it can be so in a real film: the camera moved or turned, "
           "it walked, flew or was carried out of the picture, something stands in front of it, or it is a small animal or a leaf that flies by; "
           "\"impossible\" when it comes from nothing, melts away or doubles.")
EXPLAINED = _shape(why=_T, answer={"enum": ["explained", "impossible"]})


def pictures(mp4: Path, many: int = PICTURES, width: int = WIDTH) -> list[str]:
    """The clip as evenly spaced pictures, the first and the last frame among them; [] when it cannot be read."""
    ff = shutil.which("ffmpeg")
    if not ff:
        return []
    from . import clip_qc
    _secs, frames = clip_qc.video_seconds(mp4)
    if frames < 2:
        return []
    want = "+".join(f"eq(n\\,{n})" for n in sorted({round(i * (frames - 1) / (many - 1)) for i in range(many)}))
    with tempfile.TemporaryDirectory(prefix="studio-watch-", ignore_cleanup_errors=True) as td:
        r = subprocess.run([ff, "-v", "error", "-nostdin", "-i", str(mp4), "-vf", f"select='{want}',scale='min({width},iw)':-2", "-fps_mode", "passthrough", "-q:v", "3",
                            str(Path(td) / "%02d.jpg")], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        got = [base64.b64encode(p.read_bytes()).decode("ascii") for p in sorted(Path(td).glob("*.jpg"))]
    if r.returncode != 0:
        log.warning("no pictures of %s: %s", mp4.name, (r.stderr or "")[-300:])
        return []
    return got


def _ask(pd: Path, mp4: Path, key: str, text: str, shape: dict[str, Any], look: bool, *, first: tuple[str, dict[str, Any]] | None = None, many: int = PICTURES) -> dict[str, Any] | None:
    """One question about a clip, asked once for this file. first: the question and answer before it, which it goes on from."""
    st, name = mp4.stat(), f"{picture_qa._rel(pd, mp4)}#{key}"
    mark, ask = f"{st.st_size}-{st.st_mtime_ns}", picture_qa._hash(text, shape, many)
    old = picture_qa._load(pd)["seen"].get(name) or {}
    if old.get("mark") == mark and old.get("ask") == ask:
        saw: dict[str, Any] = old["saw"]
        return saw
    if not look:
        return None
    render_jobs.check_cancelled()
    render_jobs.check_paused()
    pics = pictures(mp4, many)
    if not pics:
        return None
    before = [{"role": "user", "content": first[0], "images": pics}, {"role": "assistant", "content": json.dumps(first[1], ensure_ascii=False)}] if first else None
    got = picture_qa._chat(text, shape, [] if before else pics, most=900, timeout=240.0, before=before, room=ROOM, what="Watching a clip")
    if got is None:
        return None
    picture_qa._put(pd, "seen", name, {"mark": mark, "ask": ask, "model": got[1], "saw": got[0]})
    return got[0]


def _said(items: Any) -> list[str]:
    """The entries that name something: a model also writes "none" or an empty text into a list."""
    return [s for s in (" ".join(str(x).split()).strip(" .") for x in items or []) if s and not re.match(r"(?i)(?:none|nothing|no|n/a|empty)\b", s)]


def watched(pd: Path, mp4: Path, look: bool = True) -> dict[str, Any] | None:
    return _ask(pd, mp4, "clip", WATCH, WATCHED, look)


def faults(pd: Path, mp4: Path, look: bool = True) -> list[picture_qa.Fault] | None:
    """A Step 19 clip: nothing comes from nowhere, vanishes or becomes another thing."""
    s = watched(pd, mp4, look)
    if s is None:
        return None
    out: list[picture_qa.Fault] = []
    for key, expected, received, fix in (("appears_from_nothing", "nothing appears out of nowhere", "{} appears out of nowhere", "Nothing new appears during the shot."),
                                         ("vanishes", "nothing vanishes", "{} vanishes", "Everything seen at the start stays to the end."),
                                         ("turns_into_something_else", "everything keeps its shape and colour", "changed into something else: {}", "Every thing keeps its shape, colour and number.")):
        if names := _said(s.get(key)):
            said = received.format(", ".join(names))
            sure: dict[str, Any] | None = {"answer": "impossible"}
            if key != "turns_into_something_else":              # what comes and goes may be the camera, or a bird
                sure = _ask(pd, mp4, key, EXPLAIN.format(said), EXPLAINED, look, first=(WATCH, s))
            if sure is None:
                return None
            out.append(picture_qa._fault(expected, said, fix, "", "error" if sure.get("answer") == "impossible" else "note"))
    return out


# ---------------------------------------------------------------- who talks, and where they are
def _who(cast: list[dict[str, str]]) -> str:
    return "; ".join(f"{c['name']}: {' '.join((c.get('told') or c.get('card') or '').split())[:160]}" for c in cast)


def side_of(pd: Path, clip: Path, speaker: str, cast: list[dict[str, str]], look: bool = True) -> str | None:
    """Where the speaker's face is: "left", "center", "right", "away" (no mouth to be seen) or "unsure"; None when it was not looked at."""
    d = _ask(pd, clip, f"side:{speaker.lower()}", f"These pictures are one film clip, in order. The people: {_who(cast)}.\nFor each of them: where (left, center or right third of the "
             "picture for most of the clip; \"moves\" when it changes sides; \"not there\") and mouth (\"seen\", or \"hidden\" when the face is turned away, covered or outside the picture).",
             _shape(people={"type": "array", "maxItems": max(1, len(cast)), "items": _shape(name={"enum": [c["name"] for c in cast]}, where={"enum": ["left", "center", "right", "moves", "not there"]},
                                                                                         mouth={"enum": ["seen", "hidden"]})}), look, many=4)
    if d is None:
        return None
    of = {str(p.get("name")): p for p in d.get("people") or [] if isinstance(p, dict)}
    me = of.get(speaker)
    if not me or me.get("where") not in ("left", "center", "right"):
        return "unsure"
    if me.get("mouth") != "seen":
        return "away"
    if any(p.get("where") == me["where"] for n, p in of.items() if n != speaker):      # both on one side: the crop would hold two mouths
        return "unsure"
    return str(me["where"])


def who_talks(pd: Path, clip: Path, cast: list[dict[str, str]], look: bool = True) -> str | None:
    """The one whose mouth moves: a name, "nobody" or "unsure"; None when it was not watched. Read from what was written down of the
    whole clip: asked outright for a name, the model said "nobody" of every clip."""
    s = watched(pd, clip, look)
    if s is None:
        return None
    text = str(s.get("who_moves_the_mouth") or "").replace("_", " ")
    if not _said([text]) or re.search(r"(?i)\bnobody|\bno[- ]one\b", text):
        return "nobody"
    if picture_qa._GROWN.search(text) and picture_qa._YOUNG.search(text):
        return "unsure"                                     # two are named
    fits = [c["name"] for c in cast if picture_qa._fits({"who": text}, f"{c.get('told') or ''} {c.get('card') or ''}")]
    return fits[0] if len(fits) == 1 else "unsure"
