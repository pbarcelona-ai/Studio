"""Shared by the engine workers. They run in their own environments (studio_app/engines.py), so only the standard library up here."""
import json
import os
import subprocess
import sys
import traceback


def progress(i, total, label):
    print(f"@@ {i}/{total} {label}", flush=True)


def serve(load, make, label):
    """worker.py job.json done.json: load the model once, make each item. The result file is rewritten after every item."""
    with open(sys.argv[1], encoding="utf-8") as f:
        job = json.load(f)
    items, done = job["items"], []

    def save():
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            json.dump(done, f)
    try:
        model = load(job)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        done = [{"ok": False, "error": f"{type(e).__name__}: {e}"[:500]} for _ in items]
        save()
        return
    for i, item in enumerate(items):
        progress(i, len(items), label)
        try:
            done.append({"ok": True, **(make(model, item, job) or {})})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            done.append({"ok": False, "error": f"{type(e).__name__}: {e}"[:500]})
        save()


def seed_of(item):
    return int(item.get("seed") or 0) or int.from_bytes(os.urandom(3), "big")


def read_video(path):
    """(generator of RGB frames, fps, width, height, about how many frames)"""
    import imageio_ffmpeg
    gen = imageio_ffmpeg.read_frames(path)
    meta = next(gen)
    w, h = meta["size"]
    fps = float(meta.get("fps") or 24)
    return gen, fps, w, h, max(1, round(float(meta.get("duration") or 0) * fps))


def write_video(path, frames, fps, w, h, sound_from):
    """Save RGB frames as an MP4 with the sound of another clip, if it has any. The file appears only when it is whole."""
    import imageio_ffmpeg
    part = path + ".part.mp4"
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{fps:.6f}",
           "-i", "-", "-i", sound_from, "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "libx264", "-crf", "6", "-preset", "medium",    # a working copy: Step 20 writes the clip that stays
           "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", part]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = 0
    try:
        for f in frames:
            p.stdin.write(f)
            n += 1
    finally:
        p.stdin.close()
        code = p.wait()
    if code or not n:
        raise RuntimeError("the clip could not be saved")
    os.replace(part, path)
    return n
