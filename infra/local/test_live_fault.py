"""Reading the Live events of a Policy Service outage back (milestone 9, E5(a))."""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "live_fault", Path(__file__).with_name("live_fault.py")
)
live_fault = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_fault)  # type: ignore[union-attr]

T0 = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)


def _at(seconds: float) -> str:
    return (T0 + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def _link(tls_id: str, state: str, s: float, sim: int) -> dict:
    return {"event": "link", "tls_id": tls_id, "state": state, "at": _at(s), "sim_time": sim}


def _program(tls_id: str, program: str, s: float, sim: int) -> dict:
    return {"event": "program", "tls_id": tls_id, "program": program, "at": _at(s),
            "sim_time": sim}  # fmt: skip


# the round started before the log stream: its start event is not among them
EVENTS = [
    _link("A", "fallback", 4.0, 1016), _link("B", "fallback", 5.5, 1022),
    _program("A", "native", 9.0, 1036), _program("B", "native", 12.0, 1048),
    _link("A", "cloud", 135.0, 1540), _program("A", "rl", 138.0, 1552),
    _link("B", "cloud", 141.0, 1564), _program("B", "rl", 150.0, 1600),
]  # fmt: skip


def test_outage_timeline() -> None:
    result = live_fault.analyse(EVENTS, 3, down_at=T0, ready_at=T0 + timedelta(seconds=125))
    assert result["lights"] == 3
    assert result["fallback_lights"] == ["A", "B"]  # C asked nothing during the outage
    assert result["to_first_fallback_s"] == 4.0 and result["to_all_fallback_s"] == 5.5
    assert result["native_lights"] == ["A", "B"]
    assert result["to_all_cloud_s"] == 16.0 and result["to_all_rl_s"] == 25.0
    assert result["recovered"] is True


def test_a_light_that_never_comes_back_fails() -> None:
    result = live_fault.analyse(EVENTS[:-2], 3, T0, T0 + timedelta(seconds=125))
    assert result["recovered"] is False and result["to_all_cloud_s"] is None


def test_events_before_the_outage_do_not_count() -> None:
    early = [_link("C", "fallback", -50.0, 600), _link("C", "cloud", -30.0, 680)]
    result = live_fault.analyse(early + EVENTS, 3, T0, T0 + timedelta(seconds=125))
    assert result["fallback_lights"] == ["A", "B"]


def test_all_lights_on_cloud() -> None:
    status = {"event": "status", "cloud": 48, "fallback": 0, "on_rl": 48}
    assert live_fault.settled(status, 48)
    assert not live_fault.settled({**status, "on_rl": 47}, 48)
    assert not live_fault.settled({**status, "cloud": 47, "fallback": 1}, 48)


def test_report_says_whether_done() -> None:
    meta = {"down_s": 120, "speed": 4, "image": "abc"}
    result = live_fault.analyse(EVENTS, 3, T0, T0 + timedelta(seconds=125))
    assert "**Chưa đạt.**" in live_fault.render_report("dbp", result, meta)  # C never fell back
    text = live_fault.render_report(
        "dbp", live_fault.analyse(EVENTS, 2, T0, T0 + timedelta(seconds=125)), meta
    )
    assert "**Đạt.**" in text and "| A |" in text
