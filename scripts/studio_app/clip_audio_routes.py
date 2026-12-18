"""Create Anything: what can be done with a finished clip, each in its own step, and pictures from a pose or a face.

GET  /api/clip_audio                                  the pull-downs: voice engines and voices, effect engines, mix options, clips
POST /api/clip_dialogue {set, text, engine, voice, voice2}     spoken lines -> projects/prompts/<set>/audio/dialogue_*.wav
POST /api/clip_sfx      {set, text, engine, seconds}           sound effects -> projects/prompts/<set>/audio/sfx_*.wav
POST /api/clip_music    {set, text, engine, seconds}           music -> projects/prompts/<set>/audio/music_*.wav
POST /api/clip_mix      {clip, dialogue, narration, sfx, music, keep_sound, own_speech, balance, start, overflow, lipsync, dialogue_volume, sfx_volume, music_volume}
                                                      a new clip with sound beside the silent one, which is kept
POST /api/clip_upscale  {clip, engine}                a new clip, twice as wide and high
POST /api/clip_delete   {file}                        a result (picture, clip or sound) and its records go to ~/.Trash/
POST /api/clip_picture  {set, engine, prompt, picture, aspect, seed, style_id, negative}   a new picture with the pose or the face of another

`clip`, `dialogue` and `sfx` are "<set>/<path>" inside projects/prompts/. The mixed clip is videos/single_*_mix.mp4 with a
.render.json that carries the clip's own prompt, so the Prompt Library files it under the same prompt (gallery.py).
Each POST takes async: true and then runs as a render job (render_jobs.py)."""
from __future__ import annotations

import binascii
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import post_tools
import sfx_local
import templates
from bookkit import KOKORO_VOICES

from . import engines, gallery, pipeline_engines, render_jobs
from .api import Request, route
from .common import PlanError
from .config import ROOT
from .log import get_logger

log = get_logger("clip_audio")

MAX_TEXT = 1000
_ACCENTS = {"a": "American", "b": "British"}
GEMINI_VOICES = ("Aoede", "Kore", "Leda", "Zephyr", "Puck", "Charon", "Fenrir", "Orus")
SFX_ENGINES = {
    "openverse": "Real recordings: Openverse, free to use (online)",
    "synth": "Built-in synthesiser: rain, wind, steps... (this computer, fastest)",
}
# balance -> (label, dialogue loudness, effects loudness in LUFS; None = left out, effects dip while someone speaks)
BALANCES: dict[str, tuple[str, float | None, float | None, bool]] = {
    "duck": ("Voice first: effects dip while someone speaks", -16.0, -22.0, True),
    "voice": ("Voice first: effects stay low all the time", -16.0, -30.0, False),
    "even": ("Even: voice and effects at the same level", -18.0, -18.0, False),
    "effects": ("Effects first: voice in the background", -26.0, -16.0, False),
    "dialogue_only": ("Dialogue only", -16.0, None, False),
    "sfx_only": ("Sound effects only", None, -18.0, False),
}
MUSIC_LUFS = -26.0                                         # under everything else
MUSIC_ALONE_LUFS = -16.0                                   # music with nothing over it (full test 02 version b was -25 LUFS)
LIPSYNC = {"musetalk": "MuseTalk (natural, this computer)", "latentsync": "LatentSync (sharpest mouth, slower)",
           "liveportrait": "LivePortrait (sharp lips)", "wav2lip": "Wav2Lip (fastest)"}
ASPECTS = {"16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024), "4:3": (1152, 896), "3:4": (896, 1152), "4:5": (896, 1120),
           "21:9": (1536, 640)}                            # sizes SDXL was made for
STARTS = {"0": "At the start", "0.5": "After half a second", "1": "After 1 second", "2": "After 2 seconds",
          "middle": "In the middle of the clip", "end": "So it ends with the clip"}
OVERFLOWS = {"hold": "Hold the last picture until it is finished", "speed": "Speak faster to fit (up to 1.5x)", "cut": "Cut it at the end of the clip"}


# ---------------------------------------------------------------- what the pull-downs offer
def _kokoro_label(voice: str) -> str:
    who = {"f": "woman", "m": "man"}.get(voice[1:2], "voice")
    return f"{voice.split('_', 1)[-1].title()} ({_ACCENTS.get(voice[:1], 'other')} {who})"


def voice_engines() -> list[dict[str, Any]]:
    """The voice engines that can run now, each with its voices [{id, label}]."""
    import run_gemini_omni
    from . import routes_post
    out: list[dict[str, Any]] = []
    if routes_post.find_kokoro_python():
        out.append({"id": "kokoro", "label": "Kokoro (this computer, fast)", "voices": [{"id": v, "label": _kokoro_label(v)} for v in KOKORO_VOICES]})
    if routes_post._indextts2_paths():
        lib = [k for k, v in routes_post._voice_library_load().items() if isinstance(v, dict) and _library_wav(k)]
        if lib:
            out.append({"id": "indextts2", "label": "IndexTTS: your saved character voices (this computer)", "voices": [{"id": k, "label": k.title()} for k in sorted(lib)]})
    copied = [{"id": "own", "label": "Chatterbox's own voice"}] + [
        {"id": k, "label": f"{k.title()} (copied from your saved voice)"} for k in sorted(routes_post._voice_library_load()) if _library_wav(k)]
    own = {"chatterbox_turbo": copied, "qwen3_tts": [{"id": k, "label": v} for k, v in engines.QWEN_VOICES.items()]}
    out += [{**e, "voices": own[e["id"]]} for e in engines.listing("voice")]
    if run_gemini_omni.get_gemini_api_key():
        out.append({"id": "gemini-tts", "label": "Gemini voices (online, uses your key)", "voices": [{"id": v, "label": v} for v in GEMINI_VOICES]})
    return out


def _library_wav(name: str) -> Path | None:
    """The saved voice recording of a character in the cross-film voice library."""
    from . import routes_post
    entry = routes_post._voice_library_load().get(name)
    wav = routes_post.VOICE_LIBRARY_DIR / Path(str(entry.get("wav_file") or "-")).name if isinstance(entry, dict) else None
    return wav if wav and wav.is_file() and wav.stat().st_size > 100 else None


def clips(limit: int = 60) -> list[dict[str, Any]]:
    """The clips made in Create Anything, newest first, without the ones that already got sound here."""
    def picture(key: str) -> str:                          # the prompt as "Use this" fills it in: without its sound sentence
        return gallery._prompt_key(templates.split_audio({"id": "", "kind": "video", "prompt": key + "."})["video_prompt"])

    items = [{"file": i["file"], "model": i["model"], "prompt": picture(key), "mtime": i["mtime"]}
             for key, found in gallery.prompt_set_results().items() for i in found
             if i["kind"] == "video" and "_mix" not in Path(i["file"]).name]
    return sorted(items, key=lambda i: -i["mtime"])[:limit]


@route("GET", "/api/clip_audio")
def _options(r: Request):
    from . import routes_post
    here = routes_post._detect_local_lipsync_engines()
    pairs = lambda d: [{"id": k, "label": v if isinstance(v, str) else v[0]} for k, v in d.items()]  # noqa: E731
    return {"voice_engines": voice_engines(), "sfx_engines": engines.listing("sfx") + pairs(SFX_ENGINES),
            "music_engines": engines.listing("music"), "upscalers": engines.listing("upscale"), "picture_engines": engines.listing("picture"),
            "lipsyncs": [o for o in pairs(LIPSYNC) if here.get(o["id"])], "balances": pairs(BALANCES),
            "starts": pairs(STARTS), "overflows": pairs(OVERFLOWS), "clips": clips()}


# ---------------------------------------------------------------- helpers
def _set_dir(name: Any) -> tuple[str, Path]:
    slug = re.sub(r"[^a-z0-9_]+", "_", str(name or "").strip().lower()).strip("_")[:40] or "single_refs"
    d = gallery.PROMPT_SETS / slug
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "promptset.json").exists():
        (d / "promptset.json").write_text(json.dumps({"type": "prompts"}), encoding="utf-8")
    (d / "audio").mkdir(exist_ok=True)
    return slug, d


def _media(rel: Any, suffix: str, what: str) -> Path:
    """"<set>/<path>" from the page -> the file, only inside projects/prompts/."""
    base = gallery.PROMPT_SETS.resolve()
    f = (base / str(rel or "")).resolve()
    if base not in f.parents or f.suffix.lower() != suffix or not f.is_file():
        raise PlanError(f"{what} was not found: make or pick it again")
    return f


def _text(r: Request, what: str) -> str:
    text = str(r.body.get("text") or "").strip()
    if not text:
        raise PlanError(f"Type the {what} first.")
    if len(text) > MAX_TEXT:
        raise PlanError(f"The {what} is {len(text)} characters; at most {MAX_TEXT}.")
    return text


def _as_job(r: Request, label: str, fn) -> Any:
    if not r.body.get("async"):
        return fn(r)
    body = {k: v for k, v in r.body.items() if k != "async"}
    return render_jobs.submit_render_job(label, lambda: fn(Request(query=r.query, body=body)))


MUSIC_LONGEST = 300.0          # music under a whole short film; make_sound loops the engine's piece with a crossfade


def _length(body: dict, longest: float = 30.0) -> float:
    try:
        return max(1.0, min(longest, float(body.get("seconds") or 6)))
    except (TypeError, ValueError):
        raise PlanError("seconds must be a number") from None


def _stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]


def _ffmpeg(args: list[str], timeout: float = 300) -> None:
    r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-y", *args], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise PlanError(f"FFmpeg could not make the sound: {(r.stderr or '').strip()[-300:]}")


def _seconds(f: Path) -> float:
    """The length of a clip or sound, from FFmpeg itself (ffprobe is not always installed)."""
    r = subprocess.run([post_tools._ffmpeg_bin(), "-hide_banner", "-i", str(f)], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr or "")
    if not m:
        raise PlanError(f"{f.name} cannot be read: make it again")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def _has_sound(f: Path) -> bool:
    """Whether a clip has a sound track (FFmpeg's own report, as _seconds)."""
    r = subprocess.run([post_tools._ffmpeg_bin(), "-hide_banner", "-i", str(f)], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    return bool(re.search(r"Stream #\S+.*: Audio:", r.stderr or ""))


def _pick(body: dict, key: str, options: dict, default: str) -> str:
    v = str(body.get(key) if body.get(key) is not None else default)
    if v not in options:
        raise PlanError(f"unknown {key.replace('_', ' ')} {v!r}")
    return v


def _volume(body: dict, key: str) -> float:
    """100 (percent) -> 1.0"""
    try:
        v = float(body.get(key) if body.get(key) is not None else 100)
    except (TypeError, ValueError):
        raise PlanError(f"{key.replace('_', ' ')} must be a number") from None
    if not 0 <= v <= 200:
        raise PlanError(f"{key.replace('_', ' ')} must be 0 to 200 percent")
    return v / 100


# ---------------------------------------------------------------- 1. dialogue
def dialogue_lines(text: str) -> list[tuple[int, str]]:
    """[(speaker 0 or 1, words)], one per typed line. "B: ..." is the second voice, "A: ..." or no letter the first."""
    out = []
    for ln in text.splitlines():
        m = re.match(r"\s*([ABab])\s*:\s*(.*)$", ln)
        who, words = (1 if m[1].lower() == "b" else 0, m[2]) if m else (0, ln)
        if words.strip():
            out.append((who, words.strip().strip('"“”')))
    return out


@route("POST", "/api/clip_dialogue")
def _clip_dialogue(r: Request):
    return _as_job(r, "clip:dialogue", _make_dialogue)


def _make_dialogue(r: Request) -> dict[str, Any]:
    from . import routes_post
    lines = dialogue_lines(_text(r, "dialogue"))
    if not lines:
        raise PlanError("Type the dialogue first.")
    known = {e["id"]: [v["id"] for v in e["voices"]] for e in voice_engines()}
    engine = str(r.body.get("engine") or next(iter(known), ""))
    if engine not in known:
        raise PlanError("That voice engine is not ready on this computer: pick another one.")
    voice = str(r.body.get("voice") or known[engine][0])
    voices = (voice, str(r.body.get("voice2") or "") or voice)
    if any(v not in known[engine] for v in voices):
        raise PlanError("unknown voice: pick one from the list")
    slug, d = _set_dir(r.body.get("set"))
    out = d / "audio" / f"dialogue_{_stamp()}.wav"
    with tempfile.TemporaryDirectory(prefix="studio-dlg-") as td:
        parts = [Path(td) / f"{i:03d}.wav" for i in range(len(lines))]
        if engine == "indextts2":                          # all lines in one process: its model loads once
            render_jobs.report(phase="dialogue", progress=0.1, label="Speaking the lines (IndexTTS)")
            made = routes_post._render_lines_indextts2([{"text": t, "ref_wav": _library_wav(voices[w]), "emotion": "", "note": "",
                                                          "wav_path": p, "character": voices[w], "lang": "EN"} for (w, t), p in zip(lines, parts)])
            bad = next((m["error"] for m in made if not m["ok"]), "")
            if bad:
                raise PlanError(f"IndexTTS could not speak a line: {bad}")
        elif engine in pipeline_engines.VOICE_ENGINES:
            made = engines.run(engine, [pipeline_engines.voice_item(engine, t, p, voice=voices[w], ref=_library_wav(voices[w]))
                                        for (w, t), p in zip(lines, parts)])
            bad = next((m["error"] for m in made if not m["ok"]), "")
            if bad:
                raise PlanError(f"{engines.ENGINES[engine]['label']} could not speak a line: {bad}")
        else:
            for i, ((w, t), p) in enumerate(zip(lines, parts)):
                render_jobs.check_cancelled()
                render_jobs.report(phase="dialogue", progress=i / len(lines), step=i + 1, total=len(lines), label="Speaking line")
                if engine == "kokoro":
                    routes_post._render_line_kokoro(t, voices[w], "american", 1.0, p)
                else:
                    routes_post._render_line_gemini_tts(t, "", "american", "natural", "", p, gemini_voice=voices[w])
        render_jobs.check_cancelled()
        n = len(parts)                                     # one mono track with a short breath between the lines
        graph = "".join(f"[{i}:a]aresample=48000,aformat=sample_fmts=s16:channel_layouts=mono{',apad=pad_dur=0.3' if i < n - 1 else ''}[a{i}];" for i in range(n))
        graph += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[out]"
        _ffmpeg([x for p in parts for x in ("-i", str(p))] + ["-filter_complex", graph, "-map", "[out]", str(out)])
    rel = out.relative_to(gallery.PROMPT_SETS).as_posix()
    return {"status": "ok", "file": rel, "url": f"/file/{rel}", "seconds": round(_seconds(out), 2), "engine": engine, "voice": voice, "set": slug}


# ---------------------------------------------------------------- 2. sound effects
def sfx_cues(text: str) -> list[str]:
    """"distant traffic hum and light rain" -> its separate sounds (at most 5), so each can be looked up."""
    return [c.strip(" .") for c in re.split(r"[,;\n]+|\band\b|\bwith\b", text) if c.strip(" .")][:5]


@route("POST", "/api/clip_sfx")
def _clip_sfx(r: Request):
    return _as_job(r, "clip:sfx", _make_sfx)


def _make_sfx(r: Request) -> dict[str, Any]:
    text = _text(r, "sound effects")
    engine = _pick(r.body, "engine", {**SFX_ENGINES, **{e["id"]: "" for e in engines.listing("sfx")}}, "synth")
    seconds = _length(r.body)
    clip = None
    if engine == "mmaudio_video":                          # it watches the clip, so the sound is as long as the clip
        if not r.body.get("clip"):
            raise PlanError("This engine watches the video: make the video first, or pick one in the Video list.")
        clip = _media(r.body.get("clip"), ".mp4", "The video")
        seconds = min(30.0, _seconds(clip))
    slug, d = _set_dir(r.body.get("set"))
    out = d / "audio" / f"sfx_{_stamp()}.wav"
    warnings: list[str] = []
    credits: list[str] = []
    render_jobs.report(phase="sfx", progress=0.1, label="Making the sound effects")
    if engine == "synth":
        from . import routes_post
        layers = routes_post._synth_custom_text_foley_wav(out, text, int(-(-seconds // 1)))
        if layers == ["warm_ambience"]:
            warnings.append("The built-in synthesiser knows none of these sounds, so it made a soft background tone. Try MMAudio or Real recordings.")
    elif engine == "openverse":
        warnings, credits = _recordings(text, out, seconds)
    elif clip:
        pipeline_engines.sound_for_clips(text, [(clip, seconds)], out)
    else:
        pipeline_engines.make_sound(engine, text, out, seconds, kind="sfx")
    render_jobs.check_cancelled()
    rel = out.relative_to(gallery.PROMPT_SETS).as_posix()
    if credits:
        out.with_name(out.name + ".json").write_text(json.dumps({"text": text, "credits": credits}, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "ok", "file": rel, "url": f"/file/{rel}", "seconds": round(_seconds(out), 2), "engine": engine,
            "warnings": warnings, "credits": credits, "set": slug}


def _recordings(text: str, out: Path, seconds: float) -> tuple[list[str], list[str]]:
    """One recording per sound, played together. (warnings for sounds that were not found, credits)"""
    missing, credits = [], []
    with tempfile.TemporaryDirectory(prefix="studio-sfx-") as td:
        found: list[Path] = []
        for i, cue in enumerate(sfx_cues(text)):
            render_jobs.check_cancelled()
            hit = sfx_local.pick_openverse_candidate(sfx_local.search_openverse(cue))
            part = Path(td) / f"{i}.wav"
            try:
                if hit is None:
                    raise sfx_local.SFXError("no match")
                sfx_local.download_and_convert(str(hit["url"]), part, seconds)
            except (sfx_local.SFXError, OSError) as e:
                log.info("no recording for %r: %s", cue, e)
                missing.append(cue)
                continue
            found.append(part)
            credits.append(str(hit.get("attribution") or hit.get("title") or cue))
        if not found:
            raise PlanError("No free recording was found for these sounds (or this computer is offline). Use simpler words, such as 'rain, thunder', or pick another engine.")
        n = len(found)
        graph = "".join(f"[{i}:a]loudnorm=I=-20:TP=-2,aresample=48000[a{i}];" for i in range(n)) + "".join(f"[a{i}]" for i in range(n))
        _ffmpeg([x for p in found for x in ("-stream_loop", "-1", "-i", str(p))] +
                ["-filter_complex", f"{graph}amix=inputs={n}:normalize=0,alimiter=limit=0.9[out]", "-map", "[out]", "-t", f"{seconds:.2f}", str(out)])
    return ([f"No free recording was found for: {', '.join(missing)}."] if missing else []), credits


# ---------------------------------------------------------------- 3. music
@route("POST", "/api/clip_music")
def _clip_music(r: Request):
    return _as_job(r, "clip:music", _make_music)


def _make_music(r: Request) -> dict[str, Any]:
    text = _text(r, "music")
    engine = str(r.body.get("engine") or "musicgen")
    slug, d = _set_dir(r.body.get("set"))
    out = d / "audio" / f"music_{_stamp()}.wav"
    pipeline_engines.make_sound(engine, text, out, _length(r.body, MUSIC_LONGEST), kind="music")   # was 30 s: no score for a 2-min film (full test 02)
    render_jobs.check_cancelled()
    rel = out.relative_to(gallery.PROMPT_SETS).as_posix()
    return {"status": "ok", "file": rel, "url": f"/file/{rel}", "seconds": round(_seconds(out), 2), "engine": engine, "set": slug}


# ---------------------------------------------------------------- 4. the mix
def _made_from(clip: Path) -> tuple[str, str, str]:
    """(its "<set>/<path>", its prompt, its model) of a clip made in Create Anything."""
    rel = clip.relative_to(gallery.PROMPT_SETS.resolve()).as_posix()
    prompt, model = next(((key, i["model"]) for key, found in gallery.prompt_set_results().items() for i in found if i["file"] == rel), ("", ""))
    return rel, prompt, model


def _lip_synced(engine: str, clip: Path, dlg: Path, work: Path, *, at: float, tempo: float, length: float, hold: float) -> Path:
    """The clip with its mouth moved to the dialogue, as long as the mix will be."""
    from . import lipsync_router, routes_post
    if not routes_post._detect_local_lipsync_engines().get(engine):
        raise PlanError(f"{LIPSYNC[engine]} is not installed on this computer: pick another one, or None.")
    render_jobs.report(phase="lipsync", progress=0.35, label=f"Moving the lips ({LIPSYNC[engine].split(' (')[0]})")
    wav, src, out = work / "say.wav", clip, work / "lips.mp4"
    _ffmpeg(["-i", str(dlg), "-af", f"loudnorm=I=-16:TP=-1.5,atempo={tempo:.4f},aresample=16000,adelay={int(at * 1000)}:all=1,apad", "-ac", "1",
             "-ar", "16000", "-t", f"{length:.3f}", str(wav)])
    if hold:
        src = work / "long.mp4"
        _ffmpeg(["-i", str(clip), "-vf", f"tpad=stop_mode=clone:stop_duration={hold:.3f}", "-an", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p",
                 "-t", f"{length:.3f}", str(src)])
    try:
        with engines.on_gpu(engine, engines.LIPSYNC_VRAM[engine]):
            if engine == "musetalk":
                lipsync_router.run_musetalk(ROOT, src, wav, out, 0, sys.executable)
            elif engine == "latentsync":
                routes_post._run_latentsync_clip(ROOT / ".local_ai" / "LatentSync", src, wav, out)
            else:
                (lipsync_router.run_wav2lip if engine == "wav2lip" else lipsync_router.run_liveportrait)(ROOT, src, wav, out, sys.executable)
    except subprocess.TimeoutExpired as e:
        raise PlanError(f"{LIPSYNC[engine].split(' (')[0]} was stopped after {e.timeout / 60:.0f} minutes: use a shorter clip, or close other programs that use the graphics card.") from e
    except RuntimeError as e:
        raise PlanError(str(e)) from e
    render_jobs.check_cancelled()
    return out


@route("POST", "/api/clip_mix")
def _clip_mix(r: Request):
    return _as_job(r, "clip:mix", _make_mix)


def _make_mix(r: Request) -> dict[str, Any]:
    b = r.body
    clip = _media(b.get("clip"), ".mp4", "The clip")
    balance = _pick(b, "balance", BALANCES, "duck")
    start, overflow = _pick(b, "start", STARTS, "0"), _pick(b, "overflow", OVERFLOWS, "hold")
    _, dlg_lufs, sfx_lufs, duck = BALANCES[balance]
    dlg = _media(b["dialogue"], ".wav", "The dialogue") if b.get("dialogue") and dlg_lufs is not None else None
    # narration: a voice over the shot, never lip-synced; the dialogue starts after it (full test 02, version f)
    narr = _media(b["narration"], ".wav", "The narration") if b.get("narration") and dlg_lufs is not None else None
    sfx = _media(b["sfx"], ".wav", "The sound effects") if b.get("sfx") and sfx_lufs is not None else None
    music = _media(b["music"], ".wav", "The music") if b.get("music") and balance not in ("dialogue_only", "sfx_only") else None
    # keep_sound: the clip's own sound stays under what is added (a joined film's effects or voices under its score;
    # before, a mix always replaced it: full test 02, versions h and i)
    lips = str(b.get("lipsync") or "none")
    own = bool(b.get("keep_sound")) and lips == "none" and _has_sound(clip)      # a lip-synced clip's sound is not the clip's
    # own_speech: the clip says its own line (a video model that speaks, Pika H3 Flex): its sound is a voice, at the
    # dialogue's loudness with the rest dipping under it, and a narration plays first over the held first picture so
    # the two never talk over each other (full test 02, versions f and i: the narration buried the line)
    speaks = own and bool(b.get("own_speech")) and dlg_lufs is not None
    if speaks and dlg:
        raise PlanError("The clip speaks its own line: leave the dialogue out, or switch off 'The clip speaks'.")
    if lips != "none" and lips not in LIPSYNC:
        raise PlanError("unknown lip sync engine")
    if lips != "none" and not dlg:
        raise PlanError("Lip sync needs dialogue: make the dialogue first, or set Lip sync to None.")
    if not dlg and not narr and not sfx and not music and not own:
        need = {"dialogue_only": "dialogue", "sfx_only": "sound effects"}.get(balance, "dialogue, sound effects or music")
        raise PlanError(f"Make the {need} first, then mix.")
    dlg_vol, sfx_vol, music_vol = _volume(b, "dialogue_volume"), _volume(b, "sfx_volume"), _volume(b, "music_volume")
    render_jobs.report(phase="mix", progress=0.3, label="Mixing")

    total = _seconds(clip)
    warnings: list[str] = []
    args, graph, hold, at, tempo = ["-i", str(clip)], [], 0.0, 0.0, 1.0
    fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    told = _seconds(narr) if narr else 0.0                 # the narration plays from the start; the dialogue follows it
    end = told
    lead = told + 0.3 if speaks and narr else 0.0          # the first picture held while the narration is told
    if dlg:
        said = _seconds(dlg)
        at = {"middle": max(0.0, (total - said) / 2), "end": max(0.0, total - said)}.get(start, 0.0) if start in ("middle", "end") else float(start)
        at = min(at, max(0.0, total - 0.5))
        if narr:
            at = max(at, told + 0.3)
        over = at + said - total
        if over > 0.05:
            if overflow == "hold":
                hold = over + 0.3
            elif overflow == "speed":
                tempo = min(1.5, said / max(0.5, total - at))
                if at + said / tempo > total + 0.05:
                    warnings.append("The dialogue is too long for this clip even at 1.5x, so its end is cut. Use a longer clip or 'Hold the last picture'.")
            else:
                warnings.append(f"The last {over:.1f} s of the dialogue are cut: the clip is too short.")
        end = max(end, at + said / tempo)
    if narr and not dlg and not lead and told > total + 0.05:
        if overflow == "hold":
            hold = told - total + 0.3
        else:
            warnings.append(f"The last {told - total:.1f} s of the narration are cut: the clip is too short.")
    n = 1                                                  # the next input's number (0 is the clip)
    if dlg:
        args += ["-i", str(dlg)]
        graph.append(f"[{n}:a]loudnorm=I={dlg_lufs}:TP=-1.5,atempo={tempo:.4f},{fmt},volume={dlg_vol:.2f},adelay={int(at * 1000)}:all=1,apad[dlg]")
        n += 1
    if narr:
        args += ["-i", str(narr)]
        graph.append(f"[{n}:a]loudnorm=I={dlg_lufs}:TP=-1.5,{fmt},volume={dlg_vol:.2f},apad[narr]")
        n += 1
    length = lead + total + hold
    if sfx:
        args += ["-stream_loop", "-1", "-i", str(sfx)]     # shorter than the clip: it starts again
        fade = min(0.5, length / 4)
        graph.append(f"[{n}:a]atrim=0:{length:.3f},loudnorm=I={sfx_lufs}:TP=-1.5,{fmt},volume={sfx_vol:.2f},"
                     f"afade=t=in:d=0.1,afade=t=out:st={length - fade:.3f}:d={fade:.3f}[sfx]")
        n += 1
    if music:
        args += ["-stream_loop", "-1", "-i", str(music)]
        alone = not (dlg or narr or sfx or own)             # the only sound: a score at full level, not a bed at -26 LUFS
        graph.append(f"[{n}:a]atrim=0:{length:.3f},loudnorm=I={MUSIC_ALONE_LUFS if alone else MUSIC_LUFS}:TP=-2,{fmt},volume={music_vol:.2f},"
                     f"afade=t=in:d=0.3,afade=t=out:st={max(0.0, length - 1):.3f}:d=1[music]")
        n += 1
    if own:
        level = f"loudnorm=I={dlg_lufs}:TP=-1.5,{fmt},volume={dlg_vol:.2f}," if speaks else f"{fmt},"
        # apad=whole_dur, not apad,atrim: after loudnorm, atrim drops adelay's silence (FFmpeg 7; the line played at 0 s)
        graph.append(f"[0:a]{level}adelay={int(lead * 1000)}:all=1,apad=whole_dur={length:.3f}[own]")
    voices = [v for v, there in (("dlg", dlg), ("narr", narr), ("own", speaks)) if there]
    if len(voices) == 2:                                   # one voice bus: the voices never overlap
        graph.append(f"[{voices[0]}][{voices[1]}]amix=inputs=2:normalize=0[voice]")
        voices = ["voice"]
    under = [name for name, there in (("sfx", sfx), ("music", music)) if there]
    if own and not voices:                                 # the clip's own sound leads: music dips under it
        voices = ["own"]
    elif own and not speaks:
        under.append("own")
    if voices and under and duck:                          # everything under the voice dips while someone speaks
        v = voices[0]
        graph.append(f"[{v}]asplit={len(under) + 1}[{v}]" + "".join(f"[key{u}]" for u in under))
        graph += [f"[{u}][key{u}]sidechaincompress=threshold=0.02:ratio=8:attack=40:release=400[{u}2]" for u in under]
        under = [u + "2" for u in under]
    parts = voices + under
    graph.append("".join(f"[{x}]" for x in parts) + (f"amix=inputs={len(parts)}:normalize=0," if len(parts) > 1 else "") + "alimiter=limit=0.95[a]")
    video = ["-c:v", "copy"]
    if hold or lead:
        graph.append(f"[0:v]tpad=start_mode=clone:start_duration={lead:.3f}:stop_mode=clone:stop_duration={hold:.3f}[v]")
        video = ["-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p"]

    set_dir = gallery.PROMPT_SETS / clip.relative_to(gallery.PROMPT_SETS.resolve()).parts[0]
    out = set_dir / "videos" / f"single_{_stamp()}_mix.mp4"
    out.parent.mkdir(exist_ok=True)
    part = out.with_name(out.name + ".part")               # renamed when it is whole, so no half-made clip is listed
    work = Path(tempfile.mkdtemp(prefix="studio-mix-"))
    try:
        if lips != "none" and dlg:
            args[1] = str(_lip_synced(lips, clip, dlg, work, at=at, tempo=tempo, length=length, hold=hold))
            graph = [g for g in graph if not g.startswith("[0:v]")]
            hold, video = 0.0, ["-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p"]
            render_jobs.report(phase="mix", progress=0.9, label="Mixing")
        _ffmpeg([*args, "-filter_complex", ";".join(graph), "-map", "[v]" if hold or lead else "0:v:0", "-map", "[a]", *video,
                 "-c:a", "aac", "-b:a", "192k", "-t", f"{length:.3f}", "-movflags", "+faststart", "-f", "mp4", str(part)])
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)

    rel_clip, prompt, model = _made_from(clip)
    rel = out.relative_to(gallery.PROMPT_SETS).as_posix()
    out.with_name(out.name + ".render.json").write_text(json.dumps({
        "mode": "video", "prompt": prompt, "model": f"{model} + sound".strip(" +"), "mixed_from": rel_clip, "dialogue": b.get("dialogue") if dlg else "", "narration": b.get("narration") if narr else "", "own_speech": speaks,
        "sfx": b.get("sfx") if sfx else "", "music": b.get("music") if music else "", "lipsync": lips, "balance": balance, "start": start, "overflow": overflow, "dialogue_volume": dlg_vol, "sfx_volume": sfx_vol,
        "duration": round(length, 2), "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "ok", "file": rel, "url": f"/file/{rel}", "seconds": round(length, 2), "warnings": warnings, "prompt": prompt}


# ---------------------------------------------------------------- 5. upscaling
@route("POST", "/api/clip_upscale")
def _clip_upscale(r: Request):
    return _as_job(r, "clip:upscale", _make_upscale)


def _make_upscale(r: Request) -> dict[str, Any]:
    clip = _media(r.body.get("clip"), ".mp4", "The clip")
    engine = str(r.body.get("engine") or "")
    if engines.ENGINES.get(engine, {}).get("kind") != "upscale":
        raise PlanError("unknown upscaler")
    rel_clip, prompt, model = _made_from(clip)
    set_dir = gallery.PROMPT_SETS / Path(rel_clip).parts[0]
    out = set_dir / "videos" / f"single_{_stamp()}{'_mix' if '_mix' in clip.name else ''}_up.mp4"
    res = engines.run_one(engine, {"video": str(clip), "out": str(out)})
    out.with_name(out.name + ".render.json").write_text(json.dumps({
        "mode": "video", "prompt": prompt, "model": f"{model} + 2x".strip(" +"), "upscaled_from": rel_clip, "upscaler": engine,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, ensure_ascii=False), encoding="utf-8")
    rel = out.relative_to(gallery.PROMPT_SETS).as_posix()
    return {"status": "ok", "file": rel, "url": f"/file/{rel}", "seconds": round(_seconds(out), 2), "size": res.get("size", ""), "engine": engine}


# ---------------------------------------------------------------- delete a result
@route("POST", "/api/clip_delete")
def _clip_delete(r: Request):
    """Only a finished picture, clip or sound of a prompt set. Its reduced sample in the Prompt Library stays."""
    from . import cleanup
    rel = str(r.body.get("file") or "")
    suffix = Path(rel).suffix.lower()
    f = _media(rel, suffix, "That file")
    parts = f.relative_to(gallery.PROMPT_SETS.resolve()).parts
    if len(parts) < 3 or (parts[1], suffix) not in {("images", ".png"), ("videos", ".mp4"), ("audio", ".wav")}:
        raise PlanError("only a picture, clip or sound made here can be deleted")
    paths = [p for p in (f, f.with_name(f.name + ".render.json"), f.with_name(f.name + ".json")) if p.is_file()]
    try:
        done = cleanup.move_to_trash([p.relative_to(cleanup.ROOT.resolve()).as_posix() for p in paths], "pistachio-deleted")
    except OSError as e:
        raise PlanError(f"{f.name} is in use: stop the render or player that uses it, then delete it again ({e.strerror or e})") from e
    return {"status": "ok", "file": "/".join(parts), "trash": done["trash"]}


# ---------------------------------------------------------------- pictures from a pose or a face
@route("POST", "/api/clip_picture")
def _clip_picture(r: Request):
    return _as_job(r, "clip:picture", _make_picture)


def _make_picture(r: Request) -> dict[str, Any]:
    b = r.body
    engine, prompt = str(b.get("engine") or ""), str(b.get("prompt") or "").strip()
    if engine not in pipeline_engines.PICTURE_ENGINES:
        raise PlanError("unknown picture engine")
    if not prompt:
        raise PlanError("Say what the new picture shows first.")
    w, h = ASPECTS.get(str(b.get("aspect") or "16:9"), ASPECTS["16:9"])
    try:
        seed = max(0, int(b.get("seed") or 0))
    except (TypeError, ValueError):
        raise PlanError("seed must be a whole number") from None
    import character_types_registry as ctr
    style = (ctr.get_style(str(b["style_id"])) if b.get("style_id") else None) or {}      # the Visual Style picked above the frames
    text = f"{prompt}. Style: {style['positives']}" if style.get("positives") else prompt
    negative = ", ".join(str(x) for x in (b.get("negative"), style.get("negatives")) if x)
    slug, d = _set_dir(b.get("set"))
    with tempfile.TemporaryDirectory(prefix="studio-pic-") as td:
        if b.get("image_base64"):
            from . import upload_validation
            try:
                raw, ext = upload_validation.decode_verified_base64(str(b["image_base64"]), kind="image", min_bytes=64)
            except (ValueError, binascii.Error) as e:
                raise PlanError(f"that picture cannot be read: {e}") from e
            src = Path(td) / ("in." + str(ext).lstrip("."))
            src.write_bytes(raw)
        else:
            src = _media(str(b.get("picture") or "").removeprefix("projects/prompts/"), Path(str(b.get("picture") or "")).suffix.lower(), "The picture")
            if src.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                raise PlanError("pick a PNG, JPEG or WebP picture")
        out = d / "images" / f"single_{_stamp()}.png"
        engines.run_one(engine, {"text": text, "negative": negative, "picture": str(src), "width": w, "height": h, "seed": seed, "out": str(out)})
    out.with_name(out.name + ".render.json").write_text(json.dumps({
        "mode": "image", "prompt": prompt, "model": engine, "style_id": str(b.get("style_id") or ""), "seed": seed or None, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        indent=2, ensure_ascii=False), encoding="utf-8")
    rel = out.relative_to(gallery.PROMPT_SETS).as_posix()
    return {"status": "ok", "image_url": f"/file/{rel}", "url": f"/file/{rel}", "rel_path": f"projects/prompts/{rel}", "model": engine, "set": slug,
            "style_id": str(b.get("style_id") or ""), "used_reference": True}
