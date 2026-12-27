"""The 3D cast lineup has every character of Step 11, at the height its description states."""
import json
from pathlib import Path

import pytest

from local_runners import blender_runner as br


@pytest.mark.parametrize("text,metres", [
    ("a rag doll, eight inches tall, soft body", 0.203), ("a boy, 3-foot 6-inches tall", 1.067), ("5 feet 6 inches tall", 1.676),
    ("a man 1.8 m tall", 1.8), ("a plant 40 cm high", 0.4), ("a man with a 6-inch scar", None), ("a tall man", None), ("", None),
])
def test_a_stated_height_is_read(text, metres):
    assert br.stated_height(text) == metres


def test_everyone_on_a_step_11_card_is_in_the_lineup(tmp_path: Path):
    folder = tmp_path / "steps" / "11_cast" / "characters"
    folder.mkdir(parents=True)
    for i in range(11):
        (folder / f"c{i:02d}.json").write_text(json.dumps({"name": f"HERO {i}", "description": "a woman"}), encoding="utf-8")
    (folder / "toy.json").write_text(json.dumps({"name": "PIP", "description": "a soldier action figure, six inches tall"}), encoding="utf-8")
    (folder / "voice.json").write_text(json.dumps({"name": "THE VOICE", "description": "never appears on screen"}), encoding="utf-8")
    specs, left_out = br.cast_specs(tmp_path)
    assert len(specs) == 12 and left_out == ["THE VOICE"]
    pip = next(s for s in specs if s["name"] == "PIP")
    assert pip["kind"] == "toy" and pip["height_m"] == 0.152
