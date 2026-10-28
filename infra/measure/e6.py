"""E6: what the cloud costs (architecture: Thí nghiệm và cách đo, Ngân sách; D-050).

    python infra/measure/e6.py --metrics reports/sessions/*/metrics.json \
        --generations experiments/m13_aws/dbp/g*.json --replicas-1000 3 \
        --results experiments/m13_aws/dbp/results.csv [--cost-explorer 2026-10-30 2026-11-02]

Node-hours per pool come from the Prometheus series of each session (make export-metrics), times
the prices of prices.json, plus the EKS control plane for the hours of the window. A generation
costs the node-hours inside its workflow window; per 1000 runs divides that by its planned runs.
Serving 1000 lights a month packs the replicas E2 needed for 1000 lights on serving nodes.
--cost-explorer reads the bill by tag project=intellilight (read-only; it lags about a day).
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from common import append_results, parse_time, result_rows

HERE = Path(__file__).parent
POOLS = ("system", "batch", "serving")
HOURS_A_MONTH = 730


def node_hours(values: list[list], start: float | None = None, end: float | None = None) -> float:
    """Integral of a node-count series in hours by the trapezoid rule, clipped to [start, end]."""
    points = [(float(t), float(n)) for t, n in values]
    total = 0.0
    for (t0, n0), (t1, n1) in zip(points, points[1:], strict=False):
        a, b = max(t0, start if start is not None else t0), min(t1, end if end is not None else t1)
        if b <= a:
            continue
        slope = (n1 - n0) / (t1 - t0)
        na, nb = n0 + slope * (a - t0), n0 + slope * (b - t0)
        total += (na + nb) / 2 * (b - a) / 3600
    return total


def _hours(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 3600


def session_cost(metrics: dict, prices: dict) -> dict[str, float]:
    window = metrics["window"]
    hours = _hours(datetime.fromisoformat(window["start"]), datetime.fromisoformat(window["end"]))
    cost = {p: metrics["pools"][p]["node_hours"] * prices["pools"][p]["hour"] for p in POOLS}
    cost["control_plane"] = hours * prices["eks_control_plane_hour"]
    cost["total"] = sum(cost.values())
    return cost


def runs_of(generation: dict) -> int:
    """Runs the generation planned: the counts of its plan steps (collection and exam)."""
    return sum(int(s["outputs"]["count"]) for s in generation["steps"]
               if s["step"].startswith("plan") and "count" in s.get("outputs", {}))  # fmt: skip


def generation_cost(metrics: dict, generation: dict, prices: dict) -> dict[str, float]:
    start, end = parse_time(generation["started"]), parse_time(generation["finished"])
    if start is None or end is None:
        raise ValueError(f"workflow {generation.get('workflow')} has no start or end")
    cost: dict[str, float] = {"hours": _hours(start, end)}
    for pool in POOLS:
        series = metrics["queries"][f"{pool}_nodes"]["series"]
        values = series[0]["values"] if series else []
        cost[pool] = node_hours(values, start.timestamp(), end.timestamp()) * \
            prices["pools"][pool]["hour"]  # fmt: skip
    cost["control_plane"] = cost["hours"] * prices["eks_control_plane_hour"]
    cost["total"] = sum(cost[p] for p in (*POOLS, "control_plane"))
    cost["runs"] = runs_of(generation)
    cost["per_1000_runs"] = cost["total"] / cost["runs"] * 1000 if cost["runs"] else 0.0
    return cost


def serving_month(
    replicas: int, prices: dict, cpu_request: float = 0.25, reserved_vcpu: float = 0.5
) -> dict[str, float]:
    serving = prices["pools"]["serving"]
    usable = serving["vcpu"] - reserved_vcpu
    nodes = max(1, math.ceil(replicas * cpu_request / usable))
    month = (nodes * serving["hour"] + prices["eks_control_plane_hour"]) * HOURS_A_MONTH
    return {"replicas": replicas, "nodes": nodes, "month": month}


def cost_explorer(start: str, end: str) -> float:
    """Unblended cost tagged project=intellilight between two dates (end exclusive)."""
    out = subprocess.run(["aws", "ce", "get-cost-and-usage", "--time-period",
                          f"Start={start},End={end}", "--granularity", "DAILY",
                          "--metrics", "UnblendedCost", "--filter",
                          json.dumps({"Tags": {"Key": "project", "Values": ["intellilight"]}})],
                         check=True, capture_output=True, text=True).stdout  # fmt: skip
    days = json.loads(out)["ResultsByTime"]
    return sum(float(d["Total"]["UnblendedCost"]["Amount"]) for d in days)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--metrics", type=Path, nargs="+", required=True)
    parser.add_argument("--generations", type=Path, nargs="*", default=[])
    parser.add_argument("--replicas-1000", type=int, help="replicas E2 needed for 1000 lights")
    parser.add_argument("--prices", type=Path, default=HERE / "prices.json")
    parser.add_argument("--cost-explorer", nargs=2, metavar=("START", "END"))
    parser.add_argument("--image-tag", default="")
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)
    prices = json.loads(args.prices.read_text())
    sessions = [json.loads(p.read_text()) for p in args.metrics]
    rows = []
    for i, metrics in enumerate(sessions, 1):
        cost = session_cost(metrics, prices)
        rows += result_rows("E6", {"scope": "session", "start": metrics["window"]["start"]}, i,
                            cost, args.image_tag)  # fmt: skip
        print(f"session {metrics['window']['start']}: ${cost['total']:.2f}")
    for path in args.generations:
        generation = json.loads(path.read_text())
        window = parse_time(generation["started"])
        metrics = next((m for m in sessions if parse_time(m["window"]["start"]) <= window
                        <= parse_time(m["window"]["end"])), None)  # fmt: skip
        if metrics is None:
            print(f"{path.name}: no session covers it", file=sys.stderr)
            continue
        cost = generation_cost(metrics, generation, prices)
        rows += result_rows("E6", {"scope": "generation", "workflow": generation["workflow"]}, 1,
                            cost, args.image_tag)  # fmt: skip
        print(f"{path.name}: ${cost['total']:.3f}, ${cost['per_1000_runs']:.2f} per 1000 runs")
    if args.replicas_1000:
        month = serving_month(args.replicas_1000, prices)
        rows += result_rows("E6", {"scope": "serving_1000_lights"}, 1, month, args.image_tag)
        print(f"serving 1000 lights: {month['nodes']} nodes, ${month['month']:.0f} a month")
    if args.cost_explorer:
        billed = cost_explorer(*args.cost_explorer)
        rows += result_rows("E6", {"scope": "bill", "from": args.cost_explorer[0],
                                   "to": args.cost_explorer[1]}, 1, {"billed": billed},
                            args.image_tag)  # fmt: skip
        print(f"Cost Explorer: ${billed:.2f}")
    append_results(args.results, rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
