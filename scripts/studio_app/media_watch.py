"""Live media updates: which pictures and clips in a project changed, so the page can show them without a reload.

GET /api/media_changes?project=<slug>&since=<cursor>&epoch=<id> (routes_get.py) -> media_changes():

- The first call for a project scans it and remembers every media file's signature (size, mtime_ns) without
  reporting anything; later calls report files whose signature is new or different, and files that went away.
- A file is reported only once it is stable: the same signature on two scans in a row. A render still being written
  (ffmpeg growing an mp4, a PNG half saved) is not shown until it is finished.
- Signatures are compared, not "newer than": a take swapped in with os.replace keeps its older mtime and is still
  reported.
- Each reported change gets a sequence number; the client passes the last one back as `since`. `epoch` changes
  when the server restarts, and a client with another epoch gets a fresh cursor (no changes) instead of a replay.

Scans are throttled per project (at most one per MIN_SCAN_SECONDS, shared by every open tab) and skip hidden
folders (.thumbs, .depth, caches), so polling every few seconds stays cheap (~500 files: a few ms).
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import layout
from bookkit import SLUG_RE

from .common import PlanError

MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"})
TEMP_MARKERS = (".tmp", ".part", ".partial", "~")
MIN_SCAN_SECONDS = 1.0
MAX_FILES = 20000           # a project bigger than this is scanned up to here (the newest work is near the top)
MAX_REPORT = 300            # changes returned per call; the rest come on the next call
EPOCH = uuid.uuid4().hex[:12]


class _Project:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.known: dict[str, tuple[int, int]] = {}            # rel -> signature last reported (or baseline)
        self.pending: dict[str, tuple[int, int]] = {}          # rel -> signature seen once, not yet stable
        self.changes: dict[str, tuple[int, bool]] = {}         # rel -> (seq, deleted)
        self.seq = 0
        self.scanned_at = 0.0
        self.baselined = False


_projects: dict[str, _Project] = {}
_projects_lock = threading.Lock()


def _is_temp(name: str) -> bool:
    low = name.lower()
    return low.startswith((".", "~", "tmp_", "_tmp")) or any(m in low for m in TEMP_MARKERS)


def scan(base: Path, limit: int | None = None) -> dict[str, tuple[int, int]]:
    """Every finished-looking media file under `base`: {relative posix path: (size, mtime_ns)}, at most `limit`
    (default MAX_FILES, read at call time)."""
    limit = MAX_FILES if limit is None else limit
    out: dict[str, tuple[int, int]] = {}
    stack = [base]
    while stack and len(out) < limit:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    name = e.name
                    if name.startswith("."):
                        continue                          # .thumbs, .depth, .cache, .git ...
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(Path(e.path))
                            continue
                        if not e.is_file(follow_symlinks=False):
                            continue
                        if os.path.splitext(name)[1].lower() not in MEDIA_EXTS or _is_temp(name):
                            continue
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue                          # vanished or locked while being written
                    if st.st_size <= 0:
                        continue
                    out[Path(e.path).relative_to(base).as_posix()] = (st.st_size, st.st_mtime_ns)
                    if len(out) >= limit:
                        break
        except OSError:
            continue
    return out


def _update(p: _Project, now_files: dict[str, tuple[int, int]]) -> None:
    """Fold one scan into the project's state (caller holds p.lock)."""
    if not p.baselined:
        p.known = dict(now_files)
        p.baselined = True
        return
    pending: dict[str, tuple[int, int]] = {}
    for rel, sig in now_files.items():
        if p.known.get(rel) == sig:
            continue
        if p.pending.get(rel) == sig:                     # same on two scans in a row: finished
            p.known[rel] = sig
            p.seq += 1
            p.changes[rel] = (p.seq, False)
        else:
            pending[rel] = sig                            # new or still changing: wait for the next scan
    p.pending = pending
    if len(now_files) >= MAX_FILES:
        return                                            # a cut-off scan: files past the limit are not gone
    for rel in [r for r in p.known if r not in now_files]:
        del p.known[rel]
        p.seq += 1
        p.changes[rel] = (p.seq, True)
    if len(p.changes) > 5000:                             # keep the change log bounded: drop the oldest
        for rel, _ in sorted(p.changes.items(), key=lambda kv: kv[1][0])[: len(p.changes) - 5000]:
            del p.changes[rel]


def _project(slug: str) -> _Project:
    with _projects_lock:
        return _projects.setdefault(slug, _Project())


def media_changes(slug: str, since: str = "", epoch: str = "", *, now: float | None = None) -> dict[str, Any]:
    """Changed media files of project `slug` after cursor `since` (see the module docstring)."""
    if not slug or not SLUG_RE.match(slug):
        raise PlanError("choose a project")
    base = layout.find_dir(slug)
    if base is None or not base.is_dir():
        raise PlanError(f"no project named {slug}")
    try:
        cursor = int(since) if since not in ("", None) else -1
    except ValueError:
        raise PlanError("since is a number") from None
    p = _project(slug)
    t = time.monotonic() if now is None else now
    with p.lock:
        if t - p.scanned_at >= MIN_SCAN_SECONDS or not p.baselined:
            _update(p, scan(base))
            p.scanned_at = t
        if epoch != EPOCH or cursor < 0 or cursor > p.seq:
            return {"epoch": EPOCH, "cursor": p.seq, "changed": [], "deleted": [], "more": False}
        newer = sorted(((seq, rel, gone) for rel, (seq, gone) in p.changes.items() if seq > cursor))
        more = len(newer) > MAX_REPORT
        newer = newer[:MAX_REPORT]
        changed = [{"path": rel, "url": f"/file/{slug}/{rel}", "v": seq, "kind": "video" if rel.lower().endswith((".mp4", ".webm", ".mov")) else "image"}
                   for seq, rel, gone in newer if not gone]
        deleted = [rel for _seq, rel, gone in newer if gone]
        return {"epoch": EPOCH, "cursor": newer[-1][0] if newer else cursor, "changed": changed, "deleted": deleted, "more": more}


def reset() -> None:
    """Forget every project's state (tests)."""
    with _projects_lock:
        _projects.clear()
