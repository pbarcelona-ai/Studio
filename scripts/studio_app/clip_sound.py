"""Step 19: the sound Pika made with a shot's clip, kept as that shot's sound effects (videos/clip_sound/<shot>.wav).

POST /api/clip_sound_remove {project, shot}      stop using it

The clip itself stays silent. Step 22 plays a kept sound during its shot in place of Step 17's effects, at the Foley level. It belongs to
one take: a new clip of the shot drops it, or brings its own. Step 20 (lip-sync, upscaling) changes only the picture, so it stays.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import pipeline_engines
from .api import Request, route
from .log import get_logger

log = get_logger("clip_sound")
RATE = 48000                                                 # the mix's rate (routes_post._MIX_RATE)
FADE_S = 0.03                                                # in and out, so a cut does not click


def path(pd: Path, shot: str) -> Path:
    return pd / "videos" / "clip_sound" / f"{shot}.wav"


def there(pd: Path, shot: str) -> bool:
    f = path(pd, shot)
    return f.is_file() and f.stat().st_size > 100


def drop(pd: Path, shot: str) -> None:
    path(pd, shot).unlink(missing_ok=True)


def take(pd: Path, shot: str, clip: Path, seconds: float) -> str:
    """Keep the sound of `clip`, as long as the shot. "" or why there is none: the picture is made, so this is never an error."""
    out = path(pd, shot)
    part = out.with_name(f".{shot}_{os.getpid()}.wav")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        fades = f"afade=t=in:d={FADE_S},afade=t=out:st={max(0.0, seconds - FADE_S):.3f}:d={FADE_S}"
        pipeline_engines.ffmpeg(["-i", str(clip), "-t", f"{seconds:.3f}", "-vn", "-af", fades, "-ac", "2", "-ar", str(RATE), "-c:a", "pcm_s16le", str(part)])
        os.replace(part, out)
        return ""
    except Exception as e:  # noqa: BLE001
        log.warning("Step 19 %s: its sound could not be kept: %s", shot, e)
        drop(pd, shot)                                       # it belonged to the clip before
        return "Pika's sound could not be kept, so this shot uses Step 17's effects"
    finally:
        part.unlink(missing_ok=True)


def prompt_with_sound(prompt: str, sound: str) -> str:
    """Step 19 takes sound words out of its prompts; here the shot's own sound note (Step 13) goes back in."""
    note = " ".join(str(sound or "").split()).rstrip(". ")
    return f"{prompt.rstrip('. ')}. Sound: {note or 'only the natural sounds of this place and this action'}. No music, no voices, no narration."


def of_timeline(pd: Path, timeline: list[tuple[Path, float]]) -> dict[str, Path]:
    """The kept sounds of the clips that are in the film (a cloud take or a still of the shot has none)."""
    here = pd / "videos"
    return {clip.stem.upper(): path(pd, clip.stem) for clip, _secs in timeline
            if clip.suffix.lower() == ".mp4" and clip.parent == here and there(pd, clip.stem)}


def url(slug: str, pd: Path, shot: str) -> str:
    """The address of a shot's kept sound, "" when there is none or no clip."""
    if not there(pd, shot) or not (pd / "videos" / f"{shot}.mp4").is_file():
        return ""
    return f"/file/{slug}/videos/clip_sound/{shot}.wav?t={int(path(pd, shot).stat().st_mtime)}"


def note_of(pd: Path, shot: str) -> str:
    """What Step 13 says is heard in the shot."""
    try:
        doc = json.loads((pd / "shots" / "shotlist.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    scene, _, number = shot.rpartition("-")
    for sc in (doc.get("scenes") or []) if isinstance(doc, dict) else []:
        if isinstance(sc, dict) and str(sc.get("id") or "") == scene:
            for i, sh in enumerate(sc.get("shots") or [], 1):
                if isinstance(sh, dict) and str(sh.get("n") or i).zfill(2) == number:
                    return str(sh.get("sound") or "")
    return ""


@route("POST", "/api/clip_sound_remove")
def _remove(r: Request) -> dict[str, Any]:
    from . import clip_source
    _slug, pd, shot = clip_source.shot_of(r)
    drop(pd, shot)
    return {"status": "ok", "shot": shot}
