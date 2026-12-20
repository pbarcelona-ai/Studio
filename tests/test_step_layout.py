"""Every step keeps what it makes in its own folder, <project>/steps/<NN>_<step>/ (scripts/step_layout.py)."""
from __future__ import annotations

import json
from pathlib import Path

import step_layout as L


def _old_project(root: Path) -> Path:
    pd = root / "demo"
    for rel, text in {
        "project.json": "{}", "demo.json": '{"title": "Demo"}', "chapters.json": "{}", "source_text.txt": "Once.",
        "screenplay/scene-S001.json": '{"id": "S001"}', "readin/coverage.json": "{}", "readin/plan.json": "{}",
        "shots/shotlist.json": "{}", "keyframes/S001-01.png": "png", "videos/S001-01.mp4": "mp4",
        "assets/turnarounds/fox_front.png": "png", "assets/objects/ab/abc.png": "blob", "audio/dialogue/S001-01.wav": "wav",
        "audio/mix/master_mix.wav": "wav", "exports/previs_s001.blend": "blend", "global_params.json": "{}",
        "keyframes_v2.json": json.dumps({"img": "/file/demo/keyframes/S001-01.png",
                                         "abs": str(pd / "keyframes" / "S001-01.png"),
                                         "rel": "keyframes/S001-01.png", "other": "/file/demox/keyframes/x.png"}),
    }.items():
        f = pd / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return pd


def test_each_owned_path_has_its_step_folder(tmp_path):
    pd = L.project_path(tmp_path / "new")                       # a new project: everything goes to its step folder
    s = lambda p: p.relative_to(tmp_path / "new").as_posix()
    assert s(pd / "screenplay" / "scene-S001.json") == "steps/08_script/screenplay/scene-S001.json"
    assert s(pd / "keyframes_v2.json") == "steps/18_keyframes/keyframes_v2.json"
    assert s(pd / "assets" / "turnarounds" / "fox_front.png") == "steps/12_turnaround/turnarounds/fox_front.png"
    assert s(pd / "assets/turnarounds/fox_front.png") == "steps/12_turnaround/turnarounds/fox_front.png"
    assert s(pd.joinpath("readin", "coverage.json")) == "steps/05_coverage/coverage.json"
    assert s(pd / "readin" / "plan.json") == "readin/plan.json"            # the read-in's own progress stays
    assert s(pd / "new.json") == "steps/09_continuity/new.json"           # the continuity book, named after the project
    assert s(pd / "audio" / "mix" / "master_mix.wav") == "steps/22_audio_mix/mix/master_mix.wav"
    assert s(pd / "assets" / "objects") == "assets/objects"               # the project-wide picture store stays
    assert s(pd / "project.json") == "project.json"
    assert s((pd / "keyframes").parent) == "steps/18_keyframes"           # derived paths are plain paths
    assert type(pd / "keyframes") is type(Path())
    assert {step for _o, step, _n in L.OWNED} == set(range(1, 24))      # every step 1-23 owns something


def test_an_old_project_is_used_where_it_is_then_moved_and_put_back(tmp_path):
    pd = _old_project(tmp_path)
    p = L.project_path(pd)
    assert (p / "keyframes" / "S001-01.png").read_text() == "png"          # not moved yet: the old place is used
    assert (p / "screenplay").relative_to(pd).as_posix() == "screenplay"
    rep = L.migrate_project(pd)
    assert rep["files"] == 14 and rep["links_rewritten"] == 1
    on_disk = sorted(f.relative_to(pd).as_posix() for f in pd.rglob("*") if f.is_file())
    assert "steps/08_script/screenplay/scene-S001.json" in on_disk
    assert "steps/23_premiere/exports/previs_s001.blend" in on_disk and "steps/16_dialogue/dialogue/S001-01.wav" in on_disk
    assert "steps/09_continuity/demo.json" in on_disk and "steps/01_ingest/source_text.txt" in on_disk
    assert sorted(x for x in on_disk if not x.startswith("steps/")) == [
        "assets/objects/ab/abc.png", "project.json", "readin/plan.json"]
    p = L.project_path(pd)
    assert (p / "keyframes" / "S001-01.png").read_text() == "png"          # same code, new place
    kf = json.loads((p / "keyframes_v2.json").read_text(encoding="utf-8"))
    assert kf["img"] == "/file/demo/steps/18_keyframes/keyframes/S001-01.png"
    assert kf["abs"] == str(pd / "steps" / "18_keyframes" / "keyframes" / "S001-01.png")
    assert kf["rel"] == "keyframes/S001-01.png"                            # found through the mapping
    assert kf["other"] == "/file/demox/keyframes/x.png"                    # another project's link is left alone
    assert L.rel_place(pd, "keyframes/S001-01.png") == "steps/18_keyframes/keyframes/S001-01.png"
    assert [f.name for f in L.glob(pd, "keyframes/S???-??.png")] == ["S001-01.png"]
    assert L.migrate_project(pd)["files"] == 0                             # running it again changes nothing
    assert L.undo_migration(pd) == 14
    assert (pd / "keyframes" / "S001-01.png").is_file() and (pd / "readin" / "coverage.json").is_file()
    assert L.rel_old(pd, "steps/18_keyframes/keyframes/S001-01.png") == "keyframes/S001-01.png"


def test_old_and_new_links_are_served(server, project_tree, tmp_path):
    from conftest import TOKEN
    (tmp_path / "demo" / "keyframes").mkdir()
    (tmp_path / "demo" / "keyframes" / "S001-01.png").write_bytes(b"png")
    for url in ("/file/demo/keyframes/S001-01.png", "/file/demo/steps/18_keyframes/keyframes/S001-01.png"):
        assert server.request("GET", f"{url}?t={TOKEN}")[0] == 200, url    # not moved: both links work
    L.migrate_project(tmp_path / "demo")
    for url in ("/file/demo/keyframes/S001-01.png", "/file/demo/steps/18_keyframes/keyframes/S001-01.png"):
        assert server.request("GET", f"{url}?t={TOKEN}")[0] == 200, url    # moved: both links still work
    assert server.request("GET", f"/file/demo/keyframes/../../outside.png?t={TOKEN}")[0] == 404
