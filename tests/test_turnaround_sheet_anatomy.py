"""Tests for Step 11 3-Panel Pro Sheet sanitizer, species-aware anatomy constraints, and 3-panel Pillow compositing."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from studio_app import routes_post, turnaround_sheet  # noqa: E402
from studio_app.api import Request  # noqa: E402


def test_sanitize_turnaround_subject_strips_stage_directions_and_props():
    raw_tommy = (
        "TOMMY, five, messy brown hair, in a solid brown t-shirt, blue jeans and white socks, "
        "sits cross-legged on the rug facing the dark TV, chin in his hands."
    )
    clean_tommy = turnaround_sheet.sanitize_turnaround_subject(raw_tommy)
    assert "solid brown t-shirt" in clean_tommy
    assert "blue jeans" in clean_tommy
    assert "white socks" in clean_tommy
    assert "rug" not in clean_tommy.lower()
    assert "tv" not in clean_tommy.lower()
    assert "chin in his hands" not in clean_tommy.lower()

    raw_judah = (
        "JUDAH, a young black dog with a shiny coat and a solid red collar, "
        "follows her and lunges to his freshly placed bowl."
    )
    clean_judah = turnaround_sheet.sanitize_turnaround_subject(raw_judah)
    assert "young black dog" in clean_judah
    assert "solid red collar" in clean_judah
    assert "bowl" not in clean_judah.lower()
    assert "lunges" not in clean_judah.lower()

    raw_kibble = "He pulls out KIBBLE, an adult soldier action figure in solid green fatigues and black boots."
    clean_kibble = turnaround_sheet.sanitize_turnaround_subject(raw_kibble)
    assert clean_kibble.startswith("KIBBLE")
    assert "pulls out" not in clean_kibble.lower()


def test_anatomy_clauses_differentiate_quadruped_vs_biped_and_keep_positive_affirmative():
    pf_dog, pb_dog, neg_dog = turnaround_sheet.anatomy_clauses("Judah", "young black dog with red collar")
    assert turnaround_sheet.is_quadruped("Judah", "young black dog with red collar") is True
    assert "four legs" in pf_dog and "four paws" in pb_dog
    assert "no " not in pf_dog.lower()  # Affirmative only for CFG=1 models!
    assert "five legs" in neg_dog and "dog bowl" in neg_dog

    pf_boy, pb_boy, neg_boy = turnaround_sheet.anatomy_clauses("Tommy", "5-year-old boy in brown t-shirt")
    assert turnaround_sheet.is_quadruped("Tommy", "5-year-old boy in brown t-shirt") is False
    assert "two arms" in pf_boy and "two empty open hands" in pf_boy and "directly behind" in pb_boy
    assert "no " not in pf_boy.lower()
    assert "extra limbs" in neg_boy and "holding object" in neg_boy


def test_v2_turnaround_sheet_renders_3_isolated_panels_and_composes_4x3(tmp_path: Path, monkeypatch):
    slug = "demo_sheet_3p"
    pd = tmp_path / "books" / slug
    t_dir = pd / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)

    # Seed an existing approved Front View so Panel 2 reuses it directly
    front_png = t_dir / "tommy_front.png"
    Image.new("RGB", (512, 512), (180, 180, 180)).save(front_png)

    calls: list[dict] = []

    def fake_render(prompt, out_png, aspect_ratio="1:1", ref_images=None, extra_negative="", **kw):
        calls.append({"prompt": prompt, "aspect_ratio": aspect_ratio, "extra_negative": extra_negative, "refs": ref_images})
        Image.new("RGB", (512, 512), (175, 175, 175)).save(out_png)
        return "fake_local_model"

    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake_render)
    monkeypatch.setattr(turnaround_sheet, "check_panel_anatomy_ollama", lambda *a, **kw: (True, "skipped"))

    res = routes_post._v2_turnaround_sheet(
        Request(
            body={
                "project": slug,
                "character": "Tommy",
                "desc": "TOMMY, five, messy brown hair, solid brown t-shirt, blue jeans, white socks, sits cross-legged on the rug facing the dark TV.",
                "look": "pixar_3d",
            }
        )
    )
    assert res["status"] == "ok"
    assert res["reused_front_view"] is True
    # Only Portrait and Back were freshly rendered (Center reused front.png); BOTH at 1:1 single-subject!
    assert len(calls) == 2
    for c in calls:
        assert c["aspect_ratio"] == "9:16"
        assert "rug" not in c["prompt"].lower() and "dark tv" not in c["prompt"].lower()
        assert "extra limbs" in c["extra_negative"] and "holding object" in c["extra_negative"]

    # Portrait prompt must not mention lower-body jeans/boots; back prompt must not put front emblem on back
    assert "jeans" not in calls[0]["prompt"].lower() and "boots" not in calls[0]["prompt"].lower()
    assert "plain solid back" in calls[1]["prompt"].lower()

    sheet_path = t_dir / "tommy_sheet.png"
    assert sheet_path.is_file()
    with Image.open(sheet_path) as im:
        assert im.size == (1600, 1200)


def test_sanitize_drops_superseded_pre_transformation_outfit():
    raw = (
        'TOMMY, five, messy brown hair, in a solid brown t-shirt, blue jeans and white socks, sits on the rug. '
        'Tommy turns into the Captain, as his solid brown t-shirt shimmers and becomes a solid maroon shirt with a gold "C", '
        'his blue jeans become solid black trousers, his white socks become solid black boots.'
    )
    clean = turnaround_sheet.sanitize_turnaround_subject(raw)
    assert "solid maroon shirt" in clean
    assert "solid black trousers" in clean
    assert "solid black boots" in clean
    # Pre-transformation blue jeans & white socks must NOT remain to confuse the image model
    assert "blue jeans" not in clean.lower()
    assert "white socks" not in clean.lower()
    assert "brown t-shirt" not in clean.lower()

    back = turnaround_sheet.extract_back_subject(clean)
    assert 'gold "c"' not in back.lower()
    assert "plain solid back" in back.lower()


def test_v2_turnaround_sheet_uses_deterministic_seeds_for_identical_inputs(tmp_path: Path, monkeypatch):
    slug = "demo_sheet_det"
    pd = tmp_path / "books" / slug
    t_dir = pd / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)

    front_png = t_dir / "tommy_front.png"
    Image.new("RGB", (512, 512), (180, 180, 180)).save(front_png)

    recorded_seeds: list[list[int]] = []

    def fake_render_run(seeds_out: list[int]):
        def _fn(prompt, out_png, seed=-1, **kw):
            seeds_out.append(int(seed))
            Image.new("RGB", (512, 512), (175, 175, 175)).save(out_png)
            return "fake_local_model"
        return _fn

    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": pd)
    monkeypatch.setattr(turnaround_sheet, "check_panel_anatomy_ollama", lambda *a, **kw: (True, "skipped"))

    for _ in range(2):
        seeds_run: list[int] = []
        monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake_render_run(seeds_run))
        routes_post._v2_turnaround_sheet(
            Request(body={"project": slug, "character": "Tommy", "desc": "5yo boy in brown shirt", "look": "pixar_3d"})
        )
        recorded_seeds.append(seeds_run)

    # Identical inputs -> identical positive deterministic seeds across runs (never -1)!
    assert all(s > 0 for s in recorded_seeds[0])
    assert recorded_seeds[0] == recorded_seeds[1]


def test_global_render_helper_derives_deterministic_seed_from_inputs(tmp_path: Path, monkeypatch):
    img_a = tmp_path / "dir_a" / "ref.png"
    img_b = tmp_path / "dir_b" / "copied_ref.png"
    img_a.parent.mkdir(parents=True)
    img_b.parent.mkdir(parents=True)
    raw_bytes = b"\x89PNG\r\n\x1a\n" + b"identical-image-payload" * 10
    img_a.write_bytes(raw_bytes)
    img_b.write_bytes(raw_bytes)

    seen_seeds: list[int] = []

    def fake_sd_cli(prompt, out_png, aspect_ratio="16:9", ref_images=None, seed=-1, **kw):
        seen_seeds.append(int(seed))
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(raw_bytes)
        return "fake_sd_cli"

    import run_gemini_omni

    monkeypatch.setattr(run_gemini_omni, "get_gemini_api_key", lambda: "")
    monkeypatch.setattr(routes_post, "_try_sd_cli_image", fake_sd_cli)
    monkeypatch.setattr(routes_post, "_try_comfyui_image", lambda *a, **kw: "")

    out1 = tmp_path / "out1.png"
    out2 = tmp_path / "out2.png"
    out3 = tmp_path / "out3.png"
    out4 = tmp_path / "out4.png"
    routes_post._render_keyframe_local_or_gemini("A cinematic portrait", out1, aspect_ratio="1:1", ref_images=[img_a])
    routes_post._render_keyframe_local_or_gemini("A cinematic portrait", out2, aspect_ratio="1:1", ref_images=[img_b])
    routes_post._render_keyframe_local_or_gemini("A cinematic portrait", out3, aspect_ratio="1:1", ref_images=[img_a], bypass_cache=True)
    routes_post._render_keyframe_local_or_gemini("A cinematic portrait", out4, aspect_ratio="1:1", ref_images=[img_a], bypass_cache=True, fresh_seed=True)

    # Identical prompt + identical image bytes (even at different file paths or bypass_cache=True) -> identical positive deterministic seed
    assert len(seen_seeds) == 4
    assert seen_seeds[0] > 0
    assert seen_seeds[0] == seen_seeds[1] == seen_seeds[2]
    # Only explicit fresh_seed=True uses -1 for a fresh random re-roll
    assert seen_seeds[3] == -1


def test_deterministic_video_seed_matches_for_identical_inputs(tmp_path: Path):
    f1 = tmp_path / "frame1.png"
    f2 = tmp_path / "frame2.png"
    f3 = tmp_path / "frame_changed.png"
    f1.write_bytes(b"\x89PNG\r\n\x1a\n" + b"same-frame" * 10)
    f2.write_bytes(b"\x89PNG\r\n\x1a\n" + b"same-frame" * 10)
    f3.write_bytes(b"\x89PNG\r\n\x1a\n" + b"different-frame" * 10)

    s1 = routes_post._deterministic_video_seed("Camera pans left", [f1], duration=4.0, extra="wan_diffusers")
    s2 = routes_post._deterministic_video_seed("Camera pans left", [f2], duration=4.0, extra="wan_diffusers")
    s3 = routes_post._deterministic_video_seed("Camera pans left", [f3], duration=4.0, extra="wan_diffusers")
    s4 = routes_post._deterministic_video_seed("Camera pans right", [f1], duration=4.0, extra="wan_diffusers")

    assert s1 > 0
    assert s1 == s2
    assert s1 != s3
    assert s1 != s4
