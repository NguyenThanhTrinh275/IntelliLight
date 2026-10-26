"""The milestone 10 report: one generation on EKS, the batch pool up and back to 0, nothing left."""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m10_report", Path(__file__).with_name("report.py"))
report = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = report
_SPEC.loader.exec_module(report)


def _step(step: str, template: str, seconds: float, count: str | None = None) -> dict:
    return {"step": step, "template": template, "phase": "Succeeded", "seconds": seconds,
            "outputs": {"count": count} if count else {}, "message": None}  # fmt: skip


GENERATION = {
    "workflow": "generation-abcde", "phase": "Succeeded", "seconds": 812.0,
    "started": "2026-10-27T08:10:00Z", "finished": "2026-10-27T08:23:32Z",
    "steps": [
        _step("static(0)", "static", 20.0),
        _step("plan-collect(0)", "plan", 15.0, "16"),
        _step("collect", "simulate", 540.0),
        _step("etl", "spark", 210.0),
    ],
}  # fmt: skip
SESSION = {
    "window": {"start": "2026-10-27T07:40:00+00:00", "end": "2026-10-27T08:45:00+00:00"},
    "pools": {
        "system": {"max_nodes": 3, "first_up": "2026-10-27T07:52:00+00:00", "back_to_zero": None,
                   "node_hours": 2.6},
        "batch": {"max_nodes": 2, "first_up": "2026-10-27T08:12:10+00:00",
                  "back_to_zero": "2026-10-27T08:29:40+00:00", "node_hours": 0.41},
        "serving": {"max_nodes": 0, "first_up": None, "back_to_zero": None, "node_hours": 0.0},
    },
}  # fmt: skip
LEFTOVERS = {"cluster": "intellilight", "clean": True, "leftovers": []}
TIMINGS = {"aws-up": 1260.0, "aws-down": 905.0}
META = {"map": "dbp", "image": "abc1234", "date": "27/10/2026"}


def _render(**changes) -> str:
    parts = {"generation": GENERATION, "session": SESSION, "leftovers": LEFTOVERS,
             "timings": TIMINGS} | changes  # fmt: skip
    return report.render(META, **parts)


def test_done_when_every_condition_holds() -> None:
    text = _render()
    assert "**Đạt.**" in text
    assert "| collect | 540 |" in text and "| etl | 210 |" in text
    assert "16 run" in text
    assert "2 node" in text and "08:29:40" in text
    assert "0,41" in text  # node-hours of batch


def test_each_failed_condition_is_named() -> None:
    failed = copy.deepcopy(GENERATION) | {"phase": "Failed"}
    assert "workflow `generation-abcde` Failed" in _render(generation=failed)

    stuck = copy.deepcopy(SESSION)
    stuck["pools"]["batch"]["back_to_zero"] = None
    assert "pool `batch` chưa về 0" in _render(session=stuck)

    never = copy.deepcopy(SESSION)
    never["pools"]["batch"] |= {"max_nodes": 0, "first_up": None, "back_to_zero": None}
    assert "pool `batch` không tăng node" in _render(session=never)

    volume = {"kind": "Volume EBS", "resource": "vol-1", "detail": "10 GiB"}
    dirty = {"cluster": "intellilight", "clean": False, "leftovers": [volume]}
    text = _render(leftovers=dirty)
    assert "**Chưa đạt.**" in text and "vol-1" in text

    fewer = copy.deepcopy(GENERATION)
    fewer["steps"][1]["outputs"]["count"] = "12"
    assert "12 run thay vì 16" in _render(generation=fewer)


def test_missing_parts_fail_instead_of_passing() -> None:
    text = _render(leftovers=None, session=None)
    assert "**Chưa đạt.**" in text
    assert "chưa kiểm tài nguyên sót" in text and "chưa xuất số liệu" in text
