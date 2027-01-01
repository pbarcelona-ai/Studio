"""Step 12: the prompt of a picture can be typed and saved, and the drawing sends it as written; a typed description
replaces the whole text shown (its old notes are not added back after it)."""
import json
from pathlib import Path

import pytest

from studio_app import routes_post
from studio_app import turnaround_prompts as tp
from studio_app.api import Request
from studio_app.common import PlanError

JS = Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "studio_v2.js"


def _save(pd, monkeypatch, picture, text, name="SAM", outfit="outfit1"):
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": pd)
    return tp._v2_turnaround_prompt_save(Request(body={"project": "film", "character": name, "outfit_id": outfit,
                                                       "picture": picture, "text": text}))


def test_a_typed_prompt_is_kept_with_its_negative_split_off(tmp_path, monkeypatch):
    assert _save(tmp_path, monkeypatch, "front", "Sam in a red cape, front view.\r\n\r\nNegative: blurry, two heads")["hand"]
    assert tp.hand(tmp_path, "Sam", "OUTFIT1", "front") == {"prompt": "Sam in a red cape, front view.",
                                                            "negative": "blurry, two heads"}
    assert tp.hand(tmp_path, "SAM", "outfit2", "front") is None          # each outfit has its own
    assert tp.hand(tmp_path, "SAM", "outfit1", "profile") is None        # and each picture


def test_an_empty_text_goes_back_to_studios_prompt(tmp_path, monkeypatch):
    _save(tmp_path, monkeypatch, "front", "Sam in a red cape.")
    assert not _save(tmp_path, monkeypatch, "front", "")["hand"]
    assert tp.hand(tmp_path, "SAM", "outfit1", "front") is None
    assert tp.HAND not in json.loads((tmp_path / tp.FILE).read_text(encoding="utf-8"))


def test_the_kept_prompts_of_drawn_pictures_stay(tmp_path, monkeypatch):
    tp.keep(tmp_path, tmp_path / "sam_front.png", [{"prompt": "drawn with this"}], "model-x")
    _save(tmp_path, monkeypatch, "front", "Sam in a red cape.")
    data = json.loads((tmp_path / tp.FILE).read_text(encoding="utf-8"))
    assert data["sam_front.png"]["text"] == "drawn with this"


@pytest.mark.parametrize("picture,text", [("sheet", "three panels"), ("nonsense", "x"), ("front", "Negative: blurry")])
def test_a_prompt_that_cannot_be_typed_is_refused(tmp_path, monkeypatch, picture, text):
    with pytest.raises(PlanError):
        _save(tmp_path, monkeypatch, picture, text)


def test_a_turned_view_keeps_its_camera_move_and_takes_the_typed_words():
    shown = ("Turned from the 90° side view (Angles app): Rotate the camera 45 degrees to the right. Rex in a blue vest.\n"
             "Turned from the view before (Angles app): Rotate the camera 45 degrees to the right. Rex in a blue vest.")
    assert tp.ring_details(shown) == "Rex in a blue vest."
    assert tp.ring_details("Rex in a blue vest, plain backdrop.") == "Rex in a blue vest, plain backdrop."


def test_a_turned_views_box_holds_only_the_words_so_a_typed_text_reads_back_as_typed():
    """Rex's back is the rear 3/4 turned by the Angles app: the move stood at the top of the box, so the typed words
    after it looked like the old prompt (the save seemed lost)."""
    typed = "Keep the exact same dog (REX), seen from directly behind."
    shown = f"Turned from the 135° rear 3/4 view (Angles app): Rotate the camera 45 degrees to the right. {typed}"
    assert tp.split_turn(shown) == ("Turned from the 135° rear 3/4 view (Angles app): Rotate the camera 45 degrees to the right.",
                                    typed)
    assert tp.split_turn("A boy in a red cape.\n\nNegative: blurry") == ("", "A boy in a red cape.\n\nNegative: blurry")
    js = JS.read_text(encoding="utf-8")
    assert "v2-turn-prompt__move" in js and "row.next.head" in js


def test_the_drawing_routes_use_the_typed_prompt():
    src = (Path(routes_post.__file__)).read_text(encoding="utf-8")
    assert 'hand = turnaround_prompts.hand(pd, char_name, outfit_id, view)' in src
    assert 'prompt, combined_neg = hand["prompt"], hand["negative"]' in src
    assert 'hand_details=turnaround_prompts.ring_details(hand["prompt"]) if hand else ""' in src
    assert 'details = hand_details or ' in src
    assert 'turnaround_prompts.hand(pd, name, str(r.body.get("outfit_id") or "default"), "canvas")' in src
    assert 'turnaround_prompts.hand(pd, name, str(r.body.get("outfit_id") or "default"), "expressions")' in src


def test_the_page_can_edit_save_and_reset_a_prompt():
    js = JS.read_text(encoding="utf-8")
    assert "function editV2TurnPrompt(box)" in js and "async function saveV2TurnPrompt(box, text)" in js
    assert '"/api/v2_turnaround_prompt_save"' in js
    assert "if (box.dataset.editing) return;" in js                     # a reload does not wipe what is being typed
    assert 'saveV2TurnPrompt(box, "")' in js                            # Use Studio's prompt


def test_a_typed_description_replaces_the_old_notes(tmp_path, monkeypatch):
    saved = {}
    ch = {"name": "SAM", "description": "a boy, brown hair", "visual_token": "a boy, brown hair", "clothing": "jeans",
          "consistency_notes": "a five-year-old boy, brown hair, round cheeks"}
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": tmp_path)
    monkeypatch.setattr(routes_post.character_tokens, "load_character", lambda slug, name: dict(ch))
    monkeypatch.setattr(routes_post.character_tokens, "save_character", lambda c: saved.update(c) or tmp_path / "sam.json")
    routes_post._v2_turnaround_text_save(Request(body={"project": "film", "character": "SAM", "text": "a boy with red hair"}))
    assert saved["description"] == saved["consistency_notes"] == "a boy with red hair"
    assert saved["clothing"] == ""


def test_a_typed_prompt_on_a_turned_view_draws_it_anew_from_the_front(tmp_path, monkeypatch):
    """2027-01-01, the user's choice: a prompt typed on a turned view (the rear 3/4) draws that view anew from the front
    picture with the typed words; left empty, the view is turned from its neighbour as before."""
    t_dir = tmp_path / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    front = t_dir / "sam_front.png"
    front.write_bytes(b"\x89PNG\r\n\x1a\n" + b"front" * 80)
    monkeypatch.setattr(routes_post, "pdir", lambda slug, kind="book": tmp_path)
    monkeypatch.setattr(routes_post, "_load_project_cast_profiles", lambda slug, pd: [{"name": "SAM", "desc": "a boy in a red cape"}])
    turned, drawn = [], []
    monkeypatch.setattr(routes_post, "_turn_ring_view", lambda *a, **k: turned.append(a[4]) or "comfyui:angles (turned 45 degrees)")

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, engine="auto", **kw):
        drawn.append((prompt, list(ref_images or []), kw.get("require_ref")))
        out_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"rear" * 80)
        return "sd_cli:flux2-klein-4b"
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake_render)
    body = {"project": "film", "character": "SAM", "view": "back_three_quarter", "desc": "a boy in a red cape"}

    res = routes_post._v2_turnaround_render(Request(body=dict(body)))
    assert turned == ["back_three_quarter"] and drawn == [] and "turned" in res["model"]        # empty: turned as before

    typed = "Sam seen from behind and to the right, the red cape hanging down his back."
    for saved in (typed, f"Turned from the 90° side view (Angles app): Rotate the camera 45 degrees to the right. {typed}"):
        _save(tmp_path, monkeypatch, "back_three_quarter", saved, outfit="default")
        routes_post._v2_turnaround_render(Request(body=dict(body)))
        assert drawn[-1] == (typed, [front], True)                    # the typed words alone, from the front picture
    assert turned == ["back_three_quarter"]                           # never turned once a prompt is typed
