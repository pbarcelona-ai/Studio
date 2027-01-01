"""Step 18: a shot with three or more characters is drawn in two passes.

Image models draw two characters right; with three or more pictures they repeat one and drop another, and a toy
comes out as tall as the boy (its sheet fills the frame). So:

    pass 1   the keyframe model draws the shot with its two tallest characters (by the screenplay's sizes, Step 08):
             the shot planned with only them, and the sentences that name the others taken out
    pass 2   Qwen-Image-Edit 2509 (ComfyUI, Lightning 4 steps) adds the rest in one edit: image 1 is the pass-1
             picture, image 2 the line-up of the tallest and the ones added at their true sizes (size_scale.lineup),
             so each is copied at its size next to the tallest. Each is named by what it is ("the toy spaceship"):
             the model does not know the film's names
    checks   the cast check after each pass; a fault is fixed by the edit model (fix(): the cast's line-up as image
             2), then made again with a new seed. Both passes passing is the keyframe; otherwise the caller draws the
             shot the usual way

The keyframe model draws every first picture; the edit model (EDIT_MODELS: Step 18's Edit model pick, or a shot's
own on its card) makes every change to it. drawing_plan() writes on each shot what is done with which model.
It runs only when an edit model is picked and ready (ComfyUI with its node and model), every added character has a
size and a picture, and STUDIO_CROWD_PASSES is not 0. Tests showed the line-up is what makes the sizes right: 4 of 4 shots, against 2 of 4 with
the characters' pictures shrunk on their own and 0 of 4 drawn in one pass.
"""
from __future__ import annotations

import copy
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("studio.crowd_passes")

QWEN_UNET = "qwen_image_edit_2509_fp8_e4m3fn.safetensors"
QWEN_LORA = "Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors"
QWEN_CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
QWEN_VAE = "qwen_image_vae.safetensors"
MIN_CAST = 3
_READY: dict[str, Any] = {"at": 0.0, "ok": False}


def enabled() -> bool:
    return os.environ.get("STUDIO_CROWD_PASSES", "1").strip().lower() not in ("0", "false", "no", "off")


def qwen_ready(runner: Any = None) -> bool:
    """ComfyUI is up with the Qwen edit node and model (asked at most once a minute)."""
    if time.time() - float(_READY["at"]) < 60:
        return bool(_READY["ok"])
    ok = False
    try:
        if runner is None:
            from local_runners.comfyui_runner import ComfyUIRunner
            runner = ComfyUIRunner()
        if runner.is_installed() and runner.has_node("TextEncodeQwenImageEditPlus"):
            import json
            import urllib.request
            with urllib.request.urlopen(f"{runner.base_url}/object_info/UNETLoader", timeout=3.0) as r:
                info = json.loads(r.read().decode("utf-8"))
            names = ((((info.get("UNETLoader") or {}).get("input") or {}).get("required") or {}).get("unet_name") or [[]])[0]
            ok = QWEN_UNET in names
    except Exception as e:  # noqa: BLE001
        log.debug("Qwen edit not ready: %s", e)
    _READY.update(at=time.time(), ok=ok)
    return ok


# The model that changes a drawn keyframe: pass 2 of a crowded shot, and the fix of a fault the cast check found.
# The keyframe model (Step 18's pick, or the shot's own) draws every first picture.
EDIT_MODELS = {"qwen-image-edit-2509": "Qwen-Image-Edit 2509 (ComfyUI)"}
DEFAULT_EDIT = "qwen-image-edit-2509"
EDIT_STEP = "18edit"                     # its key in the project's step_models.json
OFF = "off"


def edit_ready(model: str) -> bool:
    return model in EDIT_MODELS and qwen_ready()


def edit_choices() -> list[dict[str, Any]]:
    """The Edit model list: each edit model (ready when ComfyUI has it), and none."""
    ok = qwen_ready()
    return [*({"id": k, "label": v, "ready": ok} for k, v in EDIT_MODELS.items()),
            {"id": OFF, "label": "None: a fault is drawn again with the keyframe model, crowded shots in one pass",
             "ready": True}]


def _step_pick(pd: Path, key: str) -> str:
    import json
    import step_layout
    try:
        doc = json.loads((step_layout.project_path(pd) / "step_models.json").read_text(encoding="utf-8"))
        return str(doc.get(key) or "").strip() if isinstance(doc, dict) else ""
    except (OSError, ValueError):
        return ""


def edit_model(pd: Path, sid: str = "", body: dict[str, Any] | None = None) -> str:
    """The edit model of a shot: the render's own ("edit_model"), else the shot's pick on its card, else Step 18's
    Edit model, else the default. "" when none is to be used (picked None, or STUDIO_CROWD_PASSES=0)."""
    from studio_app import keyframe_store
    pick = str((body or {}).get("edit_model") or "").strip()
    if not pick and sid:
        pick = keyframe_store.shot_models(pd).get(sid, {}).get("edit", "")
    if not pick:
        pick = _step_pick(pd, EDIT_STEP)
    if pick in ("", "auto"):
        pick = DEFAULT_EDIT if enabled() else OFF
    return pick if pick in EDIT_MODELS else ""


def _bare(n: str) -> str:
    import cast_records
    return cast_records.bare_name(n)


def by_height(pd: Path, names: list[str]) -> list[str]:
    """The names tallest first by the screenplay's sizes; one without a size keeps its place after those with one."""
    import item_sizes
    hs = {n: float(item_sizes.size_of(pd, n).get("h") or item_sizes.size_of(pd, _bare(n)).get("h") or 0) for n in names}
    return sorted(names, key=lambda n: (-hs[n], names.index(n)))


def crowded(pd: Path, cast: list[str]) -> bool:
    """Three or more characters, each with a size from Step 08: a shot for two passes."""
    if len(cast) < MIN_CAST:
        return False
    import item_sizes
    sized = [n for n in cast if item_sizes.size_of(pd, n) or item_sizes.size_of(pd, _bare(n))]
    return len(sized) >= MIN_CAST


def applies(pd: Path, cast: list[str], body: dict[str, Any] | None = None, sid: str = "") -> bool:
    """The shot is drawn in two passes: crowded, and an edit model picked and ready."""
    if (body or {}).get("crowd_passes") is False or not crowded(pd, cast):
        return False
    m = edit_model(pd, sid, body)
    return bool(m) and edit_ready(m)


def _drop_names(text: str, names: list[str]) -> str:
    """The text without the sentences that name any of `names`, and without the names left in lists ("A, B and C")."""
    keep = []
    for s in re.split(r"(?<=[.!?])\s+", text or ""):
        if not any(re.search(rf"(?i)\b{re.escape(_bare(n))}\b", s) for n in names):
            keep.append(s)
    out = " ".join(keep)
    for n in names:
        out = re.sub(rf"(?i)(?:,\s*|\s+and\s+)?\b{re.escape(_bare(n))}\b", "", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def pass1_plan(pd: Path, slug: str, shot_id: str, keep: list[str], ctx: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The shot planned with only `keep` of its characters: their pictures and lines, the others' sentences out."""
    from studio_app import keyframe_context, shot_compiler
    found = shot_compiler._shot(pd, shot_id)
    if found is None:
        return None
    sc, sh = found
    ctx = ctx or keyframe_context.load_keyframe_project_context(slug, pd)
    sc_id = str(sc.get("id") or sc.get("scene") or "")
    wanted = {_bare(n).lower() for n in keep}
    sh1 = copy.deepcopy(sh)
    sh1["characters"] = [c for c in sh.get("characters") or [] if _bare(str(c)).lower() in wanted]
    resolved = None
    try:
        resolved = keyframe_context.build_shot_keyframe_info(sh1, sc_id, str(sc.get("heading") or ""), ctx).get("compiled_cast")
        resolved = [x for x in resolved or [] if _bare(str(x.get("name") or "")).lower() in wanted] or None
    except Exception as e:  # noqa: BLE001
        log.debug("pass 1 cast resolution failed for %s: %s", shot_id, e)
    others = [str(c) for c in sh.get("characters") or [] if _bare(str(c)).lower() not in wanted]
    for k in ("composition", "blocking", "action", "description", "expression"):
        if isinstance(sh1.get(k), str):
            sh1[k] = _drop_names(sh1[k], others)
    plan = shot_compiler.plan_for(pd, slug, sc, sh1, ctx=ctx, resolved=resolved)
    plan["prompt"] = _drop_names(plan["prompt"], others)
    return plan


def what_of(pd: Path, name: str) -> str:
    """What a character is, for a model that does not know its name: "the toy spaceship" (Step 08's sizes)."""
    import item_sizes
    for it in item_sizes.load(pd).get("items") or []:
        if _bare(str(it.get("name") or "")).lower() == _bare(name).lower():
            what = item_sizes.noun(str(it.get("what") or ""))
            if what:
                return f"the {what}"
    return _bare(name)


_ORDINAL = ("first", "second", "third", "fourth", "fifth", "sixth")


def edit_prompt(pd: Path, shot: dict[str, Any], anchor: str, added: list[str], cast: list[str] | None = None) -> str:
    """Pass 2's instruction. Image 1 is the pass-1 picture, image 2 the line-up: `anchor` first, then `added` left to
    right. Each added one is named by its place in the line-up and what it is (the model does not know the film's
    names). Where it goes: only the shot's sentences about it alone; a sentence about the whole shot ("a medium shot
    of the boy seated...") made the model draw the picture anew, the boy twice. The anchor is already in image 1:
    copied from image 2 as well, it was a second boy."""
    whats = {n: what_of(pd, n) for n in dict.fromkeys([anchor, *added, *(cast or [])])}
    others = [n for n in whats if n not in added]
    text = " ".join(str(shot.get(k) or "") for k in ("blocking", "action"))
    where = []
    for s in re.split(r"(?<=[.!?])\s+", text):
        hit = [n for n in added if re.search(rf"(?i)\b{re.escape(_bare(n))}\b", s)]
        if len(hit) == 1 and not any(re.search(rf"(?i)\b{re.escape(_bare(o))}\b", s) for o in others + [x for x in added if x not in hit]):
            where.append(re.sub(rf"(?i)\b{re.escape(_bare(hit[0]))}\b", whats[hit[0]], s))
    where_txt = " ".join(where)[:300]
    where_txt = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), where_txt)
    named = [f"{whats[n]} ({_ORDINAL[i + 1] if i + 1 < len(_ORDINAL) else 'next'} from the left in image 2)"
             for i, n in enumerate(added)]
    listed = ", ".join(named[:-1]) + (" and " if len(named) > 1 else "") + named[-1]
    one = " and ".join(f"one {whats[n].removeprefix('the ')}" for n in added)
    return (f"Add {listed} into image 1, each exactly as it looks in image 2 and at the same size next to "
            f"{whats[anchor]} as in image 2. " + (f"{where_txt} " if where_txt else
            "Place them on the floor or a surface near the others, where they can be seen. ") +
            f"{whats[anchor].capitalize()} on the left of image 2 is already in image 1: do not add another. Keep "
            f"everything in image 1 exactly as it is: every figure, the set, the camera and the light. Exactly "
            f"{one} added, and no other new figure.")


def fix_prompt(pd: Path, order: list[str], faults: list[str]) -> str:
    """The edit that fixes what the cast check found. Image 2 is the line-up of the shot's cast (`order`, left to
    right) at their true sizes; each is named by what it is and its place there."""
    whats = {n: what_of(pd, n) for n in order}
    place = {n: (_ORDINAL[i] if i < len(_ORDINAL) else "next") for i, n in enumerate(order)}

    def named(text: str) -> str:
        for n in sorted(order, key=lambda x: -len(_bare(x))):
            text = re.sub(rf"(?i)\b{re.escape(_bare(n))}\b", whats[n], text)
        return text
    todo = []
    for f in faults:
        m = re.match(r"(?i)(.+?) is not in the picture", f)
        hit = next((n for n in order if m and _bare(n).lower() == m.group(1).strip().lower()), None)
        if re.match(r"(?i)remove\b", f):
            todo.append(f"{named(f)}, filling the space with the set behind it")
        elif re.match(r"(?i)make\b", f):
            todo.append(named(f))
        elif hit:
            todo.append(f"add {whats[hit]} ({place[hit]} from the left in image 2) at the same size next to the "
                        f"others as in image 2")
        elif re.search(r"(?i)\bextra\b|\btwice\b|\btwo\b", f):
            todo.append("remove every figure that is not one of those in image 2, and any second copy of one, "
                        "filling the space with the set behind it")
        else:
            todo.append(f"fix this: {named(f)}; each looks exactly as in image 2")
    listed = ", ".join(whats[n] for n in order[:-1]) + (" and " if len(order) > 1 else "") + whats[order[-1]]
    one = ", ".join(f"one {whats[n].removeprefix('the ')}" for n in order)
    steps = "; ".join(dict.fromkeys(todo))
    return (f"Image 2 shows {listed} at their true sizes, left to right. In image 1, {steps}. Image 1 must then "
            f"show exactly {one}, each as in image 2. Keep everything else in image 1 exactly as it is: the set, "
            f"the camera, the light and where each figure stands.")


def fix(pd: Path, png: Path, cast: list[str], faults: list[str], seed: int, *, pictures: dict[str, Path] | None = None,
        model: str = DEFAULT_EDIT) -> dict[str, Any]:
    """Fix `png` in place with the edit model: the line-up of `cast` is image 2 (kept next to the picture in _crowd/
    as <shot>.fix-lineup.png, with the picture before it as <shot>.before-fix.png). Returns {"prompt", "lineup"}."""
    import size_scale
    if not edit_ready(model):
        raise RuntimeError(f"the edit model {model} is not ready (ComfyUI with it running)")
    order = by_height(pd, cast)
    tmp_dir = png.parent / "_crowd"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stem = png.name.removesuffix(".png")
    lu = size_scale.lineup(pd, order, pd / "assets" / "turnarounds", tmp_dir / f"{stem}.fix-lineup.png",
                           pictures=pictures)
    if lu.get("status") != "ok":
        raise RuntimeError("no line-up of the cast: " + "; ".join(f"{x['name']} {x['why']}" for x in lu.get("left_out") or []))
    shown = [f["name"] for f in lu.get("figures") or []]
    before = tmp_dir / f"{stem}.before-fix.png"
    shutil.copy2(png, before)
    text = fix_prompt(pd, shown, faults)
    qwen_edit(before, [Path(lu["path"])], text, png, seed)
    return {"prompt": text, "lineup": str(lu["path"])}


def _label(models: dict[str, str], mid: str) -> str:
    return models.get(mid) or mid


def drawing_plan(pd: Path, sid: str, cast: list[str], draw_label: str, *, body: dict[str, Any] | None = None,
                 last: dict[str, Any] | None = None) -> dict[str, Any]:
    """What Step 18 does with this shot, and with which model: written on the shot's card so you can see it before
    and after a render. `last`: the shot's last render (render.json), for the pictures each pass used."""
    em = edit_model(pd, sid, body)
    e_label = _label(EDIT_MODELS, em) if em else ""
    ready = bool(em) and edit_ready(em)
    two = crowded(pd, cast) and (body or {}).get("crowd_passes") is not False
    steps: list[str] = []
    if two and em:
        order = by_height(pd, cast)
        first, added = order[:2], order[2:]
        steps.append(f"Pass 1, {draw_label}: draw the shot with {' and '.join(first)} only (the two tallest), "
                     f"from their pictures and the set.")
        steps.append(f"Pass 2, {e_label}: add {', '.join(added)} into the pass-1 picture (image 1), copied from a "
                     f"line-up of {first[0]} and {', '.join(added)} at their true sizes (image 2).")
    elif two:
        steps.append(f"{draw_label}: draw the whole shot in one pass. It has {len(cast)} characters: pick an Edit "
                     f"model to draw it in two passes (two first, the rest added at their true sizes).")
    else:
        steps.append(f"{draw_label}: draw the whole shot.")
    steps.append(f"Check: each character once, nobody extra. A fault is fixed by {e_label} from a line-up of the "
                 f"cast, then drawn again with a new seed if it is still there." if em else
                 "Check: each character once, nobody extra. A fault is drawn again with a new seed.")
    if em and not ready:
        steps.append(f"{e_label} is not ready: start ComfyUI with it, or the shot is drawn in one pass and faults "
                     f"drawn again.")
    out: dict[str, Any] = {"two_pass": bool(two and em), "edit_model": em, "edit_label": e_label,
                           "edit_ready": ready, "draw_label": draw_label, "steps": steps, "pictures": []}
    cp = (last or {}).get("crowd_passes") or {}
    fx = (last or {}).get("edit_fix") or {}
    import step_layout
    kdir = step_layout.project_path(pd) / "keyframes" / "_crowd"
    for name, what in ((f"{sid}.pass1.png", "pass 1 picture (image 1 of pass 2)"),
                       (f"{sid}.lineup.png", "line-up for pass 2 (image 2)"),
                       (f"{sid}.before-fix.png", "picture before the fix"),
                       (f"{sid}.fix-lineup.png", "line-up for the fix (image 2)")):
        if (kdir / name).is_file():
            out["pictures"].append({"name": name, "what": what})
    prompts = list(cp.get("prompts") or [])
    if len(prompts) > 1:
        out["pass2_instruction"] = prompts[1]
    if fx.get("prompt"):
        out["fix_instruction"] = fx["prompt"]
    return out


def qwen_graph(prompt: str, uploaded: list[str], seed: int) -> dict[str, Any]:
    """The ComfyUI graph: image 1 (scaled to one megapixel) edited by `prompt`, the others as references."""
    g: dict[str, Any] = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": QWEN_UNET, "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": QWEN_LORA, "strength_model": 1.0}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.0}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": QWEN_CLIP, "type": "qwen_image", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": QWEN_VAE}},
    }
    for i, n in enumerate(uploaded[:3]):
        g[f"1{i}"] = {"class_type": "LoadImage", "inputs": {"image": n}}
    g["20"] = {"class_type": "ImageScaleToTotalPixels",
               "inputs": {"image": ["10", 0], "upscale_method": "lanczos", "megapixels": 1.0, "resolution_steps": 8}}
    imgs = {"image1": ["20", 0], **{f"image{i + 1}": [f"1{i}", 0] for i in range(1, len(uploaded[:3]))}}
    g["21"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "vae": ["5", 0], "prompt": prompt, **imgs}}
    g["22"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "vae": ["5", 0], "prompt": "", **imgs}}
    g["23"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["20", 0], "vae": ["5", 0]}}
    g["24"] = {"class_type": "KSampler", "inputs": {"model": ["3", 0], "positive": ["21", 0], "negative": ["22", 0],
                                                    "latent_image": ["23", 0], "seed": int(seed) & 0x7FFFFFFF, "steps": 4,
                                                    "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}}
    g["25"] = {"class_type": "VAEDecode", "inputs": {"samples": ["24", 0], "vae": ["5", 0]}}
    g["26"] = {"class_type": "SaveImage", "inputs": {"images": ["25", 0], "filename_prefix": "studio_crowd"}}
    return g


def qwen_edit(base: Path, refs: list[Path], prompt: str, out: Path, seed: int, runner: Any = None) -> None:
    """Edit `base` by `prompt` with `refs`; the result is written to `out` at the base picture's size."""
    from PIL import Image
    if runner is None:
        from local_runners.comfyui_runner import ComfyUIRunner
        runner = ComfyUIRunner()
    names = [runner.upload_image(Path(p)) for p in [base, *refs]]
    with tempfile.TemporaryDirectory(prefix="studio-crowd-") as tmp:
        res = runner.run_workflow(qwen_graph(prompt, names, seed), output_dir=Path(tmp), app_id="qwen-edit-crowd",
                                  model_cache_key=f"qwen-edit:{QWEN_UNET}", min_vram_gb=16.0, declared_nodes=["26"])
        made = Path(str(res.get("output_path") or ""))
        if not made.is_file():
            raise RuntimeError("the Qwen edit gave no picture")
        size = Image.open(base).size
        Image.open(made).convert("RGB").resize(size, Image.LANCZOS).save(out)


def pictures_of(plan: dict[str, Any], cast: list[str]) -> dict[str, Path]:
    """The picture each character wears in this shot (the shot plan's), for the line-ups; one not in the plan gets
    its Step 12 front view there."""
    pics: dict[str, Path] = {}
    for role in plan.get("roles") or []:
        if role.get("role") == "character" and role.get("path"):
            for n in cast:
                if _bare(n).lower() == _bare(str(role.get("name") or "")).lower():
                    pics[n] = Path(str(role["path"]))
    return pics


def draw(pd: Path, slug: str, shot_id: str, out_png: Path, cast: list[str], *, ctx: dict[str, Any] | None,
         render: Callable[[str, Path, list[Path], int, bool], str], seed: int, plan: dict[str, Any],
         check: Callable[..., dict[str, Any]], tries: int = 2) -> dict[str, Any]:
    """The two passes (see the module doc). `render(text, out, images, seed, fresh)`: the keyframe model; `check(png,
    names, again)`: the cast check with re-renders. Returns {"passed", "model", "prompts", "lineup", "qa", "why"}; when
    not passed, `out_png` is left for the caller to draw again."""
    from studio_app import shot_compiler
    import size_scale
    order = by_height(pd, cast)
    first, added = order[:2], order[2:]
    found = shot_compiler._shot(pd, shot_id)
    if found is None:
        return {"passed": False, "why": "the shot is not in the shot list"}
    p1 = pass1_plan(pd, slug, shot_id, first, ctx)
    if p1 is None:
        return {"passed": False, "why": "pass 1 could not be planned"}
    pics = pictures_of(plan, cast)
    t_dir = pd / "assets" / "turnarounds"
    tmp_dir = out_png.parent / "_crowd"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    lu = size_scale.lineup(pd, [first[0], *added], t_dir, tmp_dir / f"{shot_id}.lineup.png", pictures=pics)
    if lu.get("status") != "ok" or len(lu.get("figures") or []) < 1 + len(added):
        return {"passed": False, "why": "no line-up of " + ", ".join(added) + ": " + "; ".join(
            f"{x['name']} {x['why']}" for x in lu.get("left_out") or [])}
    model = render(p1["prompt"], out_png, list(p1["refs"]), seed, False)
    qa1 = check(out_png, first, lambda: render(p1["prompt"], out_png, list(p1["refs"]), -1, True), 1)
    if not qa1.get("passed", True):
        return {"passed": False, "model": model, "qa": qa1, "why": "pass 1: " + "; ".join(qa1.get("problems") or [])}
    base = tmp_dir / f"{shot_id}.pass1.png"
    shutil.copy2(out_png, base)
    text = edit_prompt(pd, found[1], first[0], added, cast)
    lineup_png = Path(lu["path"])
    k = [0]

    def edit_again() -> None:
        k[0] += 1
        qwen_edit(base, [lineup_png], text, out_png, seed + 7919 * k[0])
    qwen_edit(base, [lineup_png], text, out_png, seed)
    qa2 = check(out_png, cast, edit_again, tries)
    return {"passed": bool(qa2.get("passed", True)), "model": f"{model} + {DEFAULT_EDIT}", "qa": qa2,
            "prompts": [p1["prompt"], text], "pass1": first, "added": added, "lineup": str(lineup_png),
            "why": "" if qa2.get("passed", True) else "pass 2: " + "; ".join(qa2.get("problems") or [])}
