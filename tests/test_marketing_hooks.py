"""Step 23's Marketing hooks: what the writer is told, the checks of its lines, the chosen ones, and the kit that takes them (no model runs)."""
import json
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import marketing  # noqa: E402
import step_layout  # noqa: E402
from studio_app import keyframe_writer as kw, marketing_hooks as mh  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

GIVEN = "The fox checks the stone. 2 eyes open."


def _put(f, doc):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def film(tmp_path, monkeypatch):
    root = step_layout.project_path(tmp_path / "demo")
    root.mkdir()
    for n, text in enumerate(("The fox trots past the stone at dawn.", "The panther lies in the grass and waits.", "THE ENDING: the fox is safe in the burrow."), 1):
        _put(root / "screenplay" / f"scene-S00{n}.json", {"heading": f"EXT. FIELD {n}", "elements": [{"type": "action", "text": text}]})
    _put(root / "readin" / "coverage.json", {"logline": "The fox escapes in the end.", "genre": "Thriller", "tone": "Tense",
                                             "characters": [{"name": "Fox", "role": "protagonist", "description": "from chase to escape"}]})
    monkeypatch.setattr(mh, "project_dir", lambda _n, _k="book": root)
    return root


@pytest.fixture
def ai(monkeypatch):
    """Answers in order; a function gets the messages."""
    answers, asked = [], []

    def answer(_model, messages, schema, **_k):
        asked.append(json.loads(messages[1]["content"]))
        if "weak" in schema["properties"]:
            return next((answers.pop(i) for i, a in enumerate(answers) if "weak" in a), {"weak": []})
        return next((answers.pop(i) for i, a in enumerate(answers) if "weak" not in a), {})

    monkeypatch.setattr(kw, "writer", lambda: {"running": True, "id": "fake:1b", "gb": 1.0, "thinks": False})
    monkeypatch.setattr(kw, "_rendering", lambda: False)
    monkeypatch.setattr(kw, "_loaded", lambda _m: True)
    monkeypatch.setattr(mh.engines, "on_gpu", lambda *a: nullcontext())
    monkeypatch.setattr(kw, "answer", answer)
    return answers, asked


def _lines(*texts):
    return [{"text": t, "angle": "stakes", "why": "It asks who wins."} for t in texts]


def _req(**body):
    return Request(query={}, body={"project": "demo", **body})


def test_the_ending_is_not_told(film):
    told = json.dumps(mh.facts(film))
    assert "trots past the stone" in told and "THE ENDING" not in told
    assert "escapes in the end" not in told and "from chase to escape" not in told and "Fox (protagonist)" in told


def test_no_story_is_said(tmp_path):
    with pytest.raises(PlanError, match="Step 08"):
        mh.facts(tmp_path)


@pytest.mark.parametrize(("raw", "out"), [('"The fox waits."', "The fox waits."), ("The fox — alone", "The fox, alone"),
                                          ("The fox waits #film \U0001f98a", "The fox waits"), ("A red-orange fox", "A red-orange fox"), (None, "")])
def test_clean(raw, out):
    assert mh.clean(raw) == out


@pytest.mark.parametrize("text", ["", "The award-winning fox", "Based on a true story", "9 lives left", "word " * 13])
def test_lines_that_are_refused(text):
    assert mh.problems("tagline", text.strip(), GIVEN)[0]


@pytest.mark.parametrize("text", ["An epic fox", "In a world of grass", "It's not a stone. It's a trap."])
def test_lines_that_are_weak(text):
    assert mh.problems("tagline", text, GIVEN)[0] == [] and mh.problems("tagline", text, GIVEN)[1]


def test_good_line_and_numbers_of_the_story():
    assert mh.problems("tagline", "The fox checked the stone. 2 eyes opened.", GIVEN) == ([], [])


def test_write_retries_what_is_wrong_and_saves(film, ai):
    answers, asked = ai
    answers += [{"tagline": _lines("The fox checked the stone.", "Now streaming: the fox", "An epic fox")},
                {"tagline": _lines("The panther waited.", "The fox checked the stone.", "The grass went quiet.")}]
    res = mh.write(_req(kinds=["tagline"]))
    assert [x["text"] for x in res["options"]["tagline"]] == ["The fox checked the stone.", "The panther waited.", "The grass went quiet."]
    assert res["short"] == [] and any("streaming" in w for w in asked[1]["WRONG LAST TIME"])
    assert (film / "steps" / "23_premiere" / "marketing" / "hooks.json").is_file()


def test_weak_lines_are_offered_with_a_note_when_nothing_better_comes(film, ai):
    answers, _ = ai
    answers += [{"tagline": _lines("An epic fox")}] * 3
    res = mh.write(_req(kinds=["tagline"]))
    assert "hype" in res["options"]["tagline"][0]["note"] and res["short"] == ["Tagline"]


def test_review_rewrites_only_what_it_can_point_at(film, ai):
    answers, _ = ai
    answers += [{"tagline": _lines("The fox checked the stone.", "Red and black.", "The grass went quiet.")},
                {"weak": [{"n": 1, "problem": "flat", "quote": "words that are not there", "rewrite": "No."},
                          {"n": 2, "problem": "vague", "quote": "Red and black", "rewrite": "The fox never saw the eyes."},
                          {"n": 3, "problem": "flat", "quote": "quiet", "rewrite": "An epic silence"}, {"n": 99, "problem": "flat", "quote": "x", "rewrite": "y"}]}]
    rows = mh.write(_req(kinds=["tagline"]))["options"]["tagline"]
    assert [x["text"] for x in rows] == ["The fox checked the stone.", "The fox never saw the eyes.", "The grass went quiet."]
    assert rows[0]["note"] == "" and "Red and black" in rows[1]["was"] and rows[1]["note"] == "" and rows[1]["why"] == "" and rows[2]["note"] == mh.WEAK["flat"]


def test_nothing_usable_keeps_what_was_there(film, ai):
    _put(marketing.hooks_path(film), {"options": {"tagline": _lines("Old line.")}, "chosen": {}})
    with pytest.raises(PlanError, match="kept"):
        mh.write(_req(kinds=["tagline"]))
    assert marketing.load_hooks(film)["options"]["tagline"][0]["text"] == "Old line."
    with pytest.raises(PlanError, match="not a kind"):
        mh.write(_req(kinds=["haiku"]))


def test_choose_edit_and_stop(film):
    def chosen(**b):
        return mh._choose(_req(**b))["chosen"][b["kind"]]
    assert chosen(kind="tagline", text="One.") == ["One."] and chosen(kind="tagline", text="Two.") == ["Two."]
    for t in ("a", "b", "c"):
        chosen(kind="teaser", text=t)
    assert chosen(kind="teaser", text="B2", old="b") == ["a", "B2", "c"]
    assert chosen(kind="teaser", text="d") == ["B2", "c", "d"] and chosen(kind="teaser", text="c", on=False) == ["B2", "d"]
    for bad in ({"kind": "haiku", "text": "x"}, {"kind": "post", "text": " "}, {"kind": "post", "text": "x" * 301}):
        with pytest.raises(PlanError):
            mh._choose(_req(**bad))


def test_the_kit_takes_the_chosen_lines(film):
    plan = {"title": "T", "tagline": "old", "teasers": [{"shots": [], "caption": f"t{i}"} for i in range(3)], "poster": {"row": 1, "text": "old"},
            "thumbnail": {"row": 2, "text": "old"}, "posts": ["p1", "p2"]}
    assert marketing.with_hooks(film, plan) is plan and marketing.with_hooks(film, {}) == {}
    _put(marketing.hooks_path(film), {"chosen": {"tagline": ["new"], "teaser": ["first"], "poster": ["new poster"], "post": ["n1"], "youtube_title": ["yt"]}})
    got = marketing.with_hooks(film, plan)
    assert got["tagline"] == "new" and [t["caption"] for t in got["teasers"]] == ["first", "t1", "t2"] and got["posts"] == ["n1", "p2"]
    assert got["poster"] == {"row": 1, "text": "new poster"} and got["thumbnail"]["text"] == "old" and got["youtube_title"] == "yt"
    assert plan["teasers"][0]["caption"] == "t0" and plan["tagline"] == "old"


def test_a_broken_file_is_no_hooks(film):
    for text in ("{", "[]", '{"options": [], "chosen": {"tagline": "x"}}'):
        marketing.hooks_path(film).parent.mkdir(parents=True, exist_ok=True)
        marketing.hooks_path(film).write_text(text, encoding="utf-8")
        assert marketing.load_hooks(film) == {"options": {}, "chosen": {}, "model": ""}


def test_page():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert all(html.count(f'id="{i}"') == 1 for i in ("v2HooksCard", "bV2Hooks", "bV2HooksStop", "v2HooksStatus", "v2HooksList"))
    assert html.index("marketing_hooks.js") < html.index("/js/studio_v2.js")
