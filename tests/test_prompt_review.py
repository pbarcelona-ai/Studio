"""Every step audit reviews each saved prompt: in a picture each character is shown once, nothing moves, and Step 18's
keyframes show the moment one scene ends and the next begins (scripts/studio_app/prompt_review.py)."""
from __future__ import annotations

import json

import step_layout
from studio_app import early_prompt_audit, prompt_review, step_files
from studio_app import step_numbers as S

NAMES = ["TOMMY", "JUDAH", "FOX"]


def test_one_of_each_character():
    dup = prompt_review.duplicate_characters
    assert dup("Tommy and Judah at the kitchen window, Tommy holding a red cup", NAMES) == []
    assert dup("two foxes sit by the den", NAMES) == ["two foxes"]
    assert dup("Tommy stands beside another Tommy", NAMES) == ["another Tommy"]
    assert dup("Judah, Judah and the rocket", NAMES) == ["Judah, Judah"]
    assert dup("Tommy looks at the reflection of Tommy in the glass", NAMES) == ["the reflection of Tommy"]
    assert dup("a reflection on the window glass, Tommy smiles", NAMES) == []          # not a second Tommy
    assert dup("FOX character sheet, front and side views", NAMES) == ["character sheet", "front and side views"]
    assert dup("both Tommy and Judah at the gate", NAMES) == []                         # two characters, each once


def test_no_movement_in_a_picture():
    mv = prompt_review.movement_words
    assert mv("Tommy stands still at the window, rain on the glass") == []
    assert mv("Tommy walks to the door, then turns around") == ["walks", "then", "turns around"]
    assert mv("camera slowly pans across the room") == ["slowly", "pans"]
    assert mv("daylight enters through the sliding glass door; shelves running along the wall, fading gradually") == []
    assert mv("Judah frozen mid-leap above the bowl") == []                            # a frozen pose is one moment
    assert mv("a frying pan on the stove, a tilted picture frame, bread rolls, autumn leaves, a toy dolly") == []
    assert mv("the camera pans left, then tilts up; he leaves the room") == ["camera pans", "then", "tilts up", "leaves the"]


def test_the_words_of_a_shot_list_that_move_and_those_that_do_not():
    mv = prompt_review.movement_words
    # S001 (the fox): what a shot list says over time
    assert mv("The red fox trots in from screen right and veers to rub its flank; the tuft quivers") == \
        ["trots", "veers", "quivers"]
    assert mv("The grasshopper springs with a dry click. The fox's head snaps toward it and it pounces") == \
        ["springs with", "snaps toward", "pounces"]
    # ... and what only looks like it: the builder's own line, a body part, a lip, a tone, a noun
    assert mv("No comic speed lines, motion lines or impact bursts. Long folded hind jumping legs. The overhanging "
              "lip runs across the upper third. The stone falls into Ben-Day mid-tone. A shallow dip of grass. "
              "Profile, perpendicular to the chase line. Natural fill bounces off the grass.") == []


def test_fox_and_red_fox_are_one_character(tmp_path):
    pd = step_layout.project_path(tmp_path / "p")
    (tmp_path / "p").mkdir()
    (pd / "p.json").write_text(json.dumps({"characters": [{"name": "RED FOX"}, {"name": "FOX"}, {"name": "GRASSHOPPER"}]}),
                               encoding="utf-8")
    names = prompt_review.character_names(pd, "p")
    assert names == ["GRASSHOPPER", "RED FOX"]
    assert prompt_review.duplicate_characters("two foxes by the stone", names) == ["two foxes"]
    assert prompt_review.duplicate_characters("the stone is several fox-lengths away", names) == []
    assert prompt_review.duplicate_characters("the old tuft and the white tuft side by side", names) == []


def test_still_text_keeps_one_pose_per_character():
    st = prompt_review.still_text
    names = ["RED FOX", "GRASSHOPPER"]
    assert st("The red fox trots in from screen right and veers to rub its flank along the stone.", names) == \
        "The red fox, caught trotting in from screen right."
    # a second pose of the fox would draw it twice
    out = st("The fox's head snaps toward it, then it pounces high. The fox launches upward after it.", names)
    assert out == "The fox's head, caught snapping toward it."
    # "It shakes ..." after the fox's pose is the same fox again; something that is gone is not drawn at all
    out = st("The fox lands center-frame. The grasshopper is visibly gone from the frame. It shakes out its coat.",
             names)
    assert out == "The fox, caught landing center-frame."
    # later things in a subordinate clause go; still sentences stay word for word
    assert st("The stone sits at the right edge, receding as the fox moves away. Golden grass all around.", names) \
        == "The stone sits at the right edge, receding. Golden grass all around."
    assert st("a ripple of moving grass", names) == "A ripple of grass."
    # a character of the story who is not in the shot is not named
    assert st("The fox sniffs the stone. The black panther watches from the trees.", names, absent=["BLACK PANTHER"]) \
        == "The fox, caught sniffing the stone."


def test_a_finding_carries_its_fix_and_fix_all_applies_it(tmp_path):
    pd = _project(tmp_path)
    rep = prompt_review.review(pd, "demo", S.KEYFRAMES)
    moving = next(i for i in rep["issues"] if i["field"].startswith("S001-02"))
    assert moving["needs_user_decision"] and moving["options"][0]["label"] == "Fix this prompt"
    fixed = moving["options"][0]["replacement_text"]
    assert "runs" not in fixed and prompt_review.problems(fixed, NAMES) == []
    res = prompt_review.fix_all(pd, "demo", S.KEYFRAMES, scene="S001")
    assert res["fixed"] == [moving["field"]]
    meta = json.loads((pd / "keyframes_v2.json").read_text(encoding="utf-8"))
    assert meta["prompts"]["S001-02"] == fixed and "S001-02" in meta["user_edited"]   # yours now: no rebuild
    txt = next(step_files.folder(pd, S.KEYFRAMES, "prompts").glob("S001-02*.txt"))
    assert txt.read_text(encoding="utf-8").strip() == fixed                            # file and data agree
    assert not any(i["field"].startswith("S001-02") and i.get("options") for i in res["left"])


def test_choosing_the_fix_in_the_audit_writes_the_prompt_not_the_shot_list(tmp_path):
    pd = _project(tmp_path)
    rep = prompt_review.review(pd, "demo", S.KEYFRAMES)
    it = next(i for i in rep["issues"] if i["field"].startswith("S002-01"))
    early_prompt_audit.save_step_report(pd, 14, {"issues": rep["issues"]})
    shotlist_before = (pd / "shots" / "shotlist.json").read_text(encoding="utf-8")
    res = early_prompt_audit.resolve_audit_decision(
        pd, "demo", step_num=18, target=it["target"], field=it["field"], issue_text=it["issue"],
        replacement_text=it["options"][0]["replacement_text"], option_label="Fix this prompt")
    assert res["ok"] and res["applied_file"] == "Step 18 prompt of S002-01"
    assert (pd / "shots" / "shotlist.json").read_text(encoding="utf-8") == shotlist_before
    meta = json.loads((pd / "keyframes_v2.json").read_text(encoding="utf-8"))
    assert meta["prompts"]["S002-01"] == it["options"][0]["replacement_text"]
    assert next(i for i in res["report"]["issues"] if i["issue"] == it["issue"])["fixed"]


def test_rebuilds_keep_your_prompts_and_saving_the_built_prompt_is_not_an_edit(tmp_path):
    from studio_app import keyframe_context, keyframe_store
    pd = _project(tmp_path)
    keyframe_context.sync_unlocked_prompts("demo", pd)                  # every prompt built from the shot list
    meta = keyframe_store.load(pd)
    keyframe_store.set_prompt(pd, meta, "S001-01", "Tommy at the table, my own words")
    keyframe_store.save(pd, meta, ["S001-01"])
    res = keyframe_context.sync_unlocked_prompts("demo", pd)
    after = keyframe_store.load(pd)
    assert res["skipped_user_edited"] == 1 and after["prompts"]["S001-01"] == "Tommy at the table, my own words"
    txt = next(step_files.folder(pd, S.KEYFRAMES, "prompts").glob("S001-01*.txt"))
    assert txt.read_text(encoding="utf-8").strip() == "Tommy at the table, my own words"
    built = after["prompts"]["S001-02"]
    assert prompt_review.problems(built, NAMES) == []                  # the builder makes a still prompt
    keyframe_store.set_prompt(pd, after, "S001-02", built, default=built)
    assert "S001-02" not in after["user_edited"]
    keyframe_store.set_prompt(pd, after, "S001-02", built + " Rain.", default=built)
    assert "S001-02" in after["user_edited"]


def test_render_holds_a_prompt_with_findings_until_you_choose(tmp_path, monkeypatch):
    import pytest

    from studio_app import keyframe_store, routes_post
    from studio_app.api import Request
    from studio_app.common import PlanError
    pd = _project(tmp_path)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    body = {"project": "demo", "id": "S001-02", "prompt": "Tommy at the kitchen table, then he runs to the door"}
    with pytest.raises(PlanError, match="needs fixing first"):
        routes_post._v2_keyframe_render(Request(query={}, body=dict(body)))
    # the prompt you sent is still saved (as yours), not lost
    assert keyframe_store.load(pd)["prompts"]["S001-02"] == body["prompt"]
    # fix_findings fixes it before the picture is made (the render itself is stubbed here)
    rendered = {}

    def _fake_render(prompt, out_png, **kw):
        rendered["prompt"] = prompt
        out_png.write_bytes(b"\x89PNG" + b"0" * 300)
        return "fake"
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", _fake_render)
    monkeypatch.setattr(routes_post, "_inspect_keyframe_free_first", lambda *a, **k: {"passed": True, "issues": []})
    res = routes_post._v2_keyframe_render(Request(query={}, body={**body, "fix_findings": True}))
    assert "runs" not in res["prompt"] and prompt_review.problems(res["prompt"], NAMES) == []
    assert keyframe_store.load(pd)["prompts"]["S001-02"] == res["prompt"]
    record = json.loads((pd / "keyframes" / "S001-02.render.json").read_text(encoding="utf-8"))
    assert record["prompt"] == res["prompt"] and record["rendered_with_findings"] == []


def test_a_name_inside_a_longer_name_is_another_character():
    names = ["CAPTAIN TOMMY", "PILOT BITS"]                     # TOMMY and BITS have cards of their own
    dup = prompt_review.duplicate_characters
    assert dup("TOMMY, CAPTAIN TOMMY and PILOT BITS. CAPTAIN TOMMY, TOMMY. Tommy and Captain Tommy.", names) == []
    assert dup("CAPTAIN TOMMY and CAPTAIN TOMMY", names) == ["CAPTAIN TOMMY and CAPTAIN TOMMY"]
    assert dup("Tommy and Tommy", names) == ["Tommy and Tommy"] and dup("two Tommys", names) == ["two Tommys"]


def test_names_with_a_note_are_matched_by_the_name(tmp_path):
    pd = step_layout.project_path(tmp_path / "p")
    (tmp_path / "p").mkdir()
    (pd / "p.json").write_text(json.dumps({"characters": [{"name": "Kibble (shrinking to toy)"}, {"name": "KIBBLE"},
                                                          {"name": "Mom (heard only)"}]}), encoding="utf-8")
    assert prompt_review.character_names(pd, "p") == ["KIBBLE", "Mom"]


def _project(tmp_path):
    pd = step_layout.project_path(tmp_path / "demo")
    (tmp_path / "demo").mkdir()
    (pd / "shots" / "shotlist.json").parent.mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [
        {"id": "S001", "heading": "INT. KITCHEN - DAY", "shots": [{"n": 1}, {"n": 2}]},
        {"id": "S002", "heading": "EXT. GARDEN - DAY", "shots": [{"n": 1}]}]}), encoding="utf-8")
    sp = pd / "screenplay"
    sp.mkdir(parents=True)
    (sp / "scene-S001.json").write_text(json.dumps({"heading": "INT. KITCHEN - DAY", "elements": [
        {"type": "action", "text": "TOMMY sits at the kitchen table."},
        {"type": "action", "text": "JUDAH sleeps under it."}]}), encoding="utf-8")
    (sp / "scene-S002.json").write_text(json.dumps({"heading": "EXT. GARDEN - DAY", "elements": [
        {"type": "action", "text": "TOMMY in the garden."}]}), encoding="utf-8")
    book = pd / "demo.json"
    book.write_text(json.dumps({"characters": [{"name": n} for n in NAMES]}), encoding="utf-8")
    kf = {"S001-01": "Tommy and Judah in the kitchen, Tommy seated at the table, Judah asleep below",
          "S001-02": "Tommy at the kitchen table, then he runs to the door",
          "S002-01": "two Tommys under an apple tree"}
    for sid, text in kf.items():
        step_files.save_titled_prompt(pd, S.KEYFRAMES, sid, "keyframe", text)
    return pd


def test_keyframes_are_reviewed_with_the_scene_transitions(tmp_path):
    pd = _project(tmp_path)
    rep = prompt_review.review(pd, "demo", S.KEYFRAMES)
    assert rep["prompts"] == 3
    text = [i["issue"] for i in rep["issues"]]
    assert any(t.startswith("S001-02 - keyframe: describes movement") for t in text)
    assert any(t.startswith("S002-01 - keyframe: a character is in this picture more than once") for t in text)
    assert any("S002-01 opens scene S002 but does not show where it begins" in t for t in text)
    assert any("S001-02 is the last keyframe of scene S001: JUDAH is there at its end" in t for t in text)
    assert not any(t.startswith("S001-01") for t in text)                      # one still moment, all there
    assert all(i["field"].endswith(".txt") for i in rep["issues"])


def test_every_step_audit_includes_the_prompt_review(tmp_path):
    pd = _project(tmp_path)
    rep = early_prompt_audit.audit_step(pd, "demo", S.KEYFRAMES, use_llm=False)
    assert rep["ok"] and rep["prompt_review"] == {"step": 18, "prompts": 3, "issues": len(rep["issues"])} \
        and len(rep["issues"]) >= 4
    assert "Prompt review:" in rep["summary"]
    assert early_prompt_audit.audit_step(pd, "demo", 22, use_llm=False)["prompt_review"]["prompts"] == 0
    assert not early_prompt_audit.audit_step(pd, "demo", 24, use_llm=False)["ok"]


def test_a_held_moment_with_as_she_is_not_mangled():
    """Diner test: "a tilt of her head as she delivers her line" became "caught aing she delivers her line"."""
    out = prompt_review.still_text("A very slight tilt of her head to the left as she delivers her line.", ["June"])
    assert "aing" not in out and "caught a" not in out and "delivering her line" in out


def test_a_cut_moving_adjective_leaves_no_stranded_comma():
    out = prompt_review.still_text("The crows hit the sunflower's head in a tumbling, shrieking cloud.", [])
    assert "a , " not in out and "in a shrieking cloud" in out


def test_the_claymation_look_and_rolled_sleeves_are_not_movement_and_the_look_survives_a_fix():
    """Heist short: "stop-motion" and "sleeves rolled to mid-forearm" were read as movement; the fix then deleted the
    style sentence (split at "16:9") and Koan's entry, and the keyframes came out photoreal, both men dressed alike."""
    p = ("stop-motion miniature film still photographed on a physical tabletop stage, hand-sculpted plasticine clay, "
         "WS shot, 24mm lens, 16:9 frame. Characters: Vex: VEX (30s, solid black bomber jacket); Koan: KOAN (30s, "
         "solid white henley shirt with sleeves rolled to mid-forearm). No comic speed lines, motion lines or impact "
         "bursts. Vex and Koan face each other across the case.")
    assert prompt_review.problems(p, ["Vex", "Koan"]) == []
    moving = p + " Then Vex walks to the door."
    fixed = prompt_review.fix_prompt(moving, ["Vex", "Koan"])
    assert fixed.startswith("stop-motion miniature film still") and "16:9 frame" in fixed and "henley" in fixed
    assert "walks" not in fixed


def test_a_held_pose_does_not_keep_the_next_stages_article():
    """"As Rex leaps into frame right, the camera pans right" became "As Rex, caught leaping into frame right, the.":
    the next stage went and its "the" stayed."""
    out = prompt_review.still_text("As Rex leaps into frame right, the camera pans smoothly right to follow.", ["Rex"])
    assert out == "As Rex, caught leaping into frame right."


def test_a_still_body_position_is_the_one_pose():
    """The dog "lies on the rug" in the blocking and was "caught leaping up" in the action: two dogs were drawn."""
    from studio_app import prompt_review as pr
    posed: set[str] = set()
    assert pr.still_text("Rex leaps up, barking.", ["Sam", "Rex"], posed=posed) == "Rex, caught leaping up, barking."
    assert pr.still_text("Sam kneels beside Rex; Rex lies on the rug at Sam's side.", ["Sam", "Rex"], posed=posed) \
        == "Sam kneels beside Rex."
    posed = set()                                   # the still position first: the moving one is a second pose
    pr.still_text("Sam, Rex and Max seated in the rows.", ["Sam", "Rex", "Max"], posed=posed)
    assert posed == {"sam", "rex", "max"}
    assert pr.still_text("Sam, Rex and Max sit bolt upright.", ["Sam", "Rex", "Max"], posed=posed) == ""
