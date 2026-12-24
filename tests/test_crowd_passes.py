"""Step 18: a shot with three or more characters drawn in two passes (scripts/studio_app/crowd_passes.py)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import crowd_passes as cp  # noqa: E402

SIZES = [("SAM", "person", "a boy", 1.10), ("REX", "animal", "a large dog", 0.60),
         ("MAX", "toy", "a plastic action figure", 0.12), ("DOT", "toy", "a floppy rag doll", 0.30)]
SHOT = {"characters": ["Sam", "Rex", "Max", "Dot"],
        "composition": "Wide shot of the bridge.",
        "blocking": "Sam stands at the console with Rex. Max stands on the console beside Sam's hand. Dot sits on the chair.",
        "action": "Sam and Rex look up."}


@pytest.fixture
def pd(tmp_path):
    (tmp_path / "sizes.json").write_text(json.dumps({"items": [
        {"name": n, "kind": k, "what": w, "size": {"w": 0.3, "d": 0.3, "h": h}} for n, k, w, h in SIZES]}), encoding="utf-8")
    return tmp_path


def test_the_two_tallest_are_drawn_first(pd):
    assert cp.by_height(pd, ["Max", "Sam", "Dot", "Rex"]) == ["Sam", "Rex", "Dot", "Max"]
    assert cp.by_height(pd, ["Ghost", "Max"]) == ["Max", "Ghost"]          # no size: after those with one


def test_pass_one_leaves_out_the_others_words():
    text = "Sam stands at the console. Max stands beside Sam's hand. Sam, Rex and Max look up."
    assert cp._drop_names(text, ["Max"]) == "Sam stands at the console."


def test_the_edit_names_things_by_what_they_are(pd):
    p = cp.edit_prompt(pd, SHOT, "Sam", ["Dot", "Max"], SHOT["characters"])
    assert not any(n in p for n in ("Max", "Dot", "Sam", "Rex"))          # the model does not know the names
    assert "the floppy rag doll (second from the left in image 2)" in p
    assert "the plastic action figure (third from the left in image 2)" in p
    assert "The floppy rag doll sits on the chair." in p                    # a sentence about it alone
    assert "beside the boy's hand" not in p                                 # one that names others too is left out
    assert "The boy on the left of image 2 is already in image 1: do not add another" in p
    assert "Exactly one floppy rag doll and one plastic action figure added" in p
    assert "about" not in p and "~" not in p


def test_without_a_sentence_of_its_own_the_edit_places_it_near_the_others(pd):
    p = cp.edit_prompt(pd, {**SHOT, "blocking": "Sam, Rex and Max sit together."}, "Sam", ["Max"], SHOT["characters"])
    assert "Place them on the floor or a surface near the others" in p and "sit together" not in p


def test_the_graph_edits_image_1_with_the_lineup_as_image_2():
    g = cp.qwen_graph("add them", ["base.png", "lineup.png"], 1234)
    enc = g["21"]["inputs"]
    assert enc["prompt"] == "add them" and enc["image1"] == ["20", 0] and enc["image2"] == ["11", 0]
    assert g["10"]["inputs"]["image"] == "base.png" and g["11"]["inputs"]["image"] == "lineup.png"
    assert g["24"]["inputs"]["seed"] == 1234 and g["24"]["inputs"]["steps"] == 4
    assert g["1"]["inputs"]["unet_name"] == cp.QWEN_UNET


def test_it_applies_only_to_crowded_sized_shots_with_the_edit_ready(pd, monkeypatch):
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: True)
    assert cp.applies(pd, ["Sam", "Rex", "Max"])
    assert not cp.applies(pd, ["Sam", "Rex"])                              # two are drawn right in one pass
    assert not cp.applies(pd, ["Sam", "Rex", "Max"], {"crowd_passes": False})
    assert not cp.applies(pd, ["Sam", "Ghost", "Nobody"])                  # no sizes
    monkeypatch.setenv("STUDIO_CROWD_PASSES", "0")
    assert not cp.applies(pd, ["Sam", "Rex", "Max"])
    monkeypatch.delenv("STUDIO_CROWD_PASSES")
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: False)
    assert not cp.applies(pd, ["Sam", "Rex", "Max"])


def _fakes(pd, monkeypatch, *, pass1_ok=True, edits_ok=(True,)):
    import size_scale
    from studio_app import shot_compiler
    calls = {"render": [], "edit": [], "lineup": []}
    monkeypatch.setattr(shot_compiler, "_shot", lambda p, sid: ({"id": "S001"}, SHOT))
    monkeypatch.setattr(cp, "pass1_plan", lambda p, slug, sid, keep, ctx=None: {"prompt": f"pass1 {keep}", "refs": [Path("a.png")]})

    def lineup(p, names, t_dir, out=None, *, pictures=None):
        calls["lineup"].append(names)
        Image.new("RGB", (8, 8)).save(out)
        return {"status": "ok", "path": str(out), "figures": [{"name": n} for n in names], "left_out": []}
    monkeypatch.setattr(size_scale, "lineup", lineup)

    def edit(base, refs, prompt, out, seed, runner=None):
        calls["edit"].append(seed)
        Image.new("RGB", (8, 8), (9, 9, 9)).save(out)
    monkeypatch.setattr(cp, "qwen_edit", edit)

    def render(text, out, images, seed, fresh):
        calls["render"].append(text)
        Image.new("RGB", (8, 8)).save(out)
        return "klein"
    results = {"pass1": iter([pass1_ok, pass1_ok]), "pass2": iter(edits_ok)}   # a retry fares as the first try

    def check(png, names, again, tries):
        key = "pass2" if len(names) > 2 else "pass1"
        ok = next(results[key])
        while not ok and tries:
            tries -= 1
            again()
            ok = next(results[key])
        return {"ran": True, "passed": ok, "problems": [] if ok else ["a figure twice"], "rerenders": 0}
    return calls, render, check


def test_two_passes_add_the_rest_from_the_lineup(pd, monkeypatch, tmp_path):
    calls, render, check = _fakes(pd, monkeypatch, edits_ok=(False, True))
    out = tmp_path / "kf" / "S001-01.png"
    out.parent.mkdir()
    got = cp.draw(pd, "demo", "S001-01", out, ["Max", "Sam", "Dot", "Rex"], ctx={}, render=render, seed=5,
                  plan={"roles": []}, check=check)
    assert got["passed"] and got["pass1"] == ["Sam", "Rex"] and got["added"] == ["Dot", "Max"]
    assert calls["render"] == ["pass1 ['Sam', 'Rex']"]
    assert calls["lineup"] == [["Sam", "Dot", "Max"]]                     # the tallest with the ones added
    assert calls["edit"] == [5, 5 + 7919]                                  # a second edit with a new seed
    assert got["model"] == "klein + qwen-image-edit-2509"


def test_a_failed_first_pass_leaves_the_shot_to_the_usual_drawing(pd, monkeypatch, tmp_path):
    calls, render, check = _fakes(pd, monkeypatch, pass1_ok=False)
    out = tmp_path / "S001-01.png"
    got = cp.draw(pd, "demo", "S001-01", out, ["Sam", "Rex", "Max"], ctx={}, render=render, seed=5,
                  plan={"roles": []}, check=check)
    assert not got["passed"] and got["why"].startswith("pass 1") and calls["edit"] == []


# ---- the keyframe model draws, the edit model changes: picks, the fix, the plan on each shot

def test_the_edit_model_follows_the_render_then_the_shot_then_the_step(pd, monkeypatch):
    from studio_app import keyframe_store
    import step_layout
    assert cp.edit_model(pd, "S001-01") == cp.DEFAULT_EDIT                   # nothing picked: the default
    (step_layout.project_path(pd) / "step_models.json").write_text(json.dumps({cp.EDIT_STEP: cp.OFF}), encoding="utf-8")
    assert cp.edit_model(pd, "S001-01") == ""                                # Step 18 picked None
    keyframe_store.set_shot_model(pd, "S001-01", "edit", cp.DEFAULT_EDIT)
    assert cp.edit_model(pd, "S001-01") == cp.DEFAULT_EDIT                   # the shot's own pick wins
    assert cp.edit_model(pd, "S001-02") == ""
    assert cp.edit_model(pd, "S001-01", {"edit_model": cp.OFF}) == ""        # and the render's own over both
    keyframe_store.set_shot_model(pd, "S001-01", "edit", "step")             # back to the step's pick
    assert keyframe_store.shot_models(pd) == {}
    with pytest.raises(ValueError):
        keyframe_store.set_shot_model(pd, "S001-01", "colour", "x")


def test_two_passes_need_an_edit_model_that_is_ready(pd, monkeypatch):
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: True)
    assert cp.applies(pd, ["Sam", "Rex", "Dot"], {}, "S001-01")
    assert not cp.applies(pd, ["Sam", "Rex", "Dot"], {"edit_model": cp.OFF}, "S001-01")
    assert not cp.applies(pd, ["Sam", "Rex"], {}, "S001-01")                 # two characters: one pass
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: False)
    assert not cp.applies(pd, ["Sam", "Rex", "Dot"], {}, "S001-01")


def test_the_fix_says_what_to_add_and_what_to_take_out(pd):
    order = ["Sam", "Rex", "Dot"]
    p = cp.fix_prompt(pd, order, ["Dot is not in the picture", "1 extra person in the picture"])
    assert "add the floppy rag doll (third from the left in image 2)" in p
    assert "remove every figure that is not one of those in image 2" in p
    assert "exactly one boy, one large dog, one floppy rag doll" in p
    assert not any(n in p for n in ("Sam", "Rex", "Dot"))
    p = cp.fix_prompt(pd, order, ["Sam looks like a grown man"])
    assert "fix this: the boy looks like a grown man" in p


def test_each_shot_says_what_is_done_with_which_model(pd, monkeypatch):
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: True)
    plan = cp.drawing_plan(pd, "S001-01", ["Max", "Sam", "Dot", "Rex"], "FLUX.2 Klein 4B")
    assert plan["two_pass"] and plan["edit_ready"]
    assert plan["steps"][0].startswith("Pass 1, FLUX.2 Klein 4B: draw the shot with Sam and Rex only")
    assert plan["steps"][1].startswith("Pass 2, Qwen-Image-Edit 2509 (ComfyUI): add Dot, Max")
    assert "line-up of Sam and Dot, Max at their true sizes (image 2)" in plan["steps"][1]
    one = cp.drawing_plan(pd, "S001-02", ["Sam", "Rex"], "FLUX.2 Klein 4B")
    assert not one["two_pass"] and one["steps"][0] == "FLUX.2 Klein 4B: draw the whole shot."
    assert "fixed by Qwen-Image-Edit 2509" in one["steps"][1]
    off = cp.drawing_plan(pd, "S001-01", ["Sam", "Rex", "Dot"], "FLUX.2 Klein 4B", body={"edit_model": cp.OFF})
    assert "pick an Edit model to draw it in two passes" in off["steps"][0]
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: False)
    assert "is not ready" in cp.drawing_plan(pd, "S001-01", ["Sam", "Rex", "Dot"], "K")["steps"][-1]


def test_the_plan_shows_the_pictures_the_passes_used(pd, monkeypatch):
    import step_layout
    monkeypatch.setattr(cp, "qwen_ready", lambda runner=None: True)
    crowd = step_layout.project_path(pd) / "keyframes" / "_crowd"
    crowd.mkdir(parents=True)
    for n in ("S001-01.pass1.png", "S001-01.lineup.png"):
        Image.new("RGB", (8, 8)).save(crowd / n)
    last = {"crowd_passes": {"prompts": ["pass one", "add the doll"]}, "edit_fix": {"prompt": "remove the extra"}}
    plan = cp.drawing_plan(pd, "S001-01", ["Sam", "Rex", "Dot"], "K", last=last)
    assert [x["name"] for x in plan["pictures"]] == ["S001-01.pass1.png", "S001-01.lineup.png"]
    assert plan["pass2_instruction"] == "add the doll" and plan["fix_instruction"] == "remove the extra"
