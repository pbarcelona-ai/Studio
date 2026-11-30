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


def test_continuity_edit_and_step7_audit_clean_character_clutter(tmp_path):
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

    report = early_prompt_audit.audit_step(pdir, pdir.name, 7, use_llm=False, auto_apply=True, record_bidirectional=False)
    assert report["ok"] is True
    assert report["fixes_applied"] >= 1
    reloaded = continuity_book.load(pdir)
    tok = reloaded["characters"][0]["token"].lower()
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

