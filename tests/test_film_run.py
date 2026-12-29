"""Every step of the film reports what it made; the run goes on from the first step that is not passed; the page and Make
Full Film use the same function and the same check (step_reports.py, film_checks.py, film_run.py)."""
from __future__ import annotations

import json
import os
import threading

import pytest

import film_settings
import step_layout
import step_lock
import step_reports as sr
from studio_app import api, attention, autopilot_run, film_run, render_jobs
from studio_app.api import Request
from tests.test_autopilot_run import CFG, _wait, studio  # noqa: F401


@pytest.fixture
def film(studio, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(film_run, "project_dir", lambda slug, kind="book": tmp_path / slug)
    monkeypatch.setattr(autopilot_run, "load_settings", lambda slug: dict(CFG))
    studio.pd = tmp_path / "demo"
    return studio


def _run(**kw):
    return autopilot_run.run("demo", {**CFG, **kw})


def _states(pd):
    return {k: r["state"] for k, r in sr.load(pd).items()}


def _post(**body):
    return api.dispatch("POST", "/api/v2_film_run", Request(body={"project": "demo", **body}))


def _view():
    code, v = api.dispatch("GET", "/api/v2_film_run", Request(query={"project": ["demo"]}))
    assert code == 200
    return {r["step"]: r for r in v["steps"]}, v


def test_every_step_has_a_report_and_the_log_is_kept(film):
    _run()
    rec = sr.load(film.pd)
    assert list(rec) and set(rec) == set(sr.KEYS) and set(_states(film.pd).values()) == {"passed"}
    mix = rec["22"]
    assert mix["try"] == 1 and mix["products"] == ["mix/master_mix.wav"] and mix["not_made"] == [] and mix["seconds"] >= 0
    assert set(mix["used"]["steps"]) == {"16", "17", "17fx", "21"} and mix["used"]["models"]["score"] == "ace_step"
    rows = sr.read_log(film.pd)["rows"]
    assert {r["key"] for r in rows if r["key"]} == set(sr.KEYS)                 # each step's lines are under it
    assert any(r["step"] == 12 and "3-Panel Pro Sheet for Tommy" in r["text"] for r in rows)
    more = sr.read_log(film.pd, sr.read_log(film.pd)["next"])
    assert more["rows"] == []                                                   # read on from the last place


@pytest.mark.parametrize("keys", [ks for ks, _f in autopilot_run.PHASES], ids=lambda ks: ks[0])
def test_a_film_stopped_at_any_step_goes_on_there_and_ends_the_same(film, monkeypatch, keys):
    """Stopped while a step is made (as Stop does), then continued: no step before it is made again, and the film ends
    with every step passed and the same things made as in a run nobody stopped."""
    phases = dict(autopilot_run.PHASES)
    calls: list[str] = []

    def stopping(f):
        raise render_jobs.Cancelled("Cancelled")

    def counted(ks):
        def fn(f):
            calls.append(ks[0])
            phases[ks](f)
        return fn
    monkeypatch.setattr(autopilot_run, "PHASES", tuple((ks, stopping if ks == keys else counted(ks)) for ks in phases))
    with pytest.raises(render_jobs.Cancelled):
        _run()
    order = [ks[0] for ks in phases]
    assert calls == order[:order.index(keys[0])] and _states(film.pd)[keys[0]] == "stopped"
    calls.clear()
    monkeypatch.setattr(autopilot_run, "PHASES", tuple((ks, counted(ks)) for ks in phases))
    _run()
    assert calls == order[order.index(keys[0]):]
    assert set(_states(film.pd).values()) == {"passed"}
    assert {x for x in film.made if x[0] == "shot"} == {("shot", s) for s in ("S001-01", "S001-02", "S002-01")}
    assert (step_layout.project_path(film.pd) / "films" / "master_cut.mp4").is_file()


def test_the_page_and_the_run_make_a_step_the_same_way(film):
    """Redo this step sends the same requests as Make Full Film does for that step, and reports the same."""
    _run()
    in_run = [(p, b) for m, p, b in film.calls if m == "POST" and p in ("/api/v2_audio_mix_render", "/api/v2_early_prompt_audit")
              and b.get("step") in (None, 22)]
    report = {k: v for k, v in sr.load(film.pd)["22"].items() if k in ("state", "not_made", "warnings", "products")}
    film.calls.clear()
    code, _v = _post(action="redo", step=22)
    assert code == 200
    _wait(autopilot_run._RUNNING.get("demo") or render_jobs.list_render_jobs(1)[0]["job_id"])
    assert [(p, b) for m, p, b in film.calls if m == "POST" and "audit" in p or p == "/api/v2_audio_mix_render"] == in_run
    now = sr.load(film.pd)["22"]
    assert {k: now[k] for k in report} == report and now["try"] == 2


def test_approve_and_next_reports_what_the_run_reports(film):
    """The page's Approve & Next makes the run's own check."""
    film.fail = {"/api/v2_turnaround_render": "no GPU"}
    with pytest.raises(autopilot_run.StepFailed):
        _run()
    ran = {p["id"].split(":")[0] for p in sr.load(film.pd)["12"]["not_made"]}
    got = film_run.after_approval(film.pd, "demo", 12)
    assert ran == {"view"} and got["state"] == "error" and any("Tommy" in p["text"] and "Front View" in p["text"] for p in got["problems"])
    assert film_run.after_approval(film.pd, "demo", 2)["state"] == "passed"


def test_an_error_waits_for_the_user_who_can_accept_it(film):
    film.fail = {"/api/v2_turnaround_render": "no GPU"}
    with pytest.raises(autopilot_run.StepFailed, match="Front View of Tommy not made: no GPU"):
        _run()
    rows, v = _view()
    assert rows[12]["label"] == "Completed with error" and v["next_step"] == 12 and rows[13]["state"] == "waiting"
    assert _post(action="accept", step=2)[0] == 400                             # nothing to accept there
    code, _ = _post(action="accept", step=12, reason="good enough")
    rows, _v = _view()
    assert code == 200 and rows[12]["state"] == "accepted" and rows[12]["why"] == "good enough"
    _run()                                                                      # goes on after it, and does not ask again
    assert _states(film.pd)["12"] == "accepted" and _states(film.pd)["23"] == "passed"


def test_accepting_the_final_check_makes_the_film(film, monkeypatch):
    real = film.__call__

    def call(method, path, req):
        if path == "/api/v2_preflight":
            return 200, {"problems": [{"kind": "clip", "shot": "S001-02", "text": "is black for 2 s"}], "checked": {}}
        return real(method, path, req)
    monkeypatch.setattr(autopilot_run, "dispatch", call)
    with pytest.raises(autopilot_run.StepFailed, match="is black"):
        _run()
    assert "/api/v2_export_make" not in film.paths()
    _post(action="accept", step=23, reason="it is meant to be dark")
    _run()
    assert "/api/v2_export_make" in film.paths() and _states(film.pd)["23"] == "accepted"


def test_what_changed_is_looked_at_and_nothing_before_it(film):
    """The user changes a step after the run: it and the steps made from it are gone through, the others are not."""
    _run()
    cast = step_layout.project_path(film.pd) / "cast_removed.json"             # a file of Step 11
    cast.parent.mkdir(parents=True, exist_ok=True)
    cast.write_text('{"removed": ["Bits"]}', encoding="utf-8")
    rows, v = _view()
    assert rows[11]["state"] == rows[12]["state"] == rows[18]["state"] == "check" and rows[13]["state"] == "passed" and v["next_step"] == 11
    assert "Step 11 changed since" in rows[12]["why"]
    film.calls.clear()
    _run()
    assert "/api/v2_turnaround_render" not in film.paths("POST")                # every picture is there: none is made again
    assert "/api/global_params" not in film.paths("POST") and set(_states(film.pd).values()) == {"passed"}
    cast.write_text('{"removed": ["Bits"], "updated_at": "2026-12-28"}', encoding="utf-8")      # only a date
    assert _view()[0][11]["state"] == "passed"


def test_a_changed_setting_is_said_and_makes_nothing_again_by_itself(film, monkeypatch):
    values = {"style.look": {"value": "pixar3d", "set_by": "user"}, "mix.loudness": {"value": -16, "set_by": "user"}}
    monkeypatch.setattr(film_settings, "entries", lambda pd: values)
    _run()
    values["style.look"] = {"value": "claymation", "set_by": "user"}
    rows, _v = _view()
    assert rows[18]["state"] == "check" and "from pixar3d to claymation" in rows[18]["why"]
    film.calls.clear()
    _run()
    assert not {"/api/v2_keyframe_render", "/api/v2_turnaround_render", "/api/v2_set_render"} & set(film.paths("POST"))
    assert any("Redo this step" in w for w in sr.load(film.pd)["12"]["warnings"])
    values["mix.loudness"] = {"value": -14, "set_by": "user"}                   # the mix costs nothing: made again
    film.calls.clear()
    _run()
    assert "/api/v2_audio_mix_render" in film.paths("POST") and "/api/v2_keyframe_render" not in film.paths("POST")


def test_a_film_from_before_the_reports_is_checked_not_made_again(film):
    _run()
    os.remove(film.pd / sr.STATE_FILE)
    (film.pd / sr.OLD_FILE).write_text(json.dumps({"done": dict.fromkeys(("04", "02", "08", "09", "10", "11", "12", "13"), "2026-12-20")}), encoding="utf-8")
    assert {k: v["state"] for k, v in sr.load(film.pd).items()} == dict.fromkeys(("04", "02", "05", "06", "07", "08", "09", "10", "11", "12", "13"), "check")
    film.made.discard(("view", "Tommy", "profile"))                            # one picture was deleted meanwhile
    film.calls.clear()
    _run()
    assert [b["view"] for b in film.bodies("/api/v2_turnaround_render")] == ["profile"]
    assert "/api/continuity_bootstrap" not in film.paths("POST") and "/api/v2_set_render" not in film.paths("POST")


def test_a_step_the_user_approved_is_left_alone(film):
    step_lock.lock(film.pd, 12)
    _run()
    assert "/api/v2_turnaround_render" not in film.paths("POST")
    rows, _v = _view()
    assert rows[12]["state"] == "passed" and rows[12]["locked"] and rows[12]["why"] == "approved by you"
    code, out = _post(action="redo", step=12)
    assert code == 400 and "unlock" in out["error"]


def test_pause_ends_after_the_picture_being_made(film, monkeypatch):
    real, at, go = film.__call__, threading.Event(), threading.Event()

    def call(method, path, req):
        if path == "/api/v2_keyframe_render" and not at.is_set():
            at.set()
            go.wait(10)
        return real(method, path, req)
    monkeypatch.setattr(autopilot_run, "dispatch", call)
    monkeypatch.setattr(autopilot_run, "save_settings", lambda slug, cfg: cfg)
    _c, job = api.dispatch("POST", "/api/v2_autopilot_run", Request(body={"project": "demo", "cfg": CFG}))
    assert at.wait(10)
    rows, v = _view()
    assert v["running"] and rows[18]["state"] == "running" and _post(action="redo", step=2)[0] == 400
    assert _post(action="pause")[1]["pausing"]
    go.set()
    rec = _wait(job["job_id"])
    assert rec["status"] == "cancelled" and rec["log"][-1].startswith("⏸ Paused")
    assert [b["id"] for b in film.bodies("/api/v2_keyframe_render")] == ["S001-02"]      # that one is kept, the next not begun
    rows, v = _view()
    assert rows[18]["state"] == "stopped" and not v["running"]
    _run()
    assert [b["id"] for b in film.bodies("/api/v2_keyframe_render")] == ["S001-02", "S002-01"]


def test_a_change_the_user_makes_during_the_run_is_looked_at_afterwards(film, monkeypatch):
    real = film.__call__

    def call(method, path, req):
        if path == "/api/v2_sound_design_render" and req.body["kind"] == "score":
            before = sr.versions_now(film.pd)
            f = step_layout.project_path(film.pd) / "props_backdrops.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text('{"items": ["changed by the user"]}', encoding="utf-8")
            sr.user_changed(film.pd, before, ("17",))
        return real(method, path, req)
    monkeypatch.setattr(autopilot_run, "dispatch", call)
    _run()
    rows, _v = _view()
    assert rows[10]["state"] == "check" and rows[13]["state"] == "passed"


def test_a_studio_that_was_closed_during_a_step_shows_it_stopped(film):
    sr.update(film.pd, "18", state="running", **{"try": 1})
    assert _view()[0][18]["state"] == "stopped"


def test_what_the_user_makes_on_the_page_is_in_the_same_log(film, monkeypatch):
    fn = {"/api/v2_set_render": lambda r: {"status": "ok"}, "/api/v2_prop_backdrop_render": lambda r: (_ for _ in ()).throw(api.PlanError("no GPU"))}
    monkeypatch.setattr(api, "resolve", lambda m, p: (fn[p], {}))
    api.dispatch("POST", "/api/v2_set_render", Request(body={"project": "demo", "name": "Kitchen"}))
    api.dispatch("POST", "/api/v2_prop_backdrop_render", Request(body={"project": "demo", "name": "Kite"}))
    with step_lock.automatic():                                                # the run's own requests are not the user's
        api.dispatch("POST", "/api/v2_set_render", Request(body={"project": "demo", "name": "Bridge"}))
    rows = sr.read_log(film.pd)["rows"]
    assert [(r["step"], r["level"], r["text"]) for r in rows] == [
        (13, "info", "By you: Set picture Kitchen: made"), (10, "problem", "By you: Picture Kite: ✗ not made: no GPU")]


def test_a_keyframe_that_failed_its_check_needs_the_user_and_accepting_it_counts_everywhere(film, monkeypatch):
    real, bad = film.__call__, [{"id": "S001-02", "problems": ["two of TOMMY"]}]
    monkeypatch.setattr(attention, "accept", lambda pd, sid: bad.clear())

    def call(method, path, req):
        return (200, {"keyframes": list(bad), "clips": []}) if path == "/api/v2_attention" else real(method, path, req)
    monkeypatch.setattr(autopilot_run, "dispatch", call)
    with pytest.raises(autopilot_run.StepFailed, match="S001-02: two of TOMMY"):
        _run()
    assert film.clips == []                                                     # a wrong picture is never animated
    _post(action="accept", step=18, reason="fine")
    assert bad == []
    _run()
    assert film.clips


def test_the_window_in_the_page(film):
    import shutil
    import subprocess
    from pathlib import Path
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("node or jsdom is not installed")
    film.fail = {"/api/v2_turnaround_render": "no GPU"}
    with pytest.raises(autopilot_run.StepFailed):
        _run()
    rows = sr.read_log(film.pd)["rows"]
    view = _view()[1]
    view["steps"][11]["products"] = ["steps/12_x/a b.png", "steps/12_x/notes.json"]
    r = subprocess.run(["node", "filmrun.js"], input=json.dumps({"view": view, "rows": rows}), cwd=js, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.stdout.strip(), r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["open"] and out["steps"] == 23 and out["unlabelled"] == [] and out["pauseHidden"] and out["go"] == [False, "Continue"]
    assert "Waiting for you: Step 12" in out["stage"]
    assert out["all"] == len(rows) and out["problems"] == sum(x["level"] == "problem" for x in rows) > 0
    assert out["step12"] == out["own"] == sum(x["step"] == 12 for x in rows) > 0
    assert [(b["action"], b.get("step"), b.get("reason")) for b in out["sent"]] == [
        ("accept", 12, "good enough"), ("redo", 12, None), ("check", 12, None), ("pause", None, None), ("stop", None, None)]
    assert out["launched"] == {"continueRun": True} and out["running"] == [False, False, True, False] and out["saved"]
    assert out["edit"] == [False, True]
    assert out["links"] == ["/file/demo/steps/12_x/a%20b.png"]          # a text file is named, not linked


# ---------------------------------------------------------------- a step made again reaches the steps made from it
def test_a_new_mix_reaches_the_film(film):
    """The film was left with the mix of before: the run stamped Step 23 as if it had used the new one."""
    _run()
    assert _post(action="redo", step=22)[0] == 200
    _wait(autopilot_run._RUNNING.get("demo") or render_jobs.list_render_jobs(1)[0]["job_id"])
    rows, _v = _view()
    assert rows[23]["state"] == "check" and "Step 22 changed since" in rows[23]["why"] and rows[21]["state"] == "passed"
    film.calls.clear()
    _run()
    assert "/api/v2_export_make" in film.paths("POST") and "/api/v2_audio_mix_render" not in film.paths("POST")
    assert set(_states(film.pd).values()) == {"passed"}
    film.calls.clear()
    _run()
    assert not film.paths("POST")                                               # and then all is up to date


def test_a_changed_mix_setting_makes_the_mix_and_the_film_in_one_run(film, monkeypatch):
    values = {"mix.loudness": {"value": -16, "set_by": "user"}}
    monkeypatch.setattr(film_settings, "entries", lambda pd: values)
    _run()
    values["mix.loudness"] = {"value": -14, "set_by": "user"}
    film.calls.clear()
    _run()
    assert "/api/v2_audio_mix_render" in film.paths("POST") and "/api/v2_export_make" in film.paths("POST")


def test_music_and_effects_each_watch_their_own_settings(tmp_path, monkeypatch):
    got = {k: {"value": 1} for k in ("sound.foley_model", "sound.music_model", "mix.loudness")}
    monkeypatch.setattr(film_settings, "entries", lambda pd: got)
    assert "sound.foley_model" not in sr.settings_of(tmp_path, "17") and "sound.music_model" in sr.settings_of(tmp_path, "17")
    assert "sound.music_model" not in sr.settings_of(tmp_path, "17fx") and "sound.foley_model" in sr.settings_of(tmp_path, "17fx")
    assert {"sound.foley_model", "sound.music_model"} <= set(sr.settings_of(tmp_path, "22"))


# ---------------------------------------------------------------- what is found in a step the user approved
def _too_long(monkeypatch):
    from studio_app import film_qa
    real = film_qa.check

    def check(key, *a):
        return real(key, *a) + ([{"id": "list:length", "level": "error", "text": "The shot list: expected 4 min, received 6 min",
                                  "expected": "4 min", "received": "6 min"}] if key == "14" else [])
    monkeypatch.setattr(film_qa, "check", check)


def test_a_fault_in_an_approved_step_is_said_and_the_film_goes_on(film, monkeypatch):
    _too_long(monkeypatch)
    with pytest.raises(autopilot_run.StepFailed, match="received 6 min"):        # not approved: it waits for the user
        _run()
    step_lock.lock(film.pd, 14)
    _run()
    rows, _v = _view()
    assert rows[14]["state"] == "accepted" and rows[14]["why"] == "approved by you" and rows[23]["state"] == "passed"
    assert [p["accepted"] for p in rows[14]["problems"]] == [True]
    assert any("for you to decide" in r["text"] for r in sr.read_log(film.pd)["rows"])


def test_what_is_missing_in_an_approved_step_still_needs_the_user(film):
    step_lock.lock(film.pd, 18)
    film.fail = {"/api/v2_keyframe_render": "no GPU"}
    with pytest.raises(autopilot_run.StepFailed, match="no GPU"):
        _run()
    assert _states(film.pd)["18"] == "error"


def test_a_file_made_in_this_run_is_not_covered_by_the_approval(film, tmp_path):
    import time
    from types import SimpleNamespace
    film.pd.mkdir(parents=True, exist_ok=True)
    step_lock.lock(film.pd, 19)
    old, new = tmp_path / "old.mp4", tmp_path / "new.mp4"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (time.time() - 100, time.time() - 100))
    faults = [{"id": "clip:a", "text": "a", "expected": "4 s", "file": str(old)}, {"id": "clip:b", "text": "b", "expected": "4 s", "file": str(new)},
              {"id": "clip:c", "text": "c not made"}]
    root = step_layout.project_path(film.pd)
    (root / "videos").mkdir(parents=True, exist_ok=True)
    (root / "videos" / "d.mp4").write_bytes(b"x")                                 # an older cast finding, without a file named
    os.utime(root / "videos" / "d.mp4", (time.time() - 100, time.time() - 100))
    faults.append({"id": "clip:d", "text": "d: 1 extra person"})
    d = SimpleNamespace(began=time.time() - 10, not_made={"19": faults})
    assert [p["id"] for p in autopilot_run._approved_as_it_is(SimpleNamespace(slug="demo", pd=root), d, "19")] == ["clip:a", "clip:d"]


def test_a_film_the_final_check_stopped_is_not_tried_again_and_each_problem_counts_once(film, monkeypatch):
    """27 short clips were reported as 85 errors, after two more tries that could mend nothing."""
    from studio_app import film_qa
    real, asked = film.__call__, []
    _run()                                                                       # there is a film, from before

    def call(method, path, req):
        if path == "/api/v2_preflight":
            asked.append(1)
            return 200, {"problems": [{"kind": "clip", "shot": s, "text": "is 10 s for a 12 s shot"} for s in ("S001-01", "S001-02")], "checked": {}}
        return real(method, path, req)
    monkeypatch.setattr(autopilot_run, "dispatch", call)
    look = film_qa.check
    monkeypatch.setattr(film_qa, "check", lambda key, *a: look(key, *a) + ([{
        "id": "film:length", "level": "error", "text": "The film: too short", "expected": "24 s", "received": "20 s",
        "file": str(step_layout.project_path(film.pd) / "films" / "master_cut.mp4")}] if key == "23" else []))
    _post(action="redo", step=23)
    _wait(autopilot_run._RUNNING.get("demo") or render_jobs.list_render_jobs(1)[0]["job_id"])
    ids = [p["id"] for p in sr.load(film.pd)["23"]["not_made"]]
    assert len(asked) == 1 and len(ids) == len(set(ids)) and sum(i.startswith("final:") for i in ids) == 2
