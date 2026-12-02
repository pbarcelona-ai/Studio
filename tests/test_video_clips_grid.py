"""Step 18 (video clips) shows every shot of the film, not only the first twelve, and says which shots still need a keyframe
from Step 17 (jsdom, tests/js/videoclips.js)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import TOKEN

JS = Path(__file__).resolve().parent / "js"


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_every_shot_is_in_the_step18_grid(server, book):
    from PIL import Image

    bd = {"intent": "wonder", "emotional_beat": "awe", "blocking": "at the window", "performance": "quiet"}
    scenes = [
        {"id": "S001", "heading": "INT. SHIP - DAY", "breakdown": bd, "shots": [{"n": n, "type": "MS", "seconds": 4} for n in range(1, 11)]},
        {"id": "S002", "heading": "EXT. RINGS - DAY", "breakdown": bd, "shots": [{"n": n, "type": "WS", "seconds": 5} for n in range(1, 6)]},
    ]
    (book / "chapters").mkdir(exist_ok=True)
    (book / "chapters" / "chapter-001.txt").write_text("It was a long day and the story goes on.")   # the other cards of the page load too
    (book / "shots").mkdir(exist_ok=True)
    (book / "shots" / "shotlist.json").write_text(json.dumps({"scenes": scenes}), encoding="utf-8")
    ids = [f"{sc['id']}-{sh['n']:02d}" for sc in scenes for sh in sc["shots"]]
    (book / "keyframes").mkdir(exist_ok=True)
    for sid in ids:
        if sid != "S002-04":                                        # one shot still has no keyframe
            Image.new("RGB", (160, 90), (30, 60, 120)).save(book / "keyframes" / f"{sid}.png")

    r = subprocess.run(["node", "videoclips.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True, text=True, timeout=120)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["options"] == ids                                    # the shot picker lists every shot
    assert [c.split(" ·")[0] for c in out["cards"]] == ids          # all 15 cards, in film order (was cut at 12)
    assert out["redo"] == 14                                        # a redo button for each shot that has a keyframe
    assert [p.split(" ·")[0] for p in out["placeholders"]] == ["S002-04"]
    assert out["summary"].startswith("14 of 15 shots have a keyframe.") and "S002-04" in out["summary"]
