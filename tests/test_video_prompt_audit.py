"""The video prompt auditor (studio_app/video_prompt_audit.py) and its use in Step 19 and Single Prompts video."""
from __future__ import annotations

import json

from studio_app import routes_post, video_prompt_audit as va
from studio_app.api import Request

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00"
       b"\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x8b\x88\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


def test_it_removes_what_makes_the_model_invent_and_adds_the_lock():
    a = va.audit_video_prompt("A girl pours tea for her grandmother, then a crowd of villagers cheers. Cut to the garden. "
                              "masterpiece, 8k. AUDIO: birdsong", characters=["Mia", "Gran"], duration=4)
    p = a["prompt"]
    assert "Cut to the garden" not in p and "masterpiece" not in p and "birdsong" not in p
    kinds = {f["kind"]: f["fixed"] for f in a["findings"]}
    assert kinds == {"sound": True, "filler": True, "cut": True, "extra_people": False, "camera": True,
                     "pace": True, "formula": False}
    assert "SCENE LOCK:" in p and "Only Mia and Gran appear, each exactly once" in p and "Camera: locked" in p
    assert "Liquid moves only where the action moves it" in p and "PHYSICS:" in p                       # pouring tea: the liquid rule
    assert va.audit_video_prompt(p, characters=["Mia", "Gran"], duration=4)["prompt"] == p   # idempotent


def test_rules_and_negations_are_not_findings():
    a = va.audit_video_prompt("The fox sits by the fire. Avoid: extra people, cuts, text. No jump cuts.", duration=4)
    assert not [f for f in a["findings"] if f["kind"] in ("cut", "extra_people", "text")], a["findings"]


def test_physics_follow_the_action_not_the_template_wording():
    tmpl = "Keep hands, feet, and solid props grounded. Secondary motion (hair, fabric, props) settles naturally."
    a = va.audit_video_prompt(f"Rain runs down the glass in steady rivulets. {tmpl}",
                              motion_text="Rain runs down the glass in steady rivulets")
    assert a["physics"] == ["liquid"]                                             # not "run", not "cloth" or "hold"
    b = va.audit_video_prompt("x", motion_text="The boy leaps off the rock and lands in the stream")
    assert b["physics"][:2] == ["jump", "liquid"]
    c = va.audit_video_prompt("x", motion_text="Judah flops heavily, chin on his paws")
    assert set(c["physics"]) == {"sit", "animal"}


def test_long_prompts_are_shortened_so_the_lock_is_read():
    action = "Tommy drags the big book into his lap and flips pages slowly while Judah watches. " * 3
    long = ("Animate the keyframe. " + "Preserve the wardrobe and lighting. " * 30 + f"\n{action}"
            "\nKeep hands, feet, and solid props physically grounded with zero sliding, clipping, or shape drift."
            f"\nESSENTIAL SEQUENCE: opening → {action} → hold.\nSTYLE: smooth. Avoid: extra people, text, watermarks.")
    a = va.audit_video_prompt(long, characters=["TOMMY", "JUDAH"], duration=4, motion_text=action)
    assert "ESSENTIAL SEQUENCE" not in a["prompt"] and "Avoid:" not in a["prompt"]
    assert any(f["kind"] == "shortened" for f in a["findings"])
    assert a["prompt"].rstrip().splitlines()[-2].startswith("SCENE LOCK:")


def _book(tmp_path, monkeypatch):
    monkeypatch.setattr(routes_post, "ROOT", tmp_path)
    pd = routes_post.pdir("bk", "book")
    (pd / "shots").mkdir(parents=True, exist_ok=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S001", "heading": "EXT. MEADOW - DAY", "shots": [
        {"n": 1, "seconds": 4, "movement": "static", "characters": ["FOX"],
         "action": "The fox leaps at a grasshopper and lands in the tall grass", "expression": "focused"}]}]}), encoding="utf-8")
    (pd / "keyframes").mkdir(parents=True, exist_ok=True)
    (pd / "keyframes" / "S001-01.png").write_bytes(PNG)
    return pd


def test_step19_render_without_a_prompt_sends_the_audited_motion_prompt(tmp_path, monkeypatch):
    """Before, no prompt meant "Cinematic shot S001-01", and the batch sent the still keyframe prompt."""
    pd = _book(tmp_path, monkeypatch)
    sent = {}

    class Wan:
        def __init__(self, *a, **k):
            pass

        def is_installed(self):
            return True

        def i2v_model_id(self, *, standard=False):
            return "wan2gp:wan22-i2v-lightning"

        def cancel(self):
            pass

        def run(self, spec, on_progress=None):
            sent.update(spec)
            raise RuntimeError("stop here")                    # the prompt is what this test checks

    class NoDiffusers:
        def __init__(self, *a, **k):
            pass

        def is_installed(self):
            return False

    import local_runners.wan2gp_runner as wr
    import local_runners.wan_diffusers_runner as wd
    monkeypatch.setattr(wr, "Wan2GPRunner", Wan)
    monkeypatch.setattr(wd, "WanDiffusersRunner", NoDiffusers)
    try:
        res = routes_post._v2_video_render(Request(query={}, body={"project": "bk", "id": "S001-01", "engine": "wan2gp"}))
    except Exception:  # noqa: BLE001 - the animatic fallback may need ffmpeg; the prompt was already sent
        res = None
    p = sent["prompt"]
    assert "The fox leaps at a grasshopper" in p and "Cinematic shot" not in p
    assert "Only FOX appears, each exactly once" in p and "A jump loads first" in p
    assert "AUDIO:" not in p                                    # Wan makes no sound
    saved = list((pd / "steps").rglob("*.txt")) if (pd / "steps").is_dir() else []
    assert any("SCENE LOCK:" in f.read_text(encoding="utf-8") for f in saved), saved
    if res:
        assert res["prompt_audit"]["physics"][0] == "jump" and res["prompt_audit"]["summary"].startswith("Prompt auditor:")


def test_beat_prompt_route_returns_the_audited_prompt(tmp_path, monkeypatch):
    _book(tmp_path, monkeypatch)
    res = routes_post._v2_beat_motion_prompt(Request(query={}, body={"project": "bk", "shot_id": "S001-01"}))
    assert "SCENE LOCK:" in res["prompt"] and "AUDIO:" in res["prompt"]          # kept: copied to engines with sound
    assert res["prompt_audit"]["physics"][0] == "jump"


def test_physics_come_from_actions_not_from_things_in_the_shot():
    """Rain, a lantern, a window or "close-up" picked liquid / fire / door rules, and Wan drew splashes, flames and lids."""
    a = va.audit_video_prompt("A keeper climbs a spiral staircase holding a brass lantern, storm rain lashing the round "
                              "windows, medium close-up.")
    assert not {"liquid", "fire", "door"} & set(a["physics"])
    for word in ("smoke", "steam", "splash", "leaves", "wind", "an object"):
        assert word not in a["prompt"].split("PHYSICS:")[1].lower()
    assert va.audit_video_prompt("x", motion_text="Tavi opens the iron door")["physics"] == ["door"]
    assert "fire" in va.audit_video_prompt("x", motion_text="Milo lights the candle")["physics"]


def test_the_wan_cleaner_never_turns_a_scene_lock_into_its_opposite():
    """Cutting "no …" at the first comma left "animals or objects enter, appear or vanish. , signs or watermarks."
    and deleting framing codes left "tightens from to near- over the 's duration" (a grey panel grew in the clip)."""
    from studio_app import routes_post as rp
    lock = ("Only NORA and Walter appear, each exactly once; no other people, animals or objects enter, appear or "
            "vanish. No text, signs or watermarks. Slow push-in tightens from MS to near-CU over the shot's duration.")
    clean, neg = rp._extract_negations_from_motion_prompt(lock)
    wan = rp._sanitize_wan2gp_motion_prompt(clean)
    assert "appear or vanish" not in wan and "watermark" not in wan and "signs" not in wan
    assert "appear or vanish" in neg and "watermarks" in neg
    assert "from waist-up framing to near close-up over the clip's duration" in wan
    assert rp._extract_negations_from_motion_prompt("A fox runs with no wings, flowing tail visible.") == (
        "A fox runs, flowing tail visible.", "wings")


def test_lightning_runs_at_its_trained_cfg_unless_the_person_wrote_a_negative():
    """CFG 2 against Studio's own guard negatives carved dark rectangles into Lightning clips (same seed: CFG 1
    clean). An explicit 1.0 must reach Wan2GP even when a negative prompt is present."""
    from local_runners.wan2gp_runner import Wan2GPRunner
    s = Wan2GPRunner()._build_settings({"model_id": "wan2gp:wan22-i2v-lightning", "image_start": "kf.png",
                                        "prompt": "p", "negative_prompt": "watermark, glitch streaks",
                                        "guidance_scale": 1.0})
    assert s["guidance_scale"] == 1.0


def test_flicker_and_open_hatches_pick_no_fire_run_or_throw_rules():
    """Diner test: "the neon sign flickers" / "the lights flicker" added the flame rule and Wan set the sign and the
    grill on fire; "a tremor runs through the hull" and "the hatch swings open" added running and throwing rules."""
    a = va.audit_video_prompt("x", motion_text="The neon sign buzzes and flickers once. The overhead lights flicker.")
    assert "fire" not in a["physics"] and "flame" not in a["prompt"].lower()
    b = va.audit_video_prompt("x", motion_text="A faint tremor runs through the hull. The hatch swings open 60 degrees.")
    assert not {"run", "throw"} & set(b["physics"])
    assert "fire" in va.audit_video_prompt("x", motion_text="The candle flame flickers")["physics"]


def test_a_shot_without_characters_invents_no_subject(tmp_path, monkeypatch):
    """Diner test: an empty spacecraft shot said "the main subject holds the opening composition, settles weight" and
    Wan drew a man beside the craft; "Expression: n/a (" and "locked- ." were left in the prompt."""
    pd = _book(tmp_path, monkeypatch)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": [{"id": "S003", "heading": "EXT. DESERT HIGHWAY - NIGHT",
        "shots": [{"n": 1, "seconds": 12, "movement": "static", "characters": [], "props": ["silver egg-shaped craft"],
                   "action": "The hatch of the craft swings open with a soft sigh", "expression": "n/a (no characters)"}]}]}),
        encoding="utf-8")
    res = routes_post._beat_motion_prompt(pd, "S003-01")
    p = res["prompt"]
    assert "main subject" not in p and "settles weight" not in p and "Expression:" not in p
    clean = routes_post._sanitize_wan2gp_motion_prompt(p)
    assert "locked- " not in clean and " 3D ." not in clean and "Storybook" not in clean or "clip" in clean
    assert "take with steady locked framing" in clean


def test_lighthouse_clip_faults_have_no_trigger_words_left():
    """Lighthouse short review: a man with a ball ran into an empty storm shot ("each wave hit" picked the throw and
    hold rules, the general rule named arms and legs); breath on the glass became a burst of steam; "rung" picked the
    running rule (legs through the stairs); "The wind in the shaft sustains a long hollow note" drew a white cloth;
    a 3-second clip packed with actions put a leg through the railing."""
    from studio_app import video_prompt_audit as v
    empty = v.audit_video_prompt("Black water churns and slaps against the boulders. Spray fans up with each wave hit.",
                                 characters=[], duration=5)
    phys = empty["prompt"].split("PHYSICS:")[-1]
    for word in ("thrown", "hand", "fingers", "arms", "legs"):
        assert word not in phys, (word, phys)
    stairs = v.audit_video_prompt("0.9–2.2 seconds — PRIMARY ACTION\nThe Keeper's boots step onto the lowest rung; his "
                                  "hands grip the next rung. The iron creaks audibly. The wind in the shaft sustains a "
                                  "long hollow note.", characters=["The Keeper"], duration=4)
    assert "Running" not in stairs["prompt"] and "creaks" not in stairs["prompt"] and "hollow note" not in stairs["prompt"]
    breath = v.audit_video_prompt("His breath fogs the porthole glass in a small, slow-expanding white cloud.",
                                  characters=["The Keeper"], duration=4)
    assert "cloud" not in breath["prompt"] and "faint" in breath["prompt"]
    busy = v.audit_video_prompt("0.7–1.7 seconds — PRIMARY ACTION. He pivots, swings his right shoulder hard into the "
                                "iron railing, and drives upward. Boot one, boot two, boot three. His coat whips once. "
                                "Grit blows through the gap. 1.7–2.4 seconds — FOLLOW-THROUGH",
                                characters=["The Keeper"], duration=3)
    assert "hard into" not in busy["prompt"] and "Grit blows" not in busy["prompt"]
    assert "The door slams shut" in v.audit_video_prompt("The door slams shut.", characters=[], duration=4)["prompt"]


def test_fox_short_identity_lock_and_closed_mouths(monkeypatch):
    """Fox short: the white fox turned red, the girl grew a fox's tail and fox ears, the silent fox moved its mouth."""
    from studio_app import video_prompt_audit as v
    import continuity_book
    monkeypatch.setattr(continuity_book, "load", lambda pd: {"characters": [
        {"name": "The Girl", "token": "A girl of eight in a red wool coat; short chestnut-brown hair"},
        {"name": "The Glowing White Fox", "token": "A luminous white fox whose body emits a soft glow."}]})
    ids = v.cast_identities("x", ["THE GIRL", "WHITE FOX"])
    assert ids["WHITE FOX"].startswith("a luminous white fox") and "no tail" in ids["THE GIRL"]
    assert v.has_speech("GRANDFATHER: Come here.") and not v.has_speech("(none)") and not v.has_speech("")
    r = v.audit_video_prompt("0.0–1.0 seconds — ANTICIPATION & SETUP\nTHE GIRL and WHITE FOX hold the opening "
                             "composition, settle weight naturally, and begin the clear anticipation cue before main "
                             "movement.\n1.0–3.0 seconds — PRIMARY ACTION\nThe fox weaves, the girl follows.",
                             characters=["THE GIRL", "WHITE FOX"], duration=4, identities=ids, speaking=False)
    lock = r["prompt"].split("SCENE LOCK:")[-1]
    assert "WHITE FOX is a luminous white fox" in lock and "Mouths stay closed" in lock
    assert "Mouths stay closed" not in v.audit_video_prompt("He says hello.", characters=["Tom"], speaking=True)["prompt"]


def test_offscreen_character_gets_no_reference():
    from studio_app.keyframe_context import offscreen_in_shot as off
    sh = {"composition": "The white fox steps in. Girl not yet visible; her red coat hem is at the bottom edge.",
          "blocking": "Fox enters frame from centre-background. Girl is at the near edge, mostly off-frame."}
    assert off(sh, "The Girl") and not off(sh, "WHITE FOX")
    assert not off({"composition": "Thief B is off-screen.", "action": "Thief B enters frame left."}, "Thief B")
    assert not off({"composition": "The girl walks forward through the birches."}, "The Girl")


def test_robot_short_wheel_wings_oil():
    """Robot short: "Crows wheel in slow circles" picked the vehicle rule (a car drove onto the roof and opened its
    doors); "wings locked" froze the crows in the sky; "Oil weeps in a thin dark line down the rust" ran from the
    robot's eyes and arms; a breeze on a sunflower asked for clothing."""
    from studio_app import video_prompt_audit as v
    r = v.audit_video_prompt("A thin breeze moves the sunflower. Crows wheel in slow, tightening circles.",
                             characters=["THE ROBOT", "THE CROWS"], duration=5)
    assert "Vehicles" not in r["prompt"] and "Clothing" not in r["prompt"] and "fly" in r["physics"]
    assert "vehicle" in v.audit_video_prompt("The car's front wheels spin on the ice.", duration=5)["physics"]
    assert "gliding" in v.audit_video_prompt("All six bank and drop in one sharp line, wings locked.", duration=4)["prompt"]
    oil = v.audit_video_prompt("Oil weeps in a thin dark line down the rust.", characters=["THE ROBOT"], duration=5)
    assert "a single thin line of dark oil slowly runs down the rust" in oil["prompt"].lower()


def test_robot_rerun_wings_hold_particles_and_identity(monkeypatch):
    """Robot short re-run: the robot's eye close-up got wings (crows named elsewhere picked the flight rule);
    "reaches toward the stem" and "holds the opening composition" picked the holding rule (the robot pulled the
    sunflower out of its pot); a rust flake became a colour trail; "catching the low sun" picked the throw rule;
    the identity line could not say what the robot is."""
    from studio_app import video_prompt_audit as v
    import continuity_book
    monkeypatch.setattr(continuity_book, "load", lambda pd: {"characters": [
        {"name": "The Robot", "token": "Dark grey metal body. One amber eye-lens, cracked."}]})
    ids = v.cast_identities("x", ["Garden Robot (eye- only)"])
    assert "a robot: dark grey metal body" in ids["Garden Robot"] and "never human" in ids["Garden Robot"]
    eye = v.audit_video_prompt("0.0–1.0 seconds — ANTICIPATION & SETUP\nGarden Robot holds the opening composition, "
                               "settles weight naturally.\n1.0–2.0 seconds — PRIMARY ACTION\nThe cracked amber eye holds "
                               "the dusk light. The crows circle above, out of frame.\n2.0–3.0 seconds — FINAL HOLD",
                               characters=["Garden Robot (eye- only)"], duration=3)
    assert "fly" not in eye["physics"] and "hold" not in eye["physics"] and "(eye- only)" not in eye["prompt"]
    r = v.audit_video_prompt("The robot's hand reaches toward the bent stem. A single flake of orange-brown rust shakes "
                             "loose from its shoulder and drifts down through the amber light. A burst of orange sparks "
                             "scatters outward, catching the low sun.", characters=["Garden Robot"], duration=5)
    assert "hold" not in r["physics"] and "throw" not in r["physics"]
    assert "A tiny speck of rust falls from its shoulder" in r["prompt"] and "A few tiny orange sparks fall" in r["prompt"]


def test_identity_keeps_the_names_colour(monkeypatch):
    """Fox short run 4: "A small fox whose fur glows…" (The White Fox) gave "a small fox"; the last shot drew a red fox."""
    from studio_app import video_prompt_audit as v
    import continuity_book
    monkeypatch.setattr(continuity_book, "load", lambda pd: {"characters": [
        {"name": "The White Fox", "token": "A small fox whose fur glows with a soft white light."}]})
    assert v.cast_identities("x", ["WHITE FOX"])["WHITE FOX"].startswith("a small white fox")


def test_rain_running_is_no_runner_and_a_person_gets_a_look(monkeypatch):
    """Lighthouse short: "A single thread of rain runs down the glass" picked the running rule (the keeper, pausing on
    the stairs, ran through the steps); a person alone in a clip had no look in the lock, and changed coat and hat."""
    from studio_app import video_prompt_audit as v
    import continuity_book
    r = v.audit_video_prompt("He pauses for a breath. A single thread of rain runs down the glass beside him.",
                             characters=["THE KEEPER"], duration=5)
    assert "run" not in r["physics"]
    assert "run" in v.audit_video_prompt("He runs up the stairs.", characters=["Tom"], duration=4)["physics"]
    monkeypatch.setattr(continuity_book, "load", lambda pd: {"characters": [
        {"name": "The Keeper", "token": "THE KEEPER, mid-fifties, solid dark navy wool overcoat soaked through, solid "
                                        "charcoal grey wool trousers, solid black leather work boots; short grey hair"}]})
    look = v.cast_identities("x", ["THE KEEPER"])["THE KEEPER"]
    assert look.startswith("mid-fifties, short grey hair, solid dark navy wool overcoat"), look


def test_fox_run4_breath_is_a_wisp():
    """Fox short run 4: "Her breath fogs in the cold" filled the frame with a white cloud."""
    from studio_app import video_prompt_audit as v
    p = v.audit_video_prompt("The girl stands at the lip. Her breath fogs in the cold.", characters=["THE GIRL"],
                             duration=5)["prompt"]
    assert "A faint wisp of her breath shows" in p and "fogs" not in p
