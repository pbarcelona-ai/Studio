"""Create Anything's Text to Video frame: the image model and the video model are picked separately."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parent / "js"


@pytest.mark.skipif(not shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_text_to_video_picks_image_and_video_model_separately(server):
    from conftest import TOKEN
    r = subprocess.run(["node", "t2vmodels.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.stdout.strip(), r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    print(json.dumps(out, indent=1))
    assert len(out["imageModels"]) > 1 and out["imageModels"][0] == "" and out["directModels"] and "wan" in out["directModels"]
    assert len(set(out["slots"])) == 1 and out["slots"][0].count(",") == 10       # the same 11 slots: the rows line up
    # the picture models on this computer: a group of their own, run by name through the single render (never the movie runner)
    assert out["localT2i"] == out["localT2vImg"] == ["local:flux2-klein-9b", "local:flux3-image-klein", "local:z-image-turbo"]
    (pic,) = out["localPicture"]["calls"]
    assert pic["mode"] == "image" and pic["model"] == "flux2-klein-9b"
    if out["zHasRunnerOption"]:                                                    # z_image_turbo goes to its app, not the runner
        (zpic,) = out["zPicture"]["calls"]
        assert zpic["mode"] == "image" and zpic["model"] == "z-image-turbo"
    lt = out["runs"]["localThenWan2gp"]["calls"]
    assert [c.get("model") for c in lt] == ["flux3-image-klein", None] and lt[1]["engine"] == "wan2gp" and lt[1]["start"]
    # LTX-2.5 uncensored: listed in the three video lists only while adult models are on
    assert out["adultShown"] == [out["adultOn"]] * 3 and out["adultShownWhenOff"] == [False] * 3
    assert out["firstVideoModel"] == "" and not out["imageOffAtStart"]   # no text to video model kept here: a picture first
    assert out["pickAfterReload"] == ""                                           # the user's own pick is kept
    assert out["librarySaves"] >= len(out["runs"])                                # each run's result goes to the library at once
    runs = out["runs"]

    built_in = runs["builtin"]["calls"]                                           # one server render makes both
    assert [c.get("mode") for c in built_in] == ["video"] and not built_in[0]["refs"] and not built_in[0]["start"]

    pic, clip = runs["kleinThenWan2gp"]["calls"]
    assert pic["mode"] == "image" and clip["mode"] == "video" and clip["engine"] == "wan2gp"
    assert clip["start"] and clip["refs"] == ["projects/prompts/x/images/single_1.png"]

    pic, clip = runs["otherThenBest"]["calls"]
    model = next(m for m in out["imageModels"] if m and not m.startswith("local:"))   # the first movie-runner model
    assert "run" in pic and pic["prompts"] == "a red kite"
    assert clip["start"] and clip["engine"] == "local" and clip["refs"] == [f"projects/prompts/xy/images/{model}/image-0003.png"]

    failed = runs["otherFails"]                                                   # no picture: no clip, and the frame says so
    assert [("run" in c) for c in failed["calls"]] == [True] and "made nothing" in failed["status"]

    for name, run in runs.items():                                                # Length and Seed go to every model
        for c in run["calls"]:
            assert str(c["seed"]) == "123", (name, c)
            assert c.get("mode") == "image" or "seconds" not in c or str(c["seconds"]) == "7", (name, c)
    assert str(runs["direct"]["calls"][0]["seconds"]) == "7"

    direct = runs["direct"]                                                       # prompt-only video model: no image model
    assert [("run" in c) for c in direct["calls"]] == [True] and direct["imageOff"] and "straight from the prompt" in direct["note"]
    assert not runs["builtin"]["imageOff"] and not runs["builtin"]["note"]
    a = out["audio"]                                                              # sound apart from the picture, then the mix
    assert (a["prompt"], a["sfx"], a["dialogue"]) == ("a fox slides", "wind chimes", "Wheee!")
    assert all(n >= 1 for n in a["picks"]) and a["picks"][3] == 6 and "first" in a["tooEarly"]
    dlg, sfx, mix = a["calls"]
    assert dlg["path"] == "/api/clip_dialogue" and dlg["text"] == "Wheee!" and "clip" not in dlg
    assert sfx["path"] == "/api/clip_sfx" and sfx["text"] == "wind chimes" and sfx["seconds"] == "6"
    assert mix["path"] == "/api/clip_mix" and mix["clip"] == "x/videos/single_1.mp4" and mix["balance"] == "duck"
    assert mix["dialogue"] == "x/audio/dialogue.wav" and mix["sfx"] == "x/audio/sfx.wav"
    none = a["none"]                                                              # None for each, on its own
    assert none["noDialogue"]["mix"] == [["", "x/audio/sfx.wav"]] and none["noDialogue"]["off"] == [True, True, True, False, False]
    assert none["noEffects"]["mix"] == [["x/audio/dialogue.wav", ""]] and none["noEffects"]["off"] == [False, False, False, True, True]
    assert none["neither"]["mix"] == [] and "all set to None" in none["neither"]["status"]
    assert none["bothAgain"]["mix"] == [["x/audio/dialogue.wav", "x/audio/sfx.wav"]] and not any(none["bothAgain"]["off"])
    assert a["afterEdit"] == [] and "Make the dialogue first" in a["afterEditStatus"]   # changed words: the old line is not mixed in
    assert not [e for e in out["errors"] if "create_anything" in e or "prompts.js" in e or "clip_audio" in e], out["errors"]


def test_results_have_delete_only_results_have_save_as_and_engines_are_offered(server):
    from conftest import TOKEN
    r = subprocess.run(["node", "caresults.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.stdout.strip(), r.stderr[-600:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out.get("pose"), out["errors"]
    assert out["saveAs"] == {"tile": False, "selected": False, "input": False, "result": True}
    assert out["file"] == "x/images/single 1.png" and out["before"] is False
    assert out["askedNo"] == 0 and out["refused"] == [True, 1]                    # "no" asks nothing; a refusal keeps the card
    assert out["deleted"] == [False, True, "x/images/single 1.png"]
    assert out["soundGone"] == [True, False] and "Make the sound effects first" in out["mixAfterDelete"]
    li = out["lists"]
    assert {"chatterbox_turbo", "qwen3_tts", "none"} <= set(li["caT2vDlgEngine"])
    assert {"none", "mmaudio", "mmaudio_video", "audioldm2", "openverse", "synth"} == set(li["caT2vSfxEngine"])
    assert li["caT2vMusEngine"] == ["none", "musicgen", "ace_step"] and li["caT2vMixLips"][0] == "none"
    assert li["caT2vUpEngine"] == ["none", "realesrgan", "seedvr2_3b", "flashvsr"] == li["v2UpscaleEngine"]
    assert li["caI2iModel"] == ["", "pose", "instantid"] == li["v2KfPictureEngine"]
    assert li["v2FoleyEngine"] == ["local_synth", "mmaudio", "mmaudio_video", "audioldm2"] and li["v2ScoreEngine"] == ["local_synth", "musicgen", "ace_step"]
    assert "musetalk" in li["v2PolishLipMode"] and {"chatterbox_turbo", "qwen3_tts", "kokoro", "indextts2"} <= set(out["cards"])
    assert out["noneOff"] is True and out["missing"] == [True, True] and out["after"] == [False, False] and out["noneAgain"] is True
    p = out["pose"]
    assert p["engine"] == "pose" and p["picture"] == "projects/prompts/x/images/single 1.png" and p["prompt"] == "a knight" and "pose" not in p["prompt"]
    assert "Copies" in out["note"]
    assert not [e for e in out["errors"] if "HTMLMediaElement" not in e], out["errors"]      # jsdom has no media player
