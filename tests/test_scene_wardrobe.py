"""Step 11 outfits from Step 08: one row per distinct outfit, numbered by first scene, pictures follow their outfit."""
import json

import continuity_book as cb
import step_layout
from studio_app import step_home

BASE = "a rag doll, soft fabric body, doll face, solid blue sailor hat, solid white shirt"
LOCK1 = "a rag doll, red yarn hair, soft fabric body, doll face, solid blue sailor hat, solid white shirt"
LOCK2 = "a rag doll, soft fabric body, doll face, solid blue sailor hat, solid maroon shirt, solid black pants"


def _project(tmp_path):
    pd = step_layout.project_path(tmp_path / "film")
    (tmp_path / "film").mkdir()
    book = {"characters": [{"name": "BITS", "token": BASE}],
            "scene_log": [{"scene": f"S{n:03d}", "characters": ["BITS"]} for n in range(1, 11)]}
    cb.continuity_file(pd).parent.mkdir(parents=True, exist_ok=True)
    cb.continuity_file(pd).write_text(json.dumps(book), encoding="utf-8")
    lock = {f"S{n:03d}": {"characters": {"BITS": {"token": LOCK1 if n <= 2 else LOCK2}}} for n in range(1, 9)}
    (pd / "cast_lock.json").write_text(json.dumps({"scenes": lock}), encoding="utf-8")
    return pd


def test_outfits_are_grouped_by_look_and_numbered_by_first_scene(tmp_path):
    pd = _project(tmp_path)
    # the old file: a row per scene, scene 3 first (it became "outfit 1"); machine rows are rebuilt, not kept as hand edits
    old = {"bits": [{"scenes": f"S{n:03d}", "wardrobe": LOCK2, "source": "record"} for n in range(3, 9)]
                   + [{"scenes": "S001", "wardrobe": LOCK1, "source": "record"}]}
    rows = cb.scene_wardrobe(pd, None, old)["bits"]
    assert [r["scenes"] for r in rows] == ["S001-S002,S009-S010", "S003-S008"]   # 9 and 10 (no lock) wear the base look
    assert rows[0]["wardrobe"] == LOCK1                                        # the fuller text of the same outfit


def test_a_hand_outfit_wins_and_survives_the_rebuild(tmp_path):
    pd = _project(tmp_path)
    f = step_home.data_file(pd, "wardrobe_states.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"bits": [{"scenes": "S010", "location": "", "wardrobe": "a rag doll in a yellow raincoat"}]}), encoding="utf-8")
    assert cb.write_scene_wardrobe(pd)
    rows = json.loads(f.read_text(encoding="utf-8"))["bits"]
    assert [r["scenes"] for r in rows] == ["S001-S002,S009", "S003-S008", "S010"] and rows[2]["hand"] == ["S010"]
    assert not cb.write_scene_wardrobe(pd)                                     # rebuilt again: the same, nothing written
    assert json.loads(f.read_text(encoding="utf-8"))["bits"][2]["wardrobe"] == "a rag doll in a yellow raincoat"


def test_pictures_follow_their_outfit(tmp_path):
    pd = _project(tmp_path)
    f = step_home.data_file(pd, "wardrobe_states.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"bits": [{"scenes": "S003", "wardrobe": LOCK2, "source": "record"},
                                      {"scenes": "S001", "wardrobe": LOCK1, "source": "record"},
                                      {"scenes": "S004", "wardrobe": "a gold uniform", "source": "record"}]}), encoding="utf-8")
    t = pd / "assets" / "turnarounds"
    t.mkdir(parents=True)
    (t / "bits_outfit1_front.png").write_bytes(b"maroon")
    (t / "bits_outfit2_front.png").write_bytes(b"white")
    (t / "bits_outfit3_front.png").write_bytes(b"gold")
    cb.write_scene_wardrobe(pd)
    assert (t / "bits_outfit1_front.png").read_bytes() == b"white"
    assert (t / "bits_outfit2_front.png").read_bytes() == b"maroon"
    assert (t / "_old_outfits" / "bits_outfit3_front.png").read_bytes() == b"gold"   # an outfit that is gone


def test_an_outfit_edited_on_step_11_joins_the_outfit_it_now_matches(tmp_path, monkeypatch):
    """Step 08 gave scenes 9-10 a third look; typing outfit 1's look into it on Step 11 makes it part of outfit 1."""
    from studio_app import routes_post
    from studio_app.api import Request
    pd = _project(tmp_path)
    lock = json.loads((pd / "cast_lock.json").read_text(encoding="utf-8"))
    for n in (9, 10):
        lock["scenes"][f"S{n:03d}"] = {"characters": {"BITS": {"token": "a rag doll in a gold vest, soft fabric body, doll face, red boots"}}}
    (pd / "cast_lock.json").write_text(json.dumps(lock), encoding="utf-8")
    assert cb.write_scene_wardrobe(pd)
    f = step_home.data_file(pd, "wardrobe_states.json")
    assert len(json.loads(f.read_text(encoding="utf-8"))["bits"]) == 3
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": pd)
    routes_post._v2_turnaround_text_save(Request(body={"project": "film", "character": "BITS", "outfit_index": 2, "text": LOCK1}))
    rows = json.loads(f.read_text(encoding="utf-8"))["bits"]
    assert [r["scenes"] for r in rows] == ["S001-S002,S009-S010", "S003-S008"]
