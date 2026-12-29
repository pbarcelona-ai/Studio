"""#13: the shot list must film the screenplay as it is now: each scene in its place, each spoken line once, no line the
screenplay does not have; a shot list written before the screenplay changed is out of date; Step 14 cannot be
approved until it matches."""
import json

import pytest

import adaptation
import screenplay
import shot_list
import shot_sync


@pytest.fixture()
def film(book):
    plan = {"version": 1, "clip_seconds": 4, "runtime_minutes": 1, "acts": [], "cut": [], "logline": "", "premise": "", "ending": "",
            "scenes": [{"id": "S001", "title": "a", "clips": 2, "seconds": 8, "chapters": [1], "summary": "s"},
                       {"id": "S002", "title": "b", "clips": 2, "seconds": 8, "chapters": [1], "summary": "s"}]}
    adaptation.save(book, plan)
    screenplay.save_scene(book, "S001", {"heading": "INT. LIVING ROOM - DAY", "elements": [
        {"type": "action", "text": "Tommy sits."}, {"type": "dialogue", "character": "TOMMY", "text": "Hi! My name is Tommy!"}]}, edited=False)
    screenplay.save_scene(book, "S002", {"heading": "INT. STARSHIP BRIDGE - NIGHT", "elements": [
        {"type": "action", "text": "Stars."}, {"type": "dialogue", "character": "BITS", "text": "Aye, aye, Captain!"}]}, edited=False)
    return book


def shots(*scenes):
    return {"scenes": [{"id": sid, "heading": h, "shots": [{"n": i, "seconds": 4, "dialogue": d, "characters": []}
                                                           for i, d in enumerate(ds, 1)]} for sid, h, ds in scenes]}


def test_a_matching_shot_list_passes(film):
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["", "TOMMY: Hi! My name is Tommy!"]),
               ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    sl["built_from"] = shot_sync.built_from(film)
    assert shot_sync.check(film, sl) == []


def test_every_mismatch_is_found(film):
    sl = shots(("S001", "INT. DINING ROOM - DAY", ["Hi! My name is Tommy!", "Hi! My name is Tommy!", "Let's go to the Moon now!"]),
               ("S003", "INT. KITCHEN - DAY", ["Lunch time everyone!"]))
    kinds = {x["kind"] for x in shot_sync.check(film, sl)}
    assert kinds == {"place", "line_repeated", "line_extra", "scene_missing", "scene_extra"}


def test_a_changed_screenplay_makes_the_shot_list_out_of_date(film):
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["Hi! My name is Tommy!"]), ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    sl["built_from"] = shot_sync.built_from(film)
    screenplay.save_scene(film, "S002", {"heading": "INT. STARSHIP BRIDGE - NIGHT", "elements": [
        {"type": "dialogue", "character": "BITS", "text": "Aye, aye, Captain! Course set for home!"}]}, edited=True)
    assert [x["kind"] for x in shot_sync.check(film, sl)][0] == "stale"


def test_a_rewritten_action_is_told_and_does_not_refuse_the_approval(film):
    """A film without dialogue was never out of date, however much of its action changed."""
    def scene(text):
        screenplay.save_scene(film, "S002", {"heading": "INT. STARSHIP BRIDGE - NIGHT", "elements": [
            {"type": "action", "text": text}, {"type": "dialogue", "character": "BITS", "text": "Aye, aye, Captain!"}]}, edited=True)
    scene("The ship turns, slowly.")
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["Hi! My name is Tommy!"]), ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    assert shot_sync.actions_changed(film, sl) == []                              # an older list has no marks: nothing is said
    sl.update(built_from=shot_sync.built_from(film), actions_of=shot_sync.actions_of(film))
    scene("The ship turns slowly")
    assert shot_sync.actions_changed(film, sl) == []                              # a comma is not a rewrite
    scene("The ship explodes.")
    assert shot_sync.actions_changed(film, sl) == ["S002"] and shot_sync.check(film, sl) == []
    from studio_app import film_qa
    shot_list.path(film).parent.mkdir(parents=True, exist_ok=True)
    shot_list.path(film).write_text(json.dumps(sl), encoding="utf-8")
    said = [f for f in film_qa._14("demo", film, None, {}) if "rewritten" in f["text"]]
    assert [(f["level"], "S002" in f["text"]) for f in said] == [("note", True)]


def test_step_14_cannot_be_approved_until_it_matches(film, server):
    sl = shots(("S001", "INT. DINING ROOM - DAY", ["Hi! My name is Tommy!"]))
    shot_list.path(film).parent.mkdir(parents=True, exist_ok=True)
    shot_list.path(film).write_text(json.dumps(sl))
    status, out = server.api("POST", "/api/shot_list_approve", {"project": "demo"})
    assert status == 400 and "does not match the screenplay" in json.dumps(out)
    good = shots(("S001", "INT. LIVING ROOM - DAY", ["Hi! My name is Tommy!"]), ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    shot_list.path(film).write_text(json.dumps(good))
    status, out = server.api("POST", "/api/shot_list_approve", {"project": "demo"})
    assert status == 200


def test_shots_cannot_bring_in_props_the_script_does_not_have(film, monkeypatch):
    sl = {"scenes": [{"id": "S002", "heading": "INT. STARSHIP BRIDGE - NIGHT", "set_visual_description": "A curved viewscreen over two consoles.",
                      "shots": [{"n": 1, "props": ["helm wheel", "the viewscreen", "Bits action figure", "grilled cheese sandwich on a plate"]}]}]}
    import character_identity
    monkeypatch.setattr(character_identity, "_book_cast_names", lambda pd: ["TOMMY", "BITS"])
    dropped = shot_sync.drop_invented_props(film, sl)
    assert sorted(d["prop"] for d in dropped) == ["grilled cheese sandwich on a plate", "helm wheel"]
    assert sl["scenes"][0]["shots"][0]["props"] == ["the viewscreen", "Bits action figure"]


def test_the_camera_is_not_a_prop():
    from studio_app.props_backdrops import extract_hero_props
    found = dict(extract_hero_props([("S1", "Tommy turns to the camera and waves. The camera pushes in."), ("S2", "Mom picks up an old camera.")]))
    assert found == {"Camera": ["S2"]}          # size words like "old" are left out of the name


def test_a_change_note_in_a_shot_stops_the_approval(film):
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["Hi! My name is Tommy!"]), ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    sl["scenes"][1]["shots"][0]["composition"] = "Updated to ensure the box remains in the frame from Shot 1 to Shot 2."
    assert [x["kind"] for x in shot_sync.check(film, sl)] == ["note"]


def test_each_line_knows_its_shot(film):
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["", "", "TOMMY: Hi! My name is Tommy!"]),
               ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    assert shot_sync.line_shots(film, sl) == {("S001", 1): "S001-03", ("S002", 1): "S002-01"}


def test_a_line_recorded_from_other_words_is_recorded_again(film):
    from studio_app import dialogue_record
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["Hi! My name is Tommy!"]), ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    shot_list.path(film).parent.mkdir(parents=True, exist_ok=True)
    shot_list.path(film).write_text(json.dumps(sl))
    dialogue_record.record(film, [("S001-01", "Hi! My name is Tommy!")])
    rec = dialogue_record.load(film)["S001-01"]
    assert rec["shot"] == "S001-01"
    assert dialogue_record.is_current(rec, "Hi!  My name is Tommy!")
    assert not dialogue_record.is_current(rec, "Hi! I'm Tommy!")


def test_a_shot_is_as_long_as_its_line():
    sl = {"scenes": [{"id": "S004", "shots": [{"n": 2, "seconds": 3, "dialogue": "TOMMY: Mission Control, can you help me get my spaceship?"},
                                              {"n": 3, "seconds": 4, "dialogue": ""}]}]}
    out = shot_sync.fit_lines(sl)
    assert out == [{"scene": "S004", "shot": 2, "from": 3.0, "to": 4.1}] and sl["scenes"][0]["shots"][0]["seconds"] == 4.1


def _wav(path, seconds):
    import wave
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(b"\0\0" * int(seconds * 24000))


def test_a_shot_lasts_as_long_as_its_recorded_line_and_knows_who_says_it(film):
    """Gemini C4: the planned length of a shot is at least its recorded lines + 0.35 s (a 3-second shot cut a 4-second
    line); C2: the line's speaker is kept with it, for the lip-sync."""
    from studio_app import dialogue_record, routes_post
    sl = shots(("S001", "INT. LIVING ROOM - DAY", ["Hi! My name is Tommy!"]), ("S002", "INT. STARSHIP BRIDGE - NIGHT", ["Aye, aye, Captain!"]))
    shot_list.path(film).parent.mkdir(parents=True, exist_ok=True)
    shot_list.path(film).write_text(json.dumps(sl))
    _wav(film / "audio" / "dialogue" / "S001-01.wav", 5.0)
    _wav(film / "audio" / "dialogue" / "S002-01.wav", 1.0)
    dialogue_record.record(film, [("S001-01", "Hi! My name is Tommy!", "TOMMY"), ("S002-01", "Aye, aye, Captain!")])
    assert dialogue_record.load(film)["S001-01"]["speaker"] == "TOMMY"
    assert "speaker" not in dialogue_record.load(film)["S002-01"]
    assert routes_post._shotlist_seconds(film) == {"S001-01": 5.35, "S002-01": 4.0}


def test_a_line_said_together_or_over_two_shots_is_filmed():
    """A cue naming several speakers is read as the speakers ("ANNA, BEN: Wow!" is the line "Wow!"), and a line said
    over two shots in a row is filmed: neither stops the Step 14 approval."""
    sh = [{"n": 1, "dialogue": "ANNA, BEN & CARL: Wow!"}, {"n": 2, "dialogue": "ANNA: We made it!"},
          {"n": 3, "dialogue": "ANNA: And the river is still there!"}]
    assert shot_sync.missing_lines(["Wow!", "We made it! And the river is still there!"], sh) == []
    assert shot_sync.missing_lines(["Where is the boat?"], sh) == ["Where is the boat?"]


def test_a_description_is_not_a_change_note():
    from studio_app.shot_continuity_audit import is_change_note
    for t in ("Her eyes fixed toward the window.", "He adjusted their hat.", "The window now shows the sea.",
              "Sam's face in close-up, gaze fixed to the right.", "The viewscreen frame now shows black space and stars.",
              "The light changed to red as the alarm sounds.", "Rex sits instead of standing."):
        assert not is_change_note(t), t
    for t in ("Updated to show the lamp lit.", "Fixed the lamp so it is lit.", "The composition now shows the lamp.",
              "Sam by the box. Fixed to show the vest.", "Sam by the box (updated so the lamp is lit)",
              "Instead of the sofa, Sam sits on the box.", "This now shows the hat."):
        assert is_change_note(t), t


def test_a_line_the_writer_left_out_is_put_in_a_shot():
    """Between the shots of the lines around it, in a shot without a line where its speaker is seen."""
    sh = [shot_list.clean_shot({"type": "WS", "lens_mm": 24, "seconds": 4, "action": a, "dialogue": dl, "characters": c}, n)
          for n, (a, dl, c) in enumerate((("Anna waves.", "ANNA: Hello there.", ["Anna"]), ("Ben looks up.", "", ["Ben"]),
                                          ("Anna points.", "", ["Anna"]), ("Ben nods.", "BEN: Aye.", ["Ben"])), 1)]
    lines = [("ANNA", "Hello there."), ("ANNA", "Set a course for home!"), ("BEN", "Aye.")]
    assert shot_list.place_missing_lines(sh, lines) == [{"shot": 3, "line": "Set a course for home!"}]
    assert sh[2]["dialogue"] == "ANNA: Set a course for home!"
    assert shot_sync.missing_lines([t for _, t in lines], sh) == []


def test_the_writer_is_asked_for_a_line_it_left_out():
    check = shot_list.lines_check(["Set a course for home!"])
    reply = {"breakdown": {k: "x" for k in ("intent", "emotional_beat", "blocking", "performance")},
             "shots": [{"type": "WS", "lens_mm": 24, "seconds": 4, "action": "Anna waves.", "dialogue": ""}]}
    with pytest.raises(ValueError, match="Set a course for home"):
        check(reply)
    reply["shots"][0]["dialogue"] = "ANNA: Set a course for home!"
    check(reply)


def test_a_shot_does_not_refer_to_another_shot():
    t = shot_list.drop_shot_refs("Same kitchen as Shot 1, but the window is dark. Camera behind Anna, matching Shot 1 axis. "
                                 "The framing echoes shot 1 but the light is cold. Ben sits.")
    assert "shot" not in t.lower() and "window is dark" in t and "Ben sits." in t
    assert shot_list.clean_shot({"type": "WS", "lens_mm": 24, "seconds": 4, "action": "Anna waves, as in Shot 2."}, 1)["action"] == "Anna waves."
