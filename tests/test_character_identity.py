"""Tests for character identity control: canonical matching, costume refs, and twin/non-twin rules."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import character_identity as ci
from studio_app import routes_post as rp


def test_canonical_character_key_groups_scene_variants_but_not_titles():
    cast = [
        "SAM",
        "CAPTAIN SAM",
        "SAM (CRAYON-MARKED)",
        "REX",
        "FIRST OFFICER REX",
        "Dad (offstage)",
        "Mom",
        "Sam's Mom",
        "Mr. Smith",
        "Mrs. Smith",
        "King Arthur",
        "Queen Guinevere",
    ]
    assert ci.canonical_character_key("SAM", known_names=cast) == "sam"
    assert ci.canonical_character_key("SAM (CRAYON-MARKED)", known_names=cast) == "sam"
    assert ci.same_character("SAM", "SAM (CRAYON-MARKED)", known_names=cast) is True
    assert ci.same_character("SAM", "SAM - SPACESUIT", known_names=cast) is True

    # A title, rank or age in front of a name is a character of its own (2026-12-24)
    assert ci.canonical_character_key("CAPTAIN SAM", known_names=cast) == "captain_sam"
    assert ci.same_character("SAM", "CAPTAIN SAM", known_names=cast) is False
    assert ci.same_character("REX", "FIRST OFFICER REX", known_names=cast) is False
    assert ci.same_character("SAM", "STARSHIP CAPTAIN SAM", known_names=cast) is False
    assert ci.same_character("SAM", "Young Sam", known_names=cast) is False

    # An article is not part of a name
    assert ci.same_character("Panther", "The Panther", known_names=["Panther"]) is True

    # Must NEVER merge distinct people (possessives, gendered titles, family relations)
    assert ci.same_character("SAM", "Sam's Mom", known_names=cast) is False
    assert ci.same_character("SAM", "Mom", known_names=cast) is False
    assert ci.same_character("Mr. Smith", "Mrs. Smith", known_names=cast) is False
    assert ci.same_character("King Arthur", "Queen Guinevere", known_names=cast) is False
    assert ci.same_character("SAM", "REX", known_names=cast) is False


def test_a_bare_name_still_finds_a_titled_book_name():
    links = ci.auto_alias_links(["Inspector Hale", "Sam"])
    assert links.get("hale") == "Inspector Hale"
    assert ci.auto_alias_links(["Captain Sam", "Sam"]) == {}          # Sam is a character of his own


def test_titled_forms_are_found_but_stay_their_own_character():
    assert ci.is_titled_form("CAPTAIN SAM", "SAM") is True
    assert ci.is_titled_form("STARSHIP CAPTAIN SAM", "Sam") is True
    assert ci.is_titled_form("FIRST OFFICER REX (WET)", "REX") is True
    assert ci.is_titled_form("Brave Sam", "SAM") is False          # a description, not a title
    assert ci.is_titled_form("Sam's Mom", "SAM") is False
    assert ci.is_titled_form("SAM", "SAM") is False
    assert ci.same_character("CAPTAIN SAM", "SAM", known_names=["SAM", "CAPTAIN SAM"]) is False


def test_manual_identity_overrides_link_and_unlink(tmp_path):
    # Link completely different alias names ("Bruce Wayne" -> "Batman")
    links = ci.save_identity_override(tmp_path, "Batman", "Bruce Wayne")
    assert ci.same_character("Batman", "Bruce Wayne", overrides=links) is True

    # Link a titled name back to its person by hand
    links = ci.save_identity_override(tmp_path, "CAPTAIN SAM", "SAM")
    assert ci.same_character("SAM", "CAPTAIN SAM", overrides=links) is True

    # Force two normally-linked names to stay independent via "__self__"
    links = ci.save_identity_override(tmp_path, "SAM (CRAYON-MARKED)", "__self__")
    assert ci.same_character("SAM", "SAM (CRAYON-MARKED)", overrides=links) is False

    # Reset back to Auto
    links = ci.save_identity_override(tmp_path, "SAM (CRAYON-MARKED)", "")
    assert ci.same_character("SAM", "SAM (CRAYON-MARKED)", overrides=links) is True
    links = ci.save_identity_override(tmp_path, "CAPTAIN SAM", "")
    assert ci.same_character("SAM", "CAPTAIN SAM", overrides=links) is False


def test_explicit_twin_relationship_requires_explicit_twin_text():
    # Two boys with similar descriptions but NO mention of twins -> NOT twins
    assert ci.explicit_twin_relationship(
        "TOMMY", "5-year-old boy with brown hair and brown eyes",
        "SAMMY", "5-year-old boy with brown hair and brown eyes",
    ) is False

    # Explicitly mentions twin + sibling name -> twins allowed
    assert ci.explicit_twin_relationship(
        "ALEX", "8-year-old boy with freckles",
        "MAX", "Alex's identical twin brother wearing a green hoodie",
    ) is True

    # Both descriptions explicitly say they are twins -> twins allowed
    assert ci.explicit_twin_relationship(
        "LUNA", "10-year-old twin girl in blue dress",
        "STELLA", "10-year-old twin girl in yellow dress",
    ) is True

    # Mentioning "twin" for a DIFFERENT character does not make unrelated characters twins
    assert ci.explicit_twin_relationship(
        "ALEX", "8-year-old boy, twin brother of Max",
        "MOM", "adult woman with dark hair in apron",
    ) is False


def test_find_canonical_character_refs_uses_existing_variant_picture(tmp_path):
    t_dir = tmp_path / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    marked_front = t_dir / f"{ci.safe_char_slug('SAM (CRAYON-MARKED)')}_front.png"
    marked_front.write_bytes(b"\x89PNG\r\n\x1a\n" + b"sam-marked" * 30)
    cap_front = t_dir / "captain_sam_front.png"
    cap_front.write_bytes(b"\x89PNG\r\n\x1a\n" + b"captain-sam" * 30)
    dot_front = t_dir / "dot_front.png"
    dot_front.write_bytes(b"\x89PNG\r\n\x1a\n" + b"dot" * 30)

    cast = ["SAM", "CAPTAIN SAM", "SAM (CRAYON-MARKED)", "DOT"]
    refs = ci.find_canonical_character_refs(t_dir, "SAM", known_names=cast)
    assert [r[0] for r in refs] == [marked_front]                     # never Captain Sam's picture

    # Must NEVER leak another distinct character's picture
    refs_rex = ci.find_canonical_character_refs(t_dir, "REX", known_names=cast + ["REX"])
    assert refs_rex == []


def test_turnaround_render_uses_existing_character_picture_for_costume_change(tmp_path, monkeypatch):
    proj_dir = tmp_path / "demo_book"
    t_dir = proj_dir / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    marked_front = t_dir / f"{ci.safe_char_slug('SAM (CRAYON-MARKED)')}_front.png"
    marked_front.write_bytes(b"\x89PNG\r\n\x1a\n" + b"sam-marked" * 40)
    (t_dir / "captain_sam_front.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"captain-sam" * 40)

    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": proj_dir)
    monkeypatch.setattr(
        rp,
        "_load_project_cast_profiles",
        lambda slug, pd: [
            {"name": "CAPTAIN SAM", "desc": "5-year-old boy in gold tunic"},
            {"name": "SAM", "desc": "5-year-old boy in brown t-shirt and jeans"},
            {"name": "SAM (CRAYON-MARKED)", "desc": "5-year-old boy with red crayon smudge"},
        ],
    )

    seen: list[dict] = []

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, engine="auto", **kw):
        seen.append({"prompt": prompt, "ref_images": list(ref_images or []), **kw})
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"sam-jeans" * 40)
        return "sd_cli:flux2-klein-4b"

    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_render)

    req = SimpleNamespace(body={
        "project": "demo_book",
        "character": "SAM",
        "view": "front",
        "desc": "5-year-old boy, brown t-shirt, blue jeans, white socks",
    })
    res = rp._v2_turnaround_render(req)  # type: ignore[arg-type]
    assert res["status"] == "ok"
    assert res["refs_used"] == 1
    assert res["character_control"]["canonical_id"] == "sam"
    assert res["character_control"]["reference_reason"] == "same_character_costume_change"
    assert seen[0]["ref_images"] == [marked_front]
    assert seen[0]["require_ref"] is True


def test_turnaround_render_non_twin_distinctness_triggers_retry_when_too_similar(tmp_path, monkeypatch):
    import cv2
    import numpy as np

    proj_dir = tmp_path / "demo_book"
    t_dir = proj_dir / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)

    # Create a synthetic portrait for ALICE on a light-gray studio backdrop
    def _make_portrait(path: Path, face_bgr: tuple[int, int, int], hair_bgr: tuple[int, int, int], square: bool = False) -> None:
        img = np.full((256, 256, 3), 220, dtype=np.uint8)
        if square:
            cv2.rectangle(img, (84, 34), (172, 118), face_bgr, -1)
            cv2.rectangle(img, (80, 24), (176, 56), hair_bgr, -1)
        else:
            cv2.circle(img, (128, 76), 40, face_bgr, -1)
            cv2.ellipse(img, (128, 48), (44, 24), 0, 180, 360, hair_bgr, -1)
        cv2.circle(img, (112, 74), 5, (20, 20, 20), -1)
        cv2.circle(img, (144, 74), 5, (20, 20, 20), -1)
        cv2.rectangle(img, (92, 120), (164, 230), (180, 80, 40), -1)
        ok, buf = cv2.imencode(".png", img)
        assert ok
        path.write_bytes(buf.tobytes())

    alice_front = t_dir / "alice_front.png"
    _make_portrait(alice_front, face_bgr=(165, 195, 235), hair_bgr=(45, 70, 110), square=False)

    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": proj_dir)
    monkeypatch.setattr(
        rp,
        "_load_project_cast_profiles",
        lambda slug, pd: [
            {"name": "ALICE", "desc": "8-year-old girl"},
            {"name": "BETH", "desc": "8-year-old girl"},  # NOT described as a twin!
        ],
    )

    attempts = {"n": 0}

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, engine="auto", **kw):
        attempts["n"] += 1
        assert not ref_images  # Must NEVER use non-twin Alice as reference!
        assert "twin" in str(kw.get("extra_negative", ""))
        if attempts["n"] == 1:
            # First render accidentally looks identical to Alice
            _make_portrait(out_png, face_bgr=(165, 195, 235), hair_bgr=(45, 70, 110), square=False)
        else:
            # Auto-diversified retry produces a visibly different character
            _make_portrait(out_png, face_bgr=(95, 125, 175), hair_bgr=(25, 25, 30), square=True)
        return "sd_cli:z-image-turbo"

    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_render)

    req = SimpleNamespace(body={
        "project": "demo_book",
        "character": "BETH",
        "view": "front",
        "desc": "8-year-old girl in green sweater",
    })
    res = rp._v2_turnaround_render(req)  # type: ignore[arg-type]
    assert res["status"] == "ok"
    assert res["refs_used"] == 0
    assert attempts["n"] == 2
    assert res["character_control"]["distinctness"]["diversified_retry"] is True
    assert res["character_control"]["distinctness"]["distinct"] is True


def test_turnaround_render_allows_explicit_twin_likeness(tmp_path, monkeypatch):
    proj_dir = tmp_path / "twin_book"
    t_dir = proj_dir / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    alex_front = t_dir / "alex_front.png"
    alex_front.write_bytes(b"\x89PNG\r\n\x1a\n" + b"alex-twin" * 40)

    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": proj_dir)
    monkeypatch.setattr(
        rp,
        "_load_project_cast_profiles",
        lambda slug, pd: [
            {"name": "ALEX", "desc": "8-year-old boy with curly red hair, twin brother of Max"},
            {"name": "MAX", "desc": "8-year-old identical twin brother of Alex, wearing green jacket"},
        ],
    )

    seen: list[dict] = []

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, engine="auto", **kw):
        seen.append({"ref_images": list(ref_images or []), **kw})
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"max-twin" * 40)
        return "sd_cli:flux2-klein-4b"

    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_render)

    req = SimpleNamespace(body={
        "project": "twin_book",
        "character": "MAX",
        "view": "front",
        "desc": "8-year-old identical twin brother of Alex, wearing green jacket",
    })
    res = rp._v2_turnaround_render(req)  # type: ignore[arg-type]
    assert res["status"] == "ok"
    assert res["character_control"]["reference_reason"] == "explicit_twin"
    assert res["character_control"]["twin_allowed_with"] == ["ALEX"]
    assert seen[0]["ref_images"] == [alex_front]
    assert seen[0]["require_ref"] is True


def test_a_card_that_says_identical_to_another_is_drawn_from_its_picture(tmp_path, monkeypatch):
    t_dir = tmp_path / "book" / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    rex = t_dir / "rex_front.png"
    rex.write_bytes(b"\x89PNG\r\n\x1a\n" + b"rex" * 80)
    card = "a black dog, identical to REX except for a solid blue vest"
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": tmp_path / "book")
    monkeypatch.setattr(rp, "_load_project_cast_profiles",
                        lambda slug, pd: [{"name": "REX", "desc": "a black dog, red collar"}, {"name": "FIRST OFFICER REX", "desc": card}])
    seen: list[list] = []

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, engine="auto", **kw):
        seen.append(list(ref_images or []))
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"officer" * 40)
        return "sd_cli:flux2-klein-4b"

    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_render)
    rp._v2_turnaround_render(SimpleNamespace(body={"project": "book", "character": "FIRST OFFICER REX", "view": "front", "desc": card}))
    assert seen[0] == [rex]


def test_a_titled_character_borrows_the_face_only_when_linked_in_step_11(tmp_path, monkeypatch):
    """2027-01-01, the user's rule: CAPTAIN SAM is a character of its own; Step 12 draws it with Sam's face only when the
    two are linked in Step 11, and then in its own card's clothes."""
    import json
    import cast_ids
    proj = tmp_path / "book"
    t_dir = proj / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    sam = t_dir / "sam_front.png"
    sam.write_bytes(b"\x89PNG\r\n\x1a\n" + b"sam" * 80)
    cards = proj / "steps" / "11_cast" / "characters"
    cards.mkdir(parents=True)
    for n in ("SAM", "CAPTAIN SAM"):
        (cards / f"{n.lower().replace(' ', '_')}.json").write_text(json.dumps({"name": n}), encoding="utf-8")
    monkeypatch.setattr(rp, "pdir", lambda slug, kind="book": proj)
    monkeypatch.setattr(rp, "_load_project_cast_profiles", lambda slug, pd: [
        {"name": "SAM", "desc": "5-year-old boy in a brown t-shirt"},
        {"name": "CAPTAIN SAM", "desc": "5-year-old boy in a gold starship tunic"}])
    seen: list[tuple[list, str]] = []

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, engine="auto", **kw):
        seen.append((list(ref_images or []), prompt))
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"captain" * 40)
        return "sd_cli:flux2-klein-4b"

    monkeypatch.setattr(rp, "_render_keyframe_local_or_gemini", fake_render)
    body = {"project": "book", "character": "CAPTAIN SAM", "view": "front", "desc": "5-year-old boy in a gold starship tunic"}
    res = rp._v2_turnaround_render(SimpleNamespace(body=dict(body)))
    assert seen[0][0] == [] and res["character_control"]["reference_reason"] != "same_character_costume_change"
    (t_dir / "captain_sam_front.png").unlink()

    cast_ids.set_link(proj, "CAPTAIN SAM", "SAM")
    res = rp._v2_turnaround_render(SimpleNamespace(body=dict(body)))
    assert seen[-1][0] == [sam]                                        # Sam's face
    assert res["character_control"]["reference_reason"] == "same_character_costume_change"
    assert "gold starship tunic" in seen[-1][1]                        # in Captain Sam's own clothes
