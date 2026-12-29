"""The edit decision list (BOOK_TO_SCREEN_BUILD.md Section 6 "Edit", 13; milestone M10): ONE edit, reused for every style.

  projects/books/<book>/edit/edl.json   {"current": "main", "cuts": {"main": CUT, "short": CUT, ...}}
  CUT = {"name", "tracks": {"video": [CLIP], "voice": [ITEM], "music": [ITEM], "effects": [ITEM]}, "volumes": {track: 0-2}, "duck_db": 12}
  CLIP = {"id", "scene", "shot", "seconds", "trim_in", "transition": {"kind": "cut" | "dissolve" | "j-cut" | "l-cut", "seconds"}, "volume"}
  ITEM = {"id", "attach": clip id (voice, effects) or scene id (music), "offset", "seconds", "volume", "ref"}

Three tracks as on the page (video, voice / dialogue, music + effects). Every change goes through this module and is written to the one EDL:
move (reorder), trim, set_volume (clip or track), split, ripple_delete (the rest closes up), snap_to_beats (lengths fitted to the music's
tempo), and alternative cuts (copy_cut, use_cut). timeline() turns a cut into times on the clock (dissolves overlap), which the animatic and
film renders and the page's preview use. The Editor role suggests cuts and pacing fixes as notes the owner accepts in one click (apply_note).
Clips are referred to by scene and shot, never by a file, so the same cut renders in every style.

The film (Steps 21-23) follows the current cut: film_cut() and gains(). A cut the user edited is kept when the shot list
changes (fitted()): new shots go in after the shot before them, shots that are gone go out, the user's order, lengths,
splits, deletions and volumes stay. A cut nobody edited is simply made again from the shot list.
  CUT also has "edited": true once the user (or an accepted note) changed it, and "known": the shots there were then,
  so a shot that is missing from the cut but known was deleted by the user; CLIP "set": true: its length is the user's.
"""
from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable
from pathlib import Path

import film_settings
import shot_list
import sound_design
import step_layout

TRACKS = ("video", "voice", "music", "effects")
TRANSITION_KINDS = ("cut", "dissolve", "j-cut", "l-cut")
MIN_CLIP = 0.5
WORDS_PER_SECOND = 2.6
VOLUMES = {"video": 1.0, "voice": 1.0, "music": 0.35, "effects": 0.6}      # a new cut's; the film's mix is made to these
DUCK_DB = 12.0
Ask = Callable[[str, str | list[str], str, Callable[[dict], None]], dict]


class EditError(ValueError):
    """An edit cannot be made as asked; the message says why."""


def path(pdir: Path) -> Path:
    return pdir / "edit" / "edl.json"


def load(pdir: Path) -> dict:
    try:
        d = json.loads(path(pdir).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("cuts") else {}
    except (OSError, ValueError):
        return {}


def save(pdir: Path, d: dict) -> None:
    path(pdir).parent.mkdir(parents=True, exist_ok=True)
    tmp = path(pdir).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path(pdir))


def cut(d: dict, name: str = "") -> dict:
    name = name or d.get("current", "main")
    if name not in d.get("cuts", {}):
        raise EditError(f"no cut called {name!r}")
    return d["cuts"][name]


# ---------------------------------------------------------------------------------------------- the first assembly
def assemble(pdir: Path) -> dict:
    """A new edit from the shot list (build), saved: any earlier edit is replaced."""
    d = build(pdir)
    save(pdir, d)
    return d


def no_music(pdir: Path) -> bool:
    """The film has no music: the user said so (Make Full Film, or a silent track in Step 17), or its last mix was made
    without. What nobody chose is not a no."""
    pdir = step_layout.project_path(pdir)

    def read(name: str) -> dict:
        try:
            d = json.loads((pdir / name).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    if film_settings.set_by(pdir, "make_film.music") == "user" and str(film_settings.value(pdir, "make_film.music") or "none") == "none":
        return True
    score, mix = read("sound_design_v2.json").get("score"), read("postprod_v2.json").get("mix")
    if isinstance(score, dict) and (str(score.get("mood") or "").strip().lower() in ("none", "silent")
                                    or str(score.get("prompt") or "").lower().startswith("silent")):
        return True
    return isinstance(mix, dict) and mix.get("score") is False


def build(pdir: Path) -> dict:
    """The Editor's assembly from the approved shot list and sound plan: every shot in order, its lines on the voice track, a music cue per
    span of scenes, the effects of each shot."""
    sl = shot_list.load(pdir)
    if not sl.get("scenes"):
        raise EditError("There is no shot list yet.")
    plan = sound_design.load(pdir)
    video, voice, music, effects = [], [], [], []
    row = 0
    for sc in sl["scenes"]:
        for s in sc["shots"]:
            row += 1
            cid = f"v{row:04d}"
            words = sum(len(x["text"].split()) for x in plan.get("lines", []) if x["scene"] == sc["id"] and x["shot"] == s["n"])
            secs = max(float(s["seconds"]), round(words / WORDS_PER_SECOND + 0.6, 1)) if words else float(s["seconds"])
            raw_tr = str(s.get("transition") or "cut").strip().lower()
            if raw_tr in ("dissolve", "fade in", "fade out"):
                tr, tr_s = "dissolve", 0.8
            elif raw_tr in ("j-cut", "l-cut"):
                tr, tr_s = raw_tr, 0.6
            else:
                tr, tr_s = "cut", 0.0
            video.append({"id": cid, "scene": sc["id"], "shot": s["n"], "row": row, "seconds": round(secs, 2), "trim_in": 0.0,
                          "transition": {"kind": tr, "seconds": tr_s}, "volume": 1.0})
            if words:
                voice.append({"id": f"a{row:04d}", "attach": cid, "offset": 0.2, "seconds": round(words / WORDS_PER_SECOND, 2), "volume": 1.0, "ref": row})
            fx = next((e for e in plan.get("effects", {}).get(sc["id"], []) if e["n"] == s["n"]), None)
            if fx:
                effects.append({"id": f"e{row:04d}", "attach": cid, "offset": 0.0, "seconds": round(secs, 2), "volume": 1.0, "ref": row, "text": fx["sfx"]})
    order = [sc["id"] for sc in sl["scenes"]]
    for i, sc in enumerate([] if no_music(pdir) else sl["scenes"], 1):      # no bars of music in the timeline of a film without
        cue = sound_design.cue_for(plan, sc["id"], order) if plan.get("cues") else None
        music.append({"id": f"m{i:03d}", "attach": sc["id"], "offset": 0.0, "seconds": None, "volume": 1.0, "ref": i,
                      "tempo_bpm": float(cue["tempo_bpm"]) if cue else None, "text": cue["prompt"] if cue else ""})
    main = {"name": "main", "tracks": {"video": video, "voice": voice, "music": music, "effects": effects},
            "volumes": dict(VOLUMES), "duck_db": DUCK_DB, "known": [shot_id(v) for v in video]}
    return {"current": "main", "cuts": {"main": main}}


# ---------------------------------------------------------------------------------------------- the user's cut and the film
def shot_id(v: dict) -> str:
    """A clip's shot as the clips and keyframes are named: S001-02."""
    return f"{v['scene']}-{int(v['shot']):02d}".upper()


def _changed_at(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _adopt(c: dict, new: dict, current: bool) -> None:
    """A cut saved before edits were marked: what differs from a fresh assembly is the user's. `current`: the shot list
    and the sound plan have not changed since it was saved, so a different length or a missing shot was the user's too."""
    vids = c["tracks"]["video"]
    fresh = {shot_id(v): v for v in new["tracks"]["video"]}
    present = [shot_id(v) for v in vids]
    for v in vids:
        f = fresh.get(shot_id(v))
        if v.get("trim_in") or present.count(shot_id(v)) > 1 or (current and f and abs(f["seconds"] - v["seconds"]) > 0.01):
            v["set"] = True
    c["known"] = list(fresh) if current else sorted(set(present))
    order = [s for s in fresh if s in present]
    kept = [s for i, s in enumerate(present) if s in fresh and s not in present[:i]]
    c["edited"] = bool(any(v.get("set") for v in vids) or kept != order or (current and set(fresh) - set(present))
                       or c.get("volumes", VOLUMES) != VOLUMES or float(c.get("duck_db", DUCK_DB)) != DUCK_DB
                       or any(float(x.get("volume", 1.0)) != 1.0 for t in TRACKS for x in c["tracks"][t])
                       or (current and any(v["transition"] != fresh[shot_id(v)]["transition"] for v in vids if shot_id(v) in fresh)))


def _fit(c: dict, new: dict) -> dict:
    """The cut on today's shot list: the user's edits kept, or, when there are none, a fresh assembly."""
    if not c.get("edited"):
        return {**copy.deepcopy(new), "name": c.get("name", "main")}
    c = copy.deepcopy(c)
    fresh = new["tracks"]["video"]
    by = {shot_id(v): v for v in fresh}
    vids = [v for v in c["tracks"]["video"] if shot_id(v) in by]
    known, there, before = set(c.get("known") or []), {shot_id(v) for v in vids}, ""
    attached: dict[str, str] = {}                              # a fresh clip's id -> the id it has in this cut
    for f in fresh:
        sid = shot_id(f)
        if sid not in there and sid not in known:              # a shot made since: after the shot before it
            at = max((i + 1 for i, v in enumerate(vids) if shot_id(v) == before), default=0)
            ids, cid, n = {v["id"] for v in vids}, f["id"], 2
            while cid in ids:
                cid, n = f"{f['id']}n{n}", n + 1
            vids.insert(at, {**copy.deepcopy(f), "id": cid})
            there.add(sid)
        if sid in there:
            before = sid
    for v in vids:
        f = by[shot_id(v)]
        v["row"] = f["row"]
        attached.setdefault(f["id"], v["id"])                  # the first part of a split shot has its line
        if not v.get("set"):
            v["seconds"] = f["seconds"]
    c["tracks"]["video"] = vids
    for tr in ("voice", "effects"):
        old = {x["attach"]: x for x in c["tracks"][tr]}
        c["tracks"][tr] = [{**x, "attach": attached[x["attach"]],
                            **{k: old[attached[x["attach"]]][k] for k in ("volume", "offset") if attached[x["attach"]] in old}}
                           for x in new["tracks"][tr] if x["attach"] in attached]
    whole = [m for m in c["tracks"]["music"] if m.get("whole")]
    if not whole and not new["tracks"]["music"] and c["tracks"]["music"]:
        c["music_was"] = c["tracks"]["music"]                  # switched off: the volumes the user set come back with it
    was = {m["attach"]: m for m in c["tracks"]["music"] or c.get("music_was") or []}
    c["tracks"]["music"] = whole or [{**m, **{k: was[m["attach"]][k] for k in ("volume", "offset") if m["attach"] in was}}
                                     for m in new["tracks"]["music"]]
    c["known"] = sorted(known | set(by))
    return c


def fitted(pdir: Path, lengths: dict[str, float] | None = None) -> dict:
    """The saved edit on today's shot list, not saved. `lengths`: seconds per shot as the film shows them (a shot is at
    least as long as its recorded lines); a clip whose length the user set keeps the user's."""
    new = build(pdir)["cuts"]["main"]
    for v in new["tracks"]["video"]:
        if lengths and shot_id(v) in lengths:
            v["seconds"] = round(float(lengths[shot_id(v)]), 3)
    d = load(pdir)
    if not d:
        return {"current": "main", "cuts": {"main": new}}
    unmarked = [c for c in d["cuts"].values() if "known" not in c]
    if unmarked:
        plain = build(pdir)["cuts"]["main"]
        current = _changed_at(path(pdir)) >= max(_changed_at(shot_list.path(pdir)), _changed_at(sound_design.path(pdir)))
        for c in unmarked:
            _adopt(c, plain, current)
    score = next((m for c in d["cuts"].values() for m in c["tracks"]["music"] if m.get("whole")), None)
    out = {**d, "cuts": {n: _fit(c, new) for n, c in d["cuts"].items()}}
    if score:                                                  # an uploaded score stays under every cut
        for c in out["cuts"].values():
            c["tracks"]["music"] = [copy.deepcopy(next((m for m in c["tracks"]["music"] if m.get("whole")), score))]
    return out


def update(pdir: Path, lengths: dict[str, float] | None = None) -> dict:
    """The edit made ready for today's shot list and saved: the user's edits stay."""
    d = fitted(pdir, lengths)
    save(pdir, d)
    return d


def film_cut(pdir: Path, lengths: dict[str, float]) -> list[dict] | None:
    """The current cut for the film: [{"shot", "seconds", "trim_in", "fade"}] in its order (fade: seconds this clip is
    dissolved into the next). None when there is no edit yet: the film is the shot list in order."""
    d = load(pdir)
    if not d:
        return None
    c = cut(fitted(pdir, lengths))
    return [{"shot": shot_id(v), "seconds": float(v["seconds"]), "trim_in": float(v.get("trim_in") or 0.0),
             "fade": float(v["transition"].get("seconds") or 0.0) if v["transition"]["kind"] == "dissolve" else 0.0}
            for v in c["tracks"]["video"]]


def gains(pdir: Path) -> dict:
    """The cut's volumes for the film's mix, 1 = as Step 22 sets it: {"voice", "effects", "video": {shot: gain}, "music": {scene: gain},
    "duck_db"}. Empty when nobody changed a volume."""
    d = load(pdir)
    if not d:
        return {}
    c = cut(fitted(pdir))
    if not c.get("edited"):
        return {}
    vol = {t: float(c["volumes"].get(t, VOLUMES[t])) / VOLUMES[t] for t in TRACKS}
    shot = {v["id"]: shot_id(v) for v in c["tracks"]["video"]}
    out: dict = {t: {shot[x["attach"]]: vol[t] * float(x.get("volume", 1.0)) for x in c["tracks"][t] if x["attach"] in shot}
                 for t in ("voice", "effects")}
    for t in ("voice", "effects"):                             # a shot with no item of its own follows its track
        for sid in shot.values():
            out[t].setdefault(sid, vol[t])
    out["video"] = {}
    for v in c["tracks"]["video"]:
        out["video"].setdefault(shot_id(v), vol["video"] * float(v.get("volume", 1.0)))
    scenes = {v["scene"] for v in c["tracks"]["video"]}
    out["music"] = {}
    for m in c["tracks"]["music"]:
        for sc in scenes if m.get("whole") else [m["attach"]]:
            out["music"][sc] = vol["music"] * float(m.get("volume", 1.0))
    db = float(c.get("duck_db", DUCK_DB))
    if db != DUCK_DB:
        out["duck_db"] = db
    same = all(abs(g - 1.0) < 1e-6 for t in (*TRACKS,) for g in out[t].values())
    return {} if same and "duck_db" not in out else out


# ---------------------------------------------------------------------------------------------- the clock
def timeline(c: dict) -> dict:
    """Start times: clips one after another (a dissolve overlaps the next clip by its length; j-cut leads the next clip's audio before the
    visual cut; l-cut extends the outgoing clip's audio past the visual cut); music spans its scene."""
    t, clips = 0.0, []
    vids = c["tracks"]["video"]
    for i, v in enumerate(vids):
        clips.append({**v, "start": round(t, 3), "end": round(t + v["seconds"], 3)})
        overlap = v["transition"]["seconds"] if v["transition"]["kind"] == "dissolve" and i < len(vids) - 1 else 0.0
        t += v["seconds"] - overlap
    total = clips[-1]["end"] if clips else 0.0
    at = {x["id"]: x for x in clips}
    audio_lead: dict[str, float] = {}
    audio_trail: dict[str, float] = {}
    for i, v in enumerate(clips):
        kind = v["transition"]["kind"]
        sec = float(v["transition"].get("seconds") or 0.0)
        if kind == "j-cut" and i + 1 < len(clips) and sec > 0:
            nxt = clips[i + 1]
            audio_lead[nxt["id"]] = min(sec, v["seconds"] * 0.5)
        elif kind == "l-cut" and i + 1 < len(clips) and sec > 0:
            nxt = clips[i + 1]
            audio_trail[v["id"]] = min(sec, nxt["seconds"] * 0.5)
    out: dict = {"video": clips, "total": round(total, 3)}
    for tr in ("voice", "effects"):
        items = []
        for a in c["tracks"][tr]:
            if a["attach"] not in at:
                continue
            clip = at[a["attach"]]
            lead = audio_lead.get(clip["id"], 0.0)
            trail = audio_trail.get(clip["id"], 0.0)
            start = max(0.0, clip["start"] + a["offset"] - lead)
            end = min(total, start + a["seconds"] + trail) if total > 0 else start + a["seconds"] + trail
            items.append({**a, "start": round(start, 3), "end": round(max(start, end), 3)})
        out[tr] = items
    scenes: dict[str, list[dict]] = {}
    for x in clips:
        scenes.setdefault(x["scene"], []).append(x)
    music: list[dict] = []
    out["music"] = music
    for m in c["tracks"]["music"]:
        if m.get("whole"):                                   # an uploaded score: under the whole film
            music.append({**m, "start": 0.0, "end": round(total, 3)})
            continue
        span = scenes.get(m["attach"])
        if span:
            s0, s1 = min(x["start"] for x in span), max(x["end"] for x in span)
            music.append({**m, "start": round(s0 + m["offset"], 3), "end": round(min(s1, s0 + m["offset"] + (m["seconds"] or s1 - s0)), 3)})
    return out


# ---------------------------------------------------------------------------------------------- edits
def _clip(c: dict, cid: str) -> tuple[int, dict]:
    for i, v in enumerate(c["tracks"]["video"]):
        if v["id"] == cid:
            return i, v
    raise EditError(f"no clip {cid}")


def _item(c: dict, iid: str) -> tuple[str, dict]:
    for tr in TRACKS:
        for x in c["tracks"][tr]:
            if x["id"] == iid:
                return tr, x
    raise EditError(f"nothing called {iid}")


def move(c: dict, cid: str, to: int) -> None:
    """Reorder a video clip (its voice and effects go with it)."""
    i, v = _clip(c, cid)
    vids = c["tracks"]["video"]
    if not 0 <= to < len(vids):
        raise EditError("no such position")
    vids.insert(to, vids.pop(i))


def trim(c: dict, iid: str, seconds: float, trim_in: float | None = None) -> None:
    tr, x = _item(c, iid)
    if not math.isfinite(seconds) or seconds < MIN_CLIP or seconds > 600:
        raise EditError(f"a clip is {MIN_CLIP}-600 seconds long")
    x["seconds"] = round(float(seconds), 3)
    if tr == "video":
        x["set"] = True
    if trim_in is not None:
        if not 0 <= trim_in <= 600:
            raise EditError("trim_in is seconds from the start of the source")
        x["trim_in"] = round(float(trim_in), 3)


def set_volume(c: dict, target: str, volume: float) -> None:
    """A clip's or a whole track's volume (0 = silent, 1 = as made, up to 2)."""
    if not math.isfinite(volume) or not 0 <= volume <= 2:
        raise EditError("volume is 0-2")
    if target in TRACKS:
        c["volumes"][target] = round(float(volume), 3)
    else:
        _item(c, target)[1]["volume"] = round(float(volume), 3)


def split(c: dict, cid: str, at: float) -> str:
    """Split a clip at `at` seconds into two (the second gets a new id; voice and effects stay on the first)."""
    i, v = _clip(c, cid)
    if not MIN_CLIP <= at <= v["seconds"] - MIN_CLIP:
        raise EditError(f"split at least {MIN_CLIP} s from either end")
    v["set"] = True
    ids = {x["id"] for x in c["tracks"]["video"]}
    n = 2
    while f"{cid}-{n}" in ids:
        n += 1
    second = {**copy.deepcopy(v), "id": f"{cid}-{n}", "seconds": round(v["seconds"] - at, 3), "trim_in": round(v["trim_in"] + at, 3)}
    v["seconds"] = round(at, 3)
    v["transition"] = {"kind": "cut", "seconds": 0.0}
    c["tracks"]["video"].insert(i + 1, second)
    return second["id"]


def ripple_delete(c: dict, cid: str) -> None:
    """Delete a clip and close the gap (its voice and effects go with it)."""
    i, _ = _clip(c, cid)
    if len(c["tracks"]["video"]) == 1:
        raise EditError("a cut keeps at least one clip")
    c["tracks"]["video"].pop(i)
    for tr in ("voice", "effects"):
        c["tracks"][tr] = [x for x in c["tracks"][tr] if x["attach"] != cid]


def snap_to_beats(c: dict, scene: str = "") -> int:
    """Fit clip lengths to whole beats of their scene's music (tempo from the Composer's cue). Returns how many clips changed."""
    tempo = {m["attach"]: m.get("tempo_bpm") for m in c["tracks"]["music"]}
    score = next((m["tempo_bpm"] for m in c["tracks"]["music"] if m.get("whole") and m.get("tempo_bpm")), None)
    n = 0
    for v in c["tracks"]["video"]:
        bpm = score or tempo.get(v["scene"])
        if not bpm or (scene and v["scene"] != scene):
            continue
        beat = 60.0 / float(bpm)
        beats = max(1, round(v["seconds"] / beat))
        new = round(max(MIN_CLIP, beats * beat), 3)
        if abs(new - v["seconds"]) > 1e-6:
            v["seconds"], v["set"], n = new, True, n + 1
    return n


def set_transition(c: dict, cid: str, kind: str, seconds: float = 0.8) -> None:
    if kind not in TRANSITION_KINDS:
        raise EditError("a transition is cut, dissolve, j-cut or l-cut")
    if not math.isfinite(seconds) or seconds < 0 or seconds > 10:
        raise EditError("transition length is 0-10 seconds")
    _, v = _clip(c, cid)
    v["transition"] = {"kind": kind, "seconds": round(float(seconds), 3) if kind != "cut" else 0.0}


def copy_cut(d: dict, name: str, src: str = "") -> dict:
    """An alternative cut: a copy of a cut (default: the current one) under a new name, made the current one."""
    if not name or len(name) > 40 or not all(ch.isalnum() or ch in " _-" for ch in name):
        raise EditError("a cut's name is 1-40 letters, digits, spaces, - or _")
    if name in d["cuts"]:
        raise EditError(f"there is already a cut called {name!r}")
    d["cuts"][name] = {**copy.deepcopy(cut(d, src)), "name": name}
    d["current"] = name
    return d["cuts"][name]


def use_cut(d: dict, name: str) -> None:
    cut(d, name)
    d["current"] = name


def apply(pdir: Path, op: str, args: dict, lengths: dict[str, float] | None = None) -> dict:
    """One edit on the current cut, written to the EDL. Returns the EDL."""
    d = fitted(pdir, lengths)
    if op == "copy_cut":
        copy_cut(d, str(args.get("name", "")), str(args.get("from", "")))
    elif op == "use_cut":
        use_cut(d, str(args.get("name", "")))
    else:
        c = cut(d)
        try:
            if op == "move":
                move(c, str(args["id"]), int(args["to"]))
            elif op == "trim":
                trim(c, str(args["id"]), float(args["seconds"]), float(args["trim_in"]) if args.get("trim_in") is not None else None)
            elif op == "volume":
                set_volume(c, str(args["target"]), float(args["volume"]))
            elif op == "split":
                split(c, str(args["id"]), float(args["at"]))
            elif op == "delete":
                ripple_delete(c, str(args["id"]))
            elif op == "snap":
                snap_to_beats(c, str(args.get("scene", "")))
            elif op == "transition":
                set_transition(c, str(args["id"]), str(args["kind"]), float(args.get("seconds", 0.8)))
            elif op == "duck":
                db = float(args["db"])
                if not 0 <= db <= 30:
                    raise EditError("ducking is 0-30 dB")
                c["duck_db"] = db
            else:
                raise EditError(f"unknown edit {op!r}")
        except (KeyError, TypeError) as e:
            raise EditError(f"the {op} edit needs {e}") from None
        c["edited"] = True
    save(pdir, d)
    return d


# ---------------------------------------------------------------------------------------------- the Editor's notes
def check_notes(d) -> None:
    if not isinstance(d, dict) or not isinstance(d.get("notes"), list):
        raise ValueError('reply with {"notes": [{"op": "trim", "id": "v0003", "seconds": 3.2, "why": "..."}]}')
    for n in d["notes"]:
        if not isinstance(n, dict) or n.get("op") not in ("trim", "delete", "move", "transition") or not str(n.get("why", "")).strip():
            raise ValueError("every note has an op (trim, delete, move or transition), its id, its values and why")


def suggest(pdir: Path, ask: Ask, target_seconds: float | None = None) -> list[dict]:
    """The Editor's suggestions for the current cut, kept in edit/notes.json until accepted or dismissed."""
    d = load(pdir) or assemble(pdir)
    tl = timeline(cut(d))
    listing = "\n".join(f"{v['id']} {v['scene']} shot {v['shot']}: {v['seconds']} s, {v['transition']['kind']}" for v in tl["video"])
    r = ask(f"You are cutting this film. Its runtime is {tl['total']:.0f} s" + (f", the target is {target_seconds:.0f} s" if target_seconds else "")
            + ". Suggest cuts and pacing fixes: trim a clip (new seconds), delete a clip, move a clip (to a 0-based position), or a transition "
            '(cut, dissolve, j-cut or l-cut), each with why. Reply as JSON: {"notes": [{"op": "trim", "id": "v0003", "seconds": 3.2, "why": "..."}]}\n\n' + listing,
            "editor", "edit: suggestions", check_notes)
    notes = [{**n, "nid": f"n{i + 1}"} for i, n in enumerate(r["notes"])]
    (path(pdir).parent / "notes.json").write_text(json.dumps(notes, indent=1, ensure_ascii=False), encoding="utf-8")
    return notes


def notes(pdir: Path) -> list[dict]:
    try:
        return json.loads((path(pdir).parent / "notes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def apply_note(pdir: Path, nid: str, accept: bool = True) -> dict:
    ns = notes(pdir)
    n = next((x for x in ns if x["nid"] == nid), None)
    if n is None:
        raise EditError("no such note")
    d = load(pdir)
    if accept:
        args = {"trim": {"id": n.get("id"), "seconds": n.get("seconds")}, "delete": {"id": n.get("id")}, "move": {"id": n.get("id"), "to": n.get("to")},
                "transition": {"id": n.get("id"), "kind": n.get("kind", "dissolve")}}[n["op"]]
        d = apply(pdir, {"trim": "trim", "delete": "delete", "move": "move", "transition": "transition"}[n["op"]], args)
    (path(pdir).parent / "notes.json").write_text(json.dumps([x for x in ns if x["nid"] != nid], indent=1, ensure_ascii=False), encoding="utf-8")
    return d


def fake_ask() -> Ask:
    def ask(prompt: str, roles, step: str, validate: Callable[[dict], None]) -> dict:
        first = next((ln.split()[0] for ln in prompt.split("\n") if ln.startswith("v0")), "v0001")
        d = {"notes": [{"op": "trim", "id": first, "seconds": 2.5, "why": "get into the scene faster"}]}
        validate(d)
        return d
    return ask


def srt(c: dict, pdir: Path) -> str:
    """Subtitles from the voice track's lines (the sound plan's words, on the clock of this cut)."""
    plan = sound_design.load(pdir)
    by_row: dict[int, list[str]] = {}
    sl = shot_list.load(pdir)
    row = 0
    for sc in sl.get("scenes", []):
        for s in sc["shots"]:
            row += 1
            by_row[row] = [x["text"] for x in plan.get("lines", []) if x["scene"] == sc["id"] and x["shot"] == s["n"]]
    out, k = [], 0
    for a in timeline(c)["voice"]:
        text = " ".join(by_row.get(int(a["ref"]), []))
        if not text:
            continue
        k += 1
        out.append(f"{k}\n{_t(a['start'])} --> {_t(a['end'])}\n{text}\n")
    return "\n".join(out)


def _t(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
