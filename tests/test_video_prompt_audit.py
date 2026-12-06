"""The video prompt auditor (studio_app/video_prompt_audit.py) and its use in Step 19 and Single Prompts video."""
from __future__ import annotations

import json

from studio_app import routes_post, video_prompt_audit as va
from studio_app.api import Request

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00"
       b"\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x8b\x88\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


def test_it_removes_what_makes_the_model_invent_and_adds_the_lock():
    a = va.audit_video_prompt("A girl pours tea for her grandmother, then a crowd of villagers cheers. Cut to the garden. "
                              "masterpiece, 8k. AUDIO: birdsong", characters=["Mia", "Gran"], duration=4)
    p = a["prompt"]
    assert "Cut to the garden" not in p and "masterpiece" not in p and "birdsong" not in p
    kinds = {f["kind"]: f["fixed"] for f in a["findings"]}
    assert kinds == {"sound": True, "filler": True, "cut": True, "extra_people": False, "camera": True}
    assert "SCENE LOCK:" in p and "Only Mia and Gran appear, each exactly once" in p and "Camera: locked" in p
    assert "Liquids flow downward" in p and "PHYSICS:" in p                       # pouring tea: the liquid rule
    assert va.audit_video_prompt(p, characters=["Mia", "Gran"], duration=4)["prompt"] == p   # idempotent


def test_rules_and_negations_are_not_findings():
    a = va.audit_video_prompt("The fox sits by the fire. Avoid: extra people, cuts, text. No jump cuts.", duration=4)
    assert not [f for f in a["findings"] if f["kind"] in ("cut", "extra_people", "text")], a["findings"]


def test_physics_follow_the_action_not_the_template_wording():
    tmpl = "Keep hands, feet, and solid props grounded. Secondary motion (hair, fabric, props) settles naturally."
    a = va.audit_video_prompt(f"Rain runs down the glass in steady rivulets. {tmpl}",
                              motion_text="Rain runs down the glass in steady rivulets")
    assert a["physics"] == ["liquid"]                                             # not "run", not "cloth" or "hold"
    b = va.audit_video_prompt("x", motion_text="The boy leaps off the rock and lands in the stream")
    assert b["physics"][:2] == ["jump", "liquid"]
    c = va.audit_video_prompt("x", motion_text="Judah flops heavily, chin on his paws")
    assert set(c["physics"]) == {"sit", "animal"}


def test_long_prompts_are_shortened_so_the_lock_is_read():
    action = "Tommy drags the big book into his lap and flips pages slowly while Judah watches. " * 3
    long = ("Animate the keyframe. " + "Preserve the wardrobe and lighting. " * 30 + f"\n{action}"
            "\nKeep hands, feet, and solid props physically grounded with zero sliding, clipping, or shape drift."
            f"\nESSENTIAL SEQUENCE: opening → {action} → hold.\nSTYLE: smooth. Avoid: extra people, text, watermarks.")
    a = va.audit_video_prompt(long, characters=["TOMMY", "JUDAH"], duration=4, motion_text=action)
    assert "ESSENTIAL SEQUENCE" not in a["prompt"] and "Avoid:" not in a["prompt"]
    assert any(f["kind"] == "shortened" for f in a["findings"])
    assert a["prompt"].rstrip().splitlines()[-2].startswith("SCENE LOCK:")


def _book(tmp_path, monkeypatch):
    monkeypatch.setattr(routes_post, "ROOT", tmp_path)
    pd = routes_post.pdir("bk", "book")
    (pd / "shots").mkdir(parents=True, exist_ok=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "heading": "EXT. MEADOW - DAY", "shots": [
        {"n": 1, "seconds": 4, "movement": "static", "characters": ["FOX"],
         "action": "The fox leaps at a grasshopper and lands in the tall grass", "expression": "focused"}]}]}), encoding="utf-8")
    (pd / "keyframes").mkdir(parents=True, exist_ok=True)
    (pd / "keyframes" / "S001-01.png").write_bytes(PNG)
    return pd


def test_step19_render_without_a_prompt_sends_the_audited_motion_prompt(tmp_path, monkeypatch):
    """Before, no prompt meant "Cinematic shot S001-01", and the batch sent the still keyframe prompt."""
    pd = _book(tmp_path, monkeypatch)
    sent = {}

    class Wan:
        def __init__(self, *a, **k):
            pass

        def is_installed(self):
            return True

        def i2v_model_id(self, *, standard=False):
            return "wan2gp:wan22-i2v-lightning"

        def cancel(self):
            pass

        def run(self, spec, on_progress=None):
            sent.update(spec)
            raise RuntimeError("stop here")                    # the prompt is what this test checks

    class NoDiffusers:
        def __init__(self, *a, **k):
            pass

        def is_installed(self):
            return False

    import local_runners.wan2gp_runner as wr
    import local_runners.wan_diffusers_runner as wd
    monkeypatch.setattr(wr, "Wan2GPRunner", Wan)
    monkeypatch.setattr(wd, "WanDiffusersRunner", NoDiffusers)
    try:
        res = routes_post._v2_video_render(Request(query={}, body={"project": "bk", "id": "S001-01", "engine": "wan2gp"}))
    except Exception:  # noqa: BLE001 - the animatic fallback may need ffmpeg; the prompt was already sent
        res = None
    p = sent["prompt"]
    assert "The fox leaps at a grasshopper" in p and "Cinematic shot" not in p
    assert "Only FOX appears, each exactly once" in p and "A jump loads first" in p
    assert "AUDIO:" not in p                                    # Wan makes no sound
    saved = list((pd / "steps").rglob("*.txt")) if (pd / "steps").is_dir() else []
    assert any("SCENE LOCK:" in f.read_text(encoding="utf-8") for f in saved), saved
    if res:
        assert res["prompt_audit"]["physics"][0] == "jump" and res["prompt_audit"]["summary"].startswith("Prompt auditor:")


def test_beat_prompt_route_returns_the_audited_prompt(tmp_path, monkeypatch):
    _book(tmp_path, monkeypatch)
    res = routes_post._v2_beat_motion_prompt(Request(query={}, body={"project": "bk", "shot_id": "S001-01"}))
    assert "SCENE LOCK:" in res["prompt"] and "AUDIO:" in res["prompt"]          # kept: copied to engines with sound
    assert res["prompt_audit"]["physics"][0] == "jump"
