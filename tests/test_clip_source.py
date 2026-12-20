"""Step 19: a shot's clip from its keyframe or from text alone, its models, and its prompts (no model runs here)."""
import json
import re
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bookkit  # noqa: E402
import step_layout  # noqa: E402
from studio_app import clip_source as cs, clip_writer as cw, keyframe_writer as kw, routes_get, routes_post  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402

TEXT = ("A wide open field of tall golden grass lies under a low sunset sky. A breeze moves slowly across the grass tips from left to right. "
        "Wide shot with a locked camera. By the end of the clip the grass settles and goes still. The style is a 3d animated feature film. "
        "Warm golden light comes from the left. The framing and the place stay the same.")
MOTION = ("The fox crouches lower in the grass. The grass sways gently around it. The camera stays locked. The motion is slow and steady. "
          "The fox's fur and the field stay exactly the same.")


@pytest.fixture
def film(tmp_path, monkeypatch):
    """S001-01 shows the fox, S001-02 shows nobody."""
    root = step_layout.project_path(tmp_path / "demo")
    shots = [{"n": 1, "type": "MS", "seconds": 3, "characters": ["RED FOX"], "action": "The fox crouches in the tall golden grass"},
             {"n": 2, "type": "WS", "seconds": 2.5, "characters": [], "action": "A breeze moves across the grass", "lighting": "soft sunset light"}]
    cast = [{"id": "red_fox", "name": "RED FOX", "token": "small red fox"}, {"id": "black_panther", "name": "BLACK PANTHER", "token": "panther"}]
    for path, doc in ((root / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. OPEN FIELD - DAY", "shots": shots}]}),
                      (bookkit.continuity_file(root), {"characters": cast, "locations": [], "props": []})):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def folder(name, kind="book"):
        return root if kind == "book" else tmp_path / "prompts" / name

    monkeypatch.setattr(cs, "project_dir", folder)
    monkeypatch.setattr(routes_post, "pdir", folder)
    monkeypatch.setattr(routes_get, "pdir", folder)
    monkeypatch.setenv("STUDIO_CAST_CHECK", "0")
    return root


@pytest.fixture
def ai(monkeypatch):
    answers: list = []
    monkeypatch.setattr(kw, "writer", lambda: {"running": True, "id": "fake:1b", "gb": 1.0, "thinks": False})
    monkeypatch.setattr(kw, "_rendering", lambda: False)
    monkeypatch.setattr(kw, "_loaded", lambda _m: True)
    monkeypatch.setattr(kw.engines, "on_gpu", lambda *a: nullcontext())
    monkeypatch.setattr(kw, "_chat", lambda _m, _msgs: {"prompt": answers.pop(0) if len(answers) > 1 else answers[0], "changed": "Changed it."})
    return answers


@pytest.fixture
def drawn(monkeypatch):
    """Text to video is faked: what it was asked to draw."""
    calls: list = []

    def make(model, prompt, out, **more):
        calls.append({"model": model, "prompt": prompt, **more})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"x" * 200)

    monkeypatch.setattr(cs, "make_text_clip", make)
    return calls


def req(**body):
    return Request(query={}, body={"project": "demo", **body})


def shots_of(root):
    got = routes_get._v2_keyframes(Request(query={"project": "demo"}, body={}))
    return got, {s["id"]: s for sc in got["scenes"] for s in sc["shots"]}


# ---- the choice
def test_only_a_shot_with_nobody_in_it_can_be_made_from_text(film):
    with pytest.raises(PlanError, match="RED FOX"):
        cs._clip_source(req(shot="S001-01", source="text"))
    assert cs._clip_source(req(shot="S001-02", source="text"))["source"] == "text"
    with pytest.raises(PlanError, match="not in the shot list"):
        cs._clip_source(req(shot="S009-01", source="text"))
    with pytest.raises(PlanError, match="keyframe or text"):
        cs._clip_source(req(shot="S001-02", source="picture"))


def test_a_shot_that_gets_a_character_goes_back_to_its_keyframe(film):
    cs.keep(film, "S001-01", source="text", prompt=TEXT)          # kept when nobody was in it
    assert cs.chosen("demo", film, "S001-01") == "keyframe"
    cs.keep(film, "S001-02", source="text")
    assert cs.chosen("demo", film, "S001-02") == "text"


def test_the_shot_list_says_what_each_clip_is_made_from(film):
    got, by_id = shots_of(film)
    assert got["total_shots"] == 2 and by_id["S001-02"]["text_ok"] and not by_id["S001-01"]["text_ok"]
    cs.keep(film, "S001-02", source="text", prompt=TEXT)
    got, by_id = shots_of(film)
    assert got["total_shots"] == 1                                # it needs no keyframe
    assert by_id["S001-02"]["clip_source"] == "text" and by_id["S001-02"]["text_prompt"] == TEXT
    assert by_id["S001-01"]["clip_source"] == "keyframe"


# ---- the render
def test_a_shot_set_to_text_is_drawn_from_its_text(film, drawn):
    cs.keep(film, "S001-02", source="text", prompt=TEXT)
    res = routes_post._v2_video_render(req(id="S001-02", text_model="ltx_video"))
    assert drawn == [{"model": "ltx_video", "prompt": TEXT, "seconds": 2.5, "seed": res["seed_used"], "negative": ""}]
    assert res["source"] == "text" and res["notes"] == [] and (film / "videos" / "S001-02.mp4").is_file()
    assert not (film / "keyframes" / "S001-02.png").exists()      # no stand-in keyframe is made


def test_an_empty_text_prompt_is_written_first_and_kept(film, drawn, ai):
    ai.append(TEXT)
    routes_post._v2_video_render(req(id="S001-02", source="text", text_model="cogvideox"))
    assert drawn[0]["prompt"] == TEXT and drawn[0]["model"] == "cogvideox"
    assert cs.load(film)["S001-02"] == {"source": "text", "prompt": TEXT, "negative_prompt": ""}


def test_text_to_video_is_refused_for_a_shot_with_a_character(film, drawn):
    with pytest.raises(PlanError, match="RED FOX"):
        routes_post._v2_video_render(req(id="S001-01", source="text", prompt=TEXT))
    assert drawn == []


def test_the_motion_prompt_and_the_text_prompt_are_kept_apart(film, drawn):
    (film / "video_prompts.json").write_text(json.dumps({"S001-02": {"prompt": "grass sways", "negative_prompt": ""}}), encoding="utf-8")
    routes_post._v2_video_render(req(id="S001-02", source="text", prompt=TEXT, negative_prompt="people", text_model="cogvideox"))
    assert json.loads((film / "video_prompts.json").read_text(encoding="utf-8"))["S001-02"]["prompt"] == "grass sways"
    _got, by_id = shots_of(film)
    assert by_id["S001-02"]["motion_prompt"] == "grass sways" and by_id["S001-02"]["text_negative_prompt"] == "people"


def test_a_shot_without_a_keyframe_is_not_made_up(film, drawn):
    with pytest.raises(PlanError, match="no keyframe yet"):
        routes_post._v2_video_render(req(id="S001-02"))
    assert not (film / "keyframes" / "S001-02.png").exists() and drawn == []


def test_the_step_19_check_reads_a_text_shot_by_the_text_to_video_formula(film):
    from studio_app import step_standards as st

    class Run:
        def __init__(self):
            self.said = []

        def flag(self, _shot, text, **_more):
            self.said.append(text)

    def said(prompt):
        cs.keep(film, "S001-02", source="text", prompt=prompt)
        run = Run()
        st._step19(film, "demo", run)
        return [x for x in run.said if x.startswith("S001-02") and "formula" in x]

    assert said(TEXT) == []
    assert "Text to Video" in said("grass moves")[0]


def test_a_named_model_that_cannot_run_is_an_error_not_a_still(film, monkeypatch):
    from PIL import Image

    from local_runners import wan_diffusers_runner
    (film / "keyframes").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 90), (90, 70, 20)).save(film / "keyframes" / "S001-01.png")
    monkeypatch.setattr(wan_diffusers_runner.WanDiffusersRunner, "is_installed", lambda self: False)
    with pytest.raises(PlanError, match="wan_diffusers made no clip"):
        routes_post._v2_video_render(req(id="S001-01", engine="wan_diffusers"))


def test_the_clip_comes_out_of_its_own_prompt_set(film, tmp_path, monkeypatch):
    seen = {}

    def plan(opt, _write):
        seen.update(opt)
        return [{"argv": ["python3", "scripts/run_local_model.py", opt["model"], "1", "1"], "env": {"PROJECT": opt["set"]}}]

    def stream(argv, *, env, on_line, **_more):
        made = tmp_path / "prompts" / env["PROJECT"] / "videos" / argv[2] / "shot-0001.mp4"
        made.parent.mkdir(parents=True)
        made.write_bytes(b"c" * 200)
        assert argv[0] == sys.executable and on_line(" 50%|#####     | 2/4 [01:09<01:07, 33.85s/it]") and not on_line("CUDA out of memory")
        return 0, []

    monkeypatch.setattr(cs.single_prompts, "prompt_plan", plan)
    monkeypatch.setattr(cs.engines, "on_gpu", lambda *a: nullcontext())
    monkeypatch.setattr(cs.engines, "_stream", stream)
    out = tmp_path / "out" / "clip.mp4"
    cs.make_text_clip("cogvideox", "One line.\nTwo lines.", out, seconds=3, seed=5)
    assert out.read_bytes() == b"c" * 200 and seen["prompts"] == "One line. Two lines."
    assert not (tmp_path / "prompts" / seen["set"]).exists()
    monkeypatch.setattr(cs.engines, "_stream", lambda *a, **k: (1, ["CUDA out of memory"]))
    with pytest.raises(PlanError, match="CUDA out of memory"):
        cs.make_text_clip("cogvideox", "One line.", out, seconds=3, seed=5)
    assert out.read_bytes() == b"c" * 200                         # the earlier clip is left as it was
    with pytest.raises(PlanError, match="not a text to video model"):
        cs.make_text_clip("wan2gp", "One line.", out, seconds=3, seed=5)


def test_a_pika_clip_is_cut_to_the_shot_without_its_sound(film, tmp_path, monkeypatch):
    from local_runners import pika_flex
    asked = []
    monkeypatch.setattr(pika_flex, "problem", lambda *_a: "")
    monkeypatch.setattr(pika_flex, "make_clip", lambda *_a, out_mp4, **_k: out_mp4.write_bytes(b"r" * 200))

    def ffmpeg(args, **_more):
        asked.append(args)
        Path(args[-1]).write_bytes(b"p" * 200)

    monkeypatch.setattr(cs.pipeline_engines, "ffmpeg", ffmpeg)
    pic, out = tmp_path / "k.png", tmp_path / "S001-01.mp4"
    with pytest.raises(PlanError, match="no keyframe"):
        cs.pika_clip("pika_h3_flex", pic, "x", out, seconds=3, seed=1, profile={})
    pic.write_bytes(b"k")
    cs.pika_clip("pika_h3_flex", pic, "x", out, seconds=3, seed=1, profile={})
    assert out.read_bytes() == b"p" * 200 and "-an" in asked[0] and asked[0][asked[0].index("-t") + 1] == "3.000"
    assert sorted(p.name for p in tmp_path.glob("*.mp4")) == [out.name] and not list(tmp_path.glob(".pika_*"))


# ---- the prompts
def test_the_ai_writes_a_prompt_for_each_source(film, ai):
    ai.append(TEXT)
    res = cw.clip_prompt(req(shot="S001-02", source="text"))
    assert res["prompt"] == TEXT and res["model"] == "fake:1b" and res["notes"] == []
    ai[:] = [MOTION]
    assert cw.clip_prompt(req(shot="S001-01", source="keyframe"))["prompt"] == MOTION


def test_a_stranger_in_the_text_is_not_accepted(film, ai):
    ai.append(TEXT + " BLACK PANTHER walks by.")
    res = cw.clip_prompt(req(shot="S001-02", source="text"))
    assert res["fallback"] and "PANTHER" not in res["prompt"]     # Studio's own prompt, and why
    assert "BLACK PANTHER" in res["notes"][0]


def test_studios_own_text_prompt_follows_the_formula(film):
    words = cw.built_text(cs.plan_of("demo", film, "S001-02"), film)
    assert cw._wrong(words, "text", cast=[], everyone=["RED FOX"]) == ([], [])


def test_studios_own_text_prompt_says_nothing_of_other_shots(film):
    plan = cs.plan_of("demo", film, "S001-02")
    plan["shot"] = {**plan["shot"], "composition": "Opens on a dissolve from the previous scene. The horizon runs low. Same geography as shot 1."}
    words = cw.built_text(plan, film)
    assert "The horizon runs low." in words and "dissolve" not in words and "shot 1" not in words


def test_a_rewrite_changes_the_given_prompt(film, ai):
    ai.append(MOTION.replace("stays locked", "slowly pushes in"))
    res = cw.clip_prompt(req(shot="S001-01", source="keyframe", prompt=MOTION, change="the camera pushes in"))
    assert "pushes in" in res["prompt"] and res["changed"] == "Changed it."
    ai[:] = [MOTION]
    with pytest.raises(PlanError, match="nothing was changed"):
        cw.clip_prompt(req(shot="S001-01", source="keyframe", prompt=MOTION, change="the camera pushes in"))
    with pytest.raises(PlanError, match="no prompt to change"):
        cw.clip_prompt(req(shot="S001-01", source="keyframe", prompt="", change="the camera pushes in"))


# ---- the page
def test_the_page_offers_both_model_lists_and_the_rewrite_button():
    html = (ROOT / "web/index.html").read_text(encoding="utf-8")
    js = (ROOT / "web/static/js/studio_v2.js").read_text(encoding="utf-8")
    engines = re.search(r'<select id="v2LocalVideoEngine".*?</select>', html, re.S).group(0)
    assert {"auto", "wan_diffusers", "wan2gp", "wan2gp_standard", "pika_h3_flex", "pika_h3_flex_turbo", "ltx25_uncensored", "comfyui",
            "local_animatic"} == \
        set(re.findall(r'value="([^"]+)"', engines))
    assert 'id="v2TextVideoModel"' in html and 'mine: "v2TextVideoModel"' in (ROOT / "web/static/js/create_anything.js").read_text(encoding="utf-8")
    assert js.count('go.textContent = "✏️ Rewrite prompt"') == 2 and "qwen3.8:27b" in js and kw.PREFERRED[0] == "qwen3.8"


def test_with_no_text_to_video_model_kept_here_the_clip_says_to_use_its_keyframe(film, drawn):
    """2026-12-20: Wan 2.2 T2V removed from this computer; no other text to video model is kept, so there is no default."""
    assert cs.DEFAULT_TEXT_MODEL == "" and "wan22_t2v_a14b_lightning" not in cs.text_models()
    with pytest.raises(PlanError, match="keyframe"):
        routes_post._v2_video_render(req(id="S001-02", source="text", prompt=TEXT))
    assert drawn == []
