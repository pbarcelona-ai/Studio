"""Each step's auditor holds the step to the craft standard of that step and to the story, and fixes what it can.

audit(pd, slug, step) runs the checks of one pipeline step (01-23) and returns findings in the audit's issue format
(early_prompt_audit._make_issue). early_prompt_audit.audit_step() runs it for every step, after the step's own checks
and before the prompt review, so every "Audit" button of the page runs it.

What each step is held to (story_flow_requirements.md, kept as data in scripts/story_standards.py, then the story):

  01 Ingest       the source text is there, readable (no mis-decoded characters such as "â€™": fixed).
  02 Chapters     every chapter has text; chapters are numbered 1..n in order (fixed).
  03 Coverage     logline: 1-2 sentences, 25-35 words (50 at most), a descriptor instead of the protagonist's name
                  (replaced by the coverage's logline_descriptor: fixed), a goal and stakes; a present-tense synopsis
                  of 300+ characters; script and writer verdicts; comments on premise, plot & pacing, characters,
                  dialogue, structure, commercial viability; header format and page count (fixed), title (fixed).
  04 Scope        a standard delivery aspect ratio; the planned runtime matches the shot list's running time (±35 %);
                  locations and speaking cast within the scope of the runtime (story_standards.scope_for).
  05 Outline      the acts' shares add up to 100 % (fixed); Acts I/II/III about 25/50/25 %; the 11 beats of the
                  three-act template; beats linked by cause and effect; the overview (title, genre, logline: fixed
                  from the coverage; theme, want, need, antagonist).
  06 Screenplay   scene headings "INT. PLACE - TIME" (fixed); a time of day; character cues in CAPS (fixed); present
                  tense action of what the camera sees (no thoughts); short parentheticals; action paragraphs of at
                  most 4 lines; no camera directions; few transitions; 1 page ~ 1 minute; every speaker is a character
                  of the story; a dialogue line that reads as stage direction is flagged.
  07 Style        no word both asked for and forbidden (fixed); a style prompt exists; the style does not ask for what
                  the world rules forbid; the negatives suppress AI artifacts (morphing, extra fingers, …: fixed).
  08 Continuity   a token describes what can be seen (dossier notes taken out: fixed) and locks age, hair, eyes and
                  wardrobe, without micro-detail; the voice matches the story's pronouns (fixed); locations lock 2-3
                  landmarks and a light source; a scene-by-scene log (time, place, characters, props: fixed); every
                  character and scene location has an entry.
  09 Props        a prop picture shows the prop alone on a plain background (fixed), names its material, has no
                  micro-detail; a backdrop is an empty plate with depth planes (fixed) and lighting; every prop has
                  a tier: hero, supporting or background (fixed).
  10 Cast         a character picture shows that character only, by what can be seen (fixed); no action and nothing
                  behind them, in the cast dossier and the picture prompt (fixed); a 15-25 word token; no
                  micro-detail; no two characters with the same palette.
  11 Turnarounds  neutral pose on a plain background (fixed); no action and nothing behind the character, in the
                  outfit and the prompt (fixed); front, 3/4, side and back views.
  12 Static Sets  an empty plate (fixed), a 35mm master view (fixed), depth planes (fixed), a fixed light source with
                  a direction, 2-3 landmarks, restrained detail; every scene location has a set.
  13 Shots        a size and an action on every shot; a scene opens on an establishing size; conversations get a
                  medium/OTS/two-shot, longer scenes a close-up; 1-2 characters and props a shot; no jump cut; 1-15 s
                  per shot; the shot's people are characters of its scene; one named in the action is in its cast
                  list (fixed).
  14 Hardware     every assigned engine is a known engine.
  15 Voices       every speaking character has a voice; two speakers do not share one.
  16 Dialogue     every line has its recording; a line fits its shot (about 2.5 words a second).
  17 Score        the score and foley run as long as the film (fixed); foley is not silent when shots have sound.
  18 Keyframes    each prompt is one discrete moment (prompt_review), in the scene's static set, with the shot's
                  characters and no character the scene does not have, only what can be seen, with its shot size,
                  the film's aspect ratio and the shot's lighting (all fixed); no keyframe repeats the one before.
                  Prompts you edited or locked are never rewritten: their fix is offered as a decision.
  19 Video        every shot has its clip; your motion prompts name only the shot's characters, describe motion, ask
                  for one camera move and pass the video prompt auditor.
  20 Polish       every speaking close or medium shot is lip-synced with the engine its style routes to
                  (lipsync_router); a speaker with no human mouth has the mouth in the motion prompt; profile and
                  two-shots without a speaker side are flagged; the last run's failures and short clips are flagged.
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
import story_standards as std

from . import prompt_formulas, step_files, step_numbers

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
BACKGROUND = re.compile(r"\b(?:plain|neutral|seamless|white|grey|gray|isolated|studio)\b[^.]{0,30}\b(?:background|backdrop)\b"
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
                 "local", "ffmpeg", "kokoro", "elevenlabs", "piper", "latentsync", "musetalk", "mmaudio",
                 "mmaudio_video", "hunyuan_foley", "tangoflux", "stable_audio", "cloud", "kaggle", "ollama", "sdxl",
                 "qwen", "qwen3_tts", "indextts2", "orpheus_tts", "qwen_image_edit", "fal", "replicate", "openai",
                 "veo", "kling", "runway", "claude", "codex", "sd_cli", "pack:", "flux2", "flux2_klein_9b",
                 "flux2-klein-9b", "pika_h3_flex", "pika_h3_flex_turbo", "flashvsr", "seedvr2_3b", "realesrgan",
                 "local_synth", "nvenc", "cpu_ffmpeg", "off"}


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
           "detective", "agent", "uncle", "aunt", "little", "old", "young", "big", "mister", "madam", "king", "queen",
           # a colour or size is no first name: "black lower legs" in the fox's prompt is not BLACK PANTHER
           "black", "white", "red", "green", "blue", "grey", "gray", "brown", "yellow", "orange", "golden",
           "small", "large", "giant", "tiny"}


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
    """{lower-case set name: its description} of Step 13 (sets_custom.json and the set prompt files)."""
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
    """The Step 13 set name that is the scene's place ('' when there is none)."""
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
    path = _p(pd, "readin", "coverage.json")
    cov = _read_json(path)
    if not isinstance(cov, dict):
        return
    changed = False
    log_line = str(cov.get("logline") or "").strip()
    chars = [c for c in (cov.get("characters") or []) if isinstance(c, dict)]
    if log_line:
        n_words, n_sent = len(log_line.split()), len(sentences(log_line))
        if n_words > std.LOGLINE_MAX or n_sent > 2:
            run.flag("logline", f"The logline is {n_words} words in {n_sent} sentences: the standard is 1-2 sentences, "
                     f"ideally {std.LOGLINE_IDEAL[0]}-{std.LOGLINE_IDEAL[1]} words (never over {std.LOGLINE_MAX}).",
                     severity="major", current_text=log_line)
        elif n_words < 15:
            run.flag("logline", f"The logline is {n_words} words: too thin to carry protagonist, goal, obstacle and "
                     "stakes.", current_text=log_line)
        # A logline uses an evocative descriptor, not a proper name ("a burned-out detective").
        named = [str(c.get("name") or "").strip() for c in chars
                 if str(c.get("name") or "").strip() and _named(str(c["name"]), log_line)]
        descriptor = str(cov.get("logline_descriptor") or "").strip()
        hero = next((c for c in chars if "protagonist" in str(c.get("role") or "").lower()), chars[0] if chars else {})
        if named:
            fixed = log_line
            lead = named[0]
            # The descriptor describes the protagonist: only their name is replaced by it.
            if descriptor and str(hero.get("name") or "").strip() in named:
                lead = str(hero["name"]).strip()
                words_ = [w for w in re.findall(r"[A-Za-z0-9']+", re.sub(r"\s*\([^)]*\)", "", lead)) if w]
                pat = r"\b" + r"\s+".join(re.escape(w) for w in words_) + r"\b" if words_ else ""
                if pat and re.search(pat, fixed, re.IGNORECASE):
                    # First mention: the descriptor ("a burned-out detective"); later ones: "the detective".
                    fixed = re.sub(pat, descriptor, fixed, count=1, flags=re.IGNORECASE)
                    later = f"the {descriptor.split()[-1]}"
                    fixed = re.sub(pat, later, fixed, flags=re.IGNORECASE)
                    for w in words_:                 # "Jack" or "Marlowe" alone, not a title such as "Captain"
                        if len(w) >= 3 and w.lower() not in _TITLES:
                            fixed = re.sub(rf"\b{re.escape(w)}\b", later, fixed, flags=re.IGNORECASE)
                    fixed = fixed[:1].upper() + fixed[1:]
            if fixed != log_line and run.auto:
                cov["logline"] = fixed
                changed = True
                run.fixed("logline", f"The logline named {lead}: replaced by the descriptor \"{descriptor}\" (a "
                          "logline uses an evocative descriptor, not a proper name).", current_text=fixed)
            else:
                run.flag("logline", f"The logline names {', '.join(named)}: use an evocative descriptor (\"a burned-out "
                         "detective\") instead of a proper name, unless they are a famous real figure.",
                         current_text=log_line, highlight=named[0],
                         ambiguous=fixed != log_line,
                         options=[{"label": "Use the descriptor", "summary": descriptor, "replacement_text": fixed}]
                         if fixed != log_line else None)
        if not std.GOAL_WORDS.search(log_line):
            run.flag("logline", "The logline has no concrete goal (\"must …\"): " + std.LOGLINE_FORMULA,
                     current_text=log_line)
        if not std.STAKES_WORDS.search(log_line):
            run.flag("logline", "The logline does not say what is at stake (\"or else …\"): " + std.LOGLINE_FORMULA,
                     current_text=log_line)
    syn = str(cov.get("synopsis") or "").strip()
    if not syn:
        run.flag("synopsis", "Coverage has no synopsis: a linear, present-tense summary of the whole plot, ending "
                 "included.", severity="major")
    else:
        past, pres = len(std.PAST_TENSE.findall(syn)), len(std.PRESENT_TENSE.findall(syn))
        if past >= 3 and past > pres:
            run.flag("synopsis", f"The synopsis is told in the past tense ({past} past-tense verbs): coverage writes it "
                     "strictly in the present tense.", current_text=syn)
        if len(syn) < 300:
            run.flag("synopsis", f"The synopsis is {len(syn)} characters: it tells the whole plot, ending included "
                     "(300 characters at least).", current_text=syn)
    if str(cov.get("verdict") or "").strip() not in std.VERDICTS:
        run.flag("verdict", "Coverage has no verdict for the script (Pass, Consider or Recommend).", severity="major")
    if str(cov.get("writer_verdict") or "").strip() not in std.VERDICTS:
        run.flag("writer_verdict", "Coverage has no verdict for the writer (Pass, Consider or Recommend): the "
                 "standard grades both script and writer.")
    raw_notes = cov.get("coverage_notes")
    notes: dict[str, Any] = raw_notes if isinstance(raw_notes, dict) else {}
    missing = [k for k in std.COVERAGE_COMMENTS if not str(notes.get(k) or "").strip()]
    if missing:
        run.flag("coverage_notes", "The comments do not cover " + ", ".join(k.replace("_", " & ") for k in missing)
                 + " (the standard evaluates premise, plot & pacing, characters, dialogue, structure and commercial "
                 "viability: budget, audience, comparable titles).")
    # The header block: title, genre, format, page count (1 page = about 1 minute).
    prod = _read_json(_p(pd, "production.json"))
    minutes = 0.0
    if isinstance(prod, dict):
        try:
            minutes = float(prod.get("target_minutes") or 0)
        except (TypeError, ValueError):
            minutes = 0.0
    if minutes > 0 and run.auto:
        add: dict[str, Any] = {}
        if not str(cov.get("format") or "").strip():
            add["format"] = "feature" if minutes >= 60 else ("pilot" if 40 <= minutes < 60 else "short")
        if not cov.get("page_count"):
            add["page_count"] = max(1, int(round(minutes)))
        if add:
            cov.update(add)
            changed = True
            run.fixed("header", "Coverage header completed: " + ", ".join(f"{k} {v}" for k, v in add.items())
                      + " (one page is about one minute of screen time).")
    if not str(cov.get("title") or "").strip():
        title = str(_book(pd).get("title") or "").strip()
        if title and run.auto:
            cov["title"] = title
            changed = True
            run.fixed("title", f"Coverage header title set to \"{title}\" (from the continuity book).")
        elif not title:
            run.flag("title", "The coverage header has no title.")
    if not [e for e in (cov.get("key_events") or []) if str(e).strip()]:
        run.flag("key_events", "Coverage lists no key events: the outline and screenplay follow them.", severity="major")
    if changed:
        _write_json(path, cov)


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
    if target > 0:
        lim = std.scope_for(target / 60)
        script = _screenplay(pd)
        places = {place_of(str(d.get("heading") or "")).lower() for d in script.values()} - {""}
        speakers = _speakers(pd)
        if len(places) > int(lim["locations"]):
            run.flag("locations", f"{len(places)} locations for a {lim['label']} of {target / 60:g} min: a tight scope "
                     f"keeps to {lim['locations']} primary settings (merge or cut locations).")
        if len(speakers) > int(lim["cast"]):
            run.flag("cast", f"{len(speakers)} speaking characters for a {lim['label']}: cap the active cast at about "
                     f"{lim['cast']} so every arc resolves.")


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
    # A three-act film (an episodic series has one act per episode and its own beats).
    three_act = len(acts) == 3 and not any("episode" in str(a.get("name") or "").lower() for a in acts)
    if three_act and len(shares) == 3:
        for i, (lo, hi) in enumerate(std.ACT_SHARES):
            if not lo <= shares[i] <= hi:
                run.flag(f"act {i + 1}", f"Act {'I' * (i + 1)} takes {shares[i] * 100:.0f} % of the film: the "
                         f"three-act outline keeps it at about {'half' if i == 1 else 'a quarter'} "
                         f"({lo * 100:.0f}-{hi * 100:.0f} %).")
        text = " ".join(f"{b.get('name') or ''} {b.get('description') or ''}" for a in acts
                        for b in (a.get("beats") or []) if isinstance(b, dict)).lower()
        gone = [name for name, keys in std.OUTLINE_BEATS if not any(k in text for k in keys)]
        if gone:
            run.flag("beats", "The outline does not show these beats of the three-act template: " + ", ".join(gone) + ".")
    prev_beats = [b for a in acts for b in (a.get("beats") or []) if isinstance(b, dict)]
    for b in prev_beats[1:]:
        desc = str(b.get("description") or "")
        if std.AND_THEN.match(desc):
            run.flag(str(b.get("name") or "beat"), f"\"{b.get('name')}\" follows with \"and then\": link beats by cause "
                     "and effect (\"therefore\" or \"but\").", current_text=desc)
    ov = d.get("overview") if isinstance(d.get("overview"), dict) else None
    cov = _read_json(_p(pd, "readin", "coverage.json"))
    cov = cov if isinstance(cov, dict) else {}
    if three_act:
        fill ={k: str(cov.get(k) or "").strip() for k in ("title", "genre", "logline")}
        ov = dict(ov or {})
        add = {k: v for k, v in fill.items() if v and not str(ov.get(k) or "").strip()}
        if add and run.auto:
            ov.update(add)
            d["overview"] = ov
            _write_json(path, d)
            run.fixed("overview", "Story overview completed from the coverage: " + ", ".join(add) + ".")
        gone_ov = [k for k in ("theme", "want", "need", "antagonist") if not str(ov.get(k) or "").strip()]
        if gone_ov:
            run.flag("overview", "The story overview has no " + ", ".join(gone_ov) + " (theme, the protagonist's want "
                     "vs need, the antagonist or primary obstacle).")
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
    import screenplay
    fp_before = _fingerprint(screenplay, pd)
    touched = False
    for sid, doc in _screenplay(pd).items():
        path = _p(pd, "screenplay", f"scene-{sid}.json")
        heading = str(doc.get("heading") or "")
        changed = False
        before = screenplay.content_hash(doc)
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
                th = std.THOUGHT.search(txt)
                if th:
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: \"{th.group(0)}\" is a thought the camera "
                             "cannot film: show it through action or sound.", scene_id=sid, line_index=i,
                             element_type="action", current_text=txt, highlight=th.group(0))
                if std.PAST_ACTION.search(txt) and not std.PRESENT_TENSE.search(txt):
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: action is written in the past tense: "
                             "screenplay action is strictly present tense.", scene_id=sid, line_index=i,
                             element_type="action", current_text=txt)
                cm = CAMERA_IN_ACTION.search(txt)
                if cm:
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: \"{cm.group(0)}\" is a camera direction; "
                             "the screenplay describes what happens, the shot list chooses the camera.", scene_id=sid,
                             line_index=i, element_type="action", current_text=txt, highlight=cm.group(0))
            elif e.get("type") == "dialogue":
                who = re.sub(r"\s*\([^)]*\)", "", str(e.get("character") or "")).strip()
                cue = str(e.get("character") or "")
                if who and cue != cue.upper():
                    if run.auto:
                        e["character"] = cue.upper()
                        changed = True
                        run.fixed(f"{sid} line {i + 1}", f"{sid}: character cue \"{cue}\" written in ALL CAPS.",
                                  scene_id=sid)
                    else:
                        run.flag(f"{sid} line {i + 1}", f"{sid}: character cue \"{cue}\" is not in ALL CAPS.",
                                 scene_id=sid)
                note = str(e.get("note") or "").strip()
                if len(note.split()) > 8:
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: the parenthetical \"{note}\" is long: a "
                             "parenthetical is a few words of how the line is said.", scene_id=sid, line_index=i)
                if who and names and not any(_named(n, who) or _named(who, n) for n in names) \
                        and who.lower() not in lownames:
                    run.flag(f"{sid} line {i + 1}", f"{sid}: {who} speaks but is not a character of the story (Step 05/"
                             "08): add them or give the line to the right character.", severity="major", scene_id=sid,
                             line_index=i, element_type="dialogue", character=who)
                if txt and not FIRST_SECOND.search(txt) and THIRD_BODY.match(txt.strip()):
                    run.flag(f"{sid} line {i + 1}", f"{sid} line {i + 1}: {who}'s line \"{txt}\" reads as a stage "
                             "direction, not speech: it belongs in an action line.", severity="major", scene_id=sid,
                             line_index=i, element_type="dialogue", character=who, current_text=txt)
        if changed:
            _write_json(path, doc)
            _keep_approval(pd, sid, before, screenplay.content_hash(doc))
            touched = True
    if touched and fp_before:
        # The shot list was built from this screenplay: a format fix must not mark it as built from an old draft.
        stamp_path = _p(pd, screenplay.STAMP_FILE)
        stamp = _read_json(stamp_path)
        fp_after = _fingerprint(screenplay, pd)
        if isinstance(stamp, dict) and stamp.get("fingerprint") == fp_before and fp_after:
            stamp["fingerprint"] = fp_after
            _write_json(stamp_path, stamp)
    _screenplay_length(pd, run)


def _fingerprint(screenplay: Any, pd: Path) -> str:
    try:
        return str(screenplay.fingerprint(pd) or "")
    except Exception as e:                          # no film plan, or an unreadable one: nothing to carry over
        log.debug("screenplay fingerprint of %s: %s", pd, e)
        return ""


def _keep_approval(pd: Path, sid: str, before: str, after: str) -> None:
    """A format fix (heading case, cue in capitals) is not a new draft: an approved scene stays approved."""
    path = _p(pd, "screenplay", "approval.json")
    ap = _read_json(path)
    hashes = ap.get("hashes") if isinstance(ap, dict) else None
    if isinstance(hashes, dict) and hashes.get(sid) == before:
        hashes[sid] = after
        _write_json(path, ap)


def _screenplay_length(pd: Path, run: _Run) -> None:
    """1 page is about 1 minute; transitions are used sparingly."""
    script = _screenplay(pd)
    if not script:
        return
    words = sum(len(str(e.get("text") or "").split()) for d in script.values() for e in _elements(d))
    trans = sum(1 for d in script.values() for e in _elements(d) if e.get("type") == "transition")
    if trans > len(script):
        run.flag("transitions", f"{trans} transitions in {len(script)} scenes: modern scripts use CUT TO: and the "
                 "like sparingly, only where the cut means something.")
    prod = _read_json(_p(pd, "production.json"))
    try:
        minutes = float(prod.get("target_minutes") or 0) if isinstance(prod, dict) else 0.0
    except (TypeError, ValueError):
        minutes = 0.0
    pages = words / std.WORDS_PER_PAGE
    if minutes >= 3 and pages and not 0.5 * minutes <= pages <= 1.5 * minutes:
        run.flag("length", f"The screenplay is about {pages:.1f} pages for a {minutes:g} minute film: one page is about "
                 "one minute of screen time.")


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
    neg_now = _terms(str(gp.get("negatives") or ""))
    low_neg = " ".join(neg_now).lower()
    add_neg = [t for t in std.AI_NEGATIVES if t not in low_neg]
    if add_neg:
        if run.auto:
            gp["negatives"] = ", ".join([*neg_now, *add_neg])
            _write_json(path, gp)
            run.fixed("negatives", "Negative constraints against AI video artifacts added: " + ", ".join(add_neg) + ".")
        else:
            run.flag("negatives", "The negatives do not suppress the common AI video artifacts: " + ", ".join(add_neg))
    rules = (_book(pd).get("world_rules") or {})
    forbidden = _terms(str(rules.get("negative_rules") or "") if isinstance(rules, dict) else "")
    clash = [t for t in forbidden if len(t) > 3 and re.search(rf"\b{re.escape(t)}\b", str(gp.get("positives") or ""),
                                                                re.IGNORECASE)]
    if clash:
        run.flag("positives", f"The style asks for what the story's world rules forbid: {', '.join(clash)}.",
                 severity="major")


# a garment on the body (boots alone are not an outfit: the fox short's girl wore a t-shirt and shorts in the snow)
_BODY_GARMENT = re.compile(r"(?i)\b(?:coat|overcoat|jacket|parka|anorak|sweater|jumper|cardigan|hoodie|sweatshirt|shirt|"
                           r"t-shirt|blouse|top|tunic|dress|gown|robe|kimono|uniform|suit|overalls|dungarees|vest|"
                           r"waistcoat|cloak|cape|poncho|turtleneck|henley|smock|apron|armou?r|onesie|pyjamas|pajamas)\b")
_MOMENT_VERB = re.compile(r"(?i)\b(?:spray|sprays|sprayed|crunch\w*|kick\w*|swirl\w*|splash\w*|drips?|drift\w*|blows?|"
                          r"flies|flutters?|settles?|appears?|fades?|vanish\w*|leads?|scans?|runs?|walks?|turns?|"
                          r"stops?|looks?|reaches?|steps?|falls?)\b")


def drop_moments(tok: str, name: str = "") -> str:
    """A look without its sentences that are sounds or moments of action ("Her boots crunch", "Snow sprays from her
    white boots"). A sentence that is the character's own introduction ("THE GIRL, ten or eleven") stays."""
    import continuity_book
    parts = re.split(r"(?<=[.!?])\s+", str(tok or "").strip())
    bare = re.sub(r"^the\s+", "", str(name or ""), flags=re.I).lower()
    def moment(x: str) -> bool:
        return bool(continuity_book._SOUND_LOOK_RE.search(x) or
                    (_MOMENT_VERB.search(x) and not (bare and bare in x.lower()[:len(bare) + 8])))

    kept: list[str] = []
    for sent in parts:
        clauses = [c.strip() for c in sent.split(";")]            # "Her boots crunch; ~3'6\" tall; short hair"
        good = [c for c in clauses if c and not moment(c)]
        if good:
            joined = "; ".join(good)
            kept.append(joined if re.search(r"[.!?]$", joined) else f"{joined}.")
    out = " ".join(kept).strip()
    return out if out else str(tok or "").strip()


_NEGATED_ITEM = re.compile(r"(?i)(?:[,;]\s*|^\s*)(?:no|without|never)\s+(?:visible\s+)?[a-z][a-z -]{0,30}?(?=\s*(?:[,;.]|$))")


def drop_negated_items(tok: str) -> str:
    """A look without its "no hat, no gloves, without a scarf" items (what is not worn is simply not named)."""
    out = _NEGATED_ITEM.sub("", str(tok or ""))
    out = re.sub(r"\s*,\s*(?=[.;]|$)", "", re.sub(r"(?:\s*,){2,}", ",", out))
    return re.sub(r"\s{2,}", " ", out).strip(" ,;")


def _step8_record(c: dict, chars: list[dict], design_voice: str, run: "_Run") -> bool:
    """A character with a cast record: its required fields are filled (the script's own words, else plain defaults),
    its sex agrees with the story's, and its look text is the one built from the fields. True when it changed."""
    import cast_records
    name = str(c.get("name") or "")
    rec = dict(c["record"])
    changed = False
    gaps = cast_records.missing(rec)
    if gaps:
        others = " ".join(str(o.get("token") or "") for o in chars if o is not c)
        base = cast_records.fallback_character(name, str(c.get("token") or ""), design_voice, "", others)
        for g in gaps:
            if base.get(g):
                rec[g] = base[g]
        if run.auto:
            run.fixed(f"{name} record", f"{name}: the record had no {', '.join(gaps)}; filled so every picture shows the "
                      "same one.", severity="major", character=name)
            changed = True
        else:
            run.flag(f"{name} record", f"{name}: the record has no {', '.join(gaps)}.", severity="major", character=name)
    who = str(rec.get("who") or "")
    if rec.get("kind", "person") == "person" and design_voice in ("male", "female"):
        swap = {"male": (r"\b(woman|girl)\b", {"woman": "man", "girl": "boy"}),
                "female": (r"\b(man|boy)\b", {"man": "woman", "boy": "girl"})}[design_voice]
        fixed = re.sub(swap[0], lambda m: swap[1][m.group(1).lower()], who, flags=re.I)
        fixed = re.sub(r"\b(his|her)\b", "his" if design_voice == "male" else "her", fixed) if fixed != who else fixed
        if fixed != who and run.auto:
            rec["who"] = fixed
            changed = True
            run.fixed(f"{name} record", f"{name}: the record said \"{who}\" but the story calls them "
                      f"{'he' if design_voice == 'male' else 'she'}.", severity="major", character=name)
    tok = cast_records.compile_token(rec)
    if not run.auto:                                      # a check only reports; the book is not changed
        return False
    if changed or tok != c.get("token"):
        c["record"] = rec
        if tok:
            c["token"] = tok
        return True
    return False


def _not_a_person(name: str, tok: str) -> bool:
    """An animal, a creature or a machine (the glowing fox of the fox short has a voice, but no hairstyle)."""
    try:
        from studio_app import turnaround_sheet
        return turnaround_sheet.is_non_humanoid(name, tok)
    except Exception:  # noqa: BLE001  a person is the safe guess: it only adds a hairstyle
        return False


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
        # the story's sex first: a look designed from a wrong stored voice ("a woman" for Jack, whose voice was
        # then corrected to male) would contradict the voice
        import continuity_book as _cbk0
        _d0 = " ".join([str(x.get("description") or "") for x in cov_chars if _same(str(x.get("name") or ""), name)])
        _n0 = _cbk0._lines_about(name, list(_screenplay(pd).values()), [str(o.get("name") or "") for o in chars if o is not c])
        _w0 = _cbk0._voice_from_text(tok, f"{_d0} {_n0}", name) if (_d0 or _n0) else ""
        design_voice = _w0 if _w0 in ("male", "female", "child") and str(c.get("voice") or "") in ("male", "female") \
            else str(c.get("voice") or "")
        rec_mode = isinstance(c.get("record"), dict) and not c.get("manual")
        if rec_mode:
            # a cast record (cast_records): the look is built from its fields, never patched by the word rules below
            if _step8_record(c, chars, design_voice, run):
                changed = True
            tok = str(c.get("token") or "")
        if not rec_mode:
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
            still = drop_moments(tok, name)
            if still != tok and run.auto and still:
                # "Snow sprays from her white boots in small puffs. THE GIRL, ten or eleven. Her boots crunch": a moment and a
                # sound are no look (fox short run 4)
                c["token"] = tok = still
                changed = True
                run.fixed(f"{name} token", f"{name}: sounds and moments of action taken out of the look.", severity="major",
                          character=name)
            neg = drop_negated_items(tok)
            if neg != tok and run.auto and neg:
                # "no hat, no gloves, no accessories": the picture model draws each noun it reads (the lighthouse
                # keeper got a hat)
                c["token"] = tok = neg
                changed = True
                run.fixed(f"{name} token", f"{name}: \"no …\" items taken out of the look: the picture model draws every "
                          "thing it reads, so \"no hat\" drew a hat.", severity="major", character=name)
            still, still_why = _still_clean(tok)
            if still_why and run.auto and still.strip():
                # "wiping her hands on a solid blue towel", "the viewscreen filling with red canyons, paws on the console":
                # every cast picture and turnaround drawn from the look showed them (test_project2)
                c["token"] = tok = still
                changed = True
                run.fixed(f"{name} token", f"{name}: {still_why} — the look is the character standing still with nothing "
                          "behind them.", severity="major", character=name)
            elif still_why:
                run.flag(f"{name} token", f"{name}: the look shows an action or something behind the character: {still_why}.",
                         severity="major", character=name, current_text=tok,
                         options=[{"label": "Take them out", "summary": still_why, "replacement_text": still}] if still.strip() else None)
            words = re.findall(r"[A-Za-z]+", tok)
            # a look says something a picture shows: "The meticulous one. No backstory beyond the rivalry." does not
            locks = [rx for rx in (std.AGE, std.HAIR, std.EYES, std.WARDROBE) if rx.search(tok)]
            bare = len(words) < 6 or re.match(r"^\s*an?\s+normal\b", tok, re.IGNORECASE) or not locks
            if (vis != tok and not vis) or bare:
                # Nothing a picture can show (a point-of-view hero the script never describes: "Thief A" was "protagonist",
                # drawn as a copy of the other thief). Autopilot designs a plain look, distinct from the rest of the cast,
                # that the Step 09 page can change; a person only (a voice marked narrator/creature is left alone).
                import continuity_book
                others = " ".join(str(o.get("token") or "") for o in chars if o is not c)
                looks = continuity_book.default_look(name, design_voice,
                                                     " ".join([tok, story_text[:4000]]), others)
                if run.auto and looks:
                    c["token"] = looks
                    tok = looks
                    changed = True
                    run.fixed(f"{name} token", f"{name}: the story never says what they look like; a plain, distinct look "
                              f"was designed so every picture shows the same person: \"{looks}\". Change it here to "
                              "your own.", severity="major", character=name)
                    words = re.findall(r"[A-Za-z]+", tok)
                    bare = False
            elif run.auto and len(locks) == 1 and std.WARDROBE in locks and not std.AGE.search(tok):
                # the script names only clothes ("Thief A's black low-cut boots strike in sharp beats"): who wears them
                # (sex, age, build, hair) is designed; the script's own clothes stay
                import continuity_book
                others = " ".join(str(o.get("token") or "") for o in chars if o is not c)
                who = continuity_book.default_look(name, design_voice, " ".join([tok, story_text[:4000]]),
                                                   others, outfit=False)
                if who:
                    c["token"] = f"{who.rstrip('.')}; {tok}"
                    tok = c["token"]
                    changed = True
                    words = re.findall(r"[A-Za-z]+", tok)
                    run.fixed(f"{name} token", f"{name}: the story names only their clothes; age, build and hair were "
                              f"added so every picture shows the same person: \"{tok}\".", severity="major",
                              character=name)
            elif (run.auto and str(c.get("voice") or "").lower() in ("male", "female", "child") and not std.HAIR.search(tok)
                  and not _not_a_person(name, tok)
                  and not re.search(r"(?i)\b(?:bald|shaved head|hood(?:ed)?|helmet|hat|cap|beanie|hijab|turban|veil|fedora|beret|"
                                    r"bowler|stetson|trilby|bonnet|headscarf|balaclava|wig|top hat|sombrero)\b", tok)):
                # a person with no hairstyle: each shot gave the fox short's girl a different one (ponytail, headband,
                # white hair). A fixed one is added, distinct from the cast's.
                import continuity_book
                others = " ".join(str(o.get("token") or "") for o in chars if o is not c)
                older = bool(re.search(r"(?i)\b(?:old|elderly|grand\w+|sixties|seventies|eighties)\b", f"{name} {tok}"))
                hair = continuity_book.default_hair(name, others, older=older)
                c["token"] = f"{tok.rstrip('. ')}; {hair}"
                tok = c["token"]
                changed = True
                words = re.findall(r"[A-Za-z]+", tok)
                run.fixed(f"{name} token", f"{name}: the story never gives their hair; \"{hair}\" was added so it stays the "
                          "same in every shot.", severity="major", character=name)
            if (run.auto and tok and str(c.get("voice") or "").lower() in ("male", "female", "child")
                    and not _BODY_GARMENT.search(tok) and not _not_a_person(name, tok)):
                # a person with no clothes in their look: the fox short's girl wore a blue top, a brown dress, a coat
                import continuity_book
                others = " ".join(str(o.get("token") or "") for o in chars if o is not c)
                outfit = continuity_book.default_outfit(name, others)
                c["token"] = tok = f"{tok.rstrip('. ')}; {outfit}"
                changed = True
                words = re.findall(r"[A-Za-z]+", tok)
                run.fixed(f"{name} token", f"{name}: the story never says what they wear; \"{outfit}\" was added so it "
                          "stays the same in every shot.", severity="major", character=name)
            head = (re.findall(r"[a-z]+", re.sub(r"\s*\([^)]*\)", "", name).lower()) or [""])[-1]
            if run.auto and tok and head and _not_a_person(name, f"{name} {tok}") and not re.search(rf"(?i)\b{re.escape(head)}", tok):
                # "Its white fur carries a soft warm amber glow" (The White Fox) never says fox: one shot drew a red fox
                shown = re.sub(r"^(?i:the)\s+", "", name)
                c["token"] = tok = f"{shown}: {tok}"
                changed = True
                words = re.findall(r"[A-Za-z]+", tok)
                run.fixed(f"{name} token", f"{name}: the look never says what they are; the name was put in front.",
                          severity="major", character=name)
            if bare:
                run.flag(f"{name} token", f"{name}: the token \"{tok}\" does not say what they look like (age, build, "
                         "hair, clothes): every picture of them is guessed.", severity="major", character=name,
                         current_text=tok)
            lacks = [k for k, rx in (("age", std.AGE), ("hair", std.HAIR), ("eyes", std.EYES), ("wardrobe", std.WARDROBE))
                     if not rx.search(tok)]
            if tok and len(words) >= 6 and lacks:
                run.flag(f"{name} token", f"{name}: the look token does not lock {', '.join(lacks)}: continuity locks age, "
                         "hair, eyes and wardrobe so they never shift.", character=name, current_text=tok)
            md = std.MICRO_DETAIL.search(tok)
            if md:
                run.flag(f"{name} token", f"{name}: \"{md.group(0)}\" is a micro-detail that flickers in video: use a solid, "
                         "simple anchor instead.", character=name, current_text=tok, highlight=md.group(0))
        import continuity_book as _cbk
        # the coverage entry, also when it names them "The Meticulous Thief (Thief A)"
        desc = " ".join([str(x.get("description") or "") for x in cov_chars
                         if _same(str(x.get("name") or ""), name)
                         or _same(_cbk._cast_name(re.sub(r"^.*\(([^()]+)\)\s*$", r"\1", str(x.get("name") or ""))), name)])
        # The story's own pronouns about them: the same lines the book reads (from their name to the next cast
        # member's). Every sentence naming them made Thief A male from "A yanks it from B's grip. His fingers…"
        near = _cbk._lines_about(name, list(_screenplay(pd).values()),
                                 [str(o.get("name") or "") for o in chars if o is not c])
        # the same reading as the book's own (continuity_book._voice_from_text): counting every pronoun near the
        # name made June (a waitress) male from "June refills his coffee" (Sal's) and "steps in front of him"
        want = _cbk._voice_from_text(tok, f"{desc} {near}", name)
        want = want if want in ("male", "female") else ""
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
    for x in (book.get("locations") or []):
        if not isinstance(x, dict):
            continue
        ln, lt = str(x.get("name") or "").strip(), str(x.get("token") or "").strip()
        if not lt:
            continue
        marks = {m.lower() for m in std.LANDMARK.findall(lt)}
        if len(marks) < 2:
            run.flag(f"{ln} location", f"{ln}: the location token names {len(marks)} landmark(s): lock 2-3 persistent "
                     "landmarks so every angle shows the same place.", current_text=lt)
        if not std.LIGHT.search(lt):
            run.flag(f"{ln} location", f"{ln}: the location token has no light source: lock its direction and colour "
                     "temperature so the shadows match across cuts.", current_text=lt)
    log_rows = _scene_log(pd, _names(pd, slug))
    if log_rows and log_rows != book.get("scene_log"):
        if run.auto:
            book["scene_log"] = log_rows
            changed = True
            run.fixed("scene_log", f"Scene-by-scene continuity log written ({len(log_rows)} scenes: time, location, "
                      "characters and props of each).")
        else:
            run.flag("scene_log", "The continuity book has no up-to-date scene-by-scene log.")
    locs = [str(x.get("name") or "") for x in (book.get("locations") or []) if isinstance(x, dict)]
    for sid, doc in _screenplay(pd).items():
        place = place_of(str(doc.get("heading") or ""))
        if place and locs and not any(_same(place, x) or place.lower() in x.lower() or x.lower() in place.lower()
                                      for x in locs if x):
            run.flag(f"{sid} location", f"{sid}: {place} has no continuity location entry.", scene_id=sid)
    if changed:
        _write_json(path, book)


def _scene_log(pd: Path, names: list[str]) -> list[dict[str, Any]]:
    """[{scene, heading, location, time, characters, props, seconds}] of every scene (the continuity log)."""
    script = _screenplay(pd)
    shots = {_sid(sc): sc for sc in _scenes(pd)}
    out = []
    for sid in sorted(set(script) | set(shots)):
        doc = script.get(sid) or {}
        heading = str(doc.get("heading") or (shots.get(sid) or {}).get("heading") or "")
        m = HEADING.match(normalize_heading(heading))
        props = sorted({str(p).strip() for _i, sh in _shots(shots.get(sid) or {}) for p in (sh.get("props") or [])
                        if str(p).strip()})
        people = _scene_people(doc, names) if doc else sorted({str(c) for _i, sh in _shots(shots.get(sid) or {})
                                                             for c in (sh.get("characters") or [])})
        out.append({"scene": sid, "heading": heading, "location": place_of(heading),
                    "time": (m.group(3) if m and m.group(3) else str(doc.get("time_of_day") or "")).strip(),
                    "characters": people, "props": props,
                    "seconds": round(sum(_seconds(sh) for _i, sh in _shots(shots.get(sid) or {})), 1)})
    return out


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
            if not std.DEPTH.search(new or text):
                new = f"{(new or text).rstrip('. ')}. Layered foreground, midground and background planes."
                why.append("depth planes added (a dynamic backdrop separates foreground, midground and background)")
            if not std.LIGHT.search(new or text):
                run.flag(fname, f"{fname[:-4]}: the backdrop has no lighting descriptor: lock it (\"overcast diffused "
                         "daylight\", \"warm tungsten streetlamp glow\") so it matches the shots.", current_text=text)
            if not std.AMBIENT.search(text):
                run.flag(fname, f"{fname[:-4]}: no ambient motion: a dynamic backdrop keeps slow, controlled movement "
                         "(drifting fog, swaying branches, a flickering sign) so the world feels alive.",
                         current_text=text)
        else:
            if not std.MATERIAL.search(text):
                run.flag(fname, f"{fname[:-4]}: no material or surface (\"scratched matte leather\", \"oxidized "
                         "copper\"): the model keeps its reflections consistent only when the material is named.",
                         current_text=text)
            md = std.MICRO_DETAIL.search(text)
            if md:
                run.flag(fname, f"{fname[:-4]}: \"{md.group(0)}\" is a tiny or intricate detail that melts or flickers "
                         "in video: simplify it.", current_text=text, highlight=md.group(0))
            if not BACKGROUND.search(new or text):
                new = f"{(new or text).rstrip('. ')}. Isolated on a plain neutral background."
                why.append("plain neutral background added (prop plate standard)")
        if why:
            run.prompt_fix(pd, fname, text, new, "; ".join(why), severity="minor")
        _plate_formula(run, fname, new or text, setting=backdrop)
    if isinstance(pb, dict):
        _prop_tiers(pd, pb, run)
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
                run.flag(k, f"\"{k}\" is in {n} shots but has no Step 10 prop plate: its look will drift from shot to "
                         "shot.")


def _formula_flag(run: _Run, fname: str, text: str, *, skip: tuple[str, ...] = (), **kw: Any) -> None:
    """Flag a picture prompt that does not follow the Prompt Library's Text to Image formula."""
    lacks = prompt_formulas.missing(text, "t2i", skip=skip)
    if lacks:
        run.flag(fname, f"{fname.removesuffix('.txt')}: {prompt_formulas.message(lacks, 't2i')}", current_text=text, **kw)


def _plate_formula(run: _Run, fname: str, text: str, *, setting: bool) -> None:
    """Steps 10 and 13 save what the plate shows; Render adds the style, light and framing (and a prop's plain
    background) around it, and checks the whole prompt then. So here it must name its subject, and a set or backdrop
    its place. An empty plate has no action. Step 11 is not held to the formula: it saves a character's look, which is
    the [Subject] of other prompts, and style words in it are a fault."""
    skip = ("action", "style", "lighting", "technical")
    _formula_flag(run, fname, text, skip=skip if setting else (*skip, "setting"))


def _prop_tiers(pd: Path, pb: dict[str, Any], run: _Run) -> None:
    """Hero (handled by a character or seen in 3+ shots), supporting (1-2 shots) or background: set on every prop."""
    uses: dict[str, int] = {}
    handled: set[str] = set()
    for sc in _scenes(pd):
        for _id, sh in _shots(sc):
            action = f"{sh.get('action') or ''} {sh.get('blocking') or ''}"
            for p in sh.get("props") or []:
                k = str(p).strip().lower()
                if not k:
                    continue
                uses[k] = uses.get(k, 0) + 1
                last = k.split()[-1]
                if std.HERO_USE.search(action) and re.search(rf"\b{re.escape(last)}\b", action, re.IGNORECASE):
                    handled.add(k)
    changed = []
    for it in pb.get("items") or []:
        if not isinstance(it, dict) or str(it.get("kind") or "prop").lower() != "prop" or it.get("tier"):
            continue
        name = str(it.get("name") or "").strip().lower()
        keys = [k for k in uses if k == name or k in name or name in k]
        n = sum(uses[k] for k in keys)
        tier = "hero" if any(k in handled for k in keys) or n >= 3 else ("supporting" if n else "background")
        it["tier"] = tier
        changed.append(f"{it.get('name')}: {tier}")
    if changed:
        if run.auto:
            _write_json(_p(pd, "props_backdrops.json"), pb)
            run.fixed("tiers", f"Prop tiers set ({len(changed)}): " + "; ".join(changed[:8])
                      + ("…" if len(changed) > 8 else "") + " (hero = handled on screen, supporting = in a shot, "
                      "background = set dressing).")
        else:
            run.flag("tiers", f"{len(changed)} props have no tier (hero, supporting or background).")


def _colours(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"\b(?:black|white|gr[ae]y|silver|red|crimson|scarlet|orange|amber|yellow|"
                                         r"gold(?:en)?|green|olive|teal|blue|navy|purple|violet|pink|brown|tan|beige|"
                                         r"rust|maroon|cream|ivory|blond(?:e)?|auburn|ginger|chestnut)\b", text, re.I)}


def _still_clean(text: str) -> tuple[str, str]:
    """A cast text without its action and scenery clauses (continuity_book.cast_clutter), and why: ('', '') when it has
    none. A cast picture shows the character standing still with nothing behind them."""
    import continuity_book
    found = continuity_book.cast_clutter(text)
    if not found:
        return "", ""
    acts = [c for c, k in found if k == "action"]
    scen = [c for c, k in found if k == "scenery"]
    why = "; ".join(x for x in (f"action taken out ({', '.join(acts)})" if acts else "",
                                f"what is behind them taken out ({', '.join(scen)})" if scen else "") if x)
    return continuity_book.strip_cast_clutter(text), why


_DOSSIER_LOOK_FIELDS = ("visual_token", "token", "description", "clothing", "consistency_notes")


def _step10_dossiers(slug: str, run: _Run) -> None:
    """Each cast dossier's look (the text its pictures and Step 12 are drawn from): no action, nothing behind them."""
    try:
        import character_tokens
        listed = character_tokens.list_characters(slug) or []
    except Exception as e:  # noqa: BLE001  no cast yet
        log.debug("cast dossiers of %s: %s", slug, e)
        return
    for ch in [c for c in listed if isinstance(c, dict) and c.get("name")]:
        name = str(ch["name"])
        full = character_tokens.load_character(slug, name) or dict(ch)
        fixes: list[str] = []
        for fld in _DOSSIER_LOOK_FIELDS:
            text = str(full.get(fld) or "")
            new, why = _still_clean(text)
            if not why:
                continue
            if run.auto and new.strip():
                full[fld] = new
                fixes.append(why)
            else:
                run.flag(f"{name} {fld}", f"{name}: the cast {fld.replace('_', ' ')} shows the character doing something or "
                         f"puts something behind them: {why}. A cast picture shows the character standing still with "
                         "nothing behind them.", severity="major", character=name, current_text=text,
                         options=[{"label": "Take them out", "summary": why, "replacement_text": new}] if new.strip() else None)
        if fixes:
            full.setdefault("series", slug)
            character_tokens.save_character(full)
            run.fixed(f"{name} dossier", f"{name}: {'; '.join(dict.fromkeys(fixes))} — a cast picture shows the character "
                      "standing still with nothing behind them (fixed in the cast dossier).", severity="major", character=name)


def _step10(pd: Path, slug: str, run: _Run) -> None:
    names = _names(pd, slug)
    _step10_dossiers(slug, run)
    for fname, text in _prompt_files(pd, slug, step_numbers.CAST):
        own = re.sub(r"\s*\([^)]*\)", "", fname[:-4].split(" - ", 1)[0]).strip()
        new = _drop(text, lambda s, own=own: bool(NON_VISUAL.match(s)) or bool(_others_in(s, names, own)))
        why = []
        if new != " ".join(sentences(text)):
            why.append("other characters and dossier notes taken out (a character picture shows one character)")
        still, still_why = _still_clean(new or text)
        if still_why and still.strip():
            new = still
            why.append(still_why)
        if why:
            run.prompt_fix(pd, fname, text, new, f"only {own}, standing still with nothing behind them: " + "; ".join(why))
        md = std.MICRO_DETAIL.search(text)
        if md:
            run.flag(fname, f"{own}: \"{md.group(0)}\" is a micro-detail (pattern, small text, intricate jewellery) that "
                     "flickers or morphs in video: use a solid anchor marker instead.", character=own,
                     current_text=text, highlight=md.group(0))
    chars = [c for c in (_book(pd).get("characters") or []) if isinstance(c, dict)]
    for c in chars:
        name, tok = str(c.get("name") or "").strip(), visual_only(str(c.get("token") or ""))
        n = len(tok.split())
        if tok and not std.TOKEN_WORDS[0] <= n <= std.TOKEN_MAX_WORDS:
            run.flag(f"{name} token", f"{name}: the character token is {n} words: the standard is a fixed "
                     f"{std.TOKEN_WORDS[0]}-{std.TOKEN_WORDS[1]} word physical + wardrobe description reused verbatim "
                     "in every shot.", character=name, current_text=tok)
    for i, a in enumerate(chars):
        for b in chars[i + 1:]:
            ca, cb = _colours(str(a.get("token") or "")), _colours(str(b.get("token") or ""))
            if len(ca) >= 2 and len(cb) >= 2 and len(ca & cb) / len(ca | cb) >= 0.75:
                run.flag(f"{a.get('name')} / {b.get('name')}", f"{a.get('name')} and {b.get('name')} share the same "
                         f"colours ({', '.join(sorted(ca & cb))}): give each a distinct silhouette and signature "
                         "palette so the model does not blend them.", severity="major")


def _step11(pd: Path, slug: str, run: _Run) -> None:
    from . import turnaround_sheet               # an animal, insect, bird or machine has no arms for an A-pose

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
        still, still_why = _still_clean(new or text)
        if still_why and still.strip():
            new = still
            why.append(still_why)
        add = []
        # a one-picture sheet (all views, expressions) has its own layout words: an A-pose and a white background are
        # for one view. Asked on Bits's all-views prompt, it opened Resolve Decisions after each picture drawn.
        sheet = bool(re.search(r"one-canvas|expression|\bviews\b", fname, re.IGNORECASE))
        if sheet:
            pass
        elif not POSE.search(new or text) and not turnaround_sheet.is_non_humanoid(who, (new or text).split("Negative:")[0]):
            add.append("Neutral A-pose, arms slightly away from the body, full body in frame")
        if not sheet and not BACKGROUND.search(new or text):
            add.append("on a plain white background, even flat lighting")
        if add:
            new = f"{(new or text).rstrip('. ')}. {', '.join(add)}."
            why.append("turnaround standard added (neutral A-pose, plain background)")
        if why:
            run.prompt_fix(pd, fname, text, new, "; ".join(why), severity="minor")
        # a sheet drawn "from image 1" takes its style from that picture
        _formula_flag(run, fname, new or text, skip=("style",) if re.search(r"\bimage 1\b", text, re.I) else ())
    _step11_outfits(pd, run)
    t_dir = _p(pd, "assets", "turnarounds")
    for c in [c for c in (_book(pd).get("characters") or []) if isinstance(c, dict)] if t_dir.is_dir() else []:
        who = str(c.get("name") or "").strip()
        safe = "".join(ch if ch.isalnum() else "_" for ch in who.lower()).strip("_") or "char"
        def _has(view: str, safe: str = safe) -> bool:     # <safe>_<view>.png or <safe>_outfitN_<view>.png
            return (t_dir / f"{safe}_{view}.png").is_file() or any(
                f.is_file() for f in t_dir.glob(f"{safe}_outfit*_{view}.png"))
        have = {v for v in ("front", "three_quarter", "profile") if _has(v)}
        if _has("sheet"):
            have.add("back")                      # the 3-panel sheet carries the full-body back view
        have |= views.get(who, set()) & {"back"}
        if not have:
            continue                              # not started: Step 12's own page lists it
        miss = [v.replace("three_quarter", "3/4").replace("profile", "side") for v in std.TURNAROUND_VIEWS
                if v not in have]
        if miss:
            run.flag(who, f"{who}: the turnaround has no {', '.join(miss)} view: front, 3/4, side and back keep every "
                     "angle on model (generate the missing views, or the sheet for the back; the 4-view ComfyUI graph "
                     f"is {std.TURNAROUND_WORKFLOW}).", character=who)


def _step11_outfits(pd: Path, run: _Run) -> None:
    """Each outfit a turnaround is drawn in (wardrobe_states.json): what is worn, not an action or a place."""
    from . import step_home
    path = step_home.data_file(pd, "wardrobe_states.json")
    data = _read_json(path)
    if not isinstance(data, dict):
        return
    changed = False
    for who, states in data.items():
        for i, st in enumerate(states if isinstance(states, list) else [], start=1):
            text = str(st.get("wardrobe") or "") if isinstance(st, dict) else ""
            new, why = _still_clean(text)
            if not why:
                continue
            if run.auto and new.strip():
                st["wardrobe"] = new
                changed = True
                run.fixed(f"{who} outfit {i}", f"{who} (outfit {i}): {why} — a turnaround shows what is worn, standing "
                          "still with nothing behind them.", severity="major", character=str(who))
            else:
                run.flag(f"{who} outfit {i}", f"{who} (outfit {i}): the outfit holds an action or a place: {why}.",
                         severity="major", character=str(who), current_text=text,
                         options=[{"label": "Take them out", "summary": why, "replacement_text": new}] if new.strip() else None)
    if changed:
        _write_json(path, data)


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
        if not std.LENS.search(new or text):
            new = f"{(new or text).rstrip('. ')}. Wide master view, 35mm lens."
            why.append("lens focal length locked (35mm master view)")
        if not std.DEPTH.search(new or text):
            new = f"{(new or text).rstrip('. ')}. Foreground framing, open midground, softer background."
            why.append("three depth planes added")
        if not std.LIGHT.search(text):
            run.flag(fname, f"{fname[:-4]}: no fixed light source: lock its direction, colour temperature and "
                     "hardness (\"cool morning sunlight from the left window\").", current_text=text)
        else:
            lacks = [w for w, rx in (("direction", std.LIGHT_DIRECTION), ("colour temperature", std.COLOR_TEMP))
                     if not rx.search(text)]
            if lacks:
                run.flag(fname, f"{fname[:-4]}: the light has no {' or '.join(lacks)}: lock both so the shadows and "
                         "colour of every shot in this set match.", current_text=text)
        if len({m.lower() for m in std.LANDMARK.findall(text)}) < 2:
            run.flag(fname, f"{fname[:-4]}: fewer than 2 persistent landmarks (a clock, a window frame, a "
                     "bookshelf): reverse angles need them to read as one room.", current_text=text)
        busy = re.search(r"\b(?:busy|cluttered|dense(?:ly)?\s+pattern\w*|patterned\s+wallpaper|wallpaper\s+pattern|"
                         r"chaotic|crowded\s+shel\w+)\b", text, re.IGNORECASE)
        if busy:
            run.flag(fname, f"{fname[:-4]}: \"{busy.group(0)}\" behind the characters shimmers in video and pulls the "
                     "eye from faces: keep detail restrained.", current_text=text, highlight=busy.group(0))
        if why:
            run.prompt_fix(pd, fname, text, new, "a static set is an empty plate the characters are placed in: "
                           + "; ".join(why))
        _plate_formula(run, fname, text, setting=True)
    sets = _set_names(pd)
    if sets:
        for sc in _scenes(pd):
            place = place_of(str(sc.get("heading") or ""))
            if place and not _set_for(place, sets):
                run.flag(f"{_sid(sc)} set", f"{_sid(sc)} takes place at {place}, which has no Step 13 set: its "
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
        crowded: list[str] = []
        busy: list[str] = []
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
            # The size is checked above; an empty cast list is a valid (empty) shot.
            blank = [f for f in std.SHOT_FIELDS if f not in ("type", "characters") and not str(sh.get(f) or "").strip()]
            if blank:
                run.flag(shot_id, f"{shot_id}: no {', '.join(blank)}: a shot list gives every shot its size, angle, "
                         "movement, action, duration and cast.", severity="major" if "action" in blank else "minor",
                         scene_id=sid)
            if len(cast) > std.MAX_CAST_PER_SHOT:
                crowded.append(f"{shot_id} ({len(cast)})")
            # Interactive props: the ones the shot's action touches (set dressing in the list does not count).
            moving = [p for p in (sh.get("props") or []) if str(p).strip()
                      and re.search(rf"\b{re.escape(str(p).split()[-1])}\b", said, re.IGNORECASE)]
            if len(moving) > std.MAX_PROPS_PER_SHOT:
                busy.append(f"{shot_id} ({len(moving)})")
            prev = sh
        if crowded:
            run.flag(f"{sid} cast density", f"{sid}: more than 2 characters in frame in {', '.join(crowded)}: keep 1-2 "
                     "so the video model does not swap faces or merge limbs (split the shot or make the others "
                     "background).", scene_id=sid)
        if busy:
            run.flag(f"{sid} props", f"{sid}: more than 2 interactive props in {', '.join(busy)}: keep 1-2 or the "
                     "model morphs them into one another.", scene_id=sid)
        sizes = {shot_size(sh) for _i, sh in shots}
        talkers = {re.sub(r"\s*\([^)]*\)", "", str(e.get("character") or "")).strip().upper()
                   for e in _elements(script.get(sid) or {}) if e.get("type") == "dialogue"} - {""}
        if len(talkers) >= 2 and shots and not sizes & std.CONVERSATION_SIZES:
            run.flag(f"{sid} coverage", f"{sid} is a conversation ({', '.join(sorted(talkers))}) without a medium, "
                     "two-shot or over-the-shoulder angle to anchor it.", scene_id=sid)
        if len(shots) >= 4 and not sizes & std.DETAIL_SIZES:
            run.flag(f"{sid} coverage", f"{sid} has {len(shots)} shots and no close-up or insert: emotional turns and "
                     "key objects need one.", scene_id=sid)
    if changed:
        _write_json(path, data)


# -------------------------------------------------------------------------------------------- 14-17: sound & setup
def _step14(pd: Path, slug: str, run: _Run) -> None:
    d = _read_json(_p(pd, "step_models.json"))
    for k, v in (d.items() if isinstance(d, dict) else []):
        eng = str(v.get("engine") if isinstance(v, dict) else v or "").strip().lower().split("|")[0]   # "claude|sonnet": the engine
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
        if part == "score" and (sec.get("enabled") is False or str(sec.get("mood") or "").strip().lower() in ("", "none", "off", "silent")):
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
                 set_token: str, size: str = "", aspect: str = "", lighting: str = "") -> tuple[str, list[str]]:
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
    if size and not std.SHOT_WORDS.search(out):
        out = f"{out.rstrip('. ')}. Framing: {size} shot."
        why.append(f"shot size {size} stated")
    if aspect and not std.ASPECT_WORDS.search(out):
        out = f"{out.rstrip('. ')}. Frame: {aspect}."
        why.append(f"aspect ratio {aspect} locked")
    if lighting.strip() and not std.LIGHT.search(out):
        out = f"{out.rstrip('. ')}. Lighting: {lighting.strip().rstrip('.')}."
        why.append("the shot's lighting locked")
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
    prod = _read_json(_p(pd, "production.json"))
    aspect = str(prod.get("aspect") or "").strip() if isinstance(prod, dict) else ""
    aspect = aspect if aspect in ASPECTS else ""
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
        prev_norm = ""
        for shot_id, sh in _shots(sc):
            text = str(prompts.get(shot_id) or "").strip()
            if not text:
                continue
            cast = [str(c) for c in (sh.get("characters") or []) if str(c).strip()]
            new, why = keyframe_fix(text, names=names, cast=cast, scene_people=people,
                                    place=(set_name.upper() if set_name else place), set_token=set_token,
                                    size=shot_size(sh), aspect=aspect, lighting=str(sh.get("lighting") or ""))
            # the Text to Image formula is checked, not written in here: the prompt builder writes the prompt
            _formula_flag(run, shot_id, text, skip=() if cast else ("action",), scene_id=sid)   # an empty set: nobody acts
            norm = re.sub(r"\W+", " ", text).strip().lower()
            if prev_norm and norm == prev_norm:
                run.flag(shot_id, f"{shot_id} repeats the keyframe before it word for word: a keyframe marks a change "
                         "of visual state (new angle, action beat, lighting); change it or merge the shots.",
                         scene_id=sid, current_text=text)
            prev_norm = norm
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
    from . import clip_source, prompt_formulas, video_prompt_audit
    names = _names(pd, slug)
    home = step_layout.project_path(pd)
    by_text = {k: v for k, v in clip_source.load(home).items() if v.get("source") == "text"}
    vp = _read_json(_p(pd, "video_prompts.json"))
    vp = vp if isinstance(vp, dict) else {}
    for sc in _scenes(pd):
        lacking: dict[str, list[str]] = {}                  # formula finding -> the built prompts that have it
        for shot_id, sh in _shots(sc):
            if not _p(pd, "videos", f"{shot_id}.mp4").is_file():
                run.flag(shot_id, f"{shot_id} has no clip yet.", scene_id=_sid(sc))
            if shot_id in by_text and clip_source.chosen(slug, home, shot_id) == "text":                             # made from words alone: the Text to Video formula holds
                words = str(by_text[shot_id].get("prompt") or "").strip()
                gaps = prompt_formulas.missing(words, "t2v", negative=str(by_text[shot_id].get("negative_prompt") or ""),
                                               skip=("audio",)) if words else []
                if gaps:
                    run.flag(shot_id, f"{shot_id}: {prompt_formulas.message(gaps, 't2v')}", scene_id=_sid(sc), current_text=words)
                continue
            rec = vp.get(shot_id)
            text = str(rec.get("prompt") if isinstance(rec, dict) else rec or "").strip()
            if not text:                                   # no prompt of yours: the clip is made from the one Studio builds
                for msg in _built_clip_formula(pd, shot_id, sh):
                    lacking.setdefault(msg, []).append(shot_id)
                continue
            cast = [str(c) for c in (sh.get("characters") or []) if str(c).strip()]
            extra = [n for n in names if _named(n, text) and not any(_named(n, c) or _named(c, n) for c in cast)]
            if extra:
                run.flag(shot_id, f"{shot_id}: your motion prompt brings in {', '.join(extra)}, who {'is' if len(extra) == 1 else 'are'} "
                         "not in the shot: the clip will add them.", severity="major", scene_id=_sid(sc),
                         current_text=text)
            moves = {m.lower().split()[0].rstrip("s") for m in std.CAMERA_MOVES.findall(text)}
            if len(moves) > 1:
                run.flag(shot_id, f"{shot_id}: the motion prompt asks for {len(moves)} camera moves ("
                         f"{', '.join(sorted(moves))}): keep one clear camera direction so the motion stays readable.",
                         scene_id=_sid(sc), current_text=text)
            if moves and std.STATIC_CAMERA.search(text):
                run.flag(shot_id, f"{shot_id}: the motion prompt asks for a static camera and a camera move "
                         f"({', '.join(sorted(moves))}): pick one.", scene_id=_sid(sc), current_text=text)
            if not std.MOTION_VERB.search(text) and not std.CAMERA_MOVES.search(text):
                run.flag(shot_id, f"{shot_id}: the motion prompt describes no motion: say how bodies, props, light "
                         "and camera move between the frames, not what the frame already shows.", scene_id=_sid(sc),
                         current_text=text)
            res = video_prompt_audit.audit_video_prompt(text, characters=cast, duration=_seconds(sh) or 4.0)
            for f in res.get("findings") or []:
                if not f.get("fixed"):
                    run.flag(shot_id, f"{shot_id}: {f.get('message')}", scene_id=_sid(sc), highlight=str(f.get("words") or ""))
        for msg, ids in lacking.items():
            run.flag(f"{_sid(sc)} motion prompts", f"{', '.join(ids)}: {msg}. Say it in the shot's action (Step 14) or "
                     "in its motion prompt.", scene_id=_sid(sc))


def _built_clip_formula(pd: Path, shot_id: str, sh: dict[str, Any]) -> list[str]:
    """What the motion prompt Studio builds for a shot lacks of the Image to Video formula."""
    from . import video_prompt_audit
    from .routes_post import _beat_motion_prompt
    beat = _beat_motion_prompt(step_layout.project_path(pd), shot_id, _seconds(sh) or 4.0)
    res = video_prompt_audit.audit_video_prompt(beat["prompt"], characters=beat["characters"], camera=beat["camera"],
                                                duration=_seconds(sh) or 4.0, motion_text=beat["action"])
    return [str(f["message"]) for f in res["findings"] if f["kind"] == "formula"]


_MOUTH_MOTION = re.compile(r"\b(?:mouth|jaw|beak|lips?|snout|muzzle)\b[^.]{0,60}\b(?:open\w*|clos\w*|flap\w*|"
                          r"hing\w*|mov\w*|snap\w*|talk\w*|speak\w*)|\b(?:talking|speaking)\b", re.IGNORECASE)


def _step20(pd: Path, slug: str, run: _Run) -> None:
    """Lip-sync to STEP 20: each speaking shot is routed by style and shot (lipsync_router); a shot the router syncs
    is lip-synced, one it cannot track has its mouth in the motion prompt, and the last run's QC holds."""
    from . import lipsync_router as lr
    from .routes_post import _infer_two_shot_speaker_side
    pre = _p(pd, "videos", "pre_lipsync")
    pp = _read_json(_p(pd, "postprod_v2.json"))
    targets = ((pp.get("polish") or {}).get("speaker_targets") or {}) if isinstance(pp, dict) else {}
    targets = targets if isinstance(targets, dict) else {}
    look = lr.project_look(pd)
    profiles = lr.cast_profiles(slug, pd)
    vp = _read_json(_p(pd, "video_prompts.json"))
    vp = vp if isinstance(vp, dict) else {}
    qc = _read_json(_p(pd, "lipsync", "qc.json"))
    qc_shots = {str(x.get("shot_id")): x for x in (qc.get("shots") or []) if isinstance(x, dict)} \
        if isinstance(qc, dict) else {}
    for sc in _scenes(pd):
        for shot_id, sh in _shots(sc):
            dlg = str(sh.get("dialogue") or "").strip()
            if not dlg or not _p(pd, "videos", f"{shot_id}.mp4").is_file():
                continue
            cast = [str(c).strip() for c in (sh.get("characters") or []) if str(c).strip()]
            m = re.match(r"^\s*([A-Z][A-Za-z .'-]{1,40}?)\s*(?:\([^)]*\))?\s*:", dlg)
            speaker = m.group(1).strip() if m else (cast[0] if len(cast) == 1 else "")
            side = "single" if len(cast) < 2 else ("set" if shot_id in targets else _infer_two_shot_speaker_side(
                speaker, cast, f"{sh.get('composition', '')} {sh.get('blocking', '')} {sh.get('action', '')}"))
            pair = {"shot_id": shot_id, "speaker": speaker, "characters": cast, "is_two_shot": len(cast) >= 2,
                    "speaker_side": side}
            plan = lr.route_shot(look, pair, sh, profiles)
            if plan["action"] == "skip":
                continue                                    # a wide shot: the mouth is too small to sync
            if plan["action"] == "prompt":
                rec = vp.get(shot_id)
                text = str(rec.get("prompt") if isinstance(rec, dict) else rec or "").strip()
                if text and not _MOUTH_MOTION.search(text):
                    pos, neg = plan["template"]
                    run.flag(shot_id, f"{shot_id}: {speaker or 'the speaker'} cannot be lip-synced (no human mouth "
                             f"landmarks), and the motion prompt does not move the mouth: add \"{pos}\" (negative: "
                             f"{neg}).", scene_id=_sid(sc), current_text=text)
                continue
            for why in plan["issues"]:
                if why.startswith(("profile", "two-shot")):
                    run.flag(shot_id, f"{shot_id}: {why}", scene_id=_sid(sc))
            q = qc_shots.get(shot_id) or {}
            if q.get("status") == "failed":
                run.flag(shot_id, f"{shot_id}: the last lip-sync run failed ({q.get('error') or 'no reason given'}).",
                         severity="major", scene_id=_sid(sc))
            elif not (pre / f"{shot_id}.mp4").is_file():
                run.flag(shot_id, f"{shot_id} has dialogue but is not lip-synced (Auto would use {plan['engine']}, "
                         f"{plan['finisher']} finish).", scene_id=_sid(sc))
            elif (q.get("qc") or {}).get("length_match") is False:
                run.flag(shot_id, f"{shot_id}: the synced clip ({q['qc'].get('clip_seconds')} s) is shorter than its "
                         f"line ({q['qc'].get('audio_seconds')} s): trim or extend so the line is not cut.",
                         severity="major", scene_id=_sid(sc))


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
    sd_doc = _read_json(_p(pd, "sound_design_v2.json")) or {}
    sc_meta = sd_doc.get("score") if isinstance(sd_doc.get("score"), dict) else {}
    score_active = sc_meta.get("enabled") is not False and str(sc_meta.get("mood") or "").strip().lower() not in ("none", "off", "silent")
    if has_lines and score_active and score > dlg - 6:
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


_CHECKS = {   # today's step number -> its check (the functions keep the numbers of scheme 2, before Setup moved)
           1: _step1, 2: _step7, 3: _step14, 4: _step2, 5: _step3, 6: _step4, 7: _step5, 8: _step6, 9: _step8,
           10: _step9, 11: _step10, 12: _step11, 13: _step12, 14: _step13, 15: _step15, 16: _step16, 17: _step17,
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
