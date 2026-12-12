"""ACE-Step 1.5 (MIT): {text, seconds (10 to 240), seed, out}. Runs in the ACE-Step-1.5 program's own environment, with its small language
model, which plans the piece (tempo, key, structure) before the music model plays it. Instrumental only."""
import os
import shutil
import sys
import tempfile

from common import seed_of, serve


def load(job):
    root = os.path.join(job["local_ai"], "ACE-Step-1.5")
    sys.path.insert(0, root)
    os.chdir(root)
    from acestep.handler import AceStepHandler
    from acestep.llm_inference import LLMHandler
    music, planner = AceStepHandler(), LLMHandler()
    message, ok = music.initialize_service(project_root=root, config_path="acestep-v15-turbo", device="cuda")
    if not ok:
        raise RuntimeError(message)
    message, ok = planner.initialize(checkpoint_dir=os.path.join(root, "checkpoints"), lm_model_path="acestep-5Hz-lm-1.7B", backend="pt", device="cuda")
    if not ok:
        print("its planner did not load, the music model works without it:", message, flush=True)
    return music, planner, ok


def make(model, item, _job):
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    music, planner, planned = model
    seed = seed_of(item)
    params = GenerationParams(caption=item["text"], lyrics="[Instrumental]", instrumental=True, duration=max(10.0, min(240.0, float(item["seconds"]))),
                              seed=seed, thinking=planned)
    config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[seed], audio_format="wav")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        res = generate_music(music, planner, params, config, save_dir=td)
        path = next((a.get("path") for a in res.audios if a.get("path")), None) if res.success else None
        if not path:
            raise RuntimeError(res.error or res.status_message or "it made no music")
        shutil.copyfile(path, item["out"])


serve(load, make, "Composing (ACE-Step)")
