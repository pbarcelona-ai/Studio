"""Stage A of full_test.txt: the Single Prompts feature, all local.

A1 images: 7 detailed prompts x 5 styles (same prompt, different style), plus an image-engine comparison (ComfyUI vs sd-cli).
A2 videos: 2 of the prompts x 4 styles, 4 s clips, plus a video-engine comparison (Wan Diffusers vs Wan2GP).
Results: tests/hollywood/results/single_prompts.json (timings, model used, warnings, artifact paths).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_client import ApiError, Studio  # noqa: E402

RES = Path(__file__).resolve().parent / "results"
OUT = RES / "single_prompts.json"

PROMPTS = [
    "A weathered lighthouse keeper in a yellow oilskin coat climbs a spiral iron staircase holding a brass lantern, storm rain lashing the round windows, lightning outside, medium shot, low angle.",
    "A rusty garden robot with one dented green eye stands guard over a single tall sunflower on a city rooftop at sunset, crows circling overhead, wide shot.",
    "An elderly clockmaker with a white beard and round brass spectacles examines a tiny golden gear under a green-shaded lamp, hundreds of clocks on the wall behind him, close-up.",
    "A young girl in a red knitted scarf follows a glowing white fox through a snowy pine forest at blue twilight, footprints in deep snow, wide tracking shot.",
    "Two rival thieves in black, one tall woman with a silver braid and one short man with a crooked grin, crouch back to back in front of a giant round museum vault door at midnight, red alarm lights, medium two-shot.",
    "A lavender-skinned alien child in an oversized orange space suit takes a huge bite of a cheeseburger in a chrome 1950s diner booth, neon pink and teal light, medium close-up.",
    "A shaved-head desert well-keeper with a blue cotton head wrap and a scar over her left eyebrow lowers a rope into a great stone well at dawn, villagers watching, wide shot.",
]
IMAGE_STYLES = ["live_action", "pixar_3d", "anime", "claymation", "watercolour"]
VIDEO_PROMPTS = [0, 5]
VIDEO_STYLES = ["live_action", "pixar_3d", "anime", "claymation"]


def load() -> dict:
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {"images": [], "videos": [], "engines": []}


def save(d: dict) -> None:
    RES.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


def done(rows: list[dict], key: str) -> bool:
    return any(r.get("key") == key and r.get("ok") for r in rows)


def render(s: Studio, body: dict) -> dict:
    t0 = time.time()
    try:
        res = s.render_job("/api/v2_single_prompt_render", body) or {}
        return {"ok": True, "secs": round(time.time() - t0, 1), "model": res.get("model"), "image_model": res.get("image_model"),
                "url": res.get("url") or res.get("image_url"), "start_frame_url": res.get("start_frame_url"),
                "warnings": res.get("warnings") or [], "prompt_sent": res.get("prompt") or res.get("effective_prompt"),
                "provenance": res.get("provenance_path"), "audit": (res.get("prompt_audit") or {}).get("summary")}
    except (ApiError, TimeoutError) as e:
        return {"ok": False, "secs": round(time.time() - t0, 1), "error": str(e)[:800]}


def main() -> None:
    s, d = Studio(), load()
    for pi, prompt in enumerate(PROMPTS):                                   # A1: same prompt, several styles
        for st in IMAGE_STYLES:
            key = f"img:{pi}:{st}"
            if done(d["images"], key):
                continue
            r = render(s, {"set": "hollywood_a_images", "mode": "image", "prompt": prompt, "style_id": st, "aspect_ratio": "16:9",
                           "engine": "local", "seed": 1234 + pi})
            d["images"] = [x for x in d["images"] if x.get("key") != key] + [{"key": key, "prompt_idx": pi, "style": st, **r}]
            save(d)
            print(key, r.get("ok"), r.get("secs"), r.get("model") or r.get("error", "")[:200], flush=True)
    for eng in ("comfyui", "sd_cli"):                                        # image engines, same prompt + seed
        for pi in (2, 5):
            key = f"imgeng:{eng}:{pi}"
            if done(d["engines"], key):
                continue
            r = render(s, {"set": "hollywood_a_engines", "mode": "image", "prompt": PROMPTS[pi], "style_id": "live_action",
                           "aspect_ratio": "16:9", "engine": eng, "seed": 777})
            d["engines"] = [x for x in d["engines"] if x.get("key") != key] + [{"key": key, "kind": "image", "engine": eng, "prompt_idx": pi, **r}]
            save(d)
            print(key, r.get("ok"), r.get("secs"), r.get("model") or r.get("error", "")[:200], flush=True)
    for pi in VIDEO_PROMPTS:                                                 # A2: short videos, same prompt, several styles
        for st in VIDEO_STYLES:
            key = f"vid:{pi}:{st}"
            if done(d["videos"], key):
                continue
            r = render(s, {"set": "hollywood_a_videos", "mode": "video", "prompt": PROMPTS[pi], "style_id": st, "aspect_ratio": "16:9",
                           "engine": "local", "duration": 4, "seed": 4321 + pi})
            d["videos"] = [x for x in d["videos"] if x.get("key") != key] + [{"key": key, "prompt_idx": pi, "style": st, **r}]
            save(d)
            print(key, r.get("ok"), r.get("secs"), r.get("model") or r.get("error", "")[:200], flush=True)
    for eng in ("wan_diffusers", "wan2gp"):                                  # video engines, same prompt
        key = f"videng:{eng}"
        if done(d["engines"], key):
            continue
        r = render(s, {"set": "hollywood_a_engines", "mode": "video", "prompt": PROMPTS[3], "style_id": "live_action", "aspect_ratio": "16:9",
                       "engine": eng, "duration": 4, "seed": 99})
        d["engines"] = [x for x in d["engines"] if x.get("key") != key] + [{"key": key, "kind": "video", "engine": eng, **r}]
        save(d)
        print(key, r.get("ok"), r.get("secs"), r.get("model") or r.get("error", "")[:200], flush=True)


if __name__ == "__main__":
    main()
