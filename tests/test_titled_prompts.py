"""Every step's prompts are kept in the step's own folder as text files with a descriptive title, and the page's
"📥 Import prompt" puts one of them into a prompt box (scripts/studio_app/step_files.py, web/static/js/prompt_import.js)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from studio_app import step_files
from studio_app import step_numbers as S

JS = Path(__file__).resolve().parent / "js"
SHOTS = {"scenes": [{"id": "S001", "heading": "INT. KITCHEN - DAY", "shots": [
    {"n": 4, "type": "MCU", "composition": "Tommy waves at the kitchen window while Judah barks at the door"}]}]}


def _names(pd: Path, step: int) -> list[str]:
    return sorted(p.name for p in step_files.folder(pd, step, "prompts").glob("*.txt"))


def test_a_titled_prompt_replaces_its_earlier_file(tmp_path):
    pd = tmp_path / "demo"
    (pd / "shots").mkdir(parents=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps(SHOTS), encoding="utf-8")
    assert step_files.shot_title(pd, "S001-04") == "MCU Tommy waves at the kitchen window while Judah…"
    step_files.save_prompt(pd, S.KEYFRAMES, "S001-04", "old bare-named file")          # an earlier untitled file
    step_files.save_prompt(pd, S.KEYFRAMES, "S001-040 - keyframe", "another shot")      # must not be touched
    p = step_files.save_titled_prompt(pd, S.KEYFRAMES, "S001-04", step_files.keyframe_prompt_title(pd, "S001-04"), "first")
    assert p.name == "S001-04 - keyframe, MCU Tommy waves at the kitchen window while Judah….txt"
    assert _names(pd, S.KEYFRAMES) == ["S001-04 - keyframe, MCU Tommy waves at the kitchen window while Judah….txt",
                                       "S001-040 - keyframe.txt"]
    step_files.save_titled_prompt(pd, S.KEYFRAMES, "S001-04", "keyframe, close-up", "second")    # new title: one file
    assert _names(pd, S.KEYFRAMES) == ["S001-04 - keyframe, close-up.txt", "S001-040 - keyframe.txt"]
    assert step_files.read_prompt(pd, S.KEYFRAMES, "S001-04 - keyframe, close-up.txt").strip() == "second"
    assert step_files.save_titled_prompt(pd, S.KEYFRAMES, "S001-04", "x", "  ") is None       # empty: nothing written
    assert step_files.video_prompt_title(pd, "S009-01") == "video motion"                    # unknown shot: still titled


def test_style_and_sound_prompts_and_fill_in(tmp_path):
    pd = tmp_path / "demo"
    pd.mkdir()
    (pd / "global_params.json").write_text(json.dumps({"look": "comic_pop", "positives": "bold ink", "negatives": "blur",
                                                       "motion_cadence": "snappy"}), encoding="utf-8")
    p = step_files.save_style_prompt(pd)
    assert p.name == "Look - comic pop style prompt.txt"
    assert p.read_text(encoding="utf-8").strip() == "Positives: bold ink\n\nNegatives: blur\n\nMotion: snappy"
    doc = {"score": {"prompt": "warm strings"}, "foley": {"prompt": "rain on tin"},
           "scenes": {"S001": {"sfx_cue": "distant rain"}, "S002": {"sfx_cue": ""}}}
    assert step_files.save_sound_prompts(pd, doc) == 3
    assert _names(pd, S.SCORE) == ["Master foley - sound effects prompt.txt", "Master score - music prompt.txt",
                                   "S001 - sound effect cue.txt"]
    # fill_in writes what a step saved before its folder existed, under the same titles, and keeps what is there
    (pd / "sound_design_v2.json").write_text(json.dumps({**doc, "scenes": {"S003": {"sfx_cue": "wind"}}}), encoding="utf-8")
    assert step_files.fill_in(pd, "demo", S.SCORE) == 1
    assert "S003 - sound effect cue.txt" in _names(pd, S.SCORE)
    (pd / "keyframes_v2.json").write_text(json.dumps({"prompts": {"S001-04": "a", "S001-05": "b"}}), encoding="utf-8")
    step_files.save_titled_prompt(pd, S.KEYFRAMES, "S001-04", "keyframe, edited by hand", "mine")
    assert step_files.fill_in(pd, "demo", S.KEYFRAMES) == 1                                  # S001-04 kept, S001-05 added
    assert _names(pd, S.KEYFRAMES) == ["S001-04 - keyframe, edited by hand.txt", "S001-05 - keyframe.txt"]


def test_routes_save_titled_prompts(server, book):
    (book / "shots").mkdir(exist_ok=True)
    (book / "shots" / "shotlist.json").write_text(json.dumps(SHOTS), encoding="utf-8")
    assert server.api("POST", "/api/v2_keyframe_prompts_save", {"project": "demo", "prompts": {"S001-04": "kf prompt"}})[0] == 200
    assert server.api("POST", "/api/v2_sound_design_save", {"project": "demo", "score": {"prompt": "warm strings"}})[0] == 200
    assert server.api("POST", "/api/global_params", {"project": "demo", "positives": "bold ink", "negatives": "blur"})[0] == 200
    assert _names(book, S.KEYFRAMES) == ["S001-04 - keyframe, MCU Tommy waves at the kitchen window while Judah….txt"]
    assert "Master score - music prompt.txt" in _names(book, S.SCORE)
    assert any(n.startswith("Look - ") for n in _names(book, S.STYLE))
    status, j = server.api("GET", "/api/step_files?project=demo&step=18&kind=prompts")
    assert status == 200 and j["files"][0]["name"].startswith("S001-04 - keyframe")


def test_import_prompt_button_in_the_page():
    r = subprocess.run(["node", "promptimport.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["chipOnPrompt"] and not out["chipOnNotes"] and not out["chipOutside"]
    assert out["titles"] == ["S001-04 - keyframe, MCU Tommy waves at the kitchen window", "S001-05 - keyframe, WS the rocket"]
    assert "step=18" in out["listUrl"] and "kind=prompts" in out["listUrl"]
    assert out["value"] == "Medium close-up of Tommy waving at the kitchen window" and out["inputs"] == 1
    assert out["dialogGone"] and "S001-04" in out["readUrl"]
    html = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/prompt_import.js" defer></script>' in html
