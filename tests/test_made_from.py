"""What each keyframe and clip was made from (made_from.py): after a source changes exactly its keyframes and clips are listed,
only the chosen ones are made again, and yours and locked ones never."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

import step_lock
from studio_app import film_items, item_edits, keyframe_store, made_from, routes_post
from studio_app.api import Request, dispatch
from tests.test_film_items import film, get, post as item_post, real, wait  # noqa: F401
from tests.test_film_qa import picture, sound_film  # noqa: F401


def look(ok=True):
    code, out = dispatch("GET", "/api/v2_made_from", Request(query={"project": ["demo"]}, body={}))
    assert (code < 400) is ok, out
    return out


def post(action, ids, ok=True):
    code, out = dispatch("POST", "/api/v2_made_from", Request(query={}, body={"project": "demo", "action": action, "ids": ids}))
    assert (code < 400) is ok, out
    return out


def listed():
    return {x["id"]: x["why"] for x in look()["items"]}


@pytest.fixture()
def drawn(film):  # noqa: F811
    """Two shots: S001-01 with the kite, S001-02 with the set only; both drawn, and a clip of each."""
    pd, calls = film
    kite, meadow = real(pd, "assets/props/kite.png"), real(pd, "assets/sets/meadow.png")
    for f in (kite, meadow):
        picture(f)
    shutil.rmtree(real(pd, "videos/pre_lipsync"))
    for sid, refs in (("S001-01", [kite, meadow]), ("S001-02", [meadow])):
        key = real(pd, f"keyframes/{sid}.png")
        key.parent.mkdir(parents=True, exist_ok=True)
        picture(key)
        keyframe_store.record_render(pd, sid, {"at": "2026-12-28 10:00:00", "model": "m", "seed": 7, "prompt": "p", "references": [str(r) for r in refs],
                                               "roles": [{"image": i, "name": r.stem.title(), "view": ""} for i, r in enumerate(refs, 1)]})
        clip = real(pd, f"videos/{sid}.mp4")
        clip.parent.mkdir(parents=True, exist_ok=True)
        clip.write_bytes(b"clip of " + sid.encode())
        made_from.clip_made(pd, sid, {"engine": "wan2gp", "model_used": "wan2gp:wan22-i2v", "seed_used": 11, "motion_prompt_used": "it flies", "duration": 4.0})
    return pd, calls, kite, meadow


def test_nothing_changed_nothing_listed(drawn):
    assert look()["items"] == []


def test_exactly_the_shots_of_the_changed_prop_are_listed(drawn):
    pd, _, kite, meadow = drawn
    os.utime(kite)                                                      # the same picture with another time is the same picture
    assert listed() == {}
    kite.write_bytes(kite.read_bytes() + b"another")
    assert listed() == {"keyframe:S001-01": ["Kite was made again"], "clip:S001-01": ["its keyframe is out of date"]}
    meadow.write_bytes(meadow.read_bytes() + b"another")
    assert set(listed()) == {"keyframe:S001-01", "clip:S001-01", "keyframe:S001-02", "clip:S001-02"}
    meadow.unlink()
    assert listed()["keyframe:S001-02"] == ["Meadow is not there any more"]


def test_a_clip_is_listed_after_its_keyframe_alone_was_made_again(drawn):
    pd = drawn[0]
    real(pd, "keyframes/S001-02.png").write_bytes(b"another keyframe")
    assert listed() == {"clip:S001-02": ["the keyframe was made again"]}


def test_only_the_chosen_ones_are_made_again(drawn, monkeypatch):
    pd, _, kite, meadow = drawn
    for f in (kite, meadow):
        f.write_bytes(f.read_bytes() + b"another")
    other = {f: f.read_bytes() for f in (real(pd, "keyframes/S001-02.png"), real(pd, "videos/S001-02.mp4"))}
    order = []

    def clip(_r, _slug, sid):
        order.append(sid)
        real(pd, f"videos/{sid}.mp4").write_bytes(b"the second clip")
        return {"engine": "wan2gp", "seed_used": 99, "motion_prompt_used": "again", "duration": 4.0}
    monkeypatch.setattr(routes_post, "_render_clip", clip)
    monkeypatch.setattr(film_items, "_check", lambda *a, **k: None)
    fault = [{"id": "clip:S001-01", "text": "the kite changes its shape"}, {"id": "clip:S001-02", "text": "an older one"}]
    monkeypatch.setattr(made_from.step_reports, "load", lambda _pd: {"19": {"not_made": fault}})
    rec = wait(post("redraw", ["clip:S001-01", "keyframe:S001-01"]))
    assert rec["result"]["wrong"] == [{"id": "clip:S001-01", "why": "the kite changes its shape"}]
    assert rec["status"] == "done", rec
    assert rec["result"]["made"] == ["keyframe:S001-01", "clip:S001-01"] and rec["result"]["failed"] == [] and order == ["S001-01"]
    assert set(listed()) == {"keyframe:S001-02", "clip:S001-02"}
    assert all(f.read_bytes() == b for f, b in other.items())
    was = [json.loads(p.read_text(encoding="utf-8")) for p in film_items._tries_dir(pd, "19").glob("S001-01.*.render.json")]
    assert [w["seed"] for w in was] == [11]                             # the try before kept its own record
    assert made_from.record_of(real(pd, "videos/S001-01.mp4"))["seed"] == 99


def test_yours_and_locked_ones_are_listed_and_never_made_again(drawn):
    pd, _, kite, meadow = drawn
    for f in (kite, meadow):
        f.write_bytes(f.read_bytes() + b"another")
    item_edits.own(pd, "keyframe:S001-01", real(pd, "keyframes/S001-01.png"))
    routes_post._v2_keyframe_lock(Request(query={}, body={"project": "demo", "id": "S001-02", "locked": True}))
    no = {x["id"]: x["no"] for x in look()["items"]}
    assert no["keyframe:S001-01"] == "yours" and no["keyframe:S001-02"] == "locked"
    assert "never" not in post("redraw", ["keyframe:S001-01"], ok=False)["error"] and "yours" in post("redraw", ["keyframe:S001-01"], ok=False)["error"]
    post("redraw", ["keyframe:S001-02"], ok=False)
    step_lock.lock(pd, 19)
    assert {x["no"] for x in look()["items"] if x["step"] == 19} == {"locked"}


def test_kept_as_it_is_until_it_changes_once_more(drawn):
    pd, _, kite, _ = drawn
    kite.write_bytes(kite.read_bytes() + b"another")
    left = post("keep", ["keyframe:S001-01", "clip:S001-01"])
    assert left["items"] == []
    kite.write_bytes(kite.read_bytes() + b"a third")
    assert "keyframe:S001-01" in listed()


def test_a_lip_sync_keeps_the_seed_the_model_and_the_prompt(drawn):
    pd = drawn[0]
    clip = real(pd, "videos/S001-01.mp4")
    clip.write_bytes(b"with another mouth")
    routes_post._lipsync_record(pd, "auto", ["S001-01"], {"S001-01": {"engine": "latentsync"}})
    d = made_from.record_of(clip)
    assert (d["seed"], d["model"], d["prompt"], d["lipsync"]["engine"]) == (11, "wan2gp:wan22-i2v", "it flies", "latentsync")
    assert listed() == {}
    text = {x["label"]: x["text"] for x in get(19, "clip:S001-01")["item"]["made"]}
    assert text["Seed"] == "11" and text["Model"] == "wan2gp:wan22-i2v" and text["Prompt sent"] == "it flies" and "latentsync" in text["Lip-sync"]


def test_older_records_go_by_the_time_of_the_files(drawn):
    pd, _, kite, _ = drawn
    f = real(pd, "keyframes/S001-01.render.json")
    d = json.loads(f.read_text(encoding="utf-8"))
    del d["sources"]
    d["references"] = ["D:\\elsewhere\\demo\\" + made_from._rel(pd, r).replace("/", "\\") for r in d["references"]]      # the film was moved
    f.write_text(json.dumps(d), encoding="utf-8")
    now = time.time()
    for x in (kite, real(pd, "assets/sets/meadow.png")):
        os.utime(x, (now - 100, now - 100))
    os.utime(real(pd, "keyframes/S001-01.png"), (now - 50, now - 50))
    assert listed() == {}
    os.utime(kite, (now, now))
    assert listed()["keyframe:S001-01"] == ["Kite was made again"]


def test_your_own_file_has_no_record_and_a_try_brings_its_own(drawn, monkeypatch):
    pd = drawn[0]
    monkeypatch.setattr(film_items, "_check", lambda *a, **k: None)
    clip = real(pd, "videos/S001-01.mp4")
    it = film_items._get_again("demo", pd, 19, "clip:S001-01")
    kept = film_items._keep_try(pd, it, move=False)
    made_from.clip_made(pd, "S001-01", {"engine": "wan2gp", "seed_used": 12})
    item_post(19, "clip:S001-01", "use", n=1)
    assert made_from.record_of(clip)["seed"] == 11 and made_from.record_of(Path(kept))["seed"] == 11
    film_items._its_record(None, clip)
    assert made_from.record_of(clip) == {}


@pytest.mark.parametrize("body", [{"action": "burn", "ids": ["x"]}, {"action": "redraw", "ids": "x"}, {"action": "redraw", "ids": [{}]}, {"action": "keep"}])
def test_a_wrong_request_is_refused(drawn, body):
    code, _ = dispatch("POST", "/api/v2_made_from", Request(query={}, body={"project": "demo", **body}))
    assert code == 400


def test_the_window():
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("node or jsdom is not installed")
    r = subprocess.run(["node", "madefrom.js"], cwd=js, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    d = json.loads(r.stdout.strip().splitlines()[-1])
    assert d["badge"] == "3 made with old pictures" and d["rows"] == 3 and d["locked"] is True
    assert d["both"] == ["keyframe:S001-01", "clip:S001-01"]            # the clip goes with its keyframe
    assert d["sent"] == [{"project": "demo", "action": "redraw", "ids": ["keyframe:S001-01", "clip:S001-01"]}, {"project": "demo", "action": "keep", "ids": ["keyframe:S001-01"]}]
    assert "2 made again" in d["said"] and "The check found: Clip S001-01: the kite changes its shape" in d["said"] and d["gone"] is True


def colour(png, rgb):
    from PIL import Image
    Image.new("RGB", (32, 18), rgb).save(png)


def test_the_seed_and_the_words_are_those_of_the_try_that_was_kept(tmp_path):
    png = tmp_path / "S001-01.png"
    for n, seed in ((1, 101), (2, 202), (3, 303)):
        colour(png, (n * 60, 20, 20))
        made_from.drawn(png, seed, f"words {n}")
    assert made_from.drawn_with(png) == {"seed": 303, "sent_prompt": "words 3"}
    colour(png, (120, 20, 20))                                         # the second one was the best and is put back
    assert made_from.drawn_with(png) == {"seed": 202, "sent_prompt": "words 2"}
    colour(png, (1, 2, 3))                                             # changed since by something else
    assert made_from.drawn_with(png) == {}


def test_a_new_seed_is_chosen_by_studio_and_known(tmp_path, monkeypatch):
    seen = []

    def model(pick, prompt, out, *, seed, **_k):
        seen.append(seed)
        colour(out, (seed % 255, 9, 9))
        return "pack:x"
    from studio_app import model_add
    monkeypatch.setattr(model_add, "step_render", model)
    monkeypatch.setattr(model_add, "step_app_for", lambda _p: ("x", {}))
    monkeypatch.setattr(routes_post, "_infer_step_default_model", lambda _p: "pack:x")
    png = tmp_path / "S001-01.png"
    for _ in range(2):
        routes_post._render_keyframe_local_or_gemini("a kite", png, engine="local", fresh_seed=True, bypass_cache=True, as_typed=True)
        assert made_from.drawn_with(png)["seed"] == seen[-1] > 0
    assert seen[0] != seen[1]


def test_the_model_of_a_comfyui_clip_is_its_file(tmp_path):
    root = Path(routes_post.ROOT) / "apps"
    assert made_from.app_model(root / "video").startswith("ltx-2.5-22b") and made_from.app_model(root / "video-t2v")
    assert made_from.app_model(tmp_path) == ""


def test_an_older_record_still_names_its_pictures(drawn):
    words = {x["label"]: x["text"] for x in made_from.words(real(drawn[0], "keyframes/S001-01.png"))}
    assert words["Made from"] == "Kite, Meadow" and words["Seed"] == "7"
