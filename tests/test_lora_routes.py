"""LoRA Learning (studio_app/lora_routes.py): listing a step's pictures, the automatic checks, captions, and a training
run with a stand-in trainer (no GPU): every phase's %, the log, the finished LoRA copied to models/loras/."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from studio_app import lora_routes as L
from studio_app.api import Request
from studio_app.common import PlanError


def _pic(path: Path, seed: int, size=(768, 768), blur=False, blank=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    if blank:
        a = np.full((size[1], size[0], 3), 128, np.uint8)
    else:
        a = (rng.random((size[1] // 16, size[0] // 16, 3)) * 255).astype(np.uint8)
        a = np.kron(a, np.ones((16, 16, 1), np.uint8))            # blocks: sharp edges
    im = Image.fromarray(a)
    if blur:
        from PIL import ImageFilter
        im = im.filter(ImageFilter.GaussianBlur(12))
    im.save(path)


@pytest.fixture()
def proj(book):
    d = book
    tr = d / "assets" / "turnarounds"
    for i, view in enumerate(["front", "back", "profile", "three_quarter"]):
        _pic(tr / f"eve_outfit1_{view}.png", i)
    _pic(tr / "eve_outfit1_sheet.png", 9, size=(2048, 512))         # a sheet of views
    _pic(tr / "bob_outfit1_front.png", 20)
    _pic(tr / "bob_outfit1_back.png", 21, size=(256, 256))          # too small
    _pic(tr / "bob_outfit1_profile.png", 22, blank=True)            # blank
    _pic(tr / "eve_outfit2_front.png", 0)                           # the same picture as eve's outfit-1 front: a near-copy
    _pic(d / "assets" / "cast_refs" / "eve.png", 1)                 # Step 11 cast pictures
    _pic(d / "assets" / "cast_refs" / "bob.png", 30, blur=True)     # blurry
    kf = d / "keyframes"
    _pic(kf / "S001-01.png", 40)
    _pic(kf / "S001-01.end.png", 40)                                # the end frame equals the start frame
    (d / "keyframes_v2.json").write_text('{"prompts": {"S001-01": "Image 1 is Eve (a woman). Eve from image 1 walks in the garden."}}',
                                         encoding="utf-8")
    return d


def _get(fn, **q):
    return fn(Request(query={k: [v] for k, v in q.items()}))


def test_cast_lists_only_the_step_11_pictures(proj):
    d = _get(L._images, project="demo", source="cast")
    by = {i["file"]: i for i in d["images"]}
    assert sorted(by) == ["bob.png", "eve.png"] and by["eve.png"]["ok"] and by["eve.png"]["step"] == 11
    assert any("blurry" in f for f in by["bob.png"]["flags"])
    assert by["eve.png"]["url"] == "/file/demo/assets/cast_refs/eve.png"


def test_turnaround_pictures_are_listed_and_checked(proj):
    d = _get(L._images, project="demo", source="turnarounds")
    by = {i["file"]: i for i in d["images"]}
    assert d["subjects"] == ["bob", "eve"] and d["triggers"] == {"bob": "bob1lx", "eve": "eve1lx"}
    assert by["eve_outfit1_back.png"]["ok"] and by["eve_outfit1_profile.png"]["ok"]        # different views are not copies
    assert "sheet" in by["eve_outfit1_sheet.png"]["flags"][0]
    assert "too small" in by["bob_outfit1_back.png"]["flags"][0]
    assert "almost blank" in by["bob_outfit1_profile.png"]["flags"]
    copies = [f for n in ("eve_outfit2_front.png", "eve_outfit1_front.png") for f in by[n]["flags"] if "near-copy" in f]
    assert len(copies) == 1                                                                 # one of the two is kept
    assert len(by) == 9 and all(i["step"] == 12 for i in by.values())
    assert by["eve_outfit1_back.png"]["url"] == "/file/demo/assets/turnarounds/eve_outfit1_back.png"
    assert by["eve_outfit1_front.png"]["url"] == "/file/demo/assets/turnarounds/eve_outfit1_front.png"
    assert by["eve_outfit1_front.png"]["subjects"] == ["eve"] and by["eve_outfit1_front.png"]["view"] == "front"
    assert d["ok"] == sum(1 for i in d["images"] if i["ok"]) and "path" not in by["eve_outfit1_back.png"]


def test_keyframes_name_their_cast_and_flag_the_copy(proj):
    d = _get(L._images, project="demo", source="keyframes")
    by = {i["file"]: i for i in d["images"]}
    assert by["S001-01.png"]["subjects"] == ["eve"]
    assert sum(1 for i in d["images"] if i["ok"]) == 1 and any("near-copy" in f for i in d["images"] for f in i["flags"])
    cap = L.caption({**by["S001-01.png"]}, "keyframes")
    assert "Image 1 is" not in cap and "image 1" not in cap and "eve1lx Eve" in cap


def test_cast_caption_and_bad_input(proj):
    item = {"subjects": ["eve"], "view": "three quarter"}
    assert L.caption(item, "cast") == "eve1lx, eve, the character, three quarter view"
    with pytest.raises(PlanError):
        _get(L._images, project="demo", source="nope")
    with pytest.raises(PlanError):
        _get(L._images, project="", source="cast")
    with pytest.raises(PlanError):
        L._job_dir(proj, "../evil")


@pytest.fixture()
def fake_trainer(proj, tmp_path, monkeypatch):
    """Trainer, base model files and GPU stand-ins; each phase prints a tqdm-like bar, train writes the LoRA."""
    for k in ("dit", "vae", "te"):
        f = tmp_path / "base" / f"{k}.safetensors"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
        monkeypatch.setitem(L.BASE, k, f)
    monkeypatch.setattr(L, "ROOT", tmp_path)
    monkeypatch.setattr(L, "MUSUBI", tmp_path)
    monkeypatch.setattr(L, "LORAS_OUT", tmp_path / "models" / "loras")
    monkeypatch.setattr(L, "_python", lambda: Path(sys.executable))
    monkeypatch.setattr(L, "_gpu_free_mb", lambda: 24000)

    def commands(jd, steps, out_name):
        bar = "import sys,time\nfor i in range(1,5): sys.stdout.write(f'\\r{i*25}%|##| {i}/4 [00:01<00:00]'); sys.stdout.flush(); time.sleep(0.05)\n"
        out = (jd / "output" / f"{out_name}.safetensors").as_posix()
        train = bar + f"import pathlib; p=pathlib.Path('{out}'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b'lora')\n"
        return {"latents": [sys.executable, "-c", bar], "text": [sys.executable, "-c", bar], "train": [sys.executable, "-c", train]}
    monkeypatch.setattr(L, "_commands", commands)
    return tmp_path


def _wait(name, state="running", timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        s = _get(L._status, project="demo", name=name)
        if s["state"] != state:
            return s
        time.sleep(0.1)
    raise AssertionError(f"{name} still {state}")


def test_training_runs_every_phase_and_saves_the_lora(proj, fake_trainer):
    imgs = _get(L._images, project="demo", source="turnarounds")["images"]
    ids = [i["id"] for i in imgs if i["ok"]]
    s = L._train(Request(body={"project": "demo", "source": "turnarounds", "name": "cast_all", "images": ids}))
    assert s["state"] == "running" and s["steps"] == 500 and s["triggers"] == {"bob": "bob1lx", "eve": "eve1lx"}
    jd = proj / "lora" / "cast_all"
    assert len(list((jd / "dataset").glob("*.png"))) == len(ids) and (jd / "dataset" / "001.txt").read_text(encoding="utf-8").count("1lx") == 1
    assert "image_directory" in (jd / "dataset.toml").read_text(encoding="utf-8")
    done = _wait("cast_all")
    assert done["state"] == "done", done
    assert [p["pct"] for p in done["phases"]] == [100.0] * 5 and done["pct"] == 100.0
    assert done["lora"] == "models/loras/demo_cast_all.safetensors" and (fake_fixture := fake_trainer / done["lora"]).read_bytes() == b"lora"
    assert done["checkpoints"] == ["cast_all.safetensors"] and any("4/4" in ln for ln in done["log"])
    jobs = _get(L._jobs, project="demo")
    assert jobs["jobs"][0]["name"] == "cast_all" and jobs["running"] is None and fake_fixture.is_file()


def test_training_refuses_a_busy_gpu_and_no_pictures(proj, fake_trainer, monkeypatch):
    with pytest.raises(PlanError, match="select the pictures"):
        L._train(Request(body={"project": "demo", "source": "turnarounds", "name": "x1", "images": []}))
    monkeypatch.setattr(L, "_gpu_free_mb", lambda: 4000)
    ids = [i["id"] for i in _get(L._images, project="demo", source="turnarounds")["images"] if i["ok"]]
    with pytest.raises(PlanError, match="GPU has 4,000 MB free"):
        L._train(Request(body={"project": "demo", "source": "turnarounds", "name": "x1", "images": ids}))
    with pytest.raises(PlanError, match="none of the selected"):
        L._train(Request(body={"project": "demo", "source": "turnarounds", "name": "x1", "images": ["../../etc/passwd"], "force": True}))


def test_a_failed_phase_is_reported(proj, fake_trainer, monkeypatch):
    monkeypatch.setattr(L, "_commands", lambda jd, steps, out: {k: [sys.executable, "-c", "import sys; print('boom'); sys.exit(3)"] for k in ("latents", "text", "train")})
    ids = [i["id"] for i in _get(L._images, project="demo", source="turnarounds")["images"] if i["ok"]]
    L._train(Request(body={"project": "demo", "source": "turnarounds", "name": "bad", "images": ids}))
    s = _wait("bad")
    assert s["state"] == "failed" and "latents stopped with exit code 3" in s["error"] and "boom" in "\n".join(s["log"])
    assert next(p for p in s["phases"] if p["id"] == "latents")["state"] == "failed"


def test_the_page_has_the_branch_pills_and_the_panel():
    root = Path(__file__).resolve().parent.parent
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    for src in ("props", "turnarounds", "sets", "keyframes"):
        assert f'data-lora-source="{src}"' in html
    assert 'data-lora-source="cast"' not in html                              # the Turnarounds LoRA covers the cast
    assert 'id="panel-lora"' in html and "lora_studio.js" in html and 'class="step-panel lora' not in html
    js = (root / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
    assert 'classList.remove("lora-open")' in js


import json as _json  # noqa: E402
import shutil as _shutil  # noqa: E402
import subprocess as _subprocess  # noqa: E402

from conftest import TOKEN  # noqa: E402

JS = Path(__file__).resolve().parent / "js"


@pytest.mark.skipif(not _shutil.which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed (cd tests/js && npm install)")
def test_the_panel_in_the_page(server, proj):
    r = _subprocess.run(["node", "lora.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True, text=True, timeout=120)
    out = _json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["pills"] == 4 and out["open"] and out["label"] == "Turnarounds" and out["cards"] == 9 and out["flagged"] == 4, out
    assert out["selected"] == "5 selected" and out["flow"][:2] == ["100%", "100%"] and out["name"] == "turnarounds_all", out
    assert out["bobCards"] == 3 and out["bobName"] == "turnarounds_bob" and out["closed"], out
