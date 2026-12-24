import pytest


def test_a_note_about_speech_is_not_dialogue():
    """The writer put "(continuation of dialogue from previous shot – no new lines…)" in a shot's dialogue field."""
    import shot_list
    base = {"type": "MS", "lens_mm": 35, "seconds": 4, "action": "They laugh."}
    note = "(continuation of dialogue from previous shot - no new lines; only the tail of the laugh)"
    assert shot_list.clean_shot({**base, "dialogue": note}, 1)["dialogue"] == ""
    assert shot_list.clean_shot({**base, "dialogue": "(quietly) Not yet."}, 1)["dialogue"] == "(quietly) Not yet."


def test_a_character_said_to_be_off_screen_is_not_in_the_shots_cast():
    """Diner test: June's close-up listed Sal although "facing left toward Sal (off-screen)"; the keyframe made Sal
    its subject, June turned her back and lip-sync found no face."""
    import shot_list
    shot = {"type": "MCU", "lens_mm": 50, "height": "eye", "movement": "static", "seconds": 4, "transition": "cut",
            "priority": 1, "action": "June holds his look without flinching.", "composition": "June centred, chest-up.",
            "blocking": "June stands at the counter, facing left toward Sal (off-screen).", "dialogue": "Somebody always comes, Sal.",
            "characters": ["JUNE", "Sal"], "props": []}
    assert shot_list.clean_shot(shot, 3)["characters"] == ["JUNE"]
    assert shot_list.off_screen("Agent Cross", "The off-screen voice of Cross calls out.")
    assert not shot_list.off_screen("Sal", "Over Sal's shoulder onto June.")


def test_off_screen_never_drops_a_character_for_a_common_word_of_its_name():
    import shot_list
    assert not shot_list.off_screen("Zib's Mother", "Sal's mother calls (off-screen).")
    assert not shot_list.off_screen("Old Man", "A man off-screen shouts.")
    assert shot_list.off_screen("Teo Delgado", "Teo (O.S.) laughs.")


def test_a_reviewer_edit_instruction_is_carried_out_not_pasted_in():
    """Heist short: the Script Supervisor answered "Prepend to the blocking: '…' Then continue: '…'" and that sentence
    became the shot's blocking, then text in the keyframe prompt."""
    import shot_list
    v = ("Prepend to the blocking: 'Koan's right hand detaches from Vex's left hand on the rim.' "
         "Then continue: 'Koan's right hand catches the cutter's handle.'")
    out = shot_list.resolve_edit("old blocking", v)
    assert out == "Koan's right hand detaches from Vex's left hand on the rim. Koan's right hand catches the cutter's handle."
    assert shot_list.resolve_edit("Vex stands left.", "Append: 'Koan stands right.'") == "Vex stands left. Koan stands right."
    assert shot_list.resolve_edit("x", "Vex stands left of the case.") == "Vex stands left of the case."
    assert shot_list.resolve_edit("x", "Change the blocking so Vex is left") == ""


def _data():
    return {"scenes": [{"id": "S001", "shots": [{"n": 1, "type": "wide", "characters": ["Tom"], "props": [], "action": "runs",
                                                  "lighting": "day", "composition": "Tom left", "blocking": ""}]}]}


def test_a_continuity_note_without_its_issue_key_does_not_lose_the_shot_list():
    """test_project2, 2026-12-19: the local model left 'issue' out of one note and the run stopped after all ten scenes."""
    import shot_list
    reply = {"issues": [{"scene": "S001", "shot": 1, "field": "composition", "value": "Tom on the right"},
                        {"scene": "S001", "shot": 1, "description": "Tom's cap is missing"},
                        {"scene": "S001"}, "a loose note"]}
    shot_list.check_continuity_reply(reply)                                   # the shape is enough
    data = _data()
    notes = shot_list.continuity_check(data, {"characters": [], "locations": [], "props": []}, lambda *a: reply)
    assert data["scenes"][0]["shots"][0]["composition"] == "Tom on the right"
    assert [n["issue"] for n in notes] == ["composition changed for continuity", "Tom's cap is missing", "a loose note"]


def test_a_continuity_reply_of_the_wrong_shape_is_still_refused():
    import shot_list
    with pytest.raises(ValueError):
        shot_list.check_continuity_reply({"notes": []})


def test_a_field_cut_off_mid_sentence_ends_at_its_last_whole_word():
    import shot_list as sl
    assert sl.end_whole("Sam pulls out the toys. He holds both under his arms and.") == \
        "Sam pulls out the toys. He holds both under his arms."
    assert sl.end_whole("Rex sits by the door, then") == "Rex sits by the door."
    assert sl.end_whole("the box he climbs up to.") == "the box he climbs up to."         # a whole sentence stays
    assert sl.end_whole("Sam runs to the door") == "Sam runs to the door"                  # nothing cut: as it was


def test_a_scene_inside_a_wardrobe_range_gets_that_row():
    """S005 is in "S004-S008": a text search found only the scenes a range starts or ends with, so the shot list
    never heard of the dog's vest, or of the toy being a real man, in the middle scenes."""
    import shot_list as sl
    assert sl._in_scenes("S005", "S004-S008") and sl._in_scenes("S010", "S001-S003,S009-S9999")
    assert not sl._in_scenes("S005", "S001-S003,S009-S9999") and not sl._in_scenes("", "S001")


def test_a_moving_camera_keeps_its_reason_and_a_locked_one_has_none():
    import shot_list
    base = {"type": "MS", "lens_mm": 35, "seconds": 3, "action": "Sam spots the comet.", "characters": ["Sam"]}
    moved = shot_list.clean_shot({**base, "movement": "push in", "move_why": "toward Sam as he spots the comet."}, 1)
    assert moved["move_why"] == "toward Sam as he spots the comet"
    assert shot_list.move_phrase(moved) == "push in, toward Sam as he spots the comet"
    still = shot_list.clean_shot({**base, "movement": "static", "move_why": "toward Sam"}, 2)
    assert "move_why" not in still and shot_list.move_phrase(still) == ""


def test_a_move_written_without_a_reason_gets_the_one_it_implies():
    import shot_list
    assert shot_list.move_phrase({"movement": "push in", "characters": ["Sam"], "action": "Sam points."}) == "push in, toward Sam"
    assert shot_list.move_phrase({"movement": "truck", "characters": ["Sam", "Dot"],
                                  "action": "Dot steers hard left; Sam holds on."}) == "truck, following Dot"   # the one the action names first
    assert shot_list.move_phrase({"movement": "push in", "characters": ["Sam"],
                                  "action": "A golden glow outlines the box."}) == "push in"                     # not about Sam: no guess
    assert shot_list.move_phrase({"movement": "handheld", "characters": ["Sam"], "action": "Sam grips the console."}) == "handheld"
    assert shot_list.move_phrase({"movement": "tilt", "characters": ["Rex"], "action": "Rex sits."}) == "tilt"  # a tilt implies no subject


def test_a_character_the_scene_does_not_have_is_taken_out_of_its_shots():
    """The shot writer put the mother on the imagined starship ("all characters on the command deck")."""
    import shot_list
    sc = {"block": {"characters": ["Sam", "Rex", "Max"]},
          "elements": [{"type": "action", "text": "The ship threads through the rings."},
                       {"type": "dialogue", "character": "SAM, REX", "text": "Wow!"}]}
    shots = [{"characters": ["Sam", "Rex", "Mom"], "framing": {"Mom": "back only"},
              "action": "The crew faces the viewscreen. Mom stands one step behind Sam.", "blocking": "Mom at left. Rex sits."},
             {"characters": ["Captain Sam"], "action": "Captain Sam salutes."}]
    assert shot_list.keep_scene_cast(shots, sc) == ["Mom"]
    assert shots[0]["characters"] == ["Sam", "Rex"] and shots[0]["framing"] == {}
    assert shots[0]["action"] == "The crew faces the viewscreen." and shots[0]["blocking"] == "Rex sits."
    assert shots[1]["characters"] == ["Captain Sam"]                     # a role title of a cast member stays
    assert shot_list.keep_scene_cast([{"characters": ["Mom"], "action": "x"}], {"block": {}, "elements": []}) == []


def test_the_shot_writer_is_told_who_is_in_the_scene():
    import shot_list
    line = shot_list.in_scene_line({"block": {"characters": ["Sam", "Rex (a dog)", "Rex"]}})
    assert line.startswith("IN THIS SCENE: only Sam, Rex.") and "the crew" in line
    assert shot_list.in_scene_line({"block": {}}) == ""
    assert "{in_scene}" in shot_list.SCENE_PROMPT


def test_the_shot_writer_is_given_the_scenes_story():
    """The plan's goal, conflict, turning point and outcome of each scene were only checked and shown."""
    import shot_list
    line = shot_list.story_line({"story": {"goal": "Sam wants to reach the moon", "turning_point": "Rex finds the map"}})
    assert line.startswith("THE SCENE'S STORY: goal: Sam wants to reach the moon; turning point: Rex finds the map.")
    assert "land the turning point" in line and shot_list.story_line({}) == "" and "{story}" in shot_list.SCENE_PROMPT
