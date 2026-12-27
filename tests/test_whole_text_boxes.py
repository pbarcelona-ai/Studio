"""Long texts are shown and stored whole: the boxes grow with their text, and no description is cut on its way."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

JS = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "static" / "css" / "studio.css").read_text(encoding="utf-8")


def test_long_text_fields_are_growing_boxes():
    for var in ("inpTitle", "inSc", "inLoc", "inW", "lightInput"):
        assert f"const {var} = _v2WholeTextBox();" in JS, var
    assert re.search(r"\.step-panel textarea \{[^}]*field-sizing: content", CSS)


def test_step_17_descriptions_have_no_height_limit():
    rule = re.search(r"\.v2-sc-desc \{([^}]*)\}", CSS)
    assert rule and "max-height" not in rule.group(1)


def test_a_very_long_look_is_whole_everywhere():
    import continuity_book
    from studio_app import routes_post

    look = "a tall man, " + ", ".join(f"solid blue garment {i}" for i in range(400))
    assert continuity_book.sanitize_character_token(look) == look
    assert routes_post._succinct_image_prompt(look) == look
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for ident in ("homePromptInput", "crewRules", "caI2tPrompt", "caV2tPrompt"):
        assert "maxlength" not in re.search(rf'<[^>]*id="{ident}"[^>]*>', page).group(0), ident


def test_fatigues_are_clothes():
    import story_standards

    assert story_standards.WARDROBE.search("a soldier in solid green fatigues")


def test_a_picture_description_is_kept_whole(monkeypatch, tmp_path):
    from studio_app import set_vision_sync as sync

    text = ", ".join(f"solid blue garment {i}" for i in range(20))
    assert len(text) > 260
    pic = tmp_path / "x.png"
    pic.write_bytes(b"x" * 200)
    monkeypatch.setattr(sync, "_call_ollama_vision_json", lambda *a, **k: ({"description": text, "token": text}, "fake"))
    assert sync.describe_character_image(pic, "TOMMY")["token"] == text
    monkeypatch.setattr(sync, "_call_ollama_vision_json", lambda *a, **k: ({"description": text}, "fake"))
    assert sync.describe_character_image(pic, "TOMMY")["token"] == text
