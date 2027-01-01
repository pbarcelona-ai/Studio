"""Add a model (Models & Hardware tab), 2026-12-20: a model added from the page, with no code to write.

- An Ollama name ("qwen3:14b") or a GGUF writer on Hugging Face ("hf.co/org/repo:Q4_K_M"): pulled into Ollama, then it is in
  every writing step's model list.
- A Hugging Face picture or video model: its card is read (what it makes, size, licence, gated) and checked against this
  computer's GPU. With a ComfyUI workflow saved by "Export (API)", Studio finds the prompt, seed, size and picture inputs
  and the model files the workflow loads, and writes a model pack (packs/<image|video>-user-<id>.json, downloaded like
  every pack) and an app (apps/user-<id>/). Its "step_app" makes the steps draw with it when it is picked (step_render).
- Removing one of these takes away its pack and app (and the files no other pack uses), or runs "ollama rm"; it is logged
  in models.md.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from . import config
from .api import HttpError, Request, route
from .common import PlanError
from .log import get_logger

log = get_logger("model_add")

USER_TAG = "-user-"                       # packs/<kind>-user-<id>.json; apps/user-<id>/
_SLUG = re.compile(r"[^a-z0-9]+")
_HF_URL = re.compile(r"^(?:https?://)?(?:www\.)?(?:huggingface\.co|hf\.co)/([\w.-]+/[\w.-]+)", re.I)
_REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
_OLLAMA = re.compile(r"^(?:hf\.co/[\w.-]+/[\w.-]+|[a-z0-9][\w.-]*(?:/[\w.-]+)?)(?::[\w.-]+)?$", re.I)
_WEIGHTS = re.compile(r"\.(?:safetensors|gguf|ckpt|pt|pth|bin)$", re.I)

# what a Hugging Face model makes -> (kind, the Studio steps that can use it)
TASKS = {
    "text-to-image": ("image", "Steps 10-13 (props, cast, turnarounds, sets) and 18 (keyframes)"),
    "image-to-image": ("image", "Steps 10-13 and 18, from a reference picture"),
    "image-to-video": ("video", "Step 19 (video), from each keyframe"),
    "text-to-video": ("video", "Create Anything (Step 19 animates keyframes, so an image-to-video model fits it better)"),
    "text-generation": ("text", "Steps 04-09 and 14 (the writers), through Ollama"),
    "image-text-to-text": ("text", "The picture checker and the writers, through Ollama"),
    "text-to-speech": ("audio", "Steps 15-16 (voices): not added from here yet; it needs its own runner"),
    "text-to-audio": ("audio", "Step 17 (score and foley): not added from here yet; it needs its own runner"),
}

# a ComfyUI loader node's file field -> the models/ folder it reads
LOADER_DIRS = {"unet_name": "diffusion_models", "ckpt_name": "checkpoints", "vae_name": "vae", "clip_name": "text_encoders",
               "clip_name1": "text_encoders", "clip_name2": "text_encoders", "clip_name3": "text_encoders",
               "lora_name": "loras", "model_name": "upscale_models", "control_net_name": "controlnet",
               "clip_vision_name": "clip_vision"}
_TEXT_NODES = ("CLIPTextEncode", "CLIPTextEncodeFlux", "CLIPTextEncodeSD3", "TextEncodeQwenImageEdit", "PrimitiveStringMultiline",
               "PrimitiveString", "CLIPTextEncodeHunyuanDiT", "TextEncodeHunyuanVideo_ImageToVideo", "WanImageToVideo")
_SEED_FIELDS = ("seed", "noise_seed")
_OUT_IMAGE = ("SaveImage", "PreviewImage", "Image Save")
_OUT_VIDEO = ("SaveVideo", "VHS_VideoCombine", "SaveAnimatedWEBP", "SaveWEBM", "CreateVideo", "SaveAnimatedPNG")


def _apps_root() -> Path:
    from . import apps_routes
    return apps_routes._apps_root()


def _packs_root() -> Path:
    from . import apps_routes
    return apps_routes._packs_root()


def _models_root() -> Path:
    from . import apps_routes
    return apps_routes._models_root()


def slug(name: str) -> str:
    return _SLUG.sub("-", name.lower()).strip("-")[:40] or "model"


def _vram_gb() -> float:
    try:
        from . import model_inventory
        return float(model_inventory._vram_gb()[0] or 0.0)
    except Exception:  # noqa: BLE001 - unknown GPU: no fit check
        return 0.0


# ---------------------------------------------------------------- what is it
def parse_ref(ref: str) -> dict[str, str]:
    """{"kind": "hf", "repo"} for a Hugging Face link or org/name; {"kind": "ollama", "name"} for an Ollama name."""
    ref = str(ref or "").strip().strip("/")
    if not ref:
        raise PlanError("paste a Hugging Face link (or org/name) or an Ollama model name")
    low = ref.lower()
    if low.startswith("ollama:"):
        return {"kind": "ollama", "name": ref[7:].strip()} if _OLLAMA.fullmatch(ref[7:].strip()) else {"kind": "", "name": ""}
    if low.startswith("hf.co/") and ":" in ref:                    # Ollama's name for a GGUF on Hugging Face
        return {"kind": "ollama", "name": ref}
    m = _HF_URL.match(ref)
    if m:
        return {"kind": "hf", "repo": m.group(1)}
    if _REPO.fullmatch(ref):                                       # org/name (an Ollama name has a :tag or no slash)
        return {"kind": "hf", "repo": ref}
    if _OLLAMA.fullmatch(ref):
        return {"kind": "ollama", "name": ref}
    raise PlanError(f"not a Hugging Face link or an Ollama name: {ref[:80]}")


def _ollama_base() -> str:
    from .local_vision_qa import ollama_base_url
    return ollama_base_url()


def ollama_models() -> list[str]:
    try:
        with urllib.request.urlopen(f"{_ollama_base()}/api/tags", timeout=2) as resp:
            return [m.get("name", "") for m in json.loads(resp.read().decode("utf-8")).get("models", [])]
    except Exception as e:  # noqa: BLE001 - Ollama not running
        log.debug("ollama tags: %s", e)
        return []


def check_hf(repo: str, info: Any = None) -> dict[str, Any]:
    """What a Hugging Face model is, read from its card: {repo, task, kind, steps, license, gated, files, weights_gb, fits,
    note, ollama}. info: a huggingface_hub ModelInfo (tests pass one)."""
    if info is None:
        from huggingface_hub import HfApi
        try:
            info = HfApi().model_info(repo, files_metadata=True)
        except Exception as e:  # noqa: BLE001 - not found, gated without a token, offline
            raise PlanError(f"Hugging Face could not show {repo}: {str(e).splitlines()[0][:200]}") from e
    tags = [str(t) for t in (getattr(info, "tags", None) or [])]
    task = str(getattr(info, "pipeline_tag", "") or "")
    files = [{"file": s.rfilename, "gb": round((getattr(s, "size", 0) or 0) / 1e9, 2)}
             for s in (getattr(info, "siblings", None) or []) if _WEIGHTS.search(s.rfilename)]
    gguf = [f for f in files if f["file"].lower().endswith(".gguf")]
    if not task:
        task = "text-generation" if gguf and any(t in tags for t in ("llama", "qwen2", "qwen3", "mistral", "gemma", "conversational")) \
            else "text-to-image" if "diffusers" in tags or any("diffusion" in t for t in tags) else ""
    kind, steps = TASKS.get(task, ("", "no Studio step makes this kind of model's output"))
    lic = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), "")
    gated = bool(getattr(info, "gated", False))
    vram = _vram_gb()
    out: dict[str, Any] = {"kind_ref": "hf", "repo": repo, "task": task or "unknown", "kind": kind, "steps": steps, "license": lic,
                           "gated": gated, "files": files[:80], "vram_gb": vram}
    if kind == "text":
        # a writer runs through Ollama: a GGUF repo is pulled straight from Hugging Face, one quantisation
        quants = []
        for f in gguf:
            q = re.search(r"(?i)[-_.]((?:I?Q\d[\w]*|F16|BF16|F32))\.gguf$", f["file"])
            if q and "mmproj" not in f["file"].lower():
                quants.append({"quant": q.group(1).upper(), "gb": f["gb"], "file": f["file"]})
        fit = [q for q in quants if not vram or q["gb"] <= vram * 0.9]
        # Q8_0 is close to the full model at half its size; then the usual quality steps down; full precision last
        order = ["Q8_0", "Q6_K", "Q5_K_M", "Q4_K_M", "Q5_K_S", "Q4_K_S", "IQ4_XS", "Q3_K_M"]
        rank = lambda q: order.index(q["quant"]) if q["quant"] in order else len(order) + (q["quant"] in ("F16", "BF16", "F32"))  # noqa: E731
        best = min(fit, key=rank) if fit else (min(quants, key=lambda q: q["gb"]) if quants else None)
        out["quants"] = quants
        out["ollama"] = f"hf.co/{repo}:{best['quant']}" if best else ""
        out["weights_gb"] = best["gb"] if best else 0.0
        out["fits"] = bool(best) and (not vram or best["gb"] <= vram * 0.9)
        out["note"] = (f"Pull {best['quant']} ({best['gb']} GB) into Ollama" if best else
                       "No GGUF files: Ollama cannot run it. Look for a GGUF version of this model (often org/name-GGUF).")
        return out
    main = [f for f in files if not re.search(r"(?i)vae|text_encoder|clip|t5|lora|mmproj|tokenizer", f["file"])]
    out["weights_gb"] = round(max((f["gb"] for f in main), default=sum(f["gb"] for f in files)), 2)
    out["fits"] = not vram or out["weights_gb"] <= vram * 0.95
    notes = []
    if gated:
        notes.append("gated: accept its licence on Hugging Face first, with the account whose token Studio uses")
    if vram and not out["fits"]:
        notes.append(f"its largest file is {out['weights_gb']} GB, more than this GPU's {vram:g} GB: pick a smaller (fp8 or GGUF) file")
    if kind in ("image", "video"):
        notes.append("add its ComfyUI workflow (Export (API)) to use it in the steps")
    out["note"] = "; ".join(notes)
    return out


def check(ref: str) -> dict[str, Any]:
    r = parse_ref(ref)
    if not r["kind"]:
        raise PlanError("not an Ollama model name")
    if r["kind"] == "ollama":
        have = ollama_models()
        name = r["name"]
        here = name in have or (":" not in name and f"{name}:latest" in have)
        if name.lower().startswith("hf.co/"):
            repo = name[6:].split(":", 1)[0]
            try:
                return {**check_hf(repo), "ollama": name, "kind_ref": "ollama", "name": name, "installed": here}
            except PlanError:
                pass
        return {"kind_ref": "ollama", "name": name, "kind": "text", "installed": here, "ollama_running": bool(have) or _ollama_up(),
                "steps": TASKS["text-generation"][1], "note": "already in Ollama: pick it in a step's model list" if here else
                "Ollama downloads it; its size shows while it downloads"}
    return check_hf(r["repo"])


def _ollama_up() -> bool:
    try:
        with urllib.request.urlopen(f"{_ollama_base()}/api/version", timeout=2):
            return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- Ollama pull, in the background
_PULL: dict[str, Any] = {"name": "", "status": "", "done": True, "error": "", "completed": 0, "total": 0, "t": 0.0}
_PULL_LOCK = threading.Lock()


def _pull(name: str) -> None:
    try:
        req = urllib.request.Request(f"{_ollama_base()}/api/pull", data=json.dumps({"model": name, "stream": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3600) as resp:
            for line in resp:
                if not line.strip():
                    continue
                ev = json.loads(line.decode("utf-8"))
                with _PULL_LOCK:
                    if ev.get("error"):
                        _PULL["error"] = str(ev["error"])
                        break
                    _PULL["status"] = str(ev.get("status") or "")
                    if ev.get("total"):
                        _PULL["total"], _PULL["completed"] = int(ev["total"]), int(ev.get("completed") or 0)
        if not _PULL["error"]:
            log_change(f"added Ollama model `{name}` (Add a model)")
    except Exception as e:  # noqa: BLE001 - Ollama stopped, no network, bad name
        with _PULL_LOCK:
            _PULL["error"] = str(e)[:300]
    finally:
        with _PULL_LOCK:
            _PULL["done"] = True


def start_pull(name: str) -> dict[str, Any]:
    if not _OLLAMA.fullmatch(name or ""):
        raise PlanError("not an Ollama model name")
    if not _ollama_up():
        raise PlanError("Ollama is not running: start it, then pull again")
    with _PULL_LOCK:
        if not _PULL["done"]:
            return {"started": False, **_PULL, "message": f"{_PULL['name']} is still downloading"}
        _PULL.update(name=name, status="starting", done=False, error="", completed=0, total=0, t=time.time())
    threading.Thread(target=_pull, args=(name,), name=f"ollama-pull-{name}", daemon=True).start()
    return {"started": True, **_PULL}


def pull_status() -> dict[str, Any]:
    with _PULL_LOCK:
        return dict(_PULL)


# ---------------------------------------------------------------- a ComfyUI workflow
def _title(node: dict) -> str:
    return str((node.get("_meta") or {}).get("title") or node.get("class_type") or "")


def read_workflow(text: str | dict) -> dict[str, Any]:
    """The roles found in an API-format workflow: {"roles": {role: [{node, field, title, value}]}, "files": [{name, dir,
    node, field}], "outputs": [{node, type}], "problems": [...]}. role: prompt, negative, seed, width, height, image."""
    try:
        wf = json.loads(text) if isinstance(text, str) else dict(text)
    except ValueError as e:
        raise PlanError(f"the workflow is not JSON: {e}") from e
    if isinstance(wf, dict) and "nodes" in wf and "links" in wf:
        raise PlanError("this is ComfyUI's editor format: save it with Workflow > Export (API) instead")
    if not isinstance(wf, dict) or not all(isinstance(v, dict) and "class_type" in v for v in wf.values()):
        raise PlanError("not a ComfyUI API workflow (Workflow > Export (API))")
    # which text nodes feed a sampler's "negative"
    neg_ids: set[str] = set()
    for nid, n in wf.items():
        for key, v in (n.get("inputs") or {}).items():
            if key == "negative" and isinstance(v, list) and v:
                neg_ids.add(str(v[0]))
    roles: dict[str, list[dict]] = {k: [] for k in ("prompt", "negative", "seed", "width", "height", "image")}
    files, outputs, problems = [], [], []
    for nid, n in wf.items():
        ct, ins, title = str(n.get("class_type")), n.get("inputs") or {}, _title(n)
        for field, val in ins.items():
            if isinstance(val, list):
                continue                                   # a link to another node, not a value
            ref = {"node": nid, "field": field, "title": title, "value": val}
            if field in ("text", "prompt", "value", "positive_prompt", "string") and isinstance(val, str) and \
                    (ct in _TEXT_NODES or "text" in ct.lower() or "prompt" in title.lower() or "string" in ct.lower()):
                neg = nid in neg_ids or re.search(r"(?i)negative", title)
                roles["negative" if neg else "prompt"].append(ref)
            elif field in _SEED_FIELDS and isinstance(val, (int, float)):
                roles["seed"].append(ref)
            elif field in ("width", "height") and isinstance(val, (int, float)):
                roles[field].append(ref)
            elif ct in ("LoadImage", "LoadImageOutput") and field == "image":
                roles["image"].append(ref)
            elif field in LOADER_DIRS and isinstance(val, str) and _WEIGHTS.search(val):
                d = LOADER_DIRS[field]                     # unet_name (GGUF loaders too) -> diffusion_models
                files.append({"name": Path(val.replace("\\", "/")).name, "path": val.replace("\\", "/"), "dir": d, "node": nid, "field": field})
        if ct in _OUT_IMAGE or ct in _OUT_VIDEO:
            outputs.append({"node": nid, "type": "video" if ct in _OUT_VIDEO else "image", "label": title})
    roles["prompt"].sort(key=lambda r: (not re.search(r"(?i)positive|prompt", r["title"]), len(str(r["value"])) == 0))
    if not roles["prompt"]:
        problems.append("no prompt text node found: is there a CLIPTextEncode (or a text box) for the prompt?")
    if not outputs:
        problems.append("no Save Image / Save Video node: the result would not be kept")
    return {"roles": roles, "files": files, "outputs": outputs, "problems": problems, "nodes": len(wf), "workflow": wf}


def match_files(files: list[dict], repo_files: list[dict], repo: str) -> list[dict]:
    """The workflow's model files with where each comes from: this repo (same file name), already in models/, or missing."""
    by_name = {Path(f["file"]).name.lower(): f for f in repo_files}
    root = _models_root()
    out = []
    for f in files:
        on_disk = (root / f["dir"] / f["path"]).is_file() or (root / f["dir"] / f["name"]).is_file()
        hit = by_name.get(f["name"].lower())
        out.append({**f, "repo": repo if hit else "", "file": hit["file"] if hit else "", "gb": hit["gb"] if hit else 0.0,
                    "state": "here" if on_disk else "download" if hit else "missing"})
    return out


# ---------------------------------------------------------------- save, list, remove
def save(body: dict[str, Any]) -> dict[str, Any]:
    """Write the pack and the app. body: name, kind (image|video), repo, license, workflow (API JSON), roles ({role: "node.field"}),
    files ([{repo, file, dir, name, gb}], with "repo:file" lines for files from other repos), output ("node")."""
    name = str(body.get("name") or "").strip()
    kind = str(body.get("kind") or "image")
    if not name:
        raise PlanError("give the model a name")
    if kind not in ("image", "video"):
        raise PlanError("only picture and video models are added with a workflow")
    info = read_workflow(body.get("workflow") or "")
    wf = info.pop("workflow")
    sid = slug(name)
    pack_id, app_id = f"{kind}{USER_TAG}{sid}", f"user-{sid}"
    if (_packs_root() / f"{pack_id}.json").exists() or (_apps_root() / app_id).exists():
        if not body.get("replace"):
            raise PlanError(f"a model named {name!r} was added before: remove it first, or tick Replace")

    def bind(role: str) -> list[dict]:
        v = str((body.get("roles") or {}).get(role) or "")
        if not v:
            first = info["roles"].get(role) or []
            v = f"{first[0]['node']}.{first[0]['field']}" if first and role in ("prompt", "seed", "width", "height", "image") else ""
        if not v or v == "none":
            return []
        node, _, field = v.rpartition(".")
        if node not in wf or field not in (wf[node].get("inputs") or {}):
            raise PlanError(f"{role}: node {node} has no input {field!r}")
        return [{"node": node, "field": field}]

    inputs: list[dict] = [{"id": "prompt", "type": "textarea", "label": "Prompt", "required": True,
                           "default": "a red fox in a snowy forest", "bind": bind("prompt")}]
    if not inputs[0]["bind"]:
        raise PlanError("choose which node takes the prompt")
    if b := bind("negative"):
        inputs.append({"id": "negative", "type": "textarea", "label": "Leave out", "default": "", "bind": b})
    for role, label, lo, hi in (("width", "Width", 256, 2048), ("height", "Height", 256, 2048)):
        if b := bind(role):
            node, field = b[0]["node"], b[0]["field"]
            inputs.append({"id": role, "type": "number", "label": label, "min": lo, "max": hi, "step": 16,
                           "default": int(wf[node]["inputs"][field]), "bind": b})
    if b := bind("image"):
        inputs.append({"id": "image", "type": "image", "label": "Reference picture", "required": False, "bind": b})
    if b := bind("seed"):
        inputs.append({"id": "seed", "type": "seed", "label": "Seed", "default": -1, "bind": b})
    out_node = str(body.get("output") or (info["outputs"][0]["node"] if info["outputs"] else ""))
    if out_node not in wf:
        raise PlanError("choose the node that saves the result")
    otype = next((o["type"] for o in info["outputs"] if o["node"] == out_node), kind)

    models = []
    for f in body.get("files") or []:
        repo, file = str(f.get("repo") or "").strip(), str(f.get("file") or "").strip()
        if not repo or not file:
            continue
        if not _REPO.fullmatch(repo) or ".." in file.split("/"):
            raise PlanError(f"not a Hugging Face file: {repo}/{file}")
        d = str(f.get("dir") or "diffusion_models")
        if d not in set(LOADER_DIRS.values()) | {"diffusion_models", "checkpoints"}:
            raise PlanError(f"unknown models folder {d!r}")
        fname = str(f.get("name") or Path(file).name).replace("\\", "/")
        if ".." in fname.split("/") or fname.startswith("/") or re.match(r"^[A-Za-z]:", fname) or not _WEIGHTS.search(fname):
            raise PlanError(f"not a model file name: {fname}")
        models.append({"repo": repo, "file": file, "dir": d, "name": fname,
                       "gb": float(f.get("gb") or 0.0), "license": str(body.get("license") or ""), "gated": bool(body.get("gated"))})
    if not models:
        raise PlanError("no model files to download: tick the workflow's files (or add repo:file lines)")
    biggest = max((m["gb"] for m in models), default=0.0)
    app = {"$schema": "../../schema/app.schema.json", "id": app_id, "name": name, "section": kind, "pack": pack_id,
           "status": "ready", "summary": f"Added from Models & Hardware ({body.get('repo') or 'Hugging Face'}).",
           "workflow": "workflow.api.json", "inputs": inputs, "outputs": [{"node": out_node, "type": otype, "label": "Result"}],
           "models": [{k: m[k] for k in ("repo", "file", "dir", "gb", "license")} for m in models],
           "credits": [f"{name}: {body.get('repo') or ''} ({body.get('license') or 'see its model card'})"],
           "min_vram_gb": round(biggest * 1.15, 1), "platforms": ["win_cuda", "linux_cuda"],
           "source": {"notes": "Added on the Models & Hardware page (Add a model)."}}
    pack = {"pack": pack_id, "title": name, "apps": [app_id], "step_app": app_id, "user_added": True,
            "columns": ["t2i"] if kind == "image" else (["i2v"] if any(i["id"] == "image" for i in inputs) else ["t2v"]),
            "download_gb": round(sum(m["gb"] for m in models), 2), "needs_hf_token": any(m["gated"] for m in models),
            "custom_nodes": [], "min_vram_gb": app["min_vram_gb"], "added": time.strftime("%Y-%m-%d"),
            "source_repo": str(body.get("repo") or ""),
            "models": [{**m, "used_by": [app_id]} for m in models]}
    adir = _apps_root() / app_id
    adir.mkdir(parents=True, exist_ok=True)
    (adir / "workflow.api.json").write_text(json.dumps(wf, indent=1), encoding="utf-8")
    (adir / "app.json").write_text(json.dumps(app, indent=2, ensure_ascii=False), encoding="utf-8")
    (_packs_root() / f"{pack_id}.json").write_text(json.dumps(pack, indent=2, ensure_ascii=False), encoding="utf-8")
    log_change(f"added `{name}` ({body.get('repo') or 'workflow'}) as model pack {pack_id} (Add a model)")
    return {"pack": pack_id, "app": app_id, "pick": f"pack:{pack_id}", "download_gb": pack["download_gb"], "inputs": [i["id"] for i in inputs]}


def added() -> dict[str, Any]:
    from local_runners import model_packs
    root = _models_root()
    packs = []
    for pid, p in sorted(model_packs.load_pack_catalog(_packs_root()).items()):
        if not p.get("user_added"):
            continue
        miss = [m for m in p.get("models") or [] if not (root / m["dir"] / m["name"]).is_file()]
        packs.append({"pack": pid, "name": p.get("title") or pid, "app": p.get("step_app"), "pick": f"pack:{pid}",
                      "repo": p.get("source_repo", ""), "added": p.get("added", ""), "download_gb": p.get("download_gb", 0),
                      "missing_gb": round(sum(float(m.get("gb") or 0) for m in miss), 2), "ready": not miss})
    return {"packs": packs, "ollama": ollama_models()}


def remove(body: dict[str, Any]) -> dict[str, Any]:
    """Take away a model added here: kind "pack" (its pack, app, and the files no other pack names) or "ollama" (ollama rm)."""
    kind, ident = str(body.get("kind") or ""), str(body.get("id") or "").strip()
    if kind == "ollama":
        if not _OLLAMA.fullmatch(ident):
            raise PlanError("not an Ollama model name")
        req = urllib.request.Request(f"{_ollama_base()}/api/delete", data=json.dumps({"model": ident}).encode(),
                                     headers={"Content-Type": "application/json"}, method="DELETE")
        try:
            urllib.request.urlopen(req, timeout=60).read()
        except Exception as e:  # noqa: BLE001
            raise PlanError(f"Ollama could not remove {ident}: {e}") from e
        log_change(f"removed Ollama model `{ident}` (Models & Hardware)")
        return {"removed": ident}
    if kind != "pack" or USER_TAG not in ident or not re.fullmatch(r"[a-z0-9-]+", ident):
        raise HttpError(400, "only models added from this page can be removed here")
    from local_runners import model_packs
    cat = model_packs.load_pack_catalog(_packs_root())
    p = cat.get(ident)
    if not p or not p.get("user_added"):
        raise HttpError(404, f"no added model {ident}")
    others = {(m.get("dir"), m.get("name")) for pid, q in cat.items() if pid != ident for m in q.get("models") or []}
    freed = 0.0
    if body.get("delete_files"):
        root = _models_root().resolve()
        for m in p.get("models") or []:
            f = (root / str(m["dir"]) / str(m["name"])).resolve()
            if (m["dir"], m["name"]) in others or root not in f.parents or not f.is_file():
                continue
            freed += f.stat().st_size / 1e9
            f.unlink()
    app = str(p.get("step_app") or "")
    if app.startswith("user-") and (_apps_root() / app).is_dir():
        shutil.rmtree(_apps_root() / app)
    (_packs_root() / f"{ident}.json").unlink(missing_ok=True)
    log_change(f"removed `{p.get('title') or ident}` (model pack {ident}{f', {freed:.1f} GB of files' if freed else ''})")
    return {"removed": ident, "freed_gb": round(freed, 1)}


def log_change(line: str) -> None:
    """One dated line under models.md's "Added and removed from the page" (made when missing)."""
    f = config.ROOT / "models.md"
    if not f.is_file():
        return
    head = "## Added and removed from the page"
    try:
        text = f.read_text(encoding="utf-8")
        entry = f"- {time.strftime('%Y-%m-%d')}: {line}"
        text = text.replace(head, f"{head}\n{entry}", 1) if head in text else text.rstrip() + f"\n\n{head}\n{entry}\n"
        f.write_text(text, encoding="utf-8")
    except OSError as e:
        log.debug("models.md: %s", e)


# ---------------------------------------------------------------- a step draws with an added model
def step_app_for(pick: str) -> tuple[Path, dict[str, Any]] | None:
    """(app dir, manifest) of the app a "pack:<id>" pick draws with, when that pack names one ("step_app"); else None."""
    if not str(pick).startswith("pack:"):
        return None
    from local_runners import model_packs
    p = model_packs.load_pack_catalog(_packs_root()).get(pick[5:])
    app = str((p or {}).get("step_app") or "")
    if not app:
        return None
    from . import apps_routes
    try:
        return apps_routes._load_app_manifest(app)
    except HttpError:
        return None


def step_app_takes_image(pick: str) -> bool:
    """True when the step app of a "pack:<id>" pick has an "image" input (it can use a reference picture). A text-only
    app (Krea 2, MOSS-Image) cannot: a picture drawn from reference pictures or turned from another stays on the usual
    engines, so a character's views and edits still follow their pictures."""
    found = step_app_for(pick)
    return bool(found) and any(i.get("id") == "image" for i in found[1].get("inputs") or [])


def _option_values(inp: dict[str, Any]) -> list[int]:
    """The sizes a select input lists ([] for a free number)."""
    if inp.get("type") != "select":
        return []
    out = []
    for o in inp.get("options") or []:
        try:
            out.append(int(o.get("value") if isinstance(o, dict) else o))
        except (TypeError, ValueError):
            continue
    return out


# an app's own prompt rewriter (Krea 2's "Enhance prompt", MOSS-Image's "Rewrite my prompt"): off for a film step, whose
# prompt is already written in full; Krea 2's rewriter also picks a style and medium of its own
_REWRITE_INPUTS = ("enhance", "rewrite", "expand")


def step_render(pick: str, prompt: str, out_path: Path, *, negative: str = "", seed: int = -1, aspect_ratio: str = "16:9",
                ref_image: Path | None = None) -> str:
    """Draw with the app of an added model; returns "pack:<id>", or "" when the pick has no step app."""
    found = step_app_for(pick)
    if not found:
        return ""
    app_dir, manifest = found
    ids = {i["id"]: i for i in manifest.get("inputs") or []}
    values: dict[str, Any] = {"prompt": prompt}
    values.update({k: False for k in _REWRITE_INPUTS if ids.get(k, {}).get("type") == "toggle"})
    if "negative" in ids:
        values["negative"] = negative
    if "seed" in ids:
        values["seed"] = seed
    if "width" in ids and "height" in ids:
        try:
            a, b = (float(x) for x in aspect_ratio.split(":", 1))
            want = a / b
        except (ValueError, ZeroDivisionError):
            want = 16.0 / 9.0
        area = float(ids["width"].get("default", 1024)) * float(ids["height"].get("default", 1024))
        w = (area * want) ** 0.5
        values["width"], values["height"] = int(round(w / 16) * 16), int(round(area / w / 16) * 16)
        ws, hs = (_option_values(ids[k]) for k in ("width", "height"))
        if ws or hs:
            # a size chosen from a list (MOSS-Image's 768-1536): the listed pair nearest the aspect, then the area; the
            # app refuses any other value
            import math
            ws, hs = ws or [values["width"]], hs or [values["height"]]
            values["width"], values["height"] = min(((x, y) for x in ws for y in hs if x > 0 and y > 0),
                                                    key=lambda s: (round(abs(math.log(s[0] / s[1] / want)), 2),
                                                                   abs(s[0] * s[1] - area)))
    if "image" in ids and ref_image is not None and Path(ref_image).is_file():
        values["image"] = str(ref_image)
    from local_runners.comfyui_runner import ComfyUIRunner

    from . import gpus
    work = out_path.parent / f".{out_path.stem}_{manifest['id']}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        res = ComfyUIRunner().run({"app_dir": str(app_dir), "values": values, "output_dir": str(work), "profile": gpus.gpu_profile()})
        made = Path(str(res.get("output_path") or ""))
        if not made.is_file():
            raise PlanError(f"{manifest.get('name')} made no file")
        if out_path.suffix.lower() == made.suffix.lower():
            shutil.copy2(made, out_path)
        elif out_path.suffix.lower() != ".png":
            raise PlanError(f"{manifest.get('name')} saved a {made.suffix} file, not {out_path.suffix}: "
                            "end its workflow with a Save Video node (mp4)")
        else:
            from PIL import Image
            Image.open(made).save(out_path)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return pick


# ---------------------------------------------------------------- routes
@route("GET", "/api/model_add/check")
def _check(r: Request):
    return check(r.q("ref"))


@route("POST", "/api/model_add/workflow")
def _workflow(r: Request):
    info = read_workflow(r.body.get("workflow") or "")
    info.pop("workflow", None)
    repo_files = r.body.get("repo_files") or []
    info["files"] = match_files(info["files"], repo_files, str(r.body.get("repo") or ""))
    return info


@route("POST", "/api/model_add/save")
def _save(r: Request):
    return save(r.body)


@route("POST", "/api/model_add/ollama_pull")
def _pull_start(r: Request):
    return start_pull(str(r.body.get("name") or "").strip())


@route("GET", "/api/model_add/ollama_pull")
def _pull_get(_r: Request):
    return pull_status()


@route("GET", "/api/model_add/list")
def _list(_r: Request):
    return added()


@route("POST", "/api/model_add/remove")
def _remove(r: Request):
    return remove(r.body)
