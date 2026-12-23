"""#1/#23: the autopilot takes its engines from the project's Step 03 picks, then local defaults, never the preview
synth; #18: voices are cast by age and sex, a different one for each speaker."""
from studio_app import autopilot_run, pipeline_engines


def _ready(e):
    return True


def test_the_step_picks_win():
    eng = autopilot_run.pick_engines("p", {"voiceEngine": "kokoro"}, picks={"16": "chatterbox_turbo", "17": "musicgen"},
                                     ready=_ready)
    assert eng == {"voice": "chatterbox_turbo", "score": "musicgen", "foley": "mmaudio_video"}


def test_the_defaults_are_local_models_not_the_synth():
    # no background music unless the user asks for it (a mood, or a music engine picked for Step 17)
    eng = autopilot_run.pick_engines("p", {}, picks={}, ready=_ready)
    assert eng == {"voice": "qwen3_tts", "score": "none", "foley": "mmaudio_video"}
    eng = autopilot_run.pick_engines("p", {"scoreMood": "cozy"}, picks={}, ready=_ready)
    assert eng == {"voice": "qwen3_tts", "score": "ace_step", "foley": "mmaudio_video"}
    assert autopilot_run.pick_engines("p", {"scoreMood": "cozy"}, picks={}, ready=lambda e: False) == {"voice": "", "score": "", "foley": ""}


def test_no_score_when_asked():
    assert autopilot_run.pick_engines("p", {"scoreMood": "none"}, picks={}, ready=_ready)["score"] == "none"


def test_voices_cast_by_age_and_sex():
    taken: dict = {}
    tommy = pipeline_engines.qwen_voice_cast("child, a 9-year-old boy", "am_puck", taken, "TOMMY")
    judah = pipeline_engines.qwen_voice_cast("male, a dog's best friend", "am_michael", taken, "JUDAH")
    grandma = pipeline_engines.qwen_voice_cast("elder, his grandmother", "bf_emma", taken, "GRANDMA")
    assert (tommy, judah, grandma) == ("Dylan", "Ryan", "Serena")
    assert pipeline_engines.qwen_voice_cast("", "", taken, "TOMMY") == "Dylan"          # the same voice all film
    other = pipeline_engines.qwen_voice_cast("a man", "am_adam", taken, "OFFICER")
    assert other not in ("Dylan", "Ryan")
