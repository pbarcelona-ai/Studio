"""Prompt library for the Studio's Library tab: ready-made prompts to copy into Create Anything.

Each entry: id, title, category, kind ("video" or "image"), prompt. The Studio shows a sample picture or clip next to a template when one of your
own regression or Create Anything results was made from exactly the same prompt text. To add a template, add a line here.

Categories "Text to Image", "Text to Video" and "Image to Video" are each shown in their own frame on the Library tab, under
their "group" headings; "Use this" puts the prompt into the Create Anything frame of the same name (Image to Video: its motion
prompt; the picture is still chosen there) with the template's "aspect" (Text to
Image: the --ar of the prompt it came from; Text to Video: the shape the prompt asks for) and, for a video, "duration" (seconds,
the length the prompt asks for). "source" names where the prompt was published. Midjourney flags (--ar, --v) are not in the
prompt text: the Studio's models would read them as words.
"""
import re

TEMPLATES = [
    # ---- Cinematic
    {"id": "city_chase", "category": "Cinematic", "kind": "video", "title": "Street chase",
     "prompt": "a young woman running towards the camera, zombies are chasing her down a city street. not blurry, no cartoon."},
    {"id": "rain_noir", "category": "Cinematic", "kind": "video", "title": "Rainy noir street",
     "prompt": "a detective in a long coat walks slowly down a rain-soaked neon street at night, reflections on wet asphalt, slow dolly shot, cinematic film noir, shallow depth of field"},
    {"id": "hero_walk", "category": "Cinematic", "kind": "video", "title": "Hero walk-away",
     "prompt": "a lone warrior walks away from the camera across a burning battlefield at sunset, embers drifting, wide anamorphic lens, epic cinematic lighting"},
    {"id": "car_chase", "category": "Cinematic", "kind": "video", "title": "Desert car chase",
     "prompt": "a vintage muscle car speeds along a desert highway at golden hour, dust trailing behind, low tracking shot, motion blur, film grain"},
    # ---- Epic and biblical
    {"id": "eden", "category": "Epic and biblical", "kind": "video", "title": "Garden of Eden",
     "prompt": "Adam and eve in the garden of eden. tree of knowledge in background. they are walking slowly enjoying the serene beauty of the garden, which is lush and vibrant with floral. there is a faint image of a dark angel following them as they walk. hyper-realistic, cinematic live action video, filmic lighting, depth of field, natural movements, Hollywood quality production"},
    {"id": "red_sea", "category": "Epic and biblical", "kind": "video", "title": "Parting of the sea",
     "prompt": "a bearded prophet raises his staff as a vast sea parts into two towering walls of water, a huge crowd of people crossing the dry seabed, dramatic storm clouds, epic cinematic live action, filmic lighting"},
    {"id": "desert_prophet", "category": "Epic and biblical", "kind": "image", "title": "Prophet in the desert",
     "prompt": "an old prophet in rough robes standing on a rocky ridge at dawn, wind in his cloak, golden light across a vast desert, photorealistic epic period film still, natural faces"},
    {"id": "temple", "category": "Epic and biblical", "kind": "image", "title": "Ancient temple interior",
     "prompt": "interior of a vast ancient temple, shafts of golden light through high windows, carved stone columns, priests in white linen, photorealistic cinematic period film still"},
    # ---- Fantasy and sci-fi
    {"id": "dragon", "category": "Fantasy and sci-fi", "kind": "video", "title": "Dragon over a castle",
     "prompt": "a huge dragon circles above a mountain castle at dusk, breathing a plume of fire, villagers looking up from the walls, sweeping aerial camera, cinematic fantasy"},
    {"id": "space_station", "category": "Fantasy and sci-fi", "kind": "video", "title": "Space station window",
     "prompt": "an astronaut floats slowly past a large window of a space station, a blue planet turning below, soft light, quiet and awe-inspiring, cinematic sci-fi"},
    {"id": "cyber_alley", "category": "Fantasy and sci-fi", "kind": "image", "title": "Cyberpunk alley",
     "prompt": "a narrow cyberpunk alley at night, glowing signs in several languages, steam rising, a lone figure with an umbrella, rain, volumetric light, photorealistic, highly detailed"},
    {"id": "elf_forest", "category": "Fantasy and sci-fi", "kind": "image", "title": "Elf in a glowing forest",
     "prompt": "an elf archer in a glowing enchanted forest, bioluminescent plants, mist between giant trees, intricate leather armor, cinematic fantasy illustration, sharp focus"},
    # ---- Nature
    {"id": "waterfall", "category": "Nature", "kind": "video", "title": "Misty waterfall",
     "prompt": "a tall waterfall in a lush green valley at sunrise, mist rising, birds flying across the frame, slow aerial push-in, ultra detailed, natural colors"},
    {"id": "ocean_storm", "category": "Nature", "kind": "video", "title": "Storm at sea",
     "prompt": "huge waves crash against a lighthouse during a storm at night, lightning flashes, spray flying, dramatic cinematic camera, realistic"},
    {"id": "wild_horses", "category": "Nature", "kind": "video", "title": "Wild horses running",
     "prompt": "a herd of wild horses gallops across a grassy plain at golden hour, dust and manes flying, low tracking shot, slow motion, cinematic wildlife film"},
    {"id": "macro_flower", "category": "Nature", "kind": "image", "title": "Macro flower with dew",
     "prompt": "macro photograph of a blooming flower covered in morning dew, soft golden backlight, creamy bokeh, extremely detailed petals"},
    # ---- Portraits
    {"id": "portrait_studio", "category": "Portraits", "kind": "image", "title": "Studio portrait",
     "prompt": "studio portrait of a woman in her thirties, soft key light, subtle rim light, natural skin texture, 85mm lens, shallow depth of field, photorealistic"},
    {"id": "old_sailor", "category": "Portraits", "kind": "image", "title": "Weathered sailor",
     "prompt": "close-up portrait of an old sailor with a white beard and deep wrinkles, stormy sea behind him, dramatic side lighting, photorealistic, highly detailed"},
    {"id": "child_laugh", "category": "Portraits", "kind": "video", "title": "Child laughing in a field",
     "prompt": "a small child laughs and spins in a field of tall grass at sunset, warm backlight, handheld camera, natural movement, cinematic"},
    {"id": "cinematic_headshot", "category": "Portraits", "kind": "image", "title": "Cinematic actor headshot",
     "prompt": "cinematic character headshot portrait, 85mm f/1.8 lens, soft directional key light with subtle cool rim light, natural skin pores and catchlights in eyes, muted dark studio backdrop, shallow depth of field, photorealistic"},
    {"id": "avatar_grid", "category": "Portraits", "kind": "image", "title": "Character expression grid",
     "prompt": "2x2 portrait grid of the same character showing four distinct expressions (calm, surprised, determined, wry smile), consistent face, hair, and wardrobe, clean neutral studio lighting, sharp focus, character reference sheet"},
    # ---- Concept art
    {"id": "concept_env", "category": "Concept art", "kind": "image", "title": "Environment concept matte",
     "prompt": "wide establishing concept art of an ancient cliffside observatory overlooking a misty valley at twilight, dramatic architectural scale, atmospheric perspective, warm interior lantern glow against cool dusk sky, painterly realism, matte painting"},
    {"id": "concept_char", "category": "Concept art", "kind": "image", "title": "Character concept turnaround",
     "prompt": "full-body character concept art turnaround (front, side, back) on a clean neutral gray background, worn traveler coat, practical leather satchel and boots, clear silhouette and material callouts, even studio lighting, production design sheet"},
    {"id": "concept_prop", "category": "Concept art", "kind": "image", "title": "Hero prop concept sheet",
     "prompt": "production design prop concept sheet of an ornate brass astrolabe with engraved celestial rings and aged patina, three-quarter hero angle plus detail callout, clean neutral background, crisp rim light, photorealistic concept render"},
    # ---- Posters and key art
    {"id": "movie_poster", "category": "Posters and key art", "kind": "image", "title": "Theatrical movie poster",
     "prompt": "cinematic theatrical movie poster key art (2:3 vertical), lone protagonist in silhouette standing before a towering storm-lit city skyline, bold high-contrast teal and amber color grading, atmospheric fog, space at top and bottom for title billing, dramatic composition"},
    {"id": "teaser_poster", "category": "Posters and key art", "kind": "image", "title": "Character teaser poster",
     "prompt": "minimalist film teaser poster key art (2:3 vertical), tight three-quarter profile of a determined heroine in dramatic chiaroscuro lighting, subtle sparks drifting across a dark background, clean negative space for title typography, high-end cinema key art"},
    # ---- Horror and mood
    {"id": "haunted_hall", "category": "Horror and mood", "kind": "video", "title": "Haunted hallway",
     "prompt": "a dim hallway in an abandoned house, a door slowly creaks open at the far end, a faint pale figure just visible in the dark, flickering light, slow push-in, cinematic horror"},
    {"id": "fog_graveyard", "category": "Horror and mood", "kind": "image", "title": "Foggy graveyard",
     "prompt": "an old graveyard at night in thick fog, a crooked tree and weathered tombstones, a faint lantern glow in the distance, moody cinematic still, photorealistic"},
    # ---- Anime and illustration
    {"id": "anime_city", "category": "Anime and illustration", "kind": "image", "title": "Anime rooftop",
     "prompt": "an anime girl standing on a rooftop at dusk, city lights beginning to glow, wind in her hair, detailed background, soft cinematic lighting, high quality illustration"},
    {"id": "storybook", "category": "Anime and illustration", "kind": "image", "title": "Storybook scene",
     "prompt": "a children's storybook illustration of a little fox crossing a wooden bridge over a stream, warm watercolor style, soft colors, gentle light"},
    {"id": "comic_panel", "category": "Anime and illustration", "kind": "image", "title": "Graphic novel ink panel",
     "prompt": "graphic novel comic illustration, crisp black ink linework with subtle halftone shading and muted moody color wash, dynamic low-angle composition of a detective under a streetlamp, dramatic shadows"},
    {"id": "vector_mascot", "category": "Anime and illustration", "kind": "image", "title": "Clean vector character art",
     "prompt": "clean flat-vector character illustration on a solid white background, bold silhouettes, cohesive limited color palette, expressive pose, crisp edges, modern editorial illustration style"},
    # ---- Products and places
    {"id": "product_watch", "category": "Products and places", "kind": "image", "title": "Product shot",
     "prompt": "luxury wristwatch on dark stone, dramatic rim lighting, tiny water droplets, ultra sharp macro product photography, high-end advertising style"},
    {"id": "product_hero", "category": "Products and places", "kind": "image", "title": "Clean studio product hero",
     "prompt": "commercial studio product photography of a matte ceramic coffee brewer on a seamless warm cream pedestal, soft diffused key light, crisp edge highlight, gentle natural drop shadow, 50mm lens, clean e-commerce hero shot"},
    {"id": "mountain_cabin", "category": "Products and places", "kind": "video", "title": "Mountain cabin at dawn",
     "prompt": "a small wooden cabin by a lake in the mountains at dawn, smoke rising from the chimney, mist over the water, slow aerial drift, peaceful, ultra detailed"},
    # ---- Text to Image (its own frame on the Library tab, by group)
    {"id": "t2i_sunset_beach", "category": "Text to Image", "group": "Scenic & Lifestyle", "kind": "image", "title": "Sunset Beach",
     "aspect": "16:9", "source": "www.visionprompt.org",
     "prompt": "A breathtaking wide-angle photograph of a deserted tropical beach at golden hour, warm orange and pink light reflecting on calm crystal-clear water, silhouettes of palm trees, cinematic atmosphere"},
    {"id": "t2i_coffee_shop", "category": "Text to Image", "group": "Scenic & Lifestyle", "kind": "image", "title": "Cozy Coffee Shop",
     "source": "www.visionprompt.org",
     "prompt": "Interior photography of a warm, intimate coffee shop in autumn afternoon light, exposed brick walls, steam rising from ceramic mugs, shallow depth of field bokeh, film grain aesthetic, 35mm"},
    {"id": "t2i_futuristic_city", "category": "Text to Image", "group": "Scenic & Lifestyle", "kind": "image", "title": "Futuristic City",
     "aspect": "21:9", "source": "www.visionprompt.org",
     "prompt": "A vast cyberpunk megacity at night, neon-lit skyscrapers extending into rain clouds, aerial perspective, flying vehicles, holographic advertisements, hyperrealistic rendering, epic scale"},
    {"id": "t2i_perfume_bottle", "category": "Text to Image", "group": "Product & Commercial", "kind": "image", "title": "Luxury Perfume Bottle",
     "source": "prompts.pixpix.com",
     "prompt": "Studio shot of a luxury perfume bottle, glass and gold accents, soft studio lighting, shallow depth of field, product commercial style, high detail"},
    {"id": "t2i_smartphone_smoke", "category": "Text to Image", "group": "Product & Commercial", "kind": "image", "title": "Smartphone Floating in Smoke",
     "source": "prompts.pixpix.com",
     "prompt": "Product commercial of a sleek smartphone floating in swirling smoke, dramatic lighting, cinematic depth, hyperrealistic render"},
    {"id": "t2i_vintage_camera", "category": "Text to Image", "group": "Product & Commercial", "kind": "image", "title": "Vintage Camera",
     "source": "prompts.pixpix.com",
     "prompt": "Macro studio shot of a vintage camera floating in mid-air, soft focus background, warm lighting, product commercial style"},
    {"id": "t2i_90s_fashion", "category": "Text to Image", "group": "Creative & Themed", "kind": "image", "title": "90s Fashion Magazine Portrait",
     "source": "www.seaart.ai",
     "prompt": "Vintage 90s fashion magazine portrait, soft pastel tones, film grain, high-contrast lighting, editorial style"},
    {"id": "t2i_lofi_dusk", "category": "Text to Image", "group": "Creative & Themed", "kind": "image", "title": "Lofi Dusk Filter",
     "source": "www.seaart.ai",
     "prompt": "A cozy room at dusk with lofi aesthetic, warm lamp light, rain on window, soft focus, dreamy atmosphere"},
    {"id": "t2i_anime_cafe", "category": "Text to Image", "group": "Creative & Themed", "kind": "image", "title": "Anime Café at Night",
     "source": "www.seaart.ai",
     "prompt": "Cinematic portrait of an anime café at night, neon signs, steam from coffee cups, rain-slicked streets, cinematic lighting"},
    {"id": "t2i_circuit_shaman", "category": "Text to Image", "group": "Creative & Themed", "kind": "image", "title": "Circuit Shaman and Owl (Claymation look)", "aspect": "16:9",
     "prompt": "A hyper-realistic, cinematic portrait of a wise, androgynous shaman of indeterminate age. Their weathered skin is etched with intricate, bioluminescent circuit-like tattoos that pulse with a soft, cyan light. They are draped in ceremonial robes woven from dark moss and shimmering, metallic fiber-optic threads. In one hand, they hold a gnarled wooden staff entwined with glowing energy conduits and topped with a floating, crystalline artifact. Perched on their shoulder is a small, mechanical owl with holographic wings and camera-lens eyes that blink with a soft, red light. Their expression is serene and ancient, eyes holding a deep, knowing look"},
    # ---- Text to Video (its own frame on the Library tab, by group)
    {"id": "t2v_neon_city", "category": "Text to Video", "group": "Animation Examples", "kind": "video", "title": "Cinematic Animation: Neon City", "source": "queststudio.io",
     "prompt": "A low-angle tracking shot of a futuristic cityscape at night, neon signs reflecting on wet streets. The camera moves forward at walking speed. Over time, rain streaks blur the lenses, and steam rises from vents. Style is cinematic realism with blue and magenta lighting. Audio includes distant traffic hum and light rain pattering."},
    {"id": "t2v_fox_hoodie", "category": "Text to Video", "group": "Animation Examples", "kind": "video", "title": "2D Animated Character Scene",
     "prompt": "A side-view 2D animated scene of a fox in a red hoodie sliding down a snowy hill. The camera pans to follow the fox's motion. Over time, the fox lands in a snowbank and rolls playfully. Style is hand-drawn anime with soft shading and warm sunset lighting. Audio includes wind chimes and playful barks."},
    {"id": "t2v_bottle_stone", "category": "Text to Video", "group": "Animation Examples", "kind": "video", "title": "Product Animation: Water Bottle",
     "prompt": "A close-up cinematic shot of a matte black water bottle on wet stone, condensation forming on its surface. The camera slowly pushes in. Steam rises gently from the bottle. Warm morning light, shallow depth of field, soft reflections, cozy café atmosphere."},
    {"id": "t2v_skincare", "category": "Text to Video", "group": "Product Videos", "kind": "video", "title": "Skincare Product", "aspect": "9:16", "duration": 6,
     "prompt": "Create a 6-second vertical product video of a matte white skincare bottle resting on dark wet stone. Small water droplets move down its surface as the camera makes a slow close-up push-in. Soft studio lighting, subtle background mist, natural reflections, and a clean premium beauty aesthetic. Keep the composition minimal and focused on the bottle."},
    {"id": "t2v_coffee_cup", "category": "Text to Video", "group": "Product Videos", "kind": "video", "title": "Coffee Product", "duration": 8,
     "prompt": "Create an 8-second realistic product video of a handmade ceramic coffee cup on a wooden café table beside a rain-covered window. Steam rises gently while the camera moves closer from a low angle. Use warm morning light, a softly blurred background, and a comfortable neighborhood café atmosphere."},
    {"id": "t2v_fitness_bottle", "category": "Text to Video", "group": "Product Videos", "kind": "video", "title": "Fitness Water Bottle", "aspect": "9:16", "duration": 6,
     "prompt": "Create a 6-second vertical 9:16 product shot of a matte black reusable water bottle standing on a gym bench. Condensation forms on the surface while the camera makes a subtle push-in. Clean overhead lighting, crisp shadows, an uncluttered background, and an athletic product-advertising style."},
    {"id": "t2v_perfume", "category": "Text to Video", "group": "Product Videos", "kind": "video", "title": "Perfume Bottle", "duration": 7,
     "prompt": "Create a 7-second luxury product video of a clear glass perfume bottle on a reflective black surface. The bottle turns slowly as faint mist moves through the background. Use dramatic side lighting, elegant highlights, controlled reflections, and a sophisticated fragrance campaign aesthetic. Keep the bottle centered and clearly visible."},
    {"id": "t2v_earbuds", "category": "Text to Video", "group": "Product Videos", "kind": "video", "title": "Wireless Earbuds", "aspect": "16:9", "duration": 6,
     "prompt": "Create a 6-second 16:9 product video of a wireless earbud charging case opening on a minimalist white desk. The camera moves into a macro close-up of the earbuds inside the case. Bright diffused daylight, smooth camera movement, subtle shadows, and a modern consumer-technology aesthetic."},
    {"id": "t2v_gold_ring", "category": "Text to Video", "group": "Product Videos", "kind": "video", "title": "Gold Jewelry", "duration": 6,
     "prompt": "Create a 6-second macro product video of a polished gold ring resting on soft cream fabric. The camera moves slowly around the ring while warm light catches its edges and surface details. Use shallow depth of field, delicate reflections, and an elegant editorial jewelry-photography style."},
    # ---- Image to Video (its own frame on the Library tab, by group): motion prompts for a picture chosen in Create Anything
    {"id": "i2v_soft_smile", "category": "Image to Video", "group": "Cinematic & Portrait", "kind": "video", "title": "Soft Smile Push-In", "source": "pxz.ai",
     "prompt": "Slow push-in; subject blinks once and gives a soft smile; hair moves gently in the wind; subtle atmospheric particles; cinematic lighting; preserve face, clothing, and composition."},
    {"id": "i2v_dolly_zoom_eyes", "category": "Image to Video", "group": "Cinematic & Portrait", "kind": "video", "title": "Dolly Zoom, Eyes Open", "source": "pxz.ai",
     "prompt": "Dolly zoom toward the face; eyes open gradually; dramatic backlight with lens flare; gentle wind motion; 24fps film-quality look."},
    {"id": "i2v_head_turn", "category": "Image to Video", "group": "Cinematic & Portrait", "kind": "video", "title": "Head Turn, Locked Camera", "source": "genimagepro.com",
     "prompt": "The subject turns their head slightly toward the camera; camera remains locked; soft breeze moves hair; smooth, natural pacing; maintain proportions and colors."},
    {"id": "i2v_circuit_shaman", "category": "Image to Video", "group": "Cinematic & Portrait", "kind": "video", "title": "Circuit Shaman and Owl (Claymation look)",
     "prompt": "A hyper-realistic, cinematic portrait of a wise, androgynous shaman of indeterminate age. Their weathered skin is etched with intricate, bioluminescent circuit-like tattoos that pulse with a soft, cyan light. They are draped in ceremonial robes woven from dark moss and shimmering, metallic fiber-optic threads. In one hand, they hold a gnarled wooden staff entwined with glowing energy conduits and topped with a floating, crystalline artifact. Perched on their shoulder is a small, mechanical owl with holographic wings and camera-lens eyes that blink with a soft, red light. Their expression is serene and ancient, eyes holding a deep, knowing look"},
    {"id": "i2v_product_orbit", "category": "Image to Video", "group": "Product", "kind": "video", "title": "Product Rotate and Orbit", "source": "magichour.ai",
     "prompt": "Product rotates slowly 30 degrees; camera performs a subtle orbit; reflections shift realistically; soft studio lighting; preserve packaging shape and brand colors."},
    {"id": "i2v_product_push", "category": "Image to Video", "group": "Product", "kind": "video", "title": "Product Push-In with Dust", "source": "genimagepro.com",
     "prompt": "Slow push-in on the product; gentle floating dust particles; slight highlight roll across the surface; clean commercial style; keep geometry and texture unchanged."},
    {"id": "i2v_model_breeze", "category": "Image to Video", "group": "Fashion & Editorial", "kind": "video", "title": "Model Turn in a Breeze", "source": "genimagepro.com",
     "prompt": "Model turns slightly toward the camera; fabric moves naturally in a light breeze; camera tracks forward smoothly; cinematic editorial tone; preserve outfit details."},
    {"id": "i2v_model_pan", "category": "Image to Video", "group": "Fashion & Editorial", "kind": "video", "title": "Luxury Pan Left", "source": "pxz.ai",
     "prompt": "Camera pans left as the model shifts weight; subtle hair movement; soft diffused lighting; smooth luxury pacing."},
    {"id": "i2v_food_steam", "category": "Image to Video", "group": "Food", "kind": "video", "title": "Steaming Dish", "source": "genimagepro.com",
     "prompt": "Steam rises gently from the dish; camera performs a slow push-in; reflections on sauce shift subtly; warm natural lighting; maintain original colors and plating."},
    {"id": "i2v_car_track", "category": "Image to Video", "group": "Cars & Vehicles", "kind": "video", "title": "Car Tracking Shot", "source": "genimagepro.com",
     "prompt": "Car moves forward slightly; camera tracks alongside; reflections glide across the body; dust particles drift; cinematic automotive style; preserve paint color and proportions."},
    {"id": "i2v_landscape_tilt", "category": "Image to Video", "group": "Landscape & Environment", "kind": "video", "title": "Swaying Leaves, Tilt Up", "source": "magichour.ai",
     "prompt": "Leaves sway gently; water ripples subtly; camera tilts upward slowly; soft atmospheric haze; maintain geography and color palette."},
    {"id": "i2v_sunset_orbit", "category": "Image to Video", "group": "Landscape & Environment", "kind": "video", "title": "Sunset Orbit", "source": "pxz.ai",
     "prompt": "Slow orbit around the scene; clouds drift gradually; warm sunset lighting shifts; smooth pacing."},
    {"id": "i2v_loop_blink", "category": "Image to Video", "group": "Loop & Illustration", "kind": "video", "title": "Illustration Blink Loop",
     "prompt": "Character blinks and small hair strands move; camera locked; subtle ambient particles; smooth looping motion; preserve illustration style."},
    # ---- Image to Image: "what to change" prompts for Create Anything's Image to Image frame (the picture is chosen there)
    {"id": "i2i_car_premium_studio", "category": "Image to Image", "group": "Cars", "kind": "image", "title": "Premium Studio Car Photo",
     "prompt": "Transform this car photo into a premium dark studio advertisement with controlled reflections, soft edge lighting, a clean floor, and cinematic composition. Keep the exact car model, body shape, paint color, wheels, lights, badges, and camera angle unchanged."},
    {"id": "i2i_car_coastal_road", "category": "Image to Image", "group": "Cars", "kind": "image", "title": "Coastal Road Campaign",
     "prompt": "Place this car on a scenic coastal road at golden hour with realistic sunlight, natural reflections, subtle motion atmosphere, and a polished commercial look. Preserve the vehicle model, body, color, wheels, windows, and proportions."},
    {"id": "i2i_car_urban_night", "category": "Image to Image", "group": "Cars", "kind": "image", "title": "Urban Night Car Image",
     "prompt": "Transform this vehicle photo into a modern city-night campaign with controlled neon reflections, wet pavement, cinematic lighting, and realistic depth. Keep the car fully accurate and unchanged."},
    {"id": "i2i_car_marketplace", "category": "Image to Image", "group": "Cars", "kind": "image", "title": "Clean Marketplace Car Photo",
     "prompt": "Create a clean vehicle listing image with a bright neutral outdoor background, even daylight, accurate paint color, realistic shadows, and clear full-car visibility. Keep the exact car, wheels, body panels, lights, and proportions unchanged."},
]

# Suggested sound effects for the video prompts ("Use this" puts them in the frame's Sound effects box, apart from the video prompt)
SFX = {
    "city_chase": "running footsteps on asphalt, distant crowd voices, low rumble",
    "rain_noir": "steady rain, slow footsteps on wet pavement, distant thunder",
    "hero_walk": "crackling fire, wind, slow footsteps on gravel",
    "car_chase": "roaring car engine, tires on asphalt, wind",
    "eden": "birds singing, gentle breeze, flowing stream",
    "red_sea": "roaring sea waves, strong wind, distant crowd voices",
    "dragon": "dragon roar, large wings flapping, crackling fire, wind",
    "space_station": "low spaceship hum, soft console beeps",
    "waterfall": "waterfall, birds singing",
    "ocean_storm": "crashing ocean waves, thunder, howling wind",
    "wild_horses": "galloping horses, wind over grass",
    "child_laugh": "child laughing, gentle breeze, birds",
    "haunted_hall": "creaking door, howling wind, eerie room tone",
    "mountain_cabin": "morning birds, lake water lapping, gentle breeze",
    "t2v_bottle_stone": "soft water drips, quiet room tone",
    "t2v_skincare": "soft water drips, gentle chime",
    "t2v_coffee_cup": "rain on a window, quiet cafe chatter",
    "t2v_fitness_bottle": "gym ambience, distant weights clanking",
    "t2v_perfume": "soft airy whoosh, gentle glass chime",
    "t2v_earbuds": "soft plastic click, light whoosh",
    "t2v_gold_ring": "gentle shimmer chime",
    "i2v_soft_smile": "gentle breeze, quiet outdoor air",
    "i2v_dolly_zoom_eyes": "low rising whoosh, soft wind",
    "i2v_head_turn": "soft breeze",
    "i2v_circuit_shaman": "soft mechanical wing flutter, gentle energy hum",
    "i2v_product_orbit": "soft whoosh, quiet room tone",
    "i2v_product_push": "soft whoosh, gentle chime",
    "i2v_model_breeze": "light breeze, rustling fabric",
    "i2v_model_pan": "quiet room tone, rustling fabric",
    "i2v_food_steam": "gentle sizzling, quiet kitchen ambience",
    "i2v_car_track": "car engine idling, tires on gravel",
    "i2v_landscape_tilt": "rustling leaves, water ripples, birds",
    "i2v_sunset_orbit": "gentle ocean waves, seagulls, breeze",
    "i2v_loop_blink": "soft magical shimmer, gentle breeze",
}
_AUDIO_SENTENCE = re.compile(r"\s*\bAudio(?: includes|:)\s+([^.]+)\.?", re.I)
_SPOKEN = re.compile(r"\bDialogue:\s*[\"\u201c]([^\"\u201d]+)[\"\u201d]\.?", re.I)


def split_audio(t: dict) -> dict:
    """A video template's prompt in its parts: {"video_prompt", "sfx", "dialogue"}. "Audio includes ..." and 'Dialogue: "..."'
    leave the video prompt (the video models make no sound); without them the effects are the suggestion in SFX."""
    prompt = t["prompt"]
    if t.get("kind") != "video":
        return {"video_prompt": prompt, "sfx": "", "dialogue": ""}
    spoken = _SPOKEN.findall(prompt)
    rest = _SPOKEN.sub("", prompt)
    sounds = _AUDIO_SENTENCE.findall(rest)
    return {"video_prompt": _AUDIO_SENTENCE.sub("", rest).strip(), "sfx": ", ".join(s.strip() for s in sounds) or SFX.get(t["id"], ""),
            "dialogue": "\n".join(spoken)}
