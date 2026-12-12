"""MusicGen small (Meta, CC BY-NC): {text, seconds (up to 30), seed, out}."""
import soundfile as sf
import torch
from common import seed_of, serve
from transformers import AutoProcessor, MusicgenForConditionalGeneration

REPO = "facebook/musicgen-small"


def make(model, item, _job):
    proc, net = model
    torch.manual_seed(seed_of(item))
    inputs = proc(text=[item["text"]], padding=True, return_tensors="pt").to("cuda")
    seconds = max(2.0, min(30.0, float(item["seconds"])))
    audio = net.generate(**inputs, do_sample=True, guidance_scale=3.0, max_new_tokens=min(1500, int(seconds * 50) + 5))
    sf.write(item["out"], audio[0, 0].float().cpu().numpy(), net.config.audio_encoder.sampling_rate)


serve(lambda job: (AutoProcessor.from_pretrained(REPO), MusicgenForConditionalGeneration.from_pretrained(REPO).to("cuda")), make, "Composing (MusicGen)")
