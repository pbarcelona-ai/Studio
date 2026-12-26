"""#5: a black, fade or title shot is a card made with ffmpeg (never the image model), and a keyframe prompt cannot name
a character who is not in the shot."""
import json
import shutil
import subprocess

import pytest

from studio_app import card_shots, prompt_review


@pytest.mark.parametrize("shot,kind", [
    ({"composition": "Hold on black."}, "black"),
    ({"action": "FADE OUT."}, "black"),
    ({"type": "BLACK"}, "black"),
    ({"composition": 'Title: "Tommy and Judah"'}, "title"),
    ({"composition": "Hold on black.", "characters": ["TOMMY"]}, ""),
    ({"composition": "Tommy stands in a black hoodie."}, ""),
])
def test_card_kinds(shot, kind):
    assert card_shots.card_kind(shot) == kind


def test_title_text():
    assert card_shots.card_text({"composition": 'Title card: "Saturn Bound"'}) == "Saturn Bound"


def test_a_card_is_drawn_and_held(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    png = card_shots.render_png(tmp_path, {"composition": "Hold on black."}, tmp_path / "k.png", (320, 180))
    mp4 = card_shots.render_clip(png, 2.0, tmp_path / "k.mp4")
    err = subprocess.run([shutil.which("ffmpeg"), "-i", str(mp4)], capture_output=True, text=True).stderr
    assert "Duration: 00:00:02" in err


def test_a_card_shot_never_reaches_the_image_model(book, server, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    (book / "shots").mkdir(exist_ok=True)
    (book / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S023", "shots": [
        {"n": 4, "composition": "Hold on black.", "characters": []}]}]}))
    status, out = server.api("POST", "/api/v2_keyframe_render", {"project": "demo", "id": "S023-04",
                                                                  "prompt": "Six characters including Dad and Security Officer Kibble."})
    assert status == 200 and out["model"] == "card"


def test_a_prompt_naming_someone_not_in_the_shot():
    names = ["SECURITY OFFICER MAX", "SAM", "REX"]
    p = "Cartoon still, medium shot. Sam holds the toy. Security Officer Max stands at the far edge of the doorway."
    assert prompt_review.outsiders(p, names, ["SAM", "REX"]) == ["SECURITY OFFICER MAX"]
    # a title makes a character of its own (2026-12-24): MAX in the shot is not Security Officer Max
    assert prompt_review.outsiders(p, names, ["SAM", "MAX"]) == ["SECURITY OFFICER MAX"]
    assert prompt_review.outsiders(p, names, ["SAM", "SECURITY OFFICER MAX"]) == []
    fixed = prompt_review.drop_outsiders(p, ["SECURITY OFFICER MAX"])
    assert fixed == "Cartoon still, medium shot. Sam holds the toy."


def test_a_title_card_in_the_look(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    png = card_shots.render_png(tmp_path, {"composition": 'Title: "Saturn Bound"'}, tmp_path / "t.png", (320, 180))
    assert png.stat().st_size > 500
