"""A picture made again gets a new address, so the page never shows the one before it."""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from studio_app import routes_get  # noqa: E402


def test_the_address_changes_with_the_file(tmp_path):
    png = tmp_path / "keyframes" / "S001-01.png"
    png.parent.mkdir()
    png.write_bytes(b"old")
    old = routes_get._picture_url("demo", tmp_path, "keyframes/S001-01.png")
    assert old == routes_get._picture_url("demo", tmp_path, "keyframes/S001-01.png")      # same file: the page may keep it
    png.write_bytes(b"new")
    os.utime(png, ns=(1, png.stat().st_mtime_ns + 1_000_000))
    new = routes_get._picture_url("demo", tmp_path, "keyframes/S001-01.png")
    assert new != old and new.split("?")[0] == old.split("?")[0] == "/file/demo/keyframes/S001-01.png"


def test_a_missing_file_has_a_plain_address(tmp_path):
    assert routes_get._picture_url("demo", tmp_path, "keyframes/x.png") == "/file/demo/keyframes/x.png"


def test_every_keyframe_result_reaches_the_shot_on_the_page():
    js = (ROOT / "web/static/js/studio_v2.js").read_text(encoding="utf-8")
    assert 'shot.image_url = res.image_url' not in js
    assert len(re.findall(r"_v2KfPictureMade\(shot, res\.image_url\)", js)) >= 6
