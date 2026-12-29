"""The pop-up of Make Full Film (film_items.py): every field and every button, through the Studio's real routes on a small
film; only the models are stand-ins. What the user writes stays theirs, tries are kept, and an item is accepted as it is now."""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import pytest

import step_layout
import step_lock
import step_reports as sr
from studio_app import autopilot_run, film_items, film_run, item_edits, render_jobs, routes_post
from studio_app.api import Request, dispatch
from tests.test_autopilot_run import tone
from tests.test_film_qa import SHOTS, picture, put, sound_film  # noqa: F401


REAL_PAINT = routes_post._render_keyframe_local_or_gemini


def get(step, ident=""):
    code, out = dispatch("GET", "/api/v2_film_item", Request(query={"project": ["demo"], "step": [str(step)], "id": [ident]}, body={}))
    assert code == 200, out
    return out


def post(step, ident, action, ok=True, **more):
    code, out = dispatch("POST", "/api/v2_film_item", Request(query={}, body={"project": "demo", "step": step, "id": ident, "action": action, **more}))
    assert (code < 400) is ok, out
    return out


def wait(out):
    for _ in range(600):
        rec = render_jobs.get_render_job(out["job_id"])
        if rec["status"] not in ("queued", "running"):
            return rec
        time.sleep(0.05)
    raise AssertionError("the job did not end")


def field(item, name):
    return next(f for f in item["fields"] if f["name"] == name)


@pytest.fixture()
def film(sound_film, monkeypatch):  # noqa: F811
    pd = sound_film
    put(pd / "props_backdrops.json", {"extracted": True, "items": [{"id": "kite", "name": "Kite", "kind": "prop", "prompt": "a yellow kite", "image": "assets/props/kite.png", "scenes": ["S001"]}]})
    import character_tokens
    character_tokens.save_character({"series": "demo", "name": "Tommy", "description": "a 9-year-old boy with freckles, red shirt"})
    for k in sr.KEYS:
        sr.finish(pd, k, "passed", finished=True, not_made=[], warnings=[], products=[])
    drawn = []

    def paint(prompt, out_png, *a, **k):
        neg = item_edits.of_picture(Path(out_png)).get("avoid", "")
        drawn.append({"file": Path(out_png).name, "prompt": prompt, "avoid": neg, "model": routes_post._infer_step_default_model(Path(out_png)), "refs": k.get("ref_images"), "fresh": k.get("fresh_seed")})
        picture(Path(out_png))
        return "stand-in"
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", paint)
    monkeypatch.setattr(autopilot_run, "pick_engines", lambda *a, **k: {"voice": "kokoro", "score": "ace_step", "foley": "mmaudio_video"})
    monkeypatch.setattr("run_gemini_omni.get_gemini_api_key", lambda *a, **k: "")      # the voice engine does not depend on the keys of this computer
    monkeypatch.setattr(autopilot_run, "_free_gpu", lambda: None)
    return pd, drawn


def real(pd, rel):
    return Path(os.fspath(step_layout.project_path(pd) / rel))


ITEMS = [(10, "prop:Kite"), (12, "view:Tommy/default/front"), (13, "set:Meadow"), (16, "line:S001-01"), (17, "score"), (17, "foley"),
         (18, "keyframe:S001-02"), (19, "clip:S001-02")]
EDIT = {"prop": {"name": "Red Kite", "prompt": "a red kite", "avoid": "tails"}, "view": {"description": "a boy of 9 with freckles, green shirt", "prompt": "the boy from the front", "avoid": "hats"},
        "set": {"description": "a narrow meadow", "lighting": "dusk", "avoid": "cars"}, "line": {"text": "Look, Judah!", "note": "loud", "speed": "1.2", "kokoro_voice": "am_adam"},
        "score": {"prompt": "slow piano"}, "foley": {"prompt": "wind"}, "keyframe": {"prompt": "a kite over a hill", "avoid": "birds", "model": "comfyui"},
        "clip": {"prompt": "the kite climbs slowly", "avoid": "cuts", "model": "local_animatic"}}


@pytest.mark.parametrize(("step", "ident"), ITEMS)
def test_every_field_is_saved_as_the_users_and_the_text_before_is_kept(film, step, ident):
    pd, _ = film
    kind = ident.partition(":")[0]
    was = {f["name"]: f["value"] for f in get(step, ident)["item"]["fields"]}
    assert set(EDIT[kind]) <= set(was)
    out = post(step, ident, "save", values=EDIT[kind], note="it was wrong")
    item = out["item"]
    assert item["id"] == ("prop:Red Kite" if kind == "prop" else ident) and item["note"] == "it was wrong"
    for k, v in EDIT[kind].items():
        f = field(item, k)
        assert (f["value"], f["yours"], f["before"]) == (v, True, was[k]), k
    assert get(step, item["id"])["item"]["fields"] == item["fields"]                       # and it is there the next time


def test_every_item_of_the_plan_has_its_pictures_sound_and_words(film):
    for step, ident in ITEMS:
        it = get(step, ident)["item"]
        assert it["fields"], ident
        assert it["media"] == {16: "audio", 17: "audio", 19: "video"}.get(step, "picture")
        if step != 17:
            assert it["now"].startswith("/file/demo/"), ident


def test_the_user_can_open_any_step(film):
    for step in range(1, 24):
        out = get(step)
        assert out["title"] and (out["item"] or not out["items"])


@pytest.mark.parametrize(("step", "ident", "name"), [(10, "prop:Kite", "kite"), (12, "view:Tommy/default/front", "tommy_front"), (13, "set:Meadow", "meadow"), (18, "keyframe:S001-02", "S001-02")])
def test_a_try_draws_only_that_item_with_the_users_words_and_keeps_the_one_before(film, step, ident, name):
    pd, drawn = film
    before = film_items.file_of(pd, film_items._items("demo", pd, step)[1][ident])
    old = before.read_bytes()
    rec = wait(post(step, ident, "try", values={"avoid": "a black bird"}))
    assert rec["status"] == "done", rec.get("error")
    assert {d["file"].split(".")[0] for d in drawn} == {name} and all(d["avoid"] == "a black bird" for d in drawn) and drawn[0]["fresh"]
    item = get(step, ident)["item"]
    assert len(item["tries"]) == 1 and before.read_bytes() != old
    kept = film_items.tries(pd, film_items._items("demo", pd, step)[1][ident])[0]
    assert kept.read_bytes() == old
    assert not any(p.get("n") for p in item["problems"])                                    # not one of the two redos
    out = post(step, ident, "use", n=1)                                                    # the earlier one back
    assert before.read_bytes() == old and len(out["item"]["tries"]) == 2


def test_the_items_own_model_draws_it_and_no_other(film):
    pd, drawn = film
    post(10, "prop:Kite", "save", values={"model": "comfyui"})
    assert routes_post._infer_step_default_model(real(pd, "assets/props/kite.png")) == "comfyui"
    assert routes_post._infer_step_default_model(real(pd, "assets/props/other.png")) != "comfyui"


def test_a_try_that_fails_puts_back_what_was_there(film, monkeypatch):
    pd, _ = film
    f = real(pd, "keyframes/S001-02.png")
    old = f.read_bytes()

    def no(*a, **k):
        raise RuntimeError("no GPU")
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", no)
    rec = wait(post(18, "keyframe:S001-02", "try"))
    assert rec["status"] == "error" and f.read_bytes() == old and get(18, "keyframe:S001-02")["item"]["tries"] == []
    assert any("was not made" in r["text"] for r in sr.read_log(pd)["rows"])


def fault(pd, sid="S001-02"):
    picture(pd / "keyframes" / f"{sid}.png", (300, 300))
    autopilot_run.check_step("demo", 18, {})
    return get(18)


def test_the_item_with_the_error_comes_first_and_is_accepted_until_it_changes(film):
    pd, _ = film
    out = fault(pd)
    assert out["state"] == "error" and out["item"]["id"] == "keyframe:S001-02" and out["items"][0]["problem"]
    p = out["item"]["problems"][0]
    assert p["expected"] and "300 x 300" in p["received"]
    out = post(18, "keyframe:S001-02", "accept", reason="a square is fine", note="a square is fine")
    assert out["item"]["note"] == "a square is fine"
    assert out["state"] == "accepted" and out["item"]["problems"][0]["accepted"]
    autopilot_run.check_step("demo", 18, {})
    assert get(18)["state"] == "accepted"                                                   # remembered
    picture(pd / "keyframes" / "S001-02.png", (310, 310))                                   # another picture
    autopilot_run.check_step("demo", 18, {})
    assert get(18)["state"] == "error"


def test_one_of_two_faults_is_accepted_and_the_other_still_waits(film):
    pd, _ = film
    picture(pd / "keyframes" / "S001-01.png", (300, 300))
    fault(pd)
    assert post(18, "keyframe:S001-01", "accept")["state"] == "error"
    assert [i["id"] for i in get(18)["items"] if i["problem"]] == ["keyframe:S001-02"]
    assert post(18, "keyframe:S001-02", "accept")["state"] == "accepted"
    post(18, "keyframe:S001-02", "accept", ok=False)


def test_your_own_file_takes_its_place_and_is_accepted(film):
    pd, _ = film
    picture(real(pd, "mine.png"), (200, 200))
    data = base64.b64encode(real(pd, "mine.png").read_bytes()).decode()
    out = post(18, "keyframe:S001-02", "upload", data=data, name="mine.png")
    assert out["state"] == "accepted" and len(out["item"]["tries"]) == 1
    wav = base64.b64encode(tone(3.0)).decode()
    assert post(16, "line:S001-01", "upload", data=wav, name="me.wav")["item"]["now"]
    assert real(pd, "audio/dialogue/S001-01.wav").read_bytes() == tone(3.0)
    old = real(pd, "keyframes/S001-01.png").read_bytes()
    post(18, "keyframe:S001-01", "upload", ok=False, data=base64.b64encode(b"not a picture" * 20).decode(), name="x.png")
    assert real(pd, "keyframes/S001-01.png").read_bytes() == old and get(18, "keyframe:S001-01")["item"]["tries"] == []
    post(19, "clip:S001-02", "upload", ok=False, data=data, name="x.png")


@pytest.mark.parametrize(("step", "ident"), [(10, "prop:Kite"), (13, "set:Meadow")])
def test_a_reference_picture_is_used_until_the_user_says_no(film, step, ident):
    pd, drawn = film
    picture(real(pd, "ref.png"))
    text = field(get(step, ident)["item"], "prompt" if step == 10 else "description")["value"]
    out = post(step, ident, "reference", data=base64.b64encode(real(pd, "ref.png").read_bytes()).decode(), name="ref.png")
    assert out["item"]["reference"].startswith("/file/demo/")
    assert field(out["item"], "prompt" if step == 10 else "description")["value"] == text     # the words are not rewritten
    wait(post(step, ident, "try"))
    assert drawn[-1]["refs"]
    drawn.clear()
    wait(post(step, ident, "try", values={"use_ref": "no"}))
    assert not drawn[-1]["refs"]
    post(18, "keyframe:S001-02", "reference", ok=False, data="x")


def test_an_item_is_left_out_and_the_film_goes_on_without_it(film):
    pd, _ = film
    from studio_app import clip_batch
    assert "Kite" not in [i["title"] for i in post(10, "prop:Kite", "leave")["items"]]
    out = post(19, "clip:S001-02", "leave")
    assert out["state"] in ("passed", "check") and not real(pd, "videos/S001-02.mp4").exists()
    assert "S001-02" not in clip_batch.clip_queue("demo")[0]
    assert ("S001-02", ".png") in [(p.stem, p.suffix) for p, _s in routes_post._film_timeline(step_layout.project_path(pd))]
    post(19, "clip:S001-02", "use", n=1)                                                    # and taken back
    assert real(pd, "videos/S001-02.mp4").is_file() and not item_edits.left_out(pd, "clip:S001-02")
    put(pd / "audio" / "score" / "score_master.wav", tone(3.0))
    post(17, "score", "leave")
    f = autopilot_run._Film("demo", {})
    assert f.engines["score"] == "none" and f.engines["foley"] == "mmaudio_video"
    post(18, "keyframe:S001-02", "leave", ok=False)


def test_continue_sets_an_edited_item_aside_and_says_what_it_reaches(film):
    pd, _ = film
    assert post(18, "keyframe:S001-02", "ready")["state"] in ("passed", "check") and real(pd, "keyframes/S001-02.png").is_file()   # nothing was changed
    out = post(18, "keyframe:S001-02", "ready", values={"prompt": "a kite over a hill"})
    assert out["state"] == "error" and not real(pd, "keyframes/S001-02.png").exists() and len(out["item"]["tries"]) == 1
    assert any("Step 19" in s for s in out["reached"]) and not any("Step 10" in s for s in out["reached"])
    sr.update(pd, "16", stamp={**sr.load(pd)["16"]["stamp"], "inputs": {}})                 # an older change of Step 16 is not said to be this one's
    assert not any("Step 16" in s for s in post(18, "keyframe:S001-01", "ready", values={"prompt": "a tree"})["reached"])
    assert "S001-02" in autopilot_run._Film("demo", autopilot_run.load_settings("demo")).shots()          # the run draws it again


def test_an_audit_cannot_change_the_users_text(film, monkeypatch):
    pd, _ = film
    post(10, "prop:Kite", "save", values={"prompt": "a red kite"})

    def audit(slug, *steps):
        film_items._call("POST", "/api/v2_prop_backdrop_save", {"project": "demo", "id": "kite", "name": "Kite", "kind": "prop", "prompt": "a kite. Isolated."})
        return True
    monkeypatch.setattr(autopilot_run, "_audit_steps", audit)
    monkeypatch.setattr(autopilot_run, "_say", lambda t: None)
    before = item_edits.load(pd)["prop:Kite"]
    autopilot_run._audit("demo", 10)
    assert field(get(10, "prop:Kite")["item"], "prompt")["value"] == "a red kite" and item_edits.load(pd)["prop:Kite"] == before
    post(10, "prop:Kite", "save", values={"prompt": "a blue kite"})                          # the user can


def test_a_renamed_prop_keeps_its_picture_and_is_not_listed_twice(film):
    pd, _ = film
    out = post(10, "prop:Kite", "save", values={"name": "Red Kite"})
    assert out["item"]["now"] and [i["title"] for i in out["items"]] == ["Red Kite"]
    assert "kite" in json.loads(real(pd, "props_backdrops.json").read_text(encoding="utf-8"))["deleted"]


def test_the_motion_the_user_wrote_is_what_the_run_asks_for(film):
    from studio_app import clip_batch
    assert clip_batch.request_of("demo", "S001-02", "wan22") == {"project": "demo", "id": "S001-02", "engine": "auto", "text_model": "wan22"}
    post(19, "clip:S001-02", "save", values=EDIT["clip"])
    assert clip_batch.request_of("demo", "S001-02", "wan22", fresh=True) == {
        "project": "demo", "id": "S001-02", "engine": "local_animatic", "text_model": "wan22", "prompt": "the kite climbs slowly", "negative_prompt": "cuts", "fresh_seed": True}


def test_the_users_music_words_and_model_are_used(film, monkeypatch):
    sent = []
    monkeypatch.setattr(autopilot_run, "_call", lambda m, p, b=None: sent.append(b) or {})
    model = field(get(17, "score")["item"], "model")["options"][1]["id"]
    post(17, "score", "save", values={"prompt": "slow piano", "model": model})
    monkeypatch.setattr(autopilot_run, "pick_engines", lambda *a, **k: {"voice": "kokoro", "score": "none", "foley": ""})
    f = autopilot_run._Film("demo", {})
    autopilot_run.make_sound(f, "score")
    assert (sent[-1]["prompt"], sent[-1]["engine"]) == ("slow piano", model) and f.want()["score"] == model     # and it is in the mix
    with pytest.raises(autopilot_run.StepFailed):
        autopilot_run.make_sound(f, "foley")
    post(17, "score", "leave")
    assert autopilot_run._Film("demo", {}).engines["score"] == "none"


def test_the_words_to_avoid_and_the_model_reach_the_painter(film, monkeypatch):
    pd, _ = film
    monkeypatch.undo()
    asked = []
    monkeypatch.setattr(routes_post, "_try_comfyui_image", lambda *a, **k: asked.append(k) or "")
    monkeypatch.setattr(routes_post, "_try_sd_cli_image", lambda *a, **k: asked.append(k) or "x")
    item_edits.change(pd, "keyframe:S001-02", {"avoid": "a black bird"}, {}, "keyframes/S001-02")
    for sid in ("S001-02", "S001-01"):
        REAL_PAINT("a kite", real(pd, f"keyframes/{sid}.png"), engine="local", extra_negative="blurry")
    assert [k["extra_negative"] for k in asked if k.get("extra_negative")][0] == "blurry, a black bird" and asked[-1]["extra_negative"] == "blurry"


def test_what_cannot_be_is_refused(film, monkeypatch):
    pd, _ = film
    k = "keyframe:S001-02"
    for bad in ({"prompt": ""}, {"nothing": "x"}, {"model": "no such model"}, {"prompt": "x" * 20001}):
        post(18, k, "save", ok=False, values=bad)
    for speed in ("9", "fast", "nan"):
        post(16, "line:S001-01", "save", ok=False, values={"speed": speed})
    for n in (0, 5, "1", True, None):
        post(18, k, "use", ok=False, n=n)
    post(18, k, "dance", ok=False)
    post(18, "keyframe:S099-01", "save", ok=False)
    step_lock.lock(pd, 18)
    assert "locked" in post(18, k, "save", ok=False, values={"prompt": "x"})["error"] and not get(18, k)["item"]["can_try"]
    monkeypatch.setattr(autopilot_run, "current_job", lambda slug: {"job_id": "x", "status": "running"})
    assert "pause" in post(10, "prop:Kite", "save", ok=False)["error"]


def test_a_part_that_was_never_made_is_not_passed_by_a_check(film):
    pd, _ = film
    sr.reset(pd, ("18",))                                                                   # Redo this step was asked for
    post(18, "keyframe:S001-02", "ready")
    assert sr.load(pd)["18"]["state"] == "check" and sr.load(pd)["18"]["again"]
    sr._save(pd, {k: v for k, v in sr.load(pd).items() if k != "18"})
    post(18, "keyframe:S001-02", "ready", values={"prompt": "x y z"})
    assert (sr.load(pd).get("18") or {}).get("state", "waiting") == "waiting"


def test_an_accepted_clip_stays_accepted_when_its_mouth_is_done(film, monkeypatch):
    pd, _ = film
    clip = real(pd, "videos/S001-02.mp4")
    sr.finish(pd, "19", "error", finished=True, not_made=[{"id": "clip:S001-02:old", "text": "S001-02: old"}])
    film_run.accept(pd, 19, "fine")
    f = autopilot_run._Film("demo", {})
    assert f.accepted("19") == {"clip:S001-02:old"}
    monkeypatch.setattr(autopilot_run, "_polish", lambda f: os.utime(clip, (time.time() + 9,) * 2))
    autopilot_run._p20_polish(f)
    assert f.accepted("19") == {"clip:S001-02:old"}
    os.utime(clip, (time.time() + 99,) * 2)
    assert f.accepted("19") == set()


assert SHOTS


def test_the_pop_up_in_the_page(film):
    import shutil
    import subprocess
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("node or jsdom is not installed")
    pd, _ = film
    item = fault(pd)
    item["item"].update(suggested="better words", leave="It is left out.")
    field(item["item"], "prompt")["before"] = "the old words"
    run = film_run.view("demo", pd)
    r = subprocess.run(["node", "filmitems.js"], input=json.dumps({"run": run, "item": item}), cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.stdout.strip(), r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["opened"] and out["item"] == "keyframe:S001-02" and "Expected" in out["what"] and out["saveOff"] and out["unlabelled"] == []
    assert (out["suggested"], out["before"]) == ("better words", "the old words")
    assert out["warned"][0] and "not saved" in out["warned"][1]
    assert out["saved"] == {"project": "demo", "step": 18, "id": "keyframe:S001-02", "action": "save", "values": {"prompt": "mine"}, "note": "why"}
    assert out["leaveAsks"] and out["left"] == "leave" and out["accepted"] == "accept" and out["typed"] == "typed"
    assert out["closed"] and out["staysClosed"] and out["opensForAnother"]
    assert out["go"][:3] == ["ready", {"continueRun": True}, False] and "Step 19" in out["go"][3]
