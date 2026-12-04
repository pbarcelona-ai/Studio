"""Single Prompts: Image / Video buttons per prompt line, and the causes of the failed reference renders."""
import re
from pathlib import Path

import pytest

from studio_app import routes_get, routes_post
from studio_app.api import Request
from studio_app.common import PlanError

WEB = Path(__file__).resolve().parents[1] / "web"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 300


def test_cast_references_of_a_project_outside_books_point_at_real_files(tmp_path, monkeypatch):
    """test_project1 lives in projects/<name>, not projects/books/<name>: its references were listed as
    'Neon/projects/...', which the render then looked for under the Studio folder and could not find."""
    root = tmp_path / "studio"
    pd = root / "projects" / "test_project1"
    pic = pd / "assets" / "turnarounds" / "tommy_front.png"
    pic.parent.mkdir(parents=True)
    pic.write_bytes(PNG)
    monkeypatch.setattr(routes_get, "ROOT", root)
    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": pd)
    refs = routes_get._v2_cast_references(Request(query={"project": ["test_project1"]}))["references"]
    assert refs, "the turnaround should be listed"
    for ref in refs:
        assert not ref["rel_path"].startswith(root.name + "/"), ref["rel_path"]
        assert (root / ref["rel_path"]).is_file(), ref["rel_path"]


def _render(monkeypatch, tmp_path, body):
    calls = []

    def fake(prompt, out_png, **kw):
        calls.append(kw)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(PNG)
        return "fake"
    monkeypatch.setattr(routes_post, "ROOT", tmp_path)
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake)
    res = routes_post._v2_single_prompt_render(Request(query={}, body={"set": "probe", "mode": "image", **body}))
    return res, calls


def test_generate_again_makes_a_new_picture_unless_a_seed_is_set(tmp_path, monkeypatch):
    """seed=-1 alone was turned into a seed made from the prompt text: the same prompt gave the same picture."""
    _res, calls = _render(monkeypatch, tmp_path, {"prompt": "a red fox in snow"})
    assert calls[0]["fresh_seed"] is True
    _res, calls = _render(monkeypatch, tmp_path, {"prompt": "a red fox in snow", "seed": 1234})
    assert calls[0]["seed"] == 1234 and calls[0]["fresh_seed"] is False


def test_two_renders_in_one_second_keep_both_pictures(tmp_path, monkeypatch):
    a, _ = _render(monkeypatch, tmp_path, {"prompt": "line one"})
    b, _ = _render(monkeypatch, tmp_path, {"prompt": "line two"})
    assert a["url"] != b["url"]


def test_an_image_to_video_model_is_not_offered_as_a_single_prompt_target():
    js = (WEB / "static" / "js" / "prompts.js").read_text(encoding="utf-8")
    rx = re.search(r'filter\(m => !(/.+?/)\.test\(m\)\)', js).group(1)
    pattern = re.compile(rx.strip("/"))
    assert pattern.search("wan21_i2v_14b") and pattern.search("ltx_video_i2v")
    assert not pattern.search("wan22_ti2v_5b") and not pattern.search("wan")


def test_the_image_to_video_message_names_something_else_to_use(fake_root):
    from studio_app import single_prompts
    src = Path(single_prompts.__file__).read_text(encoding="utf-8")
    assert "for single prompts use {model.removesuffix('_i2v')}" not in src
    from studio_app.routes_post import build_plan
    with pytest.raises(PlanError) as e:
        build_plan({"mode": "prompts", "set": "probe", "kind": "video", "model": "wan21_i2v_14b", "prompts": "a fox",
                    "opts": {}, "service": "computer", "gpu": "local"})
    assert "use wan21_i2v_14b" not in str(e.value) and "Generate Video with Reference" in str(e.value)


def test_the_tab_has_just_two_generate_buttons_at_the_bottom_and_style_in_its_own_frame():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    js = (WEB / "static" / "js" / "prompts.js").read_text(encoding="utf-8")
    panel = html[html.index('id="panel-prompts"'):html.index("<!-- CHARACTERS TAB -->")]
    # order: prompts, reference frame, visual style frame, results, then Generate with the two buttons last
    order = [panel.index(x) for x in ('id="ptext"', 'id="pRefBox"', 'id="pStyleBox"', 'id="pGallery"', 'id="pGenerateCard"')]
    assert order == sorted(order)
    assert panel.index('id="pStyleSel"') > panel.index('id="pStyleBox"')
    bar = panel[panel.index('class="p-generate-bar"'):]
    bar = bar[:bar.index("</div>")]
    assert ">🖼️ Generate Image</button>" in bar and ">🎬 Generate Video</button>" in bar
    # the batch run is folded away; no other Generate buttons in the tab
    assert panel.index('id="pGenerate"') > panel.index('<details id="pAdvanced"')
    assert "Generate Image with Reference" not in panel and 'id="pLineList"' not in panel
    assert 'runPRefGenerateAll("image")' in js and 'runPRefGenerateAll("video")' in js
    # Save Prompt Set and Import Prompts
    assert 'id="bPSetSave"' in panel and 'id="bPImport"' in panel and 'list="psetList"' in panel
    assert '"/api/prompt_set_save"' in js and "function importPFile" in js


def test_a_prompt_set_is_saved_opened_and_listed(fake_root):
    import base64
    import io

    from PIL import Image

    from studio_app import prompt_set_routes as ps
    cast = fake_root / "projects" / "books" / "demo" / "assets" / "tommy.png"
    cast.parent.mkdir(parents=True)
    Image.new("RGB", (32, 32), "red").save(cast)
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), "blue").save(buf, format="PNG")
    upload = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    data = {"prompts": "a fox in snow\n\nthe fox at the door\n", "negative": "blurry", "idea": "", "style_id": "noir",
            "aspect_ratio": "9:16", "duration": 6, "seed": "42",
            "refs": [{"rel_path": "projects/books/demo/assets/tommy.png", "label": "Tommy"},
                     {"rel_path": "../outside.png"}, {"rel_path": "projects/books/demo/missing.png"}]}
    res = ps._prompt_set_save(Request(query={}, body={"set": "my_set", "data": data, "uploads": [{"data": upload, "label": "me.png"}]}))
    refs = res["data"]["refs"]
    assert [r["label"] for r in refs] == ["Tommy", "me.png"]                       # outside / missing pictures dropped
    assert refs[0]["url"] == "/file/demo/assets/tommy.png"
    assert (fake_root / refs[1]["rel_path"]).is_file() and refs[1]["rel_path"].startswith("projects/prompts/my_set/refs/")
    d = fake_root / "projects" / "prompts" / "my_set"
    assert (d / "prompts.txt").read_text(encoding="utf-8") == "a fox in snow\nthe fox at the door\n"
    got = ps._prompt_set(Request(query={"set": ["my_set"]}))
    assert got["saved"] and got["data"]["style_id"] == "noir" and got["data"]["duration"] == 6 and got["data"]["seed"] == "42"
    sets = ps._prompt_sets(Request(query={}))["sets"]
    assert sets[0]["set"] == "my_set" and sets[0]["prompts"] == 2
    with pytest.raises(PlanError):
        ps._prompt_set_save(Request(query={}, body={"set": "../x", "data": {}}))
    assert ps._prompt_set(Request(query={"set": ["new_one"]}))["saved"] == ""


LONG = " ".join(f"Sentence {i} adds one more detail to the scene, with a lantern, a jetty and a red boat." for i in range(60))


def test_the_generate_buttons_send_the_whole_prompt_to_the_model(tmp_path, monkeypatch):
    """The renderer cut every prompt to 950 characters and dropped sentences it took for repeats."""
    real = routes_post._render_keyframe_local_or_gemini
    _res, calls = _render(monkeypatch, tmp_path, {"prompt": LONG + " Ends with a tiny green umbrella."})
    assert calls[0]["max_prompt_chars"] == 0
    seen = []
    text = "A fox.  A fox.\n" + LONG + " Ends with a tiny green umbrella."
    rp = routes_post
    monkeypatch.setattr(rp, "_record_media_debug", lambda info: seen.append(info["prompt"]))
    monkeypatch.setattr(rp, "_try_comfyui_image", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("stop here")))
    monkeypatch.setattr(rp, "_try_sd_cli_image", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("stop here")))
    monkeypatch.setattr("run_gemini_omni.get_gemini_api_key", lambda: "")
    with pytest.raises(Exception):
        real(text, tmp_path / "x.png", engine="local", bypass_cache=True, max_prompt_chars=0)
    assert seen and seen[0] == " ".join(text.split())          # every word, the repeated sentence too; only spacing tidied


def test_run_batch_never_cuts_a_prompt(fake_root):
    from studio_app import single_prompts
    src = Path(single_prompts.__file__).read_text(encoding="utf-8")
    assert '[:2000]' not in src and '[:700]' not in src and '.strip()[:500]' not in src
    from studio_app.routes_post import build_plan
    with pytest.raises(PlanError) as e:
        build_plan({"mode": "prompts", "set": "probe", "kind": "image", "model": "sdxl_turbo", "prompts": "a fox",
                    "opts": {"negative": "x" * 2001}, "service": "computer", "gpu": "local"})
    assert "at most 2000" in str(e.value)


def test_a_prompt_longer_than_the_video_model_reads_is_named_in_the_plan(fake_root):
    from studio_app.routes_post import build_plan
    from studio_app import single_prompts
    body = {"mode": "prompts", "set": "probe", "kind": "video", "model": "cogvideox", "prompts": "a fox in snow\n" + LONG[:1900],
            "opts": {}, "service": "computer", "gpu": "local"}
    try:
        steps = build_plan(body)
    except PlanError as e:                                      # this test computer's GPU may not allow the model
        pytest.skip(str(e))
    warn = steps[0].get("warnings") or []
    assert len(warn) == 1 and "row 2" in warn[0] and "reads only 226" in warn[0]
    assert single_prompts.window_warnings("sdxl_turbo", [{"prompt": LONG}], 1) == []     # read in pieces: nothing lost


def test_sdxl_notebooks_read_long_prompts_in_pieces_and_t5_windows_are_512():
    import make_image
    import make_video
    sdxl = [k for k in make_image.MODELS if k.startswith(("sdxl", "noobai_xl", "realvisxl", "illustrious_xl"))]
    assert len(sdxl) >= 6
    for k in sdxl:
        g = make_image.MODELS[k]["gen"]
        assert "def long_prompt(" in g and '**long_prompt(pipe, row["prompt"]' in g and 'prompt=row["prompt"], negative' not in g, k
    for mod in (make_image, make_video):
        assert "max_sequence_length=256" not in Path(mod.__file__).read_text(encoding="utf-8")
