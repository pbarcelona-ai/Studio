"""Step 18: a keyframe prompt written, or changed, by a language model on this computer (Ollama).

GET  /api/keyframe_writer                                    {running, model, reason}
POST /api/keyframe_write   {project, shot}                   the prompt written from that shot's facts (Steps 07-13)
POST /api/keyframe_revise  {project, shot, prompt, change}   the prompt rewritten for one plain-text change ("move the stone to the background")

Both take async: true (a job for runRenderJob) and only return the text: the page puts it in the prompt box, and nothing is saved here.

The model gets one shot's facts and never the film's whole cast: given every character it wrote the others into the picture. What ties
a character to its approved picture ("Image 1 is RED FOX.") is kept by this file, not by the model. Each answer is checked (people who are
not in the shot, movement, the Text to Image formula) and sent back with what is wrong; a new prompt that still fails is replaced by the one
Studio builds itself, and a changed one that names someone it should not is refused, so the prompt in the box stays.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from layout import project_dir

from . import clip_audio_routes, describe_routes, engines, keyframe_context, local_vision_qa, prompt_formulas, prompt_review, render_jobs, shot_compiler
from .api import Request, route
from .common import PlanError

log = logging.getLogger(__name__)

PREFERRED = ("qwen3.8", "gemma4", "qwen3", "gpt-oss", "gemma3", "qwen2.5", "llama3")      # best first; compared on real shots 2026-12-13
NOT_WRITERS = ("embed", "coder", "-vl", "vl:", "llava", "moondream", "guard")
MAX_CHANGE, MAX_PROMPT, TRIES = 500, 6000, 3
FACTS = ("type", "height", "angle", "lens_mm", "composition", "blocking", "action", "expression", "lighting")

_LABELS = re.compile(r"(?:Image \d+ is (?:(?!Image \d+ is ).)+?\.\s+(?=[A-Z]|$))+", re.S)
_EMPTY = re.compile(r"EMPTY FRAME:[^.]*\.\s*")
_IMAGE_NO = re.compile(r"\bimage (\d+)\b", re.I)
_ANSWER = {"type": "object", "properties": {"prompt": {"type": "string"}, "changed": {"type": "string"}}, "required": ["prompt", "changed"]}

_STILL = ("It is ONE still picture, one frozen instant. Never describe movement over time, a camera move, or what happens before or after. "
          "Turn an action into a held pose: not \"the fox trots in and rubs the stone\" but \"the fox, caught mid-trot, its flank against the stone\"; "
          "not \"a wave travels through the grass\" but \"the grass tips bent to the right\". ")
WRITE = ("You write the text-to-image prompt of one film storyboard frame. Use only the facts you are given. "
         "Cover, in this order: subject, action, setting, lighting, style, technical details (shot size, angle, lens). " + _STILL
         + "PICTURES lists reference pictures. Write each character as NAME from image N, the set as the place from image N and each prop as the prop "
         "from image N, with exactly those numbers, and do not describe what a character looks like: the picture shows it. "
         "Show only the characters in CAST, each once. If CAST is empty there is no person or animal in the frame. If the frame is seen through a character's "
         "own eyes, that character is not in view: leave them out. Never name anything that is absent. Do not invent characters, props or places. "
         "STYLE is the only art style: leave out any other medium or drawing technique the facts mention. "
         "70 to 130 words of plain sentences, no headings, no lists, no plus signs. "
         "Reply as JSON: prompt is the text, changed is an empty string.")
REVISE = ("You edit the text-to-image prompt of one film storyboard frame. Make the CHANGE the user asks for and nothing else. "
          "Rewrite every sentence the change affects, so that no sentence still says the old thing (an object moved to the background must not also "
          "be near, large or in the foreground elsewhere in the text), and keep all other sentences word for word. "
          "Keep references such as \"RED FOX from image 1\" and their numbers. If the user takes something out, delete it without saying it is absent. " + _STILL
          + "Do not add characters, props or places the user did not ask for. "
          "Reply as JSON: prompt is the whole new prompt, changed is one short sentence that says what you changed.")


# ---------------------------------------------------------------- the model
def writer() -> dict[str, Any]:
    """The installed Ollama model that writes: {"running", "id", "gb", "thinks"} (id "" when there is none)."""
    running, tags = describe_routes._tags()
    names = {str(m.get("name") or ""): m for m in tags}
    wanted = os.environ.get("STUDIO_PROMPT_MODEL", "").strip()
    pick = wanted if wanted in names else ""
    if not pick:
        able = [n for n in names if n and not any(x in n.lower() for x in NOT_WRITERS)]
        able = [n for n in able if any(n.lower().startswith(p) for p in PREFERRED)]
        able.sort(key=lambda n: next(i for i, p in enumerate(PREFERRED) if n.lower().startswith(p)))
        pick = able[0] if able else ""
    m = names.get(pick) or {}
    return {"running": running, "id": pick, "gb": float(m.get("size") or 0) / 1e9, "thinks": "thinking" in (m.get("capabilities") or [])}


def _get(url: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            data = json.loads(r.read())
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _rendering() -> bool:
    """Whether ComfyUI is making a picture or clip now: a 17 GB model beside it would slow both to a crawl."""
    base = (os.environ.get("COMFYUI_URL") or os.environ.get("COMFY_BASE_URL") or "http://127.0.0.1:8188").rstrip("/")
    return bool(_get(base + "/queue").get("queue_running"))


def _loaded(model: str) -> bool:
    return any(m.get("name") == model for m in _get(local_vision_qa.ollama_base_url() + "/api/ps").get("models") or [] if isinstance(m, dict))


def answer(model: dict[str, Any], messages: list[dict[str, str]], schema: dict[str, Any], *, temperature: float = 0.2,
           num_predict: int = 2000) -> dict[str, Any]:
    """One answer in the form of `schema` ({} when it is not JSON), read as it is written so that Stop ends it."""
    body: dict[str, Any] = {"model": model["id"], "stream": True, "format": schema, "keep_alive": "5m", "messages": messages,
                            "options": {"temperature": temperature, "num_ctx": 8192, "num_predict": num_predict}}
    if model.get("thinks") and not model["id"].startswith("gpt-oss"):       # gpt-oss always thinks and refuses this setting
        body["think"] = False
    req = urllib.request.Request(local_vision_qa.ollama_base_url() + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    out: list[str] = []
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            for line in r:
                render_jobs.check_cancelled()
                part = json.loads(line.decode("utf-8") or "{}")
                if part.get("error"):
                    raise PlanError(f"{model['id']} could not do it: {part['error']}")
                out.append(str((part.get("message") or {}).get("content") or ""))
    except urllib.error.HTTPError as e:
        raise PlanError(f"{model['id']} could not do it: {e.read().decode('utf-8', 'replace')[:300]}") from e
    except (OSError, json.JSONDecodeError) as e:
        raise PlanError(f"Ollama stopped answering: {e}") from e
    try:
        data = json.loads("".join(out))
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _chat(model: dict[str, Any], messages: list[dict[str, str]]) -> dict[str, str]:
    data = answer(model, messages, _ANSWER)
    return {"prompt": " ".join(str(data.get("prompt") or "").split()), "changed": " ".join(str(data.get("changed") or "").split())[:300]}


# ---------------------------------------------------------------- the text
def split_labels(prompt: str) -> tuple[str, str]:
    """("Image 1 is RED FOX. ...", the rest). An "EMPTY FRAME" line stays with the rest: a change may put someone in the frame."""
    text = " ".join(str(prompt or "").split())
    empty = _EMPTY.match(text)
    head = empty.group(0) if empty else ""
    m = _LABELS.match(text, len(head))
    if not m:
        return "", text
    return m.group(0).strip(), (head + text[m.end():]).strip()


def join_labels(labels: str, body: str) -> str:
    """The prompt whole again, with the "EMPTY FRAME" line first as the builder writes it."""
    empty = _EMPTY.match(body)
    head = empty.group(0).strip() if empty else ""
    rest = body[empty.end():] if empty else body
    return " ".join(x for x in (head, labels, rest.strip()) if x)


def outsiders(text: str, cast: list[str], everyone: list[str], allowed: str = "") -> list[str]:
    """The film's characters that `text` names although they are neither in the shot nor in `allowed` (what the user asked for)."""
    low, ok = text.lower(), allowed.lower()
    calls = {prompt_review._short(c) for c in cast}
    out = []
    for name in everyone:
        if any(name.lower() == c.lower() for c in cast):
            continue
        # GREY FOX beside RED FOX: "the fox" is the one in the shot
        named = re.search(rf"\b{re.escape(name.lower())}\b", low) if prompt_review._short(name) in calls else prompt_review._named(name, low)
        if named and not prompt_review._named(name, ok):
            out.append(name)
    return out


def _wrong(body: str, *, cast: list[str], everyone: list[str], images: int, allowed: str = "") -> tuple[list[str], list[str]]:
    """(what makes the text unusable, what is only worth saying)."""
    if not body:
        return ["the prompt is empty"], []
    hard = [f"it names {n}, who is not in this shot" for n in outsiders(body, cast, everyone, allowed)]
    hard += [f"it uses image {n}, which does not exist" for n in sorted({int(n) for n in _IMAGE_NO.findall(body)}) if not 1 <= n <= images]
    soft = [what for what, _ in prompt_review.problems(body, everyone)]
    gaps = prompt_formulas.missing(body, "t2i", skip=() if cast else ("action",))
    return hard, soft + ([prompt_formulas.message(gaps, "t2i")] if gaps else [])


def still_sent(before: str, after: str, roles: list[dict[str, Any]]) -> list[str]:
    """The things a change took out of the text although their approved picture still goes to the picture model with the shot."""
    def there(x: dict[str, Any], text: str) -> bool:
        return bool(re.search(rf"\bimage {int(x['image'])}\b|\b{re.escape(str(x['name']))}\b", text, re.I))
    return [str(x["name"]) for x in roles if there(x, before) and not there(x, after)]


def _ask(model: dict[str, Any], system: str, facts: dict[str, Any], check) -> tuple[dict[str, str], list[str], list[str]]:
    """The best of a few tries: (answer, what makes it unusable, what is left to say). Every retry is told what was wrong."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(facts, ensure_ascii=False, indent=1)}]
    best: tuple[dict[str, str], list[str], list[str]] | None = None
    with engines.on_gpu(f"ollama:{model['id']}", 0 if _loaded(model["id"]) else model["gb"] + 2):      # 0: it is in already, so nothing is put out for it
        for i in range(TRIES):
            render_jobs.check_cancelled()
            render_jobs.report(phase="write", progress=(i + 0.3) / TRIES, label=f"{model['id']} is writing" + (f" (try {i + 1})" if i else ""))
            got = _chat(model, messages)
            hard, soft = check(got["prompt"])
            if best is None or (len(hard), len(soft)) < (len(best[1]), len(best[2])):
                best = (got, hard, soft)
            if not hard and not soft:
                break
            messages = [*messages[:2], {"role": "assistant", "content": json.dumps(got, ensure_ascii=False)},
                        {"role": "user", "content": "That is not right yet: " + "; ".join(hard + soft) + ". Correct only that and reply with the whole JSON again."}]
    assert best is not None  # noqa: S101                  TRIES is at least 1
    return best


# ---------------------------------------------------------------- the routes
def _shot(r: Request) -> tuple[str, Path, str, dict[str, Any]]:
    slug = str(r.body.get("project") or "").strip()
    try:
        pd = project_dir(slug, "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not slug or not pd.is_dir():
        raise PlanError("pick a project first")
    shot = "".join(c for c in str(r.body.get("shot") or "") if c.isalnum() or c in "-_")
    plan = shot_compiler.plan_shot(pd, slug, shot)
    if plan is None:
        raise PlanError(f"{shot or 'That shot'} is not in the shot list (Step 13)")
    return slug, pd, shot, plan


def _model() -> dict[str, Any]:
    m = writer()
    if not m["running"]:
        raise PlanError("Ollama is not running: start it, then try again")
    if not m["id"]:
        raise PlanError("Ollama has no model that can write prompts: install one, such as qwen3.8:27b")
    if _rendering():
        raise PlanError("A picture or clip is rendering now: try again when it is finished")
    return m


@route("GET", "/api/keyframe_writer")
def _writer(_r: Request) -> dict[str, Any]:
    m = writer()
    why = "" if m["id"] else "Ollama has no model that can write prompts" if m["running"] else "Ollama is not running"
    return {"running": m["running"], "model": m["id"], "reason": why}


@route("POST", "/api/keyframe_write")
def _write(r: Request) -> Any:
    return clip_audio_routes._as_job(r, "keyframe:write", write)


@route("POST", "/api/keyframe_revise")
def _revise(r: Request) -> Any:
    return clip_audio_routes._as_job(r, "keyframe:revise", revise)


def write(r: Request) -> dict[str, Any]:
    slug, pd, shot, plan = _shot(r)
    model = _model()
    cast, roles, sh = list(plan["cast"]), plan["roles"], plan["shot"]
    everyone = prompt_review.character_names(pd, slug)
    facts = {"CAST": cast, "PICTURES": {f"image {x['image']}": f"{x['name']} ({x['role']})" for x in roles}, "SETTING": plan["heading"],
             **{k: sh[k] for k in FACTS if sh.get(k)}, "STYLE": shot_compiler.style_phrase(pd)}
    got, hard, soft = _ask(model, WRITE, facts, lambda text: _wrong(text, cast=cast, everyone=everyone, images=len(roles)))
    if hard or soft:
        built = keyframe_context.default_prompt_for(slug, pd, shot) or plan["prompt"]
        return {"status": "ok", "shot": shot, "prompt": built, "model": model["id"], "fallback": True, "notes": hard + soft}
    labels = " ".join(x["label"] for x in roles)
    body = got["prompt"] if cast else "EMPTY FRAME: nobody is in the shot, only the place. " + _EMPTY.sub("", got["prompt"])
    return {"status": "ok", "shot": shot, "prompt": join_labels(labels, body), "model": model["id"], "fallback": False, "notes": []}


def revise(r: Request) -> dict[str, Any]:
    change = " ".join(str(r.body.get("change") or "").split())
    before = " ".join(str(r.body.get("prompt") or "").split())
    if not change:
        raise PlanError("Write what should change first")
    if len(change) > MAX_CHANGE or len(before) > MAX_PROMPT:
        raise PlanError(f"The change takes at most {MAX_CHANGE} characters, and the prompt {MAX_PROMPT}")
    if not before:
        raise PlanError("There is no prompt to change yet: generate one first")
    slug, pd, shot, plan = _shot(r)
    model = _model()
    cast, everyone = list(plan["cast"]), prompt_review.character_names(pd, slug)
    labels, body = split_labels(before)
    images = max([len(plan["roles"]), *(int(n) for n in _IMAGE_NO.findall(before))])
    had = [n for n in everyone if prompt_review._named(n, body.lower())]        # someone you wrote in yourself may stay
    old_soft = {w.split(" (")[0] for w in _wrong(body, cast=cast, everyone=everyone, images=images)[1]}

    def check(text: str) -> tuple[list[str], list[str]]:
        hard, soft = _wrong(text, cast=[*cast, *had], everyone=everyone, images=images, allowed=change)
        if text == body:
            hard.append("nothing was changed")
        hard += [f"{n} is gone, and the user did not ask for that" for n in had
                 if not prompt_review._named(n, text.lower()) and not prompt_review._named(n, change.lower())]
        return hard, [w for w in soft if w.split(" (")[0] not in old_soft]      # what was already so is not this change's fault

    got, hard, soft = _ask(model, REVISE, {"CHANGE": change, "PROMPT": body}, check)
    if hard:
        raise PlanError("The prompt was left as it is: " + "; ".join(hard) + ". Try saying the change another way")
    added = outsiders(got["prompt"], [*cast, *had], everyone)
    notes = soft + [f"{n} is not in this shot's cast (Step 13), so no approved picture of {n} goes with the prompt" for n in added]
    notes += [f"the approved picture of {n} still goes with this shot, so it may be drawn anyway: take it out of the shot in Step 13 too"
              for n in still_sent(body, got["prompt"], plan["roles"])]
    return {"status": "ok", "shot": shot, "prompt": join_labels(labels, got["prompt"]), "changed": got["changed"], "model": model["id"], "notes": notes}
