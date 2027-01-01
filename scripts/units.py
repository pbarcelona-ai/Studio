"""The units Studio shows lengths in: metric (m, cm) or imperial (ft, in), chosen once for the whole of Studio.

Kept in units.json beside Studio's settings (studio_paths.settings_file()). Lengths are always stored in metres; this only
changes how they are written for the user (the windows' boxes and Studio's messages). What the user types is read in any
unit either way ("1.8 m", "180 cm", "5 ft 10 in")."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import studio_paths

FILE = "units.json"
CHOICES = ("metric", "imperial")
INCH = 0.0254
FOOT = 0.3048
_LOCK = threading.Lock()


def _file() -> Path:
    return studio_paths.settings_file().parent / FILE


def choice() -> str:
    """"metric" (the default) or "imperial"."""
    try:
        u = str(json.loads(_file().read_text(encoding="utf-8")).get("units") or "")
    except (OSError, ValueError, AttributeError):
        u = ""
    return u if u in CHOICES else "metric"


def set_choice(units: str) -> str:
    units = str(units or "").strip().lower()
    if units not in CHOICES:
        raise ValueError("units: metric or imperial")
    f = _file()
    with _LOCK:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"units": units}), encoding="utf-8")
        os.replace(tmp, f)
    return units


def _trim(x: float, places: int) -> str:
    return f"{x:.{places}f}".rstrip("0").rstrip(".") or "0"


def length(m: float, units: str | None = None) -> str:
    """A length for the user: "2.45 m" or "8 ft 0.5 in" (to a tenth of an inch; a length under a foot in inches)."""
    m = float(m or 0)
    if (units or choice()) != "imperial":
        return f"{_trim(m, 2)} m"
    sign = "-" if m < 0 else ""
    inch = round(abs(m) / INCH, 1)
    ft, rest = divmod(inch, 12)
    rest = round(rest, 1)
    if rest >= 12:
        ft, rest = ft + 1, 0.0
    if not ft:
        return f"{sign}{_trim(rest, 1)} in"
    return f"{sign}{int(ft)} ft" + (f" {_trim(rest, 1)} in" if rest else "")

