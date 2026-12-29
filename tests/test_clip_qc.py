"""#19: a clip's picture is checked by its frames (short, frozen, black), allowing for looks that hold frames."""
import shutil
import subprocess

import pytest

from studio_app import clip_qc

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")


def make(tmp_path, name, src, seconds, audio=0.0):
    out = tmp_path / name
    cmd = [shutil.which("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", f"{src}:d={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo", "-t", str(audio)]
    cmd += ["-pix_fmt", "yuv420p", str(out)]
    subprocess.run(cmd, check=True)
    return out


def test_a_moving_clip_passes(tmp_path):
    f = make(tmp_path, "ok.mp4", "testsrc2=s=160x90:r=24", 3)
    assert clip_qc.check(f, 3.0) == []


def test_a_short_picture_under_long_sound_fails(tmp_path):
    f = make(tmp_path, "short.mp4", "testsrc2=s=160x90:r=24", 0.5, audio=3.0)
    assert clip_qc.check(f, 3.0)[0].startswith("the picture is 0.50 s (12 frames)")


def test_frozen_and_black(tmp_path):
    frozen = make(tmp_path, "frozen.mp4", "color=c=gray:s=160x90:r=24", 3)
    probs = clip_qc.check(frozen, 3.0)
    assert any("frozen" in p for p in probs)
    assert clip_qc.check(frozen, 3.0, still_shot=True) == []          # planned with nothing moving
    black = make(tmp_path, "black.mp4", "color=c=black:s=160x90:r=24", 3)
    assert any("black" in p for p in clip_qc.check(black, 3.0, still_shot=True))


def test_looks_that_hold_frames():
    assert clip_qc.holds_frames("claymation") and clip_qc.holds_frames("pixel_art_16bit")
    assert not clip_qc.holds_frames("pixar_3d")
