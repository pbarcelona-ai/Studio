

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
