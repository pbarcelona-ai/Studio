"""Download an engine's model files (studio_app/engines.py ENGINES: models, files)."""
import os
import sys
import urllib.request

from common import serve


def make(_model, _item, job):
    from huggingface_hub import snapshot_download
    for repo, patterns, folder in job["models"]:
        print("downloading", repo, flush=True)
        kw = {"local_dir": os.path.join(job["local_ai"], folder)} if folder else {}
        snapshot_download(repo, allow_patterns=patterns, **kw)
    for url, rel in job["files"]:
        out = os.path.join(job["local_ai"], rel)
        if os.path.isfile(out):
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        urllib.request.urlretrieve(url, out + ".part")
        os.replace(out + ".part", out)
    if job.get("mmaudio"):                                 # its own list of files, with checksums, relative to its folder
        os.chdir(os.path.join(job["local_ai"], "MMAudio"))
        sys.path.insert(0, ".")
        from mmaudio.eval_utils import all_model_cfg
        model = all_model_cfg["large_44k_v2"]
        model.download_if_needed()
        from mmaudio.model.utils.features_utils import FeaturesUtils      # its CLIP and BigVGAN come from Hugging Face on first load
        FeaturesUtils(tod_vae_ckpt=model.vae_path, synchformer_ckpt=model.synchformer_ckpt, enable_conditions=True, mode=model.mode,
                      bigvgan_vocoder_ckpt=model.bigvgan_16k_path, need_vae_encoder=False)


serve(lambda job: None, make, "Downloading the models")
