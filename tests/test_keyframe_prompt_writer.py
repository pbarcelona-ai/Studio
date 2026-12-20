"""The prompt Studio builds itself for a keyframe (Generate Prompt without the local AI) comes from the earlier steps."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bookkit  # noqa: E402
import step_layout  # noqa: E402
from studio_app import keyframe_context, keyframe_store, routes_post  # noqa: E402

SHOTS = [
    {"n": 1, "type": "MS", "characters": ["RED FOX"], "action": "The fox crouches in the tall golden grass",
     "lighting": "golden key light from the left"},
    {"n": 2, "type": "WS", "characters": [], "action": "The grass lies still", "lighting": "soft sunset light"},
]


@pytest.fixture
def pd(tmp_path, monkeypatch):
    root = step_layout.project_path(tmp_path / "demo")
    book = {"characters": [{"id": i, "name": n, "token": t} for i, n, t in (
        ("red_fox", "RED FOX", "small red fox, white chest"), ("black_panther", "BLACK PANTHER", "large black panther"),
        ("grasshopper", "GRASSHOPPER", "small green grasshopper"))], "locations": [], "props": []}
    for path, doc in ((root / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. OPEN FIELD - DAY", "shots": SHOTS}]}),
                      (bookkit.continuity_file(root), book)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": root)

    def no_ai(*a, **k):
        raise AssertionError("an AI was asked to write a keyframe prompt")
    monkeypatch.setattr(bookkit, "llm_json", no_ai)
    return root


def write(shot):
    return routes_post._v2_generate_asset_prompt(routes_post.Request(query={}, body={
        "project": "demo", "kind": "keyframe", "shot": shot, "name": f"{shot} (EXT. OPEN FIELD - DAY)"}))


def test_only_the_shots_own_cast_is_written(pd):
    assert "BLACK PANTHER" in keyframe_context.load_keyframe_project_context("demo", pd)["known_names"]     # the film has more
    text = write("S001-01")["prompt"]
    assert "RED FOX" in text and "golden key light" in text and "open field" in text.lower()
    assert "panther" not in text.lower() and "grasshopper" not in text.lower()


def test_an_empty_shot_has_nobody(pd):
    text = write("S001-02")["prompt"].lower()
    assert text.startswith("empty frame") and not any(w in text for w in ("fox", "panther", "grasshopper"))


def test_a_written_prompt_is_not_marked_as_yours(pd):
    text = write("S001-01")["prompt"]
    meta = {"prompts": {"S001-01": "old words"}, "user_edited": ["S001-01"]}
    keyframe_store.set_prompt(pd, meta, "S001-01", text, default=keyframe_context.default_prompt_for("demo", pd, "S001-01"))
    assert meta["user_edited"] == []                        # so later changes of Steps 02-14 reach it


def test_a_shot_that_is_not_in_the_shot_list_is_named(pd):
    with pytest.raises(routes_post.PlanError, match="S009-01 is not in the Step 14 shot list"):
        write("S009-01")


def test_the_page_sends_the_shot():
    js = (ROOT / "web/static/js/studio_v2.js").read_text(encoding="utf-8")
    assert "getShot: () => shot.id" in js and 'kind: "keyframe", shot: shotId' in js
