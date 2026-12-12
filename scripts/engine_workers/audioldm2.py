"""AudioLDM 2 (CC BY-NC-SA): {text, seconds (up to 30), seed, out}. 16 kHz."""
import soundfile as sf
import torch
from common import seed_of, serve
from diffusers import AudioLDM2Pipeline


def make(pipe, item, _job):
    seconds = max(2.0, min(30.0, float(item["seconds"])))
    audio = pipe(item["text"][:300], negative_prompt="Low quality, music, speech, voice.", num_inference_steps=100, audio_length_in_s=seconds,
                 generator=torch.Generator("cuda").manual_seed(seed_of(item))).audios[0]
    sf.write(item["out"], audio.astype("float32"), 16000)


serve(lambda job: AudioLDM2Pipeline.from_pretrained("cvssp/audioldm2", torch_dtype=torch.float16).to("cuda"), make, "Making the sounds (AudioLDM 2)")
