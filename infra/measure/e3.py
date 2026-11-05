"""E3: Spark etl with 1, 2, 4, 8 executors on 10 %, 50 %, 100 % of the runs (D-050).

    python infra/measure/e3.py --context intellilight-eks --generation 0 \
        --executors 1 2 4 8 --shares 0.1 0.5 1 --results experiments/m13_aws/dbp/results.csv

Each run is the etl SparkApplication of the deployed WorkflowTemplate `generation` with another
executor count and --bench-share: the first share of the generation's collection runs, written
under bench/e3/ so gold/ never changes. It reports the seconds of the job body (from the driver's
log) and of the whole application (submission to termination, JVM and executor start included).
The first run warms the nodes and the image and is not counted (rules 2 and 4).
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

from common import Kube, append_results, result_rows, seconds_between, template_manifest

DONE = {"COMPLETED", "FAILED", "SUBMISSION_FAILED", "UNKNOWN"}


def schedule(
    executors: list[int], shares: list[float], repeats: int
) -> list[tuple[int, float, int]]:
    widest = sorted(set(executors), reverse=True)
    steps = [(widest[0], max(shares), 0)]
    for share in sorted(set(shares)):
        steps += [(n, share, r) for n in widest for r in range(1, repeats + 1)]
    return steps


def bench_app(app: dict, executors: int, share: float) -> dict:
    bench = copy.deepcopy(app)
    bench["spec"]["executor"]["instances"] = executors
    bench["spec"]["arguments"] += ["--source", "sim", "--bench-share", str(share)]
    name = app["metadata"]["generateName"]
    bench["metadata"]["generateName"] = f"e3-{name}x{executors}-s{round(100 * share)}-"
    for part in (bench["metadata"], bench["spec"]["driver"], bench["spec"]["executor"]):
        part["labels"]["step"] = "e3"
    return bench


def bench_line(log: str) -> dict:
    for line in reversed(log.splitlines()):
        line = line.strip()
        if line.startswith("{") and '"bench"' in line:
            return json.loads(line)
    raise ValueError("no bench line in the driver log")


def run_app(kube: Kube, namespace: str, app: dict, poll_s: float) -> tuple[dict, dict]:
    name = kube.create(app).split("/")[-1]
    while True:
        status = kube.json("-n", namespace, "get", "sparkapplication", name).get("status", {})
        if status.get("applicationState", {}).get("state") in DONE:
            break
        time.sleep(poll_s)
    state = status["applicationState"]["state"]
    driver = status.get("driverInfo", {}).get("podName")
    log = kube.run("-n", namespace, "logs", driver) if driver else ""
    kube.run("-n", namespace, "delete", "sparkapplication", name, "--wait=false")
    if state != "COMPLETED":
        print("\n".join(log.splitlines()[-60:]), file=sys.stderr)  # the driver is gone after delete
        raise RuntimeError(f"{name} ended {state}: {status.get('applicationState')}")
    return status, bench_line(log)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--context", required=True)
    parser.add_argument("--namespace", default="jobs")
    parser.add_argument("--generation", type=int, default=0)
    parser.add_argument("--executors", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--shares", type=float, nargs="+", default=[0.1, 0.5, 1.0])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--poll", type=float, default=5.0)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)

    kube = Kube(args.context)
    params = {"workflow.parameters.generation": str(args.generation),
              "inputs.parameters.job": "etl"}  # fmt: skip
    app = template_manifest(kube.workflow_template("generation", args.namespace), "spark", params)
    tag = kube.image_tag(args.namespace)
    for executors, share, repeat in schedule(args.executors, args.shares, args.repeats):
        print(f"executors={executors} share={share} repeat={repeat}", flush=True)
        status, line = run_app(kube, args.namespace, bench_app(app, executors, share), args.poll)
        job_s = seconds_between(status.get("lastSubmissionAttemptTime"),
                                status.get("terminationTime"))  # fmt: skip
        print(f"  body {line['seconds']:.0f} s, application {job_s} s, {line['runs']} runs")
        if repeat == 0:
            continue
        metrics = {"seconds": line["seconds"], "app_seconds": job_s, "runs": line["runs"]}
        append_results(args.results, result_rows(
            "E3", {"executors": executors, "share": share}, repeat, metrics, tag))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
