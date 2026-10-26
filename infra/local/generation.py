"""Submit a WorkflowTemplate of the intellilight chart and wait for it, with kubectl only.

    python infra/local/generation.py --context kind-intellilight generation \
        -p generation=1 -p map=dbp -p collect-runs=12 --summary experiments/m8_kind/dbp/g1.json
    python infra/local/generation.py --context kind-intellilight rollback \
        -p version=v1 -p reason="v2 stalls the morning peak"

Prints each step as it changes phase, then the duration of every step (architecture: Nguồn số
liệu, time per step from Argo), and writes them to --summary. Exits non-zero unless the workflow
succeeds.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

DONE = {"Succeeded", "Failed", "Error"}


def parse_params(items: list[str]) -> dict[str, str]:
    params = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name:
            raise ValueError(f"parameters are name=value, got {item!r}")
        params[name] = value
    return params


def workflow_manifest(template: str, params: dict[str, str], namespace: str) -> dict:
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Workflow",
        "metadata": {
            "generateName": f"{template}-",
            "namespace": namespace,
            "labels": {"app.kubernetes.io/part-of": "intellilight"},
        },
        "spec": {
            "workflowTemplateRef": {"name": template},
            "arguments": {"parameters": [{"name": k, "value": v} for k, v in params.items()]},
        },
    }


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def _seconds(start: str | None, end: str | None) -> float | None:
    a, b = _time(start), _time(end)
    return None if a is None or b is None else (b - a).total_seconds()


def step_rows(workflow: dict) -> list[dict]:
    """Pod nodes (containers, and the pods that create and watch Jobs and SparkApplications)."""
    rows = []
    for node in workflow.get("status", {}).get("nodes", {}).values():
        if node.get("type") != "Pod":
            continue
        outputs = node.get("outputs", {}).get("parameters", [])
        rows.append({
            "step": node["displayName"],
            "template": node.get("templateName"),
            "phase": node["phase"],
            "started": node.get("startedAt"),
            "seconds": _seconds(node.get("startedAt"), node.get("finishedAt")),
            "outputs": {p["name"]: p.get("value") for p in outputs},
            "message": node.get("message"),
        })  # fmt: skip
    return sorted(rows, key=lambda r: r["started"] or "~")


def summary(workflow: dict) -> dict:
    status = workflow.get("status", {})
    return {
        "workflow": workflow["metadata"]["name"],
        "phase": status.get("phase"),
        "started": status.get("startedAt"),
        "finished": status.get("finishedAt"),
        "seconds": _seconds(status.get("startedAt"), status.get("finishedAt")),
        "message": status.get("message"),
        "steps": step_rows(workflow),
    }


def _kubectl(context: str, *args: str, stdin: str | None = None) -> str:
    result = subprocess.run(["kubectl", "--context", context, *args], input=stdin,
                            capture_output=True, text=True, check=True)  # fmt: skip
    return result.stdout


def _table(rows: list[dict]) -> str:
    lines = [f"{'step':<28} {'phase':<10} {'seconds':>8}"]
    for r in rows:
        seconds = "" if r["seconds"] is None else f"{r['seconds']:.0f}"
        lines.append(f"{r['step']:<28} {r['phase']:<10} {seconds:>8}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("template", help="WorkflowTemplate name: generation or rollback")
    parser.add_argument("-p", "--param", action="append", default=[], help="name=value")
    parser.add_argument("--context", required=True, help="kubectl context, e.g. kind-intellilight")
    parser.add_argument("--namespace", default="jobs")
    parser.add_argument("--timeout", type=float, default=4 * 3600, help="seconds")
    parser.add_argument("--summary", type=Path, help="write the step durations here (JSON)")
    args = parser.parse_args(argv)

    manifest = workflow_manifest(args.template, parse_params(args.param), args.namespace)
    name = _kubectl(args.context, "create", "-f", "-", "-o", "name",
                    stdin=json.dumps(manifest)).strip().split("/")[-1]  # fmt: skip
    print(f"submitted {name}", flush=True)
    seen: dict[str, str] = {}
    deadline = time.monotonic() + args.timeout
    while True:
        workflow = json.loads(_kubectl(args.context, "-n", args.namespace, "get",
                                       "workflows.argoproj.io", name, "-o", "json"))  # fmt: skip
        for row in step_rows(workflow):
            if seen.get(row["step"]) != row["phase"]:
                seen[row["step"]] = row["phase"]
                print(f"  {row['step']}: {row['phase']}", flush=True)
        phase = workflow.get("status", {}).get("phase")
        if phase in DONE:
            break
        if time.monotonic() > deadline:
            print(f"{name} still {phase} after {args.timeout:.0f} s", file=sys.stderr)
            return 2
        time.sleep(5)

    result = summary(workflow)
    print(_table(result["steps"]))
    total = "" if result["seconds"] is None else f" in {result['seconds']:.0f} s"
    print(f"{name}: {result['phase']}{total}" + (f" ({result['message']})"
                                                if result["message"] else ""))  # fmt: skip
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["phase"] == "Succeeded" else 1


if __name__ == "__main__":
    sys.exit(main())
