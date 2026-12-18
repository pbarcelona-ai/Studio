"""Subject detection for the anatomy negatives: whole words, the subject named first (full test 02 found a beetle film given
human negatives because "character" appeared in its constraints, and "giant" counted as an ant)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from studio_app import anatomical_constraints as anat  # noqa: E402


def _kind(prompt: str) -> str:
    c = anat.detect_subject_type(prompt)
    return "" if c is None else ("human" if "person" in c.subject_keywords else c.subject_keywords[0])


def test_the_subject_named_first_wins():
    assert _kind("A small blue beetle courier drives a toy truck. Keep every character's colours identical.") == "insect"
    assert _kind("A woman walks her dog in the park") == "human"
    assert _kind("A dog walks beside a woman in the park") == "fox"          # the dog family's entry


def test_whole_words_only():
    assert _kind("A giant plant in a greenhouse") == ""                      # not an ant
    assert _kind("Many lanterns at the location") == ""                     # not a man, not a cat
    assert _kind("Three ants carry a crumb") == "insect"                     # plurals count


def test_generic_words_are_not_a_person():
    assert _kind("A character portrait with hands on the face") == ""


def test_negatives_follow_the_subject():
    neg = anat.build_anatomical_negatives("A beetle in a red cap, every character on model", "blurry")
    assert neg.startswith("blurry") and "eight legs" in neg and "four arms" not in neg and "three eyes" not in neg


def test_opt_out_is_whole_words():
    assert anat.build_anatomical_negatives("An alien pilot with three eyes", "x") == "x"
    assert anat.detect_subject_type("A man reads about salient points") is not None    # "salient" is not "alien"


def test_a_named_creature_beats_a_vehicle_or_scenery():
    # the vehicle and scenery rules ban faces and creatures: they lead only when nothing living is named (full test 02a)
    assert _kind("The leaf raft carrying a tin truck and Bix, a small beetle courier") == "insect"
    neg = anat.build_anatomical_negatives("A tin truck drives past Bix, a blue beetle", "")
    assert "creature" not in neg and "face" not in neg
    assert "creature" in anat.build_anatomical_negatives("A red truck parked on a road", "")


def test_snails_and_ladybugs_are_creatures():
    assert "face" not in anat.build_anatomical_negatives("Sheldon, an old garden snail with spectacles, in a garden", "")
    assert _kind("Lulu, a round red ladybug in a party hat") == "insect"
