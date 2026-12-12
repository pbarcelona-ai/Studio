"""SeedVR2 3B (Apache-2.0) through its own command line: {video, seed, out}. The clip keeps its length and sound."""
import os
import subprocess
import sys
import tempfile

import torch
from common import read_video, seed_of, serve, write_video


def make(_model, item, job):
    frames, fps, w, h, _n = read_video(item["video"])
    frames.close()
    tool = os.path.join(job["local_ai"], "SeedVR2")
    gb = torch.cuda.get_device_properties(0).total_memory / 2**30
    with tempfile.TemporaryDirectory(prefix="svr2-", ignore_cleanup_errors=True) as td:
        raw = os.path.join(td, "out.mp4")
        cmd = [sys.executable, "inference_cli.py", item["video"], "--output", raw, "--output_format", "mp4",
               "--dit_model", "seedvr2_ema_3b_fp16.safetensors", "--model_dir", os.path.join(tool, "models", "SEEDVR2"),
               "--resolution", str(min(w, h) * 2), "--batch_size", "21", "--seed", str(seed_of(item)), "--color_correction", "lab",
               "--vae_encode_tiled", "--vae_decode_tiled", "--dit_offload_device", "cpu", "--vae_offload_device", "cpu"]
        if gb < 20:                                        # less memory: part of the model waits in system RAM
            cmd += ["--blocks_to_swap", "16", "--swap_io_components"]
        subprocess.run(cmd, check=True, cwd=tool)
        big, _fps, bw, bh, _n = read_video(raw)
        write_video(item["out"], big, fps, bw, bh, item["video"])
    return {"size": f"{bw}x{bh}"}


serve(lambda job: None, make, "Upscaling (SeedVR2)")
