"""Locked cast, costume and location per scene.

  projects/books/<book>/cast_lock.json
    {"scenes": {"S003": {"characters": {"Eve": {"token": "Eve: ... exact look in this scene ...", "reference": "projects/characters/main/references/eve/ref_02.png"}},
                         "location": {"reference": "projects/books/<book>/location_refs/cave.png"}}}}

`token` replaces the character's description from the continuity book in every shot of that scene (a costume change, an injury, an older face);
`reference` is the picture that steers the keyframes of that scene instead of the character's usual one. The location reference does the same for the place.
Scenes come from the adaptation plan (adaptation.py); a shot's scene is adaptation.shot_scene().
"""
import json
import re
import os
from pathlib import Path

import adaptation as ad
import bookkit
from bookkit import read_json
import step_layout  # noqa: E402  (a project folder keeps its step folders)

PICTURE = (".png", ".jpg", ".jpeg", ".webp")
TOKEN_MAX = 400


class LockError(ValueError):
    """A readable reason a lock change is not acceptable."""


def lock_file(pdir: Path) -> Path:
    return step_layout.project_path(pdir) / "cast_lock.json"


def load(pdir: Path, *, raw: bool = False) -> dict:
    """The scene locks. A character's locked look counts only while the continuity book still describes that character
    as it did when the lock was made (`book_token`): the cast sheet is the one source of who someone is. Before, a lock
    written from an old description stayed for good (Tommy and Judah: Mom in a mustard cardigan and Judah chest-high in
    S001, against the sheets' black apron and knee-high dog). A stale or unrecorded lock keeps its reference picture,
    loses its text, and is listed by stale_locks(). raw=True: the file as it is (for writing it back)."""
    d = read_json(lock_file(pdir), {})
    scenes = d.get("scenes", {}) if isinstance(d, dict) and isinstance(d.get("scenes"), dict) else {}
    if raw or not scenes:
        return scenes
    book = _book_tokens(pdir)
    out: dict = {}
    for sid, sc in scenes.items():
        if not isinstance(sc, dict):
            continue
        sc2 = dict(sc)
        chars = {}
        for name, e in (sc.get("characters") or {}).items():
            if not isinstance(e, dict):
                continue
            e2 = dict(e)
            if e2.get("token") and _stale(e2, book.get(str(name).strip().lower())):
                e2.pop("token", None)
            if e2:
                chars[name] = e2
        if chars:
            sc2["characters"] = chars
        else:
            sc2.pop("characters", None)
        if sc2:
            out[sid] = sc2
    return out


def _book_tokens(pdir: Path) -> dict[str, str]:
    """{lower-case name: the continuity book's description} of every character."""
    doc = read_json(bookkit.continuity_file(pdir), {}) or {}
    return {str(c.get("name") or "").strip().lower(): " ".join(str(c.get("token") or "").split())
            for c in doc.get("characters") or [] if isinstance(c, dict) and str(c.get("name") or "").strip()}


def _stale(entry: dict, book_token: str | None) -> bool:
    """A locked look made from another description than the book's current one (or with none recorded)."""
    if not book_token:
        return False                          # not a book character: nothing to disagree with
    if entry.get("book_token"):
        return " ".join(str(entry.get("book_token") or "").split()) != book_token
    # a lock from before book_token was recorded: kept while it still describes the book's character (an outfit
    # change keeps most of the words), dropped when it has become someone else
    words = lambda t: {w for w in re.findall(r"[a-z]{3,}", str(t).lower())}
    want = words(book_token)
    return bool(want) and len(want & words(entry.get("token"))) < 0.5 * len(want)


def stale_locks(pdir: Path) -> list[dict]:
    """The scene locks whose look no longer applies (see load()): [{scene, character, token}]."""
    book = _book_tokens(pdir)
    return [{"scene": sid, "character": name, "token": e.get("token")}
            for sid, sc in load(pdir, raw=True).items() if isinstance(sc, dict)
            for name, e in (sc.get("characters") or {}).items()
            if isinstance(e, dict) and e.get("token") and _stale(e, book.get(str(name).strip().lower()))]


def _save(pdir: Path, scenes: dict) -> None:
    f = lock_file(pdir)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"scenes": scenes}, indent=1, ensure_ascii=False))
    os.replace(tmp, f)


def check_reference(ref: str) -> str:
    """A reference must be a picture inside projects/ (the Studio's own folder), given relative to the repository root."""
    import studio_paths
    root = bookkit.ROOT
    p = studio_paths.from_rel(ref, root).resolve()
    try:
        p.relative_to(studio_paths.projects_dir(root).resolve())
    except ValueError as e:
        raise LockError("a reference picture must be inside the projects folder") from e
    if p.suffix.lower() not in PICTURE or not p.is_file():
        raise LockError(f"{ref} is not a picture that exists")
    return studio_paths.to_rel(p, root)


def set_lock(pdir: Path, plan: dict, scene: str, kind: str, name: str = "", token: str = "", reference: str = "") -> dict:
    """Lock one character (kind "character", name) or the place (kind "location") in a scene. Empty token and reference remove the lock."""
    if scene not in {s["id"] for s in plan["scenes"]}:
        raise LockError(f"there is no scene {scene}")
    if kind not in ("character", "location"):
        raise LockError("kind must be character or location")
    if kind == "character" and not str(name).strip():
        raise LockError("say which character")
    token = " ".join(str(token or "").split())
    if len(token) > TOKEN_MAX:
        raise LockError(f"a costume description is at most {TOKEN_MAX} characters")
    entry: dict = {}
    if token:
        entry["token"] = token
        if kind == "character":
            base = _book_tokens(pdir).get(str(name).strip().lower())
            if base:
                entry["book_token"] = base        # the description this look was made from (load() drops it when that changes)
    if reference:
        entry["reference"] = check_reference(reference)
    if kind == "location" and token:
        raise LockError("a location is locked by its reference picture only")
    scenes = load(pdir, raw=True)
    sc = scenes.setdefault(scene, {})
    if kind == "character":
        chars = sc.setdefault("characters", {})
        if entry:
            chars[str(name).strip()] = entry
        else:
            chars.pop(str(name).strip(), None)
    elif entry:
        sc["location"] = entry
    else:
        sc.pop("location", None)
    if not sc.get("characters"):
        sc.pop("characters", None)
    if not sc:
        scenes.pop(scene, None)
    _save(pdir, scenes)
    return scenes


def token_overrides(lock: dict, scene: str | None) -> dict[str, str]:
    """{lower-case character name: description} for the characters locked in this scene."""
    if not scene:
        return {}
    return {n.lower(): e["token"] for n, e in (lock.get(scene, {}).get("characters") or {}).items() if e.get("token")}


def reference_for(lock: dict, scene: str | None, character: str | None = None) -> Path | None:
    """The locked picture for a character (or, with character=None, for the place) in this scene, or None."""
    if not scene or scene not in lock:
        return None
    entry = (lock[scene].get("characters") or {}).get(character) if character else lock[scene].get("location")
    if not entry and character:
        entry = next((e for n, e in (lock[scene].get("characters") or {}).items() if n.lower() == character.lower()), None)
    ref = (entry or {}).get("reference")
    if not ref:
        return None
    p = bookkit.ROOT / ref
    return p if p.is_file() else None


def summary(lock: dict, plan: dict | None) -> dict:
    return {"scenes": len(lock), "characters": sum(len(v.get("characters") or {}) for v in lock.values()),
            "locations": sum(1 for v in lock.values() if v.get("location")),
            "orphans": sorted(set(lock) - {s["id"] for s in (plan or {}).get("scenes", [])})}


def shot_context(pdir: Path):
    """A function (chapter, shot_n, n_shots_in_chapter) -> scene id for a book with a plan, else a function that always answers None."""
    plan = ad.load(pdir)
    if not plan or plan.get("stale"):
        return lambda chapter, shot, n: None
    return lambda chapter, shot, n: ad.shot_scene(plan, chapter, shot, n)
