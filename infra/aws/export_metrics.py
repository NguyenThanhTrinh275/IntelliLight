"""Step 1 of make aws-down (D-028): copy the Prometheus series of the session to reports/ and to
the lake before the cluster, and the EBS volume of Prometheus with it, goes.

    uv run python infra/aws/export_metrics.py --context intellilight-eks --since <ISO time> \
        --summary experiments/m10_aws/dbp/session.json                       (make export-metrics)

Reaches Prometheus through kubectl port-forward. Writes reports/sessions/<start>/metrics.json
and the same file under reports/sessions/ of the lake (LakeLayout.session_metrics); --summary
gets the pool summary only (nodes at most, first node up, back to zero, node-hours).
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from intellilight_core.storage import LakeLayout, lake_root_from_env, write_bytes

PROMETHEUS = ("observability", "svc/kube-prometheus-stack-prometheus", 9090)
POOLS = ("system", "batch", "serving")

# architecture: Nguồn số liệu
NODES = 'count(kube_node_labels{{label_eks_amazonaws_com_nodegroup="{}"}}) or vector(0)'
QUERIES = {
    **{f"{pool}_nodes": NODES.format(pool) for pool in POOLS},
    "running_pods_by_step": (
        'count by (label_step) (kube_pod_labels{namespace="jobs",label_step!=""}'
        " * on (namespace, pod) group_left()"
        ' (kube_pod_status_phase{namespace="jobs",phase="Running"} == 1))'
    ),
    "pending_pods": 'sum(kube_pod_status_phase{namespace="jobs",phase="Pending"})',
    "act_latency_p95": (
        "histogram_quantile(0.95, sum(rate(act_latency_seconds_bucket[1m])) by (le))"
    ),
}

Fetch = Callable[[str], dict]


def fetch_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as response:
        return json.load(response)


def query_range(base: str, query: str, start: datetime, end: datetime, step_s: int,
                fetch: Fetch = fetch_json) -> list[dict]:  # fmt: skip
    params = urllib.parse.urlencode({"query": query, "start": start.timestamp(),
                                     "end": end.timestamp(), "step": step_s})  # fmt: skip
    answer = fetch(f"{base}/api/v1/query_range?{params}")
    if answer.get("status") != "success":
        raise RuntimeError(f"Prometheus refused {query!r}: {answer.get('error')}")
    return answer["data"]["result"]


def _at(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat()


def summarise_pool(values: list[list]) -> dict:
    """Most nodes, the first sample with a node, the first empty sample after the last node,
    and node-hours by the trapezoid rule."""
    points = [(float(t), float(n)) for t, n in values]
    up = [t for t, n in points if n > 0]
    back = None
    if up and points[-1][1] == 0:
        back = _at(next(t for t, n in points if t > up[-1] and n == 0))
    pairs = zip(points, points[1:], strict=False)
    hours = sum((n0 + n1) / 2 * (t1 - t0) / 3600 for (t0, n0), (t1, n1) in pairs)
    return {
        "max_nodes": int(max((n for _, n in points), default=0)),
        "first_up": _at(up[0]) if up else None,
        "back_to_zero": back,
        "node_hours": hours,
    }


def export(
    base: str, start: datetime, end: datetime, step_s: int, fetch: Fetch = fetch_json
) -> dict:
    queries = {name: {"query": q, "series": query_range(base, q, start, end, step_s, fetch)}
               for name, q in QUERIES.items()}  # fmt: skip
    pools = {}
    for pool in POOLS:
        series = queries[f"{pool}_nodes"]["series"]
        pools[pool] = summarise_pool(series[0]["values"] if series else [])
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat(), "step_s": step_s},
        "pools": pools,
        "queries": queries,
    }


def save(result: dict, reports: Path, lake: LakeLayout) -> dict:
    start = datetime.fromisoformat(result["window"]["start"])
    body = json.dumps(result, indent=1).encode()
    remote = lake.session_metrics(start)
    local = reports / "sessions" / remote.rsplit("/", 2)[-2] / "metrics.json"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(body)
    write_bytes(remote, body)
    return {"local": local, "lake": remote}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _port_forward(context: str) -> tuple[subprocess.Popen, str]:
    namespace, target, port = PROMETHEUS
    local = _free_port()
    proc = subprocess.Popen(["kubectl", "--context", context, "-n", namespace, "port-forward",
                             target, f"{local}:{port}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # fmt: skip
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", local)) == 0:
                return proc, f"http://127.0.0.1:{local}"
        time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("Prometheus port-forward did not open")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", required=True)
    parser.add_argument("--since", type=datetime.fromisoformat,
                        help="start of the session (default: 6 hours ago)")  # fmt: skip
    parser.add_argument("--step", type=int, default=15, help="seconds between samples")
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--summary", type=Path, help="write the pool summary here too")
    args = parser.parse_args(argv)
    end = datetime.now(UTC).replace(microsecond=0)
    start = args.since or end - timedelta(hours=6)
    if start.utcoffset() is None:
        start = start.replace(tzinfo=UTC)
    proc, base = _port_forward(args.context)
    try:
        result = export(base, start, end, args.step)
    finally:
        proc.terminate()
    paths = save(result, args.reports, lake_root_from_env())
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        # the path inside the lake only: the bucket name carries the account id
        in_lake = paths["lake"].split("/", 3)[3]
        body = {"window": result["window"], "pools": result["pools"], "lake_path": in_lake}
        args.summary.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["pools"], indent=2))
    print(f"wrote {paths['local']} and {paths['lake']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
