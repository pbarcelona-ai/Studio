"""A/B: the same Juniper S001-02 clip (keyframe, prompt, seed) through Wan2GP Lightning at CFG 2.0 (Studio's
default whenever a negative prompt is given) and CFG 1.0 (the distilled model's trained value). Looks for the
translucent rectangles seen late in clips. Usage: python tests/hollywood/cfg_ab.py"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from local_runners.wan2gp_runner import Wan2GPRunner  # noqa: E402
from studio_app import routes_post as rp  # noqa: E402

OUT = ROOT / "tests" / "hollywood" / "results" / "cfg_ab"
OUT.mkdir(parents=True, exist_ok=True)
res = json.loads((ROOT / "tests/hollywood/results/C_juniper_short.json").read_text(encoding="utf-8"))
raw = next(str(c["result"]) for c in res["calls"] if "video S001-02" in c["label"])   # stored truncated
seed = int(re.search(r'"seed_used":\s*(\d+)', raw).group(1))
pdir = ROOT / "projects/hwc_juniper_short/steps/19_video/prompts"
prompt = next(pdir.glob("S001-02*.txt")).read_text(encoding="utf-8")   # the audited Step 19 prompt
clean, extracted = rp._extract_negations_from_motion_prompt(prompt)
wan_prompt = rp._sanitize_wan2gp_motion_prompt(clean)
neg = rp._build_motion_negative_prompt(prompt, "", extracted)
EXACT = "--exact" in sys.argv
if EXACT:   # replay the exact prompt + negative Studio sent (Wan2GP keeps them in the clip's metadata)
    meta = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json",
                                      str(ROOT / "projects/hwc_juniper_short/steps/19_video/videos/pre_lipsync/S001-02.mp4")],
                                     capture_output=True, text=True, encoding="utf-8").stdout)
    for v in meta["format"]["tags"].values():
        try:
            d = json.loads(v)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("prompt"):
            wan_prompt, neg = d["prompt"], d.get("negative_prompt") or ""
    OUT = OUT / "exact"
    OUT.mkdir(parents=True, exist_ok=True)
kf = ROOT / "projects/hwc_juniper_short/steps/18_keyframes/keyframes/S001-02.png"
runner = Wan2GPRunner()
report = {"seed": seed, "prompt": wan_prompt, "negative": neg, "runs": {}}
for cfg in (2.0, 1.0):
    t0 = time.time()
    out = runner.run({"model_id": runner.i2v_model_id(standard=False), "prompt": wan_prompt, "negative_prompt": neg,
                      "image_start": str(kf), "seed": seed, "duration_seconds": 4.0, "guidance_scale": cfg,
                      "output_dir": str(OUT / f"cfg{cfg:g}")})
    vids = sorted((OUT / f"cfg{cfg:g}").glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    clip = OUT / f"S001-02_cfg{cfg:g}.mp4"
    if vids:
        vids[-1].replace(clip)
    report["runs"][f"{cfg:g}"] = {"secs": round(time.time() - t0, 1), "clip": str(clip), "ok": clip.is_file(),
                                  "runner": {k: str(v)[:200] for k, v in (out or {}).items()}}
    print(cfg, report["runs"][f"{cfg:g}"]["secs"], clip.is_file(), flush=True)
# frames 0 / 30 / 50 / 64 of each, one row per CFG
rows = []
for cfg in ("2", "1"):
    clip = OUT / f"S001-02_cfg{cfg}.mp4"
    png = OUT / f"row_cfg{cfg}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-vf",
                    "select='eq(n\\,0)+eq(n\\,30)+eq(n\\,50)+eq(n\\,64)',scale=360:-2,tile=4x1",
                    "-frames:v", "1", "-fps_mode", "passthrough", str(png)], check=False)
    rows.append(png)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(rows[0]), "-i", str(rows[1]), "-filter_complex", "vstack",
                str(ROOT / "tests/hollywood/results/contact" / ("cfg_ab_exact.jpg" if EXACT else "cfg_ab.jpg"))], check=False)
(OUT / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
print("done")
