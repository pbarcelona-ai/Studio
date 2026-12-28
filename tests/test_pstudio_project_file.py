import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import open_pstudio  # noqa: E402
import project_manager  # noqa: E402


def test_new_open_save_and_save_as_create_minimal_pstudio_file(tmp_path):
    books_root = tmp_path / "projects" / "books"
    books_lib = tmp_path / "books"
    books_lib.mkdir(parents=True)

    created = project_manager.new_project(
        "My Test Film",
        story_text="A fox runs across a field.",
        books_root=books_root,
        books_lib=books_lib,
    )
    slug = created["project"]["slug"]
    pdir = books_root / slug
    pf = pdir / f"{slug}.pstudio"
    assert pf.is_file()
    data = json.loads(pf.read_text(encoding="utf-8"))
    assert data["type"] == "pistachios_studio_project"
    assert data["slug"] == slug
    assert data["name"] == "My Test Film"
    assert set(data.keys()) == {"schema_version", "type", "slug", "name", "project_dir", "settings", "settings_mark"}

    parsed = project_manager.read_pstudio_file(pf)
    assert parsed["slug"] == slug

    cloned = project_manager.save_project_as(
        slug,
        "My Test Film Copy",
        books_root=books_root,
        books_lib=books_lib,
    )
    cslug = cloned["project"]["slug"]
    cdir = books_root / cslug
    assert (cdir / f"{cslug}.pstudio").is_file()
    assert not (cdir / f"{slug}.pstudio").exists()


def test_open_pstudio_opens_running_session_url(tmp_path, monkeypatch):
    pf = tmp_path / "demo_film.pstudio"
    pf.write_text(json.dumps({"slug": "demo_film", "name": "Demo Film"}), encoding="utf-8")

    opened_urls = []
    monkeypatch.setattr(open_pstudio, "_running_session_url", lambda slug: f"http://127.0.0.1:8765/?t=abc&project={slug}")
    monkeypatch.setattr(open_pstudio.webbrowser, "open", lambda u: opened_urls.append(u) or True)

    rc = open_pstudio.main([str(pf)])
    assert rc == 0
    assert opened_urls == ["http://127.0.0.1:8765/?t=abc&project=demo_film"]


def test_list_projects_only_includes_pstudio_projects(tmp_path):
    books_root = tmp_path / "projects" / "books"
    books_lib = tmp_path / "books"
    books_root.mkdir(parents=True)
    books_lib.mkdir(parents=True)

    # Unstarted book in books/ should NOT appear in Open Project
    (books_lib / "unstarted_book.txt").write_text("Once upon a time.", encoding="utf-8")
    # Folder without .pstudio should NOT appear in Open Project
    (books_root / "no_pstudio_dir").mkdir()

    # Project created with .pstudio SHOULD appear
    project_manager.new_project("Saved Film", story_text="Hero story.", books_root=books_root, books_lib=books_lib)

    listed = project_manager.list_projects(books_root=books_root, books_lib=books_lib)
    slugs = [p["slug"] for p in listed["projects"]]
    assert slugs == ["saved_film"]
    assert listed["projects"][0]["pstudio_file"] == "saved_film.pstudio"


def test_open_any_file_handles_pstudio_existing_and_new_project(tmp_path):
    import base64

    books_root = tmp_path / "projects" / "books"
    books_lib = tmp_path / "books"
    books_root.mkdir(parents=True)
    books_lib.mkdir(parents=True)

    # 1. Opening a new .fountain file with no existing project -> creates new project + .pstudio
    script_b64 = base64.b64encode(b"INT. LAB - DAY\n\nA fox runs.\n").decode("ascii")
    res_new = project_manager.open_any_file(
        "Space_Chase.fountain",
        script_b64,
        books_root=books_root,
        books_lib=books_lib,
    )
    assert res_new["created"] is True
    assert res_new["kind"] == "new_project"
    assert res_new["project"]["slug"] == "space_chase"
    assert (books_root / "space_chase" / "space_chase.pstudio").is_file()

    # 2. Opening another file with the same project name -> opens existing project instead of recreating
    res_existing = project_manager.open_any_file(
        "Space_Chase.txt",
        base64.b64encode(b"Updated text").decode("ascii"),
        books_root=books_root,
        books_lib=books_lib,
    )
    assert res_existing["created"] is False
    assert res_existing["kind"] == "existing_project"
    assert res_existing["project"]["slug"] == "space_chase"

    # 3. Opening a .pstudio file -> opens the associated project
    pstudio_bytes = (books_root / "space_chase" / "space_chase.pstudio").read_bytes()
    res_pstudio = project_manager.open_any_file(
        "space_chase.pstudio",
        base64.b64encode(pstudio_bytes).decode("ascii"),
        books_root=books_root,
        books_lib=books_lib,
    )
    assert res_pstudio["created"] is False
    assert res_pstudio["kind"] == "pstudio"
    assert res_pstudio["project"]["slug"] == "space_chase"


