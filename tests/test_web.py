"""The page must stay compatible with its Content-Security-Policy (no inline script, no inline event handlers)."""
import re
from pathlib import Path

import pytest

from conftest import TOKEN

WEB = Path(__file__).resolve().parent.parent / "web"
HANDLER = re.compile(r"""\son(click|change|input|submit|load|error|focus|blur|keydown|keyup|mouse\w+)\s*=""", re.I)


def test_index_has_no_inline_script_or_handlers():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for m in re.finditer(r"<script\b([^>]*)>", html):
        assert "src=" in m.group(1), "inline <script> would be blocked by the CSP"
    assert not HANDLER.search(html)
    assert "javascript:" not in html.lower()
    assert 'name="studio-token"' in html and "__TOKEN__" in html


def test_static_js_has_no_inline_handlers():
    for f in (WEB / "static" / "js").glob("*.js"):
        assert not HANDLER.search(f.read_text(encoding="utf-8")), f"{f.name} builds markup with an inline event handler"


def all_js():
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted((WEB / "static" / "js").glob("*.js")))


def test_escape_html_escapes_quotes():
    js = all_js()
    body = js[js.index("function escapeHtml"):][:400]
    assert "&quot;" in body and "&#39;" in body


def script_order():
    return re.findall(r'<script src="/static/js/(\w+)\.js" defer>', (WEB / "index.html").read_text(encoding="utf-8"))


def test_every_js_file_is_loaded_exactly_once():
    on_disk = {f.stem for f in (WEB / "static" / "js").glob("*.js")} - {"installer"}      # installer.js belongs to setup_progress.html
    order = script_order()
    assert re.findall(r'/static/js/(\w+)\.js', (WEB / "setup_progress.html").read_text(encoding="utf-8")) == ["progress", "installer"]
    assert sorted(order) == sorted(on_disk) and len(order) == len(set(order))


def test_no_load_time_use_of_functions_defined_in_later_files():
    """Classic scripts hoist functions only within their own file: a top-level statement that uses a function from a LATER file would fail on load."""
    order = script_order()
    src = {n: (WEB / "static" / "js" / f"{n}.js").read_text(encoding="utf-8").split("\n") for n in order}
    defined = {}
    for i, n in enumerate(order):
        for line in src[n]:
            m = re.match(r"(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", line)
            if m:
                defined[m.group(1)] = i
    bad = []
    for i, n in enumerate(order):
        depth = 0
        for ln, line in enumerate(src[n], 1):
            if depth == 0 and line and not line.startswith(("function", "async function", "//", "}", "/*", " *")):
                for name, where in defined.items():
                    if where > i and re.search(r"(?<![\w$.\"'])" + re.escape(name) + r"(?![\w$])", line):
                        # fine when the use is inside an arrow function body on that line (it runs later)
                        pos = re.search(r"(?<![\w$.\"'])" + re.escape(name) + r"(?![\w$])", line).start()
                        if "=>" not in line[:pos] and "function" not in line[:pos]:
                            bad.append(f"{n}.js:{ln}: {name}")
            depth += sum(line.count(c) for c in "{([") - sum(line.count(c) for c in "})]")
    assert bad == []


def test_static_files_served_with_types(server):
    status, hdrs, body = server.request("GET", "/static/js/core.js")
    assert status == 200 and hdrs["Content-Type"].split(";")[0] in ("text/javascript", "application/javascript")
    assert b"TOKEN" in body and TOKEN.encode() not in body          # the token is never in a static file
    status, hdrs, _ = server.request("GET", "/static/css/studio.css")
    assert status == 200 and hdrs["Content-Type"].startswith("text/css")
    assert server.request("GET", "/static/nope.js")[0] == 404


def test_draggable_popups_script_and_css_wired():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "static" / "css" / "studio.css").read_text(encoding="utf-8")
    js = (WEB / "static" / "js" / "draggable_popups.js").read_text(encoding="utf-8")
    assert '/static/js/draggable_popups.js' in html
    assert ".popup-drag-handle" in css and ".popup-is-moved" in css
    for token in ("modal-overlay", "v2-kf-modal-backdrop", "DIALOG", "cmd-palette", "chatPanel", "MutationObserver"):
        assert token in js


def test_media_save_as_script_and_css_wired():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "static" / "css" / "studio.css").read_text(encoding="utf-8")
    js = (WEB / "static" / "js" / "media_save_as.js").read_text(encoding="utf-8")
    assert '/static/js/media_save_as.js' in html
    assert ".studio-save-as-btn" in css and ".studio-media-save-host" in css
    for token in ("showSaveFilePicker", "MutationObserver", "VIDEO", "IMG", "studioSaveMediaAs"):
        assert token in js


JS = Path(__file__).resolve().parent / "js"


@pytest.mark.skipif(not __import__("shutil").which("node") or not (JS / "node_modules" / "jsdom").is_dir(), reason="node or jsdom is not installed")
def test_the_upscaler_can_be_unselected(server):
    """Unticking Real-ESRGAN x2 in the Suggested Models card did nothing: the upscaler list had no "None"."""
    import json
    import subprocess

    from conftest import TOKEN
    r = subprocess.run(["node", "upscalenone.js", f"http://127.0.0.1:{server.port}/?t={TOKEN}"], cwd=JS, capture_output=True,
                       text=True, encoding="utf-8", timeout=90)
    assert r.stdout.strip(), r.stderr[:1200]          # the start says what went wrong; the end is stack frames
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == [], out
    assert out["firstOption"] == "None (no upscaling)"
    assert out["afterTick"] == {"value": "upscale_x2", "checked": True}
    assert out["afterUntick"] == {"value": "", "checked": False}, out
    assert out["afterRefill"] == ""
