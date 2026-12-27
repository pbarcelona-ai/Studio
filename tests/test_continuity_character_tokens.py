import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import bookkit  # noqa: E402
import continuity_book  # noqa: E402
from studio_app import early_prompt_audit  # noqa: E402


def test_sanitize_character_token_strips_props_distance_and_stage_actions():
    raw = (
        "5-year-old boy with curly brown hair, warm brown eyes, solid red t-shirt, and blue jeans, "
        "sitting cross-legged on the rug, holding his cheese toy, 10 feet away from the TV in the background, "
        "carrying a brass lantern in a wide shot."
    )
    cleaned = continuity_book.sanitize_character_token(raw, fallback="Tommy, boy")
    low = cleaned.lower()
    assert "5-year-old boy" in low
    assert "curly brown hair" in low
    assert "solid red t-shirt" in low
    assert "blue jeans" in low
    assert "cheese toy" not in low
    assert "brass lantern" not in low
    assert "10 feet away" not in low
    assert "background" not in low
    assert "wide shot" not in low
    assert "rug" not in low
    assert not continuity_book.detect_character_token_clutter(cleaned)


def test_bootstrap_from_readin_strips_props_and_distance(tmp_path):
    pdir = tmp_path / "demo_proj"
    (pdir / "screenplay").mkdir(parents=True)
    (pdir / "readin").mkdir(parents=True)
    (pdir / "readin" / "coverage.json").write_text(
        json.dumps({"genre": "family", "tone": "warm", "characters": []}),
        encoding="utf-8",
    )
    (pdir / "screenplay" / "scene-S001.json").write_text(
        json.dumps(
            {
                "id": "S001",
                "heading": "INT. LIVING ROOM - DAY",
                "elements": [
                    {
                        "type": "action",
                        "text": (
                            "TOMMY, a 5-year-old boy with messy brown hair in a green hoodie and sneakers, "
                            "stands 6 feet away from the sofa, holding a wooden sword."
                        ),
                    },
                    {"type": "dialogue", "character": "TOMMY", "text": "Look out!"},
                ],
            }
        ),
        encoding="utf-8",
    )

    book = continuity_book.bootstrap_from_readin(pdir)
    tommy = next(c for c in book["characters"] if c["name"].lower() == "tommy")
    tok = tommy["token"].lower()
    assert "5-year-old boy" in tok
    assert "green hoodie" in tok
    assert "wooden sword" not in tok
    assert "6 feet away" not in tok
    assert "sofa" not in tok


def test_continuity_edit_and_book_audit_clean_character_clutter(tmp_path):
    pdir = tmp_path / "edit_proj"
    pdir.mkdir(parents=True)
    cf = bookkit.continuity_file(pdir)
    cf.write_text(
        json.dumps(
            {
                "title": "Test",
                "setting": "modern",
                "music_theme": "warm",
                "characters": [
                    {
                        "name": "MARA",
                        "token": "Tall woman with auburn hair and navy coat, standing across the room, carrying a silver briefcase",
                        "voice": "female",
                        "personality": {
                            "temperament": "calm",
                            "motivation": "truth",
                            "speech": "crisp",
                            "mannerisms": "steady gaze",
                            "movement": "purposeful",
                        },
                    }
                ],
                "locations": [],
                "props": [],
            }
        ),
        encoding="utf-8",
    )

    report = early_prompt_audit.audit_step(pdir, pdir.name, 9, use_llm=False, auto_apply=True, record_sync=False)
    assert report["ok"] is True
    # the audit suggests; the book is as it was until the user accepts
    assert "silver briefcase" in continuity_book.load(pdir)["characters"][0]["token"]
    (it,) = [i for i in report["issues"] if i.get("look")]
    assert it["target"] == "character:MARA" and "silver briefcase" in it["current_text"]
    tok = it["options"][0]["replacement_text"].lower()
    assert "auburn hair" in tok
    assert "navy coat" in tok
    assert "briefcase" not in tok
    assert "across the room" not in tok

    updated = continuity_book.edit(
        pdir,
        "characters",
        "MARA",
        {"token": "Tall woman with auburn hair and navy coat, 12 feet away in the foreground, holding a flashlight"},
    )
    assert "flashlight" not in updated["token"].lower()
    assert "12 feet away" not in updated["token"].lower()
    assert "foreground" not in updated["token"].lower()


def test_distance_and_speck_clauses_cleaned_from_animal_tokens():
    fox = continuity_book.sanitize_character_token(
        "Beyond it, the fox shrinks to a rust speck in a sea of gold.",
        fallback="A normal fox",
    )
    assert "beyond it" not in fox.lower()
    assert "speck" not in fox.lower()
    assert "sea of gold" not in fox.lower()

    panther = continuity_book.sanitize_character_token(
        "THE PANTHER, a few lengths back, stands in a pocket of broken canes.",
        fallback="A real life cheetah",
    )
    assert "lengths back" not in panther.lower()
    assert "broken canes" not in panther.lower()



def test_voice_gender_uses_whole_words_not_substrings():
    """"solid black leather work boots" made a man female ("her "), and "cowboy" a boy (Hollywood test)."""
    import continuity_book as cb
    scenes = [{"elements": [{"type": "action", "text": "The Keeper grips the rail. His jaw tightens. He climbs."}]}]
    assert cb._voice_from_text("THE KEEPER (40s, solid black leather work boots)", cb._lines_about("The Keeper", scenes)) == "male"
    assert cb._voice_from_text("A cowboy in a weathered hat") == "male"
    assert cb._voice_from_text("JUNE (30s, waitress, platinum bob)") == "female"


def test_possessives_and_capitalised_verbs_are_not_characters():
    import screenplay_import as si
    scenes = [{"elements": [
        {"type": "action", "text": "Through the glass, a MAN'S FACE lit by green glow, eyes wide, hands on the wheel. The man looks out."},
        {"type": "action", "text": "The GALE SLAMS in, a wall of wind. The gale howls. Its breath is cold on his hands."},
        {"type": "action", "text": "A small RED FOX trots in: red-orange fur, white chest. The fox sniffs."}]}]
    assert si.action_character_intros(scenes) == ["RED FOX"]


def test_screenplay_introductions_are_the_character_description():
    """NORA (16, freckles, long blond braid, veil, green overalls) became "A normal nora", voiced male (FDX import)."""
    import continuity_book as cb
    scenes = [{"elements": [
        {"type": "action", "text": "Beehives on a hillside. NORA (16, freckles, long blond braid, green overalls) lifts a frame."},
        {"type": "action", "text": "Her father WALTER (50s, grey stubble, white beekeeping suit) coughs."},
        {"type": "action", "text": "A rival, MR. PIKE (40s, slick black hair), sneers. Nora reads the letter."}]}]
    d = cb._extract_script_descriptions(scenes, ["Nora", "Walter", "Mr. Pike"])
    assert "long blond braid" in d["nora"] and "grey stubble" in d["walter"]
    assert "slick black hair" in d["mr. pike"]                       # "MR." does not end the sentence
    assert cb._voice_from_text("NORA (16, freckles)", cb._lines_about("Nora", scenes), "Nora") == "female"
    assert cb._voice_from_text("WALTER (50s, grey stubble)", cb._lines_about("Walter", scenes), "Walter") == "male"


def test_an_introduction_keeps_no_action_and_two_names_stay_apart():
    """"NORA (…) lifts a honeycomb frame" put the frame in Nora's turnaround and Walter's cough in his."""
    import continuity_book as cb
    scenes = [{"elements": [{"type": "action", "text": "NORA (16, long blond braid, green overalls) hands WALTER (50s, "
                                                      "grey stubble, white suit) a honeycomb frame."}]}]
    d = cb._extract_script_descriptions(scenes, ["Nora", "Walter"])
    assert d["nora"] == "NORA (16, long blond braid, green overalls)"
    assert d["walter"] == "WALTER (50s, grey stubble, white suit)"


def test_locations_keep_their_lighting_and_the_scripts_description():
    """A NIGHT kitchen lost its lighting in the location sanitizer and its plate came out sunny and modern; the
    script's "A warm kitchen with copper pots and jars of amber honey…" never reached Step 13."""
    import continuity_book as cb
    kept = cb.sanitize_and_dedupe_locations([{"name": "FARMHOUSE KITCHEN", "token": "FARMHOUSE KITCHEN, NIGHT",
                                              "lighting": "strict night lighting"}])
    assert kept[0]["lighting"] == "strict night lighting"
    scene = {"heading": "INT. FARMHOUSE KITCHEN - NIGHT", "elements": [
        {"type": "action", "text": "A warm kitchen with copper pots. Nora reads the letter."}]}
    assert cb._opening_set_description(scene, ["Nora"]) == "A warm kitchen with copper pots."


def test_set_plates_have_no_people_and_no_capital_names():
    from studio_app.keyframe_context import _plain_place
    from studio_app.routes_post import _without_people
    assert _without_people("A bustling county fair with striped tents and crowds.") == "a county fair with striped tents."
    assert _plain_place("INT. FARMHOUSE KITCHEN - NIGHT") == "interior farmhouse kitchen, night"


def test_subject_pronouns_and_surnames_in_introductions():
    """GUS (60s, walrus moustache) was voiced female ("Gus puts a hand on her shoulder" is Rosa's shoulder), and
    "TEO DELGADO (20s…) steps down from the last carriage" kept its action because of the surname."""
    import continuity_book as cb
    scenes = [{"elements": [
        {"type": "action", "text": "GUS (60s, walrus moustache, navy uniform), shuffles out. Gus freezes. He looks at "
                                   "the locket around her neck. Gus puts a hand on her shoulder."},
        {"type": "action", "text": "TEO DELGADO (20s, lanky, grey flat cap) steps down from the last carriage."}]}]
    d = cb._extract_script_descriptions(scenes, ["Gus", "Teo"])
    assert d["teo"] == "TEO DELGADO (20s, lanky, grey flat cap)"
    assert cb._voice_from_text(d["gus"], cb._lines_about("Gus", scenes), "Gus") == "male"


def test_adapted_story_cast_uses_the_source_look_child_ages_and_weighs_slips():
    """Prose adaptation (Paper Kite): Kenji's description was only "KENJI's black work boots on the gravel path"
    (the source's grey wool cap and weathered face lost), Aiko, eight, got an adult voice, and one writer slip
    ("His patched orange oilskin" about Hana) made Hana male."""
    import continuity_book as cb
    kenji = cb._best_character_description("KENJI's black work boots on the gravel path, laced tight.",
                                           "Forty, quiet fisherman, grey wool cap, weathered face. Keeps Aiko safe.",
                                           "Kenji")
    assert "grey wool cap" in kenji
    assert cb._voice_from_text("At the crest, AIKO, eight, short black hair whipping across her face.", "", "Aiko") == "child"
    hana = "HANA, seventy, a long silver braid down her back. His patched orange oilskin coat is folded."
    assert cb._voice_from_text(hana, "Seventy, long silver braid. She is the steady anchor.", "Hana") == "female"
    tommy = "TOMMY, five, messy brown hair, in a solid brown t-shirt, blue jeans and white socks, sits on the rug."
    assert cb._best_character_description(tommy, "5-year-old boy in a gold uniform.", "Tommy") == tommy


def test_cast_names_in_capitals_are_cased_as_names():
    import continuity_book as cb
    assert cb._name_case("ZIB'S MOTHER") == "Zib's Mother"            # str.title gave "Zib'S Mother"
    assert cb._name_case("O'BRIEN") == "O'Brien"
    assert cb._name_case("MR. PIKE") == "Mr. Pike"


def test_the_step_08_audit_does_not_undo_the_books_voice(tmp_path):
    """The Step 09 auditor's own pronoun count turned June (a waitress) male from "June refills his coffee" (Sal's)
    and auto-applied it after the book was made."""
    import continuity_book as cb
    pd = tmp_path / "diner"
    (pd / "screenplay").mkdir(parents=True)
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps({"scene": "S001", "heading": "INT. DINER - NIGHT",
        "elements": [{"type": "action", "text": "JUNE BAKER (30s, waitress, platinum bob, mint-green uniform) wipes "
                                                "the counter. SAL (60s, bald, white T-shirt) drinks coffee."},
                     {"type": "action", "text": "June refills his coffee for the fourth time. June steps in front of him."},
                     {"type": "dialogue", "character": "JUNE", "text": "Kitchen's closed."}]}), encoding="utf-8")
    book = cb.bootstrap_from_readin(pd)
    assert {c["name"]: c["voice"] for c in book["characters"]}["June"] == "female"


def test_groups_and_things_that_never_speak_are_story_elements_not_cast(tmp_path):
    """Robot short: "The Crows (flock)" and "The Sunflower" were cast; their person-shaped reference sheets (a man
    wearing a sunflower) walked into the clips. The robot's token was story notes ("core directive", "conflict")."""
    import continuity_book as cb
    assert cb.story_element_kind("The Crows (flock)", "A hungry flock of urban crows.") == "group"
    assert cb.story_element_kind("The Sunflower", "The last of its kind. It does not act but reacts.") == "object"
    assert cb.story_element_kind("The Sunflower", "", speaks=True) == ""          # a talking flower is cast
    assert cb.story_element_kind("Rose", "a florist, 40s") == ""                  # a person's name is never a thing
    tok = cb._visual_sentences("A small, worn garden-maintenance unit with flaking paint, a bent arm. Its core "
                               "directive has outlived its purpose. Internal conflict: its body versus its programming.")
    assert "flaking paint" in tok and "directive" not in tok and "conflict" not in tok
    pd = tmp_path / "robot"
    (pd / "readin").mkdir(parents=True)
    (pd / "readin" / "coverage.json").write_text(json.dumps({"characters": [
        {"name": "The Rusty Garden Robot", "description": "A small, worn garden robot with flaking paint. Its core directive: protect the bloom."},
        {"name": "The Crows (flock)", "description": "A hungry flock of urban crows."},
        {"name": "The Sunflower", "description": "The last bloom on the roof. It does not act but reacts."}]}), encoding="utf-8")
    (pd / "screenplay").mkdir()
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps({"scene": "S001", "heading": "EXT. ROOFTOP - SUNSET",
        "elements": [{"type": "action", "text": "The robot tends the sunflower. The crows wheel in."}]}), encoding="utf-8")
    book = cb.bootstrap_from_readin(pd)
    assert [c["name"] for c in book["characters"]] == ["The Rusty Garden Robot"]
    assert {p["name"]: p.get("kind") for p in book["props"]} == {"The Crows": "group", "The Sunflower": "object"}
    assert "directive" not in book["characters"][0]["token"]


def test_story_elements_stay_out_of_the_step_11_turnaround_list(tmp_path, monkeypatch):
    """Robot short (re-run): the book cast only the robot, but Step 12 gathered names from the coverage too and drew
    "The Crows" and "The Sunflower" as people again."""
    import continuity_book as cb
    from studio_app import routes_get
    from studio_app.api import Request
    book = {"characters": [{"name": "The Robot", "token": "a small rusty garden robot"}],
            "props": [{"name": "The Crows", "kind": "group", "from_cast": "The Crows (flock)"},
                      {"name": "The Sunflower", "kind": "object"}, {"name": "the watering can", "token": "tin"}]}
    assert cb.story_element_names(book) == {"the crows", "the crows (flock)", "the sunflower"}
    pd = tmp_path / "robot"
    (pd / "readin").mkdir(parents=True)
    (pd / "robot.json").write_text(json.dumps(book), encoding="utf-8")
    (pd / "readin" / "coverage.json").write_text(json.dumps({"characters": [
        {"name": "The Robot"}, {"name": "The Crows (flock)"}, {"name": "The Sunflower"}]}), encoding="utf-8")
    monkeypatch.setattr(routes_get, "pdir", lambda slug, kind="book": pd)
    names = [c["name"] for c in routes_get._v2_turnarounds(Request(query={"project": ["robot"]}, body={}))["characters"]]
    assert names == ["The Robot"]


def test_heist_cast_sound_cues_device_voices_pov_notes_and_an_undescribed_hero(tmp_path):
    """Heist short (re-run): SLAM and THUD (sound cues in capitals) and "PA (V.O.)" were cast and given reference
    sheets; "Thief A (POV)" kept its camera note, so the shots' "Thief A" had no look; his look was "Internal flaw: …"
    and then "protagonist", and he was drawn as a copy of Thief B."""
    import continuity_book as cb
    import screenplay_import as si
    scenes = [{"scene": "S001", "heading": "INT. VAULT - NIGHT", "elements": [
        {"type": "action", "text": "THIEF B, younger, solid navy bomber jacket, solid olive cargo pants, grins."},
        {"type": "action", "text": "The vault's outer door SLAMS shut. A dry, cracking THUD. Metal shudders."},
        {"type": "dialogue", "character": "B", "text": "You done, A?"},
        {"type": "dialogue", "character": "PA (V.O.)", "text": "Lockdown engaged."},
        {"type": "action", "text": "A's hands are on the wheel. The SLAM still echoes in his bones. He turns it."},
        {"type": "action", "text": "B sets the case on the curb. A flat THUD. He opens it."}]}]
    assert "SLAM" not in si.action_character_intros(scenes) and "THUD" not in si.action_character_intros(scenes)
    notes = cb._visual_sentences("Meticulous, quiet. Internal flaw: cannot accept another's hands on his score. "
                                 "Speech: clipped.")
    assert "flaw" not in notes and "Speech" not in notes
    assert "navy coat" in cb._visual_sentences("Wardrobe: navy coat, red scarf. Arc: learns to trust.")
    pd = tmp_path / "heist"
    (pd / "readin").mkdir(parents=True)
    (pd / "readin" / "coverage.json").write_text(json.dumps({"characters": [
        {"name": "Thief A (POV)", "description": "Meticulous, quiet. Internal flaw: pride reads as control."},
        {"name": "Thief B", "description": "Reckless, fast-talking."}]}), encoding="utf-8")
    (pd / "screenplay").mkdir()
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps(scenes[0]), encoding="utf-8")
    cb.bootstrap_from_readin(pd)
    cast = {c["name"]: c for c in cb.load(pd)["characters"]}
    assert set(cast) == {"Thief A", "Thief B"}, cast
    a = cast["Thief A"]["token"]
    assert "flaw" not in a and "protagonist" not in a and "navy" not in a and "olive" not in a
    assert "wearing" not in a and "hair" not in a                # the story gives him none: the user is asked
    assert cb.default_look("Wren", "narrator") == "" and "a woman" in cb.default_look("Ada", "female")


def test_a_capitalised_part_of_a_cast_name_is_not_another_character(tmp_path):
    """Heist short run 3: "THIEF A's gloved hand" put a third character "Thief" beside Thief A and Thief B; and the
    look "The meticulous one. No backstory…" (nothing visible) stood, so both thieves were drawn alike."""
    import continuity_book as cb
    pd = tmp_path / "heist3"
    (pd / "readin").mkdir(parents=True)
    (pd / "readin" / "coverage.json").write_text(json.dumps({"characters": [
        {"name": "Thief A", "description": "The meticulous one. No backstory beyond the rivalry is present in source."},
        {"name": "Thief B", "description": "The reckless counterpart. No backstory beyond the rivalry."}]}), encoding="utf-8")
    (pd / "screenplay").mkdir()
    (pd / "screenplay" / "scene-S001.json").write_text(json.dumps({"scene": "S001", "heading": "INT. VAULT - NIGHT",
        "elements": [{"type": "action", "text": "A gloved hand, THIEF A's, sets the final pin. THIEF A's jaw sets."},
                     {"type": "action", "text": "THIEF B blinks. THIEF B's knuckles whiten. He grips the case."},
                     {"type": "dialogue", "character": "THIEF A", "text": "Now."}]}), encoding="utf-8")
    cb.bootstrap_from_readin(pd)
    cast = {c["name"]: c["token"] for c in cb.load(pd)["characters"]}
    assert set(cast) == {"Thief A", "Thief B"}, cast
    assert "meticulous" not in cast["Thief A"] and cast["Thief A"] != cast["Thief B"].replace("Thief B", "Thief A")


def test_fox_short_height_hair_and_grandfather():
    """Fox short: the fox and the grandfather were given a child's height (they mention "the girl"); the grandfather
    was "in his thirties"; a person with no hairstyle got a new one in every shot."""
    import continuity_book as cb
    from studio_app.early_prompt_audit import _is_kind, _CHILD_WORDS, _DOG_WORDS
    assert _is_kind("The Girl", "the girl's red wool coat", _CHILD_WORDS)
    assert not _is_kind("The Glowing White Fox", "a luminous white fox ... leads the girl", _CHILD_WORDS)
    assert not _is_kind("The Grandfather", "the girl's missing grandfather", _CHILD_WORDS)
    assert _is_kind("Rex", "a scruffy terrier with a red collar", _DOG_WORDS) and not _is_kind("Sam", "sam walks the dog", _DOG_WORDS)
    assert "sixties" in cb.default_look("The Grandfather", "male", "kneels by a fire", "")
    assert cb.default_hair("The Grandfather", "", older=True) == "short grey hair"
    assert cb.default_look("The Glowing White Fox", "female", "A luminous white fox", "") == ""


def test_decade_age_is_an_age():
    """Lighthouse re-run: "THE KEEPER, mid-fifties, navy overcoat…" was given "a man in his thirties" as well."""
    import continuity_book as cb
    import story_standards as std
    assert std.AGE.search("THE KEEPER, mid-fifties, solid dark navy wool overcoat")
    assert "mid fifties" in cb.default_look("The Keeper", "male", "THE KEEPER, mid-fifties, navy overcoat", "")


def test_robot_look_from_nameless_fragments_and_alias():
    """Robot short re-run: coverage's "The Robot" is the script's "GARDEN ROBOT" (a second, empty cast entry), and
    the script's look came as nameless fragments ("Dark grey metal body. … One amber eye-lens, cracked."), while
    "Beak and chest strike the robot's front" became the robot's look."""
    import continuity_book as cb
    scenes = [{"elements": [
        {"type": "action", "text": "A corroded hand finds the stem. The GARDEN ROBOT crouches beside a planter. Dark "
                                   "grey metal body. Orange-brown rust streaking its torso. One amber eye-lens, cracked. "
                                   "Flakes of rust shake loose from its shoulder."},
        {"type": "action", "text": "A crow dives. Beak and chest strike the robot's front, the impact catching the left "
                                   "shoulder."}]}]
    d = cb._extract_script_descriptions(scenes, ["The Robot"], {"the robot": ["GARDEN ROBOT"]})
    assert d["the robot"].startswith("Dark grey metal body.") and "eye-lens" in d["the robot"]
    assert "Beak" not in d["the robot"] and "Flakes" not in d["the robot"]


def test_robot_look_from_mid_sentence_intro_not_sounds():
    """Robot short run 4: the introduction came mid-sentence ("Beside it, a small GARDEN ROBOT sits in standby.") and
    its fragments were one long piece, so a later moment ("A thin ring of amber light. A motor whir… A low mechanical
    groan from its shoulder joint.") became the robot's look."""
    import continuity_book as cb
    scenes = [{"elements": [
        {"type": "action", "text": "A single SUNFLOWER stands. Beside it, a small GARDEN ROBOT sits in standby. Rounded "
                                   "torso streaked with solid orange rust. One optical lens, clouded with dust. Jaw closed."},
        {"type": "action", "text": "The robot's lens flickers. A thin ring of amber light, no wider than a filament. A "
                                   "motor whir, small and strained. A low mechanical groan from its shoulder joint."}]}]
    d = cb._extract_script_descriptions(scenes, ["The Robot"], {"the robot": ["GARDEN ROBOT"]})["the robot"]
    assert d.startswith("Rounded torso streaked with solid orange rust.") and "optical lens" in d
    assert "amber light" not in d and "whir" not in d and "groan" not in d


def test_a_line_said_together_names_each_speaker_not_a_new_character(tmp_path):
    """A cue naming several speakers (a line said together) became one character of that name: the writer could never
    give its record, so Step 09 stopped, and a character who speaks only in that line had no record of their own."""
    import cast_records
    import read_it_in
    assert cast_records.cue_names("TOMMY, JUDAH, KIBBLE, BITS") == ["TOMMY", "JUDAH", "KIBBLE", "BITS"]
    assert cast_records.cue_names("TOMMY & JUDAH (O.S.)") == ["TOMMY", "JUDAH"]
    assert cast_records.cue_names("ALL") == [] and cast_records.cue_names("MOM (V.O.)") == ["MOM"]
    assert cast_records.cue_names("MR. AND MRS. SMITH") == ["MR. AND MRS. SMITH"]
    pdir = tmp_path / "together"
    (pdir / "screenplay").mkdir(parents=True)
    (pdir / "readin").mkdir(parents=True)
    (pdir / "readin" / "coverage.json").write_text(json.dumps({"genre": "family", "characters": []}), encoding="utf-8")
    (pdir / "screenplay" / "scene-S001.json").write_text(json.dumps({"id": "S001", "heading": "INT. BRIDGE - DAY", "elements": [
        {"type": "action", "text": "TOMMY, a 5-year-old boy, and JUDAH, a big black dog, stand at the helm."},
        {"type": "dialogue", "character": "TOMMY", "text": "Ready?"},
        {"type": "dialogue", "character": "TOMMY, JUDAH, KIBBLE, BITS", "text": "Blast off!"}]}), encoding="utf-8")
    names = sorted(c["name"].lower() for c in continuity_book.bootstrap_from_readin(pdir)["characters"])
    assert names == ["bits", "judah", "kibble", "tommy"]
    assert read_it_in.script_cast([{"elements": [{"type": "dialogue", "character": "TOMMY AND JUDAH", "text": "Hi"}]}]) == {"TOMMY", "JUDAH"}


def test_an_animals_own_colour_is_the_inputs(tmp_path):
    """The input says "his big black dog"; the screenplay wrote "a golden retriever" and the book (token and record)
    followed it. The facts check compares an animal's colour too, and restores it."""
    import bookkit
    import step_layout
    import story_facts
    root = step_layout.project_path(tmp_path / "p")
    book = {"characters": [{"name": "Judah", "token": "a golden retriever dog, golden fur, solid blue vest",
                            "record": {"who": "a golden retriever dog", "hair": "golden fur", "outfit": "solid blue vest"}}]}
    cf = bookkit.continuity_file(root)
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(book), encoding="utf-8")
    story_facts.facts_path(root).parent.mkdir(parents=True, exist_ok=True)
    story_facts.facts_path(root).write_text(json.dumps({"characters": [{"name": "Judah", "facts": [
        {"text": "big black dog", "quote": "Judah, his big black dog"}]}]}), encoding="utf-8")
    assert {x["garment"] for x in story_facts.check_book(root)} == {"dog", "fur"}
    assert story_facts.restore_book(root)["left"] == []
    judah = continuity_book.load(root)["characters"][0]
    assert judah["token"] == "a black retriever dog, black fur, solid blue vest"
    assert judah["record"] == {"who": "a black retriever dog", "hair": "black fur", "outfit": "solid blue vest"}
    assert story_facts.check_book(root) == []
