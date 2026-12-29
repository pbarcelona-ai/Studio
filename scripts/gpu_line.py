"""One line for the graphics card: the writer, the picture checker, the painters, the video makers, the voices and lip-sync
take turns.

Each of them fills most of the card. Two together do not fail: they spill into the computer's own memory and take ten times
as long, or the graphics driver resets. Before this the painters shared one lock and the engines another, and the writer,
the picture checker, lip-sync and every script that runs as a program of its own were in neither.

    with turn("Drawing", kind="draw"):            # waits for its turn; Cancelled when it was stopped while it waited
        ...
    with asking(request, 120, "Checking a picture", "qwen3.8:27b") as reply:      # one question to Ollama

The line is one small file shared by every program on this computer, because there is one card. What a program held that has
ended (a crash, Stop) is given back: its process is looked for each time.
- A turn inside a turn is the same turn.
- Questions of one kind to the same model (`share`) go together: its server puts them in order, and nothing has to be loaded.
  The writer and a check do not, also with one model: they ask for another context size, and Ollama loads the model again.
- A job that takes many turns keeps the card between two of them, up to LONGEST seconds while others wait: a picture for
  one film and a page for another in turn would load a model each time.
- A program started inside a turn is given it (inherit).
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

POLL = 0.2
STAY = 2.0                       # the job before may take its next turn within this time
LONGEST = 300.0                  # and keeps the card so long while another waits
OTHER_GB = 9.0                   # held by nothing of Studio's: Windows and a browser take 1 to 4 GB
KINDS = {"write": "Writing", "check": "Checking", "draw": "Drawing", "video": "Making a clip", "sound": "Making sound", "lips": "Lip-sync"}
INSIDE = "STUDIO_GPU_TURN"       # set for a program that is started inside a turn
_LOCK = threading.Lock()
_MINE: contextvars.ContextVar[str] = contextvars.ContextVar("gpu_turn", default="")
_Ticket = dict[str, Any]


class Stopped(RuntimeError):
    """The turn was taken out of the line."""


def _folder() -> Path:
    return Path(os.environ.get("STUDIO_GPU_LINE") or Path(tempfile.gettempdir()) / "studio-gpu-line")


@contextlib.contextmanager
def _line() -> Iterator[dict[str, Any]]:
    """The line, for this program alone while it is changed. It is written back when it was changed."""
    d = _folder()
    d.mkdir(parents=True, exist_ok=True)
    f = d / "line.json"
    with _LOCK, open(d / "lock", "a+b") as lock:
        _hold(lock)
        try:
            try:
                state = json.loads(f.read_text(encoding="utf-8"))
                assert isinstance(state["tickets"], list) and isinstance(state["last"], dict)
            except (OSError, ValueError, KeyError, TypeError, AssertionError):
                state = {"tickets": [], "last": {}}
            before = json.dumps(state)
            state["tickets"] = [t for t in state["tickets"] if _alive(t)]
            yield state
            after = json.dumps(state)
            if after != before:
                tmp = d / "line.json.tmp"
                tmp.write_text(after, encoding="utf-8")
                os.replace(tmp, f)
        finally:
            _let_go(lock)


if sys.platform == "win32":
    import msvcrt

    def _hold(fh: Any) -> None:
        end = time.monotonic() + 30
        while True:
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.01)

    def _let_go(fh: Any) -> None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _hold(fh: Any) -> None:
        fcntl.flock(fh, fcntl.LOCK_EX)

    def _let_go(fh: Any) -> None:
        fcntl.flock(fh, fcntl.LOCK_UN)


def _alive(t: _Ticket) -> bool:
    from studio_app import procs
    return t.get("pid") == os.getpid() or procs.pid_matches(t.get("pid"), str(t.get("start") or ""))


def _start_id() -> str:
    global _START
    if not _START:
        from studio_app import procs
        _START = procs.process_start_id(os.getpid())
    return _START


_START = ""


def _job() -> tuple[str, str]:
    """(id, name) of the Studio job this runs in, ("", "") outside one."""
    from studio_app import render_jobs
    jid = render_jobs.current_job_id() or ""
    return jid, str((render_jobs.get_render_job(jid) or {}).get("label") or "") if jid else ""


def _whose_turn(state: dict[str, Any], now: float) -> _Ticket | None:
    """The waiting ticket that may start now."""
    going = [t for t in state["tickets"] if t["state"] == "running"]
    waiting = sorted((t for t in state["tickets"] if t["state"] == "waiting" and not t.get("stop")), key=lambda t: t["order"])
    if not waiting:
        return None
    first = waiting[0]
    if going:
        share = going[0]["share"]
        same = [t for t in waiting if share and t["share"] == share]
        patient = all(now - t["since"] < LONGEST for t in waiting if t["share"] != share)
        return same[0] if same and patient and not first.get("ahead") else first if first in same else None
    last = state["last"]
    if first.get("ahead") or not last.get("owner") or first["owner"] == last["owner"]:
        return first
    if now - max(first["since"], last.get("from") or 0) > LONGEST:
        return first
    own = next((t for t in waiting if t["owner"] == last["owner"]), None)
    return own or (None if now - last.get("ended", 0) < STAY else first)


@contextlib.contextmanager
def turn(what: str, *, kind: str = "draw", model: str = "", share: bool = False, stopped: Callable[[], bool] | None = None) -> Iterator[dict[str, Any]]:
    """The graphics card for the length of the block. Yields {"changed": another model than `model` was on the card before this}.
    share: others of this kind that ask the same `model` may go at the same time. stopped: asked while it waits; True ends the waiting."""
    if _MINE.get() or os.environ.get(INSIDE):
        yield {"changed": True}
        return
    from studio_app import render_jobs
    jid, name = _job()
    tid = uuid.uuid4().hex[:12]
    now = time.time()
    me: _Ticket = {"id": tid, "what": what, "kind": kind, "model": model, "share": f"{kind} {model}" if share else "", "job": jid, "name": name, "pid": os.getpid(), "start": _start_id(),
                   "owner": jid or (f"pid {os.getpid()}" if os.environ.get("STUDIO_EXIT_FILE") else ""), "since": now, "order": now, "state": "waiting"}
    with _line() as line:
        line["tickets"].append(me)
    changed, told = True, False
    token = None
    try:
        while True:
            with _line() as line:
                mine = next((t for t in line["tickets"] if t["id"] == tid), None)
                if mine is None:                             # the file was lost: at the end of the new one
                    mine = dict(me)
                    line["tickets"].append(mine)
                if mine.get("stop"):
                    raise Stopped(f"{what} was taken out of the line for the graphics card")
                nxt = _whose_turn(line, time.time())
                if nxt is not None and nxt["id"] == tid:
                    last, at = line["last"], time.time()
                    changed = not model or last.get("model") != model
                    mine.update(state="running", began=at)
                    if last.get("owner") != mine["owner"] or at - last.get("ended", 0) > STAY:
                        line["last"] = {**last, "from": at}
                    break
                ahead = next((t for t in line["tickets"] if t["state"] == "running"), None)
            render_jobs.check_cancelled()
            if stopped is not None and stopped():
                raise Stopped("cancelled while waiting for the graphics card")
            if ahead is not None and time.time() - now > 1:
                told = True
                render_jobs.report(phase="waiting", label=f"Waiting for the graphics card: {title(ahead)}")
            time.sleep(POLL)
        if told:
            render_jobs.report(phase=kind, label=what)
        token = _MINE.set(tid)
        yield {"changed": changed}
    finally:
        if token is not None:
            _MINE.reset(token)
        with _line() as line:
            done = next((t for t in line["tickets"] if t["id"] == tid), {})
            line["tickets"] = [t for t in line["tickets"] if t["id"] != tid]
            if done.get("state") == "running":
                line["last"] = {**line["last"], "owner": me["owner"], "model": model, "ended": time.time()}


@contextlib.contextmanager
def asking(request: Any, timeout: float, what: str, model: str, kind: str = "check") -> Iterator[Any]:
    """The reply of a model server on this computer to `request`, in its turn. The time spent waiting does not count."""
    with turn(what, kind=kind, model=f"ollama:{model}", share=True), urllib.request.urlopen(request, timeout=timeout) as reply:
        yield reply


def inherit() -> dict[str, str]:
    """For the environment of a program that asks for the card itself, started inside a turn: it works in that turn."""
    return {INSIDE: _MINE.get()} if _MINE.get() else {}


def busy() -> bool:
    """Something runs on the card now, or waits for it."""
    with _line() as line:
        return bool(line["tickets"])


def title(t: _Ticket) -> str:
    what = str(t.get("what") or KINDS.get(str(t.get("kind")), "Work"))
    return f"{what} ({t['name']})" if t.get("name") and t["name"] != what else what


# ---------------------------------------------------------------- for the page
def view() -> dict[str, Any]:
    now = time.time()
    with _line() as line:
        ts = sorted(line["tickets"], key=lambda t: (t["state"] != "running", t["order"]))
        rows = [{"id": t["id"], "what": title(t), "state": t["state"], "seconds": round(now - (t.get("began") or t["since"])), "job": t["job"],
                 "stop": bool(t.get("stop")), "can_stop": t["state"] == "waiting" or bool(t["job"])} for t in ts]
    return {"rows": rows, **card(bool([r for r in rows if r["state"] == "running"]))}


def stop(ticket: str) -> str:
    """Take a waiting turn out of the line, and stop the job it belongs to. A turn that runs is stopped with its job."""
    from studio_app import render_jobs
    with _line() as line:
        t = next((t for t in line["tickets"] if t["id"] == ticket), None)
        if t is None:
            return "It has already ended."
        if t["state"] == "waiting":
            t["stop"] = True
        what, job, here, going = title(t), t["job"], t["pid"] == os.getpid(), t["state"] == "running"
    stopped = bool(job and here and render_jobs.cancel_render_job(job))
    if going and not stopped:
        return f"{what} cannot be stopped from here: it ends by itself."
    return f"{what} is stopping."


def move_ahead(ticket: str) -> str:
    """The next turn is this one's."""
    with _line() as line:
        waiting = [t for t in line["tickets"] if t["state"] == "waiting"]
        t = next((t for t in waiting if t["id"] == ticket), None)
        if t is None:
            return "It is no longer waiting."
        t.update(order=min(x["order"] for x in waiting) - 1, ahead=True)
        return f"{title(t)} is next."


# ---------------------------------------------------------------- the memory of the card
_CARD: dict[str, Any] = {"at": 0.0, "is": {}}


def _smi() -> tuple[float, float]:
    """(GB in use, GB in all) of the card; (0, 0) when nvidia-smi does not say."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=5, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        used, total = (float(x) / 1024 for x in r.stdout.strip().splitlines()[0].split(","))
        return used, total
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0.0, 0.0


def _studios() -> list[tuple[str, float]]:
    """[(program, GB)] of the model servers Studio uses, with what they hold now."""
    from local_runners import gpu_lease, koboldcpp
    out = []
    names, gb, _warn = gpu_lease.get_default_manager().ollama_ps()
    if gb:
        out.append((f"Ollama ({', '.join(names)})", gb))
    if kb := koboldcpp.model_gb():
        out.append(("KoboldCpp", kb))
    try:
        with urllib.request.urlopen(gpu_lease.resolve_comfyui_url() + "/system_stats", timeout=1.5) as r:
            held = max((float(d.get("torch_vram_total") or 0) for d in json.loads(r.read()).get("devices") or []), default=0.0) / 2**30
        if held > 0.5:
            out.append(("ComfyUI", held))
    except (OSError, ValueError):
        pass
    return out


def card(busy: bool) -> dict[str, Any]:
    """{used, total, holds: ["Ollama (…) 15.8 GB"], warning}: looked at every 10 seconds at most. What an engine of Studio's uses while
    it runs cannot be told from another program's, so another program is only named while nothing runs."""
    if time.monotonic() - _CARD["at"] < 10 and _CARD["is"]:
        return {**_CARD["is"], **({"warning": ""} if busy and _CARD["is"].get("other") else {})}
    used, total = _smi()
    holds = _studios() if total else []
    known = sum(gb for _n, gb in holds)
    warning, other = "", False
    if total and known > total:
        warning = (f"{' and '.join(n for n, _ in holds)} have more loaded than the card can hold ({known:.0f} of {total:.0f} GB): "
                   "what runs now can be many times slower.")
    elif total and not busy and used - known > OTHER_GB:
        other = True
        warning = f"Another program uses about {used - known:.0f} of the card's {total:.0f} GB. Close it, or drawing and writing will be slow."
    _CARD.update(at=time.monotonic(), **{"is": {"used": round(used, 1), "total": round(total, 1), "holds": [f"{n} {gb:.1f} GB" for n, gb in holds],
                                                "warning": warning, "other": other}})
    return dict(_CARD["is"])
