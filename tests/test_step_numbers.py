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
    assert (sn.CONTINUITY, sn.PROPS, sn.CAST, sn.SHOTS, sn.KEYFRAMES, sn.PREMIERE) == (8, 9, 10, 13, 18, 23)
    assert ids["props"] == sn.PROPS and ids["cast"] == sn.CAST and ids["keyframes"] == sn.KEYFRAMES
    assert sn.title(9) == "Step 09: Visual Props & Dynamic Backdrops"
    with pytest.raises(ValueError):
        sn.title(24)
    assert [sn.from_scheme1(n) for n in (1, 8, 9, 17, 22)] == [1, 8, 10, 18, 23]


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


def test_props_have_their_own_step():
    panels = _panels()
    props, cont = panels[sn.PROPS], panels[sn.CONTINUITY]
    for el in ("v2PropsSummary", "bV2PropsExtract", "bV2PropsAddToggle", "v2PropsAddForm", "v2PropsGrid", "v2PropsBadge"):
        assert f'id="{el}"' in props and f'id="{el}"' not in cont, el
    for zone in ("step-zone-header", "v2-app-bar", "step-flow-guide", "step-zone-autopilot", "step-zone-workspace", "step-zone-dock"):
        assert zone in props, zone
    assert not re.search(r"<h3[^>]*>\d+\. ", cont)                        # section headings carry no numbers
    js = (JS / "studio_v2.js").read_text(encoding="utf-8")
    assert "if (currentStep === 9) loadV2PropsBackdrops();" in js
    reload = js[js.index("function reloadV2Step"):]
    reload = reload[:reload.index("\n  }\n")]
    assert re.search(r"n === 9\) \{\s*loadV2PropsBackdrops\(\);", reload)      # Approve & Next reloads Step 09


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
    assert rd("step_models.json") == {"9": "flux_props", "10": "flux_cast", "18": "wan", "7": "look"}
    assert rd("project.json")["last_step"] == 13
    aud = rd("early_audit_reports.json")["steps"]
    assert sorted(aud) == ["13", "18", "8"] and aud["8"]["step"] == 8 and aud["8"]["label"] == early_prompt_audit.STEP_LABELS[8]
    q = rd("workflow_sync_queue.json")
    assert q["origin_step"] == 13 and [it["step"] for it in q["items"]] == [18, 3]
    assert q["items"][0]["short"] == workflow_sync.STEP_CATALOG[18]["short"]
    assert q["step_versions"] == {"10": "t1", "6": "t2"} and q["ai_sync_required"] == {"13": "Step 13 changed"}
    assert json.loads((root / "step_numbers.json").read_text(encoding="utf-8"))["scheme"] == sn.SCHEME
    # the marker stops a second move
    assert sn.migrate_all(root, dirs=[pd]) == {} and rd("project.json")["last_step"] == 13


def test_migration_skips_missing_or_broken_files(tmp_path):
    root = tmp_path / "projects"
    pd = root / "empty"
    pd.mkdir(parents=True)
    (pd / "step_models.json").write_text("{not json", encoding="utf-8")
    assert sn.migrate_all(root, dirs=[pd]) == {}
    assert (pd / "step_models.json").read_text(encoding="utf-8") == "{not json"
    assert sn.migrate_all(tmp_path / "nothing_here") == {}
