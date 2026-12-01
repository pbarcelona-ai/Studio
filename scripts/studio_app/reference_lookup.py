"""Behind-the-scenes web reference lookup for Studio image prompt grounding.

Fetches concise, real-world visual/anatomical/habitat characteristics for any
unknown creature, animal, plant, object, or natural habitat (e.g. "grasshopper",
"fox burrow", "mangrove swamp") via the public Wikipedia API, caches results on
disk, and fails gracefully if offline so prompt generation is never blocked.
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

log = logging.getLogger("studio.reference_lookup")

_CACHE_TTL_SEC = 30 * 24 * 3600  # 30 days
_USER_AGENT = "NeonStudio/1.0 (visual-reference-lookup)"
_TIMEOUT_SEC = 4.0

_SKIP_GENERIC_TERMS = frozenset({
    "man", "woman", "boy", "girl", "child", "person", "character", "hero", "villain",
    "room", "house", "street", "city", "town", "interior", "exterior", "scene", "set",
    "main", "view", "establishing", "establishing view", "location", "background",
})


def _cache_path() -> Path:
    root = Path(__file__).resolve().parents[2]
    cache_dir = root / "projects" / "_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "reference_lookup_cache.json"


def _load_cache() -> dict[str, Any]:
    p = _cache_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(data: dict[str, Any]) -> None:
    try:
        _cache_path().write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log.debug("reference_lookup cache save skipped: %s", e)


def _clean_term(raw: str) -> str:
    s = re.sub(r"^(?:the|a|an)\s+", "", str(raw or "").strip(), flags=re.I)
    s = re.sub(r"\s*[-–—].*$", "", s).strip()
    s = re.sub(r"[^a-zA-Z0-9\s'-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _fetch_json(url: str) -> dict[str, Any] | None:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT_SEC) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else None
    except Exception as e:
        log.debug("reference_lookup fetch failed (%s): %s", url, e)
        return None


def _wiki_summary(term: str, kind: str = "general") -> str:
    """Query Wikipedia summary + search API and return a concise visual-fact blurb."""
    # 1. Try direct exact page title first (e.g. "Grasshopper", "Burrow", "Red fox")
    direct_title = term.strip().replace(" ", "_")
    sdata = _fetch_json("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(direct_title))
    extract = ""
    if sdata and sdata.get("type") != "disambiguation":
        extract = str(sdata.get("extract") or "").strip()

    # 2. Fallback to Wikipedia search if direct title missed or was a disambiguation page
    if not extract:
        search_url = (
            "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=3&srsearch="
            + urllib.parse.quote(term)
        )
        data = _fetch_json(search_url)
        hits = ((data or {}).get("query") or {}).get("search") or []
        term_words = {w.lower() for w in re.findall(r"[a-zA-Z]{3,}", term)}
        title = ""
        for h in hits:
            if not isinstance(h, dict):
                continue
            cand_title = str(h.get("title") or "").strip()
            cand_words = {w.lower() for w in re.findall(r"[a-zA-Z]{3,}", cand_title)}
            if cand_title and (not term_words or (term_words & cand_words)):
                title = cand_title
                break
        if not title:
            return ""
        sdata = _fetch_json("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")))
        extract = str((sdata or {}).get("extract") or "").strip()

    if not extract:
        return ""
    # Strip parenthetical pronunciation/taxonomy clutter and keep first 1-2 sentences (<= 220 chars)
    extract = re.sub(r"\s*\([^)]{1,120}\)", "", extract)
    extract = re.sub(r"\s+", " ", extract).strip()
    sentences = re.split(r"(?<=[.!?])\s+", extract)
    out = ""
    for sent in sentences[:2]:
        cand = f"{out} {sent}".strip() if out else sent
        if len(cand) <= 220:
            out = cand
        elif not out:
            out = sent[:217].rsplit(" ", 1)[0].rstrip(",;:") + "."
            break
    return out


def lookup_visual_facts(term: str, *, kind: str = "general") -> str:
    """Return a concise real-world visual/anatomical/habitat reference string for `term`.

    `kind` is one of ``"creature"``, ``"habitat"``, or ``"general"``.
    Results are cached on disk; returns ``""`` if the term is too generic or offline.
    """
    cleaned = _clean_term(term)
    if not cleaned or cleaned.lower() in _SKIP_GENERIC_TERMS or len(cleaned) < 3:
        return ""

    cache_key = f"{kind}:{cleaned.lower()}"
    cache = _load_cache()
    now = int(time.time())
    entry = cache.get(cache_key)
    if isinstance(entry, dict) and (now - int(entry.get("ts") or 0)) < _CACHE_TTL_SEC:
        return str(entry.get("summary") or "")

    summary = _wiki_summary(cleaned, kind=kind)
    cache[cache_key] = {"ts": now, "summary": summary}
    _save_cache(cache)
    return summary
