"""Real-ESRGAN x2 (BSD-3): {video, out}. Every frame is enlarged; the clip keeps its length and sound."""
import os

import numpy as np
import torch
from common import progress, read_video, serve, write_video
from spandrel import ModelLoader

BATCH = 4


def load(job):
    return ModelLoader().load_from_file(os.path.join(job["local_ai"], "engines", "models", "RealESRGAN_x2plus.pth")).model.eval().cuda().half()


@torch.inference_mode()
def bigger(model, batch, w, h):
    x = torch.from_numpy(np.stack([np.frombuffer(f, np.uint8).reshape(h, w, 3) for f in batch])).cuda().permute(0, 3, 1, 2).half().div(255)
    y = model(x).clamp(0, 1).mul(255).round().byte().permute(0, 2, 3, 1).cpu().numpy()
    return [f.tobytes() for f in y]


def make(model, item, _job):
    frames, fps, w, h, total = read_video(item["video"])

    def out():
        batch, n = [], 0
        for f in frames:
            batch.append(f)
            if len(batch) == BATCH:
                yield from bigger(model, batch, w, h)
                n += len(batch)
                batch = []
                progress(min(n, total), total, "Upscaling frame")
        if batch:
            yield from bigger(model, batch, w, h)
    write_video(item["out"], out(), fps, w * 2, h * 2, item["video"])
    return {"size": f"{w * 2}x{h * 2}"}


serve(load, make, "Upscaling (Real-ESRGAN)")
