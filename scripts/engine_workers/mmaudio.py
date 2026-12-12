"""MMAudio large 44k v2 (weights CC BY-NC): {text, video (a clip to watch, or ""), seconds, seed, out}."""
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path = [p for p in sys.path if os.path.abspath(p or ".") != HERE]      # this file is named like the package it imports
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from mmaudio.eval_utils import all_model_cfg, generate, load_video  # noqa: E402
from mmaudio.model.flow_matching import FlowMatching  # noqa: E402
from mmaudio.model.networks import get_my_mmaudio  # noqa: E402
from mmaudio.model.utils.features_utils import FeaturesUtils  # noqa: E402

sys.path.append(HERE)
from common import seed_of, serve  # noqa: E402


def load(job):
    os.chdir(os.path.join(job["local_ai"], "MMAudio"))     # its model paths are relative
    cfg = all_model_cfg["large_44k_v2"]
    net = get_my_mmaudio(cfg.model_name).to("cuda", torch.bfloat16).eval()
    net.load_weights(torch.load(cfg.model_path, map_location="cuda", weights_only=True))
    feats = FeaturesUtils(tod_vae_ckpt=cfg.vae_path, synchformer_ckpt=cfg.synchformer_ckpt, enable_conditions=True, mode=cfg.mode,
                          bigvgan_vocoder_ckpt=cfg.bigvgan_16k_path, need_vae_encoder=False).to("cuda", torch.bfloat16).eval()
    return cfg.seq_cfg, net, feats


@torch.inference_mode()
def make(model, item, _job):
    seq, net, feats = model
    seconds, clip, sync = max(1.0, min(30.0, float(item["seconds"]))), None, None
    if item.get("video"):
        seen = load_video(Path(item["video"]), seconds)
        clip, sync, seconds = seen.clip_frames.unsqueeze(0), seen.sync_frames.unsqueeze(0), seen.duration_sec
    seq.duration = seconds
    net.update_seq_lengths(seq.latent_seq_len, seq.clip_seq_len, seq.sync_seq_len)
    rng = torch.Generator("cuda").manual_seed(seed_of(item))
    audio = generate(clip, sync, [item["text"]], negative_text=["music, speech, voice"], feature_utils=feats, net=net,
                     fm=FlowMatching(min_sigma=0, inference_mode="euler", num_steps=25), rng=rng, cfg_strength=4.5)
    sf.write(item["out"], audio.float().cpu()[0].T.numpy(), seq.sampling_rate)


serve(load, make, "Making the sounds (MMAudio)")
