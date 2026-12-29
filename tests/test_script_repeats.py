"""What the first real run of stage 6 found: the story's lines were not seen in prose, the ending was told in two acts, the auditor cut words
out of sentences, clothes changed within one evening, and a counter became three metres tall."""
from __future__ import annotations

import json

import pytest

import cast_records
import item_sizes
import screenplay
import screenplay_check
import story_facts
from studio_app import early_prompt_audit as epa, film_qa
from tests.test_film_qa import change, put, sound_film  # noqa: F401

STORY = '''TOBIAS, the baker from next door, came in with a loaf.

"Still trying to wake that bird?" Tobias asked.

"My husband made it," Marta said. "It sang once."

She read "Moby Dick" by the "old" lamp. Marta looked up. "Is that you?"

"We must go," said the old Gus.

SAM: "Fetch the ball."
'''


def test_the_spoken_lines_of_a_story_are_seen_with_their_speakers():
    got = [(x["speaker"], x["text"], x.get("from")) for x in story_facts.spoken_lines(STORY)]
    assert got == [("Tobias", "Still trying to wake that bird?", "prose"), ("Marta", "My husband made it.", "prose"), ("Marta", "It sang once.", "prose"),
                   ("Marta", "Is that you?", "prose"), ("Gus", "We must go", "prose") if got[4][1] == "We must go" else ("Gus", "We must go.", "prose"),
                   ("SAM", "Fetch the ball.", None)]


@pytest.mark.parametrize(("minutes", "words", "fits"), [(0.5, 20, True), (0.5, 200, False), (0, 20, False), (90, 5000, True)])
def test_a_novel_does_not_have_to_be_spoken_whole(tmp_path, minutes, words, fits):
    put(tmp_path / "production.json", {"target_minutes": minutes})
    assert screenplay_check.prose_fits(tmp_path, [{"text": "word " * words, "from": "prose"}]) is fits
    assert screenplay_check.prose_fits(tmp_path, [{"text": "word " * words}])          # Name: "words" was always demanded


@pytest.mark.parametrize("text", ["The robin lifts from the bench,. It sings", ". Her mouth opens.", "He watches her for a beat, then."])
def test_words_cut_out_of_a_sentence_are_seen(text):
    assert screenplay.damaged(text)


@pytest.mark.parametrize("text", ["He waits, then nods.", "... and then nothing.", "\"Wait...\" he says; she waits.", "It is 3:30. She waits until then.", "Well,... no."])
def test_whole_sentences_are_left_in_peace(text):
    assert not screenplay.damaged(text)


def test_the_auditor_takes_out_whole_sentences_only():
    line = "Wings open. The robin lifts from the bench, circles the hanging lamp once. It sings."
    labels = [o["label"] for o in epa._fallback_conflict_options(line, "circles the hanging lamp once", "no lamp")]
    assert not any(x.startswith("Remove") for x in labels)
    got = epa._fallback_conflict_options("She looks. Removes her glasses. Folds them. She waits.", "Removes her glasses. Folds them.", "glasses")
    assert got[0]["replacement_text"] == "She looks. She waits."


def test_a_line_told_twice_and_other_clothes_in_the_same_evening(sound_film):  # noqa: F811
    scene = lambda who, text: {"heading": "INT. SHOP - NIGHT", "elements": [{"type": "action", "text": "MARTA waits."}, {"type": "dialogue", "character": who, "text": text}]}  # noqa: E731
    script = {"S001": scene("MARTA", "It was only hungry."), "S002": scene("MARTA", "It was only hungry!"), "S003": scene("MARTA", "Oh, no.")}
    got = list(film_qa._twice_or_damaged(script, 'x "It was only hungry," y'))
    assert len(got) == 1 and "already in S001" in got[0]["text"] and got[0]["level"] == "error"
    assert not list(film_qa._twice_or_damaged(script, "It was only hungry. Again: it was only hungry."))       # the story says it twice
    wear = lambda *o: [{"name": "Marta", "record": {"outfits": [{"scenes": s, "outfit": w} for s, w in o]}}]  # noqa: E731
    assert len(list(film_qa._clothes_change(wear(("S001", "green apron, navy skirt"), ("S002-S003", "green apron, dark trousers")), script))) == 1
    assert not list(film_qa._clothes_change(wear(("S001", "green apron, navy skirt"), ("S002", "green apron")), script))
    script["S002"]["heading"] = "INT. SHOP - DAY"
    assert not list(film_qa._clothes_change(wear(("S001", "navy skirt"), ("S002", "dark trousers"), ("S003", "dark trousers")), script))


def test_hair_says_it_is_hair():
    tok = lambda h: cast_records.compile_token({"kind": "person", "who": "a woman", "hair": h})  # noqa: E731
    assert "silver hair, twisted into a bun" in tok("silver, twisted into a bun")
    assert "thinning hair" in tok("short, grey, thinning") and tok("a silver bun, neat").count("hair") == 0 and tok("silver hair, in a bun").count("hair") == 1


def test_a_counter_stays_as_tall_as_a_counter():
    it = lambda name, what, w, d, h: {"name": name, "kind": "furniture", "what": what, "size": {"w": w, "d": d, "h": h}, "source": "estimate"}  # noqa: E731
    items = [it("counter", "a counter", 0.6, 2.0, 0.9), it("desk lamp", "a lamp that casts amber light", 0.2, 0.2, 0.5), it("hanging lamp", "a hanging lamp", 0.3, 0.3, 0.5),
             it("lamp", "a lamp", 0.4, 0.4, 0.1)]
    said = item_sizes.check(items)
    assert [x["size"] for x in items[:3]] == [{"w": 2.0, "d": 0.6, "h": 0.9}, {"w": 0.2, "d": 0.2, "h": 0.5}, {"w": 0.3, "d": 0.3, "h": 0.5}]
    assert [x["item"] for x in said] == ["lamp"] * len(said) and said


def test_each_act_is_told_what_belongs_to_the_others(tmp_path):
    import read_it_in
    asked = []
    job = read_it_in.ReadItIn.__new__(read_it_in.ReadItIn)
    job.series, job.say, job.rules = False, lambda *a: None, lambda: ""
    scene = {"heading": "INT. SHOP - NIGHT", "elements": [{"type": "action", "text": "x"}], "block": {}}
    job.ask = lambda prompt, *a: asked.append(prompt) or {"scenes": [scene]}
    acts = [{"n": 1, "name": "One", "beats": [{"name": "the attempt", "description": "nothing happens"}]}, {"n": 2, "name": "Two", "beats": [{"name": "the song", "description": "it flies"}]}]
    job.act_scenes(acts[0], 1, 2, "", {}, {}, None, 20, [acts[1]])
    assert "NOT yours" in asked[0] and "the song: it flies" in asked[0].split("NOT yours")[1]
    scenes = [{**scene, "act": 1, "elements": [{"type": "action", "text": "navy skirt"}]}, {**scene, "act": 2, "elements": [{"type": "action", "text": "the ending"}]}]
    note = {"notes": [{"scene": 0, "severity": "major", "note": "more"}]}
    job.revise(scenes, acts, note, note, 1)
    assert "the ending" in asked[1].split("SCENES BESIDE THEM")[1] and "SCENES BESIDE THEM" in asked[2]


def test_the_lost_line_is_demanded_and_put_back(sound_film):  # noqa: F811
    pd = sound_film
    f = story_facts.facts_path(pd)
    doc = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    put(f, {**doc, "lines": [{"speaker": "Tommy", "text": "Nobody wrote this line down.", "from": "prose"}]})
    change(pd / "production.json", lambda d: d.update(target_minutes=2)) if (pd / "production.json").is_file() else put(pd / "production.json", {"target_minutes": 2})
    assert [x["text"] for x in screenplay_check.missing_lines(pd)] == ["Nobody wrote this line down."]


def test_a_short_film_is_written_in_one_piece_and_a_long_one_refuses_a_line_told_again():
    import read_it_in as r
    acts = [{"n": 1, "name": "One", "purpose": "a", "share": 0.6, "beats": [{"n": 1, "name": "x"}]}, {"n": 2, "name": "Two", "purpose": "b", "share": 0.4, "beats": [{"n": 1, "name": "y"}]}]
    one = r.in_one_go(acts, 0.5)
    assert len(one) == 1 and [(b["n"], b["name"]) for b in one[0]["beats"]] == [(1, "x"), (2, "y")] and one[0]["share"] == 1
    assert r.in_one_go(acts, 10) == acts and acts[1]["beats"][0]["n"] == 1
    block = {**dict.fromkeys(r.BLOCK_KEYS, ""), "characters": [], "props": [], "seconds": 10}
    scene = lambda text: {"heading": "INT. SHOP - NIGHT", "elements": [{"type": "dialogue", "character": "MARTA", "text": text}], "block": block}  # noqa: E731
    check = r.once_only([scene("It was only hungry.")])
    check({"scenes": [scene("Come in, Tobias, come in.")]})
    with pytest.raises(ValueError, match="already spoken in another act"):
        check({"scenes": [scene("It was only hungry!")]})
    check({"scenes": [scene("It was only hungry!")]})                      # never stuck: the check of Step 8 names it


def test_an_automatic_fix_never_takes_out_what_the_story_says(tmp_path):
    put(story_facts.facts_path(tmp_path), {"characters": [{"name": "Tobias", "facts": [{"text": "white flour-dusted shirt", "quote": "a white flour-dusted shirt"}]}],
                                           "ending": {"text": "Marta laughs", "quote": "she laughed"}})
    stated = epa._stated(tmp_path)
    assert {"flour", "shirt", "laughed"} <= stated
    line = "TOBIAS, flour-dusted solid white shirt, steps in."
    assert epa._story_lost(line, "TOBIAS, copper-dusted solid white shirt, steps in.", line + "\nHe waits.", stated) == ["flour"]
    assert not epa._story_lost(line, "TOBIAS, solid white shirt, steps in.", line + "\nThe flour-dusted man waits.", stated)      # still said in the scene
    assert not epa._story_lost(line, "TOBIAS, flour-dusted white shirts, walks in slowly.", line, stated)


def test_the_writer_is_told_what_the_draft_leaves_out(tmp_path, monkeypatch):
    import read_it_in as r
    monkeypatch.setattr(story_facts, "source_text", lambda _pd: STORY)
    put(tmp_path / "production.json", {"target_minutes": 1})
    put(tmp_path / "coverage.json", {"key_events": ["Tobias arrives with bread and asks about the bird."]})
    told = [("TOBIAS", "Still trying to wake that bird?"), ("MARTA", "My husband made it. It sang once."), ("MARTA", "Is that you?"), ("GUS", "We must go."), ("SAM", "Fetch the ball.")]
    lines = [{"type": "dialogue", "character": w, "text": t} for w, t in told]
    enters = {"type": "action", "text": "TOBIAS arrives, a loaf of bread under his arm, and asks after the bird."}
    draft = [{"heading": "INT. SHOP - NIGHT", "act": 1, "elements": lines[1:]}]
    job = r.ReadItIn.__new__(r.ReadItIn)
    job.dir = job.pdir = tmp_path
    gone = job.left_out(draft)
    assert len(gone) == 2 and "Tobias arrives with bread" in gone[0] and "Still trying to wake that bird?" in gone[1]
    assert job.left_out([{**draft[0], "elements": [enters, *lines]}]) == []
    put(tmp_path / "plan.json", {"cut": [{"event": "Tobias arrives with bread", "reason": "time"}]})
    assert len(job.left_out(draft)) == 1                                   # what the plan cuts is not asked for
    (tmp_path / "plan.json").unlink()
    acts = [{"n": 1, "beats": [{"description": "Marta alone"}]}, {"n": 2, "beats": [{"description": "Tobias brings bread, asks about the bird, wakes it"}]}]
    assert [n["scene"] for n in job.gap_notes(gone, [*draft, {"act": 2}], acts)] == [[2], [2]]
    # the whole critique: a draft both readers love is still revised when it leaves something out
    job.max_rounds, job.min_score, job.say, job.rules, job.series = 1, 7, lambda *a: None, lambda: "", False
    asked = []
    block = {**dict.fromkeys(r.BLOCK_KEYS, ""), "characters": [], "props": [], "seconds": 10}

    def ask(prompt, role, step, check):
        asked.append(step)
        return {"scenes": [{"heading": "INT. SHOP - NIGHT", "elements": [enters, *lines], "block": block}]} if "revision" in step else {"score": 9, "notes": []}
    job.ask = ask
    scenes, _rounds = job.critique([{**draft[0], "block": block}], acts[:1], [])
    assert any("revision" in s for s in asked) and not job.left_out(scenes)


def test_an_option_that_changes_nothing_is_not_counted_as_mended(monkeypatch, tmp_path):
    from studio_app import autopilot_run as ar
    said, called = [], []
    monkeypatch.setattr(ar, "_say", said.append)
    monkeypatch.setattr(ar, "_call", lambda *a: called.append(a))
    monkeypatch.setattr(ar, "_project", lambda _s: tmp_path)
    monkeypatch.setattr(ar, "_pending", lambda _i: True)
    it = {"target": "S001 line 6", "field": "action", "current_text": "He waits.", "issue": "Tobias never enters"}
    rep = {"issues": [{**it, "options": [{"label": "Clarify & anchor in scene (edit below)", "replacement_text": "He waits."}]},
                      {**it, "options": [{"label": "Keep the line as written", "replacement_text": "He waits."}]},
                      {**it, "options": [{"label": "Say it", "replacement_text": "Tobias comes in."}]}]}
    assert ar._apply_recommended("demo", 8, rep) == (2, 0) and len(called) == 2
    assert any("1 finding(s) without a fix wait for you" in s for s in said)


BENCH = "A workbench under a single hanging brass lamp. Behind it, a window filled with grey daylight and slow-falling snow."


def test_a_rewrite_of_another_line_is_not_put_here():
    els = [{"type": "action", "text": BENCH}, {"type": "action", "text": "The door opens. TOBIAS, broad, forty, steps in carrying a warm loaf."}]
    wide = BENCH.replace("A workbench", "A wide, scarred workbench")
    assert epa._of_another_line(els, 1, wide)
    assert not epa._of_another_line(els, 0, wide)
    assert not epa._of_another_line(els, 1, "The door opens. TOBIAS, broad, forty, comes in with a warm loaf.")
    assert not epa._of_another_line(els, -1, wide)


def test_a_paragraph_told_twice_and_a_speaker_never_seen_are_named():
    els = [{"type": "action", "text": BENCH + " MARTA sits there."}, {"type": "action", "text": BENCH.replace("single", "small") + " MARTA sits there."},
           {"type": "dialogue", "character": "TOBIAS", "text": "You should stop."}, {"type": "dialogue", "character": "MARTA", "text": "It sang once."},
           {"type": "dialogue", "character": "GUS (V.O.)", "text": "Hello there, Marta."}]
    got = list(film_qa._twice_or_damaged({"S001": {"elements": els}}, ""))
    text = " / ".join(str(g) for g in got)
    assert len(got) == 2 and "same paragraph again" in text and "TOBIAS speaks before" in text


def test_the_storys_own_things_get_an_entry_with_the_look_the_story_gives_them(tmp_path):
    from studio_app import props_backdrops as pb
    put(story_facts.facts_path(tmp_path), {"props": [
        {"name": "copper robin", "facts": [{"text": "a red enamel breast"}, {"text": "had not moved for thirty years"}, {"text": "made of copper"}]},
        {"name": "warm loaf", "facts": [{"text": "warm loaf under his arm"}]}, {"name": "old sledge", "facts": []}]})
    assert pb.story_props(tmp_path, "The robin tilts its head. Tobias breaks the loaf.") == [("copper robin", "a red enamel breast, made of copper"), ("warm loaf", "")]
    put(tmp_path / "screenplay" / "scene-S001.json", {"scene": "S001", "heading": "INT. SHOP - NIGHT", "elements": [
        {"type": "action", "text": "The robin tilts its head beside a tiny brass key. Tobias breaks the loaf."}]})
    items = {i["name"]: i for i in pb.extract_props_and_backdrops_from_script(tmp_path, "demo")["items"]}
    assert {"Copper robin", "Warm loaf"} <= set(items) and "red enamel breast" in items["Copper robin"]["prompt"] and items["Copper robin"]["scenes"] == ["S001"]


def test_the_more_exact_words_say_what_a_lamp_is():
    assert item_sizes.thing({"name": "BRASS LAMP", "what": "a hanging lamp", "kind": "prop"}) == "a hanging lamp"
    assert item_sizes.thing({"name": "DESK LAMP", "what": "a lamp that casts amber light", "kind": "prop"}) == "DESK LAMP"


def test_a_bird_the_shot_speaks_of_is_no_stranger_in_an_empty_shot():
    from studio_app import cast_check
    bird = {"figures": [{"kind": "animal", "what": "bird", "colour": "copper", "hair": ""}]}
    assert cast_check.compare(bird, [], said="The copper robin sits centre-frame.") == []
    assert cast_check.compare(bird, [], said="An empty bench.") == ["an empty shot has 1 bird in it"]
    boy = {"figures": [{"kind": "person", "what": "boy", "colour": "", "hair": ""}]}
    assert cast_check.compare(boy, [], said="The boy is gone; only his cap lies there.")


def test_a_long_logline_does_not_stop_the_film(tmp_path, monkeypatch):
    from studio_app import step_standards
    long = {"severity": "major", "field": "logline", "issue": "The logline is 52 words in 1 sentences: the standard is 1-2 sentences."}
    monkeypatch.setattr(step_standards, "audit", lambda *a, **k: {"issues": [long, {**long, "issue": "The logline is empty."}]})
    put(tmp_path / "readin" / "coverage.json", {"logline": "x", "characters": []})
    assert [g["level"] for g in film_qa._05("demo", tmp_path, None, {})] == ["note", "error"]


def test_a_song_that_rings_is_no_ring_and_brass_is_golden():
    from studio_app import picture_qa, props_backdrops as pb
    names = lambda t: [n for n, _s in pb.extract_hero_props([("S001", t)])]  # noqa: E731
    assert names("The song rings in the air.") == [] and names("The bell rings.") in ([], ["Bell"]) and names("She holds the gold rings.") == ["Gold Ring"]
    assert picture_qa._metal_seen("Tiny brass key", "A golden key: ornate Gold, Grey") and not picture_qa._metal_seen("Tiny brass key", "a blue key")
    assert not picture_qa._metal_seen("red ball", "a golden ball")


def test_only_the_user_changes_the_films_shape_and_a_run_reads_it_when_it_draws(tmp_path, monkeypatch):
    import film_settings
    from studio_app import autopilot_run as ar
    monkeypatch.setattr(film_settings, "set_by", lambda *_a: "default")
    monkeypatch.setattr(film_settings, "value", lambda *_a: "16:9")
    assert not film_settings.may_change(tmp_path, "film.aspect", "audit") and film_settings.may_change(tmp_path, "film.aspect", "user")
    assert film_settings.may_change(tmp_path, "film.quality", "audit") and "only you change it" in film_settings.refusal(tmp_path, "film.aspect")
    f = ar._Film.__new__(ar._Film)
    f.slug, shape = "demo", ["1:1"]
    monkeypatch.setattr(ar, "_aspect", lambda _s: shape[0])
    was, shape[0] = f.aspect, "16:9"
    assert (was, f.aspect) == ("1:1", "16:9")


def test_hands_alone_do_not_tell_an_age():
    from studio_app import cast_check
    marta = [{"name": "Marta", "kind": "person", "who": "a seventy-year-old woman", "nouns": {"woman"}, "colours": set(), "hair": {"grey"}}]
    seen = lambda hair: {"figures": [{"kind": "person", "what": "child", "colour": "", "hair": hair}]}  # noqa: E731
    assert cast_check.compare(seen(""), marta, part_shot=True) == []
    assert "drawn as a child" in " ".join(cast_check.compare(seen("grey"), marta, part_shot=True))
    assert "drawn as a child" in " ".join(cast_check.compare(seen(""), marta))


def test_a_small_bird_can_be_the_robin():
    from studio_app import picture_qa as q
    assert q._small_same("Copper robin", "bird figurine (small, ceramic; pink, white; in woman's hands)")
    assert not q._small_same("Copper robin", "bird (plump, cooked; brown, red; on table)")
    assert not q._small_same("Copper robin", "pig figurine (small, ceramic)") and not q._small_same("toy kite", "bird (small, in the sky)")


def test_who_the_keyframe_shows_is_no_stranger_in_its_clip(tmp_path):
    from studio_app import cast_check
    kf = {"characters": ["Marta", "Tobias"], "cast_check": {"ran": True, "passed": True, "figures": [{"kind": "person"}, {"kind": "person"}]}}
    put(tmp_path / "keyframes" / "S002-05.render.json", kf)
    assert cast_check.with_keyframe(tmp_path, "S002-05", ["Marta"]) == ["Marta", "Tobias"]
    put(tmp_path / "keyframes" / "S002-05.render.json", {**kf, "cast_check": {**kf["cast_check"], "passed": False}})
    assert cast_check.with_keyframe(tmp_path, "S002-05", ["Marta"]) == ["Marta"] == cast_check.with_keyframe(tmp_path, "S009-01", ["Marta"])
