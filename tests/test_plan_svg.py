"""A floor plan made an SVG from a picture or a PDF (plan_svg.py), for Step 13's Room layout."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import plan_svg  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"


def _drawn(path: Path, text: str = "KITCHEN 4.2 x 3.6") -> Path:
    im = Image.new("RGB", (1000, 800), "white")
    g = ImageDraw.Draw(im)
    g.rectangle([50, 50, 950, 750], outline="black", width=12)
    g.line([500, 50, 500, 330], fill="black", width=12)
    g.line([500, 420, 500, 750], fill="black", width=12)
    g.text((200, 400), text, fill="black")
    g.point([(700, 600), (702, 601)], fill="black")                    # specks
    im.save(path)
    return path


def _paths(svg: Path) -> list[str]:
    return [p.get("d") for p in ET.parse(svg).getroot().iter(NS + "path")]


@pytest.mark.parametrize("ext", [".jpg", ".webp", ".png"])
def test_a_picture_is_traced_into_wall_shapes(tmp_path, ext):
    info = plan_svg.to_svg(_drawn(tmp_path / f"plan{ext}"), tmp_path / "plan.svg")
    assert info == {"how": "traced", "paths": 1, "width": 1000, "height": 800}     # one shape: the walls, joined
    d = _paths(tmp_path / "plan.svg")[0]
    assert d.count("M") == 2                     # the outline and the inside: the door gap joins the two rooms
    xs = [float(v.split()[0]) for v in d.replace("M", "L").split("L")[1:] if v.strip(" Z")]
    assert min(xs) <= 50 and max(xs) >= 950


def test_letters_and_specks_are_left_out(tmp_path):
    im = Image.new("RGB", (1000, 800), "white")
    ImageDraw.Draw(im).text((300, 300), "A plan with no walls", fill="black")
    im.save(tmp_path / "words.png")
    with pytest.raises(ValueError, match="no lines"):
        plan_svg.to_svg(tmp_path / "words.png", tmp_path / "w.svg")


def test_a_plan_drawn_in_thin_lines_keeps_its_long_lines(tmp_path):
    im = Image.new("RGB", (1000, 800), "white")
    g = ImageDraw.Draw(im)
    g.rectangle([50, 50, 950, 750], outline="black", width=2)
    g.text((300, 300), "LIVING ROOM 5.0 x 4.0", fill="black")
    im.save(tmp_path / "thin.png")
    info = plan_svg.to_svg(tmp_path / "thin.png", tmp_path / "thin.svg")
    assert info["paths"] == 1                    # the room's outline, not the words


def test_a_light_drawing_on_a_dark_sheet_is_traced_too(tmp_path):
    im = Image.new("RGB", (600, 400), "navy")
    ImageDraw.Draw(im).rectangle([40, 40, 560, 360], outline="white", width=10)
    im.save(tmp_path / "blueprint.png")
    assert plan_svg.to_svg(tmp_path / "blueprint.png", tmp_path / "b.svg")["paths"] == 1


def test_a_scanned_pdf_is_traced(tmp_path):
    Image.open(_drawn(tmp_path / "plan.png")).save(tmp_path / "scan.pdf")
    assert plan_svg.to_svg(tmp_path / "scan.pdf", tmp_path / "scan.svg")["how"] == "traced"


def _cad_pdf(path: Path) -> Path:
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject
    w = PdfWriter()
    page = w.add_blank_page(width=600, height=400)
    form = DecodedStreamObject()
    form.set_data(b"2 w 0 0 500 300 re S 250 0 m 250 300 l S BT /F1 12 Tf (KITCHEN) Tj ET")
    form.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                 NameObject("/BBox"): ArrayObject([NumberObject(0), NumberObject(0), NumberObject(500), NumberObject(300)])})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/F1"): w._add_object(form)})})
    cs = DecodedStreamObject()
    cs.set_data(b"q 1 0 0 1 50 50 cm /F1 Do Q 0.5 w 10 10 m 590 10 l S")
    page[NameObject("/Contents")] = w._add_object(cs)
    w.write(str(path))
    return path


def test_a_drawn_pdf_keeps_its_exact_lines(tmp_path):
    info = plan_svg.to_svg(_cad_pdf(tmp_path / "cad.pdf"), tmp_path / "cad.svg")
    assert info == {"how": "vector", "paths": 3, "width": 600.0, "height": 400.0}
    d = _paths(tmp_path / "cad.svg")
    assert d[0] == "M50.000 50.000 L550.000 50.000 L550.000 350.000 L50.000 350.000 Z"     # moved by the drawing's cm
    assert d[1] == "M300.000 50.000 L300.000 350.000"
    root = ET.parse(tmp_path / "cad.svg").getroot()
    assert root.find(NS + "g").get("transform") == "matrix(1 0 0 -1 -0.000 400.000)"       # PDF y up -> SVG y down


def test_a_page_that_is_not_there_is_refused(tmp_path):
    with pytest.raises(ValueError, match="page 3"):
        plan_svg.to_svg(_cad_pdf(tmp_path / "cad.pdf"), tmp_path / "x.svg", page=2)


@pytest.mark.parametrize("name, data", [("plan.gif", b"GIF89a"), ("plan.jpg", b"not a picture"), ("plan.pdf", b"not a pdf")])
def test_what_is_not_a_plan_is_refused(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(ValueError):
        plan_svg.to_svg(tmp_path / name, tmp_path / "x.svg")


def test_room_layout_takes_a_picture_as_a_plan(tmp_path, monkeypatch):
    import set3d
    from local_runners import blender_room
    from studio_app import set3d_routes as sr
    from studio_app.api import Request
    monkeypatch.setattr(sr, "_pd", lambda _s: tmp_path)
    monkeypatch.setattr(blender_room, "measure", lambda p: {"w": 0.25, "d": 0.2, "h": 0.0, "file": Path(p).name})
    d = set3d.import_dir(tmp_path, "KITCHEN")
    d.mkdir(parents=True)
    _drawn(d / "plan.jpg")
    assert set3d.safe_file("plan.jpg") == "plan.jpg"
    got = sr._set3d(Request(body={"project": "p", "name": "KITCHEN", "action": "measure", "file": "plan.jpg"}))
    assert got["converted"]["how"] == "traced"
    assert got["measure"]["file"] == "plan_jpg_plan.svg" and got["measure"]["plan"] is True
    assert (d / "plan_jpg_plan.svg").is_file()
