"""The projects and books folders are the user's choice (studio_paths.py, File > Data Folders)."""
import json
import os
from pathlib import Path

import pytest

import studio_paths as sp


@pytest.fixture
def chosen(tmp_path, monkeypatch):
    """Studio with projects and books chosen outside its install folder."""
    proj, books = tmp_path / "data" / "projects", tmp_path / "data" / "books"
    proj.mkdir(parents=True)
    books.mkdir(parents=True)
    monkeypatch.setattr(sp, "PROJECTS", proj)
    monkeypatch.setattr(sp, "BOOKS", books)
    return proj, books


def test_stored_paths_stay_logical_wherever_the_folders_are(chosen):
    proj, books = chosen
    assert sp.to_rel(proj / "books" / "fox" / "a.png") == "projects/books/fox/a.png"
    assert sp.to_rel(books / "Fox.txt") == "books/Fox.txt"
    assert sp.to_rel(sp.ROOT / "models" / "x.safetensors") == "models/x.safetensors"
    assert sp.from_rel("projects/books/fox/a.png") == proj / "books" / "fox" / "a.png"
    assert sp.from_rel("books/Fox.txt") == books / "Fox.txt" and sp.from_rel("/books/Fox.txt") == books / "Fox.txt"
    assert sp.from_rel("models/x.safetensors") == sp.ROOT / "models" / "x.safetensors"


def test_until_chosen_the_install_folder_ones_are_used_and_a_studio_folder_is_suggested(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "none.json"))
    assert sp._pick("projects", "STUDIO_PROJECTS_DIR") == sp.ROOT / "projects" and not sp.chosen()
    assert Path(sp.suggested()["projects"]) == sp.ROOT.parent / "Studio" / "projects"
    monkeypatch.setenv("STUDIO_PROJECTS_DIR", str(tmp_path / "p"))
    assert sp._pick("projects", "STUDIO_PROJECTS_DIR") == tmp_path / "p"


def test_a_choice_inside_the_install_folder_or_relative_is_refused(tmp_path):
    assert sp.check_choice(str(sp.ROOT / "projects"), str(tmp_path / "b"))
    assert sp.check_choice("projects", str(tmp_path / "b"))
    assert sp.check_choice(str(tmp_path / "same"), str(tmp_path / "same"))
    assert sp.check_choice(str(tmp_path / "p"), str(tmp_path / "p" / "books"))          # books inside projects
    assert sp.check_choice(str(tmp_path / "p"), str(tmp_path / "b")) == []


def test_the_choice_is_saved_outside_studio_and_used_at_once_without_moving_anything(chosen, tmp_path, monkeypatch):
    import layout
    from studio_app import config
    proj, books = chosen
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "cfg" / "paths.json"))
    (proj / "books" / "fox").mkdir(parents=True)
    for m, names in ((sp, ("PROJECTS", "BOOKS")), (layout, ("PROJECTS", "BOOKS", "CHARACTERS", "PROMPTS", "REGRESSION")),
                     (config, ("PROJECTS", "LIBRARY"))):
        for n in names:
            monkeypatch.setattr(m, n, getattr(m, n))                       # put them back after the test
    monkeypatch.setattr(layout, "PROJECTS", proj); monkeypatch.setattr(layout, "BOOKS", proj / "books")
    monkeypatch.setattr(config, "PROJECTS", proj); monkeypatch.setattr(config, "LIBRARY", books)
    new_p, new_b = tmp_path / "Studio" / "projects", tmp_path / "Studio" / "books"
    sp.save_choice(str(new_p), str(new_b))
    sp.use_now(str(new_p), str(new_b))
    saved = json.loads((tmp_path / "cfg" / "paths.json").read_text(encoding="utf-8"))
    assert saved["projects"] == str(new_p.resolve()) and new_p.is_dir() and new_b.is_dir()
    assert sp.PROJECTS == new_p.resolve() and sp.BOOKS == new_b.resolve()
    assert layout.PROJECTS == new_p.resolve() and layout.BOOKS == new_p.resolve() / "books"      # derived paths follow
    assert config.LIBRARY == new_b.resolve() and sp.ROOT != new_p
    assert (proj / "books" / "fox").is_dir() and not (new_p / "books" / "fox").exists()      # nothing moved
    assert "move_on_start" not in saved and not hasattr(sp, "apply_pending_move")


def test_the_routes_report_and_save_the_choice(chosen, tmp_path, monkeypatch):
    from studio_app import data_folders
    from studio_app.api import Request
    from studio_app.common import PlanError
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "cfg.json"))
    st = data_folders._get(Request())
    assert st["in_use"]["projects"] == str(chosen[0]) and not st["chosen"] and st["suggested"]["books"].endswith("books")
    with pytest.raises(PlanError, match="outside the Studio install folder"):
        data_folders._save(Request(body={"projects": str(sp.ROOT / "p"), "books": str(tmp_path / "b")}))
    monkeypatch.setattr(data_folders.studio_paths, "use_now", lambda p, b: None)     # switching is tested above
    out = data_folders._save(Request(body={"projects": str(tmp_path / "P"), "books": str(tmp_path / "B")}))
    assert out["chosen"] and out["saved"]["projects"] == str((tmp_path / "P").resolve()) and (tmp_path / "P").is_dir()


JS = Path(__file__).parent / "js"


@pytest.mark.skipif(not __import__("shutil").which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_the_dialog_asks_with_the_suggestion_browses_saves_and_closes():
    import subprocess
    r = subprocess.run(["node", "datafolders.js"], cwd=JS, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["opened"] and out["projects"].endswith("Studio/projects") and out["books"].endswith("Studio/books")
    assert out["browsed"] == "D:/Films/books" and out["sent"] == {"projects": out["projects"], "books": "D:/Films/books"}
    assert out["closed"] and out["noMove"] and out["markedAsked"]


def test_the_file_menu_opens_the_data_folders():
    html = (Path(__file__).parent.parent / "web" / "index.html").read_text(encoding="utf-8")
    assert 'data-mb-action="file:folders"' in html and '<label for="dfProjects">' in html and '<label for="dfBooks">' in html
    js = (Path(__file__).parent.parent / "web" / "static" / "js" / "menubar.js").read_text(encoding="utf-8")
    assert '"file:folders"' in js


def test_the_dialog_opens_by_itself_only_at_the_first_use(tmp_path, monkeypatch):
    from studio_app import data_folders
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "cfg" / "paths.json"))
    monkeypatch.setenv("STUDIO_ASK_FOLDERS", "1")
    assert data_folders.state()["ask"] is True                      # first use: nothing chosen, never shown
    sp.mark_asked()                                       # shown (then Not now)
    assert data_folders.state()["ask"] is False                     # never by itself again; File > Data Folders still opens it
    assert sp.asked()


def test_a_project_started_from_a_screenplay_or_book_gets_its_pstudio_file(tmp_path):
    import project_manager as pm
    root = tmp_path / "projects"
    (root / "fox").mkdir(parents=True)
    (root / "fox" / "project.json").write_text('{"title": "Fox"}', encoding="utf-8")
    (root / "notaproject").mkdir()
    made = pm.ensure_all_pstudio(root)
    assert [p.name for p in made] == ["fox.pstudio"] and json.loads(made[0].read_text(encoding="utf-8"))["slug"] == "fox"
    assert pm.ensure_all_pstudio(root) == [] and pm.ensure_pstudio(root / "fox") is None          # once only
    src = (Path(__file__).parent.parent / "scripts")
    assert "ensure_pstudio(pdir)" in (src / "screenplay_import.py").read_text(encoding="utf-8")
    assert "ensure_pstudio(pdir)" in (src / "book_ingest.py").read_text(encoding="utf-8")
