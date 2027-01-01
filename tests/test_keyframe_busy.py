"""One job at a time on a keyframe (studio_app/keyframe_busy.py): a second tool is refused while one works on the shot."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from studio_app import keyframe_busy  # noqa: E402
from studio_app.api import Request  # noqa: E402
from studio_app.common import PlanError  # noqa: E402


def _in_thread(fn):
    out = {}

    def go():
        try:
            out["value"] = fn()
        except Exception as e:  # noqa: BLE001
            out["error"] = e
    t = threading.Thread(target=go)
    t.start()
    t.join(5)
    return out


def test_a_second_job_on_the_shot_is_refused_and_the_same_one_may_go_on():
    with keyframe_busy.hold("p", "S001-01", "Shot setup: drawing the keyframe"):
        with keyframe_busy.hold("p", "S001-01", "Drawing the keyframe"):      # the same job's render: allowed
            assert keyframe_busy.busy("p", "S001-01") == ""                  # this thread holds it
        got = _in_thread(lambda: keyframe_busy.busy("p", "S001-01"))
        assert got["value"] == "Shot setup: drawing the keyframe"
        got = _in_thread(lambda: keyframe_busy.hold("p", "S001-01", "Render Angle").__enter__())
        assert isinstance(got["error"], PlanError) and "being worked on (Shot setup: drawing the keyframe)" in str(got["error"])
        assert "value" in _in_thread(lambda: keyframe_busy.hold("p", "S001-02", "x").__enter__() or 1)   # another shot
    assert _in_thread(lambda: keyframe_busy.busy("p", "S001-01"))["value"] == ""                           # let go


def test_a_keyframe_route_holds_its_shot_but_a_queued_one_does_not():
    seen = []

    @keyframe_busy.one_at_a_time("Render Angle")
    def route(r):
        seen.append(_in_thread(lambda: keyframe_busy.busy("p", "S001-01"))["value"])
        return "done"
    assert route(Request(body={"project": "p", "id": "S001-01"})) == "done" and seen == ["Render Angle"]
    assert route(Request(body={"project": "p", "id": "S001-01", "async": True})) == "done" and seen[-1] == ""
    with keyframe_busy.hold("p", "S001-01", "Shot setup: drawing the keyframe"):
        got = _in_thread(lambda: route(Request(body={"project": "p", "id": "S001-01"})))
    assert isinstance(got["error"], PlanError)


def test_the_keyframe_routes_are_held():
    from studio_app import routes_post
    for fn in ("_v2_keyframe_render", "_v2_keyframe_clone_edit", "_v2_keyframe_mask_inpaint", "_v2_keyframe_angle_shift",
               "_v2_keyframe_edit", "_v2_keyframe_delete", "_v2_keyframe_hybrid_pass"):
        assert hasattr(getattr(routes_post, fn), "__wrapped__"), fn
    with keyframe_busy.hold("p", "S001-01", "Shot setup: drawing the keyframe"):
        got = _in_thread(lambda: routes_post._v2_keyframe_angle_shift(Request(body={"project": "p", "id": "S001-01"})))
    assert isinstance(got["error"], PlanError) and "being worked on" in str(got["error"])
