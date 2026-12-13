"""Pictures of the results: thumbnails, depth maps, ratings, the Compare wall, the showcase and the prompt library."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time

import model_advisor
from bookkit import read_json, write_json
from layout import project_dir as pdir     # a name -> its folder (books/, characters/ or prompts/); see layout.py

from .common import PlanError
from .config import PROJECTS, ROOT
from .log import get_logger
from .projects import read_csv_rows

log = get_logger("gallery")


# ---------------------------------------------------------------- Compare wall, showcase art and the prompt library
REG_LANES = ("regtest_a", "regtest_b", "regtest_i")        # the two lanes of scripts/regress_kaggle.py, and regtest_i: results collected by hand (the regression never writes there)
RATINGS_FILE = PROJECTS / "regression" / "regtest_ratings.json"
ZOMBIE_PROMPT = "a young woman running towards the camera, zombies are chasing her down a city street. not blurry, no cartoon."   # the built-in prompt of the first regression


THUMB_PX = 480


def load_rgb(src):
    """A picture, or one frame from a clip, as an RGB PIL image."""
    from PIL import Image
    if src.suffix.lower() == ".mp4":
        import cv2
        cap = cv2.VideoCapture(str(src))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total // 3))
        ok, frame = cap.read()
        cap.release()
        if not ok:
            raise OSError("cannot read a frame")
        return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    return Image.open(src).convert("RGB")


def _atomic_save_image(im, dest: Path, fmt: str, **save_kw) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=f".{dest.stem}-", suffix=".tmp", delete=False) as tf:
            tmp_path = Path(tf.name)
        im.save(tmp_path, fmt, **save_kw)
        os.replace(tmp_path, dest)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def make_thumb(src, dest):
    """A small JPEG of a picture, or of a frame from a clip, so the grids do not load the full files."""
    im = load_rgb(src)
    im.thumbnail((THUMB_PX, THUMB_PX))
    _atomic_save_image(im, Path(dest), "JPEG", quality=82)


DEPTH_MODEL = "depth-anything/Depth-Anything-V2-Small-hf"      # Apache-2.0, about 100 MB; downloaded once on first use
_DEPTH: dict = {}
DEPTH_LOCK = threading.Lock()
DEPTH_BACKOFF_BASE = 60.0
DEPTH_BACKOFF_MAX = 600.0


def get_depth_device() -> str:
    """Best device for local depth estimation (mps for Apple Silicon, cuda for Nvidia, cpu fallback)."""
    try:
        import torch
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            try:
                torch.zeros(1, device="mps")
                return "mps"
            except Exception as e:
                log.debug("MPS probe failed: %s", e)
        if torch.cuda.is_available():
            return "cuda"
    except Exception as e:
        log.debug("Torch device probe failed: %s", e)
    return "cpu"


def _hf_is_online() -> bool:
    import socket
    try:
        socket.create_connection(("huggingface.co", 443), timeout=0.4).close()
        return True
    except OSError:
        return False


def make_depth(src, dest):
    """A grey depth map (white = near) for the Studio's 3D view, made on this computer by Depth Anything V2 Small."""
    import numpy as np
    from PIL import Image
    im = load_rgb(src)
    im.thumbnail((1024, 1024))
    with DEPTH_LOCK:                                          # one at a time: the model is loaded once and shared
        now = time.monotonic()
        retry_after = float(_DEPTH.get("retry_after") or 0.0)
        if _DEPTH.get("failed") and now < retry_after:
            wait_s = max(1, int(retry_after - now))
            raise RuntimeError(f"Depth model unavailable (retrying in {wait_s}s): {_DEPTH['failed']}")
        if "pipe" not in _DEPTH:
            try:
                from transformers import pipeline
                dev = get_depth_device()
                online = _hf_is_online()
                if not online:
                    os.environ["HF_HUB_OFFLINE"] = "1"
                    try:
                        import huggingface_hub.constants
                        huggingface_hub.constants.HF_HUB_OFFLINE = True
                    except Exception as e:
                        log.debug("Could not set HF_HUB_OFFLINE: %s", e)
                _DEPTH["pipe"] = pipeline("depth-estimation", model=DEPTH_MODEL, device=dev)
                _DEPTH.pop("failed", None)
                _DEPTH.pop("fail_count", None)
                _DEPTH.pop("retry_after", None)
            except Exception as e:
                fails = int(_DEPTH.get("fail_count") or 0) + 1
                backoff = min(DEPTH_BACKOFF_MAX, DEPTH_BACKOFF_BASE * (2 ** min(fails - 1, 4)))
                _DEPTH["failed"] = str(e)
                _DEPTH["fail_count"] = fails
                _DEPTH["retry_after"] = now + backoff
                raise
        depth = _DEPTH["pipe"](im)["depth"]
    arr = np.asarray(depth.resize(im.size), dtype="float32")
    lo, hi = np.percentile(arr, 1), np.percentile(arr, 99)
    arr = np.clip((arr - lo) / max(hi - lo, 1e-6), 0, 1)
    _atomic_save_image(Image.fromarray((arr * 255).astype("uint8")), Path(dest), "PNG")


def load_ratings():
    return read_json(RATINGS_FILE, {}) if RATINGS_FILE.exists() else {}


def save_rating(key, stars, keep):
    """Remember your stars (0-5) and Keep tick for one regression result; the key is "<lane>/<path under it>"."""
    if not re.fullmatch(r"regtest_[abi]/[A-Za-z0-9_./-]+", str(key)) or ".." in str(key):
        raise PlanError("bad result name")
    try:
        stars = max(0, min(5, int(stars)))
    except (TypeError, ValueError):
        raise PlanError("stars must be a number from 0 to 5") from None
    ratings = load_ratings()
    ratings[key] = {"stars": stars, "keep": bool(keep)}
    RATINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    write_json(RATINGS_FILE, ratings)
    return ratings[key]


def regression_minutes():
    """{(model, prompt text): minutes} from the regression reports (the zombie report has no prompt field)."""
    out = {}
    for name in ("regression_kaggle_report.zombie.json", "regression_kaggle_report.json"):
        rep = read_json(ROOT / name, {}) if (ROOT / name).exists() else {}
        for model, v in rep.items():
            if isinstance(v, dict) and v.get("result") == "PASS":
                out[(model, " ".join(str(v.get("prompt", ZOMBIE_PROMPT)).split()))] = v.get("minutes")
    return out


def compare_data():
    """Every regression picture and clip, grouped by the prompt that made it, with your ratings: {"prompts": [{"text", "items": [...]}]}."""
    groups: dict = {}
    ratings, minutes = load_ratings(), regression_minutes()
    for lane in REG_LANES:
        d = pdir(lane)
        if not d.is_dir():
            continue
        csvs = {n: read_csv_rows(d / n) for n in ("all_images.csv", "all_shots.csv")}
        for sub, pattern, kind, csv_name in (("images", "*/image-*.png", "image", "all_images.csv"), ("videos", "*/shot-*.mp4", "video", "all_shots.csv")):
            for f in (d / sub).glob(pattern) if (d / sub).exists() else []:
                n = int(re.findall(r"\d+", f.stem)[0])
                rows = csvs[csv_name]
                text = " ".join((rows[n - 1].get("prompt") or "").split()) if 0 < n <= len(rows) else ""
                if not text:
                    continue
                key = f"{lane}/{f.relative_to(d).as_posix()}"
                r = ratings.get(key, {})
                groups.setdefault(text, []).append({"model": f.parent.name, "kind": kind, "file": key, "row": n, "size": f.stat().st_size, "mtime": f.stat().st_mtime,
                                                    "stars": r.get("stars", 0), "keep": bool(r.get("keep")), "minutes": minutes.get((f.parent.name, text))})
    out = []
    for text, items in groups.items():
        latest = {}
        for it in sorted(items, key=lambda x: x["mtime"]):         # one result per model: the newest
            latest[(it["model"], it["kind"])] = it
        items = sorted(latest.values(), key=lambda x: (x["kind"], x["model"]))
        out.append({"text": text, "newest": max(i["mtime"] for i in items), "items": items})
    out.sort(key=lambda g: -g["newest"])
    return {"prompts": out}


def showcase():
    """Pictures and one clip made by your own models, used as the Studio's own artwork: {"hero": file or None, "art": [files]}.
    Only results you rated 4 stars or more, plus results of the built-in street-chase prompt, are used: unfiltered models can make
    unsuitable pictures, and nothing should reach the page header without you choosing it."""
    items = []
    for g in compare_data()["prompts"]:
        for it in g["items"]:
            if it["stars"] >= 4 or g["text"] == ZOMBIE_PROMPT:
                items.append(it)
    vids = sorted((i for i in items if i["kind"] == "video" and i["size"] > 60_000), key=lambda i: (-i["stars"], -i["mtime"]))
    imgs = sorted((i for i in items if i["kind"] == "image" and i["size"] > 150_000), key=lambda i: (-i["stars"], -i["mtime"]))
    seen, art = set(), []
    for i in imgs:                                            # at most one picture per model, so the artwork is varied
        if i["model"] not in seen:
            seen.add(i["model"]); art.append(i["file"])
    return {"hero": vids[0]["file"] if vids else None, "art": art[:12]}


_templates_mtime = None


def _templates():
    """scripts/templates.py, read again when the file has changed since it was last read: prompts added to the library show
    up on the next visit to the Prompt Library, without restarting the Studio. A file that no longer loads keeps the last
    good list (the error is logged)."""
    global _templates_mtime
    import importlib
    import templates
    try:
        mtime = Path(templates.__file__).stat().st_mtime
    except OSError:
        return templates
    if _templates_mtime is None:
        _templates_mtime = mtime
    elif mtime != _templates_mtime:
        _templates_mtime = mtime
        try:
            templates = importlib.reload(templates)
        except Exception as e:  # a half-saved or broken file: keep serving what was loaded
            print(f"[gallery] scripts/templates.py did not load, keeping the previous prompts: {e}", flush=True)
    return templates


PROMPT_SETS = PROJECTS / "prompts"       # Create Anything's prompt sets: projects/prompts/<set>/
_STYLE_TAIL = re.compile(r"\.\s*Style:\s.*$", re.S)   # the Visual Style words a picked model's run adds to each row


def _prompt_key(text: str) -> str:
    """A prompt as the library matches it: whitespace collapsed, trailing ", ." dropped (a run trims those before it adds
    the style words)."""
    return " ".join(str(text or "").split()).rstrip(" ,.")


def _typed_prompt(row_prompt: str) -> str:
    """The prompt as it was typed, from a picked model's row: the run adds the Look's words (", <words>",
    model_advisor.apply_look) and then the Visual Style's (". Style: <words>", single_prompts.prompt_plan)."""
    text = _STYLE_TAIL.sub("", str(row_prompt or "")).rstrip(" ,.")
    for st in model_advisor.STYLE.values():
        words = st["positives"].rstrip(" ,.")
        if text.endswith(f", {words}"):
            return text[: -len(words) - 2]
    return text


def prompt_set_results() -> dict:
    """Pictures and clips made in Create Anything, by the prompt that made them: {prompt key: [items]}.
    Two kinds of file in projects/prompts/<set>/:
      - the built-in render (images/single_*.png, videos/single_*.mp4): its prompt as typed, from the .render.json beside it;
      - a picked model's run (images/<model>/image-N.png, videos/<model>/shot-N.mp4): row N of the set's all_images.csv /
        all_shots.csv, without the Look and Visual Style words the run added. Create Anything only ever appends rows to these, so a
        row number keeps its prompt.
    Each item is like compare_data()'s, its file "<set>/<path>" (served by /file/), with no rating (stars 0)."""
    groups: dict = {}
    if not PROMPT_SETS.is_dir():
        return groups

    def add(text, f, d, model, kind, row=0):
        key = _prompt_key(text)
        if not key:
            return
        try:
            st = f.stat()
        except OSError:
            return
        if st.st_size <= 0:
            return
        groups.setdefault(key, []).append({"model": model or "", "kind": kind, "file": f"{d.name}/{f.relative_to(d).as_posix()}",
                                           "row": row, "size": st.st_size, "mtime": st.st_mtime, "stars": 0, "keep": False, "minutes": None})

    for d in sorted(p for p in PROMPT_SETS.iterdir() if p.is_dir()):
        for sub, ext, kind in (("images", "png", "image"), ("videos", "mp4", "video")):
            for side in (d / sub).glob(f"single_*.{ext}.render.json") if (d / sub).is_dir() else []:
                try:
                    doc = json.loads(side.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                f = side.with_name(side.name[: -len(".render.json")])
                if isinstance(doc, dict) and f.is_file():
                    add(doc.get("prompt"), f, d, str(doc.get("model") or ""), kind)
        for sub, pattern, kind, csv_name in (("images", "*/image-*.png", "image", "all_images.csv"),
                                             ("videos", "*/shot-*.mp4", "video", "all_shots.csv")):
            if not (d / sub).is_dir() or not (d / csv_name).is_file():
                continue
            rows = read_csv_rows(d / csv_name)
            for f in (d / sub).glob(pattern):
                nums = re.findall(r"\d+", f.stem)
                n = int(nums[0]) if nums else 0
                if 0 < n <= len(rows):
                    add(_typed_prompt(rows[n - 1].get("prompt") or ""), f, d, f.parent.name, kind, n)
    return groups


LIBRARY_MEDIA = ROOT / "prompt_library"   # Neon/prompt_library/<template id>/: the pictures and clips of the library's tiles
LIBRARY_SLUG = "prompt_library"            # its name in /file/ and /thumb/ URLs (handler.media_base)
LIBRARY_TYPES = {".png": "image", ".jpg": "image", ".mp4": "video"}   # what /file/ and /thumb/ serve


def _flat_name(set_name: str, rel: str) -> str:
    """The name a Create Anything result gets in prompt_library/<id>/: its set and path, flattened (one folder per prompt)."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{set_name}__{rel.replace('/', '__')}")


LIBRARY_PX = 768          # longest side of a picture saved in prompt_library/: enough for a tile and its enlarged view
LIBRARY_CLIP_PX = 640     # longest side of a clip saved there
_SYNC_LOCK = threading.Lock()   # two page loads at once must not make the same file


def _save_reduced(src: Path, dest: Path) -> None:
    """A small copy of src: a picture as a JPEG of at most LIBRARY_PX on its longest side, a clip as an MP4 of at most
    LIBRARY_CLIP_PX that plays in the page. The copy gets src's time, so the newest result stays newest."""
    if src.suffix.lower() == ".mp4":
        import post_tools
        part = dest.with_name(dest.name + ".part")          # not a served type: a half-made clip never shows
        n = LIBRARY_CLIP_PX
        try:
            r = subprocess.run([post_tools._ffmpeg_bin(), "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
                                "-vf", f"scale='min({n},iw)':'min({n},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                                "-c:v", "libx264", "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k",
                                "-movflags", "+faststart", "-f", "mp4", str(part)],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
            if r.returncode != 0 or not part.is_file() or part.stat().st_size <= 0:
                raise RuntimeError(f"ffmpeg: {(r.stderr or '').strip()[-300:]}")
            os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)
    else:
        im = load_rgb(src)
        im.thumbnail((LIBRARY_PX, LIBRARY_PX))
        _atomic_save_image(im, dest, "JPEG", quality=82, optimize=True)
    st = src.stat()
    os.utime(dest, (st.st_atime, st.st_mtime))


def _drop_old_snapshot(clip: Path, source: str) -> None:
    """Remove the still that stood for this clip before clips were kept: only a file whose own record says it is the
    snapshot of the same source. A picture put there by hand is never touched."""
    still = clip.with_suffix(".jpg")
    side = still.with_name(still.name + ".json")
    try:
        rec = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(rec, dict) and rec.get("snapshot_of_video") is True and rec.get("from") == source:
        try:
            still.unlink(missing_ok=True)
            side.unlink(missing_ok=True)
        except OSError as e:                         # open in another program: tried again on the next load
            log.info("old snapshot %s not removed: %s", still, e)


def sync_library_media(templates_list) -> int:
    """_sync_library_media, one at a time."""
    with _SYNC_LOCK:
        return _sync_library_media(templates_list)


def _sync_library_media(templates_list) -> int:
    """Save each Create Anything result made from a library prompt into prompt_library/<that prompt's id>/, reduced to save
    disk space: a picture as a JPEG of at most LIBRARY_PX, a clip as an MP4 of at most LIBRARY_CLIP_PX (it takes the place
    of the still saved for it before). A small <file>.json beside it says the prompt, model and where it came from. The
    prompt set keeps its own full-size file. A result already saved is not saved again; one that cannot be read (no PIL /
    FFmpeg, a broken file) is skipped, never copied full size. Returns how many files were saved."""
    # a video prompt also without its sound sentence: "Use this" puts that in the frame's own Sound effects box
    split = _templates().split_audio
    ids: dict = {}                                    # prompt -> {kind: template id}: a picture and a video prompt may share their text
    for t in templates_list:
        if re.fullmatch(r"[a-z0-9_]{1,80}", str(t.get("id") or "")):
            for text in (split(t)["video_prompt"], t["prompt"]):
                ids.setdefault(_prompt_key(text), {})[t.get("kind")] = t["id"]
    saved = 0
    for key, items in prompt_set_results().items():
        tids = ids.get(key)
        if not tids:
            continue
        for it in items:
            tid = tids.get(it["kind"]) or next(reversed(tids.values()))
            set_name, rel = it["file"].split("/", 1)
            src = PROMPT_SETS / set_name / rel
            if src.suffix.lower() not in LIBRARY_TYPES:
                continue
            dest = LIBRARY_MEDIA / tid / (_flat_name(set_name, rel).rsplit(".", 1)[0] + (".mp4" if it["kind"] == "video" else ".jpg"))
            source = f"projects/prompts/{it['file']}"
            if dest.exists():
                if it["kind"] == "video":
                    _drop_old_snapshot(dest, source)
                continue
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                _save_reduced(src, dest)
                dest.with_name(dest.name + ".json").write_text(json.dumps(
                    {"prompt": key, "model": it["model"], "from": source, "snapshot_of_video": False}, indent=2, ensure_ascii=False), encoding="utf-8")
                saved += 1
                if it["kind"] == "video":
                    _drop_old_snapshot(dest, source)
            except Exception as e:                    # no PIL / FFmpeg, an unreadable file, a full disk
                dest.unlink(missing_ok=True)
                print(f"[gallery] could not save a reduced copy of {src} for the prompt library: {e}", flush=True)
    return saved


def library_media(tid: str) -> list:
    """The pictures and clips in prompt_library/<tid>/ (copied from Create Anything, or put there by hand), newest first.
    A file put there by hand needs no record: the folder's name says which prompt it is for."""
    d = LIBRARY_MEDIA / tid
    if not d.is_dir():
        return []
    items = []
    for f in d.iterdir():
        kind = LIBRARY_TYPES.get(f.suffix.lower())
        if not kind or not f.is_file():
            continue
        try:
            st = f.stat()
        except OSError:                              # removed while the folder was read
            continue
        side = f.with_name(f.name + ".json")
        try:
            meta = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
        except (OSError, ValueError):                # a broken record: the picture still shows
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        if st.st_size <= 0:
            continue
        label = str(meta.get("model") or "your picture") + (" · video snapshot" if meta.get("snapshot_of_video") else "")
        items.append({"file": f"{LIBRARY_SLUG}/{tid}/{f.name}", "kind": kind, "model": label,
                      "mtime": st.st_mtime, "stars": 0})
    return sorted(items, key=lambda i: -i["mtime"])


def library():
    """The prompt library, each template with a sample: the newest picture or clip in prompt_library/<template id>/ (Create
    Anything's results from that prompt are copied there first, see sync_library_media), else the best-rated regression
    result (compare_data) of the same prompt."""
    templates = _templates()
    sync_library_media(templates.TEMPLATES)
    regression: dict = {}
    for g in compare_data()["prompts"]:
        regression.setdefault(_prompt_key(g["text"]), []).extend(g["items"])
    out = []
    for t in templates.TEMPLATES:
        items = (library_media(t["id"]) if re.fullmatch(r"[a-z0-9_]{1,80}", str(t.get("id") or "")) else []) or \
            sorted(regression.get(_prompt_key(t["prompt"]), []), key=lambda i: (-i["stars"], -i["mtime"]))
        want = [i for i in items if i["kind"] == t["kind"]] or items
        out.append({**t, **templates.split_audio(t), "sample": ({"file": want[0]["file"], "kind": want[0]["kind"], "model": want[0]["model"]} if want else None)})
    return {"templates": out}
