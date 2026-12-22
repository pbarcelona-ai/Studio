"""Create Anything's Image to Text and Video to Text: what the model is asked and shown, and the two frames on the page."""
import base64
import http.client
import io
import json
import shutil
import subprocess
from contextlib import nullcontext
from pathlib import Path

import pytest
from PIL import Image
from studio_app import describe_routes as dr, engines, gallery
from studio_app.api import Request
from studio_app.common import PlanError

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
TAGS = [{"name": "gpt-oss:20b", "size": 13e9, "capabilities": ["completion", "thinking"]}, {"name": "gemma4:12b", "size": 8e9, "capabilities": ["vision", "thinking"]},
        {"name": "qwen2.5vl:7b", "size": 6e9, "capabilities": ["completion", "vision"]}]


def _png(size=(3000, 2000)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "red").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def ollama(monkeypatch):
    """An Ollama that answers in two pieces; what it was asked is kept."""
    asked = []

    def urlopen(req, timeout=0):
        asked.append(json.loads(req.data))
        return io.BytesIO(b'{"message": {"content": "\\"A red "}}\n{"message": {"content": "square.\\""}, "done": true}\n')
    monkeypatch.setattr(dr, "_tags", lambda: (True, TAGS))
    monkeypatch.setattr(dr.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(engines, "on_gpu", lambda *a: nullcontext())
    return asked


@pytest.fixture
def sets(tmp_path, monkeypatch):
    d = tmp_path / "prompts"
    (d / "s" / "videos").mkdir(parents=True)
    (d / "s" / "images").mkdir()
    monkeypatch.setattr(gallery, "PROMPT_SETS", d)
    monkeypatch.setattr(dr, "UPLOADS", tmp_path / "up")
    return d


def _do(**body):
    return dr._describe(Request(body=body))


def _clip(path: Path, sound=False) -> Path:
    extra = ["-f", "lavfi", "-i", "sine=440:d=4"] if sound else []
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=1280x720:r=24:d=4", *extra, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_only_models_that_see_are_offered_best_first(monkeypatch):
    monkeypatch.setattr(dr, "_tags", lambda: (True, TAGS + [{"name": "llava:7b"}, {"name": "mistral:7b"}]))
    assert [m["id"] for m in dr._models(Request())["models"]] == ["gemma4:12b", "qwen2.5vl:7b", "llava:7b"]


def test_a_picture_is_made_smaller_and_the_answer_is_bare(ollama, sets):
    r = _do(kind="image", task="describe", picture="data:image/png;base64," + base64.b64encode(_png()).decode(), focus="the\n colour", length="short")
    assert (r["text"], r["model"]) == ("A red square.", "gemma4:12b")
    sent = ollama[0]
    assert sent.get("think") is False and "the colour" in sent["messages"][0]["content"] and "one or two sentences" in sent["messages"][0]["content"]
    with Image.open(io.BytesIO(base64.b64decode(sent["messages"][0]["images"][0]))) as im:
        assert im.size == (1120, 747)
    (sets / "s" / "images" / "a.png").write_bytes(_png((64, 64)))
    asks = {}
    for task in ("image", "video", "read"):
        _do(kind="image", task=task, file="projects/prompts/s/images/a.png", model="gemma4:12b")
        asks[task] = ollama[-1]["messages"][0]["content"]
        assert ollama[-1]["think"] is False
    assert "text-to-image" in asks["image"] and "image-to-video" in asks["video"] and "No text found" in asks["read"]


@needs_ffmpeg
def test_a_clip_is_shown_as_pictures_in_order_with_what_is_said(ollama, sets, monkeypatch):
    _clip(sets / "s" / "videos" / "a.mp4", sound=True)
    monkeypatch.setattr(dr, "spoken", lambda clip: "Hello there")
    r = _do(kind="video", task="describe", clip="s/videos/a.mp4", speech=True)
    msg = ollama[0]["messages"][0]
    assert len(msg["images"]) == 6 and "0.3, 1, 1.7" in msg["content"] and "Hello there" in msg["content"] and r["speech"] == "Hello there"
    _do(kind="video", task="video", clip="s/videos/a.mp4", speech=False)
    assert "Hello there" not in ollama[1]["messages"][0]["content"] and "text-to-video" in ollama[1]["messages"][0]["content"]
    r = _do(kind="video", task="speech", clip="s/videos/a.mp4")
    assert (r["text"], r["model"], len(ollama)) == ("Hello there", "Whisper", 2)                             # no vision model is loaded for it

    def deaf(clip):
        raise PlanError("no Whisper")
    monkeypatch.setattr(dr, "spoken", deaf)
    assert "left out" in _do(kind="video", task="describe", clip="s/videos/a.mp4", speech=True)["note"]


@needs_ffmpeg
def test_a_video_can_be_uploaded_and_old_ones_go(server, tmp_path, monkeypatch, ollama, sets):
    from conftest import TOKEN
    dr.UPLOADS.mkdir()
    old = dr.UPLOADS / "old.mp4"
    old.write_bytes(b"x")
    import os
    os.utime(old, (1, 1))
    data = _clip(tmp_path / "v.mp4").read_bytes()

    def post(name, body, token=TOKEN):
        c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)
        c.request("POST", f"/api/describe_upload?filename={name}", body=body, headers={"X-Studio-Token": token})
        a = c.getresponse()
        return a.status, json.loads(a.read())
    assert post("v.mp4", data, "wrong")[0] == 403 and post("v.exe", data)[0] == 400 and post("v.mp4", b"")[0] == 400
    status, j = post("my%20clip.mp4", data)
    assert status == 200 and (dr.UPLOADS / j["upload"]).read_bytes() == data and not old.exists()
    assert _do(kind="video", task="describe", upload=j["upload"])["text"] == "A red square."


@pytest.mark.parametrize("body, says", [
    ({"kind": "image"}, "Choose or drop a picture"), ({"kind": "video"}, "Choose or drop a video"), ({"kind": "x"}, "unknown"), ({"kind": "image", "task": "speech"}, "unknown"),
    ({"kind": "image", "picture": "data:,%%%"}, "could not be read"), ({"kind": "image", "picture": base64.b64encode(b"not a picture").decode()}, "could not be read"),
    ({"kind": "video", "upload": "../../secret.mp4"}, "not here any more"), ({"kind": "image", "picture": base64.b64encode(_png((9, 9))).decode(), "model": "nope"}, "not installed"),
    ({"kind": "image", "focus": "x" * 601}, "at most 600")])
def test_what_is_wrong_is_said(ollama, sets, body, says):
    with pytest.raises(PlanError, match=says):
        _do(**body)
    assert not ollama


def test_nothing_outside_the_results_can_be_read(ollama, sets):
    (sets.parent / "secret.png").write_bytes(_png((9, 9)))
    with pytest.raises(PlanError):
        _do(kind="image", file="projects/prompts/../secret.png")
    assert not ollama


def test_the_two_rows_and_the_two_new_frames_on_the_page(server):
    from conftest import TOKEN
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("needs node and jsdom")
    r = subprocess.run(["node", "describeframes.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out.get("done"), out["errors"]
    assert out["frames"] == ["caT2i", "caI2t", "caI2i", "caT2v", "caV2t", "caI2v"]
    assert "Ollama is not running" in out["note"]
    assert out["models"] == ["qwen2.5vl:7b", "gemma4:12b"] and out["empty"] == ["Choose or drop a picture first.", 0]
    i, v, s = out["calls"]
    assert (i["kind"], i["task"], i["focus"], i["model"]) == ("image", "describe", "hands", "gemma4:12b") and i["picture"].startswith("data:image/png;base64,")
    assert out["buttons"] == ["📋 Copy", "➡ Use in Text to Image", "➡ Use in Image to Video", "🗑 Delete"]
    assert out["t2i"] == "A cat. Edited" and out["i2v"] == ["A cat. Edited", False]                         # the picture goes along
    assert (v["kind"], v["clip"], v["speech"]) == ("video", "s/videos/a.mp4", True) and out["t2v"] == "A cat."
    assert s["task"] == "speech" and out["off"] == [True, True, True] and out["speechButtons"] == ["📋 Copy", "🗑 Delete"]
    assert out["left"] == 0


def test_speech_whisper_makes_up_is_left_out(monkeypatch):
    """Over music Whisper writes sentences nobody said, the same one again and again."""
    import sys
    from types import SimpleNamespace as NS

    def seg(text, none=0.1, sure=-0.3, ratio=1.2):
        return NS(text=text, no_speech_prob=none, avg_logprob=sure, compression_ratio=ratio)
    heard = [seg(" Did you hear that?"), seg(" Did you hear that?"), seg("Thanks for watching", none=0.9), seg("mumble", sure=-1.5), seg("la la la la", ratio=5), seg(" Only the wind.")]
    asked = {}

    class Model:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, wav, **k):
            asked.update(k)
            return iter(heard), None
    monkeypatch.setitem(sys.modules, "faster_whisper", NS(WhisperModel=Model))
    assert dr._heard(Path("x.wav")) == ["Did you hear that?", "Only the wind."] and asked["vad_filter"] is True
