"""How to write a good prompt for each generation model, used by the AI Prompt Writer.

Every model family likes a different style: some want one flowing paragraph, some want comma-separated tags, some read only about 200 words.
`guide_for(kind, model)` returns the rules for the model the prompts are written for; `writer_system(kind, model)` is the system prompt the
writing AI gets. A model name that is not listed gets the general rules for its kind. To teach the writer about a new model, add it to FAMILY.
"""
import crew


VIDEO_BASE = (
    "A strong video prompt is ONE clip: a clear subject, what that subject DOES over the clip (named motion, in the order it happens), the camera "
    "movement, the setting, the light and the look. Prefer concrete visual words to feelings. Describe motion that fits the clip length (one or two "
    "actions, never a whole story). Say what is in focus and what is soft. No on-screen text, no logos, no cuts or scene changes, nothing that "
    "depends on another prompt.")

IMAGE_BASE = (
    "A strong image prompt names the subject and its pose or expression, the setting and background, the composition and framing, the light, "
    "the colours, the medium or camera and lens, and the level of detail. Prefer concrete visual words to feelings. No on-screen text unless the "
    "idea needs it, no logos.")

# family -> (kind, words, style rules)
GUIDES = {
    "ltx": ("video", "60-120 words",
            "LTX-Video likes ONE flowing paragraph in the present tense that reads like a shot description. Start with the main action, then movement "
            "details, the look of the subject, the background, the camera angle and movement, and the lighting, in that order."),
    "wan": ("video", "80-120 words",
            "Wan follows this order: subject, scene, motion, camera, light and aesthetic. Use plain descriptive sentences. Name the camera move "
            "explicitly (slow dolly in, handheld, orbit, low angle, aerial). Mention the style words once (cinematic, documentary, 35mm film)."),
    "hunyuan": ("video", "60-110 words",
                "HunyuanVideo reads natural sentences: subject, scene, motion, camera work and atmosphere. It has no negative prompt, so state what "
                "you want and avoid describing what you do not want. Realistic detail and physical motion work best."),
    "cogvideox": ("video", "50-90 words",
                  "CogVideoX reads only about 226 tokens, so keep it compact: subject, action, setting, camera and style in one or two sentences. "
                  "Put the most important content first."),
    "sdxl": ("image", "20-50 words",
             "SDXL-family models like a short natural description followed by a few comma-separated style and quality phrases (photorealistic, sharp "
             "focus, 85mm, soft light). Keep it under about 60 words; put the subject first."),
    "danbooru": ("image", "25-60 tags",
                 "Illustrious and NoobAI are trained on tag captions: write comma-separated lowercase tags. Start with the subject count and kind "
                 "(1girl, 1boy, solo), then character traits, clothing, pose, setting, light, then style and quality tags (masterpiece, best quality, "
                 "very aesthetic, absurdres). No full sentences."),
    "natural": ("image", "40-90 words",
                "This model understands full natural-language sentences. Write one or two clear sentences that describe the whole picture the way a "
                "photographer or art director would, with the subject first. Quality tags are not needed."),
}

FAMILY = {
    # video
    "ltx_video": "ltx", "wan": "wan", "wan22_ti2v_5b": "wan", "wan22_t2v_a14b": "wan", "wan22_t2v_a14b_lora": "wan", "wan22_t2v_a14b_lightning": "wan",
    "tpu_wan": "wan", "hunyuan_video": "hunyuan", "hunyuan_video_lora": "hunyuan", "hunyuan_video_15": "hunyuan",
    "cogvideox": "cogvideox", "cogvideox_5b": "cogvideox",
    # image
    "sdxl": "sdxl", "sdxl_turbo": "sdxl", "realvisxl_v5": "sdxl", "illustrious_xl": "danbooru", "noobai_xl": "danbooru",
}
IMAGE_NATURAL = ("flux", "z_image", "qwen_image", "moss_", "sd35", "chroma", "ernie")      # name prefixes of the natural-language image models


def family_for(kind, model):
    model = (model or "").removeprefix("image_")
    if model in FAMILY:
        return FAMILY[model]
    if kind == "image" and model.startswith(IMAGE_NATURAL):
        return "natural"
    return ""


def guide_for(kind, model=None):
    """(rules text, length hint) for the model the prompts are for; the general rules for the kind when the model is unknown."""
    fam = family_for(kind, model)
    base = VIDEO_BASE if kind == "video" else IMAGE_BASE
    if fam and fam in GUIDES and GUIDES[fam][0] == kind:
        _, words, rules = GUIDES[fam]
        return f"{base} Target model: {model}. Length: {words}. {rules}", words
    return base + (" Length: 50-90 words." if kind == "video" else " Length: 30-70 words."), ("50-90 words" if kind == "video" else "30-70 words")


def writer_system(kind, model=None, book_dir=None):
    """The system prompt for the writing AI (any engine): the Storyboard Artist and the Cinematographer, with the target model's rules."""
    rules, _ = guide_for(kind, model)
    return crew.system(["storyboard_artist", "cinematographer"], book_dir, f"{kind}-prompt",
                       f"Write prompts for {kind} generation models: vivid, specific and production-ready. {rules}")


def review_system(book_dir=None):
    """The system prompt for checking a picture or a frame against its prompt: the Script Supervisor."""
    return crew.system("script_supervisor", book_dir, "review",
                       "Review AI-generated pictures and video frames. Compare a result with the prompt that made it and judge only what you can see.")


STORY_GENRE_CONVENTIONS = {
    "drama": "grounded emotional stakes, empathy for both opposing forces, interpersonal/survival conflict, character flaw tested under pressure, bittersweet or lingering-tension resolution",
    "comedy": "clear comic premise, escalating misunderstandings or character flaws, comedic reversals, warm payoff",
    "thriller / suspense": "ticking clock, escalating danger, reversal/betrayal, tight cause-and-effect suspense",
    "thriller": "ticking clock, escalating danger, reversal/betrayal, tight cause-and-effect suspense",
    "sci-fi": "clear speculative premise/rule, world-building grounded in everyday consequences, escalating technological or moral dilemma",
    "fantasy": "distinct world rules and magic/mythic cost, quest or rising threat, wonder paired with personal stakes",
    "romance": "compelling chemistry, internal/external obstacle keeping leads apart, emotional vulnerability, earned turning point",
    "mystery": "central enigma/crime, planted clues and red herrings, investigative momentum, earned reveal",
    "horror": "creeping dread, escalating isolation or threat, sensory atmosphere, survival/psychological stakes",
    "adventure": "clear physical objective, escalating obstacles across distinct locales, teamwork/resourcefulness, triumphant climax",
    "historical": "period-accurate setting and social constraints, lived-in sensory detail, personal stakes colliding with historical pressure",
    "action": "high-stakes physical goal, escalating set-pieces with clear geography, formidable antagonist, decisive showdown",
    "animation / family": "universal emotional heart, vivid visual imagination, clear protagonist want vs. need, uplifting resolution",
}

STORY_TONE_CONVENTIONS = {
    "cinematic & grounded": "naturalistic sensory detail, visual storytelling, earned emotional restraint",
    "dark & serious": "minimal impactful dialogue, heavy atmosphere, actions and instincts carrying desperation, reflective ending",
    "light & humorous": "contrasting personalities, witty dialogue/banter, playful tension-relief beats, physical/situational obstacles",
    "inspirational": "courage, resilience, hope under pressure, chase/conflict as transformative trial",
    "mysterious": "atmospheric ambiguity, subtle hints about a larger world, intriguing open-ended resonance",
    "romantic": "beauty and grace contrasted with tension, yearning/emotional connection, bittersweet poetic undertone",
    "gritty & realistic": "raw unfiltered physical reality, straightforward evocative language, no forced anthropomorphism, short punchy action sentences",
    "whimsical": "charm and playful interludes, overzealous antagonist vs. clever playful protagonist, delightful momentum",
    "tense & suspenseful": "visceral physical sensations (fear, adrenaline, instinct), tight relentless pacing, stealth vs. cunning",
}

STORY_FORMAT_CONVENTIONS = {
    "short film": "visual-first 3-act arc (setup, escalation, climax/resolution) paced for compact screen time",
    "short story": "tight beginning-middle-end arc with vivid sensory prose and focused single-conflict momentum",
    "feature film": "multi-act dramatic spine with major turning points, midpoint shift, low point, and full-scale climax",
    "episodic series": "strong cold-open hook, A/B plot momentum, rising stakes, and act/episode cliffhanger",
    "trailer / teaser": "high-impact visual hooks, escalating rhythm, and curiosity gap without spoiling the ending",
    "children's story": "clear emotional heart, age-appropriate wonder, playful rhythm, and vivid visual clarity",
    "film / tv script": "strictly show-don't-tell visual action, playable subtext dialogue, and crisp scene-by-scene momentum",
    "personal narrative": "authentic first-person perspective, reflective honesty, and an earned emotional turning point",
    "brand story": "human-centered problem, transformation journey, and authentic emotional resonance without corporate clichés",
    "novel chapter": "immersive world/character texture, scene-sequel rhythm, and a compelling chapter-ending hook",
}


def _lookup_convention(table: dict[str, str], value: str) -> str:
    v = (value or "").strip().lower()
    if not v:
        return ""
    if v in table:
        return table[v]
    for k, rule in table.items():
        if k in v or v in k:
            return rule
    return ""


def match_story_conventions(fmt: str = "", genre: str = "", tone: str = "") -> tuple[str, str, str, str]:
    """Return (format_guide, genre_guide, tone_guide, combined_line) for any format/genre/tone."""
    f_rule = _lookup_convention(STORY_FORMAT_CONVENTIONS, fmt)
    g_rule = _lookup_convention(STORY_GENRE_CONVENTIONS, genre)
    t_rule = _lookup_convention(STORY_TONE_CONVENTIONS, tone)
    parts: list[str] = []
    if f_rule:
        parts.append(f"Format ({fmt.strip() or 'story'}): {f_rule}")
    if g_rule:
        parts.append(f"Genre ({genre.strip() or 'general'}): {g_rule}")
    if t_rule:
        parts.append(f"Tone ({tone.strip() or 'grounded'}): {t_rule}")
    return f_rule, g_rule, t_rule, (" ".join(parts) if parts else "")
