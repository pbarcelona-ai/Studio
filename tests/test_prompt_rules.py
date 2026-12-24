"""prompt_rules: film 2's picture-prompt lessons applied from cast facts, and the picture check that drives the retries."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import prompt_rules as pr  # noqa: E402

BIX_DESC = "a small glossy cobalt-blue beetle courier with a red cap"
TRUCK_DESC = "little wind-up tin delivery truck painted mint green"
FACTS = [
    {"name": "Bix", "kind": "creature", "picture": True, "description": BIX_DESC,
     "scale": "Bix is small, about the height of the truck's cab door",
     "look": {"colour": "blue", "nouns": ["beetle", "bix"], "not": ["ladybug"]}},
    {"name": "Lulu", "kind": "creature", "picture": True, "description": "a round red ladybug",
     "look": {"nouns": ["ladybug"]}},
    {"name": "tin truck", "kind": "prop", "picture": True, "description": TRUCK_DESC,
     "key": "its silver wind-up key on the driver's door"},
    {"name": "party guests", "kind": "group", "picture": True, "many": True,
     "every": "Every guest at the party is a small insect from the party guests image"},
]


def test_pictured_cast_is_named_not_described():
    text = f"Bix, {BIX_DESC} drives a {TRUCK_DESC} past Lulu, a round red ladybug, waving."
    out = pr.compile_prompt(text, FACTS, ["Bix", "Lulu", "tin truck"])["prompt"]
    assert BIX_DESC not in out and TRUCK_DESC not in out and "a round red ladybug" not in out
    assert out.startswith("Bix drives the tin truck (as in its image, with its silver wind-up key on the driver's door)")
    assert out.count("silver wind-up key") == 1


def test_scale_count_and_no_people_lines():
    out = pr.compile_prompt("Bix waves at Lulu.", FACTS, ["Bix", "Lulu", "party guests"])["prompt"]
    assert "Scale: Bix is small, about the height of the truck's cab door." in out
    assert "There is only one Bix in the picture." in out and "There is only one Lulu in the picture." in out
    assert "There is only one party guests" not in out
    assert "Every guest at the party is a small insect" in out
    assert out.endswith("There are no people anywhere.")


def test_people_line_only_for_a_cast_without_people():
    facts = FACTS + [{"name": "Mom", "kind": "person"}]
    assert "no people anywhere" not in pr.compile_prompt("Bix waves.", facts, ["Bix"])["prompt"]


def test_hidden_full_figure_is_shown():
    r = pr.compile_prompt("Bix taps his fingers on the wheel.", FACTS, ["Bix", "tin truck"])
    assert r["prompt"].startswith("Bix taps his fingers on the truck's door, standing beside it.")
    assert "wheel" not in r["prompt"] and any("rule 5" in n for n in r["notes"])
    assert "standing beside it" not in pr.compile_prompt("Bix waves.", FACTS, ["Bix"])["prompt"]


def test_notes_for_missing_verb_and_invented_nouns():
    notes = pr.notes_for("Wide shot of the bottle-cap garage.", FACTS)
    assert any("action verb" in n for n in notes)
    assert any("bottle-cap garage" in n for n in notes)
    assert not any("action verb" in n for n in pr.notes_for("Bix ties the rope.", FACTS))


def test_check_counts_by_colour_and_noun():
    two_bix = [{"kind": "robot", "what": "man", "colour": "blue"}, {"kind": "animal", "what": "dog", "colour": "blue"},
               {"kind": "animal", "what": "ladybug", "colour": "red"}]
    assert pr.check(two_bix, FACTS, ["Bix", "Lulu"]) == ["2 Bix instead of 1"]
    merged = [{"kind": "animal", "what": "ladybug", "colour": "red"}, {"kind": "animal", "what": "ants", "colour": "brown"}]
    assert pr.check(merged, FACTS, ["Bix", "Lulu", "party guests"]) == ["Bix is not in the picture"]
    crowd = [{"kind": "robot", "what": "bix", "colour": "blue"}] + [{"kind": "person", "what": "man", "colour": "brown"}] * 3
    assert pr.check(crowd, FACTS, ["Bix", "party guests"]) == ["3 people in the picture"]
    assert pr.check([{"kind": "robot", "what": "bix", "colour": "blue"}], FACTS, ["Bix", "tin truck"]) == []


def test_patch_adds_one_line_per_fault_once():
    p = pr.patch("Bix waves.", ["2 Bix instead of 1", "2 Bix instead of 1", "3 people in the picture",
                                "Lulu is not in the picture"], FACTS)
    assert p.count("Exactly one Bix") == 1
    assert "No humans at all" in p and "every guest at the party is a small insect" in p
    assert "Lulu is clearly in the picture, in full view." in p
    assert pr.patch(p, ["2 Bix instead of 1"], FACTS) == p


# ------------------------------------------------------------------------- Step 18's retry (routes_post)
def test_step18_retry_new_seed_then_patched_prompt(monkeypatch, tmp_path):
    from studio_app import cast_check, routes_post as rp

    monkeypatch.setenv("STUDIO_CAST_CHECK", "1")      # tests turn it off (conftest); check_picture is faked here
    png = tmp_path / "S001-01.png"
    png.write_bytes(b"first")
    answers = [["2 Fox instead of 1"], ["2 Fox instead of 1"], []]
    monkeypatch.setattr(cast_check, "check_picture",
                        lambda *_a, **_k: {"ran": True, "passed": not answers[0], "problems": answers.pop(0)})
    lessons = []
    monkeypatch.setattr(rp, "_log_lesson", lambda *a: lessons.append(a))
    calls = []

    def again():
        calls.append("seed")
        png.write_bytes(b"second")

    def again_patched(faults):
        calls.append(("patch", faults))
        png.write_bytes(b"third")

    qa = rp._cast_checked_picture(tmp_path, png, ["Fox"], part_shot=False, again=again, again_patched=again_patched)
    assert calls == ["seed", ("patch", ["2 Fox instead of 1"])]
    assert qa["passed"] and qa["rerenders"] == 2 and png.read_bytes() == b"third"
    assert lessons and lessons[0][2] == ["2 Fox instead of 1"] and lessons[0][3] == "prompt patch"


def test_step18_retry_without_patch_keeps_new_seeds(monkeypatch, tmp_path):
    from studio_app import cast_check, routes_post as rp

    monkeypatch.setenv("STUDIO_CAST_CHECK", "1")      # tests turn it off (conftest); check_picture is faked here
    png = tmp_path / "S001-01.png"
    png.write_bytes(b"x")
    monkeypatch.setattr(cast_check, "check_picture",
                        lambda *_a, **_k: {"ran": True, "passed": False, "problems": ["Fox is not in the picture"]})
    monkeypatch.setattr(rp, "_log_lesson", lambda *a: None)
    calls = []
    qa = rp._cast_checked_picture(tmp_path, png, ["Fox"], part_shot=False, again=lambda: calls.append(1))
    assert calls == [1, 1] and not qa["passed"] and png.read_bytes() == b"x"


def test_step18_a_fault_is_first_fixed_by_the_edit_model(monkeypatch, tmp_path):
    """The keyframe model drew the picture; the edit model fixes it (the extra one out) before anything is drawn anew."""
    from studio_app import cast_check, routes_post as rp

    monkeypatch.setenv("STUDIO_CAST_CHECK", "1")
    png = tmp_path / "S001-01.png"
    png.write_bytes(b"first")
    answers = [["1 extra person in the picture"], []]
    monkeypatch.setattr(cast_check, "check_picture",
                        lambda *_a, **_k: {"ran": True, "passed": not answers[0], "problems": answers.pop(0)})
    monkeypatch.setattr(rp, "_log_lesson", lambda *a: None)
    calls = []

    def fix(faults):
        calls.append(("edit", faults))
        png.write_bytes(b"fixed")
    qa = rp._cast_checked_picture(tmp_path, png, ["Fox"], part_shot=False, again=lambda: calls.append("seed"),
                                  tries=3, edit_fix=fix)
    assert calls == [("edit", ["1 extra person in the picture"])]
    assert qa["passed"] and qa["fixed_by"] == "edit" and png.read_bytes() == b"fixed"


def test_step18_a_shot_can_have_its_own_keyframe_model(tmp_path):
    """A shot's pick on its card (keyframes_v2.json shot_models) wins over Step 18's for that shot's pictures."""
    from studio_app import routes_post as rp
    import json
    kdir = tmp_path / "steps" / "18_keyframes"
    (kdir / "keyframes").mkdir(parents=True)
    (kdir / "keyframes_v2.json").write_text(json.dumps({"shot_models": {"S001-02": {"draw": "flux2-klein-9b"}}}))
    (kdir / "step_models.json").write_text(json.dumps({"18": "flux2-klein-4b"}))
    assert rp._infer_step_default_model(kdir / "keyframes" / "S001-02.png") == "flux2-klein-9b"
    assert rp._infer_step_default_model(kdir / "keyframes" / "S001-02.end.png") == "flux2-klein-9b"
    assert rp._infer_step_default_model(kdir / "keyframes" / "S001-01.png") == "flux2-klein-4b"


def test_patch_for_a_cast_with_people():
    facts = [{"name": "Mom", "kind": "person"}]
    p = pr.patch("Mom waves.", ["1 extra person in the picture"], facts)
    assert "No one else is in the picture" in p and "No humans" not in p


def test_facts_from_book_and_unhide():
    facts = pr.facts_from_book([{"name": "Bix", "record": {"kind": "creature", "scale": "small"}}, {"name": "Eve"}, "x"])
    assert facts == [{"name": "Bix", "kind": "creature", "picture": True, "scale": "small"},
                     {"name": "Eve", "kind": "person", "picture": True, "scale": ""}]
    text, notes = pr.unhide("Bix grips the wheel.", ["Bix"])
    assert text == "Bix on the truck's door, standing beside it." and notes
