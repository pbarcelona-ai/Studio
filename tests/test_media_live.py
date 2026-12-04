"""Live media updates: studio_app/media_watch.py, GET /api/media_changes, thumbnail revalidation, media_live.js."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from studio_app import media_watch as mw
from studio_app.common import PlanError

JS = Path(__file__).resolve().parent / "js"


@pytest.fixture(autouse=True)
def _fresh():
    mw.reset()
    yield
    mw.reset()


def _png(path: Path, color="red", size=(64, 48)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def _tick():
    """A clock for media_changes(now=...) that always passes the scan throttle."""
    t = [0.0]

    def nxt():
        t[0] += 5.0
        return t[0]
    return nxt


def test_scan_skips_hidden_temp_and_non_media(tmp_path):
    _png(tmp_path / "images" / "a.png")
    _png(tmp_path / ".thumbs" / "x.jpg")
    (tmp_path / "images" / "b.png.part").write_bytes(b"PNGDATA" * 10)
    (tmp_path / "images" / "tmp_c.png").write_bytes(b"PNGDATA" * 10)
    (tmp_path / "images" / "notes.txt").write_text("x")
    (tmp_path / "videos").mkdir()
    (tmp_path / "videos" / "empty.mp4").write_bytes(b"")
    (tmp_path / "videos" / "S1.mp4").write_bytes(b"\0" * 100)
    assert sorted(mw.scan(tmp_path)) == ["images/a.png", "videos/S1.mp4"]


def test_changes_are_reported_once_stable(book):
    tick = _tick()
    first = mw.media_changes("demo", "", "", now=tick())
    assert first["changed"] == [] and first["epoch"] == mw.EPOCH
    cur, ep = str(first["cursor"]), first["epoch"]

    _png(book / "images" / "new.png")
    r = mw.media_changes("demo", cur, ep, now=tick())
    assert r["changed"] == []                                  # seen once: may still be being written
    r = mw.media_changes("demo", cur, ep, now=tick())
    assert [c["path"] for c in r["changed"]] == ["images/new.png"]
    c = r["changed"][0]
    assert c["url"] == "/file/demo/images/new.png" and c["kind"] == "image" and c["v"] == r["cursor"]
    cur = str(r["cursor"])
    assert mw.media_changes("demo", cur, ep, now=tick())["changed"] == []

    # regenerated in place with an OLDER time (os.replace keeps the source's mtime): still reported
    st = (book / "images" / "new.png").stat()
    _png(book / "images" / "new.png", color="blue", size=(80, 60))
    os.utime(book / "images" / "new.png", ns=(st.st_atime_ns, st.st_mtime_ns - 10**9))
    mw.media_changes("demo", cur, ep, now=tick())
    r = mw.media_changes("demo", cur, ep, now=tick())
    assert [c["path"] for c in r["changed"]] == ["images/new.png"]
    cur = str(r["cursor"])

    (book / "images" / "new.png").unlink()
    r = mw.media_changes("demo", cur, ep, now=tick())
    assert r["deleted"] == ["images/new.png"] and r["changed"] == []


def test_a_growing_file_waits(book):
    tick = _tick()
    first = mw.media_changes("demo", "", "", now=tick())
    cur, ep = str(first["cursor"]), first["epoch"]
    f = book / "videos" / "S1.mp4"
    f.parent.mkdir(parents=True)
    for n in (100, 200, 300):                                  # a render still writing: a new size every scan
        f.write_bytes(b"\0" * n)
        assert mw.media_changes("demo", cur, ep, now=tick())["changed"] == []
    r = mw.media_changes("demo", cur, ep, now=tick())
    assert [c["path"] for c in r["changed"]] == ["steps/19_video/videos/S1.mp4"] and r["changed"][0]["kind"] == "video"


def test_throttle_epoch_and_bad_input(book, monkeypatch):
    first = mw.media_changes("demo", "", "", now=100.0)
    cur = str(first["cursor"])
    calls = []
    real = mw.scan
    monkeypatch.setattr(mw, "scan", lambda base: calls.append(1) or real(base))
    mw.media_changes("demo", cur, mw.EPOCH, now=100.5)        # inside MIN_SCAN_SECONDS: no rescan
    assert calls == []
    mw.media_changes("demo", cur, mw.EPOCH, now=101.5)
    assert calls == [1]
    # a client from before a server restart (other epoch) gets a fresh cursor, not a replay
    r = mw.media_changes("demo", "999", "old-epoch", now=200.0)
    assert r["changed"] == [] and r["epoch"] == mw.EPOCH
    with pytest.raises(PlanError):
        mw.media_changes("demo", "x", mw.EPOCH)
    with pytest.raises(PlanError):
        mw.media_changes("../etc", "", "")
    with pytest.raises(PlanError):
        mw.media_changes("no-such-project", "", "")


def test_many_changes_come_in_pages(book, monkeypatch):
    monkeypatch.setattr(mw, "MAX_REPORT", 3)
    tick = _tick()
    first = mw.media_changes("demo", "", "", now=tick())
    cur, ep = str(first["cursor"]), first["epoch"]
    for i in range(5):
        _png(book / "images" / f"p{i}.png")
    mw.media_changes("demo", cur, ep, now=tick())
    r = mw.media_changes("demo", cur, ep, now=tick())
    assert len(r["changed"]) == 3 and r["more"]
    r2 = mw.media_changes("demo", str(r["cursor"]), ep, now=tick())
    assert len(r2["changed"]) == 2 and not r2["more"]
    assert {c["path"] for c in r["changed"] + r2["changed"]} == {f"images/p{i}.png" for i in range(5)}


def test_route(server, book):
    status, data = server.api("GET", "/api/media_changes?project=demo")
    assert status == 200 and data["changed"] == [] and data["epoch"] == mw.EPOCH
    status, data = server.api("GET", "/api/media_changes?project=demo&since=abc&epoch=" + mw.EPOCH)
    assert status == 400
    assert server.api("GET", "/api/media_changes?project=demo", token="")[0] == 403


def test_thumbnail_revalidates_and_changes_with_the_picture(server, book):
    from conftest import TOKEN
    f = book / "images" / "flux" / "image-001.png"
    _png(f, "green", (400, 300))
    url = "/thumb/demo/images/flux/image-001.png?t=" + TOKEN
    status, hdrs, _ = server.request("GET", url)
    assert status == 200 and "no-cache" in hdrs["Cache-Control"] and "max-age" not in hdrs["Cache-Control"]
    etag = hdrs["ETag"]
    status, hdrs, body = server.request("GET", url, headers={"If-None-Match": etag})
    assert status == 304 and body == b""
    _png(f, "red", (420, 300))                               # regenerated: a new thumbnail, a new ETag
    status, hdrs, body = server.request("GET", url, headers={"If-None-Match": etag})
    assert status == 200 and hdrs["ETag"] != etag and body[:2] == b"\xff\xd8"


def test_page_loads_the_script():
    html = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
    assert html.count('src="/static/js/media_live.js"') == 1


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_media_live_js():
    r = subprocess.run(["node", "medialive.js"], cwd=JS, capture_output=True, text=True, timeout=60)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["calls"][0].startswith("/api/media_changes?project=demo&since=&epoch=")
    assert "since=7" in out["secondQuery"] and "epoch=E1" in out["secondQuery"]
    assert out["full"] == "/file/demo/images/shot%201.png?t=tok&v=8"           # token kept, version added
    assert out["thumb"] == "/thumb/demo/images/shot%201.png?t=tok&v=8"         # old v replaced
    assert out["other"] == "/file/demo/images/other.png"                      # untouched
    assert out["off"] == "/file/demo/images/shot%201.png"                     # opted out
    assert out["vid"] == "/file/demo/videos/S1.mp4?v=9" and out["vidLoads"] == 1
    assert out["playingSrc"] == "/file/demo/videos/S2.mp4?v=10"
    assert out["playingLoadsBeforePause"] == 0 and out["playingLoadsAfterPause"] == 1   # waited for the pause
    assert out["eventCount"] == 1 and out["unseen"] == ["images/new.png"] and out["deleted"] == ["old.png"]


def test_a_cut_off_scan_does_not_delete(book, monkeypatch):
    tick = _tick()
    for i in range(3):
        _png(book / "images" / f"q{i}.png")
    first = mw.media_changes("demo", "", "", now=tick())
    cur, ep = str(first["cursor"]), first["epoch"]
    monkeypatch.setattr(mw, "MAX_FILES", 1)                 # the next scans stop after one file
    assert len(mw.scan(book)) == 1
    for _ in range(2):
        assert mw.media_changes("demo", cur, ep, now=tick())["deleted"] == []
