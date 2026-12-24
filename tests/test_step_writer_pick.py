"""A writer step's Run button sends the model its own pull-down shows, not the shared writer box (#cmodel), which holds
whatever another step last set. Step 05 showed Qwen3.8-27B (the automatic pick) and ran qwen4:latest."""
import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")


def _handler_after(marker: str, span: int = 600) -> str:
    i = JS.index(marker)
    return JS[i:i + span]


def test_the_helper_reads_the_steps_own_pick():
    body = JS[JS.index("async function v2WriterForStep"):]
    body = body[:body.index("\n  }\n")]
    assert "/api/v2_step_hardware" in body
    assert "info.effective" in body and 'info.category !== "llm"' in body
    assert "claude_model: model" in body


def test_each_writer_step_button_uses_its_own_pick():
    for marker, step in (("Building genre-aware story prompt", 1), ("Starting coverage analysis for", 5),
                         ("Starting story breakdown & beat sheet", 7), ("AI rewriting scene…", 8),
                         ("Starting continuity book generation for", 9),
                         ("Starting continuity book & set extraction", 13), ("director's shot list generation", 14)):
        near = _handler_after(marker)
        assert f"await v2WriterForStep({step})" in near, f"Step {step:02d} still sends the shared writer box"


def test_the_effective_pick_splits_into_engine_and_model():
    # "local|koboldcpp/<name>" -> engine local, model koboldcpp/<name> (bookkit sends it to KoboldCpp)
    eff = "local|koboldcpp/Qwen3.8-27B-UD-Q4_K_M"
    engine, model = eff.split("|")
    assert engine == "local" and re.fullmatch(r"[A-Za-z0-9._:/\[\]-]+", model)
