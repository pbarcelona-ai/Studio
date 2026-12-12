"""Create Anything's Length and Seed boxes reach every video model: the planner's CSV row, then each model's own script."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import make_video  # noqa: E402
from studio_app import single_prompts  # noqa: E402
from studio_app.config import I2V_MODELS, VIDEO_MODELS  # noqa: E402

MODELS = [m for m in VIDEO_MODELS if m not in I2V_MODELS and m in make_video.MODELS]


class _Generator:
    def __init__(self, *_):
        pass

    def manual_seed(self, seed):
        self.seed = seed
        return self


class _Torch:
    Generator = _Generator
    bfloat16 = "bf16"


class _Embedding:
    def to(self, *_):
        return self


def _run(model, row):
    """(frames of the clip, its rate, the seed used) from the model's real generate(), with a stand-in for the GPU pipeline."""
    asked = {}

    def pipe(**kw):
        asked.update(kw)
        frames = [Image.new("RGB", (8, 8), (i, i, i)) for i in range(kw["num_frames"])]
        return type("Out", (), {"frames": [frames]})

    ns = {"torch": _Torch, "pipe": pipe, "NEGATIVE": ""}
    ns["_EMB"] = {(p + row["prompt"], ""): (_Embedding(), _Embedding()) for p in ("", "nsfwsks, ")}
    exec(make_video.MODELS[model]["config"], ns)
    exec(make_video.MODELS[model]["gen"], ns)
    clip = ns["generate"](row, ns["opt"](row, "seed", 1))
    return clip, ns["FPS"], asked["generator"].seed


@pytest.mark.parametrize("seconds", [2, 4, 7, 12])
@pytest.mark.parametrize("model", MODELS)
def test_every_video_model_makes_the_asked_length_with_the_asked_seed(model, seconds):
    row, = single_prompts.prompt_rows({"prompts": "a kite", "opts": {"seconds": seconds, "seed": 77}}, "s", "video", model, 1)
    clip, fps, seed = _run(model, {k: str(v) for k, v in row.items()})            # as read back from the CSV
    assert abs(len(clip) / fps - seconds) <= 0.25 and seed == 77


def test_the_list_covers_the_default_and_cogvideox():
    assert {"wan22_t2v_a14b_lightning", "cogvideox", "ltx_video", "hunyuan_video_15"} <= set(MODELS)


def test_a_typed_number_of_frames_wins_and_no_length_keeps_the_models_own():
    row, = single_prompts.prompt_rows({"prompts": "a kite", "opts": {"seconds": 7, "frames": 33}}, "s", "video", "wan", 1)
    assert row["frames"] == 33 and "seconds" not in row
    row, = single_prompts.prompt_rows({"prompts": "a kite", "opts": {}}, "s", "video", "cogvideox", 1)
    assert "seconds" not in row and len(_run("cogvideox", row)[0]) == 49


def test_a_slowed_clip_keeps_its_first_and_last_frame():
    clip, _, _ = _run("cogvideox", {"prompt": "x", "seconds": "12"})
    v = [int(np.asarray(f)[0, 0, 0]) for f in clip]
    assert len(v) == 96 and v[0] == 0 and v[-1] == 48 and v == sorted(v)


def test_the_length_is_kept_in_a_set_that_had_none(tmp_path):
    f = tmp_path / "all_shots.csv"
    for opts in ({}, {"seconds": 5}):
        rows = single_prompts.prompt_rows({"prompts": "a kite", "opts": opts}, "s", "video", "wan", 1)
        single_prompts.append_rows(f, single_prompts.VIDEO_COLS + (["seconds"] if opts else []), rows)
    assert [r["seconds"] for r in single_prompts.read_csv_rows(f)] == ["", "5"]
