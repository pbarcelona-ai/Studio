"""bookkit: text helpers, JSON extraction, shot allocation, character stages, prompt composition and the language-model wrappers (subprocess faked)."""
import step_layout
import json
import subprocess
from types import SimpleNamespace

import pytest

import bookkit as bk


class TestText:
    @pytest.mark.parametrize("raw,want", [("Hello World!", "hello_world"), ("  --A/B--  ", "a_b"), ("!!!", "book"), ("x" * 100, "x" * 40)])
    def test_slugify(self, raw, want):
        assert bk.slugify(raw) == want

    def test_project_dir_rejects_bad_names(self):
        for bad in ("A", "../x", "a b", ""):
            with pytest.raises(ValueError):
                bk.project_dir(bad)

    def test_words_and_sentences(self):
        assert bk.words("a b  c") == 3
        assert bk.sentences('He said "Go." Then left. Why?') == ['He said "Go."', "Then left.", "Why?"]
        assert bk.sentences("   ") == []

    def test_verse_numbers_are_dropped(self):
        assert bk.strip_verse_numbers("1 And it was good. 2 And God saw it.") == "And it was good. And God saw it."

    def test_continuity_file_is_named_after_the_folder(self, tmp_path):
        assert bk.continuity_file(tmp_path / "demo") == tmp_path / "demo" / "steps" / "09_continuity" / "demo.json"
        (tmp_path / "old").mkdir()
        (tmp_path / "old" / "old.json").write_text("{}")                 # a project not moved yet: its file where it is
        assert bk.continuity_file(tmp_path / "old") == tmp_path / "old" / "old.json"

    def test_json_helpers(self, tmp_path):
        p = tmp_path / "a.json"
        assert bk.read_json(p, "dflt") == "dflt"
        bk.write_json(p, {"é": 1})
        assert bk.read_json(p) == {"é": 1} and "é" in p.read_text()


class TestExtractJson:
    def test_plain_fenced_and_chatty(self):
        assert bk.extract_json('{"a": 1}') == {"a": 1}
        assert bk.extract_json('```json\n{"a": {"b": 2}}\n```') == {"a": {"b": 2}}
        assert bk.extract_json('Sure! Here it is: {"a": "}"} hope that helps') == {"a": "}"}

    def test_escaped_quotes(self):
        assert bk.extract_json(r'{"a": "say \"hi\" {"}') == {"a": 'say "hi" {'}
        assert bk.extract_json(r'{"a": "6\" tall rocket", "b": "plain"}') == {"a": '6" tall rocket', "b": "plain"}
        assert bk.extract_json('Use {name} format.\n```json\n{"a": "one \\"quote"}\n```') == {"a": 'one "quote'}

    def test_no_object(self):
        with pytest.raises(ValueError, match="no JSON"):
            bk.extract_json("nothing here")

    def test_cut_off(self):
        with pytest.raises(ValueError, match="cut off"):
            bk.extract_json('{"a": [1, 2')


class TestShots:
    @pytest.mark.parametrize("w,wps,lo,hi,ov,want", [(1000, 100, 2, 12, None, 10), (50, 100, 2, 12, None, 2), (5000, 100, 2, 12, None, 12), (1000, 100, 2, 12, 7, 7), (10, 0, 1, 5, None, 5), (10, 5, 1, 5, 0, 2)])
    def test_shot_count(self, w, wps, lo, hi, ov, want):
        assert bk.shot_count(w, wps, lo, hi, ov) == want

    def test_slices_cover_the_text_in_order(self):
        text = " ".join(f"Sentence number {i} has some words." for i in range(10))
        parts = bk.slice_text(text, 3)
        assert len(parts) == 3 and " ".join(parts) == text

    def test_more_slices_than_sentences(self):
        assert len(bk.slice_text("One. Two.", 5)) == 2

    @pytest.mark.parametrize("spec,ch,want", [("5", 5, True), ("5", 6, False), ("5-12", 12, True), ("5-12", 13, False), ("5-", 999, True), (" 3 - 4 ", 4, True),
                                              ("x", 1, False), ("", 1, False), (None, 1, False), ("5", None, False)])
    def test_chapter_in(self, spec, ch, want):
        assert bk.chapter_in(spec, ch) is want


class TestCharacters:
    char = {"name": "Eve", "token": "young woman", "stages": [{"chapters": "5-", "token": "old woman"}, {"chapters": "bad", "token": "x"}, "junk", {"chapters": "1", "token": " "}]}

    def test_stage_applies_to_realistic_looks_only(self):
        assert bk.character_token(self.char, 6) == "old woman"
        assert bk.character_token(self.char, 2) == "young woman"
        assert bk.character_token(self.char, 6, "live_action") == "old woman"
        assert bk.character_token(self.char, 6, "anime") == "young woman" and bk.stage_for(self.char, 6, "anime") is None
        assert bk.character_token({"name": "x"}, 1) == ""

    def test_negative_prompt(self):
        assert bk.shot_negative() == bk.VIDEO_NEGATIVE
        assert bk.shot_negative(" gore, ").startswith("gore, ")


class TestComposePrompt:
    cont = {"visual_style": "oil painting.", "characters": [{"name": "Eve", "token": "Eve: a woman in red"}, {"name": "Adam", "token": "a tall man"}],
            "locations": [{"name": "Garden", "token": "a lush garden"}]}

    def test_all_parts_in_order(self):
        out = bk.compose_prompt("She walks.", ["eve", "Adam", "ghost"], self.cont, location="garden", global_positives="cinematic")
        assert out.startswith("She walks, EVE: ") and out.index("cinematic") > out.index("SETTING")          # the shot first, style words after the people and place
        assert "EVE: a woman in red" in out and "ADAM: a tall man" in out and "SETTING: a lush garden" in out and "oil painting" in out
        assert out.count("EVE:") == 1 and "Eve: Eve" not in out and "ghost" not in out.lower()

    def test_respects_the_limit_dropping_location_then_characters(self):
        for limit in (300, 120, 60, 30):
            out = bk.compose_prompt("She walks through a very long and winding story.", ["Eve", "Adam"], self.cont, limit=limit, location="Garden")
            assert len(out) <= limit
        short = bk.compose_prompt("She walks.", ["Eve", "Adam"], self.cont, limit=80, location="Garden")
        assert "SETTING" not in short or "ADAM" in short


class TestEstimates:
    def test_a_clip_is_never_shorter_than_the_minimum(self):
        assert bk.estimate_seconds("") == bk.CLIP_SECONDS and bk.estimate_seconds(None) == bk.CLIP_SECONDS
        assert bk.estimate_seconds("word " * 100) > bk.CLIP_SECONDS

    def test_group_chapters_ends_on_chapter_ends(self):
        chs = [{"label": str(i), "rows": (i, i), "seconds": 60.0} for i in range(1, 11)]
        movies = bk.group_chapters(chs, 180)
        assert [c["label"] for m in movies for c in m] == [str(i) for i in range(1, 11)]       # nothing lost or repeated
        assert [[c["label"] for c in m] for m in movies] == [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9", "10"]]     # the short tail joins the last movie

    def test_single_movie_and_empty(self):
        assert bk.group_chapters([], 600) == []
        assert len(bk.group_chapters([{"label": "1", "rows": (1, 1), "seconds": 30.0}], 600)) == 1

    def test_cost_note(self, monkeypatch):
        monkeypatch.setitem(bk.COST, "usd", 0.0)
        assert bk.cost_note() == ""
        monkeypatch.setitem(bk.COST, "usd", 0.05)
        assert bk.cost_note() == ", $0.05 at list price"


class TestHfJson:
    def test_retries_once_with_the_error(self):
        replies = iter(["not json", '{"ok": true}'])
        seen = []

        def chat(msgs, model):
            seen.append(msgs)
            return next(replies)
        assert bk.hf_json([{"role": "user", "content": "q"}], chat=chat) == {"ok": True}
        assert "rejected" in seen[1][-1]["content"] and len(seen[1]) == 3

    def test_gives_up(self):
        with pytest.raises(RuntimeError, match="usable JSON"):
            bk.hf_json([{"role": "user", "content": "q"}], chat=lambda m, mo: "nope")

    def test_validation_failure_is_retried(self):
        replies = iter(['{"a": 1}', '{"a": 2}'])

        def check(d):
            if d["a"] != 2:
                raise ValueError("must be 2")
        assert bk.hf_json([], validate=check, chat=lambda m, mo: next(replies)) == {"a": 2}


class FakeRun:
    """Stands in for subprocess.run for the claude and codex CLIs."""

    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def cli(result="", code=0, cost=0.01, is_error=False, err=""):
    return SimpleNamespace(returncode=code, stdout=json.dumps({"result": result, "total_cost_usd": cost, "is_error": is_error}), stderr=err)


class TestLlmJson:
    @pytest.fixture(autouse=True)
    def have_cli(self, monkeypatch):
        monkeypatch.setattr(bk.shutil, "which", lambda name, path=None: f"/bin/{name}")
        monkeypatch.setitem(bk.COST, "usd", 0.0)
        monkeypatch.setitem(bk.COST, "calls", 0)

    def test_unknown_engine(self):
        with pytest.raises(RuntimeError, match="unknown engine"):
            bk.llm_json("p", "s", engine="gpt")

    def test_missing_command(self, monkeypatch):
        monkeypatch.setattr(bk.shutil, "which", lambda name, path=None: None)
        with pytest.raises(RuntimeError, match="not found"):
            bk.llm_json("p", "s", engine="claude")

    def test_claude_success_records_cost_and_defaults_the_model(self, monkeypatch):
        run = FakeRun([cli('{"a": 1}')])
        monkeypatch.setattr(bk.subprocess, "run", run)
        assert bk.llm_json("p", "sys", engine="claude") == {"a": 1}
        cmd, kw = run.calls[0]
        assert cmd[:3] == ["/bin/claude", "-p", "--model"] and cmd[3] == "sonnet" and kw["input"] == "p" and bk.COST["calls"] == 1 and bk.COST["usd"] == 0.01

    def test_bad_reply_is_retried_with_feedback(self, monkeypatch):
        run = FakeRun([cli("no json"), cli('{"a": 1}')])
        monkeypatch.setattr(bk.subprocess, "run", run)
        assert bk.llm_json("p", "s", engine="claude") == {"a": 1}
        assert "rejected" in run.calls[1][1]["input"]

    def test_gives_up_after_the_retries(self, monkeypatch):
        monkeypatch.setattr(bk.subprocess, "run", FakeRun([cli("x")] * 3))
        with pytest.raises(RuntimeError, match="after 3 tries"):
            bk.llm_json("p", "s", engine="claude")

    def test_cli_failures_are_reported(self, monkeypatch):
        monkeypatch.setattr(bk.subprocess, "run", FakeRun([cli(code=2, err="boom"), cli(is_error=True, result="bad"), cli(code=1, err="again")]))
        with pytest.raises(RuntimeError, match="again"):
            bk.llm_json("p", "s", engine="claude")

    def test_validation_message_goes_back_to_the_model(self, monkeypatch):
        run = FakeRun([cli('{"a": 1}'), cli('{"a": 2}')])
        monkeypatch.setattr(bk.subprocess, "run", run)

        def check(d):
            if d["a"] != 2:
                raise ValueError("a must be 2")
        assert bk.llm_json("p", "s", engine="claude", validate=check) == {"a": 2}
        assert "a must be 2" in run.calls[1][1]["input"]

    def test_hf_missing_token_is_not_retried(self, monkeypatch):
        calls = []

        def chat(msgs, model):
            calls.append(1)
            raise RuntimeError("HF_TOKEN is not set")
        monkeypatch.setattr(bk, "hf_chat", chat)
        with pytest.raises(RuntimeError, match="HF_TOKEN"):
            bk.llm_json("p", "s", engine="hf")
        assert len(calls) == 1

    def test_local_engine_uses_the_local_chat(self, monkeypatch):
        monkeypatch.setattr(bk, "local_chat", lambda msgs, model: '{"x": 1}')
        assert bk.llm_json("p", "s", engine="local") == {"x": 1}

    def test_pictures_go_inline_through_hf_and_local_engines(self, tmp_path, monkeypatch):
        img = tmp_path / "a.jpg"
        img.write_bytes(b"j")
        seen = []

        def fake_chat(msgs, model):
            seen.append(msgs)
            return '{"ok": true}'

        monkeypatch.setattr(bk, "hf_chat", fake_chat)
        monkeypatch.setattr(bk, "local_chat", fake_chat)
        assert bk.llm_json("p", "s", engine="hf", image=str(img)) == {"ok": True}
        assert bk.llm_json("p", "s", engine="local", image=str(img)) == {"ok": True}
        assert len(seen) == 2
        for msgs in seen:
            parts = msgs[1]["content"]
            assert isinstance(parts, list) and parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")

    def test_codex_reads_the_reply_file(self, monkeypatch):
        def run(cmd, **kw):
            from pathlib import Path
            Path(cmd[cmd.index("-o") + 1]).write_text('{"c": 3}')
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        monkeypatch.setattr(bk.subprocess, "run", run)
        assert bk.llm_json("p", "s", engine="codex") == {"c": 3}

    def test_claude_gets_a_private_copy_of_the_picture(self, monkeypatch, tmp_path):
        img = tmp_path / "a.jpg"
        img.write_bytes(b"j")
        run = FakeRun([cli('{"a": 1}')])
        monkeypatch.setattr(bk.subprocess, "run", run)
        bk.llm_json("p", "s", engine="claude", image=str(img))
        cmd, kw = run.calls[0]
        assert "Read" in cmd and "picture.jpg" in kw["input"] and kw["cwd"] != str(tmp_path)


def test_env_drops_python_variables_and_oss_cad(monkeypatch):
    monkeypatch.setenv("PYTHONHOME", "/x")
    monkeypatch.setenv("PATH", "/a:/opt/oss-cad-suite/bin:/b")
    env = bk._env()
    assert "PYTHONHOME" not in env and "oss-cad-suite" not in env["PATH"] and env["PATH"].endswith("/a:/b")


def test_timeout_is_retried_then_reported(monkeypatch):
    """A timeout (laptop sleep, a stalled network) is tried again; when every try times out the error says so."""
    monkeypatch.setattr(bk.shutil, "which", lambda name, path=None: "/bin/claude")
    run = FakeRun([subprocess.TimeoutExpired("claude", 1)] * 3)
    monkeypatch.setattr(bk.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="timed out"):
        bk.llm_json("p", "s", engine="claude")
    assert len(run.calls) == 3                                          # retries=2: three tries in all


def test_continuity_book_splits_on_cutoff(tmp_path):
    import continuity_book as cb

    pd = tmp_path / "big_book"
    (pd / "readin").mkdir(parents=True)
    (pd / "readin" / "screenplay.json").write_text(
        json.dumps({"scenes": [{"heading": "INT. ROCKET - DAY", "block": {"characters": ["TOMMY"], "props": ["helmet"]}, "elements": [{"type": "action", "text": "Tommy launches."}]}]}),
        encoding="utf-8",
    )
    (pd / "readin" / "coverage.json").write_text(json.dumps({"logline": "A rocket trip."}), encoding="utf-8")

    steps_seen: list[str] = []

    def fake_ask(prompt, roles, step, validate):
        steps_seen.append(step)
        if step == "continuity book":
            raise RuntimeError("claude did not return usable JSON after 3 tries: JSON object is cut off")
        if "characters" in step:
            d = {
                "title": "Big Book",
                "setting": "outer space",
                "music_theme": "warm orchestral strings",
                "characters": [
                    {
                        "name": "TOMMY",
                        "token": "5-year-old boy, brown t-shirt, blue jeans, white sneakers",
                        "voice": "child",
                        "personality": {
                            "temperament": "curious and brave",
                            "motivation": "explore Saturn",
                            "speech": "energetic short sentences",
                            "mannerisms": "points at stars",
                            "movement": "bounces on toes",
                        },
                    }
                ],
            }
            validate(d)
            return d
        d = {
            "locations": [{"name": "Rocket", "token": "cardboard rocket cabin with painted dials and tape seams"}],
            "props": [{"name": "Helmet", "token": "white plastic toy astronaut helmet with clear visor"}],
        }
        validate(d)
        return d

    book = cb.write(pd, fake_ask, run_ai_audit=False)
    assert steps_seen == ["continuity book", "continuity book (characters)", "continuity book (locations & props)"]
    assert len(book["characters"]) == 1 and len(book["locations"]) == 1 and len(book["props"]) == 1


def test_continuity_book_does_not_chop_full_character_descriptions(tmp_path):
    import continuity_book as cb

    long_desc = (
        "A 5-year-old human boy, child-sized (approx. 3.5 feet tall), with messy brown hair. "
        "At home he wears a solid brown shirt, jeans and white socks. On the starship bridge he becomes "
        "the Captain in a gold uniform. He is enthusiastic, speaks to camera as host and narrator, "
        "and drives the plot from living room to Saturn and back."
    )
    assert len(long_desc) > 260
    pd = tmp_path / "full_desc_book"
    (pd / "readin").mkdir(parents=True)
    (pd / "readin" / "coverage.json").write_text(
        json.dumps({"characters": [{"name": "Tommy", "role": "protagonist", "description": long_desc}]}),
        encoding="utf-8",
    )
    (pd / "readin" / "screenplay.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")

    book = cb.bootstrap_from_readin(pd)
    # every fact a picture can show is kept (a cast record: built from its fields, cast_records), none chopped
    tok = book["characters"][0]["token"]
    for fact in ("5-year-old human boy", "3.5 feet tall", "messy brown hair", "solid brown shirt, jeans and white socks"):
        assert fact in tok, tok
    # story notes are not drawn (Hollywood test: a robot's "core directive" in its token)
    assert "speaks to camera" not in book["characters"][0]["token"]
    # Word-boundary clipping when over max_len never chops mid-word
    clipped = cb._clean_token("alpha beta gamma delta epsilon", "fallback", max_len=15)
    assert clipped == "alpha beta"


def test_continuity_book_follows_edited_screenplay_over_stale_readin(tmp_path):
    import continuity_book as cb

    pd = tmp_path / "script_truth"
    (pd / "readin").mkdir(parents=True)
    (pd / "screenplay").mkdir(parents=True)

    # Stale Step 05 coverage & readin/screenplay.json with OLD "gold uniform"
    (pd / "readin" / "coverage.json").write_text(
        json.dumps({
            "logline": "A boy flies to Saturn.",
            "characters": [{"name": "Tommy", "role": "protagonist", "description": "5-year-old boy who becomes Captain in a gold uniform."}],
        }),
        encoding="utf-8",
    )
    (pd / "readin" / "screenplay.json").write_text(
        json.dumps({
            "scenes": [{
                "heading": "INT. STARSHIP BRIDGE - DAY",
                "block": {"wardrobe": ["Tommy: solid gold long-sleeved Captain's tunic"]},
                "elements": [{"type": "action", "text": "Old draft."}],
            }]
        }),
        encoding="utf-8",
    )

    # Authoritative edited Step 08 screenplay with NEW "solid maroon shirt with a gold C, solid black trousers, solid black boots"
    (pd / "screenplay" / "scene-S001.json").write_text(
        json.dumps({
            "scene": "S001",
            "heading": "INT. LIVING ROOM - DAY",
            "elements": [
                {"type": "action", "text": "TOMMY, five, messy brown hair, in a solid brown t-shirt, blue jeans and white socks, sits on the rug."},
            ],
            "edited": True,
        }),
        encoding="utf-8",
    )
    (pd / "screenplay" / "scene-S007.json").write_text(
        json.dumps({
            "scene": "S007",
            "heading": "INT. STARSHIP BRIDGE - DAY",
            "elements": [
                {"type": "action", "text": 'TOMMY sits in the captain\'s chair. Tommy turns into the Captain, as his solid brown t-shirt shimmers and becomes a solid maroon shirt with a gold "C", his blue jeans become solid black trousers, his white socks become solid black boots.'},
                {"type": "dialogue", "character": "TOMMY", "text": "Set a course for Saturn!"},
            ],
            "edited": True,
        }),
        encoding="utf-8",
    )

    # 1. AI material() must contain the Step 08 maroon uniform and MUST NOT contain stale gold uniform / gold tunic!
    mat = cb.material(pd)
    assert "solid maroon shirt" in mat
    assert "solid gold long-sleeved" not in mat
    assert "Captain in a gold uniform" not in mat

    # 2. Quick-Build bootstrap_from_readin() must also pull the Step 08 maroon uniform (not stale gold uniform)!
    book = cb.bootstrap_from_readin(pd)
    tommy = next(c for c in book["characters"] if c["name"] == "Tommy")
    # his first outfit is the look; the bridge outfit is an outfit change from S007 on (Step 09's per-scene wardrobe,
    # read by keyframes, clips and Step 12's outfit turnarounds); never the stale gold uniform of the old read-in
    assert "solid brown t-shirt" in tommy["token"]
    assert "gold uniform" not in tommy["token"]
    from studio_app import step_home
    import cast_records
    assert "solid maroon shirt" in cast_records.outfit_for(tommy["record"], "S007")
    assert "solid brown t-shirt" in cast_records.outfit_for(tommy["record"], "S001")
    ws = json.loads(step_home.data_file(pd, "wardrobe_states.json").read_text(encoding="utf-8"))
    rows = ws["tommy"]
    assert rows[0]["scenes"].startswith("S001") and "brown t-shirt" in rows[0]["wardrobe"]
    assert any("maroon" in r["wardrobe"] and r["scenes"].startswith("S007") for r in rows)
