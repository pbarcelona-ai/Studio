"""FlashVSR v1.1 (Apache-2.0) with the runtime inside the local Wan2GP (its own license; no compiler needed): {video, seed, out}. Runs in Wan2GP's folder."""
import os
import sys

import numpy as np

JOB_ARGS, sys.argv = sys.argv, sys.argv[:1]                # Wan2GP's modules read the command line
sys.path.insert(0, os.getcwd())
import torch  # noqa: E402
from postprocessing.flashvsr.attention_backend import set_sparse_backend  # noqa: E402
from postprocessing.flashvsr.runtime import FlashVSRPaths, load_models, upscale_video  # noqa: E402

sys.argv = JOB_ARGS
from common import read_video, seed_of, serve, write_video  # noqa: E402


def load(job):
    folder = os.path.join(job["local_ai"], "Wan2GP", "ckpts", "FlashVSR")

    def part(name):
        return os.path.join(folder, f"FlashVSR_v1.1_{name}_bf16.safetensors")

    def init_pipe(_pipe, kwargs, profile, **_):
        kwargs.setdefault("budgets", {"transformer": 100, "*": 3000})
        kwargs.update(minimumBudget=3000, preloadExperts=True, autoPreload=False)      # MB of each model kept on the GPU (postprocessing/memory.py)
        return int(profile)
    set_sparse_backend("auto")
    load_models(FlashVSRPaths(transformer=part("transformer"), lq_proj=part("lq_proj"), posi_prompt=part("posi_prompt"), tcdecoder=part("tcdecoder")),
                variant="tiny-long", init_pipe=init_pipe, profile=4)


def make(_model, item, _job):
    frames, fps, w, h, _n = read_video(item["video"])
    x = torch.from_numpy(np.stack([np.frombuffer(f, np.uint8).reshape(h, w, 3) for f in frames])).permute(3, 0, 1, 2)       # C F H W
    n = x.shape[1]
    y, _cache = upscale_video(x.float().div(127.5).sub(1), 2.0, seed=seed_of(item), vae_tile_size=512)
    if y is None:
        raise RuntimeError("FlashVSR made no frames")
    y = y[:, :n]
    if y.dtype != torch.uint8:
        y = y.float().clamp(-1, 1).add(1).mul(127.5).round().byte()
    y = y.permute(1, 2, 3, 0).cpu().numpy()
    write_video(item["out"], (f.tobytes() for f in y), fps, y.shape[2], y.shape[1], item["video"])
    return {"size": f"{y.shape[2]}x{y.shape[1]}"}


serve(load, make, "Upscaling (FlashVSR)")
