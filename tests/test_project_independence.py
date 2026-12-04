"""Each project is its own: no project reads or changes another project's data on its own. Moving data between projects
is something the user does (copy it, or press a button such as "Take the series' cast and looks again"). Shared tools stay shared: the voice and sound
effect libraries, looks and style recipes, models, crew and recipe templates, the web-lookup cache and the search index.
"""
from __future__ import annotations

import re
from pathlib import Path

from studio_app import config, series_routes

ROOT = Path(__file__).resolve().parents[1]


class _Post:
    def __init__(self, body):
        self.body = body


def test_every_project_has_its_own_cast():
    assert not hasattr(config, "CHARACTER_SERIES")                    # no built-in sharing of one cast between books
    for slug in ("adam_eve", "enoch", "demo"):
        assert config.get_character_series(slug) == slug


def test_make_next_episode_copies_nothing_into_the_episode(book, monkeypatch):
    import series
    synced, started = [], []
    monkeypatch.setattr(series, "next_episode", lambda home: {"slug": "demo_ep2", "n": 2})
    monkeypatch.setattr(series, "sync", lambda ep: synced.append(ep) or [])
    monkeypatch.setattr(series_routes.JOB, "start", lambda steps, body, queue=False: started.append(steps) or 0)
    res = series_routes._next(_Post({"project": "demo", "engine": "fake"}))
    assert res["episode"] == "demo_ep2" and started and synced == []


def test_the_page_never_mixes_projects():
    js = ROOT / "web" / "static" / "js"
    lib = (js / "library.js").read_text(encoding="utf-8")
    assert "const mine = g => !g.project || g.project === slug;" in lib    # another project's pictures: view only
    assert "${!mine(g) ? `<small>In project ${esc(g.project)}: open that project to change it</small>`" in lib
    params = (js / "params.js").read_text(encoding="utf-8")
    load = params[params.index("async function loadGlobalParams"):params.index("async function saveGlobalParams")]
    assert 'localStorage.getItem("globalPositives")' not in load       # never the last project's prompt words
    assert "clearWords();" in load


def test_code_reaches_other_projects_only_where_listed():
    """Walking every project folder is allowed only for these: listing projects, the search index, the picture search
    (shown read-only), keeping models in use from being deleted, and registering projects. Anything new must be added
    here on purpose."""
    allowed = {"layout.py", "studio_index.py", "library.py", "apps_routes.py", "register_pstudio.py", "character_tokens.py"}
    pat = re.compile(r"(BOOKS|PROJECTS|CHARACTERS(?:_ROOT)?|books_dir)\b[^\n]{0,30}\.(iterdir|glob|rglob)\(")
    found = {p.name for p in (ROOT / "scripts").rglob("*.py") if "__pycache__" not in p.parts
             and pat.search(p.read_text(encoding="utf-8", errors="replace"))}
    assert found <= allowed, found - allowed
