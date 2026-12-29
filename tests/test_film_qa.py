"""Quality assurance, levels 1 and 2 (film_qa.py): a sound film passes every step; a fault planted in any step is found; the
runner makes only the faulty item again, at most twice, and never what the user made or approved (autopilot_run.py)."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image

import adaptation
import continuity_book
import screenplay
import shot_sync
import step_layout
import step_reports as sr
import story_facts
import story_traits
from studio_app import attention, autopilot_run, clip_qc, engines, film_qa, film_run
from tests.test_autopilot_run import CFG, studio, tone  # noqa: F401
from tests.test_autopilot_run import film as film_file

SHOTS = ["S001-01", "S001-02", "S002-01"]
LINES = {"S001-01": "Look at the kite, Judah, it is flying!", "S002-01": "Hold the string tight, boy!"}


def picture(p: Path, size=(320, 180), flat=False) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, (90, 90, 90))
    if not flat:
        im = Image.effect_noise(size, 80).convert("RGB")
    im.save(p)


def put(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data) if isinstance(data, bytes) else p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def change(p: Path, fn) -> None:
    d = json.loads(p.read_text(encoding="utf-8"))
    fn(d)
    put(p, d)


def movie(p: Path, seconds=2.0, source="testsrc=s=320x180:r=24") -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([clip_qc._ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", source, "-f", "lavfi", "-i", "sine", "-t", str(seconds),
                    "-pix_fmt", "yuv420p", str(p)], check=True, stdin=subprocess.DEVNULL)


CAST_DIR = ("steps", step_layout.step_folder(11), "characters")
SCENES = {
    "S001": {"heading": "EXT. MEADOW - DAY", "elements": [
        {"type": "action", "text": "TOMMY, a 9-year-old boy with freckles, runs. His kite climbs."},
        {"type": "dialogue", "character": "TOMMY", "text": LINES["S001-01"]}]},
    "S002": {"heading": "EXT. MEADOW - DAY", "elements": [
        {"type": "action", "text": "GUS (70) leans on the fence, his grey beard blowing."},
        {"type": "dialogue", "character": "GUS", "text": LINES["S002-01"]}]}}


@pytest.fixture()
def sound_film(book):
    """A film of three shots, right in every step."""
    pd = book
    story = "Tommy is a 9-year-old boy with freckles. Gus is a man of 70 years old with a grey beard. They fly a yellow kite."
    put(pd / "source_text.txt", story)
    put(pd / "chapters.json", {"chapters": [{"n": 1, "title": "The kite", "file": "chapters/chapter-001.txt", "words": len(story.split())}]})
    put(pd / "chapters" / "chapter-001.txt", story)
    put(pd / "global_params.json", {"look": "pixar_3d", "positives": "soft light, warm colours", "negatives": "blurry, text"})
    put(pd / "production.json", {"target_minutes": 0.1, "aspect": "16:9"})
    put(pd / "readin" / "beats.json", {"acts": [{"name": "Act I", "share": 1.0, "beats": [{"name": "Opening", "description": "Tommy flies his kite."}]}]})
    put(pd / "readin" / "coverage.json", {"logline": "A boy learns from an old man how to fly a kite in a storm before the light goes and the wind drops for good.", "synopsis": story, "verdict": "Recommend", "key_events": ["Tommy flies the kite", "Gus shows him how"]})
    put(story_facts.facts_path(pd), {"characters": [
        {"name": "Tommy", "facts": [{"text": "9-year-old boy"}, {"text": "freckles"}]},
        {"name": "Gus", "facts": [{"text": "70 years old"}, {"text": "a grey beard"}]}], "lines": [{"text": LINES["S001-01"], "speaker": "Tommy"}]})
    cast = [{"name": "Tommy", "token": "a 9-year-old boy with freckles, red shirt"}, {"name": "Gus", "token": "a 70-year-old man with a grey beard, blue coat"}]
    put(continuity_book.continuity_file(pd), {"title": "Demo", "characters": cast, "locations": [{"name": "Meadow", "description": "a wide green meadow"}], "props": []})
    for c in cast:
        put(Path(pd).joinpath(*CAST_DIR, f"{c['name'].lower()}.json"), {"name": c["name"], "description": c["token"]})
    adaptation.save(pd, {"version": 1, "clip_seconds": 2, "runtime_minutes": 0.1, "acts": [], "cut": [], "logline": "", "premise": "", "ending": "",
                         "scenes": [{"id": s, "title": s, "clips": 1, "seconds": 3, "chapters": [1], "summary": "s"} for s in SCENES]})
    for sid, doc in SCENES.items():
        screenplay.save_scene(pd, sid, doc, edited=False)
    shot = {"type": "MS", "camera": "static", "characters": []}
    sl = {"scenes": [{"id": "S001", "heading": "EXT. MEADOW - DAY", "shots": [
        {**shot, "n": 1, "seconds": 2, "action": "Tommy runs with the kite.", "dialogue": f"TOMMY: {LINES['S001-01']}"},
        {**shot, "n": 2, "seconds": 2, "action": "The kite climbs.", "dialogue": ""}]},
        {"id": "S002", "heading": "EXT. MEADOW - DAY", "shots": [
            {**shot, "n": 1, "seconds": 2, "action": "Gus leans on the fence.", "dialogue": f"GUS: {LINES['S002-01']}"}]}]}
    sl["built_from"] = shot_sync.built_from(pd)
    put(pd / "shots" / "shotlist.json", sl)
    for name in ("props/kite", "turnarounds/tommy_front", "sets/meadow"):
        picture(pd / "assets" / f"{name}.png")
    for sid in SHOTS:
        picture(pd / "keyframes" / f"{sid}.png")
        movie(pd / "videos" / f"{sid}.mp4")
        movie(pd / "videos" / "pre_lipsync" / f"{sid}.mp4")
    for sid in LINES:
        put(pd / "audio" / "dialogue" / f"{sid}.wav", tone(2.0))
    put(pd / "audio" / "score" / "master_score.wav", tone(6.0))
    put(pd / "audio" / "foley" / "master_foley.wav", tone(6.0))
    put(pd / "audio" / "mix" / "master_mix.wav", tone(6.0, 0.2))                   # about -16 LUFS
    movie(pd / "films" / "master_cut.mp4", 6.0)
    return pd


VOICES = {"TOMMY": "am_puck", "GUS": "bm_george"}
WANT = {"score": "ace_step", "foley": "mmaudio_video", "voice": "kokoro"}


def ask(path: str):
    """What the Studio's routes say of the film."""
    def url(p):
        return f"/file/demo/{p}"
    return {
        "/api/v2_props_backdrops": {"items": [{"name": "Kite", "image_url": url("assets/props/kite.png")}]},
        "/api/v2_turnarounds": {"characters": [{"name": "Tommy", "outfits": [{"id": "default", "sheet": {}, "views": {"front": {"image_url": url("assets/turnarounds/tommy_front.png")}}}]}]},
        "/api/v2_sets_hidden": {"set_images": {"meadow": url("assets/sets/meadow.png")}},
        "/api/v2_dialogue": {"engine": "kokoro", "lines": [
            {"id": s, "character": w, "text": LINES[s], "has_audio": True, "audio_url": url(f"audio/dialogue/{s}.wav"), "kokoro_voice": VOICES[w]}
            for s, w in (("S001-01", "TOMMY"), ("S002-01", "GUS"))]},
        "/api/v2_keyframes": {"scenes": [{"shots": [{"id": s, "has_image": True, "has_video": True} for s in SHOTS]}]},
    }[path.split("?")[0]]


def found(key, pd, want=WANT, answer=ask):
    return film_qa.check(key, "demo", pd, answer, want)


@pytest.mark.parametrize("key", list(film_qa.CHECKS))
def test_a_sound_film_passes(sound_film, key):
    assert found(key, sound_film) == []


def _book(pd):
    return continuity_book.continuity_file(pd)


def _token(name, old, new):
    def fn(d):
        c = next(c for c in d["characters"] if c["name"] == name)
        assert old in c["token"]
        c["token"] = c["token"].replace(old, new)
    return fn


def _scene(pd, sid, old, new):
    f = pd / "screenplay" / f"scene-{sid}.json"
    text = f.read_text(encoding="utf-8")
    assert old in text
    f.write_text(text.replace(old, new), encoding="utf-8")


def _double(d):
    for sc in d["scenes"]:
        for s in sc["shots"]:
            s["seconds"] *= 2


def _your_length(pd):
    import film_settings
    put(Path(os.fspath(pd)) / f"{Path(pd).name}.pstudio", {"name": "demo"})
    film_settings.settle(pd)
    film_settings.put(pd, "film.length_minutes", 3)
    change(pd / "production.json", lambda d: d.update(target_minutes=6))


def _coverage(**new):
    return lambda pd: change(pd / "readin" / "coverage.json", lambda d: d.update(new))


def _shots(fn):
    """fn(scenes) on the shot list."""
    return lambda pd: change(pd / "shots" / "shotlist.json", lambda d: fn(d["scenes"]))


def _in_three_shots(scenes, prop):
    shots = scenes[0]["shots"]
    shots.append({**shots[1], "n": 3})
    for s in shots:
        s["props"] = [prop]


def _changes_clothes(pd):
    change(_book(pd), lambda d: d["characters"][0].update(record={"who": "a boy", "outfit": "", "outfits": [{"scenes": "S002", "outfit": "blue coat"}]}))


def _cut(*ids):
    clips = [{"id": str(n), "scene": sc, "shot": i, "seconds": 2} for n, (sc, i) in enumerate(ids)]
    return lambda pd: put(pd / "edit" / "edl.json", {"current": "main", "cuts": {"main": {"tracks": {"video": clips}}}})


def _long_film(pd):
    change(pd / "production.json", lambda d: d.update(target_minutes=3))
    _scene(pd, "S001", "His kite climbs.", "His kite climbs. " * 500)


# step: (what is planted, how, what the finding must say)
FAULTS = [
    ("01", "broken characters", lambda pd: put(pd / "source_text.txt", "Tommy said \u00e2\u20ac\u0153hello\u00e2\u20ac\u009d"), "broken characters"),
    ("02", "a word wanted and unwanted", lambda pd: change(pd / "global_params.json", lambda d: d.update(negatives="blurry, soft light")), "soft light"),
    ("03", "a model that is not there", lambda pd: put(pd / "step_models.json", {"17": "audioldm2"}), "audioldm2"),
    ("03", "a writing model that is not there", lambda pd: put(pd / "step_models.json", {"5": "local|gone:9b", "8": "local|here"}), "gone:9b"),
    ("04", "an empty chapter", lambda pd: put(pd / "chapters" / "chapter-001.txt", " "), "nothing"),
    ("04", "half the story lost", lambda pd: put(pd / "chapters" / "chapter-001.txt", "Tommy is a boy."), "words"),
    ("05", "a fact against the story", _coverage(synopsis="Tommy is a 40-year-old man. " * 20), "40 years old"),
    ("05", "no synopsis", _coverage(synopsis=""), "no synopsis"),
    ("05", "no verdict", _coverage(verdict=""), "no verdict"),
    ("06", "your length doubled", _your_length, "3 min"),
    ("07", "an outline without acts", lambda pd: put(pd / "readin" / "beats.json", {"title": "x"}), "none"),
    ("08", "a changed age", lambda pd: _scene(pd, "S001", "9-year-old", "12-year-old"), "12 years old"),
    ("08", "another beard", lambda pd: _scene(pd, "S002", "grey beard", "black beard"), "black beard"),
    ("08", "a lost line", lambda pd: _scene(pd, "S001", LINES["S001-01"], "Wow!"), "Look at the kite"),
    ("08", "a wrong heading", lambda pd: _scene(pd, "S001", "EXT. MEADOW - DAY", "meadow in the day"), "not a scene heading"),
    ("08", "a script far too long", _long_film, "pages"),
    ("08", "more speech than the film has time", lambda pd: _scene(pd, "S002", LINES["S002-01"], LINES["S002-01"] + " Hold it tight." * 20), "min of speech"),
    ("08", "an event left out", _coverage(key_events=["Tommy flies the kite", "The barn burns down and Gus saves the horse"]), "The barn burns down"),
    ("09", "a place that is not in it", lambda pd: change(_book(pd), lambda d: d.update(locations=[{"name": "Harbour"}])), "MEADOW"),
    ("09", "a held thing in a look", lambda pd: change(_book(pd), _token("Gus", "blue coat", "blue coat, holding a kite and running")), "holding a kite"),
    ("09", "a changed age", lambda pd: change(_book(pd), _token("Tommy", "9-year-old", "12-year-old")), "12 years old"),
    ("09", "a lost beard", lambda pd: change(_book(pd), _token("Gus", " with a grey beard", "")), "grey beard"),
    ("09", "a speaker who is not in it", lambda pd: change(_book(pd), lambda d: d["characters"].pop(0)), "TOMMY"),
    ("10", "a blank picture", lambda pd: picture(pd / "assets" / "props" / "kite.png", flat=True), "one flat colour"),
    ("11", "a lost beard", lambda pd: put(Path(pd).joinpath(*CAST_DIR, "gus.json"), {"name": "Gus", "description": "a 70-year-old man"}), "grey beard"),
    ("11", "a scene without clothes", _changes_clothes, "none for S001"),
    ("12", "a broken picture", lambda pd: put(pd / "assets" / "turnarounds" / "tommy_front.png", b"x" * 500), "does not open"),
    ("13", "a blank picture", lambda pd: picture(pd / "assets" / "sets" / "meadow.png", flat=True), "one flat colour"),
    ("14", "a double length", lambda pd: change(pd / "shots" / "shotlist.json", _double), "0.2 min"),
    ("14", "a line that is not filmed", lambda pd: change(pd / "shots" / "shotlist.json", lambda d: d["scenes"][1]["shots"][0].update(dialogue="")), "not filmed"),
    ("14", "an event left out", _coverage(key_events=["The barn burns down and Gus saves the horse"]), "The barn burns down"),
    ("14", "a prop nobody has", _shots(lambda s: s[0]["shots"][0].update(props=["Brass Telescope"])), "Brass Telescope"),
    ("14", "a prop without an entry", _shots(lambda s: _in_three_shots(s, "Kite")), "Kite, in 3 shots"),
    ("16", "a line longer than its shot", lambda pd: put(pd / "audio" / "dialogue" / "S001-01.wav", tone(6.0)), "Shot S001-01"),
    ("16", "a silent line", lambda pd: put(pd / "audio" / "dialogue" / "S001-01.wav", tone(2.0, 0.0)), "silence"),
    ("16", "a line cut off", lambda pd: put(pd / "audio" / "dialogue" / "S001-01.wav", tone(0.4)), "cut off"),
    ("16", "a line that goes on", lambda pd: put(pd / "audio" / "dialogue" / "S001-01.wav", tone(40.0)), "more than its words"),
    ("17", "silent music", lambda pd: put(pd / "audio" / "score" / "master_score.wav", tone(6.0, 0.0)), "silence"),
    ("17fx", "silent effects", lambda pd: put(pd / "audio" / "foley" / "master_foley.wav", tone(6.0, 0.0)), "silence"),
    ("17", "music of a third of the film", lambda pd: put(pd / "audio" / "score" / "master_score.wav", tone(2.0)), "as long as the film"),
    ("17fx", "effects of a third of the film", lambda pd: put(pd / "audio" / "foley" / "master_foley.wav", tone(2.0)), "as long as the film"),
    ("18", "a square keyframe", lambda pd: picture(pd / "keyframes" / "S001-02.png", (300, 300)), "300 x 300"),
    ("18", "a blank keyframe", lambda pd: picture(pd / "keyframes" / "S001-02.png", flat=True), "one flat colour"),
    ("19", "a frozen clip", lambda pd: movie(pd / "videos" / "S001-02.mp4", source="color=c=gray:s=320x180:r=24"), "S001-02"),
    ("19", "a clip of half the length", lambda pd: movie(pd / "videos" / "S001-02.mp4", 0.8), "S001-02"),
    ("19", "a keyframe changed after it", lambda pd: os.utime(pd / "keyframes" / "S001-02.png", (time.time() + 60,) * 2), "the keyframe before it"),
    ("19", "a square clip", lambda pd: movie(pd / "videos" / "S001-02.mp4", 2.0, "testsrc=s=240x240:r=24"), "240 x 240"),
    ("19", "a clip of 12 frames a second", lambda pd: movie(pd / "videos" / "S001-02.mp4", 2.0, "testsrc=s=320x180:r=12"), "received 12"),
    ("20", "a clip made smaller", lambda pd: movie(pd / "videos" / "S001-01.mp4", 2.0, "testsrc=s=160x90:r=24"), "160 x 90"),
    ("20", "a clip that lost frames", lambda pd: movie(pd / "videos" / "S001-01.mp4", 2.0, "testsrc=s=320x180:r=15"), "received 15"),
    ("20", "a clip cut by its lip-sync", lambda pd: movie(pd / "videos" / "S001-01.mp4", 1.0), "after its lip-sync"),
    ("21", "shots out of order", _cut(("S002", 1), ("S001", 1), ("S001", 2)), "out of story order"),
    ("22", "a mix far too quiet", lambda pd: put(pd / "audio" / "mix" / "master_mix.wav", tone(6.0, 0.02)), "LUFS"),
    ("22", "music as loud as speech", lambda pd: put(pd / "postprod_v2.json", {"mix": {"dialogue_db": -6, "score_db": 0}}), "within 6 dB"),
    ("22", "a mix of half the film", lambda pd: put(pd / "audio" / "mix" / "master_mix.wav", tone(3.0)), "as long as the cut"),
    ("22", "a silent mix", lambda pd: put(pd / "audio" / "mix" / "master_mix.wav", tone(6.0, 0.0)), "silence"),
    ("23", "a film of double the length", lambda pd: movie(pd / "films" / "master_cut.mp4", 12.0), "as long as the cut"),
    ("23", "a film that does not play", lambda pd: put(pd / "films" / "master_cut.mp4", b"x" * 5000), "does not play"),
    ("23", "a film of 12 frames a second", lambda pd: movie(pd / "films" / "master_cut.mp4", 6.0, "testsrc=s=320x180:r=12"), "12.000 fps"),
    ("23", "a film of another shape", lambda pd: movie(pd / "films" / "master_cut.mp4", 6.0, "testsrc=s=240x240:r=24"), "240x240"),
]


@pytest.mark.parametrize(("key", "what", "plant", "says"), FAULTS, ids=[f"{k}-{w}" for k, w, *_ in FAULTS])
def test_a_planted_fault_is_found(sound_film, monkeypatch, key, what, plant, says):
    monkeypatch.setattr(engines, "ready", lambda e: False)
    monkeypatch.setattr(film_qa, "_ollama_models", lambda: {"here:latest"})
    plant(sound_film)
    got = found(key, sound_film)
    assert [f for f in got if f["level"] == "error" and says in f["text"]], got
    assert len({f["id"] for f in got}) == len(got)


def test_a_shot_missing_from_the_cut_is_found(sound_film):
    put(sound_film / "edit" / "edl.json", {"current": "main", "cuts": {"main": {"tracks": {"video": [
        {"id": "a", "scene": "S001", "shot": 1, "seconds": 2}, {"id": "b", "scene": "S002", "shot": 1, "seconds": 2}]}}}})
    assert "S001-02" in found("21", sound_film)[0]["text"]


def test_one_voice_for_two_is_found(sound_film, monkeypatch):
    monkeypatch.setitem(VOICES, "GUS", "am_puck")
    assert "GUS and TOMMY" in found("15", sound_film)[0]["text"]


@pytest.mark.parametrize(("voice", "says"), [("af_heart", "a boy's voice"), ("", "a voice, received none")])
def test_a_voice_that_does_not_suit_or_is_missing_is_found(sound_film, monkeypatch, voice, says):
    monkeypatch.setitem(VOICES, "TOMMY", voice)
    got = found("15", sound_film)
    assert [f["level"] for f in got] == ["error"] and says in got[0]["text"]


def test_a_voice_is_not_judged_for_someone_of_no_stated_sex(sound_film):
    for token in ("a five-inch soldier action figure", "a big black dog"):
        c = {"name": "Kibble", "token": token}
        assert film_qa._voice_fault("kokoro_voice", "af_heart", c) is film_qa._voice_fault("kokoro_voice", "am_puck", c) is None
    boy = {"name": "Tommy", "token": "a 9-year-old boy"}
    assert "old one" in film_qa._voice_fault("qwen_voice", "Uncle_Fu", boy)[1]
    assert film_qa._voice_fault("qwen_voice", "Dylan", boy) is None


# what is said, and does not stop the film
NOTES = [
    ("05", "a logline of 80 words", lambda pd: change(pd / "readin" / "coverage.json", lambda d: d.update(logline="A boy " + "word " * 78)), "80 words"),
    ("05", "the hero's name in the logline", lambda pd: (_coverage(characters=[{"name": "Tommy"}])(pd), change(pd / "readin" / "coverage.json", lambda d: d.update(
        logline=d["logline"].replace("A boy", "Tommy")))), "The logline names Tommy"),
    ("06", "a story for an hour", lambda pd: put(pd / "source_text.txt", "Tommy runs home and meets a friend. " * 1500), "leaves most of it out"),
    ("07", "acts of 60/20/20", lambda pd: put(pd / "readin" / "beats.json", {"acts": [
        {"name": f"Act {n}", "share": s, "beats": [{"name": "Opening", "description": "Tommy flies his kite."}, {"name": "Next", "description": "and then he runs home"}]}
        for n, s in enumerate((.6, .2, .2), 1)]}), "Act I takes 60 %"),
    ("10", "a thing of the story without an entry", lambda pd: (_scene(pd, "S001", "His kite climbs.", "He lifts a brass telescope."), change(
        story_facts.facts_path(pd), lambda d: d.update(props=[{"name": "brass telescope"}]))), "brass telescope"),
    ("14", "three people in a shot", _shots(lambda s: s[0]["shots"][0].update(characters=["Tommy", "Tommy", "Tommy"])), "More than 2 characters"),
    ("19", "a clip of 16 frames a second", lambda pd: movie(pd / "videos" / "S001-02.mp4", 2.0, "testsrc=s=320x180:r=16"), "shown twice"),
    ("20", "25 frames after the lip-sync", lambda pd: movie(pd / "videos" / "S001-01.mp4", 2.0, "testsrc=s=320x180:r=25"), "from 24 to 25"),
]


@pytest.mark.parametrize(("key", "what", "plant", "says"), NOTES, ids=[f"{k}-{w}" for k, w, *_ in NOTES])
def test_a_matter_of_craft_is_a_note(sound_film, key, what, plant, says):
    plant(sound_film)
    got = found(key, sound_film)
    assert [f for f in got if says in f["text"]] and {f["level"] for f in got} == {"note"}, got


def test_a_cut_you_edited_may_have_its_own_order(sound_film):
    _cut(("S002", 1), ("S001", 1), ("S001", 2))(sound_film)
    change(sound_film / "edit" / "edl.json", lambda d: d["cuts"]["main"].update(edited=True, known=SHOTS))
    assert found("21", sound_film) == []


def test_music_you_made_shorter_is_a_note(sound_film):
    import film_settings
    put(Path(os.fspath(sound_film)) / f"{Path(sound_film).name}.pstudio", {"name": "demo"})
    film_settings.settle(sound_film)
    film_settings.put(sound_film, "sound.music_seconds", 2)
    put(sound_film / "audio" / "score" / "master_score.wav", tone(2.0))
    assert [f["level"] for f in found("17", sound_film)] == ["note"]


def test_the_loudness_you_set_is_the_one_looked_for(sound_film):
    import film_settings
    from studio_app import preflight
    put(Path(os.fspath(sound_film)) / f"{Path(sound_film).name}.pstudio", {"name": "demo"})
    film_settings.settle(sound_film)
    film_settings.put(sound_film, "mix.loudness", -24)
    assert "-24 LUFS" in found("22", sound_film)[0]["text"]
    assert "the target is -24" in preflight.check_loudness(sound_film)[0][0]["text"]


def test_a_prop_named_with_a_remark_is_the_same_prop():
    assert shot_sync._head_noun("Wooden Toybox (closed)") == "toybox"


def test_without_ffprobe_the_clips_are_not_passed(sound_film, monkeypatch):
    from studio_app import step_standards
    monkeypatch.setattr(step_standards.shutil, "which", lambda _n: None)
    assert "not checked" in found("20", sound_film)[0]["text"]


def test_an_unknown_prop_in_many_shots_is_said_once(sound_film):
    _shots(lambda s: _in_three_shots(s, "Brass Telescope"))(sound_film)
    got = [f["text"] for f in found("14", sound_film) if "Telescope" in f["text"]]
    assert len(got) == 1 and "S001-01, S001-02, S001-03" in got[0]


def test_an_event_in_other_words_or_too_short_is_no_error(sound_film):
    _coverage(key_events=["Gus smiles.", "Tommy runs through the meadow while his kite climbs above the fence", "Tommy bravely runs and his yellow kite climbs skyward"])(sound_film)
    assert [f for f in found("08", sound_film) if f["level"] == "error"] == []


def test_silence_that_was_asked_for_is_right(sound_film):
    for part in ("score", "foley"):
        put(sound_film / "audio" / part / f"master_{part}.wav", tone(6.0, 0.0))
    put(sound_film / "sound_design_v2.json", {"score": {"mood": "none"}, "foley": {"preset": "silent"}})
    assert found("17", sound_film) == found("17fx", sound_film) == []


def test_every_step_has_a_planted_fault():
    assert {k for k, *_ in FAULTS} | {"15"} == set(film_qa.CHECKS)


def test_a_rule_that_cannot_be_worked_out_is_no_pass(sound_film, monkeypatch):
    monkeypatch.setitem(film_qa.CHECKS, "18", lambda *a: 1 / 0)
    got = found("18", sound_film)
    assert [f["level"] for f in got] == ["note"] and "not checked" in got[0]["text"]


def test_checking_changes_nothing(sound_film):
    def all_files():
        return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in Path(sound_film).rglob("*") if p.is_file()}
    before = all_files()
    for k in film_qa.CHECKS:
        found(k, sound_film)
    assert all_files() == before


def test_the_traits_of_a_description():
    t = story_traits.traits
    assert t("a man in his late sixties, a grey beard and round glasses") == {"age": (66, 69), "beard": "gray", "glasses": ""} or \
        t("a man in his late sixties, a grey beard and round glasses") == {"age": (66, 69), "beard": "grey", "glasses": ""}
    assert t("a nine-year-old girl with red hair, no freckles") == {"age": (9, 9), "hair": "red"}
    assert t("aged 45, without a beard") == {"age": (45, 45)}
    assert t("a doll, age of wonder, eight inches tall") == {}
    assert story_traits.differ(t("a 9-year-old"), t("a boy in his early teens, 9 years old")) == []


# ---------------------------------------------------------------- the redo rules, in the real runner
class Maker:
    """Routes that make real pictures: `bad` says how many times each item comes out blank before it is right."""

    def __init__(self, studio, pd, bad):  # noqa: F811
        self.pd, self.bad, self.made, self.asked = pd, dict(bad), [], []
        keep = studio._keep

        def _keep(path, b):
            keep(path, b)
            if path == "/api/v2_keyframe_render":
                self.asked.append(b)
                self.make(b["id"], pd / "keyframes" / f"{b['id']}.png")
        studio._keep = _keep

    def make(self, sid, p):
        self.made.append(sid)
        left = self.bad.get(sid, 0)
        self.bad[sid] = left - 1
        picture(p, flat=left > 0)


@pytest.fixture()
def at_18(studio, monkeypatch, tmp_path):  # noqa: F811
    """A run at Step 18 (all four keyframes are drawn)."""
    monkeypatch.setattr(film_run, "project_dir", lambda slug, kind="book": tmp_path / slug)
    monkeypatch.setattr(autopilot_run, "load_settings", lambda slug: dict(CFG))
    studio.made.discard(("shot", "S001-01"))
    pd = step_layout.project_path(tmp_path / "demo")

    def go(bad, **cfg):
        m = Maker(studio, pd, bad)
        f = autopilot_run._Film("demo", {**CFG, "kfLimit": 9999, **cfg}, {}, {}, "")
        with autopilot_run._logged("demo"):
            m.bad_steps = autopilot_run.make_step(f, ("18",), "run")
        m.rec = sr.load(pd)["18"]
        m.log = [e["text"] for e in sr.read_log(pd, 0)["rows"]]
        return m

    keep = studio.__call__

    def seen(method, path, req):
        code, d = keep(method, path, req)
        if path.split("?")[0] == "/api/v2_keyframes":           # a picture is there when its file is
            for sc in d["scenes"]:
                for s in sc["shots"]:
                    s["has_image"] = (pd / "keyframes" / f"{s['id']}.png").is_file()
        return code, d
    monkeypatch.setattr(autopilot_run, "dispatch", seen)
    return go


def _tries(pd):
    d = Path(pd) / "tries"
    return sorted(p.name.split(".")[0] for p in d.rglob("*.png")) if d.is_dir() else []


def test_only_the_faulty_picture_is_made_again_with_a_new_start(at_18, tmp_path):
    m = at_18({"S001-02": 1})
    assert m.bad_steps == [] and m.rec["state"] == "passed" and m.rec["not_made"] == []
    assert m.made.count("S001-02") == 2 and m.made.count("S001-01") == 1 and m.made.count("S003-01") == 1
    assert m.asked[-1]["id"] == "S001-02" and m.asked[-1]["fresh_seed"] is True and "fresh_seed" not in m.asked[0]
    assert _tries(tmp_path / "demo") == ["S001-02"]                      # the faulty one is kept
    assert m.rec["mended"] == ["keyframe:S001-02"]
    line = next(x for x in m.log if "Redo 1 of 2" in x)
    assert "S001-02" in line and "expected a picture, received one flat colour" in line


def test_after_two_redos_the_step_waits_for_the_user(at_18, tmp_path):
    m = at_18({"S001-02": 99})
    assert m.made.count("S001-02") == 3 and m.bad_steps == ["18"] and m.rec["state"] == "error"
    p = m.rec["not_made"]
    assert [x["id"] for x in p] == ["keyframe:S001-02"] and p[0]["n"] == 2 and len(p[0]["tries"]) == 2
    assert _tries(tmp_path / "demo") == ["S001-02", "S001-02"]
    assert (step_layout.project_path(tmp_path / "demo") / "keyframes" / "S001-02.png").is_file()      # the last one is there to look at


@pytest.mark.parametrize(("times", "made"), [(0, 1), (1, 2)])
def test_the_number_of_redos_is_a_setting(at_18, tmp_path, times, made):
    import film_settings
    put(tmp_path / "demo" / "demo.pstudio", {"name": "demo"})
    film_settings.settle(tmp_path / "demo")
    film_settings.put(tmp_path / "demo", "make_film.redos", times)
    assert at_18({"S001-02": 99}).made.count("S001-02") == made


def test_a_picture_that_was_there_before_is_reported_not_made_again(at_18, tmp_path):
    p = step_layout.project_path(tmp_path / "demo") / "keyframes" / "S001-02.png"
    picture(p, flat=True)
    os.utime(p, (time.time() - 3600,) * 2)
    m = at_18({})
    assert "S001-02" not in m.made and [x["id"] for x in m.rec["not_made"]] == ["keyframe:S001-02"] and _tries(tmp_path / "demo") == []


def test_a_file_that_does_not_open_is_made_again_even_so(at_18, tmp_path):
    p = step_layout.project_path(tmp_path / "demo") / "keyframes" / "S001-02.png"
    put(p, b"x" * 500)
    os.utime(p, (time.time() - 3600,) * 2)
    m = at_18({})
    assert m.made.count("S001-02") == 1 and m.rec["state"] == "passed"


def test_an_older_finding_does_not_hide_a_broken_file(at_18, tmp_path, monkeypatch):
    p = step_layout.project_path(tmp_path / "demo") / "keyframes" / "S001-02.png"
    put(p, b"x" * 500)
    monkeypatch.setitem(autopilot_run.film_checks.CHECKS, "18", lambda *a: [
        {"id": "keyframe:S001-02", "text": "S001-02: TOMMY is not in the picture"}] if p.stat().st_size == 500 else [])
    m = at_18({})
    assert m.made.count("S001-02") == 1 and m.rec["state"] == "passed"


def test_an_approved_step_is_never_made_again(at_18, tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot_run, "_locked", lambda slug, step: step == 18)
    assert at_18({"S001-02": 99}).made.count("S001-02") <= 1


def test_a_picture_that_cannot_be_made_again_is_put_back(at_18, tmp_path, studio, monkeypatch):  # noqa: F811
    calls = []
    real = autopilot_run._p18_keyframes

    def once(f):
        calls.append(1)
        if len(calls) == 1:
            real(f)
    monkeypatch.setattr(autopilot_run, "PHASES", tuple((k, once if k == ("18",) else fn) for k, fn in autopilot_run.PHASES))
    m = at_18({"S001-02": 99})
    assert (step_layout.project_path(tmp_path / "demo") / "keyframes" / "S001-02.png").is_file()
    assert _tries(tmp_path / "demo") == [] and m.rec["state"] == "error"


def test_a_clip_changed_after_its_check_is_looked_at_again(sound_film):
    attention.record_clip(sound_film, "S001-02", [])
    assert found("19", sound_film) == []
    movie(sound_film / "videos" / "S001-02.mp4", 0.8)
    os.utime(sound_film / "videos" / "S001-02.mp4", (time.time() + 60,) * 2)
    assert [f["id"] for f in found("19", sound_film)] == ["clip:S001-02"]


def test_a_film_short_by_its_clips_is_not_made_again(sound_film):
    movie(sound_film / "videos" / "S001-01.mp4", 1.7)
    movie(sound_film / "videos" / "S001-02.mp4", 0.6)
    movie(sound_film / "films" / "master_cut.mp4", 4.2)
    got = [f for f in found("23", sound_film) if f["id"] == "film:length"]
    assert got and "its clips (Step 19) are together" in got[0]["text"] and "file" not in got[0]


# what each step makes, the request that makes it, and the item's name in it
MAKES = {
    "10": ("/api/v2_prop_backdrop_render", "assets/props/gray_stone.png", "prop:Gray Stone", lambda b: b["id"] == "gray_stone"),
    "12": ("/api/v2_turnaround_render", "assets/turnarounds/tommy_pj_front.png", "view:Tommy/pj/front", lambda b: b["character"] == "Tommy" and b["view"] == "front"),
    "13": ("/api/v2_set_render", "assets/sets/living_room.png", "set:Living Room", lambda b: b["name"] == "Living Room"),
    "16": ("/api/v2_dialogue_render", "audio/dialogue/S001-L1.wav", "line:S001-L1", lambda b: any(x["id"] == "S001-L1" for x in b["lines"])),
    "17": ("/api/v2_sound_design_render", "audio/score/s.wav", "score:s", lambda b: b.get("kind") == "score"),
    "17fx": ("/api/v2_sound_design_render", "audio/foley/f.wav", "foley:f", lambda b: b.get("kind") == "foley"),
    "18": ("/api/v2_keyframe_render", "keyframes/S001-02.png", "keyframe:S001-02", lambda b: b["id"] == "S001-02"),
    "22": ("/api/v2_audio_mix_render", "audio/mix/master_mix.wav", "mix:sound", lambda b: True),
    "23": ("/api/v2_export_make", "films/master_cut.mp4", "film:picture", lambda b: True),
}


@pytest.mark.parametrize("key", list(MAKES))
def test_the_redo_works_in_every_step_that_makes_something(studio, monkeypatch, tmp_path, key):  # noqa: F811
    """The item comes out faulty the first time: it alone is asked for again, and is right then."""
    route, rel, ident, mine = MAKES[key]
    pd = step_layout.project_path(tmp_path / "demo")
    f, asked, inner = pd / rel, [], studio.__call__

    def show(d):
        """The address of the item, as the real routes give it: there when its file is."""
        there, url = f.is_file(), f"/file/demo/{rel}" if f.is_file() else ""
        if key == "10":
            next(i for i in d["items"] if i["id"] == "gray_stone")["image_url"] = url
        elif key == "12":
            d["characters"][0]["outfits"][0]["views"]["front"] = {"has_image": there, "image_url": url}
        elif key == "13":
            d["set_images"].pop("living room", None)
            d["set_images"].update({"living room": url} if there else {})
        elif key == "16":
            d["lines"][0].update(has_audio=there, audio_url=url)
        elif key == "18":
            next(s for sc in d["scenes"] for s in sc["shots"] if s["id"] == "S001-02")["has_image"] = there

    def routes(method, path, req):
        code, d = inner(method, path, req)
        if method == "POST" and path == route and mine(req.body or {}):
            asked.append(dict(req.body))
            good = len(asked) > 1
            if f.suffix == ".png":
                picture(f, flat=not good)
            else:
                put(f, film_file() if good and key == "23" else b"x" * 5000 if key == "23" else tone(2.0, 0.3 if good else 0.0))
        if {"10": "/api/v2_props_backdrops", "12": "/api/v2_turnarounds", "13": "/api/v2_sets_hidden", "16": "/api/v2_dialogue",
                "18": "/api/v2_keyframes"}.get(key) == path.split("?")[0]:
            show(d)
        return code, d
    monkeypatch.setattr(autopilot_run, "dispatch", routes)
    if key == "13":
        put(continuity_book.continuity_file(pd), {"characters": [], "locations": [{"name": "Living Room", "description": "a cosy room"}]})
    if key in ("17fx", "23"):
        studio.made |= {("shot", "S001-01"), ("clip", "S001-01")}
    keys = next(k for k, _fn in autopilot_run.PHASES if key in k)
    with autopilot_run._logged("demo"):
        autopilot_run.make_step(autopilot_run._Film("demo", {**CFG, "kfLimit": 9999}, {}, {}, ""), keys, "run")
    rec = sr.load(pd)[key]
    assert len(asked) == 2, (rec["not_made"], rec["warnings"])
    assert rec["mended"] == [ident] and not [p for p in rec["not_made"] if p["id"] == ident]
    assert len([p for p in (tmp_path / "demo" / "tries").rglob("*") if p.is_file()]) == 1
    if key in ("10", "12", "13", "18"):
        assert asked[1]["fresh_seed"] is True and "fresh_seed" not in asked[0]


def test_the_window_says_which_redo_is_being_made(at_18, tmp_path, monkeypatch):
    seen = []
    real = autopilot_run._p18_keyframes

    def look(f):
        real(f)
        steps = sr.load(f.pd)
        seen.append(film_run._row(f.pd, 18, steps, {}, True)["label"])
    monkeypatch.setattr(autopilot_run, "PHASES", tuple((k, look if k == ("18",) else fn) for k, fn in autopilot_run.PHASES))
    at_18({"S001-02": 1})
    pd = step_layout.project_path(tmp_path / "demo")
    assert seen == ["Running", "Making faulty items again (1 of 2)"]
    assert film_run._row(pd, 18, sr.load(pd), {}, False)["mended"] == ["keyframe:S001-02"]


# ---------------------------------------------------------------- Step 22: the lines are listened for in the whole mix
def test_a_line_is_found_in_what_was_heard_or_not():
    from studio_app import picture_qa
    whole = "My husband made it. It sang once. It was only hungry."
    assert picture_qa.is_heard("My husband made it. It sang once.", whole)
    assert picture_qa.is_heard("It was only hungry.", whole)
    assert picture_qa.is_heard("(laughing) Oh!", whole)                       # too short to judge
    assert not picture_qa.is_heard("Still trying to wake that bird?", whole)
    assert not picture_qa.is_heard("Still trying to wake that bird?", "")


@pytest.mark.parametrize("whole, said", [("It was only hungry", "S001-01"), (None, "Not checked"), ("still trying to wake that bird it was only hungry", "")])
def test_a_line_not_made_out_in_the_mix_is_a_note(monkeypatch, tmp_path, whole, said):
    from studio_app import film_qa, picture_qa
    lines = [{"id": "S001-01", "text": "Still trying to wake that bird?", "has_audio": True},
             {"id": "S001-02", "text": "It was only hungry.", "has_audio": True}, {"id": "S001-03", "text": "Never recorded at all.", "has_audio": False}]
    monkeypatch.setattr(picture_qa, "heard", lambda *_a: whole)
    got = list(film_qa._lines_in_mix("x", tmp_path, lambda *_a, **_k: {"lines": lines}, tmp_path / "m.wav", True))
    assert len(got) == (1 if said else 0)
    assert not said or said in str(got[0])
