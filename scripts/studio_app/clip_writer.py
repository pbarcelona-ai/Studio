"""Step 19: a clip's prompt written, or changed, by the local language model (the one of keyframe_writer: qwen3.8:27b first).

POST /api/clip_prompt {project, shot, source, prompt, change}    (async: true = a job for runRenderJob)
    change "": the prompt is written from the shot's facts (Step 14). Otherwise it is rewritten for that change.
    source "keyframe": a motion prompt (what moves in the picture). source "text": a whole Text to Video prompt.
Only the text is returned; the page puts it in the prompt box and the render keeps it.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import shot_list

from . import clip_audio_routes, clip_source, keyframe_writer as kw, prompt_formulas, prompt_review, shot_compiler, video_prompt_audit
from .api import Request, route
from .common import PlanError

MAX_TEXT = 2000                                              # what the text to video models' rows take (single_prompts.prompt_rows)
FACTS = ("type", "height", "angle", "lens_mm", "composition", "blocking", "action", "expression", "lighting", "movement", "seconds")
_JSON = "Reply as JSON: prompt is the text, changed is an empty string."

WRITE_TEXT = ("You write the prompt of one film shot for a text-to-video model. The model sees no picture, so the text has to describe everything. "
              "Use only the facts you are given. Nobody is in this shot: no person and no animal, and do not say that they are absent. "
              "Cover, in this order: the subject (the place or thing the shot is about), its one action, the setting with time of day or weather, "
              "the shot size and one camera move with what it follows or reveals (or a locked camera when movement is static), how the scene changes from the start to the end of the "
              "clip, the style, the light's direction and color, and last one sentence that says the place and the things in it stay the same. "
              "This is one unbroken shot: leave out dissolves, cuts, fades and anything about the shots before or after it. "
              "STYLE is the only art style: leave out any other medium or drawing technique the facts mention. Never mention sound or music. "
              "80 to 140 words of plain sentences in the present tense, no headings, no lists, no plus signs. " + _JSON)
WRITE_MOTION = ("You write the motion prompt of one film shot for an image-to-video model. The model already has the first frame, so do not describe "
                "what things look like: say only what moves and how. Use only the facts you are given. Cover, in this order: what the subject does, "
                "what moves around it (or that the background stays still), one camera move with what it follows or reveals (or a locked camera when "
                "movement is static), the pace, "
                "and last what must stay exactly the same (faces, clothes, objects, the place). Name only the characters in CAST; when CAST is empty "
                "nobody is in the shot. Do not add people, things or events. Never mention sound or music. "
                "40 to 90 words of plain sentences in the present tense, no headings, no lists. " + _JSON)
REVISE = ("You edit the prompt of one film clip. Make the CHANGE the user asks for and nothing else. Rewrite every sentence the change affects, so that "
          "no sentence still says the old thing, and keep all other sentences word for word. If the user takes something out, delete it without saying "
          "it is absent. Do not add characters, props or places the user did not ask for. "
          "Reply as JSON: prompt is the whole new prompt, changed is one short sentence that says what you changed.")


def _facts(plan: dict[str, Any], pd: Path) -> dict[str, Any]:
    sh = plan["shot"]
    facts = {"CAST": list(plan["cast"]), "SETTING": plan["heading"], **{k: sh[k] for k in FACTS if sh.get(k)}, "STYLE": shot_compiler.style_phrase(pd)}
    if shot_list.move_phrase(sh):
        facts["movement"] = shot_list.move_phrase(sh)          # the move with its reason ("push in, toward Sam as he ...")
    return facts


def _wrong(body: str, source: str, *, cast: list[str], everyone: list[str], allowed: str = "") -> tuple[list[str], list[str]]:
    """(what makes the text unusable, what is only worth saying)."""
    if not body:
        return ["the prompt is empty"], []
    hard = [f"it names {n}, who is not in this shot" for n in kw.outsiders(body, cast, everyone, allowed)]
    if source == "text" and len(body) > MAX_TEXT:
        hard.append(f"it is longer than {MAX_TEXT} characters")
    soft = []
    sound = video_prompt_audit._AUDIO.search(body)
    if sound:
        soft.append(f'it mentions sound ("{sound.group(0)[:40]}"), which these video models cannot make')
    kind, skip = ("t2v", ("audio",)) if source == "text" else ("i2v", () if cast else ("action",))
    gaps = prompt_formulas.missing(body, kind, skip=skip)
    return hard, soft + ([prompt_formulas.message(gaps, kind)] if gaps else [])


_OTHER_SHOTS = re.compile(r"\b(?:dissolv\w*|fad(?:e|es|ing)\s+(?:in|out|to|from)|cuts?\s+(?:to|from|back)|previous|next\s+(?:shot|scene)|shots?\s+\d+)\b", re.I)


def built_text(plan: dict[str, Any], pd: Path) -> str:
    """The Text to Video prompt Studio builds itself, when there is no local AI or its text does not pass."""
    sh = plan["shot"]

    def said(key: str, lead: str = "") -> str:
        told = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", str(sh.get(key) or "")).strip())
        text = " ".join(x for x in told if not _OTHER_SHOTS.search(x)).rstrip(".")      # one shot knows no other shot
        return f"{lead}{text}." if text else ""

    move = str(sh.get("movement") or "static").strip().lower()
    still = move in ("", "static", "locked", "locked camera", "none")
    camera = "The camera is locked." if still else f"One slow camera move: {shot_list.move_phrase(sh) or move}."
    place = re.sub(r"^\s*(?:INT|EXT|I/E)[./ ]+", "", str(plan["heading"] or ""), flags=re.I).replace(" - ", ", ").strip().lower()
    parts = [said("action"), said("composition"), f"Setting: {place}." if place else "", camera, "The motion builds gently from the start of the clip to its end.",
             said("lighting", "Light: "), f"Style: {shot_compiler.style_phrase(pd)}.", "The place and everything in it stay the same throughout."]
    return " ".join(p for p in parts if p)[:MAX_TEXT]


def write_text(slug: str, pd: Path, shot: str, plan: dict[str, Any]) -> dict[str, Any]:
    """A Text to Video prompt for the shot: the local AI's, or Studio's own (with the reason) when it cannot."""
    try:
        return _write(slug, pd, shot, plan, "text")
    except PlanError as e:
        return _answer(shot, built_text(plan, pd), fallback=True, notes=[str(e)])


def _answer(shot: str, prompt: str, **more: Any) -> dict[str, Any]:
    return {"status": "ok", "shot": shot, "prompt": prompt, "model": "", "changed": "", "fallback": False, "notes": [], **more}


def _write(slug: str, pd: Path, shot: str, plan: dict[str, Any], source: str) -> dict[str, Any]:
    model = kw._model()
    cast, everyone = list(plan["cast"]), prompt_review.character_names(pd, slug)
    got, hard, soft = kw._ask(model, WRITE_TEXT if source == "text" else WRITE_MOTION, _facts(plan, pd),
                              lambda text: _wrong(text, source, cast=cast, everyone=everyone))
    if hard:
        raise PlanError(f"{model['id']}'s text did not pass the checks: " + "; ".join(hard))
    return _answer(shot, got["prompt"], model=model["id"], notes=soft)


@route("POST", "/api/clip_prompt")
def _clip_prompt(r: Request) -> Any:
    return clip_audio_routes._as_job(r, "clip:prompt", clip_prompt)


def clip_prompt(r: Request) -> dict[str, Any]:
    change = " ".join(str(r.body.get("change") or "").split())
    before = " ".join(str(r.body.get("prompt") or "").split())
    if len(change) > kw.MAX_CHANGE or len(before) > kw.MAX_PROMPT:
        raise PlanError(f"The change takes at most {kw.MAX_CHANGE} characters, and the prompt {kw.MAX_PROMPT}")
    slug, pd, shot = clip_source.shot_of(r)
    plan = clip_source.plan_of(slug, pd, shot)
    source = clip_source.chosen(slug, pd, shot, r.body.get("source"))
    if not change:
        return write_text(slug, pd, shot, plan) if source == "text" else _write(slug, pd, shot, plan, source)
    if not before:
        raise PlanError("There is no prompt to change yet: leave the box empty and click Rewrite Prompt to write one")
    model = kw._model()
    cast, everyone = list(plan["cast"]), prompt_review.character_names(pd, slug)
    had = [n for n in everyone if prompt_review._named(n, before.lower())]
    old_soft = set(_wrong(before, source, cast=cast, everyone=everyone)[1])

    def check(text: str) -> tuple[list[str], list[str]]:
        hard, soft = _wrong(text, source, cast=[*cast, *had], everyone=everyone, allowed=change)
        if text == before:
            hard.append("nothing was changed")
        return hard, [w for w in soft if w not in old_soft]          # what was already so is not this change's fault

    got, hard, soft = kw._ask(model, REVISE, {"CHANGE": change, "PROMPT": before}, check)
    if hard:
        raise PlanError("The prompt was left as it is: " + "; ".join(hard) + ". Try saying the change another way")
    added = kw.outsiders(got["prompt"], [*cast, *had], everyone)
    notes = soft + [f"{n} is not in this shot (Step 14), so the video model will invent how {n} looks" for n in added]
    return _answer(shot, got["prompt"], model=model["id"], changed=got["changed"], notes=notes)
