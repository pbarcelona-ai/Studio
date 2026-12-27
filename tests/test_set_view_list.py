"""Set pictures converted at the same time are all listed on the Step 13 card (sets_views.json)."""
import json
import threading
from types import SimpleNamespace

import pytest

from studio_app import routes_post

PIC = b"\x89PNG" + b"x" * 300
VIEWS = ("blender_wide", "blender_reverse", "blender_ots", "blender_top_down")


@pytest.fixture
def pd(tmp_path):
    (tmp_path / "assets/sets/blender_3d").mkdir(parents=True)
    views = [{"id": "main", "label": "Main", "notes": "", "ref_image": "", "converted_image": ""}]
    for v in VIEWS:
        rel = f"assets/sets/blender_3d/den_{v}.png"
        (tmp_path / rel).write_bytes(PIC)
        views.append({"id": v, "label": v, "notes": "", "ref_image": rel, "converted_image": ""})
    (tmp_path / "sets_views.json").write_text(json.dumps({"sets": {"den": {"name": "Den", "views": views}}}))
    return tmp_path


def _converted(pd):
    doc = json.loads((pd / "sets_views.json").read_text(encoding="utf-8"))
    return {v["id"] for v in doc["sets"]["den"]["views"] if v["converted_image"]}


def test_four_conversions_at_once_are_all_listed(pd, monkeypatch):
    together = threading.Barrier(4)

    def draw(prompt, out, **k):
        together.wait(10)                                  # all four have read the list before the first one saves it
        out.write_bytes(PIC)
        return "model"
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", draw)
    monkeypatch.setattr(routes_post, "_cast_checked_picture", lambda *a, **k: {"ran": False, "passed": True})
    ts = [threading.Thread(target=routes_post._render_set_view_plate, args=("demo", pd, "Den"), kwargs={"view_id": v}) for v in VIEWS]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert _converted(pd) == set(VIEWS)
    assert not list(pd.glob("*.tmp"))


def test_a_lost_picture_is_listed_again_and_a_deleted_one_is_not(pd, monkeypatch):
    for v in ("blender_ots", "blender_reverse"):
        (pd / f"assets/sets/den__view_{v}.png").write_bytes(PIC)
    assert len(routes_post.list_lost_set_pictures(pd)) == 2
    assert _converted(pd) == {"blender_ots", "blender_reverse"}
    monkeypatch.setattr(routes_post, "pdir", lambda *a: pd)
    routes_post._v2_set_image_delete(SimpleNamespace(body={"project": "demo", "name": "Den", "view_id": "blender_ots"}))
    assert routes_post.list_lost_set_pictures(pd) == [] and _converted(pd) == {"blender_reverse"}
