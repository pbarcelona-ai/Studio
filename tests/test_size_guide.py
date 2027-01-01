"""The size guide: how big somebody is in a set's picture, and the picture and prompt a keyframe is drawn from."""
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

import shot_list
from studio_app import routes_post, size_guide
from studio_app.api import Request
from studio_app.common import PlanError

# a camera 1.5 m up with its horizon at 0.3: a door of 2 m at 0.55 and a chair of 0.8 m at 0.9
DOOR = {"label": "Door", "x": 0.4, "foot": 0.55, "top": 0.55 - 2 * 0.25 / 1.5, "height_m": 2.0}
CHAIR = {"label": "Chair", "x": 0.8, "foot": 0.9, "top": 0.9 - 0.8 * 0.6 / 1.5, "height_m": 0.8}


@pytest.fixture
def pd(tmp_path, monkeypatch):
    for d in ("assets/sets", "assets/turnarounds"):
        (tmp_path / d).mkdir(parents=True)
    Image.new("RGB", (1600, 900), (120, 110, 100)).save(tmp_path / "assets/sets/den.png")
    for n, colour in (("sam", (200, 20, 20)), ("rex", (20, 20, 200))):
        im = Image.new("RGBA", (300, 900), (0, 0, 0, 0))
        ImageDraw.Draw(im).rectangle((0, 0, 299, 899), fill=(*colour, 255))
        im.save(tmp_path / f"assets/turnarounds/{n}_front.png")
    monkeypatch.setattr(size_guide, "heights", lambda pd: {"sam": {"m": 1.0, "stated": True, "animal": False},
                                                            "rex": {"m": 0.5, "stated": False, "animal": True}})
    monkeypatch.setattr(size_guide, "_cut", lambda pd, png: png)
    monkeypatch.setattr(routes_post, "pdir", lambda *a: tmp_path)
    return tmp_path


def _save(**body):
    return size_guide._set_scale(Request(body={"project": "demo", "name": "Den", "view_id": "main", **body}))


def _plan(pd, **shot):
    sets, t = pd / "assets/sets/den.png", pd / "assets/turnarounds"
    return {"shot": {"type": "WS", "action": "Sam and Rex wait.", **shot}, "cast": ["SAM", "REX"], "props": [], "set": "DEN",
            "heading": "INT. DEN - DAY", "roles": [
        {"image": 1, "role": "character", "name": "SAM", "path": str(t / "sam_front.png"), "label": "Image 1 is SAM."},
        {"image": 2, "role": "character", "name": "REX", "path": str(t / "rex_front.png"), "label": "Image 2 is REX."},
        {"image": 3, "role": "set", "name": "DEN", "path": str(sets), "label": "Image 3 is the den set, empty."}]}


def test_the_scale_comes_from_the_marks():
    two = size_guide.solve([DOOR, CHAIR])
    assert two == {"horizon": pytest.approx(0.3, abs=1e-3), "camera_m": pytest.approx(1.5, abs=1e-2)}
    assert size_guide.solve([DOOR]) == pytest.approx(two, abs=1e-2)            # one mark: the usual camera height
    assert size_guide.share(two, 0.9, 1.0) == pytest.approx(0.4, abs=1e-2)
    assert size_guide.solve([]) is None
    with pytest.raises(ValueError, match="nearer"):
        size_guide.solve([{**DOOR, "height_m": 0.5}, CHAIR])
    assert [size_guide.words(m) for m in (1.067, 0.152, 0.3048)] == ["3 feet 6 inches", "6 inches", "1 foot"]


def test_the_scale_is_kept_for_that_picture_only(pd):
    assert _save()["marks"] == [] and size_guide.scale_of(pd, pd / "assets/sets/den.png") is None
    _save(marks=[DOOR, CHAIR], floor=[[0.3, 0.9], [0.7, 0.9]])
    (pd / "assets/sets/den_baseline.png").write_bytes((pd / "assets/sets/den.png").read_bytes())
    assert size_guide.scale_of(pd, pd / "assets/sets/den_baseline.png")["floor"] == [[0.3, 0.9], [0.7, 0.9]]
    with pytest.raises(PlanError, match="on the floor"):
        _save(marks=[DOOR, CHAIR], floor=[[0.3, 0.1], [0.7, 0.9]])
    Image.new("RGB", (1600, 900), (1, 2, 3)).save(pd / "assets/sets/den.png")
    assert size_guide.scale_of(pd, pd / "assets/sets/den.png") is None and _save()["older_picture"]
    assert _save(marks=[])["marks"] == [] and not _save()["older_picture"]


def test_the_guide_has_everyone_at_their_true_size_and_place(pd):
    assert "Set scale" in size_guide.for_shot(pd, _plan(pd))["why"]
    _save(marks=[DOOR, CHAIR], floor=[[0.3, 0.9], [0.7, 0.9]])
    g = size_guide.make(pd, _plan(pd), "S001-01")
    sam, rex = (next(f for f in g["figures"] if f["name"] == n) for n in ("SAM", "REX"))
    assert sam["part"] == pytest.approx(0.4, abs=0.01) and rex["part"] == pytest.approx(0.26, abs=0.01)    # a head over 0.5 m
    im = Image.open(g["path"])                       # the layout puts the second character to the left: Sam is at 0.6
    assert im.getpixel((int(0.6 * 1600), int(0.52 * 900)))[0] > 180 and im.getpixel((int(0.6 * 1600), int(0.48 * 900)))[0] < 130
    _save(marks=[DOOR, CHAIR], floor=[[0.49, 0.9], [0.51, 0.9]])                 # too narrow for two: side by side
    boxes = sorted(f["box"] for f in size_guide.compose(pd / "assets/sets/den.png", [
        {**f, "picture": f["cut_path"], "height_m": f["stands_m"]} for f in size_guide.for_shot(pd, _plan(pd))["figures"]],
        size_guide.scale_of(pd, pd / "assets/sets/den.png"), pd / "x.png")["figures"])
    assert boxes[0][2] <= boxes[1][0] + 0.005
    pic = size_guide.digest(pd / "assets/sets/den.png")
    moved = size_guide.for_shot(pd, _plan(pd, size_spots={"pic": pic, "at": {"SAM": [0.8, 0.6]}}))["figures"]
    assert [(f["x"], f["y"]) for f in moved if f["name"] == "SAM"] == [(0.8, 0.6)]
    other = size_guide.for_shot(pd, _plan(pd, size_spots={"pic": "another", "at": {"SAM": [0.8, 0.6]}}))["figures"]
    assert other[0]["x"] != 0.8                                                 # places in another picture do not count
    one = _plan(pd, type="MS")
    one["roles"].pop(1)
    assert size_guide.make(pd, one, "S001-02")["figures"][0]["part"] > 0.8
    both = Image.open(size_guide.make(pd, _plan(pd, type="MS"), "S001-02")["path"]).resize((160, 90))
    seen = [both.getpixel((x, y)) for x in range(160) for y in range(90)]
    assert any(p[0] > 180 and p[2] < 60 for p in seen) and any(p[2] > 180 and p[0] < 60 for p in seen)     # nobody cut out
    assert size_guide.make(pd, _plan(pd, type="CU"), "S001-03") is None
    assert size_guide.make(pd, _plan(pd, size_spots={"off": True}), "S001-01") is None


def test_the_guide_goes_first_and_the_pictures_keep_their_names():
    roles = [{"image": 1, "role": "character", "label": "Image 1 is SAM."}, {"image": 2, "role": "set", "label": "Image 2 is the den set, empty."},
             {"image": 3, "role": "prop", "label": "Image 3 is the box."}]
    guide = {"path": Path("g.png"), "figures": [{"name": "SAM", "role": "character", "height_m": 1.067, "part": 0.33}]}
    text, refs = size_guide.apply("Image 1 is SAM. Image 2 is the den set, empty. Image 3 is the box. In the den from image 2, "
                                  "SAM from image 1 opens the box from image 3.", [Path("s"), Path("d"), Path("b")], roles, guide, "DEN")
    assert [p.name for p in refs] == ["g.png", "s", "b"]
    assert "Image 2 is SAM. " in text and "den from image 1, SAM from image 2 opens the box from image 3" in text
    assert "empty" not in text and "SAM is 3 feet 6 inches tall and takes up about a third" in text


def test_places_are_kept_with_the_shot_and_4b_is_not_given_the_guide(tmp_path):
    shot = {"type": "WS", "lens_mm": 24, "height": "eye", "movement": "static", "seconds": 4, "action": "Sam waits."}
    kept = shot_list.clean_shot({**shot, "size_spots": {"pic": "abc", "at": {"SAM": [0.5, 1.7]}}}, 1)
    assert kept["size_spots"] == {"pic": "abc", "at": {"SAM": [0.5, 1.0]}}
    assert shot_list.clean_shot({**shot, "size_spots": {"off": True}}, 1)["size_spots"] == {"off": True}
    assert "size_spots" not in shot_list.clean_shot({**shot, "size_spots": None}, 1)
    assert not routes_post._size_guide_model_ok(tmp_path, "S001-01")            # nothing picked: 4B draws
    (tmp_path / "step_models.json").write_text(json.dumps({"18": "flux2-klein-9b"}))
    assert routes_post._size_guide_model_ok(tmp_path, "S001-01") and not routes_post._size_guide_model_ok(tmp_path, "S001-01", "flux2-klein-4b")


def test_a_picture_with_no_scale_says_where_to_set_it(pd, monkeypatch):
    from studio_app import shot_compiler
    _save()                                                                  # lists the den's main picture
    monkeypatch.setattr(shot_compiler, "plan_shot", lambda *a, **k: _plan(pd))
    got = size_guide._size_guide(Request(body={"project": "demo", "shot_id": "S001-01"}))
    assert "no scale" in got["why"] and got["scale_at"] == {"name": "DEN", "view": "main", "label": "Main view"}
    assert size_guide._scale_at(pd, pd / "assets/sets/nowhere.png") is None  # a picture no set lists
    _save(marks=[DOOR, CHAIR], floor=[[0.3, 0.9], [0.7, 0.9]])
    got = size_guide._size_guide(Request(body={"project": "demo", "shot_id": "S001-01"}))
    assert got["scale_at"] is None and got["figures"]
