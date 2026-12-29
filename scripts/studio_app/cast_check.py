"""Does a rendered keyframe or clip show the cast it should? A local vision model (Ollama, on this computer) only
DESCRIBES what it sees: each person, animal, robot or creature, with its main colour and hair. Studio then compares that
description with the cast records (cast_records) itself: an extra person, a missing character, a fox of the wrong
colour, a robot drawn as a person. A yes/no "is this picture right?" question to a small vision model passed nearly
everything (the red fox, the people on the empty rooftop); a description it gets right far more often.

Nothing here stops a render: without Ollama or a vision model the check says so and passes.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

import gpu_line

log = logging.getLogger(__name__)

_FIGURE_KINDS = ("person", "animal", "robot", "creature", "toy")
# a breed is its animal: "a large black labrador" drawn as "dog" was "Rex is drawn as a dog", two redraws for nothing
_BREEDS = {
    "dog": {"labrador", "retriever", "poodle", "terrier", "beagle", "puppy", "hound", "spaniel", "collie", "bulldog",
            "dachshund", "husky", "corgi", "pug", "chihuahua", "shepherd", "rottweiler", "dalmatian", "greyhound",
            "boxer", "mastiff", "doberman", "schnauzer", "pomeranian", "sheepdog", "lab", "pup", "mutt", "setter",
            "pointer", "whippet", "samoyed", "akita", "malamute", "bernese", "newfoundland"},
    "cat": {"kitten", "tabby", "siamese", "persian", "kitty", "tomcat", "calico", "moggy"},
    "horse": {"pony", "stallion", "mare", "foal", "colt", "filly", "mustang"},
    "bird": {"parrot", "crow", "raven", "owl", "hawk", "eagle", "gull", "sparrow", "robin", "pigeon", "budgie", "finch"},
    "rabbit": {"bunny", "hare"},
    "bear": {"cub", "grizzly"},
}
_TOY_RE = re.compile(r"(?i)\b(?:toy|doll|puppet|plush|figurine|action\s+figure|teddy|stuffed|rag[- ]doll|marionette)s?\b")
# looks whose picture has no colour to compare (#3/#20): black and white, one ink, a silhouette, a line on black
MONO_LOOKS = ("noir", "charcoal_sketch", "scratchboard", "shadow_puppet", "line_diagram", "golden_neon_sketch",
              "chalkboard_doodle", "pencil_flipbook", "blueprint_tech", "silent", "monochrome", "black_and_white")
# looks where everyone is made as a toy, a puppet or a doll: a "toy" the model sees is a cast member, not a prop
TOY_LOOKS = ("toy_bricks", "tin_toy", "plush_doll", "puppet_muppet", "felt", "claymation", "glazed_ceramic", "papercraft",
             "paper_cutout", "fabric_collage", "shadow_puppet")


def project_look(pd: Path) -> str:
    """The project's look id: Step 02's (global_params.json), else the production's master style ("" when none)."""
    try:
        import step_layout
        gp = json.loads((step_layout.project_path(pd) / "global_params.json").read_text(encoding="utf-8"))
        if isinstance(gp, dict) and str(gp.get("look") or "").strip():
            return str(gp["look"]).strip()
    except (OSError, ValueError):
        pass
    try:
        import production
        return str(production.load(pd).get("master") or "")
    except Exception:  # noqa: BLE001 - no look: the plain checks
        return ""
_COLOURS = ("white", "black", "red", "orange", "grey", "gray", "silver", "brown", "blue", "green", "yellow", "gold",
            "golden", "pink", "purple", "tan", "cream", "rusty", "rust", "copper", "bronze", "beige", "navy", "burgundy")
_SAME_COLOUR = {"gray": "grey", "golden": "gold", "rust": "rusty", "copper": "rusty", "bronze": "rusty",
                "tan": "brown", "beige": "brown", "cream": "white", "navy": "blue", "burgundy": "red"}

# A red fox is orange, and brown in the shade: every good picture of one was failed and drawn three times
_FURRED = {"fox", "squirrel", "dog", "cat", "cow", "calf", "deer", "horse", "pony", "panda", "wolf", "kangaroo", "ox", "goat", "pig"}


def _coat_fits(got: set[str], wanted: set[str], nouns: set[str]) -> bool:
    """Is this the animal's colour, as people name colours of animals?"""
    if wanted & {"red", "orange", "rusty"}:
        wanted = wanted | {"red", "orange", "rusty"} | ({"brown"} if nouns & _FURRED else set())
    elif "brown" in wanted:
        wanted = wanted | {"rusty"}
    return bool(got & wanted)


_DESCRIBE = ("List every person, animal, robot, creature and toy figure (a doll, puppet, plush or action figure) you can "
             "see in this picture, also small or distant ones, silhouettes and ones seen only in part. For each give: "
             "\"kind\" (person / animal / robot / creature / toy), \"what\" (one or two "
             "words: man, woman, girl, boy, fox, crow, robot ...), \"colour\" (the main colour of its fur, body or top "
             "garment), \"hair\" (hair colour, or \"\"). Do not guess what is not visible. Reply with JSON only: "
             "{\"figures\": [{\"kind\": \"...\", \"what\": \"...\", \"colour\": \"...\", \"hair\": \"...\"}]}. "
             "An empty place gives {\"figures\": []}.")


_CHILD = re.compile(r"(?i)\b(?:girl|boy|child|kid|toddler|baby|(?:[1-9]|1[0-2])-year-old|(?:five|six|seven|eight|"
                    r"nine|ten|eleven|twelve)-year-old)\b")
_ADULT = re.compile(r"(?i)\b(?:man|woman|adult|lady|gentleman|old|elderly)\b")
_HAIR_SAME = {"blonde": "blond", "golden": "blond", "yellow": "blond", "sandy": "blond", "chestnut": "brown",
              "auburn": "red", "ginger": "red", "copper": "red", "silver": "grey", "gray": "grey", "white": "grey",
              "salt": "grey", "raven": "black", "brunette": "brown"}
_HAIR_WORDS = {"black", "brown", "blond", "red", "grey"}


def _hair_colours(text: str) -> set[str]:
    """The hair colours a text names. "dark" is black or brown: a woman with "dark hair pulled back" drawn with dark
    brown hair was stopped as "brown hair, not black"."""
    words = re.findall(r"[a-z]+", str(text or "").lower())
    out = {_HAIR_SAME.get(w, w) for w in words}
    if "dark" in words:
        out |= {"black", "brown"}
    return out & _HAIR_WORDS


def _vision() -> tuple[str, str] | None:
    try:
        from studio_app import local_vision_qa
        probe = local_vision_qa.detect_ollama_vision_models(timeout=1.5)
    except Exception:  # noqa: BLE001
        return None
    if not probe.get("running") or not probe.get("best_model"):
        return None
    return str(probe["base_url"]), str(probe["best_model"])


def _jpeg_b64(png: Path, px: int) -> str:
    """The picture at `px` on its long side: at full size (1792 px) qwen2.5vl reported an empty snowfield around a
    large white fox; at 768 px it saw the fox."""
    import io

    from PIL import Image
    im = Image.open(png).convert("RGB")
    im.thumbnail((px, px))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def describe(png: Path, timeout: float = 90.0, px: int = 768) -> dict[str, Any] | None:
    """{"figures": [...], "model": ...} for one picture, or None when no local vision model answers."""
    v = _vision()
    if v is None or not (png.is_file() and png.stat().st_size > 100):
        return None
    base, model = v
    try:
        image = _jpeg_b64(png, px)
    except Exception:  # noqa: BLE001 - an unreadable picture is no reason to stop
        return None
    req_body: dict[str, Any] = {"model": model, "stream": False, "format": "json", "keep_alive": "2m",
                                # a reply that loops ("crow, crow, crow…") ran past 90 s: a list of figures fits in 400 tokens
                                "options": {"temperature": 0.0, "num_predict": 400, "num_ctx": 8192},
                                "messages": [{"role": "user", "content": _DESCRIBE, "images": [image]}]}
    from studio_app import local_vision_qa
    if "thinking" in local_vision_qa.capabilities(model, base):
        req_body["think"] = False                 # qwen3.8: a list of figures needs no thinking (it used the 400 tokens on it)
    body = json.dumps(req_body).encode()
    req = urllib.request.Request(f"{base}/api/chat", data=body, headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with gpu_line.asking(req, timeout, "Checking the cast in a picture", model) as r:
            content = str((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "")
    except Exception as e:  # noqa: BLE001 - a check that cannot run never stops a render
        log.debug("cast check: vision model failed: %s", e)
        return None
    try:
        data = json.loads(content[content.find("{"):content.rfind("}") + 1] or "{}")
    except ValueError:
        # cut off at the reply cap while listing a crowd ("man, man, man…" on the rooftop plate): every complete
        # figure it listed still counts
        data = {"figures": [json.loads(m) for m in re.findall(r"\{[^{}]*\"kind\"[^{}]*\}", content)]}
    figs = []
    for f in data.get("figures") or []:
        if not isinstance(f, dict):
            continue
        kind = str(f.get("kind") or "").strip().lower()
        kind = "robot" if kind in ("machine", "android") else kind
        kind = "toy" if kind in ("doll", "puppet", "figure", "figurine", "plush") else kind
        kind = "person" if kind == "silhouette" else kind
        if kind not in _FIGURE_KINDS:
            continue
        figs.append({"kind": kind, "what": str(f.get("what") or "").strip().lower()[:40],
                     "colour": str(f.get("colour") or f.get("color") or "").strip().lower()[:40],
                     "hair": str(f.get("hair") or "").strip().lower()[:40]})
    return {"figures": figs, "model": model}


# ---------------------------------------------------------------------------------------------------- what to expect
def expected(pd: Path, names: list[str]) -> list[dict[str, Any]]:
    """For each character of the shot: its record's kind, what it is (its noun), its colour words and hair."""
    try:
        import cast_records
        import continuity_book
        cast = [c for c in (continuity_book.load(pd) or {}).get("characters") or [] if isinstance(c, dict)]
    except Exception:  # noqa: BLE001
        return []
    out = []
    for n in names or []:
        ent = cast_records.find(cast, n)
        if ent is None and cast:
            continue        # not cast (weather, a crowd, a prop named as a character): nothing to count
        rec = (ent or {}).get("record") if isinstance((ent or {}).get("record"), dict) else None
        if not rec:
            kind = cast_records.kind_of(str(n), str((ent or {}).get("token") or ""))
            rec = {"kind": kind, "who": str((ent or {}).get("token") or n)[:80], "hair": "", "outfit": ""}
        who = str(rec.get("who") or "").lower()
        kind = {"machine": "robot"}.get(str(rec.get("kind") or "person"), str(rec.get("kind") or "person"))
        if _TOY_RE.search(who) or _TOY_RE.search(str(n)):
            kind = "toy"                         # KIBBLE (shrinking to toy), a ventriloquist's doll: a toy figure
        nouns = re.findall(r"[a-z]+", f"{who} {cast_records.bare_name(str(n))}")
        nouns += [sp for sp, breeds in _BREEDS.items() if set(nouns) & breeds]    # a labrador is the dog it is drawn as
        out.append({"name": str(n), "kind": kind, "who": who, "nouns": set(nouns),
                    "colours": {_SAME_COLOUR.get(c, c) for c in re.findall(r"[a-z]+", who) if c in _COLOURS}
                    if kind != "person" else set(),
                    "hair": _hair_colours(str(rec.get("hair") or "")) if kind == "person" else set()})
    return out


def _for_look(figs: list[dict[str, Any]], want: list[dict[str, Any]], look: str) -> tuple[list[dict], list[dict]]:
    """Figures and cast adjusted to the look: no colours or hair in a black-and-white or silhouette look, and in a look
    where everyone is a toy or a puppet the toys the model sees are the cast (people, or animals by their noun)."""
    low = str(look or "").lower()
    if any(k in low for k in MONO_LOOKS):
        figs = [{**f, "colour": "", "hair": ""} for f in figs]
        want = [{**w, "colours": set(), "hair": set()} for w in want]
    if any(k in low for k in TOY_LOOKS):
        species = {n for w in want if w["kind"] == "animal" for n in w["nouns"]}
        figs = [{**f, "kind": "animal" if set(re.findall(r"[a-z]+", f["what"])) & species else "person"}
                if f["kind"] == "toy" else f for f in figs]
        want = [{**w, "kind": "person"} if w["kind"] == "toy" else w for w in want]
    else:
        # a cast toy seen as a toy, or (a puppet looks like one) as a small person or creature, or (a tin toy) a robot: never an extra
        n_toys = sum(1 for w in want if w["kind"] == "toy")
        got = [f for f in figs if f["kind"] == "toy"]
        if len(got) < n_toys:
            spare = n_toys - len(got)
            cast_nouns = {n for w in want if w["kind"] != "toy" for n in w["nouns"]}
            # the figure least like the rest of the cast is the toy ("small man" beside the boy who is Sam)
            for f in sorted(figs, key=lambda x: bool(set(re.findall(r"[a-z]+", x["what"])) & cast_nouns)):
                if spare and f["kind"] in ("person", "creature", "robot") and sum(x["kind"] == f["kind"] for x in figs) > sum(
                        w["kind"] == f["kind"] for w in want):
                    f["kind"] = "toy"
                    spare -= 1
    return figs, want


_PLAIN = {"a", "an", "the", "of", "with", "and", "in", "small", "large", "big", "young", "old", *_COLOURS}


def still_wrong(pd: Path, qa: dict[str, Any], names: list[str]) -> list[str]:
    """The faults of an earlier check that today's rule still finds in what was seen then. Only a wrong colour is judged
    again; the picture is not looked at."""
    old = [str(p) for p in qa.get("problems") or []]
    if not qa.get("figures") or not any(re.search(r" is [\w -]+, not ", p) for p in old):
        return old
    now = compare({"figures": qa["figures"]}, expected(pd, names), look=project_look(pd))
    return [p for p in old if p in now or not re.search(r" is [\w -]+, not ", p)] or [p for p in now if " is drawn as a " in p]


def compare(desc: dict[str, Any], want: list[dict[str, Any]], *, part_shot: bool = False, look: str = "", said: str = "") -> list[str]:
    """What the picture gets wrong against the cast. Lenient on purpose: only a clear extra, a missing kind, a wrong
    species or a plainly wrong colour counts (a small vision model miscounts by one in a crowd; that is no fault).
    `look`: the project's look (no colour checks in black and white; toys are the cast in a toy look).
    `said`: the shot in words: an animal, a toy or a machine it speaks of belongs in a shot without cast."""
    figs, want = _for_look([dict(f) for f in desc.get("figures") or []], list(want), look)
    problems: list[str] = []
    if not want:
        words = set(re.findall(r"[a-z]+", said.lower()))
        words |= {sp for sp, breeds in _BREEDS.items() if words & breeds}         # the copper robin is the bird that is seen
        figs = [f for f in figs if f["kind"] == "person" or not words & set(re.findall(r"[a-z]+", f["what"] or f["kind"]))]
        if figs:
            from collections import Counter
            n = Counter(f["what"] or f["kind"] for f in figs)
            problems.append("an empty shot has " + ", ".join(f"{c} {w}" for w, c in n.most_common(4)) + " in it")
        return problems
    # a cast robot (or creature) the picture shows as a person: one fault, not also "an extra person"
    misdrawn = sum(1 for k in ("robot", "creature")
                   if any(w["kind"] == k for w in want) and not any(f["kind"] == k for f in figs)) if not part_shot else 0
    # only a person more than the cast's people can be the misdrawn robot (the keeper is not the storm)
    misdrawn = min(misdrawn, max(0, sum(f["kind"] == "person" for f in figs) - sum(w["kind"] == "person" for w in want)))
    for kind in _FIGURE_KINDS:
        seen = [f for f in figs if f["kind"] == kind]
        need = [w for w in want if w["kind"] == kind]
        if kind == "person" and misdrawn:
            seen = seen[misdrawn:]
        if kind == "animal":
            # one cast animal against a flock of crows in the sky is fine; count only those of the cast's species
            species = {n for w in need for n in w["nouns"]}
            seen_same = [f for f in seen if set(re.findall(r"[a-z]+", f["what"])) & species]
            if need and not seen_same and seen and not part_shot:
                problems.append(f"{need[0]['name']} is drawn as a {seen[0]['what'] or 'different animal'}")
            elif need and not seen and not part_shot:
                problems.append(f"{need[0]['name']} is not in the picture")
            if len(seen_same) > len(need):
                problems.append(f"{len(seen_same)} {need[0]['name'] if need else 'animals'} instead of {len(need)}")
            for w in need:                                   # each beside its own figure: the fox was held against the panther's black
                own = [f for f in seen_same if set(re.findall(r"[a-z]+", f["what"])) & (w["nouns"] - _PLAIN)]
                cols = [{_SAME_COLOUR.get(c, c) for c in re.findall(r"[a-z]+", f["colour"]) if c in _COLOURS} for f in own]
                if own and w["colours"] and all(cols) and not any(_coat_fits(c, w["colours"], w["nouns"]) for c in cols):
                    problems.append(f"{w['name']} is {own[0]['colour']}, not {' '.join(sorted(w['colours']))}")
                strange = [f for f in seen if f not in seen_same and f["colour"] and not (
                    {_SAME_COLOUR.get(c, c) for c in re.findall(r"[a-z]+", f["colour"])} & w["colours"])]
                if seen_same and not own and w["colours"] and strange and not part_shot:
                    problems.append(f"{w['name']} is drawn as a {strange[0]['what'] or 'different animal'}")
            continue
        if kind == "person" and len(need) == 1 and len(seen) == 1:
            w, f = need[0], seen[0]
            got_hair = _hair_colours(f["hair"])
            if w["hair"] and got_hair and not (got_hair & w["hair"]):
                problems.append(f"{w['name']} has {f['hair']} hair, not {' '.join(sorted(w['hair']))}")
            want_child = bool(_CHILD.search(w["who"]))
            got_child = bool(_CHILD.search(f["what"]))
            got_adult = bool(_ADULT.search(f["what"]))
            if part_shot and not f["hair"]:
                pass                                 # a pair of hands: no telling whose age that is
            elif want_child and got_adult and not got_child:
                problems.append(f"{w['name']} is drawn as an adult ({f['what']}), not a child")
            elif not want_child and got_child and not got_adult and _ADULT.search(w["who"]):
                problems.append(f"{w['name']} is drawn as a child ({f['what']}), not an adult")
        if len(seen) > len(need) and kind in ("person", "robot"):
            extra = len(seen) - len(need)
            problems.append(f"{extra} extra {'person' if kind == 'person' else kind}{'s' if extra > 1 and kind != 'person' else ''}"
                            f"{' (people)' if extra > 1 and kind == 'person' else ''} in the picture")
        if need and not seen and not part_shot:
            if kind in ("robot", "creature") and misdrawn:
                problems.append(f"{need[0]['name']} is drawn as a person, not a {kind}")
            else:
                problems.append(f"{need[0]['name']} is not in the picture")
    return problems


def _describe_sure(png: Path, want: list[dict[str, Any]]) -> dict[str, Any] | None:
    """describe(), asked again at another size when it saw nobody in a shot that should have someone (it misses a
    figure now and then; a second look is cheaper than a needless re-render)."""
    d = describe(png)
    if d is not None and not d["figures"] and want:
        d2 = describe(png, px=1024)
        if d2 is not None and d2["figures"]:
            return d2
    return d


def _start_vision() -> bool:
    """Start Ollama when it is not running (as Step 09's writer does): a cast check that cannot run let two copies of a
    boy through as "passed". True when it was started now and answers."""
    try:
        from local_runners import ollama_lifecycle
        st = ollama_lifecycle.ensure_ollama_started(wait_ready_s=60.0)
    except Exception as e:  # noqa: BLE001
        log.warning("cast check: Ollama could not be started: %s", e)
        return False
    return st.get("status") not in ("already_running", "autostart_off", "not_installed", "failed", "unreachable_remote")


def _said(pd: Path, made: Path) -> str:
    """What the shot list says is in the shot a picture or clip was made for ("S001-05.png"), "" when that is not known."""
    try:
        from studio_app import routes_post
        sh = routes_post._shot_entry(pd, made.stem)
    except Exception:  # noqa: BLE001 - no shot list: the check goes by the cast alone
        return ""
    return " ".join([str(sh.get("composition") or ""), str(sh.get("action") or ""), *(str(p) for p in sh.get("props") or [])])


def check_picture(pd: Path, png: Path, names: list[str], *, part_shot: bool = False) -> dict[str, Any]:
    """{"ran", "passed", "problems", "figures", "model"} for one keyframe."""
    want = expected(pd, names)
    d = _describe_sure(png, want)
    if d is None and _start_vision():
        d = _describe_sure(png, want)            # Ollama was down: started, asked again
    if d is None:
        return {"ran": False, "passed": True, "problems": [], "figures": [], "model": ""}
    probs = compare(d, want, part_shot=part_shot, look=project_look(pd), said=_said(pd, png))
    return {"ran": True, "passed": not probs, "problems": probs, "figures": d["figures"], "model": d["model"]}


def _frames(mp4: Path, out_dir: Path, count: int = 3) -> list[Path]:
    """`count` frames spread over the clip (after the start, which is the keyframe itself)."""
    try:
        import post_tools
        import shutil
        ffmpeg = post_tools._ffmpeg_bin()
        # ffprobe beside ffmpeg ("…/bin/ffmpeg.exe" -> "…/bin/ffprobe.exe"), else on PATH; only the file name changes
        fp = Path(ffmpeg)
        beside = fp.with_name(fp.name.replace("ffmpeg", "ffprobe"))
        ffprobe = str(beside) if beside.is_file() else (shutil.which("ffprobe") or "ffprobe")
        dur = float(subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(mp4)], capture_output=True, text=True, timeout=60,
                                   stdin=subprocess.DEVNULL).stdout.strip() or 0)
    except Exception:  # noqa: BLE001
        return []
    shots = []
    for i in range(count):
        t = dur * (i + 1) / (count + 0.5)
        out = out_dir / f"f{i}.png"
        subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", str(out)],
                       capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        if out.is_file():
            shots.append(out)
    return shots


def with_keyframe(pd: Path, shot_id: str, names: list[str]) -> list[str]:
    """The cast of a shot, and whoever its keyframe shows and passed with: a clip begins on that picture, so a man in its background is
    no stranger though the shot's words leave him out."""
    try:
        rec = json.loads((pd / "keyframes" / f"{shot_id}.render.json").read_text(encoding="utf-8")) or {}
        qa = rec.get("cast_check") or {}
        more = [str(c) for c in rec.get("characters") or []] if qa.get("ran") and qa.get("passed") and len(qa.get("figures") or []) > len(names) else []
    except (OSError, ValueError, AttributeError):
        more = []
    return list(dict.fromkeys([*names, *more]))


def check_clip(pd: Path, mp4: Path, names: list[str], *, part_shot: bool = False) -> dict[str, Any]:
    """The picture check on frames across the clip, and whether the cast stays the same from frame to frame (a
    character that changes species or colour mid-clip, or a second one that appears)."""
    want = expected(pd, names)
    with tempfile.TemporaryDirectory(prefix="studio-castcheck-") as tmp:
        frames = _frames(mp4, Path(tmp))
        seen = [d for d in (_describe_sure(f, want) for f in frames) if d is not None]
    if not seen:
        return {"ran": False, "passed": True, "problems": [], "frames": [], "model": ""}
    problems: list[str] = []
    look, said = project_look(pd), _said(pd, mp4)
    for i, d in enumerate(seen):
        for p in compare(d, want, part_shot=part_shot, look=look, said=said):
            tag = f"{p} (at {['the start', 'the middle', 'the end'][min(i, 2)]})"
            if p not in " ".join(problems):
                problems.append(tag)
    # only the cast's own kinds are followed through the clip: the crows and the sunflower of a robot film are props
    # ("animal", "creature") that fly in and out as the story says; counting them flagged 17 of 28 clips (2-minute film)
    cast_kinds = {w["kind"] for w in want}
    kinds = [sorted(f["kind"] for f in d["figures"] if not cast_kinds or f["kind"] in cast_kinds) for d in seen]
    wanted_n = {k: sum(1 for w in want if w["kind"] == k) for k in cast_kinds}
    if len({tuple(k) for k in kinds}) > 1 and any(k.count(kd) > n for k in kinds for kd, n in wanted_n.items()):
        problems.append("the cast changes during the clip: " + " → ".join(", ".join(k) or "nobody" for k in kinds))
    return {"ran": True, "passed": not problems, "problems": problems, "frames": [d["figures"] for d in seen],
            "model": seen[0]["model"]}
