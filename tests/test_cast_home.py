"""Step 10 keeps everything it saves in its own folder, <project>/steps/10_cast/: the character dossiers, its data
files, its reference pictures and one prompt file per character prompt (scripts/studio_app/step_home.py)."""
from __future__ import annotations

import json
from pathlib import Path

import character_tokens
from conftest import TOKEN
from studio_app import step_home


def _old_project(tmp_path: Path, monkeypatch) -> Path:
    """A project laid out the old way: dossiers in projects/characters/<p>/, data files in the project, pictures in
    assets/cast_refs/."""
    root = tmp_path / "projects"
    monkeypatch.setattr(character_tokens, "CHARACTERS_ROOT", root / "characters")
    pd = root / "books" / "demo"
    (pd / "assets" / "cast_refs").mkdir(parents=True)
    (pd / "assets" / "cast_refs" / "fox_ref.png").write_bytes(b"png")
    chars = root / "characters" / "demo"
    chars.mkdir(parents=True)
    (chars / "fox.json").write_text(json.dumps({
        "name": "FOX", "series": "demo", "description": "small red fox", "visual_token": "small red fox",
        "clothing": "blue scarf", "reference_images": ["projects/books/demo/assets/cast_refs/fox_ref.png"]}), encoding="utf-8")
    (pd / "cast_removed.json").write_text(json.dumps({"removed": ["cub"]}), encoding="utf-8")
    (pd / "step10_appearance_locks.json").write_text(json.dumps({"fox": {"chosen": "sleek red fox, white tail tip"}}),
                                                     encoding="utf-8")
    (pd / "wardrobe_states.json").write_text(json.dumps({"FOX": [{"scenes": "S003-S005", "location": "Kitchen",
                                                                   "wardrobe": "wet fur, muddy paws"}]}), encoding="utf-8")
    (pd / "cast_notes.json").write_text(json.dumps({"refs": ["/file/demo/assets/cast_refs/fox_ref.png"]}), encoding="utf-8")
    return pd


def test_an_old_project_moves_into_the_step_folder(tmp_path, monkeypatch):
    pd = _old_project(tmp_path, monkeypatch)
    assert character_tokens.load_character("demo", "FOX")["description"] == "small red fox"   # found in the old place
    assert step_home.ensure_cast_home(pd, character_tokens.CHARACTERS_ROOT / "demo")         # what the Studio does at start
    ch = character_tokens.load_character("demo", "FOX")
    home = pd / "steps" / "10_cast"
    assert ch["reference_images"] == ["projects/books/demo/steps/10_cast/pictures/fox_ref.png"]
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file()) == [
        "cast_removed.json", "characters/fox.json", "pictures/fox_ref.png",
        "prompts/FOX - appearance lock.txt", "prompts/FOX - character prompt.txt",
        "prompts/FOX - wardrobe, scenes S003-S005 at Kitchen.txt",
        "step10_appearance_locks.json", "wardrobe_states.json"]
    assert not (pd / "assets" / "cast_refs").exists() and not (pd / "cast_removed.json").exists()
    assert not (character_tokens.CHARACTERS_ROOT / "demo").exists()
    assert "/file/demo/steps/10_cast/pictures/fox_ref.png" in (pd / "cast_notes.json").read_text(encoding="utf-8")
    prompt = (home / "prompts" / "FOX - character prompt.txt").read_text(encoding="utf-8")
    assert "small red fox" in prompt and "Clothing: blue scarf" in prompt
    assert (home / "prompts" / "FOX - wardrobe, scenes S003-S005 at Kitchen.txt").read_text(encoding="utf-8").strip() \
        == "wet fur, muddy paws"
    assert "demo" in character_tokens.list_series()
    assert step_home.data_file(pd, "cast_removed.json") == home / "cast_removed.json"
    assert step_home.data_file(pd, "props_backdrops.json") == pd / "steps" / "09_props" / "props_backdrops.json"  # Step 09's
    assert step_home.data_file(pd, "project.json") == pd / "project.json"                      # the project's own


def test_saving_again_replaces_and_removes_the_characters_files(tmp_path, monkeypatch):
    pd = _old_project(tmp_path, monkeypatch)
    step_home.ensure_cast_home(pd, character_tokens.CHARACTERS_ROOT / "demo")
    prompts = pd / "steps" / "10_cast" / "prompts"
    (prompts / "FOX.txt").write_text("the old one-file prompt", encoding="utf-8")
    ws = pd / "steps" / "10_cast" / "wardrobe_states.json"
    ws.write_text(json.dumps({"FOX": [{"scenes": "S009", "location": "", "wardrobe": "rain coat"}]}), encoding="utf-8")
    step_home.write_character_prompts(pd, "demo", "fox")                     # lower-case key: dossier spelling is used
    assert sorted(p.name for p in prompts.glob("*.txt")) == [
        "FOX - appearance lock.txt", "FOX - character prompt.txt", "FOX - wardrobe, scenes S009.txt"]
    (prompts / "FOX (reference).txt").write_text("what the picture shows", encoding="utf-8")
    (prompts / "FOXGLOVE - character prompt.txt").write_text("another character", encoding="utf-8")
    assert step_home.remove_character_prompts(pd, "FOX") == 4
    assert [p.name for p in prompts.glob("*.txt")] == ["FOXGLOVE - character prompt.txt"]


def test_old_picture_links_still_load(server, project_tree, tmp_path):
    pics = tmp_path / "demo" / "steps" / "10_cast" / "pictures"
    pics.mkdir(parents=True)
    (pics / "fox_ref.png").write_bytes(b"png")
    for url in ("/file/demo/assets/cast_refs/fox_ref.png", "/file/demo/steps/10_cast/pictures/fox_ref.png"):
        status, _h, body = server.request("GET", f"{url}?t={TOKEN}")
        assert status == 200 and body == b"png", url
    assert server.request("GET", f"/file/demo/assets/cast_refs/missing.png?t={TOKEN}")[0] == 404
    assert server.request("GET", f"/file/demo/assets/cast_refs/../../../outside.png?t={TOKEN}")[0] == 404
