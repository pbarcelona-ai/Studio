"""Step 12's line-up at true sizes (scripts/size_scale.py): cut-outs measured and scaled, not drawn."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import size_scale as ss  # noqa: E402


def _sheet(path: Path, fig_h: int, colour=(150, 60, 40), light_patch: bool = False) -> Path:
    """A 512x512 studio picture: a backdrop that darkens toward the floor, one figure standing on it."""
    im = Image.new("RGB", (512, 512))
    d = ImageDraw.Draw(im)
    for y in range(512):
        g = 235 - int(40 * y / 511)                 # the sweep: lighter at the top
        d.line([(0, y), (511, y)], fill=(g, g, g))
    top = 480 - fig_h
    d.rectangle([220, top, 290, 480], fill=colour)
    if light_patch:                                 # a light cheek inside the figure
        d.rectangle([240, top + 10, 260, top + 30], fill=(232, 232, 232))
    im.save(path)
    return path


def _project(tmp_path: Path, items: list[tuple[str, str, float]]) -> tuple[Path, Path]:
    pd = tmp_path / "p"
    t = pd / "turnarounds"
    t.mkdir(parents=True)
    (pd / "sizes.json").write_text(json.dumps({"items": [
        {"name": n, "kind": k, "size": {"w": 0.3, "d": 0.3, "h": h}, "source": "script"} for n, k, h in items]}), encoding="utf-8")
    return pd, t


def test_the_cutout_is_the_figure_without_the_floor(tmp_path):
    cut = ss.cutout(_sheet(tmp_path / "a.png", 300, light_patch=True))
    assert cut is not None
    assert abs(cut.height - 301) <= 4 and abs(cut.width - 71) <= 4      # the darker floor rows are backdrop too
    assert cut.getpixel((30, 20))[3] > 200                               # the light cheek stays


def test_a_blank_picture_has_no_cutout(tmp_path):
    p = tmp_path / "b.png"
    Image.new("RGB", (200, 200), (230, 230, 230)).save(p)
    assert ss.cutout(p) is None


def test_the_front_view_of_the_first_outfit(tmp_path):
    _sheet(tmp_path / "sam_outfit2_front.png", 200)
    _sheet(tmp_path / "sam_outfit1_front.png", 200)
    assert ss.front_picture(tmp_path, "Sam").name == "sam_outfit1_front.png"
    _sheet(tmp_path / "sam_front.png", 200)
    assert ss.front_picture(tmp_path, "Sam").name == "sam_front.png"
    assert ss.front_picture(tmp_path, "Rex") is None


def test_the_lineup_scales_each_figure_to_its_real_height(tmp_path):
    pd, t = _project(tmp_path, [("SAM", "person", 1.10), ("MAX", "toy", 0.12), ("REX", "animal", 0.60)])
    for n in ("sam", "max", "rex"):
        _sheet(t / f"{n}_front.png", 400)                   # every sheet fills its frame the same: no size cue
    got = ss.lineup(pd, ["Sam", "Max", "Rex"], t)
    assert got["status"] == "ok" and Path(got["path"]).is_file()
    px = {f["name"]: f["px"] for f in got["figures"]}
    assert px["Sam"] == round(ss.FILL * ss.CANVAS_H)                      # the tallest fills 80%
    assert px["Max"] / px["Sam"] == pytest.approx(0.12 / 1.10, abs=0.01)
    assert px["Rex"] / px["Sam"] == pytest.approx(0.60 * ss.HEAD_ABOVE_SHOULDER / 1.10, abs=0.01)


def test_characters_without_a_size_or_a_picture_are_left_out(tmp_path):
    pd, t = _project(tmp_path, [("SAM", "person", 1.10), ("MAX", "toy", 0.12)])
    _sheet(t / "sam_front.png", 400)
    _sheet(t / "dot_front.png", 400)
    got = ss.lineup(pd, ["Sam", "Max", "Dot"], t)
    assert got["status"] == "skipped"
    assert {x["name"]: x["why"] for x in got["left_out"]} == {"Max": "no front view in Step 12", "Dot": "no size in Step 08"}


def test_white_clothes_and_a_letter_stay_and_the_floor_shadow_goes(tmp_path):
    pytest.importorskip("cv2")
    from PIL import ImageFilter
    im = Image.new("RGB", (600, 600), (190, 190, 192))
    shade = Image.new("L", im.size, 0)
    ImageDraw.Draw(shade).ellipse((60, 520, 330, 560), fill=90)
    im.paste((120, 120, 125), (0, 0), shade.filter(ImageFilter.GaussianBlur(14)))
    d = ImageDraw.Draw(im)
    d.rectangle((250, 100, 350, 200), fill=(225, 170, 140))      # head
    d.rectangle((230, 200, 370, 360), fill=(150, 30, 40))        # red jumper
    d.rectangle((280, 250, 320, 300), fill=(245, 245, 245))      # with a white letter
    d.rectangle((195, 200, 230, 330), fill=(245, 245, 245))      # a white sleeve
    d.rectangle((240, 360, 360, 540), fill=(30, 40, 90))         # trousers
    im.save(tmp_path / "a.png")
    cut = ss.cutout(tmp_path / "a.png")
    assert abs(cut.width - 176) <= 8 and abs(cut.height - 441) <= 8       # the shadow at the left is not in it
    alpha = cut.getchannel("A")
    assert alpha.getpixel((105, 175)) > 200 and alpha.getpixel((15, 160)) > 200
