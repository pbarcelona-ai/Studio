"""One drawing at a time on the graphics card, and ComfyUI started again when a driver reset took the card from it."""
import http.server
import threading
import time
from types import SimpleNamespace

import pytest

import gpu_line
from local_runners import comfyui_lifecycle as life
from local_runners import gpu_lease
from studio_app import routes_post, set_views
from studio_app.common import PlanError


class _Runner:
    busy = most = 0

    def __init__(self):
        self._cancelled = False

    @gpu_lease.one_at_a_time
    def run(self):
        _Runner.busy += 1
        _Runner.most = max(_Runner.most, _Runner.busy)
        time.sleep(0.05)
        _Runner.busy -= 1


def test_drawings_started_together_take_turns():
    _Runner.most = 0
    ts = [threading.Thread(target=_Runner().run) for _ in range(4)]
    [t.start() for t in ts]
    [t.join(10) for t in ts]
    assert _Runner.most == 1 and _Runner.busy == 0


def test_a_drawing_cancelled_while_it_waits_never_starts():
    r, seen = _Runner(), []

    def go():
        try:
            r.run()
        except RuntimeError as e:
            seen.append(str(e))
    with gpu_line.turn("Writing"):
        t = threading.Thread(target=go)
        t.start()
        time.sleep(0.1)
        r._cancelled = True
        t.join(5)
    assert seen and "cancelled" in seen[0]


@pytest.fixture
def answers():
    """A server on /system_stats that answers with state["code"]."""
    state = {"code": 500}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(state["code"])
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{srv.server_port}"
    yield state
    srv.shutdown()
    srv.server_close()


def test_only_an_internal_error_means_the_card_is_lost(answers):
    assert life.lost_the_card(answers["url"])
    answers["code"] = 200
    assert not life.lost_the_card(answers["url"])
    assert not life.lost_the_card("http://127.0.0.1:9")          # nothing there, or still starting


def test_comfyui_that_lost_the_card_is_started_again(answers, tmp_path, monkeypatch):
    main = tmp_path / ".local_ai" / "ComfyUI" / "main.py"
    main.parent.mkdir(parents=True)
    main.write_text("")
    monkeypatch.setenv("STUDIO_AUTOSTART_COMFYUI", "1")
    old = SimpleNamespace(pid=1, poll=lambda: None, terminate=lambda: answers.update(code=404), wait=lambda timeout: 0)
    monkeypatch.setattr(life, "_MANAGED_PROC", old)
    monkeypatch.setattr(life, "_MANAGED_LOG_HANDLE", None)
    monkeypatch.setattr(life, "_ATEXIT_REGISTERED", True)
    monkeypatch.setattr(life, "_python_processes", lambda: [])
    monkeypatch.setattr(life.subprocess, "Popen", lambda cmd, **k: SimpleNamespace(pid=2, poll=lambda: None))
    got = life.ensure_comfyui_started(root=tmp_path, base_url=answers["url"])
    assert (got["status"], got["pid"]) == ("started", 2)


def test_only_studios_own_left_over_is_stopped(tmp_path, monkeypatch):
    main, killed = tmp_path / "ComfyUI" / "main.py", []
    monkeypatch.setattr(life, "_python_processes", lambda: [
        (11, f"python {main} --listen 127.0.0.1 --port 8188"), (12, "python D:/other/ComfyUI/main.py --port 8188"),
        (13, f"python {main} --port 8199")])
    monkeypatch.setattr(life.os, "kill", lambda pid, sig: killed.append(pid))
    monkeypatch.setattr(life.time, "sleep", lambda s: None)
    assert life._stop_left_over(main, 8188) and killed == [11]


def test_an_angle_is_drawn_again_after_the_card_came_back(tmp_path, monkeypatch):
    pic, tries, lost = tmp_path / "a.png", [], [True, False]

    def draw(prompt, out, aspect, **k):
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("CUDA error: unknown error")
        out.write_bytes(b"x" * 300)
        return "comfyui:angles"
    monkeypatch.setattr(routes_post, "_try_comfyui_image", draw)
    monkeypatch.setattr(life, "lost_the_card", lambda *a, **k: lost.pop(0))
    assert set_views._draw(pic, pic, "left") == "comfyui:angles" and len(tries) == 2


def test_an_angle_that_cannot_be_drawn_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(routes_post, "_try_comfyui_image", lambda *a, **k: "")
    monkeypatch.setattr(life, "lost_the_card", lambda *a, **k: False)
    for up, words in ((False, "is not answering"), (True, "Models & Hardware")):
        monkeypatch.setattr(life, "is_comfyui_reachable", lambda *a, _up=up, **k: _up)
        with pytest.raises(PlanError, match=words):
            set_views._draw(tmp_path / "a.png", tmp_path / "a.png", "left")
