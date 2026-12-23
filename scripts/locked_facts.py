"""Deterministic Locked-Fact Ledger: extracts explicit character traits, negations ('no collar'),
wardrobe, and ending keywords from the user's input so downstream steps cannot silently mutate them."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_STOPWORDS = {
    "the", "and", "that", "this", "with", "from", "into", "onto", "over", "under", "their", "there",
    "they", "them", "then", "than", "when", "what", "where", "which", "while", "will", "would", "could",
    "should", "have", "has", "had", "been", "were", "was", "are", "for", "not", "but", "all", "one", "two",
    "his", "her", "she", "him", "its", "out", "off", "back", "down", "just", "only", "very", "more", "some",
}

_NEG_ITEM_RE = re.compile(
    r"\b(?:no|without\s+(?:a|an|any)?|never\s+wears?)\s+([a-z][a-z\-]{2,24}(?:\s+[a-z][a-z\-]{2,20})?)\b",
    re.IGNORECASE,
)
_WEARS_RE = re.compile(
    r"\b(?:wears?|wearing|dressed\s+in)\s+([^.;!\n]{4,80})",
    re.IGNORECASE,
)


def _content_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in _STOPWORDS]


def extract_locked_facts(
    source_text: str,
    coverage: dict[str, Any] | None = None,
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract deterministic locked facts (negations, wardrobe, ending keywords) from source text & plan."""
    src = str(source_text or "").strip()
    negations: list[dict[str, str]] = []
    wardrobe: list[dict[str, str]] = []

    char_names: list[str] = []
    for c in ((coverage or {}).get("characters") or []):
        if isinstance(c, dict) and c.get("name"):
            char_names.append(str(c["name"]).strip())

    for sent in re.split(r"(?<=[.!?])\s+|\n+", src):
        s = " ".join(sent.split()).strip()
        if not s:
            continue
        matched_char = next((n for n in char_names if re.search(rf"\b{re.escape(n)}\b", s, re.I)), "")
        for m in _NEG_ITEM_RE.finditer(s):
            item = m.group(1).strip().lower()
            # Filter false generic negatives like "no way", "no time", "no one", "no problem"
            if item.split()[0] in ("way", "time", "one", "nobody", "problem", "idea", "reason", "need", "longer"):
                continue
            negations.append({"character": matched_char, "negated": item, "quote": s[:200]})
        for m in _WEARS_RE.finditer(s):
            wardrobe.append({"character": matched_char, "wears": m.group(1).strip(), "quote": s[:200]})

    paras = [p.strip() for p in re.split(r"\n\s*\n", src) if p.strip()]
    tail_src = paras[-1] if paras else ""
    ending_plan = str((plan or {}).get("ending") or "").strip()
    ending_keywords = list(dict.fromkeys(_content_words(f"{ending_plan} {tail_src}")))[:16]

    return {
        "negations": negations,
        "wardrobe": wardrobe,
        "ending_keywords": ending_keywords,
        "ending_text": ending_plan or tail_src[:300],
    }


def save_locked_facts(pdir: Path, facts: dict[str, Any]) -> Path:
    out = pdir / "readin" / "locked_facts.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def load_locked_facts(pdir: Path) -> dict[str, Any]:
    p = pdir / "readin" / "locked_facts.json"
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def check_ending_survived(scenes: list[dict[str, Any]], facts: dict[str, Any]) -> tuple[bool, str]:
    """Verify the final 1-2 screenplay scenes retain key concepts from the input/adaptation ending."""
    kws = [str(k).lower() for k in (facts.get("ending_keywords") or []) if k]
    if len(kws) < 3 or not scenes:
        return True, ""
    tail_text = " ".join(
        f"{sc.get('heading', '')} " + " ".join(str(el.get("text") or "") for el in (sc.get("elements") or []))
        for sc in scenes[-2:]
    ).lower()
    hits = [k for k in kws if re.search(rf"\b{re.escape(k)}\b", tail_text)]
    if not hits:
        return False, f"Final scenes do not reflect the planned ending ({facts.get('ending_text', '')[:100]})"
    return True, ""


def check_text_against_facts(text: str, char_name: str, facts: dict[str, Any]) -> list[str]:
    """Flag downstream descriptions that re-introduce an explicitly negated item (e.g. 'red collar' vs 'no collar')."""
    violations: list[str] = []
    low = (text or "").lower()
    c_low = (char_name or "").strip().lower()
    for neg in facts.get("negations") or []:
        owner = str(neg.get("character") or "").strip().lower()
        if owner and c_low and owner not in c_low and c_low not in owner:
            continue
        item = str(neg.get("negated") or "").strip().lower()
        if not item:
            continue
        head = item.split()[-1]
        if len(head) >= 4 and re.search(rf"\b{re.escape(head)}\b", low) and not re.search(
            rf"\b(?:no|without|never)\s+(?:[a-z]+\s+){{0,2}}{re.escape(head)}\b", low
        ):
            violations.append(f"contradicts locked fact 'no {item}' ({neg.get('quote', '')[:80]})")
    return violations
