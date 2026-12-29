"""Every setting of a film in one place: its .pstudio file, with the default and who set each value.

  "settings": {"film.length_minutes": {"value": 0.5, "default": 10, "set_by": "user", "step": 6, "at": "2026-12-28T11:16:00"}}

set_by is default, user, audit or autopilot (Make Full Film). A value the user set is never changed by an audit or Make
Full Film: they may only suggest (may_change, settle).

The step files (production.json, global_params.json, ...) are copies of it that the steps read. A Place says where a
copy is. Whoever writes a step file calls settle() after: the change goes into the .pstudio file and into every other
copy, or, when it may not be made, the copy is put back. A change made outside (an older Studio, a file put back by
Undo) is taken in at the next settle, and so is one typed into the .pstudio file itself (its "settings_mark" no longer fits).

A film made before this is moved over once: its step files are copied to settings_backup/ first. Where the copies
disagree nothing is chosen for the user: "settings_conflicts" lists the values until the user picks one (put()).
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import logging
import math
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import step_layout

log = logging.getLogger("studio.film_settings")

WHO = ("default", "user", "audit", "autopilot")
BACKUP_DIR = "settings_backup"
_LOCK = threading.RLock()
_BY: contextvars.ContextVar[str] = contextvars.ContextVar("studio_settings_by", default="")
_SEEN: dict[str, tuple[int, int]] = {}                 # project folder -> its .pstudio as last settled (mtime, size)


class SettingError(ValueError):
    """A value a setting cannot take, or a setting that does not exist; the message says why."""


@dataclass(frozen=True)
class Place:
    """Where a step file keeps a setting: ("mix", "lufs") in postprod_v2.json."""
    file: str
    path: tuple[str, ...]
    follows: bool = False                              # written when the setting changes, never read as a change
    get: Callable[[Any], Any] | None = None            # the file's value -> the setting's (None: it says nothing)
    put: Callable[[Any], Any] | None = None            # the setting's value -> the file's


@dataclass(frozen=True)
class Setting:
    key: str
    step: int                                          # 0: the Make Full Film window
    label: str
    kind: str                                          # number, integer, bool, choice, text, json
    default: Any
    places: tuple[Place, ...] = ()
    choices: tuple[tuple[str, str], ...] = ()
    low: float | None = None
    high: float | None = None
    unit: str = ""
    used_by: tuple[int, ...] = ()
    in_step: bool = False                              # chosen with its step's own picker (a look, a model)


def _p(file: str, *path: str, **kw: Any) -> Place:
    return Place(file, path, **kw)


def _look_to_production(v: Any) -> Any:
    return "realistic" if v == "live_action" else v


def _look_from_production(v: Any) -> Any:
    return "live_action" if v == "realistic" else v


_PROD, _GP, _AP, _PLAN = "production.json", "global_params.json", "autopilot_settings.json", "adaptation/adaptation.json"
_FMT, _SND, _POST, _VOICE = "film_format.json", "sound_design_v2.json", "postprod_v2.json", "voice_cast.json"
_ONOFF = "bool"
_MOODS = tuple((m, m.title()) for m in ("none", "drama", "noir", "thriller", "horror", "action", "comedy", "romance",
                                        "wonder", "cozy", "mysterious", "epic", "playful"))

SETTINGS: tuple[Setting, ...] = (
    Setting("style.look", 2, "Look", "text", "live_action", (
        _p(_GP, "look"), _p(_AP, "look"),
        _p(_PROD, "master", get=_look_from_production, put=_look_to_production)), used_by=(10, 11, 12, 13, 18, 19, 20), in_step=True),
    Setting("style.words_use", 2, "Words to use in every picture", "text", "", (_p(_GP, "positives"),), used_by=(10, 12, 13, 18, 19)),
    Setting("style.words_avoid", 2, "Words to avoid in every picture", "text", "", (_p(_GP, "negatives"),), used_by=(10, 12, 13, 18, 19)),
    Setting("style.motion", 2, "How things move", "text", "", (_p(_GP, "motion_cadence"),), used_by=(19,)),
    Setting("style.hybrid", 2, "Drawn characters in a real world", "json", {}, (_p(_GP, "hybrid_mode"),), used_by=(18, 19), in_step=True),
    Setting("film.hardware", 3, "Where the film is made", "choice", "computer", (_p("hardware.json", "hardware"),),
            (("computer", "This computer"), ("kaggle", "Kaggle"), ("huggingface", "Hugging Face"), ("cloud_api", "Cloud services")),
            used_by=(18, 19)),
    Setting("film.rating", 5, "Rating", "choice", "13", (_p(_PROD, "rating"),),
            (("all", "All ages"), ("8", "8+"), ("13", "13+"), ("adult", "Adult")), used_by=(7, 8)),
    Setting("film.length_minutes", 6, "Film length", "number", 10, (
        _p(_PROD, "target_minutes"), _p(_GP, "target_minutes"), _p(_AP, "lengthMin", get=lambda v: v or None),
        _p(_PLAN, "runtime_minutes", follows=True)), low=0.5, high=600, unit="minutes", used_by=(7, 8, 14)),
    Setting("film.aspect", 6, "Picture shape", "choice", "16:9", (
        _p(_PROD, "aspect"), _p(_FMT, "aspect", get=lambda v: v or None), _p(_PLAN, "aspect", follows=True)),
        (("16:9", "16:9 widescreen"), ("9:16", "9:16 upright"), ("1:1", "1:1 square"), ("4:3", "4:3 classic")), used_by=(13, 18, 19, 23)),
    Setting("film.clip_seconds", 6, "Clip length the story is planned in", "number", 4, (_p(_PLAN, "clip_seconds", follows=True),),
            low=1, high=30, unit="seconds", used_by=(7, 14)),
    Setting("film.chain", 6, "Start a shot from the end of the one before", _ONOFF, False, (_p(_FMT, "chain"),), used_by=(19,)),
    Setting("film.format", 6, "Story format", "text", "Short Film", (_p(_PROD, "story_format"),), used_by=(5, 7, 8)),
    Setting("film.genre", 6, "Genre", "text", "Drama", (_p(_PROD, "story_genre"),), used_by=(5, 7, 8)),
    Setting("film.tone", 6, "Tone", "text", "Cinematic & Grounded", (_p(_PROD, "story_tone"),), used_by=(5, 7, 8)),
    Setting("film.faithfulness", 6, "How closely it follows the story", "choice", "balanced", (_p(_PROD, "faithfulness"),),
            (("strict", "Strict"), ("balanced", "Balanced"), ("free", "Free")), used_by=(7, 8)),
    Setting("film.quality", 6, "Quality (for the cost estimate)", "choice", "final", (_p(_PROD, "tier"),),
            (("draft", "Draft"), ("final", "Final"))),
    Setting("voices.dialect", 15, "Dialect", "choice", "american", (_p(_VOICE, "dialect"), _p(_AP, "dialect")),
            (("american", "American"), ("british", "British"), ("australian", "Australian"), ("transatlantic", "Transatlantic")), used_by=(16,)),
    Setting("sound.effects", 17, "Where sound effects come from", "choice", "hybrid", (_p(_SND, "sfx_mode"),),
            (("hybrid", "Clips and scenes"), ("video_aligned", "The clips"), ("scene_cues", "Scene by scene")), used_by=(22,)),
    Setting("sound.foley_preset", 17, "Sound effects preset", "text", "space_adventure", (_p(_SND, "foley", "preset"),), used_by=(22,), in_step=True),
    Setting("sound.foley_seconds", 17, "Sound effects length", "integer", 12, (_p(_SND, "foley", "duration"),), low=1, high=36000, unit="seconds", used_by=(22,)),
    Setting("sound.foley_model", 17, "Sound effects model", "text", "local_synth", (_p(_SND, "foley", "engine"),), used_by=(22,), in_step=True),
    Setting("sound.music_mood", 17, "Music mood in Step 17", "text", "wonder", (_p(_SND, "score", "mood"),), used_by=(22,), in_step=True),
    Setting("sound.music_seconds", 17, "Music length", "integer", 12, (_p(_SND, "score", "duration"),), low=1, high=36000, unit="seconds", used_by=(22,)),
    Setting("sound.music_model", 17, "Music model", "text", "local_synth", (_p(_SND, "score", "engine"),), used_by=(22,), in_step=True),
    Setting("polish.lipsync", 20, "Lip-sync method", "text", "", (_p(_POST, "polish", "lipsync_mode"),), used_by=(20,), in_step=True),
    Setting("polish.upscale_size", 20, "Enlarge clips to", "text", "1080p", (_p(_POST, "polish", "upscale_target"),), used_by=(23,), in_step=True),
    Setting("polish.upscale_model", 20, "Enlarge clips with", "text", "none", (_p(_POST, "polish", "upscale_engine"),), used_by=(23,), in_step=True),
    Setting("polish.deflicker", 20, "Remove flicker", _ONOFF, True, (_p(_POST, "polish", "deflicker"),), used_by=(23,)),
    Setting("mix.dialogue_db", 22, "Speech level", "number", 0, (_p(_POST, "mix", "dialogue_db"),), low=-60, high=24, unit="dB", used_by=(23,)),
    Setting("mix.effects_db", 22, "Sound effects level", "number", -3, (_p(_POST, "mix", "foley_db"),), low=-60, high=24, unit="dB", used_by=(23,)),
    Setting("mix.music_db", 22, "Music level", "number", -6, (_p(_POST, "mix", "score_db"),), low=-60, high=24, unit="dB", used_by=(23,)),
    Setting("mix.ducking", 22, "Music dips under speech", _ONOFF, True, (_p(_POST, "mix", "ducking"),), used_by=(23,)),
    Setting("mix.loudness", 22, "Loudness of the film", "integer", -16, (_p(_POST, "mix", "lufs"),), low=-40, high=-5, unit="LUFS", used_by=(23,)),
    Setting("export.crossfade", 23, "Crossfade between shots", "number", 0, low=0, high=10, unit="seconds", used_by=(23,)),
    Setting("export.captions", 23, "Captions drawn on the picture", _ONOFF, False, used_by=(23,)),
    Setting("export.caption_style", 23, "Caption style", "text", "safe", used_by=(23,), in_step=True),
    Setting("export.cut_silence", 23, "Cut silences", _ONOFF, False, used_by=(23,)),
    Setting("export.cut_fillers", 23, "Cut filler words", _ONOFF, False, used_by=(23,)),
    Setting("export.reframe", 23, "Follow the subject in upright versions", _ONOFF, True, used_by=(23,)),
    Setting("make_film.keyframes", 0, "Most keyframes drawn in one run (9999: all)", "integer", 12, (_p(_AP, "kfLimit"),), low=1, high=9999, used_by=(18,)),
    Setting("make_film.voice_model", 0, "Voice model", "choice", "kokoro", (_p(_AP, "voiceEngine"),),
            (("kokoro", "Kokoro (this computer)"), ("gemini-tts", "Gemini (cloud)"), ("macos-say", "Quick preview (macOS)")), used_by=(16,)),
    Setting("make_film.picture_model", 0, "Picture model", "choice", "local", (_p(_AP, "visualEngine"),),
            (("local", "This computer"), ("gemini", "Google Gemini (cloud)")), used_by=(10, 12, 13, 18)),
    Setting("make_film.after_error", 0, "When a step ends with an error", "choice", "pause", (_p(_AP, "afterError"),),
            (("pause", "Stop and wait for me"), ("go_on", "Go on with the steps that do not need it"))),
    Setting("make_film.redos", 0, "Times a faulty picture, sound or clip is made again", "integer", 2, (_p(_AP, "redos"),), low=0, high=2),
    Setting("make_film.music", 0, "Music", "choice", "none", (_p(_AP, "scoreMood"),), _MOODS, used_by=(17,)),
)
BY_KEY = {s.key: s for s in SETTINGS}
MODELS_FILE = "step_models.json"
# step files of settings that are made when a setting has to be written and the file is not there yet
_MAKE = {_PROD, _GP, _FMT, _SND, _POST, "hardware.json", MODELS_FILE}


# ----- who is changing it ----------------------------------------------------------------------------------------
@contextlib.contextmanager
def acting(by: str) -> Iterator[None]:
    """Inside this block changes are made by `by` (an audit, Make Full Film), not by the user."""
    if by not in WHO:
        raise ValueError(f"who must be one of {', '.join(WHO)}")
    token = _BY.set(by)
    try:
        yield
    finally:
        _BY.reset(token)


def actor() -> str:
    """Who is changing settings now: the acting() block, else Make Full Film when it runs, else the user."""
    import step_lock
    return _BY.get() or ("autopilot" if step_lock.is_automatic() else "user")


# ----- values ----------------------------------------------------------------------------------------------------
def setting(key: str) -> Setting:
    """The setting of that key; a step's model or auditor pick is one too ("models.18", "models.18audit")."""
    s = BY_KEY.get(key)
    if s:
        return s
    name = key.removeprefix("models.")
    digits = "".join(c for c in name if c.isdigit())
    if key.startswith("models.") and digits and name.startswith(digits) and name[len(digits):].isalnum() | (name == digits):
        rest = name[len(digits):]
        label = {"": "Model", "audit": "Auditor", "edit": "Model for changes to a picture"}.get(rest, f"Model ({rest})")
        return Setting(key, int(digits), label, "text", "auto", (_p(MODELS_FILE, name),), used_by=(int(digits),), in_step=True)
    raise SettingError(f"there is no setting {key!r}")


def clean(s: Setting, v: Any) -> Any:
    """The value as the setting keeps it. SettingError when it cannot take it."""
    if s.key == "film.rating":
        import production
        v = production._choice(v, production.RATINGS)
    if s.kind == "bool":
        if isinstance(v, bool):
            return v
        if str(v).strip().lower() in ("true", "1", "on", "yes"):
            return True
        if str(v).strip().lower() in ("false", "0", "off", "no"):
            return False
        raise SettingError(f"{s.label}: choose on or off")
    if s.kind in ("number", "integer"):
        try:
            n = float(v)
        except (TypeError, ValueError):
            raise SettingError(f"{s.label}: enter a number") from None
        if isinstance(v, bool) or not math.isfinite(n) or (s.low is not None and n < s.low) or (s.high is not None and n > s.high):
            raise SettingError(f"{s.label}: enter a number from {s.low:g} to {s.high:g}")
        n = round(n, 2)
        return int(round(n)) if s.kind == "integer" or n == int(n) else n
    if s.kind == "json":
        if not isinstance(v, dict):
            raise SettingError(f"{s.label}: not a value this setting takes")
        return v
    if isinstance(v, (dict, list)) or v is None:
        raise SettingError(f"{s.label}: enter text")
    text = str(v).strip()
    if s.kind == "choice" and text not in {c for c, _n in s.choices}:
        raise SettingError(f"{s.label}: choose one of {', '.join(n for _c, n in s.choices)}")
    return text


def _clean_or_none(s: Setting, v: Any) -> Any:
    try:
        return None if v is None else clean(s, v)
    except SettingError:
        return None


# ----- files -----------------------------------------------------------------------------------------------------
def _read(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write(path: Path, d: dict[str, Any], indent: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(d, indent=indent, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _root(pd: Path | str) -> Path:
    return Path(os.fspath(pd))                         # the folder itself: a ProjectDir maps names into the step folders


def store_file(pd: Path | str) -> Path | None:
    """The film's .pstudio file, or None for a folder that is not a project."""
    root = _root(pd)
    own = root / f"{root.name}.pstudio"
    if own.is_file():
        return own
    return next(iter(sorted(root.glob("*.pstudio"))), None) if root.is_dir() else None


def _mark(entries: dict[str, Any]) -> str:
    vals = {k: e.get("value") for k, e in entries.items() if isinstance(e, dict)}
    return hashlib.sha256(json.dumps(vals, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class _Files:
    """The step files of one settle: each read once, written once at the end."""

    def __init__(self, pd: Path) -> None:
        self.pd = step_layout.project_path(pd)
        self.docs: dict[str, dict[str, Any]] = {}
        self.there: dict[str, bool] = {}
        self.dirty: set[str] = set()
        self.recipe_changed = False

    def path(self, name: str) -> Path:
        return self.pd.joinpath(*name.split("/"))

    def doc(self, name: str) -> dict[str, Any]:
        if name not in self.docs:
            path = self.path(name)
            self.there[name] = path.is_file()
            raw = _read(path) if self.there[name] else {}
            if name == _PROD and self.there[name]:
                import crew
                import production
                self.recipe_changed = str(raw.get("recipe") or "") != crew.project_recipe(self.pd)
                raw = production.load(self.pd) if raw else {}
            self.docs[name] = raw
        return self.docs[name]

    def mtime(self, name: str) -> int:
        try:
            return self.path(name).stat().st_mtime_ns
        except OSError:
            return 0

    def get(self, s: Setting, pl: Place) -> Any:
        d: Any = self.doc(pl.file)
        for part in pl.path:
            d = d.get(part) if isinstance(d, dict) else None
        if d is not None and pl.get:
            d = pl.get(d)
        return _clean_or_none(s, d)

    def put(self, s: Setting, pl: Place, value: Any) -> None:
        d = self.doc(pl.file)
        if not self.there[pl.file] and pl.file not in _MAKE:
            return
        if pl.file == _FMT and pl.path == ("aspect",) and not d.get("aspect"):
            return                                     # "each model its own shape" is a choice of its own
        if pl.file == _PROD and pl.path == ("master",):
            if not self.there[_PROD]:
                return                                 # made with the film's length (production.save), not by a look
            import production
            sid = _look_to_production(value)
            if sid not in production.STYLES:
                return
            if sid not in [x.get("id") for x in d.get("styles") or [] if isinstance(x, dict)]:
                d["styles"] = [{"id": sid}]
        if pl.file == _AP and s.key == "film.length_minutes" and not d.get("lengthMin"):
            return                                     # Auto in the window: load_settings shows the film's length
        for part in pl.path[:-1]:
            if not isinstance(d.get(part), dict):
                d[part] = {}
            d = d[part]
        d[pl.path[-1]] = pl.put(value) if pl.put else value
        self.dirty.add(pl.file)

    def save(self) -> None:
        for name in sorted(self.dirty):
            d = self.docs[name]
            if name == _PROD:
                import crew
                import production
                d = production.normalise({**d, "recipe": crew.project_recipe(self.pd)})[0]
            _write(self.path(name), d)
        if _FMT in self.dirty:
            _shots_follow_format(self.pd)


def _shots_follow_format(pd: Path) -> None:
    """The video notebooks read the shape and the chaining from the shot rows: write them there again."""
    import bookkit
    try:
        bookkit.write_format_rows(pd, bookkit.read_film_format(pd))
    except (OSError, ValueError) as e:
        log.warning("shot rows not given the film's shape: %s", e)


def default_of(pd: Path, s: Setting) -> Any:
    """The setting's default for this film (a recipe has its own length and shape)."""
    if s.key in ("film.length_minutes", "film.aspect", "film.quality"):
        import crew
        import production
        d = production.defaults(crew.project_recipe(step_layout.project_path(pd)))
        v = _clean_or_none(s, d[{"film.length_minutes": "target_minutes", "film.aspect": "aspect", "film.quality": "tier"}[s.key]])
        return s.default if v is None else v
    return s.default


def _keys(files: _Files, entries: dict[str, Any]) -> list[str]:
    picks = [f"models.{k}" for k in files.doc(MODELS_FILE)]
    out = [s.key for s in SETTINGS]
    for k in [*picks, *entries]:
        if k in out:
            continue
        with contextlib.suppress(SettingError):
            setting(k)
            out.append(k)
    return out


def _entry(s: Setting, value: Any, default: Any, by: str) -> dict[str, Any]:
    return {"value": value, "default": default, "set_by": by, "step": s.step, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}


def _rating_by(files: _Files) -> str:
    return {"user": "user", "story": "audit"}.get(str(files.doc(_PROD).get("rating_from") or ""), "default")


def _backup(files: _Files, pf: Path) -> None:
    dst = files.pd / BACKUP_DIR
    if Path(os.fspath(dst)).is_dir():
        return
    names = sorted({p.file for s in SETTINGS for p in s.places} | {MODELS_FILE})
    kept = Path(os.fspath(files.pd)) / BACKUP_DIR
    for name in names:
        src = files.path(name)
        if src.is_file():
            kept.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, kept / src.name)
    if kept.is_dir():
        shutil.copy2(pf, kept / pf.name)


# ----- settle ----------------------------------------------------------------------------------------------------
def settle(pd: Path | str, by: str | None = None, by_key: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """Take what the step files say into the .pstudio file and write it into the other copies. A change that `by` may
    not make (an audit or Make Full Film on the user's value) is put back. Returns the settings. A folder without a
    .pstudio file is left alone ({}). `by_key` names who set single settings; "restore" (Undo): the user, or nobody
    where the value is the default again."""
    pf = store_file(pd)
    if pf is None:
        return {}
    who = by or actor()
    by_key = by_key or {}
    with _LOCK:
        doc = _read(pf)
        if not doc:
            return {}                                  # unreadable: never written over
        files = _Files(_root(pd))
        old = doc.get("settings") if isinstance(doc.get("settings"), dict) else None
        first = old is None
        if first:
            _backup(files, pf)
        entries: dict[str, dict[str, Any]] = {k: dict(e) for k, e in (old or {}).items() if isinstance(e, dict) and "value" in e}
        conflicts = {k: c for k, c in (doc.get("settings_conflicts") or {}).items() if isinstance(c, list)}
        typed = not first and bool(doc.get("settings_mark")) and doc["settings_mark"] != _mark(entries)
        out: dict[str, dict[str, Any]] = {}
        for key in _keys(files, entries):
            s = setting(key)
            default = default_of(Path(pd), s)
            e = entries.get(key)
            said = _said(files, s, e.get("value") if e else None)
            if e is None:                              # a film moved over, or a setting that is new
                out[key] = _new_entry(s, said, default, who, first, by_key, files, conflicts)
                continue
            e["default"], e["step"] = default, s.step
            if key == "film.rating" and files.doc(_PROD):
                e["set_by"] = _rating_by(files)
            now = _clean_or_none(s, e["value"])
            if typed:                                  # the file itself was changed by hand
                if now is None:
                    now = said[0][1] if said else default
                elif any(v != now for _pl, v in said) or (not said and now != default and e["set_by"] == "default"):
                    e = _entry(s, now, default, "user")
                    conflicts.pop(key, None)
                out[key] = {**e, "value": now}
                _spread(files, s, said, now, everywhere=out[key]["set_by"] != "default")
                continue
            if key in conflicts:
                was = {c.get("file"): c.get("value") for c in conflicts[key] if isinstance(c, dict)}
                said_new = [(pl, v) for pl, v in said if v != was.get(pl.file, v)]
                if not said_new:
                    out[key] = e
                    continue
                conflicts.pop(key)
                said_changed = said_new
            else:
                said_changed = [(pl, v) for pl, v in said if v != now]
            if not said_changed:
                if e["set_by"] == "default" and e["value"] != default and not said:
                    e["value"] = default
                elif e["set_by"] != "default":         # a step file made since does not have it yet
                    _spread(files, s, said, now, everywhere=True)
                out[key] = e
                continue
            pl, new = max(said_changed, key=lambda x: files.mtime(x[0].file))
            does = by_key.get(key, who)
            if does == "restore":
                does = "default" if new == default else "user"
            if key == "film.rating":
                does = _rating_by(files)
            elif files.recipe_changed and pl.file == _PROD:
                does = "default"
            if e["set_by"] == "user" and does in ("audit", "autopilot"):
                log.info("%s stays %r as the user set it (%s wanted %r)", key, now, does, new)
                _spread(files, s, said, now, everywhere=True)
                out[key] = e
                continue
            out[key] = _entry(s, new, default, does)
            _spread(files, s, said, new, everywhere=True)
        files.save()
        new_doc = {**{k: v for k, v in doc.items() if k not in ("settings", "settings_mark", "settings_conflicts")},
                   "settings": out, "settings_mark": _mark(out), **({"settings_conflicts": conflicts} if conflicts else {})}
        if new_doc != doc:
            _write(pf, new_doc, indent=2)
        _SEEN[os.fspath(_root(pd))] = _sig(pf)
        return out


def _said(files: _Files, s: Setting, now: Any) -> list[tuple[Place, Any]]:
    """What each step file says the setting is."""
    said = [(pl, v) for pl in s.places if not pl.follows for v in [files.get(s, pl)] if v is not None]
    if s.key == "style.look" and len(said) > 1:
        import production
        look = now if now is not None else said[0][1]
        master = files.get(s, Place(_PROD, ("master",), get=_look_from_production))
        # production.json knows only its own styles, and starts as Realistic before a look is picked: neither is a choice
        if _look_to_production(look) not in production.STYLES or (now is None and master == s.default):
            said = [x for x in said if x[0].file != _PROD]
    return said


def _new_entry(s: Setting, said: list[tuple[Place, Any]], default: Any, who: str, first: bool, by_key: dict[str, str],
             files: _Files, conflicts: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """The entry of a setting the .pstudio file does not have yet, from what the step files say."""
    if not said:
        return _entry(s, default, default, "default")
    value = said[0][1]
    if first and any(v != value for _pl, v in said):
        conflicts[s.key] = [{"file": pl.file, "value": v} for pl, v in said]
    if s.key == "film.rating":
        by = _rating_by(files)
    elif value == default:
        by = "default"
    else:                                              # who set it long ago is not known: it is kept as the user's
        by = by_key.get(s.key) or ("user" if first or who == "restore" else who)
    return _entry(s, value, default, by)


def _spread(files: _Files, s: Setting, said: list[tuple[Place, Any]], value: Any, *, everywhere: bool) -> None:
    has = dict(said)
    for pl in s.places:
        if pl in has and has[pl] == value:
            continue
        if pl.follows:
            if everywhere and files.doc(pl.file) and files.get(s, pl) != value:
                files.put(s, pl, value)
        elif pl in has or everywhere:
            files.put(s, pl, value)


def _sig(pf: Path) -> tuple[int, int]:
    st = pf.stat()
    return st.st_mtime_ns, st.st_size


def refresh(pd: Path | str) -> None:
    """Settle when the .pstudio file is new to this Studio or was changed since (by hand, by another program)."""
    pf = store_file(pd)
    if pf is not None and _SEEN.get(os.fspath(_root(pd))) != _sig(pf):
        settle(pd, by="user")


# ----- read and change -------------------------------------------------------------------------------------------
def entries(pd: Path | str) -> dict[str, dict[str, Any]]:
    pf = store_file(pd)
    got = _read(pf).get("settings") if pf else None
    return got if isinstance(got, dict) else {}


def value(pd: Path | str, key: str) -> Any:
    """The setting's value for this film (its default when nothing is set)."""
    s = setting(key)
    e = entries(pd).get(key)
    v = _clean_or_none(s, e.get("value")) if isinstance(e, dict) else None
    if v is None:
        files = _Files(_root(pd))
        v = next((x for pl in s.places if not pl.follows for x in [files.get(s, pl)] if x is not None), None)
    return default_of(_root(pd), s) if v is None else v


def set_by(pd: Path | str, key: str) -> str:
    e = entries(pd).get(key)
    return str(e.get("set_by") or "default") if isinstance(e, dict) else "default"


USERS_ALONE = frozenset({"film.aspect"})     # an audit once made a film square, and another made it wide again when it was half drawn


def may_change(pd: Path | str, key: str, by: str | None = None) -> bool:
    """An audit and Make Full Film may not change what the user set, and an audit never the picture's shape."""
    if key in USERS_ALONE and (by or actor()) == "audit":
        return False
    return (by or actor()) in ("user", "default") or set_by(pd, key) != "user"


def refusal(pd: Path | str, key: str) -> str:
    s = setting(key)
    where = f"Step {s.step:02d}" if s.step else "the Make Full Film window"
    if key in USERS_ALONE and set_by(pd, key) != "user":
        return f"{s.label}: it is {value(pd, key)} and only you change it, in {where} or in File, Film Settings"
    return f"{s.label}: you set it to {value(pd, key)}, so it is not changed; change it in {where} or in File, Film Settings"


def put(pd: Path | str, key: str, val: Any, by: str | None = None) -> dict[str, Any]:
    """Set one setting: into the .pstudio file and every copy. SettingError when it cannot be."""
    who = by or actor()
    s = setting(key)
    v = clean(s, val)
    with _LOCK:
        got = settle(pd, by="user")
        pf = store_file(pd)
        if pf is None:
            raise SettingError("this folder has no .pstudio file: open the project first")
        if not may_change(pd, key, who):
            raise SettingError(refusal(pd, key))
        doc = _read(pf)
        if not doc:
            raise SettingError(f"{pf.name} cannot be read, so it is not written over")
        files = _Files(_root(pd))
        default = default_of(_root(pd), s)
        if key == "film.rating":
            files.doc(_PROD)["rating_from"] = {"user": "user", "default": "default"}.get(who, "story")
        old = got.get(key) or {}
        changed = old.get("value") != v
        got[key] = _entry(s, v, default, who) if changed or who in ("user", "default") else old
        said = _said(files, s, old.get("value"))
        _spread(files, s, said, v, everywhere=True)
        if key == "film.rating":
            files.dirty.add(_PROD)
        files.save()
        conflicts = {k: c for k, c in (doc.get("settings_conflicts") or {}).items() if k != key}
        doc = {**doc, "settings": got, "settings_mark": _mark(got)}
        doc.pop("settings_conflicts", None)
        if conflicts:
            doc["settings_conflicts"] = conflicts
        _write(pf, doc, indent=2)
        _SEEN[os.fspath(_root(pd))] = _sig(pf)
        return got[key]


def reset(pd: Path | str, key: str) -> dict[str, Any]:
    """Back to the default, and nobody's choice again."""
    return put(pd, key, default_of(_root(pd), setting(key)), by="default")


def release(pd: Path | str, key: str) -> None:
    """The user gives the setting back to Studio (Auto): the value stays until Studio works out its own."""
    if entries(pd).get(key):
        put(pd, key, value(pd, key), by="default")


def copy(src: Path | str, dst: Path | str) -> None:
    """A copied project keeps who set each value."""
    a, b = store_file(src), store_file(dst)
    if a is None or b is None:
        return
    d = _read(a)
    keep: dict[str, Any] = {k: d[k] for k in ("settings", "settings_mark", "settings_conflicts") if k in d}
    if keep:
        with _LOCK:
            _write(b, {**_read(b), **keep}, indent=2)


def view(pd: Path | str) -> dict[str, Any]:
    """Everything the Film Settings window shows."""
    got = settle(pd, by="user")
    pf = store_file(pd)
    doc = _read(pf) if pf else {}
    conflicts = doc.get("settings_conflicts") if isinstance(doc.get("settings_conflicts"), dict) else {}
    rows = []
    for key, e in got.items():
        s = setting(key)
        rows.append({"key": key, "label": s.label, "step": s.step, "kind": s.kind, "value": e["value"], "default": e["default"],
                     "set_by": e["set_by"], "at": e.get("at", ""), "choices": [{"id": c, "name": n} for c, n in s.choices],
                     "low": s.low, "high": s.high, "unit": s.unit, "used_by": list(s.used_by), "in_step": s.in_step,
                     "conflict": (conflicts or {}).get(key) or []})
    rows.sort(key=lambda r: (r["step"] or 99))
    return {"file": str(pf or ""), "settings": rows}
