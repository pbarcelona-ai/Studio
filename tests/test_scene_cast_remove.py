"""Step 09 Scene-by-Scene Continuity Locks: a character can be taken out of one scene. It leaves that scene's cast in
the film plan, its lock there and the scene's shots; the continuity book and the other scenes keep it."""
from __future__ import annotations

import json

import pytest

import bookkit
from studio_app import adapt
from studio_app.common import PlanError


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    d = tmp_path / "projects" / "books" / "demo_book"
    (d / "adaptation").mkdir(parents=True)
    (d / "shots").mkdir(parents=True)
    scene = {"act": "Act 1", "chapters": [1], "seconds": 30, "clips": 6, "summary": "x"}
    (d / "adaptation" / "adaptation.json").write_text(json.dumps({
        "logline": "x", "premise": "x", "ending": "x", "clip_seconds": 5, "runtime_minutes": 1,
        "acts": [{"name": "Act 1", "purpose": "x"}],
        "scenes": [
            {**scene, "id": "S001", "title": "Kitchen", "location": "Kitchen", "characters": ["Sam", "Rex", "Mom"]},
            {**scene, "id": "S002", "title": "Yard", "location": "Yard", "characters": ["Sam", "Mom"]},
        ]}), encoding="utf-8")
    (d / "demo_book.json").write_text(json.dumps({"characters": [
        {"name": "Sam", "token": "5-year-old boy in brown t-shirt", "personality": {}},
        {"name": "Rex", "token": "big black dog", "personality": {}},
        {"name": "Mom", "token": "adult woman, black apron", "personality": {}},
    ], "locations": [{"name": "Kitchen", "token": "bright kitchen"}], "props": []}), encoding="utf-8")
    (d / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [
        {"id": "S001", "shots": [{"n": 1, "seconds": 4, "characters": ["Sam", "Mom"]},
                                 {"n": 2, "seconds": 4, "characters": ["Rex"]}]},
        {"id": "S002", "shots": [{"n": 1, "seconds": 4, "characters": ["Sam", "Mom"]}]}]}), encoding="utf-8")
    monkeypatch.setattr(bookkit, "ROOT", tmp_path)
    monkeypatch.setattr(adapt, "_book", lambda slug: d)
    monkeypatch.setattr("studio_app.config.get_character_series", lambda slug: "")
    return d


def _cast(data, sid):
    return [c["name"] for c in next(s for s in data["scenes"] if s["id"] == sid)["characters"]]


def test_a_character_is_removed_from_one_scene_only(proj):
    adapt.cast_lock_edit({"project": "demo_book", "scene": "S001", "kind": "character", "name": "Mom",
                          "token": "Mom in a raincoat"})
    res = adapt.cast_lock_edit({"project": "demo_book", "scene": "S001", "kind": "character", "name": "mom", "remove": True})
    assert sorted(res["removed"]["from"]) == ["film plan", "scene lock", "shot list"]
    assert _cast(res, "S001") == ["Sam", "Rex"]
    assert _cast(res, "S002") == ["Sam", "Mom"]                                   # other scenes keep her
    assert "Mom" in [c["name"] for c in res["all_characters"]]                   # the continuity book keeps her
    shots = json.loads((proj / "shots" / "shotlist.json").read_text(encoding="utf-8"))["scenes"]
    assert [sh["characters"] for sh in shots[0]["shots"]] == [["Sam"], ["Rex"]]
    assert shots[1]["shots"][0]["characters"] == ["Sam", "Mom"]
    lock = json.loads((proj / "cast_lock.json").read_text(encoding="utf-8")) if (proj / "cast_lock.json").is_file() else {}
    assert "S001" not in (lock.get("scenes") or {})


def test_a_character_only_in_the_lock_is_removed_too(proj):
    adapt.cast_lock_edit({"project": "demo_book", "scene": "S002", "kind": "character", "name": "Rex",
                          "token": "Rex, wet from the rain"})
    res = adapt.cast_lock_edit({"project": "demo_book", "scene": "S002", "kind": "character", "name": "Rex", "remove": True})
    assert res["removed"]["from"] == ["scene lock"]
    assert "Rex" not in _cast(res, "S002")


def test_removing_someone_not_in_the_scene_says_so(proj):
    with pytest.raises(PlanError, match="not in S002"):
        adapt.cast_lock_edit({"project": "demo_book", "scene": "S002", "kind": "character", "name": "Rex", "remove": True})
    with pytest.raises(PlanError, match="no scene"):
        adapt.cast_lock_edit({"project": "demo_book", "scene": "S099", "kind": "character", "name": "Rex", "remove": True})
    with pytest.raises(PlanError, match="only a character"):
        adapt.cast_lock_edit({"project": "demo_book", "scene": "S001", "kind": "location", "remove": True})
