"""The "Workflow Order" box at the top of every step says what to do there, and names only what is on the page."""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "web/index.html").read_text(encoding="utf-8")


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)).lower()).strip()


def _steps() -> dict[int, tuple[str, str]]:
    """{step: (its directions, the rest of its page)}"""
    out = {}
    for part in re.split(r'(?=<section class="step-panel)', PAGE)[1:]:
        n, ol = re.search(r'data-step="(\d+)"', part), re.search(r'<ol class="step-flow-guide__list">(.*?)</ol>', part, re.S)
        if n and ol:
            out[int(n[1])] = (ol[1], part[:ol.start()] + part[ol.end():])
    return out


def test_every_step_has_directions():
    steps = _steps()
    assert sorted(steps) == list(range(1, 24))
    assert all(len(re.findall("<li>", d)) >= 3 for d, _rest in steps.values())


def test_the_directions_name_only_what_is_there():
    made_by_script = _plain(" ".join(p.read_text(encoding="utf-8") for p in (ROOT / "web/static/js").glob("*.js")))
    missing = [(n, name) for n, (d, rest) in _steps().items() for name in re.findall(r"<strong>(.*?)</strong>", d, re.S)
               if _plain(name) not in _plain(rest) and _plain(name) not in made_by_script]
    assert missing == []


def test_the_new_features_are_explained_where_they_are_used():
    for step, names in {11: ["Linked to"], 13: ["Make Camera Angles"], 19: ["Camera ends on"],
                        18: ["Characters", "Set view", "Camera ends on", "Sync Prompt"]}.items():
        assert all(f"<strong>{n}</strong>" in _steps()[step][0] for n in names), step


def test_a_scene_is_saved_while_windows_is_still_reading_it(tmp_path, monkeypatch):
    import screenplay
    real, calls = screenplay.os.replace, []

    def busy_twice(a, b):
        calls.append(b)
        if len(calls) < 3:
            raise PermissionError(5, "Access is denied")
        real(a, b)

    monkeypatch.setattr(screenplay, "check_scene", lambda d: None)
    monkeypatch.setattr(screenplay, "clean_scene", lambda d: dict(d))
    monkeypatch.setattr(screenplay.os, "replace", busy_twice)
    screenplay.save_scene(tmp_path, "S001", {"elements": [{"type": "action", "text": "Rain."}]}, True)
    assert len(calls) == 3 and screenplay.load_scene(tmp_path, "S001")["edited"] is True


def test_blender_sets_are_ticked_from_a_list_and_built_one_by_one():
    js = (ROOT / "web/static/js/studio_v2.js").read_text(encoding="utf-8")
    assert "Which sets should Blender build?" in js and "Type its name or number" not in js


def test_the_save_disc_keeps_its_strip_beside_every_picture():
    css = (ROOT / "web/static/css/studio.css").read_text(encoding="utf-8")
    assert "padding-right: 30px !important;" in css[css.index(".studio-media-save-host--side {"):][:200]
