"""The Prompt Library tiles' pictures live in Neon/prompt_library/<template id>/: Create Anything's results from a library prompt
are saved there reduced (a picture as a JPEG of at most gallery.LIBRARY_PX, a clip only as a snapshot JPEG of that size), found
by their .render.json prompt (built-in renders) or their CSV row without the Visual Style words (a picked model's run); a
picture put there by hand is used too, and /file/prompt_library/... serves them."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import gallery, handler  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64       # a stand-in where nothing decodes it (hand-put files, the file route)


def _big_png(path, size=(1600, 900)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (200, 120, 40)).save(path)


def _clip(path, size=(640, 360), frames=12):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    path.parent.mkdir(parents=True, exist_ok=True)
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 12, size)
    for i in range(frames):
        w.write(np.full((size[1], size[0], 3), 20 * i % 255, np.uint8))
    w.release()


@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    sets, lib = tmp_path / "prompts", tmp_path / "prompt_library"
    sets.mkdir()
    monkeypatch.setattr(gallery, "PROMPT_SETS", sets)
    monkeypatch.setattr(gallery, "LIBRARY_MEDIA", lib)
    monkeypatch.setattr(gallery, "compare_data", lambda: {"prompts": []})    # no regression lanes
    return sets, lib


def _tpl(tid):
    import templates
    return next(t for t in templates.TEMPLATES if t["id"] == tid)


def _sample(tid):
    return next(t for t in gallery.library()["templates"] if t["id"] == tid)["sample"]


def test_built_in_render_is_saved_reduced_in_its_prompt_folder(dirs):
    from PIL import Image
    sets, lib = dirs
    t = _tpl("t2i_sunset_beach")
    img = sets / "my_set" / "images" / "single_20261211_120000.png"
    _big_png(img)
    img.with_name(img.name + ".render.json").write_text(json.dumps({"prompt": t["prompt"], "model": "flux2"}), encoding="utf-8")
    s = _sample("t2i_sunset_beach")
    assert s == {"file": "prompt_library/t2i_sunset_beach/my_set__images__single_20261211_120000.jpg", "kind": "image", "model": "flux2"}
    small = lib / "t2i_sunset_beach" / "my_set__images__single_20261211_120000.jpg"
    with Image.open(small) as im:
        assert im.format == "JPEG" and max(im.size) == gallery.LIBRARY_PX and im.size[0] / im.size[1] == pytest.approx(16 / 9, rel=0.01)
    assert small.stat().st_size < img.stat().st_size and img.is_file()        # smaller; the prompt set keeps its own
    assert abs(small.stat().st_mtime - img.stat().st_mtime) < 1                   # the result's own time
    rec = json.loads(small.with_name(small.name + ".json").read_text(encoding="utf-8"))
    assert rec["from"] == "projects/prompts/my_set/images/single_20261211_120000.png" and rec["snapshot_of_video"] is False
    assert not list((lib / "t2i_sunset_beach").glob("*.png"))                     # no full-size copy
    assert gallery.sync_library_media([t]) == 0                                   # not saved twice


def test_a_clip_is_kept_only_as_a_reduced_snapshot(dirs):
    from PIL import Image
    sets, lib = dirs
    t = _tpl("t2v_skincare")
    d = sets / "vids"
    (d / "all_shots.csv").parent.mkdir(parents=True, exist_ok=True)
    (d / "all_shots.csv").write_text("chapter,shot,prompt\nvids,1,a different prompt\n"
                                     f'vids,2,"{t["prompt"].rstrip(" ,.")}. Style: soft watercolor"\n', encoding="utf-8")
    _clip(d / "videos" / "wan22_5b" / "shot-0001.mp4")
    _clip(d / "videos" / "wan22_5b" / "shot-0002.mp4", size=(1280, 720))
    s = _sample("t2v_skincare")
    assert s == {"file": "prompt_library/t2v_skincare/vids__videos__wan22_5b__shot-0002.jpg", "kind": "image",
                 "model": "wan22_5b · video snapshot"}
    folder = lib / "t2v_skincare"
    assert not list(folder.glob("*.mp4")) and len(list(folder.glob("*.jpg"))) == 1   # row 1's clip is another prompt's
    with Image.open(folder / "vids__videos__wan22_5b__shot-0002.jpg") as im:
        assert im.size == (gallery.LIBRARY_PX, 432)


def test_a_file_that_cannot_be_read_is_skipped_not_copied(dirs):
    sets, lib = dirs
    t = _tpl("t2i_sunset_beach")
    img = sets / "s" / "images" / "single_1.png"
    img.parent.mkdir(parents=True)
    img.write_bytes(PNG)                                                          # not a real picture
    img.with_name(img.name + ".render.json").write_text(json.dumps({"prompt": t["prompt"]}), encoding="utf-8")
    assert gallery.sync_library_media([t]) == 0
    assert not (lib / "t2i_sunset_beach").exists() or not any((lib / "t2i_sunset_beach").iterdir())


def test_picture_put_there_by_hand_and_the_newest_wins(dirs):
    _, lib = dirs
    d = lib / "i2i_car_marketplace"
    d.mkdir(parents=True)
    (d / "old.png").write_bytes(PNG)
    (d / "new.jpg").write_bytes(PNG)
    os.utime(d / "old.png", (1_000_000, 1_000_000))
    (d / "notes.txt").write_text("not a picture", encoding="utf-8")
    assert _sample("i2i_car_marketplace") == {"file": "prompt_library/i2i_car_marketplace/new.jpg", "kind": "image", "model": "your picture"}
    assert _sample("i2i_car_urban_night") is None


def test_file_route_serves_the_library_folder_only(dirs, monkeypatch):
    _, lib = dirs
    (lib / "t2i_sunset_beach").mkdir(parents=True)
    (lib / "t2i_sunset_beach" / "a.png").write_bytes(PNG)
    (lib.parent / "secret.png").write_bytes(PNG)
    allowed = (".png", ".jpg", ".mp4")
    assert handler.safe_project_file("/file/", "/file/prompt_library/t2i_sunset_beach/a.png", allowed) == (lib / "t2i_sunset_beach" / "a.png").resolve()
    assert handler.safe_project_file("/file/", "/file/prompt_library/../secret.png", allowed) is None
    assert handler.safe_project_file("/file/", "/file/prompt_library/t2i_sunset_beach/a.json", allowed) is None
