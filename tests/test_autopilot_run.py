"""Make Full Film runs in the Studio (autopilot_run.py), step by step as the page did, so a sleeping tab cannot pause it."""
from __future__ import annotations

import functools
import io
import math
import subprocess
import tempfile
import threading
import time
import wave
from array import array
from pathlib import Path

import pytest

from studio_app import api, autopilot_run, clip_batch, render_jobs
from studio_app.api import Request
import step_reports

CFG = {"look": "pixar3d", "lengthMin": 0, "voiceEngine": "kokoro", "visualEngine": "local", "dialect": "en-us", "scoreMood": "warm", "kfLimit": 2}


# Step 12's full 360-degree ring, in the page's drawing order
RING = ["front", "three_quarter", "profile", "back", "back_three_quarter", "three_quarter_left", "profile_left",
        "back_three_quarter_left"]


@functools.cache
def tone(seconds: float = 2.0, loud: float = 0.3) -> bytes:
    """A recording that can be heard."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(array("h", [int(32767 * loud * math.sin(i * 0.17)) for i in range(int(16000 * seconds))]).tobytes())
    return out.getvalue()


@functools.cache
def film() -> bytes:
    """A film of two seconds that moves and can be heard."""
    from studio_app import clip_qc
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "f.mp4"
        subprocess.run([clip_qc._ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=2", "-f", "lavfi", "-i",
                        "sine=d=2", "-pix_fmt", "yuv420p", "-shortest", str(out)], check=True, stdin=subprocess.DEVNULL)
        return out.read_bytes()


class Studio:
    """The routes the run calls, answered from a small film; every call is recorded."""

    def __init__(self, **kw):
        self.calls: list[tuple[str, str, dict]] = []
        self.fail: dict[str, str] = kw.pop("fail", {})
        self.job_lines = kw.pop("job_lines", ["Writing scene 1", "Done"])
        self.job_exit = kw.pop("job_exit", 0)
        self.has_screenplay = kw.pop("has_screenplay", False)
        self.studio_job_polls = 0
        self.root: Path | None = None
        self.made: set[tuple] = {("view", "Judah", "front"), ("shot", "S001-01"), ("line", "S002-L1"), ("prop", "saturn"), ("set", "kitchen")}
        self.approved = False
        self.chapters = [{"words": 14500}, {"words": 14500}]

    def _keep(self, path, b):
        """What a POST made is there afterwards, as in the real Studio."""
        pd = self.root / str(b.get("project") or "demo")
        if path == "/api/v2_turnaround_render":
            self.made.add(("view", b["character"], b["view"]))
        elif path == "/api/v2_turnaround_sheet":
            self.made.add(("view", b["character"], "sheet"))
        elif path == "/api/v2_set_render":
            self.made.add(("set", b["name"].lower()))
        elif path == "/api/v2_prop_backdrop_render":
            self.made.add(("prop", b["id"]))
        elif path == "/api/v2_keyframe_render":
            self.made.add(("shot", b["id"]))
        elif path == "/api/v2_dialogue_render":
            self.made |= {("line", ln["id"]) for ln in b["lines"]}
        elif path == "/api/read_it_in":
            self.has_screenplay = True
        elif path == "/api/shot_list_approve":
            self.approved = True
        name = {"/api/global_params": "global_params.json", "/api/edl_edit": "edit/edl.json",
                "/api/v2_audio_mix_render": "audio/mix/master_mix.wav", "/api/v2_export_make": "films/master_cut.mp4",
                "/api/v2_sound_design_render": "audio/foley/f.wav" if b.get("kind") == "foley" else "audio/score/s.wav"}.get(path)
        if name:
            import step_layout
            f = step_layout.project_path(pd) / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(film() if f.suffix == ".mp4" else tone())

    def __call__(self, method, path, req):
        body = dict(req.body or {})
        self.calls.append((method, path, body))
        if path in self.fail:
            return 400, {"error": self.fail[path]}
        if path == "/api/log":
            self.studio_job_polls += 1
            running = self.studio_job_polls < 3
            return 200, {"lines": self.job_lines if self.studio_job_polls == 1 else [], "next": len(self.job_lines), "running": running,
                         "queued": 0, "exit_code": None if running else self.job_exit}
        if method == "POST":
            self._keep(path, body)

        def view(who, v):
            return {"has_image": ("view", who, v) in self.made}

        def shot(i, **k):
            return {"id": i, "has_image": ("shot", i) in self.made, "has_video": ("clip", i) in self.made, **k}

        def line(i):
            return {"id": i, "scene": i[:4], "has_audio": ("line", i) in self.made}
        return 200, {
            "/api/global_params": {"look": "pixar3d"},
            "/api/chapters": {"chapters": self.chapters},
            "/api/screenplay": {"scenes": [1, 2]} if self.has_screenplay else {},
            "/api/continuity_book": {"book": {"characters": ["Tommy"], "locations": [
                {"name": "Living Room", "description": "a cosy room"}, "Kitchen", {"name": "living room"}, "Bridge"]}},
            "/api/v2_sets_hidden": {"set_images": {k[1]: "x.png" for k in self.made if k[0] == "set"}, "deleted": ["bridge"]},
            "/api/v2_turnarounds": {"characters": [
                {"name": "Tommy", "desc": "a boy", "outfits": [{"id": "pj", "wardrobe": "pyjamas", "views": {v: view("Tommy", v) for v in RING}, "sheet": view("Tommy", "sheet")}]},
                {"name": "Judah", "outfits": [{"id": "default", "views": {v: view("Judah", v) for v in RING}, "sheet": view("Judah", "sheet")}]}]},
            "/api/shot_list": {"list": {"scenes": [1]}, "gate": {"approved": self.approved}},
            "/api/v2_keyframes": {"scenes": [
                {"id": "S001", "shots": [shot("S001-01"), shot("S001-02", prompt="p2")]},
                {"id": "S002", "shots": [shot("S002-01", prompt="p3"), shot("S002-02", clip_source="text")]},
                {"id": "S003", "shots": [shot("S003-01", prompt="p4")]}]},
            "/api/v2_dialogue": {"lines": [line("S001-L1"), line("S002-L1"), line("S003-L1")]},
            "/api/v2_lipsync_run": {"synced": [{"shot_id": "S001-01"}], "skipped": []},
            "/api/v2_props_backdrops_extract": {"counts": {"props": 1, "backdrops": 1}},
            "/api/v2_props_backdrops": {"items": [
                {"id": "gray_stone", "name": "Gray Stone", "kind": "prop", "image_url": "x" if ("prop", "gray_stone") in self.made else ""},
                {"id": "saturn", "name": "Saturn", "kind": "backdrop", "image_url": "/file/demo/assets/props/saturn.png"},
                {"id": "kite", "name": "Kite", "kind": "prop", "ref_url": "/file/demo/assets/props/refs/kite.jpg",
                 "image_url": "x" if ("prop", "kite") in self.made else ""}]},
        }.get(path, {"status": "ok"})

    def paths(self, method=None):
        return [p for m, p, _ in self.calls if method is None or m == method]

    def bodies(self, path):
        return [b for m, p, b in self.calls if p == path and m == "POST"]


@pytest.fixture
def studio(monkeypatch, tmp_path):
    s = Studio()
    s.root = tmp_path
    for name in ("demo", "runonce", "logme"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "source_text.txt").write_text("a story", encoding="utf-8")
    monkeypatch.setattr(autopilot_run, "pick_engines", lambda slug, cfg, **k: {
        "voice": "kokoro", "score": "none" if cfg.get("scoreMood") == "none" else "ace_step", "foley": "mmaudio_video"})
    monkeypatch.setattr(autopilot_run, "dispatch", s)
    monkeypatch.setattr(autopilot_run.time, "sleep", lambda _s: None)
    monkeypatch.setattr(autopilot_run, "_free_gpu", lambda: s.calls.append(("GPU", "free", {})))
    monkeypatch.setattr(autopilot_run, "_project", lambda slug: Path(str(tmp_path / slug)))   # never a real project
    monkeypatch.setattr(autopilot_run, "_audit_code_changed", lambda: 0.0)
    clips: list[str] = []

    def render_all(slug, text_model="", stage=None, fresh=False):
        clips.append(text_model)
        s.made |= {("clip", k[1]) for k in s.made if k[0] == "shot"} | {("clip", "S002-02")}
        return {"done": ["S001-01"], "failed": [], "fallbacks": [], "skipped": 0, "total": 1}
    monkeypatch.setattr(clip_batch, "render_all", render_all)
    s.clips = clips
    return s


def test_every_step_runs_in_order_with_the_requests_of_the_page(studio) -> None:
    res = autopilot_run.run("demo", CFG, {"positives": "soft light"}, {"engine": "local", "claude_model": "qwen"}, "wan22")
    assert res["status"] == "ok"
    posts = studio.paths("POST")
    order = ["/api/global_params", "/api/read_it_in", "/api/continuity_approve", "/api/v2_turnaround_render", "/api/v2_set_render",
             "/api/shot_list_approve", "/api/redo_audio", "/api/v2_dialogue_render", "/api/v2_sound_design_render", "/api/v2_keyframe_render",
             "/api/v2_lipsync_run", "/api/v2_audio_mix_render", "/api/v2_export_make"]
    firsts = [p for i, p in enumerate(posts) if p in order and p not in posts[:i]]      # each route's first call
    assert firsts == sorted(firsts, key=order.index)
    # Step 02: 29,000 words read in about 200 minutes, filmed at 70%: 140 minutes, and the look's recipe
    assert studio.bodies("/api/global_params") == [{"project": "demo", "look": "pixar3d", "words_from": "look", "positives": "soft light",
                                                    }, {"project": "demo", "target_minutes": 140.0}]      # the length is Step 06's
    assert studio.bodies("/api/read_it_in") == [{"project": "demo", "engine": "local", "claude_model": "qwen", "minutes": 140.0}]
    # Step 12: every missing view of every outfit, the front first, then each outfit's 3-Panel Pro Sheet
    assert studio.bodies("/api/v2_turnaround_render")[0] == {"project": "demo", "character": "Tommy", "outfit_id": "pj", "view": "front",
                                                             "desc": "a boy", "wardrobe": "pyjamas", "look": "pixar3d", "engine": "local"}
    assert [(b["character"], b["outfit_id"], b["view"]) for b in studio.bodies("/api/v2_turnaround_render")] == [
        *[("Tommy", "pj", v) for v in RING], *[("Judah", "default", v) for v in RING[1:]]]
    assert [(b["character"], b["outfit_id"], b["sheet_mode"]) for b in studio.bodies("/api/v2_turnaround_sheet")] == [
        ("Tommy", "pj", "auto"), ("Judah", "default", "auto")]
    # Step 13: not the kitchen (it has a plate), not the bridge (deleted), the living room once
    assert [b["name"] for b in studio.bodies("/api/v2_set_render")] == ["Living Room"]
    # Steps 15-16: only the scenes of the shots drawn now (kfLimit 2: S001-02 and S002-01, with S001-01 and S002-02 ready)
    assert [ln["id"] for b in studio.bodies("/api/v2_dialogue_render") for ln in b["lines"]] == ["S001-L1"]
    # Step 18: two keyframes, not the drawn one and not the one made from text
    assert [b["id"] for b in studio.bodies("/api/v2_keyframe_render")] == ["S001-02", "S002-01"]
    assert studio.clips == ["wan22"]


def test_a_failure_the_page_ignored_is_noted_and_one_it_stopped_on_stops_the_run(studio) -> None:
    studio.fail = {"/api/v2_turnaround_render": "no GPU", "/api/v2_keyframe_render": "bad prompt"}
    with _job():
        with pytest.raises(autopilot_run.StepFailed, match="Step 12: Look Development & Turnarounds: completed with 2 error"):
            autopilot_run.run("demo", CFG)
        log = render_jobs.get_render_job(render_jobs.current_job_id())["log"]
    assert "/api/v2_set_render" not in studio.paths()                      # the run waits for the user after Step 12
    # Tommy has no front view: his other views and his sheet wait for it; Judah's views are each noted, his sheet still made
    assert "  ✗ Front View of Tommy not made: no GPU" in log and "  ✗ 3/4 Angle of Judah not made: no GPU" in log
    assert not any("3/4 Angle for Tommy" in ln for ln in log)
    # the ring stops at the view that failed: the others are turned from it
    assert not any("Profile for Judah" in ln for ln in log) and any("not drawn either" in ln and "Back View" in ln for ln in log)
    assert [b["character"] for b in studio.bodies("/api/v2_turnaround_sheet")] == ["Judah"]
    studio.fail = {"/api/v2_keyframe_render": "bad prompt"}                 # every keyframe is tried, then the run waits
    with pytest.raises(autopilot_run.StepFailed, match="Step 18: Storyboard Keyframes: completed with 2 error"):
        autopilot_run.run("demo", CFG)
    assert len(studio.bodies("/api/v2_keyframe_render")) == 2 and studio.clips == []
    studio.fail, studio.calls = {"/api/v2_audio_mix_render": "ffmpeg is missing"}, []
    with pytest.raises(autopilot_run.StepFailed, match="ffmpeg is missing"):
        autopilot_run.run("demo", CFG)
    assert "/api/v2_export_make" not in studio.paths()


def test_every_step_is_audited_with_its_fixes_applied_before_anything_is_drawn_from_it(studio) -> None:
    autopilot_run.run("demo", CFG)
    audited = [b["step"] for b in studio.bodies("/api/v2_early_prompt_audit")]
    assert audited == [2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 3, 15, 16, 17, 18, 19, 20, 21, 22, 23]
    assert all(b["auto_apply"] and b["use_llm"] and b["record_sync"] for b in studio.bodies("/api/v2_early_prompt_audit"))
    seq = [(p, b.get("step")) for _, p, b in studio.calls]
    def at(path, step=None):
        return seq.index((path, step))
    # the book is audited before it is approved, the shot list too; pictures and clips after their step's audit
    assert at("/api/v2_early_prompt_audit", 9) < at("/api/continuity_approve")
    assert at("/api/v2_early_prompt_audit", 14) < at("/api/shot_list_approve")
    assert at("/api/v2_early_prompt_audit", 12) < at("/api/v2_turnaround_render")
    assert at("/api/v2_early_prompt_audit", 13) < at("/api/v2_set_render")
    assert at("/api/v2_early_prompt_audit", 18) < at("/api/v2_shot_continuity_audit") < at("/api/v2_keyframe_render")
    assert seq.index(("/api/v2_keyframe_render", None)) < at("/api/v2_plate_audit")
    assert at("/api/v2_early_prompt_audit", 22) < at("/api/v2_export_make") < at("/api/v2_early_prompt_audit", 23)
    # the keyframes are listed after their audit, so they carry its fixes; the writer is unloaded before each render step
    assert at("/api/v2_shot_continuity_audit") < seq.index(("/api/v2_keyframes", None), at("/api/v2_shot_continuity_audit"))
    for render in ("/api/v2_turnaround_render", "/api/v2_set_render", "/api/v2_keyframe_render"):
        before = [p for p, _ in seq[:seq.index((render, None))]]
        last_audit = max(i for i, p in enumerate(before) if "audit" in p)
        assert "free" in before[last_audit + 1:], render


def test_nothing_waits_for_the_user_every_finding_gets_its_recommended_fix(studio) -> None:
    real = studio.__call__
    report = {"ok": True, "fixes_applied": 1, "issues": [
        {"issue": "fixed already", "fixed": True},
        {"issue": "two names", "target": "S001 line 3", "scene_id": "S001", "line_index": 2, "field": "dialogue", "ambiguous": True,
         "needs_user_decision": True, "options": [{"label": "Use Tommy", "replacement_text": "TOMMY"}, {"label": "Use Tom", "replacement_text": "TOM"}]},
        {"issue": "no option", "target": "Kitchen", "needs_user_decision": True},
        {"issue": "two moments", "target": "Step 08 Screenplay Editor", "field": "S001-02.txt",
         "options": [{"label": "Fix this prompt", "replacement_text": "one still moment"}]},
        {"issue": "cannot fix", "target": "Bridge", "options": [{"label": "A", "replacement_text": "x"}]},
        {"issue": "just a note", "target": "Hall"}]}

    def answer(method, path, req):
        if path == "/api/v2_early_prompt_audit" and req.body["step"] == 8:
            studio.calls.append((method, path, dict(req.body)))
            return 200, report
        if path == "/api/v2_early_audit_resolve" and req.body["issue"] == "cannot fix":
            studio.calls.append((method, path, dict(req.body)))
            return 400, {"error": "Character 'Bridge' not found"}
        return real(method, path, req)
    studio.fail = {"/api/v2_shot_continuity_audit": "no writer"}
    import studio_app.autopilot_run as ar
    ar.dispatch = answer
    try:
        with _job():
            res = autopilot_run.run("demo", CFG)
            log = render_jobs.get_render_job(render_jobs.current_job_id())["log"]
    finally:
        ar.dispatch = studio
    assert res["status"] == "ok"
    picked = {b["issue"]: (b["step"], b["replacement_text"], b["option_label"], b["keep_original"])
              for b in studio.bodies("/api/v2_early_audit_resolve")}
    assert picked == {"two names": (8, "TOMMY", "Use Tommy", False),                       # the first option: the recommended one
                      "no option": (8, "", "Kept as written (no fix offered)", True),
                      "two moments": (8, "one still moment", "Fix this prompt", False),
                      "cannot fix": (8, "x", "A", False)}
    two = next(b for b in studio.bodies("/api/v2_early_audit_resolve") if b["issue"] == "two names")
    assert (two["scene_id"], two["line_index"], two["field"], two["target"]) == ("S001", 2, "dialogue", "S001 line 3")
    assert ("  ✓ Step 08 audit: 6 finding(s), 1 fixed by the audit, 3 recommended fix(es) applied, 1 could not be applied, "
            "1 note(s) with no fix.") in log
    assert any('fix for "cannot fix" not applied: Character \'Bridge\' not found' in ln for ln in log)
    assert "  ✓ Step 02 audit: no findings." in log
    assert "  ⚠ Shot continuity audit not run: no writer" in log
    assert not any("Resolve Decisions" in ln or "waiting" in ln for ln in log)
    assert "/api/v2_keyframe_render" in studio.paths()


def test_a_step_audited_since_its_last_change_is_not_audited_again(studio, tmp_path) -> None:
    import os

    import step_layout
    from studio_app import early_prompt_audit
    pd = tmp_path / "demo"
    for n in range(1, 24):
        (pd / "steps" / step_layout.step_folder(n)).mkdir(parents=True)
    (pd / "steps" / step_layout.step_folder(5) / "coverage.json").write_text("{}", encoding="utf-8")
    old = time.time() - 600
    os.utime(pd / "steps" / step_layout.step_folder(5) / "coverage.json", (old, old))
    for st in (5, 6, 7):
        early_prompt_audit.save_step_report(pd, st, {"ok": True, "issues": [], "audited_at": old + 60})
    # Step 07 was audited before a change of Step 07: it is audited again; 03 and 04 are not
    (pd / "steps" / step_layout.step_folder(7) / "beats.json").write_text("{}", encoding="utf-8")
    autopilot_run._audit("demo", 5, 6, 7)
    assert [b["step"] for b in studio.bodies("/api/v2_early_prompt_audit")] == [7]
    # the audit of 05 is dated after its fixes: the next run audits none of them
    studio.calls = []
    autopilot_run._audit("demo", 5, 6, 7)
    assert studio.bodies("/api/v2_early_prompt_audit") == []
    # a change in Step 05 is a change for every step after it (each is checked against the steps before it)
    time.sleep(0.05)
    (pd / "steps" / step_layout.step_folder(5) / "coverage.json").write_text('{"x": 1}', encoding="utf-8")
    autopilot_run._audit("demo", 5, 6, 7)
    assert [b["step"] for b in studio.bodies("/api/v2_early_prompt_audit")] == [5, 6, 7]
    # a finding an earlier audit left waiting still gets its recommended fix, without a new audit
    studio.calls = []
    early_prompt_audit.save_step_report(pd, 6, {"ok": True, "audited_at": time.time() + 5, "issues": [
        {"issue": "pick one", "target": "rating", "needs_user_decision": True, "options": [{"label": "PG", "replacement_text": "PG"}]}]})
    autopilot_run._audit("demo", 6)
    assert studio.bodies("/api/v2_early_prompt_audit") == []
    assert [b["replacement_text"] for b in studio.bodies("/api/v2_early_audit_resolve")] == ["PG"]
    # a change of the checks themselves counts too: the new checks look at every step again
    studio.calls = []
    autopilot_run._audit_code_changed = lambda: time.time() + 60
    autopilot_run._audit("demo", 5)
    assert [b["step"] for b in studio.bodies("/api/v2_early_prompt_audit")] == [5]


def test_the_book_is_approved_again_before_the_shot_list_since_steps_10_to_13_change_it(studio) -> None:
    # Steps 10-13 (audit fixes, cast dossiers, outfits, sets) change the book, which takes the Step 09 approval away;
    # the shot list is written only from an approved book ("approve the continuity book first")
    autopilot_run.run("demo", CFG)
    seq = [p for _, p, _b in studio.calls]
    approvals = [i for i, p in enumerate(seq) if p == "/api/continuity_approve"]
    assert len(approvals) == 2
    assert approvals[0] < seq.index("/api/v2_turnaround_render")
    assert seq.index("/api/v2_set_render") < approvals[1] < seq.index("/api/shot_list_approve")
    assert approvals[1] < max(i for i, p in enumerate(seq) if p == "/api/shot_list")


def test_step_10_pulls_the_props_and_backdrops_and_draws_the_missing_pictures(studio) -> None:
    # a new film had no Step 10 pictures: the run only audited the step
    autopilot_run.run("demo", CFG)
    seq = [(p, b.get("step")) for _, p, b in studio.calls]
    assert seq.index(("/api/v2_props_backdrops_extract", None)) < seq.index(("/api/v2_early_prompt_audit", 10)) \
        < seq.index(("/api/v2_prop_backdrop_render", None)) < seq.index(("/api/v2_turnaround_render", None))
    drawn = studio.bodies("/api/v2_prop_backdrop_render")
    assert [(b["name"], b["kind"], b["use_ref"], b["engine"]) for b in drawn] == [
        ("Gray Stone", "prop", False, "local"), ("Kite", "prop", True, "local")]      # Saturn has its picture


def test_a_book_that_cannot_be_approved_stops_the_run_with_its_reason(studio) -> None:
    studio.fail = {"/api/continuity_approve": "there is no continuity book to approve yet"}
    with pytest.raises(autopilot_run.StepFailed, match="Step 09 continuity book could not be approved: there is no continuity"):
        autopilot_run.run("demo", CFG)
    assert "/api/shot_list_approve" not in studio.paths() and "/api/v2_turnaround_render" not in studio.paths()


def test_a_studio_job_that_failed_stops_the_run(studio) -> None:
    studio.job_lines, studio.job_exit = ["Read it in stopped: the writer did not answer"], 1
    with pytest.raises(autopilot_run.StepFailed, match="the writer did not answer"):
        autopilot_run.run("demo", CFG)
    assert "/api/continuity_bootstrap" not in studio.paths() and "/api/continuity_approve" not in studio.paths()
    assert step_reports.load(studio.root / "demo")["05"]["state"] in ("error", "stopped")


def test_a_film_with_a_screenplay_does_not_write_it_again(studio) -> None:
    studio.has_screenplay = True
    autopilot_run.run("demo", CFG)
    assert "/api/read_it_in" not in studio.paths()


class _job:
    """Run the code inside a render job's context, as the real run is."""

    def __enter__(self):
        self.rec = render_jobs.submit_render_job("t", lambda: {})
        time.sleep(0.05)
        self.token = render_jobs._CURRENT.set(self.rec["job_id"])
        with render_jobs._LOCK:
            render_jobs._JOBS[self.rec["job_id"]]["status"] = "running"
        return self

    def __exit__(self, *a):
        render_jobs._CURRENT.reset(self.token)


def _wait(jid: str) -> dict:
    end = time.time() + 10
    while time.time() < end:
        rec = render_jobs.get_render_job(jid) or {}
        if rec.get("status") in ("done", "error", "cancelled"):
            return rec
        threading.Event().wait(0.02)                          # time.sleep does nothing in these tests
    raise AssertionError("the run did not end")


def test_the_route_starts_one_run_per_project_and_stop_ends_it_between_steps(studio, monkeypatch) -> None:
    go, there = threading.Event(), threading.Event()
    real = studio.__call__

    def slow(method, path, req):
        if path == "/api/global_params":
            there.set()
            go.wait(5)
        return real(method, path, req)

    monkeypatch.setattr(autopilot_run, "dispatch", slow)
    code, job = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "runonce", "cfg": CFG}))
    assert code == 200 and job["poll_url"].endswith(job["job_id"])
    _, again = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "runonce", "cfg": CFG}))
    assert again["job_id"] == job["job_id"] and again["already_running"]
    _, st = api.dispatch("GET", "/api/v2_autopilot_run", Request(query={"project": ["runonce"]}))
    assert st["running"] and st["job_id"] == job["job_id"]
    assert there.wait(5)                                                          # it is at Step 02
    render_jobs.cancel_render_job(job["job_id"])
    go.set()
    rec = _wait(job["job_id"])
    assert rec["status"] == "cancelled" and "/api/read_it_in" not in studio.paths()
    assert step_reports.load(studio.root / "runonce")["02"]["state"] == "stopped"
    assert rec["log"][-1].startswith("✓ Stopped cleanly") and rec["stage"]["pct"] == -1
    _, st = api.dispatch("GET", "/api/v2_autopilot_run", Request(query={"project": ["runonce"]}))
    assert not st["running"]


def test_a_finished_run_shows_its_stages_and_log(studio) -> None:
    _, job = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "logme", "cfg": CFG}))
    rec = _wait(job["job_id"])
    assert rec["status"] == "done" and rec["stage"] == {"pct": 100, "text": "🎉 Full Film Complete! Opening Cinema Premiere (Step 23)…"}
    assert "▸ Step 04: Reading book & splitting chapters…" in rec["log"] and "  ✓ Master audio mixed." in rec["log"]


def test_the_page_only_starts_and_shows_the_run() -> None:
    js = Path(__file__).resolve().parents[1].joinpath("web", "static", "js", "studio_v2.js").read_text(encoding="utf-8")
    auto = js[js.index("async function launchV2AutopilotFilm"):]
    auto = auto[:auto.index("SCROLL POSITION PRESERVATION")]
    assert '"/api/v2_autopilot_run"' in auto and "FilmRun.open" in auto
    for per_item in ("/api/v2_keyframe_render", "/api/v2_video_render", "/api/v2_turnaround_render", "/api/v2_set_render", "/api/v2_dialogue_render"):
        assert per_item not in auto, per_item


def test_the_make_full_film_window_keeps_its_choices_in_the_project(monkeypatch, tmp_path) -> None:
    """2026-12-21: the window's choices are saved in the project (each change and at start) and it opens with them."""
    f = tmp_path / "autopilot_settings.json"
    monkeypatch.setattr(autopilot_run, "_settings_path", lambda slug: f)
    assert autopilot_run._settings_get(Request(query={"project": ["fox"]}))["settings"] == {}          # nothing saved yet
    autopilot_run._settings_post(Request(body={"project": "fox", "cfg": {"look": "claymation", "lengthMin": "2"}}))
    got = autopilot_run._settings_post(Request(body={"project": "fox", "cfg": {"kfLimit": "30"}}))["settings"]
    assert got == {"look": "claymation", "lengthMin": 2.0, "kfLimit": 30}                             # a change keeps the rest
    # junk is dropped: unknown fields, wrong types, empty or over-long text
    assert autopilot_run.clean_settings({"look": "", "kfLimit": "many", "dialect": "x" * 200, "evil": "1", "voiceEngine": True,
                                         "scoreMood": "noir"}) == {"scoreMood": "noir"}
    assert autopilot_run._settings_get(Request(query={"project": ["fox"]}))["settings"]["look"] == "claymation"
    f.write_text("not json", encoding="utf-8")                                                       # a broken file: nothing
    assert autopilot_run.load_settings("fox") == {}


def test_starting_the_run_saves_the_choices(studio, monkeypatch, tmp_path) -> None:
    saved = {}
    monkeypatch.setattr(autopilot_run, "save_settings", lambda slug, cfg: saved.update({slug: cfg}) or cfg)
    monkeypatch.setattr(autopilot_run, "_run_safely", lambda *a, **k: {"status": "done"})
    autopilot_run._start(Request(body={"project": "demo", "cfg": {"look": "noir_film", "kfLimit": 12}}))
    assert saved == {"demo": {"look": "noir_film", "kfLimit": 12}}


def test_the_window_opens_with_the_saved_choices_and_saves_each_change() -> None:
    src = (Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert "/api/v2_autopilot_settings?project=${encodeURIComponent(bookSlug)}" in src
    assert 'rawCallApi("/api/v2_autopilot_settings", { project: bookSlug, cfg: { [k]: e.target.value } })' in src


def test_every_place_gets_a_set_and_the_frame_is_the_projects(studio, monkeypatch) -> None:
    """Gemini A5/B8/D1: no 6-set cap (a 7th place got no set picture), the keyframes in the project's aspect ratio (a 9:16
    short stayed 16:9), the Step 21 edit rebuilt before the mix, and no background music unless it was asked for."""
    places = [{"name": f"Place {i}"} for i in range(1, 9)]
    real = studio.__call__

    def call(method, path, req):
        if path == "/api/continuity_book":
            studio.calls.append((method, path, dict(req.body or {})))
            return 200, {"book": {"characters": ["Tommy"], "locations": places}}
        return real(method, path, req)
    monkeypatch.setattr(autopilot_run, "dispatch", call)
    monkeypatch.setattr(autopilot_run, "_aspect", lambda slug: "9:16")
    autopilot_run.run("demo", {**CFG, "scoreMood": "none"}, {}, {"engine": "local"}, "wan22")
    assert [b["name"] for b in studio.bodies("/api/v2_set_render")] == [p["name"] for p in places]
    assert {b["aspect_ratio"] for b in studio.bodies("/api/v2_keyframe_render")} == {"9:16"}
    posts = studio.paths("POST")
    assert "/api/edl_edit" in posts and posts.index("/api/edl_edit") < posts.index("/api/v2_audio_mix_render")
    assert studio.bodies("/api/edl_edit") == [{"project": "demo", "op": "update"}]            # the user's own cut stays
    assert studio.bodies("/api/v2_audio_mix_render")[0]["score"] is False


def _log_of(fn):
    with _job():
        try:
            fn()
        finally:
            log = list(render_jobs.get_render_job(render_jobs.current_job_id())["log"])
    return log


def test_a_run_resumes_where_the_last_one_stopped_and_redoes_nothing(studio, tmp_path) -> None:
    studio.fail = {"/api/v2_audio_mix_render": "ffmpeg is missing"}
    with pytest.raises(autopilot_run.StepFailed):
        autopilot_run.run("demo", CFG)
    assert autopilot_run.progress_summary("demo")["next"] == "Step 22: Stem Audio Mix"
    assert autopilot_run.progress_summary("demo")["next_key"] == "22"      # the page's Continue autopilot finds its step
    studio.fail, studio.calls = {}, []
    studio.clips.clear()
    log = _log_of(lambda: autopilot_run.run("demo", CFG))
    assert "↻ Starting at Step 22: Stem Audio Mix: it was completed with an error." in log
    posts = studio.paths("POST")
    for done_before in ("/api/global_params", "/api/read_it_in", "/api/continuity_approve", "/api/v2_turnaround_render",
                        "/api/shot_list_approve", "/api/redo_audio", "/api/v2_sound_design_render", "/api/v2_keyframe_render",
                        "/api/v2_lipsync_run", "/api/edl_edit"):
        assert done_before not in posts, done_before
    assert studio.clips == [] and "/api/v2_audio_mix_render" in posts and "/api/v2_export_make" in posts
    assert autopilot_run.progress_summary("demo")["next"] == ""          # every step done


def test_force_restart_runs_every_step_again(studio, tmp_path) -> None:
    autopilot_run.run("demo", CFG)
    studio.calls = []
    autopilot_run.run("demo", CFG)                                        # resume: nothing left to do
    assert "/api/global_params" not in studio.paths() and "/api/v2_export_make" not in studio.paths()
    log = _log_of(lambda: autopilot_run.run("demo", {**CFG, "restart": True}))
    assert "↻ Force restart: every step runs again." in log
    assert "/api/global_params" in studio.paths() and "/api/v2_export_make" in studio.paths()


def test_a_step_with_a_failure_is_done_again_but_not_the_steps_before_it(studio, tmp_path) -> None:
    """The setting "go on": the steps that do not need Step 12 are made, the others wait."""
    studio.fail = {"/api/v2_turnaround_render": "no GPU"}
    with pytest.raises(autopilot_run.StepFailed):
        autopilot_run.run("demo", {**CFG, "afterError": "go_on"})
    states = {k: r["state"] for k, r in step_reports.load(tmp_path / "demo").items()}
    assert states["12"] == "error" and states["13"] == states["16"] == states["17"] == "passed" and states["18"] == "waiting" and "23" not in states
    studio.fail, studio.calls = {}, []
    autopilot_run.run("demo", CFG)
    assert "/api/v2_turnaround_render" in studio.paths() and "/api/global_params" not in studio.paths()
    assert "/api/v2_set_render" not in studio.paths()                     # Step 13 was done


def test_the_window_has_resume_and_force_restart() -> None:
    root = Path(__file__).resolve().parent.parent
    js = (root / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert 'id="bV2AutoRestart"' in js and "finish(choices(true))" in js and "res.progress" in js


def test_a_finished_step_makes_its_waiting_changes(tmp_path, monkeypatch):
    """Changes a step keeps for the later steps until it is approved were made only by the page's Approve & Next."""
    from studio_app import autopilot_run as ar
    from studio_app import upstream_policy as up
    made = []

    @up.forward_on_approve(9)
    def sync_sam(pd, slug, *, name="", source_step="continuity"):
        made.append(name)
        return {"updated_steps": ["Step 11"]}
    monkeypatch.setattr(ar, "_project", lambda slug: tmp_path)
    up._save_pending(tmp_path, [{"source": 9, "fn": f"{sync_sam.__module__}.{sync_sam.__qualname__}", "slug": "t",
                                 "kwargs": {"name": "Sam", "source_step": "continuity"}, "at": 0}])
    ar._apply_waiting("t", "08")
    assert made == [] and up.load_pending(tmp_path)          # Step 08 does not approve Step 09's changes
    ar._apply_waiting("t", "09")
    assert made == ["Sam"] and up.load_pending(tmp_path) == []
