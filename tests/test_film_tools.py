"""Film Studio's "Multi-Runtime Composer & Pre-Render QA" card: the four tools on a real little film, and the card on the page."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from studio_app import film_tools as ft, pipeline_engines as pe, routes_post
from studio_app.api import Request
from studio_app.common import PlanError

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")


@pytest.fixture
def pd(tmp_path, monkeypatch):
    pd = tmp_path / "t"
    (pd / "films").mkdir(parents=True)
    monkeypatch.setattr(ft, "pdir", lambda slug, kind="book": pd)
    return pd


def _film(path: Path, sound: str | None = "sine=440:d=6,volume='if(between(t,2,4),0,1)':eval=frame", picture: str = "testsrc=s=640x360:r=24:d=6") -> Path:
    extra = ["-f", "lavfi", "-i", sound, "-c:a", "aac"] if sound else []
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", picture, *extra, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _run(tool):
    return ft._film_tool(Request(body={"project": "t", "tool": tool}))


@needs_ffmpeg
def test_pauses_are_cut_into_a_new_file(pd):
    film = _film(pd / "films" / "master_cut.mp4")
    before = film.read_bytes()
    r = _run("silence")
    out = pd / "films" / "master_cut_no_pauses.mp4"
    assert r["files"] == [{"name": out.name, "url": "/file/t/films/master_cut_no_pauses.mp4"}]
    assert 3.8 < ft.post_tools._probe_video_info(out)[4] < 4.8 and film.read_bytes() == before
    _film(film, "sine=440:d=6")
    r = _run("silence")
    assert r["files"] == [] and r["notes"]
    _film(film, None)
    with pytest.raises(PlanError, match="no sound track"):
        _run("silence")


@needs_ffmpeg
def test_reframe_makes_both_shapes_at_the_films_own_height(pd):
    _film(pd / "films" / "master_cut.mp4")
    names = [f["name"] for f in _run("reframe")["files"]]
    assert names == ["master_cut_9x16.mp4", "master_cut_1x1.mp4"]
    assert [pe._size(pd / "films" / n) for n in names] == ["360x640", "360x360"]
    assert sorted(p.name for p in (pd / "films").iterdir()) == ["master_cut.mp4", "master_cut_1x1.mp4", "master_cut_9x16.mp4"]
    assert ft.the_film(pd).name == "master_cut.mp4"


@needs_ffmpeg
def test_the_critic_finds_a_black_silent_film(pd):
    film = _film(pd / "films" / "master_cut.mp4")
    r = _run("critic")
    assert len(r["frames"]) >= 4 and all((pd / f["url"].removeprefix("/file/t/")).is_file() for f in r["frames"]) and not any("black" in n for n in r["notes"])
    _film(film, None, "color=black:s=640x360:r=24:d=6")
    notes = " ".join(_run("critic")["notes"])
    assert "black" in notes and "no sound track" in notes


def test_qa_reads_the_real_shot_list(pd):
    (pd / "shots").mkdir()
    (pd / "videos").mkdir()
    (pd / "videos" / "S001-01.mp4").write_bytes(b"x" * 200)
    shots = [{"n": i + 1, "type": t, "action": f"action {i}", "movement": "pan", "seconds": 3} for i, t in enumerate(("CU", "WS", "MS"))]
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "breakdown": {"intent": "dread"}, "shots": shots}]}), encoding="utf-8")
    r = _run("qa")
    assert (r["verdict"], r["shots"], r["ready"]) == ("strong", 3, 1) and "2 of 3 shots have no clip" in " ".join(r["notes"])
    same = [{**s, "type": "CU", "action": "stands"} for s in shots]
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "shots": same}]}), encoding="utf-8")
    worse = _run("qa")
    assert worse["average"] > r["average"] and any("Same shot size" in n for n in worse["notes"])


def test_what_is_missing_is_said(pd):
    for tool, says in (("qa", "Step 14"), ("critic", "Step 21"), ("silence", "Step 21"), ("reframe", "Step 21"), ("x", "unknown")):
        with pytest.raises(PlanError, match=says):
            _run(tool)
    with pytest.raises(PlanError, match="Pick a project"):
        ft._film_tool(Request(body={"tool": "qa"}))
    assert routes_post._film_timeline(pd) == []


def test_the_card_on_the_page(server):
    from conftest import TOKEN
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("needs node and jsdom")
    r = subprocess.run(["node", "composercard.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out.get("sync") == ["blender", "remotion"], out["errors"]
    assert out["noProject"] == ["Pick a project first.", 0]
    assert [(c["project"], c["tool"], c["async"]) for c in out["calls"]] == [("zz", t, True) for t in ("qa", "critic", "silence", "reframe")]
    assert "slideshow risk 1.5 of 5" in out["qa"] and out["critic"] == 2 and out["videos"] == 2
    assert out["failed"] == "✗ no film yet" and out["enabled"] is True
