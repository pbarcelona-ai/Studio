"""Real-world sizes of the screenplay's characters, props and places (scripts/item_sizes.py): read, sized, checked."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import item_sizes as z  # noqa: E402


@pytest.fixture(autouse=True)
def _no_web(monkeypatch):
    monkeypatch.setenv("STUDIO_SIZE_LOOKUP", "0")
    z._REFUSED.clear()


def _project(tmp_path: Path) -> Path:
    sp = tmp_path / "screenplay"
    sp.mkdir()
    scenes = {
        "S001": {"heading": "INT. LIVING ROOM - DAY", "elements": [
            {"type": "action", "text": "SAM, a five-year-old boy, climbs into a cardboard box. REX, a large dog, watches. "
                                       "MAX, a plastic action figure 12 cm tall, lies on the rug."},
            {"type": "dialogue", "character": "SAM", "text": "Blast off!"}]},
        "S002": {"heading": "INT. KITCHEN - NIGHT", "elements": [
            {"type": "dialogue", "character": "MOM", "text": "Dinner, Sam."}]},
    }
    for sid, sc in scenes.items():
        (sp / f"scene-{sid}.json").write_text(json.dumps(sc), encoding="utf-8")
    return tmp_path


ITEMS = [
    {"name": "SAM", "kind": "person", "what": "a boy", "stated": "a five-year-old boy", "inside": ["the box"], "scenes": ["S001"]},
    {"name": "REX", "kind": "animal", "what": "a large dog", "stated": "", "inside": [], "scenes": ["S001"]},
    {"name": "MAX", "kind": "toy", "what": "a plastic action figure", "stated": "12 cm tall", "inside": [], "scenes": ["S001"]},
    {"name": "the box", "kind": "prop", "what": "a cardboard box", "stated": "", "inside": [], "scenes": ["S001"]},
    {"name": "LIVING ROOM", "kind": "place", "what": "a living room with tall windows", "stated": "", "inside": [], "scenes": ["S001"]},
]


def _fake_ask(sizes: dict[str, tuple[float, float, float]]):
    def ask(prompt: str, validate) -> dict:
        if "list every character" in prompt:
            d = {"items": [dict(x) for x in ITEMS]}
        else:
            d = {"sizes": [{"name": n, "w": w, "d": dd, "h": h} for n, (w, dd, h) in sizes.items() if f"- {n}:" in prompt]}
        validate(d)
        return d
    return ask


# ---- reading sizes from words --------------------------------------------------------------------------------------

def test_lengths_reads_units_axes_and_ranges():
    assert z.lengths("about 12 cm tall") == {"h": 0.12}
    assert z.lengths("84-108 inches wide")["w"] == pytest.approx(2.4384)
    assert z.lengths("stands 56-57 cm tall at the shoulder")["h"] == pytest.approx(0.565)
    assert z.lengths("six feet long")["d"] == pytest.approx(1.8288)
    assert z.lengths("no size here") == {}


def test_a_childs_age_gives_a_height():
    assert z.age_height("a five-year-old boy") == pytest.approx(1.10)
    assert z.age_height("Sam, 8 years old") == pytest.approx(1.28)
    assert z.age_height("a boy") == 0.0


def test_the_table_reads_the_head_noun():
    # the noun is the last word of the head; what it has or where it is does not count
    assert z.head("a modest living room with tall windows") == "a modest living room"
    assert "room" in z.typical_row("a modest living room with tall windows", "place")[0]
    assert "bridge" in z.typical_row("a starship bridge", "place")[0]
    assert z.typical_row("a kitchen knife", "prop")[0] == "knife"         # a knife, not a kitchen
    assert z.typical_row("a kitchen gadget", "prop") is None             # the noun is not in the table
    assert "doll" in z.typical_row("a floppy rag doll with red yarn hair", "toy")[0]
    assert z.typical_row("a plastic spaceship", "toy") is None           # a toy is matched only to a toy row
    assert z.typical("a plastic spaceship", "toy")[2] < 0.5              # ... and is toy-sized


def test_only_generic_words_go_to_the_web():
    q = z._query({"name": "REX", "kind": "animal", "what": "Rex, a large black dog with a shiny coat"}, ["REX", "Rex"])
    assert q == "large dog"
    assert z._query({"name": "MAX", "kind": "toy", "what": "a plastic spaceship in silver and blue"}, ["MAX"]) == "toy spaceship"
    assert z._query({"name": "Saturn", "kind": "celestial", "what": "a golden planet"}, ["Saturn"]) == "Saturn"
    assert len(z._query({"name": "X", "kind": "prop", "what": "a very old and quite big heavy iron garden gate"}, []).split()) <= 4


def test_one_web_number_proves_nothing():
    assert z._agreed([0.56, 0.57, 0.58, 0.60]) == pytest.approx(0.575)
    assert z._agreed([0.25, 2.06]) == 0.0                                # too few
    assert z._agreed([0.1, 0.5, 2.0, 9.0]) == 0.0                        # they do not agree


# ---- sizing --------------------------------------------------------------------------------------------------------

def test_the_scripts_words_decide():
    it = z.size_item(dict(ITEMS[2]), {"w": 0.3, "d": 0.3, "h": 1.8})
    assert it["source"] == "script" and it["size"]["h"] == pytest.approx(0.12)
    boy = z.size_item(dict(ITEMS[0]), None)
    assert boy["source"] == "script" and boy["size"]["h"] == pytest.approx(1.10)


def test_the_webs_numbers_when_there_is_no_estimate():
    it = z.size_item({**ITEMS[1], "reference": {"dims": {"h": 0.57}}}, None)
    assert it["source"] == "reference" and it["size"]["h"] == pytest.approx(0.57)
    assert it["size"]["d"] > it["size"]["h"]                             # a dog in the table's proportions


# ---- the checks ----------------------------------------------------------------------------------------------------

def test_an_estimate_far_from_the_web_is_set_to_it():
    it = z.size_item({**ITEMS[1], "reference": {"dims": {"h": 0.57}, "url": "u"}}, {"w": 0.3, "d": 0.9, "h": 1.8})
    f = z.check([it])
    assert it["size"]["h"] == pytest.approx(0.57) and f[0]["fixed"]


def test_a_size_the_script_states_is_kept_and_noted():
    giant = {"name": "REX", "kind": "animal", "what": "a dog", "stated": "four metres tall", "inside": [], "scenes": [],
             "reference": {"dims": {"h": 0.57}, "url": "u"}}
    it = z.size_item(giant, None)
    f = z.check([it])
    assert it["size"]["h"] == pytest.approx(4.0)
    assert f and f[0]["severity"] == "note" and not f[0]["fixed"]


def test_an_odd_dimension_is_set_from_the_tables_proportions():
    rug = z.size_item({"name": "the rug", "kind": "prop", "what": "a faded rug", "stated": "", "inside": [], "scenes": []},
                      {"w": 2.0, "d": 3.0, "h": 1.7})
    z.check([rug])
    assert rug["size"]["h"] < 0.1


def test_what_a_figure_gets_into_holds_it():
    boy = z.size_item(dict(ITEMS[0]), None)
    box = z.size_item(dict(ITEMS[3]), {"w": 0.4, "d": 0.3, "h": 0.3})
    f = z.check([boy, box])
    assert max(box["size"].values()) >= 0.6 * 1.10 - 1e-6
    assert any(x["item"] == "the box" and x["fixed"] for x in f)


def test_a_place_holds_its_figures():
    room = z.size_item(dict(ITEMS[4]), {"w": 1.2, "d": 0.1, "h": 1.2})
    boy = z.size_item(dict(ITEMS[0]), None)
    z.check([room, boy])
    assert room["size"]["h"] >= 1.1 * 1.10 - 1e-6


def test_a_missing_size_is_an_error():
    f = z.check([{"name": "X", "kind": "prop", "size": {"w": 0, "d": 0.1, "h": 0.1}}])
    assert f[0]["severity"] == "error"


# ---- the audit -----------------------------------------------------------------------------------------------------

def test_the_audit_sizes_every_item_and_writes_the_file(tmp_path):
    pd = _project(tmp_path)
    ask = _fake_ask({"SAM": (0.3, 0.2, 1.1), "REX": (0.3, 0.9, 0.6), "MAX": (0.05, 0.03, 0.12),
                     "the box": (0.5, 0.4, 0.4), "LIVING ROOM": (5.0, 4.5, 2.5)})
    doc = z.audit(pd, ask=ask, lookup=lambda q, k: {}, web=True)
    assert (pd / z.FILE).is_file()
    by = {it["name"]: it for it in doc["items"]}
    assert set(by) == {x["name"] for x in ITEMS}
    assert all(all(v > 0 for v in it["size"].values()) for it in doc["items"])
    assert by["MAX"]["size"]["h"] == pytest.approx(0.12)
    assert max(by["the box"]["size"].values()) >= 0.66 - 1e-6           # the boy climbs in
    assert any("not checked against the web" in f["issue"] for f in doc["findings"])
    assert z.relative_heights(pd, ["SAM", "MAX", "REX"]) == {"SAM": 1.0, "MAX": pytest.approx(0.12 / 1.1, abs=1e-3),
                                                             "REX": pytest.approx(0.6 / 1.1, abs=1e-3)}


def test_without_the_writer_the_speakers_and_places_are_sized(tmp_path):
    doc = z.audit(_project(tmp_path), writer=False, web=True)
    names = {it["name"] for it in doc["items"]}
    assert {"Sam", "Mom", "Living Room", "Kitchen"} <= names
    assert all(it["size"]["h"] > 0 for it in doc["items"])


def test_a_refusing_web_search_is_not_asked_again(monkeypatch):
    monkeypatch.setenv("STUDIO_SIZE_LOOKUP", "1")
    import io
    calls = []

    def refuse(req, timeout=0):
        calls.append(req.full_url)
        return io.BytesIO(b"<html>Unfortunately, bots use DuckDuckGo too. anomaly</html>")
    monkeypatch.setattr("urllib.request.urlopen", refuse)
    monkeypatch.setattr(z.time, "sleep", lambda s: None)
    assert z._search_snippets("sofa typical dimensions") is None
    assert z._search_snippets("rug typical dimensions") is None
    assert len(calls) == 1 and "ddg" in z._REFUSED
    assert not any("gemini" in c or "googleapis" in c for c in calls)   # no cloud AI: a plain search only


def test_a_toy_keeps_its_own_shape():
    ship = z.size_item({"name": "MAX", "kind": "toy", "what": "a plastic spaceship toy", "stated": "", "inside": [], "scenes": []},
                       {"w": 0.2, "d": 0.3, "h": 0.1})
    z.check([ship])
    assert ship["size"] == {"w": 0.2, "d": 0.3, "h": 0.1}


def test_the_flags_give_useful_sizes_only(tmp_path):
    sized = [z.size_item({"name": n, "kind": k, "what": w, "stated": "", "inside": [], "scenes": []}, None)
             for n, k, w in (("the side table", "furniture", "a small side table"), ("Saturn", "celestial", "a golden planet"),
                             ("space", "place", "outer space"), ("the gizmo", "prop", "a strange gizmo"))]
    assert "table" in z.typical_row("a small side table", "furniture")[0] and z.typical("a small side table")[2] < 0.6
    assert z.typical_row("a strange gizmo", "prop") is None and not z._NO_SIZE.search("a strange gizmo")
    assert z._NO_SIZE.search(z.noun("outer space"))
    assert sized


def test_a_size_must_be_exact():
    assert z.hedged("about 12 cm tall") == "about"
    assert z.hedged("~12 cm") == "~"
    assert z.hedged("12-15 cm tall")
    assert z.hedged("approximately two metres long") == "approximately"
    assert z.hedged("12 cm tall") == "" and z.hedged("about to leave") == ""   # no length: nothing to flag


def test_an_inexact_size_in_the_screenplay_is_flagged(tmp_path):
    pd = _project(tmp_path)
    items = [dict(x) for x in ITEMS]
    items[2]["stated"] = "about 12 cm tall"

    def ask(prompt, validate):
        d = {"items": items}
        validate(d)
        return d
    doc = z.audit(pd, ask=ask)
    flag = next(f for f in doc["findings"] if f["item"] == "MAX")
    assert flag.get("needs") and "not exact" in flag["issue"] and "12 cm" in flag["issue"]
    assert not any("about" in f["issue"].replace('"about', "").replace("about 12", "") for f in doc["findings"])
