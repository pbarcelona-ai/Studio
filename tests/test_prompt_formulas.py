"""The Prompt Library's formulas as the auditors check them (studio_app/prompt_formulas.py)."""
import html
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import step_layout  # noqa: E402
from studio_app import prompt_formulas as pf  # noqa: E402
from studio_app import single_prompts, step_standards, video_prompt_audit  # noqa: E402

FULL = {
    "t2i": "A red fox crouching in a snowy forest clearing, soft golden hour light from the left, watercolor style, "
           "low angle, 35mm lens.",
    "i2i": "Keep the face and pose unchanged. Replace the jacket with a red coat, soft studio lighting, no extra people.",
    "t2v": "A red fox walking through a snowy forest, slow tracking shot, as it goes the snow begins to fall, cinematic "
           "style, soft morning light, quiet wind sounds, no text.",
    "i2v": "The fox turns its head. Leaves sway in the breeze. Slow dolly in, smooth and steady. Keep the fox unchanged.",
}


def ids(text, kind, **kw):
    return [p[0] for p in pf.missing(text, kind, **kw)]


def test_the_formulas_are_the_ones_the_library_shows():
    page = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", (ROOT / "web/index.html").read_text(encoding="utf-8"))))
    for name, formula, parts in pf.FORMULAS.values():
        assert formula in page, name
        assert len(parts) == formula.count("[")


@pytest.mark.parametrize("kind", sorted(FULL))
def test_a_prompt_with_every_part_passes(kind):
    assert ids(FULL[kind], kind) == []
    assert pf.report(FULL[kind], kind)["message"] == ""


def test_missing_parts_are_named_with_the_formula():
    rep = pf.report("A red fox.", "t2i")
    assert rep["missing"] == ["Action", "Setting", "Lighting", "Style / Medium", "Technical Details"]
    assert "Text to Image formula" in rep["message"] and pf.FORMULAS["t2i"][1] in rep["message"]
    assert "action" not in ids("A red fox.", "t2i", skip=("action",))


def test_a_negative_prompt_is_the_constraints_part():
    text = "Keep the car the same, change the color to blue, soft light"
    assert ids(text, "i2i") == ["constraints"]
    assert ids(text, "i2i", negative="blurry") == []
    assert ids(text + "\n\nNegative: blurry", "i2i") == []


def test_the_video_auditor_holds_a_clip_to_its_formula():
    res = video_prompt_audit.audit_video_prompt("The fox turns its head.", characters=["Fox"], duration=4)
    found = [f for f in res["findings"] if f["kind"] == "formula"]
    assert len(found) == 1 and "Environmental motion" in found[0]["message"]
    assert "Subject action" not in found[0]["message"].split("Formula:")[0]
    assert "Pace:" in res["prompt"]
    again = video_prompt_audit.audit_video_prompt(res["prompt"], characters=["Fox"], duration=4,
                                                  motion_text="The fox turns its head.")
    assert again["prompt"] == res["prompt"]
    ok = video_prompt_audit.audit_video_prompt(FULL["i2v"], characters=["Fox"], duration=4)
    assert not [f for f in ok["findings"] if f["kind"] == "formula"]


def test_text_to_video_uses_its_own_formula():
    res = video_prompt_audit.audit_video_prompt("A red fox runs.", duration=4, formula="t2v")
    msg = next(f["message"] for f in res["findings"] if f["kind"] == "formula")
    assert "Text to Video formula" in msg and "no Setting" in msg


def test_picked_models_warn_per_row():
    rows = [{"prompt": FULL["t2i"]}, {"prompt": "A red fox."}]
    out = single_prompts.formula_warnings("image", rows, 1)
    assert len(out) == 1 and "row 2" in out[0]


@pytest.mark.parametrize("text, acts", [
    ("His tail thumps the floor twice", True), ("The ship skims just above the lake", True),
    ("Judah gobbles the cheese cube", True), ("Geysers erupt from the surface", True),
    ("The emerald case is placed on a solid oak table in all shots", False), ("No changes needed", False),
])
def test_a_clips_action_is_recognized(text, acts):
    assert ("action" not in ids(text, "i2v")) is acts


def _project(tmp_path, shot, prompts=None):
    """A project with one shot, whose files are where the steps keep them."""
    pd = step_layout.project_path(tmp_path / "demo")
    for path, doc in ((pd / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. FOREST - DAWN", "shots": [shot]}]}),
                      (pd / "keyframes_v2.json", {"prompts": prompts or {}})):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return pd


def _formula_issues(step, pd):
    run = step_standards._Run(step, False)
    step_standards._CHECKS[step](pd, "demo", run)
    return [i["issue"] for i in run.issues if "formula" in i["issue"]]


def test_step_18_holds_a_keyframe_to_text_to_image(tmp_path):
    pd = _project(tmp_path, {"n": 1, "characters": ["Fox"], "action": "The fox"}, {"S001-01": "Fox, red fur."})
    found = " ".join(_formula_issues(18, pd))
    assert "Text to Image formula" in found and "no Action" in found


def test_step_19_holds_a_built_clip_to_image_to_video(tmp_path):
    pd = _project(tmp_path, {"n": 1, "characters": ["Fox"], "action": "The fox turns its head"})
    found = _formula_issues(19, pd)
    assert len(found) == 1 and "S001-01" in found[0] and "no Environmental motion" in found[0]
    assert "no Subject action" not in found[0]
    pd = _project(tmp_path, {"n": 1, "characters": ["Fox"], "action": "The fox turns its head as leaves sway in the breeze"})
    assert _formula_issues(19, pd) == []
