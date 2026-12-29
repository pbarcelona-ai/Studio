"""What was brought over from the studio-pipeline-overhaul branch: short pasted screenplays, a timeline without music, blank
white clips, and hard pixels in the finished film."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

import edl
import film_settings
import screenplay_import
import sources
from studio_app import cast_check, clip_qc

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")

ONE_SCENE = "The Robin\nby A. Writer\n\nINT. WORKSHOP - NIGHT\nMarta winds the bird.\n\nMARTA\nFly, little one.\n"
COLONS = "INT. BRIDGE\nTommy grips the wheel.\nTOMMY: Hold on!\nJUDAH (V.O.): Woof.\nThe ship shakes.\nEXT. SATURN\nRings.\nTOMMY: We made it.\n"


@pytest.mark.parametrize("text", [
    ONE_SCENE, COLONS,
    "EXT. OPEN FIELD - DUSK\n\nA red fox trots in and looks at the stone.\n",                       # nobody speaks
    "int. kitchen - day\n\nMom sets out lunch.\n",
])
def test_a_short_screenplay_is_one(text):
    assert sources.looks_like_screenplay(text)


@pytest.mark.parametrize("text", [
    "A lighthouse keeper finds a door in the sea.",
    "Int the morning she left. Ext was the word on the door.\n\nTOM: he never said it.",
    "TOMMY: Hold on!\nJUDAH: Woof.",                                                                # no scene
    "It was a long day. " * 40 + "\n\nINT. KITCHEN - DAY\n\nMom sets out lunch.\n",                # a story that quotes one
    "INT. KITCHEN - DAY\n\n" + "She walked on through the snow and thought of home. " * 200,        # a book under one heading
    "INT is short for interior\n\nand EXT for exterior.",
])
def test_a_story_is_not(text):
    assert not sources.looks_like_screenplay(text)


def test_a_pasted_screenplay_keeps_its_scenes_and_lines():
    doc = sources.from_idea(COLONS)
    assert doc.kind == "screenplay"
    scenes = doc.metadata["scenes"]
    assert [s["heading"] for s in scenes] == ["INT. BRIDGE", "EXT. SATURN"]
    said = [(e["character"], e["text"]) for s in scenes for e in s["elements"] if e["type"] == "dialogue"]
    assert said == [("TOMMY", "Hold on!"), ("JUDAH", "Woof."), ("TOMMY", "We made it.")]
    assert "The ship shakes." in [e["text"] for e in scenes[0]["elements"] if e["type"] == "action"]
    assert sources.from_idea("A fox and a stone.").kind == "idea"


def test_the_same_from_a_text_file(tmp_path):
    f = tmp_path / "s.txt"
    f.write_text(COLONS, encoding="utf-8")
    scenes = screenplay_import.parse_script_file(screenplay_import.screenplay_text_file(tmp_path, f))
    assert [s["heading"] for s in scenes] == ["INT. BRIDGE", "EXT. SATURN"]
    assert [e["text"] for s in scenes for e in s["elements"] if e["type"] == "dialogue"] == ["Hold on!", "Woof.", "We made it."]


def test_the_usual_layout_changes_no_word():
    for text in (ONE_SCENE, COLONS, "INT. A - DAY\n\nTITLE: Ten years later\n\nCUT TO:\n\nSIGN: Keep out\n"):
        assert sources.usual_layout(text).split() == text.replace("TOMMY:", "TOMMY").replace("(V.O.):", "(V.O.)").replace("SIGN:", "SIGN").split()
    assert "TITLE: Ten years later" in sources.usual_layout("INT. A - DAY\n\nTITLE: Ten years later\n")
    assert sources.usual_layout(ONE_SCENE.replace("by A. Writer", "by: A. Writer")).count("by: A. Writer") == 1


def test_a_warning_the_computer_speaks_is_not_a_character():
    text = "INT. BRIDGE - NIGHT\n\nCOMPUTER\nWARNING: core breach.\n\nSIGN: Keep out\n\nTOMMY\nRun!\n"
    assert sources.usual_layout(text) == text
    said = [(e["character"], e["text"]) for e in sources.from_idea(text).metadata["scenes"][0]["elements"] if e["type"] == "dialogue"]
    assert said == [("COMPUTER", "WARNING: core breach."), ("TOMMY", "Run!")]


# ---------------------------------------------------------------- the timeline without music
@pytest.fixture
def film(tmp_path):
    (tmp_path / "shots").mkdir()
    (tmp_path / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [
        {"id": s, "shots": [{"n": 1, "seconds": 3, "type": "MS", "action": "x"}]} for s in ("S001", "S002")]}), encoding="utf-8")
    return tmp_path


def _music(pd):
    return edl.fitted(pd)["cuts"]["main"]["tracks"]["music"]


def test_music_is_in_the_timeline_until_someone_says_no(film):
    assert len(_music(film)) == 2
    (film / "film.pstudio").write_text(json.dumps({"slug": "film"}), encoding="utf-8")
    film_settings.put(film, "make_film.music", "none", by="user")
    assert _music(film) == []


@pytest.mark.parametrize("name,doc", [("postprod_v2.json", {"mix": {"score": False}}), ("sound_design_v2.json", {"score": {"mood": "none"}}),
                                      ("sound_design_v2.json", {"score": {"prompt": "Silent, no music"}})])
def test_a_film_made_without_music_shows_none(film, name, doc):
    (film / name).write_text(json.dumps(doc), encoding="utf-8")
    assert _music(film) == []


def test_the_users_music_volumes_come_back_with_the_music(film):
    edl.assemble(film)
    edl.apply(film, "volume", {"target": _music(film)[0]["id"], "volume": 0.4})
    (film / "postprod_v2.json").write_text(json.dumps({"mix": {"score": False}}), encoding="utf-8")
    edl.save(film, edl.fitted(film))
    assert _music(film) == []
    (film / "postprod_v2.json").write_text(json.dumps({"mix": {"score": True}}), encoding="utf-8")
    assert [m["volume"] for m in _music(film)] == [0.4, 1.0]


def test_a_score_the_user_uploaded_stays(film):
    edl.assemble(film)
    d = edl.load(film)
    d["cuts"]["main"]["tracks"]["music"] = [{"id": "m-score", "attach": "S001", "offset": 0.0, "seconds": None, "volume": 1.0, "ref": 0, "whole": True}]
    edl.save(film, d)
    (film / "postprod_v2.json").write_text(json.dumps({"mix": {"score": False}}), encoding="utf-8")
    assert [m["id"] for m in _music(film)] == ["m-score"]


# ---------------------------------------------------------------- pictures
def _clip(out, graph, seconds=3):
    subprocess.run([shutil.which("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", graph, "-t", str(seconds), "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def _paper(path, lines):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (320, 180), "white")
    if lines:
        ImageDraw.Draw(im).line((20, 90, 300, 90), fill="black", width=1)
    else:
        im.paste((90, 120, 60), (0, 60, 320, 180))
    im.save(path)
    return path


@ffmpeg
def test_a_clip_gone_white_is_found_and_a_line_drawing_is_not(tmp_path):
    fading = _clip(tmp_path / "w.mp4", "testsrc2=s=160x90:r=24,fade=out:st=0:d=0.8:color=white")
    scene, drawing = _paper(tmp_path / "scene.png", False), _paper(tmp_path / "lines.png", True)
    assert any("blank white" in p for p in clip_qc.check(fading, 3.0, keyframe=scene))
    assert any("blank white" in p for p in clip_qc.check(fading, 3.0))
    on_paper = _clip(tmp_path / "l.mp4", "color=white:s=320x180:r=24,drawbox=x=20:y=90:w=260:h=2:color=black:t=fill")
    assert not any("white" in p for p in clip_qc.check(on_paper, 3.0, keyframe=drawing))
    assert not any("white" in p for p in clip_qc.check(_clip(tmp_path / "ok.mp4", "testsrc2=s=160x90:r=24"), 3.0, keyframe=scene))


@ffmpeg
@pytest.mark.parametrize("look,hard", [("pixel_art_16bit", True), ("live_action", False)])
def test_pixel_art_keeps_hard_edges_in_the_film(film, monkeypatch, look, hard):
    from PIL import Image

    from studio_app import routes_post as rp
    from studio_app.api import Request
    (film / "global_params.json").write_text(json.dumps({"look": look}), encoding="utf-8")
    (film / "videos").mkdir()
    for s in ("S001-01", "S002-01"):
        _clip(film / "videos" / f"{s}.mp4", "color=black:s=160x90:r=24,drawbox=x=80:y=0:w=80:h=90:color=white:t=fill")
    monkeypatch.setattr(rp, "pdir", lambda *_a, **_k: film)
    rp._v2_export_make(Request(query={}, body={"project": "film", "target": "master_mp4"}))
    shot = film / "f.png"
    subprocess.run([shutil.which("ffmpeg"), "-y", "-v", "error", "-ss", "1", "-i", str(film / "films" / "master_cut.mp4"), "-frames:v", "1", str(shot)], check=True)
    with Image.open(shot) as im:
        row = [im.convert("L").getpixel((x, 540)) for x in range(900, 1020)]
    assert (sum(20 < v < 235 for v in row) <= 3) is hard


@pytest.mark.parametrize("seen", ["toy", "person", "creature", "robot"])
def test_a_toy_of_the_cast_may_look_like_a_robot_or_a_person(seen):
    toy = {"name": "KIBBLE", "kind": "toy", "who": "tin toy cat", "nouns": {"cat"}, "colours": set(), "hair": set()}
    robot = {"name": "BOLT", "kind": "robot", "who": "tall robot", "nouns": {"robot"}, "colours": set(), "hair": set()}
    fig = {"kind": seen, "what": f"small {seen}", "colour": "", "hair": ""}
    bolt = {"kind": "robot", "what": "tall robot", "colour": "", "hair": ""}
    assert cast_check.compare({"figures": [fig]}, [toy]) == []
    assert cast_check.compare({"figures": [bolt, fig]}, [toy, robot]) == []
    assert cast_check.compare({"figures": [bolt, fig, dict(bolt)]}, [toy, robot])                    # one robot too many is still one
