"""#2: one character per person. A bracket note, a scene state or an off-screen cue of a continuity-book character is
the same person (no second cast sheet, the book's name in the shot list, found by the cast check); an off-screen cue is
not drawn; a scene lock made from an older cast description is not used; a story sentence is not a description.
A title, rank or age in front of a name ("CAPTAIN SAM") is a character of its own (2026-12-24): it gets its own sheet."""
import json

import pytest

import cast_lock
import cast_records
import character_identity
import character_tokens
import shot_list

CAST = [
    {"name": "SAM", "token": "Sam, 5-year-old boy, solid brown shirt, jeans", "voice": "child"},
    {"name": "REX", "token": "Rex, young black dog, no collar, knee-high", "voice": "child"},
    {"name": "MAX", "token": "Max, 12-inch plastic toy soldier action figure", "voice": "male"},
    {"name": "MOM", "token": "Mom, adult woman, black apron", "voice": "female"},
]


@pytest.fixture()
def demo(book):
    doc = json.loads((book / "demo.json").read_text())
    doc["characters"] = CAST
    (book / "demo.json").write_text(json.dumps(doc))
    return book


@pytest.mark.parametrize("name, who", [
    ("SAM (CAPTAIN)", "SAM"), ("MAX (SHRINKING TO TOY)", "MAX"), ("SAM - SPACESUIT", "SAM"), ("Mom", "MOM"),
    ("CAPTAIN SAM", "CAPTAIN SAM"), ("FIRST OFFICER REX", "FIRST OFFICER REX"), ("SECURITY OFFICER MAX", "SECURITY OFFICER MAX"),
    ("MOM (HEARD ONLY)", None), ("DAD (OFFSTAGE)", None), ("DAD (REFERENCED ONLY)", None), ("NARRATOR (V.O.)", None),
    ("CROWD", "CROWD"), ("DAD", "DAD"),
])
def test_every_name_of_a_person_is_that_person(name, who):
    assert character_identity.resolve_cast_name(name, [c["name"] for c in CAST]) == who


def test_a_shot_names_each_cast_member_once_and_never_an_offscreen_voice():
    names = ["SAM (CAPTAIN)", "SAM", "DAD (OFFSTAGE)", "REX", "CAPTAIN SAM"]
    assert character_identity.normalize_shot_names(names, [c["name"] for c in CAST]) == ["SAM", "REX", "CAPTAIN SAM"]


def test_the_cast_check_finds_a_bracket_note_but_not_a_title():
    assert cast_records.find(CAST, "SAM (CAPTAIN)")["name"] == "SAM"
    assert cast_records.find(CAST, "CAPTAIN SAM") is None
    assert cast_records.find(CAST, "DAD (OFFSTAGE)") is None


def test_no_second_cast_sheet_for_a_bracket_note_but_one_for_a_title(demo):
    sam = character_tokens.create_character_from_description("demo", "SAM", CAST[0]["token"], CAST[0]["token"])
    character_tokens.save_character(sam)
    for variant in ("SAM (CAPTAIN)", "DAD (OFFSTAGE)", "CAPTAIN SAM"):
        character_tokens.save_character(character_tokens.create_character_from_description("demo", variant, "x", "x"))
    files = sorted(p.name for p in character_tokens.get_series_dir("demo").glob("*.json") if p.name != "character_index.json")
    assert files == ["captain_sam.json", "sam.json"]


def test_existing_variant_sheets_are_set_aside_and_the_shot_list_renamed(demo):
    from studio_app import cast_merge
    series_dir = character_tokens.get_series_dir("demo")
    series_dir.mkdir(parents=True, exist_ok=True)
    for name, tok in (("SAM", CAST[0]["token"]), ("SAM (CAPTAIN)", "Sam in a maroon C shirt"),
                      ("CAPTAIN SAM", "Captain Sam in a maroon C shirt"),
                      ("MAX (SHRINKING)", "He pulls out MAX, an adult soldier action figure"),
                      ("DAD (OFFSTAGE)", "Never appears.")):
        (series_dir / f"{character_tokens.slugify(name)}.json").write_text(json.dumps({"name": name, "series": "demo", "visual_token": tok}))
    (demo / "shots").mkdir(exist_ok=True)
    shot_list.path(demo).write_text(json.dumps({"scenes": [{"id": "S001", "shots": [
        {"n": 1, "seconds": 4, "characters": ["SAM (CAPTAIN)", "MAX (SHRINKING)"]},
        {"n": 2, "seconds": 4, "characters": ["SAM", "DAD (OFFSTAGE)", "CAPTAIN SAM"]}]}]}))
    rep = cast_merge.run("demo", demo)
    assert {m["name"] for m in rep["moved"]} == {"SAM (CAPTAIN)", "MAX (SHRINKING)", "DAD (OFFSTAGE)"}
    assert sorted(p.name for p in series_dir.glob("*.json") if p.name != "character_index.json") == ["captain_sam.json", "sam.json"]
    assert (series_dir / "_merged" / f"{character_tokens.slugify('SAM (CAPTAIN)')}.json").is_file()   # set aside, not deleted
    shots = json.loads(shot_list.path(demo).read_text())["scenes"][0]["shots"]
    assert [s["characters"] for s in shots] == [["SAM", "MAX"], ["SAM", "CAPTAIN SAM"]]
    assert rep["shot_names_changed"] == 2
    again = cast_merge.run("demo", demo)
    assert again["moved"] == [] and again["shot_names_changed"] == 0


def test_a_story_sentence_is_not_a_description():
    ch = character_tokens.create_character_from_description("x", "MAX", "He pulls out MAX, an adult soldier action figure",
                                                             "He pulls out MAX, an adult soldier action figure")
    assert ch["visual_token"] != "He pulls out MAX, an adult soldier action figure"
    assert "adult soldier" not in json.dumps(ch)


def test_a_scene_lock_from_an_older_description_is_not_used(demo):
    cast_lock.lock_file(demo).write_text(json.dumps({"scenes": {"S001": {"characters": {
        "MOM": {"token": "Mom, woman in a solid mustard-yellow cardigan"}}}}}))
    assert "token" not in (cast_lock.load(demo).get("S001") or {}).get("characters", {}).get("MOM", {})
    assert cast_lock.stale_locks(demo) == [{"scene": "S001", "character": "MOM", "token": "Mom, woman in a solid mustard-yellow cardigan"}]
    plan = {"scenes": [{"id": "S001"}]}
    cast_lock.set_lock(demo, plan, "S001", "character", "MOM", "Mom in a raincoat")   # a lock made now, from the sheet
    assert cast_lock.load(demo)["S001"]["characters"]["MOM"]["token"] == "Mom in a raincoat"
    assert cast_lock.stale_locks(demo) == []
