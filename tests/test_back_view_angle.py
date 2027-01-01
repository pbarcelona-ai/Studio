"""Step 12: the back view is 180 degrees from the front. It is drawn from the front picture with its angle stated
(turned 45 degrees at a time it stayed a rear 3/4), and the local vision model checks it is seen from directly behind."""
import io
import json
from pathlib import Path

from PIL import Image

from studio_app import routes_post
from studio_app import turnaround_sheet as ts

JS = Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "studio_v2.js"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_ollama(monkeypatch, answer, models=("qwen2.5vl:7b",)):
    monkeypatch.delenv("STUDIO_NO_VISION", raising=False)   # these tests ask the (faked) model
    asked = []

    def urlopen(req, timeout=0):
        url = req if isinstance(req, str) else req.full_url
        if url.endswith("/api/tags"):
            return _Resp(json.dumps({"models": [{"name": m} for m in models]}).encode())
        asked.append(json.loads(req.data))
        return _Resp(json.dumps({"response": answer}).encode())
    monkeypatch.setattr(ts.urllib.request, "urlopen", urlopen)
    return asked


def _png(tmp_path):
    p = tmp_path / "rex_back.png"
    Image.new("RGB", (64, 64), "gray").save(p)
    return p


def test_a_back_seen_directly_behind_passes(tmp_path, monkeypatch):
    asked = _fake_ollama(monkeypatch, "E")
    assert ts.is_straight_back(_png(tmp_path)) is True
    assert asked[0]["model"] == "qwen2.5vl:7b" and asked[0]["images"]


def test_a_back_seen_at_an_angle_fails(tmp_path, monkeypatch):
    _fake_ollama(monkeypatch, "D) rear three-quarter")
    assert ts.camera_side(_png(tmp_path)) == "D"
    assert ts.is_straight_back(_png(tmp_path)) is False


def test_no_vision_model_or_no_answer_is_not_a_failure(tmp_path, monkeypatch):
    _fake_ollama(monkeypatch, "E", models=("qwen3.8:27b",))
    assert ts.is_straight_back(_png(tmp_path)) is None
    _fake_ollama(monkeypatch, "I cannot tell")
    assert ts.is_straight_back(_png(tmp_path)) is None

    monkeypatch.setenv("STUDIO_NO_VISION", "1")
    assert ts.is_straight_back(_png(tmp_path)) is None          # switched off: never asked
    monkeypatch.delenv("STUDIO_NO_VISION")

    def down(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(ts.urllib.request, "urlopen", down)
    assert ts.is_straight_back(_png(tmp_path)) is None
    assert ts.is_straight_back(tmp_path / "missing.png") is None


def test_the_back_is_drawn_with_its_angle_and_checked():
    src = Path(routes_post.__file__).read_text(encoding="utf-8")
    assert 'drawn_back = view == "back"\n' in src
    assert 'turned = "" if insect_back or drawn_back or draw_anew else _turn_ring_view(' in src
    assert '"back": "180-degree back view seen from directly behind' in src
    assert '"three_quarter": "45-degree three-quarter view' in src
    assert 'if view == "back" and out_png.is_file() and turnaround_sheet.is_straight_back(out_png) is False:' in src
    assert "NOT seen from directly behind after 3 tries" in src


def test_the_page_says_the_back_is_drawn_from_the_front():
    js = JS.read_text(encoding="utf-8")
    assert 'back: "front",' in js
    assert '${T11_DRAWN.includes(vk) ? "drawn" : "turned"} from the' in js
    assert "/NOT seen from directly behind/.test(" in js


def test_the_sheet_uses_the_back_view_as_it_is():
    """A sheet whose back panel was drawn on its own lost the pilot's cap: the panel is the back view, or drawn with
    the back view's own prompt when there is none yet."""
    src = Path(routes_post.__file__).read_text(encoding="utf-8")
    assert 'back_view_path = _ring_picture(t_dir, safe, outfit_id, "back")' in src
    assert 'shutil.copy2(back_view_path, p_back)' in src
    assert '"prompt": "(the Back View above, used as it is)"' in src
    assert '"outfit_id": outfit_id, "view": "back",' in src and '"prompt_only": True}))' in src


def test_a_persons_rear_views_take_the_back_views_colours(tmp_path):
    """Three 45-degree turns made a green uniform grey at 225 degrees: a person's rear 3/4 is matched to the back view
    (drawn straight from the front), an animal's views to the front view."""
    src = Path(routes_post.__file__).read_text(encoding="utf-8")
    assert 'elif saved_view in ("back_three_quarter", "back_three_quarter_left"):\n' in src
    assert 'ref = _ring_picture(t_dir, safe, outfit_id, "back")' in src
    grey, green = tmp_path / "rear.png", tmp_path / "back.png"
    for p, col in ((grey, (110, 125, 110)), (green, (60, 120, 50))):
        im = Image.new("RGB", (200, 200), (200, 200, 205))
        im.paste(Image.new("RGB", (60, 140), col), (70, 30))
        im.save(p)
    ts.match_figure_colours(grey, green)
    r, g, b = Image.open(grey).convert("RGB").getpixel((100, 100))
    assert g - r > 35 and g - b > 35                     # green again, not grey
    assert Image.open(grey).convert("RGB").getpixel((5, 5)) == (200, 200, 205)   # the backdrop is left alone


def test_the_hair_is_said_as_the_front_picture_shows_it(tmp_path, monkeypatch):
    """Told only "the same character", the turns restyled a woman's loose waves at 315 degrees, and her record said
    "hair pulled back": every other view now says the front picture's hair; what is not there is left out."""
    asked = _fake_ollama(monkeypatch, "Short, dark brown, wavy, falls to shoulders, parted center, no hat.")
    front = tmp_path / "dot_front.png"
    Image.new("RGB", (64, 64), "gray").save(front)
    assert ts.front_hair(front) == "Short, dark brown, wavy, falls to shoulders, parted center"
    assert ts.front_hair(front) == "Short, dark brown, wavy, falls to shoulders, parted center"
    assert len(asked) == 1                                    # asked once per picture, then kept in _hair.json
    Image.new("RGB", (64, 64), "white").save(front)           # a new front picture is asked again
    ts.front_hair(front)
    assert len(asked) == 2
    _fake_ollama(monkeypatch, "Short, brown, straight, no parting, wears a blue cap.")
    other = tmp_path / "max_front.png"
    Image.new("RGB", (64, 64), "blue").save(other)
    assert ts.front_hair(other) == "Short, brown, straight, wears a blue cap"
    src = Path(routes_post.__file__).read_text(encoding="utf-8")
    assert 'the same character with the same clothes and exactly the same hair: "' in src
    assert 'Exactly the same hair as the reference image: {picture_hair}.' in src


def test_the_pictures_hair_wins_over_the_descriptions():
    assert ts.without_hair("a woman, average build, hair pulled back, warm eyes, wearing a white blouse") == \
        "a woman, average build, warm eyes, wearing a white blouse"
    src = Path(routes_post.__file__).read_text(encoding="utf-8")
    assert "subj_desc = turnaround_sheet.without_hair(clean_desc or desc) if picture_hair else (clean_desc or desc)" in src


def test_the_left_side_is_drawn_like_the_right():
    """Turned three times in a row, a woman's loose waves became a sleek bob by 225 degrees: the 315 and 270 views
    are drawn from the front with their angle stated, facing right; the 225 is one turn from the 270."""
    src = Path(routes_post.__file__).read_text(encoding="utf-8")
    assert 'DRAWN_VIEWS = ("three_quarter", "profile", "back", "three_quarter_left", "profile_left")' in src
    assert "drawn_left = view in _LEFT_OF and not quadruped" in src
    assert '"three_quarter_left": "315-degree three-quarter view' in src and '"profile_left": "strict 270-degree side profile view' in src
    assert "facing {'right' if view in _LEFT_OF else 'left'}" in src
    js = JS.read_text(encoding="utf-8")
    assert 'const T11_DRAWN = ["three_quarter", "profile", "back", "three_quarter_left", "profile_left"];' in js
