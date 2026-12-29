"""Step 10 Visual Props & Dynamic Backdrops extraction, persistence, and Continuity Book synchronization.

Static Sets (fixed rooms & permanent environments) live in Step 13.
Dynamic Props (hand props, hero objects, furniture props that move or change state like a cardboard box
or wooden toybox) and Dynamic Backdrops (planets, fly-bys, viewscreen vistas, skies like Moon, Mars,
Saturn, Titan, Enceladus, Mimas, Asteroid Field, Earth Orbit, Re-Entry Sky) live in Step 02.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from studio_app.upstream_policy import forward_on_approve

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_LEADING_ARTICLES_RE = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)
_STYLE_WORDS_RE = re.compile(
    r"(?i)\b(photo-?realistic|photoreal|hyper-?realistic|photograph\w*|snapshot|camera\s+photo|"
    r"claymation|plasticine|3d|cgi|pixar|anime|manga|cartoon\w*|watercolou?r|oil[- ]painting|illustrat\w*|render\w*|cel[- ]shad\w*)\b"
)

_BACKDROP_CUES_RE = re.compile(
    r"(?i)\b(space|moon|lunar|mars|martian|saturn|titan|enceladus|mimas|rhea|jupiter|venus|mercury|neptune|uranus|pluto|"
    r"earth\s+orbit|orbit|asteroid|comet|nebula|starfield|galaxy|cosmos|planet\w*|rings\s+of\s+saturn|viewscreen|"
    r"re-?entry|atmosphere|stratosphere|sky|clouds|horizon|fly-?by|exterior\s+space|deep\s+space|starscape)\b"
)

# Common physical story props & dynamic scenic backdrops scanned from screenplay text when not yet listed in Continuity Book
_SCRIPT_PROP_PATTERNS: list[tuple[str, str, str, str]] = [
    # (canonical_name, kind, regex_pattern, default_prompt)
    (
        "Cardboard Box (Unfolded)",
        "prop",
        r"\b(?:cardboard\s+box|large\s+box|shipping\s+box|big\s+box|appliance\s+box)\b",
        "Large sturdy corrugated tan-brown cardboard box with four open top flaps, natural kraft paper grain, visible folded creases and packing tape seams, realistic child-sized interior cabin proportions, clean neutral framing with no characters",
    ),
    (
        "Cardboard Box (Flat / Folded)",
        "prop",
        r"\b(?:flat\s+cardboard|flattened\s+box|folded\s+cardboard|flat\s+box)\b",
        "Flattened folded corrugated tan-brown cardboard shipping box lying neatly with creased panels and flaps, natural kraft paper texture, clean neutral framing with no characters",
    ),
    (
        "Wooden Toybox",
        "prop",
        r"\b(?:toy\s*box|wooden\s+chest|toy\s+chest)\b",
        "Classic sturdy children's wooden toybox chest with warm honey-oak wood grain, hinged top lid, smooth beveled edges, realistic child-waist height, clean neutral framing with no characters",
    ),
    (
        "Stainless Steel Dog Bowl",
        "prop",
        r"\b(?:dog\s+bowl|steel\s+bowl|food\s+bowl|water\s+bowl|kibble\s+bowl)\b",
        "Small brushed stainless steel pet dog bowl (~8 inches wide, ~3 inches tall) with rolled rim and slight floor reflection, clean neutral framing with no characters",
    ),
    (
        "Space Picture Book",
        "prop",
        r"\b(?:picture\s+book|space\s+book|astronomy\s+book|storybook|open\s+book)\b",
        "Hardcover children's illustrated space picture book with vibrant ringed-planet cover art, thick matte pages, realistic hand-held proportions, clean neutral framing with no characters",
    ),
    (
        "Cheese Squeaky Toy",
        "prop",
        r"\b(?:cheese\s+toy|squeaky\s+cheese|cheesy\s+toy|plush\s+cheese|squeaky\s+toy)\b",
        "Small hand-sized soft yellow Swiss-cheese wedge dog squeaky toy with recessed round holes and stitched plush/rubber texture, clean neutral framing with no characters",
    ),
    (
        "Ceramic Tea Mug",
        "prop",
        r"\b(?:tea\s+mug|coffee\s+mug|white\s+mug|chipped\s+mug|ceramic\s+mug|mug)\b",
        "Small palm-sized white glazed ceramic mug (~4 inches tall) with curved handle and subtle everyday wear, clean neutral framing with no characters",
    ),
    (
        "TV Remote Control",
        "prop",
        r"\b(?:tv\s+remote|remote\s+control)\b",
        "Compact matte-black television remote control with rubberized directional pad and colorful channel buttons, realistic hand-held size, clean neutral framing with no characters",
    ),
    (
        "Newspaper",
        "prop",
        r"\bnewspaper\b",
        "Folded classic broadsheet newspaper with crisp newsprint columns and soft paper creases, realistic hand-held size, clean neutral framing with no characters",
    ),
    (
        "Toy Spacesuit Helmet",
        "prop",
        r"\b(?:space\s+helmet|astronaut\s+helmet|helmet)\b",
        "Child-sized white astronaut space helmet with clear curved visor, subtle colored trim stripes, and padded interior rim, clean neutral framing with no characters",
    ),
    (
        "Control Panel & Dashboard",
        "prop",
        r"\b(?:control\s+panel|dashboard|switches\s+and\s+dials|instrument\s+panel)\b",
        "Imaginative glowing spacecraft cockpit control console with tactile colored toggle switches, round illuminated radar dials, and soft star-chart readouts, clean framing with no characters",
    ),
]

_SCRIPT_BACKDROP_PATTERNS: list[tuple[str, str, str]] = [
    # (canonical_name, regex_pattern, default_prompt)
    (
        "Earth Orbit",
        r"\b(?:earth\s+orbit|orbiting\s+earth|blue\s+marble|earth\s+below|from\s+orbit)\b",
        "Wide cinematic deep-space scenic backdrop of curved blue Earth from low orbit with swirling white cloud bands, luminous cyan atmospheric horizon glow, and crisp starfield against velvety dark space, no people, no foreground characters",
    ),
    (
        "The Moon",
        r"\b(?:the\s+moon|moon\s+fly-?by|lunar\s+surface|craters?\s+of\s+the\s+moon|past\s+the\s+moon)\b",
        "Wide cinematic deep-space scenic backdrop of the pale silver-gray cratered Moon glowing brightly against a rich starry cosmos with crisp terminator shadows across impact basins, no people, no foreground characters",
    ),
    (
        "Mars",
        r"\b(?:mars|red\s+planet|martian)\b",
        "Wide cinematic deep-space scenic backdrop of rusty terracotta-red Mars with dusty canyons, pale polar ice cap, thin amber atmospheric rim light, and crisp distant stars, no people, no foreground characters",
    ),
    (
        "Asteroid Field",
        r"\b(?:asteroid\s+field|asteroid\s+belt|tumbling\s+asteroids|space\s+rocks)\b",
        "Wide cinematic deep-space scenic backdrop of sunlit tumbling rocky gray-brown asteroids drifting across a vast dark starfield with warm distant sunlight rim-lighting each craggy boulder, no people, no foreground characters",
    ),
    (
        "Saturn & Rings",
        r"\b(?:saturn|saturn(?:'s)?\s+rings|ringed\s+planet)\b",
        "Wide cinematic deep-space scenic backdrop of majestic golden-butterscotch Saturn banded with creamy atmospheric stripes and sweeping translucent icy-gold concentric rings arcing across deep starry space, no people, no foreground characters",
    ),
    (
        "Titan",
        r"\b(?:titan)\b",
        "Wide cinematic deep-space scenic backdrop of Saturn's largest moon Titan glowing in warm amber-orange atmospheric haze with golden hydrocarbon clouds and Saturn's distant rings gleaming behind it in starry space, no people, no foreground characters",
    ),
    (
        "Enceladus",
        r"\b(?:enceladus)\b",
        "Wide cinematic deep-space scenic backdrop of Saturn's brilliant snow-white icy moon Enceladus etched with pale blue tectonic tiger-stripe fissures and sparkling sunlit ice-geyser plumes spraying into starry space, no people, no foreground characters",
    ),
    (
        "Mimas",
        r"\b(?:mimas)\b",
        "Wide cinematic deep-space scenic backdrop of Saturn's small heavily cratered silver-gray moon Mimas featuring its giant unmistakable Herschel impact crater catching dramatic sunlight against starry deep space, no people, no foreground characters",
    ),
    (
        "Re-Entry Sky",
        r"\b(?:re-?entry|atmospheric\s+entry|descending\s+through\s+clouds)\b",
        "Wide cinematic atmospheric sky backdrop during glowing warm-amber re-entry descending above billowing sunlit white clouds and soft blue sky horizon below, no people, no foreground characters",
    ),
]


def safe_item_slug(name: str) -> str:
    import hashlib

    s = _NON_ALNUM_RE.sub("_", str(name or "").strip().lower()).strip("_")
    if not s:
        return "item"
    if len(s) > 64:
        h = hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]
        s = f"{s[:55].rstrip('_')}_{h}"
    return s


def norm_item_key(name: str) -> str:
    s = _NON_ALNUM_RE.sub(" ", str(name or "").lower()).strip()
    s = re.sub(r"^(?:space|sky|ext|int)\s+", "", s).strip()
    return _LEADING_ARTICLES_RE.sub("", s).strip()


def classify_kind(name: str, hint: str = "") -> str:
    h = str(hint or "").strip().lower()
    if h in ("prop", "backdrop"):
        return h
    if _BACKDROP_CUES_RE.search(str(name or "")):
        return "backdrop"
    return "prop"


def assign_record_ids(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every prop and backdrop gets a record ID, the same way the continuity book names characters (char_…), sets
    (set_…) and props (prop_…): prop_<name> for a prop, bg_<name> for a backdrop. An ID already given (a continuity
    prop's own) is kept, and a prop moved to the backdrops (or back) gets the prefix of its kind."""
    from cast_records import make_id

    taken = {str(it.get("record_id")) for it in items if it.get("record_id")}
    for it in items:
        want = "bg" if it.get("kind") == "backdrop" else "prop"
        rid = str(it.get("record_id") or "")
        if rid and rid.split("_", 1)[0] == want:
            continue
        if rid:
            taken.discard(rid)
        it["record_id"] = make_id(want, str(it.get("name") or ""), taken)
    return items


def props_backdrops_path(pd: Path) -> Path:
    return pd / "props_backdrops.json"


def _clean_prompt_text(text: str) -> str:
    cleaned = _STYLE_WORDS_RE.sub("", str(text or ""))
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ,;:-")


def _default_prompt_for(name: str, kind: str, *, home_room: str = "") -> str:
    clean_name = re.sub(r"^(?:SPACE|SKY|EXT\.|INT\.)\s*[:\-]?\s*", "", str(name or "").strip(), flags=re.IGNORECASE).strip()
    if kind == "backdrop":
        # Check built-in rich backdrop templates first
        for cname, pat, dprompt in _SCRIPT_BACKDROP_PATTERNS:
            if re.search(pat, clean_name, re.IGNORECASE) or norm_item_key(cname) == norm_item_key(clean_name):
                return dprompt
        return (
            f"Wide cinematic scenic backdrop plate of {clean_name or name}, layered foreground, midground and background planes, "
            "gentle ambient motion such as drifting haze, crisp natural lighting from one consistent direction and clear silhouette, "
            "clean empty vista with no people or foreground characters"
        )
    # Check built-in rich prop templates first
    for cname, _k, pat, dprompt in _SCRIPT_PROP_PATTERNS:
        if re.search(pat, clean_name, re.IGNORECASE) or norm_item_key(cname) == norm_item_key(clean_name):
            return dprompt
    room_bit = f" typically found in {home_room}," if home_room else ""
    return (
        f"Hero story prop: {clean_name or name},{room_bit} accurate everyday materials with a clear surface finish, clear shape and color details, "
        "realistic physical scale with natural wear, no tiny intricate details or small text, clean neutral framing with no people or characters"
    )


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_continuity_book_doc(pd: Path, slug: str) -> dict[str, Any]:
    import continuity_book

    for p in (continuity_book.continuity_file(pd), pd / f"{slug}.json", pd / "continuity.json"):
        doc = _read_json_dict(p)
        if doc:
            return doc
    return {}


def _discover_disk_assets(pd: Path, safe: str, existing_item: dict[str, Any] | None = None) -> tuple[str, str]:
    """Return (image_rel, ref_rel) for a prop/backdrop item if files exist on disk."""
    img_rel = str((existing_item or {}).get("image") or "").strip()
    if img_rel and not (pd / img_rel).is_file():
        img_rel = ""
    if not img_rel:
        cand = pd / "assets" / "props" / f"{safe}.png"
        if cand.is_file() and cand.stat().st_size > 100:
            img_rel = f"assets/props/{safe}.png"

    ref_rel = str((existing_item or {}).get("ref_image") or "").strip()
    if ref_rel and not (pd / ref_rel).is_file():
        ref_rel = ""
    if not ref_rel:
        refs_dir = pd / "assets" / "props" / "refs"
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            cand = refs_dir / f"{safe}_ref{ext}"
            if cand.is_file() and cand.stat().st_size > 64:
                ref_rel = f"assets/props/refs/{safe}_ref{ext}"
                break
    return img_rel, ref_rel


def _attach_urls(pd: Path, slug: str, item: dict[str, Any]) -> dict[str, Any]:
    rec = dict(item)
    safe = str(rec.get("id") or safe_item_slug(str(rec.get("name") or "")))
    rec["id"] = safe
    rec["kind"] = classify_kind(str(rec.get("name") or ""), str(rec.get("kind") or ""))
    img_rel, ref_rel = _discover_disk_assets(pd, safe, rec)
    rec["image"] = img_rel
    rec["ref_image"] = ref_rel
    rec["image_url"] = f"/file/{slug}/{img_rel}" if img_rel else ""
    rec["ref_url"] = f"/file/{slug}/{ref_rel}" if ref_rel else ""
    rec["scenes"] = sorted({str(s).strip() for s in (rec.get("scenes") or []) if str(s).strip()})
    return rec


# Hand-held / story objects a screenplay's action lines name ("He pries the casing open, revealing a tiny brass key").
# Wardrobe (coat, skirt, boots) is Step 11's, not a prop, so it is not here.
_HERO_PROP_NOUNS = (
    "watch", "pocket watch", "clock", "key", "letter", "envelope", "note", "telegram", "ticket", "photograph", "photo",
    "map", "journal", "diary", "notebook", "book", "ledger", "file", "folder", "briefcase", "suitcase", "satchel",
    "bag", "box", "chest", "locket", "ring", "necklace", "bracelet", "pendant", "medallion", "badge", "coin", "wallet",
    "gun", "pistol", "revolver", "rifle", "shotgun", "knife", "dagger", "sword", "lantern", "lamp", "candle", "torch",
    "flashlight", "lighter", "matchbox", "cigarette", "cigar", "pipe", "bottle", "flask", "glass", "cup", "mug",
    "teacup", "phone", "telephone", "radio", "camera", "typewriter", "umbrella", "cane", "walking stick", "compass",
    "telescope", "binoculars", "mirror", "music box", "toy", "doll", "teddy bear", "ball", "kite", "crown", "wand",
    "scroll", "tablet", "laptop", "remote", "syringe", "vial", "potion", "rose", "bouquet", "gift", "package", "parcel",
    "newspaper", "magazine", "card", "handkerchief", "violin", "guitar", "piano", "trumpet", "harmonica",
    # things found outdoors that a story turns on (the gray stone the fox marks and the panther hides by)
    "stone", "rock", "boulder", "log", "stump", "branch", "stick", "bone", "feather", "shell", "egg", "nest", "acorn",
    "pinecone", "basket", "bucket", "rope", "bell", "hat", "scarf", "mask", "helmet", "shield", "jar", "bowl",
)
_HERO_PROP_MODIFIERS = frozenset({
    "pocket", "brass", "gold", "golden", "silver", "wooden", "leather", "iron", "steel", "copper", "bronze", "glass",
    "paper", "crystal", "porcelain", "velvet", "silk", "antique", "rusty", "ornate", "engraved", "sealed", "torn",
    "old", "broken", "cracked", "tiny", "small", "little", "large", "heavy", "red", "black", "white", "blue", "green",
    "music", "oil", "kerosene", "hunting", "pearl", "diamond", "ruby", "emerald", "train", "railway", "walking",
    "gray", "grey", "brown", "flat", "round", "smooth", "mossy", "hollow", "fallen", "straw", "tin", "clay", "stone",
})
_SIZE_WORDS = frozenset({"tiny", "small", "little", "large", "heavy", "old"})
_HERO_PROP_RE = re.compile(
    r"\b(?:the|a|an|his|her|their|its|my|your|our|this|that)\s+((?:[a-z]+\s+){0,3}?)(" +
    "|".join(sorted((re.escape(n).replace(r"\ ", r"\s+") for n in _HERO_PROP_NOUNS), key=len, reverse=True)) +
    r")(?:es|s)?\b", re.IGNORECASE)


_BODY_NOUNS = frozenset({"chest"})              # "on its chest" is the body, "a sea chest" is a prop
_PAPER_RE = re.compile(r"(?i)\b(?:paper|written|writes?|wrote|scribbled|handwritten|folded|reads?|pinned|sticky|"
                       r"envelope|letter|ink|pen|pencil|card)\b")


_FILM_CAMERA_RE = re.compile(r"(?i)\b(?:to|at|into|toward|towards|past|from|behind|over|for|on)\s+(?:the\s+)?camera\b|"
                             r"\bcamera\s+(?:pushes|pulls|pans|tilts|tracks|dollies|cranes|moves|holds|follows|swings|"
                             r"rises|drifts|finds|lingers|cuts|angle|move)\b")


_PANE_RE = re.compile(r"(?i)\b(?:window|windows|view\s?screen|viewport|pane|panes|windshield|windscreen|porthole|"
                      r"screen|dome|canopy|glass\s+wall|display\s+case|aquarium|tank)\b")
_SKY_RE = re.compile(r"(?i)\b(?:saturn|planet|planets|jupiter|uranus|neptune|moon|orbit|smoke|tree|trees|ripples?|"
                     r"pond|water|halo|space)\b")
_WORN_NOUNS = frozenset({"hat", "scarf", "mask", "helmet"})      # jewellery stays: "his ring" is often the story's object
_WEAR_VERBS = frozenset({"wears", "wearing", "wore", "in", "under", "adjusts", "tips", "dons", "removes", "puts"})


def _not_an_object(noun: str, m: re.Match, text: str) -> bool:
    """A word the scan matches that is not a prop in this sentence (robot 2-minute film, Step 10 listed Chest, Coin
    and Note): a size or kind made with a hyphen ("a coin-sized disc"), a body part after a possessive ("on its
    chest"), a sound ("a single sharp questioning note")."""
    if text[m.end():m.end() + 1] == "-":
        return True
    words = m.group(0).lower().split()
    if noun == "camera" and (words[0] == "the" and len(words) == 2 or _FILM_CAMERA_RE.search(text[max(0, m.start() - 40):m.end() + 30])):
        return True                                         # "turns to the camera": the film's camera, not a prop
    before = text[:m.start(2)].lower().split()             # the words just before the noun
    if noun in _BODY_NOUNS and (
            (before and before[-1] in ("his", "her", "their", "its", "my", "your", "our"))
            or (len(before) >= 2 and before[-1] == "the" and before[-2] in ("on", "across", "against", "to"))):
        return True
    if noun in _BODY_NOUNS and re.match(r"(?i)\s+(?:plate|plates|plating|panel|panels|slot|cavity|hatch|light|bar|"
                                        r"indicator|display|casing)\b", text[m.end():]):
        return True                                         # "the chest plate": a part of a body or a machine
    if any(w in ("on", "in", "at", "of", "across") for w in words[1:-1]):
        return True                                         # "the light on its chest": the object is the light
    # (Glass, Rings and Ball were drawn as props of their own)
    near = text[max(0, m.start() - 50):m.end() + 50]
    if noun == "glass" and _PANE_RE.search(near) and not re.match(r"(?i)\s+of\b", text[m.end():]):
        return True                                         # "against the viewscreen glass": the window, not a glass
    if noun == "ring" and _SKY_RE.search(near):
        return True                                         # "Saturn's rings": the planet, not a ring
    if words[0] in ("a", "an") and text[:m.start()].rstrip().endswith(",") and re.match(r"\s*[,;)—–-]", text[m.end():]):
        return True                                         # "the sun, a golden ball, rises": a likeness, not a ball
    if noun in _WORN_NOUNS and before and (before[-1] in ("his", "her", "their", "its", "my", "your", "our")
                                           or (len(before) >= 2 and before[-2] in _WEAR_VERBS)):
        return True                                         # "in his hat", "wears a scarf": wardrobe (Step 11's)
    if noun in ("ring", "watch") and words[-1] in ("rings", "watches") and len(words) > 2 and words[-2] not in _HERO_PROP_MODIFIERS:
        return True                                         # "the song rings in the air": what the song does, not a ring
    if noun == "note":
        start = max(text.rfind(".", 0, m.start()), text.rfind("!", 0, m.start()), text.rfind("?", 0, m.start())) + 1
        end = min([i for i in (text.find(".", m.end()), text.find("!", m.end()), text.find("?", m.end())) if i >= 0]
                  or [len(text)])
        if not _PAPER_RE.search(text[start:end]):
            return True
    return False


def extract_hero_props(scene_texts: list[tuple[str, str]]) -> list[tuple[str, list[str]]]:
    """Hero props named in a screenplay's action lines, whatever built the continuity book (Quick-Build too).

    `scene_texts` is [(scene_id, action text)]. Returns [(display name, [scene ids])] keyed by the object noun, named
    with the most specific material / type words the script gives it ("watch" + "the pocket watch" -> "Pocket Watch";
    "a tiny brass key" -> "Brass Key"); size words are dropped from the name."""
    found: dict[str, dict[str, Any]] = {}
    for sc_id, text in scene_texts:
        text = str(text or "")
        for m in _HERO_PROP_RE.finditer(text):
            noun = re.sub(r"\s+", " ", m.group(2).lower())
            if _not_an_object(noun, m, text):
                continue
            mods = [w.lower() for w in m.group(1).split() if w.lower() in _HERO_PROP_MODIFIERS]
            if "pocket" in mods and noun == "watch":
                noun, mods = "pocket watch", [w for w in mods if w != "pocket"]
            rec = found.setdefault(noun, {"mods": {}, "scenes": [], "count": 0})
            rec["count"] += 1
            for w in mods:
                if w not in _SIZE_WORDS:
                    rec["mods"][w] = rec["mods"].get(w, 0) + 1
            if sc_id and sc_id not in rec["scenes"]:
                rec["scenes"].append(sc_id)
    if "pocket watch" in found and "watch" in found:          # "the watch" later in the scene is the same pocket watch
        w = found.pop("watch")
        pw = found["pocket watch"]
        pw["count"] += w["count"]
        pw["scenes"] += [s for s in w["scenes"] if s not in pw["scenes"]]
        for k, v in w["mods"].items():
            pw["mods"][k] = pw["mods"].get(k, 0) + v
    out: list[tuple[str, list[str]]] = []
    for noun, rec in found.items():
        best_mod = max(rec["mods"], key=lambda k: rec["mods"][k]) if rec["mods"] else ""
        name = f"{best_mod} {noun}".strip() if best_mod else noun
        out.append((" ".join(w[:1].upper() + w[1:] for w in name.split()), rec["scenes"]))
    return out


_LOOK_NOT = re.compile(r"(?i)\b(?:not|never|no longer|his|her|their|he|she|they|moved?|came|turned|closed|opened|sang|sings?|flew|flies)\b")


def story_props(pd: Path, action: str) -> list[tuple[str, str]]:
    """[(name, what the story says of its look)] of the story's things that the script's action uses. The copper robin a whole film is
    about was in no list, so every picture would have made up its own."""
    import shot_sync
    import story_facts
    try:
        facts = story_facts.load(pd).get("props") or []
    except (OSError, ValueError):
        return []
    out = []
    for p in facts:
        name = " ".join(str(p.get("name") or "").split()) if isinstance(p, dict) else ""
        head = shot_sync._head_noun(name) if name else ""
        if not head or not re.search(rf"(?i)\b{re.escape(head.rstrip('s'))}(?:e?s)?\b", action):
            continue
        look = [t for f in p.get("facts") or [] if isinstance(f, dict) and (t := str(f.get("text") or "").strip()) and not _LOOK_NOT.search(t)
                and t.lower() != name.lower()]
        out.append((name, ", ".join(dict.fromkeys(look))))
    return out


def _story_era(pd: Path) -> str:
    """The story's era / period words from the continuity book's world rules ('1938 London'), or ''."""
    try:
        import continuity_book
        wr = continuity_book.infer_era_and_time_world_rules(pd) or {}
        return str(wr.get("era_positive") or "").strip()
    except Exception:
        return ""


def extract_props_and_backdrops_from_script(
    pd: Path,
    slug: str,
    *,
    merge_existing: bool = True,
    bring_back: list[str] | None = None,
) -> dict[str, Any]:
    """Extract Props and Dynamic Backdrops from script, beats, shot list, and Continuity Book, pre-populating prompts.

    What the user deleted stays away; the answer's "hidden" names the ones the story still has, and bring_back (names)
    lists those again."""
    existing_doc = _read_json_dict(props_backdrops_path(pd)) if merge_existing else {}
    existing_items_raw = existing_doc.get("items")
    existing_items_list: list[Any] = existing_items_raw if isinstance(existing_items_raw, list) else []
    deleted_keys = {
        norm_item_key(str(x))
        for x in (existing_doc.get("deleted") or [])
        if str(x).strip()
    }
    back = [norm_item_key(str(x)) for x in bring_back or []]
    deleted_keys = {k for k in deleted_keys if not any(k == b or _same_object(k, b) for b in back)}
    hidden: dict[str, str] = {}                  # found in the story, but deleted by the user: key -> name

    by_key: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    # 0. Preserve existing saved items first (keeps user edits, imported refs, generated images, vision sync)
    for raw in existing_items_list:
        if not isinstance(raw, dict):
            continue
        nm = str(raw.get("name") or "").strip()
        if not nm:
            continue
        k = norm_item_key(nm) or safe_item_slug(nm)
        if k in deleted_keys:
            continue
        by_key[k] = dict(raw)
        if k not in order:
            order.append(k)

    def _upsert(
        name: str,
        kind: str,
        *,
        prompt: str = "",
        home_room: str = "",
        scene_id: str = "",
        source: str = "script",
        state: str = "",
    ) -> None:
        clean_name = re.sub(r"\s+", " ", str(name or "").strip())
        if not clean_name or len(clean_name) < 2:
            return
        k = norm_item_key(clean_name) or safe_item_slug(clean_name)
        if k in deleted_keys:
            if not any(_same_object(k, h) for h in hidden):
                hidden.setdefault(k, clean_name)
            return
        resolved_kind = classify_kind(clean_name, kind)
        if k not in by_key and resolved_kind == "prop":
            k = next((o for o, rec in by_key.items() if rec.get("kind") == "prop" and _same_object(k, o)), k)
        clean_prompt = _clean_prompt_text(prompt)
        if k not in by_key:
            by_key[k] = {
                "id": safe_item_slug(clean_name),
                "name": clean_name,
                "kind": resolved_kind,
                "prompt": clean_prompt or _default_prompt_for(clean_name, resolved_kind, home_room=home_room),
                "home_room": home_room.strip(),
                "state": state.strip(),
                "scenes": [scene_id] if scene_id else [],
                "source": source,
                "image": "",
                "ref_image": "",
                "vision_engine": "",
            }
            order.append(k)
        else:
            rec = by_key[k]
            if scene_id:
                sc_list = list(rec.get("scenes") or [])
                if scene_id not in sc_list:
                    sc_list.append(scene_id)
                rec["scenes"] = sc_list
            if home_room and not str(rec.get("home_room") or "").strip():
                rec["home_room"] = home_room.strip()
            if state and not str(rec.get("state") or "").strip():
                rec["state"] = state.strip()
            # Only fill prompt if currently empty (never clobber user or vision-synced prompts)
            if clean_prompt and not str(rec.get("prompt") or "").strip():
                rec["prompt"] = clean_prompt

    # 1. Continuity Book: all `props[]` AND dynamic scenic `locations[]`
    cb = _load_continuity_book_doc(pd, slug)
    for pr in cb.get("props") or []:
        if not isinstance(pr, dict):
            continue
        pname = str(pr.get("name") or "").strip()
        if not pname:
            continue
        ptok = str(pr.get("token") or pr.get("description") or "").strip()
        hroom = str(pr.get("home_room") or "").strip()
        _upsert(pname, classify_kind(pname, str(pr.get("kind") or "prop")), prompt=ptok, home_room=hroom, source="continuity")
        k = norm_item_key(pname) or safe_item_slug(pname)
        if k in by_key and pr.get("id") and not by_key[k].get("record_id"):
            by_key[k]["record_id"] = str(pr["id"])

    for loc in cb.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        lname = str(loc.get("name") or "").strip()
        if not lname:
            continue
        if classify_kind(lname) == "backdrop":
            ltok = str(loc.get("token") or loc.get("description") or "").strip()
            display_name = re.sub(r"^(?:SPACE|SKY)\s*:\s*", "", lname, flags=re.IGNORECASE).strip() or lname
            _upsert(display_name, "backdrop", prompt=ltok, source="continuity")

    # 2. Step 08 Screenplay (`screenplay/scene-*.json`): headings + action/dialogue text
    scene_texts: list[tuple[str, str, str]] = []  # (scene_id, heading, body_text)
    action_texts: list[tuple[str, str]] = []      # (scene_id, action line): hero props are read from these
    sp_dir = pd / "screenplay"
    if sp_dir.is_dir():
        for idx, sp_f in enumerate(sorted(sp_dir.glob("scene-*.json")), start=1):
            sc = _read_json_dict(sp_f)
            if not sc:
                continue
            sc_id = str(sc.get("id") or sc.get("scene") or f"S{idx:03d}").strip()
            heading = str(sc.get("heading") or "").strip()
            parts: list[str] = [heading]
            for el in sc.get("elements") or []:
                if isinstance(el, dict) and el.get("text"):
                    parts.append(str(el["text"]))
                    if str(el.get("type") or "action") == "action":
                        action_texts.append((sc_id, str(el["text"])))
            body = " ".join(parts)
            scene_texts.append((sc_id, heading, body))

            # If a scene heading is a dynamic scenic backdrop (e.g. "EXT. SPACE - SATURN - CONTINUOUS"), capture it directly
            if heading and classify_kind(heading) == "backdrop":
                h_clean = re.sub(r"^(?:INT\.?/EXT\.?|EXT\.?|INT\.?)\s*", "", heading, flags=re.IGNORECASE)
                h_clean = re.sub(r"\s*[-–—]\s*(?:DAY|NIGHT|CONTINUOUS|LATER|MORNING|EVENING|DAWN|DUSK|MOMENTS LATER)\s*$", "", h_clean, flags=re.IGNORECASE).strip()
                h_clean = re.sub(r"^(?:SPACE|DEEP SPACE|SKY)\s*[-–—:]\s*", "", h_clean, flags=re.IGNORECASE).strip()
                if h_clean and len(h_clean) >= 3:
                    _upsert(h_clean.title() if h_clean.isupper() else h_clean, "backdrop", scene_id=sc_id, source="script")

    # 3. Step 07 Story Beats (`adaptation/adaptation.json`)
    adapt = _read_json_dict(pd / "adaptation" / "adaptation.json")
    for idx, sc in enumerate(adapt.get("scenes") or [], start=1):
        if not isinstance(sc, dict):
            continue
        sc_id = str(sc.get("id") or f"S{idx:03d}").strip()
        loc_txt = str(sc.get("location") or "").strip()
        blob = f"{loc_txt} {sc.get('title') or ''} {sc.get('summary') or ''}"
        scene_texts.append((sc_id, loc_txt, blob))
        if loc_txt and classify_kind(loc_txt) == "backdrop":
            clean_loc = re.sub(r"^(?:SPACE|SKY)\s*[:\-]\s*", "", loc_txt, flags=re.IGNORECASE).strip() or loc_txt
            _upsert(clean_loc, "backdrop", scene_id=sc_id, source="script")

    # 4. Step 14 Shot List (`shots/shotlist.json`): explicit `props[]` arrays & scene headings
    sl = _read_json_dict(pd / "shots" / "shotlist.json")
    for idx, sc in enumerate(sl.get("scenes") or [], start=1):
        if not isinstance(sc, dict):
            continue
        sc_id = str(sc.get("id") or sc.get("scene") or f"S{idx:03d}").strip()
        heading = str(sc.get("heading") or "").strip()
        for sh in sc.get("shots") or []:
            if not isinstance(sh, dict):
                continue
            for p in sh.get("props") or []:
                pname = str(p or "").strip()
                if pname and len(pname) >= 2:
                    _upsert(pname, classify_kind(pname), scene_id=sc_id, source="shotlist")
            sh_blob = f"{heading} {sh.get('composition') or ''} {sh.get('action') or ''}"
            scene_texts.append((sc_id, heading, sh_blob))

    # 5. Match built-in dynamic prop & backdrop patterns across all script/beat/shot text
    for sc_id, _heading, body in scene_texts:
        if not body.strip():
            continue
        for cname, kind, pat, dprompt in _SCRIPT_PROP_PATTERNS:
            if re.search(pat, body, re.IGNORECASE):
                _upsert(cname, kind, prompt=dprompt, scene_id=sc_id, source="script")
        for cname, pat, dprompt in _SCRIPT_BACKDROP_PATTERNS:
            if re.search(pat, body, re.IGNORECASE):
                _upsert(cname, "backdrop", prompt=dprompt, scene_id=sc_id, source="script")

    # 5a. The story's own things that the script uses, as the story describes them (not one that is in the cast)
    cast_names = " ".join(str(c.get("name") or "") for c in cb.get("characters") or [] if isinstance(c, dict)).lower().split()
    for sp_name, look in story_props(pd, " ".join(t for _s, t in action_texts)):
        head = norm_item_key(sp_name).split(" ")[-1]
        if head in cast_names or any(norm_item_key(str(r.get("name") or "")).split(" ")[-1] == head for r in by_key.values()):
            continue
        named = _default_prompt_for(sp_name, "prop")
        shown = [sid for sid, t in action_texts if re.search(rf"(?i)\b{re.escape(head)}", t)]
        for i, sid in enumerate(dict.fromkeys(shown or [""])):
            _upsert(sp_name[:1].upper() + sp_name[1:], "prop", prompt=(f"{sp_name}: {look}. {named}" if look else named) if i == 0 else "", scene_id=sid, source="script")

    # 5b. Hero props the action lines name ("revealing a tiny brass key", "the pocket watch"), so Pull from Script finds
    #     them even when Step 09 was a Quick-Build with no props list. Existing items with the same object noun win.
    era = _story_era(pd)
    have_nouns = {norm_item_key(str(r.get("name") or "")).split(" ")[-1] for r in by_key.values() if r.get("kind") == "prop"}
    for hp_name, hp_scenes in extract_hero_props(action_texts):
        if norm_item_key(hp_name).split(" ")[-1] in have_nouns:
            for sid in hp_scenes:                    # same object already listed: just tag its scenes
                for r in by_key.values():
                    if norm_item_key(str(r.get("name") or "")).split(" ")[-1] == norm_item_key(hp_name).split(" ")[-1]:
                        if sid not in (r.get("scenes") or []):
                            r["scenes"] = list(r.get("scenes") or []) + [sid]
            continue
        base = _default_prompt_for(hp_name, "prop")
        prompt = f"{base}, period-accurate design matching the story's {era.split(',')[0].strip()}" if era else base
        for i, sid in enumerate(hp_scenes or [""]):
            _upsert(hp_name, "prop", prompt=prompt if i == 0 else "", scene_id=sid, source="script")

    # 6. Also tag scenes on any already-extracted items whose name appears in scene_texts
    for rec in by_key.values():
        nm = str(rec.get("name") or "").strip()
        short_nm = re.sub(r"\s*\([^)]*\)\s*", "", nm).strip()
        tok_pat = re.escape(short_nm) if len(short_nm) >= 3 else ""
        if not tok_pat:
            continue
        rx = re.compile(rf"\b{tok_pat}\b", re.IGNORECASE)
        sc_set = set(rec.get("scenes") or [])
        for sc_id, _heading, body in scene_texts:
            if rx.search(body):
                sc_set.add(sc_id)
        rec["scenes"] = sorted(sc_set)

    assign_record_ids(list(by_key.values()))

    # Sort backdrops & props cleanly (props first, then backdrops; alphabetical within kind while preserving explicit custom items)
    items_out = [_attach_urls(pd, slug, by_key[k]) for k in order if k in by_key]
    items_out.sort(key=lambda x: (0 if x["kind"] == "prop" else 1, str(x["name"]).lower()))

    doc = {
        "extracted": True,
        "deleted": sorted(deleted_keys),
        "items": [
            {
                "id": it["id"],
                "record_id": it.get("record_id", ""),
                "name": it["name"],
                "kind": it["kind"],
                "prompt": it["prompt"],
                "home_room": it.get("home_room", ""),
                "state": it.get("state", ""),
                "tier": it.get("tier", ""),
                "scenes": it.get("scenes", []),
                "source": it.get("source", "script"),
                "image": it.get("image", ""),
                "ref_image": it.get("ref_image", ""),
                "vision_engine": it.get("vision_engine", ""),
                "vision_synced_from": it.get("vision_synced_from", ""),
            }
            for it in items_out
        ],
    }
    pd.mkdir(parents=True, exist_ok=True)
    props_backdrops_path(pd).write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return {**_build_response(slug, items_out), "hidden": sorted(hidden.values(), key=str.lower)}


def _same_object(a: str, b: str) -> bool:
    """One key is a longer name of the other ("flat gray stone", "gray stone"). Both need two words: "stone" alone could
    be another stone."""
    x, y = a.split(), b.split()
    return min(len(x), len(y)) >= 2 and x[-1] == y[-1] and (set(x) <= set(y) or set(y) <= set(x))


def _build_response(slug: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    props_n = sum(1 for x in items if x.get("kind") == "prop")
    backdrops_n = sum(1 for x in items if x.get("kind") == "backdrop")
    with_img = sum(1 for x in items if x.get("image_url") or x.get("ref_url"))
    return {
        "status": "ok",
        "project": slug,
        "items": items,
        "counts": {
            "total": len(items),
            "props": props_n,
            "backdrops": backdrops_n,
            "with_images": with_img,
        },
    }


def load_props_backdrops(pd: Path, slug: str, *, auto_extract: bool = True) -> dict[str, Any]:
    """Load Step 10 Props & Backdrops (auto-extracting from script on first open if not yet initialized)."""
    p = props_backdrops_path(pd)
    doc = _read_json_dict(p)
    if auto_extract and (not p.is_file() or (not doc.get("extracted") and not doc.get("items"))):
        return extract_props_and_backdrops_from_script(pd, slug, merge_existing=True)

    raw_items_val = doc.get("items")
    raw_items: list[Any] = raw_items_val if isinstance(raw_items_val, list) else []
    items = [_attach_urls(pd, slug, it) for it in raw_items if isinstance(it, dict) and str(it.get("name") or "").strip()]
    if any(not it.get("record_id") for it in items):
        assign_record_ids(items)
        ids = {str(it.get("id")): it["record_id"] for it in items}
        for raw in raw_items:
            if isinstance(raw, dict) and str(raw.get("id") or "") in ids:
                raw["record_id"] = ids[str(raw.get("id"))]
        try:
            p.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return _build_response(slug, items)


@forward_on_approve(9)
def sync_item_prompt_to_continuity_and_keyframes(
    pd: Path,
    slug: str,
    name: str,
    prompt: str,
    *,
    kind: str = "prop",
    home_room: str = "",
    visual_source: str = "step07_props_backdrops",
) -> dict[str, Any]:
    """Propagate a prop or backdrop's prompt into Continuity Book and unlocked Step 18 keyframe prompts.
    The Continuity Book (Step 09, before this step) is left as it is."""
    import continuity_book
    from studio_app import keyframe_context, keyframe_store, step_numbers
    from studio_app.upstream_policy import may_write

    clean_name = str(name or "").strip()
    clean_prompt = str(prompt or "").strip()
    if not clean_name or not clean_prompt:
        return {"continuity_updated": False, "keyframes_updated": 0, "keyframes_skipped_locked": 0}

    target_k = norm_item_key(clean_name)
    short_nm = re.sub(r"\s*\([^)]*\)\s*", "", clean_name).strip()
    short_k = norm_item_key(short_nm) or target_k

    # 1. Continuity Book (`props[]` + matching `locations[]` for backdrops)
    cb_paths: list[Path] = []
    for cand in (continuity_book.continuity_file(pd), pd / f"{slug}.json", pd / "continuity.json"):
        if cand.is_file() and cand.resolve() not in {x.resolve() for x in cb_paths}:
            cb_paths.append(cand)
    held: dict[str, Any] = {}
    if not may_write(step_numbers.PROPS, step_numbers.CONTINUITY, held, f"{clean_name} in the continuity book", pd=pd):
        cb_paths = []

    cb_updated = False
    for cb_p in cb_paths:
        cb = _read_json_dict(cb_p)
        if not cb:
            continue
        props_list = cb.get("props")
        if not isinstance(props_list, list):
            props_list = []
        matched = False
        for pr in props_list:
            if not isinstance(pr, dict):
                continue
            pk = norm_item_key(str(pr.get("name") or ""))
            if pk and pk in (target_k, short_k):
                pr["token"] = clean_prompt
                pr["description"] = clean_prompt
                pr["kind"] = kind
                if home_room:
                    pr["home_room"] = home_room
                pr["visual_source"] = visual_source
                matched = True
        if not matched:
            entry: dict[str, Any] = {
                "name": clean_name,
                "kind": kind,
                "token": clean_prompt,
                "description": clean_prompt,
                "visual_source": visual_source,
            }
            if home_room:
                entry["home_room"] = home_room
            props_list.append(entry)
        cb["props"] = props_list

        # If this is a backdrop, also update any matching scenic entry in `locations[]`
        if kind == "backdrop" and isinstance(cb.get("locations"), list):
            for loc in cb["locations"]:
                if not isinstance(loc, dict):
                    continue
                lk = norm_item_key(str(loc.get("name") or ""))
                if lk and lk in (target_k, short_k):
                    loc["token"] = clean_prompt
                    loc["description"] = clean_prompt
                    loc["visual_source"] = visual_source

        cb_p.write_text(json.dumps(cb, indent=1, ensure_ascii=False), encoding="utf-8")
        cb_updated = True

    # 2. Rebuild unlocked Step 18 `keyframes_v2.json` prompts for any shot referencing this prop/backdrop
    keyframes_updated = 0
    keyframes_skipped_locked = 0
    sl_data = _read_json_dict(pd / "shots" / "shotlist.json")
    if sl_data and isinstance(sl_data.get("scenes"), list)             and may_write(step_numbers.PROPS, step_numbers.KEYFRAMES, held, f"{clean_name} in the keyframe prompts", pd=pd):
        meta_path = pd / "keyframes_v2.json"
        meta = _read_json_dict(meta_path)
        locked_ids = keyframe_store.kept(meta)  # locked, and the prompts you edited
        kf_changed: list[str] = []
        prompts: dict[str, Any] = dict(meta.get("prompts") or {})

        match_terms = [t for t in {clean_name.lower(), short_nm.lower()} if len(t) >= 3]
        match_res = [re.compile(rf"\b{re.escape(t)}\b", re.IGNORECASE) for t in match_terms]
        ctx = keyframe_context.load_keyframe_project_context(slug, pd)

        for sc in sl_data.get("scenes") or []:
            if not isinstance(sc, dict):
                continue
            sc_id = str(sc.get("id") or sc.get("scene") or "").strip()
            heading = str(sc.get("heading") or "")
            heading_hit = any(rx.search(heading) for rx in match_res)
            for idx, sh in enumerate(sc.get("shots") or [], start=1):
                if not isinstance(sh, dict):
                    continue
                sh_props = " ".join(str(p) for p in (sh.get("props") or []))
                sh_blob = f"{heading} {sh_props} {sh.get('composition') or ''} {sh.get('action') or ''} {sh.get('blocking') or ''}"
                if not heading_hit and not any(rx.search(sh_blob) for rx in match_res):
                    continue
                n = int(sh.get("n") or idx)
                sid = f"{sc_id}-{n:02d}"
                if sid in locked_ids:
                    keyframes_skipped_locked += 1
                    continue
                info = keyframe_context.build_shot_keyframe_info(sh, sc_id, heading, ctx)
                prompts[sid] = info["default_prompt"]
                kf_changed.append(sid)
                keyframes_updated += 1

        if keyframes_updated:
            meta["prompts"] = prompts
            keyframe_store.save(pd, meta, kf_changed)  # and each shot's prompt file

    return {
        "continuity_updated": cb_updated,
        "keyframes_updated": keyframes_updated,
        "keyframes_skipped_locked": keyframes_skipped_locked,
        "held_back": held.get("held_back", []),
        "deferred": held.get("deferred", []),
    }


def save_prop_backdrop_item(
    pd: Path,
    slug: str,
    *,
    name: str,
    kind: str = "prop",
    prompt: str = "",
    home_room: str = "",
    state: str = "",
    scenes: list[str] | None = None,
    item_id: str = "",
    delete: bool = False,
) -> dict[str, Any]:
    """Create, update, or delete one Step 10 Prop or Backdrop item."""
    p = props_backdrops_path(pd)
    doc = _read_json_dict(p)
    items: list[dict[str, Any]] = [dict(x) for x in (doc.get("items") or []) if isinstance(x, dict)]
    deleted_set = {norm_item_key(str(x)) for x in (doc.get("deleted") or []) if str(x).strip()}

    clean_name = str(name or "").strip()
    target_id = str(item_id or safe_item_slug(clean_name)).strip()
    target_k = norm_item_key(clean_name)

    if delete:
        kept: list[dict[str, Any]] = []
        for it in items:
            if str(it.get("id") or "") == target_id or (target_k and norm_item_key(str(it.get("name") or "")) == target_k):
                if target_k:
                    deleted_set.add(target_k)
                continue
            kept.append(it)
        doc["items"] = kept
        doc["deleted"] = sorted(deleted_set)
        doc["extracted"] = True
        pd.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
        return {
            "status": "ok",
            "deleted": clean_name or target_id,
            **load_props_backdrops(pd, slug, auto_extract=False),
        }

    resolved_kind = classify_kind(clean_name, kind)
    final_prompt = str(prompt or "").strip() or _default_prompt_for(clean_name, resolved_kind, home_room=home_room)
    if target_k in deleted_set:
        deleted_set.discard(target_k)

    found: dict[str, Any] | None = None
    for it in items:
        if str(it.get("id") or "") == target_id or (target_k and norm_item_key(str(it.get("name") or "")) == target_k):
            found = it
            break

    if found is None:
        found = {
            "id": target_id or safe_item_slug(clean_name),
            "name": clean_name,
            "kind": resolved_kind,
            "prompt": final_prompt,
            "home_room": home_room.strip(),
            "state": state.strip(),
            "scenes": sorted({str(s).strip() for s in (scenes or []) if str(s).strip()}),
            "source": "user",
            "image": "",
            "ref_image": "",
            "vision_engine": "",
            "vision_synced_from": "",
        }
        items.append(found)
    else:
        found["name"] = clean_name or found.get("name", "")
        found["kind"] = resolved_kind
        found["prompt"] = final_prompt
        if home_room is not None:
            found["home_room"] = home_room.strip()
        if state is not None:
            found["state"] = state.strip()
        if scenes is not None:
            found["scenes"] = sorted({str(s).strip() for s in scenes if str(s).strip()})

    assign_record_ids([it for it in items if isinstance(it, dict)])
    doc["items"] = items
    doc["deleted"] = sorted(deleted_set)
    doc["extracted"] = True
    pd.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")

    sync_res = sync_item_prompt_to_continuity_and_keyframes(
        pd,
        slug,
        str(found["name"]),
        final_prompt,
        kind=resolved_kind,
        home_room=str(found.get("home_room") or ""),
    )
    out = load_props_backdrops(pd, slug, auto_extract=False)
    out["item"] = _attach_urls(pd, slug, found)
    out["sync"] = sync_res
    return out


def update_item_assets(
    pd: Path,
    slug: str,
    *,
    name: str,
    kind: str = "prop",
    item_id: str = "",
    image_rel: str | None = None,
    ref_rel: str | None = None,
    prompt: str | None = None,
    vision_engine: str | None = None,
    vision_synced_from: str | None = None,
) -> dict[str, Any]:
    """Persist updated image/ref/prompt metadata for a Step 10 Prop or Backdrop item."""
    p = props_backdrops_path(pd)
    doc = _read_json_dict(p)
    items: list[dict[str, Any]] = [dict(x) for x in (doc.get("items") or []) if isinstance(x, dict)]
    clean_name = str(name or "").strip()
    target_id = str(item_id or safe_item_slug(clean_name)).strip()
    target_k = norm_item_key(clean_name)

    found: dict[str, Any] | None = None
    for it in items:
        if str(it.get("id") or "") == target_id or (target_k and norm_item_key(str(it.get("name") or "")) == target_k):
            found = it
            break

    if found is None:
        resolved_kind = classify_kind(clean_name, kind)
        found = {
            "id": target_id or safe_item_slug(clean_name),
            "name": clean_name,
            "kind": resolved_kind,
            "prompt": (prompt or "").strip() or _default_prompt_for(clean_name, resolved_kind),
            "home_room": "",
            "state": "",
            "scenes": [],
            "source": "user",
            "image": "",
            "ref_image": "",
            "vision_engine": "",
            "vision_synced_from": "",
        }
        items.append(found)

    if image_rel is not None:
        found["image"] = image_rel
    if ref_rel is not None:
        found["ref_image"] = ref_rel
    if prompt is not None and prompt.strip():
        found["prompt"] = prompt.strip()
    if vision_engine is not None:
        found["vision_engine"] = vision_engine
    if vision_synced_from is not None:
        found["vision_synced_from"] = vision_synced_from

    doc["items"] = items
    doc["extracted"] = True
    pd.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return _attach_urls(pd, slug, found)
