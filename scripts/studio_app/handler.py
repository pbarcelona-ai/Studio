"""HTTP transport: host/origin check, token authentication, security headers, body limits, media streaming and the web page.
The JSON API itself lives in api.py + routes_get.py / routes_post.py."""
import hashlib
import importlib
import importlib.util
import json
import mimetypes
import os
import re
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

import set3d
import shares
from bookkit import SLUG_RE, slugify
from layout import project_dir as pdir     # a name -> its folder (books/, characters/ or prompts/); see layout.py

from . import audit_log, audit_models, attention, autopilot_run, breakdown_routes, cast_merge, character_links, fidelity_routes, card_shots, preflight, clip_audio_routes, clip_batch, clip_sound, clip_source, clip_writer, clips_routes, collab_routes, crew_routes, describe_routes, edit_routes, engines, film_items, film_run, film_settings_routes, film_tools, gpu_line_routes, inventory_check, keyframe_writer, library_routes, made_from, marketing_hooks, media_routes, mcp_routes, menu_routes, data_folders, model_add, model_inventory, pictures_routes, pipeline_engines, preview_film, prompt_set_routes, readin_routes, reference_prompts_routes, routes_get, routes_post, series_routes, set3d_routes, set_views, shot_setup_routes, size_guide, setup_install, sound_routes, sources_routes, step_files_routes, step_lock_routes, styles_routes, upstream_policy_routes, units_routes, v1_routes, lora_routes  # noqa: F401  (importing them registers the routes)
import step_layout
from .api import ROUTES, Request, dispatch, has_route  # noqa: F401  (ROUTES kept for legacy callers/tests)

OPTIONAL_ROUTE_MODULES = ("apps_routes", "compose_routes")

_PREVIEW_LOCK = threading.Lock()
_PREVIEW_SEQ = 0
_PREVIEW_HISTORY: list[tuple[int, dict[str, str]]] = []


def clear_previews() -> None:
    """Clear in-memory SSE preview frames when starting a fresh session/workspace."""
    global _PREVIEW_SEQ
    with _PREVIEW_LOCK:
        _PREVIEW_SEQ = 0
        _PREVIEW_HISTORY.clear()


def publish_preview(payload: dict[str, Any]) -> dict[str, str] | None:
    """Publish a validated `{content_type, data_base64}` preview event to connected SSE `/api/v1/events` streams."""
    global _PREVIEW_SEQ
    if not isinstance(payload, dict):
        return None
    ctype = str(payload.get("content_type") or "").strip()
    b64 = str(payload.get("data_base64") or "").strip()
    if ctype not in ("image/jpeg", "image/png") or not b64:
        return None
    clean = {"content_type": ctype, "data_base64": b64}
    with _PREVIEW_LOCK:
        _PREVIEW_SEQ += 1
        _PREVIEW_HISTORY.append((_PREVIEW_SEQ, clean))
        if len(_PREVIEW_HISTORY) > 32:
            del _PREVIEW_HISTORY[:-32]
    return clean


broadcast_preview = publish_preview


def relay_ws_preview_frame(frame: bytes) -> dict[str, str] | None:
    """Decode a binary ComfyUI WebSocket preview frame (>II header + JPEG/PNG bytes) and publish to SSE."""
    from local_runners.comfyui_runner import parse_ws_preview_frame

    parsed = parse_ws_preview_frame(frame)
    if parsed is None:
        return None
    return publish_preview(parsed)


def load_optional_routes(package: str = __package__ or "studio_app") -> list[str]:
    """Import optional route modules (M3 compose_routes, M4 apps_routes) when present on disk."""
    importlib.invalidate_caches()
    loaded: list[str] = []
    for mod_name in OPTIONAL_ROUTE_MODULES:
        full_name = f"{package}.{mod_name}"
        if importlib.util.find_spec(full_name) is not None:
            importlib.import_module(full_name)
            loaded.append(full_name)
    return loaded


load_optional_routes()
from .common import PlanError
from .config import BOOK_EXTS, LIBRARY, MAX_JSON_BODY, MAX_UPLOAD, WEB
from .gallery import make_depth, make_thumb
from .log import get_logger
from .session import SESSION

log = get_logger("http")
COOKIE = "studio_token"
REFUSED_BODY_DRAIN = 64 * 1024   # the most body bytes read and dropped before an early 403 / 404 answer (see _refuse)
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; media-src 'self' blob:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
MEDIA = {".mp4": "video/mp4", ".png": "image/png", ".jpg": "image/jpeg", ".wav": "audio/wav", ".srt": "text/plain; charset=utf-8"}
DOWNLOADS = {".pdf": "application/pdf", ".fountain": "text/plain; charset=utf-8", ".fdx": "application/xml",
             ".xml": "application/xml", ".py": "text/x-python; charset=utf-8",
             ".blend": "application/octet-stream", ".glb": "model/gltf-binary", ".png": "image/png", ".mp4": "video/mp4",
             ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".zip": "application/zip", ".json": "application/json",
             ".epub": "application/epub+zip", ".m4b": "audio/mp4", ".mp3": "audio/mpeg"}


def media_base(slug: str) -> Path:
    """The folder a /file/<slug>/... or /thumb/<slug>/... URL is served from: a project's, or Neon/prompt_library for
    "prompt_library" (the Prompt Library tiles' pictures, gallery.LIBRARY_MEDIA)."""
    from .gallery import LIBRARY_MEDIA, LIBRARY_SLUG
    return LIBRARY_MEDIA.resolve() if slug == LIBRARY_SLUG else pdir(slug).resolve()


def safe_project_file(prefix: str, path: str, allowed: tuple[str, ...]) -> Path | None:
    """/<prefix>/<project>/<path under it> -> the real file, only if it is inside that project's folder and has an allowed suffix."""
    parts = path[len(prefix):].split("/", 1)
    if len(parts) != 2 or not SLUG_RE.match(parts[0]):
        return None
    base = media_base(parts[0])
    target = (base / parts[1]).resolve()
    if not target.is_file():                              # a link to where a step's file used to be (keyframes/...)
        target = (base / step_layout.rel_place(base, parts[1])).resolve()
    if not target.is_file():                              # a step-folder link of a project not moved yet
        target = (base / step_layout.rel_old(base, parts[1])).resolve()
    if base not in target.parents or target.suffix.lower() not in allowed or not target.is_file():
        return None
    return target


class Handler(BaseHTTPRequestHandler):
    server: ThreadingHTTPServer
    server_version = "PistachiosStudio"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        log.debug("%s " + fmt, self.address_string(), *args)

    # ------------------------------------------------------------ checks
    def _host_ok(self) -> bool:
        host, origin, port = self.headers.get("Host", ""), self.headers.get("Origin"), self.server.server_port
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and (
            origin is None or origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"))

    def _cookie_token(self) -> str:
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return jar[COOKIE].value if COOKIE in jar else ""

    def _authed(self, query: dict | None = None) -> bool:
        """The right Host/Origin plus the token: in the X-Studio-Token header, the cookie, or (media tags only) ?t=."""
        if not self._host_ok():
            return False
        candidates = [self.headers.get("X-Studio-Token", ""), self._cookie_token()]
        if query is not None:
            candidates.append(query.get("t", [""])[0])
        return any(c and SESSION.matches(c) for c in candidates)

    # ------------------------------------------------------------ responses
    def _headers(self, code: int, ctype: str, length: int, cache: str = "no-store", extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _send(self, code, body, ctype="application/json", cache="no-store", extra=None):
        data = body if isinstance(body, bytes) else body.encode()
        self._headers(code, ctype, len(data), cache, extra)
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj))

    def _redirect(self, location: str, extra: dict) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()

    # ------------------------------------------------------------ GET
    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path.startswith("/watch/"):
            return self._watch(url)
        if url.path == "/":
            return self._index(query)
        if url.path == "/manual":
            return self._manual_page(query)
        if url.path.startswith("/static/"):
            return self._static(url.path)
        if url.path.startswith(("/file/", "/thumb/", "/depth/", "/download/")):
            if not self._authed(query):
                return self._json(403, {"error": "forbidden"})
            if url.path.startswith("/file/"):
                return self._file(url)
            if url.path.startswith("/download/"):
                return self._download(url)
            return self._derived(url)
        if not self._authed():
            return self._json(403, {"error": "forbidden"})
        if url.path == "/api/v1/events":
            return self._events(query)
        code, obj = dispatch("GET", url.path, Request(query=query))
        self._json(code, obj)

    def _events(self, query, seconds: float = 25.0):
        """Server-sent events (Section 12): the job's new log lines and its current step, for up to `seconds`; the client reconnects
        (retry: 3000) with since = the last event id. Polling /api/log every 3 s is the fallback."""
        import time as _time

        from .jobs import JOB
        try:
            since = max(0, int(query.get("since", ["0"])[0] or 0))
            seconds = min(seconds, max(0.5, float(query.get("seconds", [str(seconds)])[0])))
        except ValueError:
            return self._json(400, {"error": "since and seconds are numbers"})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        end = _time.monotonic() + seconds
        try:
            self.wfile.write(b"retry: 3000\n\n")
            last = ""
            preview_cursor = 0
            while _time.monotonic() < end:
                lines = list(JOB.lines)
                if since > len(lines):
                    since = 0                                  # a new job started: its log begins again
                for i in range(since, len(lines)):
                    self.wfile.write(f"id: {i + 1}\nevent: log\ndata: {json.dumps(lines[i])}\n\n".encode())
                since = len(lines)
                with _PREVIEW_LOCK:
                    pending_previews = [(seq, item) for seq, item in _PREVIEW_HISTORY if seq > preview_cursor]
                for seq, item in pending_previews:
                    self.wfile.write(f"event: preview\ndata: {json.dumps(item)}\n\n".encode())
                    preview_cursor = seq
                state = json.dumps({"running": JOB.running, "step": JOB.current})
                if state != last:
                    self.wfile.write(f"event: status\ndata: {state}\n\n".encode())
                    last = state
                self.wfile.flush()
                _time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_HEAD(self):
        self.do_GET()

    def _index(self, query):
        """The page. A link with ?t=<token> sets the cookie and redirects to the clean address (the token leaves the address bar)."""
        if not self._host_ok():
            return self._send(403, "Open the link printed by studio.py (it contains the token).", "text/plain")
        given = query.get("t", [""])[0]
        if given and SESSION.matches(given):
            cookie = f"{COOKIE}={SESSION.token}; Path=/; HttpOnly; SameSite=Strict"
            return self._redirect("/", {"Set-Cookie": cookie})
        if not SESSION.matches(self._cookie_token()):
            return self._send(403, "Open the link printed by studio.py (it contains the token).", "text/plain")
        page = (WEB / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", SESSION.token)
        self._send(200, page, "text/html; charset=utf-8")

    def _manual_page(self, query):
        """Standalone readable HTML view of STUDIO_MANUAL.md for Help -> Manual -> Open in New Tab."""
        if not self._host_ok() or not self._authed(query):
            return self._send(403, "Open the link printed by studio.py (it contains the token).", "text/plain")
        import html as _html

        import project_manager

        md = project_manager.load_manual_markdown()
        body = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<title>Pistachio's Studio — User Manual</title>"
            "<style>body{margin:0;padding:32px;background:#0a0d14;color:#e2e8f0;font-family:system-ui,-apple-system,sans-serif;line-height:1.65;}"
            "main{max-width:920px;margin:0 auto;background:#0f172a;border:1px solid #334155;border-radius:12px;padding:28px 34px;}"
            "pre{white-space:pre-wrap;font-family:inherit;margin:0;}</style></head>"
            f"<body><main><pre>{_html.escape(md)}</pre></main></body></html>"
        )
        self._send(200, body, "text/html; charset=utf-8")

    def _static(self, path: str):
        """The page's own CSS/JS from web/static/ (nothing secret in them: the token is injected into index.html only)."""
        if not self._host_ok():
            return self._json(403, {"error": "forbidden"})
        root = (WEB / "static").resolve()
        target = (root / path[len("/static/"):]).resolve()
        if root not in target.parents or not target.is_file():
            return self._json(404, {"error": "not found"})
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in (".js", ".css"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype, cache="no-cache")

    def _derived(self, url):
        """/thumb/... (small JPEG of a picture or clip) and /depth/... (depth map of a picture), cached under the project."""
        kind = "thumb" if url.path.startswith("/thumb/") else "depth"
        allowed = (".png", ".jpg", ".mp4") if kind == "thumb" else (".png", ".jpg")
        target = safe_project_file(f"/{kind}/", url.path, allowed)
        if target is None:
            return self._json(404, {"error": "not found"})
        base = media_base(url.path.split("/")[2])
        ext, make, ctype = (".jpg", make_thumb, "image/jpeg") if kind == "thumb" else (".png", make_depth, "image/png")
        dest = base / f".{kind}s" if kind == "thumb" else base / ".depth"
        try:
            # keyed by the file's size and time too: a take swapped in (os.replace keeps its older time) gets its own thumbnail, not the last one's
            st = target.stat()
            dest = dest / (hashlib.sha1(f"{target.relative_to(base).as_posix()}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:24] + ext)
            if not dest.exists():
                make(target, dest)
            etag = f'"{dest.stem}"'
            # the URL stays the same when a picture is regenerated: revalidate every time (a 304 is cheap) instead of
            # letting the browser show the old thumbnail for an hour
            if etag in (self.headers.get("If-None-Match") or ""):
                return self._headers(304, ctype, 0, cache="private, no-cache", extra={"ETag": etag})
            data = dest.read_bytes()
        except Exception as e:                       # no PIL/torch, no internet for the first model download, or an unreadable picture
            log.info("no %s for %s: %s", kind, target.name, e)
            code = 404 if kind == "thumb" else 500
            return self._json(code, {"error": f"no thumbnail: {e}" if kind == "thumb" else f"could not make a depth map: {e}"})
        self._send(200, data, ctype, cache="private, no-cache", extra={"ETag": etag})

    def _file(self, url):
        """Stream a result file with Range support: /file/<project>/<path under it>. Only media inside projects/<project>/."""
        target = safe_project_file("/file/", url.path, tuple(MEDIA))
        if target is None:
            return self._json(404, {"error": "not found"})
        self._serve(target, MEDIA[target.suffix.lower()])

    def _download(self, url):
        """An export to save: /download/<project>/exports/<file> (screenplay PDF / Fountain / Word / Final Draft, notes, zips), as an attachment."""
        target = safe_project_file("/download/", url.path, tuple(DOWNLOADS))
        if target is None or target.parent.name != "exports":
            return self._json(404, {"error": "not found"})
        self._serve(target, DOWNLOADS[target.suffix.lower()], {"Content-Disposition": f'attachment; filename="{target.name}"'})

    def _serve(self, target: Path, ctype: str, extra_headers: dict | None = None):
        """Send a file with Range support (a 206 for a partial request)."""
        size = target.stat().st_size
        if size == 0:
            extra = {"Accept-Ranges": "bytes", **(extra_headers or {})}
            return self._headers(200, ctype, 0, extra=extra)
        start, end, code = 0, size - 1, 200
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = int(rng.group(2)) if rng.group(2) else end
            else:
                start = max(size - int(rng.group(2)), 0)
            end = min(end, size - 1)
            if start > end:
                return self._headers(416, "text/plain", 0, extra={"Content-Range": f"bytes */{size}"})
            code = 206
        extra = {"Accept-Ranges": "bytes", **(extra_headers or {})}
        if code == 206:
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        self._headers(code, ctype, end - start + 1, extra=extra)
        if self.command == "HEAD":
            return
        with open(target, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    # ------------------------------------------------------------ private preview links (shares.py)
    def _watch_host_ok(self) -> bool:
        """A watch link works for the Studio's own address and for the hosts named in STUDIO_WATCH_HOSTS (comma separated, e.g. a tunnel's name)."""
        host, port = self.headers.get("Host", ""), self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"} | {h.strip().lower() for h in os.environ.get("STUDIO_WATCH_HOSTS", "").split(",") if h.strip()}
        return host.lower() in allowed

    def _watch(self, url):
        """/watch/<book>/<token> (the page), /watch/<book>/<token>/film.mp4 and /captions.vtt. No Studio token; only the film the link names is reachable."""
        parts = url.path.split("/")                       # ['', 'watch', book, token, (what)]
        gone = lambda: self._send(404, "This link does not work any more.", "text/plain; charset=utf-8", extra={"X-Robots-Tag": "noindex"})   # noqa: E731
        if not self._watch_host_ok() or len(parts) not in (4, 5) or not SLUG_RE.match(parts[2]) or not re.fullmatch(r"[A-Za-z0-9_-]{20,80}", parts[3]):
            return gone()
        base = pdir(parts[2])
        info = shares.lookup(base, parts[3], count_view=len(parts) == 4)
        if info is None:
            return gone()
        film = (base / "films" / info["film"]).resolve()
        if (base / "films").resolve() not in film.parents:
            return gone()
        what = parts[4] if len(parts) == 5 else ""
        noindex = {"X-Robots-Tag": "noindex"}
        if what == "film.mp4":
            return self._serve(film, "video/mp4", noindex)
        if what == "captions.vtt":
            srt = film.with_suffix(".srt")
            return self._send(200, shares.srt_to_vtt(srt.read_text(encoding="utf-8")) if srt.is_file() else "WEBVTT\n", "text/vtt; charset=utf-8", extra=noindex) if film.exists() else gone()
        if what:
            return gone()
        title = info["title"] or film.stem.replace("_", " ")
        esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")   # noqa: E731
        base_url = f"/watch/{parts[2]}/{parts[3]}"
        track = f'<track kind="captions" src="{base_url}/captions.vtt" srclang="en" label="Captions" default>' if film.with_suffix(".srt").is_file() else ""
        page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">'
                f'<title>{esc(title)}</title><style>body{{margin:0;background:#111;color:#eee;font:16px system-ui,sans-serif}}main{{max-width:1100px;margin:0 auto;padding:1rem}}'
                f'video{{width:100%;max-height:80vh;background:#000}}h1{{font-size:1.2rem;font-weight:600}}</style></head><body><main><h1>{esc(title)}</h1>'
                f'<video controls preload="metadata" src="{base_url}/film.mp4">{track}Your browser cannot play this video.</video>'
                f'<p>A private preview. Please do not share the link.</p></main></body></html>')
        self._send(200, page, "text/html; charset=utf-8", extra=noindex)

    # ------------------------------------------------------------ POST
    def _content_length(self) -> int | None:
        try:
            n = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            return None
        return n if n >= 0 else None

    def _refuse(self, code: int, obj: dict) -> None:
        """Answer an early error before the body was read. A small unread body is read and dropped first: closing a
        socket with unread bytes makes Windows reset the connection, so the client sees ConnectionAborted instead of
        this answer. A large or unreadable body is not read in full (the refused client must not make us read it): the
        answer is sent, our side is shut, and what arrives is dropped for a moment (a lingering close), so the reset
        does not wipe the answer from the client's buffer."""
        size = self._content_length()
        if size is not None and size <= REFUSED_BODY_DRAIN:
            old_timeout = self.connection.gettimeout()
            try:
                if size:
                    self.connection.settimeout(2.0)          # a client that never sends its body cannot hold the thread
                    self.rfile.read(size)
            except OSError:                                   # includes socket.timeout
                self.close_connection = True
            finally:
                self.connection.settimeout(old_timeout)
            return self._json(code, obj)
        self.close_connection = True
        self._json(code, obj)
        self._linger_close()

    def _linger_close(self, max_secs: float = 2.0, idle_secs: float = 0.25) -> None:
        """Shut our sending side and drop incoming bytes until the client stops sending (idle_secs of quiet) or
        max_secs pass, whichever is first: bounded, so a client streaming a huge body cannot hold the thread."""
        import socket
        import time
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
        except OSError:
            return
        old_timeout = self.connection.gettimeout()
        deadline = time.monotonic() + max_secs
        try:
            self.connection.settimeout(idle_secs)
            while time.monotonic() < deadline:
                if not self.connection.recv(1 << 16):
                    break                                     # the client closed its side
        except OSError:                                       # quiet for idle_secs, or reset
            pass
        finally:
            try:
                self.connection.settimeout(old_timeout)
            except OSError:
                pass

    def do_POST(self):
        if not self._authed():
            return self._refuse(403, {"error": "forbidden"})
        url = urlparse(self.path)
        if url.path == "/api/upload":
            return self._upload(url)
        if url.path == "/api/source_upload":
            return self._source_upload(url)
        if url.path == "/api/describe_upload":
            return self._describe_upload(url)
        if url.path == "/api/set3d_upload":
            return self._set3d_upload(url)
        if not has_route("POST", url.path):
            return self._refuse(404, {"error": "not found"})
        size = self._content_length()
        if size is None:
            return self._refuse(400, {"error": "bad Content-Length"})
        if size > MAX_JSON_BODY:
            return self._refuse(413, {"error": f"request too large (limit {MAX_JSON_BODY // 2**20} MB)"})
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("the request body must be a JSON object")
        except ValueError as e:
            return self._json(400, {"error": f"bad request: {e}"})
        code, obj = dispatch("POST", url.path, Request(query=parse_qs(url.query), body=body))
        self._json(code, obj)

    @staticmethod
    def _check_book_file(path: Path, fname: str) -> tuple[bool, str]:
        """Is the saved upload really the kind of file its name says? (ok, description for the error message)"""
        ext = Path(fname).suffix.lower()
        if ext == ".pdf":
            with open(path, "rb") as f:
                return f.read(5) == b"%PDF-", "a complete PDF file"
        if ext == ".rtf":
            with open(path, "rb") as f:
                return f.read(64).lstrip().startswith(b"{\\rtf"), "an RTF file"
        if ext in (".epub", ".docx", ".odt"):
            import zipfile
            want = {".epub": "META-INF/container.xml", ".docx": "word/document.xml", ".odt": "content.xml"}[ext]
            try:
                with zipfile.ZipFile(path) as z:
                    return want in z.namelist(), f"a valid {ext[1:].upper()} file"
            except (zipfile.BadZipFile, OSError):
                return False, f"a valid {ext[1:].upper()} file"
        try:                                                         # text and HTML: sample only the first 256 KiB (avoid reading 300 MB into RAM)
            from book_formats import decode
            with open(path, "rb") as f:
                sample = f.read(256 * 1024)
            text = decode(sample)
            ok = "\x00" not in text and len(text.split()) >= 5
        except OSError:
            ok = False
        return ok, "readable text of at least a few words"

    def _source_upload(self, url):
        """A story source file (document, screenplay, picture, video / audio) streamed into the book's sources (sources.py, M2)."""
        import tempfile

        import sources
        q = parse_qs(url.query)
        one = lambda k, d="": q.get(k, [d])[0]                     # noqa: E731
        fname = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(one("filename", "source")).name).strip()[:120]
        if not fname.lower().endswith(sources.ACCEPTED) or len(fname) < 3:
            return self._refuse(400, {"error": "that kind of file cannot be used as a source"})
        try:
            book = pdir(one("project"), "book")
        except ValueError as e:
            return self._refuse(400, {"error": str(e)})
        if one("rights") != "1":
            return self._refuse(400, {"error": "Tick the box to confirm you have the right to use this source."})
        limit = sources.MAX_VIDEO if fname.lower().endswith(sources.MEDIA_EXTS) else sources.MAX_DOC
        size = self._content_length() or 0
        if size <= 0 or size > limit:
            return self._refuse(400, {"error": f"the file must be 1 byte to {limit // 2**20} MB"})
        book.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="studio-src-", dir=book) as t:
            tmp = Path(t) / "upload.part"
            left = size
            with open(tmp, "wb") as f:
                while left:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                return self._json(400, {"error": "the upload stopped before the end; try again"})
            from .sources_routes import upload
            try:
                entry = upload(book, tmp, fname, True, one("comic") == "1", one("title")[:120], one("note"))
            except sources.SourceError as e:
                return self._json(400, {"error": str(e)})
        return self._json(200, {"added": entry, **sources.summary(book)})

    def _set3d_upload(self, url):
        """A model or floor plan for a Step 13 set's Room layout, streamed into the set's import folder (set3d_routes.py)."""
        q = parse_qs(url.query)
        one = lambda k: (q.get(k) or [""])[0]                       # noqa: E731
        size = self._content_length() or 0
        try:
            set3d.safe_file(one("filename"))
        except ValueError as e:
            return self._refuse(400, {"error": str(e)})
        if size <= 0 or size > set3d.MAX_IMPORT:
            return self._refuse(400, {"error": f"the file must be 1 byte to {set3d.MAX_IMPORT // 2**20} MB"})
        try:
            return self._json(200, set3d_routes.import_file(one("project"), one("set"), one("filename"), self.rfile, size))
        except (PlanError, OSError) as e:
            self.close_connection = True
            return self._json(400, {"error": str(e)})

    def _describe_upload(self, url):
        """A clip for Create Anything's Video to Text frame, streamed to the temp folder (describe_routes.py)."""
        size = self._content_length() or 0
        if size <= 0 or size > describe_routes.MAX_VIDEO:
            return self._refuse(400, {"error": f"the video must be 1 byte to {describe_routes.MAX_VIDEO // 2**20} MB"})
        name = (parse_qs(url.query).get("filename") or [""])[0]
        if Path(name).suffix.lower() not in describe_routes.VIDEO_TYPES:
            return self._refuse(400, {"error": "pick a video file: MP4, MOV, WEBM, MKV or M4V"})
        try:
            return self._json(200, describe_routes.save_upload(name, self.rfile, size))
        except (PlanError, OSError) as e:
            self.close_connection = True
            return self._json(400, {"error": str(e)})

    def _upload(self, url):
        import tempfile

        q = parse_qs(url.query)
        raw_fname = (q.get("filename") or q.get("name") or ["book.pdf"])[0]
        fname = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(raw_fname).name).strip()
        accepted_exts = (*BOOK_EXTS, ".fdx", ".fountain", ".fntn", ".trelby")
        if not fname.lower().endswith(accepted_exts) or len(fname) < 5:
            return self._refuse(400, {"error": "only .pdf, .epub, .docx, .odt, .rtf, .html, .txt, .md, .fdx, .fountain, or .trelby files"})
        if not SLUG_RE.match(slugify(Path(fname).stem)):
            return self._refuse(400, {"error": "that file name has no letters or digits to name the book from"})
        size = self._content_length() or 0
        if size <= 0 or size > MAX_UPLOAD:
            return self._refuse(400, {"error": f"file must be 1 byte to {MAX_UPLOAD // 2**20} MB"})
        LIBRARY.mkdir(exist_ok=True)
        tmp: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=LIBRARY,
                prefix=f".{slugify(Path(fname).stem)}-",
                suffix=".part",
                delete=False,
            ) as f:
                tmp = Path(f.name)
                left = size
                while left:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            ok, what = self._check_book_file(tmp, fname)
            if left or not ok:
                tmp.unlink(missing_ok=True)
                return self._json(400, {"error": f"that is not {what}"})
            os.replace(tmp, LIBRARY / fname)
            tmp = None
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        return self._json(200, {"filename": fname, "project": slugify(Path(fname).stem), "bytes": size})
