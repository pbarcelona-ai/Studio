"""#15: the negative prompt follows the look; the LTX video apps take Studio's negative in place of their own."""
import json
from pathlib import Path

import look_negative

ROOT = Path(__file__).resolve().parents[1]


def test_an_animated_look_never_turns_away_from_cartoon():
    for look in ("pixar_3d", "anime", "claymation", "toy_bricks", "cartoon_2d"):
        neg = look_negative.negative_for(look).lower()
        assert "cartoon" not in neg and "childish" not in neg and "toy" not in neg.replace("toy-like", ""), look
        assert "watermark" in neg and "captions" in neg


def test_a_live_action_look_turns_away_from_drawing():
    assert "cartoon" in look_negative.negative_for("live_action")


def test_the_video_apps_take_the_negative():
    for app, node in (("video", "398:373"), ("video-t2v", "405:373")):
        d = json.loads((ROOT / "apps" / app / "app.json").read_text(encoding="utf-8"))
        neg = next(i for i in d["inputs"] if i["id"] == "negative")
        assert neg["bind"] == [{"node": node, "field": "text"}]
        wf = json.loads((ROOT / "apps" / app / "workflow.api.json").read_text(encoding="utf-8"))
        assert wf[node]["class_type"] == "CLIPTextEncode"
