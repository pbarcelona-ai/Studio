"""NPU support (scripts/npu.py): detection, readiness, Whisper on the NPU and fallback to the CPU path.

OpenVINO is not required: the runtime is replaced by a fake module, so these run on any machine.
"""
import shutil
import subprocess
import sys
import types

import pytest

import npu


class _Word:
    def __init__(self, text, s, e):
        self.text, self.start_ts, self.end_ts = text, s, e


class _Result:
    def __init__(self):
        self.words = [[_Word(" um", 0.0, 0.3), _Word(" hello", 0.3, 0.8), _Word(" ", 0.8, 0.9)]]
        self.chunks = [[_Word(" Hello there.", 0.0, 1.2)]]


class _Pipe:
    made: list = []
    calls: list = []
    fail = False

    def __init__(self, path, device, **kw):
        _Pipe.made.append((path, device, kw))

    def generate(self, speech, **kw):
        _Pipe.calls.append(kw)
        if _Pipe.fail:
            raise RuntimeError("unsupported op on NPU")
        return _Result()


@pytest.fixture
def ready_npu(monkeypatch, tmp_path):
    """An NPU that can run Whisper: fake openvino_genai, an "NPU" device and an IR model folder."""
    _Pipe.made, _Pipe.calls, _Pipe.fail = [], [], False
    monkeypatch.setitem(sys.modules, "openvino_genai", types.SimpleNamespace(WhisperPipeline=_Pipe))
    monkeypatch.setattr(npu, "runtime_devices", lambda: ("CPU", "GPU", "NPU"))
    monkeypatch.setattr(npu, "hardware_npu", lambda: "Intel(R) AI Boost")
    model = tmp_path / "whisper-small-int8-ov"
    model.mkdir()
    (model / "openvino_encoder_model.xml").write_text("<net/>")
    monkeypatch.setenv("NEON_OV_WHISPER_DIR", str(model))
    monkeypatch.delenv("NEON_NPU", raising=False)
    monkeypatch.setattr(npu, "_load_16k_mono", lambda p: [0.0] * 16000)
    monkeypatch.setattr(npu, "CACHE_DIR", tmp_path / "npu_cache")
    npu._pipes.clear()
    yield model
    npu._pipes.clear()


def test_not_ready_without_runtime(monkeypatch, tmp_path):
    monkeypatch.setattr(npu, "runtime_devices", lambda: ())
    monkeypatch.setattr(npu, "hardware_npu", lambda: "Intel(R) AI Boost")
    monkeypatch.setitem(sys.modules, "openvino_genai", None)
    monkeypatch.setattr(npu, "OV_MODEL_ROOT", tmp_path)
    monkeypatch.delenv("NEON_OV_WHISPER_DIR", raising=False)
    s = npu.status()
    assert s["present"] and not s["speech_ready"] and s["name"] == "Intel(R) AI Boost"
    assert any("openvino-genai" in m for m in s["missing"]) and any("Whisper model" in m for m in s["missing"])
    with pytest.raises(RuntimeError):
        npu.transcribe(tmp_path / "a.wav")


def test_no_npu_at_all(monkeypatch, tmp_path):
    monkeypatch.setattr(npu, "runtime_devices", lambda: ("CPU",))
    monkeypatch.setattr(npu, "hardware_npu", lambda: "")
    s = npu.status()
    assert not s["present"] and not s["speech_ready"] and "no NPU found" in s["missing"]


def test_ready_and_words(ready_npu, tmp_path):
    s = npu.status()
    assert s["speech_ready"] and s["used_for"] == ["speech recognition"] and s["whisper_model"] == str(ready_npu)
    words = npu.transcribe(tmp_path / "a.wav", words=True, initial_prompt="Um, uh.", language="en")
    assert words == [{"word": "um", "start": 0.0, "end": 0.3}, {"word": "hello", "start": 0.3, "end": 0.8}]
    assert _Pipe.made[0][1] == "NPU" and _Pipe.made[0][2] == {"word_timestamps": True, "CACHE_DIR": str(npu.CACHE_DIR)}
    assert _Pipe.calls[0] == {"return_timestamps": True, "word_timestamps": True, "initial_prompt": "Um, uh.",
                              "language": "<|en|>", "task": "transcribe"}
    npu.transcribe(tmp_path / "a.wav", words=True)
    assert len(_Pipe.made) == 1                       # the compiled pipeline is reused


def test_segments(ready_npu, tmp_path):
    assert npu.transcribe(tmp_path / "a.wav", words=False) == [{"start": 0.0, "end": 1.2, "text": "Hello there."}]
    assert _Pipe.made[0][2] == {"CACHE_DIR": str(npu.CACHE_DIR)} and npu.CACHE_DIR.is_dir()


def test_build_without_cache_option_still_runs(ready_npu, tmp_path, monkeypatch):
    class Picky(_Pipe):
        def __init__(self, path, device, **kw):
            if "CACHE_DIR" in kw:
                raise RuntimeError("unknown property CACHE_DIR")
            super().__init__(path, device, **kw)
    monkeypatch.setitem(sys.modules, "openvino_genai", types.SimpleNamespace(ASRPipeline=Picky))
    assert npu.transcribe(tmp_path / "a.wav", words=True)[0]["word"] == "um"
    assert _Pipe.made[-1][2] == {"word_timestamps": True}


def test_turned_off(ready_npu, monkeypatch, tmp_path):
    monkeypatch.setenv("NEON_NPU", "0")
    assert not npu.status()["speech_ready"]
    with pytest.raises(RuntimeError, match="turned off"):
        npu.transcribe(tmp_path / "a.wav")


def test_failure_is_a_runtime_error(ready_npu, tmp_path):
    _Pipe.fail = True
    with pytest.raises(RuntimeError, match="NPU Whisper failed"):
        npu.transcribe(tmp_path / "a.wav")


def test_captions_use_the_npu_then_fall_back(ready_npu, tmp_path, monkeypatch):
    import audio_first_clock as afc
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    words, engine = afc.transcribe_words_local(wav, initial_prompt="Um.")
    assert engine == "openvino-whisper (NPU)" and [w["word"] for w in words] == ["um", "hello"]

    _Pipe.fail = True                                # NPU fails -> the CPU path runs (faked here)
    fw = types.SimpleNamespace(WhisperModel=lambda *a, **k: types.SimpleNamespace(
        transcribe=lambda *a, **k: ([types.SimpleNamespace(words=[types.SimpleNamespace(word="hi", start=0.0, end=0.4)])], None)))
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    words, engine = afc.transcribe_words_local(wav)
    assert engine == "faster-whisper" and words[0]["word"] == "hi"


def test_media_and_tts_audit_transcribers(ready_npu, tmp_path, monkeypatch):
    import media_sources
    import tts_audit
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    run = media_sources.whisper_transcriber()           # NPU alone is enough for segment transcripts
    assert run is not None and run(tmp_path / "a.wav") == [{"start": 0.0, "end": 1.2, "text": "Hello there."}]
    assert tts_audit.whisper_word_transcriber() is None   # still needs faster-whisper as its fallback

    fw = types.SimpleNamespace(WhisperModel=lambda *a, **k: pytest.fail("CPU model must not load when the NPU works"))
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    out = tts_audit.whisper_word_transcriber()(tmp_path / "a.wav")
    assert out["text"] == "um hello" and out["words"][1] == {"word": "hello", "start": 0.3, "end": 0.8, "prob": 1.0}


def test_gpu_profile_route_reports_the_npu(monkeypatch):
    from studio_app import routes_get
    monkeypatch.setattr(routes_get, "gpu_profile", lambda: {"backend": "cuda"})
    monkeypatch.setattr(npu, "status", lambda: {"present": True, "speech_ready": False, "missing": ["x"]})
    assert routes_get._gpu_profile(None)["npu"]["present"] is True

    def boom():
        raise OSError("driver")
    monkeypatch.setattr(npu, "status", boom)
    prof = routes_get._gpu_profile(None)
    assert prof["backend"] == "cuda" and prof["npu"]["speech_ready"] is False


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_load_16k_mono(tmp_path):
    wav = tmp_path / "t.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5:sample_rate=44100",
                    "-ac", "2", str(wav)], check=True)
    speech = npu._load_16k_mono(wav)
    assert abs(len(speech) - 8000) < 200 and max(speech) <= 1.0


def test_real_detection_does_not_raise():
    npu.hardware_npu.cache_clear()
    assert isinstance(npu.hardware_npu(), str)
    assert isinstance(npu.status(), dict)
