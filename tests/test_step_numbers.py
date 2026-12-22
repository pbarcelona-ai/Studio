"""The pipeline's one list of steps (studio_app/step_numbers.py) against every place that shows or names a step: the
step panels and pills of web/index.html, V2_STEPS in studio_v2.js, the Goto Step list in menubar.js and
workflow_sync.STEP_CATALOG. Also the one-time move of saved projects from numbering scheme 1 (no Step 09 Props)."""
import json
import re
from pathlib import Path

import pytest

from studio_app import early_prompt_audit, step_numbers as sn, workflow_sync

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
JS = ROOT / "web" / "static" / "js"


def _panels():
    return {int(m.group(1)): m.group(0) for m in re.finditer(r'<section class="step-panel[^"]*" id="panel-step-(\d+)".*?</section>', HTML, re.S)}


def test_constants_follow_the_list():
    assert [n for n, *_ in sn.STEPS] == list(range(1, sn.LAST + 1)) and sn.LAST == 23
    ids = {i: n for n, i, *_ in sn.STEPS}
    assert (sn.STYLE, sn.HARDWARE, sn.CHAPTERS, sn.SCREENPLAY) == (2, 3, 4, 8)          # scheme 3: Setup first
    assert (sn.CONTINUITY, sn.PROPS, sn.CAST, sn.SHOTS, sn.KEYFRAMES, sn.PREMIERE) == (9, 10, 11, 14, 18, 23)
    assert ids["props"] == sn.PROPS and ids["cast"] == sn.CAST and ids["keyframes"] == sn.KEYFRAMES
    assert sn.title(10) == "Step 10: Visual Props & Dynamic Backdrops" and sn.title(2) == "Step 02: Art Direction & Style Recipe"
    with pytest.raises(ValueError):
        sn.title(24)
    assert [sn.from_scheme1(n) for n in (1, 8, 9, 17, 22)] == [1, 8, 10, 18, 23]
    assert [sn.from_scheme2(n) for n in (1, 2, 6, 7, 8, 13, 14, 15, 23)] == [1, 4, 8, 2, 9, 14, 3, 15, 23]
    assert sorted(sn.SCHEME2_TO_3.values()) == list(range(1, 24))                       # a renumbering, nothing lost


def test_page_panels_and_pills_match():
    panels = _panels()
    assert sorted(panels) == list(range(1, sn.LAST + 1))
    for n, _id, short, title, _ph in sn.STEPS:
        body = panels[n]
        assert f'data-step="{n}" aria-labelledby="step{n}Title"' in body
        # the number is the heading's large element; "Step " and ":" stay in its text for screen readers
        h2 = re.search(rf'<h2 id="step{n}Title"><span class="step-no"><span class="sr-only">Step </span>(\d\d)<span class="sr-only">:</span></span> ', body)
        assert h2 and int(h2.group(1)) == n, n
        flow = re.search(r'aria-label="Step (\d\d) workflow order"', body)
        assert flow is None or int(flow.group(1)) == n, n
        for bar in re.findall(r'aria-label="Open an app for step (\d+)" data-step="(\d+)"', body):
            assert bar == (str(n), str(n)), n
        pill = re.search(rf'<button type="button" class="step-pill[^"]*" data-step="{n}" title="([^"]*)">([^<]*)</button>', HTML)
        assert pill, n
        assert pill.group(2) == short and pill.group(1).startswith(f"Step {n:02d}: "), (n, pill.groups())


def test_docks_name_their_neighbours():
    panels = _panels()
    for n in range(2, sn.LAST + 1):
        prev = re.search(r'btn-step-prev">⬅ Back([^<]*)<', panels[n])
        assert prev and prev.group(1).startswith(" to "), n               # every Back names the step it goes to
    assert "Back to Continuity" in panels[sn.PROPS] and "Next: Cast" in panels[sn.PROPS]
    assert "Next: Props &amp; Backdrops" in panels[sn.CONTINUITY] and "Back to Props &amp; Backdrops" in panels[sn.CAST]
    assert "Back to Cast" in panels[sn.TURNAROUNDS]
    assert "Next: Art Direction" in panels[sn.INGEST] and "Back to Ingest" in panels[sn.STYLE]
    assert "Next: Hardware" in panels[sn.STYLE] and "Back to Art Direction" in panels[sn.HARDWARE]
    assert "Back to Hardware" in panels[sn.CHAPTERS] and "Next: Continuity" in panels[sn.SCREENPLAY]
    assert "Back to Screenplay" in panels[sn.CONTINUITY] and "Back to Shot List" in panels[sn.VOICES]


def test_props_have_their_own_step():
    panels = _panels()
    props, cont = panels[sn.PROPS], panels[sn.CONTINUITY]
    for el in ("v2PropsSummary", "bV2PropsExtract", "bV2PropsAddToggle", "v2PropsAddForm", "v2PropsGrid", "v2PropsBadge"):
        assert f'id="{el}"' in props and f'id="{el}"' not in cont, el
    for zone in ("step-zone-header", "v2-app-bar", "step-flow-guide", "step-zone-autopilot", "step-zone-workspace", "step-zone-dock"):
        assert zone in props, zone
    assert not re.search(r"<h3[^>]*>\d+\. ", cont)                        # section headings carry no numbers
    js = (JS / "studio_v2.js").read_text(encoding="utf-8")
    assert "if (currentStep === 10) loadV2PropsBackdrops();" in js
    reload = js[js.index("function reloadV2Step"):]
    reload = reload[:reload.index("\n  }\n")]
    assert re.search(r"n === 10\) \{\s*loadV2PropsBackdrops\(\);", reload)     # Approve & Next reloads Step 10


def test_header_rows_keep_buttons_right():
    css = (ROOT / "web" / "static" / "css" / "studio.css").read_text(encoding="utf-8")
    assert re.search(r"\.card-head__actions \{[^}]*justify-content: flex-end;[^}]*margin-left: auto;", css, re.S)
    assert re.search(r"\.step-zone-dock \.btn-step-next \{[^}]*margin-left: auto;", css, re.S)
    assert HTML.count('class="card-head"') >= 40
    # no title-and-buttons row left on the old space-between layout, where pressed buttons that change the status text
    # made the row wrap and the buttons jump to the left
    for m in re.finditer(r'<div style="display:flex;[^"]*justify-content:space-between[^"]*">\s*<div[^>]*>\s*<h3', HTML):
        pytest.fail("header row without card-head at line %d" % (HTML.count("\n", 0, m.start()) + 1))


def test_js_lists_match():
    v2 = (JS / "studio_v2.js").read_text(encoding="utf-8")
    got = [(int(n), i, s, t) for n, i, s, t in re.findall(r'\{ num: (\d+), id: "([a-z]+)", name: "([^"]+)", title: "([^"]+)"', v2)]
    assert got == [(n, i, s, t) for n, i, s, t, _ in sn.STEPS]
    mb = (JS / "menubar.js").read_text(encoding="utf-8")
    got = [(int(n), name) for n, name in re.findall(r'\{ num: (\d+), phase: "[^"]+", name: "([^"]+)" \}', mb)]
    assert got == [(n, f"{n:02d} {t}") for n, _i, _s, t, _ in sn.STEPS]
    assert "last_step <= 22" not in mb


def test_sync_catalog_matches():
    assert sorted(workflow_sync.STEP_CATALOG) == list(range(1, sn.LAST + 1))
    for n, _i, short, title, _ph in sn.STEPS:
        assert workflow_sync.STEP_CATALOG[n]["short"] == short and workflow_sync.STEP_CATALOG[n]["title"] == title
    assert sn.CONTINUITY in workflow_sync.DEPENDENCY_MAP[sn.PROPS]["upstream"]


def _write(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


def test_migration_moves_saved_numbers_once(tmp_path):
    root = tmp_path / "projects"
    pd = root / "film"
    _write(pd / "step_models.json", {"8": "flux_props", "9": "flux_cast", "17": "wan", "7": "look"})
    _write(pd / "project.json", {"name": "Film", "last_step": 12})
    _write(pd / "early_audit_reports.json", {"steps": {"7": {"step": 7, "label": "old"}, "12": {"step": 12}, "17": {"step": 17}}})
    _write(pd / "workflow_sync_queue.json", {"origin_step": 12, "items": [{"step": 17, "short": "17 Keyframes"}, {"step": 3}],
                                              "step_versions": {"9": "t1", "6": "t2"}, "ai_sync_required": {"12": "Step 12 changed"}})
    done = sn.migrate_all(root, dirs=[pd])
    assert sorted(done["film"]) == sorted(["step_models.json", "project.json", "early_audit_reports.json", "workflow_sync_queue.json"])
    rd = lambda n: json.loads((pd / n).read_text(encoding="utf-8"))
    # scheme 1 -> 2 (Props added) -> 3 (Style and Hardware first)
    assert rd("step_models.json") == {"10": "flux_props", "11": "flux_cast", "18": "wan", "2": "look"}
    assert rd("project.json")["last_step"] == 14
    aud = rd("early_audit_reports.json")["steps"]
    assert sorted(aud) == ["14", "18", "9"] and aud["9"]["step"] == 9 and aud["9"]["label"] == early_prompt_audit.STEP_LABELS[9]
    q = rd("workflow_sync_queue.json")
    assert q["origin_step"] == 14 and [it["step"] for it in q["items"]] == [18, 5]
    assert q["items"][0]["short"] == workflow_sync.STEP_CATALOG[18]["short"]
    assert q["step_versions"] == {"11": "t1", "8": "t2"} and q["ai_sync_required"] == {"14": "Step 14 changed"}
    assert json.loads((root / "step_numbers.json").read_text(encoding="utf-8"))["scheme"] == sn.SCHEME
    # the marker stops a second move
    assert sn.migrate_all(root, dirs=[pd]) == {} and rd("project.json")["last_step"] == 14


def test_migration_skips_missing_or_broken_files(tmp_path):
    root = tmp_path / "projects"
    pd = root / "empty"
    pd.mkdir(parents=True)
    (pd / "step_models.json").write_text("{not json", encoding="utf-8")
    assert sn.migrate_all(root, dirs=[pd]) == {}
    assert (pd / "step_models.json").read_text(encoding="utf-8") == "{not json"
    assert sn.migrate_all(tmp_path / "nothing_here") == {}


def test_scheme2_projects_move_to_scheme3_with_their_step_folders(tmp_path):
    """Style 07 -> 02 and Hardware 14 -> 03 (2026-12-19): the numbers saved in a project, its steps/<NN>_<id> folders
    (the names overlap, so they go through temporary names) and Studio's own step -> model choices."""
    root = tmp_path / "projects"
    pd = root / "film"
    _write(root / "step_numbers.json", {"scheme": 2})
    for name in ("02_chapters", "04_format", "07_look", "08_continuity", "10_cast", "13_shots", "14_hardware", "18_keyframes"):
        (pd / "steps" / name).mkdir(parents=True)
        (pd / "steps" / name / "mark.txt").write_text(name, encoding="utf-8")
    _write(pd / "steps" / "14_hardware" / "step_models.json", {"10": "krea", "19": "wan", "7": "look"})
    _write(pd / "project.json", {"last_step": 7})
    _write(pd / "workflow_sync_queue.json", {"origin_step": 8, "items": [{"step": 14}], "ai_sync_required": {"6": "Step 06 changed"}})
    ov = tmp_path / "overrides.json"
    _write(ov, {"10": "pack:krea", "19": "wan2gp"})
    done = sn.migrate_all(root, dirs=[pd], overrides=ov)
    assert "film" in done
    names = sorted(d.name for d in (pd / "steps").iterdir() if d.is_dir())
    assert names == ["02_style", "03_hardware", "04_chapters", "06_scope", "09_continuity", "11_cast", "14_shots", "18_keyframes"]
    assert (pd / "steps" / "02_style" / "mark.txt").read_text(encoding="utf-8") == "07_look"      # the contents moved
    assert (pd / "steps" / "04_chapters" / "mark.txt").read_text(encoding="utf-8") == "02_chapters"
    rd = lambda p: json.loads(p.read_text(encoding="utf-8"))
    assert rd(pd / "steps" / "03_hardware" / "step_models.json") == {"11": "krea", "19": "wan", "2": "look"}
    assert rd(pd / "project.json")["last_step"] == 2
    q = rd(pd / "workflow_sync_queue.json")
    assert q["origin_step"] == 9 and q["items"][0]["step"] == 3 and q["ai_sync_required"] == {"8": "Step 08 changed"}
    assert q["items"][0]["short"] == "03 Hardware"
    assert rd(ov) == {"11": "pack:krea", "19": "wan2gp"}
    assert rd(root / "step_numbers.json")["scheme"] == 3
    assert sn.migrate_all(root, dirs=[pd], overrides=ov) == {} and rd(ov) == {"11": "pack:krea", "19": "wan2gp"}


def test_the_real_step_overrides_are_left_alone_by_a_test_folder(tmp_path):
    root = tmp_path / "projects"
    (root / "film").mkdir(parents=True)
    real = Path(__file__).resolve().parent.parent / ".studio_step_overrides.json"
    before = real.read_bytes() if real.is_file() else None
    sn.migrate_all(root, dirs=[root / "film"])
    assert (real.read_bytes() if real.is_file() else None) == before


def test_a_test_run_never_moves_the_real_projects(monkeypatch):
    """conftest sets STUDIO_NO_STEP_MOVE: a Studio a test starts must not write the real marker or overrides."""
    import layout
    marker = layout.PROJECTS / "step_numbers.json"
    before = marker.read_bytes() if marker.is_file() else None
    monkeypatch.setenv("STUDIO_NO_STEP_MOVE", "1")
    assert sn.migrate_all() == {}
    assert (marker.read_bytes() if marker.is_file() else None) == before


def test_a_move_cut_short_is_finished_at_the_next_start(tmp_path):
    """A folder in use (Windows will not rename it) stays under its old name; the next start moves it, into the new
    folder Studio may have made empty in the meantime, and the paths the JSON files keep follow."""
    root = tmp_path / "projects"
    pd = root / "film"
    for name in ("02_style", "09_continuity", "09_props", "10_cast", "10_props", "11_cast"):
        (pd / "steps" / name).mkdir(parents=True)
    (pd / "steps" / "09_props" / "kite.png").write_bytes(b"x")
    (pd / "steps" / "10_cast" / "tom.png").write_bytes(b"y")
    _write(pd / "project.json", {"last_step": 2, "pic": "steps/09_props/kite.png", "win": "C:\\p\\steps\\10_cast\\tom.png"})
    _write(root / "step_numbers.json", {"scheme": 3})
    done = sn.migrate_all(root)                                   # the real-start path: projects found as step_layout does
    assert "film" in done
    names = sorted(d.name for d in (pd / "steps").iterdir())
    assert names == ["02_style", "09_continuity", "10_props", "11_cast"]
    assert (pd / "steps" / "10_props" / "kite.png").read_bytes() == b"x"
    assert (pd / "steps" / "11_cast" / "tom.png").read_bytes() == b"y"
    man = json.loads((pd / "project.json").read_text(encoding="utf-8"))
    assert man["last_step"] == 2                                  # numbers are not moved again
    assert man["pic"] == "steps/10_props/kite.png" and man["win"].endswith("steps\\11_cast\\tom.png")
    assert sn.migrate_all(root) == {}                             # nothing left to do


def test_studio_project_folders_are_moved_too(tmp_path):
    """Studio hands out step_layout.ProjectDir paths; the move works on them as on plain paths (step_models.json once)."""
    import step_layout
    root = tmp_path / "projects"
    pd = root / "film"
    (pd / "steps" / "14_hardware").mkdir(parents=True)
    _write(pd / "project.json", {"last_step": 7})
    _write(pd / "steps" / "14_hardware" / "step_models.json", {"10": "krea"})
    sn.migrate_project(step_layout.project_path(pd), 2)
    assert json.loads((pd / "steps" / "03_hardware" / "step_models.json").read_text(encoding="utf-8")) == {"11": "krea"}
    assert json.loads((pd / "project.json").read_text(encoding="utf-8"))["last_step"] == 2


def test_step_folders_are_named_as_their_pills(tmp_path):
    """2026-12-20: 'the step folder names need to be the same as the pill names'. Folders made under the step ids
    ('12_lookdev') move to the pill names at the next start, with the paths the JSON files keep."""
    assert [sn.folder_name(n) for n in (2, 6, 7, 8, 12, 13, 17, 22)] == [
        "02_style", "06_scope", "07_outline", "08_script", "12_turnaround", "13_static_sets", "17_score_foley", "22_audio_mix"]
    for n, _sid, pill, *_ in sn.STEPS:                       # every folder: the pill's number and words
        assert sn.folder_name(n).split("_")[0] == pill.split(" ")[0]
    root = tmp_path / "projects"
    pd = root / "film"
    (pd / "steps" / "12_lookdev" / "turnarounds").mkdir(parents=True)
    (pd / "steps" / "12_lookdev" / "turnarounds" / "tom_front.png").write_bytes(b"t")
    (pd / "steps" / "13_locations").mkdir()
    _write(pd / "project.json", {"pic": "steps/12_lookdev/turnarounds/tom_front.png"})
    _write(root / "step_numbers.json", {"scheme": 3})
    assert "film" in sn.migrate_all(root)
    assert sorted(d.name for d in (pd / "steps").iterdir()) == ["12_turnaround", "13_static_sets"]
    assert json.loads((pd / "project.json").read_text(encoding="utf-8"))["pic"] == "steps/12_turnaround/turnarounds/tom_front.png"


def test_a_queue_moved_to_new_numbers_keeps_its_notes_in_step(tmp_path) -> None:
    """2026-12-21: after the renumbering, Step 02 Style said "Reviewed Step 03" (its old number), and so on."""
    import json
    from studio_app import workflow_sync
    q = tmp_path / "workflow_sync_queue.json"
    q.write_text(json.dumps({"origin_step": 7, "change_summary": "Step 07 changed", "items": [
        {"step": 7, "status": "done", "last_tool": "Reviewed Step 07 (no changes needed)", "reason": "Step 14 changed",
         "dep_note": "Required upstream of Step 08"}]}), encoding="utf-8")
    assert sn._migrate_queue(q, sn.from_scheme2)
    d = json.loads(q.read_text(encoding="utf-8"))
    it = d["items"][0]
    assert (it["step"], it["last_tool"], it["reason"], it["dep_note"]) == \
        (2, "Reviewed Step 02 (no changes needed)", "Step 03 changed", "Required upstream of Step 09")
    assert d["change_summary"] == "Step 02 changed"
    # a queue that moved before the notes did: shown with the item's own number
    it["last_tool"] = "Reviewed Step 03 (no changes needed)"
    q.write_text(json.dumps(d), encoding="utf-8")
    assert workflow_sync.load_queue(tmp_path)["items"][0]["last_tool"] == "Reviewed Step 02 (no changes needed)"
