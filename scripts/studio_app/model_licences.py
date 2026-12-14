"""Help > About: the licences of the AI models Studio can use, grouped by licence. Nowhere else on the page speaks of them.

The sound and upscale engines (engines.ENGINES) and the apps' model files (apps/*/app.json) say theirs; the rest is in OTHERS.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import engines

APPS = Path(__file__).resolve().parents[2] / "apps"
# (licence, model) of the models neither catalog has
OTHERS = (("MiniMax H3 Community License", "Pika H3 Flex and Flex Turbo"), ("Apache-2.0", "Wan 2.1 and Wan 2.2"), ("Qwen Research License", "Qwen-Image-2.1"),
          ("Non-commercial use only", "FLUX.1-dev"))
# what is worth knowing before a film is published or sold: part of the licence's name -> one sentence
NOTES = (("minimax h3", "Does not cover use in the USA, EU, UK or South Korea without MiniMax's permission. Read it before publishing or selling."),
         ("non-commercial", "Not for work you sell or that promotes a business."), ("research lic", "For research; check it before publishing or selling."),
         ("unknown", "Ask the author before publishing or selling."), ("not stated", "Ask the author before publishing or selling."),
         ("community", "Has conditions of its own: read it before publishing or selling."), ("kommunity", "Has conditions of its own: read it before publishing or selling."))


def note(licence: str) -> str:
    low = licence.lower()
    return next((text for part, text in NOTES if part in low), "")


def listing() -> list[dict[str, object]]:
    """[{licence, note, models}], the ones with a note first."""
    found: dict[str, set[str]] = {}

    def add(licence: str, model: str) -> None:
        name = "Non-commercial use only" if licence == engines.NC else licence
        found.setdefault(name[:1].upper() + name[1:], set()).add(model)

    for licence, model in OTHERS:
        add(licence, model)
    for e in engines.ENGINES.values():
        add(str(e["licence"]), str(e["label"]).split(" (")[0].split(":")[0])
    for f in sorted(APPS.glob("*/app.json")):
        try:
            models = json.loads(f.read_text(encoding="utf-8")).get("models") or []
        except (OSError, ValueError, AttributeError):
            continue
        for m in models:
            if isinstance(m, dict) and m.get("repo") and m.get("license"):
                add(str(m["license"]), str(m["repo"]))
    rows = [{"licence": k, "note": note(k), "models": sorted(v, key=str.lower)} for k, v in found.items()]
    return sorted(rows, key=lambda x: (not x["note"], "minimax h3" not in str(x["licence"]).lower(), str(x["licence"]).lower()))
