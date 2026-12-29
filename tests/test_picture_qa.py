"""Quality assurance, level 3 (picture_qa.py): what a picture shows against the story. The model's answers here are the ones
qwen3.8:27b gave for the pictures of a real film (The Lost Kite), whose faults a person had found."""
from __future__ import annotations

from pathlib import Path

import pytest

import story_facts
import step_layout
from studio_app import autopilot_run, film_items, film_qa, item_edits, picture_qa, render_jobs, routes_post
from tests.test_autopilot_run import studio  # noqa: F401
from tests.test_film_qa import WANT, ask, at_18, picture, put, sound_film  # noqa: F401

STORY = ("NORA, a nine-year-old girl with short black hair, a yellow raincoat and red boots, ran down the empty beach. Her red paper kite had been torn from her "
         "hand by the wind. GUS, a big man of sixty with a grey beard and a navy blue sweater, stood at the door.")
GUS, GUS_CARD = "a big man of sixty; a grey beard; a navy blue sweater", "a man in his sixties, tall, solid navy blue sweater, solid brown trousers"
MAN = {"who": "man", "age": "60-70", "face_visible": True, "hair": "grey, short", "facial_hair": "none", "glasses": False,
       "clothes": ["dark blue sweater", "brown trousers"], "holding": "nothing"}
GIRL = {"who": "girl", "age": "about 5", "face_visible": True, "hair": "black and short", "facial_hair": "none", "glasses": False, "clothes": ["yellow coat"], "holding": "nothing"}
BIRD = {"what": "red bird sculpture", "looks": "a bird of prey standing on two legs", "colours": ["red"], "people": 0}


@pytest.fixture()
def model(monkeypatch):
    """The model's answers, in order: what it was asked is kept."""
    m = type("M", (), {"answers": [], "asked": []})()

    def chat(text, shape, image="", most=900, timeout=0.0):
        m.asked.append((text, bool(image)))
        a = m.answers.pop(0) if m.answers else None
        a = a(text) if callable(a) else a
        return (a, "stand-in") if a is not None else None
    monkeypatch.setattr(picture_qa, "_chat", chat)
    return m


@pytest.fixture()
def pd(tmp_path):
    put(tmp_path / "source_text.txt", STORY)
    picture(tmp_path / "props" / "red_kite.png")
    return tmp_path


def pick(words, other="impossible"):
    """The answer of a second look that finds these words the better ones."""
    return lambda text: {"why": "", "answer": next(k for k in "AB" if f"\n{k}: {words}" in text), "other": other}


NO, YES = {"why": "", "fits": "no"}, {"why": "", "fits": "yes"}


def errors(faults):
    return [(f["expected"], f["received"]) for f in faults if f["level"] == "error"]


def test_the_kite_drawn_as_a_bird_is_found(pd, model):
    png = pd / "props" / "red_kite.png"
    model.answers = [BIRD, {"wanted_is": "a red paper kite, a toy on a string", "same": "no", "colour": "right"}, pick("red bird sculpture")]
    got = picture_qa.thing(pd, png, "Red Kite")
    assert errors(got) == [("a red paper kite, a toy on a string", "red bird sculpture")] and "red paper kite" in got[0]["fix"] and "bird" in got[0]["avoid"]
    assert model.asked[0][1] and "kite" not in model.asked[0][0].lower()        # the model that looks is not told what it should see
    assert not model.asked[1][1] and "torn from her hand" in model.asked[1][0]    # the one that compares knows the story, not the picture
    assert picture_qa.thing(pd, png, "Red Kite") == got and len(model.asked) == 3   # looked at once
    assert model.asked[2][1] and "wanted" not in model.asked[2][0].lower()        # the second look is not told which of the two it should be
    picture(png, size=(400, 200))
    assert picture_qa.thing(pd, png, "Red Kite", look=False) is None and len(model.asked) == 3   # a new picture: not looked at, and no pass


def test_the_missing_beard_is_found_where_a_face_is_seen(pd, model):
    def view(fig, told=GUS, card=GUS_CARD, name="front"):
        picture(pd / "turnarounds" / f"{len(model.asked)}.png")
        model.answers = [{"figures": [fig]}]
        return picture_qa.person(pd, pd / "turnarounds" / f"{len(model.asked)}.png", told, card, name)
    assert errors(view(MAN)) == [("a grey beard", "no beard")]
    assert errors(view({**MAN, "facial_hair": "grey beard and moustache"})) == []
    assert errors(view({**MAN, "face_visible": False, "facial_hair": "none"}, name="back")) == []       # from behind it cannot be seen
    assert errors(view({**MAN, "facial_hair": "not visible"})) == []
    assert errors(view({**MAN, "facial_hair": "grey beard", "clothes": ["red sweater"]})) == [("a blue sweater", "a red sweater")]
    assert errors(view({**MAN, "facial_hair": "grey beard", "holding": "a red kite"})) == [("empty hands", "a red kite")]
    assert errors(view(GIRL))[0][1] == "girl"
    assert errors(view({**GIRL, "holding": "a red paper kite"}, "short black hair", "a nine-year-old girl, grips a red paper kite tightly")) == []     # her card says so
    assert errors(view({**GIRL, "hair": "blond"}, "short black hair", "a nine-year-old girl")) == [("black hair", "blond hair")]


def test_dark_hair_and_what_the_card_lets_a_character_hold_are_no_errors(pd, model):
    card = "a nine-year-old girl, short black hair, a yellow coat, clutching her red paper kite"
    for n, (fig, bad) in enumerate((({"hair": "brown, short"}, 0), ({"hair": "blond"}, 1), ({"holding": "red paper airplane"}, 0),
                                    ({"clothes": ["gold coat"]}, 0), ({"clothes": ["blue coat"]}, 1))):
        picture(pd / "turnarounds" / f"h{n}.png")
        model.answers = [{"figures": [{**GIRL, **fig}]}]
        got = picture_qa.person(pd, pd / "turnarounds" / f"h{n}.png", "short black hair", card, "front")
        assert len(got) == 1 and len(errors(got)) == bad                          # said as a note, not hidden


def test_the_second_look_takes_back_a_wrong_first_look(pd, model):
    png = pd / "props" / "red_kite.png"
    model.answers = [{**BIRD, "what": "red paper airplane"}, {"wanted_is": "a red paper kite", "same": "no", "colour": "right"}, pick("a red paper kite")]
    got = picture_qa.thing(pd, png, "Red Kite")
    assert errors(got) == [] and got[0]["level"] == "note"
    picture(png, size=(420, 200))
    model.answers = [{**BIRD, "what": "red paper boat"}, {"wanted_is": "a red paper kite", "same": "no", "colour": "right"}, pick("red paper boat", "possible")]
    assert errors(picture_qa.thing(pd, png, "Red Kite")) == []                    # an oddly folded kite: said, not made again
    picture(png, size=(400, 200))
    model.answers = [BIRD, {"wanted_is": "a red paper kite", "same": "no", "colour": "right"}]
    assert picture_qa.thing(pd, png, "Red Kite") is None                          # no second answer: not checked, and no pass


def test_both_orders_of_the_second_look_mean_the_same(pd, model):
    for n in range(8):
        p = pd / "props" / f"k{n}.png"
        picture(p)
        model.answers = [pick("a kite")]
        assert picture_qa._second_look(pd, p, "a kite", "a bird", True) == "want"
        picture(p, size=(400, 200))
        model.answers = [pick("a bird")]
        assert picture_qa._second_look(pd, p, "a kite", "a bird", True) == "seen"
    assert len({text.splitlines()[1] for text, _ in model.asked}) == 2            # both orders were used


def key(pd, model, saw, judged, *second, **more):
    picture(pd / "keyframes" / "S004-03.png")
    model.answers = [saw, judged, *second]
    return picture_qa.shot(pd, pd / "keyframes" / "S004-03.png", **{"cast": [{"name": "Gus", "told": GUS, "card": GUS_CARD}], "props": ["Red Kite"], "place_name": "BEACH",
                                                                    "place_text": "flat wet sand", "heading": "EXT. BEACH - NIGHT", "action": "His gaze follows the kite.", **more})


def test_a_kite_of_other_colours_in_a_keyframe_is_found(pd, model):
    kite = {"what": "kite", "looks": "diamond", "colours": ["yellow", "red", "blue", "green"], "where": "in the sky"}
    got = key(pd, model, {"figures": [{**MAN, "facial_hair": "grey beard"}], "things": [kite], "place": "beach", "light": "day"},
              {"things": [{"name": "Red Kite", "wanted_is": "a red paper kite", "seen": "a kite in yellow, red, blue, green", "result": "wrong"}], "place": "yes"}, pick("a kite in yellow"))
    assert errors(got) == [("a red paper kite", "a kite in yellow, red, blue, green")] and "yellow, red, blue, green" in model.asked[1][0]
    assert [f["received"] for f in got if f["level"] == "note"] == ["day"]            # the light is a note


def test_what_is_not_sure_in_a_keyframe_is_no_error(pd, model):
    got = key(pd, model, {"figures": [MAN, MAN], "things": [], "place": "beach", "light": "night"},
              {"things": [{"name": "Red Kite", "wanted_is": "a red paper kite", "seen": "", "result": "not seen"}], "place": "unsure"})
    assert errors(got) == [] and got[0]["level"] == "note"        # which of the two men is Gus is not known; the kite may be outside the picture
    got = key(pd, model, {"figures": [MAN], "things": [], "place": "kitchen", "light": "night"}, {"things": [], "place": "no"}, NO, NO, props=[])
    assert errors(got) == [("Gus with a grey beard", "no beard"), ("the place BEACH", "kitchen")]
    picture(pd / "keyframes" / "S004-03.png", size=(400, 200))
    got = key(pd, model, {"figures": [], "things": [], "place": "stone doorway", "light": "night"}, {"things": [], "place": "no"}, YES, props=[])
    assert errors(got) == []                                      # a part of the place is the place


def test_a_scene_is_held_to_its_own_place_not_to_one_with_a_longer_name(tmp_path, monkeypatch):
    monkeypatch.setattr(film_qa, "_cast", lambda pd: [])
    monkeypatch.setattr(film_qa, "_facts", lambda pd, names: {})
    monkeypatch.setattr(film_qa, "_book", lambda pd: {"locations": [{"name": "BEACH / LIGHTHOUSE", "token": "sand"}, {"name": "LIGHTHOUSE", "token": "stone tower"}]})
    got = []
    monkeypatch.setattr(picture_qa, "shot", lambda pd, png, **k: got.append(k["place_text"]) or [])
    film_qa.shot_faults(tmp_path, tmp_path / "x.png", {"heading": "INT. LIGHTHOUSE - DAY"}, {"n": 1})
    assert got == ["stone tower"]


def test_a_set_with_people_or_another_place(pd, model):
    p = pd / "sets" / "beach.png"
    picture(p)
    model.answers = [{"place": "kitchen", "looks": "a stove", "inside": True, "light": "lamps", "people": 2}, {"wanted_is": "an empty beach", "same": "no"}, NO]
    assert errors(picture_qa.place(pd, p, "BEACH", "flat wet sand")) == [("an empty place", "2 people in it"), ("an empty beach", "kitchen")]


def test_other_words_in_a_recording_are_found(pd, monkeypatch):
    wav, heard = pd / "dialogue" / "S001-01.wav", []
    put(wav, b"x" * 100)
    monkeypatch.setattr(picture_qa, "_hear", lambda f: heard.pop(0) if heard else None)
    assert picture_qa.line(pd, wav, "It was my grandfather's.") is None                      # Whisper is not there: not a pass
    heard += ["It was my grandfathers"]
    assert picture_qa.line(pd, wav, "(sad) It was my grandfather's.") == []
    put(wav, b"y" * 101)
    heard += ["Thank you for watching"]
    assert errors(picture_qa.line(pd, wav, "It was my grandfather's.")) == [('"It was my grandfather\'s."', '"Thank you for watching"')]


def check(key, pd, look=True):
    return film_qa.check(key, "demo", pd, ask, {**WANT, "look": look})


def test_the_steps_look_and_say_what_was_not_looked_at(sound_film, model, monkeypatch):  # noqa: F811
    for k, n in (("10", 1), ("12", 1), ("13", 1), ("16", 2), ("18", 3)):
        for look in (True, False):
            notes = list(check(k, sound_film, look))
            assert [f["level"] for f in notes] == ["note"] and notes[0]["text"].startswith(f"{n} "), (k, look, notes)
    model.answers = [BIRD, {"wanted_is": "a yellow kite", "same": "no", "colour": "right"}, pick("red bird sculpture")]
    f = check("10", sound_film)[0]
    assert (f["id"], f["level"], f["received"]) == ("prop:Kite", "error", "red bird sculpture") and Path(f["file"]).name == "kite.png" and f["fix"]
    model.answers = [{"figures": [{**MAN, "who": "man"}]}]
    assert "boy" in check("12", sound_film)[0]["expected"]
    model.answers = []
    monkeypatch.setattr(picture_qa.render_jobs, "check_cancelled", lambda: (_ for _ in ()).throw(render_jobs.Cancelled()))
    with pytest.raises(render_jobs.Cancelled):                                            # Stop works while pictures are looked at
        check("18", sound_film)


def test_the_second_outfit_is_not_held_to_the_clothes_of_the_first():
    left = film_qa._NOT_CLOTHES.sub(" ", "a man in his sixties, grey beard, solid navy blue sweater, wearing a red hat; tall")
    assert "sweater" not in str(story_facts.pairs(left)) and "grey beard" in left and "red hat" not in left and "tall" in left


def test_the_painter_is_told_what_was_wrong_only_while_it_is_made_again(pd, monkeypatch):
    sent = []
    monkeypatch.setattr(routes_post, "_try_comfyui_image", lambda prompt, *a, **k: sent.append((prompt, k.get("extra_negative"))) or "x")
    monkeypatch.setattr("run_gemini_omni.get_gemini_api_key", lambda *a, **k: "")      # the real one would stay for the tests after this
    png = pd / "props" / "red_kite.png"

    def paint():
        routes_post._render_keyframe_local_or_gemini("Hero prop: Red Kite", png, engine="local", bypass_cache=True)
        return sent[-1]
    before = paint()
    picture_qa.set_fix(pd, png, "It is a red paper kite.", "bird", False)
    assert paint()[0].endswith("It is a red paper kite.") and "bird" in paint()[1]
    picture_qa.set_fix(pd, png, "It is a red paper kite.", "bird", True)
    assert paint()[0].startswith("It is a red paper kite.")
    picture_qa.clear_fixes(pd)
    assert paint() == before
    item_edits.change(pd, "prop:Red Kite", {"prompt": "mine"}, {}, "props/red_kite")       # a prompt the user wrote is only drawn again
    picture_qa.set_fix(pd, png, "It is a red paper kite.", "bird", False)
    assert paint()[0] == before[0]


def test_a_file_of_the_users_is_never_made_again(tmp_path):
    f = tmp_path / "keyframes" / "S001-01.png"
    picture(f)
    assert not item_edits.is_own(tmp_path, "keyframe:S001-01", f)
    item_edits.own(tmp_path, "keyframe:S001-01", f)
    assert item_edits.is_own(tmp_path, "keyframe:S001-01", str(f)) and not item_edits.is_own(tmp_path, "keyframe:S001-01", None)
    picture(f, size=(500, 300))
    assert not item_edits.is_own(tmp_path, "keyframe:S001-01", f)                           # another picture has taken its place since


def test_the_text_that_is_suggested(tmp_path):
    it = {"id": "prop:Red Kite", "problems": [{"text": "x", "expected": "a kite", "fix": "It is a red paper kite."}]}
    assert film_items._suggested(tmp_path, it, "Red Kite, a prop.") == "Red Kite, a prop. It is a red paper kite."
    assert film_items._suggested(tmp_path, it, "Red Kite. It is a red paper kite.") == "" == film_items._suggested(tmp_path, it, "")


def test_the_run_draws_it_again_with_the_correction(at_18, tmp_path, monkeypatch):  # noqa: F811
    """Step 18 end to end: a picture that shows something else is drawn again with what was wrong, and kept when it is right."""
    seen, fixes = [], []
    real = picture_qa.set_fix
    monkeypatch.setattr(picture_qa, "set_fix", lambda pd, png, text, avoid, first: (fixes.append((png.name, text, first)), real(pd, png, text, avoid, first)))

    def looked(pd, png, scene, sh, look=True):
        seen.append(png.name)
        return [picture_qa._fault("a red kite", "a bird", "It is a red kite.", "bird")] if png.name == "S001-02.png" and seen.count(png.name) < 3 else []
    monkeypatch.setattr(film_qa, "shot_faults", looked)
    monkeypatch.setattr(film_qa._Looks, "end", lambda self: iter(()))
    pd = autopilot_run._project("demo")
    put(pd / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. MEADOW - DAY", "shots": [{"n": 1}, {"n": 2}]}]})
    m = at_18({})
    assert m.bad_steps == [] and m.made.count("S001-02") == 3 and m.made.count("S001-01") == 1
    assert [f[1:] for f in fixes] == [("It is a red kite.", False), ("It is a red kite.", True)]
    assert not picture_qa._load(pd)["fixes"]


@pytest.mark.parametrize(("faults", "kept"), [((1, 3, 2), 0), ((3, 1, 2), 1), ((2, 2, 2), 2), ((3, 2, 1), 2)])
def test_the_best_try_is_kept_not_the_last(at_18, monkeypatch, faults, kept):  # noqa: F811
    """After the two redos the picture with the fewest faults is the film's, with what was found in that one."""
    pd, files = autopilot_run._project("demo"), []

    def looked(pd_, png, scene, sh, look=True):
        if png.name != "S001-02.png":
            return []
        data = (png.stat().st_mtime_ns, png.read_bytes())
        if data not in files:
            files.append(data)
            png.with_suffix(".render.json").write_text(str(len(files) - 1), encoding="utf-8")
        n = files.index(data)
        return [picture_qa._fault("a red kite", f"try {n} fault {i}", "It is a red kite.") for i in range(faults[n])]
    monkeypatch.setattr(film_qa, "shot_faults", looked)
    monkeypatch.setattr(film_qa._Looks, "end", lambda self: iter(()))
    put(pd / "shots" / "shotlist.json", {"scenes": [{"id": "S001", "heading": "EXT. MEADOW - DAY", "shots": [{"n": 1}, {"n": 2}]}]})
    m = at_18({})
    png, p = step_layout.project_path(pd) / "keyframes" / "S001-02.png", m.rec["not_made"][0]
    png = Path(str(png))
    assert len(files) == 3 and m.bad_steps == ["18"] and (png.stat().st_mtime_ns, png.read_bytes()) == files[kept]
    assert png.with_suffix(".render.json").read_text(encoding="utf-8") == str(kept) and p["received"].startswith(f"try {kept} ")
    root = autopilot_run._project("demo")
    tries = [Path(str(root)) / t for t in p["tries"]]
    assert len(tries) == 2 and all(t.is_file() for t in tries) and sorted((t.stat().st_mtime_ns, t.read_bytes()) for t in [*tries, png]) == sorted(files)
    assert any("fewer faults and is kept" in x for x in m.log) == (kept != 2)


def test_a_blank_last_try_gives_way_to_an_earlier_one(tmp_path, monkeypatch):
    from types import SimpleNamespace as New
    monkeypatch.setattr(autopilot_run, "_say", lambda text: None)
    png, old = tmp_path / "keyframes" / "S001-02.png", tmp_path / "tries" / "step_18" / "S001-02.a.try1.png"
    picture(png, flat=True)
    picture(old)
    good, ident = old.read_bytes(), "keyframe:S001-02"
    p = {"id": ident, "text": "one flat colour", "file": str(png)}
    d = New(key="18", not_made={"18": [p]}, redone={ident: {"n": 2, "tries": ["tries/step_18/S001-02.a.try1.png"]}})
    fault = {"id": ident, "text": "a bird", "received": "a bird", "file": str(png), "wrong": 2}
    autopilot_run._keep_best(New(pd=tmp_path), d, {ident: [{"fault": fault, "src": png, "kept": old, "seen": None}]})
    assert png.read_bytes() == good and p["text"] == "a bird" and len(d.redone[ident]["tries"]) == 1 and not old.exists()
