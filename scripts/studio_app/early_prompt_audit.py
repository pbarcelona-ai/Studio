"""Early-stage AI & deterministic frame-by-frame / beat-by-beat prompt continuity auditor.

Catches prompt contradictions, prop teleportation, room-boundary leaks, scale drift,
wardrobe drift, and missing surfaces at the EARLIEST generation point of each upstream
piece of a prompt:

  - Step 05 (Coverage / Read-In): character identity/species/age/scale & event continuity
  - Step 06 (Scope & Format): runtime vs chapter/scene budget, pacing, rating alignment
  - Step 07 (Beats / Adaptation): scene-to-scene location, time-of-day, cast & prop flow
  - Step 08 (Screenplay): beat-by-beat & line-by-line action/dialogue/prop/surface continuity
  - Step 09 (Continuity Book): style-neutral character/location/prop tokens, relative scale & rooms
  - Step 14 (Shot List): full frame-by-frame shot continuity & scale (via `shot_continuity_audit`)

Structured around transparent audit principles:
  1. Per-criterion Scorecard (Pass / Needs Work / Fail + one-line reason)
  2. Severity-ordered issues (critical / major / minor) with exact target, field, and risk
  3. Targeted surgical fixes — NEVER auto-applying items flagged as `ambiguous` (flag instead of guessing)
  4. Explicit Blind Spots & Assumptions (e.g., missing Step 13 baselined sets, unspecified heights, offline mode)

Uses local Ollama first, then `gemini-3.8-flash` (fast `thinking_budget=0` JSON mode),
falling back cleanly to deterministic offline checks so automated pipelines & tests never block.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextlib
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import look_guard
import screenplay
from studio_app import audit_models
from studio_app import upstream_policy
from studio_app import step_home
from studio_app import step_numbers
from studio_app.audit_log import map_in_run, say

log = logging.getLogger("studio.early_prompt_audit")

EARLY_AUDIT_STEPS = (5, 6, 7, 8, 9, 14)   # audit ids are the pipeline step numbers
STEP_LABELS: dict[int, str] = {
    5: "Step 05: Coverage & Logline",
    6: "Step 06: Format & Runtime Scope",
    7: "Step 07: Story Structure & Beats",
    8: "Step 08: Screenplay",
    9: "Step 09: Continuity Book",
    14: "Step 14: Shot List",
}
_SEVERITY_RANK: dict[str, int] = {"critical": 0, "major": 1, "minor": 2}
_VALID_RATINGS = ("Pass", "Needs Work", "Fail")

_DOG_WORDS = ("dog", "labrador", "puppy", "hound", "retriever", "terrier", "poodle", "beagle", "canine")
_CHILD_WORDS = ("boy", "girl", "child", "kid", "toddler", "5-year-old", "4-year-old", "3-year-old", "waist-high")
def _is_kind(name: str, low_token: str, words: tuple[str, ...]) -> bool:
    """The character IS one (a child, a dog): its name says so ("The Girl"), or its description opens with it ("a
    young girl of eight", "a scruffy terrier"). Any mention was enough before: "leads the girl through the forest"
    (the fox) and "the girl's missing grandfather" each got a child's height (Hollywood fox short)."""
    nm = str(name or "").lower()
    alt = "|".join(re.escape(w) for w in words if w != "waist-high")
    if re.search(rf"\b(?:{alt})\b", nm):
        return True
    lead = re.sub(r"^[^,;:]{0,40}?\b(?:is|was)\s+", "", low_token.split(".")[0])     # "Sam is a 5-year-old boy"
    return bool(re.match(rf"^(?:{re.escape(nm)}\s*,?\s*)?(?:an?|the)?\s*(?:(?!(?:the|a|an|his|her|their)\b)[\w-]+[ ,]+){{0,4}}?"
                         rf"(?:{alt})\b(?!'s)", lead.strip()))


_TOY_WORDS = ("action figure", "rag doll", "stuffed", "plush", "toy", "foot-tall", "doll")
_VAGUE_PATTERN_RE = re.compile(r"\b(striped|plaid|checkered|patterned|polka[- ]dot|multicolou?red)\b", re.IGNORECASE)
_STYLE_BUZZ_RE = re.compile(
    r"(?i)\b(photo-?realistic|photoreal|hyper-?realistic|claymation|plasticine|3d|cgi|pixar|anime|manga|"
    r"cartoon\w*|watercolou?r|oil[- ]painting|illustrat\w*|render\w*|cel[- ]shad\w*|stop[- ]motion|unreal engine|octane)\b"
)

_AUDITOR_RULES_BLOCK = (
    "STRICT AUDITOR RULES:\n"
    "- Be objective and specific; zero vague praise or filler.\n"
    "- Order issues by severity ('critical' | 'major' | 'minor') and state concrete downstream 'risk'.\n"
    "- NEVER invent facts, furniture, props, or character traits not present in the source. "
    "If something is genuinely ambiguous, set '\"ambiguous\": true' and leave replacement text EMPTY so the human decides instead of guessing.\n"
    "- Include a 'blind_spots' list of unverified assumptions or missing context.\n"
)


def _norm_severity(val: Any, default: str = "major") -> str:
    s = str(val or "").strip().lower()
    return s if s in _SEVERITY_RANK else default


_GARMENT_RE = re.compile(
    r"\b(?:coat|overcoat|trench\s*coat|jacket|blazer|vest|waistcoat|shirt|blouse|sweater|cardigan|hoodie|dress|gown|skirt|"
    r"trousers|pants|jeans|slacks|shorts|stockings|tights|socks|boots|shoes|heels|sneakers|sandals|hat|fedora|cap|bonnet|"
    r"scarf|shawl|gloves|tie|bow\s*tie|suit|uniform|apron|robe|cloak|cape|veil|earrings|necklace|bracelet)s?\b",
    re.IGNORECASE,
)


def _added_garments(old: str, new: str) -> list[str]:
    """Garment words a rewrite adds that the original line did not have ('grey skirt, black stockings' added to a
    line about Arthur). Wording changes to clothes already named are not counted."""
    have = {re.sub(r"\s+", " ", m.group(0).lower()).rstrip("s") for m in _GARMENT_RE.finditer(str(old or ""))}
    added: list[str] = []
    for m in _GARMENT_RE.finditer(str(new or "")):
        g = re.sub(r"\s+", " ", m.group(0).lower()).rstrip("s")
        if g not in have and g not in added:
            added.append(g)
    return added


def _suggestion(fx: dict[str, Any], current: str, new: str) -> dict[str, Any]:
    """A fix the audit may not make itself (the step is approved and locked) becomes a question: use it, or keep yours."""
    have = fx.get("options") if isinstance(fx.get("options"), list) else []
    return {**fx, "highlight": fx.get("highlight") or current[:80], "options": have or [
        {"label": "Keep it as it is", "summary": "no change", "replacement_text": current},
        {"label": "Use the suggested text", "summary": new, "replacement_text": new}]}


def _make_issue(
    target: str,
    field: str,
    issue: str,
    *,
    severity: str = "major",
    risk: str = "",
    fixed: bool = False,
    ambiguous: bool = False,
    scene_id: str = "",
    line_index: int = -1,
    element_type: str = "",
    character: str = "",
    current_text: str = "",
    highlight: str = "",
    options: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "target": str(target or "").strip(),
        "field": str(field or "").strip(),
        "severity": _norm_severity(severity, "major"),
        "risk": str(risk or "").strip(),
        "issue": str(issue or "").strip(),
        "fixed": bool(fixed) and not bool(ambiguous),
        "ambiguous": bool(ambiguous),
        "needs_user_decision": bool(ambiguous),
    }
    if scene_id:
        item["scene_id"] = str(scene_id).strip()
    if line_index >= 0:
        item["line_index"] = int(line_index)
    if element_type:
        item["element_type"] = str(element_type).strip()
    if character:
        item["character"] = str(character).strip()
    if current_text:
        item["current_text"] = str(current_text)
    if highlight:
        item["highlight"] = str(highlight)
    clean_opts: list[dict[str, str]] = []
    if isinstance(options, list):
        for opt in options:
            if not isinstance(opt, dict):
                continue
            lbl = str(opt.get("label") or "").strip()
            rep = str(opt.get("replacement_text") or opt.get("text") or opt.get("value") or "").strip()
            summ = str(opt.get("summary") or opt.get("description") or "").strip()
            if str(field or "").strip().lower() in ("token", "description", "appearance") and look_guard.is_advice(rep):
                continue                                 # what to do about a description is not a description
            if rep and element_type and screenplay.damaged(rep) and not screenplay.damaged(current_text):
                continue                                 # words cut out of a sentence are no fix
            if lbl and (rep or opt.get("keep_original")):
                clean_opts.append({
                    "label": lbl,
                    "summary": summ,
                    "replacement_text": rep,
                })
    if ambiguous and not clean_opts and current_text:
        clean_opts = _fallback_conflict_options(current_text, highlight, issue)
    if clean_opts:
        item["options"] = clean_opts
    return item


def _stated(pd: Path) -> set[str]:
    """The words the input uses for its people, places, things and ending."""
    import story_facts
    d = story_facts.load(pd)
    facts = [f for k in ("characters", "places", "props") for c in d.get(k) or [] if isinstance(c, dict) for f in c.get("facts") or [] if isinstance(f, dict)]
    ending = d.get("ending") if isinstance(d.get("ending"), dict) else {}
    return {w for f in [*facts, ending] for w in re.findall(r"[a-z]{4,}", f"{f.get('text', '')} {f.get('quote', '')}".lower())}


def _story_lost(old: str, new: str, scene: str, stated: set[str]) -> list[str]:
    """Words of the story's own facts that a rewritten line takes out of its scene: the baker's flour-dusted shirt became copper-dusted,
    because no bakery was in the scene."""
    has = lambda t: set(re.findall(r"[a-z]{4,}", str(t).lower()))  # noqa: E731
    after = has(str(scene).replace(str(old), str(new), 1))
    return sorted(w for w in (has(old) & stated) - after if w.rstrip("s") not in after and w + "s" not in after)


def _of_another_line(els: list[Any], idx: int, new: str) -> bool:
    """A rewrite that is another line's text: put here, it would tell that line twice and lose this one (Tobias's entrance was
    overwritten by the description of the bench)."""
    import screenplay_check
    if not 0 <= idx < len(els) or not isinstance(els[idx], dict) or len(new.split()) < 6:
        return False
    own = screenplay_check.alike(new, str(els[idx].get("text") or ""))
    return any(screenplay_check.alike(new, str(e.get("text") or "")) > max(own, 0.5) for i, e in enumerate(els) if i != idx and isinstance(e, dict))


def _fallback_conflict_options(current_text: str, highlight: str, issue: str) -> list[dict[str, str]]:
    """Build concrete starter conflict options when an AI flags ambiguity without explicit options."""
    cur = str(current_text or "").strip()
    hl = str(highlight or "").strip()
    opts: list[dict[str, str]] = []
    at = cur.lower().find(hl.lower()) if hl else -1
    # only whole sentences are taken out: a phrase out of the middle left "lifts from the bench,. It sings", and took the robin's flight
    whole = at >= 0 and (at == 0 or cur[:at].rstrip()[-1:] in ".!?") and (hl[-1] in ".!?" or cur[at + len(hl):].strip() == "")
    if whole:
        removed = re.sub(re.escape(hl), "", cur, count=1, flags=re.IGNORECASE)
        removed = re.sub(r"\s{2,}", " ", removed).replace(" ,", ",").replace(" .", ".").strip(" ,;-")
        if removed and removed != cur:
            opts.append({
                "label": f"Remove conflicting phrase ('{hl[:36]}')",
                "summary": "Drops the conflicting detail from this line so downstream shots stay consistent.",
                "replacement_text": removed,
            })
    opts.append({
        "label": "Clarify & anchor in scene (edit below)",
        "summary": f"Revise this line directly to resolve: {issue[:120]}",
        "replacement_text": cur,
    })
    return opts


def _sort_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        issues,
        key=lambda x: (
            0 if x.get("ambiguous") else 1,
            _SEVERITY_RANK.get(_norm_severity(x.get("severity")), 1),
            str(x.get("target") or ""),
        ),
    )


def _dedupe_blind_spots(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        s = str(raw or "").strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def _build_scorecard(
    specs: list[tuple[str, tuple[str, ...], str]],
    issues: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Produce a per-criterion Pass / Needs Work / Fail scorecard from severity-tagged issues."""
    cards: list[dict[str, str]] = []
    for criterion, keywords, ok_reason in specs:
        matched = [
            it
            for it in issues
            if any(
                k in f"{it.get('field', '')} {it.get('target', '')} {it.get('issue', '')}".lower()
                for k in keywords
            )
        ]
        unresolved_crit = [it for it in matched if not it.get("fixed") and (it.get("ambiguous") or it.get("severity") == "critical")]
        unresolved_any = [it for it in matched if not it.get("fixed")]
        fixed_any = [it for it in matched if it.get("fixed")]
        if unresolved_crit:
            rating = "Fail"
            reason = f"{len(unresolved_crit)} critical/ambiguous item(s) need attention."
        elif unresolved_any:
            rating = "Needs Work"
            reason = f"{len(unresolved_any)} unresolved item(s) flagged."
        elif fixed_any:
            rating = "Needs Work"
            reason = f"{len(fixed_any)} issue(s) caught and auto-fixed."
        else:
            rating = "Pass"
            reason = ok_reason
        cards.append({"criterion": criterion, "rating": rating, "reason": reason})
    return cards


def _reports_path(pd: Path) -> Path:
    return pd / "early_audit_reports.json"


def load_reports(pd: Path) -> dict[str, Any]:
    p = _reports_path(pd)
    if not p.is_file():
        return {"steps": {}, "updated_at": 0.0}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("steps", {})
            return raw
    except (OSError, ValueError):
        pass
    return {"steps": {}, "updated_at": 0.0}


# --------------------------------------------------------------------------- findings the user dismissed
DISMISSED_FILE = "audit_dismissed.json"


def _finding_key(it: dict[str, Any]) -> str:
    """What makes a finding the same one in the next audit: what it is about and what it says. A screenplay line also
    counts with its text, since the same words can be said of two lines of one scene."""
    parts = [it.get("target"), it.get("field") or it.get("element_type"), it.get("scene_id"), it.get("issue")]
    line = it.get("line_index")
    if isinstance(line, int) and line >= 0:
        parts.append(it.get("current_text"))
    return "|".join(" ".join(str(p or "").lower().split()) for p in parts)


def _dismissed(pd: Path) -> dict[str, Any]:
    d = _read_json(pd / DISMISSED_FILE)
    return d if isinstance(d, dict) else {}


def _remember_dismissal(pd: Path, it: dict[str, Any], keep: bool) -> None:
    """The user kept the text as it is (keep), or changed their mind and applied a fix to a dismissed finding."""
    d, key = _dismissed(pd), _finding_key(it)
    if keep:
        d[key] = round(time.time(), 2)
    elif d.pop(key, None) is None:
        return
    _write_json(pd / DISMISSED_FILE, d)


def apply_dismissals(pd: Path, rep: dict[str, Any]) -> None:
    """A finding the user dismissed stays dismissed in every later audit: it is listed as such and asks nothing."""
    d = _dismissed(pd)
    n = 0
    for it in (rep.get("issues") or []) if d else []:
        if isinstance(it, dict) and not it.get("fixed") and _finding_key(it) in d:
            it.update(ambiguous=False, needs_user_decision=False, fixed=True, dismissed=True, resolved_by="user",
                      resolution_label="Dismissed")
            n += 1
    if n:
        rep["dismissed_count"] = n
        rep["ambiguous_count"] = sum(1 for i in rep["issues"] if isinstance(i, dict) and i.get("ambiguous"))
        rep["message"] = str(rep.get("message") or "").rstrip(". ") + f". {n} you dismissed earlier."


def save_step_report(pd: Path, step_num: int, report: dict[str, Any]) -> None:
    data = load_reports(pd)
    steps = data.get("steps")
    if not isinstance(steps, dict):
        steps = {}
    steps[str(step_num)] = report
    data["steps"] = steps
    data["updated_at"] = round(time.time(), 2)
    p = _reports_path(pd)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _ask_local(prompt: str, model: str, timeout: float) -> dict[str, Any]:
    """The JSON object a language model on this computer answers with; {} when it does not."""
    import bookkit
    msgs = [{"role": "system", "content": "You reply with one JSON object and nothing else."},
            {"role": "user", "content": prompt}]
    try:
        parsed = bookkit.hf_json(msgs, model, None, retries=1,
                                 chat=lambda m, md: bookkit.local_chat(m, md, temperature=0.2,
                                                                       timeout=max(120, int(timeout * 6))))
    except Exception as e:  # noqa: BLE001 - the caller asks the next model
        log.debug("audit model %s did not answer: %s", model, e)
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _call_ai_json(prompt: str, *, use_llm: bool = True, timeout: float = 40.0) -> tuple[dict[str, Any], str]:
    if not use_llm or os.environ.get("NEON_SKIP_EARLY_AUDIT_LLM", "").strip() in ("1", "true", "yes"):
        return {}, "deterministic"
    from studio_app import set_vision_sync

    t0 = time.time()
    with contextlib.suppress(Exception):
        import bookkit
        bookkit.free_gpu_for_writer()             # ComfyUI's models beside the 17 GB writer made each audit ~15x slower
    # The text is audited by the local writer (the model that wrote it, Qwen 27B), not by the small vision model: with
    # no picture, qwen2.5vl:7b audited Step 09 and auto-applied person rules to a robot ("not a singular solid colour":
    # its flaked paint and cable taken out) after the book was approved (2026-12-10). The vision model is the fallback.
    # The step's own audit model (picked under its model pull-down) goes first; the writer still answers when it cannot.
    picked = audit_models.current()
    if picked:
        say(f"Asking this step's audit model ({picked})…")
        parsed = _ask_local(prompt, picked, timeout)
        if parsed:
            say(f"The audit model answered in {time.time() - t0:.0f}s ({picked}).")
            return parsed, f"ollama:{picked}"
        say(f"No answer from {picked}.")
    say("Asking the local writer (Ollama)…")
    with contextlib.suppress(Exception):
        import bookkit
        model = bookkit.default_local_model()
        if model and model != picked:
            parsed = _ask_local(prompt, model, timeout)
            if parsed:
                say(f"The writer answered in {time.time() - t0:.0f}s ({model}).")
                return parsed, f"ollama:{model}"
    say("No answer from the local writer; asking the local vision model…")
    parsed, eng = set_vision_sync._call_ollama_vision_json(prompt, None, timeout=timeout)
    if parsed:
        say(f"The AI answered in {time.time() - t0:.0f}s ({eng}).")
        return parsed, eng
    import bookkit
    if bookkit.cloud_fallback_allowed():          # STUDIO_ALLOW_CLOUD_AI=1 only: never sends the story to the cloud by itself
        say("No answer from the local AI; asking Gemini…")
        parsed, eng = set_vision_sync._call_gemini_vision_json(prompt, None, timeout=timeout)
        if parsed:
            say(f"Gemini answered in {time.time() - t0:.0f}s.")
            return parsed, eng
    say("No AI answered; using the built-in checks only.")
    return {}, "deterministic"


def _record_sync_if_needed(pd: Path, slug: str, step_num: int, summary: str) -> None:
    with contextlib.suppress(Exception):
        from studio_app import workflow_sync

        workflow_sync.record_modification(pd, slug, step_num, summary)


def _read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data: Any, *, indent: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# ==============================================================================
# STEP 05: COVERAGE & READ-IN
# ==============================================================================
def _audit_step3(pd: Path, slug: str, *, use_llm: bool, auto_apply: bool, record_sync: bool) -> dict[str, Any]:
    cov_path = pd / "readin" / "coverage.json"
    cov = _read_json(cov_path)
    if not isinstance(cov, dict):
        return {
            "ok": True,
            "step": 5,
            "label": STEP_LABELS[5],
            "skipped": True,
            "engine": "deterministic",
            "issues_count": 0,
            "fixes_applied": 0,
            "ambiguous_count": 0,
            "scorecard": [],
            "blind_spots": ["No readin/coverage.json exists yet — coverage cannot be audited."],
            "issues": [],
            "message": "No readin/coverage.json yet — run Read It In first.",
        }

    issues: list[dict[str, Any]] = []
    blind_spots: list[str] = []
    fixes_applied = 0
    changed = False
    raw_chars = cov.get("characters")
    chars: list[Any] = raw_chars if isinstance(raw_chars, list) else []
    looks_before = look_guard.take(cov, ("characters",))

    # Deterministic check: ensure every character has non-empty description & clean identity
    for c in chars:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip()
        desc = str(c.get("description") or "").strip()
        if not name:
            continue
        if len(desc) < 12:
            issues.append(
                _make_issue(
                    name,
                    "description",
                    f"Character '{name}' has an overly brief coverage description — downstream prompts may guess wrong age/species/scale.",
                    severity="major",
                    risk="Steps 08, 09, 12, and 18 may invent inconsistent age, species, or height.",
                    fixed=False,
                    ambiguous=True,
                    character=name,
                    current_text=desc or f"{name} (no description)",
                    highlight=desc or name,
                    options=[
                        {
                            "label": f"Specify adult human scale & look for {name}",
                            "summary": "Locks species, approximate age, adult height (~5'6\"-5'10\"), and key visual traits.",
                            "replacement_text": f"{desc or name} — adult human (~5'7\" tall), everyday attire, distinctive facial features and hair",
                        },
                        {
                            "label": f"Specify young child scale & look for {name}",
                            "summary": "Locks child age and waist-high height (~3'6\") so downstream shots keep accurate proportions.",
                            "replacement_text": f"{desc or name} — young child (~3'6\" tall, waist-high to adults), expressive face, solid-color casual outfit",
                        },
                        {
                            "label": f"Specify animal / pet scale & breed for {name}",
                            "summary": "Locks species, breed/coloring, and knee-high (~2 ft at shoulder) relative scale.",
                            "replacement_text": f"{desc or name} — friendly pet (~2 ft tall at shoulder, knee-high to adults), distinct coat color",
                        },
                    ],
                )
            )
            blind_spots.append(f"Character '{name}' lacks explicit age/species/height in Step 05 coverage.")

    # Deterministic checks against rules/logline_def.md & rules/coverage_def.md
    logline_txt = str(cov.get("logline") or "").strip()
    logline_sents = [s for s in re.split(r"(?<=[.!?])\s+", logline_txt) if s.strip()] if logline_txt else []
    if len(logline_txt) < 20:
        issues.append(
            _make_issue(
                "coverage:logline",
                "logline",
                "Shortcoming: Logline is missing or too brief. ADD a concise 1-2 sentence logline with Protagonist (role + trait), Inciting Incident, Goal, Conflict/Obstacle, and Stakes.",
                severity="major",
                risk="Coverage fails to communicate the core premise and diagnostic structure.",
                fixed=False,
            )
        )
    elif len(logline_txt) > 300 or len(logline_sents) > 2:
        issues.append(
            _make_issue(
                "coverage:logline",
                "logline",
                f"Shortcoming: Logline is too long ({len(logline_txt)} chars, {len(logline_sents)} sentences). DELETE excess detail so it is a concise 1-2 sentence elevator pitch (<= 300 chars).",
                severity="minor",
                risk="Overlong loglines bury the protagonist, goal, conflict, and stakes.",
                fixed=False,
            )
        )
    synopsis_txt = str(cov.get("synopsis") or "").strip()
    if len(synopsis_txt) < 30:
        issues.append(
            _make_issue(
                "coverage:synopsis",
                "synopsis",
                "Shortcoming: Plot synopsis is missing or too brief. ADD a concise whole-plot synopsis from beginning to resolution.",
                severity="major",
                risk="Coverage lacks the full plot overview required before Story Scope and Breakdown.",
                fixed=False,
            )
        )
    verdict_val = str(cov.get("verdict") or "").strip()
    if verdict_val not in ("Pass", "Consider", "Recommend"):
        issues.append(
            _make_issue(
                "coverage:verdict",
                "verdict",
                "Shortcoming: Evaluative Coverage Verdict is missing or invalid. ADD a Verdict of 'Pass', 'Consider', or 'Recommend' with rationale.",
                severity="major",
                risk="Coverage lacks the executive recommendation/filter signal.",
                fixed=False,
            )
        )
    else:
        if not str(cov.get("verdict_reason") or "").strip():
            issues.append(
                _make_issue(
                    "coverage:verdict_reason",
                    "verdict_reason",
                    "Shortcoming: Coverage verdict_reason is missing. ADD a 1-sentence rationale explaining the verdict.",
                    severity="minor",
                    risk="Verdict lacks clear evaluative justification.",
                    fixed=False,
                )
            )
        if verdict_val == "Pass":
            issues.append(
                _make_issue(
                    "coverage:verdict",
                    "verdict",
                    "Coverage Verdict is 'Pass' (not ready for the next stage). Review structural/logline shortcomings before advancing to Step 06.",
                    severity="major",
                    risk="Advancing a 'Pass' script without addressing structural notes propagates plot issues downstream.",
                    fixed=False,
                )
            )
    cn = cov.get("coverage_notes") if isinstance(cov.get("coverage_notes"), dict) else {}
    missing_cn = [k for k in ("premise", "structure", "characters", "dialogue") if not str(cn.get(k) or "").strip()]
    if missing_cn:
        issues.append(
            _make_issue(
                "coverage:coverage_notes",
                "coverage_notes",
                f"Shortcoming: Coverage notes are missing {', '.join(missing_cn)}. ADD structured notes evaluating premise, structure, characters, and dialogue.",
                severity="minor",
                risk="Story evaluation is incomplete for development decisions.",
                fixed=False,
            )
        )

    engine = "deterministic"
    prompt = (
        "You are a Story Analyst & Continuity Script Supervisor auditing Step 05 (Coverage) for Logline & Story Coverage conformance BEFORE beats, screenplay, or shots are written.\n"
        "Audit strictly for:\n"
        "1. LOGLINE CONFORMANCE: Must concisely capture ALL 5 elements — Protagonist (role + defining trait), Inciting Incident, Goal, Conflict/Obstacle, and Stakes (what happens if they fail). If the story resists a clean logline, flag the structural shortcoming.\n"
        "2. COVERAGE CONFORMANCE: Must include a whole-plot Synopsis, Notes on Premise, Structure, Characters, and Dialogue, and an evaluative Verdict (Pass, Consider, or Recommend).\n"
        "3. CHARACTER & EVENT CONTINUITY: Every recurring character description must unambiguously state species, approximate age, and relative height/size. Flag contradictory traits or chronological/location jumps in key_events.\n"
        "For every shortcoming, state clearly what must be ADDED or DELETED to conform.\n"
        + _AUDITOR_RULES_BLOCK
        + "When '\"ambiguous\": true', ALSO include 'highlight' (verbatim offending substring from the current field) and "
        "'options' (2-3 concrete conflicting choices [{\"label\": \"Option A\", \"summary\": \"...\", \"replacement_text\": \"...\"}]).\n"
        + "Return ONLY valid JSON:\n"
        '{"issues": [{"target": "character name or logline/synopsis/verdict/notes/key_events", "field": "description|logline|synopsis|verdict|notes|key_events", '
        '"severity": "critical|major|minor", "issue": "shortcoming and what to ADD/DELETE to conform", "risk": "downstream impact", "ambiguous": false, '
        '"highlight": "exact offending phrase if ambiguous", '
        '"options": [{"label": "Option A", "summary": "...", "replacement_text": "..."}], '
        '"value": "optional corrected text (empty if advisory or ambiguous)"}], "blind_spots": ["optional missing context"]}\n'
        "If everything already conforms, return {\"issues\": [], \"blind_spots\": []}.\n\n"
        f"COVERAGE:\n{json.dumps(cov, ensure_ascii=False)[:14000]}"
    )
    ai_data, eng = _call_ai_json(prompt, use_llm=use_llm)
    if eng:
        engine = eng
    raw_ai_issues = ai_data.get("issues") if isinstance(ai_data, dict) else []
    if isinstance(raw_ai_issues, list):
        for item in raw_ai_issues:
            if not isinstance(item, dict) or not str(item.get("issue") or "").strip():
                continue
            target = str(item.get("target") or "").strip()
            field = str(item.get("field") or "").strip().lower()
            val = str(item.get("value") or "").strip()
            is_amb = bool(item.get("ambiguous") or item.get("needs_user_decision"))
            cur_val = ""
            if field == "logline":
                cur_val = str(cov.get("logline") or "")
            elif field == "key_events" and isinstance(cov.get("key_events"), list):
                cur_val = "\n".join(str(x) for x in cov["key_events"])
            elif field == "description" and target:
                for c in chars:
                    if isinstance(c, dict) and str(c.get("name") or "").strip().lower() == target.lower():
                        cur_val = str(c.get("description") or "")
                        break
            fixed = False
            if not auto_apply and val and not is_amb and cur_val and val != cur_val.strip() and field in ("logline", "description", "key_events"):
                is_amb, item = True, _suggestion(item, cur_val, val)
            if auto_apply and val and not is_amb:
                if field == "logline":
                    cov["logline"] = val
                    fixed = True
                    changed = True
                    fixes_applied += 1
                elif field == "synopsis":
                    cov["synopsis"] = val
                    fixed = True
                    changed = True
                    fixes_applied += 1
                elif field == "verdict" and val in ("Pass", "Consider", "Recommend"):
                    cov["verdict"] = val
                    fixed = True
                    changed = True
                    fixes_applied += 1
                elif field == "verdict_reason":
                    cov["verdict_reason"] = val
                    fixed = True
                    changed = True
                    fixes_applied += 1
                elif field.startswith("coverage_notes."):
                    subk = field.split(".", 1)[1].strip()
                    if subk in ("premise", "structure", "characters", "dialogue"):
                        if not isinstance(cov.get("coverage_notes"), dict):
                            cov["coverage_notes"] = {}
                        cov["coverage_notes"][subk] = val
                        fixed = True
                        changed = True
                        fixes_applied += 1
                elif field == "notes":
                    cov["notes"] = val
                    fixed = True
                    changed = True
                    fixes_applied += 1
                elif field == "description" and target and not look_guard.is_advice(val):
                    for c in chars:
                        if isinstance(c, dict) and str(c.get("name") or "").strip().lower() == target.lower():
                            c["description"] = val
                            fixed = True
                            changed = True
                            fixes_applied += 1
                            break
            raw_opts = item.get("options") if isinstance(item.get("options"), list) else None
            issues.append(
                _make_issue(
                    target or field,
                    field,
                    str(item["issue"]).strip(),
                    severity=_norm_severity(item.get("severity"), "major"),
                    risk=str(item.get("risk") or "Downstream beats and character tokens inherit coverage ambiguity.").strip(),
                    fixed=fixed,
                    ambiguous=is_amb,
                    character=target if field == "description" else "",
                    current_text=cur_val,
                    highlight=str(item.get("highlight") or "").strip(),
                    options=raw_opts,
                )
            )
    if isinstance(ai_data, dict) and isinstance(ai_data.get("blind_spots"), list):
        blind_spots.extend(str(x) for x in ai_data["blind_spots"])
    if engine == "deterministic":
        blind_spots.append("Offline deterministic check only — AI semantic review did not run.")

    issues, uncounted = look_guard.hold(pd, 5, cov, looks_before, issues, main="description", plain_target=True)
    fixes_applied -= uncounted
    changed = changed and fixes_applied > 0
    if changed and auto_apply:
        _write_json(cov_path, cov)
        if record_sync:
            _record_sync_if_needed(pd, slug, 5, f"Early prompt audit fixed {fixes_applied} coverage item(s)")

    sorted_issues = _sort_issues(issues)
    amb_count = sum(1 for it in sorted_issues if it.get("ambiguous"))
    scorecard = _build_scorecard(
        [
            ("Character Identity & Scale", ("description", "character", "species", "age", "height", "scale"), "Characters have clear visual identity and relative scale."),
            ("Premise & Event Flow", ("logline", "key_events", "event", "chronolog"), "Logline and key events flow without contradictions."),
        ],
        sorted_issues,
    )
    return {
        "ok": True,
        "step": 5,
        "label": STEP_LABELS[5],
        "engine": engine,
        "issues_count": len(sorted_issues),
        "fixes_applied": fixes_applied,
        "ambiguous_count": amb_count,
        "scorecard": scorecard,
        "blind_spots": _dedupe_blind_spots(blind_spots),
        "issues": sorted_issues,
        "message": (
            f"Step 05 Coverage audited ({engine}): {len(sorted_issues)} issue(s), {fixes_applied} auto-fixed"
            + (f", {amb_count} need decision." if amb_count else ".")
            if sorted_issues
            else f"Step 05 Coverage clean ({engine}) — no contradictions found."
        ),
    }


# ==============================================================================
# STEP 06: FORMAT & RUNTIME SCOPE
# ==============================================================================
def _audit_step4(pd: Path, slug: str, *, use_llm: bool, auto_apply: bool, record_sync: bool) -> dict[str, Any]:
    import production

    settings = production.load(pd)
    ch_idx = _read_json(pd / "chapters.json") or {}
    raw_chapters = ch_idx.get("chapters") if isinstance(ch_idx, dict) else None
    chapters: list[Any] = raw_chapters if isinstance(raw_chapters, list) else []
    total_words = sum(int(c.get("words") or 0) for c in chapters if isinstance(c, dict))
    n_chapters = len(chapters)
    target_min = float(settings.get("target_minutes") or 10.0)
    issues: list[dict[str, Any]] = []
    blind_spots: list[str] = []

    if n_chapters == 0:
        blind_spots.append("No chapters.json found yet — runtime-to-source pacing ratio could not be verified.")

    # Deterministic pacing/scope checks
    if n_chapters > 0 and target_min < max(2.0, n_chapters * 0.4):
        rec_min = round(min(180.0, max(target_min * 2.0, n_chapters * 0.6)), 1)
        mid_min = round(min(180.0, max(target_min * 1.5, n_chapters * 0.45)), 1)
        issues.append(
            _make_issue(
                "target_minutes",
                "target_minutes",
                f"Target runtime ({target_min:g} min) is tight for {n_chapters} chapters ({total_words:,} words); scenes may become overcrowded and cause abrupt prop/location jumps.",
                severity="major",
                risk="Compressing too many chapters into too few minutes causes teleporting locations and rushed transitions.",
                fixed=False,
                ambiguous=True,
                current_text=f"target_minutes: {target_min:g} (across {n_chapters} chapters / {total_words:,} words)",
                highlight=f"{target_min:g}",
                options=[
                    {
                        "label": f"Expand target runtime to {rec_min:g} min (Recommended)",
                        "summary": "Gives each chapter enough breathing room for smooth transitions and grounded sets.",
                        "replacement_text": f"{rec_min:g}",
                    },
                    {
                        "label": f"Moderate condensed runtime ({mid_min:g} min)",
                        "summary": "Balances tighter pacing while avoiding abrupt room-to-room cuts.",
                        "replacement_text": f"{mid_min:g}",
                    },
                    {
                        "label": f"Keep short highlight cut ({target_min:g} min)",
                        "summary": "Intentionally trims minor chapters to stay within your tight target duration.",
                        "replacement_text": f"{target_min:g}",
                    },
                ],
            )
        )
    if total_words > 0 and total_words < 1500 and target_min > 45:
        rec_short = round(max(3.0, min(20.0, total_words / 120.0)), 1)
        issues.append(
            _make_issue(
                "target_minutes",
                "target_minutes",
                f"Target runtime ({target_min:g} min) is very long for {total_words:,} source words; heavy invention may introduce ungrounded settings or props.",
                severity="major",
                risk="Over-expanding thin source text increases hallucinated sets and props downstream.",
                fixed=False,
                ambiguous=True,
                current_text=f"target_minutes: {target_min:g} (for {total_words:,} source words)",
                highlight=f"{target_min:g}",
                options=[
                    {
                        "label": f"Right-size runtime to {rec_short:g} min (Recommended)",
                        "summary": "Matches runtime tightly to the source word count to prevent invented filler.",
                        "replacement_text": f"{rec_short:g}",
                    },
                    {
                        "label": "Use medium expanded cut (25 min)",
                        "summary": "Allows moderate visual expansion while limiting hallucinated subplots.",
                        "replacement_text": "25",
                    },
                ],
            )
        )
    aspect = str(settings.get("aspect") or "").strip()
    if aspect not in ("16:9", "2.39:1", "9:16", "4:3", "1:1"):
        issues.append(
            _make_issue(
                "aspect",
                "aspect",
                f"Unusual aspect ratio '{aspect}' — verify framing consistency across Steps 13, 14, and 18.",
                severity="minor",
                risk="Non-standard aspect ratios may crop keyframe composition unexpectedly.",
                fixed=False,
                ambiguous=True,
                current_text=f"aspect: {aspect or '(blank)'}",
                highlight=aspect or "(blank)",
                options=[
                    {"label": "Standard Widescreen 16:9 (Recommended)", "summary": "Best compatibility across YouTube, TV, and storyboard generators.", "replacement_text": "16:9"},
                    {"label": "Vertical 9:16 (Shorts / Reels)", "summary": "Portrait framing for mobile-first vertical cinema.", "replacement_text": "9:16"},
                    {"label": "Classic 4:3", "summary": "Traditional animated / storybook framing.", "replacement_text": "4:3"},
                ],
            )
        )

    engine = "deterministic"
    if use_llm:
        cov = _read_json(pd / "readin" / "coverage.json") or {}
        if not cov:
            blind_spots.append("No Step 05 coverage.json yet — rating/tone alignment is unchecked.")
        prompt = (
            "You are a Film Producer auditing Step 06 (Scope & Format) settings against the source book coverage.\n"
            "Check if target_minutes, aspect ratio, rating, and faithfulness align cleanly with the book's scope & tone "
            "so downstream beats/screenplay/shots won't be cramped or padded with inconsistent scenes.\n"
            + _AUDITOR_RULES_BLOCK
            + "When '\"ambiguous\": true', include 'highlight' (offending value) and 'options' (2-3 choices with replacement_text set to the clean new setting value).\n"
            # an option the settings cannot take is refused when applied ("G" for a rating): name what they take
            + "replacement_text must be a value the setting accepts: rating one of " + ", ".join(production.RATINGS)
            + " (" + ", ".join(f"{k} = {v}" for k, v in production.RATINGS.items()) + "); aspect one of "
            + ", ".join(production.ASPECTS) + "; faithfulness one of " + ", ".join(production.FAITHFULNESS)
            + "; target_minutes a number of minutes.\n"
            + 'Return ONLY valid JSON: {"issues": [{"target": "target_minutes|rating|aspect|faithfulness", "severity": "critical|major|minor", "issue": "...", "risk": "...", "ambiguous": false, "highlight": "...", "options": [{"label": "...", "summary": "...", "replacement_text": "..."}]}], "blind_spots": ["..."]}\n'
            "If the scope settings fit well, return {\"issues\": [], \"blind_spots\": []}.\n\n"
            f"SETTINGS: {json.dumps(settings, ensure_ascii=False)}\n"
            f"BOOK STATS: {n_chapters} chapters, {total_words} words.\n"
            f"COVERAGE SUMMARY: {json.dumps({'logline': cov.get('logline', ''), 'genre': cov.get('genre', ''), 'tone': cov.get('tone', '')}, ensure_ascii=False)}"
        )
        ai_data, eng = _call_ai_json(prompt, use_llm=use_llm)
        if eng:
            engine = eng
        raw_ai = ai_data.get("issues") if isinstance(ai_data, dict) else []
        if isinstance(raw_ai, list):
            for item in raw_ai:
                if isinstance(item, dict) and str(item.get("issue") or "").strip():
                    tgt = str(item.get("target") or "scope").strip()
                    if tgt.lower() == "rating" and settings.get("rating_from") == "user":
                        blind_spots.append(f"Rating kept as you chose it ({settings.get('rating')}): {str(item['issue']).strip()[:160]}")
                        continue                  # the user's rating (Step 05, Make Full Film) is not the auditor's to change
                    cur_s = str(settings.get(tgt, "")) if tgt in settings else ""
                    raw_opts = item.get("options") if isinstance(item.get("options"), list) else None
                    issues.append(
                        _make_issue(
                            tgt,
                            tgt,
                            str(item["issue"]).strip(),
                            severity=_norm_severity(item.get("severity"), "major"),
                            risk=str(item.get("risk") or "Mismatched scope distorts scene pacing.").strip(),
                            fixed=False,
                            ambiguous=bool(item.get("ambiguous") or item.get("needs_user_decision")),
                            current_text=f"{tgt}: {cur_s}" if cur_s else "",
                            highlight=str(item.get("highlight") or cur_s).strip(),
                            options=raw_opts,
                        )
                    )
        if isinstance(ai_data, dict) and isinstance(ai_data.get("blind_spots"), list):
            blind_spots.extend(str(x) for x in ai_data["blind_spots"])
    else:
        blind_spots.append("Offline deterministic scope check only — tone/rating semantic review did not run.")

    sorted_issues = _sort_issues(issues)
    amb_count = sum(1 for it in sorted_issues if it.get("ambiguous"))
    scorecard = _build_scorecard(
        [
            ("Runtime & Pacing Fit", ("target_minutes", "runtime", "chapter", "pacing"), "Target runtime fits the source length."),
            ("Format & Rating Alignment", ("aspect", "rating", "faithfulness", "scope"), "Aspect ratio, rating, and faithfulness are consistent."),
        ],
        sorted_issues,
    )
    return {
        "ok": True,
        "step": 6,
        "label": STEP_LABELS[6],
        "engine": engine,
        "issues_count": len(sorted_issues),
        "fixes_applied": 0,
        "ambiguous_count": amb_count,
        "scorecard": scorecard,
        "blind_spots": _dedupe_blind_spots(blind_spots),
        "issues": sorted_issues,
        "message": (
            f"Step 06 Scope audited ({engine}): {len(sorted_issues)} advisory note(s)."
            if sorted_issues
            else f"Step 06 Scope clean ({engine}) — runtime, format & rating aligned."
        ),
    }


# ==============================================================================
# STEP 07: STORY STRUCTURE, BEATS & SCENE BREAKDOWN
# ==============================================================================
def _audit_step5(pd: Path, slug: str, *, use_llm: bool, auto_apply: bool, record_sync: bool) -> dict[str, Any]:
    import adaptation as ad

    plan = ad.load(pd)
    if not isinstance(plan, dict) or not isinstance(plan.get("scenes"), list) or not plan["scenes"]:
        return {
            "ok": True,
            "step": 7,
            "label": STEP_LABELS[7],
            "skipped": True,
            "engine": "deterministic",
            "issues_count": 0,
            "fixes_applied": 0,
            "ambiguous_count": 0,
            "scorecard": [],
            "blind_spots": ["No adaptation/adaptation.json scenes exist yet."],
            "issues": [],
            "message": "No adaptation/adaptation.json scenes yet — generate Beats / Read It In first.",
        }

    scenes: list[dict[str, Any]] = [s for s in plan["scenes"] if isinstance(s, dict)]
    issues: list[dict[str, Any]] = []
    blind_spots: list[str] = []
    fixes_applied = 0
    changed = False

    # Deterministic beat-to-beat checks
    for i, sc in enumerate(scenes):
        sid = str(sc.get("id") or f"S{i + 1:03d}")
        loc = str(sc.get("location") or "").strip()
        tod = str(sc.get("time_of_day") or "").strip()
        summary = str(sc.get("summary") or "").strip()
        if not loc:
            prev_loc = str(scenes[i - 1].get("location") or "").strip() if i > 0 else ""
            loc_opts: list[dict[str, str]] = []
            if prev_loc:
                loc_opts.append({
                    "label": f"Continue in previous location: '{prev_loc}'",
                    "summary": "Keeps continuous spatial flow from the preceding scene.",
                    "replacement_text": prev_loc,
                })
            loc_opts.append({
                "label": f"Set new interior location for {sid}",
                "summary": "Assign a concrete interior room name (edit below before applying).",
                "replacement_text": f"living room ({sc.get('title') or sid})",
            })
            issues.append(
                _make_issue(
                    sid,
                    "location",
                    f"Scene {sid} is missing a concrete location.",
                    severity="critical",
                    risk="Screenplay and Step 13 Sets will invent conflicting room names.",
                    fixed=False,
                    ambiguous=True,
                    scene_id=sid,
                    current_text=f"{sid} ({sc.get('title') or 'Untitled'}) — location: (blank)",
                    highlight="(blank)",
                    options=loc_opts,
                )
            )
        if not tod:
            if auto_apply and i > 0 and str(scenes[i - 1].get("time_of_day") or "").strip():
                sc["time_of_day"] = str(scenes[i - 1]["time_of_day"]).strip()
                changed = True
                fixes_applied += 1
                issues.append(
                    _make_issue(
                        sid,
                        "time_of_day",
                        f"Scene {sid} had blank time_of_day; inherited '{sc['time_of_day']}' from previous scene.",
                        severity="minor",
                        risk="Blank time-of-day causes lighting drift between consecutive scenes.",
                        fixed=True,
                    )
                )
            else:
                issues.append(
                    _make_issue(
                        sid,
                        "time_of_day",
                        f"Scene {sid} is missing time_of_day.",
                        severity="major",
                        risk="Lighting setup in Steps 08, 13, and 13 will be arbitrary.",
                        fixed=False,
                        ambiguous=True,
                        scene_id=sid,
                        current_text=f"{sid} ({sc.get('title') or 'Untitled'}) — time_of_day: (blank)",
                        highlight="(blank)",
                        options=[
                            {"label": "Morning daylight", "summary": "Soft natural morning light.", "replacement_text": "morning"},
                            {"label": "Afternoon daylight", "summary": "Warm balanced afternoon light.", "replacement_text": "afternoon"},
                            {"label": "Evening / golden hour", "summary": "Warm practical lamps / dusk lighting.", "replacement_text": "evening"},
                            {"label": "Night", "summary": "Dark exterior with interior practical lighting.", "replacement_text": "night"},
                        ],
                    )
                )
        if not summary:
            issues.append(
                _make_issue(
                    sid,
                    "summary",
                    f"Scene {sid} has an empty summary. ADD a complete-sentence scene breakdown with Goal, Conflict, Turning Point, and Outcome.",
                    severity="critical",
                    risk="Screenwriter has no beat action to adapt.",
                    fixed=False,
                    ambiguous=True,
                    scene_id=sid,
                    current_text=f"{sid} ({sc.get('title') or 'Untitled'}) — summary: (blank)",
                    highlight="(blank)",
                    options=[
                        {
                            "label": f"Draft beat summary from title '{sc.get('title') or sid}'",
                            "summary": "Write the concrete visual action & emotional turn for this scene below.",
                            "replacement_text": f"In {loc or 'the main setting'}, the characters carry out the key beat of '{sc.get('title') or sid}'.",
                        },
                    ],
                )
            )
        else:
            has_cam_cue = bool(ad._CAMERA_CUE_PREFIX_RE.match(summary))
            ends_incomplete = len(summary) > 15 and summary[-1] not in ".!?\"'"
            if has_cam_cue or ends_incomplete:
                fixed_sum = False
                # Step 07 is checked against itself and earlier steps only: the Step 08 screenplay (a later step)
                # is never read to rewrite the summary; a truncated summary is reported for the user to finish.
                if auto_apply and has_cam_cue:
                    cleaned_s = ad._CAMERA_CUE_PREFIX_RE.sub("", summary).strip()
                    if cleaned_s:
                        sc["summary"] = cleaned_s
                        fixed_sum = True
                        changed = True
                        fixes_applied += 1
                what_fix = []
                if has_cam_cue:
                    what_fix.append("DELETE raw camera directions (e.g. CLOSE ON / WIDE ON)")
                if ends_incomplete:
                    what_fix.append("DELETE mid-sentence truncation and ADD the complete ending showing what happens and changes")
                issues.append(
                    _make_issue(
                        sid,
                        "summary",
                        f"Shortcoming in {sid}: {'; '.join(what_fix)}.",
                        severity="major",
                        risk="Incomplete or camera-only scene summaries break narrative continuity and downstream screenplay/shot generation.",
                        fixed=fixed_sum,
                        scene_id=sid,
                        current_text=summary,
                    )
                )

        valid_scene_types = ("action", "dialogue", "transition", "set-piece")
        stype = str(sc.get("scene_type") or "").strip()
        if stype.lower() not in valid_scene_types:
            issues.append(
                _make_issue(
                    sid,
                    "scene_type",
                    f"Shortcoming in {sid}: missing or non-standard scene_type ({stype or 'blank'}). ADD one of: Action, Dialogue, Transition, Set-Piece.",
                    severity="minor",
                    risk="Pacing and visual treatment rely on knowing whether a scene is Action, Dialogue, Transition, or Set-Piece.",
                    fixed=False,
                    scene_id=sid,
                )
            )

        missing_bd = [k for k in ("purpose", "goal", "conflict", "turning_point", "outcome") if not str(sc.get(k) or "").strip()]
        raw_sb = sc.get("story_beats")
        valid_sb = [
            str(x).strip()
            for x in (raw_sb if isinstance(raw_sb, list) else [])
            if len(str(x or "").split()) >= 2 and str(x).strip().lower() not in ("(beat)", "beat")
        ]
        bad_sb = [
            str(x).strip()
            for x in (raw_sb if isinstance(raw_sb, list) else [])
            if str(x or "").strip() and (len(str(x).split()) < 2 or str(x).strip().lower() in ("(beat)", "beat"))
        ]
        if bad_sb:
            issues.append(
                _make_issue(
                    sid,
                    "story_beats",
                    f"Shortcoming in {sid}: story_beats contains 1-word mood tag or dialogue beat ({', '.join(bad_sb)}). DELETE static mood/pause tags and ADD multi-word moments of change (decision, realization, confrontation, new information).",
                    severity="minor",
                    risk="Mood labels and '(beat)' pauses are not structural story beats.",
                    fixed=False,
                    scene_id=sid,
                )
            )
        if missing_bd or not valid_sb:
            need_add = missing_bd + ([] if valid_sb else ["story_beats"])
            issues.append(
                _make_issue(
                    sid,
                    "story_beats",
                    f"Shortcoming in {sid}: missing {', '.join(need_add)}. ADD explicit Purpose, Goal, Conflict, Turning Point/Change, Outcome/Reaction, and multi-word Story Beats to conform to Scene Breakdown & Story Beat definitions.",
                    severity="minor",
                    risk="Without explicit beats of change and purpose/goal/conflict/outcome, scenes risk feeling static or lacking dramatic purpose.",
                    fixed=False,
                    scene_id=sid,
                )
            )
        if len(scenes) >= 4 and not str(sc.get("sequence") or "").strip():
            issues.append(
                _make_issue(
                    sid,
                    "sequence",
                    f"Shortcoming in {sid}: missing sequence grouping. ADD a sequence label grouping related scenes by theme, location, or plot thread.",
                    severity="minor",
                    risk="Multi-scene pacing and narrative cohesion are harder to track without sequence grouping.",
                    fixed=False,
                    scene_id=sid,
                )
            )

    # Deterministic check on Act-by-Act Story Beat Sheet (readin/beats.json) per rules/story_beat_def.md
    beats_doc = _read_json(pd / "readin" / "beats.json")
    if isinstance(beats_doc, dict) and isinstance(beats_doc.get("acts"), list):
        flat_beats = [
            (str(a.get("name") or f"Act {ai + 1}"), b)
            for ai, a in enumerate(beats_doc["acts"])
            if isinstance(a, dict)
            for b in (a.get("beats") or [])
            if isinstance(b, dict)
        ]
        for bi, (aname, bobj) in enumerate(flat_beats):
            bname = str(bobj.get("name") or f"Beat {bi + 1}").strip()
            if not str(bobj.get("viewer_expectation") or "").strip():
                issues.append(
                    _make_issue(
                        f"beat:{bname}",
                        "beats",
                        f"Shortcoming in {aname} / '{bname}': missing viewer_expectation. ADD the concrete payoff or information the viewer expects here.",
                        severity="minor",
                        risk="Weakens beat-to-beat audience momentum.",
                        fixed=False,
                    )
                )
            if bi < len(flat_beats) - 1 and not str(bobj.get("open_loop") or "").strip():
                issues.append(
                    _make_issue(
                        f"beat:{bname}",
                        "beats",
                        f"Shortcoming in {aname} / '{bname}': non-final beat is missing open_loop. ADD the dramatic question or tension pulling into the next beat.",
                        severity="minor",
                        risk="Scene/beat transitions risk feeling static without an open loop.",
                        fixed=False,
                    )
                )

    # AI scene-by-scene / beat-by-beat conformance & continuity check
    compact_scenes = [
        {
            "id": str(s.get("id") or ""),
            "title": str(s.get("title") or ""),
            "scene_type": str(s.get("scene_type") or ""),
            "sequence": str(s.get("sequence") or ""),
            "purpose": str(s.get("purpose") or ""),
            "location": str(s.get("location") or ""),
            "time_of_day": str(s.get("time_of_day") or ""),
            "characters": list(s.get("characters") or []),
            "goal": str(s.get("goal") or ""),
            "conflict": str(s.get("conflict") or ""),
            "turning_point": str(s.get("turning_point") or ""),
            "outcome": str(s.get("outcome") or ""),
            "story_beats": list(s.get("story_beats") or []),
            "summary": str(s.get("summary") or ""),
        }
        for s in scenes
    ]
    engine = "deterministic"
    prompt = (
        "You are a Story Editor & Continuity Script Supervisor auditing Step 07 (Story Outline & Scene-by-Scene Breakdown) against official Story Beat and Scene Breakdown definitions BEFORE the screenplay is written.\n"
        "Audit strictly for:\n"
        "1. SCENE BREAKDOWN CONFORMANCE: Every scene must be a self-contained unit with a clear beginning and end, Scene Type (Action/Dialogue/Transition/Set-Piece), Purpose, Goal, Conflict/Obstacle, Turning Point, Outcome/Reaction, Sequence grouping, and Show-Don't-Tell summary (flag exposition-telling, incomplete/truncated summaries, or raw camera cues like CLOSE ON/WIDE ON to DELETE/rewrite).\n"
        "2. STORY BEAT CONFORMANCE: Each scene's story_beats must be deliberate moments of change (decision, realization, confrontation, new information)—never static filler, 1-word mood tags, or dialogue '(beat)' pauses.\n"
        "3. EVALUATE & REVISE: Flag any filler scenes to DELETE, weak scenes to combine, or overloaded scenes to split.\n"
        "4. CONTINUITY: Unexplained location teleports, inconsistent room names, abrupt time-of-day contradictions, or characters/props appearing/disappearing.\n"
        "For every shortcoming, state clearly what must be ADDED or DELETED to conform.\n"
        + _AUDITOR_RULES_BLOCK
        + "When '\"ambiguous\": true', include 'highlight' (verbatim offending substring) and 'options' (2-3 conflicting choices [{\"label\": \"Option A\", \"summary\": \"...\", \"replacement_text\": \"...\"}]).\n"
        + "Return ONLY valid JSON:\n"
        '{"fixes": [{"scene": "S002", "field": "location|time_of_day|summary|scene_type|purpose|sequence|goal|conflict|turning_point|outcome|story_beats", "severity": "critical|major|minor", '
        '"issue": "shortcoming and what to ADD/DELETE to conform", "risk": "downstream impact", "ambiguous": false, "highlight": "...", '
        '"options": [{"label": "Option A", "summary": "...", "replacement_text": "..."}], '
        '"value": "corrected text or list of story_beats (empty if ambiguous)"}], '
        '"blind_spots": ["optional missing context"]}\n'
        "Only include real shortcomings or continuity issues. If consistent and conforming, return {\"fixes\": [], \"blind_spots\": []}.\n\n"
        f"SCENES:\n{json.dumps(compact_scenes, ensure_ascii=False)[:16000]}"
    )
    ai_data, eng = _call_ai_json(prompt, use_llm=use_llm)
    if eng:
        engine = eng
    raw_fixes = ai_data.get("fixes") if isinstance(ai_data, dict) else []
    if isinstance(raw_fixes, list):
        by_id = {str(s.get("id") or "").upper(): s for s in scenes}
        for fx in raw_fixes:
            if not isinstance(fx, dict) or not str(fx.get("issue") or "").strip():
                continue
            sid = str(fx.get("scene") or "").strip().upper()
            field = str(fx.get("field") or "").strip().lower()
            raw_val = fx.get("value")
            val = str(raw_val or "").strip() if not isinstance(raw_val, list) else ""
            is_amb = bool(fx.get("ambiguous") or fx.get("needs_user_decision"))
            fixed = False
            sc_obj = by_id.get(sid)
            cur_val = str(sc_obj.get(field) or "") if (sc_obj is not None and field) else ""
            if not auto_apply and not is_amb and sc_obj is not None and field:
                import adaptation as ad
                as_text = "; ".join(str(x).strip() for x in raw_val if str(x or "").strip()) if isinstance(raw_val, list) else val
                now = "; ".join(str(x) for x in sc_obj[field]) if isinstance(sc_obj.get(field), list) else cur_val
                if as_text and as_text != now.strip() and (field in sc_obj or field in ad.LIST_FIELDS):
                    is_amb, fx, cur_val = True, _suggestion(fx, now, as_text), now
            if auto_apply and not is_amb and sc_obj is not None:
                if field == "story_beats" and (isinstance(raw_val, list) or val):
                    sb_list = (
                        [str(x).strip() for x in raw_val if str(x or "").strip()]
                        if isinstance(raw_val, list)
                        else [x.strip() for x in val.split(";") if x.strip()]
                    )
                    if sb_list:
                        sc_obj["story_beats"] = sb_list
                        fixed = True
                        changed = True
                        fixes_applied += 1
                elif field in ("location", "time_of_day", "summary", "scene_type", "purpose", "sequence", "goal", "conflict", "turning_point", "outcome") and val:
                    if cur_val.strip() != val:
                        sc_obj[field] = val
                        fixed = True
                        changed = True
                        fixes_applied += 1
            raw_opts = fx.get("options") if isinstance(fx.get("options"), list) else None
            issues.append(
                _make_issue(
                    sid or "beats",
                    field,
                    str(fx["issue"]).strip(),
                    severity=_norm_severity(fx.get("severity"), "major"),
                    risk=str(fx.get("risk") or "Screenplay inherits broken location or beat continuity.").strip(),
                    fixed=fixed,
                    ambiguous=is_amb,
                    scene_id=sid,
                    current_text=cur_val,
                    highlight=str(fx.get("highlight") or "").strip(),
                    options=raw_opts,
                )
            )
    if isinstance(ai_data, dict) and isinstance(ai_data.get("blind_spots"), list):
        blind_spots.extend(str(x) for x in ai_data["blind_spots"])
    if engine == "deterministic":
        blind_spots.append("Offline deterministic check only — AI beat-to-beat continuity audit did not run.")

    if changed and auto_apply:
        try:
            ad.save(pd, plan)
        except Exception:
            _write_json(ad.adapt_dir(pd) / "adaptation.json", plan)
        if record_sync:
            _record_sync_if_needed(pd, slug, 7, f"Early prompt audit fixed {fixes_applied} beat/scene continuity issue(s)")

    sorted_issues = _sort_issues(issues)
    amb_count = sum(1 for it in sorted_issues if it.get("ambiguous"))
    scorecard = _build_scorecard(
        [
            ("Location Continuity", ("location", "room", "teleport"), "Scene locations are named consistently."),
            ("Time-of-Day Flow", ("time_of_day", "lighting", "day", "night"), "Time-of-day progresses cleanly across scenes."),
            ("Cast & Beat Momentum", ("summary", "character", "prop", "beat"), "Cast presence and beat progression flow cleanly."),
        ],
        sorted_issues,
    )
    return {
        "ok": True,
        "step": 7,
        "label": STEP_LABELS[7],
        "engine": engine,
        "issues_count": len(sorted_issues),
        "fixes_applied": fixes_applied,
        "ambiguous_count": amb_count,
        "scorecard": scorecard,
        "blind_spots": _dedupe_blind_spots(blind_spots),
        "issues": sorted_issues,
        "message": (
            f"Step 07 Beats audited ({engine}): {len(sorted_issues)} issue(s), {fixes_applied} auto-fixed"
            + (f", {amb_count} need decision." if amb_count else ".")
            if sorted_issues
            else f"Step 07 Beats clean ({engine}) — scene locations, timing & cast flow consistently."
        ),
    }


# ==============================================================================
# STEP 08: SCREENPLAY (BEAT-BY-BEAT & LINE-BY-LINE)
# ==============================================================================
def _deterministic_screenplay_scene_audit(
    sid: str,
    sc: dict[str, Any],
    *,
    auto_apply: bool,
) -> tuple[list[dict[str, Any]], bool]:
    issues: list[dict[str, Any]] = []
    changed = False
    raw_elements = sc.get("elements")
    elements: list[Any] = raw_elements if isinstance(raw_elements, list) else []
    heading = str(sc.get("heading") or "")
    heading_low = heading.lower()

    action_blob = " ".join(str(e.get("text") or "") for e in elements if isinstance(e, dict) and e.get("type") == "action").lower()
    has_bare_hook = any(p in action_blob for p in ("bare hook", "empty hook", "empty coat hook", "bare coat hook"))

    for idx, el in enumerate(elements):
        if not isinstance(el, dict) or el.get("type") != "action":
            continue
        txt = str(el.get("text") or "")
        low = txt.lower()

        # 1. Self-contradiction: coat hanging on an explicitly bare/empty hook in the same scene
        if has_bare_hook and re.search(r"with\s+(?:the|a)\s+[^,.]*\bcoat\s+hanging\s+on\s+it", txt, re.IGNORECASE):
            fixed = False
            if auto_apply:
                new_txt = re.sub(
                    r",?\s*with\s+(?:the|a)\s+[^,.]*\bcoat\s+hanging\s+on\s+it",
                    ", completely bare and empty",
                    txt,
                    flags=re.IGNORECASE,
                )
                if new_txt != txt:
                    el["text"] = new_txt
                    txt = new_txt
                    fixed = True
                    changed = True
            issues.append(
                _make_issue(
                    f"{sid} line {idx + 1}",
                    "action",
                    "Action line contradicted an explicitly bare/empty coat hook in the same scene.",
                    severity="critical",
                    risk="Step 14 shots and Step 18 keyframes will render conflicting coat/empty-hook states.",
                    fixed=fixed,
                )
            )

        # 2. Room-boundary leak: kitchen dog bowl inside living room action (ambiguous: user decides if moved or at threshold)
        if "living room" in heading_low and "kitchen" not in heading_low:
            bowl_m = re.search(r"\b(?:dog\s+bowl|food\s+bowl|water\s+bowl)\b", txt, re.IGNORECASE)
            if bowl_m and "kitchen" not in low:
                hl = bowl_m.group(0)
                relocated = re.sub(
                    r"\b(?:on\s+the\s+(?:carpet|rug|living\s+room\s+floor)|in\s+the\s+living\s+room)\b",
                    "at the kitchen doorway threshold",
                    txt,
                    flags=re.IGNORECASE,
                )
                if relocated == txt:
                    relocated = f"{txt.rstrip('. ')} (kept strictly at the kitchen doorway threshold, off the living room rug)."
                removed_clause = re.sub(
                    r",?\s*(?:while|as|with)\s+[^.]*\b(?:dog|food|water)\s+bowl\b[^.]*",
                    "",
                    txt,
                    flags=re.IGNORECASE,
                ).strip(" ,")
                if not removed_clause or removed_clause == txt:
                    removed_clause = re.sub(r"\b(?:his|her|the|a)?\s*(?:dog|food|water)\s+bowl\b", "", txt, flags=re.IGNORECASE)
                    removed_clause = re.sub(r"\s{2,}", " ", removed_clause).strip(" ,")
                if removed_clause and not removed_clause.endswith((".", "!", "?")):
                    removed_clause += "."
                explicit_moved = f"{txt.rstrip('. ')}, intentionally carried out from the kitchen earlier and kept in the same spot."
                issues.append(
                    _make_issue(
                        f"{sid} line {idx + 1}",
                        "action",
                        "Dog/food bowl mentioned inside LIVING ROOM without placing it at the kitchen threshold.",
                        severity="major",
                        risk="Room-specific prop drifts onto the living room rug and changes size across keyframes.",
                        fixed=False,
                        ambiguous=True,
                        scene_id=sid,
                        line_index=idx,
                        element_type="action",
                        current_text=txt,
                        highlight=hl,
                        options=[
                            {
                                "label": "Keep bowl at kitchen doorway threshold (Recommended)",
                                "summary": "Keeps the dog bowl grounded in its proper kitchen/threshold home instead of the living room rug.",
                                "replacement_text": relocated,
                            },
                            {
                                "label": "Remove bowl from this living room line",
                                "summary": "Omits the kitchen bowl from the living room beat so it never teleports between rooms.",
                                "replacement_text": removed_clause,
                            },
                            {
                                "label": "Keep bowl in living room & establish explicitly",
                                "summary": "Locks an explicit continuity note that the bowl was intentionally brought into the living room.",
                                "replacement_text": explicit_moved,
                            },
                        ],
                    )
                )

        # 3. Scale exaggeration in action text ("fills the frame" on a dog or child)
        if re.search(r"\bfills\s+the\s+frame\b", low) and any(w in low for w in (_DOG_WORDS + _CHILD_WORDS)):
            fixed = False
            if auto_apply:
                new_txt = re.sub(r"\bfills\s+the\s+frame\b", "sits naturally in realistic proportion", txt, flags=re.IGNORECASE)
                if new_txt != txt:
                    el["text"] = new_txt
                    fixed = True
                    changed = True
            issues.append(
                _make_issue(
                    f"{sid} line {idx + 1}",
                    "action",
                    "Replaced scale-distorting 'fills the frame' phrasing for dog/child in screenplay action.",
                    severity="major",
                    risk="Image models render the dog or child larger than nearby adults.",
                    fixed=fixed,
                )
            )

    return issues, changed


def _audit_step6(
    pd: Path,
    slug: str,
    *,
    target_scene: str = "",
    use_llm: bool,
    auto_apply: bool,
    record_sync: bool,
) -> dict[str, Any]:
    import screenplay as sp

    sp_dir = pd / "screenplay"
    scene_files = sorted(sp_dir.glob("scene-*.json")) if sp_dir.is_dir() else []
    if not scene_files:
        return {
            "ok": True,
            "step": 8,
            "label": STEP_LABELS[8],
            "skipped": True,
            "engine": "deterministic",
            "issues_count": 0,
            "fixes_applied": 0,
            "ambiguous_count": 0,
            "scorecard": [],
            "blind_spots": ["No screenplay/scene-*.json files exist yet."],
            "issues": [],
            "message": "No screenplay/scene-*.json files yet — write Screenplay first.",
        }

    scenes_loaded: list[tuple[str, dict[str, Any]]] = []
    for f in scene_files:
        sid = f.stem.removeprefix("scene-")
        if target_scene and sid.upper() != target_scene.strip().upper():
            continue
        sc = _read_json(f)
        if isinstance(sc, dict):
            scenes_loaded.append((sid, sc))

    # Step 08 is checked against itself and earlier steps only. Step 13 set descriptions come later in the pipeline,
    # so they are not used here (the Step 14 shot audit checks shots against them).

    all_issues: list[dict[str, Any]] = []
    blind_spots: list[str] = []
    touched_sids: set[str] = set()
    fixes_applied = 0

    for sid, sc in scenes_loaded:
        det_issues, det_changed = _deterministic_screenplay_scene_audit(sid, sc, auto_apply=auto_apply)
        all_issues.extend(det_issues)
        if det_changed:
            touched_sids.add(sid)
            fixes_applied += sum(1 for x in det_issues if x.get("fixed"))

    engine = "deterministic"
    if use_llm and scenes_loaded:
        stated = _stated(pd)

        def _audit_one_scene(item: tuple[str, dict[str, Any]]) -> tuple[str, list[dict[str, Any]], list[str], bool, str]:
            sid, sc = item
            say(f"Scene {sid}: checking {sc.get('heading') or ''}")
            heading = str(sc.get("heading") or "")
            raw_els = sc.get("elements")
            els: list[Any] = raw_els if isinstance(raw_els, list) else []
            numbered = [
                {"idx": i, "type": str(e.get("type") or ""), "character": str(e.get("character") or ""), "text": str(e.get("text") or "")}
                for i, e in enumerate(els)
                if isinstance(e, dict)
            ]
            prompt = (
                f"You are a Continuity Script Supervisor auditing Step 08 Screenplay Scene {sid} beat-by-beat BEFORE Continuity Book or Step 14 Shot List are written.\n"
                f"HEADING: {heading}\n"
                + "Check consecutive action/dialogue elements for:\n"
                "1. Self-contradictions within the scene (e.g., an 'empty/bare hook' later having a coat on it).\n"
                "2. Disappearing/random props (e.g., a box or prop mentioned in one beat and vanishing without explanation) or room-boundary leaks (kitchen dog bowl appearing on living room rug).\n"
                "3. Ungrounded props placed on furniture not present in the room, or scale-distorting language.\n"
                "4. Wardrobe contradictions within the same scene or stiff robotic AI dialogue clichés.\n"
                + _AUDITOR_RULES_BLOCK
                + "When '\"ambiguous\": true', you MUST ALSO include:\n"
                "  - 'highlight': exact short substring copied verbatim from that element's text showing the conflicting phrase\n"
                "  - 'options': 2-3 concrete conflicting choices [{\"label\": \"Option A\", \"summary\": \"why/tradeoff\", \"replacement_text\": \"full rewritten line\"}]\n"
                "Return ONLY valid JSON:\n"
                '{"fixes": [{"idx": 0, "severity": "critical|major|minor", "issue": "brief reason", "risk": "downstream impact", '
                '"ambiguous": false, "highlight": "exact offending phrase", '
                '"options": [{"label": "Option A", "summary": "...", "replacement_text": "..."}], '
                '"text": "surgically corrected element text (empty if ambiguous)"}], "blind_spots": ["optional missing context"]}\n'
                "Keep dialogue natural and intact unless it contradicts visual continuity or contains robotic AI filler. If clean, return {\"fixes\": [], \"blind_spots\": []}.\n\n"
                f"ELEMENTS:\n{json.dumps(numbered, ensure_ascii=False)[:14000]}"
            )
            parsed, eng = _call_ai_json(prompt, use_llm=True)
            sc_issues: list[dict[str, Any]] = []
            sc_bs: list[str] = []
            sc_changed = False
            raw_fx = parsed.get("fixes") if isinstance(parsed, dict) else []
            if isinstance(raw_fx, list):
                for fx in raw_fx:
                    if not isinstance(fx, dict) or not str(fx.get("issue") or "").strip():
                        continue
                    try:
                        idx = int(fx.get("idx", -1))
                    except (TypeError, ValueError):
                        idx = -1
                    new_txt = str(fx.get("text") or "").strip()
                    is_amb = bool(fx.get("ambiguous") or fx.get("needs_user_decision"))
                    cur_el = els[idx] if (0 <= idx < len(els) and isinstance(els[idx], dict)) else {}
                    cur_txt = str(cur_el.get("text") or "")
                    el_type = str(cur_el.get("type") or "action")
                    el_char = str(cur_el.get("character") or "")
                    fixed = False
                    if isinstance(fx.get("options"), list):
                        fx = {**fx, "options": [o for o in fx["options"] if not (isinstance(o, dict) and _of_another_line(els, idx, str(o.get("replacement_text") or "")))]}
                    if new_txt and _of_another_line(els, idx, new_txt):
                        new_txt, is_amb = "", True
                        fx = {**fx, "issue": f"{fx.get('issue')} (the suggested fix was the text of another line and was not used)",
                              "options": fx.get("options") or [{"label": "Keep the line as written", "summary": "no change", "replacement_text": cur_txt}]}
                    if new_txt and re.search(r"\[[^\]]{3,}", new_txt) and not re.search(r"\[[^\]]{3,}", cur_txt):
                        # the writer put its question into the "fixed" line ("[... NEEDS HUMAN DECISION ...]"): that
                        # went into the robot's clip prompt and drew treads. Never saved; asked instead.
                        is_amb = True
                        import cast_records
                        fx = {**fx, "highlight": fx.get("highlight") or cur_txt[:80],
                              "options": (fx.get("options") if isinstance(fx.get("options"), list) else []) or [
                                  {"label": "Keep the line as written", "summary": "no change", "replacement_text": cur_txt},
                                  {"label": "Apply the rewrite without its note", "summary": cast_records.strip_notes(new_txt)[:120],
                                   "replacement_text": cast_records.strip_notes(new_txt)}]}
                    added_garments = _added_garments(cur_txt, new_txt) if new_txt else []
                    if added_garments and not is_amb:
                        # A "fix" that dresses a character in clothes the line did not mention is how Clara's grey skirt
                        # and black stockings ended up on Arthur Penn: never apply it silently, ask instead.
                        is_amb = True
                        fx = {**fx, "issue": f"{fx.get('issue')} (the suggested fix adds wardrobe: {', '.join(added_garments)}; check whose clothes these are)",
                              "highlight": fx.get("highlight") or cur_txt[:80],
                              "options": (fx.get("options") if isinstance(fx.get("options"), list) else []) + [
                                  {"label": "Apply the suggested rewrite", "summary": "adds " + ", ".join(added_garments), "replacement_text": new_txt},
                                  {"label": "Keep the line as written", "summary": "no wardrobe change", "replacement_text": cur_txt}]}
                    whole = "\n".join(str(e.get("text") or "") for e in els if isinstance(e, dict))
                    if new_txt and not is_amb and (lost := _story_lost(cur_txt, new_txt, whole, stated)):
                        # what the story says is not a mistake of the script: kept, and shown to the user
                        is_amb = True
                        fx = {**fx, "issue": f"{fx.get('issue')} (the suggested fix takes out what your story says: {', '.join(lost)})",
                              "options": [{"label": "Keep the line as written", "summary": "your story says so", "replacement_text": cur_txt},
                                          {"label": "Apply the suggested rewrite", "summary": "loses " + ", ".join(lost), "replacement_text": new_txt}]}
                    elif isinstance(fx.get("options"), list):
                        sound = [o for o in fx["options"] if isinstance(o, dict) and not _story_lost(cur_txt, str(o.get("replacement_text") or cur_txt), whole, stated)]
                        if len(sound) < len(fx["options"]):
                            fx = {**fx, "options": sound or [{"label": "Keep the line as written", "summary": "your story says so", "replacement_text": cur_txt}]}
                    if not auto_apply and not is_amb and cur_txt and new_txt and new_txt != cur_txt.strip():
                        is_amb, fx = True, _suggestion(fx, cur_txt, new_txt)
                    if auto_apply and not is_amb and 0 <= idx < len(els) and isinstance(els[idx], dict) and new_txt:
                        if cur_txt.strip() != new_txt:
                            els[idx]["text"] = new_txt
                            fixed = True
                            sc_changed = True
                    raw_opts = fx.get("options") if isinstance(fx.get("options"), list) else None
                    sc_issues.append(
                        _make_issue(
                            f"{sid} line {idx + 1}" if idx >= 0 else sid,
                            el_type,
                            str(fx["issue"]).strip(),
                            severity=_norm_severity(fx.get("severity"), "major"),
                            risk=str(fx.get("risk") or "Step 14 shots and Step 18 keyframes will inherit this contradiction.").strip(),
                            fixed=fixed,
                            ambiguous=is_amb,
                            scene_id=sid,
                            line_index=idx,
                            element_type=el_type,
                            character=el_char,
                            current_text=cur_txt,
                            highlight=str(fx.get("highlight") or "").strip(),
                            options=raw_opts,
                        )
                    )
            if isinstance(parsed, dict) and isinstance(parsed.get("blind_spots"), list):
                sc_bs.extend(str(x) for x in parsed["blind_spots"])
            return sid, sc_issues, sc_bs, sc_changed, eng

        if len(scenes_loaded) == 1:
            results = [_audit_one_scene(scenes_loaded[0])]
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(scenes_loaded))) as pool:
                results = map_in_run(pool, _audit_one_scene, scenes_loaded)

        for sid, sc_issues, sc_bs, sc_changed, eng in results:
            if eng and eng != "deterministic":
                engine = eng
            all_issues.extend(sc_issues)
            blind_spots.extend(sc_bs)
            if sc_changed:
                touched_sids.add(sid)
                fixes_applied += sum(1 for x in sc_issues if x.get("fixed"))

    if engine == "deterministic":
        blind_spots.append("Offline deterministic check only — AI beat-by-beat screenplay review did not run.")

    if touched_sids and auto_apply:
        readin_sp_path = pd / "readin" / "screenplay.json"
        readin_sp = _read_json(readin_sp_path)
        readin_scenes = readin_sp.get("scenes") if isinstance(readin_sp, dict) and isinstance(readin_sp.get("scenes"), list) else []
        readin_changed = False
        for sid, sc in scenes_loaded:
            if sid not in touched_sids:
                continue
            sp.save_scene(pd, sid, {"heading": sc.get("heading", ""), "elements": sc.get("elements", [])}, edited=bool(sc.get("edited")))
            m_num = re.search(r"(\d+)", sid)
            if m_num and readin_scenes:
                idx0 = int(m_num.group(1)) - 1
                if 0 <= idx0 < len(readin_scenes) and isinstance(readin_scenes[idx0], dict):
                    readin_scenes[idx0]["elements"] = sc.get("elements", [])
                    readin_changed = True
        if readin_changed and isinstance(readin_sp, dict):
            _write_json(readin_sp_path, readin_sp)
        if record_sync:
            _record_sync_if_needed(
                pd,
                slug,
                8,
                f"Early prompt audit fixed {fixes_applied} screenplay continuity issue(s) across {', '.join(sorted(touched_sids)[:5])}",
            )

    sorted_issues = _sort_issues(all_issues)
    amb_count = sum(1 for it in sorted_issues if it.get("ambiguous"))
    scorecard = _build_scorecard(
        [
            ("Prop & Object Continuity", ("hook", "coat", "prop", "box", "bowl", "vanish"), "Props stay consistent across consecutive action lines."),
            ("Room & Surface Grounding", ("room", "kitchen", "table", "surface", "furniture", "living"), "Props and action respect room boundaries and furniture."),
            ("Scale & Visual Clarity", ("scale", "proportion", "fills the frame", "wardrobe", "dialogue"), "Action phrasing supports true-to-life proportions and natural dialogue."),
        ],
        sorted_issues,
    )
    return {
        "ok": True,
        "step": 8,
        "label": STEP_LABELS[8],
        "engine": engine,
        "scenes_audited": len(scenes_loaded),
        "issues_count": len(sorted_issues),
        "fixes_applied": fixes_applied,
        "ambiguous_count": amb_count,
        "touched_scenes": sorted(touched_sids),
        "scorecard": scorecard,
        "blind_spots": _dedupe_blind_spots(blind_spots),
        "issues": sorted_issues,
        "message": (
            f"Step 08 Screenplay audited ({engine}, {len(scenes_loaded)} scene(s)): {len(sorted_issues)} issue(s), {fixes_applied} auto-fixed"
            + (f", {amb_count} need decision." if amb_count else ".")
            if sorted_issues
            else f"Step 08 Screenplay clean ({engine}, {len(scenes_loaded)} scene(s)) — beat-by-beat continuity verified."
        ),
    }


# ==============================================================================
# STEP 09: CONTINUITY BOOK (CHARACTER, LOCATION & PROP TOKENS)
# ==============================================================================
def _audit_step8(pd: Path, slug: str, *, use_llm: bool, auto_apply: bool, record_sync: bool) -> dict[str, Any]:
    import continuity_book
    from bookkit import continuity_file

    book = continuity_book.load(pd)
    if not isinstance(book, dict) or not book.get("characters"):
        return {
            "ok": True,
            "step": 9,
            "label": STEP_LABELS[9],
            "skipped": True,
            "engine": "deterministic",
            "issues_count": 0,
            "fixes_applied": 0,
            "ambiguous_count": 0,
            "scorecard": [],
            "blind_spots": ["No Continuity Book exists yet."],
            "issues": [],
            "message": "No Continuity Book yet — build Step 09 Continuity Book first.",
        }

    issues: list[dict[str, Any]] = []
    blind_spots: list[str] = []
    fixes_applied = 0
    changed = False

    looks_before = look_guard.take(book)

    # 0. A description that is advice (an earlier audit saved it so), and the input's facts the book changed
    import cast_records
    import story_facts
    for kind, one in look_guard.KINDS.items():
        for item in book.get(kind) if isinstance(book.get(kind), list) else []:
            if not isinstance(item, dict) or not look_guard.is_advice(item.get("token")):
                continue
            name, bad = str(item.get("name") or "").strip(), str(item.get("token") or "")
            rec = item.get("record") if isinstance(item.get("record"), dict) else {}
            better = cast_records.compile_token(rec, one) if rec else ""
            opts = [{"label": "Use the description from its record", "summary": "", "replacement_text": better}] \
                if better and not look_guard.is_advice(better) else \
                [{"label": "Write it yourself (replace the text below)", "summary": "", "replacement_text": bad}]
            issues.append(look_guard.suggestion(f"{one}:{name}", name, bad, opts, "the text saved now is an instruction, not "
                                                "a description, so its pictures are drawn from an instruction.",
                                                severity="critical"))
    if auto_apply:
        facts_back, _left = story_facts.put_back(pd, book)
        for x in facts_back:
            issues.append(_make_issue(f"character:{x['character']}", "token",
                                      f"Your own story says \"{x['input']}\" ({x['garment']}): \"{x['quote']}\".", fixed=True))
        fixes_applied += len(facts_back)
        changed = bool(facts_back)

    # 1. Deterministic token checks: style-neutrality, vague patterns, dog/child/toy scale cues
    for kind in ("characters", "locations", "props"):
        items = book.get(kind)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            tok = str(item.get("token") or "").strip()
            if not name or not tok or look_guard.is_advice(tok):
                continue

            bad_style = _STYLE_BUZZ_RE.findall(tok)
            if bad_style:
                fixed = False
                if auto_apply:
                    cleaned = re.sub(r"\s{2,}", " ", _STYLE_BUZZ_RE.sub("", tok)).strip(" ,;:-")
                    if cleaned:
                        item["token"] = cleaned
                        tok = item["token"]
                        fixed = True
                        changed = True
                        fixes_applied += 1
                issues.append(
                    _make_issue(
                        f"{kind[:-1]}:{name}",
                        "token",
                        f"Removed rendering style word(s) ({', '.join(sorted({w.lower() for w in bad_style}))}) from style-neutral token.",
                        severity="major",
                        risk="Hard-coded style words clash with Step 12/13/18 style cards.",
                        fixed=fixed,
                    )
                )

            pat_m = _VAGUE_PATTERN_RE.search(tok) if kind == "characters" else None
            if pat_m:
                solid_tok = re.sub(_VAGUE_PATTERN_RE, "solid", tok, count=1)
                issues.append(
                    _make_issue(
                        f"character:{name}",
                        "token",
                        f"Character '{name}' uses vague clothing pattern ({pat_m.group(0)}); pick a specific solid color for frame-to-frame consistency.",
                        severity="major",
                        risk="Image models randomize stripe count and pattern layout on every keyframe.",
                        fixed=False,
                        ambiguous=True,
                        current_text=tok,
                        highlight=pat_m.group(0),
                        options=[
                            {
                                "label": f"Switch '{pat_m.group(0)}' to solid color (Recommended)",
                                "summary": "Locks a single solid garment color so every keyframe matches cleanly.",
                                "replacement_text": solid_tok,
                            },
                            {
                                "label": "Keep exact patterned wording",
                                "summary": "Keeps the current pattern token as written.",
                                "replacement_text": tok,
                            },
                        ],
                    )
                )

            if kind == "characters":
                clutter = continuity_book.detect_character_token_clutter(tok)
                if clutter:
                    fixed = False
                    if auto_apply:
                        cleaned_char = continuity_book.sanitize_character_token(tok, fallback=f"{name}, recurring character")
                        if cleaned_char and cleaned_char != tok:
                            item["token"] = cleaned_char
                            tok = item["token"]
                            fixed = True
                            changed = True
                            fixes_applied += 1
                    issues.append(
                        _make_issue(
                            f"character:{name}",
                            "token",
                            f"Character '{name}' token contained non-appearance clutter ({', '.join(clutter)}); characters must be described using only character text (no props, no distance).",
                            severity="major",
                            risk="Props, distances, or stage actions inside character tokens bake stray objects or wrong framing into every turnaround and keyframe.",
                            fixed=fixed,
                        )
                    )

                low = tok.lower()
                if _is_kind(name, low, _DOG_WORDS) and not any(h in low for h in ("knee-high", "2 ft", "shoulder", "medium-sized", "medium sized")):
                    fixed = False
                    if auto_apply and len(tok) + 42 <= 255:
                        item["token"] = f"{tok.rstrip('. ')}; ~2 ft at shoulder, knee-high to an adult"
                        tok = item["token"]
                        fixed = True
                        changed = True
                        fixes_applied += 1
                    issues.append(
                        _make_issue(
                            f"character:{name}",
                            "token",
                            f"Added explicit relative height cue (~2 ft at shoulder, knee-high to an adult) to dog character '{name}'.",
                            severity="major",
                            risk="Without a relative height anchor, dogs frequently render oversized next to humans.",
                            fixed=fixed,
                        )
                    )
                elif _is_kind(name, low, _CHILD_WORDS) and not any(h in low for h in ("waist-high", "3'", "3 ft", "short child", "young child")):
                    fixed = False
                    if auto_apply and len(tok) + 34 <= 255:
                        item["token"] = f"{tok.rstrip('. ')}; ~3'6\" tall, waist-high to an adult"
                        tok = item["token"]
                        fixed = True
                        changed = True
                        fixes_applied += 1
                    issues.append(
                        _make_issue(
                            f"character:{name}",
                            "token",
                            f"Added explicit relative height cue (~3'6\" tall, waist-high to an adult) to child character '{name}'.",
                            severity="major",
                            risk="Without a relative height anchor, young children often render adult-sized.",
                            fixed=fixed,
                        )
                    )

    # Step 09 is checked against itself and earlier steps only: Step 13 set descriptions (a later step) are not used.

    engine = "deterministic"
    prompt = (
        "You are a Continuity Script Supervisor & Production Designer auditing Step 09 (Continuity Book) BEFORE cast portraits, sets, and Step 14 shots are built.\n"
        "Audit every character, location, and prop token:\n"
        "1. CHARACTERS: must be described using ONLY text about the character (species, age, relative size vs adults [~5'4\"-5'10\" adult, ~3'6\" waist-high child, ~2 ft knee-high dog, ~12-in toy], face, hair, eyes, skin/fur, and SINGULAR SOLID-COLOR worn wardrobe) — NO held props, NO distances or camera framing, NO furniture/room backgrounds, NO vague stripes/patterns, NO rendering style words like 3D/Pixar/photorealistic. These wardrobe rules are for PEOPLE: a machine, creature or animal (record kind machine/creature/animal) keeps its materials, wear, markings and parts (\"flaked paint\", \"a cable at its neck\"), which are its look, not clothes.\n"
        "2. LOCATIONS: must state concrete architectural features & real furniture surfaces .\n"
        "3. PROPS: must state realistic physical size (e.g., ~4-inch mug, ~8-inch dog bowl) and home room so props never teleport rooms or change size.\n"
        "Every replacement token MUST be style-neutral and complete.\n"
        + _AUDITOR_RULES_BLOCK
        + "When '\"ambiguous\": true', include 'highlight' (verbatim offending substring from the token) and 'options' (2-3 concrete complete style-neutral choices).\n"
        + "Return ONLY valid JSON:\n"
        '{"fixes": [{"kind": "characters|locations|props", "name": "exact name", "severity": "critical|major|minor", '
        '"issue": "brief reason", "risk": "downstream impact", "ambiguous": false, "highlight": "...", '
        '"options": [{"label": "Option A", "summary": "...", "replacement_text": "..."}], '
        '"token": "corrected complete style-neutral token (empty if ambiguous)"}], '
        '"blind_spots": ["optional missing context"]}\n'
        "If all tokens are already rock-solid, return {\"fixes\": [], \"blind_spots\": []}.\n\n"
        + f"CONTINUITY BOOK:\n{json.dumps({'characters': book.get('characters', []), 'locations': book.get('locations', []), 'props': book.get('props', [])}, ensure_ascii=False)[:14000]}"
    )
    ai_data, eng = _call_ai_json(prompt, use_llm=use_llm)
    if eng:
        engine = eng
    raw_fx = ai_data.get("fixes") if isinstance(ai_data, dict) else []
    if isinstance(raw_fx, list):
        for fx in raw_fx:
            if not isinstance(fx, dict) or not str(fx.get("issue") or "").strip():
                continue
            kind = str(fx.get("kind") or "").strip().lower()
            name = str(fx.get("name") or "").strip()
            new_tok = re.sub(r"\s{2,}", " ", _STYLE_BUZZ_RE.sub("", str(fx.get("token") or ""))).strip(" ,;:-")
            is_amb = bool(fx.get("ambiguous") or fx.get("needs_user_decision"))
            if look_guard.is_advice(new_tok):            # "Consolidate: use a single canonical token…" is no description:
                new_tok, is_amb = "", True               # the user is asked instead
            cur_tok = ""
            matched_item: dict[str, Any] | None = None
            if kind in ("characters", "locations", "props") and name:
                items = book.get(kind)
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict) and str(item.get("name") or "").strip().lower() == name.lower():
                            matched_item = item
                            cur_tok = str(item.get("token") or "")
                            break
            fixed = False
            if not auto_apply and not is_amb and matched_item is not None and new_tok and new_tok != cur_tok.strip():
                is_amb, fx = True, _suggestion(fx, cur_tok, new_tok)
            if auto_apply and not is_amb and matched_item is not None and new_tok:
                if cur_tok.strip() != new_tok:
                    matched_item["token"] = new_tok
                    fixed = True
                    changed = True
                    fixes_applied += 1
            raw_opts = fx.get("options") if isinstance(fx.get("options"), list) else None
            issues.append(
                _make_issue(
                    f"{kind[:-1] if kind.endswith('s') else kind}:{name}",
                    "token",
                    str(fx["issue"]).strip(),
                    severity=_norm_severity(fx.get("severity"), "major"),
                    risk=str(fx.get("risk") or "Inconsistent character/set/prop tokens propagate into Steps 12, 13, 14, and 18.").strip(),
                    fixed=fixed,
                    ambiguous=is_amb,
                    character=name if kind == "characters" else "",
                    current_text=cur_tok,
                    highlight=str(fx.get("highlight") or "").strip(),
                    options=raw_opts,
                )
            )
    if isinstance(ai_data, dict) and isinstance(ai_data.get("blind_spots"), list):
        blind_spots.extend(str(x) for x in ai_data["blind_spots"])
    if engine == "deterministic":
        blind_spots.append("Offline deterministic check only — AI token semantic review did not run.")

    issues, uncounted = look_guard.hold(pd, 9, book, looks_before, issues)
    fixes_applied -= uncounted
    changed = changed and fixes_applied > 0
    if changed and auto_apply:
        _write_json(continuity_file(pd), book)
        if record_sync:
            _record_sync_if_needed(pd, slug, 9, f"Early prompt audit fixed {fixes_applied} continuity book token(s)")

    sorted_issues = _sort_issues(issues)
    amb_count = sum(1 for it in sorted_issues if it.get("ambiguous"))
    scorecard = _build_scorecard(
        [
            ("Style Neutrality", ("style word", "rendering", "pixar", "3d"), "All tokens are style-neutral."),
            ("Wardrobe & Scale Lock", ("character:", "pattern", "striped", "height", "scale", "wardrobe"), "Characters specify solid wardrobe and relative scale."),
            ("Locations & Props", ("location:", "prop:", "furniture", "room"), "Locations and props state concrete surfaces, sizes, and rooms."),
        ],
        sorted_issues,
    )
    return {
        "ok": True,
        "step": 9,
        "label": STEP_LABELS[9],
        "engine": engine,
        "issues_count": len(sorted_issues),
        "fixes_applied": fixes_applied,
        "ambiguous_count": amb_count,
        "scorecard": scorecard,
        "blind_spots": _dedupe_blind_spots(blind_spots),
        "issues": sorted_issues,
        "message": (
            f"Step 09 Continuity Book audited ({engine}): {len(sorted_issues)} issue(s), {fixes_applied} auto-fixed"
            + (f", {amb_count} need decision." if amb_count else ".")
            if sorted_issues
            else f"Step 09 Continuity Book clean ({engine}) — all character, location & prop tokens verified."
        ),
    }


# ==============================================================================
# STEP 14: SHOT LIST (DELEGATES TO FULL SHOT CONTINUITY & SCALE AUDITOR)
# ==============================================================================
def format_shot_audit_report(res: dict[str, Any]) -> dict[str, Any]:
    """Normalize a `shot_continuity_audit.run_project_shot_continuity_audit` result into a standard Step 14 report."""
    if not res.get("ok"):
        return {
            "ok": True,
            "step": 14,
            "label": STEP_LABELS[14],
            "skipped": True,
            "engine": "deterministic",
            "issues_count": 0,
            "fixes_applied": 0,
            "ambiguous_count": 0,
            "scorecard": [],
            "blind_spots": [str(res.get("error") or "No shot list yet.")],
            "issues": [],
            "message": str(res.get("error") or "No shot list yet."),
        }
    raw_fixes = res.get("fixes")
    fixes: list[Any] = raw_fixes if isinstance(raw_fixes, list) else []
    raw_amb = res.get("ambiguous")
    ambiguous_list: list[Any] = raw_amb if isinstance(raw_amb, list) else []
    issues: list[dict[str, Any]] = [
        _make_issue(
            str(fx.get("shot") or ""),
            str(fx.get("field") or ",".join(fx.get("fields") or [])),
            str(fx.get("issue") or ""),
            severity=_norm_severity(fx.get("severity"), "major"),
            risk=str(fx.get("risk") or "Visual mismatch across consecutive keyframes.").strip(),
            fixed=True,
            ambiguous=False,
        )
        for fx in fixes
        if isinstance(fx, dict)
    ]
    for am in ambiguous_list:
        if isinstance(am, dict):
            shot_lbl = str(am.get("shot") or "")
            sc_id = str(am.get("scene_id") or "").strip()
            shot_n = int(am.get("shot_n") or 0)
            if (not sc_id or shot_n <= 0) and shot_lbl:
                m_sh = re.match(r"^(S\d+)-(\d+)$", shot_lbl.strip(), re.IGNORECASE)
                if m_sh:
                    sc_id = sc_id or m_sh.group(1).upper()
                    shot_n = shot_n or int(m_sh.group(2))
            fld = str(am.get("field") or (am.get("fields") or ["composition"])[0] or "composition").strip()
            raw_opts = am.get("options") if isinstance(am.get("options"), list) else None
            issues.append(
                _make_issue(
                    shot_lbl,
                    fld,
                    str(am.get("issue") or ""),
                    severity=_norm_severity(am.get("severity"), "major"),
                    risk=str(am.get("risk") or "Ambiguous shot continuity needs director decision.").strip(),
                    fixed=False,
                    ambiguous=True,
                    scene_id=sc_id,
                    line_index=max(-1, shot_n - 1) if shot_n > 0 else -1,
                    element_type=fld,
                    current_text=str(am.get("current_text") or ""),
                    highlight=str(am.get("highlight") or "").strip(),
                    options=raw_opts,
                )
            )
    sorted_issues = _sort_issues(issues)
    amb_count = sum(1 for it in sorted_issues if it.get("ambiguous"))
    raw_sc = res.get("scorecard")
    scorecard: list[Any] = raw_sc if isinstance(raw_sc, list) else []
    raw_bs = res.get("blind_spots")
    blind_spots: list[Any] = raw_bs if isinstance(raw_bs, list) else []
    return {
        "ok": True,
        "step": 14,
        "label": STEP_LABELS[14],
        "engine": str(res.get("engine") or "deterministic"),
        "issues_count": len(sorted_issues),
        "fixes_applied": len(fixes),
        "ambiguous_count": amb_count,
        "keyframes_synced": int(res.get("keyframes_updated") or 0),
        "touched_scenes": list(res.get("scenes_updated") or []),
        "scorecard": scorecard,
        "blind_spots": _dedupe_blind_spots([str(x) for x in blind_spots]),
        "issues": sorted_issues,
        "message": (
            f"Step 14 Shot List audited ({res.get('engine', 'deterministic')}): {len(sorted_issues)} issue(s), {len(fixes)} auto-fixed"
            + (f", {amb_count} need decision." if amb_count else ".")
            if sorted_issues
            else f"Step 14 Shot List clean ({res.get('engine', 'deterministic')}) — shot-to-shot continuity & scale verified."
        ),
    }


_STEP10_COLORS_RE = re.compile(
    r"(?i)\b(maroon|crimson|scarlet|red|gold|golden|yellow|amber|orange|brown|tan|beige|cream|khaki|"
    r"blue|navy|teal|cyan|green|olive|emerald|purple|violet|pink|magenta|black|white|gray|grey|silver)\b"
)
_STEP10_GARMENTS_RE = re.compile(
    r"(?i)\b(t-?shirt|shirt|tunic|vest|jacket|coat|cardigan|sweater|hoodie|uniform|fatigues|apron|"
    r"jeans|trousers|pants|shorts|skirt|dress|boots?|shoes?|slippers|sneakers|socks?|"
    r"hat|cap|helmet|scarf|collar|badge|glasses|gloves|cape|belt|tie|bowtie|bib)\b"
)
_STEP10_TRAITS_RE = re.compile(
    r"(?i)\b(messy|curly|straight|short|long|tied[- ]back|bald|blonde|blond|brown|black|red|yarn|gray|grey|white)\s+hair|"
    r"\b(boy|girl|woman|man|child|adult|elder|dog|labrador|cat|rag\s+doll|doll|action\s+figure|soldier|robot|alien)\b|"
    r"\b(button\s+nose|button\s+eyes|floppy\s+ears|wagging\s+tail|shiny\s+coat|freckles|scar|beard|mustache)\b"
)
_STEP10_LOCKS_FILE = "step10_appearance_locks.json"


def _audit_cast_names(pd: Path, slug: str) -> list[str]:
    """The names the Step 12 appearance audit reads the screenplay with (Step 09's cast and the Step 11 cast files,
    removed cast left out). A character's screenplay description depends on this list (a sentence stops at another
    cast name), so a resolution must read it with the same list, or its fingerprint never matches the audit's and the
    decision comes back every time."""
    import character_tokens
    import continuity_book

    removed = continuity_book._load_cast_removed(pd)
    names: dict[str, str] = {}
    for c in continuity_book.load(pd).get("characters") or []:
        nm = str(c.get("name") or "").strip() if isinstance(c, dict) else ""
        if nm and nm.lower() not in removed:
            names[nm.lower()] = nm
    for entry in character_tokens.list_characters(slug) or []:
        nm = str(entry.get("name") if isinstance(entry, dict) else entry or "").strip()
        if nm and nm.lower() not in removed:
            full = character_tokens.load_character(slug, nm)
            if isinstance(full, dict):
                names[nm.lower()] = str(full.get("name") or nm).strip()
    return sorted(names.values(), key=lambda s: s.lower())


def _step10_fingerprint(parts: list[str]) -> str:
    import hashlib

    blob = "\n---\n".join(re.sub(r"\s+", " ", str(p or "").strip().lower()) for p in parts)
    return hashlib.sha1(blob.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _step10_extract_attrs(text: str) -> tuple[set[str], set[str], set[str]]:
    raw = str(text or "")
    colors = {m.group(1).lower().replace("grey", "gray").replace("golden", "gold") for m in _STEP10_COLORS_RE.finditer(raw)}
    garments = {m.group(1).lower().rstrip("s") for m in _STEP10_GARMENTS_RE.finditer(raw)}
    traits = {re.sub(r"\s+", " ", m.group(0).lower()) for m in _STEP10_TRAITS_RE.finditer(raw)}
    return colors, garments, traits


def _step10_word_jaccard(a: str, b: str) -> float:
    stop = {"the", "a", "an", "and", "or", "in", "on", "at", "of", "to", "with", "his", "her", "is", "are", "he", "she", "as", "into"}
    wa = {w for w in re.findall(r"[a-z0-9]+", str(a or "").lower()) if len(w) > 1 and w not in stop}
    wb = {w for w in re.findall(r"[a-z0-9]+", str(b or "").lower()) if len(w) > 1 and w not in stop}
    if not wa or not wb:
        return 1.0
    return len(wa & wb) / float(len(wa | wb))


def _audit_step11(
    pd: Path,
    slug: str,
    *,
    use_llm: bool,
    auto_apply: bool,
    record_sync: bool,
) -> dict[str, Any]:
    """Step 12 rule: automatically compare EVERY character's appearance (clothing, colors, traits, style) across Steps 08, 02, 09, and 10.

    Produces one actionable `[Needs Decision]` item per character with a discrepancy so the user can resolve them one at a time.
    """
    import character_identity
    import character_tokens
    import continuity_book

    removed_cast = continuity_book._load_cast_removed(pd)
    id_overrides = character_identity.load_identity_overrides(pd)
    locks_doc = _read_json(step_home.data_file(pd, _STEP10_LOCKS_FILE))
    locks: dict[str, Any] = locks_doc if isinstance(locks_doc, dict) else {}

    # 1. Step 09 Continuity Book
    cb_doc = continuity_book.load(pd)
    cb_by_key: dict[str, dict[str, Any]] = {}
    cb_by_canon: dict[str, dict[str, Any]] = {}
    for c in cb_doc.get("characters") or []:
        if isinstance(c, dict) and str(c.get("name") or "").strip():
            nm = str(c["name"]).strip()
            if nm.lower() not in removed_cast:
                cb_by_key[nm.lower()] = c
                ck = character_identity.canonical_character_key(nm, overrides=id_overrides)
                if ck and ck not in cb_by_canon:
                    cb_by_canon[ck] = c

    # 2. Step 11 Saved Cast Dossiers + wardrobe_states.json
    dossiers: dict[str, dict[str, Any]] = {}
    for entry in character_tokens.list_characters(slug) or []:
        nm = str(entry.get("name") if isinstance(entry, dict) else entry or "").strip()
        if not nm or nm.lower() in removed_cast:
            continue
        full = character_tokens.load_character(slug, nm)
        if isinstance(full, dict):
            dossiers[nm.lower()] = full

    # the outfits as Step 09 now makes them (a resolution changes them; read stale, the fingerprint differed next time
    # and the resolved decision came back)
    with contextlib.suppress(OSError, ValueError):
        import continuity_book as _cbk
        _cbk.write_scene_wardrobe(pd)
    raw_ws = _read_json(step_home.data_file(pd, "wardrobe_states.json"))
    ws_by_key: dict[str, list[dict[str, Any]]] = {}
    if isinstance(raw_ws, dict):
        for k, v in raw_ws.items():
            if isinstance(v, list):
                ws_by_key[str(k).strip().lower()] = [st for st in v if isinstance(st, dict) and str(st.get("wardrobe") or "").strip()]

    # 3. Step 02 per-scene cast_lock.json
    cl_doc = _read_json(pd / "cast_lock.json")
    cl_by_key: dict[str, list[str]] = {}
    if isinstance(cl_doc, dict) and isinstance(cl_doc.get("scenes"), dict):
        for sid, sdata in cl_doc["scenes"].items():
            if isinstance(sdata, dict) and isinstance(sdata.get("characters"), dict):
                for cname, cdata in sdata["characters"].items():
                    tok = str((cdata or {}).get("token") or "").strip() if isinstance(cdata, dict) else ""
                    if tok:
                        cl_by_key.setdefault(str(cname).strip().lower(), []).append(f"{sid}: {tok}")

    # 4. Step 02 Art Direction look (check for conflicting rendering words)
    gp = _read_json(pd / "global_params.json")
    active_look = str((gp or {}).get("look") or "").strip() if isinstance(gp, dict) else ""

    # Collect all active characters sorted alphabetically (same order as Step 12 Turnarounds)
    name_map: dict[str, str] = {}
    for k, c in cb_by_key.items():
        name_map[k] = str(c["name"]).strip()
    for k, d in dossiers.items():
        name_map[k] = str(d.get("name") or k).strip()

    all_names = sorted(name_map.values(), key=lambda s: s.lower())
    if not all_names:
        return {
            "ok": True,
            "step": 12,
            "label": "Step 12: Character Appearance Audit",
            "issues": [],
            "issues_count": 0,
            "fixes_applied": 0,
            "ambiguous_count": 0,
            "checked_characters": 0,
            "scorecard": [{"criterion": "Cross-Step Character Appearance Sync", "rating": "Pass", "notes": "No characters to audit yet."}],
            "message": "Step 12 appearance audit: no characters loaded yet.",
        }

    # 5. Step 08 Authoritative Screenplay extracted descriptions
    scenes, _ = continuity_book._load_authoritative_scenes(pd)
    script_descs = continuity_book._extract_script_descriptions(scenes, all_names)

    issues: list[dict[str, Any]] = []
    clean_count = 0
    for name in all_names:
        key = name.lower()
        ckey = character_identity.canonical_character_key(name, overrides=id_overrides)

        s06_txt = str(script_descs.get(key) or script_descs.get(ckey) or "").strip()
        cb_entry = cb_by_key.get(key) or cb_by_canon.get(ckey) or {}
        s07_txt = str(cb_entry.get("token") or "").strip()
        s07_locks = cl_by_key.get(key) or []

        dos = dossiers.get(key) or {}
        s08_desc = str(dos.get("description") or "").strip()
        s08_vt = str(dos.get("visual_token") or "").strip()
        s08_cloth = str(dos.get("clothing") or "").strip()
        s08_states = ws_by_key.get(key) or []
        s08_primary = s08_desc or (s08_vt if (s08_vt and s08_vt.lower() not in (key, key.replace(" ", "_"))) else "")

        fp = _step10_fingerprint([s06_txt, s07_txt, s08_desc, s08_vt, s08_cloth, "; ".join(s07_locks), "; ".join(st.get("wardrobe", "") for st in s08_states)])
        prev_lock = locks.get(key) if isinstance(locks.get(key), dict) else None
        if prev_lock and prev_lock.get("fingerprint") == fp:
            clean_count += 1
            continue

        reasons: list[str] = []
        highlights: list[str] = []
        severity = "major"

        # Check 1: Step 09 internal mismatch (user edited `description` vs old `visual_token` or stale `clothing`)
        if s08_desc and s08_vt and s08_vt.lower() not in (key, key.replace(" ", "_")):
            if _step10_word_jaccard(s08_desc, s08_vt) < 0.78:
                reasons.append("Step 11 Cast 'Appearance & Wardrobe' description differs from its 'Visual Consistency Token'")
                highlights.append(s08_desc[:80])
        if s08_cloth and s08_primary and s08_cloth.lower() not in s08_primary.lower():
            reasons.append(f"Step 11 dossier still has legacy clothing field ('{s08_cloth}') not in the current description")
            highlights.append(s08_cloth)

        # Check 2: Step 11 (Cast) vs Step 09 (Continuity Book)
        if s08_primary and s07_txt:
            sim_78 = _step10_word_jaccard(s08_primary, s07_txt)
            c8, g8, t8 = _step10_extract_attrs(s08_primary)
            c7, g7, t7 = _step10_extract_attrs(s07_txt)
            diff_colors = (c8 ^ c7)
            diff_garments = (g8 ^ g7)
            diff_traits = (t8 ^ t7)
            if sim_78 < 0.78 or diff_colors or diff_garments or diff_traits:
                detail_bits: list[str] = []
                if diff_colors:
                    detail_bits.append(f"colors ({', '.join(sorted(diff_colors)[:6])})")
                    highlights.extend(sorted(diff_colors)[:2])
                if diff_garments:
                    detail_bits.append(f"clothing ({', '.join(sorted(diff_garments)[:6])})")
                    highlights.extend(sorted(diff_garments)[:2])
                if diff_traits:
                    detail_bits.append(f"traits ({', '.join(sorted(diff_traits)[:4])})")
                if len(s08_primary) < len(s07_txt) * 0.72:
                    detail_bits.append("Step 09 was simplified vs Step 02")
                elif len(s07_txt) < len(s08_primary) * 0.72:
                    detail_bits.append("Step 02 is shorter than Step 09")
                if diff_colors and diff_garments:
                    severity = "critical"
                reasons.append(
                    "Step 11 (Cast) differs from Step 09 (Continuity Book)"
                    + (f" in {', '.join(detail_bits)}" if detail_bits else "")
                )

        # Check 3: Step 09 / Step 02 vs Step 08 (Approved Screenplay)
        active_desc = s08_primary or s07_txt
        if active_desc and s06_txt:
            c_act, g_act, _t_act = _step10_extract_attrs(active_desc)
            c6, g6, _t6 = _step10_extract_attrs(s06_txt)
            sim_6 = _step10_word_jaccard(active_desc, s06_txt)
            # Flag if clothing/colors diverge from Step 08 screenplay OR if significant simplification occurred
            missing_or_extra_cloth = (g_act ^ g6)
            missing_or_extra_col = (c_act ^ c6)
            if (missing_or_extra_cloth and missing_or_extra_col) or sim_6 < 0.55:
                bits6: list[str] = []
                if missing_or_extra_col:
                    bits6.append(f"colors ({', '.join(sorted(missing_or_extra_col)[:6])})")
                    if not highlights:
                        highlights.extend(sorted(missing_or_extra_col)[:2])
                if missing_or_extra_cloth:
                    bits6.append(f"clothing ({', '.join(sorted(missing_or_extra_cloth)[:6])})")
                    if not highlights:
                        highlights.extend(sorted(missing_or_extra_cloth)[:2])
                src_lbl = "Step 11 (Cast)" if s08_primary else "Step 09 (Continuity Book)"
                reasons.append(
                    f"{src_lbl} differs from Step 08 (Screenplay)"
                    + (f" in {', '.join(bits6)}" if bits6 else "")
                )

        # Check 4: Step 02 style buzzwords embedded in character appearance
        if active_desc:
            bad_style = sorted({m.group(0) for m in _STYLE_BUZZ_RE.finditer(active_desc)})
            if bad_style:
                reasons.append(
                    f"Contains rendering style words ({', '.join(bad_style)}) that can conflict with Step 02 look ({active_look or 'book style'})"
                )
                highlights.append(bad_style[0])

        if not reasons:
            clean_count += 1
            continue

        # Build side-by-side source comparison for the Resolve Decisions modal
        comp_lines: list[str] = []
        if s08_desc:
            comp_lines.append(f"Step 11 (Cast Description): {s08_desc}")
        if s08_vt and s08_vt != s08_desc:
            comp_lines.append(f"Step 11 (Cast Visual Token): {s08_vt}")
        if s08_cloth:
            comp_lines.append(f"Step 09 (Legacy Clothing): {s08_cloth}")
        if s08_states:
            st_str = "; ".join(f"{st.get('scenes', 'Outfit')}: {st.get('wardrobe', '')}" for st in s08_states)
            comp_lines.append(f"Step 09 (Wardrobe States): {st_str}")
        if s07_txt:
            comp_lines.append(f"Step 09 (Continuity Book): {s07_txt}")
        if s07_locks:
            comp_lines.append(f"Step 02 (Scene Locks): {' | '.join(s07_locks[:3])}")
        if s06_txt:
            comp_lines.append(f"Step 08 (Approved Screenplay): {s06_txt}")

        # Build clear, deduplicated one-click resolution options (Step 09 simplified first!)
        options: list[dict[str, str]] = []
        seen_opt_txt: set[str] = set()

        def _add_opt(
            lbl: str,
            summary: str,
            text: str,
            _opts: list[dict[str, str]] = options,
            _seen: set[str] = seen_opt_txt,
        ) -> None:
            clean_opt = re.sub(r"\s{2,}", " ", _STYLE_BUZZ_RE.sub("", str(text or ""))).strip(" ,;:-")
            if not clean_opt or clean_opt.lower() in _seen:
                return
            _seen.add(clean_opt.lower())
            _opts.append({"label": lbl, "summary": summary, "replacement_text": clean_opt})

        if s08_desc:
            _add_opt(
                "Use Step 11 (Cast) Appearance (Recommended)",
                "Apply your Step 11 Cast description to Step 12 Turnarounds and sync it back to Step 09 Continuity Book & Step 11 Visual Token.",
                s08_desc,
            )
        elif s08_primary:
            _add_opt(
                "Use Step 11 (Cast) Visual Token",
                "Apply your Step 11 Cast visual token to Step 12 Turnarounds and sync Step 09 & Step 11.",
                s08_primary,
            )
        if s07_txt:
            _add_opt(
                "Use Step 09 (Continuity Book) Appearance",
                "Apply the Step 09 Continuity Book description to Step 11 Cast and Step 12 Turnarounds.",
                s07_txt,
            )
        if s06_txt:
            _add_opt(
                "Use Step 08 (Approved Screenplay) Appearance",
                "Apply the visual/wardrobe lines from your approved Step 08 Screenplay across Steps 02, 09, and 10.",
                s06_txt,
            )
        if not options and active_desc:
            _add_opt(
                "Strip Style Buzzwords & Keep Appearance",
                "Keep the character's identity/clothing while removing Step 02-conflicting style keywords.",
                active_desc,
            )

        issues.append({
            "severity": severity,
            "target": f"character:{name}",
            "character": name,
            "field": "appearance",
            "issue": f"{name}: " + "; ".join(reasons) + ".",
            "risk": "Step 12 turnarounds (and downstream Step 18 keyframes) will render inconsistent appearance or clothing unless one canonical description is chosen and synced across Steps 09, 11, and 11.",
            "current_text": "\n".join(comp_lines),
            "highlight": highlights[0] if highlights else name,
            "fingerprint": fp,
            "ambiguous": True,
            "needs_user_decision": True,
            "fixed": False,
            "options": options,
        })

    n_disc = len(issues)
    scorecard = [
        {
            "criterion": "Cross-Step Character Appearance Sync (Steps 08→09→11→12)",
            "rating": "Pass" if n_disc == 0 else ("Fail" if any(i["severity"] == "critical" for i in issues) else "Needs Work"),
            "notes": f"{clean_count}/{len(all_names)} character(s) consistent across preceding steps; {n_disc} discrepancy(ies) need decision.",
        }
    ]
    return {
        "ok": True,
        "step": 12,
        "label": "Step 12: Character Appearance Audit",
        "issues": issues,
        "issues_count": n_disc,
        "fixes_applied": 0,
        "ambiguous_count": n_disc,
        "checked_characters": len(all_names),
        "scorecard": scorecard,
        "message": (
            f"Step 12 appearance audit: all {len(all_names)} character(s) match across Steps 08–11."
            if n_disc == 0
            else f"Step 12 appearance audit: {n_disc} of {len(all_names)} character(s) have appearance/clothing discrepancies with Steps 08–11 — click Resolve Decisions to review one character at a time."
        ),
    }


def _audit_step13(
    pd: Path,
    slug: str,
    *,
    target_scene: str = "",
    use_llm: bool,
    auto_apply: bool,
    record_sync: bool,
) -> dict[str, Any]:
    from studio_app import shot_continuity_audit

    res = shot_continuity_audit.run_project_shot_continuity_audit(
        pd,
        slug,
        target_scene=target_scene,
        use_llm=use_llm,
        record_sync=record_sync,
        apply=auto_apply,
    )
    return format_shot_audit_report(res)


# ==============================================================================
# PUBLIC ENTRY POINTS
# ==============================================================================
def audit_step(
    pd: Path,
    slug: str,
    step_num: int,
    *,
    target_scene: str = "",
    use_llm: bool = True,
    auto_apply: bool = True,
    record_sync: bool = True,
) -> dict[str, Any]:
    """Run the prompt continuity audit for a single pipeline step (5, 6, 7, 8, 9, 12 or 14) and persist its report.
    Once the step is approved it is locked (step_lock.py), and the story steps 05-08 also when the input is a screenplay
    or the screenplay is approved (story_lock.py): the audit then only suggests. Its AI checks use the step's audit model
    (audit_models.py)."""
    step = int(step_num)
    import film_settings
    with audit_models.using(pd, step), film_settings.acting("audit"):
        rep = _run_audit_step(pd, slug, step, target_scene=target_scene, use_llm=use_llm, auto_apply=auto_apply,
                              record_sync=record_sync)
        film_settings.settle(pd)                       # what the audit fixed in a step file is the film's setting now
    return rep


def _run_audit_step(pd: Path, slug: str, step: int, *, target_scene: str, use_llm: bool, auto_apply: bool,
                    record_sync: bool) -> dict[str, Any]:
    t0 = time.time()
    import step_lock
    import story_lock
    only_reports = step_lock.audit_only_reports(pd, step)
    if only_reports:
        auto_apply = False
        say(f"Step {step:02d} is approved and locked: the audit only suggests, nothing is changed.")
    if 1 <= step <= step_numbers.LAST:
        say(f"Step {step:02d} {step_numbers.STEPS[step - 1][3]}: checking the step against itself and the steps before it…")
    if step == 5:
        rep = _audit_step3(pd, slug, use_llm=use_llm, auto_apply=auto_apply, record_sync=record_sync)
    elif step == 6:
        rep = _audit_step4(pd, slug, use_llm=use_llm, auto_apply=auto_apply, record_sync=record_sync)
    elif step == 7:
        rep = _audit_step5(pd, slug, use_llm=use_llm, auto_apply=auto_apply, record_sync=record_sync)
    elif step == 8:
        rep = _audit_step6(
            pd,
            slug,
            target_scene=target_scene,
            use_llm=use_llm,
            auto_apply=auto_apply,
            record_sync=record_sync,
        )
    elif step == 9:
        rep = _audit_step8(pd, slug, use_llm=use_llm, auto_apply=auto_apply, record_sync=record_sync)
    elif step == 12:
        rep = _audit_step11(pd, slug, use_llm=use_llm, auto_apply=auto_apply, record_sync=record_sync)
    elif step == 14:
        rep = _audit_step13(
            pd,
            slug,
            target_scene=target_scene,
            use_llm=use_llm,
            auto_apply=auto_apply,
            record_sync=record_sync,
        )
    elif 1 <= step <= step_numbers.LAST:                   # a step without its own checks: its prompts are still reviewed
        rep = {"ok": True, "step": step, "issues": [], "summary": f"Step {step:02d}: prompt review"}
    else:
        return {"ok": False, "error": f"Unsupported early prompt audit step: {step}. Valid steps: 1-{step_numbers.LAST}."}

    add_standards_review(pd, slug, step, rep, auto_apply=auto_apply)
    if step == 9 and rep.get("issues"):                    # one decision per character, prop or set
        rep["issues"] = look_guard.merge(rep["issues"])
        rep["issues_count"] = len(rep["issues"])
        rep["ambiguous_count"] = sum(1 for i in rep["issues"] if i.get("ambiguous"))
    add_prompt_review(pd, slug, step, rep, use_llm=use_llm)
    if use_llm and step not in audit_models.AI_STEPS and audit_models.current():
        add_ai_review(pd, step, rep)
    apply_dismissals(pd, rep)
    n_issues = len(rep.get("issues") or [])
    n_dec = sum(1 for i in rep.get("issues") or [] if isinstance(i, dict) and i.get("needs_user_decision"))
    say(f"Step {step:02d} done in {time.time() - t0:.0f}s: {n_issues} finding(s)"
        + (f", {n_dec} need your decision" if n_dec else "") + ".")
    rep["audited_at"] = round(time.time(), 2)
    if only_reports:
        rep["step_locked"] = True
        if step in story_lock.STORY_STEPS:
            rep["story_locked"] = True
    with contextlib.suppress(OSError):
        save_step_report(pd, step, rep)
    return rep


def add_standards_review(pd: Path, slug: str, step: int, rep: dict[str, Any], *, auto_apply: bool) -> None:
    """Every audit holds its step to the step's craft standard and to the story (step_standards.py), fixing what is
    safe to fix (never a Step 18 prompt you edited or locked): its findings join the report's issues."""
    from . import step_standards
    say(f"Checking Step {step:02d} against its craft standard and the story…")
    std = step_standards.audit(pd, slug, step, auto_apply=auto_apply)
    found = list(std.get("issues") or [])
    rep["standards"] = {"step": step, "issues": len(found), "fixes": int(std.get("fixes") or 0)}
    if std.get("error"):
        rep["standards"]["error"] = std["error"]
    if not found:
        say("Standards and story: no findings.")
        return
    rep["issues"] = _sort_issues(list(rep.get("issues") or []) + found)
    rep["issues_count"] = len(rep["issues"])
    rep["fixes_applied"] = int(rep.get("fixes_applied") or 0) + int(std.get("fixes") or 0)
    rep["ambiguous_count"] = sum(1 for i in rep["issues"] if isinstance(i, dict) and i.get("ambiguous"))
    say(f"Standards and story: {len(found)} finding(s), {std.get('fixes') or 0} fixed.")
    rep["summary"] = (str(rep.get("summary") or "").rstrip(". ") + f". Standards & story: {len(found)} finding(s), "
                      f"{std.get('fixes') or 0} fixed.").lstrip(". ")
    msg = str(rep.get("message") or "")
    if re.search(r"\bclean\b", msg):                 # "Screenplay clean" was written before these findings joined
        rep["message"] = re.sub(r"\s*\bclean\b.*$", "", msg).rstrip(" —-:") + (
            f": {len(found)} craft/story finding(s) to review, {std.get('fixes') or 0} fixed.")


def _prompt_key(field: Any) -> str:
    """'S001-04 - keyframe, MCU ….txt' and 'S001-04.txt' -> 'S001-04'; 'Kitchen.txt' -> 'Kitchen'; '' when the field
    is not a prompt file."""
    m = re.match(r"^(S\d+-\d+|.+?)(?:\s+-\s+.*)?\.txt$", str(field or ""))
    return m.group(1) if m else ""


def add_ai_review(pd: Path, step: int, rep: dict[str, Any]) -> None:
    """A step with only built-in checks is also read by the model picked in its Auditor pull-down (audit_ai_review.py)."""
    from . import audit_ai_review
    try:
        ai = audit_ai_review.review(pd, step)
    except Exception as e:  # noqa: BLE001 - the step's own audit is still reported
        log.warning("AI review of step %s failed: %s", step, e)
        rep["blind_spots"] = [*(rep.get("blind_spots") or []), f"AI review: it failed ({e})."]
        return
    rep["blind_spots"] = [*ai["blind_spots"], *(rep.get("blind_spots") or [])]
    if not ai["engine"]:
        return
    rep["engine"] = ai["engine"]
    rep["issues"] = _sort_issues(list(rep.get("issues") or []) + ai["issues"])
    rep["issues_count"] = len(rep["issues"])
    note = f"AI review ({ai['engine'].split(':', 1)[-1]}): {len(ai['issues'])} finding(s)."
    rep["summary"] = (str(rep.get("summary") or "").rstrip(". ") + ". " + note).lstrip(". ")
    rep["message"] = (str(rep.get("message") or f"Step {step:02d} audited").rstrip(". ") + ". " + note)


def add_prompt_review(pd: Path, slug: str, step: int, rep: dict[str, Any], *, use_llm: bool) -> None:
    """Every audit reviews each prompt the step has saved (prompt_review.py): its findings join the report's issues."""
    from . import prompt_review
    say(f"Reviewing the prompts saved in Step {step:02d}…")
    try:
        pr = prompt_review.review(pd, slug, step, use_llm=use_llm)
    except Exception as e:                                 # the step's own audit is still reported
        log.warning("prompt review of step %s failed: %s", step, e)
        rep["prompt_review"] = {"step": step, "prompts": 0, "issues": [], "error": str(e)}
        return
    # A prompt the standards check already fixed or offered a full fix for is not reported twice (its fix covers the
    # still-moment rewrite too); the review's scene-transition findings are kept.
    label = f"Step {step:02d} {step_numbers.STEPS[step - 1][3]}" if 1 <= step <= step_numbers.LAST else ""
    covered = {_prompt_key(i.get("field")) for i in rep.get("issues") or [] if isinstance(i, dict)
               and str(i.get("target") or "") == label and (i.get("fixed") or i.get("options"))} - {""}
    if covered:
        pr["issues"] = [i for i in pr["issues"]
                        if not (str(i.get("target") or "") == label and _prompt_key(i.get("field")) in covered)]
    rep["prompt_review"] = {"step": step, "prompts": pr["prompts"], "issues": len(pr["issues"])}
    say(f"Prompt review: {pr['prompts']} prompt(s), {len(pr['issues'])} finding(s).")
    rep["issues"] = _sort_issues(list(rep.get("issues") or []) + pr["issues"])
    if pr["issues"] and rep.get("ok") is not False:
        rep["summary"] = (str(rep.get("summary") or "").rstrip(". ") + f". Prompt review: {len(pr['issues'])} finding(s) "
                          f"in {pr['prompts']} prompt(s).").lstrip(". ")


def audit_all_early_steps(
    pd: Path,
    slug: str,
    *,
    steps: tuple[int, ...] = EARLY_AUDIT_STEPS,
    target_scene: str = "",
    use_llm: bool = True,
    auto_apply: bool = True,
    record_sync: bool = True,
) -> dict[str, Any]:
    """Run early-stage prompt continuity audits in pipeline order (Steps 5 -> 6 -> 7 -> 8 -> 9 -> 14)."""
    per_step: dict[str, dict[str, Any]] = {}
    total_issues = 0
    total_fixes = 0
    total_ambiguous = 0
    for st in steps:
        rep = audit_step(
            pd,
            slug,
            st,
            target_scene=target_scene,
            use_llm=use_llm,
            auto_apply=auto_apply,
            record_sync=record_sync,
        )
        per_step[str(st)] = rep
        total_issues += int(rep.get("issues_count") or 0)
        total_fixes += int(rep.get("fixes_applied") or 0)
        total_ambiguous += int(rep.get("ambiguous_count") or 0)
    return {
        "ok": True,
        "steps": per_step,
        "total_issues": total_issues,
        "total_fixes": total_fixes,
        "total_ambiguous": total_ambiguous,
        "message": (
            f"Audited steps {', '.join(str(s) for s in steps)}: "
            f"{total_issues} issue(s), {total_fixes} auto-fixed"
            + (f", {total_ambiguous} need user decision." if total_ambiguous else ".")
        ),
    }


def resolve_audit_decision(
    pd: Path,
    slug: str,
    *,
    step_num: int,
    target: str = "",
    scene_id: str = "",
    line_index: int = -1,
    field: str = "",
    issue_text: str = "",
    replacement_text: str = "",
    keep_original: bool = False,
    option_label: str = "",
    record_sync: bool = True,
    auto: bool = False,
) -> dict[str, Any]:
    """Apply a user's resolution for a `[Needs Decision]` audit finding directly to the source artifact and update saved audit reports."""
    step = int(step_num)
    asked_from = step                 # 18 when the decision was made in Step 18, else the step itself
    if step == 18:
        step = 14
    new_txt = str(replacement_text or "").strip()
    applied_file = ""
    # A prompt review finding names a prompt file ("S001-04 - keyframe, ….txt") and its target the picture step
    # ("Step 18 Storyboard Keyframes"): its fix is that prompt, written where the step keeps it. It never goes into
    # the Step 14 shot list (it used to: as a shot's composition, then rebuilt into the same broken prompt).
    m_pic = re.match(r"^\s*Step\s+(\d+)\b", str(target or ""))
    prompt_fix_step = int(m_pic.group(1)) if (m_pic and str(field or "").lower().endswith(".txt")) else 0

    if not keep_original and prompt_fix_step:
        from . import prompt_review
        if not new_txt:
            return {"ok": False, "error": "replacement_text cannot be empty unless keep_original=True."}
        try:
            applied_file = prompt_review.apply_fix(pd, prompt_fix_step, field, new_txt)
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"Could not fix {field}: {e}"}
    elif not keep_original and look_guard.waits(step, field or "token") and look_guard.is_advice(new_txt):
        return {"ok": False, "error": look_guard.ADVICE_ERROR}
    elif not keep_original:
        if step == 5:
            cov_path = pd / "readin" / "coverage.json"
            cov = _read_json(cov_path)
            if not isinstance(cov, dict):
                return {"ok": False, "error": "readin/coverage.json not found."}
            if not new_txt:
                return {"ok": False, "error": "replacement_text cannot be empty unless keep_original=True."}
            fld = (field or "description").strip().lower()
            if fld == "logline":
                cov["logline"] = new_txt
            elif fld == "key_events":
                cov["key_events"] = [ln.strip("•- \t") for ln in new_txt.splitlines() if ln.strip()]
            else:
                chars = cov.get("characters")
                if not isinstance(chars, list):
                    return {"ok": False, "error": "No characters list found in coverage.json."}
                updated_char = False
                for c in chars:
                    if isinstance(c, dict) and str(c.get("name") or "").strip().lower() == target.strip().lower():
                        c["description"] = new_txt
                        updated_char = True
                        break
                if not updated_char:
                    return {"ok": False, "error": f"Character '{target}' not found in coverage.json."}
            _write_json(cov_path, cov)
            applied_file = "readin/coverage.json"
            if record_sync:
                _record_sync_if_needed(pd, slug, 5, f"User resolved Step 05 coverage decision for {target or fld}")
        elif step == 6:
            import film_settings
            import production

            settings = dict(production.load(pd) or {})
            fld = (field or target or "target_minutes").strip().lower()
            key = {"target_minutes": "film.length_minutes", "aspect": "film.aspect", "faithfulness": "film.faithfulness",
                   "tier": "film.quality"}.get(fld, "")
            if auto and key and not film_settings.may_change(pd, key, "audit"):
                return {"ok": False, "kept": True, "error": film_settings.refusal(pd, key)}
            if not new_txt:
                return {"ok": False, "error": "replacement_text cannot be empty unless keep_original=True."}
            if fld == "target_minutes":
                m_num = re.search(r"\d+(?:\.\d+)?", new_txt)
                if not m_num:
                    return {"ok": False, "error": "target_minutes must contain a number of minutes."}
                settings["target_minutes"] = round(max(0.5, min(600.0, float(m_num.group(0)))), 1)
            elif fld in ("aspect", "rating", "faithfulness", "tier"):
                clean_v = new_txt.split(":", 1)[-1].strip() if ":" in new_txt and fld != "aspect" else new_txt.strip()
                if fld == "aspect" and clean_v.lower().startswith("aspect:"):
                    clean_v = clean_v.split(":", 1)[1].strip()
                if fld == "rating" and settings.get("rating_from") == "user":
                    return {"ok": False, "error": f"rating: you chose {settings.get('rating')} (Step 05 or Make Full Film); change it there"}
                settings[fld] = clean_v
                if fld == "rating":
                    settings["rating_from"] = "story"     # the audit's reading of the story, not a choice of the user
            else:
                settings[fld] = new_txt
            try:                                 # checked as the settings card checks it ("All" is kept as "all")
                with film_settings.acting("audit" if auto else "user"):
                    production.save(pd, settings)
            except ValueError as e:
                return {"ok": False, "error": f"{fld}: {e}"}
            applied_file = "production.json"
            if record_sync:
                _record_sync_if_needed(pd, slug, 6, f"User resolved Step 06 scope decision for {fld}")
        elif step == 8:
            import screenplay as sp

            sid = str(scene_id or "").strip()
            idx = int(line_index)
            if (not sid or idx < 0) and target:
                m = re.match(r"^(S\d+)\s+line\s+(\d+)$", target.strip(), re.IGNORECASE)
                if m:
                    sid = sid or m.group(1).upper()
                    idx = idx if idx >= 0 else (int(m.group(2)) - 1)
            if not sid:
                return {"ok": False, "error": "scene_id is required to resolve a Step 08 screenplay finding."}
            sc = sp.load_scene(pd, sid)
            if not isinstance(sc, dict):
                return {"ok": False, "error": f"Screenplay scene {sid} not found."}
            raw_els = sc.get("elements")
            els: list[Any] = raw_els if isinstance(raw_els, list) else []
            if not (0 <= idx < len(els) and isinstance(els[idx], dict)):
                return {"ok": False, "error": f"Line {idx + 1} not found in scene {sid}."}
            if not new_txt:
                return {"ok": False, "error": "replacement_text cannot be empty unless keep_original=True."}
            els[idx]["text"] = new_txt
            sp.save_scene(pd, sid, {"heading": sc.get("heading", ""), "elements": els}, edited=True)
            applied_file = f"screenplay/scene-{sid}.json"

            # Mirror into readin/screenplay.json if present
            readin_sp_path = pd / "readin" / "screenplay.json"
            readin_sp = _read_json(readin_sp_path)
            if isinstance(readin_sp, dict) and isinstance(readin_sp.get("scenes"), list):
                m_num = re.search(r"(\d+)", sid)
                if m_num:
                    idx0 = int(m_num.group(1)) - 1
                    if 0 <= idx0 < len(readin_sp["scenes"]) and isinstance(readin_sp["scenes"][idx0], dict):
                        readin_sp["scenes"][idx0]["elements"] = els
                        _write_json(readin_sp_path, readin_sp)
            if record_sync:
                _record_sync_if_needed(pd, slug, 8, f"User resolved Step 08 continuity decision in {sid} line {idx + 1}")
        elif step == 9:
            import continuity_book
            from bookkit import continuity_file

            book = continuity_book.load(pd)
            if not isinstance(book, dict):
                return {"ok": False, "error": "Continuity book not found."}
            if ":" in target:
                k_raw, item_name = target.split(":", 1)
                kind_map = {"character": "characters", "location": "locations", "prop": "props"}
                kind = kind_map.get(k_raw.strip().lower(), k_raw.strip().lower())
            else:
                kind, item_name = "characters", target
            items = book.get(kind)
            if not isinstance(items, list):
                return {"ok": False, "error": f"Section '{kind}' not found in continuity book."}
            cleaned = re.sub(r"\s{2,}", " ", _STYLE_BUZZ_RE.sub("", new_txt)).strip(" ,;:-")
            updated_item = False
            for it in items:
                if isinstance(it, dict) and str(it.get("name") or "").strip().lower() == item_name.strip().lower():
                    if kind == "characters":                 # the record follows the chosen look (resolve_look)
                        import cast_records
                        cast_records.resolve_look(it, cleaned)
                    else:
                        it["token"] = cleaned
                    updated_item = True
                    break
            if not updated_item:
                return {"ok": False, "error": f"Item '{item_name}' not found in {kind}."}
            _write_json(continuity_file(pd), book)
            applied_file = continuity_file(pd).name
            if record_sync:
                _record_sync_if_needed(pd, slug, 9, f"User resolved Step 09 continuity decision for {target}")
        elif step in (11, 12) and str(target or "").startswith("outfit:"):       # outfit:<character>:<number>
            _o, who, num = str(target).split(":", 2)
            ws_path = step_home.data_file(pd, "wardrobe_states.json")
            ws = _read_json(ws_path)
            states = ws.get(who) if isinstance(ws, dict) else None
            if not new_txt or not isinstance(states, list) or not num.isdigit() or not 1 <= int(num) <= len(states):
                return {"ok": False, "error": f"Outfit {num} of {who} not found."}
            states[int(num) - 1]["wardrobe"] = new_txt
            _write_json(ws_path, ws)
            applied_file = "wardrobe_states.json"
        elif step == 11:                                     # one text of a cast card
            import character_tokens
            who = target.split(":", 1)[1].strip() if ":" in target else target.strip()
            card = character_tokens.load_character(slug, who)
            if not new_txt or not isinstance(card, dict) or field not in card:
                return {"ok": False, "error": f"Cast card of '{who}' not found."}
            card[field] = new_txt
            card.setdefault("series", slug)
            character_tokens.save_character(card)
            applied_file = f"Step 11 Cast ({who})"
        elif step == 12:
            import character_tokens
            import continuity_book
            from bookkit import continuity_file

            item_name = target.split(":", 1)[1].strip() if ":" in target else target.strip()
            if not item_name:
                return {"ok": False, "error": "Character target is required to resolve a Step 12 appearance decision."}
            if not new_txt:
                return {"ok": False, "error": "replacement_text cannot be empty unless keep_original=True."}
            cleaned = re.sub(r"\s{2,}", " ", _STYLE_BUZZ_RE.sub("", new_txt)).strip(" ,;:-")

            # 1. Update Step 11 Cast dossier (both visual_token & description; clear stale clothing)
            existing_ch = character_tokens.load_character(slug, item_name)
            if isinstance(existing_ch, dict):
                existing_ch["visual_token"] = cleaned
                existing_ch["description"] = cleaned
                existing_ch["clothing"] = ""
                character_tokens.save_character(existing_ch)
            else:
                new_ch = character_tokens.create_character_from_description(slug, item_name, cleaned, cleaned)
                character_tokens.save_character(new_ch)

            # 2. Update Step 09 Continuity Book so Step 09 & Step 11 match Step 12: the record's fields too (the cast
            # check and the keyframes drawn without a sheet read them), kept through a Step 09 rebuild
            import cast_records

            book = continuity_book.load(pd)
            if isinstance(book, dict) and isinstance(book.get("characters"), list):
                cb_updated = False
                for it in book["characters"]:
                    if isinstance(it, dict) and str(it.get("name") or "").strip().lower() == item_name.lower():
                        cast_records.resolve_look(it, cleaned)
                        cb_updated = True
                        break
                if cb_updated:
                    _write_json(continuity_file(pd), book)

            applied_file = f"Step 11 Cast & Step 09 Continuity ({item_name})"
            if record_sync:
                _record_sync_if_needed(pd, slug, 12, f"User resolved Step 12 appearance decision for {item_name}")
        elif step == 7:
            import adaptation as ad

            plan = ad.load(pd)
            if not isinstance(plan, dict) or not isinstance(plan.get("scenes"), list):
                return {"ok": False, "error": "Adaptation plan not found."}
            sid = (scene_id or target).strip().upper()
            fld = (field or "summary").strip().lower()
            found_sc = next((s for s in plan["scenes"] if isinstance(s, dict) and str(s.get("id") or "").upper() == sid), None)
            if found_sc is None:
                return {"ok": False, "error": f"Scene {sid} not found in adaptation plan."}
            if fld in ad.LIST_FIELDS:              # a cast or beat list stays a list (the text was saved as-is before)
                got = ad.as_list(new_txt, "," if fld == "characters" else ";")
                if not got:
                    return {"ok": False, "error": f"{fld} needs at least one entry."}
                found_sc[fld] = got
            else:
                found_sc[fld] = new_txt
            try:
                ad.save(pd, plan)
            except Exception:
                _write_json(ad.adapt_dir(pd) / "adaptation.json", plan)
            applied_file = "adaptation/adaptation.json"
            if record_sync:
                _record_sync_if_needed(pd, slug, 7, f"User resolved Step 07 decision in {sid}.{fld}")
        elif step == 14:
            from studio_app import keyframe_context

            sl_path = pd / "shots" / "shotlist.json"
            sl_data = _read_json(sl_path)
            if not isinstance(sl_data, dict) or not isinstance(sl_data.get("scenes"), list):
                return {"ok": False, "error": "shots/shotlist.json not found."}
            if not new_txt:
                return {"ok": False, "error": "replacement_text cannot be empty unless keep_original=True."}
            sid = str(scene_id or "").strip().upper()
            shot_n = int(line_index) + 1 if int(line_index) >= 0 else 0
            if (not sid or shot_n <= 0) and target:
                m_sh = re.match(r"^(S\d+)-(\d+)$", target.strip(), re.IGNORECASE)
                if m_sh:
                    sid = sid or m_sh.group(1).upper()
                    shot_n = shot_n or int(m_sh.group(2))
            if not sid or shot_n <= 0:
                return {"ok": False, "error": "Shot target (e.g. S001-02) is required to resolve Step 14/18 finding."}
            target_sc = next((s for s in sl_data["scenes"] if isinstance(s, dict) and str(s.get("id") or s.get("scene") or "").upper() == sid), None)
            if target_sc is None:
                return {"ok": False, "error": f"Scene {sid} not found in shotlist.json."}
            raw_sh = target_sc.get("shots")
            shots: list[Any] = raw_sh if isinstance(raw_sh, list) else []
            target_sh = next((sh for idx_i, sh in enumerate(shots, start=1) if isinstance(sh, dict) and int(sh.get("n") or idx_i) == shot_n), None)
            if target_sh is None:
                return {"ok": False, "error": f"Shot {sid}-{shot_n:02d} not found in shotlist.json."}
            fld = (field or "composition").strip().lower()
            if fld not in ("composition", "action", "blocking", "lighting", "props"):
                fld = "composition"
            if fld == "props":
                target_sh["props"] = [p.strip()[:60] for p in new_txt.split(",") if p.strip()]
            else:
                target_sh[fld] = new_txt
            _write_json(sl_path, sl_data)
            applied_file = "shots/shotlist.json"

            # Sync unlocked Step 18 keyframe prompt for this shot. Decided in Step 14, it
            # waits for Step 14's approval, which rebuilds unlocked keyframe prompts from the shot list.
            from . import keyframe_store
            meta_path = pd / "keyframes_v2.json"
            meta = _read_json(meta_path) if upstream_policy.may_write(asked_from, 18, pd=pd) else None
            if isinstance(meta, dict):
                shot_key = f"{sid}-{shot_n:02d}"
                if shot_key not in keyframe_store.kept(meta):      # not locked, not edited by you
                    with contextlib.suppress(Exception):
                        ctx = keyframe_context.load_keyframe_project_context(slug, pd)
                        info = keyframe_context.build_shot_keyframe_info(target_sh, sid, str(target_sc.get("heading") or ""), ctx)
                        prompts = dict(meta.get("prompts") or {})
                        prompts[shot_key] = info["default_prompt"]
                        meta["prompts"] = prompts
                        keyframe_store.save(pd, meta, [shot_key])
            if record_sync:
                _record_sync_if_needed(pd, slug, 14, f"User resolved Step 14/18 shot continuity decision in {sid}-{shot_n:02d}.{fld}")

    # Update persisted report so this finding is marked resolved
    if keep_original and look_guard.waits(step, field) and not prompt_fix_step:
        was = next((str(i.get("current_text") or "") for i in (load_reports(pd).get("steps", {}).get(str(step)) or {}).get("issues") or []
                    if isinstance(i, dict) and i.get("target") == target and i.get("issue") == issue_text), "")
        if was:
            look_guard.keep(pd, step, target, was)
    reports = load_reports(pd)
    rep_step = step
    if prompt_fix_step and prompt_fix_step != step:     # a Step 18 prompt finding: in the shot audit's report (13), or
        cand = reports.get("steps", {}).get(str(step))  # in Step 18's own audit report
        wanted = str(issue_text or "").strip().lower()
        if not (isinstance(cand, dict) and any(isinstance(it, dict) and str(it.get("issue") or "").strip().lower() == wanted
                                               for it in cand.get("issues") or [])):
            rep_step = prompt_fix_step
    step_rep = reports.get("steps", {}).get(str(rep_step))
    if isinstance(step_rep, dict) and isinstance(step_rep.get("issues"), list):
        issue_norm = str(issue_text or "").strip().lower()
        def _matches_issue(it: dict[str, Any], *, require_ambiguous: bool) -> bool:
            if require_ambiguous and not (it.get("ambiguous") or it.get("needs_user_decision")):
                return False
            if issue_norm and str(it.get("issue") or "").strip().lower() != issue_norm:
                return False
            same_target = bool(target) and str(it.get("target") or "").strip().lower() == target.strip().lower()
            same_loc = (
                bool(scene_id)
                and str(it.get("scene_id") or "").upper() == scene_id.strip().upper()
                and int(it.get("line_index", -1)) == int(line_index)
            )
            return same_target or same_loc

        matched_it = next(
            (it for it in step_rep["issues"] if isinstance(it, dict) and _matches_issue(it, require_ambiguous=True)),
            None,
        )
        if matched_it is None:
            matched_it = next(
                (it for it in step_rep["issues"] if isinstance(it, dict) and _matches_issue(it, require_ambiguous=False)),
                None,
            )
        if matched_it is not None:
            if not auto:                                 # Autopilot moving on is not the user dismissing it
                _remember_dismissal(pd, matched_it, keep_original)
            matched_it["dismissed"] = bool(keep_original)
            matched_it["ambiguous"] = False
            matched_it["needs_user_decision"] = False
            matched_it["fixed"] = True
            matched_it["resolved_by"] = "user"
            matched_it["resolution_label"] = option_label or ("Kept original line" if keep_original else "Updated line")
            if not keep_original and new_txt:
                matched_it["current_text"] = new_txt
        remaining_amb = sum(1 for it in step_rep["issues"] if isinstance(it, dict) and it.get("ambiguous"))
        step_rep["ambiguous_count"] = remaining_amb
        step_rep["fixes_applied"] = sum(1 for it in step_rep["issues"] if isinstance(it, dict) and it.get("fixed"))
        save_step_report(pd, rep_step, step_rep)

    # For Step 12, persist a resolution lock fingerprint for this character so the automatic audit
    # doesn't re-pop until one of Steps 08–11 changes again for this character.
    if step == 12 and not prompt_fix_step:              # an appearance decision, not a prompt file's fix
        item_name = target.split(":", 1)[1].strip() if ":" in target else target.strip()
        if item_name:
            import character_identity
            import character_tokens
            import continuity_book

            key = item_name.lower()
            id_overrides = character_identity.load_identity_overrides(pd)
            ckey = character_identity.canonical_character_key(item_name, overrides=id_overrides)
            scenes, _ = continuity_book._load_authoritative_scenes(pd)
            s06_map = continuity_book._extract_script_descriptions(scenes, _audit_cast_names(pd, slug) or [item_name])
            s06_txt = str(s06_map.get(key) or s06_map.get(ckey) or "").strip()
            cb_doc = continuity_book.load(pd)
            cb_entry = next(
                (
                    c for c in (cb_doc.get("characters") or [])
                    if isinstance(c, dict) and (
                        str(c.get("name") or "").strip().lower() == key
                        or character_identity.canonical_character_key(str(c.get("name") or ""), overrides=id_overrides) == ckey
                    )
                ),
                {},
            )
            s07_txt = str(cb_entry.get("token") or "").strip()
            dos = character_tokens.load_character(slug, item_name) or {}
            s08_desc = str(dos.get("description") or "").strip()
            s08_vt = str(dos.get("visual_token") or "").strip()
            s08_cloth = str(dos.get("clothing") or "").strip()
            cl_doc = _read_json(pd / "cast_lock.json")
            s07_locks: list[str] = []
            if isinstance(cl_doc, dict) and isinstance(cl_doc.get("scenes"), dict):
                for sid_k, sdata in cl_doc["scenes"].items():
                    if isinstance(sdata, dict) and isinstance(sdata.get("characters"), dict):
                        for cn, cd in sdata["characters"].items():
                            if str(cn).strip().lower() == key and isinstance(cd, dict) and cd.get("token"):
                                s07_locks.append(f"{sid_k}: {str(cd['token']).strip()}")
            with contextlib.suppress(OSError, ValueError):   # the outfits after this resolution (see the audit)
                continuity_book.write_scene_wardrobe(pd)
            raw_ws = _read_json(step_home.data_file(pd, "wardrobe_states.json"))
            s08_states: list[str] = []
            if isinstance(raw_ws, dict):
                for wk, wv in raw_ws.items():
                    if str(wk).strip().lower() == key and isinstance(wv, list):
                        s08_states = [str(st.get("wardrobe") or "") for st in wv     # as the audit reads them
                                      if isinstance(st, dict) and str(st.get("wardrobe") or "").strip()]
            fp_now = _step10_fingerprint([s06_txt, s07_txt, s08_desc, s08_vt, s08_cloth, "; ".join(s07_locks), "; ".join(s08_states)])
            locks_path = step_home.data_file(pd, _STEP10_LOCKS_FILE)
            locks_doc = _read_json(locks_path)
            locks_map: dict[str, Any] = locks_doc if isinstance(locks_doc, dict) else {}
            locks_map[key] = {"fingerprint": fp_now, "chosen": new_txt if not keep_original else (s08_desc or s07_txt), "resolved_at": round(time.time(), 2)}
            _write_json(locks_path, locks_map)
            try:                                           # steps/11_cast/prompts/<character> - appearance lock.txt
                step_home.write_character_prompts(pd, slug, key)
            except (OSError, ValueError) as e:
                log.warning("could not write the Step 11 prompt files of %s: %s", key, e)

    return {
        "ok": True,
        "step": step,
        "target": target,
        "scene_id": scene_id,
        "line_index": line_index,
        "applied_file": applied_file,
        "keep_original": bool(keep_original),
        "replacement_text": new_txt,
        "report": step_rep if isinstance(step_rep, dict) else {},
        "message": (
            f"Dismissed {target or scene_id} (kept original text)."
            if keep_original
            else f"Applied resolution to {target or scene_id} ({applied_file})."
        ),
    }
