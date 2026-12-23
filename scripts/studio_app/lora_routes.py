"""LoRA Learning: train a LoRA on a project's own pictures (props, cast, turnarounds, sets or keyframes) with musubi-tuner.

The page (web/static/js/lora_studio.js) opens from the small "LoRA" pills under Steps 10, 11, 12, 13 and 18 of the pipeline
bar; the pill says which pictures it lists (`source`).

GET  /api/lora/ready                         what training needs on this computer (trainer, base model files, GPU)
GET  /api/lora/images?project=&source=       the source's pictures, each checked: too small, several views in one
                                             picture, blank, blurry, a near-copy of another; "ok" ones are picked
GET  /api/lora/jobs?project=                 the project's LoRAs (name, state, overall %, the finished file)
GET  /api/lora/status?project=&name=         one LoRA's phases (each with its %), overall %, and the log's last lines
POST /api/lora/train {project, source, name, images: [id...], steps?, force?}
                                             copies the pictures, writes a caption for each (a trigger word per
                                             subject), then caches latents, caches text and trains in the background
POST /api/lora/stop {project, name}          stops a running training (the whole process tree)

Everything a LoRA makes is in <project>/lora/<name>/: dataset/, cache/, output/, job.json and one log per phase. The
finished LoRA is also copied to models/loras/<project>_<name>.safetensors, where ComfyUI finds it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from layout import project_dir as pdir

from . import config, step_numbers
from .api import Request, route
from .common import PlanError

ROOT = config.ROOT
MUSUBI = ROOT / ".local_ai" / "musubi-tuner"
KLEIN = ROOT / "models" / "train" / "flux2_klein"
BASE = {   # the one base model this page trains on for now (FLUX.2 Klein 9B base; the LoRA works with Klein 9B)
    "id": "klein-base-9b", "label": "FLUX.2 Klein 9B (pictures)",
    "dit": KLEIN / "flux-2-klein-base-9b.safetensors",
    "vae": KLEIN / "split_files" / "vae" / "flux2-vae.safetensors",
    "te": KLEIN / "split_files" / "text_encoders" / "qwen_3_8b.safetensors",
}
LORAS_OUT = ROOT / "models" / "loras"
NEEDS_GPU_MB = 16000          # the 9B base in fp8 with a rank-16 LoRA peaked at 14.5 GB here
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}

# source -> (old place inside the project, the step that makes it); pd / old place resolves to the step's folder
SOURCES: dict[str, list[tuple[str, int]]] = {
    "props": [("assets/props", step_numbers.PROPS)],
    "cast": [("assets/cast_refs", step_numbers.CAST)],       # no button of its own: the Turnarounds LoRA covers the cast
    "turnarounds": [("assets/turnarounds", step_numbers.TURNAROUNDS)],
    "sets": [("assets/sets", step_numbers.SETS)],
    "keyframes": [("keyframes", step_numbers.KEYFRAMES)],
}
SOURCE_LABEL = {"props": "Props", "cast": "Cast", "turnarounds": "Turnarounds", "sets": "Sets", "keyframes": "Keyframes"}
VIEWS = ("three_quarter", "front", "back", "profile", "left", "right", "side", "sheet", "closeup", "full")
PHASES = (("check", "Check the pictures", 2), ("prepare", "Copy pictures and write captions", 3),
          ("latents", "Cache the pictures (VAE)", 10), ("text", "Cache the captions (text encoder)", 10),
          ("train", "Train the LoRA", 75))
NAME_RE = re.compile(r"^[a-z0-9_]{2,40}$")
_TQDM = re.compile(r"(\d+)/(\d+) \[")

_lock = threading.Lock()
_procs: dict[str, subprocess.Popen] = {}       # "<project>/<name>" -> the running phase's process


# ---------------------------------------------------------------- pictures and their checks
def _project(slug: Any) -> Path:
    slug = str(slug or "").strip()
    if not slug:
        raise PlanError("pick a project first")
    try:
        d = pdir(slug, "book")
    except ValueError as e:
        raise PlanError(str(e)) from e
    if not d.is_dir():
        raise PlanError(f"no project {slug!r}")
    return d


def _subject(stem: str, source: str) -> tuple[str, str]:
    """(subject, view) from a file name: bits_outfit1_three_quarter -> ("bits", "three quarter")."""
    s = stem.lower().removesuffix(".end")
    view = ""
    for v in VIEWS:
        if s.endswith("_" + v):
            view, s = v.replace("_", " "), s[: -len(v) - 1]
            break
    s = re.sub(r"_outfit\d+$", "", s)
    s = re.sub(r"_(ref|\d+)$", "", s)
    return (s or stem.lower()), view


def _cast_names(pd: Path) -> list[str]:
    names = set()
    for rel, _step in SOURCES["cast"] + SOURCES["turnarounds"]:
        d = pd / rel
        if d.is_dir():
            names.update(_subject(f.stem, "cast")[0] for f in d.iterdir() if f.suffix.lower() in IMG_EXT)
    return sorted(n for n in names if n)


def _keyframe_prompts(pd: Path) -> dict[str, str]:
    f = pd / "keyframes_v2.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    p = data.get("prompts") if isinstance(data, dict) else None
    return {str(k): str(v) for k, v in (p or {}).items() if isinstance(v, str)}


def _list(pd: Path, source: str) -> list[dict[str, Any]]:
    if source not in SOURCES:
        raise PlanError(f"source must be one of {', '.join(SOURCES)}")
    out = []
    kf_prompts = _keyframe_prompts(pd) if source == "keyframes" else {}
    cast = _cast_names(pd) if source == "keyframes" else []
    for rel, step in SOURCES[source]:
        d = pd / rel
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*")):
            if not f.is_file() or f.suffix.lower() not in IMG_EXT:
                continue
            sub = f.relative_to(d).as_posix()
            item = {"id": f"{rel}/{sub}", "file": f.name, "step": step, "path": str(f), "mtime": f.stat().st_mtime}
            if source == "keyframes":
                shot = f.name.split(".")[0]
                prompt = kf_prompts.get(shot, "")
                item["subjects"] = [n for n in cast if re.search(rf"\b{re.escape(n)}\b", prompt, re.I)] or ["(no cast)"]
                item["view"] = "end frame" if ".end." in f.name else ""
                item["prompt"] = prompt
            else:
                name, view = _subject(f.stem, source)
                item["subjects"], item["view"] = [name], view
            out.append(item)
    return out


def _measure(f: Path) -> dict[str, Any]:
    """Size, a 64-bit difference hash, sharpness (variance of a Laplacian) and spread of grey levels."""
    import numpy as np
    from PIL import Image
    with Image.open(f) as im:
        w, h = im.size
        g = im.convert("L")
        small = np.asarray(g.resize((256, 256)), dtype=np.float32)
        dh = np.asarray(g.resize((9, 8)), dtype=np.int16)
    bits = (dh[:, 1:] > dh[:, :-1]).flatten()
    lap = (small[1:-1, 1:-1] * 4 - small[:-2, 1:-1] - small[2:, 1:-1] - small[1:-1, :-2] - small[1:-1, 2:])
    return {"w": w, "h": h, "hash": int("".join("1" if b else "0" for b in bits), 2),
            "sharp": float(lap.var()), "spread": float(small.std())}


def _checks(pd: Path, items: list[dict[str, Any]]) -> None:
    """Adds "flags" (reasons not to train on a picture) and "ok" to every item. Measurements are cached by mtime."""
    cache_f = pd / "lora" / "_checks.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    changed = False
    for it in items:
        key, c = it["id"], cache.get(it["id"])
        if not c or c.get("mtime") != it["mtime"]:
            try:
                c = {**_measure(Path(it["path"])), "mtime": it["mtime"]}
            except Exception as e:                 # an unreadable picture is flagged, never fatal
                c = {"error": str(e)[:120], "mtime": it["mtime"]}
            cache[key], changed = c, True
        it["m"] = c
    if changed:
        cache_f.parent.mkdir(parents=True, exist_ok=True)
        cache_f.write_text(json.dumps(cache), encoding="utf-8")

    sharp = sorted(it["m"]["sharp"] for it in items if "sharp" in it["m"])
    median = sharp[len(sharp) // 2] if sharp else 0.0
    kept: list[dict[str, Any]] = []
    for it in sorted(items, key=lambda i: -(i["m"].get("w", 0) * i["m"].get("h", 0))):   # the biggest copy is kept
        m, flags = it["m"], []
        if "error" in m:
            flags.append("cannot be read: " + m["error"])
        else:
            if min(m["w"], m["h"]) < 512:
                flags.append(f"too small ({m['w']}x{m['h']}, needs 512 px on the short side)")
            if "sheet" in it["file"].lower() or max(m["w"], m["h"]) > 2.2 * min(m["w"], m["h"]):
                flags.append("several views in one picture (a sheet): teaches the layout, not the subject")
            if m["spread"] < 8:
                flags.append("almost blank")
            if median and m["sharp"] < 0.25 * median:
                flags.append("blurry compared with the others")
            for k in kept:
                if it.get("view") and k.get("view") and it["view"] != k["view"] and "end" not in (it["view"] + k["view"]):
                    continue                       # front and back of a turnaround are different on purpose
                if bin(k["m"]["hash"] ^ m["hash"]).count("1") <= 5:
                    flags.append(f"near-copy of {k['file']}")
                    break
        it["flags"], it["ok"] = flags, not flags
        if not flags:
            kept.append(it)
    for it in items:
        m = it.pop("m")
        it["w"], it["h"] = m.get("w", 0), m.get("h", 0)


@route("GET", "/api/lora/images")
def _images(r: Request):
    pd = _project(r.q("project"))
    source = str(r.q("source") or "turnarounds")
    items = _list(pd, source)
    _checks(pd, items)
    slug = pd.name
    for it in items:
        it["url"] = f"/file/{slug}/{it['id']}"
        it.pop("path", None)
    subjects = sorted({s for it in items for s in it["subjects"]})
    ok = sum(1 for it in items if it["ok"])
    return {"source": source, "label": SOURCE_LABEL[source], "images": items, "subjects": subjects,
            "checked": len(items), "ok": ok,
            "triggers": {s: trigger(s) for s in subjects if s != "(no cast)"}}


# ---------------------------------------------------------------- captions
def trigger(subject: str) -> str:
    """A made-up word the base model does not know, one per subject: "bits" -> "bits1lx"."""
    base = re.sub(r"[^a-z0-9]", "", subject.lower())[:10] or "subj"
    return f"{base}1lx"


def caption(item: dict[str, Any], source: str) -> str:
    names = [s for s in item.get("subjects", []) if s != "(no cast)"]
    if source == "keyframes":
        text = item.get("prompt") or ""
        text = re.sub(r"Image \d+ is [^.]*\.\s*", "", text)
        text = re.sub(r",?\s*(from|in|exactly as in) image \d+", "", text)
        for n in names:
            text = re.sub(rf"\b{re.escape(n)}\b", f"{trigger(n)} {n.title()}", text, flags=re.I)
        head = ", ".join(trigger(n) for n in names)
        return (head + ". " if head and not text else "") + text.strip()
    n = names[0] if names else "subject"
    what = {"cast": "character", "turnarounds": "character", "props": "prop", "sets": "set"}.get(source, "subject")
    view = f", {item['view']} view" if item.get("view") else ""
    return f"{trigger(n)}, {n.replace('_', ' ')}, the {what}{view}"


# ---------------------------------------------------------------- readiness
def _gpu_free_mb() -> int | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def _python() -> Path:
    return MUSUBI / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


@route("GET", "/api/lora/ready")
def _ready(r: Request):
    missing = []
    if not _python().is_file():
        missing.append(f"the trainer (musubi-tuner) in {MUSUBI.relative_to(ROOT).as_posix()}")
    for k in ("dit", "vae", "te"):
        if not BASE[k].is_file():
            missing.append(BASE[k].relative_to(ROOT).as_posix())
    free = _gpu_free_mb()
    return {"ready": not missing, "missing": missing, "model": BASE["label"], "gpu_free_mb": free,
            "needs_gpu_mb": NEEDS_GPU_MB, "gpu_ok": free is None or free >= NEEDS_GPU_MB}


# ---------------------------------------------------------------- jobs
def _job_dir(pd: Path, name: str) -> Path:
    if not NAME_RE.match(name):
        raise PlanError("LoRA name: 2-40 lower-case letters, digits or _")
    return pd / "lora" / name


def _save_job(jd: Path, job: dict[str, Any]) -> None:
    """Write job.json whole (through a .tmp). On Windows the swap is refused while the page's status check has the file
    open ("Access is denied"): wait a moment and try again, rather than let the training thread die mid-run."""
    tmp = jd / "job.json.tmp"
    tmp.write_text(json.dumps(job, indent=1), encoding="utf-8")
    for attempt in range(40):
        try:
            os.replace(tmp, jd / "job.json")
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.05)


def _load_job(jd: Path) -> dict[str, Any] | None:
    """The job, or None if there is none. A job.json being swapped in this moment (Windows: not readable, or not
    there for an instant) is read again, so a training job is never reported missing while it saves."""
    f = jd / "job.json"
    for attempt in range(20):
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except FileNotFoundError:
            if not (jd / "job.json.tmp").exists():
                return None
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    return None


def _running_key() -> str | None:
    with _lock:
        for k, p in list(_procs.items()):
            if p.poll() is None:
                return k
            _procs.pop(k, None)
    return None


def _commands(jd: Path, steps: int, out_name: str) -> dict[str, list[str]]:
    py, toml = str(_python()), str(jd / "dataset.toml")
    acc = str(_python().with_name("accelerate.exe" if os.name == "nt" else "accelerate"))
    src = "src/musubi_tuner/"
    return {
        "latents": [py, src + "flux_2_cache_latents.py", "--dataset_config", toml, "--vae", str(BASE["vae"]),
                    "--model_version", BASE["id"], "--vae_dtype", "bfloat16"],
        "text": [py, src + "flux_2_cache_text_encoder_outputs.py", "--dataset_config", toml, "--text_encoder",
                 str(BASE["te"]), "--model_version", BASE["id"], "--batch_size", "4", "--fp8_text_encoder"],
        "train": [acc, "launch", "--num_cpu_threads_per_process", "1", "--mixed_precision", "bf16",
                  src + "flux_2_train_network.py", "--model_version", BASE["id"], "--dit", str(BASE["dit"]),
                  "--vae", str(BASE["vae"]), "--text_encoder", str(BASE["te"]), "--dataset_config", toml,
                  "--sdpa", "--mixed_precision", "bf16", "--fp8_base", "--fp8_scaled",
                  "--timestep_sampling", "flux2_shift", "--weighting_scheme", "none",
                  "--optimizer_type", "adamw8bit", "--learning_rate", "1e-4", "--gradient_checkpointing",
                  "--max_data_loader_n_workers", "2", "--persistent_data_loader_workers",
                  "--network_module", "networks.lora_flux_2", "--network_dim", "16", "--network_alpha", "16",
                  "--seed", "42", "--max_train_steps", str(steps), "--save_every_n_steps", "250",
                  "--output_dir", str(jd / "output"), "--output_name", out_name],
    }


def _run_phases(key: str, slug: str, jd: Path) -> None:
    """The background worker: latents, text, train, one process at a time, each with its own log."""
    job = _load_job(jd) or {}
    cmds = _commands(jd, int(job["steps"]), job["name"])
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    for phase in ("latents", "text", "train"):
        job = _load_job(jd) or job
        if job.get("state") != "running":
            return
        job["phase"] = phase
        _save_job(jd, job)
        with open(jd / f"{phase}.log", "w", encoding="utf-8", errors="replace") as log:
            log.write("$ " + " ".join(cmds[phase]) + "\n")
            log.flush()
            p = subprocess.Popen(cmds[phase], cwd=MUSUBI, stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=flags)
            with _lock:
                _procs[key] = p
            code = p.wait()
        job = _load_job(jd) or job
        if job.get("state") != "running":
            return
        if code != 0:
            job.update(state="failed", error=f"{phase} stopped with exit code {code}: see {phase}.log", ended=time.time())
            _save_job(jd, job)
            return
        job.setdefault("done", []).append(phase)
        _save_job(jd, job)
    final = jd / "output" / f"{job['name']}.safetensors"
    if final.is_file():
        LORAS_OUT.mkdir(parents=True, exist_ok=True)
        dest = LORAS_OUT / f"{slug}_{job['name']}.safetensors"
        shutil.copy2(final, dest)
        job["lora"] = dest.relative_to(ROOT).as_posix()            # models/loras: in the install folder
    job.update(state="done", phase="", ended=time.time())
    _save_job(jd, job)
    with _lock:
        _procs.pop(key, None)


@route("POST", "/api/lora/train")
def _train(r: Request):
    pd = _project(r.body.get("project"))
    name = str(r.body.get("name") or "").strip().lower()
    jd = _job_dir(pd, name)
    source = str(r.body.get("source") or "")
    ids = [str(i) for i in (r.body.get("images") or [])]
    if not ids:
        raise PlanError("select the pictures to train on first")
    ready = _ready(r)
    if not ready["ready"]:
        raise PlanError("training cannot start, missing: " + "; ".join(ready["missing"]))
    running = _running_key()
    if running:
        raise PlanError(f"a LoRA is already training ({running}): wait for it or stop it")
    if not ready["gpu_ok"] and not r.body.get("force"):
        raise PlanError(f"the GPU has {ready['gpu_free_mb']:,} MB free and training needs about {NEEDS_GPU_MB:,} MB: "
                        "close what is using it (a render, Ollama, ComfyUI) or tick 'Start anyway'")
    old = _load_job(jd)
    if old and old.get("state") == "running":
        raise PlanError(f"{name} is already training")

    by_id = {it["id"]: it for it in _list(pd, source)}
    chosen = [by_id[i] for i in ids if i in by_id]
    if not chosen:
        raise PlanError("none of the selected pictures belongs to this project's " + SOURCE_LABEL.get(source, source))
    shutil.rmtree(jd / "dataset", ignore_errors=True)
    shutil.rmtree(jd / "cache", ignore_errors=True)
    (jd / "dataset").mkdir(parents=True, exist_ok=True)
    from PIL import Image
    for n, it in enumerate(chosen, 1):
        with Image.open(it["path"]) as im:
            im.convert("RGB").save(jd / "dataset" / f"{n:03d}.png")
        (jd / "dataset" / f"{n:03d}.txt").write_text(caption(it, source), encoding="utf-8")
    (jd / "dataset.toml").write_text(
        "[general]\nresolution = [1024, 1024]\ncaption_extension = \".txt\"\nbatch_size = 1\nenable_bucket = true\n"
        "bucket_no_upscale = false\n\n[[datasets]]\n"
        f"image_directory = \"{(jd / 'dataset').as_posix()}\"\ncache_directory = \"{(jd / 'cache').as_posix()}\"\n"
        "num_repeats = 1\n", encoding="utf-8")
    steps = r.body.get("steps")
    try:
        steps = int(steps) if steps else 0
    except (TypeError, ValueError):
        steps = 0
    steps = steps or max(500, min(2000, len(chosen) * 50))     # about 50 steps a picture
    steps = max(50, min(5000, steps))
    subjects = sorted({s for it in chosen for s in it["subjects"] if s != "(no cast)"})
    job = {"name": name, "project": pd.name, "source": source, "model": BASE["id"], "images": len(chosen),
           "steps": steps, "triggers": {s: trigger(s) for s in subjects}, "state": "running", "phase": "latents",
           "done": ["check", "prepare"], "started": time.time()}
    _save_job(jd, job)
    for phase in ("latents", "text", "train"):
        (jd / f"{phase}.log").unlink(missing_ok=True)
    key = f"{pd.name}/{name}"
    threading.Thread(target=_run_phases, args=(key, pd.name, jd), daemon=True, name=f"lora-{key}").start()
    return _status_of(pd, name)


def _phase_pct(log: Path) -> tuple[float, str]:
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0.0, ""
    text = text.replace("\r", "\n")
    hits = _TQDM.findall(text[-20000:])
    pct = 0.0
    if hits:
        a, b = (int(x) for x in hits[-1])
        pct = 100.0 * a / b if b else 0.0
    return pct, text


def _status_of(pd: Path, name: str) -> dict[str, Any]:
    jd = _job_dir(pd, name)
    job = _load_job(jd)
    if not job:
        raise PlanError(f"no LoRA named {name!r} in this project")
    key = f"{pd.name}/{name}"
    if job.get("state") == "running":
        with _lock:
            p = _procs.get(key)
        alive = p is not None and p.poll() is None
        between = job.get("phase") and not alive and time.time() - (jd / "job.json").stat().st_mtime < 15
        if not alive and not between and not any(t.name == f"lora-{key}" for t in threading.enumerate()):
            job.update(state="stopped", error="Studio was restarted while it trained: start it again")
            _save_job(jd, job)
    phases, log_lines, total = [], [], 0.0
    for pid, label, weight in PHASES:
        if pid in job.get("done", []):
            pct = 100.0
        elif pid == job.get("phase") and pid in ("latents", "text", "train"):
            pct, text = _phase_pct(jd / f"{pid}.log")
            lines = [ln for ln in text.split("\n") if ln.strip()]
            dedup = [ln for i, ln in enumerate(lines) if i + 1 == len(lines) or not (_TQDM.search(ln) and _TQDM.search(lines[i + 1]))]
            log_lines = dedup[-60:]
        else:
            pct = 0.0
        state = "done" if pct >= 100 else ("running" if pid == job.get("phase") and job.get("state") == "running"
                                           else ("failed" if pid == job.get("phase") and job.get("state") == "failed" else "waiting"))
        phases.append({"id": pid, "label": label, "pct": round(pct, 1), "state": state})
        total += weight * pct / 100
    last = job.get("phase") or next((p for p in reversed(job.get("done") or []) if (jd / f"{p}.log").is_file()), "")
    if not log_lines and last:                     # a finished or failed job shows its last phase's log
        _pct, text = _phase_pct(jd / f"{last}.log")
        log_lines = [ln for ln in text.split("\n") if ln.strip()][-60:]
    checkpoints = sorted(p.name for p in (jd / "output").glob("*.safetensors")) if (jd / "output").is_dir() else []
    return {**job, "phases": phases, "pct": round(total, 1), "log": log_lines, "checkpoints": checkpoints}


@route("GET", "/api/lora/status")
def _status(r: Request):
    pd = _project(r.q("project"))
    return _status_of(pd, str(r.q("name") or "").strip().lower())


@route("GET", "/api/lora/jobs")
def _jobs(r: Request):
    pd = _project(r.q("project"))
    d = pd / "lora"
    out = []
    if d.is_dir():
        for jd in sorted(p for p in d.iterdir() if p.is_dir() and (p / "job.json").is_file()):
            try:
                s = _status_of(pd, jd.name)
            except PlanError:
                continue
            out.append({k: s.get(k) for k in ("name", "source", "state", "pct", "images", "steps", "lora", "phase", "triggers", "error")})
    return {"jobs": out, "running": _running_key()}


@route("POST", "/api/lora/stop")
def _stop(r: Request):
    pd = _project(r.body.get("project"))
    name = str(r.body.get("name") or "").strip().lower()
    jd = _job_dir(pd, name)
    job = _load_job(jd)
    if not job:
        raise PlanError(f"no LoRA named {name!r}")
    job.update(state="stopped", error="stopped by you", ended=time.time())
    _save_job(jd, job)
    with _lock:
        p = _procs.pop(f"{pd.name}/{name}", None)
    if p is not None and p.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
        else:
            p.kill()
    return _status_of(pd, name)

