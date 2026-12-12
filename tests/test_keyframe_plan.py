"""Making keyframes plans runs only for the shots that have no picture yet (a re-rolled shot has none)."""
import pytest

from studio_app import generation, planner
from studio_app.common import PlanError

KAGGLE = {"service": "kaggle", "gpu": "NvidiaTeslaT4", "kaggle_user": "pat"}


def plan(**kw):
    return planner.build_plan({"project": "demo", **KAGGLE, "keyframe_model": "flux2_klein_4b", "movies": {"mode": "all"}, **kw})


def _pics(book, rows):
    kf = book / "images" / "flux2_klein_4b_keyframes"
    kf.mkdir(parents=True, exist_ok=True)
    for n in rows:
        (kf / f"image-{n:04d}.png").write_bytes(b"p")
    return kf


def test_only_the_missing_rows_are_made(book):
    _pics(book, [1, 2])
    labels = [s["label"] for s in plan(steps={"keyframes": True})]
    assert [x for x in labels if "keyframes flux2" in x] == ["Movie 1 keyframes flux2_klein_4b: rows 3-4"]


def test_gaps_become_separate_runs_and_a_rerolled_shot_is_made_again(book):
    kf = _pics(book, [1, 3])
    (kf / "takes").mkdir()
    (kf / "takes" / "image-0002-t1.png").write_bytes(b"old")            # shot 2 was re-rolled: its old picture is a take
    labels = [s["label"] for s in plan(steps={"keyframes": True})]
    assert [x.split(": ")[1] for x in labels if "keyframes flux2" in x] == ["rows 2-2", "rows 4-4"]


def test_nothing_to_make_says_so(book):
    _pics(book, [1, 2, 3, 4])
    with pytest.raises(PlanError, match="Every shot has a picture"):
        plan(steps={"keyframes": True})
    steps = plan(steps={"keyframes": True, "video": True}, video_models=["ltx_video_i2v"])     # video still goes ahead from the pictures
    assert any("video ltx_video_i2v" in s["label"] for s in steps) and not any("keyframes flux2" in s["label"] for s in steps)


def test_pictures_missing():
    from pathlib import Path
    assert generation.pictures_missing(Path("/nonexistent"), 3, 6) == [(3, 6)]


def test_a_short_shot_name_finds_its_cast_member_and_articles_are_no_aliases():
    """Robot short: the shot list said "ROBOT" for "The Rusty Garden Robot"; unmatched, the robot had no token and no
    reference in any keyframe and was redesigned in every shot. The context also registered "the" as an alias."""
    from studio_app import keyframe_context as kc
    rec = {"name": "The Rusty Garden Robot", "token": "a small worn garden robot", "archetype": "", "style_override": "",
           "ref_photo": None}
    ctx = {"cast_profiles": {"the rusty garden robot": rec}, "known_names": ["The Rusty Garden Robot"],
           "identity_overrides": {}}
    sh = {"characters": ["ROBOT", "SUNFLOWER"], "action": "The robot tends the sunflower."}
    assert kc.resolve_shot_characters(sh, "S001", "EXT. ROOFTOP", ctx) == ["The Rusty Garden Robot", "SUNFLOWER"]


def test_hands_in_a_stylised_close_up_are_told_their_material():
    """Heist short (claymation): close-ups of hands drew realistic wrinkled human hands."""
    from studio_app import keyframe_context as kc
    assert "plasticine clay" in kc._HAND_MATERIAL["claymation"]
    assert "live_action" not in kc._HAND_MATERIAL                     # real hands are right in live action


def test_lettered_names_get_no_shared_nickname():
    """Heist short: "Thief A" lost its "A" as an article, so "Thief" became Thief B's nickname and a stranger was
    drawn into a Thief B shot from "the thief" in its text."""
    from studio_app.keyframe_context import nickname_of
    assert nickname_of("thief a") == "" and nickname_of("thief b") == ""
    assert nickname_of("arthur penn") == "arthur" and nickname_of("the rusty garden robot") == ""


def test_prop_token_names_the_prop():
    """Robot short: the Sunflower's look "The last living flower on the rooftop" drew a pink daisy."""
    from studio_app.keyframe_context import named_prop_token as n
    assert n("Sunflower", "The last living flower on the rooftop.") == "Sunflower: The last living flower on the rooftop."
    assert n("The Brass Key", "a small brass key with a worn bow") == "a small brass key with a worn bow"
    assert n("Sunflowers", "Two tall sunflowers in a pot") == "Two tall sunflowers in a pot"


def test_framing_notes_and_describing_words_are_no_names():
    """Fox short run 4: "The White Fox" gave the nickname "white" (a third character from "white snow"), and "THE GIRL
    (hand only)" got its own face crop while "WHITE FOX (distant glow)" got no reference."""
    from studio_app.keyframe_context import nickname_of, resolve_shot_characters
    assert nickname_of("the white fox") == "" and nickname_of("the rusty garden robot") == ""
    ctx = {"cast_profiles": {"the girl": {"name": "The Girl", "token": "a girl"},
                             "the white fox": {"name": "The White Fox", "token": "a white fox"}},
           "known_names": ["The Girl", "The White Fox"], "identity_overrides": {}, "cast_lock_scenes": {},
           "wardrobe_states": {}}
    sh = {"characters": ["THE GIRL (hand only)", "WHITE FOX (distant glow)"], "composition": "", "action": ""}
    assert resolve_shot_characters(sh, "S001", "EXT. FOREST", ctx) == ["THE GIRL", "The White Fox"]
