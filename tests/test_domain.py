"""Pure planning logic: number validation, plan building, step formatting, install-line parsing, API dispatch."""
import math

import pytest

import run_local_model
from bookkit import SLUG_RE, slugify
from studio_app import api, steps
from studio_app.common import PlanError, num
from studio_app.planner import build_plan
from studio_app.steps import chunks, shell_form
from studio_app.single_prompts import snap


class TestNum:
    def test_default_and_cast(self):
        assert num({}, "x", 5, int) == 5
        assert num({"x": "7"}, "x", 5, int) == 7
        assert num({"x": ""}, "x", 2.5) == 2.5

    @pytest.mark.parametrize("bad", ["abc", [1], {"a": 1}, float("nan")])
    def test_rejects_non_numbers(self, bad):
        with pytest.raises(PlanError):
            num({"x": bad}, "x", 1.0)

    def test_range(self):
        assert num({"x": 3}, "x", 1, int, 1, 5) == 3
        for v in (0, 6):
            with pytest.raises(PlanError):
                num({"x": v}, "x", 1, int, 1, 5)

    def test_infinity_is_range_checked(self):
        with pytest.raises(PlanError):
            num({"x": math.inf}, "x", 1.0, float, 0, 10)


def test_chunks():
    assert list(chunks(1, 10, 4)) == [(1, 4), (5, 8), (9, 10)]
    assert list(chunks(1, 3, 0)) == [(1, 3)]
    assert list(chunks(5, 4, 2)) == []


def test_snap():
    assert snap(500, 64, 256, 1024) == 512
    assert snap(10, 64, 256, 1024) == 256
    assert snap(5000, 64, 256, 1024) == 1024


def test_slug_rules():
    assert slugify("Hello World!.pdf") == "hello_world_pdf"
    assert SLUG_RE.match("book1_full") and not SLUG_RE.match("../etc") and not SLUG_RE.match("a")


class TestPlan:
    @pytest.fixture(autouse=True)
    def project(self, tmp_path, monkeypatch):
        (tmp_path / "demo").mkdir()
        monkeypatch.setattr(steps, "pdir", lambda slug: tmp_path / slug)

    def test_needs_a_project(self):
        with pytest.raises(PlanError, match="pick a book"):
            build_plan({})
        with pytest.raises(PlanError, match="pick a book"):
            build_plan({"project": "../etc"})

    def test_needs_a_step(self):
        with pytest.raises(PlanError, match="nothing selected"):
            build_plan({"project": "demo"})

    def test_unknown_project_is_refused(self):
        with pytest.raises(PlanError, match="has not been started"):
            build_plan({"project": "ghost", "steps": {"continuity": True}})

    def test_continuity_and_build_steps(self):
        plan = build_plan({"project": "demo", "steps": {"continuity": True, "build": True}, "movie_minutes": 5})
        assert [s["label"] for s in plan] == ["Write the continuity book", "Build CSVs and plan movies"]
        assert plan[1]["argv"][-2:] == ["--minutes", "5.0"]

    def test_movie_minutes_validated(self):
        with pytest.raises(PlanError):
            build_plan({"project": "demo", "steps": {"build": True}, "movie_minutes": 9999})

    def test_ingest_refuses_unknown_or_wrong_file(self):
        with pytest.raises(PlanError, match="choose a book"):
            build_plan({"project": "demo", "steps": {"ingest": True}, "pdf": "../../etc/passwd"})
        with pytest.raises(PlanError, match="choose a book"):
            build_plan({"project": "demo", "steps": {"ingest": True}, "pdf": "books/missing.pdf"})

    def test_every_step_is_a_validated_argv_list_not_a_shell_string(self):
        for s in build_plan({"project": "demo", "steps": {"continuity": True, "build": True}}):
            assert isinstance(s["argv"], list) and all(isinstance(a, str) for a in s["argv"])


def test_shell_form_shows_env_and_scripts():
    text = shell_form({"label": "x", "argv": ["python3", "book_build.py", "demo"], "env": {"A": "1"}})
    assert text.startswith("A=1 python3 ") and text.endswith("demo")
    assert "chosen when the earlier steps finish" in shell_form({"label": "later", "expand": True})


class TestPipLines:
    def test_plain_and_quoted(self):
        assert run_local_model.pip_argv('pip install -q "numpy<2" foo==1.0') == ["pip", "install", "-q", "numpy<2", "foo==1.0"]
        assert run_local_model.pip_argv("pip3 install x")[0] == "pip"

    @pytest.mark.parametrize("line", ["pip install a && rm -rf x", "pip install a | tee f", "pip install $(whoami)", "pip install a; ls", "pip install a > f"])
    def test_shell_syntax_is_refused(self, line):
        with pytest.raises(SystemExit):
            run_local_model.pip_argv(line)


class TestDispatch:
    def test_status_codes(self):
        def reg(path, fn):
            api.ROUTES["GET"][path] = fn
        reg("/t/plan", lambda r: (_ for _ in ()).throw(PlanError("nope")))
        reg("/t/http", lambda r: (_ for _ in ()).throw(api.HttpError(418, "teapot")))
        reg("/t/key", lambda r: {}["x"])
        reg("/t/boom", lambda r: 1 / 0)
        reg("/t/stale", lambda r: (_ for _ in ()).throw(AttributeError("missing")))
        reg("/t/ok", lambda r: {"a": 1})
        reg("/t/tuple", lambda r: (202, {"b": 2}))
        try:
            req = api.Request()
            assert api.dispatch("GET", "/t/plan", req) == (400, {"error": "nope"})
            assert api.dispatch("GET", "/t/http", req) == (418, {"error": "teapot"})
            assert api.dispatch("GET", "/t/key", req)[0] == 400
            assert api.dispatch("GET", "/t/boom", req) == (500, {"error": "internal error (see studio.log)"})
            assert api.dispatch("GET", "/t/stale", req) == (500, {"error": "internal error (see studio.log) — Exit and Restart the Server"})
            assert api.dispatch("GET", "/t/ok", req) == (200, {"a": 1})
            assert api.dispatch("GET", "/t/tuple", req) == (202, {"b": 2})
            assert api.dispatch("GET", "/t/missing", req)[0] == 404
        finally:
            for p in ("plan", "http", "key", "boom", "stale", "ok", "tuple"):
                api.ROUTES["GET"].pop(f"/t/{p}")

    def test_duplicate_route_is_a_bug(self):
        with pytest.raises(RuntimeError):
            api.route("GET", "/api/status")(lambda r: {})

    def test_every_page_route_exists(self):
        """The routes the page calls must stay registered (guards the refactor)."""
        from studio_app import handler  # noqa: F401
        for p in ("/api/status", "/api/scenes", "/api/log", "/api/characters", "/api/library"):
            assert p in api.ROUTES["GET"]
        for p in ("/api/plan", "/api/run", "/api/stop", "/api/make_film", "/api/characters", "/api/copy_file"):
            assert p in api.ROUTES["POST"]

    def test_parameterized_routes_and_exact_precedence(self, monkeypatch):
        monkeypatch.setitem(api.ROUTES, "GET", dict(api.ROUTES["GET"]))
        monkeypatch.setitem(api.ROUTES, "POST", dict(api.ROUTES["POST"]))
        monkeypatch.setitem(api.PATTERN_ROUTES, "GET", [])
        monkeypatch.setitem(api.PATTERN_ROUTES, "POST", [])

        api.route("GET", "/api/apps/status")(lambda r: {"exact": True})
        api.route("GET", "/api/apps/<id>")(lambda r: {"app_id": r.p("id"), "path": r.path})
        api.route("GET", "/api/apps/<id>/workflow")(lambda r: {"workflow": r.p("id")})
        api.route("POST", "/api/apps/<id>/run")(lambda r: {"ran": r.p("id"), "seed": r.body.get("seed")})
        api.route("POST", "/api/apps/<id>/send-to-shot")(lambda r: {"sent": r.p("id")})
        api.route("POST", "/api/packs/<id>/download")(lambda r: {"downloaded": r.p("id")})

        with pytest.raises(RuntimeError):
            api.route("GET", "/api/apps/<app_id>")(lambda r: {})
        with pytest.raises(RuntimeError):
            api.route("GET", "/api/x/<id>/<a>/<id>")(lambda r: {})

        assert api.dispatch("GET", "/api/apps/status", api.Request()) == (200, {"exact": True})
        assert api.dispatch("GET", "/api/apps/flux%20pro", api.Request()) == (200, {"app_id": "flux pro", "path": "/api/apps/flux%20pro"})
        assert api.dispatch("GET", "/api/apps/flux/workflow", api.Request()) == (200, {"workflow": "flux"})
        assert api.dispatch("POST", "/api/apps/flux/run", api.Request(body={"seed": 7})) == (200, {"ran": "flux", "seed": 7})
        assert api.dispatch("POST", "/api/apps/flux/send-to-shot", api.Request()) == (200, {"sent": "flux"})
        assert api.dispatch("POST", "/api/packs/pack-1/download", api.Request()) == (200, {"downloaded": "pack-1"})
        assert api.has_route("POST", "/api/apps/flux/run") is True
        assert api.has_route("POST", "/api/apps/flux/extra/nested") is False

    def test_parameterized_post_over_http_and_optional_loader(self, server, monkeypatch, tmp_path):
        import sys
        from studio_app import handler

        monkeypatch.setitem(api.PATTERN_ROUTES, "POST", list(api.PATTERN_ROUTES["POST"]))
        api.route("POST", "/api/test_apps/<id>/run")(lambda r: {"id": r.p("id"), "path": r.path, "ok": r.body.get("ok")})

        code, data = server.api("POST", "/api/test_apps/demo-app/run", {"ok": True})
        assert code == 200 and data == {"id": "demo-app", "path": "/api/test_apps/demo-app/run", "ok": True}

        code_404, data_404 = server.api("POST", "/api/test_apps/demo-app/missing", {"ok": True})
        assert code_404 == 404 and data_404 == {"error": "not found"}

        pkg_dir = tmp_path / "opt_pkg"
        pkg_dir.mkdir()
        (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
        (pkg_dir / "apps_routes.py").write_text("LOADED_OPTIONAL = True\n", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            loaded = handler.load_optional_routes("opt_pkg")
            assert loaded == ["opt_pkg.apps_routes"]
            assert sys.modules["opt_pkg.apps_routes"].LOADED_OPTIONAL is True
        finally:
            sys.modules.pop("opt_pkg.apps_routes", None)
            sys.modules.pop("opt_pkg", None)


def test_v2_generate_asset_prompt_prefers_local_ollama_with_fallback(monkeypatch):
    import bookkit
    from studio_app import routes_post  # noqa: F401

    calls = []

    def fake_llm(prompt, sys_msg, *, engine="claude", **kw):
        calls.append(engine)
        if engine == "local":
            return {"prompt": "Wide scenic vista of a golden sunlit meadow with a lone gray boulder, no people."}
        raise RuntimeError("unexpected engine")

    monkeypatch.setattr(bookkit, "llm_json", fake_llm)
    # a local model is there: said here, never found by starting this computer's Ollama (it was started on the tests'
    # "nothing listens here" port and answered every later test)
    from studio_app import llm
    monkeypatch.setattr(llm, "local_llm_status", lambda force=False: {"ready": True, "models": ["test-writer"]})
    req = api.Request(body={"project": "demo", "kind": "backdrop", "name": "Golden Field", "current_prompt": "open field"})
    code, data = api.dispatch("POST", "/api/v2_generate_asset_prompt", req)
    assert code == 200
    assert calls == ["local"]
    assert data["engine"] == "local" and "golden sunlit meadow" in data["prompt"]

    def failing_llm(*a, **kw):
        raise RuntimeError("ollama offline")

    monkeypatch.setattr(bookkit, "llm_json", failing_llm)
    code2, data2 = api.dispatch("POST", "/api/v2_generate_asset_prompt", req)
    assert code2 == 200
    assert data2["engine"] == "deterministic" and "Golden Field" in data2["prompt"]

    # Clicking Generate Prompt again with the previous output as current_prompt must regenerate cleanly, not append
    req_repeat = api.Request(body={"project": "demo", "kind": "backdrop", "name": "Golden Field", "current_prompt": data2["prompt"]})
    code3, data3 = api.dispatch("POST", "/api/v2_generate_asset_prompt", req_repeat)
    assert code3 == 200 and data3["prompt"] == data2["prompt"]

    # Long backdrop names are capped to <=64 chars so Windows MAX_PATH is never exceeded
    from studio_app import props_backdrops
    long_slug = props_backdrops.safe_item_slug("Same open wiregrass prairie at the edge of the Florida pine flatwood " * 3)
    assert len(long_slug) <= 64

    # Shadow, white-tuft, and video prompts enforce zero-ambiguity descriptions & camera movement
    _, d_sh = api.dispatch("POST", "/api/v2_generate_asset_prompt", api.Request(body={"kind": "prop", "name": "the panther's shadow"}))
    # no animal noun in the positive prompt (cfg=1.0 ignores the negative prompt, so a named animal would be drawn)
    assert "cast shadow on empty ground only" in d_sh["prompt"] and "panther" not in d_sh["prompt"].lower()

    _, d_tf = api.dispatch("POST", "/api/v2_generate_asset_prompt", api.Request(body={"kind": "prop", "name": "the white tail tufts"}))
    assert "loose fur fluff clump only" in d_tf["prompt"] and "white" in d_tf["prompt"]

    _, d_vid = api.dispatch("POST", "/api/v2_generate_asset_prompt", api.Request(body={"kind": "video", "name": "Fox Chase"}))
    assert "camera starts at" in d_vid["prompt"] and "tracks smoothly" in d_vid["prompt"]
