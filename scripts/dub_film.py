"""Dub a film's dialogue into another language with the voice engines Studio already has.

Pieces used by POST /api/v2_dub_render (studio_app/routes_post.py):
- translate_lines: one LLM call per batch, each line given its spoken length so the translation fits the same time
- kokoro_voice_for: the Kokoro-82M voice for a language, keeping the original voice's gender (Kokoro speaks
  en, es, fr, hi, it, ja, pt-BR, zh); Gemini TTS covers the other languages
- fit_to_length: speeds a dubbed take up (at most `max_speed`) and pads or trims it to the original line's length,
  so the dubbed dialogue track keeps the original timing and the picture stays in sync
The dub is a separate audio track (audio/mix/dub_<lang>.wav) that the Export card muxes in with its language tag.
Lip movement is not changed: re-run Step 20 lip-sync on the dubbed lines if the mouths must match.
"""
from __future__ import annotations

import re
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable

# language code -> (Kokoro lang_code, female voice, male voice)
KOKORO_LANGS: dict[str, tuple[str, str, str]] = {
    "en": ("a", "af_heart", "am_puck"),
    "en-GB": ("b", "bf_emma", "bm_fable"),
    "es": ("e", "ef_dora", "em_alex"),
    "fr": ("f", "ff_siwis", "ff_siwis"),
    "hi": ("h", "hf_alpha", "hm_omega"),
    "it": ("i", "if_sara", "im_nicola"),
    "ja": ("j", "jf_alpha", "jm_kumo"),
    "pt": ("p", "pf_dora", "pm_alex"),
    "pt-BR": ("p", "pf_dora", "pm_alex"),
    "zh": ("z", "zf_xiaobei", "zm_yunjian"),
}
LANGUAGE_NAMES: dict[str, str] = {
    "en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese",
    "pt-BR": "Brazilian Portuguese", "ja": "Japanese", "zh": "Mandarin Chinese", "ko": "Korean", "ru": "Russian",
    "ar": "Arabic", "hi": "Hindi", "nl": "Dutch", "sv": "Swedish", "no": "Norwegian", "da": "Danish", "fi": "Finnish",
    "pl": "Polish", "tr": "Turkish", "uk": "Ukrainian", "he": "Hebrew", "el": "Greek", "cs": "Czech", "hu": "Hungarian",
    "ro": "Romanian", "th": "Thai", "vi": "Vietnamese", "id": "Indonesian", "fa": "Persian", "bn": "Bengali",
    "ta": "Tamil", "sw": "Swahili",
}
DUB_ENGINES = ("kokoro", "gemini-tts")
SAMPLE_RATE = 24000


class DubError(ValueError):
    """A readable reason a dub cannot be made."""


def language_name(code: str) -> str:
    """'pt-BR' -> 'Brazilian Portuguese'; unknown codes come back unchanged."""
    return LANGUAGE_NAMES.get(code) or LANGUAGE_NAMES.get(code.split("-")[0].lower()) or code


def kokoro_lang(code: str) -> tuple[str, str, str] | None:
    """(lang_code, female, male) Kokoro voices for a language code, or None when Kokoro cannot speak it."""
    return KOKORO_LANGS.get(code) or KOKORO_LANGS.get(code.split("-")[0].lower())


def kokoro_voice_for(code: str, original_voice: str = "") -> str:
    """The Kokoro voice for `code` with the original voice's gender (Kokoro ids read <lang><f|m>_<name>)."""
    spec = kokoro_lang(code)
    if spec is None:
        raise DubError(f"Kokoro-82M cannot speak {language_name(code)}; choose Gemini Neural TTS for this language")
    female = len(original_voice) > 1 and original_voice[1].lower() == "f"
    return spec[1] if female else spec[2]


def wav_seconds(path: Path) -> float:
    """Length of a PCM WAV file in seconds (0.0 when unreadable)."""
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate() or 1
            return wf.getnframes() / float(rate)
    except (OSError, EOFError, wave.Error):
        return 0.0


def translate_lines(
    items: list[dict[str, Any]],
    language: str,
    llm: Callable[[str, Callable[[dict], None]], dict],
    batch: int = 30,
) -> list[str]:
    """Translate spoken lines into `language` sized to fit their original length.

    items: [{"text", "seconds", "character"}]. llm(prompt, validate) -> parsed JSON {"lines": [...]}.
    Raises DubError when the model drops or merges a line.
    """
    name = language_name(language)
    out: list[str] = []
    for lo in range(0, len(items), batch):
        part = items[lo: lo + batch]
        listing = "\n".join(
            f'{n + 1}. [{str(it.get("character") or "Speaker")}, {float(it.get("seconds") or 0):.1f} s] {str(it.get("text") or "").strip()}'
            for n, it in enumerate(part)
        )
        prompt = (
            f"Translate these film dialogue lines into natural spoken {name} for dubbing. Each line shows the character and "
            "how many seconds the original takes to say: keep each translation sayable in about that time (shorter wording "
            "beats a literal one), keep the meaning, tone and names, and do not merge, split or skip lines. "
            f'Reply with one JSON object {{"lines": [...]}} holding exactly {len(part)} strings in the same order.\n\n{listing}'
        )
        n_part = len(part)

        def check(d: dict, n: int = n_part) -> None:
            lines = d.get("lines") if isinstance(d, dict) else None
            if not isinstance(lines, list) or len(lines) != n or not all(isinstance(x, str) and x.strip() for x in lines):
                raise ValueError(f"'lines' must be a list of exactly {n} non-empty strings")

        try:
            data = llm(prompt, check)
        except ValueError as e:
            raise DubError(f"translation into {name} failed: {e}") from e
        check(data)
        out += [re.sub(r"\s+", " ", x).strip() for x in data["lines"]]
    return out


def _atempo_chain(factor: float) -> str:
    stages: list[str] = []
    rem = float(factor)
    while rem > 2.0:
        stages.append("atempo=2.0")
        rem /= 2.0
    while rem < 0.5:
        stages.append("atempo=0.5")
        rem /= 0.5
    stages.append(f"atempo={rem:.4f}")
    return ",".join(stages)


def fit_to_length(ffmpeg: str, src: Path, dst: Path, target_seconds: float, max_speed: float = 1.4) -> dict[str, Any]:
    """Write `dst` (mono 16-bit 24 kHz WAV) exactly `target_seconds` long from the dubbed take `src`.

    A take longer than the target is sped up by at most `max_speed`; anything still too long is cut with a short
    fade (reported as overflow, so the line can be shortened). A shorter take is padded with silence.
    """
    target = max(0.05, float(target_seconds))
    have = wav_seconds(src)
    if have <= 0:
        raise DubError(f"{src.name} is not a readable WAV take")
    ratio = have / target
    speed = min(ratio, max(1.0, float(max_speed))) if ratio > 1.02 else 1.0
    overflow = ratio > max(1.0, float(max_speed)) + 1e-6
    chain = [_atempo_chain(speed)] if speed > 1.0 else []
    chain.append("apad")
    chain.append(f"atrim=0:{target:.3f}")
    if overflow:
        chain.append(f"afade=t=out:st={max(0.0, target - 0.12):.3f}:d=0.12")
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(src), "-af", ",".join(chain),
           "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not dst.is_file():
        raise DubError(f"fitting {src.name} to {target:.2f} s failed: {(proc.stderr or '').strip()[-200:]}")
    return {"source_seconds": round(have, 3), "target_seconds": round(target, 3), "speed": round(speed, 3), "overflow": overflow}
