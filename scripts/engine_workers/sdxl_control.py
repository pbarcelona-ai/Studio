"""New pictures from a reference with SDXL: engine "pose" copies the pose (OpenPose), "instantid" keeps the face (InstantID).

{text, negative, picture, pose_picture (instantid: where the face goes; "" = as in the picture), width, height, strength 0-1, seed, out}"""
import os
import re
import sys

import cv2
import numpy as np
import torch
from common import seed_of, serve
from PIL import Image

SDXL = "stabilityai/stable-diffusion-xl-base-1.0"
BAD = "blurry, low quality, distorted, extra limbs, text, watermark, logo, signature, stock photo"
GREY = re.compile(r"\b(black[ -]and[ -]white|monochrome|gr[ea]yscale|noir|sketch|pencil|ink|charcoal)\b", re.I)


def unwanted(item):
    """What the picture must not have: the user's own words and the usual faults; grey only if the prompt does not ask for it."""
    grey = GREY.search(item["text"])
    return ", ".join(x for x in (item.get("negative"), BAD, "" if grey else "monochrome, black and white") if x)


def fit(img, w, h):
    """The picture on a black canvas of the new size, not stretched."""
    img = img.convert("RGB")
    k = min(w / img.width, h / img.height)
    small = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
    out = Image.new("RGB", (w, h))
    out.paste(small, ((w - small.width) // 2, (h - small.height) // 2))
    return out


def load(job):
    from diffusers import ControlNetModel
    half = dict(torch_dtype=torch.float16)
    if job["engine"] == "pose":
        from controlnet_aux import OpenposeDetector
        from diffusers import StableDiffusionXLControlNetPipeline
        net = ControlNetModel.from_pretrained("xinsir/controlnet-openpose-sdxl-1.0", **half)
        pipe = StableDiffusionXLControlNetPipeline.from_pretrained(SDXL, controlnet=net, variant="fp16", use_safetensors=True, **half)
        pipe.enable_model_cpu_offload()
        return pipe, OpenposeDetector.from_pretrained("lllyasviel/Annotators")
    from huggingface_hub import hf_hub_download
    from insightface.app import FaceAnalysis
    sys.path.insert(0, os.path.join(job["local_ai"], "InstantID"))
    from pipeline_stable_diffusion_xl_instantid import StableDiffusionXLInstantIDPipeline
    net = ControlNetModel.from_pretrained("InstantX/InstantID", subfolder="ControlNetModel", **half)
    pipe = StableDiffusionXLInstantIDPipeline.from_pretrained(SDXL, controlnet=net, variant="fp16", use_safetensors=True, **half).to("cuda")
    pipe.load_ip_adapter_instantid(hf_hub_download("InstantX/InstantID", "ip-adapter.bin"))
    faces = FaceAnalysis(name="antelopev2", root=os.path.join(job["local_ai"], "engines", "models", "insightface"), providers=["CPUExecutionProvider"])
    faces.prepare(ctx_id=0, det_size=(640, 640))
    return pipe, faces


def find_face(faces, img, what):
    """The largest face of a picture."""
    found = faces.get(cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR))
    if not found:
        raise RuntimeError(f"no face was found in {what}: use one where the face is large and looks at the camera")
    return max(found, key=lambda f: (f["bbox"][2] - f["bbox"][0]) * (f["bbox"][3] - f["bbox"][1]))


def make(model, item, job):
    pipe, tool = model
    w, h = (int(item[k]) // 8 * 8 for k in ("width", "height"))
    if job["engine"] == "instantid":                       # at SDXL's own sizes InstantID draws stock-photo watermarks; its authors use 1016 for 1024
        w, h = w - 8, h - 8
    strength = float(item.get("strength") or (1.0 if job["engine"] == "pose" else 0.8))
    kw = dict(prompt=item["text"], negative_prompt=unwanted(item), width=w, height=h, num_inference_steps=30,
              generator=torch.Generator("cpu").manual_seed(seed_of(item)))
    ref = fit(Image.open(item["picture"]), w, h)
    if job["engine"] == "pose":
        pose = tool(ref, include_hand=True, include_face=True, detect_resolution=768, image_resolution=min(w, h)).resize((w, h), Image.LANCZOS)
        if np.asarray(pose).max() < 20:
            raise RuntimeError("no person was found in the picture, so there is no pose to copy")
        out = pipe(image=pose, guidance_scale=6.0, controlnet_conditioning_scale=strength, **kw).images[0]
    else:
        from pipeline_stable_diffusion_xl_instantid import draw_kps
        face = find_face(tool, Image.open(item["picture"]).convert("RGB"), "the picture")
        place = fit(Image.open(item["pose_picture"]), w, h) if item.get("pose_picture") else ref
        kps = draw_kps(place, find_face(tool, place, "the picture that shows where the face goes")["kps"])
        out = pipe(image_embeds=face["embedding"], image=kps, guidance_scale=5.0, controlnet_conditioning_scale=strength,
                   ip_adapter_scale=strength, **kw).images[0]
    out.save(item["out"])
    return {"size": f"{w}x{h}"}


serve(load, make, "Drawing the picture")
