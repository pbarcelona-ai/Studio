"""Step 19: what a shot's clip is made from, its keyframe (image to video) or its words alone (text to video).

Text to video gets no approved pictures, so every clip invents its own version of a character: only a shot with nobody in it can use
it. The choice and the words are kept in videos/clip_sources.json ({shot: {"source", "prompt", "negative_prompt"}}), apart from
video_prompts.json: a motion prompt animates a picture, a text prompt has to describe everything.

GET  /api/clip_models                                     {"missing": {engine: why it cannot run now}}  for Step 19's model list
POST /api/clip_source  {project, shot, source}            keep the choice ("keyframe" or "text")
The text to video models are Create Anything's (single_prompts, scripts/run_local_model.py). /api/v2_video_render calls render_text.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

from layout import project_dir

from . import cast_check, clip_sound, engines, pipeline_engines, prompt_formulas, render_jobs, shot_compiler, single_prompts, step_files, step_numbers
from .api import Request, route
from .common import PlanError
from .config import I2V_MODELS, MODEL_DEFAULTS, RETIRED_HERE, ROOT, VIDEO_MODELS
from .log import get_logger

log = get_logger("clip_source")

SOURCES = ("keyframe", "text")
DEFAULT_TEXT_MODEL = ""          # none kept on this computer (2026-12-20): the first of text_models() when one is installed again
TEXT_VRAM_GB = 20.0                                          # so Ollama and ComfyUI give their memory back first
TIMEOUT_S = 3 * 3600.0                                       # the first clip of a model also installs and downloads it
_STEP = re.compile(r"\|\s*(\d+)/(\d+)\s*\[")                  # tqdm: " 50%|#####     | 2/4 [01:09<01:07, 33.85s/it]"


def _file(pd: Path) -> Path:
    return pd / "videos" / "clip_sources.json"


def load(pd: Path) -> dict[str, dict[str, str]]:
    try:
        doc = json.loads(_file(pd).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in doc.items() if isinstance(v, dict)} if isinstance(doc, dict) else {}


def keep(pd: Path, shot: str, **fields: str) -> None:
    doc = load(pd)
    doc[shot] = {**doc.get(shot, {}), **fields}
    path = _file(pd)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(part, path)


def text_models() -> list[str]:
    """The models that make a clip from words alone on this computer."""
    return [m for m in VIDEO_MODELS if m not in I2V_MODELS and not m.startswith("tpu_") and m not in RETIRED_HERE]


def plan_of(slug: str, pd: Path, shot: str) -> dict[str, Any]:
    plan = shot_compiler.plan_shot(pd, slug, shot)
    if plan is None:
        raise PlanError(f"{shot or 'That shot'} is not in the shot list (Step 14)")
    return plan


def _no_cast(shot: str, plan: dict[str, Any]) -> None:
    if plan["cast"]:
        raise PlanError(f"{shot} shows {', '.join(plan['cast'])}: text to video would invent a new look for "
                        f"{'them' if len(plan['cast']) > 1 else 'this character'}, so this clip is made from its keyframe (Step 18)")


def chosen(slug: str, pd: Path, shot: str, asked: Any = None) -> str:
    """The source to render with: what the request asks for, else the kept choice. A shot that has got a character since goes
    back to its keyframe; asking for text then is refused."""
    want = str(asked or "").strip().lower()
    if want and want not in SOURCES:
        raise PlanError("source is keyframe or text")
    if want == "keyframe" or (not want and load(pd).get(shot, {}).get("source") != "text"):
        return "keyframe"
    plan = plan_of(slug, pd, shot)
    if want:
        _no_cast(shot, plan)
    return "keyframe" if plan["cast"] else "text"


# ---------------------------------------------------------------- the render
def make_text_clip(model: str, prompt: str, out: Path, *, seconds: float, seed: int, negative: str = "") -> None:
    """One clip from words alone, as `out`. It runs as Create Anything does, in a prompt set of its own that is removed again."""
    if model not in text_models():
        raise PlanError(f"{model!r} is not a text to video model of this computer")
    name = f"step19_{uuid.uuid4().hex[:10]}"
    folder = project_dir(name, "prompts")
    try:
        step = single_prompts.prompt_plan({
            "set": name, "kind": "video", "model": model, "service": "computer", "gpu": "local", "prompts": " ".join(prompt.split()),
            "opts": {"seconds": seconds, "width": 832, "height": 480, "seed": seed, "negative": negative}}, True)[0]
        argv = [sys.executable, *(str(ROOT / a) if a.startswith("scripts/") else a for a in step["argv"][1:])]
        env = {**os.environ, **step["env"], "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}

        def line(text: str) -> bool:
            m = _STEP.search(text)
            if not m:
                return text.startswith(("Loading", "Fetching"))
            done, total = int(m[1]), int(m[2])
            if text.startswith(("Loading", "Fetching")) or total > 200:
                return True
            render_jobs.report(phase="generating", progress=min(0.9, 0.2 + 0.7 * done / max(1, total)), step=done, total=total, label=f"{model} is drawing")
            return True

        with engines.on_gpu(f"t2v:{model}", TEXT_VRAM_GB):
            render_jobs.report(phase="loading", progress=0.05, label=f"Loading {model} (the first clip with a model also downloads it)")
            code, tail = engines._stream(argv, timeout=TIMEOUT_S, env=env, on_line=line)
        made = sorted((folder / "videos" / model).glob("shot-*.mp4"))
        if code != 0 or not made or made[0].stat().st_size <= 100:
            raise PlanError(f"{model} made no clip: {' | '.join(tail)[-500:] or f'it stopped (exit {code})'}")
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.name + ".part")
        shutil.copyfile(made[0], part)
        os.replace(part, out)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def render_text(r: Request, slug: str, pd: Path, shot: str) -> dict[str, Any]:
    """A shot's clip from words alone. A failure is an error: there is no still picture to show in its place."""
    from . import clip_writer, routes_post
    plan = plan_of(slug, pd, shot)
    _no_cast(shot, plan)
    model = str(r.body.get("text_model") or DEFAULT_TEXT_MODEL).strip()
    if not model:
        raise PlanError("no text to video model is kept on this computer: make this clip from its keyframe (Step 18), "
                        "or pick a text to video model")
    saved = load(pd).get(shot, {})
    prompt = " ".join(str(r.body.get("prompt") or saved.get("prompt") or "").split())
    negative = " ".join(str((r.body if "negative_prompt" in r.body else saved).get("negative_prompt") or "").split())
    if not prompt:
        prompt = clip_writer.write_text(slug, pd, shot, plan)["prompt"]
    try:
        seconds = float(r.body.get("duration") or 0) or routes_post._shotlist_seconds(pd).get(shot, 4.0)
        seed = int(r.body["seed"]) if r.body.get("seed") not in (None, "") and not r.body.get("fresh_seed") else -1
    except (TypeError, ValueError):
        raise PlanError("duration and seed must be numbers") from None
    seconds = round(max(1.0, min(30.0, seconds)), 2)
    seed = seed if seed >= 0 else random.randint(1, 2_000_000_000)
    keep(pd, shot, source="text", prompt=prompt, negative_prompt=negative)
    step_files.save_titled_prompt(pd, step_numbers.VIDEO, shot, step_files.video_prompt_title(pd, shot), prompt)
    out = pd / "videos" / f"{shot}.mp4"
    make_text_clip(model, prompt, out, seconds=seconds, seed=seed, negative=negative)
    clip_sound.drop(pd, shot)
    if routes_post._is_monochrome_project(pd=pd):
        routes_post._enforce_monochrome_mp4(out)
    notes = []
    formula = prompt_formulas.report(prompt, "t2v", negative=negative, skip=("audio",))["message"]
    if formula:
        notes.append(formula)
    if negative and "negative" in (MODEL_DEFAULTS.get(model, {}).get("locked") or []):
        notes.append(f"{model} has no negative prompt: those words were not used")
    qa: dict[str, Any] = {"ran": False, "passed": True, "problems": []}
    if os.environ.get("STUDIO_CAST_CHECK", "1").strip().lower() not in ("0", "false", "no", "off") and r.body.get("cast_check", True) is not False:
        try:
            qa = cast_check.check_clip(pd, out, [])
        except Exception as e:  # noqa: BLE001                the clip is made; a failed check must not lose it
            log.warning("Step 19 %s: the picture check failed: %s", shot, e)
    notes += [f"Picture check: {p}" for p in qa.get("problems") or []]
    return {"status": "ok", "id": shot, "source": "text", "engine": model, "video_url": f"/file/{slug}/videos/{shot}.mp4", "prompt": prompt,
            "duration": seconds, "seed_used": seed, "notes": notes, "fallback_reason": "", "negative_prompt_note": "", "prompt_audit": None,
            "cast_check": {k: qa.get(k) for k in ("ran", "passed", "problems")}}


def pika_clip(engine: str, picture: Path, prompt: str, out: Path, *, seconds: float, seed: int, profile: dict[str, Any] | None,
              sound_for: tuple[Path, str] | None = None, negative_prompt: str = "") -> str:
    """Pika H3 Flex (or LTX-2.5 uncensored) for a shot: it makes a clip with its own sound, so the clip is cut to the shot's length and its sound is left
    out (Steps 16 and 17 make the film's). sound_for (project, shot): keep it as that shot's effects (clip_sound). Returns what to say about it."""
    from local_runners import pika_flex
    from local_runners.comfyui_runner import ComfyUIRunner
    if not picture.is_file():
        raise PlanError(f"{out.stem} has no keyframe to animate yet: make it in Step 18")
    if (profile or {}).get("backend", "cuda") != "cuda":
        raise PlanError(f"{pika_flex.name(engine)} needs an NVIDIA graphics card.")
    runner = ComfyUIRunner(timeout=pika_flex.RUN_TIMEOUT_S)
    why = pika_flex.problem(engine, runner)
    if why:
        raise PlanError(why)
    raw, part = out.with_name(f".pika_{out.stem}_{os.getpid()}.mp4"), out.with_name(f".pika_{out.stem}_{os.getpid()}.cut.mp4")
    try:
        render_jobs.set_canceller(runner.cancel)
        pika_flex.make_clip(engine, runner, picture=picture, prompt=prompt, seconds=seconds, seed=seed, out_mp4=raw, profile=profile,
                            on_progress=render_jobs.report, negative_prompt=negative_prompt)
        pipeline_engines.ffmpeg(["-i", str(raw), "-t", f"{seconds:.3f}", "-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                                 "-movflags", "+faststart", str(part)])
        os.replace(part, out)
        return clip_sound.take(*sound_for, raw, seconds) if sound_for else ""
    finally:
        render_jobs.set_canceller(None)
        raw.unlink(missing_ok=True)
        part.unlink(missing_ok=True)


# ---------------------------------------------------------------- the routes
@route("GET", "/api/clip_models")
def _clip_models(_r: Request) -> dict[str, Any]:
    from local_runners import pika_flex
    from local_runners.comfyui_runner import ComfyUIRunner
    from local_runners.wan2gp_runner import Wan2GPRunner
    from local_runners.wan_diffusers_runner import WanDiffusersRunner
    missing: dict[str, str] = {}
    if not WanDiffusersRunner().is_installed():
        missing["wan_diffusers"] = "not installed"
    if not Wan2GPRunner().is_installed():
        missing["wan2gp"] = missing["wan2gp_standard"] = "not installed"
    if not ComfyUIRunner().is_installed():
        missing["comfyui"] = "ComfyUI is not answering yet"
    for e in pika_flex.ENGINES:
        if e in pika_flex.ADULT_ENGINES and not pika_flex._adult_enabled():
            missing[e] = "adult models are switched off"
        elif pika_flex.missing_files(e):
            missing[e] = "not downloaded yet"
    return {"missing": missing}


@route("POST", "/api/clip_source")
def _clip_source(r: Request) -> dict[str, Any]:
    slug, pd, shot = shot_of(r)
    source = chosen(slug, pd, shot, r.body.get("source") or "keyframe")
    keep(pd, shot, source=source)
    return {"status": "ok", "shot": shot, "source": source}


def shot_of(r: Request) -> tuple[str, Path, str]:
    """(project, its folder, the shot id) of a request."""
    slug = str(r.body.get("project") or "").strip()
    try:
        pd = project_dir(slug, "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not slug or not pd.is_dir():
        raise PlanError("pick a project first")
    shot = "".join(c for c in str(r.body.get("shot") or "") if c.isalnum() or c in "-_")
    plan_of(slug, pd, shot)                                   # a shot that is not in the shot list is named
    return slug, pd, shot
