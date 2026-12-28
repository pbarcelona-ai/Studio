"""Shared Step 18 context, prompt builder, and turnaround reference resolver.

Ensures Step 18 (Storyboard Keyframes) accurately reflects all upstream steps:
- Step 09: Full character dossiers (`character_tokens.load_character`), cast reference
  photos, per-scene wardrobe states (`wardrobe_states.json`), and `cast_lock.json`.
- Step 02: Active visual style `positives`, `negatives`, `look`, and `hybrid_mode`
  from `global_params.json` and `character_types_registry`.
- Step 12: Character turnaround PNGs (`assets/turnarounds/*_sheet.png`, `*_front.png`,
  etc.) resolved via `character_identity` with outfit & variant awareness.
- Step 13: Set / location descriptions (continuity book + `sets_custom.json`, with
  article-normalized matching so `"the living room"` matches `"INT. LIVING ROOM - DAY"`),
  rendered set establishing images (`assets/sets/<safe>.png`), and continuity props.
- Step 14: Full shot cinematographic details (`type`, `lens_mm`, `height`, `angle`,
  `movement`, `composition`, `blocking`, `action`, `expression`, `lighting`, `props`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any
from studio_app import step_home, step_standards

log = logging.getLogger("studio.keyframe_context")

_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)
_SLUGLINE_PREFIX_RE = re.compile(r"^(?:int\.?/ext\.?|ext\.?/int\.?|int\.?|ext\.?)\s+", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_SPACE_BRIDGE_RE = re.compile(r"\b(?:starship\s+bridge|bridge|space|moon|mars|asteroid|saturn|titan|enceladus|mimas|earth\s+orbit|re-?entry|launch|homeward)\b", re.IGNORECASE)


def _plain_place(label: str) -> str:
    """A place for the picture prompt as plain scenery words: "HILLSIDE APIARY" -> "hillside apiary",
    "INT. FARMHOUSE KITCHEN - NIGHT" -> "interior farmhouse kitchen, night". A name in capitals is painted as a sign
    (Hollywood test: "HLSIDE APIARY" lettered on every beehive)."""
    t = str(label or "").strip()
    if not t:
        return ""
    t = re.sub(r"^(?:INT\.?/EXT\.?|EXT\.?/INT\.?|I/E\.?)\s+", "interior and exterior ", t, flags=re.I)
    t = re.sub(r"^INT\.?\s+", "interior ", t, flags=re.I)
    t = re.sub(r"^EXT\.?\s+", "exterior ", t, flags=re.I)
    t = re.sub(r"\s+-\s+", ", ", t)
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > 0.6 * len(letters):
        t = t.lower()
    return t


def _norm_key(text: str) -> str:
    """Normalize a location or prop name for fuzzy matching (strips leading articles & punctuation)."""
    s = str(text or "").strip().lower()
    s = _SLUGLINE_PREFIX_RE.sub("", s).strip()
    s = _LEADING_ARTICLE_RE.sub("", s).strip()
    return _NON_ALNUM_RE.sub(" ", s).strip()


def _scene_num(sid: str) -> int:
    digits = "".join(c for c in str(sid or "") if c.isdigit())
    return int(digits) if digits else 0


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        log.debug("failed reading %s: %s", path.name, e)
        return {}


def _merge_character_dossier_text(name: str, full_ch: dict[str, Any]) -> str:
    """Build a complete visual description from a full Step 11 character dossier.

    Mirrors `_v2_turnarounds` so bare name-only `visual_token` entries (e.g. `"mom"`)
    never hide the richer `description`, `clothing`, or `consistency_notes`.
    """
    clean_name = str(name or full_ch.get("name") or "").strip()
    vt = str(full_ch.get("visual_token") or full_ch.get("token") or "").strip()
    clothing = str(full_ch.get("clothing") or "").strip()
    desc = str(full_ch.get("description") or "").strip()
    notes = str(full_ch.get("consistency_notes") or "").strip()

    parts: list[str] = []
    # Skip bare name-only visual_token (e.g. "mom") whenever richer fields exist
    if vt and (vt.lower() != clean_name.lower() or not (desc or notes or clothing)):
        parts.append(vt)
    if clothing and clothing.lower() not in " ".join(parts).lower():
        parts.append(f"wearing {clothing}")
    for extra in (desc, notes):
        if not extra:
            continue
        joined_words = set(re.findall(r"[a-z0-9]+", " ".join(parts).lower()))
        extra_words = set(re.findall(r"[a-z0-9]+", extra.lower()))
        overlap = (len(joined_words & extra_words) / max(1, len(extra_words))) if joined_words else 0.0
        if overlap < 0.65:
            parts.append(extra)
    return ". ".join(p.rstrip(". ") for p in parts if p)


def _find_cast_ref_photo(pd: Path, full_ch: dict[str, Any]) -> Path | None:
    """Return the first valid Step 09 uploaded cast reference photo for a character, if any."""
    raw_refs = full_ch.get("ref_photos") or full_ch.get("reference_photos") or []
    if isinstance(raw_refs, str):
        raw_refs = [raw_refs]
    if not isinstance(raw_refs, list):
        return None
    for item in raw_refs:
        if isinstance(item, dict):
            cand = str(item.get("rel_book") or item.get("rel_path") or item.get("path") or "").strip()
        else:
            cand = str(item or "").strip()
        if not cand:
            continue
        p = Path(cand)
        if not p.is_absolute():
            p_book = pd / cand
            if p_book.is_file() and p_book.stat().st_size > 100:
                return p_book
            # Also try stripping leading projects/books/<slug>/
            p_repo = Path(cand)
            if p_repo.is_file() and p_repo.stat().st_size > 100:
                return p_repo
        elif p.is_file() and p.stat().st_size > 100:
            return p
    return None


def nickname_of(cast_key: str) -> str:
    """The first name a shot may use alone ("arthur" for "Arthur Penn"), or "". Titles and articles count only at the
    start: "Thief A" lost its "A", so "Thief" became Thief B's nickname and every "the thief" in a shot attached Thief
    B's face (a stranger in the vault). A one-letter or one-digit label ("Thief A") is the name itself."""
    toks = re.findall(r"[a-z0-9]+", str(cast_key or "").lower())
    while toks and toks[0] in ("the", "a", "an", "mr", "mrs", "ms", "miss", "dr", "agent", "captain", "officer", "sir"):
        toks = toks[1:]
    # a describing word is no first name: "The White Fox" gave "white", and "white snow" in a shot added a third
    # character (fox short: a red-haired girl next to the fox)
    if not toks or toks[0] in _DESCRIBING_WORDS:
        return ""
    return toks[0] if len(toks) >= 2 and len(toks[-1]) > 1 else ""


_DESCRIBING_WORDS = {
    "white", "black", "red", "grey", "gray", "silver", "golden", "gold", "brown", "blue", "green", "orange", "yellow",
    "pink", "purple", "rusty", "rusted", "old", "young", "little", "big", "small", "tiny", "tall", "short", "giant",
    "great", "glowing", "dark", "pale", "wild", "lone", "lonely", "last", "first", "second", "third", "mysterious",
    "meticulous", "angry", "kind", "brave", "wise", "garden", "wandering", "silent", "masked", "hooded", "lost",
}


def load_keyframe_project_context(slug: str, pd: Path) -> dict[str, Any]:
    """Load all upstream Steps 02–14 context for Step 18 keyframe prompts & rendering."""
    import character_identity
    import character_tokens
    import character_types_registry as ctr

    # --- Step 02: Style & Global Params ---
    gp = _read_json_dict(pd / "global_params.json")
    look = str(gp.get("look") or "pixar_3d").strip() or "pixar_3d"
    raw_hm = gp.get("hybrid_mode")
    hybrid_mode: dict[str, Any] = raw_hm if isinstance(raw_hm, dict) else {}
    style_rec = ctr.get_style(look) or {}
    # Prefer explicit Step 02 saved positives/negatives from global_params.json
    gp_pos = str(gp.get("positives") or "").strip()
    gp_neg = str(gp.get("negatives") or "").strip()
    style_prefix = gp_pos or str(style_rec.get("positives") or "").strip() or "cinematic 3D animated film still"
    style_negatives = gp_neg or str(style_rec.get("negatives") or "").strip()

    # --- Continuity Book (fallback characters, locations, props) ---
    cb: dict[str, Any] = {}
    for cb_file in (pd / f"{slug}.json", pd / "continuity.json"):
        if cb_file.is_file():
            cb = _read_json_dict(cb_file)
            if cb:
                break

    # --- Step 09: Characters (merge continuity -> cast_lock -> Step 09 full dossiers) ---
    cast_profiles: dict[str, dict[str, Any]] = {}

    def _upsert_char(
        name: str,
        token_text: str = "",
        *,
        prefer: bool = False,
        archetype: str = "",
        style_override: str = "",
        ref_photo: Path | None = None,
    ) -> None:
        clean = str(name or "").strip()
        if not clean:
            return
        k = clean.lower()
        # A picture shows only what can be seen: dossier notes ("Core motivation: …") in a token were drawn as words.
        t = step_standards.visual_only(str(token_text or "").strip()) or str(token_text or "").strip()
        if k not in cast_profiles:
            cast_profiles[k] = {
                "name": clean,
                "token": t,
                "archetype": archetype,
                "style_override": style_override,
                "ref_photo": ref_photo,
            }
        else:
            rec = cast_profiles[k]
            # Never overwrite a richer description with a bare name-only token like "mom"
            is_bare = t.lower() == k
            if t and ((not is_bare and (prefer or not rec["token"] or rec["token"].lower() == k)) or not rec["token"]):
                rec["token"] = t
            if archetype:
                rec["archetype"] = archetype
            if style_override:
                rec["style_override"] = style_override
            if ref_photo and not rec.get("ref_photo"):
                rec["ref_photo"] = ref_photo

    # Respect Step 11 cast deletions so removed characters are never resurrected from continuity.json
    removed_chars: set[str] = {
        str(x).strip().lower()
        for x in (_read_json_dict(step_home.data_file(pd, "cast_removed.json")).get("removed") or [])
        if str(x or "").strip()
    }
    import continuity_book as _cbk
    removed_chars |= _cbk.story_element_names(cb)          # a flock / a flower is not cast (see story_element_kind)

    # a cast record (cast_records): its look is built from its fields and nothing later replaces it (a Step 11
    # dossier rewrote the look of every keyframe); the script's other names for it ("GARDEN ROBOT") point at it
    record_keys: set[str] = set()
    for c in cb.get("characters") or []:
        if isinstance(c, dict) and c.get("name"):
            if str(c["name"]).strip().lower() in removed_chars:
                continue
            _upsert_char(str(c["name"]), str(c.get("token") or c.get("description") or ""))
            if isinstance(c.get("record"), dict) and not c.get("manual"):
                record_keys.add(str(c["name"]).strip().lower())
                cast_profiles[str(c["name"]).strip().lower()]["record"] = c["record"]
                cast_profiles[str(c["name"]).strip().lower()]["id"] = str(c.get("id") or "")

    # Scene-specific cast locks (cast_lock.json)
    cast_lock_scenes: dict[str, dict[str, str]] = {}
    cl_doc = _read_json_dict(pd / "cast_lock.json")
    for sc_k, sc_val in (cl_doc.get("scenes") or {}).items():
        if not isinstance(sc_val, dict):
            continue
        sc_chars = sc_val.get("characters") or {}
        if isinstance(sc_chars, dict):
            cast_lock_scenes[str(sc_k).upper()] = {
                str(cn).lower(): str(cv.get("token") or "").strip()
                for cn, cv in sc_chars.items()
                if isinstance(cv, dict) and str(cv.get("token") or "").strip()
            }

    # Always prefer full Step 11 character dossiers via load_character()
    try:
        for ch in character_tokens.list_characters(slug) or []:
            if not isinstance(ch, dict) or not ch.get("name"):
                continue
            cname = str(ch["name"]).strip()
            if cname.lower() in removed_chars:
                continue
            full_ch = character_tokens.load_character(slug, cname) or ch
            merged_desc = _merge_character_dossier_text(cname, full_ch)
            locked = cname.lower() in record_keys
            _upsert_char(
                cname,
                "" if locked else merged_desc,
                prefer=not locked,
                archetype=str(full_ch.get("archetype") or ""),
                style_override=str(full_ch.get("style_override") or ""),
                ref_photo=_find_cast_ref_photo(pd, full_ch),
            )
    except Exception as e:
        log.debug("character_tokens read failed in keyframe_context: %s", e)

    for c in cb.get("characters") or []:
        if isinstance(c, dict) and str(c.get("name") or "").strip().lower() in record_keys:
            for alias in c.get("aliases") or []:
                ak = re.sub(r"\s*\([^)]*\)", "", str(alias)).strip().lower()
                if ak and ak not in cast_profiles:
                    cast_profiles[ak] = cast_profiles[str(c["name"]).strip().lower()]

    # Step 09 wardrobe states per scene/location
    try:                                                   # one row per outfit, numbered by first scene, from Step 09
        import continuity_book as _cbw
        _cbw.write_scene_wardrobe(pd)
    except Exception as e:  # noqa: BLE001 - the file as it is still works
        log.debug("wardrobe rebuild failed: %s", e)
    wardrobe_states: dict[str, list[dict[str, Any]]] = {}
    raw_ws = _read_json_dict(step_home.data_file(pd, "wardrobe_states.json"))
    for k, v in raw_ws.items():
        if isinstance(v, list):
            wardrobe_states[str(k).lower()] = [x for x in v if isinstance(x, dict)]

    # --- Step 12: Identity overrides & known cast names ---
    identity_overrides = character_identity.load_identity_overrides(pd)
    known_names = [rec["name"] for rec in cast_profiles.values()]
    import cast_ids
    character_links = cast_ids.links(pd)                    # the forms the user linked in Step 11 ({} unless set)

    # Register unambiguous first-name aliases (e.g. "ARTHUR" <-> "ARTHUR PENN") so Step 18 auto-attaches
    # turnarounds and cast profiles whether the shot lists the full name or first name only.
    first_word_map: dict[str, list[str]] = {}
    for k_cp, rec_cp in list(cast_profiles.items()):
        # an article or title is no first name: "The Rusty Garden Robot" registered "the" as a cast alias
        # only at the start: "Thief A" lost its "A", so "Thief" became Thief B's nickname and every "the thief"
        # in a Thief A shot attached Thief B's face (a stranger in the vault)
        first = nickname_of(k_cp)
        if first:
            first_word_map.setdefault(first, []).append(k_cp)
    for first_tok, full_keys in first_word_map.items():
        if len(full_keys) == 1:
            full_k = full_keys[0]
            if first_tok not in cast_profiles:
                cast_profiles[first_tok] = cast_profiles[full_k]
                known_names.append(first_tok.title())
            else:
                # Merge richer token/ref_photo between "arthur" and "arthur penn"
                a_rec = cast_profiles[first_tok]
                f_rec = cast_profiles[full_k]
                if len(str(f_rec.get("token") or "")) > len(str(a_rec.get("token") or "")):
                    a_rec["token"] = f_rec["token"]
                elif len(str(a_rec.get("token") or "")) > len(str(f_rec.get("token") or "")):
                    f_rec["token"] = a_rec["token"]
                if f_rec.get("ref_photo") and not a_rec.get("ref_photo"):
                    a_rec["ref_photo"] = f_rec["ref_photo"]
                elif a_rec.get("ref_photo") and not f_rec.get("ref_photo"):
                    f_rec["ref_photo"] = a_rec["ref_photo"]

    # --- Step 13: Locations / Sets (continuity + sets_custom.json + assets/sets/*.png) ---
    deleted_set_keys: set[str] = set()
    for del_fname in ("sets_deleted.json", "sets_state.json"):
        del_doc = _read_json_dict(pd / del_fname)
        for x in (del_doc.get("deleted") or []):
            sx = str(x or "").strip().lower()
            if sx:
                deleted_set_keys.add(sx)

    locations: dict[str, dict[str, Any]] = {}
    for loc in cb.get("locations") or []:
        if isinstance(loc, dict) and loc.get("name"):
            lname = str(loc["name"]).strip()
            ltok = str(loc.get("token") or loc.get("description") or "").strip()
            nk = _norm_key(lname)
            if lname.lower() in deleted_set_keys:
                continue
            if nk and ltok:
                locations[nk] = {"name": lname, "token": ltok, "lighting": ""}

    raw_custom_sets = _read_json_dict(pd / "sets_custom.json")
    for k_cs, val in raw_custom_sets.items():
        if not isinstance(val, dict):
            continue
        lname = str(val.get("name") or k_cs).strip()
        desc = str(val.get("description") or val.get("token") or "").strip()
        light = str(val.get("lighting") or "").strip()
        nk = _norm_key(lname)
        if str(k_cs).strip().lower() in deleted_set_keys or lname.lower() in deleted_set_keys:
            continue
        if nk and (desc or light):
            prev = locations.get(nk) or {}
            locations[nk] = {
                "name": lname,
                "token": desc or prev.get("token", ""),
                "lighting": light or prev.get("lighting", ""),
            }

    # Index rendered Step 13 set plates (assets/sets/*.png), preferring newest pinned Baselines from sets_views.json!
    set_images: dict[str, Path] = {}
    sets_dir = pd / "assets" / "sets"
    if sets_dir.is_dir():
        for p in sorted(sets_dir.glob("*.png"), key=lambda x: x.stat().st_mtime):
            if p.stat().st_size <= 100:
                continue
            stem_low = p.stem.lower()
            if "__view_" in stem_low or stem_low.endswith("_baseline"):
                continue
            raw_label = stem_low.replace("_", " ").strip()
            if raw_label in deleted_set_keys:
                continue
            nk = _norm_key(raw_label)
            if nk:
                set_images[nk] = p

    raw_views_doc = _read_json_dict(pd / "sets_views.json")
    raw_vsets = raw_views_doc.get("sets") if isinstance(raw_views_doc.get("sets"), dict) else {}
    baseline_mtimes: dict[str, float] = {}
    if isinstance(raw_vsets, dict):
        for sk, sdata in raw_vsets.items():
            if not isinstance(sdata, dict):
                continue
            raw_name = str(sdata.get("name") or sk).strip().lower()
            if raw_name in deleted_set_keys or str(sk).strip().lower() in deleted_set_keys:
                continue
            nk = _norm_key(raw_name)
            if not nk:
                continue
            b_snap = str(sdata.get("baseline_snapshot") or "").strip()
            if b_snap:
                bp = pd / b_snap
                if bp.is_file() and bp.stat().st_size > 100:
                    # Pinned Baseline ALWAYS takes top priority; if duplicate set names collapse
                    # to the same key (e.g. "living room" vs "the living room"), prefer the NEWEST baseline.
                    bm = bp.stat().st_mtime
                    if nk not in baseline_mtimes or bm >= baseline_mtimes[nk]:
                        set_images[nk] = bp
                        baseline_mtimes[nk] = bm
                    continue
            if nk not in set_images:
                for vw in sdata.get("views") or []:
                    if not isinstance(vw, dict):
                        continue
                    crel = str(vw.get("converted_image") or "").strip()
                    if crel and (pd / crel).is_file() and (pd / crel).stat().st_size > 100:
                        set_images[nk] = pd / crel
                        break

    # --- Continuity Props & Step 10 Visual Props / Dynamic Backdrops ---
    props_map: dict[str, dict[str, str]] = {}
    for pr in cb.get("props") or []:
        if isinstance(pr, dict) and pr.get("name") and (pr.get("token") or pr.get("description")):
            pname = str(pr["name"]).strip()
            ptok = str(pr.get("token") or pr.get("description") or "").strip()
            nk = _norm_key(pname)
            if nk:
                props_map[nk] = {"name": pname, "token": ptok}

    prop_images: dict[str, dict[str, Any]] = {}
    pb_doc = _read_json_dict(pd / "props_backdrops.json")
    for it in pb_doc.get("items") or []:
        if not isinstance(it, dict):
            continue
        iname = str(it.get("name") or "").strip()
        if not iname:
            continue
        ikind = str(it.get("kind") or "prop").strip().lower()
        iprompt = str(it.get("prompt") or "").strip()
        nk = _norm_key(iname)
        short_nm = re.sub(r"\s*\([^)]*\)\s*", "", iname).strip()
        short_k = _norm_key(short_nm)
        if iprompt and nk:
            props_map[nk] = {"name": iname, "token": iprompt}
            if short_k and short_k not in props_map:
                props_map[short_k] = {"name": iname, "token": iprompt}
        img_rel = str(it.get("image") or "").strip()
        img_path = (pd / img_rel) if img_rel else None
        if img_path is None or not (img_path.is_file() and img_path.stat().st_size > 100):
            safe_id = str(it.get("id") or "").strip()
            cand = (pd / "assets" / "props" / f"{safe_id}.png") if safe_id else None
            img_path = cand if (cand and cand.is_file() and cand.stat().st_size > 100) else None
        if img_path is not None:
            entry = {"path": img_path, "name": iname, "kind": ikind, "prompt": iprompt}
            if nk:
                prop_images[nk] = entry
            if short_k and short_k not in prop_images:
                prop_images[short_k] = entry

    props_assets_dir = pd / "assets" / "props"
    if props_assets_dir.is_dir():
        for p in sorted(props_assets_dir.glob("*.png"), key=lambda x: x.stat().st_mtime):
            if p.stat().st_size <= 100:
                continue
            raw_lbl = p.stem.replace("_", " ").strip()
            nk = _norm_key(raw_lbl)
            if nk and nk not in prop_images:
                prop_images[nk] = {"path": p, "name": raw_lbl.title(), "kind": "prop", "prompt": ""}

    # Hero-prop continuity lock: a shot says "the watch" while the Step 10 plate is "Pocket Watch" (or "Brass Key" vs
    # "the key"). Also index each hero prop by its last word when no other prop or backdrop ends in the same word, so
    # the plate is attached to every shot that names the object, as cast turnarounds and set plates are.
    head_owner: dict[str, list[str]] = {}
    for k, ent in prop_images.items():
        words = k.split()
        if len(words) > 1 and str(ent.get("kind") or "prop") == "prop":
            head_owner.setdefault(words[-1], []).append(k)
    for head, owners in head_owner.items():
        uniq = {id(prop_images[o]) for o in owners}
        if len(head) >= 3 and len(uniq) == 1 and head not in prop_images:
            prop_images[head] = prop_images[owners[0]]
            if head not in props_map and owners[0] in props_map:
                props_map[head] = props_map[owners[0]]

    return {
        "slug": slug,
        "pd": pd,
        "look": look,
        "hybrid_mode": hybrid_mode,
        "style_prefix": style_prefix,
        "style_negatives": style_negatives,
        "cast_profiles": cast_profiles,
        "cast_lock_scenes": cast_lock_scenes,
        "wardrobe_states": wardrobe_states,
        "identity_overrides": identity_overrides,
        "character_links": character_links,
        "known_names": known_names,
        "locations": locations,
        "set_images": set_images,
        "set_plates_count": len(set_images),
        "props_map": props_map,
        "prop_images": prop_images,
        "aspect": _project_aspect(pd),
    }


def _project_aspect(pd: Path) -> str:
    """The film's aspect ratio (Step 06): a keyframe prompt restates it as a continuity lock."""
    import step_layout
    prod = _read_json_dict(step_layout.project_path(pd) / "production.json")
    aspect = str(prod.get("aspect") or "").strip()
    return aspect if re.match(r"^\d+(?:\.\d+)?:\d+(?:\.\d+)?$", aspect) else ""


def compute_scene_seed(slug: str, sc_id: str) -> int:
    """Deterministic positive 31-bit seed shared across shots in the same scene to stabilize room/lighting."""
    digest = hashlib.sha256(f"neon_scene_seed:{slug}:{sc_id}".encode()).digest()
    return (int.from_bytes(digest[:4], "big") % 1_999_999_000) + 100


def _strip_shared_prompt_boilerplate(prompt: str) -> str:
    """Remove shared style/location/character lock headers so prompt similarity measures shot-specific action/framing."""
    txt = str(prompt or "")
    # Cut LOCKED CHARACTERS tail
    txt = re.split(r"LOCKED CHARACTERS\b", txt, maxsplit=1, flags=re.IGNORECASE)[0]
    # Drop LOCKED LOCATION (...): <long set description> prefix if followed by shot blocking/action
    m_blk = re.search(r"\b(Blocking:|Action:|Expression:|Lighting:)\b", txt, re.IGNORECASE)
    m_loc = re.search(r"\bLOCKED LOCATION\b", txt, re.IGNORECASE)
    if m_loc and m_blk and m_blk.start() > m_loc.start():
        txt = txt[: m_loc.start()] + " " + txt[m_blk.start() :]
    return re.sub(r"\s+", " ", txt).strip().lower()


# Shot sizes by framing tier (bookkit.FRAMING_TIERS uses the same tiers): a change of tier is a cut in or out.
_FRAMING_TIER = {
    "EWS": 0, "ELS": 0, "WS": 0, "LS": 0,
    "MLS": 1, "MS": 1, "TWO": 1, "OTS": 1,
    "MCU": 2, "CU": 2,
    "ECU": 3, "INSERT": 3,
}


def is_framing_cut(cur_shot: dict[str, Any] | None, ref_shot: dict[str, Any] | None) -> bool:
    """True when the camera cuts in or out between two Step 14 shots: a cut to an INSERT, a change of framing tier
    (MLS -> CU, WS -> MS) or a focal-length jump of 15 mm or more. Reverse or height changes at the same framing are not."""
    if not (isinstance(cur_shot, dict) and isinstance(ref_shot, dict)):
        return False
    c_type = str(cur_shot.get("type") or "").strip().upper()
    r_type = str(ref_shot.get("type") or "").strip().upper()
    if c_type == "INSERT" and r_type != "INSERT":
        return True
    c_tier, r_tier = _FRAMING_TIER.get(c_type), _FRAMING_TIER.get(r_type)
    if c_tier is not None and r_tier is not None and c_tier != r_tier:
        return True
    try:
        c_lens, r_lens = int(cur_shot.get("lens_mm") or 0), int(ref_shot.get("lens_mm") or 0)
    except (TypeError, ValueError):
        return False
    return bool(c_lens and r_lens and abs(c_lens - r_lens) >= 15)


def detect_camera_continuity(
    cur_shot: dict[str, Any] | None,
    ref_shot: dict[str, Any] | None,
    cur_prompt: str,
    ref_prompt: str,
) -> tuple[str, float | None]:
    """Classify shot-to-shot continuity using Step 14 camera metadata + shot-specific prompt similarity.

    Returns ``(mode, recommended_init_strength)`` where mode is:
    - ``"same_angle"`` -> strong img2img lock (``0.45``) preserving room/camera geometry
    - ``"incremental"`` -> moderate continuity reference preserving palette & layout
    - ``"scene_cut"`` -> fresh composition using ``-r`` references only (``None``)
    """
    import difflib

    if isinstance(cur_shot, dict) and isinstance(ref_shot, dict):
        c_blob = f"{cur_shot.get('composition', '')} {cur_shot.get('blocking', '')} {cur_shot.get('action', '')}".strip().lower()
        r_blob = f"{ref_shot.get('composition', '')} {ref_shot.get('blocking', '')} {ref_shot.get('action', '')}".strip().lower()
        sim = difflib.SequenceMatcher(None, r_blob, c_blob).ratio() if (c_blob and r_blob) else 0.5
    else:
        c_clean = _strip_shared_prompt_boilerplate(cur_prompt)
        r_clean = _strip_shared_prompt_boilerplate(ref_prompt)
        sim = difflib.SequenceMatcher(None, r_clean, c_clean).ratio() if (c_clean and r_clean) else 0.5

    if isinstance(cur_shot, dict) and isinstance(ref_shot, dict):
        c_type = str(cur_shot.get("type") or "").strip().upper()
        r_type = str(ref_shot.get("type") or "").strip().upper()
        c_lens = int(cur_shot.get("lens_mm") or 0)
        r_lens = int(ref_shot.get("lens_mm") or 0)
        c_height = str(cur_shot.get("height") or "eye").strip().lower()
        r_height = str(ref_shot.get("height") or "eye").strip().lower()
        c_angle = _norm_key(str(cur_shot.get("angle") or ""))
        r_angle = _norm_key(str(ref_shot.get("angle") or ""))

        # Explicit reverse angle / opposing side cues always count as a camera cut
        combined_angles = f"{c_angle} {r_angle}"
        if "reverse" in c_angle or ("behind" in c_angle) != ("behind" in r_angle):
            return "scene_cut", None

        # Framing-scale jump (e.g. MLS -> CU / ECU / LS, MS -> WS, WS -> CU) or focal-length jump >= 15mm
        # is ALWAYS a real camera cut: drop previous-frame img2img conditioning so the camera actually cuts in/out!
        if is_framing_cut(cur_shot, ref_shot):
            return "scene_cut", None

        lens_close = bool(c_lens and r_lens and abs(c_lens - r_lens) <= 10)
        same_type = bool(c_type and r_type and c_type == r_type)
        same_height = c_height == r_height
        angle_similar = (
            (not c_angle and not r_angle)
            or (c_angle == r_angle)
            or (
                bool(c_angle and r_angle)
                and difflib.SequenceMatcher(None, c_angle, r_angle).ratio() >= 0.65
            )
        )
        # Continuing the same camera move (e.g. matching rightward truck/pan) or locked same angle
        if same_type and lens_close and same_height and angle_similar:
            return "same_angle", 0.45
        if (same_type or lens_close) and same_height and (angle_similar or sim >= 0.50):
            return "incremental", 0.62
        if "reverse" in combined_angles:
            return "scene_cut", None

    if sim >= 0.65:
        return "same_angle", 0.45
    if sim >= 0.50:
        return "incremental", 0.62
    return "scene_cut", None


# Exact camera move strings expected by ComfyUI `apps/angles` (Qwen-Image-Edit Multiple Angles LoRA)
ANGLES_CAMERA_MOVES: dict[str, tuple[str, str]] = {
    "rotate_left_45": ("Rotate 45° left", "\u5c06\u955c\u5934\u5411\u5de6\u65cb\u8f6c45\u5ea6 Rotate the camera 45 degrees to the left."),
    "rotate_right_45": ("Rotate 45° right", "\u5c06\u955c\u5934\u5411\u53f3\u65cb\u8f6c45\u5ea6 Rotate the camera 45 degrees to the right."),
    "move_forward": ("Move forward (closer)", "\u5c06\u955c\u5934\u5411\u524d\u79fb\u52a8 Move the camera forward."),
    "move_back": ("Move back (wider)", "\u5c06\u955c\u5934\u5411\u540e\u79fb\u52a8 Move the camera backward."),
    "move_left": ("Move left", "\u5c06\u955c\u5934\u5411\u5de6\u79fb\u52a8 Move the camera left."),
    "move_right": ("Move right", "\u5c06\u955c\u5934\u5411\u53f3\u79fb\u52a8 Move the camera right."),
    "move_up": ("Move up", "\u5c06\u955c\u5934\u5411\u4e0a\u79fb\u52a8 Move the camera up."),
    "move_down": ("Move down", "\u5c06\u955c\u5934\u5411\u4e0b\u79fb\u52a8 Move the camera down."),
    "top_down": ("Top-down view", "\u5c06\u955c\u5934\u8f6c\u4e3a\u4fef\u89c6 Turn the camera to a top-down view."),
    "low_angle": ("Low angle", "\u5c06\u955c\u5934\u8f6c\u4e3a\u4ef0\u89c6 Turn the camera to a low-angle view looking up."),
}


def map_shot_to_angles_move(
    cur_shot: dict[str, Any] | None,
    ref_shot: dict[str, Any] | None = None,
    prompt: str = "",
) -> str:
    """Map Step 14 camera specs to the closest ComfyUI `apps/angles` Qwen-Image-Edit camera move string."""
    angle_txt = (
        f"{(cur_shot or {}).get('height', '')} {(cur_shot or {}).get('angle', '')} "
        f"{(cur_shot or {}).get('movement', '')} {prompt[:160]}"
    ).lower()
    if any(k in angle_txt for k in ("top-down", "top down", "overhead", "bird's-eye", "birds eye", "directly above")):
        return ANGLES_CAMERA_MOVES["top_down"][1]
    if any(k in angle_txt for k in ("low angle", "low-angle", "floor-level", "floor level", "looking up")) or str((cur_shot or {}).get("height") or "").lower() == "low":
        return ANGLES_CAMERA_MOVES["low_angle"][1]
    if any(k in angle_txt for k in ("frame left", "camera-left", "camera left", "from left")):
        return ANGLES_CAMERA_MOVES["rotate_left_45"][1]
    if any(k in angle_txt for k in ("frame right", "camera-right", "camera right", "from right")):
        return ANGLES_CAMERA_MOVES["rotate_right_45"][1]

    c_type = str((cur_shot or {}).get("type") or "").upper()
    r_type = str((ref_shot or {}).get("type") or "").upper()
    tight = {"ECU", "CU", "MCU", "INSERT"}
    wide = {"EWS", "WS", "MLS"}
    if c_type in tight and (not r_type or r_type in wide or r_type == "MS"):
        return ANGLES_CAMERA_MOVES["move_forward"][1]
    if c_type in wide and r_type in tight:
        return ANGLES_CAMERA_MOVES["move_back"][1]
    if "push in" in angle_txt or "dolly in" in angle_txt:
        return ANGLES_CAMERA_MOVES["move_forward"][1]
    if "pull out" in angle_txt or "pull back" in angle_txt:
        return ANGLES_CAMERA_MOVES["move_back"][1]
    return ""


def match_wardrobe_state(
    ctx: dict[str, Any],
    char_name: str,
    sc_id: str,
    heading_text: str,
) -> tuple[str, str]:
    """Return `(wardrobe_text, outfit_id)` matching a character in this scene/location."""
    states = ctx["wardrobe_states"].get(char_name.lower()) or []
    if not states:
        return "", ""
    sn = _scene_num(sc_id)
    low_h = heading_text.lower()
    for idx, st in enumerate(states, start=1):
        w = str(st.get("wardrobe") or "").strip()
        if not w:
            continue
        oid = f"outfit{idx}"
        sc_spec = str(st.get("scenes") or "").strip()
        loc_spec = str(st.get("location") or "").strip().lower()
        if sc_spec and sn > 0:
            matched = False
            for part in sc_spec.replace(" ", "").split(","):
                if "-" in part:
                    a, b = part.split("-", 1)
                    na, nb = _scene_num(a), _scene_num(b)
                    if na and nb and na <= sn <= nb:
                        matched = True
                        break
                elif _scene_num(part) == sn:
                    matched = True
                    break
            if matched:
                if w.lower() == "no clothing or accessories":     # cast_records.NO_OUTFIT: its picture, no words
                    return "", oid
                loc_lbl = str(st.get("location") or "").strip()
                return (f"{w} (in {loc_lbl})" if loc_lbl else w), oid
        if loc_spec and loc_spec in low_h:
            return ("" if w.lower() == "no clothing or accessories" else w), oid
    return "", ""


def picked_set(ctx: dict[str, Any], sh: dict[str, Any] | None) -> str:
    """The set the user gave this shot in Step 18 (its key in ctx["set_images"]); "" for the set of the scene heading,
    also when the picked set has no picture any more."""
    key = _norm_key(str((sh or {}).get("set_name") or ""))
    return key if key in (ctx.get("set_images") or {}) else ""


def set_label(ctx: dict[str, Any], key: str) -> str:
    return str(((ctx.get("locations") or {}).get(key) or {}).get("name") or key)


def shot_heading(ctx: dict[str, Any], heading: str, sh: dict[str, Any] | None) -> str:
    """The scene heading with the shot's own set in it: "INT. LIVING ROOM - DAY" -> "INT. KITCHEN - DAY"."""
    key = picked_set(ctx, sh)
    if not key:
        return heading
    prefix = _SLUGLINE_PREFIX_RE.match(heading.strip())
    _place, dash, when = heading.partition(" - ")
    return f"{prefix.group(0).strip() + ' ' if prefix else ''}{set_label(ctx, key).upper()}{dash}{when}"


def match_location_context(ctx: dict[str, Any], heading_text: str,
                           sh: dict[str, Any] | None = None) -> tuple[str, Path | None, list[str]]:
    """Match a scene heading against Step 13 / continuity locations and rendered set images.

    Strips leading `"the "`/`"a "`/`"INT."`/`"EXT."` so `"the living room"` matches
    `"INT. LIVING ROOM - DAY"` and `"the starship bridge"` + `"the Moon flyby"` both
    match `"INT. STARSHIP BRIDGE - MOON FLYBY"`. The set the user picked for the shot `sh` goes before the heading.
    """
    key = picked_set(ctx, sh)
    if key:
        rec = (ctx.get("locations") or {}).get(key) or {}
        return str(rec.get("token") or "").strip(), ctx["set_images"][key], [set_label(ctx, key)]
    norm_h = _norm_key(heading_text)
    if not norm_h:
        return "", None, []

    locations: dict[str, dict[str, Any]] = ctx["locations"]
    matched_entries: list[tuple[int, str, dict[str, Any]]] = []
    # Match longest keys first; match on word boundaries so "mars" doesn't match "marsh"
    for nk, rec in sorted(locations.items(), key=lambda kv: -len(kv[0])):
        if not nk or len(nk) < 3:
            continue
        if re.search(rf"\b{re.escape(nk)}\b", norm_h):
            # Position in heading preserves primary location before secondary viewscreen location
            pos = norm_h.find(nk)
            matched_entries.append((pos, nk, rec))

    matched_entries.sort(key=lambda t: (t[0], -len(t[1])))

    # Deduplicate overlapping substrings (e.g. if both "starship bridge" and "bridge" matched)
    kept: list[tuple[str, dict[str, Any]]] = []
    for _pos, nk, rec in matched_entries:
        if any(nk in prev_nk for prev_nk, _ in kept):
            continue
        kept.append((nk, rec))

    loc_bits: list[str] = []
    matched_names: list[str] = []
    set_img: Path | None = None
    for nk, rec in kept[:2]:
        tok = str(rec.get("token") or "").strip()
        if tok:
            loc_bits.append(tok)
            matched_names.append(str(rec.get("name") or nk))
        if set_img is None and nk in ctx["set_images"]:
            set_img = ctx["set_images"][nk]

    # Also check set_images directly even if no text token matched
    if set_img is None:
        for nk, img_p in sorted(ctx["set_images"].items(), key=lambda kv: -len(kv[0])):
            if len(nk) >= 3 and re.search(rf"\b{re.escape(nk)}\b", norm_h):
                set_img = img_p
                break

    return "; ".join(loc_bits), set_img, matched_names


def match_props_tokens(ctx: dict[str, Any], shot_props: list[str]) -> list[str]:
    """Resolve shotlist prop names against Step 13 / continuity locked prop tokens."""
    props_map: dict[str, dict[str, str]] = ctx["props_map"]
    if not props_map or not shot_props:
        return []
    matched: list[str] = []
    seen_keys: set[str] = set()
    for raw_p in shot_props:
        np = _norm_key(str(raw_p))
        if not np:
            continue
        # Direct match or substring match on normalized prop name
        best_k = ""
        if np in props_map:
            best_k = np
        else:
            for pk in sorted(props_map.keys(), key=len, reverse=True):
                if len(pk) >= 4 and (pk in np or np in pk):
                    best_k = pk
                    break
        if best_k and best_k not in seen_keys:
            seen_keys.add(best_k)
            cleaned = named_prop_token(str(props_map[best_k].get("name") or raw_p), clean_prop_token(props_map[best_k]["token"], ctx))
            if cleaned:
                matched.append(cleaned)
        if len(matched) >= 3:
            break
    return matched


# Step 10 prop-sheet framing: the prop's own reference image is drawn isolated on white paper. In a scene keyframe
# "against a stark, flat, pure-white ... background" turned the whole shot white (S003-03).
_PROP_BACKGROUND_RE = re.compile(r"\b(?:set\s+)?(?:against|on)\s+an?\s+[^.;]*?\bbackground\b", re.IGNORECASE)
# Comma clauses that describe the isolated asset sheet, not the object.
_PROP_SHEET_CLAUSE_RE = re.compile(
    r"\bbackground\b|\bisolated\b|style-matched|watermark|illustration paper|\bno (?:people|hands|text)\b|"
    r"\bproduct shot\b|\bcentered composition\b|^clear$|^natural$|^tense$|\bground only\b",
    re.IGNORECASE,
)


def named_prop_token(name: str, token: str) -> str:
    """The prop's look with its name in it: "The last living flower on the rooftop" (the Sunflower) was drawn as a pink
    daisy in the robot short's close-ups. The token is kept; the name leads when the token does not say it."""
    tok = str(token or "").strip()
    nm = re.sub(r"^(?:the|a|an)\s+", "", re.sub(r"\s*\([^)]*\)", "", str(name or "")).strip(), flags=re.I)
    if not tok or not nm:
        return tok
    head = (re.findall(r"[a-z]+", nm.lower()) or [""])[-1]
    if head and re.search(rf"(?i)\b{re.escape(head)}", tok):
        return tok
    return f"{nm[0].upper()}{nm[1:]}: {tok}"


def clean_prop_token(token: str, ctx: dict[str, Any]) -> str:
    """A Step 10 prop token minus the style prefix and the isolated-on-white asset-sheet framing."""
    txt = _PROP_BACKGROUND_RE.sub(" ", clean_character_token(token, ctx))
    clauses = [c.strip() for c in re.split(r",", txt)]
    kept = [c for c in clauses if c and not _PROP_SHEET_CLAUSE_RE.search(c)]
    return re.sub(r"\s{2,}", " ", ", ".join(kept)).strip(" ,.;")


# Sentences that narrate change across the shot rather than describe one instant.
_OVER_TIME_SENTENCE_RE = re.compile(
    r"^(?:over the (?:shot|course|next)|over time|gradually|eventually|finally|as the shot|by the end|then)\b",
    re.IGNORECASE,
)
# A later stage joined onto the first one: ", then ...", "and then ...", "before ...", "until ...".
_LATER_STAGE_RE = re.compile(r"(?:,\s*|\s+)(?:and\s+)?(?:then|before|until|which then)\b[^.;]*", re.IGNORECASE)
# Comic action effects a shot may ask for on purpose.
_EFFECTS_RE = re.compile(r"\b(?:speed lines?|motion lines?|action lines?|impact (?:star|burst|lines?)|burst lines?)\b", re.IGNORECASE)


# Shot types that show a part of a character, not all of it.
_PART_SHOTS = {"INSERT", "ECU", "XCU", "ECS", "EXTREME CLOSE-UP", "DETAIL"}


def absent_characters(ctx: dict[str, Any], present: list[str]) -> list[str]:
    """The story's characters that are not in this shot (`present`: in it, on screen or as a shadow / voice). "FOX"
    is present when "RED FOX" is (one is part of the other's name)."""
    here = [p.lower().strip() for p in present if str(p).strip()]
    out = []
    for n in ctx.get("known_names") or []:
        low = str(n or "").lower().strip()
        if len(low) < 3 or "offstage" in low:
            continue
        if any(low == h or low in h.split() or h in low.split() or h.endswith(" " + low) or low.endswith(" " + h)
               for h in here):
            continue
        out.append(str(n))
    return out


def still_moment(text: str) -> str:
    """The first instant of a Step 14 description: drop later stages and over-time sentences."""
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", str(text or "").strip()):
        s = sent.strip()
        if not s or _OVER_TIME_SENTENCE_RE.match(s):
            continue
        s = _LATER_STAGE_RE.sub("", s).strip()
        if s and s[-1] not in ".!?":
            s += "."
        if s and len(s) > 2:
            out.append(s)
    return " ".join(out)


# Step 14 cast entries annotated as not physically on screen ("BLACK PANTHER (shadow only)", "MOM (O.S.)").
_NOT_ON_SCREEN_RE = re.compile(
    r"^(?P<name>.+?)\s*\(\s*(?P<how>shadow(?: only)?|silhouette only|off[- ]?screen|offstage|o\.?s\.?|v\.?o\.?|"
    r"voice(?: only)?|unseen|heard only)\s*\)\s*$",
    re.IGNORECASE,
)


def offscreen_shot_characters(sh: dict[str, Any] | None) -> list[tuple[str, str]]:
    """`(base name, how)` for each Step 14 cast entry that is present only as a shadow, voice or off screen."""
    out: list[tuple[str, str]] = []
    for c in (sh or {}).get("characters") or []:
        m = _NOT_ON_SCREEN_RE.match(str(c).strip())
        if m:
            out.append((m.group("name").strip(), m.group("how").strip().lower()))
    return out


# What hands are made of in a stylised look: said positively whenever a shot shows hands, or a close-up draws
# photographic human hands into a clay or felt film.
_HAND_MATERIAL = {
    "claymation": "Every hand and finger is sculpted from the same plasticine clay as the figures: smooth, simplified, "
                  "slightly chunky clay fingers with soft sculpted creases",
    "felt": "Every hand and finger is needle-felted wool like the figures: soft, rounded, simplified felt fingers",
    "pixar_3d": "Every hand and finger is a stylized 3D animated hand like the figures: smooth, simplified, appealing shapes",
    "anime": "Every hand and finger is drawn in the same 2D cel-shaded anime line art as the figures",
    "midcentury_2d": "Every hand and finger is drawn in the same flat 2D cartoon style as the figures, simple shapes",
    "lego": "Every hand is a C-shaped plastic minifigure hand like the figures",
}


def resolve_shot_characters(
    sh: dict[str, Any],
    sc_id: str,
    heading: str,
    ctx: dict[str, Any],
) -> list[str]:
    """Resolve shot characters to the most accurate Step 11/12 cast variant for this scene.

    A shot that names a character with several state names ("SAM" with a "SAM (CRAYON-MARKED)" in the cast) gets the one its
    words describe; characters linked in Step 11 come in the form their scene names (scene_forms).
    """
    import character_identity

    sh = scene_forms(sh, sc_id, ctx)[0]
    # Only characters seen on screen: a "(shadow only)" / "(O.S.)" entry got its full turnaround and description, and
    # the model drew it in full (S007-01 fused the panther onto the fox).
    # "THE GIRL (hand only)" / "WHITE FOX (distant glow)": a framing note, not a name (the fox short made a new face
    # crop for "the girl (hand only)" and gave the distant fox no reference picture)
    raw_chars = [
        re.sub(r"\s*\([^)]*\)", "", str(c)).strip() or str(c).strip() for c in (sh.get("characters") or [])
        if str(c).strip() and not _NOT_ON_SCREEN_RE.match(str(c).strip())
    ]
    if not raw_chars:
        return []

    cast_profiles: dict[str, dict[str, Any]] = ctx["cast_profiles"]
    if sh.get("cast_by_user"):                   # picked on the Step 18 card: exactly these
        return list(dict.fromkeys(str((cast_profiles.get(c.lower()) or {}).get("name") or c) for c in raw_chars))
    known_names: list[str] = ctx["known_names"]
    overrides: dict[str, str] = ctx["identity_overrides"]

    shot_text = " ".join(
        str(sh.get(k) or "") for k in ("composition", "blocking", "action", "expression")
    ).lower()
    is_bridge = bool(_SPACE_BRIDGE_RE.search(heading))

    # Build map of canonical_key -> list of cast profile names (variants): the same character's bracket and state
    # names. A titled character ("CAPTAIN SAM") is another one: only a link the user set makes the two forms of one
    # character, and scene_forms (above) has then already picked the scene's.
    canon_variants: dict[str, list[str]] = {}
    all_names = [rec["name"] for rec in cast_profiles.values()]
    for cn in all_names:
        ck = character_identity.canonical_character_key(cn, known_names=known_names, overrides=overrides)
        if cn not in canon_variants.setdefault(ck, []):
            canon_variants[ck].append(cn)
    if not (ctx.get("_scene_plans") or {}).get(sc_id):         # no screenplay scene to say which form: the shot's words do
        linked: dict[str, list[str]] = ctx.get("character_links") or {}
        for cn in all_names:
            ck = character_identity.canonical_character_key(cn, known_names=known_names, overrides=overrides)
            canon_variants[ck] += [o for o in linked.get(cn.lower()) or []
                                   if o not in canon_variants[ck] and character_identity.is_titled_form(o, cn)]

    resolved: list[str] = []
    seen_lower: set[str] = set()
    raw_lowers = {c.lower() for c in raw_chars}

    for c in raw_chars:
        if c.lower() not in cast_profiles:
            # "ROBOT" in the shot list for "The Rusty Garden Robot" in the cast: the one cast name holding all its
            # words. Unmatched, the robot had no look token and no reference in any keyframe and was redesigned in
            # every shot (Hollywood test, robot short).
            want = set(re.findall(r"[a-z0-9']+", c.lower())) - {"the", "a", "an"}
            cands = {rec["name"] for rec in cast_profiles.values()       # a set: aliases share one record
                     if want and want <= set(re.findall(r"[a-z0-9']+", str(rec.get("name") or "").lower()))}
            if len(cands) == 1:
                c = next(iter(cands))
        chosen = c
        ck = character_identity.canonical_character_key(c, known_names=known_names, overrides=overrides)
        variants = canon_variants.get(ck) or []

        # Only consider promoting when `c` is the bare/base name (slug == canonical key)
        # and another variant of the same canonical character exists in the cast.
        if character_identity.safe_char_slug(c) == ck and len(variants) > 1:
            # Explicit variant name mentioned in shot text (e.g. "captain tommy", "first officer judah")
            best_var = ""
            for v in variants:
                vl = v.lower()
                if vl == c.lower():
                    continue
                if vl in raw_lowers:
                    # Both base & variant explicitly listed (e.g. transformation shot S007-03); keep as-is
                    best_var = ""
                    break
                if re.search(rf"\b{re.escape(vl)}\b", shot_text):
                    best_var = v
                    break

            if not best_var:
                # Check for crayon-marked / state parenthetical variants explicitly described in shot
                for v in variants:
                    vl = v.lower()
                    if vl == c.lower() or vl in raw_lowers:
                        continue
                    if "crayon" in vl and "crayon" in shot_text and "no crayon" not in shot_text:
                        best_var = v
                        break

            if not best_var and is_bridge:
                # On the starship bridge, promote to uniformed space rank variant (Captain / First Officer)
                # UNLESS the shot explicitly describes their home outfit (e.g. "still in his solid brown t-shirt").
                base_tok = str((cast_profiles.get(c.lower()) or {}).get("token") or "").lower()
                home_cues = ("still in", "brown t-shirt", "t-shirt", "blue jeans", "white socks")
                staying_home = any(hc in shot_text for hc in home_cues)
                if not staying_home:
                    for v in variants:
                        vl = v.lower()
                        if vl == c.lower() or vl in raw_lowers:
                            continue
                        if any(rank in vl for rank in ("captain", "first officer", "commander", "pilot", "astronaut")):
                            # Extra check: if shot mentions variant clothing or we're on bridge, promote
                            v_tok = str((cast_profiles.get(vl) or {}).get("token") or "").lower()
                            if v_tok != base_tok:
                                best_var = v
                                break
            if best_var:
                chosen = best_var

        if chosen.lower() not in seen_lower:
            seen_lower.add(chosen.lower())
            resolved.append(chosen)

    # a character the shot keeps out of frame gets no reference picture: the fox short's opening said "Girl not yet
    # visible; her red coat hem is just visible at the bottom edge", and the attached girl was drawn anyway
    return [c for c in resolved if not offscreen_in_shot(sh, c)]


_OFF_FRAME = r"(?:not\s+(?:yet\s+)?(?:visible|seen|in\s+(?:the\s+)?frame)|(?:mostly\s+|fully\s+)?off[- ]?(?:frame|screen)|out\s+of\s+(?:the\s+)?frame|unseen)"


def offscreen_in_shot(sh: dict[str, Any] | None, name: str) -> bool:
    """The shot's own words keep this character out of the picture ("Girl not yet visible", "the off-frame girl",
    "Thief B is off-screen"), and its action never brings them in."""
    sh = sh or {}
    text = " ".join(str(sh.get(k) or "") for k in ("composition", "blocking", "action")).lower()
    words = [w for w in re.findall(r"[a-z0-9']+", str(name or "").lower()) if w not in ("the", "a", "an")]
    if not text or not words:
        return False
    ref = "|".join(re.escape(w) for w in {words[-1], " ".join(words)})
    pron = r"(?:she|he|they)"
    hit = re.search(rf"\b(?:{ref})\b[^.;]{{0,30}}?\b{_OFF_FRAME}|\b{_OFF_FRAME}\s+(?:the\s+)?(?:{ref})\b", text)
    if not hit:
        return False
    # comes into the shot later ("enters frame", "steps into view")
    return not re.search(rf"\b(?:{ref}|{pron})\s+(?:then\s+|finally\s+|slowly\s+)?(?:enters?|steps?\s+into|comes?\s+into|"
                         rf"appears?|walks?\s+into)\b", text)


# Step 12 character-sheet framing that the Step 11 token carries but a scene keyframe must not inherit
# (a studio backdrop, a centered sheet view and a fixed lens all contradict the shot's own set and camera).
_SHEET_ONLY_PHRASES = re.compile(
    r"\b(?:clean neutral studio backdrop|centered character sheet view|even soft key(?: light)? \+ rim light|"
    r"authentic to character|no held props|no background clutter|no text|"
    r"cinematic live-action film still|\d+mm anamorphic lens|natural film grain|practical lighting|shallow depth of field)\b",
    re.IGNORECASE,
)

# Words that mark a character as a person (anything else is drawn as the creature or object it is).
_HUMAN_WORDS = re.compile(
    r"\b(?:boy|girl|man|woman|men|women|child|kid|toddler|teen|person|mom|dad|mother|father|"
    r"grandma|grandpa|shirt|jeans|dress|hoodie|skirt|trousers|human)\b",  # not "coat": animals have coats
    re.IGNORECASE,
)


def clean_character_token(token: str, ctx: dict[str, Any], char_name: str = "") -> str:
    """Remove the film's style prefix and Step 12 sheet-only boilerplate from a character token.

    With ``char_name``, also drop clauses that compare this character with another cast member
    ("slightly smaller than the black panther"): in a shot without that cast member the name alone
    makes the image model draw them.
    """
    txt = str(token or "")
    style = str(ctx.get("style_prefix") or "").strip()
    if style:
        txt = txt.replace(style, " ")
    txt = _SHEET_ONLY_PHRASES.sub(" ", txt)
    if char_name:
        own = char_name.strip().lower()
        for other in ctx.get("known_names") or []:
            o = str(other).strip()
            # Skip names that overlap this character's own ("FOX" vs "RED FOX"): they describe the character itself.
            if len(o) >= 3 and o.lower() not in own and own not in o.lower():
                txt = re.sub(rf"[^,.;]*\b{re.escape(o)}\b[^,.;]*[,;]?", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*,(?:\s*,)+", ",", txt)
    txt = re.sub(r"\s{2,}", " ", txt)
    # Step 09 tokens often hold a short summary plus a fuller restatement ("small adult red fox, slender build. Small
    # adult red fox, 16 inches tall, slender build, ..."). Keep the fuller sentence only: the repeat costs prompt budget
    # that the shot's own composition and blocking need.
    sents = [s.strip(" ,.;") for s in re.split(r"(?<=\.)\s+", txt) if s.strip(" ,.;")]
    if len(sents) > 1:
        words = [set(re.findall(r"[a-z0-9']+", s.lower())) for s in sents]
        keep = [
            s for i, s in enumerate(sents)
            if not any(
                j != i and len(sents[j]) > len(s) and words[i] and len(words[i] & words[j]) >= 0.6 * len(words[i])
                for j in range(len(sents))
            )
        ]
        txt = ". ".join(keep)
    return txt.strip(" ,.;")


def is_human_character(ctx: dict[str, Any], char_name: str) -> bool:
    """True when the character's name or Step 09 token describes a person rather than an animal or object."""
    rec = ctx["cast_profiles"].get(str(char_name).lower()) or {}
    return bool(_HUMAN_WORDS.search(f"{char_name} {rec.get('token', '')} {rec.get('archetype', '')}"))


def find_character_visual_ref(
    ctx: dict[str, Any],
    char_name: str,
    *,
    prefer_outfit: str = "",
    prefer_single_view: bool = False,
) -> tuple[Path | None, str, str]:
    """Find the best visual reference image for `char_name`: Step 12 turnaround first, then Step 11 cast photo.

    ``prefer_single_view`` picks the single three-quarter / front turnaround over the 3-panel sheet: image
    models copy a sheet's panel layout into the keyframe, so scene renders that are not close-ups use one view.

    Returns ``(path_or_none, url_or_empty, source_label)``.
    """
    import character_identity

    pd: Path = ctx["pd"]
    slug: str = ctx["slug"]
    t_dir = pd / "assets" / "turnarounds"

    # 1. Check Step 12 turnarounds via canonical identity lookup
    if t_dir.is_dir():
        safe = character_identity.safe_char_slug(char_name)
        # Scene wardrobe first, then the default outfit; within each, the single views (when preferred) before the
        # 3-panel sheet. Nothing found -> front/3-4/profile via canonical lookup below.
        outfit_tag = f"_{prefer_outfit}" if prefer_outfit and prefer_outfit != "default" else ""
        cands: list[tuple[Path, str]] = []
        for tag in dict.fromkeys((outfit_tag, "")):
            if prefer_single_view:
                cands += [(t_dir / f"{safe}{tag}_{view}.png", "turnaround") for view in ("three_quarter", "front")]
            cands.append((t_dir / f"{safe}{tag}_sheet.png", "turnaround_sheet"))
        for sp, src_lbl in cands:
            if sp.is_file() and sp.stat().st_size > 100:
                rel = sp.relative_to(pd).as_posix()
                return sp, f"/file/{slug}/{rel}", src_lbl

        refs = character_identity.find_canonical_character_refs(
            t_dir,
            char_name,
            prefer_outfit=prefer_outfit,
            known_names=ctx["known_names"],
            overrides=ctx["identity_overrides"],
            limit=1,
        )
        if refs:
            p, src_name = refs[0]
            rel = p.relative_to(pd).as_posix()
            lbl = "turnaround" if src_name.lower() == char_name.lower() else f"turnaround ({src_name})"
            return p, f"/file/{slug}/{rel}", lbl

    # 2. Fallback to Step 09 uploaded cast reference photo
    rec = ctx["cast_profiles"].get(char_name.lower())
    if rec and isinstance(rec.get("ref_photo"), Path):
        rp: Path = rec["ref_photo"]
        if rp.is_file() and rp.stat().st_size > 100:
            try:
                rel = rp.relative_to(pd).as_posix()
                return rp, f"/file/{slug}/{rel}", "cast_ref_photo"
            except ValueError:
                return rp, "", "cast_ref_photo"

    return None, "", ""


def scene_forms(sh: dict[str, Any], sc_id: str, ctx: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The shot with each linked character in the form its scene has, and what the Step 18 card says about it: a form that was
    changed, and a character left out because the scene does not have them (shot_compiler.plan_for takes those out)."""
    import copy

    import character_identity
    import shot_list
    pd = ctx.get("pd")
    if not isinstance(pd, Path) or not sh.get("characters") or sh.get("cast_by_user"):
        return sh, []
    scenes = ctx.setdefault("_scene_plans", {})
    try:
        if sc_id not in scenes:
            scenes[sc_id] = shot_list.scene_by_id(pd, sc_id)
        links = ctx.get("character_links") or {}
        fixed, swaps = copy.deepcopy(sh), []
        gone = shot_list.keep_scene_cast([fixed], scenes[sc_id], links, swaps)
    except Exception as e:  # noqa: BLE001  the check is a guard: a scene it cannot read is drawn as the shot list says
        log.debug("scene forms %s: %s", sc_id, e)
        return sh, []
    notes = [f"{s['from']} is {s['to']} in this scene, so {s['to']} is used." for s in swaps]
    names = [str(n) for n in ctx.get("known_names") or []]
    text = " ".join(str(e.get("text") or "") for e in scenes[sc_id].get("elements") or [] if isinstance(e, dict)).lower()
    for g in gone:
        note = f"{g} is not in this scene, so they are left out."
        base = next((n for n in names if character_identity.is_titled_form(g, n)
                     and re.search(rf"\b{re.escape(n.lower())}\b", text)), "")
        if base and base.lower() not in {x.lower() for x in links.get(g.lower()) or []}:
            note += f" {base} is: if they are the same character, link the two in Step 11."
        notes.append(note)
    if not swaps:
        return sh, notes
    out = copy.deepcopy(sh)
    for s in swaps:
        for c in [c for c in out["characters"] if shot_list._plain(c) == s["from"]]:
            shot_list._use_form(out, str(c), s["to"])
    return out, notes


def build_shot_keyframe_info(
    sh: dict[str, Any],
    sc_id: str,
    heading: str,
    ctx: dict[str, Any],
) -> dict[str, Any]:
    """Build accurate default prompt, cast tokens, turnaround refs, and set lock for one Step 18 shot."""
    import character_types_registry as ctr

    sh, cast_notes = scene_forms(sh, sc_id, ctx)
    stype = str(sh.get("type") or "MS")
    lens = sh.get("lens_mm") or 35
    height = str(sh.get("height") or "").strip()
    angle = str(sh.get("angle") or "").strip()
    movement = str(sh.get("movement") or "").strip()
    wants_effects = bool(_EFFECTS_RE.search(" ".join(str(sh.get(k) or "") for k in ("composition", "action", "lighting"))))
    shot_props = [str(p) for p in (sh.get("props") or []) if p]

    resolved_chars = resolve_shot_characters(sh, sc_id, heading, ctx)

    # A keyframe is one instant; Step 14 text narrates the whole shot over time (Step 19's video prompts still use the
    # full action). Each part becomes one still moment: a moving clause is one held pose per character ("The fox,
    # caught trotting in from screen right"), later stages and second poses go (they drew the fox twice, S001), and so
    # do sentences about characters who are not in this shot or about something that is gone (the model draws what
    # it is told about).
    from studio_app import prompt_review
    # Only a shot that lists its cast says who is not in it; without a list, a name in its text is its character.
    absent = (absent_characters(ctx, resolved_chars + [n for n, _how in offscreen_shot_characters(sh)])
              if (sh.get("characters") or sh.get("cast") or sh.get("cast_by_user")) else [])
    posed: set[str] = set()

    def _still(field: str) -> str:
        return prompt_review.still_text(still_moment(str(sh.get(field) or "").strip()), resolved_chars,
                                        posed=posed, absent=absent)

    comp = _still("composition")
    act = _still("action")
    expr = _still("expression")
    blocking = _still("blocking")
    light = _still("lighting")              # "rim-lit at first, then drops to silhouette": the first light only
    cast_profiles: dict[str, dict[str, Any]] = ctx["cast_profiles"]
    sc_locks = ctx["cast_lock_scenes"].get(sc_id.upper()) or {}

    toks: list[str] = []
    attention_notes: list[str] = []
    char_refs: list[dict[str, Any]] = []
    looks: dict[str, str] = {}

    for c in resolved_chars:
        rec = cast_profiles.get(c.lower()) or {}
        base_tok = str(rec.get("token") or "").strip()
        # Fallback to scene cast_lock.json if Step 09 profile is missing or bare name
        if not base_tok or base_tok.lower() == c.lower():
            base_tok = sc_locks.get(c.lower(), base_tok)
        base_tok = clean_character_token(base_tok, ctx, c)

        # Include per-character visual style override for mixed-media films
        style_ov_id = str(rec.get("style_override") or "").strip()
        style_ov_tag = ""
        if style_ov_id:
            ov_st = ctr.get_style(style_ov_id)
            if ov_st and ov_st.get("positives"):
                style_ov_tag = f" [CHARACTER STYLE: {ov_st['positives']}]"

        sc_wardrobe, prefer_outfit = match_wardrobe_state(ctx, c, sc_id, heading)
        if sc_wardrobe and base_tok:
            # this scene's outfit row is a whole look (the scene's cast-lock token: who, size, face, clothes): it is the
            # character's look in this scene, alone. Joined to the main look it drew both outfits at once.
            import continuity_book as _cbk
            sw = re.sub(r"\s*\(in [^)]*\)$", "", sc_wardrobe)
            w_parts, b_parts = _cbk._outfit_parts(sw), _cbk._outfit_parts(base_tok)
            if len(w_parts & b_parts) >= 2 or len(w_parts) >= 4:
                base_tok, sc_wardrobe = clean_character_token(sw, ctx, c), ""
        if sc_wardrobe and isinstance(rec.get("record"), dict):
            # a record: its look with this scene's outfit in place of the first one (both outfits in one prompt
            # drew a mix of the two)
            import cast_records
            base_tok = cast_records.compile_token({**rec["record"], "outfit": re.sub(r"\s*\(in [^)]*\)$", "", sc_wardrobe)})
            sc_wardrobe = ""
        if sc_wardrobe and base_tok:
            toks.append(f"{c}: {base_tok}{style_ov_tag} | SCENE WARDROBE: {sc_wardrobe}")
        elif sc_wardrobe:
            toks.append(f"{c}: {sc_wardrobe}{style_ov_tag}")
        elif base_tok and base_tok.lower() != c.lower():
            toks.append(f"{c}: {base_tok}{style_ov_tag}")
            if "striped" in base_tok.lower() or len(base_tok) < 25:
                attention_notes.append(f"{c}'s wardrobe needs specific solid colors/outfit in Step 09")
        else:
            attention_notes.append(f"{c} has no visual/wardrobe description in Step 09")

        ref_path, ref_url, ref_source = find_character_visual_ref(ctx, c, prefer_outfit=prefer_outfit)
        looks[c] = (f"{base_tok}, {sc_wardrobe}" if sc_wardrobe and base_tok else sc_wardrobe or
                    (base_tok if base_tok.lower() != c.lower() else ""))
        char_refs.append({
            "name": c,
            "has_ref": bool(ref_path),
            "ref_url": ref_url,
            "ref_path": str(ref_path) if ref_path else "",
            "ref_source": ref_source,
            "has_profile": bool(base_tok and base_tok.lower() != c.lower()),
        })

    loc_tok, set_img_path, matched_loc_names = match_location_context(ctx, heading, sh)
    from studio_app import set_views
    set_plate = set_img_path
    set_view = set_views.for_shot(ctx, set_plate, sh)
    set_img_path = set_view["path"]
    prop_toks = match_props_tokens(ctx, shot_props)

    # Strip any previously baked style/shot/LOCKED LOCATION prefix from `comp` so it never duplicates
    # or injects a stale room inventory alongside the live Step 13 Set Plate.
    clean_comp = comp
    if ctx.get("style_prefix") and clean_comp.lower().startswith(str(ctx["style_prefix"]).lower()):
        clean_comp = clean_comp[len(str(ctx["style_prefix"])):].lstrip(" ,.")
    clean_comp = re.sub(r"^(?:[A-Z ]+shot\s*\([^)]*\)\s*[.,]?\s*)+", "", clean_comp, flags=re.IGNORECASE).strip()
    if re.search(r"LOCKED LOCATION\s*\([^)]*\)\s*:", clean_comp, re.IGNORECASE):
        # Drop the baked LOCKED LOCATION paragraph if another sentence follows, or keep only the shot framing
        parts_ll = re.split(r"LOCKED LOCATION\s*\([^)]*\)\s*:\s*", clean_comp, flags=re.IGNORECASE)
        clean_comp = parts_ll[-1].strip()
        if set_img_path:
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_comp) if s.strip()]
            if len(sents) > 1:
                clean_comp = sents[-1]

    # Assemble succinct still-image prompt from the approved shot & live refs.
    # Camera movement (pan/truck/dolly) is reserved for Step 19 Video synthesis, not still keyframes.
    cam_specs = [f"{stype} shot", f"{lens}mm lens"]
    if ctx.get("aspect"):
        cam_specs.append(f"{ctx['aspect']} frame")
    if height and height.lower() != "eye":
        cam_specs.append(f"{height} angle")
    if angle and angle.lower() != "straight":
        cam_specs.append(angle)

    # Strip human-skin/hair/fabric shader boilerplate when no human characters are in the shot
    # (prevents empty landscapes or animal stories from hallucinating human figures).
    style_hdr = str(ctx.get("style_prefix") or "").strip()
    has_human_tokens = any(
        re.search(r"\b(boy|girl|man|woman|child|person|mom|dad|mother|father|shirt|jeans|dress|coat|hoodie|hair|eyes)\b", t, re.IGNORECASE)
        for t in toks
    )
    if not has_human_tokens:
        from studio_app.turnaround_sheet import style_without_people
        style_hdr = style_without_people(style_hdr)

    bits: list[str] = [f"{style_hdr}, {', '.join(cam_specs)}" if style_hdr else ", ".join(cam_specs)]
    offscreen = offscreen_shot_characters(sh)
    if toks:
        if stype.upper() in _PART_SHOTS:
            # An insert / extreme close-up shows a part (a muzzle at a burrow): with the whole character described the
            # model drew the whole animal beside the close-up (S001-02).
            bits.append("Characters (only the part named below is in frame, the rest of the body is outside the "
                        "picture): " + "; ".join(toks[:5]))
        else:
            bits.append("Characters: " + "; ".join(toks[:5]))
        # Shot actions often run over time ("thrashes on its side, then heaves upright"); a still shows one moment.
        # Without this the model drew both states as two animals (S005-04). The guidance count rule is often cut.
        bits.append("A single frozen moment: each character appears exactly once")
        framing = sh.get("framing") if isinstance(sh.get("framing"), dict) else {}
        for fname, note in list(framing.items())[:3]:
            # the shot list's framing note ("THE GIRL": "hand only") said once, beside the name, not in it
            bits.append(f"{fname}: {note} in frame")
        hands = _HAND_MATERIAL.get(str(ctx.get("look") or ""))
        if hands and re.search(r"(?i)\b(?:hands?|fingers?|fists?|palms?|knuckles?|thumbs?|wrists?|gloved?)\b",
                               " ".join((comp, act, blocking, expr))):
            # a close-up of hands in a stylised film drew realistic wrinkled human hands (a claymation film)
            bits.append(hands)
    if not wants_effects:
        # The comic style ("dynamic graphic-novel framing") and the set plate added speed lines and bursts to calm
        # shots. Only shots that ask for them (an attack, an impact) get them.
        bits.append("No comic speed lines, motion lines or impact bursts")
    for off_name, how in offscreen:
        if how.startswith(("shadow", "silhouette")):
            bits.append(f"{off_name} is NOT in frame: only its shadow falls across the shot, its body is never visible")
        else:
            bits.append(f"{off_name} is off screen and not visible in the frame")
    if not toks and not resolved_chars:
        # Empty / POV shots name a character ("Fox's POV across the field") and the model then draws it. Say first
        # that nobody is in frame (it also leads the 320-char detail text the ComfyUI `angles` app receives).
        bits.insert(0, "EMPTY FRAME: no animals, people or characters visible anywhere in the shot")
    if clean_comp:
        bits.append(clean_comp)
    if act and act.lower() not in clean_comp.lower() and act.lower() not in blocking.lower():
        bits.append(act)
    if expr:
        bits.append(f"Expression: {expr}")
    if prop_toks:
        bits.append("Props in shot: " + "; ".join(prop_toks))
    if blocking and blocking.lower() not in clean_comp.lower():
        # Convert camera-motion blocking notes ("Camera passes X") to static framing for still keyframes
        blk_static = re.sub(r"(?i)^camera\s+(?:passes|tracks|pans|dollies|trucks|moves)\s+", "Framing includes ", blocking).strip()
        if blk_static and (movement.lower() == "static" or not blk_static.lower().startswith("empty room")):
            bits.append(blk_static)

    loc_label = _plain_place(matched_loc_names[0] if matched_loc_names else heading)
    if set_img_path and set_img_path.is_file():
        if loc_label:
            bits.append(f"Set: {loc_label} (match attached reference)")
    elif loc_tok:
        whole_loc = " ".join(loc_tok.split())
        bits.append(f"Set ({loc_label}): {whole_loc}" if loc_label else f"Set: {whole_loc}")
    elif heading:
        bits.append(f"Set: {_plain_place(heading)}")

    if light:
        bits.append(f"Lighting: {light}")
    import cast_records
    default_prompt = cast_records.strip_notes(". ".join(b.rstrip(". ") for b in bits if b))   # crew [notes] never drawn

    set_ref_url = ""
    if set_img_path and set_img_path.is_file():
        try:
            rel_s = set_img_path.relative_to(ctx["pd"]).as_posix()
            set_ref_url = f"/file/{ctx['slug']}/{rel_s}"
        except ValueError:
            set_ref_url = ""

    # the cast as this builder resolved it, for the compiled prompt (shot_compiler.plan_for)
    compiled_cast = [{"name": r["name"], "ref_path": r["ref_path"], "look": looks.get(r["name"], "")} for r in char_refs]
    plan = _compiled(sh, sc_id, heading, ctx, compiled_cast) or {}
    return {
        "characters": resolved_chars,
        "char_refs": char_refs,
        "matched_locations": matched_loc_names,
        "set_ref_path": str(set_img_path) if set_img_path else "",
        "set_ref_url": set_ref_url,
        "set_name": picked_set(ctx, sh),
        "set_view": {"id": set_view["id"], "label": set_view["label"], "by": set_view["by"],
                     "end": (set_view["end"] or {}).get("id", ""),
                     "options": [{"id": v["id"], "label": v["label"]} for v in set_views.options(ctx, set_plate)]},
        # shot_compiler's prompt (reference pictures by role, no re-description), else the one built here
        "default_prompt": plan.get("prompt") or default_prompt,
        "plan_cast": plan.get("cast"),                    # who is in frame; None when the plan could not be made
        "plan_refs": [str(x["name"]) for x in plan.get("roles") or []],
        "compiled_cast": compiled_cast,
        "legacy_prompt": default_prompt,
        "attention_notes": attention_notes,
        "cast_notes": cast_notes,
    }


def _compiled(sh: dict[str, Any], sc_id: str, heading: str, ctx: dict[str, Any],
              resolved: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The shot's plan from shot_compiler; None when it cannot run (no project folder in the context)."""
    pd = ctx.get("pd")
    if not isinstance(pd, Path):
        return None
    try:
        from studio_app import shot_compiler
        return shot_compiler.plan_for(pd, str(ctx.get("slug") or ""), {"id": sc_id, "heading": heading}, sh,
                                      ctx=ctx, resolved=resolved)
    except Exception as e:  # noqa: BLE001  a broken record must not take the keyframe page down
        log.warning("compiled keyframe prompt failed for %s: %s", sc_id, e)
        return None


def default_prompt_for(slug: str, pd: Path, shot_id: str, ctx: dict[str, Any] | None = None) -> str | None:
    """What the builder makes for one shot from the live Steps 02-14 (None when the shot is not in the shot list).
    A saved prompt that differs from it is one you edited."""
    sl_path = pd / "shots" / "shotlist.json"
    try:
        sl = json.loads(sl_path.read_text(encoding="utf-8")) if sl_path.is_file() else {}
    except (OSError, ValueError):
        return None
    sc_id, _, num = str(shot_id).rpartition("-")
    for sc in (sl.get("scenes") or []) if isinstance(sl, dict) else []:
        if not isinstance(sc, dict) or str(sc.get("id") or sc.get("scene") or "") != sc_id:
            continue
        for idx, sh in enumerate(sc.get("shots") or [], start=1):
            if isinstance(sh, dict) and f"{int(sh.get('n') or idx):02d}" == num:
                ctx = ctx or load_keyframe_project_context(slug, pd)
                return build_shot_keyframe_info(sh, sc_id, str(sc.get("heading") or ""), ctx)["default_prompt"]
    return None


def is_saved_prompt_broken_or_stale(saved_prompt: str, info: dict[str, Any]) -> bool:
    """Detect legacy broken auto-generated prompts (e.g. `MOM: mom` or missing matched location details)."""
    sp = str(saved_prompt or "").strip()
    if not sp:
        return True
    # 1. Bare name-only character token like "MOM: mom;" or "MOM: mom" at end of prompt
    for cr in info.get("char_refs") or []:
        cname = str(cr.get("name") or "").strip()
        if cname and cr.get("has_profile"):
            pat = re.compile(rf"\b{re.escape(cname)}\s*:\s*{re.escape(cname)}\b(?:\s*[;.]|$)", re.IGNORECASE)
            if pat.search(sp):
                return True
    # 2. Old prompt had bare "LOCKED LOCATION: INT. ..." with no set description even though we now match one
    if info.get("matched_locations") and re.search(r"LOCKED LOCATION:\s*(?:INT|EXT)\.", sp):
        if "LOCKED LOCATION (" not in sp:
            return True
    return False


def collect_render_references(
    ctx: dict[str, Any],
    shot_id: str,
    prompt: str,
    sl_data: dict[str, Any],
    kf_dir: Path,
    saved_prompts_map: dict[str, Any],
    *,
    anchor_shot_id: str = "",
    user_strength: float | None = None,
) -> dict[str, Any]:
    """Collect ordered reference images (anchor + prev shot + character turnarounds + set plate),
    deterministic scene seed, same-angle img2img lock parameters, and reference legend.

    Guarantees character turnarounds for characters in the shot are NEVER dropped by
    previous-shot/anchor refs (up to 4 total refs for FLUX.2-klein-4B / Gemini).
    """
    sc_id = shot_id.split("-")[0] if "-" in shot_id else ""
    sh_num = int(shot_id.split("-")[1]) if ("-" in shot_id and shot_id.split("-")[1].isdigit()) else 0
    scene_seed = compute_scene_seed(ctx["slug"], sc_id or shot_id)

    target_scene: dict[str, Any] | None = None
    target_shot: dict[str, Any] | None = None
    shots_by_id: dict[str, dict[str, Any]] = {}
    if sl_data and sc_id:
        for sc in sl_data.get("scenes") or []:
            if str(sc.get("id") or sc.get("scene") or "") == sc_id:
                target_scene = sc
                for idx, sh in enumerate(sc.get("shots") or [], start=1):
                    if not isinstance(sh, dict):
                        continue
                    n = int(sh.get("n") or idx)
                    shots_by_id[f"{sc_id}-{n:02d}"] = sh
                    if n == sh_num:
                        target_shot = sh
                break

    heading = str((target_scene or {}).get("heading") or "")

    # 1. Resolve characters from shotlist + any cast members explicitly mentioned in the user's edited prompt
    # Strip the auto-generated `LOCKED CHARACTERS & TURNAROUND WARDROBE:` block first so relative
    # height notes like "waist-high to Mom" inside Sam's own dossier never drag absent characters in!
    resolved_chars: list[str] = []
    if target_shot is not None:
        resolved_chars = resolve_shot_characters(target_shot, sc_id, heading, ctx)
    action_prompt = re.split(r"LOCKED CHARACTERS\b", prompt, maxsplit=1, flags=re.IGNORECASE)[0]
    # The succinct builder emits `Characters: NAME: <Step 09 token>` instead of the LOCKED block, so also
    # remove every cast token verbatim: a relative-size note ("smaller than the black panther") inside one
    # character's own description must never add that other character to the shot.
    for rec_name, rec_tok in ctx["cast_profiles"].items():
        raw_tok = str(rec_tok.get("token") or "")
        for tok_txt in {raw_tok.strip(), clean_character_token(raw_tok, ctx), clean_character_token(raw_tok, ctx, rec_name)}:
            if len(tok_txt) >= 12:
                action_prompt = action_prompt.replace(tok_txt, " ")
    low_prompt = action_prompt.lower()
    seen_low = {c.lower() for c in resolved_chars}
    # Shadow-only / off-screen cast is named in the prompt on purpose ("only its shadow ...") but is not on screen.
    offscreen_low = {n.lower() for n, _how in offscreen_shot_characters(target_shot)}
    by_user = bool((target_shot or {}).get("cast_by_user"))       # the user's pick: a name in the prompt adds nobody
    for cn in [] if by_user else sorted(ctx["known_names"], key=len, reverse=True):
        cnl = cn.lower()
        if cnl in seen_low or cnl in offscreen_low or len(cnl) < 3 or "offstage" in cnl:
            continue
        if re.search(rf"\b{re.escape(cnl)}\b(?!['’]s\b)", low_prompt):
            import character_identity
            ck = character_identity.canonical_character_key(cn, known_names=ctx["known_names"], overrides=ctx["identity_overrides"])
            already_same = any(
                character_identity.canonical_character_key(ex, known_names=ctx["known_names"], overrides=ctx["identity_overrides"]) == ck
                for ex in resolved_chars
            )
            if not already_same:
                resolved_chars.append(cn)
                seen_low.add(cnl)

    def _shot_text_for(sid_key: str) -> str:
        t = str(saved_prompts_map.get(sid_key) or "").strip()
        if t:
            return t
        sh_obj = shots_by_id.get(sid_key)
        if sh_obj:
            return f"{sh_obj.get('type', '')} {sh_obj.get('composition', '')} {sh_obj.get('action', '')}".strip()
        return ""

    def _elsewhere(sid_key: str) -> bool:
        """That shot plays in another set (Step 18's Set list): its picture must not lend this shot its room."""
        here, there = (match_location_context(ctx, heading, s)[1] for s in (target_shot, shots_by_id.get(sid_key)))
        return here != there

    # 2. Check pinned Scene Anchor first (prevents chain drift across long scenes)
    anchor_ref = ""
    anchor_png: Path | None = None
    if anchor_shot_id and anchor_shot_id != shot_id:
        cand_a = kf_dir / f"{anchor_shot_id}.png"
        if cand_a.is_file() and cand_a.stat().st_size > 200 and not _elsewhere(anchor_shot_id):
            anchor_ref = anchor_shot_id
            anchor_png = cand_a

    # 3. Check immediately preceding rendered keyframe in the same scene
    prev_shot_ref = ""
    prev_png: Path | None = None
    if sc_id and sh_num > 1:
        for prev_n in range(sh_num - 1, 0, -1):
            cand_id = f"{sc_id}-{prev_n:02d}"
            cand_png = kf_dir / f"{cand_id}.png"
            if cand_png.is_file() and cand_png.stat().st_size > 200 and not _elsewhere(cand_id):
                prev_shot_ref = cand_id
                prev_png = cand_png
                break

    # Primary spatial reference for continuity comparison:
    # prefer immediately preceding shot if same angle, else pinned anchor if present, else prev shot.
    primary_ref_id = ""
    primary_ref_png: Path | None = None
    continuity_mode = "none"
    auto_strength: float | None = None

    candidates: list[tuple[str, Path]] = []
    if prev_png is not None:
        candidates.append((prev_shot_ref, prev_png))
    if anchor_png is not None and anchor_ref != prev_shot_ref:
        candidates.append((anchor_ref, anchor_png))

    for cid, cpng in candidates:
        mode, rec_str = detect_camera_continuity(
            target_shot,
            shots_by_id.get(cid),
            prompt,
            _shot_text_for(cid),
        )
        # Prefer a same_angle match over incremental over scene_cut
        rank = {"same_angle": 3, "incremental": 2, "scene_cut": 1, "none": 0}
        if not primary_ref_id or rank.get(mode, 0) > rank.get(continuity_mode, 0):
            primary_ref_id = cid
            primary_ref_png = cpng
            continuity_mode = mode
            auto_strength = rec_str

    # If user pinned an anchor and neither is same_angle, anchor takes lead over sequential prev shot to eliminate chain drift.
    # Even without an explicit pin, fall back to the scene's 1st-generation shot (`S001-01`) on later scene cuts (`sh_num >= 3`)
    # so we never feed a 4th/5th-generation VAE-degraded mid-scene keyframe as the primary spatial reference.
    scene_first_id = f"{sc_id}-01" if (sc_id and sh_num >= 3) else ""
    scene_first_png = (kf_dir / f"{scene_first_id}.png") if scene_first_id else None
    if scene_first_png is not None and not (scene_first_png.is_file() and scene_first_png.stat().st_size > 200
                                            and not _elsewhere(scene_first_id)):
        scene_first_id = ""
        scene_first_png = None

    if anchor_png is not None and continuity_mode == "scene_cut":
        primary_ref_id = anchor_ref
        primary_ref_png = anchor_png
    elif scene_first_png is not None and continuity_mode == "scene_cut":
        primary_ref_id = scene_first_id
        primary_ref_png = scene_first_png

    # Resolve effective init_image & init_strength (respecting explicit user slider when provided).
    # IMPORTANT: Only apply automatic img2img `init_image` on true `same_angle` (0.45) or 1st-hop `incremental` (sh_num == 2).
    # For `sh_num >= 3` incremental shots, use clean `-r` / `ReferenceMultiLatent` conditioning instead of chaining
    # `init_image` across 3+ sequential VAE re-encodes (which causes progressive ceiling smear & clarity loss).
    init_image: Path | None = None
    init_strength: float | None = None
    if primary_ref_png is not None:
        if user_strength is not None:
            if user_strength < 0.99:
                init_image = primary_ref_png
                init_strength = max(0.15, min(0.95, float(user_strength)))
        elif auto_strength is not None:
            if continuity_mode == "same_angle" or sh_num <= 2 or (anchor_png is not None and primary_ref_png == anchor_png):
                init_image = primary_ref_png
                init_strength = auto_strength

    continuity_prefix = ""
    if primary_ref_id:
        ref_txt = _shot_text_for(primary_ref_id)
        if continuity_mode == "same_angle":
            continuity_prefix = (
                f"LOCKED CAMERA / IDENTICAL BACKGROUND CONTINUITY (SAME ANGLE as {primary_ref_id}): "
                f"Keep the EXACT SAME camera position, room geometry, wall details, window mullions, furniture positions, props, and lighting pixel-consistent with {primary_ref_id}. "
                f"Do NOT rearrange the room or change lighting. Change ONLY the character pose, expression, or new action described below.\n"
                f"Reference frame ({primary_ref_id}): {ref_txt[:220]}\n"
            )
        elif continuity_mode == "incremental":
            continuity_prefix = (
                f"SHOT-TO-SHOT CONTINUITY (INCREMENTAL CHANGE from {primary_ref_id}): "
                f"Maintain the EXACT SAME room layout, lighting, furniture positions, camera world, character faces, and clothing from {primary_ref_id}. "
                f"Apply ONLY the pose, expression, or slight framing adjustment described below.\n"
                f"Reference frame ({primary_ref_id}): {ref_txt[:220]}\n"
            )
        else:
            continuity_prefix = (
                f"SHOT-TO-SHOT CONTINUITY (NEW CAMERA ANGLE within the SAME scene as {primary_ref_id}): "
                f"Keep the EXACT SAME character identities, clothing colors, room palette, furniture style, props, and lighting from {primary_ref_id}, "
                f"while executing the camera angle or blocking change described below.\n"
                f"Scene reference ({primary_ref_id}): {ref_txt[:220]}\n"
            )

    # 4. Resolve matched Step 13 Set Plate FIRST and ALWAYS reserve a dedicated slot so it is NEVER
    # dropped by character turnarounds.
    set_img_path: Path | None = None
    set_loc_lbl = ""
    set_ref_url = ""
    if heading:
        _loc_tok, cand_set_img, matched_locs = match_location_context(ctx, heading, target_shot)
        from studio_app import set_views
        cand_set_img = set_views.for_shot(ctx, cand_set_img, target_shot)["path"]      # the view this shot's camera sees
        if cand_set_img and cand_set_img.is_file() and cand_set_img.stat().st_size > 100:
            set_img_path = cand_set_img
            set_loc_lbl = matched_locs[0] if matched_locs else heading
            try:
                set_ref_url = f"/file/{ctx['slug']}/{set_img_path.relative_to(ctx['pd']).as_posix()}"
            except ValueError:
                set_ref_url = ""

    # When starting a new scene (no prior rendered keyframe in this scene) and a Step 13 Set Plate exists,
    # explicitly lock the room geometry & furnishings to that Step 13 Set Plate.
    if not primary_ref_id and set_img_path is not None:
        if init_image is None and not resolved_chars and (user_strength is None or float(user_strength) < 0.99):
            init_image = set_img_path
            init_strength = max(0.15, min(0.50, float(user_strength))) if user_strength is not None else 0.35
        continuity_prefix = (
            f"SET LOCK ({set_loc_lbl}): Match the exact room layout, architecture, and lighting of the attached set plate; "
            "do not invent extra props or furniture.\n"
        )

    # 5. Collect character turnaround references within the remaining budget (preserving Set Plate & Spatial slots)
    import plate_audit

    is_cu = plate_audit.is_closeup_shot(target_shot, prompt)
    max_refs = 4
    char_ref_items: list[tuple[Path, str, str, str, bool]] = []
    seen_paths: set[Path] = set()
    spatial_reserved = 1 if primary_ref_png is not None else 0
    set_reserved = 1 if set_img_path is not None else 0
    char_budget = max(1, max_refs - spatial_reserved - set_reserved) if resolved_chars else 0
    t_dir = ctx["pd"] / "assets" / "turnarounds"
    for c in resolved_chars:
        if len(char_ref_items) >= char_budget:
            break
        _, prefer_outfit = match_wardrobe_state(ctx, c, sc_id, heading)
        rp, rurl, rsrc = find_character_visual_ref(ctx, c, prefer_outfit=prefer_outfit, prefer_single_view=not is_cu)
        if rp and rp.resolve() not in seen_paths:
            use_crop = False
            if is_cu:
                import character_identity
                c_slug = character_identity.safe_char_slug(c)
                crop_p = plate_audit.ensure_face_closeup_crop(rp, t_dir, c_slug)
                if crop_p and crop_p.is_file() and crop_p.resolve() not in seen_paths:
                    rp = crop_p
                    use_crop = True
                    rsrc = f"{rsrc} (face close-up crop)"
                    try:
                        rurl = f"/file/{ctx['slug']}/{crop_p.relative_to(ctx['pd']).as_posix()}"
                    except ValueError:
                        pass
            seen_paths.add(rp.resolve())
            char_ref_items.append((rp, c, rurl, rsrc, use_crop))

    # 6. Assemble final ordered ref_imgs list + explicit reference legend.
    # Ordering rules tuned for FLUX.2 / Kontext / Gemini multi-ref conditioning:
    # - On tight Close-Ups (CU/MCU/ECU): Image 1 = lead character FACE CLOSE-UP CROP (prevents face drift).
    # - On all other shots: Image 1 = Scene Anchor / previous shot (if present), OR Step 13 Set Plate (anchors room!).
    # - Whenever a Step 13 Set Plate exists, it is ALWAYS placed in Slot 1 or Slot 2 (never evicted or buried last).
    ref_imgs: list[Path] = []
    legend_parts: list[str] = []
    char_refs_used: list[dict[str, str]] = []
    set_ref_used: dict[str, str] | None = None

    def _attach_set_plate() -> None:
        nonlocal set_ref_used
        if set_img_path is None or set_ref_used is not None:
            return
        if len(ref_imgs) < max_refs and set_img_path.resolve() not in seen_paths:
            ref_imgs.append(set_img_path)
            seen_paths.add(set_img_path.resolve())
            legend_parts.append(
                f"Image {len(ref_imgs)} = Set plate ({set_loc_lbl}) — match room architecture & lighting"
            )
            set_ref_used = {"name": set_loc_lbl, "url": set_ref_url, "file": set_img_path.name}

    if is_cu and char_ref_items and char_ref_items[0][4]:
        rp0, cname0, rurl0, rsrc0, _ = char_ref_items[0]
        ref_imgs.append(rp0)
        legend_parts.append(
            f"Image {len(ref_imgs)} = {cname0} FACE CLOSE-UP CROP (match EXACT eyes, nose, facial structure, hair & expression)"
        )
        char_refs_used.append({"name": cname0, "url": rurl0, "source": rsrc0})
        remaining_chars = char_ref_items[1:]
    else:
        remaining_chars = char_ref_items

    if primary_ref_png is not None:
        # On camera cuts (`scene_cut`) when a crisp 0-generation Step 13 Set Plate exists,
        # place the Step 13 Set Plate FIRST (`Image 1`) so room clarity stays razor-sharp!
        if continuity_mode == "scene_cut" and set_img_path is not None:
            _attach_set_plate()
            # A close-up anchor (ECU of eyes, an INSERT) tells a wider shot nothing about space and bleeds into it:
            # S002-02 (WS) drew the S002-01 ECU's eyes floating in the sky. The set plate already carries the location.
            anchor_is_tighter = (
                not is_cu
                and plate_audit.is_closeup_shot(shots_by_id.get(primary_ref_id), _shot_text_for(primary_ref_id))
            )
            # Nor an anchor showing a character who is not in this shot: the image model draws whoever it sees
            # (S004-02, a fox-only close-up anchored on the fox + panther wide, fused the two animals).
            anchor_cast = {str(c).upper() for c in ((shots_by_id.get(primary_ref_id) or {}).get("characters") or [])}
            anchor_has_extra_cast = bool(anchor_cast - {c.upper() for c in resolved_chars})
            if (
                not anchor_is_tighter
                and not anchor_has_extra_cast
                and len(ref_imgs) < max_refs
                and primary_ref_png.resolve() not in seen_paths
            ):
                ref_imgs.append(primary_ref_png)
                seen_paths.add(primary_ref_png.resolve())
                role_lbl = "pinned Scene Anchor" if primary_ref_id == anchor_ref else "scene anchor"
                legend_parts.append(
                    f"Image {len(ref_imgs)} = {role_lbl} {primary_ref_id} (match scene lighting & continuity)"
                )
        elif continuity_mode == "scene_cut" and is_framing_cut(target_shot, shots_by_id.get(primary_ref_id)):
            # Framing change (e.g. MLS -> CU/ECU/LS) with no set plate: do NOT feed the previous shot's wide/medium
            # framing as Image 1 (which locks 4-step image models to the old angle); let character turnarounds & prompt drive the cut!
            # A reverse or height change at the same framing keeps the earlier shot as Image 1 (the `angles` app re-angles it).
            _attach_set_plate()
        else:
            ref_imgs.append(primary_ref_png)
            seen_paths.add(primary_ref_png.resolve())
            role_lbl = "pinned Scene Anchor" if primary_ref_id == anchor_ref else "previous shot"
            legend_parts.append(
                f"Image {len(ref_imgs)} = {role_lbl} {primary_ref_id} (match room geometry, furniture, lighting & continuity)"
            )
            # Put Step 13 Set Plate right behind the anchor/prev shot (Slot 2) so the room stays locked!
            _attach_set_plate()
    else:
        # First shot of a scene (no prev shot): put Step 13 Set Plate FIRST (Slot 1 on wide/medium, Slot 2 on CU)!
        _attach_set_plate()

    scale_suffix = (
        " — scale realistically DOWN to true human/room proportions matching Image 1 furniture & doorways (do NOT copy turnaround portrait size)"
        if (not is_cu and (set_img_path is not None or primary_ref_png is not None))
        else ""
    )
    animal_scale_suffix = (
        ", true size, not portrait size"
        if (not is_cu and (set_img_path is not None or primary_ref_png is not None))
        else ""
    )
    for rp, cname, rurl, rsrc, is_crop in remaining_chars:
        if len(ref_imgs) >= max_refs:
            break
        ref_imgs.append(rp)
        if is_human_character(ctx, cname):
            role_desc = (
                "FACE CLOSE-UP CROP (match EXACT face, eyes & hair)"
                if is_crop
                else f"character turnaround (match EXACT face, hair, eyes, proportions, and outfit{scale_suffix})"
            )
        else:
            # Animals / creatures: "outfit", "hair" and "human proportions" turn them into costumed people.
            # Kept short: the legend shares the prompt budget with the shot description.
            role_desc = (
                "FACE CLOSE-UP CROP (same species, muzzle, eyes, markings)"
                if is_crop
                else f"character turnaround (same species, coat, markings, eyes; real animal, natural posture{animal_scale_suffix})"
            )
        legend_parts.append(f"Image {len(ref_imgs)} = {cname} {role_desc}")
        char_refs_used.append({"name": cname, "url": rurl, "source": rsrc})

    # If both a pinned anchor AND a separate previous shot exist and a slot remains, attach the secondary frame too.
    # On `scene_cut` when a crisp Step 13 Set Plate + scene anchor are already attached, skip mid-chain `prev_png`
    # so degraded intermediate frames never pollute the reference set.
    secondary_png = anchor_png if primary_ref_png == prev_png else (None if (continuity_mode == "scene_cut" and set_img_path is not None) else prev_png)
    secondary_id = anchor_ref if primary_ref_id == prev_shot_ref else ("" if secondary_png is None else prev_shot_ref)
    if len(ref_imgs) < max_refs and secondary_png is not None and secondary_png.resolve() not in seen_paths:
        ref_imgs.append(secondary_png)
        seen_paths.add(secondary_png.resolve())
        sec_lbl = "pinned Scene Anchor" if secondary_id == anchor_ref else "previous shot"
        legend_parts.append(f"Image {len(ref_imgs)} = {sec_lbl} {secondary_id}")

    # Attach matching Step 10 Visual Prop & Dynamic Backdrop plates (if rendered/imported) alongside Static Sets & Cast!
    prop_refs_used: list[dict[str, str]] = []
    prop_images = ctx.get("prop_images") or {}
    if prop_images and len(ref_imgs) < max_refs:
        tshot = target_shot or {}
        shot_prop_blob = _norm_key(
            " ".join(
                [
                    str(heading or ""),
                    " ".join(str(x) for x in (tshot.get("props") or [])),
                    str(tshot.get("composition") or ""),
                    str(tshot.get("action") or ""),
                    str(tshot.get("blocking") or ""),
                    str(prompt or ""),
                ]
            )
        )
        matched_props: list[dict[str, Any]] = []
        seen_prop_paths: set[Path] = set()
        for pk, pinfo in prop_images.items():
            if not pk or len(pk) < 3:
                continue
            ppath = pinfo.get("path")
            if not isinstance(ppath, Path) or not ppath.is_file():
                continue
            rp = ppath.resolve()
            if rp in seen_paths or rp in seen_prop_paths:
                continue
            if re.search(rf"\b{re.escape(pk)}\b", shot_prop_blob):
                seen_prop_paths.add(rp)
                matched_props.append(pinfo)
        # Prefer dynamic backdrops first (e.g. Saturn, Moon, Mars), then hero props.
        # Keep hero prop attachments to at most 1 on regular shots (and 0 on wide shots lacking a set plate)
        # so standalone prop plates never hijack an entire room/set shot.
        shot_type_up = str(tshot.get("type") or "").strip().upper()
        max_hero_props = 2 if shot_type_up == "INSERT" else (0 if (shot_type_up in ("WS", "ELS", "LS") and set_img_path is None) else 1)
        matched_props.sort(key=lambda x: (0 if x.get("kind") == "backdrop" else 1, str(x.get("name") or "")))
        hero_props_added = 0
        for pinfo in matched_props:
            if len(ref_imgs) >= max_refs:
                break
            if pinfo.get("kind") != "backdrop":
                if hero_props_added >= max_hero_props:
                    continue
                hero_props_added += 1
            ppath = pinfo["path"]
            ref_imgs.append(ppath)
            seen_paths.add(ppath.resolve())
            pname = str(pinfo.get("name") or ppath.stem)
            pkind = str(pinfo.get("kind") or "prop")
            try:
                purl = f"/file/{ctx['slug']}/{ppath.relative_to(ctx['pd']).as_posix()}"
            except ValueError:
                purl = ""
            if pkind == "backdrop":
                legend_parts.append(
                    f"Image {len(ref_imgs)} = LOCKED STEP 10 BACKDROP ({pname}) — match EXACT celestial/sky backdrop colors, features & lighting from Image {len(ref_imgs)}"
                )
            else:
                legend_parts.append(
                    f"Image {len(ref_imgs)} = LOCKED STEP 10 PROP ({pname}) — match its shape, materials & colors, NOT its "
                    "size: keep the real size and place the shot describes"
                )
            prop_refs_used.append({"name": pname, "kind": pkind, "url": purl, "file": ppath.name})

    ref_legend = ""
    if legend_parts:
        ref_legend = (
            "ATTACHED VISUAL REFERENCES (STRICT IDENTITY & CONTINUITY LOCK): " + "; ".join(legend_parts) + ". "
            "Render ONE single full-frame shot; never copy the references' layout into panels, borders or a multi-image page.\n"
        )

    suggested_angle_move = ""
    # The ComfyUI `angles` app only re-angles Image 1 and ignores every other reference. Use it only when Image 1
    # already holds the shot's content: an earlier keyframe of this scene, or the empty set for a shot with nobody
    # in it. Re-angling the set plate dropped the cast (S003-05 rendered an empty field) and re-angling a close-up's
    # face crop produced a portrait turnaround card instead of the shot.
    image1 = ref_imgs[0].resolve() if ref_imgs else None
    src_shot = shots_by_id.get(primary_ref_id) or {}
    same_cast = {str(c).upper() for c in (src_shot.get("characters") or [])} == {c.upper() for c in resolved_chars}
    image1_is_shot = primary_ref_png is not None and image1 == primary_ref_png.resolve() and same_cast
    # The empty set is only the whole shot when the shot adds no props either: S006-02 (the fox's POV of the stone)
    # re-angled the plain field plate and lost the stone it is about.
    image1_is_empty_set = (
        set_img_path is not None
        and image1 == set_img_path.resolve()
        and not resolved_chars
        and not [p for p in ((target_shot or {}).get("props") or []) if str(p).strip()]
    )
    if continuity_mode == "scene_cut" and primary_ref_png is not None and (image1_is_shot or image1_is_empty_set):
        suggested_angle_move = map_shot_to_angles_move(target_shot, shots_by_id.get(primary_ref_id), prompt)

    effective_negatives = str(ctx.get("style_negatives") or "")
    if not resolved_chars and not char_refs_used:
        empty_guard = "eyes, googly eyes, faces, cartoon faces on pillows, anthropomorphic furniture, extra creatures"
        effective_negatives = ", ".join(x for x in (effective_negatives, empty_guard) if x)
    elif char_refs_used and not is_cu and (set_img_path is not None or primary_ref_png is not None):
        # Architectural & Inter-Character Scale Lock: prevent full-frame character turnarounds from rendering as giants!
        has_adult = False
        has_child = False
        has_dog = False
        has_toy = False
        for c_info in char_refs_used:
            cn = str(c_info.get("name") or "")
            rec = ctx["cast_profiles"].get(cn.lower()) or {}
            blob = f"{cn} {rec.get('token', '')} {rec.get('archetype', '')}".lower()
            if any(w in blob for w in ("stuffed", "plush", "toy", "rag doll", "doll", "action figure", "foot-tall")):
                has_toy = True
            elif any(w in blob for w in ("dog", "labrador", "puppy", "cat", "kitten", "hound", "retriever")):
                has_dog = True
            elif any(w in blob for w in ("boy", "girl", "child", "kid", "toddler", "5-year-old", "4-year-old", "3-year-old", "6-year-old", "7-year-old", "waist-high")):
                has_child = True
            else:
                has_adult = True
        char_names_list = [str(ci.get("name") or "").strip() for ci in char_refs_used if str(ci.get("name") or "").strip()]
        if len(char_names_list) == 1:
            count_rule = f"EXACTLY ONE SINGLE CHARACTER IN FRAME ({char_names_list[0]} ONLY — depict ONE moment in time with ONE single figure, NEVER duplicate or clone {char_names_list[0]})."
            scale_neg = "duplicate person, clone, two people, second figure, giant character, oversized person, head touching doorway top, towering figure, disproportionate scale, miniature furniture, horse-sized dog, giant dog"
        else:
            count_rule = f"EXACTLY {len(char_names_list)} CHARACTERS IN FRAME ({', '.join(char_names_list)} ONLY — depict ONE single moment in time with ZERO duplicate clones)."
            scale_neg = "duplicate character, clone figure, giant character, oversized person, head touching doorway top, towering figure, disproportionate scale, miniature furniture, horse-sized dog, giant dog"

        if not any(is_human_character(ctx, n) for n in char_names_list):
            # Animals / creatures only: the room-and-doorway rules below describe people indoors ("an adult stands
            # 5'4\"", "kitchen counters") and only use up the prompt budget. Use a real-world animal scale rule instead.
            count_rule = count_rule.replace("CHARACTER IN FRAME", "ANIMAL IN FRAME").replace("CHARACTERS IN FRAME", "ANIMALS IN FRAME")
            scale_rules_animal = [
                count_rule,
                "TRUE ANIMAL SCALE: draw each animal at its real-world size against the ground, grass and objects in Image 1 "
                "and against the other animals as the shot describes; never enlarge an animal to fill the frame unless the shot is a close-up.",
            ]
            continuity_prefix = continuity_prefix + " ".join(scale_rules_animal) + "\n"
            animal_neg = "duplicate animal, cloned animal, extra animals, giant animal, animal standing upright like a person, clothing on animals"
            effective_negatives = ", ".join(x for x in (effective_negatives, animal_neg) if x)
            has_adult = has_child = has_dog = has_toy = False
            scale_rules: list[str] = []
        else:
            scale_rules = [
                count_rule,
                "REAL-WORLD ARCHITECTURAL SCALE (CRITICAL): Scale character height realistically DOWN to true real-world proportions relative to the doors, kitchen counters, dining table, and sofa in Image 1 — NEVER draw characters giant or towering near doorways/ceilings.",
            ]
        if has_adult:
            scale_rules.append(
                "An adult stands ~5'4\" tall: leave 1.5–2 feet of clear opening space ABOVE the adult's head below the top of interior doorways/archways, with hips aligned to dining-table/kitchen-counter height and knees aligned to sofa-seat height."
            )
        if has_child:
            scale_rules.append(
                "A young child stands ~3'6\" tall (waist-high to an adult, top of head near dining-tabletop or sofa-backrest height)."
            )
        if has_dog:
            scale_rules.append(
                "A Labrador dog stands ONLY ~2 feet tall at the shoulder (knee-high to an adult woman, top of the dog's head below Mom's waist/hip and below dining-tabletop height — NEVER as tall as a human or horse-sized, standing solidly on all four paws on the floor)."
            )
        if has_toy:
            scale_rules.append(
                "A toy or rag doll is small (~10–14 inches tall, hand-sized relative to dining chairs and sofa cushions)."
            )
        if scale_rules:
            continuity_prefix = continuity_prefix + " ".join(scale_rules) + "\n"
            effective_negatives = ", ".join(x for x in (effective_negatives, scale_neg) if x)

    # Small Prop Scale & Surface Contact Lock (prevents giant mugs on the floor rug or bathtub-sized dog bowls)
    low_p_props = (prompt or "").lower()
    if re.search(r"\b(mug|teacup|tea\s+cup|coffee\s+cup|dog\s+bowl|steel\s+bowl|bowl|remote)\b", low_p_props):
        prop_rules: list[str] = []
        if re.search(r"\b(mug|teacup|tea\s+cup|coffee\s+cup)\b", low_p_props):
            prop_rules.append("A ceramic mug is small (~4 inches tall, palm-sized) resting solidly flat ON a wooden table surface (NEVER giant, NEVER sitting on the floor rug).")
        if re.search(r"\b(dog\s+bowl|steel\s+bowl|bowl)\b", low_p_props):
            prop_rules.append("A stainless steel dog bowl is small (~8 inches wide, ~3 inches high) resting flat on the floor (NEVER bathtub-sized, NEVER stood inside by a person).")
        if prop_rules:
            continuity_prefix = continuity_prefix + "PROP SCALE & SURFACE CONTACT: " + " ".join(prop_rules) + "\n"
            prop_neg = "giant mug, oversized mug, mug on floor, mug on rug, giant dog bowl, bathtub bowl, oversized bowl, floating prop"
            effective_negatives = ", ".join(x for x in (effective_negatives, prop_neg) if x)

    # Interior Weather Boundary: when an indoor (INT.) scene mentions rain/snow/storm,
    # keep the indoor air, walls, furniture, and camera lens completely dry and crisp
    # (using positive dry-room tokens for CFG=1 models + explicit negative guards).
    is_interior_scene = bool(
        re.search(r"\bINT\.", heading or "", re.IGNORECASE)
        or re.search(r"\b(living room|kitchen|bedroom|hallway|office|classroom|cabin|bridge|indoors?|interior)\b", f"{heading} {set_loc_lbl}", re.IGNORECASE)
    ) and not re.search(r"^\s*EXT\.", heading or "", re.IGNORECASE)
    has_exterior_weather = bool(
        re.search(r"\b(rain|rainy|raining|raindrops?|rivulets?|drizzle|downpour|storm|snow|snowing|sleet|hail)\b", prompt or "", re.IGNORECASE)
    )
    if is_interior_scene and has_exterior_weather:
        is_night_weather = bool(re.search(r"\b(midnight|night|late\s+night)\b", f"{heading} {prompt}", re.IGNORECASE))
        outdoor_sky = "dark nighttime rain confined strictly outdoors beyond the pitch-black window pane" if is_night_weather else "overcast weather confined strictly outdoors beyond the existing window pane"
        continuity_prefix = (
            continuity_prefix
            + f"DRY INDOOR ROOM & ARCHITECTURE LOCK: Keep every wall, open hallway, doorway, and existing window in the exact positions of the attached set plate without adding or replacing openings. Keep the indoor ceiling, walls, hallway, furniture, and floor completely dry and spotless, with {outdoor_sky}.\n"
        )
        weather_neg = "rain inside room, indoor rain, rain on camera lens, wet lens, raindrops on screen, water streaks across frame, rain over furniture, rain on floor, extra windows, blocked hallway, rain overlay"
        effective_negatives = ", ".join(x for x in (effective_negatives, weather_neg) if x)

    # Era & Time-of-Day World Rules Lock: prevent period anachronisms (e.g., modern keyboards in 1940s)
    # and daylight leaks on NIGHT/MIDNIGHT scenes.
    try:
        import continuity_book as _cb_mod
        wr = _cb_mod.infer_era_and_time_world_rules(ctx["pd"], scene_heading=heading, shot_prompt=prompt)
    except Exception:
        wr = {}
    if wr.get("era_positive"):
        continuity_prefix = continuity_prefix + f"ERA & PERIOD LOCK ({wr.get('era', 'period')}): {wr['era_positive']}.\n"
    if wr.get("tod_positive"):
        continuity_prefix = continuity_prefix + f"LIGHTING & TIME-OF-DAY LOCK: {wr['tod_positive']}.\n"
    if wr.get("negative_rules"):
        effective_negatives = ", ".join(x for x in (effective_negatives, wr["negative_rules"]) if x)

    import world_rules                                         # the user's own rules, those that apply to this shot
    mine = world_rules.quietly(ctx["pd"], world_rules.KEYFRAMES, names=resolved_chars, place=f"{heading} {set_loc_lbl}", text=prompt or "")
    if mine["say"]:
        continuity_prefix = continuity_prefix + f"WORLD RULES: {mine['say']}.\n"
    if mine["avoid"]:
        effective_negatives = ", ".join(x for x in (effective_negatives, mine["avoid"]) if x)

    # Strict Monochrome guard for Film Noir (B&W) projects
    look_blob = f"{ctx.get('look', '')} {ctx.get('style_prefix', '')}"
    if re.search(r"\b(?:noir[\s_-]*bw|film[\s_-]*noir|black[\s_-]*and[\s_-]*white|b&w|monochrome|grayscale)\b", look_blob, re.I) and "full color" not in look_blob.lower():
        continuity_prefix = continuity_prefix + "STRICT MONOCHROME B&W LOCK: Render purely in black-and-white silver-halide grayscale with zero color.\n"
        effective_negatives = ", ".join(
            x for x in (effective_negatives, "color, full color, colorful, vibrant colors, red, blue, green, yellow, sepia, warm tint, colored lighting") if x
        )

    # Interior Neon Boundary & Garbled-Sign / Glitch Artifact Guard
    if is_interior_scene:
        if re.search(r"\bneon\b", f"{heading} {prompt}", re.IGNORECASE):
            continuity_prefix = (
                continuity_prefix
                + "INTERIOR NEON BOUNDARY: Any neon light is strictly colored glow shining from outdoors through the window — NEVER hang or mount a physical neon sign on an interior room wall.\n"
            )
        effective_negatives = ", ".join(
            x for x in (
                effective_negatives,
                "neon sign inside room, glowing sign on interior wall, outdoor street sign indoors",
            ) if x
        )
    effective_negatives = ", ".join(
        x for x in (
            effective_negatives,
            "garbled text, misspelled neon sign, gibberish letters, distorted lettering, horizontal glitch streaks, scanline artifacts, black cloth over face",
        ) if x
    )

    # Always enforce Face/Age/Grooming consistency and Anti-Clone guard whenever character refs are attached
    # (even on close-ups or shots without a set plate).
    if char_refs_used:
        c_names = [str(ci.get("name") or "").strip() for ci in char_refs_used if str(ci.get("name") or "").strip()]
        if len(c_names) == 1:
            if "NEVER duplicate or clone" not in continuity_prefix:
                continuity_prefix = (
                    continuity_prefix
                    + f"EXACTLY ONE SINGLE CHARACTER IN FRAME ({c_names[0]} ONLY — NEVER duplicate or clone {c_names[0]}).\n"
                )
            effective_negatives = ", ".join(x for x in (effective_negatives, "duplicate person, clone, two people, second figure") if x)
        # Prevent actor age-swap / sudden white beard when character's locked profile is not bearded/elderly
        has_unbearded_human = False
        for cn in c_names:
            rec = ctx["cast_profiles"].get(cn.lower()) or {}
            blob = f"{cn} {rec.get('token', '')} {rec.get('archetype', '')}".lower()
            if re.search(r"\b(fox|panther|dog|labrador|puppy|cat|kitten|wolf|bear|bird|lion|tiger|rabbit|plush|stuffed|toy|doll|robot|creature|monster)\b", blob):
                continue
            if not re.search(r"\b(beard|bearded|white\s+beard|gray\s+beard|grey\s+beard|elderly|old\s+man|grandfather)\b", blob):
                has_unbearded_human = True
                break
        if has_unbearded_human:
            continuity_prefix = (
                continuity_prefix
                + "ACTOR IDENTITY & AGE LOCK: Keep the exact face, age, and grooming of the attached character reference — never age the actor or add a beard.\n"
            )
            effective_negatives = ", ".join(
                x for x in (effective_negatives, "sudden beard, white beard, gray beard, elderly man, actor swap, different face") if x
            )

    return {
        "ref_imgs": ref_imgs,
        "init_image": init_image,
        "init_strength": init_strength,
        "auto_strength": auto_strength,
        "scene_seed": scene_seed,
        "ref_legend": ref_legend,
        "continuity_prefix": continuity_prefix,
        "continuity_mode": continuity_mode,
        "suggested_angle_move": suggested_angle_move,
        "prev_shot_ref": prev_shot_ref,
        "anchor_shot_ref": anchor_ref,
        "primary_ref_id": primary_ref_id,
        "char_refs_used": char_refs_used,
        "set_ref_used": set_ref_used,
        "prop_refs_used": prop_refs_used,
        "resolved_characters": resolved_chars,
        "style_negatives": effective_negatives,
    }


def sync_unlocked_prompts(
    slug: str,
    pd: Path,
    *,
    target_scene: str = "",
    overwrite_user_edited: bool = False,
) -> dict[str, Any]:
    """Rebuild and persist Step 18 prompts in `keyframes_v2.json` from live Steps 02-14 context (never once Step 18 is
    approved and locked)."""
    import step_lock
    if step_lock.is_locked(pd, 18):
        return {"updated": 0, "skipped_locked": 0, "skipped_user_edited": 0, "step_locked": True}
    sl_path = pd / "shots" / "shotlist.json"
    if not sl_path.is_file():
        return {"updated": 0, "skipped_locked": 0, "skipped_user_edited": 0}
    try:
        sl_data = json.loads(sl_path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {"updated": 0, "skipped_locked": 0, "skipped_user_edited": 0}

    from studio_app import keyframe_store

    meta = keyframe_store.load(pd)
    locked_ids = {str(x) for x in (meta.get("locked") or [])}
    user_edited_ids = {str(x) for x in (meta.get("user_edited") or [])}
    prompts: dict[str, Any] = dict(meta.get("prompts") or {})

    ctx = load_keyframe_project_context(slug, pd)
    updated_count = 0
    changed: list[str] = []
    skipped_locked = 0
    skipped_user_edited = 0
    for sc in sl_data.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        sc_id = str(sc.get("id") or sc.get("scene") or "S001")
        if target_scene and sc_id != target_scene:
            continue
        heading = str(sc.get("heading") or "")
        for idx, sh in enumerate(sc.get("shots") or [], start=1):
            if not isinstance(sh, dict):
                continue
            n = int(sh.get("n") or idx)
            sid = f"{sc_id}-{n:02d}"
            if sid in locked_ids:
                skipped_locked += 1
                continue
            if sid in user_edited_ids and not overwrite_user_edited:
                skipped_user_edited += 1
                continue
            info = build_shot_keyframe_info(sh, sc_id, heading, ctx)
            prompts[sid] = info["default_prompt"]
            changed.append(sid)
            if overwrite_user_edited:
                user_edited_ids.discard(sid)
            updated_count += 1

    meta["prompts"] = prompts
    if overwrite_user_edited:
        meta["user_edited"] = sorted(user_edited_ids)
    keyframe_store.save(pd, meta, changed)          # keyframes_v2.json and each shot's prompt file
    return {
        "updated": updated_count,
        "skipped_locked": skipped_locked,
        "skipped_user_edited": skipped_user_edited,
    }
