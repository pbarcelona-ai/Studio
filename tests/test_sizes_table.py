"""Step 08's Sizes table (scripts/sizes_table.py): the user's sizes override the screenplay's, and every later step
reads them through item_sizes.load() / size_of()."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import item_sizes as z  # noqa: E402
import sizes_table as t  # noqa: E402


@pytest.fixture(autouse=True)
def _no_web(monkeypatch):
    monkeypatch.setenv("STUDIO_SIZE_LOOKUP", "0")


ITEMS = [
    {"name": "SAM", "kind": "person", "what": "a boy", "stated": "", "inside": ["the box"], "scenes": ["S001"]},
    {"name": "REX", "kind": "animal", "what": "a large dog", "stated": "", "inside": [], "scenes": ["S001"]},
    {"name": "the car", "kind": "vehicle", "what": "a car", "stated": "", "inside": [], "scenes": ["S001"]},
    {"name": "the box", "kind": "prop", "what": "a cardboard box", "stated": "", "inside": [], "scenes": ["S001"]},
    {"name": "the ship", "kind": "vehicle", "what": "an alien spaceship", "stated": "", "inside": [], "scenes": ["S002"]},
    {"name": "MAX", "kind": "toy", "what": "a plastic action figure", "stated": "12 cm tall", "inside": [], "scenes": ["S001"]},
]


def _project(tmp_path: Path) -> Path:
    doc = {"at": "2026-01-01T00:00:00", "items": [z.size_item(dict(i)) for i in ITEMS], "findings": [], "mode": "screenplay"}
    (tmp_path / z.FILE).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _item(doc: dict, name: str) -> dict:
    return next(i for i in doc["items"] if i["name"] == name)


# ---- typed lengths ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, metres", [
    ("1.8", 1.8), ("1.8 m", 1.8), ("180 cm", 1.8), ("5 ft 10 in", 1.778), ("5'10\"", 1.778), ("6 feet", 1.8288),
    ("12mm", 0.012), ("1,200 km", 1200000.0), ("3 mi", 4828.02), ("2 metres", 2.0), (2.5, 2.5),
])
def test_parse_length_reads_any_unit(text, metres):
    assert t.parse_length(text) == pytest.approx(metres)


@pytest.mark.parametrize("text", ["about 2 m", "~3 m", "1-2 m", "2 to 3 m", "roughly 4 ft", "5 ft 10", "banana", "0", "-2"])
def test_parse_length_takes_only_one_exact_length(text):
    with pytest.raises(ValueError):
        t.parse_length(text)


def test_parse_length_empty_means_follow_again():
    assert t.parse_length("") is None and t.parse_length("   ") is None


# ---- rows ----------------------------------------------------------------------------------------------------------

def test_a_typed_height_overrides_and_the_rest_follow_in_proportion(tmp_path):
    pd = _project(tmp_path)
    before = z.size_of(pd, "SAM")
    doc = t.set_row(pd, "SAM", {"typed": {"h": "1.5 m"}})
    sam = _item(doc, "SAM")
    assert sam["size"]["h"] == 1.5 and sam["source"] == "user"
    assert sam["typed"] == ["h"] and sam["filled"] == ["w", "d"]
    f = 1.5 / before["h"]
    assert sam["size"]["w"] == pytest.approx(before["w"] * f, abs=1e-3)
    assert z.size_of(pd, "SAM")["h"] == 1.5                      # every later step reads the user's size


def test_the_screenplay_file_is_not_rewritten(tmp_path):
    pd = _project(tmp_path)
    raw = (pd / z.FILE).read_text(encoding="utf-8")
    t.set_row(pd, "the car", {"typed": {"d": "5 m"}})
    assert (pd / z.FILE).read_text(encoding="utf-8") == raw
    assert (pd / t.USER_FILE).is_file()


def test_age_gives_a_persons_height(tmp_path):
    pd = _project(tmp_path)
    doc = t.set_row(pd, "SAM", {"age": "8"})
    assert _item(doc, "SAM")["size"]["h"] == z._CHILD[8]


def test_a_typed_height_wins_over_age(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "SAM", {"age": "8"})
    doc = t.set_row(pd, "SAM", {"typed": {"h": "1.4"}})
    assert _item(doc, "SAM")["size"]["h"] == 1.4


def test_floors_give_a_buildings_height(tmp_path):
    pd = _project(tmp_path)
    t.add_item(pd, "the tower", "place", "an office tower")
    doc = t.set_row(pd, "the tower", {"floors": "10", "typed": {"w": "30 m", "d": "30 m"}})
    tower = _item(doc, "the tower")
    assert tower["size"] == {"w": 30.0, "d": 30.0, "h": 10 * t.FLOOR_M}


def test_a_preset_gives_the_proportions(tmp_path):
    pd = _project(tmp_path)
    doc = t.set_row(pd, "the car", {"preset": "SUV", "typed": {"d": "4.8 m"}})
    car = _item(doc, "the car")
    assert car["size"] == {"w": 1.9, "d": 4.8, "h": 1.75}
    assert car["filled"] == ["w", "h"]


def test_a_planets_diameter_sets_all_three(tmp_path):
    pd = _project(tmp_path)
    t.add_item(pd, "the moon", "celestial", "a moon")
    doc = t.set_row(pd, "the moon", {"typed": {"w": "3474.8 km"}})
    assert _item(doc, "the moon")["size"] == {"w": 3474800.0, "d": 3474800.0, "h": 3474800.0}


def test_a_relative_size_follows_the_other_item(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "the car", {"typed": {"d": "4.5 m"}})
    doc = t.set_row(pd, "the ship", {"rel": {"of": "the car", "times": 40, "axis": "d", "own": "d"}})
    assert _item(doc, "the ship")["size"]["d"] == 180.0 and _item(doc, "the ship")["source"] == "relative"
    doc = t.set_row(pd, "the car", {"typed": {"d": "5 m"}})
    assert _item(doc, "the ship")["size"]["d"] == 200.0          # the car changed: the ship follows


def test_sizes_cannot_follow_each_other_in_a_circle(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "the ship", {"rel": {"of": "the car", "times": 40, "axis": "d"}})
    with pytest.raises(ValueError, match="circle"):
        t.set_row(pd, "the car", {"rel": {"of": "the ship", "times": 1, "axis": "d"}})
    with pytest.raises(ValueError):
        t.set_row(pd, "the car", {"rel": {"of": "the car", "times": 2, "axis": "d"}})


def test_reset_gives_the_screenplays_size_back(tmp_path):
    pd = _project(tmp_path)
    before = z.size_of(pd, "REX")
    t.set_row(pd, "REX", {"typed": {"h": "1 m"}})
    doc = t.reset_row(pd, "REX")
    assert _item(doc, "REX")["size"] == before
    assert _item(doc, "REX")["source"] != "user"


def test_clearing_a_typed_size_lets_it_follow_again(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "the box", {"typed": {"w": "1 m", "h": "1 m"}})
    doc = t.set_row(pd, "the box", {"typed": {"w": ""}})
    assert _item(doc, "the box")["typed"] == ["h"]


@pytest.mark.parametrize("body", [
    {"typed": {"h": "about 2 m"}}, {"typed": {"x": "2 m"}}, {"kind": "spaceship"}, {"age": "eight"}, {"floors": "0"},
    {"preset": "unicorn"}, {"rel": {"of": "nobody", "times": 2}}, {"rel": {"of": "the car", "times": "lots"}},
])
def test_set_row_refuses_what_is_not_exact_or_known(tmp_path, body):
    pd = _project(tmp_path)
    with pytest.raises(ValueError):
        t.set_row(pd, "SAM", body)


def test_an_unknown_item_is_refused(tmp_path):
    pd = _project(tmp_path)
    with pytest.raises(ValueError):
        t.set_row(pd, "nobody", {"typed": {"h": "1 m"}})


# ---- added items ---------------------------------------------------------------------------------------------------

def test_an_added_item_has_a_typical_size_and_can_be_removed(tmp_path):
    pd = _project(tmp_path)
    doc = t.add_item(pd, "the bus", "vehicle", "a school bus")
    bus = _item(doc, "the bus")
    assert bus["added"] and bus["size"] == {"w": 2.55, "d": 12.0, "h": 3.2}
    with pytest.raises(ValueError):
        t.add_item(pd, "the bus", "vehicle")
    t.set_row(pd, "the ship", {"rel": {"of": "the bus", "times": 3, "axis": "d"}})
    doc = t.remove_item(pd, "the bus")
    assert all(i["name"] != "the bus" for i in doc["items"])
    assert "rel" not in (_item(doc, "the ship")["row"] or {})
    assert doc["deleted"] == []                                # an added item is simply gone
    with pytest.raises(ValueError):
        t.restore_item(pd, "the bus")


def test_a_screenplay_item_can_be_deleted_and_brought_back(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "REX", {"typed": {"h": "0.7 m"}})
    t.set_row(pd, "the ship", {"rel": {"of": "REX", "times": 100, "axis": "h"}})
    doc = t.remove_item(pd, "REX")
    assert all(i["name"] != "REX" for i in doc["items"]) and doc["deleted"] == ["REX"]
    assert not z.size_of(pd, "REX")                           # nothing sizes or scales by it
    assert "rel" not in (_item(doc, "the ship")["row"] or {})  # nothing follows it
    assert not _item(doc, "the ship").get("row_error")
    with pytest.raises(ValueError):
        t.remove_item(pd, "REX")                               # already deleted
    doc = t.restore_item(pd, "REX")
    assert _item(doc, "REX")["size"]["h"] == 0.7 and doc["deleted"] == []   # back with the size typed for it


def test_a_deleted_item_stays_out_when_the_screenplay_is_read_again(tmp_path):
    pd = _project(tmp_path)
    t.remove_item(pd, "the box")
    sized = z._with_table(pd, [z.size_item(dict(i)) for i in ITEMS])
    assert all(i["name"] != "the box" for i in sized)
    assert not any(f["item"] == "the box" for f in z.check(sized))


def test_added_items_show_without_an_audit(tmp_path):
    t.add_item(tmp_path, "the lamp", "furniture", "a floor lamp")
    assert z.size_of(tmp_path, "the lamp")["h"] == 1.6


# ---- the checks ----------------------------------------------------------------------------------------------------

def test_the_table_reports_and_changes_nothing(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "the box", {"typed": {"w": "10 cm", "d": "10 cm", "h": "10 cm"}})
    doc = t.table(pd)
    box = _item(doc, "the box")
    assert box["size"] == {"w": 0.1, "d": 0.1, "h": 0.1}       # the user's size is kept
    assert any("SAM" in f["issue"] and f["severity"] == "error" for f in box["findings"])


def test_check_without_fix_changes_nothing():
    items = [z.size_item(dict(i)) for i in ITEMS]
    box = next(i for i in items if i["name"] == "the box")
    box["size"] = {"w": 0.1, "d": 0.1, "h": 0.1}
    snap = json.dumps(items, sort_keys=True)
    found = z.check(items, fix=False)
    assert json.dumps(items, sort_keys=True) == snap
    assert any(not f["fixed"] and "the box" in f["issue"] for f in found)


def test_the_audit_keeps_the_users_sizes(tmp_path, monkeypatch):
    pd = tmp_path
    monkeypatch.setattr(z, "items_from_script", lambda _pd, _ask: [dict(i) for i in ITEMS])
    z.audit(pd, writer=False)
    t.set_row(pd, "the box", {"typed": {"h": "2 m"}})
    doc = z.audit(pd, writer=False)                           # the screenplay is read again
    box = next(i for i in doc["items"] if i["name"] == "the box")
    assert box["size"]["h"] == 2.0 and box["source"] == "user"
    assert not any(f.get("needs") and f["item"] == "the box" for f in doc["findings"])   # not asked to write it in


def test_volume_and_main_dimension_in_the_table(tmp_path):
    pd = _project(tmp_path)
    doc = t.set_row(pd, "the car", {"typed": {"w": "2 m", "d": "5 m", "h": "1.5 m"}})
    car = _item(doc, "the car")
    assert car["volume"] == 15.0 and car["main"] == ["d"]
    assert {p["label"] for p in doc["presets"]} >= {"SUV", "school bus", "adult"}


def test_a_row_that_cannot_be_used_is_said_in_the_table(tmp_path):
    pd = _project(tmp_path)
    t.set_row(pd, "the ship", {"rel": {"of": "the car", "times": 40, "axis": "d"}})
    user = t.load_user(pd)
    user["rows"]["ship"]["rel"]["of"] = "the old car"          # the screenplay was read again without it
    (pd / t.USER_FILE).write_text(json.dumps(user), encoding="utf-8")
    doc = t.table(pd)
    ship = _item(doc, "the ship")
    assert ship["source"] != "relative"
    assert any(f["severity"] == "error" and "not used" in f["issue"] for f in ship["findings"])


# ---- the route -----------------------------------------------------------------------------------------------------

def test_the_route_saves_and_refuses_with_a_message(tmp_path, monkeypatch):
    from studio_app import fidelity_routes as fr
    from studio_app.api import Request
    from studio_app.common import PlanError
    pd = _project(tmp_path)
    monkeypatch.setattr(fr, "_pd", lambda _r: pd)
    got = fr._sizes_table(Request(body={"project": "p", "action": "set", "name": "SAM", "typed": {"h": "4 ft"}}))
    assert got["status"] == "ok" and _item(got, "SAM")["size"]["h"] == pytest.approx(1.2192)
    with pytest.raises(PlanError, match="exact"):
        fr._sizes_table(Request(body={"project": "p", "action": "set", "name": "SAM", "typed": {"h": "about 4 ft"}}))
    with pytest.raises(PlanError):
        fr._sizes_table(Request(body={"project": "p", "action": "explode"}))
    assert "items" in fr._sizes_table(Request(body={"project": "p"}))


def test_reading_the_screenplay_runs_in_the_background(tmp_path, monkeypatch):
    import threading
    from studio_app import fidelity_routes as fr
    from studio_app.api import Request
    pd = _project(tmp_path)
    monkeypatch.setattr(fr, "_pd", lambda _r: pd)
    gate, ran = threading.Event(), []

    def slow_audit(p, *a, **k):
        gate.wait(5)
        ran.append(p)
        raise RuntimeError("the local writer is not running")
    monkeypatch.setattr(fr.item_sizes, "audit", slow_audit)
    fr._READING.pop("p", None)
    got = fr._sizes_table(Request(body={"project": "p", "action": "read"}))
    assert got["reading"] is True and got["items"]                # answered at once, the table as it is
    assert fr._sizes_table(Request(body={"project": "p", "action": "read"}))["reading"]   # not started twice
    gate.set()
    for _ in range(100):
        if not fr._sizes_table(Request(body={"project": "p"}))["reading"]:
            break
        threading.Event().wait(0.05)
    done = fr._sizes_table(Request(body={"project": "p"}))
    assert not done["reading"] and "not running" in done["read_error"] and len(ran) == 1
    fr._READING.pop("p", None)
