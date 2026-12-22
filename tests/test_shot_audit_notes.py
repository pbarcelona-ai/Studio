"""#4: the Step 14 audit is done by the writer model, never writes a note about a change into a shot ("Updated to…",
"ensure…", "Shot 3…"), and keeps what it changed (before / after) so the change can be read and undone."""
from unittest import mock

from studio_app import early_prompt_audit, shot_continuity_audit


def scene():
    return {"id": "S001", "heading": "INT. KITCHEN - DAY", "shots": [
        {"n": 1, "composition": "Mom stands at the counter by the window, the kettle beside her.", "props": ["kettle"]},
        {"n": 2, "composition": "Tommy in the doorway, Judah at his knee, the counter behind them.", "props": []}]}


def run(fixes):
    sc = scene()
    with mock.patch.object(early_prompt_audit, "_call_ai_json", return_value=({"fixes": fixes}, "ollama:writer")) as ask:
        out, engine = shot_continuity_audit.audit_scene_shots_llm(sc)
    assert ask.called and engine == "ollama:writer"
    return sc, out


def test_a_change_note_is_never_written_into_a_shot():
    note = "Updated to ensure the kettle from Shot 1 stays on the counter for continuity, Tommy in the doorway."
    sc, out = run([{"n": 2, "field": "composition", "composition": note}])
    assert sc["shots"][1]["composition"].startswith("Tommy in the doorway")
    assert out[0]["needs_user_decision"] and out[0]["options"][0]["replacement_text"] == note


def test_a_real_fix_is_applied_with_its_before_and_after():
    new = "Tommy in the doorway, Judah at his knee, the counter and the kettle behind them."
    sc, out = run([{"n": 2, "field": "composition", "composition": new}])
    assert sc["shots"][1]["composition"] == new
    assert out[0]["fixed"] and out[0]["after"]["composition"] == new
    assert out[0]["before"]["composition"].startswith("Tommy in the doorway, Judah at his knee, the counter behind")


def test_change_notes_are_recognised():
    for t in ("Updated to show the box", "Ensure Judah stays left", "Shot 3 now has the remote", "changed from the sofa",
              "the mug, as per shot 2"):
        assert shot_continuity_audit.is_change_note(t), t
    for t in ("Tommy kneels beside the box, the rain on the window behind him.", "A wide shot of the bridge."):
        assert not shot_continuity_audit.is_change_note(t), t
