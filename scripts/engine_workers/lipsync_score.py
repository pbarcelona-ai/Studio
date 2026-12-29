"""How well a mouth and a line match, per clip (SyncNet). Runs in LatentSync's environment; of its program only the networks
are used, none of its shell commands. "models" holds checkpoints/auxiliary/{syncnet_v2.model, sfd_face.pth}.

  python lipsync_score.py job.json done.json
  job:  {"tool": LatentSync's folder, "models": folder, "items": [{"video": path, "wav": path (else the clip's own sound), "shift": seconds,
         "seconds": only so much from the start}]}
  done: [{"ok": true, "faces": [{"score", "offset", "distance", "frames", "size", "x"}]}]      faces from left to right

score: the confidence, how much better the best timing fits than the usual one (a real face in sync: about 6 and more, not
in sync: about 1 to 2). offset: frames of 1/25 s by which the sound comes late (+) or early (-) at that timing.
size: the face's height in pixels. x: its middle, 0 left to 1 right. No face: an empty list.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

MOST = 12                                # seconds of a clip that are looked at
FPS, LEAST, REACH = 25, 50, 15              # SyncNet's frame rate; frames a face must be seen; how far the timing is searched


def _decode(video: str, wav: str, shift: float, seconds: float, td: Path):
    import cv2
    from scipy.io import wavfile
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", video, "-t", f"{min(MOST, seconds or MOST):.3f}", "-vf", f"fps={FPS}", "-an", "-qscale:v", "2", str(td / "%06d.jpg")], stdin=subprocess.DEVNULL, check=True)
    late = ["-af", f"adelay={int(shift * 1000)}:all=1"] if shift > 0 else []
    early = ["-ss", f"{-shift:.3f}"] if shift < 0 else []
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *early, "-i", wav or video, "-vn", *late, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(td / "a.wav")], stdin=subprocess.DEVNULL, check=True)
    frames = [cv2.imread(str(p)) for p in sorted(td.glob("*.jpg"))]
    _rate, audio = wavfile.read(td / "a.wav")
    need = len(frames) * 16000 // FPS
    return frames, np.pad(audio, (0, max(0, need - len(audio))))[:need]


def _overlap(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h)


def _tracks(frames, finder) -> list[dict[int, np.ndarray]]:
    """The faces that stay: {frame: box}, gaps of up to 10 frames allowed."""
    tracks: list[dict[int, np.ndarray]] = []
    small = 360 / min(frames[0].shape[:2])                     # the finder sees faces of about 1/12 of the picture then
    for n in range(0, len(frames), 2):
        for box in finder.detect_faces(frames[n][:, :, ::-1].copy(), conf_th=0.8, scales=[min(1.0, small)]):
            near = [t for t in tracks if n not in t and n - max(t) <= 10 and _overlap(t[max(t)], box[:4]) > 0.4]
            if near:
                max(near, key=lambda t: _overlap(t[max(t)], box[:4]))[n] = box[:4]
            else:
                tracks.append({n: box[:4]})
    return [t for t in tracks if max(t) - min(t) + 1 >= LEAST and len(t) >= 0.3 * (max(t) - min(t) + 1)]


def _crops(frames, track):
    """The face in every frame of its track, 224 px, as SyncNet was taught (the mouth in the lower half)."""
    import cv2
    from scipy.signal import medfilt
    at = np.array(sorted(track))
    where = np.arange(at[0], at[-1] + 1)
    box = np.stack([np.interp(where, at, [track[i][k] for i in at]) for k in range(4)], 1)
    size = medfilt(np.maximum(box[:, 3] - box[:, 1], box[:, 2] - box[:, 0]) / 2, 13)
    x, y = medfilt((box[:, 0] + box[:, 2]) / 2, 13), medfilt((box[:, 1] + box[:, 3]) / 2, 13)
    out = []
    for i, n in enumerate(where):
        s, pad = size[i], int(size[i] * 1.8) + 1
        im = np.pad(frames[n], ((pad, pad), (pad, pad), (0, 0)), "constant", constant_values=110)
        cy, cx = y[i] + pad, x[i] + pad
        out.append(cv2.resize(im[int(cy - s):int(cy + s * 1.8), int(cx - s * 1.4):int(cx + s * 1.4)], (224, 224)))
    return where, np.stack(out), float(np.median(size) * 2), float(np.median(x) / frames[0].shape[1])


def _score(net, crops, audio, device) -> tuple[float, int, float]:
    import python_speech_features
    import torch
    mfcc = torch.from_numpy(python_speech_features.mfcc(audio, 16000).T.astype("float32"))[None, None]
    im = torch.from_numpy(crops.astype("float32")).permute(3, 0, 1, 2)[None]
    last = min(len(crops), len(audio) // 640) - 5
    see, hear = [], []
    with torch.no_grad():
        for i in range(0, last, 20):
            r = range(i, min(last, i + 20))
            see.append(net.forward_lip(torch.cat([im[:, :, v:v + 5] for v in r]).to(device)).cpu())
            hear.append(net.forward_aud(torch.cat([mfcc[:, :, :, v * 4:v * 4 + 20] for v in r]).to(device)).cpu())
    a, b = torch.cat(see), torch.nn.functional.pad(torch.cat(hear), (0, 0, REACH, REACH))
    mean = torch.stack([torch.nn.functional.pairwise_distance(a[[i]].repeat(2 * REACH + 1, 1), b[i:i + 2 * REACH + 1]) for i in range(len(a))], 1).mean(1)
    best = int(mean.argmin())
    return float(mean.median() - mean.min()), best - REACH, float(mean.min())


def main(job_file: str, done_file: str) -> None:
    job = json.loads(Path(job_file).read_text(encoding="utf-8"))
    done_file = str(Path(done_file).resolve())
    sys.path.insert(0, job["tool"])
    os.chdir(job["models"])                                  # the face finder reads its file from there
    import torch
    from eval.detectors import S3FD
    from eval.syncnet.syncnet import S
    device = "cuda" if torch.cuda.is_available() else "cpu"
    net = S(num_layers_in_fc_layers=1024).to(device)
    net.load_state_dict(torch.load("checkpoints/auxiliary/syncnet_v2.model", map_location=device, weights_only=True))
    net.eval()
    finder, seen, done = S3FD(device=device), {}, []
    for n, it in enumerate(job["items"], 1):
        print(f"@@ {n}/{len(job['items'])} Listening", flush=True)
        try:
            with tempfile.TemporaryDirectory() as td:
                frames, audio = _decode(it["video"], it.get("wav") or "", float(it.get("shift") or 0), float(it.get("seconds") or 0), Path(td))
            if (it["video"], it.get("seconds")) not in seen:    # the same clip with another sound: its faces are known
                seen = {(it["video"], it.get("seconds")): [_crops(frames, t) for t in _tracks(frames, finder)]}
            faces = []
            for where, crops, size, x in seen[(it["video"], it.get("seconds"))]:
                score, offset, far = _score(net, crops, audio[where[0] * 640:(where[-1] + 1) * 640], device)
                faces.append({"score": round(score, 2), "offset": offset, "distance": round(far, 2), "frames": len(where), "size": round(size), "x": round(x, 3)})
            done.append({"ok": True, "faces": sorted(faces, key=lambda f: f["x"])})
        except Exception as e:  # noqa: BLE001 - the other clips are still scored
            done.append({"ok": False, "error": f"{type(e).__name__}: {e}"[:400]})
        Path(done_file).write_text(json.dumps(done), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
