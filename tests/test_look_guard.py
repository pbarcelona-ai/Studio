"""A check suggests how a character, prop or set looks and never saves it; advice is no description; nothing is made up
(look_guard.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bookkit  # noqa: E402
import look_guard as lg  # noqa: E402
import step_layout  # noqa: E402
from studio_app import autopilot_run, early_prompt_audit as epa  # noqa: E402

# what one night's audit saved as descriptions in a film
ADVICE = [
    "Consolidate: use a single canonical token and cross-reference, or ensure both tokens are identical.",
    "Remove 'colorful jumble of toys inside' from the prop token; track contents separately.",
    "Add home room (e.g., 'living room' or 'front door/entryway') to the prop record.",
    "features should be empty or contain only static physical traits; actions belong in 'moves'",
    "Move palette to a separate 'palette' or 'lighting' field; keep location token to architectural features.",
    "Replace with a concrete dimension, e.g., 'curved viewscreen spanning ~8 ft wide'.",
    "KIBBLE: Remove the action words", "Set 'solid green fatigues' as the outfit", "None", "unchanged",
]
LOOKS = [
    "", "a six-inch soldier action figure, rigid plastic body, wearing solid green fatigues, solid black boots",
    "Judah ,a dog, medium-sized body, solid black fur, dark eyes, red collar", "Used brown leather jacket, tall man",
    "The Keeper, mid-fifties, navy overcoat", "Set of brass keys on a ring", "State trooper in a tan uniform",
    "Split-rail fence along a field", "Fixed brass wall lamp", "Record player in walnut", "a brass subway token",
    "Keeper, tall, grey beard", "Use-worn wooden table", "Changeling child with pale skin", "Add-on trailer, white",
]


@pytest.mark.parametrize("text", ADVICE)
def test_advice_is_not_a_description(text):
    assert lg.is_advice(text)


@pytest.mark.parametrize("text", LOOKS)
def test_a_description_is_not_advice(text):
    assert not lg.is_advice(text)


@pytest.fixture
def film(tmp_path):
    pd = step_layout.project_path(tmp_path / "film")
    f = bookkit.continuity_file(pd)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({
        "characters": [{"name": "TOMMY", "voice": "child", "manual": True, "token": "a five-year-old boy, small, messy brown "
                        "hair, bright eyes, wearing solid brown t-shirt, ~3'6\" tall"},
                       {"name": "KIBBLE", "voice": "male", "token": "a six-inch soldier action figure, rigid plastic body, "
                        "painted eyes, wearing solid green fatigues"}],
        "locations": [{"name": "KITCHEN", "token": "a clean family kitchen, white counter, window light"}],
        "props": [{"name": "BOX", "token": "Add home room to the prop record.",
                   "record": {"what": "cardboard box", "colour": "natural brown", "material": "corrugated cardboard",
                              "size": "four-foot cube", "features": ""}}]}), encoding="utf-8")
    return pd


def _book(pd):
    return bookkit.continuity_file(pd).read_text(encoding="utf-8")


def _audit(pd, fixes):
    with mock.patch.object(epa, "_call_ai_json", return_value=({"fixes": fixes}, "ollama:test")):
        return epa.audit_step(pd, pd.name, 9, use_llm=True, auto_apply=True, record_sync=False)


def _looks(rep):
    return {i["target"]: i for i in rep["issues"] if i.get("look")}


def _tokens(pd):
    d = json.loads(_book(pd))
    return {x["name"]: x["token"] for k in ("characters", "locations", "props") for x in d[k]}


def test_an_audit_suggests_and_saves_no_description(film):
    was = _tokens(film)
    rep = _audit(film, [{"kind": "characters", "name": "TOMMY", "issue": "Too long.", "token": "a boy, black hair, solid red shirt"},
                        {"kind": "locations", "name": "KITCHEN", "issue": "Duplicate.", "token": ADVICE[0]}])
    assert _tokens(film) == was
    tommy = _looks(rep)["character:TOMMY"]
    assert tommy["current_text"] == was["TOMMY"] and not tommy["fixed"] and tommy["ambiguous"]
    assert tommy["options"][0]["replacement_text"].startswith("a boy, black hair, solid red shirt")
    offered = [o["replacement_text"] for i in rep["issues"] for o in i.get("options") or []]
    assert not any(lg.is_advice(o) for o in offered)                 # the advice is said, never offered as the text
    assert "character:KIBBLE" not in _looks(rep)                     # a toy is not asked for its age or hair


def test_advice_saved_earlier_is_found_and_its_record_offered(film):
    box = _looks(_audit(film, []))["prop:BOX"]
    assert "instruction, not a description" in box["issue"]
    assert box["options"][0]["replacement_text"].startswith("cardboard box, natural brown")


def test_accept_saves_it_advice_is_refused_and_keep_is_remembered(film):
    fix = [{"kind": "characters", "name": "TOMMY", "issue": "Too long.", "token": "a boy, black hair, solid red shirt"}]
    it = _looks(_audit(film, fix))["character:TOMMY"]

    def answer(**kw):
        return epa.resolve_audit_decision(film, film.name, step_num=9, target=it["target"], field=it["field"],
                                          issue_text=it["issue"], record_sync=False, **kw)
    was = _tokens(film)["TOMMY"]
    refused = answer(replacement_text=ADVICE[0])
    assert not refused["ok"] and "not a description" in refused["error"] and _tokens(film)["TOMMY"] == was
    assert answer(keep_original=True)["ok"] and _tokens(film)["TOMMY"] == was
    assert "character:TOMMY" not in _looks(_audit(film, fix))        # kept: not asked again about the same text
    assert answer(replacement_text="a boy, short red hair, solid blue shirt")["ok"]
    assert _tokens(film)["TOMMY"] == "a boy, short red hair, solid blue shirt"
    assert "character:TOMMY" in _looks(_audit(film, fix))            # another text: a new question


def test_autopilot_leaves_descriptions_waiting(film, monkeypatch):
    calls, said = [], []
    monkeypatch.setattr(autopilot_run, "_call", lambda m, p, b: calls.append(b["target"]))
    monkeypatch.setattr(autopilot_run, "_say", said.append)
    rep = {"issues": [lg.suggestion("character:MOM", "MOM", "old", [{"label": "x", "replacement_text": "new"}], "why"),
                      {"target": "Step 13 Sets", "field": "KITCHEN.txt", "options": [{"label": "x", "replacement_text": "y"}]},
                      {"target": "S001", "field": "lighting", "ambiguous": True, "options": [{"label": "x", "replacement_text": "y"}]}]}
    assert autopilot_run._apply_recommended("film", 9, {"issues": rep["issues"][:1]}) == (0, 0)
    assert autopilot_run._apply_recommended("film", 13, {"issues": rep["issues"][1:2]}) == (0, 0)
    assert autopilot_run._apply_recommended("film", 14, {"issues": rep["issues"][2:]}) == (1, 0)
    assert calls == ["S001"] and "MOM" in said[0] and "wait for you" in said[0]


def test_a_dog_is_a_dog_and_the_writer_makes_up_no_hair_or_clothes():
    import cast_records
    assert cast_records.fallback_character("JUDAH", "Judah, a big black dog with a red collar", "male")["who"] == "a dog"
    mom = cast_records.fallback_character("MOM", "MOM enters the kitchen.", "female")
    assert mom["hair"] == "" and mom["outfit"] == ""
