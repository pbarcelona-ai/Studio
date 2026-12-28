"""The timeline editor's cut is the film: its order, lengths, splits, deleted shots, dissolves and volumes (2026-12-28: the
film, the mix and the exports read the shot list only, and Make Full Film replaced the user's cut)."""
from __future__ import annotations

import json
import shutil
import subprocess
import wave

import pytest

import edl
from studio_app import film_assembly
from studio_app import routes_post as rp


def _wav(path, secs, level=8000, rate=48000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(int(level).to_bytes(2, "little", signed=True) * int(secs * rate))


def _shots(pd, scenes):
    (pd / "shots").mkdir(parents=True, exist_ok=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [
        {"id": sc, "shots": [{"n": n, "seconds": s, "type": "MS", "action": "x"} for n, s in shots]} for sc, shots in scenes.items()]}), encoding="utf-8")


@pytest.fixture
def film(tmp_path):
    pd = tmp_path / "film"
    _shots(pd, {"S001": [(1, 3), (2, 2), (3, 4)], "S002": [(1, 5)]})
    (pd / "videos").mkdir()
    for s in ("S001-01", "S001-02", "S001-03", "S002-01"):
        (pd / "videos" / f"{s}.mp4").write_bytes(b"v" * 200)
    return pd


def _film(pd):
    return [(c["path"].stem, c["seconds"], c["trim_in"], c["fade"]) for c in rp._film_cut(pd)]


def test_without_an_edit_the_film_is_the_shot_list(film):
    assert _film(film) == [("S001-01", 3, 0, 0), ("S001-02", 2, 0, 0), ("S001-03", 4, 0, 0), ("S002-01", 5, 0, 0)]


def test_every_edit_reaches_the_film(film):
    edl.assemble(film)
    edl.apply(film, "move", {"id": "v0003", "to": 0})
    edl.apply(film, "trim", {"id": "v0001", "seconds": 1.5, "trim_in": 0.5})
    edl.apply(film, "delete", {"id": "v0002"})
    edl.apply(film, "split", {"id": "v0004", "at": 2})
    edl.apply(film, "transition", {"id": "v0003", "kind": "dissolve", "seconds": 0.5})
    assert _film(film) == [("S001-03", 3.5, 0, 0.5), ("S001-01", 1.5, 0.5, 0), ("S002-01", 2, 0, 0), ("S002-01", 3, 2, 0)]
    c = edl.cut(edl.load(film))
    assert sum(s for _n, s, _t, _f in _film(film)) == edl.timeline(c)["total"]                    # as long as the editor says
    slots = rp._rendered_timeline_slots(film)
    assert [(s["shot_id"], s["start"], s["end"]) for s in slots] == [("S001-03", 0, 3.5), ("S001-01", 3.5, 5), ("S002-01", 5, 10)]


def test_the_users_edits_stay_when_the_shot_list_changes_and_new_shots_go_in(film):
    edl.assemble(film)
    edl.apply(film, "delete", {"id": "v0002"})
    edl.apply(film, "trim", {"id": "v0001", "seconds": 1})
    edl.apply(film, "move", {"id": "v0004", "to": 0})
    _shots(film, {"S001": [(1, 9), (2, 2), (3, 6), (4, 7)]})                                    # S002 is gone, S001-04 is new
    (film / "videos" / "S001-04.mp4").write_bytes(b"v" * 200)
    assert _film(film) == [("S001-01", 1, 0, 0), ("S001-03", 6, 0, 0), ("S001-04", 7, 0, 0)]
    before = edl.path(film).read_bytes()
    rp._film_timeline(film)
    assert edl.path(film).read_bytes() == before                                                # looking changes nothing
    edl.update(film)
    edl.update(film)
    c = edl.cut(edl.load(film))
    assert [edl.shot_id(v) for v in c["tracks"]["video"]] == ["S001-01", "S001-03", "S001-04"] and c["edited"]


def test_a_cut_nobody_edited_is_made_again(film):
    edl.assemble(film)
    _shots(film, {"S001": [(2, 2), (1, 3)]})
    assert _film(film) == [("S001-02", 2, 0, 0), ("S001-01", 3, 0, 0)]


def test_an_edit_from_before_this_is_kept(film):
    """Saved without the marks: the order, the length and the missing shot are taken as the user's."""
    d = edl.assemble(film)
    c = d["cuts"]["main"]
    del c["known"]
    vids = c["tracks"]["video"]
    vids[0], vids[1] = vids[1], vids[0]
    vids[0]["seconds"] = 1.2
    vids.pop()
    edl.save(film, d)
    assert _film(film) == [("S001-02", 1.2, 0, 0), ("S001-01", 3, 0, 0), ("S001-03", 4, 0, 0)]


def test_an_old_untouched_edit_does_not_change_the_film(film):
    d = edl.assemble(film)
    del d["cuts"]["main"]["known"]
    edl.save(film, d)
    _shots(film, {"S001": [(1, 3), (2, 6)], "S002": [(1, 5)]})
    import os
    os.utime(edl.path(film), (1, 1))
    assert _film(film) == [("S001-01", 3, 0, 0), ("S001-02", 6, 0, 0), ("S002-01", 5, 0, 0)]


def test_the_volumes_reach_the_mix(film, tmp_path):
    edl.assemble(film)
    _wav(film / "audio" / "score" / "score_master.wav", 14)
    out = tmp_path / "mix.wav"

    def level(at):
        with wave.open(str(out), "rb") as w:
            w.setpos(int(at * 48000))
            return abs(int.from_bytes(w.readframes(1)[:2], "little", signed=True))
    rp._mix_stems_to_wav(film, [], out, score_db=0)
    plain = level(1), level(12)
    assert plain[0] > 7000 and plain[0] == plain[1]
    edl.apply(film, "volume", {"target": "m002", "volume": 0.5})                                # the music of the second scene
    rp._mix_stems_to_wav(film, [], out, score_db=0)
    assert level(1) == plain[0] and abs(level(12) - plain[0] / 2) <= 2
    edl.apply(film, "volume", {"target": "music", "volume": 0})
    rp._mix_stems_to_wav(film, [], out, score_db=0)
    assert level(1) == level(12) == 0


def test_the_frames_of_a_dissolve_and_a_crossfade():
    plan = film_assembly.layout([3.5, 1.5, 2], 0.0, [0.5, 0, 0])
    assert [(p["start"], p["shown"], p["fade"], p["frames"]) for p in plan] == [(0, 84, 0, 96), (84, 36, 12, 36), (120, 48, 0, 48)]
    assert [p["fade"] for p in film_assembly.layout([3.5, 1.5, 2], 1.0, [0.5, 0, 0])] == [0, 12, 18]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_real_film_plays_in_the_order_of_the_cut(film, monkeypatch):
    colours = {"S001-01": "red", "S001-02": "lime", "S001-03": "blue", "S002-01": "white"}
    for sid, c in colours.items():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={c}:s=64x36:r=24:d=6", str(film / "videos" / f"{sid}.mp4")], check=True)
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": film)
    edl.assemble(film)
    edl.apply(film, "move", {"id": "v0003", "to": 0})                                           # blue first
    edl.apply(film, "delete", {"id": "v0002"})                                                  # no green
    edl.apply(film, "trim", {"id": "v0004", "seconds": 1, "trim_in": 1})
    from studio_app.api import Request
    rp._v2_export_make(Request(body={"project": "film", "target": "master_mp4"}))
    out = film / "films" / "master_cut.mp4"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", "fps=2,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    seen = ["".join("RGB"[k] if raw[i + k] > 128 else "." for k in range(3)) for i in range(0, len(raw), 3)]
    assert seen == ["..B"] * 8 + ["R.."] * 6 + ["RGB"] * 2
