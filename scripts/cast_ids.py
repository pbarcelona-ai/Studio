#!/usr/bin/env python3
"""Every character has an id of its own, and two of them can be linked by hand.

A link says "these two are the same one in another form" (JUDAH at home, FIRST OFFICER JUDAH on the starship). It is off until the
user sets it in Step 11, and it does two things: when a shot names the form its scene does not have, the scene's own form is used
(shot_list.keep_scene_cast); and in Step 12 a linked character with no picture of its own yet is drawn with the face of the
other one's picture (routes_post._linked_face_refs, 2027-01-01), wearing the clothes on its own card. Nothing else is copied:
how a character looks is what the user writes on its card. An unlinked titled character never borrows a face.

    python scripts/cast_ids.py --project NAME        the ids, the links and the shots' names that have no id (reads only)

steps/11_cast/character_links.json: {"links": {"char_first_officer_judah": "char_judah"}, "ids": {"first officer judah": "char_..."}}
"ids" keeps the id of a character that is only a Step 11 card; one in the continuity book has its id there.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import cast_records
import continuity_book
from studio_app import step_home

FILE = "character_links.json"


def _read(p: Path) -> dict[str, Any]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _saved(pd: Path) -> tuple[dict[str, str], dict[str, str]]:
    """(links, ids) as saved; a damaged file is no links."""
    d = _read(step_home.data_file(pd, FILE))

    def texts(key: str) -> dict[str, str]:
        v = d.get(key)
        return {str(a): str(b) for a, b in v.items() if a and b} if isinstance(v, dict) else {}
    return texts("links"), texts("ids")


def characters(pd: Path) -> list[dict[str, str]]:
    """[{"id", "name"}]: the continuity book's characters, then those that are only a Step 11 card."""
    ids = _saved(pd)[1]
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    taken = set(ids.values())

    def add(name: Any, own: Any = "") -> None:
        n = str(name or "").strip()
        if not n or n.lower() in seen:
            return
        seen.add(n.lower())
        cid = str(own or "") or ids.get(n.lower(), "") or cast_records.make_id("char", n, taken)
        taken.add(cid)
        out.append({"id": cid, "name": n})

    book = [c for c in (continuity_book.load(pd) or {}).get("characters") or [] if isinstance(c, dict)]
    taken |= {str(c["id"]) for c in book if c.get("id")}
    for c in book:
        add(c.get("name"), c.get("id"))
    folder = step_home.cast_characters(pd)
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        if f.name != "character_index.json":
            add(_read(f).get("name"))
    return out


def links(pd: Path) -> dict[str, list[str]]:
    """Lower-case name -> the names it is linked to, both ways round. {} when nothing is linked."""
    saved = _saved(pd)[0]
    if not saved:
        return {}
    names = {c["id"]: c["name"] for c in characters(pd)}
    out: dict[str, list[str]] = {}
    for a, b in saved.items():
        if a in names and b in names and a != b:
            for x, y in ((names[a], names[b]), (names[b], names[a])):
                if y not in out.setdefault(x.lower(), []):
                    out[x.lower()].append(y)
    return out


def table(pd: Path) -> list[dict[str, str]]:
    """characters() with "link": the name each one is linked to ("" when it is not)."""
    saved, chars = _saved(pd)[0], characters(pd)
    names = {c["id"]: c["name"] for c in chars}
    return [{**c, "link": names.get(saved.get(c["id"], ""), "")} for c in chars]


def set_link(pd: Path, name: str, target: str) -> None:
    """Link `name` to `target`; "" takes the link away. ValueError when either is not a character of the project."""
    chars = characters(pd)
    by_name = {c["name"].lower(): c for c in chars}

    def one(n: str) -> dict[str, str]:
        hit = by_name.get(str(n or "").strip().lower())
        if hit is None:
            raise ValueError(f"{n or 'That name'} has no card in Step 11 yet: save its card first")
        return hit

    me = one(name)
    saved, ids = _saved(pd)
    saved.pop(me["id"], None)
    if str(target or "").strip():
        other = one(target)
        if other["id"] == me["id"]:
            raise ValueError("a character cannot be linked to itself")
        if saved.get(other["id"]) == me["id"]:
            del saved[other["id"]]                             # the same pair the other way round: kept once
        saved[me["id"]] = other["id"]
        ids.update({c["name"].lower(): c["id"] for c in (me, other)})
    p = step_home.data_file(pd, FILE)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"links": saved, "ids": ids}, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def report(pd: Path) -> dict[str, Any]:
    """{"characters": table(), "no_id": {name: shots}, "fixed": [...]}: what the shot list's names mean. Writes nothing."""
    import copy

    import shot_list
    chars, linked = table(pd), links(pd)
    known = {c["name"].lower() for c in chars}
    no_id: dict[str, int] = {}
    fixed: list[dict[str, str]] = []
    for sc in shot_list.load(pd).get("scenes") or []:
        plan = shot_list.scene_by_id(pd, str(sc.get("id") or ""))
        for sh in sc.get("shots") or []:
            for n in sh.get("characters") or []:
                if cast_records.bare_name(str(n)) not in {cast_records.bare_name(k) for k in known}:
                    no_id[str(n)] = no_id.get(str(n), 0) + 1
            swaps: list[dict[str, str]] = []
            gone = shot_list.keep_scene_cast([copy.deepcopy(sh)], plan, linked, swaps)
            where = f"{sc.get('id')}-{int(sh.get('n') or 0):02d}"
            fixed += [{"shot": where, **s} for s in swaps] + [{"shot": where, "from": g, "to": ""} for g in gone]
    return {"characters": chars, "no_id": no_id, "fixed": fixed}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", required=True)
    a = ap.parse_args(argv)
    from layout import project_dir
    pd = project_dir(a.project, "book")
    if not pd.is_dir():
        print(f"no project called {a.project}")
        return 1
    r = report(pd)
    for c in r["characters"]:
        print(f"{c['id']:36} {c['name']}" + (f"  linked to {c['link']}" if c["link"] else ""))
    for n, k in r["no_id"].items():
        print(f"no id: {n} ({k} shots)")
    for f in r["fixed"]:
        print(f"{f['shot']}: {f['from']} " + (f"becomes {f['to']}" if f["to"] else "is not in this scene and is left out"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
