"""Each step's auditor holds the step to the craft standard of that step and to the story, and fixes what it can.

audit(pd, slug, step) runs the checks of one pipeline step (01-23) and returns findings in the audit's issue format
(early_prompt_audit._make_issue). early_prompt_audit.audit_step() runs it for every step, after the step's own checks
and before the prompt review, so every "Audit" button of the page runs it.

What each step is held to (industry practice, then the story):

  01 Ingest       the source text is there, readable (no mis-decoded characters such as "â€™": fixed).
  02 Chapters     every chapter has text; chapters are numbered 1..n in order (fixed).
  03 Coverage     the logline is one or two sentences of at most 50 words and names the protagonist; key events exist.
  04 Scope        a standard delivery aspect ratio; the planned runtime matches the shot list's running time (±35 %).
  05 Outline      the acts' shares add up to 100 % (fixed); in three acts, Act I and Act III are each 15-35 %.
  06 Screenplay   scene headings in master-scene format "INT. PLACE - TIME" (fixed); a time of day on every heading;
                  short parentheticals; action paragraphs of at most 4 lines; no camera directions in action; every
                  speaker is a character of the story; a dialogue line that reads as stage direction is flagged.
  07 Style        no word both asked for and forbidden (taken out of the negatives: fixed); a style prompt exists; the
                  style does not ask for what the world rules forbid.
  08 Continuity   a character token describes what can be seen (motivation, flaw, speech and arc notes taken out:
                  fixed); a token says what the character looks like; the voice matches the character's pronouns in
                  the story (fixed); every character of the coverage and every scene location has an entry.
  09 Props        a prop picture shows the prop alone on a plain background (fixed), without people.
  10 Cast         a character picture shows that character only, by what can be seen (fixed).
  11 Turnarounds  neutral pose on a plain background (fixed); front, side and back views.
  12 Static Sets  a set is an empty plate: no people or characters (fixed); every scene location has a set.
  13 Shots        a shot size on every shot; a scene opens on an establishing size; no jump cut (same size, angle and
                  people twice in a row); 1-15 s per shot; the shot's people are characters of its scene; a character
                  named in a shot's action is in its cast list (fixed).
  14 Hardware     every assigned engine is a known engine.
  15 Voices       every speaking character has a voice; two speakers do not share one.
  16 Dialogue     every line has its recording; a line fits its shot (about 2.5 words a second).
  17 Score        the score and foley run as long as the film (fixed); foley is not silent when shots have sound.
  18 Keyframes    each prompt is one discrete moment (prompt_review), in the scene's static set (added: fixed),
                  with the shot's characters (added: fixed) and no character the scene does not have (taken out:
                  fixed), and only what can be seen (dossier notes taken out: fixed). Prompts you edited or locked
                  are never rewritten: their fix is offered as a decision.
  19 Video        every shot has its clip; your motion prompts name only the shot's characters and pass the video
                  prompt auditor.
  20 Polish       every shot with dialogue and a clip is lip-synced.
  21 Timeline     every shot is in the cut, in story order, with a running time above zero.
  22 Audio Mix    loudness target -24..-9 LUFS (else -14, the streaming standard: fixed); dialogue at least 6 dB over
                  the score (fixed), ducking on when there is dialogue (fixed).
  23 Premiere     the master exists, at a standard frame rate and the project's aspect ratio.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import step_layout

from . import step_files, step_numbers

log = logging.getLogger("studio.step_standards")

_SENTENCES = re.compile(r"(?<=[.!?])\s+")
# Character-dossier notes: true of the character, invisible in a picture (the model draws words it cannot show).
NON_VISUAL = re.compile(
    r"^\s*(?:core\s+motivation|motivations?|internal\s+flaw(?:\s*/\s*fear)?|flaws?|fears?|speech(?:\s+pattern)?|"
    r"arc(?:\s+trajectory)?|backstory|personality|temperament|mannerisms|goals?|wants?|needs?|inner\s+life)\s*[:,]",
    re.IGNORECASE)
PEOPLE = re.compile(r"\b(?:person|people|man|men|woman|women|boy|girl|child|children|kid|kids|figure|figures|crowd|"
                    r"someone|anyone|pedestrians?|passers?-?by|characters?)\b", re.IGNORECASE)
NO_PEOPLE = re.compile(r"\b(?:no|without|empty\s+of|free\s+of|devoid\s+of)\b[^.]{0,30}\b(?:people|person|one|characters?|"
                       r"figures?|humans?)\b|\bempty\b|\bunoccupied\b|\bdeserted\b", re.IGNORECASE)
BACKGROUND = re.compile(r"\b(?:plain|neutral|seamless|white|grey|gray|isolated|studio)\b[^.]{0,30}\bbackground\b"
                        r"|\bisolated\b", re.IGNORECASE)
POSE = re.compile(r"\b(?:a[- ]pose|t[- ]pose|neutral\s+(?:standing\s+)?pose|neutral\s+stance)\b", re.IGNORECASE)
SHOT_SIZES = ("EWS", "ELS", "XLS", "WS", "LS", "VWS", "EST", "FS", "MLS", "MWS", "MS", "MCU", "CU", "BCU", "ECU",
              "XCU", "INSERT", "OTS", "POV", "TWO", "2S", "3S", "OS", "AERIAL", "MASTER", "CUTAWAY", "REACTION")
ESTABLISHING = {"EWS", "ELS", "XLS", "WS", "LS", "VWS", "EST", "MASTER", "AERIAL", "FS"}
ASPECTS = {"16:9", "1.85:1", "2.39:1", "2.35:1", "2.40:1", "21:9", "9:16", "4:3", "1:1", "4:5", "1.66:1", "2:1"}
FRAME_RATES = (23.976, 24.0, 25.0, 29.97, 30.0, 48.0, 50.0, 59.94, 60.0)
HEADING = re.compile(r"^(INT\.|EXT\.|INT\./EXT\.|EXT\./INT\.|I/E\.)\s+(\S.*?)(?:\s+-\s+(\S.*))?$")
_HEAD_PREFIX = re.compile(r"^\s*(int(?:erior)?\.?\s*/\s*ext(?:erior)?\.?|ext(?:erior)?\.?\s*/\s*int(?:erior)?\.?|i\s*/\s*e\.?|"
                          r"int(?:erior)?\.?|ext(?:erior)?\.?)(?=\s|$)", re.IGNORECASE)
CAMERA_IN_ACTION = re.compile(r"\b(?:we\s+see|we\s+hear|camera\s+(?:pans|tilts|moves|pushes|pulls|tracks|follows|cuts)|"
                              r"angle\s+on|close\s+on|cut\s+to:?|smash\s+cut|pan\s+to|zoom\s+(?:in|out))\b", re.IGNORECASE)
FIRST_SECOND = re.compile(r"\b(?:i|i'm|i'll|i've|i'd|me|my|mine|we|us|our|you|your|yours|let's)\b|[?!]", re.IGNORECASE)
THIRD_BODY = re.compile(r"^(?:a|an|the|his|her|their|its)\b.*\b(?:his|her|their)\s+\w+", re.IGNORECASE)
MOJIBAKE = re.compile(r"â€[™œ\x9d“”˜¦“–—]|Ã[©¨¡¢£¤¥¦§ª«¬®¯°±²³´µ¶·¸¹º»¼½¾¿]|Â[ ¡-¿]")
KNOWN_ENGINES = {"auto", "comfyui", "wan2gp", "wan2gp_standard", "wan_diffusers", "diffusers", "gemini", "flux",
                 "local", "ffmpeg", "kokoro", "elevenlabs", "piper", "latentsync", "mmaudio", "stable_audio", "cloud",
                 "kaggle", "colab", "ollama", "sdxl", "qwen", "fal", "replicate", "openai", "veo", "kling", "runway"}


# ---------------------------------------------------------------------------------------------------------- helpers
def _p(pd: Path, *parts: str) -> Path:
    """A project file where its step keeps it (steps/NN_<step>/…), also when `pd` is a plain Path."""
    q = step_layout.project_path(pd)
    for part in parts:
        q = q / part
    return q


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _issue(target: str, field: str, issue: str, **kw: Any) -> dict[str, Any]:
    from .early_prompt_audit import _make_issue
    return _make_issue(target, field, issue, **kw)


def _label(step: int) -> str:
    return f"Step {step:02d} {step_numbers.STEPS[step - 1][3]}"


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCES.split(str(text or "").strip()) if s.strip()]


def visual_only(text: str) -> str:
    """`text` without character-dossier notes ("Core motivation: …", "Speech pattern: …"): a picture shows only what
    can be seen. Sentences that are not such notes are kept word for word."""
    kept = [s for s in sentences(text) if not NON_VISUAL.match(s)]
    return " ".join(kept)


def _names(pd: Path, slug: str) -> list[str]:
    from . import prompt_review
    try:
        return prompt_review.character_names(pd, slug)
    except Exception as e:                           # one unreadable dossier must not stop the audit
        log.debug("character names of %s: %s", slug, e)
        return []


_TITLES = {"captain", "first", "officer", "mr", "mrs", "ms", "miss", "dr", "doctor", "sir", "lady", "lord", "the",
           "detective", "agent", "uncle", "aunt", "little", "old", "young", "big", "mister", "madam", "king", "queen"}


def _named(name: str, text: str) -> bool:
    """Whether `text` names the character: the whole name, its last word ("the fox") or its first name ("JACK" for
    JACK MARLOWE; not a title such as "Captain")."""
    low = str(text or "").lower()
    clean = re.sub(r"\s*\([^)]*\)", "", str(name or "")).strip().lower()
    words = re.findall(r"[a-z0-9']+", clean)
    if not words:
        return False
    keys = {clean, words[-1]}
    if len(words) > 1 and len(words[0]) >= 3 and words[0] not in _TITLES:
        keys.add(words[0])
    return any(re.search(rf"\b{re.escape(k)}\b", low) for k in keys if k)


def _scenes(pd: Path) -> list[dict[str, Any]]:
    d = _read_json(_p(pd, "shots", "shotlist.json"))
    return [s for s in (d.get("scenes") or []) if isinstance(s, dict)] if isinstance(d, dict) else []


def _sid(sc: dict[str, Any]) -> str:
    return str(sc.get("id") or sc.get("scene") or "")


def _shots(sc: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for i, sh in enumerate(sc.get("shots") or [], start=1):
        if isinstance(sh, dict):
            try:
                n = int(sh.get("n") or i)
            except (TypeError, ValueError):
                n = i
            out.append((f"{_sid(sc)}-{n:02d}", sh))
    return out


def _seconds(sh: dict[str, Any]) -> float:
    try:
        return float(sh.get("seconds") or 0)
    except (TypeError, ValueError):
        return 0.0


def _film_seconds(pd: Path) -> float:
    return round(sum(_seconds(sh) for sc in _scenes(pd) for _id, sh in _shots(sc)), 2)


def _screenplay(pd: Path) -> dict[str, dict[str, Any]]:
    """{scene id: screenplay scene} from screenplay/scene-*.json."""
    folder = _p(pd, "screenplay")
    out: dict[str, dict[str, Any]] = {}
    try:
        files = sorted(folder.glob("scene-*.json")) if folder.is_dir() else []
    except OSError:
        files = []
    for f in files:
        d = _read_json(f)
        if isinstance(d, dict):
            out[str(d.get("scene") or f.stem[6:])] = d
    return out


def _elements(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in (doc.get("elements") or []) if isinstance(e, dict)]


def _speakers(pd: Path) -> dict[str, int]:
    """{speaker cue as written: lines} of the screenplay."""
    out: dict[str, int] = {}
    for doc in _screenplay(pd).values():
        for e in _elements(doc):
            if e.get("type") == "dialogue" and str(e.get("character") or "").strip():
                c = re.sub(r"\s*\([^)]*\)", "", str(e["character"])).strip()
                out[c] = out.get(c, 0) + 1
    return out


def _scene_people(doc: dict[str, Any] | None, names: list[str]) -> list[str]:
    if not isinstance(doc, dict):
        return []
    text = " ".join(f"{e.get('text') or ''} {e.get('character') or ''}" for e in _elements(doc))
    return [n for n in names if _named(n, text)]


def place_of(heading: str) -> str:
    """'EXT. HOTEL ASTORIA - MIDNIGHT' -> 'HOTEL ASTORIA'."""
    h = _HEAD_PREFIX.sub("", str(heading or "")).strip()
    return re.split(r"\s+[-–—]\s+", h)[0].strip(" .")


def _same(a: str, b: str) -> bool:
    return re.sub(r"\W+", " ", a).strip().lower() == re.sub(r"\W+", " ", b).strip().lower()


def _book(pd: Path) -> dict[str, Any]:
    try:
        import bookkit
        d = _read_json(bookkit.continuity_file(pd))
    except Exception as e:
        log.debug("continuity book: %s", e)
        d = None
    return d if isinstance(d, dict) else {}


def _set_names(pd: Path) -> dict[str, str]:
    """{lower-case set name: its description} of Step 12 (sets_custom.json and the set prompt files)."""
    out: dict[str, str] = {}
    data = _read_json(_p(pd, "sets_custom.json"))
    for k, v in (data.items() if isinstance(data, dict) else []):
        if isinstance(v, dict):
            out[str(v.get("name") or k).strip().lower()] = str(v.get("description") or "")
    folder = step_files.folder(pd, step_numbers.SETS, "prompts")
    for f in (folder.glob("*.txt") if folder.is_dir() else []):
        out.setdefault(f.stem.split(" - ", 1)[0].strip().lower(), "")
    return out


def _set_for(place: str, sets: dict[str, str]) -> str:
    """The Step 12 set name that is the scene's place ('' when there is none)."""
    p = re.sub(r"\W+", " ", place).strip().lower()
    if not p:
        return ""
    for name in sorted(sets, key=len, reverse=True):
        n = re.sub(r"\W+", " ", name).strip().lower()
        if n and (n == p or re.search(rf"\b{re.escape(n)}\b", p) or re.search(rf"\b{re.escape(p)}\b", n)):
            return name
    return ""


def _prompt_files(pd: Path, slug: str, step: int) -> list[tuple[str, str]]:
    try:
        step_files.fill_in(pd, slug, step)
    except Exception as e:
        log.debug("fill_in %s step %s: %s", slug, step, e)
    folder = step_files.folder(pd, step, "prompts")
    out = []
    for f in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        if f.stem.endswith("(reference)"):
            continue
        try:
            out.append((f.name, f.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
    return out


def _drop(text: str, bad: Any) -> str:
    return " ".join(s for s in sentences(text) if not bad(s))


def _safe_fix(old: str, new: str) -> bool:
    """A fix keeps most of the prompt: one that would leave a stub is only reported."""
    return bool(new.strip()) and len(new.split()) >= 5 and len(new) >= 0.4 * len(old.strip())


class _Run:
    """One step's findings and fixes."""

    def __init__(self, step: int, auto_apply: bool) -> None:
        self.step, self.auto, self.fixes = step, auto_apply, 0
        self.issues: list[dict[str, Any]] = []
        self.label = _label(step)

    def flag(self, field: str, issue: str, *, severity: str = "minor", risk: str = "", **kw: Any) -> None:
        self.issues.append(_issue(self.label, field, issue, severity=severity, risk=risk, **kw))

    def fixed(self, field: str, issue: str, *, severity: str = "minor", risk: str = "", **kw: Any) -> None:
        self.fixes += 1
        self.issues.append(_issue(self.label, field, issue, severity=severity, risk=risk, fixed=True, **kw))

    def prompt_fix(self, pd: Path, fname: str, old: str, new: str, why: str, *, severity: str = "major") -> None:
        """Fix a picture prompt file of the step (prompt_review.apply_fix), or offer the fix when it cannot be applied."""
        from . import prompt_review
        m = re.match(r"^(S\d+)-\d+\b", fname)
        scene = m.group(1) if m else ""
        if self.auto and _safe_fix(old, new):
            try:
                prompt_review.apply_fix(pd, self.step, fname, new)
                self.fixed(fname, f"{fname[:-4]}: {why} (fixed)", severity=severity, scene_id=scene, current_text=new)
                return
            except (OSError, ValueError) as e:
                log.debug("fix of %s: %s", fname, e)
        opts = [{"label": "Use the corrected prompt", "summary": why, "replacement_text": new}] if _safe_fix(old, new) else None
        self.flag(fname, f"{fname[:-4]}: {why}", severity=severity, scene_id=scene, current_text=old,
                  ambiguous=bool(opts), options=opts)


# ------------------------------------------------------------------------------------------------- 01-05: the story
def _step1(pd: Path, slug: str, run: _Run) -> None:
    src = _p(pd, "source_text.txt")
    try:
        text = src.read_text(encoding="utf-8") if src.is_file() else ""
    except (OSError, UnicodeDecodeError):
        run.flag("source_text.txt", "The source text cannot be read as UTF-8 text.", severity="critical")
        return
    if len(text.split()) < 50:
        run.flag("source_text.txt", f"The source has {len(text.split())} words: a story needs a beginning, a middle "
                 "and an end before it can be adapted (at least 50 words).", severity="major")
    if MOJIBAKE.search(text):
        fixed = text
        try:
            fixed = text.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            for bad, good in (("â€™", "’"), ("â€˜", "‘"), ("â€œ", "“"), ("â€\x9d", "”"), ("â€”", "—"), ("â€“", "–"),
                              ("â€¦", "…"), ("Ã©", "é"), ("Ã¨", "è"), ("Â ", " ")):
                fixed = fixed.replace(bad, good)
        if run.auto and fixed != text and not MOJIBAKE.search(fixed):
            src.write_text(fixed, encoding="utf-8")
            run.fixed("source_text.txt", "Mis-decoded characters (\"â€™\") in the source were repaired.")
        else:
            hit = MOJIBAKE.search(text)
            run.flag("source_text.txt", "The source has mis-decoded characters (\"â€™\" for an apostrophe): every "
                     "later step copies them.", severity="major", highlight=hit.group(0) if hit else "")


def _step2(pd: Path, slug: str, run: _Run) -> None:
    path = _p(pd, "chapters.json")
    d = _read_json(path)
    chs = d.get("chapters") if isinstance(d, dict) else None
    if not isinstance(chs, list) or not chs:
        run.flag("chapters.json", "No chapters yet: split the source before coverage.", severity="major")
        return
    renumber = False
    for i, ch in enumerate(chs, start=1):
        if not isinstance(ch, dict):
            continue
        try:
            words = int(ch.get("words") or 0)
        except (TypeError, ValueError):
            words = 0
        if words <= 0 and not str(ch.get("text") or "").strip():
            run.flag(f"chapter {i}", f"Chapter {i} ({ch.get('title') or 'untitled'}) has no text.", severity="major")
        if ch.get("n") != i:
            renumber = True
    titles = [str(c.get("title") or "").strip().lower() for c in chs if isinstance(c, dict)]
    dup = sorted({t for t in titles if t and titles.count(t) > 1})
    if dup:
        run.flag("chapters", f"Chapter titles repeat ({', '.join(dup)}): each chapter needs its own title.")
    if renumber:
        if run.auto:
            for i, ch in enumerate(chs, start=1):
                if isinstance(ch, dict):
                    ch["n"] = i
            _write_json(path, d)
            run.fixed("chapters", "Chapters renumbered 1..n in reading order.")
        else:
            run.flag("chapters", "Chapters are not numbered 1..n in reading order.")


def _step3(pd: Path, slug: str, run: _Run) -> None:
    cov = _read_json(_p(pd, "readin", "coverage.json"))
    if not isinstance(cov, dict):
        return
    log_line = str(cov.get("logline") or "").strip()
    if log_line:
        n_words, n_sent = len(log_line.split()), len(sentences(log_line))
        if n_words > 50 or n_sent > 2:
            run.flag("logline", f"The logline is {n_words} words in {n_sent} sentences: the standard is one sentence "
                     "(two at most) of 25-50 words: protagonist, goal, obstacle, stakes.", current_text=log_line)
        chars = [c for c in (cov.get("characters") or []) if isinstance(c, dict)]
        lead = next((c for c in chars if "protagonist" in str(c.get("role") or "").lower()), chars[0] if chars else None)
        if lead and str(lead.get("name") or "").strip():
            name = str(lead["name"]).strip()
            parts = [w for w in re.findall(r"[A-Za-z']+", name) if len(w) > 2]
            if parts and not any(re.search(rf"\b{re.escape(w)}\b", log_line, re.IGNORECASE) for w in parts):
                run.flag("logline", f"The logline does not name the protagonist ({name}): a logline is built on them.",
                         severity="major", current_text=log_line)
    if not [e for e in (cov.get("key_events") or []) if str(e).strip()]:
        run.flag("key_events", "Coverage lists no key events: the outline and screenplay follow them.", severity="major")


def _step4(pd: Path, slug: str, run: _Run) -> None:
    prod = _read_json(_p(pd, "production.json"))
    if not isinstance(prod, dict):
        return
    aspect = str(prod.get("aspect") or "").strip()
    if aspect and aspect not in ASPECTS:
        run.flag("aspect", f"Aspect ratio {aspect} is not a delivery standard (16:9, 1.85:1, 2.39:1, 9:16, 4:3, 1:1, "
                 "4:5).", severity="major")
    try:
        target = float(prod.get("target_minutes") or 0) * 60
    except (TypeError, ValueError):
        target = 0.0
    film = _film_seconds(pd)
    if target > 0 and film > 0 and abs(film - target) > 0.35 * target:
        run.flag("target_minutes", f"Planned runtime {target / 60:.1f} min, but the shot list runs {film / 60:.1f} min: "
                 "change the runtime or the shot list so the story fits it.", severity="major")


def _step5(pd: Path, slug: str, run: _Run) -> None:
    path = _p(pd, "readin", "beats.json")
    d = _read_json(path)
    acts = [a for a in (d.get("acts") or []) if isinstance(a, dict)] if isinstance(d, dict) else []
    if not acts:
        return
    try:
        shares = [float(a.get("share") or 0) for a in acts]
    except (TypeError, ValueError):
        shares = []
    if shares and all(s > 0 for s in shares) and abs(sum(shares) - 1.0) > 0.02:
        if run.auto:
            tot = sum(shares)
            for a, s in zip(acts, shares, strict=True):
                a["share"] = round(s / tot, 3)
            _write_json(path, d)
            run.fixed("acts", f"Act shares added up to {sum(shares) * 100:.0f} %: scaled to 100 %.")
            shares = [float(a["share"]) for a in acts]
        else:
            run.flag("acts", f"Act shares add up to {sum(shares) * 100:.0f} %, not 100 %.")
    if len(shares) == 3:
        for i in (0, 2):
            if not 0.15 <= shares[i] <= 0.35:
                run.flag(f"act {i + 1}", f"Act {'I' if i == 0 else 'III'} takes {shares[i] * 100:.0f} % of the film: "
                         "three-act structure keeps it at about a quarter (15-35 %).")
    for a in acts:
        for b in a.get("beats") or []:
            if isinstance(b, dict) and not str(b.get("description") or "").strip():
                run.flag(f"{a.get('name') or 'act'} / {b.get('name') or 'beat'}", "A beat has no description.",
                         severity="major")


# -------------------------------------------------------------------------------------------------- 06: screenplay
def normalize_heading(heading: str, time_of_day: str = "") -> str:
    """'int. kitchen – day' -> 'INT. KITCHEN - DAY' (master-scene format)."""
    h = " ".join(str(heading or "").split())
    m = _HEAD_PREFIX.match(h)
    if not m:
        return h.upper()
    pre = re.sub(r"\s+", "", m.group(1)).lower().replace("erior", "")
    pre = {"int": "INT.", "int.": "INT.", "ext": "EXT.", "ext.": "EXT.", "i/e": "I/E.", "i/e.": "I/E."}.get(
        pre, "INT./EXT." if pre.startswith("int") else "EXT./INT.")
    rest = h[m.end():].strip(" .")
    rest = re.sub(r"\s*[–—:]\s*|\s+-\s*|\s*-\s+", " - ", rest)
    if " - " not in rest and time_of_day.strip():
        rest = f"{rest} - {time_of_day.strip()}"
    return f"{pre} {rest}".upper().strip()


def _step6(pd: Path, slug: str, run: _Run) -> None:
    names = _names(pd, slug)
    lownames = [n.lower() for n in names]
    for sid, doc in _screenplay(pd).items():
        path = _p(pd, "screenplay", f"scene-{sid}.json")
        heading = str(doc.get("heading") or "")
        changed = False
        good = normalize_heading(heading, str(doc.get("time_of_day") or ""))
        if heading and good != heading and HEADING.match(good):
            if run.auto:
                doc["heading"] = good
                changed = True
                run.fixed(f"{sid} heading", f"{sid}: heading \"{heading}\" written in master-scene format \"{good}\".",
                          scene_id=sid)
            else:
                run.flag(f"{sid} heading", f"{sid}: heading should read \"{good}\".", scene_id=sid)
        m = HEADING.match(str(doc.get("heading") or ""))
        if not m:
            run.flag(f"{sid} heading", f"{sid}: \"{doc.get('heading')}\" is not a scene heading (INT./EXT. PLACE - "
                     "TIME).", severity="major", scene_id=sid)
        elif not m.group(3):
            run.flag(f"{sid} heading", f"{sid}: the heading has no time of day (DAY, NIGHT, …): lighting and "
                     "continuity are planned from it.", severity="major", scene_id=sid)
        for i, e in enumerate(_elements(doc)):
            txt = str(e.get("text") or "")
            if e.get("type") == "action":
                if len(txt.split()) > 60:
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: an action paragraph of {len(txt.split())} "
                             "words: keep action to 4 lines (about 60 words) a paragraph.", scene_id=sid,
                             line_index=i, element_type="action", current_text=txt)
                cm = CAMERA_IN_ACTION.search(txt)
                if cm:
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: \"{cm.group(0)}\" is a camera direction; "
                             "the screenplay describes what happens, the shot list chooses the camera.", scene_id=sid,
                             line_index=i, element_type="action", current_text=txt, highlight=cm.group(0))
            elif e.get("type") == "dialogue":
                who = re.sub(r"\s*\([^)]*\)", "", str(e.get("character") or "")).strip()
                note = str(e.get("note") or "").strip()
                if len(note.split()) > 8:
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: the parenthetical \"{note}\" is long: a "
                             "parenthetical is a few words of how the line is said.", scene_id=sid, line_index=i)
                if who and names and not any(_named(n, who) or _named(who, n) for n in names) \
                        and who.lower() not in lownames:
                    run.flag(f"{sid} line {i + 1}", f"{sid}: {who} speaks but is not a character of the story (Step 03/"
                             "08): add them or give the line to the right character.", severity="major", scene_id=sid,
                             line_index=i, element_type="dialogue", character=who)
                if txt and not FIRST_SECOND.search(txt) and THIRD_BODY.match(txt.strip()):
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: {who}'s line \"{txt}\" reads as a stage "
                             "direction, not speech: it belongs in an action line.", severity="major", scene_id=sid,
                             line_index=i, element_type="dialogue", character=who, current_text=txt)
        if changed:
            _write_json(path, doc)


# ------------------------------------------------------------------------------------------- 07-08: look and world
def _terms(text: str) -> list[str]:
    return [t.strip() for t in str(text or "").split(",") if t.strip()]


def _step7(pd: Path, slug: str, run: _Run) -> None:
    path = _p(pd, "global_params.json")
    gp = _read_json(path)
    if not isinstance(gp, dict):
        return
    pos, neg = _terms(str(gp.get("positives") or "")), _terms(str(gp.get("negatives") or ""))
    if not pos:
        run.flag("positives", "There is no style prompt: every picture of the film is drawn from it.", severity="major")
    plow = {t.lower() for t in pos}
    both = [t for t in neg if t.lower() in plow]
    if both:
        if run.auto:
            gp["negatives"] = ", ".join(t for t in neg if t.lower() not in plow)
            _write_json(path, gp)
            run.fixed("negatives", f"Asked for and forbidden at once ({', '.join(both)}): taken out of the negatives.",
                      severity="major")
        else:
            run.flag("negatives", f"Asked for and forbidden at once: {', '.join(both)}.", severity="major")
    rules = (_book(pd).get("world_rules") or {})
    forbidden = _terms(str(rules.get("negative_rules") or "") if isinstance(rules, dict) else "")
    clash = [t for t in forbidden if len(t) > 3 and re.search(rf"\b{re.escape(t)}\b", str(gp.get("positives") or ""),
                                                                re.IGNORECASE)]
    if clash:
        run.flag("positives", f"The style asks for what the story's world rules forbid: {', '.join(clash)}.",
                 severity="major")


def _pronoun_voice(desc: str) -> str:
    low = f" {str(desc or '').lower()} "
    he = len(re.findall(r"\b(?:he|him|his|himself)\b", low))
    she = len(re.findall(r"\b(?:she|her|hers|herself)\b", low))
    if he >= 2 and she == 0:
        return "male"
    if she >= 2 and he == 0:
        return "female"
    return ""


def _step8(pd: Path, slug: str, run: _Run) -> None:
    import bookkit
    path = bookkit.continuity_file(pd)
    book = _read_json(path)
    if not isinstance(book, dict):
        return
    cov = _read_json(_p(pd, "readin", "coverage.json"))
    cov_chars = [c for c in (cov.get("characters") or []) if isinstance(c, dict)] if isinstance(cov, dict) else []
    story_text = " ".join(str(e.get("text") or "") for d in _screenplay(pd).values() for e in _elements(d))
    changed = False
    chars = [c for c in (book.get("characters") or []) if isinstance(c, dict)]
    for c in chars:
        name = str(c.get("name") or "").strip()
        tok = str(c.get("token") or "").strip()
        vis = visual_only(tok)
        if vis != tok:
            if run.auto and vis:
                c["token"] = vis
                changed = True
                run.fixed(f"{name} token", f"{name}: motivation, flaw, speech and arc notes taken out of the look "
                          "token: a picture can only show what is seen (they stay in the coverage).", severity="major",
                          character=name)
            else:
                run.flag(f"{name} token", f"{name}: the look token holds notes no picture can show (motivation, "
                         "speech, arc).", severity="major", character=name, current_text=tok)
            tok = vis or tok
        words = re.findall(r"[A-Za-z]+", tok)
        if len(words) < 6 or re.match(r"^\s*an?\s+normal\b", tok, re.IGNORECASE):
            run.flag(f"{name} token", f"{name}: the token \"{tok}\" does not say what they look like (age, build, "
                     "hair, clothes): every picture of them is guessed.", severity="major", character=name,
                     current_text=tok)
        desc = " ".join([str(x.get("description") or "") for x in cov_chars if _same(str(x.get("name") or ""), name)])
        # The story's own pronouns near the name: the screenplay lines that name them.
        near = " ".join(s for s in sentences(story_text) if name and _named(name, s))
        want = _pronoun_voice(f"{desc} {near}")
        voice = str(c.get("voice") or "").strip().lower()
        if want and voice in ("male", "female") and voice != want:
            if run.auto:
                c["voice"] = want
                changed = True
                run.fixed(f"{name} voice", f"{name}: voice was {voice} but the story calls them {'he' if want == 'male' else 'she'}: "
                          f"set to {want}.", severity="major", character=name)
            else:
                run.flag(f"{name} voice", f"{name}: voice {voice} does not match the story ({want}).", severity="major",
                         character=name)
    have = [str(c.get("name") or "") for c in chars]
    for cc in cov_chars:
        n = str(cc.get("name") or "").strip()
        if n and not any(_same(n, h) or _named(h, n) or _named(n, h) for h in have):
            run.flag(f"{n}", f"{n} is a character in the coverage but has no continuity entry: their look is not locked.",
                     severity="major", character=n)
    locs = [str(x.get("name") or "") for x in (book.get("locations") or []) if isinstance(x, dict)]
    for sid, doc in _screenplay(pd).items():
        place = place_of(str(doc.get("heading") or ""))
        if place and locs and not any(_same(place, x) or place.lower() in x.lower() or x.lower() in place.lower()
                                      for x in locs if x):
            run.flag(f"{sid} location", f"{sid}: {place} has no continuity location entry.", scene_id=sid)
    if changed:
        _write_json(path, book)


# -------------------------------------------------------------------------------- 09-12: the pictures of the world
def _others_in(text: str, names: list[str], own: str = "") -> list[str]:
    return [n for n in names if _named(n, text) and not (own and (_named(n, own) or _named(own, n)))]


def _step9(pd: Path, slug: str, run: _Run) -> None:
    names = _names(pd, slug)
    pb = _read_json(_p(pd, "props_backdrops.json"))
    kinds = {step_files.file_stem(i.get("name")).lower(): str(i.get("kind") or "prop").lower()
             for i in ((pb or {}).get("items") or [] if isinstance(pb, dict) else []) if isinstance(i, dict)}
    for fname, text in _prompt_files(pd, slug, step_numbers.PROPS):
        backdrop = kinds.get(fname[:-4].split(" - ", 1)[0].strip().lower()) == "backdrop"
        new = _drop(text, lambda s: bool(_others_in(s, names)) or bool(PEOPLE.search(s) and not NO_PEOPLE.search(s)))
        why = []
        if new != " ".join(sentences(text)):
            why.append("people or characters taken out (a " + ("backdrop is an empty plate" if backdrop
                                                               else "prop plate shows the prop alone") + ")")
        if backdrop:
            if not NO_PEOPLE.search(new or text):
                new = f"{(new or text).rstrip('. ')}. Empty backdrop, no people."
                why.append("marked as an empty backdrop plate")
        elif not BACKGROUND.search(new or text):
            new = f"{(new or text).rstrip('. ')}. Isolated on a plain neutral background."
            why.append("plain neutral background added (prop plate standard)")
        if why:
            run.prompt_fix(pd, fname, text, new, "; ".join(why), severity="minor")
    if isinstance(pb, dict):
        have = {str(i.get("name") or "").lower() for i in (pb.get("items") or []) if isinstance(i, dict)}
        deleted = {str(x).lower() for x in (pb.get("deleted") or [])}
        uses: dict[str, int] = {}
        for sc in _scenes(pd):
            for _sid, sh in _shots(sc):
                for p in sh.get("props") or []:
                    k = str(p).strip().lower()
                    if k:
                        uses[k] = uses.get(k, 0) + 1
        for k, n in sorted(uses.items()):
            if n >= 3 and k not in deleted and not any(k == h or k in h or h in k for h in have if h):
                run.flag(k, f"\"{k}\" is in {n} shots but has no Step 09 prop plate: its look will drift from shot to "
                         "shot.")


def _step10(pd: Path, slug: str, run: _Run) -> None:
    names = _names(pd, slug)
    for fname, text in _prompt_files(pd, slug, step_numbers.CAST):
        own = re.sub(r"\s*\([^)]*\)", "", fname[:-4].split(" - ", 1)[0]).strip()
        new = _drop(text, lambda s, own=own: bool(NON_VISUAL.match(s)) or bool(_others_in(s, names, own)))
        if new != " ".join(sentences(text)):
            run.prompt_fix(pd, fname, text, new, f"only {own}, as seen: other characters and dossier notes taken out "
                           "(a character picture shows one character)")


def _step11(pd: Path, slug: str, run: _Run) -> None:
    names = _names(pd, slug)
    views: dict[str, set[str]] = {}
    for fname, text in _prompt_files(pd, slug, step_numbers.TURNAROUNDS):
        stem = fname[:-4].split(" - ", 1)[0]
        m = re.match(r"^(.*?)\s+(front|side|back|profile|three[- ]quarter|3/4|left|right)\b", stem, re.IGNORECASE)
        who = (m.group(1) if m else stem).strip()
        if m:
            v = m.group(2).lower()
            views.setdefault(who, set()).add("side" if v in ("profile", "left", "right") else v)
        new = _drop(text, lambda s, who=who: bool(NON_VISUAL.match(s)) or bool(_others_in(s, names, who)))
        why = []
        if new != " ".join(sentences(text)):
            why.append("other characters and dossier notes taken out")
        add = []
        if not POSE.search(new or text):
            add.append("Neutral A-pose, arms slightly away from the body, full body in frame")
        if not BACKGROUND.search(new or text):
            add.append("on a plain white background, even flat lighting")
        if add:
            new = f"{(new or text).rstrip('. ')}. {', '.join(add)}."
            why.append("turnaround standard added (neutral A-pose, plain background)")
        if why:
            run.prompt_fix(pd, fname, text, new, "; ".join(why), severity="minor")
    for who, have in sorted(views.items()):
        miss = [v for v in ("front", "side", "back") if v not in have]
        if miss:
            run.flag(who, f"{who}: the turnaround has no {', '.join(miss)} view: a model sheet shows front, side and "
                     "back so every angle stays on model.", character=who)


def _step12(pd: Path, slug: str, run: _Run) -> None:
    names = _names(pd, slug)
    for fname, text in _prompt_files(pd, slug, step_numbers.SETS):
        new = _drop(text, lambda s: (bool(_others_in(s, names)) or bool(PEOPLE.search(s))) and not NO_PEOPLE.search(s))
        why = []
        if new != " ".join(sentences(text)):
            why.append("people and characters taken out")
        if not NO_PEOPLE.search(new or text):
            new = f"{(new or text).rstrip('. ')}. Empty set, no people."
            why.append("marked as an empty set")
        if why:
            run.prompt_fix(pd, fname, text, new, "a static set is an empty plate the characters are placed in: "
                           + "; ".join(why))
    sets = _set_names(pd)
    if sets:
        for sc in _scenes(pd):
            place = place_of(str(sc.get("heading") or ""))
            if place and not _set_for(place, sets):
                run.flag(f"{_sid(sc)} set", f"{_sid(sc)} takes place at {place}, which has no Step 12 set: its "
                         "keyframes are drawn without a locked set.", severity="major", scene_id=_sid(sc))


# ---------------------------------------------------------------------------------------------------- 13: shot list
def shot_size(sh: dict[str, Any]) -> str:
    t = str(sh.get("type") or sh.get("shot_type") or "").strip().upper()
    return t.split()[0] if t else ""


def _step13(pd: Path, slug: str, run: _Run) -> None:
    path = _p(pd, "shots", "shotlist.json")
    data = _read_json(path)
    if not isinstance(data, dict):
        return
    names = _names(pd, slug)
    script = _screenplay(pd)
    changed = False
    for sc in [s for s in (data.get("scenes") or []) if isinstance(s, dict)]:
        sid = _sid(sc)
        shots = _shots(sc)
        people = _scene_people(script.get(sid), names)
        scene_text = " ".join(f"{e.get('text') or ''} {e.get('character') or ''}"
                              for e in _elements(script.get(sid) or {}))
        story_head = str((script.get(sid) or {}).get("heading") or "").strip()
        if story_head and not _same(place_of(story_head), place_of(str(sc.get("heading") or ""))):
            run.flag(f"{sid} heading", f"{sid}: the shot list is set in \"{sc.get('heading')}\" but the screenplay "
                     f"scene is \"{story_head}\": the shots, set and keyframes follow the wrong place.",
                     severity="major", scene_id=sid)
        prev: dict[str, Any] | None = None
        for k, (shot_id, sh) in enumerate(shots):
            size = shot_size(sh)
            if not size:
                run.flag(shot_id, f"{shot_id}: no shot size (WS, MS, CU, …).", severity="major", scene_id=sid)
            elif size not in SHOT_SIZES:
                run.flag(shot_id, f"{shot_id}: \"{size}\" is not a standard shot size.", scene_id=sid)
            if k == 0 and len(shots) >= 3 and size and size not in ESTABLISHING:
                run.flag(shot_id, f"{shot_id} ({size}) opens {sid}: coverage opens a scene on an establishing "
                         "size (WS/LS) so the audience knows where it is.", scene_id=sid)
            sec = _seconds(sh)
            if sec and not 1.0 <= sec <= 15.0:
                run.flag(shot_id, f"{shot_id}: {sec:g} s is outside 1-15 s per shot.", scene_id=sid)
            cast = [str(c) for c in (sh.get("characters") or []) if str(c).strip()]
            if people:
                stray = [c for c in cast if not any(_named(p, c) or _named(c, p) for p in people)
                         and not _named(c, scene_text)]
                for c in stray:
                    run.flag(shot_id, f"{shot_id}: {c} is in the shot but not in scene {sid} of the screenplay.",
                             severity="major", scene_id=sid, character=c)
            said = f"{sh.get('action') or ''} {sh.get('composition') or ''} {sh.get('blocking') or ''}"
            add = [n for n in names if _named(n, said) and not any(_named(n, c) or _named(c, n) for c in cast)
                   and (not people or n in people)]
            if add:
                if run.auto:
                    sh["characters"] = cast + add
                    changed = True
                    run.fixed(shot_id, f"{shot_id}: {', '.join(add)} {'is' if len(add) == 1 else 'are'} in the shot's "
                              "action: added to its characters (their keyframe and clip now lock their look).",
                              severity="major", scene_id=sid)
                else:
                    run.flag(shot_id, f"{shot_id}: {', '.join(add)} in the action but not in the shot's characters.",
                             severity="major", scene_id=sid)
            if prev is not None and size and size == shot_size(prev) \
                    and str(sh.get("angle") or "").strip().lower() == str(prev.get("angle") or "").strip().lower() \
                    and sorted(cast) == sorted(str(c) for c in (prev.get("characters") or [])) \
                    and str(sh.get("transition") or "cut").lower() == "cut":
                run.flag(shot_id, f"{shot_id} repeats the shot before it (same {size}, angle and people): a jump cut. "
                         "Change the size or move the camera at least 30°.", scene_id=sid)
            prev = sh
    if changed:
        _write_json(path, data)


# -------------------------------------------------------------------------------------------- 14-17: sound & setup
def _step14(pd: Path, slug: str, run: _Run) -> None:
    d = _read_json(_p(pd, "step_models.json"))
    for k, v in (d.items() if isinstance(d, dict) else []):
        eng = str(v.get("engine") if isinstance(v, dict) else v or "").strip().lower()
        if eng and eng not in KNOWN_ENGINES and not any(eng.startswith(x) for x in KNOWN_ENGINES):
            run.flag(f"step {k}", f"Step {k} is set to the engine \"{eng}\", which Studio does not know.")


def _step15(pd: Path, slug: str, run: _Run) -> None:
    vc = _read_json(_p(pd, "voice_cast.json"))
    cast: dict[str, Any] = vc["cast"] if isinstance(vc, dict) and isinstance(vc.get("cast"), dict) else {}
    lower = {str(k).strip().lower(): str(v) for k, v in cast.items()}
    used: dict[str, list[str]] = {}
    for who in sorted(_speakers(pd)):
        v = lower.get(who.lower()) or next((x for k, x in lower.items() if _named(k, who) or _named(who, k)), "")
        if not v:
            run.flag(who, f"{who} speaks but has no voice: their lines cannot be recorded.", severity="major",
                     character=who)
        else:
            used.setdefault(v, []).append(who)
    for v, whos in used.items():
        if len(whos) > 1:
            run.flag(", ".join(whos), f"{' and '.join(whos)} share the voice {v}: each speaking character needs a "
                     "voice of their own.", severity="major")


def _step16(pd: Path, slug: str, run: _Run) -> None:
    folder = _p(pd, "audio", "dialogue")
    for sc in _scenes(pd):
        for shot_id, sh in _shots(sc):
            line = str(sh.get("dialogue") or "").strip()
            if not line:
                continue
            words = len(re.findall(r"[A-Za-z']+", line))
            sec = _seconds(sh)
            if sec and words / 2.5 > sec + 0.5:
                run.flag(shot_id, f"{shot_id}: {words} words need about {words / 2.5:.1f} s to say; the shot is "
                         f"{sec:g} s.", scene_id=_sid(sc))
            if not any((folder / f"{shot_id}{ext}").is_file() for ext in (".wav", ".mp3", ".flac")):
                run.flag(shot_id, f"{shot_id}: the line is not recorded yet.", scene_id=_sid(sc))


def _step17(pd: Path, slug: str, run: _Run) -> None:
    path = _p(pd, "sound_design_v2.json")
    d = _read_json(path)
    if not isinstance(d, dict):
        return
    film = _film_seconds(pd)
    changed = False
    for part in ("score", "foley"):
        sec = d.get(part)
        if not isinstance(sec, dict):
            continue
        try:
            dur = float(sec.get("duration") or 0)
        except (TypeError, ValueError):
            dur = 0.0
        if film > 0 and (dur <= 0 or abs(dur - film) > max(2.0, 0.1 * film)):
            if run.auto:
                sec["duration"] = int(round(film))
                changed = True
                run.fixed(part, f"The {part} ran {dur:g} s for a {film:g} s film: set to {int(round(film))} s.")
            else:
                run.flag(part, f"The {part} runs {dur:g} s for a {film:g} s film.")
    foley: dict[str, Any] = d["foley"] if isinstance(d.get("foley"), dict) else {}
    cues = sum(1 for sc in _scenes(pd) for _i, sh in _shots(sc) if str(sh.get("sound") or "").strip())
    if str(foley.get("preset") or "").lower() == "silent" and cues:
        run.flag("foley", f"Foley is silent, but {cues} shots have sound cues: the film plays without its sounds.",
                 severity="major")
    if changed:
        _write_json(path, d)


# ----------------------------------------------------------------------------------------------- 18: keyframes
def keyframe_fix(text: str, *, names: list[str], cast: list[str], scene_people: list[str], place: str,
                 set_token: str) -> tuple[str, list[str]]:
    """A Step 18 prompt held to the standard: one discrete moment, the scene's static set, the shot's characters and
    no character the scene does not have, only what can be seen. Returns (fixed text, what was changed)."""
    from . import prompt_review
    why: list[str] = []
    out = visual_only(text)
    if out != " ".join(sentences(text)):
        why.append("dossier notes (motivation, speech, arc) taken out: a picture shows only what is seen")
    if scene_people:
        strangers = [n for n in names if _named(n, out) and not any(_named(n, x) or _named(x, n) for x in scene_people + cast)]
        if strangers:
            out = _drop(out, lambda s: any(_named(n, s) for n in strangers))
            why.append(f"{', '.join(strangers)} taken out: not in this scene of the story")
    still = prompt_review.fix_prompt(out, names)
    if still and still != out and prompt_review.problems(out, names):
        out = still
        why.append("made one discrete moment (later stages and movement taken out)")
    missing = [c for c in cast if not _named(c, out)]
    if missing:
        out = f"{out.rstrip('. ')}. In frame: {', '.join(missing)}."
        why.append(f"{', '.join(missing)} added: in the shot per the shot list")
    if place and not any(w.lower() in out.lower() for w in re.findall(r"[A-Za-z']{4,}", place)):
        out = f"{out.rstrip('. ')}. Set ({place}): {set_token or place}."
        why.append(f"static set {place} added")
    return out.strip(), why


def _step18(pd: Path, slug: str, run: _Run) -> None:
    from . import keyframe_store
    meta = keyframe_store.load(pd)
    prompts = meta.get("prompts") if isinstance(meta.get("prompts"), dict) else {}
    if not prompts:
        return
    names = _names(pd, slug)
    script = _screenplay(pd)
    locked = {str(x) for x in (meta.get("locked") or [])}
    mine = keyframe_store.kept(meta) - locked
    book_locs = {str(x.get("name") or "").strip().lower(): str(x.get("token") or "")
                 for x in (_book(pd).get("locations") or []) if isinstance(x, dict)}
    sets = _set_names(pd)
    changed: list[str] = []
    for sc in _scenes(pd):
        sid = _sid(sc)
        # The set the story puts the scene in: the screenplay's heading, else the shot list's.
        place = place_of(str((script.get(sid) or {}).get("heading") or sc.get("heading") or ""))
        set_name = _set_for(place, sets)
        set_token = str(sc.get("set_visual_description") or "").strip() or sets.get(set_name, "") \
            or book_locs.get(place.lower(), "")
        set_token = " ".join(sentences(set_token)[:2])
        people = _scene_people(script.get(sid), names)
        for shot_id, sh in _shots(sc):
            text = str(prompts.get(shot_id) or "").strip()
            if not text:
                continue
            cast = [str(c) for c in (sh.get("characters") or []) if str(c).strip()]
            new, why = keyframe_fix(text, names=names, cast=cast, scene_people=people,
                                    place=(set_name.upper() if set_name else place), set_token=set_token)
            for other in re.findall(r"\bSet\s*\(([^)]+)\)", text):
                if place and not (_same(other, place) or (set_name and _same(other, set_name))):
                    run.flag(shot_id, f"{shot_id} is in {place} but its prompt places it in the set {other}.",
                             severity="major", scene_id=sid, current_text=text, highlight=f"Set ({other})")
            if not why:
                continue
            fname = f"{shot_id}.txt"
            reason = "; ".join(why)
            if shot_id in locked:
                run.flag(fname, f"{shot_id} (locked): {reason}. Unlock it to apply.", severity="major", scene_id=sid,
                         current_text=text)
            elif shot_id in mine or not run.auto:
                opts = [{"label": "Use the corrected prompt", "summary": reason, "replacement_text": new}]
                run.flag(fname, f"{shot_id} (your prompt, left as it is): {reason}.", severity="major", scene_id=sid,
                         current_text=text, ambiguous=True, options=opts)
            else:
                keyframe_store.set_prompt(pd, meta, shot_id, new, default=new)     # a fix, not your edit
                changed.append(shot_id)
                run.fixed(fname, f"{shot_id}: {reason}.", severity="major", scene_id=sid, current_text=new)
    if changed:
        keyframe_store.save(pd, meta, changed)


# ------------------------------------------------------------------------------------------- 19-23: the film itself
def _step19(pd: Path, slug: str, run: _Run) -> None:
    from . import video_prompt_audit
    names = _names(pd, slug)
    vp = _read_json(_p(pd, "video_prompts.json"))
    vp = vp if isinstance(vp, dict) else {}
    for sc in _scenes(pd):
        for shot_id, sh in _shots(sc):
            if not _p(pd, "videos", f"{shot_id}.mp4").is_file():
                run.flag(shot_id, f"{shot_id} has no clip yet.", scene_id=_sid(sc))
            rec = vp.get(shot_id)
            text = str(rec.get("prompt") if isinstance(rec, dict) else rec or "").strip()
            if not text:
                continue
            cast = [str(c) for c in (sh.get("characters") or []) if str(c).strip()]
            extra = [n for n in names if _named(n, text) and not any(_named(n, c) or _named(c, n) for c in cast)]
            if extra:
                run.flag(shot_id, f"{shot_id}: your motion prompt brings in {', '.join(extra)}, who {'is' if len(extra) == 1 else 'are'} "
                         "not in the shot: the clip will add them.", severity="major", scene_id=_sid(sc),
                         current_text=text)
            res = video_prompt_audit.audit_video_prompt(text, characters=cast, duration=_seconds(sh) or 4.0)
            for f in res.get("findings") or []:
                if not f.get("fixed"):
                    run.flag(shot_id, f"{shot_id}: {f.get('message')}", scene_id=_sid(sc), highlight=str(f.get("words") or ""))


def _step20(pd: Path, slug: str, run: _Run) -> None:
    pre = _p(pd, "videos", "pre_lipsync")
    for sc in _scenes(pd):
        for shot_id, sh in _shots(sc):
            if str(sh.get("dialogue") or "").strip() and _p(pd, "videos", f"{shot_id}.mp4").is_file() \
                    and not (pre / f"{shot_id}.mp4").is_file():
                run.flag(shot_id, f"{shot_id} has dialogue but is not lip-synced.", scene_id=_sid(sc))


def _step21(pd: Path, slug: str, run: _Run) -> None:
    edl = _read_json(_p(pd, "edit", "edl.json"))
    if not isinstance(edl, dict):
        return
    cut = (edl.get("cuts") or {}).get(edl.get("current") or "main") if isinstance(edl.get("cuts"), dict) else None
    clips = ((cut or {}).get("tracks") or {}).get("video") if isinstance(cut, dict) else None
    if not isinstance(clips, list):
        return
    order = [shot_id for sc in _scenes(pd) for shot_id, _sh in _shots(sc)]
    seen: list[str] = []
    for c in clips:
        if not isinstance(c, dict):
            continue
        try:
            sid = f"{c.get('scene')}-{int(c.get('shot') or 0):02d}"
            sec = float(c.get("seconds") or 0)
        except (TypeError, ValueError):
            continue
        seen.append(sid)
        if sec <= 0:
            run.flag(str(c.get("id") or sid), f"{sid} runs {sec:g} s in the cut.", severity="major")
    missing = [s for s in order if s not in seen]
    if missing:
        run.flag("cut", f"{len(missing)} shot(s) are not in the cut: {', '.join(missing[:8])}"
                 + ("…" if len(missing) > 8 else "") + ".", severity="major")
    pos = [order.index(s) for s in seen if s in order]
    if any(b < a for a, b in zip(pos, pos[1:], strict=False)):
        run.flag("cut", "The cut plays shots out of story order: check it is on purpose (a flashback), else follow the "
                 "shot list.")


def _step22(pd: Path, slug: str, run: _Run) -> None:
    path = _p(pd, "postprod_v2.json")
    d = _read_json(path)
    mix = d.get("mix") if isinstance(d, dict) and isinstance(d.get("mix"), dict) else None
    if mix is None:
        return
    changed = False
    try:
        lufs = float(mix.get("lufs", -14))
        dlg, score = float(mix.get("dialogue_db", 0)), float(mix.get("score_db", -6))
    except (TypeError, ValueError):
        run.flag("mix", "The mix levels are not numbers.", severity="major")
        return
    if not -24 <= lufs <= -9:
        if run.auto:
            mix["lufs"] = -14
            changed = True
            run.fixed("lufs", f"Loudness target {lufs:g} LUFS is outside -24..-9: set to -14 LUFS (YouTube/Spotify "
                      "streaming standard; -23/-24 for broadcast).", severity="major")
        else:
            run.flag("lufs", f"Loudness target {lufs:g} LUFS is outside -24..-9.", severity="major")
    has_lines = bool(_speakers(pd))
    if has_lines and score > dlg - 6:
        if run.auto:
            mix["score_db"] = dlg - 6
            changed = True
            run.fixed("score_db", f"The score ({score:g} dB) sat within 6 dB of dialogue ({dlg:g} dB): lowered to "
                      f"{dlg - 6:g} dB so every line is heard.", severity="major")
        else:
            run.flag("score_db", "The score is within 6 dB of the dialogue.", severity="major")
    if has_lines and mix.get("ducking") is False:
        if run.auto:
            mix["ducking"] = True
            changed = True
            run.fixed("ducking", "Ducking turned on: the score dips under the dialogue.")
        else:
            run.flag("ducking", "Ducking is off while the film has dialogue.")
    if changed:
        _write_json(path, d)


def _probe(f: Path) -> dict[str, Any]:
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    try:
        out = subprocess.check_output([exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=width,height,r_frame_rate", "-of", "json", str(f)],
                                      text=True, timeout=20, stdin=subprocess.DEVNULL)
        st = (json.loads(out).get("streams") or [{}])[0]
        num, _, den = str(st.get("r_frame_rate") or "0/1").partition("/")
        return {"w": int(st.get("width") or 0), "h": int(st.get("height") or 0),
                "fps": float(num) / float(den or 1) if float(den or 1) else 0.0}
    except (OSError, ValueError, subprocess.SubprocessError, ZeroDivisionError):
        return {}


def _step23(pd: Path, slug: str, run: _Run) -> None:
    master = _p(pd, "films", "master_cut.mp4")
    if not master.is_file():
        run.flag("master_cut.mp4", "There is no master yet: export the film.")
        return
    info = _probe(master)
    if not info:
        return
    if info["fps"] and not any(abs(info["fps"] - r) < 0.02 for r in FRAME_RATES):
        run.flag("frame rate", f"The master runs at {info['fps']:.3f} fps: delivery standards are 23.976/24/25/29.97/30.",
                 severity="major")
    prod = _read_json(_p(pd, "production.json"))
    aspect = str(prod.get("aspect") or "") if isinstance(prod, dict) else ""
    m = re.match(r"^(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)$", aspect)
    if m and info["w"] and info["h"]:
        want, got = float(m.group(1)) / float(m.group(2)), info["w"] / info["h"]
        if abs(want - got) > 0.03 * want:
            run.flag("aspect", f"The master is {info['w']}x{info['h']} ({got:.2f}:1); the project is {aspect}.",
                     severity="major")


_CHECKS = {1: _step1, 2: _step2, 3: _step3, 4: _step4, 5: _step5, 6: _step6, 7: _step7, 8: _step8, 9: _step9,
           10: _step10, 11: _step11, 12: _step12, 13: _step13, 14: _step14, 15: _step15, 16: _step16, 17: _step17,
           18: _step18, 19: _step19, 20: _step20, 21: _step21, 22: _step22, 23: _step23}


def audit(pd: Path, slug: str, step: int, *, auto_apply: bool = True) -> dict[str, Any]:
    """Hold one step to its standard and the story. Returns {"step", "issues", "fixes", "error"?}."""
    step = step_files.check_step(step)
    run = _Run(step, auto_apply)
    try:
        _CHECKS[step](pd, slug, run)
    except Exception as e:                                # the step's own audit is still reported
        log.warning("standards check of step %s in %s failed: %s", step, slug, e)
        return {"step": step, "issues": run.issues, "fixes": run.fixes, "error": str(e)}
    return {"step": step, "issues": run.issues, "fixes": run.fixes}
