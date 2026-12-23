"""Qwen3-TTS 1.7B CustomVoice (Apache-2.0): {text, voice (one of its speakers), direct (how to say it), out}."""
import numpy as np
import soundfile as sf
import torch
import hf_offline
from common import seed_of, serve
from qwen_tts import Qwen3TTSModel


def make(model, item, _job):
    torch.manual_seed(seed_of(item))
    kw = {"instruct": item["direct"]} if item.get("direct") else {}
    wavs, sr = model.generate_custom_voice(text=item["text"], language="Auto", speaker=item["voice"], **kw)
    sf.write(item["out"], np.asarray(wavs[0], dtype=np.float32), sr)


_REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
serve(lambda job: Qwen3TTSModel.from_pretrained(_REPO, device_map="cuda:0", dtype=torch.bfloat16,
                                                attn_implementation="sdpa", **hf_offline.hf_load_kwargs(_REPO)),
      make, "Speaking (Qwen3-TTS)")
