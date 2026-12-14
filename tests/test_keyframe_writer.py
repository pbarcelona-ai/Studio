"""Step 18: the local AI writes a keyframe prompt, and rewrites it for a change said in plain words (the model is faked here)."""
import json
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bookkit  # noqa: E402
import step_layout  # noqa: E402
from studio_app import keyframe_writer as kw  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

GOOD = ("RED FOX crouches low in the tall golden grass of the open field, its eyes fixed on the far tree line. Golden key light from the left "
        "rakes across the grass tips and leaves soft shadows. Medium shot at eye level on a 50mm lens. The style is a 3d animated feature film.")


@pytest.fixture
def ai(tmp_path, monkeypatch):
    """The project, and a model that gives the queued answers; `ai.asked` keeps what it was sent."""
    root = step_layout.project_path(tmp_path / "demo")
    book = {"characters": [{"id": "red_fox", "name": "RED FOX", "token": "small red fox"},
                           {"id": "black_panther", "name": "BLACK PANTHER", "token": "large black panther"}], "locations": [], "props": []}
    shots = [{"n": 1, "type": "MS", "characters": ["RED FOX"], "action": "The fox crouches in the tall golden grass",
              "lighting": "golden key light from the left"},
             {"n": 2, "type": "WS", "characters": [], "action": "The grass lies still", "lighting": "soft sunset light"}]
    for path, doc in ((root / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. OPEN FIELD - DAY", "shots": shots}]}),
                      (bookkit.continuity_file(root), book)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")

    class Model:
        answers: list = []
        asked: list = []

    m = Model()
    m.answers, m.asked = [], []

    def chat(_model, messages):
        m.asked.append(messages)
        text = m.answers.pop(0) if len(m.answers) > 1 else m.answers[0]
        return {"prompt": text, "changed": "Changed it."}

    monkeypatch.setattr(kw, "project_dir", lambda slug, kind="book": root)
    monkeypatch.setattr(kw, "writer", lambda: {"running": True, "id": "fake:1b", "gb": 1.0, "thinks": False})
    monkeypatch.setattr(kw, "_rendering", lambda: False)
    monkeypatch.setattr(kw, "_loaded", lambda _m: True)
    monkeypatch.setattr(kw.engines, "on_gpu", lambda *a: nullcontext())
    monkeypatch.setattr(kw, "_chat", chat)
    return m


def ask(fn, **body):
    return fn(Request(query={}, body={"project": "demo", "shot": "S001-01", **body}))


def test_the_model_gets_only_the_shots_own_facts(ai):
    ai.answers = [GOOD]
    res = ask(kw.write)
    assert not res["fallback"] and GOOD in res["prompt"]
    facts = ai.asked[0][1]["content"]
    assert "RED FOX" in facts and "PANTHER" not in facts


def test_a_stranger_is_sent_back_then_corrected(ai):
    ai.answers = [GOOD + " BLACK PANTHER watches.", GOOD]
    res = ask(kw.write)
    assert len(ai.asked) == 2 and "BLACK PANTHER" in ai.asked[1][-1]["content"]
    assert not res["fallback"] and "PANTHER" not in res["prompt"]


def test_a_text_that_never_passes_is_replaced_by_studios_own(ai):
    ai.answers = [GOOD + " BLACK PANTHER watches."]
    res = ask(kw.write)
    assert len(ai.asked) == kw.TRIES and res["fallback"] and res["notes"]
    assert "RED FOX" in res["prompt"] and "PANTHER" not in res["prompt"]


def test_an_empty_shot_says_so(ai):
    ai.answers = ["The tall golden grass of the open field lies still under soft sunset light. Wide shot at eye level on a 24mm lens. "
                  "The style is a 3d animated feature film."]
    assert ask(kw.write, shot="S001-02")["prompt"].startswith("EMPTY FRAME")


def test_a_change_keeps_the_picture_labels(ai):
    ai.answers = [GOOD.replace("from the left", "from the right")]
    res = ask(kw.revise, prompt="Image 1 is RED FOX. " + GOOD, change="light from the right")
    assert res["prompt"].startswith("Image 1 is RED FOX. ") and "from the right" in res["prompt"]
    assert "Image 1 is" not in ai.asked[0][1]["content"]                 # the model never sees what it must not touch


def test_a_change_that_brings_in_a_stranger_is_refused(ai):
    ai.answers = [GOOD + " BLACK PANTHER watches."]
    with pytest.raises(PlanError, match="left as it is.*BLACK PANTHER"):
        ask(kw.revise, prompt=GOOD, change="light from the right")


def test_someone_you_ask_for_may_come_in_and_you_are_told(ai):
    ai.answers = [GOOD + " BLACK PANTHER lies far behind on the hill."]
    res = ask(kw.revise, prompt=GOOD, change="add the panther far behind on the hill")
    assert "BLACK PANTHER" in res["prompt"] and any("Step 13" in n for n in res["notes"])


def test_an_unchanged_text_is_not_a_change(ai):
    ai.answers = [GOOD]
    with pytest.raises(PlanError, match="nothing was changed"):
        ask(kw.revise, prompt=GOOD, change="make it night")


@pytest.mark.parametrize("body, why", [({"prompt": GOOD, "change": " "}, "what should change"), ({"prompt": "", "change": "night"}, "no prompt"),
                                       ({"prompt": GOOD, "change": "x" * 501}, "at most 500"), ({"prompt": GOOD, "change": "night", "shot": "S9"}, "shot list")])
def test_what_cannot_be_done_is_said(ai, body, why):
    ai.answers = [GOOD]
    with pytest.raises(PlanError, match=why):
        ask(kw.revise, **body)


def test_no_model_or_a_render_in_progress_is_said(ai, monkeypatch):
    monkeypatch.setattr(kw, "_rendering", lambda: True)
    with pytest.raises(PlanError, match="rendering now"):
        ask(kw.write)
    monkeypatch.setattr(kw, "writer", lambda: {"running": False, "id": "", "gb": 0, "thinks": False})
    with pytest.raises(PlanError, match="Ollama is not running"):
        ask(kw.write)


def test_a_thing_taken_out_whose_picture_still_goes_along_is_named():
    roles = [{"image": 1, "name": "RED FOX"}, {"image": 3, "name": "flat gray stone"}]
    assert kw.still_sent("the fox from image 1 by the stone from image 3", "the fox from image 1 in the grass", roles) == ["flat gray stone"]
    assert kw.still_sent("the fox from image 1", "the fox from image 1 at night", roles) == []


def test_labels_come_apart_and_together():
    whole = "EMPTY FRAME: nobody is here. Image 1 is the open field set, empty. Image 2 is the gray stone. The grass is still."
    labels, body = kw.split_labels(whole)
    assert labels == "Image 1 is the open field set, empty. Image 2 is the gray stone." and "Image" not in body
    assert kw.join_labels(labels, body) == whole


def test_the_page_has_the_change_box():
    js = (ROOT / "web/static/js/studio_v2.js").read_text(encoding="utf-8")
    assert "card.appendChild(_v2KfChangeRow(shot, ta))" in js
    assert '"/api/keyframe_revise"' in js and '"/api/keyframe_write"' in js
