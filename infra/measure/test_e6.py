"""E6: cost of a session, of a generation and of serving 1000 lights a month (D-050)."""

from __future__ import annotations

import pytest
from e6 import generation_cost, node_hours, runs_of, serving_month, session_cost

PRICES = {"eks_control_plane_hour": 0.10, "classic_lb_hour": 0.025,
          "pools": {"system": {"hour": 0.08, "vcpu": 2}, "batch": {"hour": 0.16, "vcpu": 8},
                    "serving": {"hour": 0.085, "vcpu": 2}}}  # fmt: skip
T0 = 1_800_000_000  # epoch seconds of the first sample


def _series(points: list[tuple[int, int]]) -> list[dict]:
    return [{"metric": {}, "values": [[T0 + t, str(n)] for t, n in points]}]


METRICS = {
    "window": {"start": "2027-01-15T08:00:00+00:00", "end": "2027-01-15T10:00:00+00:00"},
    "pools": {"system": {"node_hours": 6.0}, "batch": {"node_hours": 1.5},
              "serving": {"node_hours": 0.0}},
    "queries": {
        "system_nodes": {"series": _series([(0, 3), (7200, 3)])},
        "batch_nodes": {"series": _series([(0, 0), (1800, 4), (3600, 4), (5400, 0)])},
        "serving_nodes": {"series": []},
    },
}  # fmt: skip


def test_node_hours_by_the_trapezoid_rule_inside_a_window() -> None:
    values = METRICS["queries"]["batch_nodes"]["series"][0]["values"]
    assert node_hours(values) == pytest.approx(4.0)  # 0.5 h ramp, 0.5 h at 4, 0.5 h ramp down
    assert node_hours(values, T0 + 1800, T0 + 3600) == pytest.approx(2.0)
    assert node_hours(values, T0 + 900, T0 + 1800) == pytest.approx(0.75)
    assert node_hours([], T0, T0 + 10) == 0


def test_session_cost_from_node_hours_and_hours_of_cluster() -> None:
    cost = session_cost(METRICS, PRICES)
    assert cost == pytest.approx({"system": 0.48, "batch": 0.24, "serving": 0.0,
                                  "control_plane": 0.20, "total": 0.92})  # fmt: skip


def test_generation_cost_inside_its_workflow_window() -> None:
    generation = {"started": "2027-01-15T08:30:00Z", "finished": "2027-01-15T09:00:00Z",
                  "steps": [{"step": "plan-collect(0)", "outputs": {"count": "64"}},
                            {"step": "plan-exam(0)", "outputs": {"count": "48"}},
                            {"step": "collect", "outputs": {}}]}  # fmt: skip
    assert runs_of(generation) == 112
    cost = generation_cost(METRICS, generation, PRICES)
    # half an hour (T0 is 08:00Z): 3 system nodes, 4 batch nodes, the control plane
    assert cost == pytest.approx({"hours": 0.5, "system": 0.12, "batch": 0.32, "serving": 0.0,
                                  "control_plane": 0.05, "total": 0.49, "runs": 112,
                                  "per_1000_runs": 0.49 / 112 * 1000})  # fmt: skip


def test_serving_1000_lights_for_a_month() -> None:
    """Replicas that held 1000 lights in E2 (250m CPU each) packed on 2-vCPU nodes with half a
    vCPU kept for the system, 730 hours, plus the control plane."""
    got = serving_month(replicas=7, prices=PRICES, cpu_request=0.25)
    assert got["nodes"] == 2  # 7 x 0.25 = 1.75 vCPU > 1.5 usable per node
    assert got["month"] == pytest.approx((2 * 0.085 + 0.10) * 730)
