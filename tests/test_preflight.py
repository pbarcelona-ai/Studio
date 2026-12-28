"""#21: the final check before Step 23 (clips, lines in their shots, words on screen, loudness) and #22: it stops
Make Full Film when it finds a problem."""
import shutil
import subprocess

import pytest

from studio_app import autopilot_run, preflight


def test_caption_and_credit_words():
    assert preflight._NEVER.search("Star Trek fan art by Donny Versiga")
    assert preflight._NEVER.search("U.S.S. ENTERPRISE NCC-1701-E Deck 01 Main Bridge")
    assert not preflight._NEVER.search("MOM")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_loudness_is_measured(tmp_path):
    wav = tmp_path / "m.wav"
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=4", "-af", "volume=-30dB", str(wav)], check=True)
    probs, lufs = preflight.check_loudness(tmp_path.parent / tmp_path.name)  # no mix there: reported
    assert probs and lufs is None
    assert preflight.loudness(wav) < -30


def test_text_on_screen_follows_the_look(monkeypatch, book):
    monkeypatch.setattr(preflight, "_script_words", lambda pd: {"mom"})
    from studio_app import cast_check, routes_post
    monkeypatch.setattr(routes_post, "_film_timeline", lambda pd: [(book / "S001-01.mp4", 3.0)])
    monkeypatch.setattr(routes_post, "_shot_entry", lambda pd, sid: {"characters": ["MOM"]})
    monkeypatch.setattr(preflight, "_frame", lambda mp4, out: out)
    monkeypatch.setattr(preflight, "_read_text", lambda png: ["MOM", "SALE TODAY", "fan art by someone"])
    monkeypatch.setattr(cast_check, "project_look", lambda pd: "pixar_3d")
    probs, read = preflight.check_text(book)
    assert read == 1 and [p["text"].split(":")[0] for p in probs] == ["words on screen the script does not call for",
                                                                       "a caption, credit or watermark on screen"]
    monkeypatch.setattr(cast_check, "project_look", lambda pd: "comic_ink")      # the look letters its own pictures
    probs, _ = preflight.check_text(book)
    assert [p["text"].split(":")[0] for p in probs] == ["a caption, credit or watermark on screen"]


def test_make_full_film_stops_on_the_final_check(monkeypatch):
    """A problem of the final check is an error of Step 23, and the film is not made."""
    said, calls = [], []
    monkeypatch.setattr(autopilot_run, "_say", said.append)

    def call(method, path, body=None):
        calls.append(path)
        return {"problems": [{"kind": "clip", "shot": "S011-04", "text": "the picture is 0.1 s"}]} if path == "/api/v2_preflight" else {}
    monkeypatch.setattr(autopilot_run, "_call", call)

    class Film:
        slug, aspect = "demo", "16:9"
        ok: set[str] = set()

        def accepted(self, key):
            return self.ok
    autopilot_run._p23_film(Film())
    assert calls == ["/api/v2_preflight"] and "  ✗ S011-04: the picture is 0.1 s" in said
    Film.ok = {"final:clip:S011-04"}                             # the user accepted it: the film is made
    monkeypatch.setattr(autopilot_run, "_audit", lambda *a: True)
    autopilot_run._p23_film(Film())
    assert "/api/v2_export_make" in calls
