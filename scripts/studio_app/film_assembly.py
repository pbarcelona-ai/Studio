"""Step 21 / 23: join the film's shots with the program picked under "Runtime" (FFmpeg, Remotion, HyperFrames or Blender).

Every shot is first made into a piece of the same size and speed (film_pieces), with a tail under the next shot for the crossfade, so
each program only has to lay the pieces out and fade them. The cuts stay where the Step 14 plan puts them, with or without a
crossfade: the sound mix, the captions and the EDL keep fitting the picture."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import post_tools
from composers import blender_world_runner, hyperframes_composer, remotion_composer

from . import engines, render_jobs
from .common import PlanError
from .log import get_logger

log = get_logger("film_assembly")

FPS = 24
RUNTIMES = {"ffmpeg": "FFmpeg", "remotion": "Remotion", "hyperframes": "HyperFrames", "blender": "Blender"}
MAX_CROSSFADE = 2.0
# HD colours, and labelled so: without the label each program guesses, and the browser ones guess differently
COLOUR = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
HYPERFRAMES = ("hyperframes@0.10.39", "gsap@3.13.0")       # installed once into .local_ai/hyperframes
LIMIT = 6 * 3600                                           # seconds a whole film may take
BLENDER_SCRIPT = Path(blender_world_runner.__file__).resolve().parent / "templates" / "film-cut.py"


def layout(seconds: list[float], crossfade: float, fades_out: list[float] | None = None) -> list[dict[str, int]]:
    """Frame numbers per shot (fades_out: seconds the cut dissolves each shot into the next; the crossfade is for the other cuts): where it starts, how many frames it shows, how many it fades in over (0 = a straight cut) and its
    whole length with the tail that lies under the next shot's fade."""
    cuts, at = [0], 0.0
    for s in seconds:
        at += s
        cuts.append(max(cuts[-1] + 1, round(at * FPS)))
    shown = [b - a for a, b in zip(cuts, cuts[1:])]
    want = round(max(0.0, min(MAX_CROSSFADE, crossfade)) * FPS)
    own = [round(f * FPS) for f in fades_out or [0.0] * len(shown)]
    fades = [0] + [min(own[i], b) if own[i] else min(want, a // 2, b // 2) for i, (a, b) in enumerate(zip(shown, shown[1:]))]
    return [{"start": cuts[i], "shown": n, "fade": fades[i], "frames": n + (fades[i + 1] if i + 1 < len(shown) else 0)} for i, n in enumerate(shown)]


def film_pieces(timeline: list[tuple[Path, float]], plan: list[dict[str, int]], norm: str, folder: Path,
                starts: list[float] | None = None) -> list[Path]:
    """Each shot as a silent clip of exactly its planned frames, from `starts` seconds into it. A clip that is too short holds its last picture."""
    out = []
    for i, ((path, _s), p) in enumerate(zip(timeline, plan)):
        render_jobs.check_cancelled()
        render_jobs.report(phase="pieces", progress=0.05 + 0.35 * i / len(plan), step=i + 1, total=len(plan), label="Preparing the shots")
        piece = folder / f"shot-{i:04d}.mp4"
        still = ["-loop", "1", "-framerate", str(FPS)] if path.suffix.lower() == ".png" else []
        if starts and starts[i] and not still:
            still = ["-ss", f"{starts[i]:.3f}"]
        r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-y", *still, "-i", str(path), "-an",
                            "-vf", f"{norm},fps={FPS},tpad=stop=-1:stop_mode=clone,setsar=1,{COLOUR}", "-frames:v", str(p["frames"]),
                            "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-g", "12", "-movflags", "+faststart", str(piece)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode != 0:
            raise PlanError(f"{path.name} could not be read: {(r.stderr or '').strip()[-300:]}")
        out.append(piece)
    return out


def _run(argv: list[str], name: str, *, cwd: Path, env: dict[str, str] | None = None) -> None:
    """One program, stoppable with the job. Its last lines are the reason when it fails."""
    code, tail = engines._stream(argv, timeout=LIMIT, cwd=cwd, env=env)
    if code != 0:
        raise PlanError(f"{name} could not make the film: {' | '.join(tail)[-500:] or f'it stopped (exit {code})'}")


def _ffmpeg(pieces: list[Path], plan: list[dict[str, int]], out: Path, size: tuple[int, int], folder: Path) -> None:
    chains = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[p{i}]" for i in range(len(pieces))]
    last = "p0"
    for i in range(1, len(pieces)):
        if plan[i]["fade"]:
            chains.append(f"[{last}][p{i}]xfade=transition=fade:duration={plan[i]['fade'] / FPS:.6f}:offset={plan[i]['start'] / FPS:.6f}[j{i}]")
        else:
            chains.append(f"[{last}][p{i}]concat=n=2:v=1:a=0,settb=AVTB[j{i}]")
        last = f"j{i}"
    graph = ";".join(chains) + f";[{last}]fps={FPS},format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709[out]"
    how = ["-filter_complex", graph]
    if len(graph) > 16000:                                 # a long film's graph is longer than a Windows command may be: from a file (FFmpeg 7 and newer)
        (folder / "graph.txt").write_text(graph, encoding="utf-8")
        how = ["-/filter_complex", "graph.txt"]
    _run([post_tools._ffmpeg_bin(), "-v", "error", "-y", *[x for p in pieces for x in ("-i", p.name)], *how,
          "-map", "[out]", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-movflags", "+faststart", str(out)], "FFmpeg", cwd=folder)


def _remotion(pieces: list[Path], plan: list[dict[str, int]], out: Path, size: tuple[int, int], folder: Path) -> None:
    st = remotion_composer.remotion_status()
    if not st["available"]:
        raise PlanError(f"Remotion is not ready: {st['hint']}")
    home = Path(st["composer_dir"])
    cli = home / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    node = shutil.which("node")
    props = folder / "props.json"
    props.write_text(json.dumps({"width": size[0], "height": size[1], "fps": FPS, "clips": [{"file": f.name, **p} for f, p in zip(pieces, plan)]}), encoding="utf-8")
    _run([*([node, str(cli)] if node and cli.is_file() else [str(st["npx_path"]), "remotion"]), "render", "src/studio-film.tsx", "StudioFilm", str(out),
          f"--props={props}", f"--public-dir={folder}", "--codec=h264", "--crf=17", "--muted", "--log=error"], "Remotion", cwd=home)


def _hyperframes_home() -> Path:
    """The folder HyperFrames is installed in; installs it the first time."""
    home = engines.LOCAL_AI / "hyperframes"
    if not (home / "node_modules" / "hyperframes" / "bin" / "hyperframes.mjs").is_file() or not (home / "node_modules" / "gsap" / "dist" / "gsap.min.js").is_file():
        npm = shutil.which("npm")
        if not npm:
            raise PlanError("HyperFrames needs Node.js 22 or newer with npm: install Node.js first")
        render_jobs.report(phase="install", progress=0.4, label="Installing HyperFrames (once only)")
        home.mkdir(parents=True, exist_ok=True)
        if not (home / "package.json").is_file():
            (home / "package.json").write_text('{"name": "studio-hyperframes", "private": true}', encoding="utf-8")
        _run([npm, "install", "--no-audit", "--no-fund", *HYPERFRAMES], "Installing HyperFrames", cwd=home)
    return home


def hyperframes_page(names: list[str], plan: list[dict[str, int]], size: tuple[int, int]) -> str:
    """The film as a HyperFrames composition: one video per shot, each fading in over the one before it."""
    w, h = size
    total = plan[-1]["start"] + plan[-1]["frames"]
    shots = "\n".join(f'    <div class="shot" id="s{i}" style="z-index:{i + 1}"><video id="v{i}" class="clip" src="{n}" muted playsinline '
                      f'data-start="{p["start"] / FPS:.6f}" data-duration="{p["frames"] / FPS:.6f}" data-track-index="{i % 2}"></video></div>'
                      for i, (n, p) in enumerate(zip(names, plan)))
    fades = "\n".join(f'    tl.fromTo("#s{i}", {{ opacity: 0 }}, {{ opacity: 1, duration: {p["fade"] / FPS:.6f}, ease: "none" }}, {p["start"] / FPS:.6f});'
                      for i, p in enumerate(plan) if p["fade"])
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Film</title>
  <style>
    html, body {{ margin: 0; width: {w}px; height: {h}px; overflow: hidden; background: #000; }}
    #root {{ position: relative; width: {w}px; height: {h}px; background: #000; }}
    .shot, .shot video {{ position: absolute; inset: 0; width: {w}px; height: {h}px; }}
  </style>
</head>
<body>
  <div id="root" data-composition-id="root" data-width="{w}" data-height="{h}" data-fps="{FPS}" data-start="0" data-duration="{total / FPS:.6f}">
{shots}
  </div>
  <script src="gsap.min.js"></script>
  <script>
    const tl = gsap.timeline({{ paused: true }});
{fades}
    tl.to({{}}, {{ duration: 0.001 }}, {max(0.0, total / FPS - 0.001):.6f});
    window.__timelines = window.__timelines || {{}};
    window.__timelines.root = tl;
  </script>
</body>
</html>
"""


def _hyperframes(pieces: list[Path], plan: list[dict[str, int]], out: Path, size: tuple[int, int], folder: Path) -> None:
    st = hyperframes_composer.hyperframes_status()
    if not st["available"]:
        raise PlanError(f"HyperFrames is not ready: {st['hint']}")
    home = _hyperframes_home()
    shutil.copyfile(home / "node_modules" / "gsap" / "dist" / "gsap.min.js", folder / "gsap.min.js")
    (folder / "index.html").write_text(hyperframes_page([p.name for p in pieces], plan, size), encoding="utf-8")
    env = {**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1"}      # nothing about the film leaves this computer
    ffmpeg_dir = str(Path(post_tools._ffmpeg_bin()).parent)
    if ffmpeg_dir not in (".", ""):
        env["PATH"] = ffmpeg_dir + os.pathsep + env.get("PATH", "")
    _run([str(st["node_path"]), str(home / "node_modules" / "hyperframes" / "bin" / "hyperframes.mjs"), "render", str(folder), "--output", str(out),
          "--fps", str(FPS), "--crf", "17"], "HyperFrames", cwd=home, env=env)


def blender_path() -> Path | None:
    """Blender on PATH or BLENDER_PATH, else the copy the Setup tab finds (.local_ai/blender, Program Files)."""
    found = blender_world_runner.find_blender_binary()
    if found:
        return Path(found)
    import external_tools
    tool = next((t for t in external_tools.detect_all_tools()["tools"] if t["id"] == "blender"), {})
    return Path(tool["path"]) if tool.get("path") and Path(tool["path"]).is_file() else None


def _blender(pieces: list[Path], plan: list[dict[str, int]], out: Path, size: tuple[int, int], folder: Path) -> None:
    exe = blender_path()
    if not exe:
        raise PlanError("Blender was not found: install it, or set BLENDER_PATH to its program file")
    job = folder / "blender.json"
    job.write_text(json.dumps({"width": size[0], "height": size[1], "fps": FPS, "out": str(out), "clips": [{"file": str(f), **p} for f, p in zip(pieces, plan)]}),
                   encoding="utf-8")
    _run([str(exe), "--background", "--factory-startup", "--python-exit-code", "3", "--python", str(BLENDER_SCRIPT), "--", str(job)], "Blender", cwd=folder)


_MAKERS = {"ffmpeg": _ffmpeg, "remotion": _remotion, "hyperframes": _hyperframes, "blender": _blender}


def frames_in(clip: Path) -> int:
    """How many frames a film really has, counted by FFmpeg (0 when it cannot be read)."""
    r = subprocess.run([post_tools._ffmpeg_bin(), "-hide_banner", "-i", str(clip), "-map", "0:v:0", "-c", "copy", "-f", "null", "-"], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    counts = [x.split("=", 1)[1].split()[0] for x in (r.stderr or "").replace("frame= ", "frame=").replace("= ", "=").split() if x.startswith("frame=") and x != "frame="]
    return int(counts[-1]) if counts and counts[-1].isdigit() else 0


def assemble(runtime: str, timeline: list[tuple[Path, float]], out: Path, *, size: tuple[int, int], norm: str, crossfade: float = 0.0,
             mix: Path | None = None, starts: list[float] | None = None, fades: list[float] | None = None) -> dict[str, Any]:
    """The whole film in `out`: the picture by `runtime`, then the sound mix laid under it."""
    if runtime not in RUNTIMES:
        raise PlanError(f"unknown runtime {runtime!r}: pick {', '.join(RUNTIMES.values())}")
    plan = layout([s for _p, s in timeline], crossfade, fades)
    total = plan[-1]["start"] + plan[-1]["frames"]
    with tempfile.TemporaryDirectory(prefix="studio-film-", ignore_cleanup_errors=True) as td:
        folder = Path(td).resolve()
        pieces = film_pieces(timeline, plan, norm, folder, starts)
        render_jobs.report(phase=runtime, progress=0.45, label=f"{RUNTIMES[runtime]} is making the film")
        picture = folder / "film.mp4"
        _MAKERS[runtime](pieces, plan, picture, size, folder)
        if not picture.is_file() or picture.stat().st_size == 0:
            raise PlanError(f"{RUNTIMES[runtime]} finished without making a film")
        got = frames_in(picture)
        if abs(got - total) > 2:
            raise PlanError(f"{RUNTIMES[runtime]} made {got} frames instead of {total}, so the sound would not fit: nothing was replaced")
        render_jobs.report(phase="sound", progress=0.95, label="Adding the sound")
        sound = ["-i", str(mix), "-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
                 "-t", f"{total / FPS:.6f}"] if mix else ["-map", "0:v:0"]
        r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-y", "-i", str(picture), *sound, "-c:v", "copy", "-movflags", "+faststart", str(out)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
        if r.returncode != 0:
            raise PlanError(f"The sound could not be added: {(r.stderr or '').strip()[-300:]}")
    log.info("film of %d shots by %s", len(plan), runtime)
    return {"frames": total, "shots": len(plan)}
