"""The negative prompt of a picture or a clip, from the film's look (#15).

Every LTX clip of Tommy and Judah (a Pixar-style children's film) was made with the ComfyUI app's built-in negative,
"pc game, console game, video game, cartoon, childish, ugly", and the cast's character tokens carried "cartoon, toy,
doll-like" as negatives: both push an animated film away from its own look. The negative is now built from the look:
an animated, drawn or toy look never has "cartoon", "childish", "toy" or "animated" in it, and a live-action look
turns away from drawing and CGI. Every look turns away from captions, watermarks and broken anatomy.
"""
from __future__ import annotations

ALWAYS = ("morphing, flicker, deformed hands, extra limbs, extra fingers, duplicate character, warped face, "
          "watermark, captions, subtitles, logo, credits, text overlay, title bar, low quality, blurry")
LIVE_LOOKS = ("realistic", "live_action", "vintage_16mm", "noir")
LIVE_NEG = "cartoon, animated, illustration, anime, cgi, 3d render, plastic skin, doll-like, painting, drawing"
DRAWN_NEG = "photorealistic, live action photograph, real human skin pores, uncanny realism, video game screenshot"
TOY_LOOKS = ("claymation", "felt", "toy_bricks", "tin_toy", "plush_doll", "puppet_muppet", "papercraft", "paper_cutout",
             "fabric_collage", "glazed_ceramic", "shadow_puppet")
TOY_NEG = "photorealistic human skin, live action photograph, cgi gloss"
GAME_LOOKS = ("pixel_art_16bit", "pixel_8bit_hud", "retro_low_poly", "isometric_3d")


def negative_for(look: str, extra: str = "") -> str:
    low = str(look or "").lower()
    if any(k in low for k in LIVE_LOOKS):
        parts = [LIVE_NEG]
    elif any(k in low for k in TOY_LOOKS):
        parts = [TOY_NEG]
    elif any(k in low for k in GAME_LOOKS):
        parts = ["photorealistic, live action photograph"]          # a game look keeps its game pixels
    else:
        parts = [DRAWN_NEG]
    parts.append(ALWAYS)
    if extra.strip():
        parts.insert(0, extra.strip())
    seen, out = set(), []
    for w in ", ".join(parts).split(","):
        w = w.strip()
        if w and w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    return ", ".join(out)
