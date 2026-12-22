"""Step 20 Lip-Sync & Polish, run automatically to story_flow_requirements.md (STEP 20).

For every speaking shot (a Step 19 clip with a Step 16 dialogue WAV) the router decides, from the film's visual style
(Step 02 look) and the shot (Step 14 size and angle, the speaker's Step 11 archetype):

  * the engine: LatentSync 1.6 (live action, 3D), MuseTalk 1.5 (2D, anime, painterly, stop-motion, pixel art), Sonic
    (still portraits), LivePortrait driven by Wav2Lip and Wav2Lip alone (any style: the last fallbacks), a split pass
    (2D meets live action: each speaker through their own engine) or "prompt" (beaks, snouts and pie-eyed animals that
    face detectors cannot track: the mouth is driven by the Wan 2.2 motion prompt, templates A-C), with the style's
    parameters (lips_expression = guidance, inference steps, bbox_shift, a fixed seed);
  * the finisher after the sync: clean, claymation on twos (12 fps held in a 25 fps container), 16-bit pixel grid,
    chalk contrast, film grain / halftone (grain and LUTs go on after the sync so the patch matches the frame);
  * the preflight: no sync on wide shots (the mouth is too small) or profile shots (no bilateral landmarks); a
    two-shot needs one speaker per pass; lines over 10 s are split at pauses.

run_auto() then preps each pair (25 fps video, 16 kHz mono PCM WAV), syncs each segment with the routed engine (or a
fallback the style allows, then any installed one), joins the segments, applies the finisher, and writes a QC report and
SRT captions (lipsync/qc.json, lipsync/captions/<shot>.srt, lipsync/captions.srt). When docs/workflows/
master_lipsync_api.json (the ComfyUI graph saved in API format) exists and ComfyUI is running, that graph is used for
every engine: its nodes are found by title (Switch_Engine, Switch_Post, Switch_Angle, Prompt_Positive) and class.
The graphs of the requirements are kept in docs/workflows (master_lipsync_router.json, post_process_style_finisher.json,
wan22_to_latentsync16.json, UI format): open master_lipsync_router.json in ComfyUI and Save (API Format) as
master_lipsync_api.json to switch this path on.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("studio.lipsync_router")

FPS = 25                      # LatentSync / MuseTalk work at 25 fps: everything is resampled to it first
SAMPLE_RATE = 16000           # 16 kHz mono 16-bit PCM
MAX_SEGMENT_S = 10.0          # longer lines are split at a pause, else evenly
MIN_SEGMENT_S = 2.0
SEED = 1247                   # fixed so jaw motion stays the same from take to take
ENGINE_SWITCH = {"latentsync": 1, "musetalk": 2, "sonic": 3}
POST_SWITCH = {"clean": 1, "clay12": 2, "pixel": 3, "chalk": 4, "grain": 5, "halftone": 5}
MASTER_WORKFLOW = "docs/workflows/master_lipsync_api.json"
COMFY_TIMEOUT_S = 900.0       # a 10 s segment through Wan + Sonic can take minutes (the runner's default is 300 s)


@dataclass
class Route:
    """How one style is lip-synced."""
    engine: str                               # latentsync | musetalk | sonic | split | prompt
    lips_expression: float = 1.5              # LatentSync guidance (classifier-free guidance scale)
    steps: int = 25                           # LatentSync inference steps
    bbox_shift: int = 0                       # MuseTalk mouth-box shift
    dynamic_scale: float = 1.0                # Sonic motion scale
    finisher: str = "clean"
    alt: str = ""                             # the engine the style also allows
    note: str = ""


# The 23 styles of STEP 20's routing matrix (Groups A-D), by the style ids of character_types_registry.
STYLE_ROUTES: dict[str, Route] = {
    # Group A: live action & photorealistic cinema
    "live_action": Route("latentsync", 2.0, 35, note="native domain; keep the face crop at 512x512 or more"),
    "noir": Route("latentsync", 1.85, 30, finisher="grain",
                  note="sync before the B&W contrast and shadow crush so the landmarks stay locked"),
    "vintage_16mm": Route("latentsync", 1.7, 30, finisher="grain",
                          note="16mm grain and halation go on after the sync, or the patch looks too clean"),
    # Group B: stylized 3D, CGI & painterly 3D
    "pixar_3d": Route("latentsync", 1.5, 25, note="above 1.7 the skin drifts toward live-action pores"),
    "pixar_disney": Route("latentsync", 1.4, 25, dynamic_scale=1.1, alt="sonic",
                          note="frame chest-up if the face is small"),
    "painted_3d": Route("latentsync", 1.3, 22, note="follow with a 0.15 denoise pass of the style to restore brush strokes"),
    "arcane_painterly_3d": Route("musetalk", bbox_shift=0, note="keeps the brush strokes around the jaw"),
    "cyberpunk_3d": Route("latentsync", 1.7, 30, note="keeps magenta/cyan rim light on the lips"),
    "cinematic_moody_3d": Route("latentsync", 1.6, 30, note="some fill light must reach the mouth, or landmarks jitter"),
    "soft_3d_explainer": Route("musetalk", bbox_shift=-2, dynamic_scale=0.95, alt="sonic",
                               note="flat matte shading, no pores"),
    "spiderverse_3d": Route("musetalk", bbox_shift=0, finisher="halftone",
                            note="Ben-Day dots go on after the sync so the grid does not smear"),
    # Group C: 2D animation, anime & illustration
    "anime": Route("musetalk", 1.3, bbox_shift=0, note="LatentSync's MediaPipe fails on anime faces; MuseTalk's DWPose holds"),
    "ghibli_2d": Route("musetalk", 1.3, bbox_shift=-2, note="gentle pacing: fewer intermediate mouth shapes"),
    "cartoon_2d": Route("musetalk", 1.3, bbox_shift=3, note="wide cartoon jaws need a larger bbox_shift"),
    "vintage_1940s_2d": Route("musetalk", 1.3, bbox_shift=0, finisher="grain",
                              note="cel weave, tint and film dust after the sync"),
    "rubber_hose": Route("musetalk", 1.3, bbox_shift=4,
                         note="human-faced characters only; pie-eyed animals are driven by the motion prompt"),
    "comic_ink": Route("musetalk", 1.3, bbox_shift=0, note="speech bubbles and halftone in post"),
    "flat_vector": Route("prompt", note="lineless flat vector shapes are driven by motion prompt, never flesh mouth inpainting"),
    "watercolour": Route("prompt", note="watercolor line/wash art is driven by motion prompt"),
    "ukiyo_e": Route("prompt", note="woodblock print lines are driven by motion prompt"),
    "travel_poster": Route("prompt", note="flat lithograph poster art is driven by motion prompt"),
    "painted_sign": Route("prompt", note="hand-painted sign art is driven by motion prompt"),
    "scratchboard": Route("prompt", note="engraved scratchboard lines are driven by motion prompt"),
    "charcoal_sketch": Route("prompt", note="charcoal sketch lines are driven by motion prompt"),
    "stained_glass": Route("prompt", note="leaded stained-glass panes are driven by motion prompt"),
    "hybrid_2d_live_action": Route("split", 1.8, 30, bbox_shift=0,
                                   note="never one pass on both: live actor through LatentSync, 2D character through MuseTalk"),
    # Group D: stop-motion, puppets, pixel art & chalkboard (rigid/decal/pixel styles use prompt-driven jaw motion)
    "claymation": Route("musetalk", 1.3, bbox_shift=-2, finisher="clay12", note="sync at 25 fps, then hold frames on twos"),
    "toy_bricks": Route("prompt", finisher="clean", note="printed minifigure face decals are driven by motion prompt"),
    "plush_doll": Route("prompt", finisher="clay12", note="stitched/button-eye rag dolls are driven by motion prompt"),
    "papercraft": Route("prompt", finisher="clay12", note="layered cardstock cutouts are driven by motion prompt"),
    "paper_cutout": Route("prompt", finisher="clay12", note="paper cutout collages are driven by motion prompt"),
    "fabric_collage": Route("prompt", finisher="clay12", note="fabric-collage appliques are driven by motion prompt"),
    "glazed_ceramic": Route("prompt", finisher="clay12", note="rigid glazed porcelain figurines are driven by motion prompt"),
    "tin_toy": Route("prompt", finisher="clay12", note="stamped tin toys are driven by motion prompt"),
    "puppet_muppet": Route("musetalk", 1.2, bbox_shift=5,
                           note="humanoid felt faces only; beaked / snouted puppets are driven by the motion prompt"),
    "pixel_art_16bit": Route("prompt", finisher="pixel",
                             note="pixel sprites are driven by motion prompt and snapped to pixel grid"),
    "pixel_8bit_hud": Route("prompt", finisher="pixel",
                            note="8-bit pixel sprites are driven by motion prompt and snapped to pixel grid"),
    "chalkboard_doodle": Route("prompt", finisher="chalk",
                               note="chalkboard line drawings are driven by motion prompt"),
    "golden_neon_sketch": Route("prompt", note="luminous neon line sketches are driven by motion prompt"),
    "line_diagram": Route("prompt", note="minimal white hairlines are driven by motion prompt"),
}
# Styles outside the matrix, by their registry category.
CATEGORY_ROUTES: dict[str, Route] = {
    "Live-Action & Film": Route("latentsync", 1.9, 30),
    "3D & Digital": Route("latentsync", 1.5, 25),
    "Stop-Motion & Tactile": Route("prompt", finisher="clay12"),
    "2D & Illustration": Route("musetalk", 1.3, bbox_shift=0),
    "Hybrid & 2D Realism": Route("musetalk", 1.3, bbox_shift=0),
    "Graphic & Experimental": Route("prompt"),
    "Game & Retro": Route("prompt", finisher="pixel"),
    "Retro & Game": Route("prompt", finisher="pixel"),
}
DEFAULT_ROUTE = Route("latentsync", 1.5, 25)

# Speakers with no human nose / chin landmarks: LatentSync and MuseTalk cannot track their jaw.
NON_FACE_ARCHETYPES = {
    "domestic_pet", "wild_mammal", "avian", "marine", "reptile", "insect", "creature", "winged_dragon", "kaiju",
    "talking_songbird", "woodland_critter", "living_object", "mecha", "elemental", "divine_presence",
    "angel_living_creature", "shadow_silhouette", "drawn_prop",
}
NON_FACE_WORDS = re.compile(r"\b(?:beak(?:ed)?|snout(?:ed)?|muzzle|bird|parrot|owl|duck|frog|dog|cat|fox|wolf|bear|"
                            r"horse|dragon|fish|monster|creature|pie[- ]eyed|inkblot|stitched\s+(?:mouth|smile)|button\s+eyes|"
                            r"rag\s*doll|plush|action\s+figure|plastic\s+soldier|minifigure|visor|helmeted)\b", re.IGNORECASE)
HUMAN_WORDS = re.compile(r"\b(?:boy|girl|man|woman|men|women|child|kid|teen|person|mom|dad|mother|father|grandma|"
                         r"grandpa|lady|gentleman|detective|human|shirt|jeans|dress|hoodie|skirt|trousers)\b", re.I)
DRAWN_ARCHETYPES = {"vintage_cartoon_sidekick", "chalkboard_mascot", "line_figure", "pixel_hero", "drawn_prop",
                    "paper_doll"}
WIDE_SIZES = re.compile(r"\b(?:EWS|ELS|XLS|VWS|WS|LS|EST|establishing|wide|long\s+shot|full\s+shot|aerial)\b",
                        re.IGNORECASE)
PROFILE_WORDS = re.compile(r"\b(?:profile|side[- ]on|side\s+view|from\s+behind|back\s+to\s+(?:the\s+)?camera)\b",
                           re.IGNORECASE)

# Wan 2.2 I2V templates (STEP 20, section 2) for speakers whose mouth is driven by the motion prompt.
PROMPT_TEMPLATES = {
    "puppet": ("hinged fabric mouth opening and closing rapidly in rhythmic speech cadences, slight bouncy hand-operated "
               "head bobbing with each syllable, locked-off camera",
               "human teeth, realistic human lips, wet tongue, morphing eyes, camera zoom, melting felt"),
    "rubber_hose": ("stretchy squash-and-stretch jaw opening wide and snapping shut in bouncy rhythmic speech, elastic "
                    "cheeks puffing slightly, static background",
                    "3d shading, photorealistic mouth, human teeth, modern anime eyes, camera pan"),
    "creature": ("lower jaw hinging open and closed in distinct conversational syllables, subtle throat and cheek "
                 "movement, expressive blinking eyes, steady camera",
                 "rubber bending beak, human lips inside beak, teeth on bird, warped eyes, camera shake"),
}


def style_route(look: str) -> Route:
    """The route of a Step 02 style id (aliases resolved; unknown styles by category, else LatentSync)."""
    key = str(look or "").strip().lower()
    try:
        import character_types_registry as ctr
        key = ctr.STYLE_ALIASES.get(key, key)
        if key in STYLE_ROUTES:
            return STYLE_ROUTES[key]
        rec = ctr.get_style(key) or {}
        return CATEGORY_ROUTES.get(str(rec.get("category") or ""), DEFAULT_ROUTE)
    except ImportError:
        return STYLE_ROUTES.get(key, DEFAULT_ROUTE)


def _speaker_kind(speaker: str, profile: dict[str, Any]) -> str:
    """'human', 'drawn' (a 2D cartoon in a hybrid film) or 'nonface' (no trackable human mouth)."""
    arche = str(profile.get("archetype") or "").strip().lower()
    if arche in NON_FACE_ARCHETYPES:
        return "nonface"
    if arche in DRAWN_ARCHETYPES:
        return "drawn"
    blob = f"{speaker} {profile.get('token', '')}"
    if not arche and NON_FACE_WORDS.search(blob) and not HUMAN_WORDS.search(blob):
        return "nonface"
    return "human"


def _template_for(look: str) -> str:
    if look == "puppet_muppet":
        return "puppet"
    if look == "rubber_hose":
        return "rubber_hose"
    return "creature"


def route_shot(look: str, pair: dict[str, Any], shot: dict[str, Any], profiles: dict[str, dict[str, Any]],
               audio_seconds: float = 0.0) -> dict[str, Any]:
    """The plan of one speaking shot: engine, parameters, finisher, segments and the preflight findings."""
    base = style_route(look)
    r = Route(**asdict(base))
    speaker = str(pair.get("speaker") or "")
    profile = profiles.get(speaker.lower()) or {}
    kind = _speaker_kind(speaker, profile)
    issues: list[str] = []
    size = f"{shot.get('type') or ''} {shot.get('size') or ''}"
    angle = f"{shot.get('angle') or ''} {shot.get('composition') or ''}"
    action = "sync"
    if kind == "nonface":
        r.engine = "prompt"
        action = "prompt"
        issues.append(f"{speaker or 'the speaker'} has no human mouth landmarks: the mouth is driven by the motion "
                      "prompt (Wan 2.2 template), not a lip-sync model.")
    elif r.engine == "split":
        r.engine = "musetalk" if kind == "drawn" else "latentsync"
        r.note = f"split pass: {speaker or 'this speaker'} through {r.engine}; mask one speaker per pass"
    if action == "sync" and WIDE_SIZES.search(size) and not re.search(r"\b(?:MS|MCU|CU|ECU|BCU|close|medium)\b", size, re.I):
        action = "skip"
        issues.append("wide shot: the mouth is too small to sync; lip-sync close-ups and medium shots only.")
    if action == "sync" and PROFILE_WORDS.search(angle):
        issues.append("profile angle: lip-sync needs both eyes and the mouth; use the front or 3/4 turnaround view.")
    if action == "sync" and pair.get("is_two_shot") and not pair.get("speaker_side"):
        issues.append("two-shot with no speaker side: one speaker per pass (choose the side or a face box).")
    segs = split_points(audio_seconds) if audio_seconds > MAX_SEGMENT_S else []
    return {
        "shot_id": pair.get("shot_id"),
        "speaker": speaker,
        "speaker_kind": kind,
        "action": action,                                       # sync | skip | prompt
        "engine": r.engine,
        "alt": r.alt,
        "params": {"lips_expression": r.lips_expression, "steps": r.steps, "bbox_shift": r.bbox_shift,
                   "dynamic_scale": r.dynamic_scale, "seed": SEED},
        "finisher": r.finisher,
        "note": r.note,
        "audio_seconds": round(audio_seconds, 2),
        "segments": segs,
        "template": PROMPT_TEMPLATES[_template_for(look)] if action == "prompt" else None,
        "issues": issues,
    }


def split_points(seconds: float, pauses: list[float] | None = None) -> list[list[float]]:
    """[start, end] pieces of at most MAX_SEGMENT_S, cut at the pause nearest each limit (else evenly)."""
    if seconds <= MAX_SEGMENT_S:
        return [[0.0, round(seconds, 3)]]
    pauses = sorted(p for p in (pauses or []) if MIN_SEGMENT_S < p < seconds - MIN_SEGMENT_S)
    cuts: list[float] = []
    start = 0.0
    while seconds - start > MAX_SEGMENT_S:
        window = [p for p in pauses if start + MIN_SEGMENT_S <= p <= start + MAX_SEGMENT_S]
        if window:
            cut = max(window)
        else:
            left = seconds - start
            n = int(-(-left // MAX_SEGMENT_S))
            cut = start + left / n
        cuts.append(round(cut, 3))
        start = cut
    edges = [0.0, *cuts, round(seconds, 3)]
    return [[edges[i], edges[i + 1]] for i in range(len(edges) - 1)]


# ------------------------------------------------------------------------------------------------- ffmpeg helpers
def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is not on PATH: Step 20 needs it to prepare clips and audio")
    return exe


def _run(cmd: list[str], timeout: int = 300) -> None:
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} failed: {(p.stderr or p.stdout)[-300:]}")


def prep_video(src: Path, out: Path) -> Path:
    """Constant 25 fps, visually lossless H.264, no audio."""
    _run([_ffmpeg(), "-y", "-v", "error", "-i", str(src), "-r", str(FPS), "-c:v", "libx264", "-crf", "16",
          "-pix_fmt", "yuv420p", "-an", str(out)])
    return out


def prep_audio(src: Path, out: Path) -> Path:
    """16 kHz, 16-bit mono PCM WAV."""
    _run([_ffmpeg(), "-y", "-v", "error", "-i", str(src), "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
          str(out)])
    return out


def media_seconds(path: Path) -> float:
    exe = shutil.which("ffprobe")
    if not exe or not path.is_file():
        return 0.0
    p = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    try:
        return float((p.stdout or "0").strip() or 0)
    except ValueError:
        return 0.0


def pauses_in(wav: Path, noise_db: int = -35, min_s: float = 0.25) -> list[float]:
    """The middle of every pause in a WAV (ffmpeg silencedetect)."""
    p = subprocess.run([_ffmpeg(), "-v", "info", "-i", str(wav), "-af", f"silencedetect=n={noise_db}dB:d={min_s}",
                        "-f", "null", "-"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", p.stderr or "")]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", p.stderr or "")]
    return [round((s + e) / 2, 3) for s, e in zip(starts, ends, strict=False)]


def cut(src: Path, out: Path, start: float, end: float, audio: bool) -> Path:
    args = [_ffmpeg(), "-y", "-v", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(src)]
    args += (["-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le"] if audio else
             ["-r", str(FPS), "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-an"])
    _run(args + [str(out)])
    return out


def concat(parts: list[Path], out: Path) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    try:
        _run([_ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    finally:
        lst.unlink(missing_ok=True)
    return out


FINISH_FILTERS = {
    "clay12": "fps=12,fps=25",                                                   # animated on twos, 25 fps container
    "pixel": "scale=320:-2:flags=neighbor,scale=iw*4:ih*4:flags=neighbor",
    "chalk": "curves=all='0/0 0.35/0.12 0.65/0.92 1/1'",
    "grain": "noise=alls=7:allf=t+u",
    "halftone": "noise=alls=5:allf=t+u",
}


def finish(src: Path, out: Path, finisher: str) -> bool:
    """Apply the style finisher (False for 'clean': nothing to do)."""
    vf = FINISH_FILTERS.get(finisher)
    if not vf:
        return False
    if finisher == "pixel":
        vf += ",scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=neighbor"
    _run([_ffmpeg(), "-y", "-v", "error", "-i", str(src), "-vf", vf, "-c:v", "libx264", "-crf", "16",
          "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)])
    return True


# ------------------------------------------------------------------------------------------------- captions
def _srt_time(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(blocks: list[tuple[float, float, str]]) -> str:
    """SRT text of (start, end, words) blocks; long lines are wrapped at about 42 characters."""
    out = []
    for i, (a, b, text) in enumerate(blocks, start=1):
        words, lines, cur = str(text).split(), [], ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > 42:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            lines.append(cur)
        out.append(f"{i}\n{_srt_time(a)} --> {_srt_time(b)}\n" + "\n".join(lines) + "\n")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------- ComfyUI graph
def find_nodes(wf: dict[str, Any]) -> dict[str, str]:
    """Node ids of the master graph by title first, then by class (STEP 20: auto node discovery)."""
    want_title = {"engine": "Switch_Engine", "post": "Switch_Post", "angle": "Switch_Angle", "prompt": "Prompt_Positive"}
    want_class = {"image": "LoadImage", "audio": "LoadAudio", "video": "VHS_LoadVideo", "latentsync": "LatentSyncNode",
                  "musetalk": "MuseTalkSampler", "sonic": "SONICSampler", "out": "VHS_VideoCombine"}
    found: dict[str, str] = {}
    for nid, node in wf.items():
        if not isinstance(node, dict):
            continue
        title = str((node.get("_meta") or {}).get("title") or "")
        cls = str(node.get("class_type") or "")
        for k, t in want_title.items():
            if title == t:
                found[k] = str(nid)
        for k, c in want_class.items():
            if cls == c and k not in found:
                found[k] = str(nid)
    return found


def bind_master(wf: dict[str, Any], plan: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """The master graph with this shot's engine, finisher, parameters and uploaded files filled in."""
    g = json.loads(json.dumps(wf))
    ids = find_nodes(g)
    p = plan["params"]

    def put(key: str, field_name: str, value: Any) -> None:
        nid = ids.get(key)
        if nid and isinstance(g[nid].get("inputs"), dict):
            g[nid]["inputs"][field_name] = value

    put("engine", "select", ENGINE_SWITCH.get(plan["engine"], 1))
    put("post", "select", POST_SWITCH.get(plan["finisher"], 1))
    put("angle", "select", 1)
    if names.get("image"):
        put("image", "image", names["image"])
    if names.get("audio"):
        put("audio", "audio", names["audio"])
    if names.get("video"):
        put("video", "video", names["video"])
    put("latentsync", "lips_expression", p["lips_expression"])
    put("latentsync", "inference_steps", p["steps"])
    put("latentsync", "seed", p["seed"])
    put("musetalk", "bbox_shift", p["bbox_shift"])
    put("sonic", "dynamic_scale", p["dynamic_scale"])
    put("sonic", "seed", p["seed"])
    put("out", "frame_rate", 12 if plan["finisher"] == "clay12" else FPS)
    return g


# ------------------------------------------------------------------------------------------------- engines
def local_engines(root: Path) -> dict[str, bool]:
    """Which engines can run here: the local checkouts under .local_ai/ and the ComfyUI master graph."""
    la = root / ".local_ai"
    ls = la / "LatentSync"
    mt = la / "MuseTalk"
    w2l = wav2lip_ready(la / "Wav2Lip")
    ready = {
        "latentsync": (ls / "scripts" / "inference.py").is_file() and (ls / "checkpoints" / "latentsync_unet.pt").is_file(),
        "musetalk": (mt / "scripts" / "inference.py").is_file() and (mt / "models" / "musetalkV15" / "unet.pth").is_file(),
        "liveportrait": w2l and liveportrait_ready(la / "LivePortrait"),     # LivePortrait is driven by a Wav2Lip pass
        "wav2lip": w2l,
        "comfy_master": (root / MASTER_WORKFLOW).is_file(),
    }
    return ready


# Wav2Lip (Rudrabha/Wav2Lip): the GAN checkpoint and the S3FD face detector it loads from its own folder.
W2L_FILES = ("inference.py", "checkpoints/wav2lip_gan.pth", "face_detection/detection/sfd/s3fd.pth")
# LivePortrait (KwaiVGI/LivePortrait): the human models and the InsightFace / landmark detectors its cropper loads.
LP_FILES = ("inference.py",
            "pretrained_weights/liveportrait/base_models/appearance_feature_extractor.pth",
            "pretrained_weights/liveportrait/base_models/motion_extractor.pth",
            "pretrained_weights/liveportrait/base_models/spade_generator.pth",
            "pretrained_weights/liveportrait/base_models/warping_module.pth",
            "pretrained_weights/liveportrait/retargeting_models/stitching_retargeting_module.pth",
            "pretrained_weights/liveportrait/landmark.onnx",
            "pretrained_weights/insightface/models/buffalo_l/det_10g.onnx",
            "pretrained_weights/insightface/models/buffalo_l/2d106det.onnx")


def _has_files(tool: Path, rels: tuple[str, ...]) -> bool:
    return all((tool / r).is_file() and (tool / r).stat().st_size > 0 for r in rels)


def wav2lip_ready(tool: Path) -> bool:
    """Wav2Lip's code, GAN checkpoint and face detector are all in place."""
    return _has_files(tool, W2L_FILES)


def liveportrait_ready(tool: Path) -> bool:
    """LivePortrait's code and the human-face weights are all in place (the animal models are not needed)."""
    return _has_files(tool, LP_FILES)


def engine_order(plan: dict[str, Any], ready: dict[str, bool]) -> list[str]:
    """Only try the style-routed engine and its explicitly compatible alternative (never fall back to wav2lip/liveportrait
    or cross-domain engines when no face was detected)."""
    order = [plan["engine"]]
    if plan.get("alt"):
        order.append(plan["alt"])
    comfy = ready.get("comfy_master")
    return [e for e in order if (comfy and e in ENGINE_SWITCH) or ready.get(e)]


def verify_synced_video(src_video: Path, out_video: Path) -> tuple[bool, str]:
    """Verify lip-sync output did not freeze/truncate to a 1-to-3 frame still image."""
    if not (out_video.is_file() and out_video.stat().st_size > 100):
        return False, "lip-sync produced an empty output file"
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True, ""
    def _info(p: Path) -> tuple[float, int]:
        try:
            raw = subprocess.check_output(
                [ffprobe, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=nb_frames,duration", "-of", "json", str(p)],
                stdin=subprocess.DEVNULL, text=True, timeout=30,
            )
            st = (json.loads(raw).get("streams") or [{}])[0]
            dur = float(st.get("duration") or 0)
            frames = int(st.get("nb_frames") or 0)
            return dur, frames
        except Exception:
            return 0.0, 0
    sdur, sfr = _info(src_video)
    odur, ofr = _info(out_video)
    if ofr > 0 and sfr >= 12 and ofr < max(8, int(sfr * 0.90)):
        return False, f"lip-sync truncated frames ({ofr} vs {sfr} input frames)"
    if odur > 0 and sdur > 0.5 and odur < sdur * 0.90:
        return False, f"lip-sync truncated duration ({odur:.2f}s vs {sdur:.2f}s)"
    return True, ""


def _python_for(tool: Path, fallback: str) -> str:
    for cand in (tool / ".venv" / "Scripts" / "python.exe", tool / ".venv" / "bin" / "python",
                 tool / "venv" / "Scripts" / "python.exe", tool / "venv" / "bin" / "python"):
        if cand.is_file():
            return str(cand)
    return fallback


def run_musetalk(root: Path, video: Path, wav: Path, out: Path, bbox_shift: int, py: str) -> None:
    tool = root / ".local_ai" / "MuseTalk"
    # MuseTalk builds unquoted ffmpeg shell commands from its paths and writes "<result_dir>/../<name>.pkl": run it in a
    # private temp folder with plain names so a project path with spaces cannot break it and nothing lands beside `out`.
    base = Path(tempfile.mkdtemp(prefix="mt_"))
    work = base / "r"
    work.mkdir()
    try:
        shutil.copyfile(video, base / "v.mp4")
        shutil.copyfile(wav, base / "a.wav")
        (work / "task.yaml").write_text(f'task_0:\n video_path: "{(base / "v.mp4").as_posix()}"\n'
                                        f' audio_path: "{(base / "a.wav").as_posix()}"\n'
                                        f" bbox_shift: {int(bbox_shift)}\n", encoding="utf-8")
        # It prints CJK text: without UTF-8 stdio a Windows console codec raises mid-run (and it still exits 0).
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        p = subprocess.run([_python_for(tool, py), "-m", "scripts.inference", "--inference_config", str(work / "task.yaml"),
                            "--result_dir", str(work), "--unet_model_path", "models/musetalkV15/unet.pth",
                            "--unet_config", "models/musetalkV15/musetalk.json", "--version", "v15", "--use_float16",
                            "--output_vid_name", "out.mp4"],
                           cwd=str(tool), env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900)
        made = work / "v15" / "out.mp4"
        if p.returncode != 0 or not made.is_file():
            tail = "\n".join(ln for ln in (p.stdout + "\n" + p.stderr).splitlines() if "it/s]" not in ln and "s/it]" not in ln)
            # It catches its own errors, prints "Error occurred during processing: …" to stdout and exits 0; the tail of
            # stderr is only loader warnings ("…afe serialization. Pass `allow_pickle=False`…" was the reason shown).
            own = re.findall(r"Error occurred during processing:\s*(.+)", p.stdout or "")
            no_face = (re.search(r"v_a/%08d\.png|temp_v_a\.mp4", tail) and "No such file" in tail) or any(
                "division by zero" in e for e in own)          # bbox_shift averages over the faces found: none
            if no_face:
                # it wrote no lip-synced frame: its ffmpeg step then fails on the empty folder (the reason users saw)
                raise RuntimeError(f"MuseTalk failed on {video.name}: it found no face it could use (the speaker may "
                                   "face away from the lens or be too small in the frame)")
            if own:
                raise RuntimeError(f"MuseTalk failed on {video.name}: {own[-1].strip()[:300]}")
            errs = [ln for ln in tail.splitlines() if re.search(r"Error|Exception|Traceback", ln)
                    and not re.search(r"Warning|deprecated|allow_pickle|fetch models", ln)]
            raise RuntimeError(f"MuseTalk failed on {video.name}: " + ("\n".join(errs[-3:]) or tail[-400:]))
        shutil.move(str(made), str(out))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _engine_error(name: str, video: Path, p: subprocess.CompletedProcess) -> str:
    """The lines of a failed run that say why, without progress bars and loader warnings."""
    tail = "\n".join(ln for ln in ((p.stdout or "") + "\n" + (p.stderr or "")).splitlines()
                     if "it/s]" not in ln and "s/it]" not in ln and ln.strip())
    errs = [ln for ln in tail.splitlines() if re.search(r"Error|Exception|not detected", ln)
            and not re.search(r"Warning|deprecated", ln)]
    return f"{name} failed on {video.name}: " + ("\n".join(errs[-3:]) or tail[-400:])


def run_wav2lip(root: Path, video: Path, wav: Path, out: Path, py: str) -> None:
    """Wav2Lip: redraws the lower face of every frame to match the audio (96 px mouth patch, fast, any style).

    It writes temp/result.avi in its working folder and builds shell commands from the paths, so it runs in a private
    temp folder with plain names: two runs cannot share a temp file and a project path with spaces cannot break it."""
    tool = root / ".local_ai" / "Wav2Lip"
    base = Path(tempfile.mkdtemp(prefix="w2l_"))
    try:
        (base / "temp").mkdir()
        shutil.copyfile(video, base / "v.mp4")
        shutil.copyfile(wav, base / "a.wav")
        p = subprocess.run([_python_for(tool, py), str(tool / "inference.py"),
                            "--checkpoint_path", str(tool / "checkpoints" / "wav2lip_gan.pth"),
                            "--face", "v.mp4", "--audio", "a.wav", "--outfile", "out.mp4"],
                           cwd=str(base), env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        made = base / "out.mp4"
        if p.returncode != 0 or not (made.is_file() and made.stat().st_size > 100):
            if "Face not detected" in (p.stdout or "") + (p.stderr or ""):
                raise RuntimeError(f"Wav2Lip failed on {video.name}: it found no face in some frames (the speaker "
                                   "may face away from the lens or leave the frame)")
            raise RuntimeError(_engine_error("Wav2Lip", video, p))
        shutil.move(str(made), str(out))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def run_liveportrait(root: Path, video: Path, wav: Path, out: Path, py: str) -> None:
    """LivePortrait, driven by Wav2Lip: Wav2Lip makes a driving clip whose mouth follows the audio, and LivePortrait
    moves only the lips of the original clip to match it (absolute lip motion, animation region "lip"). The face keeps
    the clip's own resolution, skin and teeth instead of Wav2Lip's soft 96 px patch; head pose and eyes stay the
    clip's. LivePortrait cannot take audio itself, so Wav2Lip must be installed too."""
    tool = root / ".local_ai" / "LivePortrait"
    base = Path(tempfile.mkdtemp(prefix="lp_"))
    try:
        try:
            run_wav2lip(root, video, wav, base / "d.mp4", py)
        except RuntimeError as e:     # say which step failed: the error read "Wav2Lip failed" with LivePortrait picked
            raise RuntimeError(f"LivePortrait needs Wav2Lip's driving clip first, and Wav2Lip could not make it: {e}") from e
        shutil.copyfile(video, base / "s.mp4")
        p = subprocess.run([_python_for(tool, py), str(tool / "inference.py"), "-s", str(base / "s.mp4"),
                            "-d", str(base / "d.mp4"), "-o", str(base / "o"), "--no-flag-relative-motion",
                            "--animation-region", "lip", "--flag-crop-driving-video"],
                           cwd=str(tool), env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=900)
        made = base / "o" / "s--d.mp4"          # LivePortrait names it <source>--<driving>.mp4, with the driver's audio
        if p.returncode != 0 or not (made.is_file() and made.stat().st_size > 100):
            raise RuntimeError(_engine_error("LivePortrait", video, p))
        shutil.move(str(made), str(out))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def run_comfy_master(root: Path, plan: dict[str, Any], video: Path, wav: Path, still: Path | None, out: Path) -> None:
    from local_runners.comfyui_runner import ComfyUIRunner
    runner = ComfyUIRunner(timeout=COMFY_TIMEOUT_S)
    if not runner.is_installed():
        raise RuntimeError("ComfyUI is not running")
    wf = json.loads((root / MASTER_WORKFLOW).read_text(encoding="utf-8"))
    names = {"video": runner.upload_image(video), "audio": runner.upload_image(wav)}    # /upload/image takes any file
    if still and still.is_file():
        names["image"] = runner.upload_image(still)
    bound = bind_master(wf, plan, names)
    out_node = find_nodes(bound).get("out")
    tmp = out.parent / f".cf_{out.stem}"
    try:
        res = runner.run_workflow(bound, output_dir=tmp, app_id="lipsync_master", min_vram_gb=8.0,
                                  declared_nodes=[out_node] if out_node else [])
        vids = [Path(str(x)) for x in res.get("outputs") or [] if str(x).lower().endswith((".mp4", ".mov", ".webm"))]
        if not vids:
            raise RuntimeError("the ComfyUI lip-sync graph wrote no video")
        shutil.move(str(vids[0]), str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def sync_segment(root: Path, engine: str, plan: dict[str, Any], video: Path, wav: Path, out: Path,
                 latentsync: Callable[..., None], wav2lip: Callable[[Path, Path, Path], None], py: str,
                 ready: dict[str, bool], still: Path | None = None) -> None:
    """One (video, audio) piece through one engine."""
    p = plan["params"]
    if ready.get("comfy_master") and engine in ENGINE_SWITCH:
        try:
            run_comfy_master(root, {**plan, "engine": engine}, video, wav, still, out)
            return
        except Exception as e:  # noqa: BLE001  the local checkout is the next way to run the same engine
            if not ready.get(engine):
                raise
            log.info("ComfyUI master graph failed (%s); using the local %s", e, engine)
    if engine == "latentsync":
        latentsync(root / ".local_ai" / "LatentSync", video, wav, out, steps=p["steps"], guidance=p["lips_expression"],
                   seed=p["seed"])
    elif engine == "musetalk":
        run_musetalk(root, video, wav, out, p["bbox_shift"], py)
    elif engine == "liveportrait":
        run_liveportrait(root, video, wav, out, py)
    elif engine == "wav2lip":
        wav2lip(video, wav, out)
    else:
        raise RuntimeError(f"no runner for {engine} here (Sonic runs through the ComfyUI master graph)")


# ------------------------------------------------------------------------------------------------- the plan
def _shot_meta(pd: Path) -> dict[str, dict[str, Any]]:
    import step_layout
    p = step_layout.project_path(pd) / "shots" / "shotlist.json"
    try:
        doc = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for sc in doc.get("scenes") or [] if isinstance(doc, dict) else []:
        if not isinstance(sc, dict):
            continue
        sid = str(sc.get("id") or sc.get("scene") or "").upper()
        for i, sh in enumerate(sc.get("shots") or [], start=1):
            if isinstance(sh, dict):
                try:
                    n = int(sh.get("n") or i)
                except (TypeError, ValueError):
                    n = i
                out[f"{sid}-{n:02d}"] = sh
    return out


def project_look(pd: Path) -> str:
    import step_layout
    p = step_layout.project_path(pd) / "global_params.json"
    try:
        gp = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        gp = {}
    return str((gp or {}).get("look") or "pixar_3d").strip() or "pixar_3d"


def cast_profiles(slug: str, pd: Path) -> dict[str, dict[str, Any]]:
    try:
        from studio_app import keyframe_context
        return keyframe_context.load_keyframe_project_context(slug, pd).get("cast_profiles") or {}
    except Exception as e:  # noqa: BLE001  without the cast every speaker counts as a person (the plain route)
        log.info("cast profiles unavailable for the lip-sync plan: %s", e)
        return {}


def plan(slug: str, pd: Path, pairs: list[dict[str, Any]], probe: Callable[[Path], float] = media_seconds) -> dict[str, Any]:
    """The Step 20 plan of every speaking shot (written to lipsync/plan.json)."""
    look = project_look(pd)
    meta = _shot_meta(pd)
    profiles = cast_profiles(slug, pd)
    shots = []
    for pair in pairs:
        secs = sum(probe(Path(w)) for w in pair.get("wavs") or [])
        shots.append(route_shot(look, pair, meta.get(str(pair.get("shot_id") or "").upper()) or {}, profiles, secs))
    doc = {"look": look, "route": asdict(style_route(look)), "fps": FPS, "sample_rate": SAMPLE_RATE, "shots": shots}
    return doc


def lipsync_dir(pd: Path) -> Path:
    import step_layout
    d = step_layout.project_path(pd) / "lipsync"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_plan(pd: Path, doc: dict[str, Any]) -> Path:
    p = lipsync_dir(pd) / "plan.json"
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return p


def dialogue_text(pd: Path) -> dict[str, str]:
    import step_layout
    p = step_layout.project_path(pd) / "dialogue_lines.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        return {}
    lines = (d or {}).get("lines") or {}
    if isinstance(lines, dict):
        return {str(k): str((v or {}).get("text") or "") for k, v in lines.items() if isinstance(v, dict)}
    return {str(x.get("id") or ""): str(x.get("text") or "") for x in lines if isinstance(x, dict)}


_NO_FACE = re.compile(r"(?i)face not detected|found no face|no face(?:s)? (?:detected|found)|could not (?:find|detect) "
                      r"(?:a |any )?face")


@dataclass
class ShotResult:
    shot_id: str
    status: str                     # synced | skipped | prompt | failed
    engine: str = ""
    fallback_from: str = ""
    finisher: str = ""
    segments: int = 0
    error: str = ""
    qc: dict[str, Any] = field(default_factory=dict)


def run_auto(root: Path, slug: str, pd: Path, pairs: list[dict[str, Any]], *,
             latentsync: Callable[..., None], wav2lip: Callable[[Path, Path, Path], None], py: str,
             splice: Callable[[Path, Path, Path, Any], bool], backup_dir: Path,
             crop: Callable[[str, dict[str, Any], Path, Path], tuple[Path, Any]] = lambda _s, _p, src, _o: (src, None),
             report: Callable[..., None] = lambda **_k: None, check: Callable[[], None] = lambda: None,
             ready: dict[str, bool] | None = None) -> dict[str, Any]:
    """Run Step 20 on every speaking shot by its plan; returns {synced, failed, skipped, prompt, results, plan}."""
    ready = ready if ready is not None else local_engines(root)
    doc = plan(slug, pd, pairs)
    write_plan(pd, doc)
    work = lipsync_dir(pd) / "work"
    cap_dir = lipsync_dir(pd) / "captions"
    work.mkdir(exist_ok=True)
    cap_dir.mkdir(exist_ok=True)
    texts = dialogue_text(pd)
    import step_layout
    keyframes = step_layout.project_path(pd) / "keyframes"
    results: list[ShotResult] = []
    by_id = {str(s["shot_id"]): s for s in doc["shots"]}
    for idx, pair in enumerate(pairs, start=1):
        check()
        sid = str(pair["shot_id"])
        sp = by_id[sid]
        report(phase="lipsync", progress=round((idx - 1) / max(1, len(pairs)), 3), step=idx, total=len(pairs),
               label=f"Lip-syncing {sid} ({sp['engine']}, {sp['finisher']})", timing="")
        if sp["action"] != "sync":
            results.append(ShotResult(sid, "prompt" if sp["action"] == "prompt" else "skipped", sp["engine"],
                                      error="; ".join(sp["issues"])))
            continue
        tries = engine_order(sp, ready)
        if not tries:
            results.append(ShotResult(sid, "failed", sp["engine"], error=f"{sp['engine']} is not installed and no "
                                      "other lip-sync engine is (.local_ai/LatentSync, .local_ai/MuseTalk, .local_ai/LivePortrait with "
                                      ".local_ai/Wav2Lip, .local_ai/Wav2Lip alone, or "
                                      f"{MASTER_WORKFLOW} with ComfyUI running)"))
            continue
        src: Path = pair["video"]
        tmp = [work / f"{sid}_v25.mp4", work / f"{sid}_a16.wav", work / f"{sid}_sync.mp4", work / f"{sid}_full.mp4",
               work / f"{sid}_fin.mp4"]
        try:
            src_in, box = crop(sid, pair, src, work / f"{sid}_crop.mp4")       # one speaker per pass
            still = keyframes / f"{sid}.png"                                     # Sonic / the master graph's LoadImage
            v25 = prep_video(src_in, tmp[0])
            wavs = [Path(w) for w in pair.get("wavs") or []]
            if len(wavs) > 1:
                joined = work / f"{sid}_joined.wav"
                concat([prep_audio(w, work / f"{sid}_l{i}.wav") for i, w in enumerate(wavs)], joined)
                a16 = prep_audio(joined, tmp[1])
            else:
                a16 = prep_audio(wavs[0], tmp[1])
            secs = media_seconds(a16)
            pieces = split_points(secs, pauses_in(a16)) if secs > MAX_SEGMENT_S else [[0.0, secs]]
            used, err, first_err, errs = "", "", "", []
            for engine in tries:
                try:
                    if len(pieces) == 1:
                        sync_segment(root, engine, sp, v25, a16, tmp[2], latentsync, wav2lip, py, ready, still)
                    else:
                        outs = []
                        for k, (a, b) in enumerate(pieces):
                            vk = cut(v25, work / f"{sid}_v{k}.mp4", a, b, audio=False)
                            ak = cut(a16, work / f"{sid}_a{k}.wav", a, b, audio=True)
                            ok = work / f"{sid}_s{k}.mp4"
                            sync_segment(root, engine, sp, vk, ak, ok, latentsync, wav2lip, py, ready, still)
                            outs.append(ok)
                        concat(outs, tmp[2])
                    ok_qc, qc_why = verify_synced_video(v25, tmp[2])
                    if not ok_qc:
                        tmp[2].unlink(missing_ok=True)
                        raise RuntimeError(f"{engine} failed QC on {sid}: {qc_why}")
                    used = engine
                    break
                except Exception as e:  # noqa: BLE001  the next engine the style allows is tried
                    err = str(e)
                    first_err = first_err or f"{engine}: {e}"
                    errs.append(f"{engine}: {e}")
                    log.info("lip-sync %s with %s failed: %s", sid, engine, e)
            if not used and errs and all(_NO_FACE.search(e) for e in errs):
                # Every engine found no face (a speaker in profile or small in a wide shot): nothing to sync, which is
                # how such a shot plays in a film anyway: the line runs over it. Not a failure of the step.
                results.append(ShotResult(sid, "skipped", sp["engine"], error="no face to lip-sync (the speaker faces "
                                          "away or is small in the frame): the line plays over the shot. Reframe the "
                                          "shot toward the speaker to lip-sync it. " + " | ".join(errs)[:300]))
                continue
            if not used:                                  # every engine's reason, not only the last one tried
                raise RuntimeError(" | ".join(errs) or err or "every engine failed")
            backup_dir.mkdir(parents=True, exist_ok=True)
            bak = backup_dir / src.name
            if not bak.is_file():
                shutil.copy2(src, bak)
            if not splice(src, tmp[2], tmp[3], box):
                shutil.copy2(tmp[2], tmp[3])
            final = tmp[4] if finish(tmp[3], tmp[4], sp["finisher"]) else tmp[3]
            shutil.copy2(final, src)
            vs, as_ = media_seconds(src), secs
            qc = {"clip_seconds": round(vs, 2), "audio_seconds": round(as_, 2),
                  "length_match": vs + 0.25 >= as_, "fps": FPS, "sample_rate": SAMPLE_RATE}
            words = " ".join(texts.get(Path(w).stem, "") for w in wavs).strip()
            if words:
                (cap_dir / f"{sid}.srt").write_text(srt([(0.0, max(as_, 0.5), words)]), encoding="utf-8")
            results.append(ShotResult(sid, "synced", used, sp["engine"] if used != sp["engine"] else "",
                                      sp["finisher"], len(pieces), qc=qc,
                                      # why the planned engine was not used, for the Step 20 page and its QC file
                                      error=first_err[:300] if used != sp["engine"] else ""))
        except Exception as e:  # noqa: BLE001  one shot's failure is reported; the others still run
            results.append(ShotResult(sid, "failed", sp["engine"], error=str(e)))
        finally:
            for q in work.glob(f"{sid}_*"):
                q.unlink(missing_ok=True)
    qc_doc = {"look": doc["look"], "shots": [asdict(r) for r in results]}
    (lipsync_dir(pd) / "qc.json").write_text(json.dumps(qc_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "synced": [r.shot_id for r in results if r.status == "synced"],
        "failed": [{"shot_id": r.shot_id, "error": r.error} for r in results if r.status == "failed"],
        "skipped": [{"shot_id": r.shot_id, "reason": r.error} for r in results if r.status == "skipped"],
        "prompt": [{"shot_id": r.shot_id, "reason": r.error} for r in results if r.status == "prompt"],
        "results": [asdict(r) for r in results],
        "plan": doc,
    }


def write_timeline_captions(pd: Path, scheduled: list[tuple[Path, float]]) -> Path | None:
    """lipsync/captions.srt: every dialogue line at its time in the film (start from the Step 21 schedule)."""
    texts = dialogue_text(pd)
    blocks = []
    for wav, start in sorted(scheduled, key=lambda x: x[1]):
        t = texts.get(Path(wav).stem, "").strip()
        if t:
            blocks.append((start, start + max(0.5, media_seconds(Path(wav))), t))
    if not blocks:
        return None
    p = lipsync_dir(pd) / "captions.srt"
    p.write_text(srt(blocks), encoding="utf-8")
    return p
