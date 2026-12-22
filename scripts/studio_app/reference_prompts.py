"""Image-to-prompt (and video-to-prompt) for every reference the user imports, shown in the step's reference prompt window.

Whenever a step imports a reference picture or video (a prop or backdrop photo in Step 10, a cast photo in Step 11, a
turnaround view in Step 12, a set photo in Step 13, an uploaded keyframe in Step 18, a reference video in Step 21), a
vision model looks at it and writes the prompt that would recreate it. The result is kept per step and item in
<project>/reference_prompts.json and as a text file, steps/<NN>_<id>/prompts/<name> (reference).txt, and the page shows
it in a "Reference image prompt" / "Reference video prompt" window next to the reference (web/static/js/reference_prompts.js).

Props, cast and sets already run their own image-to-text on import (set_vision_sync); their result is recorded here
as it is, with no second model call. The other imports are described in a background thread, so the upload returns at
once and the window shows "writing…" until the prompt is there. A video is described from three of its frames
(start, middle, end) put side by side.

Vision engines: a local Ollama vision model first, then Gemini (set_vision_sync's helpers). With neither, the record
says so and the window offers Regenerate once one is set up.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import step_files

log = logging.getLogger("studio.reference_prompts")

STORE = "reference_prompts.json"
VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
_LOCK = threading.Lock()
NO_ENGINE = "No local vision model answered. Start Ollama and pull a vision model (for example qwen3.8:27b), then try again."


def _key(step: int, name: str) -> str:
    return f"{int(step)}:{name}"


def _load(pd: Path) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads((pd / STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _save(pd: Path, data: dict[str, dict[str, Any]]) -> None:
    tmp = pd / (STORE + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, pd / STORE)


def media_of(path: Path) -> str:
    return "video" if path.suffix.lower() in VIDEO_EXTS else "image"


def text_file_name(name: str) -> str:
    """The prompt file's name (without .txt) next to the item's own prompt: 'The Panther (reference)'."""
    return f"{name} (reference)"


def record(pd: Path, step: int, name: str, *, source: Path | str, prompt: str = "", engine: str = "",
           error: str = "", status: str = "", edited: bool = False) -> dict[str, Any]:
    """Store one reference prompt (and write its text file when there is a prompt). Returns the stored record."""
    step = step_files.check_step(step)
    name = str(name or "").strip()
    if not name:
        raise ValueError("a name is required")
    src = Path(source)
    try:
        rel = src.resolve().relative_to(pd.resolve()).as_posix() if src.is_absolute() else src.as_posix()
    except ValueError:
        rel = src.name
    prompt = str(prompt or "").strip()
    rec = {
        "step": step, "name": name, "media": media_of(src), "source": rel,
        "prompt": prompt, "engine": str(engine or ""), "error": str(error or ""),
        "status": status or ("ready" if prompt else "failed"), "edited": bool(edited),
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _LOCK:
        data = _load(pd)
        data[_key(step, name)] = rec
        _save(pd, data)
    if prompt:
        step_files.save_prompt(pd, step, text_file_name(name), prompt)
    return rec


def get(pd: Path, step: int, name: str) -> dict[str, Any] | None:
    return _load(pd).get(_key(step_files.check_step(step), str(name or "").strip()))


def list_step(pd: Path, step: int) -> list[dict[str, Any]]:
    step = step_files.check_step(step)
    return [v for v in _load(pd).values() if v.get("step") == step]


def remove(pd: Path, step: int, name: str) -> bool:
    """Forget an item's reference prompt (its reference was deleted). The text file goes too."""
    k = _key(step_files.check_step(step), str(name or "").strip())
    with _LOCK:
        data = _load(pd)
        if k not in data:
            return False
        del data[k]
        _save(pd, data)
    step_files.remove_prompt(pd, step, text_file_name(name))
    return True


# ---- the vision call
def _instruction(subject: str, purpose: str, media: str) -> str:
    about = f" of {subject}" if subject else ""
    use = f" It is used as the reference for {purpose}." if purpose else ""
    if media == "video":
        return (
            f"These are three frames (start, middle, end, left to right) of a reference video{about}.{use} "
            "Write ONE detailed text-to-video prompt that would recreate this clip: the subject and how it looks, the setting, "
            "what moves and how between the frames, the camera movement and framing, the pacing, the lighting, the colour "
            "palette and the visual style. Describe only what the frames show; do not invent story or dialogue. "
            'Reply ONLY with JSON: {"prompt": "..."}'
        )
    return (
        f"Look at this reference picture{about}.{use} Write ONE detailed text-to-image prompt that would recreate exactly what "
        "is visible: the subject and its shape, colours, materials and clothing, the setting, the composition and camera "
        "angle, the lens feel, the lighting and the visual style. Describe only what you can see. "
        'Reply ONLY with JSON: {"prompt": "..."}'
    )


def _find_ffmpeg() -> str:
    import export_film
    return export_film.find_ffmpeg()


def video_contact_sheet(video: Path, out_png: Path) -> Path:
    """Three frames of the clip (15 %, 50 %, 85 % of its length) side by side in one picture."""
    from PIL import Image

    import export_film

    ffmpeg = _find_ffmpeg()
    try:
        seconds = float(export_film.probe(ffmpeg, video).get("seconds") or 0) or 3.0
    except Exception:
        seconds = 3.0
    frames = []
    with tempfile.TemporaryDirectory() as td:
        for i, frac in enumerate((0.15, 0.5, 0.85)):
            fp = Path(td) / f"f{i}.png"
            subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-ss", f"{seconds * frac:.2f}", "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=512:-2", str(fp)],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
            if fp.is_file() and fp.stat().st_size > 0:
                with Image.open(fp) as im:
                    frames.append(im.convert("RGB").copy())
    if not frames:
        raise RuntimeError(f"could not read any frame of {video.name}")
    h = max(f.height for f in frames)
    sheet = Image.new("RGB", (sum(f.width for f in frames) + 8 * (len(frames) - 1), h), (0, 0, 0))
    x = 0
    for f in frames:
        sheet.paste(f, (x, 0))
        x += f.width + 8
    sheet.save(out_png, "PNG")
    return out_png


def describe(media_path: Path, *, subject: str = "", purpose: str = "", timeout: float = 60.0) -> dict[str, Any]:
    """{ok, prompt, engine, error}: the prompt a vision model writes for this picture or video. Never raises."""
    from studio_app import set_vision_sync as svs

    media = media_of(media_path)
    if not media_path.is_file():
        return {"ok": False, "prompt": "", "engine": "", "error": f"{media_path.name} is missing"}
    tmp_png: Path | None = None
    try:
        image = media_path
        if media == "video":
            fd, name = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            tmp_png = Path(name)
            image = video_contact_sheet(media_path, tmp_png)
        text = _instruction(subject, purpose, media)
        parsed, engine = svs._call_ollama_vision_json(text, image, timeout=timeout)
        if not str(parsed.get("prompt") or "").strip():
            parsed, engine = svs._call_gemini_vision_json(text, image, timeout=timeout)
        from studio_app import reference_clean
        prompt = reference_clean.strip_franchise(str(parsed.get("prompt") or "").strip())   # no "Enterprise", "LCARS" (#7)
        if not prompt:
            return {"ok": False, "prompt": "", "engine": engine or "", "error": NO_ENGINE}
        return {"ok": True, "prompt": prompt, "engine": engine, "error": ""}
    except Exception as e:                                           # a broken file or a missing ffmpeg: say so in the window
        log.warning("reference prompt for %s failed: %s", media_path, e)
        return {"ok": False, "prompt": "", "engine": "", "error": str(e)[:300]}
    finally:
        if tmp_png is not None:
            tmp_png.unlink(missing_ok=True)


def _failed(pd: Path, step: int, name: str, source: Path, error: str) -> dict[str, Any]:
    """Store a failure without losing the prompt the item already had: it stays, with the error beside it."""
    prev = get(pd, step, name) or {}
    return record(pd, step, name, source=source, prompt=str(prev.get("prompt") or ""), engine=str(prev.get("engine") or ""),
                  error=error, edited=bool(prev.get("edited")))


def generate(pd: Path, step: int, name: str, source: Path, *, subject: str = "", purpose: str = "") -> dict[str, Any]:
    """Describe the reference now and store the result (used by Regenerate and by the background thread)."""
    res = describe(source, subject=subject or name, purpose=purpose)
    if not res["ok"]:
        return _failed(pd, step, name, source, res["error"])
    return record(pd, step, name, source=source, prompt=res["prompt"], engine=res["engine"])


def generate_in_background(pd: Path, step: int, name: str, source: Path, *, subject: str = "", purpose: str = "") -> dict[str, Any]:
    """Mark the item as 'writing' and describe it in a thread, so an upload returns at once. Returns the pending record.
    Never raises: an import must not fail because its reference prompt could not be stored."""
    try:
        prev = get(pd, step, name) or {}
        rec = record(pd, step, name, source=source, prompt=str(prev.get("prompt") or ""), engine=str(prev.get("engine") or ""),
                     status="writing")
    except Exception as e:
        log.warning("could not start the reference prompt of %s: %s", name, e)
        return {"step": step, "name": name, "status": "failed", "prompt": "", "error": str(e)[:300]}

    def run():
        try:
            generate(pd, step, name, source, subject=subject, purpose=purpose)
        except Exception as e:                                       # never leave it 'writing' for ever
            log.warning("background reference prompt for %s failed: %s", name, e)
            try:
                _failed(pd, step, name, source, str(e)[:300])
            except Exception:
                pass

    threading.Thread(target=run, name=f"refprompt-{step}-{name}", daemon=True).start()
    return rec


def from_vision(pd: Path, step: int, name: str, source: Path, vision: dict[str, Any] | None, text: str) -> dict[str, Any]:
    """Record the image-to-text a step already ran on its import (props, cast, sets): no second model call.
    When that did not run or failed, describe the picture in the background instead. Never raises."""
    if isinstance(vision, dict) and vision.get("ok") and str(text or "").strip():
        try:
            return record(pd, step, name, source=source, prompt=text, engine=str(vision.get("engine") or ""))
        except Exception as e:
            log.warning("could not store the reference prompt of %s: %s", name, e)
            return {"step": step, "name": name, "status": "failed", "prompt": "", "error": str(e)[:300]}
    return generate_in_background(pd, step, name, source)
