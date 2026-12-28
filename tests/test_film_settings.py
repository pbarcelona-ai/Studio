"""Every setting of a film in its .pstudio file (scripts/film_settings.py): defaults, who set it, and that a change reaches
every step file that keeps a copy, whoever writes it."""
import json
import os

import pytest

import film_settings as fs
import layout
import production
import project_manager
import step_layout
import step_lock
from studio_app import autopilot_run, early_prompt_audit, handler  # noqa: F401  (handler registers the routes)
from studio_app.api import Request, dispatch


@pytest.fixture
def film(tmp_path, monkeypatch):
    monkeypatch.setattr(layout, "PROJECTS", tmp_path)
    monkeypatch.setattr(layout, "BOOKS", tmp_path)
    project_manager.new_project("Kite", books_root=tmp_path, books_lib=tmp_path / "lib")
    pd = layout.project_dir("kite", "book")
    assert str(pd).startswith(str(tmp_path))
    return pd


def post(path, **body):
    code, out = dispatch("POST", path, Request(body={"project": "kite", **body}))
    assert code == 200, out
    return out


def store(pd):
    return json.loads(fs.store_file(pd).read_text(encoding="utf-8"))


def step_file(pd, name):
    return json.loads(step_layout.project_path(pd).joinpath(*name.split("/")).read_text(encoding="utf-8"))


def test_new_film_has_every_default(film):
    got = fs.settle(film)
    assert set(fs.BY_KEY) <= set(got)
    assert {e["set_by"] for e in got.values()} == {"default"}
    assert got["film.length_minutes"]["value"] == got["film.length_minutes"]["default"] == 10


# every setting that has a copy: changed through the store, it reads back the same from each step file
VALUES = {"number": 3, "integer": 7, "bool": None, "text": "claymation", "json": {"enabled": True}}


@pytest.mark.parametrize("key", [s.key for s in fs.SETTINGS])
def test_a_change_reaches_every_copy_and_back(film, key):
    s = fs.setting(key)
    for name in ("autopilot_settings.json", "voice_cast.json", "adaptation/adaptation.json"):      # files the steps make
        f = step_layout.project_path(film).joinpath(*name.split("/"))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"lengthMin": 5, "runtime_minutes": 5}), encoding="utf-8")
    fs.settle(film)
    v = {"bool": not s.default, "choice": next((c for c, _n in s.choices if c != s.default), None)}.get(s.kind, VALUES.get(s.kind))
    v = {"mix.loudness": -9, "make_film.redos": 1}.get(key, v)
    fs.put(film, key, v)
    assert store(film)["settings"][key]["value"] == v and store(film)["settings"][key]["set_by"] == "user"
    files = fs._Files(fs._root(film))
    for pl in s.places:
        if pl.file == "film_format.json" and pl.path == ("aspect",):
            continue                                              # blank: each video model its own shape
        assert files.get(s, pl) == v, pl
    assert fs.settle(film)[key]["value"] == v                     # and nothing turns it back


def test_length_set_in_step_6_is_the_same_everywhere(film):
    post("/api/v2_autopilot_settings", cfg={"lengthMin": 2, "look": "pixar_3d"})
    post("/api/v2_scope_save", target_minutes=0.5)
    assert production.load(film)["target_minutes"] == 0.5
    assert step_file(film, "global_params.json")["target_minutes"] == 0.5
    assert autopilot_run.load_settings("kite")["lengthMin"] == 0.5
    e = store(film)["settings"]["film.length_minutes"]
    assert (e["value"], e["set_by"], e["default"]) == (0.5, "user", 10)


def test_audit_cannot_change_the_users_length_and_says_so(film):
    post("/api/v2_scope_save", target_minutes=0.5)
    code, out = dispatch("POST", "/api/v2_early_audit_resolve", Request(body={
        "project": "kite", "step": 6, "field": "target_minutes", "replacement_text": "1", "auto": True}))
    assert "you set it to 0.5" in json.dumps(out)
    assert production.load(film)["target_minutes"] == 0.5
    with fs.acting("audit"):                                     # nor by writing the step file itself
        production.save(film, {**production.load(film), "target_minutes": 1.0})
    assert production.load(film)["target_minutes"] == 0.5
    assert step_file(film, "production.json")["target_minutes"] == 0.5


def test_the_user_may_take_the_audits_suggestion(film):
    post("/api/v2_scope_save", target_minutes=0.5)
    post("/api/v2_early_audit_resolve", step=6, field="target_minutes", replacement_text="1")
    assert production.load(film)["target_minutes"] == 1


def test_audit_may_change_a_default(film):
    with fs.acting("audit"):
        production.save(film, {**production.load(film), "target_minutes": 4})
    assert store(film)["settings"]["film.length_minutes"]["set_by"] == "audit"
    assert step_file(film, "production.json")["target_minutes"] == 4


def test_make_full_film_keeps_what_the_user_set(film):
    post("/api/v2_scope_save", target_minutes=8)
    with step_lock.automatic():
        post("/api/global_params", look="claymation", target_minutes=3)
    assert production.load(film)["target_minutes"] == 8
    assert store(film)["settings"]["style.look"] | {"at": ""} == {
        "value": "claymation", "default": "live_action", "set_by": "autopilot", "step": 2, "at": ""}


def test_audit_fix_of_the_mix_leaves_the_users_level(film):
    from studio_app import step_standards
    post("/api/v2_postprod_save", mix={"lufs": -30, "dialogue_db": 0, "score_db": -6})
    step_standards.audit(film, "kite", 22, auto_apply=True)
    assert step_file(film, "postprod_v2.json")["mix"]["lufs"] == -30


def test_words_of_the_look_can_be_added_to_but_the_users_cannot(film):
    post("/api/global_params", look="pixar_3d", positives="soft", negatives="blurry", words_from="look")
    early_prompt_audit.audit_step(film, "kite", 2, use_llm=False)
    assert "blurry" in fs.value(film, "style.words_avoid") and fs.value(film, "style.words_avoid") != "blurry"
    post("/api/global_params", positives="soft", negatives="my own words")
    early_prompt_audit.audit_step(film, "kite", 2, use_llm=False)
    assert fs.value(film, "style.words_avoid") == "my own words"


def test_typed_into_the_pstudio_file(film):
    fs.settle(film)
    f = fs.store_file(film)
    d = store(film)
    d["settings"]["film.length_minutes"]["value"] = 6
    d["settings"]["export.captions"]["value"] = True
    f.write_text(json.dumps(d), encoding="utf-8")
    code, out = dispatch("GET", "/api/global_params", Request(query={"project": ["kite"]}))
    assert code == 200 and production.load(film)["target_minutes"] == 6
    got = store(film)["settings"]
    assert got["film.length_minutes"]["set_by"] == got["export.captions"]["set_by"] == "user"


def test_a_bad_value_typed_in_is_not_used(film):
    post("/api/v2_scope_save", target_minutes=8)
    d = store(film)
    d["settings"]["film.length_minutes"]["value"] = "long"
    fs.store_file(film).write_text(json.dumps(d), encoding="utf-8")
    assert fs.settle(film)["film.length_minutes"]["value"] == 8


def test_unreadable_pstudio_is_never_written_over(film):
    f = fs.store_file(film)
    f.write_text("{ broken", encoding="utf-8")
    fs.settle(film)
    assert f.read_text(encoding="utf-8") == "{ broken"
    with pytest.raises(fs.SettingError):
        fs.put(film, "film.length_minutes", 3)
    with pytest.raises(project_manager.ProjectError):
        project_manager.save_project("kite", books_root=film.parent, books_lib=film.parent / "lib")
    assert f.read_text(encoding="utf-8") == "{ broken"


def old_film(film, **copies):
    """A film from before the settings file: its .pstudio has only the name."""
    d = store(film)
    for k in ("settings", "settings_mark", "settings_conflicts"):
        d.pop(k, None)
    fs.store_file(film).write_text(json.dumps(d), encoding="utf-8")
    for name, part in copies.items():
        f = step_layout.project_path(film) / f"{name}.json"
        cur = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        f.write_text(json.dumps({**cur, **part}), encoding="utf-8")


def test_old_film_is_moved_over_with_a_backup(film):
    old_film(film, production={"target_minutes": 8}, global_params={"target_minutes": 8, "look": "claymation"},
             step_models={"18": "flux2-klein-9b", "8audit": "x"})
    got = fs.settle(film)
    assert (got["film.length_minutes"]["value"], got["film.length_minutes"]["set_by"]) == (8, "user")
    assert got["models.18"]["value"] == "flux2-klein-9b" and got["models.8audit"]["step"] == 8
    kept = json.loads((film.parent / "kite" / "settings_backup" / "production.json").read_text(encoding="utf-8"))
    assert kept["target_minutes"] == 8
    assert "settings_conflicts" not in store(film)


def test_copies_that_disagree_are_asked_about(film):
    old_film(film, production={"target_minutes": 1}, global_params={"target_minutes": 0.5})
    fs.settle(film)
    fs.settle(film)                                              # asked until it is answered, and nothing is changed
    row = next(r for r in fs.view(film)["settings"] if r["key"] == "film.length_minutes")
    assert {c["value"] for c in row["conflict"]} == {1, 0.5}
    assert step_file(film, "global_params.json")["target_minutes"] == 0.5
    post("/api/film_settings", key="film.length_minutes", value=0.5)
    assert production.load(film)["target_minutes"] == 0.5
    assert "settings_conflicts" not in store(film)


def test_saving_the_project_and_save_as_keep_the_settings(film):
    post("/api/v2_scope_save", target_minutes=8)
    root, lib = film.parent, film.parent / "lib"
    project_manager.save_project("kite", books_root=root, books_lib=lib)
    assert store(film)["settings"]["film.length_minutes"]["value"] == 8
    project_manager.save_project_as("kite", "Second", books_root=root, books_lib=lib)
    second = store(root / "second")
    assert second["slug"] == "second" and second["settings"]["film.length_minutes"]["set_by"] == "user"


def test_undo_brings_the_setting_back(film):
    root, lib = film.parent, film.parent / "lib"
    post("/api/v2_scope_save", target_minutes=8)
    project_manager.save_project("kite", books_root=root, books_lib=lib)
    post("/api/v2_scope_save", target_minutes=3)
    project_manager.save_project("kite", books_root=root, books_lib=lib)
    project_manager.undo_project("kite", books_root=root)
    assert store(film)["settings"]["film.length_minutes"]["value"] == 8


def test_a_branch_has_the_settings_of_its_moment(film):
    import history
    post("/api/v2_scope_save", target_minutes=8)
    m = history.create(film, "eight minutes", "test")
    post("/api/v2_scope_save", target_minutes=3)
    new = history.branch(film, m["id"], "kite_b")
    assert fs.value(new, "film.length_minutes") == 8 and fs.value(film, "film.length_minutes") == 3


def test_the_window_in_the_page(film):
    import shutil
    import subprocess
    from pathlib import Path
    js = Path(__file__).parent / "js"
    if not shutil.which("node") or not (js / "node_modules" / "jsdom").is_dir():
        pytest.skip("node or jsdom is not installed")
    view = json.dumps(dispatch("GET", "/api/film_settings", Request(query={"project": ["kite"]}))[1])
    r = subprocess.run(["node", "filmsettings.js"], input=view, cwd=js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.stdout.strip(), r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["open"] and out["rows"] == len(json.loads(view)["settings"]) and out["unlabelled"] == []
    assert out["sent"] == [{"project": "kite", "key": "film.length_minutes", "value": 6}, {"project": "kite", "key": "export.captions", "value": True},
                           {"project": "kite", "key": "film.length_minutes", "reset": True}]
    assert out["badSent"] == 0 and out["pick"] == {"project": "kite", "key": "film.length_minutes", "value": 0.5}
    assert out["reloaded"] == 1 and not out["openAfter"] and out["wentTo"] == "6"


def test_window_route_checks_and_resets(film):
    out = post("/api/film_settings", key="film.aspect", value="9:16")
    assert next(r for r in out["settings"] if r["key"] == "film.aspect")["set_by"] == "user"
    assert autopilot_run._aspect("kite") == "9:16"
    for body in ({"key": "film.aspect", "value": "7:3"}, {"key": "film.length_minutes", "value": 0}, {"key": "nope", "value": 1},
                 {"key": "film.length_minutes", "value": True}, {"key": "film.length_minutes"}):
        assert dispatch("POST", "/api/film_settings", Request(body={"project": "kite", **body}))[0] == 400
    out = post("/api/film_settings", key="film.aspect", reset=True)
    e = next(r for r in out["settings"] if r["key"] == "film.aspect")
    assert (e["value"], e["set_by"]) == ("16:9", "default")
    assert dispatch("GET", "/api/film_settings", Request(query={"project": ["../x"]}))[0] == 400


def test_auto_in_the_make_film_window_gives_the_length_back(film):
    post("/api/v2_autopilot_settings", cfg={"lengthMin": "8"})
    assert fs.set_by(film, "film.length_minutes") == "user"
    post("/api/v2_autopilot_settings", cfg={"lengthMin": "0"})
    assert fs.may_change(film, "film.length_minutes", "autopilot")


def test_mix_and_captions_of_the_film_are_used_when_none_are_sent(film, monkeypatch):
    from studio_app import routes_post
    post("/api/film_settings", key="mix.music_db", value=-20)
    post("/api/film_settings", key="mix.loudness", value=-18)
    post("/api/film_settings", key="export.captions", value=True)
    seen = {}
    wav = step_layout.project_path(film) / "audio" / "score" / "score_master.wav"
    wav.parent.mkdir(parents=True, exist_ok=True)
    wav.write_bytes(b"x" * 200)
    monkeypatch.setattr(routes_post, "_mix_stems_to_wav", lambda pd, d, o, **kw: seen.update(kw) or 0)
    with step_lock.automatic():
        post("/api/v2_audio_mix_render")
    assert seen["score_db"] == -20 and fs.value(film, "mix.loudness") == -18
    body = {}
    routes_post._export_settings(film, body)
    assert body["burn_captions"] is True and body["crossfade"] == 0


def test_folder_that_is_no_project_is_left_alone(tmp_path):
    (tmp_path / "production.json").write_text("{}", encoding="utf-8")
    assert fs.settle(tmp_path) == {} and os.listdir(tmp_path) == ["production.json"]


def test_make_full_film_uses_what_was_set_in_steps_17_and_20(film, monkeypatch):
    calls = []
    monkeypatch.setattr(autopilot_run, "_call", lambda m, p, b=None: calls.append((p, b)) or {})
    monkeypatch.setattr(autopilot_run, "_stage", lambda *a: None)
    monkeypatch.setattr(autopilot_run, "_say", lambda *a: None)
    autopilot_run._finish_clips("kite")
    assert calls == [] and autopilot_run._yours("kite", "polish.lipsync") is None            # nothing set: as before
    assert autopilot_run._with_step17_music("kite", {}) == {}
    assert autopilot_run.pick_engines("kite", {"scoreMood": "sad"}, picks={}, ready=lambda e: True)["score"] == autopilot_run.DEFAULT_ENGINES["score"]
    for key, v in (("polish.upscale_size", "4k"), ("polish.deflicker", True), ("polish.lipsync", "off"), ("sound.music_mood", "wonder"),
                   ("sound.music_model", "musicgen")):
        fs.put(film, key, v)
    autopilot_run._finish_clips("kite")
    assert calls == [("/api/v2_upscale_run", {"project": "kite", "engine": "none", "target": "4k", "deflicker": True})]
    assert autopilot_run._yours("kite", "polish.lipsync") == "off"
    cfg = autopilot_run._with_step17_music("kite", {"scoreMood": ""})
    assert cfg == {"scoreMood": "wonder"} and autopilot_run._with_step17_music("kite", {"scoreMood": "sad"}) == {"scoreMood": "sad"}
    assert autopilot_run.pick_engines("kite", cfg, picks={}, ready=lambda e: True)["score"] == "musicgen"


def test_another_look_in_the_make_film_window_brings_its_own_words(film):
    post("/api/global_params", look="pixar_3d", positives="soft", negatives="mine")
    post("/api/v2_autopilot_settings", cfg={"look": "pixar_3d"})
    assert fs.set_by(film, "style.words_avoid") == "user"                    # the same look: the user's words stay
    post("/api/v2_autopilot_settings", cfg={"look": "claymation"})
    with step_lock.automatic():
        post("/api/global_params", look="claymation", positives="clay", negatives="smooth", words_from="look")
    assert (fs.value(film, "style.look"), fs.value(film, "style.words_use"), fs.value(film, "style.words_avoid")) == ("claymation", "clay", "smooth")
