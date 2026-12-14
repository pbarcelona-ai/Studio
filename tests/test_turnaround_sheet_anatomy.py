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


def test_robots_and_birds_get_their_own_anatomy_not_a_human_template():
    """Hollywood robot short: the robot's sheet had a woman's face; a crow would have been an A-posed person."""
    from studio_app import turnaround_sheet as t
    robot = "A small, worn garden-maintenance unit with flaking paint, a bent arm, and grinding joints."
    assert t.is_machine("The Rusty Garden Robot", robot) and t.is_non_humanoid("Bolt", robot)
    front, _back, neg = t.anatomy_clauses("The Rusty Garden Robot", robot)
    assert "mechanical head" in front and "five fingers" not in front and "human face" in neg
    assert t.is_bird("Crow", "a black crow") and "beak" in t.anatomy_clauses("Crow", "a black crow")[0]
    # people who mention machines or birds stay people
    assert not t.is_machine("Nora", "16, works the machine at the mill")
    assert not t.is_bird("Ada", "a woman feeding the pigeons")


def test_a_picture_without_people_drops_the_styles_skin_and_fabric_clauses():
    from studio_app import turnaround_sheet as t
    style = ("cinematic live-action film still photographed on 35mm anamorphic cinema camera, natural unretouched skin "
             "and woven fabric textures, motivated practical lighting, organic film grain")
    out = t.style_without_people(style)
    assert "skin" not in out and "fabric" not in out and "organic film grain" in out


def test_set_plate_style_keeps_craft_words_and_leads_the_prompt(tmp_path, monkeypatch):
    """Heist short: "hand-sculpted plasticine clay" was dropped as a hand, and the style line came last; the claymation
    vault came out photoreal. Watercolour lost "hand-painted storybook illustration" the same way."""
    import json

    import character_types_registry as ctr
    for look, must in (("claymation", "plasticine clay"), ("watercolour", "hand-painted"), ("felt", "hand-stitched")):
        assert must in routes_post._sanitize_style_for_environment(ctr.get_style(look)["positives"])
    assert "eyes" not in routes_post._sanitize_style_for_environment("big expressive eyes, hand-sculpted clay")
    pd = tmp_path / "heist"
    pd.mkdir()
    (pd / "global_params.json").write_text(json.dumps({"look": "claymation"}), encoding="utf-8")
    seen = {}

    def fake(prompt, out_png, **k):
        seen["p"] = prompt
        out_png.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (16, 9)).save(out_png)
        return "fake"

    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake)
    routes_post._render_set_view_plate("heist", pd, "MUSEUM VAULT", desc="Brushed-steel walls.", lighting="dim",
                                       req_engine="local")
    assert seen["p"].startswith("stop-motion miniature film still") and "plasticine clay" in seen["p"]


def test_robot_with_one_sensor_light_has_one_eye():
    """Robot short: "a dimming sensor light" (the script: "the single sensor eye") was designed with two lenses."""
    from studio_app import turnaround_sheet as t
    assert "one single" in t._machine_eyes("A small garden robot with dented arms and a dimming sensor light.")
    assert t._machine_eyes("A robot with two glowing eyes") == "lens or sensor eyes"


def test_set_plate_names_nobody(tmp_path, monkeypatch):
    import re
    """Robot short: "Keep clear open foreground space for characters" drew seven people (two with rifles) on the
    empty rooftop plate that every keyframe then used as its background."""
    import json
    pd = tmp_path / "robot"
    pd.mkdir()
    (pd / "global_params.json").write_text(json.dumps({"look": "live_action"}), encoding="utf-8")
    seen = {}

    def fake(prompt, out_png, **k):
        seen["p"] = prompt
        out_png.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (16, 9)).save(out_png)
        return "fake"

    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake)
    for gaps in (True, False):
        routes_post._render_set_view_plate("robot", pd, "ROOFTOP", desc="ROOFTOP, SUNDOWN", lighting="dusk",
                                           req_engine="local", reserve_2d_gaps=gaps)
        assert not re.search(r"(?i)\b(?:characters?|people|persons?|figures?|crowd)\b", seen["p"]), seen["p"]
        assert "deserted" in seen["p"]


# ------------------------------------------------------------------------------ the Step 11 Back button
def _back_render(tmp_path, monkeypatch, name, record=None, desc="", wardrobe="", view="back", outfit_id="default", files=()):
    """Run the single-view route without an image model; returns (prompt, reference picture names)."""
    t_dir = tmp_path / "assets" / "turnarounds"
    t_dir.mkdir(parents=True)
    for f in files:
        Image.new("RGB", (64, 64), (120, 90, 60)).save(t_dir / f, format="PNG")
        (t_dir / f).write_bytes((t_dir / f).read_bytes() + b"\0" * 200)
    seen: dict = {}

    def fake(prompt, out_png, **kw):
        seen.update(prompt=prompt, refs=[p.name for p in kw.get("ref_images") or []])
        Image.new("RGB", (64, 64)).save(out_png)
        return "fake"

    monkeypatch.setattr(routes_post, "pdir", lambda *a, **k: tmp_path)
    monkeypatch.setattr(routes_post, "_render_keyframe_local_or_gemini", fake)
    monkeypatch.setattr(routes_post, "_record_of", lambda pd, n: (record or {}, str((record or {}).get("kind") or "person")))
    routes_post._v2_turnaround_render(Request(query={}, body={
        "project": "t", "character": name, "view": view, "outfit_id": outfit_id, "desc": desc, "wardrobe": wardrobe,
        "look": "pixar_3d", "engine": "local"}))
    return seen["prompt"], seen["refs"]


PANTHER = {"kind": "animal", "who": "a large black panther", "build": "muscular build", "hair": "solid black coat, white chest",
           "face": "amber eyes", "outfit": ""}


def test_back_view_of_an_animal_is_seen_from_behind_on_four_legs_and_undressed(tmp_path, monkeypatch):
    prompt, refs = _back_render(tmp_path, monkeypatch, "Panther", PANTHER, desc="a black panther",
                                wardrobe="a dark-grey wool suit jacket, black tie", files=("panther_front.png",))
    low = prompt.lower()
    assert "directly behind" in low and "four straight extended legs" in low and "solid black coat" in low
    for wrong in ("upright", "suit", "shirt", "chest", "amber eyes", "3d cgi"):
        assert wrong not in low, wrong
    assert refs == ["panther_front.png"]


def test_other_views_of_an_animal_with_a_record_keep_its_four_leg_pose(tmp_path, monkeypatch):
    prompt, _ = _back_render(tmp_path, monkeypatch, "Panther", PANTHER, desc="a black panther", wardrobe="a wool suit",
                             view="profile", files=("panther_front.png",))
    assert "all four" in prompt and "standing upright" not in prompt and "suit" not in prompt


def test_back_view_of_an_insect_uses_its_side_view(tmp_path, monkeypatch):
    prompt, refs = _back_render(tmp_path, monkeypatch, "Grasshopper", desc="a small grasshopper",
                                files=("grasshopper_front.png", "grasshopper_profile.png"))
    assert refs == ["grasshopper_profile.png"] and "behind the insect" in prompt


def test_back_view_of_a_person_names_another_outfit_only_without_its_front_view(tmp_path, monkeypatch):
    prompt, _ = _back_render(tmp_path / "a", monkeypatch, "Mara", desc="a tall woman", wardrobe="a red raincoat",
                             outfit_id="outfit2", files=("mara_front.png",))
    assert "red raincoat" in prompt and "back of the head" in prompt and "facing directly forward" not in prompt
    prompt, _ = _back_render(tmp_path / "b", monkeypatch, "Mara", desc="a tall woman", wardrobe="a red raincoat",
                             outfit_id="outfit2", files=("mara_front.png", "mara_outfit2_front.png"))
    assert "red raincoat" not in prompt


def test_a_colour_in_a_name_is_not_a_first_name():
    from studio_app import step_standards as ss

    assert not ss._named("BLACK PANTHER", "a small red fox, black lower legs")
    assert ss._named("BLACK PANTHER", "the panther waits") and ss._named("JACK MARLOWE", "Jack waits")


# ------------------------------------------------------------------------------ the prompt under every Step 11 picture
def test_every_step11_picture_has_a_prompt_and_the_one_sent_is_the_one_shown(tmp_path, monkeypatch):
    from studio_app import routes_get, turnaround_prompts

    _prompt, _ = _back_render(tmp_path, monkeypatch, "Panther", PANTHER, desc="a black panther", files=("panther_front.png",))
    pic = {"has_image": True, "image_url": "/file/t/assets/turnarounds/panther_front.png?v=1"}
    back = {"has_image": True, "image_url": "/file/t/assets/turnarounds/panther_back.png"}
    none = {"has_image": False, "image_url": ""}
    monkeypatch.setattr(routes_get, "_v2_turnarounds", lambda r: {"look": "pixar_3d", "characters": [
        {"name": "Panther", "desc": "a black panther", "outfits": [{
            "id": "default", "wardrobe": "", "views": {"front": pic, "three_quarter": none, "profile": none, "back": back},
            "canvas": none, "expressions": none, "sheet": none}]},
        {"name": "Crow", "desc": "a crow", "outfits": [{"id": "default", "wardrobe": "", "views": {}}]}]})
    got = turnaround_prompts._v2_turnaround_prompts(Request(query={"project": ["t"], "engine": ["local"]}, body={}))["characters"]
    rows = got["Panther"]["default"]
    assert set(rows) == {"front", "three_quarter", "profile", "back", "canvas", "expressions", "sheet"}
    assert all(r["next"]["text"] for r in rows.values())
    assert rows["back"]["used"]["text"] == rows["back"]["next"]["text"] and rows["back"]["used"]["model"] == "fake"
    assert rows["front"]["used"] is None                              # nothing was kept for that picture
    for label in ("Close-Up Portrait:", "Full Body Front:", "Full Body Back:"):
        assert label in rows["sheet"]["next"]["text"]
    crow = got["Crow"]["default"]
    assert crow["front"]["next"]["text"] and crow["back"]["next"] is None and "Front View" in crow["back"]["note"]
    assert not (tmp_path / "assets/turnarounds/panther_sheet.png").exists()      # looking draws nothing


def test_a_deleted_back_view_forgets_its_prompt(tmp_path, monkeypatch):
    from studio_app import turnaround_prompts

    _back_render(tmp_path, monkeypatch, "Panther", PANTHER, desc="a black panther", files=("panther_front.png",))
    assert "panther_back.png" in turnaround_prompts._load(tmp_path)
    res = routes_post._v2_turnaround_delete(Request(query={}, body={"project": "t", "character": "Panther", "view": "back"}))
    assert res["removed"] == 1 and "panther_back.png" not in turnaround_prompts._load(tmp_path)
