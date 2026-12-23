"""Style-group video negative prompts so animated, 2D, stop-motion, pixel-art, and monochrome films
never receive hardcoded live-action anti-cartoon negatives ('cartoon, childish')."""
from __future__ import annotations

import re

_MONO_LOOKS = {"noir", "charcoal_sketch", "scratchboard", "line_diagram", "chalkboard_doodle", "blueprint_tech", "shadow_puppet"}
_PIXEL_LOOKS = {"pixel_art_16bit", "pixel_8bit_hud"}
_LIVE_LOOKS = {"live_action", "vintage_16mm"}
_STOP_MOTION_LOOKS = {
    "claymation", "toy_bricks", "felt", "plush_doll", "puppet_muppet",
    "papercraft", "paper_cutout", "fabric_collage", "glazed_ceramic", "tin_toy",
}
_2D_LOOKS = {
    "anime", "ghibli_2d", "cartoon_2d", "flat_vector", "comic_ink", "watercolour",
    "midcentury_2d", "travel_poster", "ukiyo_e", "painted_sign", "stained_glass",
    "vintage_1940s_2d", "pencil_flipbook", "rubber_hose", "risograph_zine", "golden_neon_sketch",
}

_STRIP_FOR_NON_LIVE_RE = re.compile(r"\b(?:cartoon(?:ish)?|childish|animated|3d\s+render)\b,?\s*", re.IGNORECASE)


def _style_group(look: str) -> str:
    lk = (look or "").strip().lower()
    if not lk:
        return "live"
    if lk in _MONO_LOOKS:
        return "mono_noir" if lk == "noir" else "mono_drawn"
    if lk in _PIXEL_LOOKS:
        return "pixel"
    if lk in _LIVE_LOOKS:
        return "live"
    if lk in _STOP_MOTION_LOOKS:
        return "stop_motion"
    if lk in _2D_LOOKS:
        return "2d"
    # Check character_types_registry category for custom/other styles
    try:
        import character_types_registry as ctr
        st = ctr.get_style(lk) or {}
        cat = str(st.get("category") or "").lower()
        if "stop-motion" in cat or "tactile" in cat:
            return "stop_motion"
        if "2d" in cat or "illustration" in cat:
            return "2d"
        if "game" in cat or "retro" in cat:
            return "pixel"
        if "live-action" in cat:
            return "live"
    except Exception:
        pass
    return "3d"


def video_negative_for_look(look: str, style_neg: str = "") -> str:
    """Return a clean video negative prompt tailored to `look`'s style family."""
    grp = _style_group(look)
    base_by_group = {
        "live": "cartoon, CGI, 3d render, anime, illustration, plastic skin, blurry, deformed, watermark, text",
        "mono_noir": "color, polychrome, chromatic tint, neon colors, cartoon, CGI, blurry, deformed, watermark",
        "mono_drawn": "color, polychrome, chromatic tint, 3D render, raw photograph, blurry, watermark",
        "3d": "raw photograph, live-action human skin pores, camcorder footage, blurry, deformed, watermark, text",
        "2d": "3D render, photorealistic, CGI depth shading, live action photograph, blurry, watermark",
        "stop_motion": "smooth CGI, photorealistic live-action human, flat 2D sketch, blurry, watermark",
        "pixel": "anti-aliasing, motion blur, smooth gradient, 3D render, photograph, blurry, watermark",
    }
    base = base_by_group[grp]
    extra = str(style_neg or "").strip()
    if grp != "live" and extra:
        extra = _STRIP_FOR_NON_LIVE_RE.sub("", extra)
    if grp == "3d":
        # Ensure 'cartoon' and 'childish' are never injected into 3D/animated negatives
        base = _STRIP_FOR_NON_LIVE_RE.sub("", base)
    parts: list[str] = []
    seen: set[str] = set()
    for tok in (base + (f", {extra}" if extra else "")).split(","):
        t = " ".join(tok.split()).strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            parts.append(t)
    return ", ".join(parts)
