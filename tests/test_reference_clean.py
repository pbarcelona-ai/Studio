"""#7: a reference's caption and credit bands are cut off, published art is reported, and franchise names never reach
a description or a keyframe prompt."""
from PIL import Image

from studio_app import reference_clean


def test_franchise_names_are_taken_out():
    t = "A starship bridge with NX02 ENTERPRISE decals, LCARS consoles and a curved viewscreen."
    assert reference_clean.strip_franchise(t) == "A starship bridge with decals, consoles and a curved viewscreen."


def test_a_caption_band_is_cut_and_a_credit_reported(tmp_path):
    png = tmp_path / "bridge.png"
    Image.new("RGB", (200, 100), "gray").save(png)
    ask = lambda p: [{"words": "U.S.S. ENTERPRISE NCC-1701-E Deck 01", "where": "top", "band_pct": 6},
                     {"words": "Star Trek fan art by Donny Versiga", "where": "bottom", "band_pct": 5}]
    rep = reference_clean.clean(png, "donny-versiga-tng-bridge.jpg", ask=ask)
    assert rep["cropped"] == {"top": 7, "bottom": 6}
    assert Image.open(png).size == (200, 87)
    assert any("published artwork" in n for n in rep["notes"])


def test_no_vision_model_says_so(tmp_path):
    png = tmp_path / "a.png"
    Image.new("RGB", (50, 50)).save(png)
    rep = reference_clean.clean(png, ask=lambda p: None)
    assert rep["checked"] is False and "Not checked" in rep["notes"][0]
