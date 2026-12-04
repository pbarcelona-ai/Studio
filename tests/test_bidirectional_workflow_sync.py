"""Tests for Studio's bi-directional workflow sync queue, strict two-phase completion, and persistent top banner."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _make_stub_png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 256)


@pytest.mark.bidir_on
def test_bidirectional_sync_requires_tool_run_and_approval_all_the_way_back_to_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from studio_app import routes_get, routes_post

    slug = "bidir_demo"
    pd = tmp_path / "projects" / "books" / slug
    pd.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(routes_get, "pdir", lambda s, kind="book": tmp_path / "projects" / "books" / s)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": tmp_path / "projects" / "books" / s)

    # Seed existing project artifacts for Steps 7, 10, 11, 12, 13, and 18 (NOT 19..23!)
    (pd / f"{slug}.json").write_text(json.dumps({"title": "Demo"}), encoding="utf-8")
    (pd / "global_params.json").write_text(json.dumps({"look": "pixar_3d"}), encoding="utf-8")
    _make_stub_png(pd / "assets" / "turnarounds" / "tommy_front.png")
    _make_stub_png(pd / "assets" / "sets" / "living_room.png")
    (pd / "shots").mkdir(parents=True, exist_ok=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
    _make_stub_png(pd / "keyframes" / "S001-01.png")

    class _Post:
        def __init__(self, body: dict[str, Any]) -> None:
            self.body = body

    class _Get:
        def __init__(self, cur: int) -> None:
            self._cur = cur

        def q(self, key: str) -> str:
            return slug if key == "project" else (str(self._cur) if key == "current_step" else "")

    # 1. User modifies Step 10 (Cast) after already reaching Step 18 -> queues Steps [11, 13, 18] (NOT 19!)
    #    (since the Style/Continuity/Cast reorder Step 10 is Cast: it feeds Turnarounds and the Shot List, not Static Sets)
    m_res = routes_post._v2_workflow_sync_event(
        _Post(
            {
                "project": slug,
                "action": "modify",
                "step": 10,
                "current_step": 10,
                "origin_step": 18,
                "summary": "Changed Tommy's cast look",
            }
        )
    )  # type: ignore[arg-type]
    queued_steps = [it["step"] for it in m_res["queue"]["items"]]
    assert queued_steps == [11, 13, 18]
    assert m_res["queue"]["origin_step"] == 18
    assert m_res["banner"]["active"] is True
    assert m_res["banner"]["phase"] == "go_to_step"
    assert m_res["banner"]["target_step"] == 11

    # 2. User navigates to Step 11 -> banner tells them to run Step 11's tool
    g11 = routes_get._v2_workflow_sync(_Get(11))  # type: ignore[arg-type]
    assert g11["banner"]["phase"] == "needs_run"
    assert "Turnarounds" in g11["banner"]["instruction"]

    # 3. Approve & Next is the user's explicit decision (since 18775e8): approving Step 11 without re-running its tool
    #    marks it done and moves on to Step 13 - the user looked and nothing needed changing.
    ap11 = routes_post._v2_workflow_sync_event(
        _Post({"project": slug, "action": "approve", "step": 11, "current_step": 11})
    )  # type: ignore[arg-type]
    assert ap11["blocked_needs_run"] is False
    assert ap11["advanced"] is True
    assert ap11["completed"] is False
    assert ap11["next_step"] == 13

    # 4. User runs Step 13's tool -> transitions to `needs_approve` and tells the user to hit the Approval button!
    td13 = routes_post._v2_workflow_sync_event(
        _Post({"project": slug, "action": "tool_done", "step": 13, "current_step": 13, "tool_label": "Rebuilt Shot List"})
    )  # type: ignore[arg-type]
    assert td13["banner"]["phase"] == "needs_approve"
    assert "Approve" in td13["banner"]["instruction"]

    # 6. Mid-catchup nested modification: user edits Step 16 dialogue requiring upstream Step 06 -> merges cleanly!
    (pd / "screenplay").mkdir(parents=True, exist_ok=True)
    (pd / "screenplay" / "scene-S001.json").write_text("{}", encoding="utf-8")
    nested = routes_post._v2_workflow_sync_event(
        _Post(
            {
                "project": slug,
                "action": "modify",
                "step": 16,
                "current_step": 16,
                "origin_step": 16,
                "include_upstream": True,
                "summary": "Edited spoken dialogue line in Step 16",
            }
        )
    )  # type: ignore[arg-type]
    # Must preserve original origin_step=18 AND prepend upstream Step 06 + Step 16 before remaining [13, 18]!
    assert nested["queue"]["origin_step"] == 18
    pending_steps = [it["step"] for it in nested["queue"]["items"] if it["status"] != "done"]
    assert pending_steps == [6, 13, 16, 18]

    # 7. Run & approve every remaining step in order (6 -> 13 -> 16 -> 18); queue ONLY clears on the final approval!
    for idx, st_num in enumerate(pending_steps):
        routes_post._v2_workflow_sync_event(
            _Post({"project": slug, "action": "tool_done", "step": st_num, "current_step": st_num})
        )  # type: ignore[arg-type]
        ap = routes_post._v2_workflow_sync_event(
            _Post({"project": slug, "action": "approve", "step": st_num, "current_step": st_num})
        )  # type: ignore[arg-type]
        assert ap["advanced"] is True
        if idx < len(pending_steps) - 1:
            assert ap["completed"] is False
            assert ap["queue"]["active"] is True
        else:
            assert ap["completed"] is True
            assert ap["queue"]["active"] is False
            assert ap["banner"]["active"] is False
            assert ap["origin_step"] == 18


@pytest.mark.bidir_on
def test_transitive_upstream_chain_and_roadmap_popup_from_keyframes_to_shots_to_continuity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from studio_app import routes_post

    slug = "transitive_demo"
    pd = tmp_path / "projects" / "books" / slug
    pd.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(routes_post, "pdir", lambda s, kind="book": tmp_path / "projects" / "books" / s)

    # Project has Step 08 Continuity, Step 13 Shot List, and Step 18 Keyframes
    (pd / f"{slug}.json").write_text(json.dumps({"title": "Demo"}), encoding="utf-8")
    (pd / "shots").mkdir(parents=True, exist_ok=True)
    (pd / "shots" / "shotlist.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
    _make_stub_png(pd / "keyframes" / "S001-01.png")

    class _Post:
        def __init__(self, body: dict[str, Any]) -> None:
            self.body = body

    # Previewing a Step 18 change referencing Step 13 MUST transitively discover Step 08 (13 depends on 8, Continuity)
    # and produce the exact ordered roadmap: 1. Step 08 -> 2. Step 13 -> 3. Return to Step 18!
    prev = routes_post._v2_workflow_sync_event(
        _Post(
            {
                "project": slug,
                "action": "preview",
                "step": 18,
                "current_step": 18,
                "origin_step": 18,
                "upstream_steps": [13],
                "summary": "Edited keyframe prompt in Step 18",
            }
        )
    )  # type: ignore[arg-type]

    steps = [it["step"] for it in prev["queue"]["items"]]
    assert steps == [8, 13, 18]
    assert "Step 08" in prev["plan_chain"]
    assert "Step 13" in prev["plan_chain"]
    assert "Step 18" in prev["plan_chain"]
    assert len(prev["plan_lines"]) == 3
    assert "Step 08" in prev["plan_lines"][0] and "Step 13 depends on Step 08" in prev["plan_lines"][0]
    assert "Step 13" in prev["plan_lines"][1]
    assert "Return to Step 18" in prev["plan_lines"][2]
    # Preview must be read-only (does NOT persist workflow_sync_queue.json yet!)
    assert not (pd / "workflow_sync_queue.json").exists()

