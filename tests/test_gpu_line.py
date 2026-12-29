"""One line for the graphics card (scripts/gpu_line.py): threads and other programs take turns, a waiting one can be stopped
or moved ahead, a dead one gives its turn back, and the page shows it all."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import gpu_line
from local_runners import gpu_lease
from studio_app import render_jobs

SCRIPTS = Path(gpu_line.__file__).parent


@pytest.fixture(autouse=True)
def line(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_GPU_LINE", str(tmp_path / "line"))
    monkeypatch.delenv(gpu_line.INSIDE, raising=False)
    monkeypatch.setattr(gpu_line, "_smi", lambda: (0.0, 0.0))
    monkeypatch.setattr(gpu_line, "_CARD", {"at": 0.0, "is": {}})
    return tmp_path / "line"


def _until(test, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.02)
    return False


def _waiting():
    return [r for r in gpu_line.view()["rows"] if r["state"] == "waiting"]


class _Work:
    """Turns taken in threads: what ran, in order, and the most at once."""

    def __init__(self):
        self.order, self.now, self.most, self.threads, self.errors = [], 0, 0, [], []
        self.lock = threading.Lock()

    def start(self, name, seconds=0.1, **k):
        def go():
            try:
                with gpu_line.turn(name, **k):
                    with self.lock:
                        self.order.append(name)
                        self.now += 1
                        self.most = max(self.most, self.now)
                    time.sleep(seconds)
                    with self.lock:
                        self.now -= 1
            except Exception as e:  # noqa: BLE001
                self.errors.append(e)
        t = threading.Thread(target=go)
        t.start()
        self.threads.append(t)

    def end(self):
        for t in self.threads:
            t.join(20)
        assert not any(t.is_alive() for t in self.threads)


def test_a_writer_a_check_and_a_drawing_run_one_after_another():
    w = _Work()
    w.start("write", kind="write", model="ollama:a", share=True)
    w.start("check", kind="check", model="ollama:a", share=True)
    w.start("draw", kind="draw")
    w.end()
    assert w.most == 1 and sorted(w.order) == ["check", "draw", "write"] and not gpu_line.busy()


def test_questions_to_one_model_go_together():
    w = _Work()
    for n in "abc":
        w.start(n, 0.8, kind="check", model="ollama:b", share=True)
    w.end()
    assert w.most == 3


def test_a_turn_inside_a_turn_is_the_same_turn():
    with gpu_line.turn("outer"), gpu_line.turn("inner"):
        assert [r["what"] for r in gpu_line.view()["rows"]] == ["outer"]
        assert set(gpu_line.inherit()) == {gpu_line.INSIDE}
    assert gpu_line.inherit() == {} and not gpu_line.busy()


def _program(line, code, **env):
    return subprocess.Popen([sys.executable, "-X", "utf8", "-c", "import time, gpu_line\n" + code], cwd=SCRIPTS, stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "STUDIO_GPU_LINE": str(line), **env})


def test_another_program_waits_too_and_a_dead_one_gives_its_turn_back(line):
    p = _program(line, "with gpu_line.turn('Their drawing'):\n print('in', flush=True)\n time.sleep(60)")
    try:
        assert p.stdout.readline().strip() == "in"
        w = _Work()
        w.start("mine")
        assert _until(_waiting) and w.order == [] and [r["what"] for r in gpu_line.view()["rows"]] == ["Their drawing", "mine"]
    finally:
        p.kill()
        p.wait(10)
        p.stdout.close()
    w.end()
    assert w.order == ["mine"] and not gpu_line.busy()


def test_a_program_started_inside_a_turn_works_in_it(line):
    with gpu_line.turn("clip"):
        p = _program(line, "with gpu_line.turn('its model'):\n print('in')", **gpu_line.inherit())
        assert p.communicate(timeout=30)[0].strip() == "in"


def test_a_waiting_one_is_moved_ahead_or_stopped_and_the_line_goes_on():
    w = _Work()
    with gpu_line.turn("now"):
        for i, n in enumerate("abc"):
            w.start(n)
            assert _until(lambda i=i: len(_waiting()) == i + 1)
        ids = {r["what"]: r["id"] for r in _waiting()}
        assert gpu_line.move_ahead(ids["c"]) == "c is next."
        assert gpu_line.stop(ids["a"]) == "a is stopping."
    w.end()
    assert w.order == ["c", "b"] and [type(e) for e in w.errors] == [gpu_line.Stopped]
    assert "ended" in gpu_line.stop(ids["a"]) and "no longer" in gpu_line.move_ahead(ids["a"])


def test_a_job_that_waits_says_so_and_is_stopped_from_the_line():
    began = []

    def job():
        with gpu_line.turn("Drawing S001"):
            began.append(1)
        return {}
    with gpu_line.turn("Writing"):
        jid = render_jobs.submit_render_job("Keyframes", job)["job_id"]
        assert _until(lambda: "Writing" in str((render_jobs.get_render_job(jid)["progress"] or {}).get("label")))
        row = _waiting()[0]
        assert row["what"] == "Drawing S001 (Keyframes)" and row["job"] == jid and row["can_stop"]
        gpu_line.stop(row["id"])
        assert _until(lambda: render_jobs.get_render_job(jid)["status"] == "cancelled")
        assert [r["what"] for r in gpu_line.view()["rows"]] == ["Writing"]
    assert not began


def test_the_line_goes_on_after_a_job_that_failed():
    with pytest.raises(ValueError), gpu_line.turn("bad"):
        raise ValueError
    w = _Work()
    w.start("next")
    w.end()
    assert w.order == ["next"]


def test_a_broken_file_does_not_stop_the_line(line):
    line.mkdir()
    (line / "line.json").write_text("{", encoding="utf-8")
    with gpu_line.turn("x"):
        (line / "line.json").write_text("[]", encoding="utf-8")
    assert not gpu_line.busy()


# ---------------------------------------------------------------- whose turn (no clock)
def _t(ident, owner, since, state="waiting", share="", **k):
    return {"id": ident, "owner": owner, "since": since, "order": since, "state": state, "share": share, **k}


def test_a_job_keeps_the_card_between_two_pictures_but_not_for_ever():
    last = {"owner": "A", "from": 100.0, "ended": 200.0}
    b, a = _t("b", "B", 150.0), _t("a", "A", 200.1)

    def who(tickets, now, last=last):
        return (gpu_line._whose_turn({"tickets": tickets, "last": last}, now) or {}).get("id")
    assert who([b], 200.5) is None and who([b], 200.0 + gpu_line.STAY + 0.1) == "b"        # A may come back within this time
    assert who([b, a], 200.5) == "a"
    assert who([b, a], 150.0 + gpu_line.LONGEST + 1) == "b"
    assert who([{**b, "ahead": True}, a], 200.5) == "b"
    assert who([b, a], 200.5, {}) == "b"


def test_another_model_is_not_kept_waiting_by_a_row_of_questions():
    going, q, other = _t("g", "", 1.0, "running", "m"), _t("q", "", 20.0, share="m"), _t("o", "", 10.0)

    def who(tickets, now):
        return (gpu_line._whose_turn({"tickets": tickets, "last": {}}, now) or {}).get("id")
    assert who([going, other, q], 30.0) == "q" and who([going, other, q], 10.0 + gpu_line.LONGEST) is None
    assert who([going, other], 30.0) is None and who([going, {**other, "ahead": True}, q], 30.0) is None


# ---------------------------------------------------------------- the memory of the card
@pytest.mark.parametrize("used,holds,busy,says", [
    (3.0, [], False, ""),                                              # Windows and a browser
    (23.0, [("Ollama (q)", 16.0)], False, ""),
    (20.0, [("Ollama (q)", 6.0)], False, "Another program uses about 14"),
    (20.0, [("Ollama (q)", 6.0)], True, ""),                           # it may be Studio's own engine
    (23.9, [("Ollama (q)", 16.0), ("KoboldCpp", 19.0)], True, "more loaded than the card can hold"),
])
def test_the_warning(monkeypatch, used, holds, busy, says):
    monkeypatch.setattr(gpu_line, "_smi", lambda: (used, 24.0))
    monkeypatch.setattr(gpu_line, "_studios", lambda: holds)
    got = gpu_line.card(busy)["warning"]
    assert (says in got) if says else got == ""


# ---------------------------------------------------------------- everyone who uses the card is in it
def test_the_writer_the_checker_and_the_painter_ask_for_their_turn(monkeypatch, tmp_path):
    import bookkit
    from PIL import Image
    from studio_app import cast_check, engines, local_vision_qa, picture_qa
    seen = []

    def look(*_a, **_k):
        seen.append([r["what"] for r in gpu_line.view()["rows"]])
        raise OSError("no server")
    monkeypatch.setattr(bookkit, "_chat", lambda *a, **k: seen.append([r["what"] for r in gpu_line.view()["rows"]]) or "{}")
    bookkit.local_chat([{"role": "user", "content": "x"}], "m:1")
    monkeypatch.setattr(cast_check, "_vision", lambda: ("http://127.0.0.1:9", "v:1"))
    monkeypatch.setattr(local_vision_qa, "capabilities", lambda *a: [])
    monkeypatch.setattr(picture_qa, "_make_room", lambda m: None)
    monkeypatch.delenv("STUDIO_NO_VISION", raising=False)
    monkeypatch.setattr(picture_qa, "_OFF", [0.0])
    monkeypatch.setattr(picture_qa.urllib.request, "urlopen", look)
    assert picture_qa._chat("x", {}) is None
    png = tmp_path / "a.png"
    Image.effect_noise((64, 64), 50).convert("RGB").save(png)
    assert cast_check.describe(png) is None

    class R:
        _cancelled = False

        @gpu_lease.one_at_a_time
        def run(self):
            seen.append([r["what"] for r in gpu_line.view()["rows"]])
    R().run()
    monkeypatch.setattr(gpu_lease, "acquire_media_lease", lambda **k: None)
    with engines.on_gpu("lipsync:musetalk", 8):
        seen.append([r["what"] for r in gpu_line.view()["rows"]])
    flat = [x for s in seen for x in s]
    assert all(len(s) == 1 for s in seen)
    assert {"Writing with m:1", "Checking a picture", "Checking the cast in a picture", "Drawing", "Lip-sync with musetalk"} <= set(flat)


def test_no_model_is_asked_outside_the_line():
    """A new call to a model server has to take its turn as well."""
    out = []
    for f in [SCRIPTS / "bookkit.py", *(SCRIPTS / "studio_app").glob("*.py")]:
        t = f.read_text(encoding="utf-8")
        if ("/api/chat" in t or "/api/generate" in t) and not any(w in t for w in ("gpu_line.asking(", "gpu_line.turn(", "engines.on_gpu(")):
            out.append(f.name)
    assert out == []


# ---------------------------------------------------------------- the page
def test_the_routes(server):
    w = _Work()
    with gpu_line.turn("Drawing"):
        w.start("Writing")
        assert _until(_waiting)
        status, v = server.api("GET", "/api/v2_gpu_line")
        assert status == 200 and [r["state"] for r in v["rows"]] == ["running", "waiting"]
        assert server.api("POST", "/api/v2_gpu_line", {"id": v["rows"][1]["id"], "action": "burn"})[0] == 400
        status, v = server.api("POST", "/api/v2_gpu_line", {"id": v["rows"][1]["id"], "action": "stop"})
        assert status == 200 and v["said"] == "Writing is stopping."
        w.end()
    assert w.order == []


def test_the_window_in_the_page():
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("node or jsdom is not installed")
    row = {"id": "1", "what": "Drawing", "state": "running", "seconds": 75, "job": "", "stop": False, "can_stop": False}
    view = {"rows": [row, {**row, "id": "2", "what": "Writing", "state": "waiting", "can_stop": True}, {**row, "id": "3", "what": "Lips", "state": "waiting", "can_stop": True}],
            "used": 20.0, "total": 24.0, "holds": ["Ollama 16.0 GB"], "warning": "Another program"}
    r = subprocess.run(["node", "gpuline.js"], input=json.dumps(view), cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.stdout.strip(), r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["badge"] == "⚠ Card: Drawing, 2 waiting" and out["rows"] == 3 and out["warn"] == "Another program"
    assert out["buttons"] == ["Do this next: Writing", "Stop: Writing", "Do this next: Lips", "Stop: Lips"]
    assert out["sent"] == [{"id": "3", "action": "ahead"}, {"id": "2", "action": "stop"}]
    assert out["free"] == ["Card: free", False] and out["said"] == "done"
