"""Create Anything's Image to Text and Video to Text frames: a vision model of the local Ollama looks, Whisper listens. Nothing leaves
this computer.

GET  /api/describe_models    {running, models: [{id, label}]}    the installed models that read pictures, the best for this first
POST /api/clip_describe {kind, task, model, length, focus, speech, async, and the picture or clip}  -> {text, model, speech}
       kind "image": picture (a data URL) or file ("projects/prompts/<set>/...")     task: describe, image, video, read
       kind "video": upload (from /api/describe_upload) or clip ("<set>/videos/...")  task: describe, video, speech
POST /api/describe_upload?filename=...   the clip itself as the body (handler.py) -> {upload}; kept for a day in the temp folder"""
from __future__ import annotations

import base64
import binascii
import io
import json
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, BinaryIO

import post_tools
import prompt_guides

from . import clip_audio_routes, engines, local_vision_qa, render_jobs
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("describe")

UPLOADS = Path(tempfile.gettempdir()) / "studio-describe"
VIDEO_TYPES = (".mp4", ".mov", ".webm", ".mkv", ".m4v")
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp")
MAX_VIDEO = 500 * 2**20
MAX_PICTURE = 20 * 2**20
KEEP_SECONDS = 24 * 3600
MAX_FRAMES = 12
MAX_FOCUS = 600
LENGTHS = {"short": "one or two sentences", "medium": "one paragraph of about 80 words", "long": "three or four paragraphs with every detail you can see"}
TASKS = {"image": ("describe", "image", "video", "read"), "video": ("describe", "video", "speech")}


# ---------------------------------------------------------------- the models
def _tags() -> tuple[bool, list[dict[str, Any]]]:
    try:
        with urllib.request.urlopen(f"{local_vision_qa.ollama_base_url()}/api/tags", timeout=3) as r:
            return True, [m for m in json.loads(r.read().decode("utf-8")).get("models") or [] if isinstance(m, dict) and m.get("name")]
    except (OSError, ValueError) as e:
        log.debug("Ollama not answering: %s", e)
        return False, []


def vision_models() -> tuple[bool, list[dict[str, Any]]]:
    """(Ollama answers, its models that read pictures, best first). Newer Ollamas say what a model can do; for others its name tells."""
    running, tags = _tags()

    def rank(name: str) -> int:
        return next((i for i, p in enumerate(local_vision_qa._VISION_MODEL_PATTERNS) if p in name.lower()), 99)
    found = []
    for m in tags:
        can = m.get("capabilities")
        if "vision" in can if isinstance(can, list) else rank(m["name"]) < 99:
            gb = float(m.get("size") or 0) / 1e9
            found.append({"id": m["name"], "label": f"{m['name']} ({gb:.0f} GB)" if gb else m["name"], "gb": gb, "thinks": "thinking" in (can or [])})
    return running, sorted(found, key=lambda m: (rank(m["id"]), m["gb"]))


@route("GET", "/api/describe_models")
def _models(_r: Request) -> dict[str, Any]:
    running, found = vision_models()
    return {"running": running, "models": [{"id": m["id"], "label": m["label"]} for m in found]}


# ---------------------------------------------------------------- what is looked at
def save_upload(filename: str, body: BinaryIO, size: int) -> dict[str, Any]:
    """Keep an uploaded clip for a day, outside the projects. Called by handler.py with the request's body."""
    ext = Path(str(filename or "")).suffix.lower()
    if ext not in VIDEO_TYPES:
        raise PlanError(f"Pick a video file: {', '.join(x[1:].upper() for x in VIDEO_TYPES)}")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    for old in UPLOADS.iterdir():
        try:
            if old.is_file() and time.time() - old.stat().st_mtime > KEEP_SECONDS:
                old.unlink()
        except OSError:
            pass                                           # in use: next time
    name = uuid.uuid4().hex + ext
    part, left = UPLOADS / f"{name}.part", size
    try:
        with open(part, "wb") as f:
            while left:
                chunk = body.read(min(1 << 20, left))
                if not chunk:
                    raise PlanError("The upload stopped before the end: try again")
                f.write(chunk)
                left -= len(chunk)
        part.replace(UPLOADS / name)
    finally:
        part.unlink(missing_ok=True)
    return {"upload": name}


def _clip(body: dict[str, Any]) -> Path:
    name = str(body.get("upload") or "")
    if name:
        f = UPLOADS / name
        if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{3,4}", name) or not f.is_file():
            raise PlanError("That video is not here any more: choose it again")
        return f
    if body.get("clip"):
        return clip_audio_routes._media(body["clip"], ".mp4", "clip")
    raise PlanError("Choose or drop a video first")


def _picture_bytes(body: dict[str, Any]) -> bytes:
    if body.get("picture"):
        try:
            raw = base64.b64decode(str(body["picture"]).split(",", 1)[-1], validate=True)
        except (binascii.Error, ValueError) as e:
            raise PlanError("That picture could not be read") from e
    elif body.get("file"):
        rel = str(body["file"]).removeprefix("projects/prompts/")
        suffix = Path(rel).suffix.lower()
        if suffix not in PICTURE_TYPES:
            raise PlanError("Choose or drop a picture first")
        raw = clip_audio_routes._media(rel, suffix, "picture").read_bytes()
    else:
        raise PlanError("Choose or drop a picture first")
    if len(raw) > MAX_PICTURE:
        raise PlanError("That picture is over 20 MB: pick a smaller one")
    return raw


def _jpeg(raw: bytes, side: int) -> str:
    """The picture, its long side at most `side`, as base64 JPEG."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((side, side))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as e:
        raise PlanError("That picture could not be read") from e
    return base64.b64encode(buf.getvalue()).decode("ascii")


def frames_of(clip: Path, seconds: float) -> list[tuple[float, str]]:
    """Up to 12 pictures spread over the clip, in order: (second, base64 JPEG)."""
    n = max(4, min(MAX_FRAMES, round(seconds * 1.5)))
    out: list[tuple[float, str]] = []
    for i in range(n):
        render_jobs.check_cancelled()
        at = seconds * (i + 0.5) / n
        r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-ss", f"{at:.3f}", "-i", str(clip), "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout:
            out.append((round(at, 1), _jpeg(r.stdout, 640)))
    if not out:
        raise PlanError("No picture could be read from that video")
    return out


def _heard(wav: Path) -> list[str]:
    """The sentences Whisper hears. Over music or noise it makes up speech, so only the parts where a voice is found are given to it, and
    what it is unsure of, or repeats, is dropped."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise PlanError("faster-whisper is not installed, so the speech cannot be written out") from e
    segments, _info = WhisperModel("small", device="cpu", compute_type="int8").transcribe(str(wav), vad_filter=True, condition_on_previous_text=False)
    out: list[str] = []
    for s in segments:
        render_jobs.check_cancelled()
        text = s.text.strip()
        if text and s.no_speech_prob < 0.6 and s.avg_logprob > -1.0 and s.compression_ratio < 2.4 and (not out or text != out[-1]):
            out.append(text)
    return out


def spoken(clip: Path) -> str:
    """What is said in the clip (Whisper on this computer). Empty when nothing is said."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wav = Path(td) / "sound.wav"
        r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-i", str(clip), "-vn", "-ac", "1", "-ar", "16000", str(wav)], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=600)
        if r.returncode != 0 or not wav.is_file():
            raise PlanError("The sound of that video could not be read")
        return " ".join(_heard(wav))


# ---------------------------------------------------------------- what is asked
def question(kind: str, task: str, length: str, focus: str, *, times: list[float] | None = None, speech: str = "") -> str:
    size = LENGTHS[length]
    if task == "image":
        rules, _words = prompt_guides.guide_for("image", "")
        ask = f"Write one prompt for a text-to-image model that would recreate this picture closely: subject, setting, composition, light, colours and style. Length: {size}.\nRules: {rules}"
    elif task == "video":
        rules, _words = prompt_guides.guide_for("video", "")
        ask = ("Write one prompt for a text-to-video model that would recreate this clip closely: subject, setting, what happens, the camera movement, light and style."
               if kind == "video" else "Write one prompt for an image-to-video model that brings this exact picture to life: natural motion and one camera move that suit what you see.")
        ask += f" Length: {size}.\nRules: {rules}"
    elif task == "read":
        ask = "Write out all the text that can be read in this picture, exactly as it is written, line by line. Add nothing. If there is no text, reply: No text found."
    elif kind == "video":
        ask = f"Describe this video: who and what is in it, what happens from beginning to end, how the camera moves, the place, the light and the mood. Length: {size}."
    else:
        ask = f"Describe this picture: who and what is in it, what they do, the place, the light, the colours and the style. Length: {size}."
    if times:
        ask = f"These {len(times)} pictures are from one video, in order, at {', '.join(f'{t:g}' for t in times)} seconds. Treat them as one moving clip, not as separate pictures.\n" + ask
    if speech:
        ask += f'\nThis is said in the video: "{speech[:2000]}"'
    if focus:
        ask += f"\nAlso follow this from the user: {focus}"
    return ask + "\nOnly say what you can see. Reply with the text alone: no heading, no introduction, no quotation marks around it."


def _clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if len(text) > 1 and text[0] == text[-1] == '"' and '"' not in text[1:-1]:
        text = text[1:-1].strip()
    return text


def look(model: dict[str, Any], ask: str, pictures: list[str]) -> str:
    """The model's answer. It is read as it is written, so the Stop button ends it."""
    body: dict[str, Any] = {"model": model["id"], "stream": True, "keep_alive": "2m", "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 1500},
                            "messages": [{"role": "user", "content": ask, "images": pictures}]}
    if model.get("thinks"):
        body["think"] = False                              # the answer, not minutes of reasoning about it
    req = urllib.request.Request(f"{local_vision_qa.ollama_base_url()}/api/chat", data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    out: list[str] = []
    with engines.on_gpu(f"ollama:{model['id']}", float(model.get("gb") or 6) + 2):
        render_jobs.report(phase="look", progress=0.4, label=f"{model['id']} is looking")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                for line in r:
                    render_jobs.check_cancelled()
                    part = json.loads(line.decode("utf-8") or "{}")
                    if part.get("error"):
                        raise PlanError(f"{model['id']} could not do it: {part['error']}")
                    out.append(str((part.get("message") or {}).get("content") or ""))
        except urllib.error.HTTPError as e:
            raise PlanError(f"{model['id']} could not do it: {e.read().decode('utf-8', 'replace')[:300]}") from e
        except (OSError, ValueError) as e:
            if isinstance(e, PlanError):
                raise
            raise PlanError(f"Ollama stopped answering: {e}") from e
    text = _clean("".join(out))
    if not text:
        raise PlanError(f"{model['id']} gave an empty answer: try again, or pick another model")
    return text


@route("POST", "/api/clip_describe")
def _clip_describe(r: Request) -> Any:
    return clip_audio_routes._as_job(r, "clip:describe", _describe)


def _describe(r: Request) -> dict[str, Any]:
    b = r.body
    kind, task, length = str(b.get("kind") or "image"), str(b.get("task") or "describe"), str(b.get("length") or "medium")
    if kind not in TASKS or task not in TASKS[kind] or length not in LENGTHS:
        raise PlanError("unknown kind, task or length")
    focus = " ".join(str(b.get("focus") or "").split())
    if len(focus) > MAX_FOCUS:
        raise PlanError(f"The focus box takes at most {MAX_FOCUS} characters")
    clip = _clip(b) if kind == "video" else None
    raw = b"" if clip else _picture_bytes(b)
    model: dict[str, Any] = {}
    if task != "speech":                                   # Whisper alone does that one
        running, found = vision_models()
        if not running:
            raise PlanError("Ollama is not running: start it, then try again")
        wanted = str(b.get("model") or "")
        model = next((m for m in found if m["id"] == wanted), {}) if wanted else (found[0] if found else {})
        if not model:
            raise PlanError("That model is not installed in Ollama any more: pick another one" if wanted else "Ollama has no model that reads pictures: install one, such as qwen2.5vl:7b")
    said, note = "", ""
    if clip:
        seconds, has_sound = post_tools._probe_video_info(clip)[4:6]
        if seconds <= 0:
            raise PlanError("That video could not be read")
        if task == "speech" and not has_sound:
            raise PlanError("That video has no sound")
        if has_sound and (task == "speech" or b.get("speech")):
            render_jobs.report(phase="listen", progress=0.1, label="Writing out what is said")
            try:
                said = spoken(clip)
            except (PlanError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                if task == "speech":
                    raise PlanError(str(e)) from e
                note = f"The speech was left out: {e}"
            render_jobs.check_cancelled()
        if task == "speech":
            return {"status": "ok", "text": said or "Nothing is said in this video.", "model": "Whisper", "speech": said, "note": note}
        render_jobs.report(phase="frames", progress=0.25, label="Taking pictures from the video")
        shots = frames_of(clip, seconds)
        ask, pictures = question(kind, task, length, focus, times=[t for t, _p in shots], speech=said), [p for _t, p in shots]
    else:
        ask, pictures = question(kind, task, length, focus), [_jpeg(raw, 1600 if task == "read" else 1120)]
    return {"status": "ok", "text": look(model, ask, pictures), "model": model["id"], "speech": said, "note": note}
