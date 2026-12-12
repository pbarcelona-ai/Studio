"""Headless client for a running Pistachio's Studio (the same HTTP API the page uses).

Reads the token and port from .studio_session.json. Used by the Hollywood evaluation drivers in this folder.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ApiError(RuntimeError):
    def __init__(self, status: int, msg: str, url: str):
        super().__init__(f"HTTP {status} {url}: {msg}")
        self.status, self.msg, self.url = status, msg, url


class Studio:
    def __init__(self, timeout: float = 3600.0):
        sess = json.loads((ROOT / ".studio_session.json").read_text(encoding="utf-8"))
        self.token, self.base, self.timeout = sess["token"], f"http://127.0.0.1:{sess['port']}", timeout

    def call(self, path: str, body: dict | None = None, timeout: float | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method="POST" if body is not None else "GET",
                                     headers={"X-Studio-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            txt = e.read().decode("utf-8", "replace")
            try:
                j = json.loads(txt)
                txt = j.get("error") or j.get("detail") or txt
            except ValueError:
                pass
            raise ApiError(e.code, str(txt)[:2000], path) from None
        try:
            return json.loads(raw)
        except ValueError:
            return {"_raw": raw[:500].decode("utf-8", "replace")}

    def get(self, path: str, **params):
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        return self.call(path + q)

    # --- background jobs (read_it_in, shot_list queue, continuity ...) -------------------------------------------
    def wait_job(self, say=print, poll: float = 3.0, limit: float = 6 * 3600) -> dict:
        """Wait for the Studio's job queue (/api/log) to go idle; returns the last status."""
        since, t0, st = 0, time.time(), {}
        time.sleep(1.0)
        while time.time() - t0 < limit:
            st = self.get("/api/log", since=since)
            for ln in st.get("lines", []) or []:
                say("    | " + (ln if isinstance(ln, str) else json.dumps(ln))[:300])
            since = st.get("next", st.get("since", since)) or since
            if not st.get("running") and not (st.get("queued") or 0):
                return st
            time.sleep(poll)
        raise TimeoutError("job did not finish")

    # --- render jobs (async: true) -------------------------------------------------------------------------------
    def render_job(self, path: str, body: dict, say=print, poll: float = 3.0, limit: float = 3 * 3600):
        job = self.call(path, {**body, "async": True})
        if not isinstance(job, dict) or not job.get("job_id"):
            return job
        t0, last = time.time(), ""
        while time.time() - t0 < limit:
            time.sleep(poll)
            rec = (self.get("/api/v2_render_job", id=job["job_id"]) or {}).get("job") or {}
            p = rec.get("progress") or {}
            line = f"{p.get('phase', '')} {p.get('step', '')}/{p.get('total', '')} {p.get('label', '')}".strip()
            if line and line != last:
                last = line
            if rec.get("status") == "done":
                return rec.get("result")
            if rec.get("status") in ("error", "cancelled"):
                raise ApiError(500, rec.get("error") or rec.get("status"), path)
        raise TimeoutError(f"render job {job['job_id']} timed out")
