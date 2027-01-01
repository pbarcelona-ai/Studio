"""The units Studio shows lengths in (units.py) and its route (units_routes.py)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import units  # noqa: E402


@pytest.fixture(autouse=True)
def _own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_PATHS_FILE", str(tmp_path / "paths.json"))


def test_metric_is_the_default_and_the_choice_is_kept():
    assert units.choice() == "metric"
    assert units.set_choice("Imperial") == "imperial"
    assert units.choice() == "imperial"
    with pytest.raises(ValueError, match="metric or imperial"):
        units.set_choice("cubits")
    assert units.choice() == "imperial"


@pytest.mark.parametrize("m, metric, imperial", [(2.45, "2.45 m", "8 ft 0.5 in"), (0.3048, "0.3 m", "1 ft"), (0.1524, "0.15 m", "6 in"),
                                                 (1.8, "1.8 m", "5 ft 10.9 in"), (3.6576, "3.66 m", "12 ft"), (0.0, "0 m", "0 in"),
                                                 (0.30479, "0.3 m", "1 ft")])
def test_a_length_is_written_in_either_units(m, metric, imperial):
    assert units.length(m, "metric") == metric
    assert units.length(m, "imperial") == imperial


def test_messages_follow_the_choice(tmp_path):
    import set3d
    units.set_choice("imperial")
    with pytest.raises(ValueError, match=r"the room is 16 ft 4\.9 in wide and 13 ft 1\.5 in deep"):
        set3d.save(tmp_path, "ROOM", {"room": {"w": "5 m", "d": "4 m", "h": "2.6 m"},
                                      "items": [{"name": "bed", "from_left": "4.5 m", "from_back": "0", "size": {"w": "2 m", "d": "2 m", "h": "0.5 m"}}]})


def test_the_route_reads_and_sets_the_choice():
    from studio_app import units_routes
    from studio_app.api import Request
    from studio_app.common import PlanError
    assert units_routes._units(Request(body={}))["units"] == "metric"
    assert units_routes._units(Request(body={"units": "imperial"}))["units"] == "imperial"
    assert units_routes._units(Request(body={}))["units"] == "imperial"
    with pytest.raises(PlanError):
        units_routes._units(Request(body={"units": "furlongs"}))
