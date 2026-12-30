"""Step 08's Sizes table: the user's own sizes, over the screenplay's (item_sizes.py).

Every character, prop and place has a box it fits in: width x depth x height, in metres. The screenplay audit
(item_sizes.audit) gives each one a size; a size the user types in the table overrides it, and the screenplay's words
are left as they are. Every later step reads sizes through item_sizes.load() / size_of(), which apply the table, so
the user's numbers reach the line-ups, the size guide and the crowded shots without anything else changing.

    the user's rows   steps/08_script/sizes_user.json: {"rows": {key: row}, "added": [{"name", "kind", "what"}]}
                      key = the item's bare name in lower case (cast_records.bare_name); a row holds only what the
                      user gave:
                        typed    {"w", "d", "h"}: the dimensions the user typed, in metres
                        kind     another kind than the audit's
                        age      a person's age: their height (item_sizes.age_height) when no height is typed
                        floors   a building's floors: its height at FLOOR_M a floor when no height is typed
                        preset   a row of PRESETS: its proportions for the dimensions not typed
                        rel      {"of": another item, "times": n, "axis": its dimension, "own": this one's}: "the ship
                                 is 40 times the car's length"; follows the other item when it changes
    filled            a dimension the user did not type follows the others in proportion (the preset's, else the
                      size the audit gave, else the typical size of what it is), shown greyed in the table
    exact             a typed size is one number: no "about", "~" or range (the user's rule for sizes). Any unit is
                      read ("5 ft 10 in", "180 cm", "1.8"); a bare number is metres
    added             an item the screenplay does not name can be added; it has the typical size of what it is

The audit keeps the size it worked out in the item's "auto" ({"size", "source"}), so a row taken away gives the
screenplay's size back.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import item_sizes as z

USER_FILE = "sizes_user.json"
FLOOR_M = 3.0
AXES = ("w", "d", "h")
MAX_M = 1e10

# what the user types first for each kind; the rest follow in proportion
MAIN = {"person": ("h",), "creature": ("h",), "machine": ("h",), "toy": ("h",), "animal": ("h",),
        "vehicle": ("d",), "furniture": ("w", "d", "h"), "prop": ("w", "d", "h"), "place": ("w", "d", "h"),
        "celestial": ("w",)}

# (label, kind, (w, d, h) in metres): pick one to fill a row
PRESETS: tuple[tuple[str, str, tuple[float, float, float]], ...] = (
    ("adult", "person", (0.45, 0.25, 1.70)),
    ("baby", "person", (0.30, 0.20, 0.80)),
    ("large dog", "animal", (0.30, 1.00, 0.58)),
    ("medium dog", "animal", (0.28, 0.85, 0.50)),
    ("small dog", "animal", (0.20, 0.50, 0.30)),
    ("cat", "animal", (0.15, 0.46, 0.25)),
    ("horse", "animal", (0.60, 2.40, 1.60)),
    ("bird", "animal", (0.15, 0.25, 0.20)),
    ("action figure", "toy", (0.05, 0.03, 0.15)),
    ("rag doll", "toy", (0.12, 0.06, 0.30)),
    ("teddy bear", "toy", (0.25, 0.20, 0.35)),
    ("toy car", "toy", (0.10, 0.25, 0.08)),
    ("robot", "machine", (0.50, 0.40, 1.50)),
    ("bicycle", "vehicle", (0.60, 1.75, 1.05)),
    ("motorcycle", "vehicle", (0.80, 2.10, 1.15)),
    ("sedan car", "vehicle", (1.80, 4.50, 1.50)),
    ("SUV", "vehicle", (1.90, 4.80, 1.75)),
    ("pickup truck", "vehicle", (2.00, 5.80, 1.90)),
    ("truck", "vehicle", (2.50, 7.00, 3.20)),
    ("school bus", "vehicle", (2.55, 12.0, 3.20)),
    ("boat", "vehicle", (2.50, 6.00, 2.00)),
    ("small plane", "vehicle", (11.0, 8.30, 2.70)),
    ("airliner", "vehicle", (35.8, 37.6, 11.8)),
    ("space shuttle", "vehicle", (23.8, 37.2, 17.2)),
    ("large spaceship", "vehicle", (20.0, 60.0, 15.0)),
    ("sofa", "furniture", (2.00, 0.90, 0.85)),
    ("armchair", "furniture", (0.85, 0.85, 0.95)),
    ("chair", "furniture", (0.50, 0.55, 0.90)),
    ("bed", "furniture", (1.50, 2.00, 0.60)),
    ("table", "furniture", (1.40, 0.80, 0.75)),
    ("kitchen counter", "furniture", (1.80, 0.60, 0.90)),
    ("floor lamp", "furniture", (0.40, 0.40, 1.60)),
    ("door", "prop", (0.90, 0.05, 2.05)),
    ("window", "prop", (1.20, 0.10, 1.20)),
    ("cardboard box", "prop", (0.60, 0.45, 0.45)),
    ("room", "place", (5.00, 4.50, 2.50)),
    ("hallway", "place", (2.00, 8.00, 2.60)),
    ("house", "place", (10.0, 10.0, 7.00)),
    ("street", "place", (40.0, 40.0, 15.0)),
    ("the Moon", "celestial", (3474800.0, 3474800.0, 3474800.0)),
    ("Mars", "celestial", (6779000.0, 6779000.0, 6779000.0)),
    ("Earth", "celestial", (12742000.0, 12742000.0, 12742000.0)),
)
_PRESET = {p[0].lower(): p for p in PRESETS}

_UNITS = (r"millimet(?:re|er)s?|centimet(?:re|er)s?|kilomet(?:re|er)s?|met(?:re|er)s?|inch(?:es)?|feet|foot|yards?|"
          r"miles?|mm|cm|km|mi|m|in|ft|yd|'|\"|′|″")
_PART = re.compile(rf"\s*(\d+(?:\.\d+)?|\.\d+)\s*({_UNITS})?\s*", re.I)
_UNIT_OF = {"'": 0.3048, "′": 0.3048, '"': 0.0254, "″": 0.0254}


def _unit(u: str) -> float:
    u = u.lower()
    if u in _UNIT_OF:
        return _UNIT_OF[u]
    for k in (u, u.rstrip("s"), u[:-2] if u.endswith("es") else u):
        if k in z._UNIT:
            return z._UNIT[k]
    for stem, f in (("millimet", 0.001), ("centimet", 0.01), ("kilomet", 1000.0), ("met", 1.0)):
        if u.startswith(stem):
            return f
    raise ValueError(f"unknown unit '{u}'")


def parse_length(text: Any) -> float | None:
    """A length the user typed, in metres: "5 ft 10 in", "5'10\"", "180 cm", "1.8 m", "1.8" (metres), "1,200 km".
    None when empty. ValueError when it is not one exact length (a range, "about", "~") or not a length at all."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        v = float(text)
    else:
        s = " ".join(str(text or "").split())
        if not s:
            return None
        if re.search(r"(?i)\b(?:about|approx\w*|roughly|around|nearly|almost|circa|ca|or so|give or take|more or "
                     r"less)\b|~|≈|-ish\b|\d\s*\+", s) or re.search(r"\d\s*(?:-|–|to)\s*\d", s):
            raise ValueError("write one exact size: no \"about\", \"~\" or range")
        s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
        pos, v, parts = 0, 0.0, 0
        while pos < len(s):
            m = _PART.match(s, pos)
            if not m or m.end() == pos:
                raise ValueError(f"\"{text}\" is not a length: write a number and a unit, such as 1.8 m or 5 ft 10 in")
            n, u = float(m.group(1)), m.group(2)
            if not u and parts:
                raise ValueError(f"\"{text}\": give each number its unit")
            v += n * (_unit(u) if u else 1.0)
            parts += 1
            pos = m.end()
            if not u and pos < len(s):
                raise ValueError(f"\"{text}\": give each number its unit")
    if not 0 < v < MAX_M:
        raise ValueError("a size is more than 0")
    return round(v, 4)


# ---- the user's rows -----------------------------------------------------------------------------------------------

def key(name: str) -> str:
    import cast_records
    return cast_records.bare_name(str(name or "")).strip().lower() or str(name or "").strip().lower()


def load_user(pd: Path) -> dict:
    try:
        d = json.loads((pd / USER_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"rows": {}, "added": [], "deleted": []}
    if not isinstance(d, dict):
        return {"rows": {}, "added": [], "deleted": []}
    rows = d.get("rows") if isinstance(d.get("rows"), dict) else {}
    added = [a for a in d.get("added") or [] if isinstance(a, dict) and str(a.get("name") or "").strip()]
    deleted = [str(n).strip() for n in d.get("deleted") or [] if isinstance(n, str) and n.strip()]
    return {"rows": {str(k): v for k, v in rows.items() if isinstance(v, dict)}, "added": added, "deleted": deleted}


def _save_user(pd: Path, doc: dict) -> None:
    path = pd / USER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _base(it: dict, row: dict) -> dict:
    """The proportions a row's untyped dimensions follow: its preset's, else the audit's size, else the typical size."""
    p = _PRESET.get(str(row.get("preset") or "").lower())
    if p:
        return dict(zip(AXES, p[2]))
    auto = (it.get("auto") or {}).get("size") or it.get("size") or {}
    if all(float(auto.get(k) or 0) > 0 for k in AXES):
        return {k: float(auto[k]) for k in AXES}
    t = z.typical(z.thing(it), it.get("kind") or "") or (0.5, 0.5, 0.5)
    return dict(zip(AXES, t))


def _resolve_one(name: str, by: dict[str, dict], rows: dict[str, dict], done: dict[str, dict], stack: list[str]) -> dict:
    """The size of an item with its row applied, resolving a relative size from the item it follows first."""
    k = key(name)
    if k in done:
        return done[k]
    it = by[k]
    row = rows.get(k) or {}
    if k in stack:
        raise ValueError("these sizes follow each other in a circle: " + " -> ".join(stack + [k]))
    stack.append(k)
    try:
        kind = str(row.get("kind") or it.get("kind") or "prop")
        known: dict[str, float] = {a: float(v) for a, v in (row.get("typed") or {}).items() if a in AXES and float(v or 0) > 0}
        source = "user"
        rel = row.get("rel") if isinstance(row.get("rel"), dict) else None
        if rel and str(rel.get("of") or "").strip():
            of = key(rel["of"])
            if of not in by:
                raise ValueError(f"{it['name']} follows {rel['of']}, which is not in the table")
            other = _resolve_one(by[of]["name"], by, rows, done, stack)
            ax, own = str(rel.get("axis") or "h"), str(rel.get("own") or rel.get("axis") or "h")
            known.setdefault(own, round(float(rel.get("times") or 1) * float(other["size"][ax]), 4))
            source = "relative"
        if "h" not in known and row.get("age") and kind == "person":
            h = z.age_height(f"{int(row['age'])}-year-old")
            if h:
                known["h"] = h
        if "h" not in known and row.get("floors"):
            known["h"] = round(int(row["floors"]) * FLOOR_M, 4)
        if kind == "celestial" and len(known) == 1:
            v = next(iter(known.values()))
            known = {a: v for a in AXES}                 # a planet is as wide as it is deep and tall
        has = bool(known) or bool(row.get("preset"))
        out = dict(it)
        out["kind"] = kind
        if has:
            size = z._scaled(_base(it, row), known) if known else _base(it, row)
            out["size"] = {a: round(float(size[a]), 4) for a in AXES}
            out["source"] = source
            out["typed"] = sorted(known)
        out["row"] = {x: row[x] for x in ("typed", "kind", "age", "floors", "preset", "rel") if row.get(x) not in (None, "", {}, [])}
        done[k] = out
        return out
    finally:
        stack.pop()


def apply(pd: Path, items: list[dict], user: dict | None = None) -> list[dict]:
    """The items with the user's rows applied, and the items the user added. The audit's own size of each item stays
    in its "auto", so a row taken away gives it back."""
    user = user if user is not None else load_user(pd)
    rows = user.get("rows") or {}
    gone = {key(n) for n in user.get("deleted") or []}
    out: list[dict] = []
    for it in items:
        if not isinstance(it, dict) or not str(it.get("name") or "").strip():
            continue
        if key(it["name"]) in gone:
            continue                                # deleted in the table: nothing sizes or scales by it
        it = copy.deepcopy(it)
        auto = it.pop("auto", None)
        if isinstance(auto, dict) and auto.get("size"):
            it["size"], it["source"] = dict(auto["size"]), auto.get("source") or it.get("source")
        it.pop("typed", None)
        it.pop("row", None)
        it.pop("row_error", None)
        out.append(it)
    have = {key(it["name"]) for it in out}
    for a in user.get("added") or []:
        if key(a["name"]) in have:
            continue
        kind = a.get("kind") if a.get("kind") in z.KINDS else "prop"
        it = {"name": str(a["name"]).strip(), "kind": kind, "what": str(a.get("what") or "").strip(), "stated": "",
              "inside": [], "scenes": [], "added": True}
        t = z.typical(z.thing(it), kind) or (0.5, 0.5, 0.5)
        it.update({"size": dict(zip(AXES, t)), "source": "typical"})
        out.append(it)
        have.add(key(it["name"]))
    if not rows:
        return out
    by = {key(it["name"]): it for it in out}
    done: dict[str, dict] = {}
    errors: dict[str, str] = {}
    for it in out:
        k = key(it["name"])
        if k not in rows:
            continue
        try:
            _resolve_one(it["name"], by, rows, done, [])
        except (ValueError, KeyError, TypeError) as e:
            z.log.warning("sizes: the table's row for %s is not used: %s", it["name"], e)
            errors[k] = str(e)
    final = []
    for it in out:
        k = key(it["name"])
        if k in done:
            new = done[k]
            if new.get("source") in ("user", "relative"):
                new["auto"] = {"size": dict(it.get("size") or {}), "source": it.get("source")}
            final.append(new)
        else:
            if key(it["name"]) in errors:
                it = dict(it, row_error=errors[key(it["name"])])
            final.append(it)
    return final


# ---- the table -----------------------------------------------------------------------------------------------------

def table(pd: Path) -> dict:
    """Everything the Sizes table shows: each item with its size, where it came from, what the user typed and what
    follows in proportion, its volume and what the checks say of it (nothing is changed by them here)."""
    doc = z.load(pd)
    items = doc.get("items") or []
    findings = z.check(copy.deepcopy(items), fix=False)
    by_item: dict[str, list[dict]] = {}
    for it in items:
        if it.get("row_error"):
            findings.append({"item": it["name"], "severity": "error", "fixed": False,
                             "issue": f"Your size for {it['name']} is not used: {it['row_error']}. Change it or use the screenplay's size."})
    for f in findings:
        by_item.setdefault(key(f.get("item") or ""), []).append(f)
    rows = []
    for it in items:
        s = it.get("size") or {}
        typed = list(it.get("typed") or [])
        rows.append({
            "name": it["name"], "kind": it.get("kind") or "prop", "what": it.get("what") or "", "stated": it.get("stated") or "",
            "size": {a: float(s.get(a) or 0) for a in AXES},
            "volume": round(float(s.get("w") or 0) * float(s.get("d") or 0) * float(s.get("h") or 0), 6),
            "source": it.get("source") or "", "typed": typed,
            "filled": [a for a in AXES if typed and a not in typed],
            "row": it.get("row") or {}, "added": bool(it.get("added")),
            "auto": (it.get("auto") or {}).get("size") or {},
            "main": list(MAIN.get(it.get("kind") or "prop", AXES)),
            "findings": [f for f in by_item.get(key(it["name"]), [])],
        })
    return {"items": rows, "findings": findings, "audited": bool(doc.get("at")), "at": doc.get("at") or "",
            "deleted": list(load_user(pd)["deleted"]),
            "kinds": list(z.KINDS), "presets": [{"label": p[0], "kind": p[1], "size": dict(zip(AXES, p[2]))} for p in PRESETS],
            "floor_m": FLOOR_M}


def _find(pd: Path, name: str) -> dict | None:
    k = key(name)
    return next((it for it in z.load(pd).get("items") or [] if key(it.get("name") or "") == k), None)


def set_row(pd: Path, name: str, body: dict) -> dict:
    """Save the user's sizes for one item. body: "typed" {axis: text} (the typed dimensions: a text in any unit, ""
    to let it follow again; axes not given keep what was typed), "kind", "age", "floors", "preset", "rel"
    ({"of", "times", "axis", "own"} or None to drop it). ValueError on anything not exact or not known."""
    if _find(pd, name) is None:
        raise ValueError(f"{name} is not in the table")
    user = load_user(pd)
    k = key(name)
    row = dict(user["rows"].get(k) or {})
    typed = dict(row.get("typed") or {})
    for a, v in (body.get("typed") or {}).items():
        if a not in AXES:
            raise ValueError(f"'{a}' is not a dimension (w, d or h)")
        m = parse_length(v)
        if m is None:
            typed.pop(a, None)
        else:
            typed[a] = m
    row["typed"] = typed
    if "kind" in body:
        kind = str(body.get("kind") or "")
        if kind and kind not in z.KINDS:
            raise ValueError(f"the kind is one of {', '.join(z.KINDS)}")
        row["kind"] = kind
    for f, lo, hi in (("age", 0, 130), ("floors", 1, 300)):
        if f in body:
            v = body.get(f)
            if v in (None, ""):
                row.pop(f, None)
                continue
            try:
                n = int(str(v).strip())
            except ValueError:
                raise ValueError(f"the {f} is a whole number") from None
            if str(n) != str(v).strip() or not lo <= n <= hi:
                raise ValueError(f"the {f} is a whole number from {lo} to {hi}")
            row[f] = n
    if "preset" in body:
        p = str(body.get("preset") or "")
        if p and p.lower() not in _PRESET:
            raise ValueError(f"no preset called {p}")
        row["preset"] = _PRESET[p.lower()][0] if p else ""
    if "rel" in body:
        rel = body.get("rel")
        if not rel:
            row.pop("rel", None)
        else:
            of = str(rel.get("of") or "").strip()
            if not of or _find(pd, of) is None:
                raise ValueError(f"{of or 'that item'} is not in the table")
            if key(of) == k:
                raise ValueError("a size cannot follow itself")
            try:
                times = float(str(rel.get("times")).replace(",", ""))
            except (TypeError, ValueError):
                raise ValueError("'times' is a number, such as 40 or 0.5") from None
            if not 0 < times < 1e9:
                raise ValueError("'times' is more than 0")
            ax, own = str(rel.get("axis") or "h"), str(rel.get("own") or rel.get("axis") or "h")
            if ax not in AXES or own not in AXES:
                raise ValueError("the dimensions are w, d or h")
            row["rel"] = {"of": of, "times": times, "axis": ax, "own": own}
    row = {x: v for x, v in row.items() if v not in (None, "", {}, [])}
    if row:
        user["rows"][k] = row
    else:
        user["rows"].pop(k, None)
    _check_circle(pd, user, k)
    _save_user(pd, user)
    return table(pd)


def _check_circle(pd: Path, user: dict, start: str) -> None:
    rows, seen, k = user.get("rows") or {}, [start], start
    while (rows.get(k) or {}).get("rel"):
        k = key(rows[k]["rel"]["of"])
        if k in seen:
            raise ValueError("these sizes would follow each other in a circle: " + " -> ".join(seen + [k]))
        seen.append(k)


def reset_row(pd: Path, name: str) -> dict:
    """Take the user's sizes of an item away: it has the screenplay's size again."""
    user = load_user(pd)
    user["rows"].pop(key(name), None)
    _save_user(pd, user)
    return table(pd)


def add_item(pd: Path, name: str, kind: str, what: str = "") -> dict:
    """Add an item the screenplay does not name (a prop of a set, a ship seen once)."""
    name = " ".join(str(name or "").split())
    if not name:
        raise ValueError("give the item a name")
    if kind not in z.KINDS:
        raise ValueError(f"the kind is one of {', '.join(z.KINDS)}")
    if _find(pd, name) is not None:
        raise ValueError(f"{name} is already in the table")
    user = load_user(pd)
    user["added"].append({"name": name, "kind": kind, "what": " ".join(str(what or "").split())[:200]})
    _save_user(pd, user)
    return table(pd)


def _drop_rels_to(user: dict, k: str) -> None:
    """No size follows an item that is taken away."""
    for r in user["rows"].values():
        if key((r.get("rel") or {}).get("of") or "") == k:
            r.pop("rel", None)


def remove_item(pd: Path, name: str) -> dict:
    """Delete an item from the table. One the user added is gone with its sizes; one the screenplay names is left out
    of the table and of everything that uses the sizes (reading the screenplay again keeps it out) until it is
    brought back with restore_item, which gives back the sizes typed for it."""
    user = load_user(pd)
    k = key(name)
    before = len(user["added"])
    user["added"] = [a for a in user["added"] if key(a["name"]) != k]
    if len(user["added"]) < before:
        user["rows"].pop(k, None)
    else:
        it = _find(pd, name)
        if it is None:
            raise ValueError(f"{name} is not in the table")
        user["deleted"].append(it["name"])
    _drop_rels_to(user, k)
    _save_user(pd, user)
    return table(pd)


def restore_item(pd: Path, name: str) -> dict:
    """Bring back an item of the screenplay that was deleted from the table."""
    user = load_user(pd)
    k = key(name)
    left = [d for d in user["deleted"] if key(d) != k]
    if len(left) == len(user["deleted"]):
        raise ValueError(f"{name} was not deleted")
    user["deleted"] = left
    _save_user(pd, user)
    return table(pd)
