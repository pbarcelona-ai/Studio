"""Chatterbox-Turbo (Resemble AI, MIT): {text, ref (a voice recording to copy, or ""), out}. Tags such as [chuckle] are acted."""
import soundfile as sf
import torch
from chatterbox.tts_turbo import ChatterboxTurboTTS
from common import seed_of, serve


def make(model, item, _job):
    torch.manual_seed(seed_of(item))
    kw = {"audio_prompt_path": item["ref"]} if item.get("ref") else {}
    wav = model.generate(item["text"], **kw)
    sf.write(item["out"], wav.squeeze().cpu().float().numpy(), model.sr)


serve(lambda job: ChatterboxTurboTTS.from_pretrained(device="cuda"), make, "Speaking (Chatterbox-Turbo)")
