"""The extra engines (engines.py) in the Pipeline: Step 16 voices, Step 17 effects and music, Step 18 pose / face keyframes and
Step 20 upscaling. The steps' own routes in routes_post.py call in here when one of these engines is picked.

POST /api/v2_upscale_run {project, engine, shot_id, target, deflicker}
    Step 20: the film's clips, 2x by the engine, then fitted to the resolution target (1080p, 4k, or none: just 2x) and de-flickered.
    target and deflicker default to the saved Step 20 settings. The first version of each clip is kept in videos/pre_upscale/; a clip
    is not enlarged twice, and other settings start again from that first version."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import post_tools
from layout import project_dir as pdir

from . import clip_file, engines, render_jobs
from .api import Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("pipeline_engines")

VOICE_ENGINES = ("chatterbox_turbo", "qwen3_tts")
PICTURE_ENGINES = ("pose", "instantid")
MAX_PIECE = 30.0                                           # the longest sound an engine makes in one go, unless its "longest" says more


def ffmpeg(args: list[str], timeout: float = 600) -> None:
    r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-y", *args], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise PlanError(f"FFmpeg could not finish the file: {(r.stderr or '').strip()[-300:]}")


# ---------------------------------------------------------------- Step 16: voices
def _acted(emotion: str, note: str) -> str:
    """A line's emotion and delivery note as the direction Qwen3-TTS reads ("" for a neutral line)."""
    said = ", ".join(x for x in (emotion if emotion not in ("", "natural") else "", note) if x)
    return f"Say it like this: {said}" if said else ""


def qwen_voice_for(kokoro_voice: str) -> str:
    """A Qwen3-TTS voice for a character cast with a Kokoro one: a woman for a woman's voice, and not the same one for everybody."""
    women, men = ("Serena", "Vivian", "Ono_Anna", "Sohee"), ("Ryan", "Aiden", "Uncle_Fu", "Dylan", "Eric")
    pool = women if kokoro_voice[1:2] == "f" else men
    return pool[sum(map(ord, kokoro_voice)) % len(pool)]


_CHILD_RE = re.compile(r"(?i)\b(?:child|kid|boy|girl|toddler|teen(?:ager)?|young(?:ster)?|little|son|daughter|"
                       r"(?:[1-9]|1[0-6])[- ]?(?:year|yr)s?[- ]?old)\b")
_OLD_RE = re.compile(r"(?i)\b(?:elder(?:ly)?|old|aged|senior|grand(?:father|mother|pa|ma|dad|mum|mom)|grey-haired|"
                     r"gray-haired|white-haired|(?:[6-9]\d)[- ]?(?:year|yr)s?[- ]?old)\b")
_WOMAN_RE = re.compile(r"(?i)\b(?:female|woman|women|girl|lady|mother|mom|mum|daughter|sister|wife|queen|princess|"
                       r"grandmother|grandma|aunt|she|her)\b")
_MAN_RE = re.compile(r"(?i)\b(?:male|man|men|boy|father|dad|daddy|son|brother|husband|king|prince|grandfather|grandpa|"
                     r"uncle|nephew|he|his|him)\b")
_NOUN_WOMAN_RE = re.compile(r"(?i)\b(?:female|woman|women|girl|lady|mother|mom|mum|daughter|sister|wife|queen|princess|"
                            r"grandmother|grandma|aunt|niece)\b")
_NOUN_MAN_RE = re.compile(r"(?i)\b(?:male|man|men|boy|father|dad|daddy|son|brother|husband|king|prince|grandfather|"
                          r"grandpa|uncle|nephew)\b")
# the Qwen3-TTS voices by who they suit, best first (#18: Sam, a boy, spoke as "Uncle Fu" from a hash of a name)
_QWEN_BY = {("woman", "child"): ("Vivian", "Sohee"), ("man", "child"): ("Dylan", "Aiden"),
            ("woman", "adult"): ("Serena", "Ono_Anna", "Sohee", "Vivian"), ("man", "adult"): ("Ryan", "Aiden", "Eric", "Dylan"),
            ("woman", "old"): ("Serena", "Ono_Anna"), ("man", "old"): ("Uncle_Fu", "Eric")}


def who_speaks(desc: str, kokoro_voice: str = "") -> tuple[str, str]:
    """(woman|man, child|adult|old) from a character's book words ("child", "a 9-year-old boy") and Kokoro voice."""
    d = str(desc or "")
    # the words first, the nouns before the pronouns ("a boy who loves his mother" is a boy); the Kokoro voice only
    # when the words say nothing: the book's "child" voice is af_sky, and every boy was cast as a girl (Gemini C3)
    w, m = len(_NOUN_WOMAN_RE.findall(d)), len(_NOUN_MAN_RE.findall(d))
    if w == m:
        w, m = len(_WOMAN_RE.findall(d)), len(_MAN_RE.findall(d))
    if w != m:
        sex = "woman" if w > m else "man"
    else:
        sex = "woman" if kokoro_voice[1:2] == "f" else "man"
    age = "child" if _CHILD_RE.search(d) else ("old" if _OLD_RE.search(d) else "adult")
    return sex, age


def qwen_voice_cast(desc: str, kokoro_voice: str, taken: dict[str, str], name: str) -> str:
    """The Qwen3-TTS voice of a speaker by age and sex, a different one for each speaker while one is free (taken:
    {voice: speaker}, kept across the film's lines)."""
    for v, who in taken.items():
        if who == name:
            return v
    pool = [v for v in _QWEN_BY[who_speaks(desc, kokoro_voice)] if v in engines.QWEN_VOICES]
    v = next((v for v in pool if v not in taken), pool[0] if pool else "Ryan")
    taken.setdefault(v, name)
    return v


# the sounds Chatterbox-Turbo acts from a tag in the text, by the words of a line's note or emotion
_TURBO_TAGS = (("laugh", r"laugh\w*"), ("chuckle", r"chuckl\w*|giggl\w*"), ("sigh", r"sigh\w*"), ("gasp", r"gasp\w*"),
               ("groan", r"groan\w*"), ("sniff", r"sniff\w*|tearful\w*|crying|sob\w*"), ("cough", r"cough\w*"),
               ("clear throat", r"clear\w*\s+(?:his|her|their)?\s*throat"), ("shush", r"shush\w*"))


def turbo_tag(emotion: str, note: str) -> str:
    """The tag ("[laugh] ") Chatterbox-Turbo acts for a line's note ("laughing") or emotion, or "". Its only way to
    take direction: before this the line's note was dropped for Chatterbox."""
    said = f"{note} {emotion}".lower()
    for tag, rx in _TURBO_TAGS:
        if re.search(rf"\b(?:{rx})\b", said):
            return f"[{tag}] "
    return ""


def voice_item(engine: str, text: str, out: Path, *, voice: str = "", ref: Path | None = None, emotion: str = "", note: str = "") -> dict[str, Any]:
    """One spoken line as a job item. Chatterbox copies a recording (its own voice without one); Qwen3-TTS has named voices."""
    if engine == "qwen3_tts":
        return {"text": text, "voice": voice if voice in engines.QWEN_VOICES else "Ryan", "direct": _acted(emotion, note), "out": str(out)}
    tag = turbo_tag(emotion, note) if not re.match(r"\s*\[", text) else ""
    return {"text": tag + text, "ref": str(ref) if ref else "", "out": str(out)}


def set_speed(wav: Path, speed: float) -> None:
    """The line's Speed: these voices have no such setting, so the finished line is played faster or slower at the same pitch."""
    if abs(speed - 1.0) < 0.01:
        return
    part = wav.with_name(wav.name + ".part")
    ffmpeg(["-i", str(wav), "-af", f"atempo={speed:.3f}", "-f", "wav", str(part)])
    os.replace(part, wav)


# ---------------------------------------------------------------- Step 17: effects and music
def make_sound(engine: str, text: str, out: Path, seconds: float, *, kind: str) -> None:
    """Effects or music of any length as a 48 kHz stereo WAV. Longer than the engine can make in one go, it is played round, its joins faded."""
    if engines.ENGINES.get(engine, {}).get("kind") != kind:
        raise PlanError("unknown sound engine")
    if not text.strip():
        raise PlanError("Describe the sound first.")
    piece = min(seconds, float(engines.ENGINES[engine].get("longest", MAX_PIECE)))
    with tempfile.TemporaryDirectory(prefix="studio-snd-") as td:
        raw, loop = Path(td) / "raw.wav", Path(td) / "loop.wav"
        engines.run_one(engine, {"text": text.strip(), "seconds": piece, "out": str(raw)})
        src = ["-i", str(raw)]
        if seconds > piece:                                # its last 2 s fade into its first 2 s, so it can go round unheard
            ffmpeg(["-i", str(raw), "-filter_complex",
                    f"[0:a]asplit[a][b];[a]atrim=2:{piece:.2f},asetpts=PTS-STARTPTS[rest];[b]atrim=0:2,asetpts=PTS-STARTPTS[head];"
                    "[rest][head]acrossfade=d=2[out]", "-map", "[out]", str(loop)])
            src = ["-stream_loop", "-1", "-i", str(loop)]
        part = out.with_name(out.name + ".part")
        ffmpeg([*src, "-af", f"apad,atrim=0:{seconds:.3f},afade=t=out:st={max(0.0, seconds - 0.5):.3f}:d=0.5", "-ar", "48000", "-ac", "2",
                "-f", "wav", str(part)])
        os.replace(part, out)


def sound_for_clips(text: str, clips: list[tuple[Path, float]], out: Path) -> None:
    """MMAudio watches each rendered clip in turn; the sounds are joined at the clips' own lengths, so they stay in step."""
    if not clips:
        raise PlanError("There are no rendered clips to watch yet: render them in Step 19, then make these effects (or pick an engine that works from words).")
    with tempfile.TemporaryDirectory(prefix="studio-snd-") as td:
        items = [{"text": text.strip(), "video": str(p), "seconds": min(s, MAX_PIECE), "out": str(Path(td) / f"{i:03d}.wav")}
                 for i, (p, s) in enumerate(clips)]
        for (p, _s), res in zip(clips, engines.run("mmaudio_video", items)):
            if not res["ok"]:
                raise PlanError(f"MMAudio failed on {p.stem}: {res['error']}")
        n = len(items)
        graph = "".join(f"[{i}:a]aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=0:{s:.3f},afade=t=in:d=0.05,"
                        f"afade=t=out:st={max(0.0, s - 0.1):.3f}:d=0.1[a{i}];" for i, (_p, s) in enumerate(clips))
        graph += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[out]"
        part = out.with_name(out.name + ".part")
        ffmpeg([x for it in items for x in ("-i", it["out"])] + ["-filter_complex", graph, "-map", "[out]", "-f", "wav", str(part)])
        os.replace(part, out)


# ---------------------------------------------------------------- Step 18: pose and face
def keyframe(engine: str, slug: str, pd: Path, shot_id: str, prompt: str, out: Path, aspect: str) -> dict[str, Any]:
    """A keyframe that keeps the pose of the shot's present picture ("pose"), or its character's face ("instantid")."""
    from . import keyframe_context, shot_compiler

    now = out if out.is_file() else None
    if engine == "pose":
        if not now:
            raise PlanError(f"{shot_id} has no picture yet to copy the pose from: render or upload one first.")
        picture, where = now, None
    else:
        plan = shot_compiler.plan_shot(pd, slug, shot_id, ctx=keyframe_context.load_keyframe_project_context(slug, pd))
        faces = [Path(x["path"]) for x in (plan or {}).get("roles", []) if x.get("role") == "character" and Path(x.get("path") or "").is_file()]
        if not faces:
            raise PlanError(f"{shot_id} has no character picture to take the face from: add one in Step 11 or 12 first.")
        picture, where = faces[0], now                     # InstantID draws one person: the shot's first character
    w, h = {"9:16": (768, 1344), "1:1": (1024, 1024)}.get(aspect, (1344, 768))
    with tempfile.TemporaryDirectory(prefix="studio-kf-") as td:
        item = {"text": prompt, "picture": str(picture), "pose_picture": str(where) if where else "", "width": w, "height": h,
                "out": str(Path(td) / "new.png")}
        try:
            engines.run_one(engine, item)
        except PlanError as e:
            if not where or "where the face goes" not in str(e):
                raise
            engines.run_one(engine, {**item, "pose_picture": ""})      # the present picture shows no face: place it as in the portrait
        shutil.copyfile(item["out"], str(out) + ".part")
        os.replace(str(out) + ".part", out)
    from . import keyframe_store
    keyframe_store.record_render(pd, shot_id, {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "prompt": prompt, "model": engine, "engine": engine,
                                               "references": [str(picture)]})
    return {"status": "ok", "id": shot_id, "image_url": f"/file/{slug}/keyframes/{shot_id}.png", "model": engines.ENGINES[engine]["label"],
            "prompt": prompt, "refs_used": 1, "physics_passed": True, "physics_issues": []}


# ---------------------------------------------------------------- Step 20: upscaling
def _upscaled(pd: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """(postprod_v2.json, {shot: {engine, mtime}} of the clips already enlarged)"""
    try:
        doc = json.loads((pd / "postprod_v2.json").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        doc = {}
    return doc, dict((doc.get("polish") or {}).get("upscaled") or {})


def _size(clip: Path) -> str:
    """ "832x480", from FFmpeg itself ("" if it cannot be read)"""
    r = subprocess.run([post_tools._ffmpeg_bin(), "-hide_banner", "-i", str(clip)], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    m = re.search(r"Video: .*?, (\d{2,5}x\d{2,5})", r.stderr or "")
    return m[1] if m else ""


TARGETS = {"none": (0, 0), "1080p": (1920, 1080), "4k": (3840, 2160)}


def polish_wanted(pd: Path, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """{"target", "deflicker"} of Step 20: from the request, else as saved ("none" and off when nothing was saved)."""
    saved, body = _upscaled(pd)[0].get("polish") or {}, body or {}
    target = str(body.get("target") or saved.get("upscale_target") or "none").lower()
    if target not in TARGETS:
        raise PlanError("unknown resolution target")
    return {"target": target, "deflicker": bool(body["deflicker"] if "deflicker" in body else saved.get("deflicker"))}


def _fit(size: str, target: str) -> float:
    """How many times larger a "1664x960" picture must be to fill the target's frame, upright clips in an upright frame."""
    w, h = (int(x) for x in size.split("x"))
    box = sorted(TARGETS[target], reverse=w >= h)
    return min(box[0] / w, box[1] / h)


def _to_upscale(clip: Path, rec: dict[str, Any], want: dict[str, Any], first: Path) -> Path | None:
    """The file to work on for this clip, or None when it is done. `rec`: what was recorded the last time, `first`: its kept original."""
    if not rec:
        return clip
    was = {"engine": rec.get("engine"), "target": rec.get("target") or "none", "deflicker": bool(rec.get("deflicker"))}
    if abs(float(rec.get("mtime") or 0) - clip.stat().st_mtime) <= 1:      # untouched since: only other settings have work to do
        return first if was != want and first.is_file() else None
    if rec.get("size") and rec["size"] == _size(clip):     # lip-synced after it was enlarged: only a larger target has work to do
        return clip if want["target"] != "none" and _fit(rec["size"], want["target"]) > 1.05 else None
    return clip                                            # rendered again


def scale_flags(pd: Path) -> str:
    """How a clip is resized to the target: pixel by pixel for a pixel-art look (Lanczos blurred its grid and ringed its
    edges; Gemini B9), Lanczos for every other look."""
    try:
        from studio_app import cast_check, lipsync_router
        return "neighbor" if lipsync_router.style_route(cast_check.project_look(pd)).finisher == "pixel" else "lanczos"
    except Exception:  # noqa: BLE001 - no look: the usual resize
        return "lanczos"


def _finish(src: Path, out: Path, want: dict[str, Any], flags: str = "lanczos", like: Path | None = None) -> None:
    """The last pass over an enlarged clip: steady brightness (FFmpeg's deflicker), then the exact size of the target
    (`flags`: FFmpeg's resize, see scale_flags). The frames, frame rate, colours and sound are those of `like`, the clip before."""
    size = _size(src)
    if not size:
        raise PlanError("the enlarged clip could not be read")
    w, h = (int(x) for x in size.split("x"))
    steps = ["deflicker=size=5:mode=pm"] if want["deflicker"] else []
    if want["target"] != "none" and abs(_fit(size, want["target"]) - 1) > 0.002:
        box = sorted(TARGETS[want["target"]], reverse=w >= h)
        steps.append(f"scale={box[0]}:{box[1]}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags={flags}")
    if not steps and like in (None, src):
        shutil.copyfile(src, out)
        return
    try:
        clip_file.again(src, out, ",".join(steps), like=like)
    except RuntimeError as e:
        raise PlanError(str(e)) from e


@route("POST", "/api/v2_upscale_run")
def _v2_upscale_run(r: Request):
    if r.body.get("async"):
        body = {k: v for k, v in r.body.items() if k != "async"}
        return render_jobs.submit_render_job("upscale:film", lambda: _v2_upscale_run(Request(query=r.query, body=body)))
    from . import routes_post

    slug, engine, only = (str(r.body.get(k) or "").strip() for k in ("project", "engine", "shot_id"))
    if not slug:
        raise PlanError("project is required")
    pd, engine = pdir(slug, "book"), engine or "none"
    want = {"engine": engine, **polish_wanted(pd, r.body)}
    if want == {"engine": "none", "target": "none", "deflicker": False}:
        return {"status": "ok", "engine": "none", "upscaled": [], "failed": [], "skipped": 0}
    if engine != "none" and engines.ENGINES.get(engine, {}).get("kind") != "upscale":
        raise PlanError("unknown upscaler")
    _doc, done = _upscaled(pd)
    clips = [p for p, _s in routes_post._film_timeline(pd) if p.suffix.lower() == ".mp4" and (not only or p.stem.upper() == only.upper())]
    if not clips:
        raise PlanError("There are no rendered clips to upscale yet: render them in Step 19 first.")
    keep = pd / "videos" / "pre_upscale"
    keep.mkdir(parents=True, exist_ok=True)
    todo = [(p, src) for p in clips if (src := _to_upscale(p, done.get(p.stem) or {}, want, keep / p.name))]
    made, failed, new = [], [], {}
    flags = scale_flags(pd)
    with tempfile.TemporaryDirectory(prefix="studio-up-") as td:
        items = [{"video": str(src), "out": str(Path(td) / p.name)} for p, src in todo]
        if engine == "none":                               # no AI detail: only the target size and the de-flickering
            results, items = [{"ok": True}] * len(todo), [{"video": str(src), "out": str(src)} for _p, src in todo]
        else:
            results = engines.run(engine, items, timeout=12 * 3600) if items else []
            # 2x of a small clip is far from 4K: the quick upscaler doubles it once more, so the rest is not just stretched
            again = [(it, {"video": it["out"], "out": it["out"] + ".4k.mp4"}) for it, res in zip(items, results)
                     if res["ok"] and want["target"] == "4k" and (s := _size(Path(it["out"]))) and _fit(s, "4k") > 1.34]
            if again and engines.ready("realesrgan"):
                for (it, more), res in zip(again, engines.run("realesrgan", [m for _i, m in again], timeout=12 * 3600)):
                    it["out"] = more["out"] if res["ok"] else it["out"]
        for n, ((p, src), it, res) in enumerate(zip(todo, items, results)):
            if not res["ok"]:
                failed.append({"shot_id": p.stem, "error": res["error"]})
                continue
            render_jobs.check_cancelled()
            render_jobs.report(phase="finish", progress=0.95, step=n + 1, total=len(todo), label="Fitting the clips to the target size")
            ready = Path(td) / f"{p.stem}.ready.mp4"
            try:
                _finish(Path(it["out"]), ready, want, flags, src)
            except (PlanError, subprocess.TimeoutExpired) as e:
                failed.append({"shot_id": p.stem, "error": str(e)})
                continue
            if src == p:
                if (done.get(p.stem) or {}).get("size") and (done[p.stem]["size"] == _size(p)) and (keep / p.name).is_file():
                    os.replace(keep / p.name, keep / f"{p.stem}_before_lipsync.mp4")      # the clip now is its lip-synced version: keep both
                shutil.copy2(p, keep / p.name)
            part = p.with_name(p.name + ".part")
            shutil.copyfile(ready, part)
            os.replace(part, p)
            # the size tells a lip-synced clip from one rendered again, so it is only worth keeping when it changed
            size = _size(p)
            new[p.stem] = {**want, "mtime": p.stat().st_mtime, "size": "" if size == _size(keep / p.name) else size}
            made.append(p.stem)
    doc, done = _upscaled(pd)                              # read again: the settings may have been saved while this ran
    done.update(new)
    doc["polish"] = {**(doc.get("polish") or {}), "upscale_engine": engine, "upscale_target": want["target"], "deflicker": want["deflicker"],
                     "upscaled": done}
    (pd / "postprod_v2.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    if failed and not made:
        raise PlanError(f"Upscaling failed on all {len(failed)} clip(s): {failed[0]['error']}")
    return {"status": "ok", "engine": engine, "target": want["target"], "upscaled": made, "failed": failed, "skipped": len(clips) - len(todo)}
