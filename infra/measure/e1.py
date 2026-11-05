"""E1, E4 and E5b on one cluster (architecture: Thí nghiệm và cách đo, Ba buổi đo; D-050).

    python infra/measure/e1.py --context intellilight-eks --runs 64 \
        --levels 32 16 8 4 2 1 --single 2 1 --kill 16 --wait-zero 1800 \
        --digest-cmd "infra/aws/with-lake.sh uv run python infra/measure/digests.py \
            --generation 0 --runs 64" --results experiments/m13_aws/dbp/results.csv

The collection runs of generation g must be planned already (make aws-gen G=0 COLLECT_RUNS=64
plans and runs them once). Each repeat creates the collection Job of the WorkflowTemplate
`generation` with another parallelism and reruns all the runs; reruns rewrite the same run
directories with the same data (invariant 8, D-027), so the bench never changes the lake.

- E4: the first repeat runs at the widest level; with --wait-zero it waits for the batch pool to
  reach 0 nodes first, and measures the seconds from the last repeat to 0 nodes again. It reports
  the seconds to the first running pod and to full parallelism, and the most nodes.
- E1: seconds of the Job (startTime to completionTime) for each level, after the cold repeat.
- E5b: at --kill, one extra repeat terminates the node of a running worker once a quarter of the
  runs succeeded; it reports the extra seconds over the median of the level, the runs that
  succeeded, and how many runs kept identical data (digests before and after the repeat).
"""

from __future__ import annotations

import argparse
import copy
import json
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from common import Kube, append_results, result_rows, seconds_between, template_manifest
from digests import same_runs


@dataclass(frozen=True)
class Step:
    workers: int
    repeat: int
    kind: str  # cold (E4), e1, kill (E5b)


@dataclass(frozen=True)
class Sample:
    seconds: float
    running: int
    succeeded: int
    nodes: int


def schedule(levels: list[int], repeats: int, single: list[int], kill: int | None) -> list[Step]:
    order = sorted(set(levels), reverse=True)
    if kill is not None and kill not in order:
        raise ValueError(f"the kill level {kill} is not one of the levels {order}")
    steps = [Step(order[0], 0, "cold")]
    for n in order:
        if n == kill:
            steps.append(Step(n, 1, "kill"))
        steps += [Step(n, r, "e1") for r in range(1, (1 if n in single else repeats) + 1)]
    return steps


def bench_job(job: dict, workers: int) -> dict:
    bench = copy.deepcopy(job)
    bench["spec"]["parallelism"] = workers
    bench["metadata"]["generateName"] = f"e1-{job['metadata']['generateName']}w{workers}-"
    bench["metadata"]["labels"]["step"] = "e1"
    bench["spec"]["template"]["metadata"]["labels"]["step"] = "e1"
    return bench


def track_metrics(samples: list[Sample], workers: int, runs: int) -> dict[str, float | None]:
    full = min(workers, runs)
    first = next((s.seconds for s in samples if s.running > 0), None)
    widest = next((s.seconds for s in samples if s.running >= full), None)
    return {"first_pod_running_s": first, "full_parallelism_s": widest,
            "max_running": max(s.running for s in samples),
            "max_nodes": max(s.nodes for s in samples)}  # fmt: skip


def e5b_metrics(
    seconds: float, level_seconds: list[float], succeeded: int, runs: int, same: int
) -> dict[str, float | int]:
    return {"seconds": seconds, "extra_seconds": seconds - statistics.median(level_seconds),
            "succeeded": succeeded, "runs": runs, "same_data_runs": same}  # fmt: skip


def instance_id(provider_id: str) -> str | None:
    """EC2 instance of an EKS node, from aws:///<zone>/<instance>."""
    if not provider_id.startswith("aws://"):
        return None
    return provider_id.rsplit("/", 1)[-1] or None


def kind_container(provider_id: str) -> str | None:
    """Docker container of a kind node, from kind://docker/<cluster>/<node>."""
    if not provider_id.startswith("kind://"):
        return None
    return provider_id.rsplit("/", 1)[-1] or None


def kill_node(kube: Kube, node: str) -> None:
    """Terminate the node's machine (EKS), as a Spot reclaim would, and drop the Node object so
    its pods are failed at once; the Cluster Autoscaler brings a new node. kind has no autoscaler,
    so there the node's container restarts and its kubelet registers the node again."""
    provider = kube.json("get", "node", node)["spec"].get("providerID", "")
    machine = instance_id(provider)
    if machine:
        region = provider.split("/")[3][:-1]  # aws:///us-east-1a/i-... -> us-east-1
        subprocess.run(["aws", "ec2", "terminate-instances", "--region", region,
                        "--instance-ids", machine], check=True, capture_output=True)  # fmt: skip
    kube.run("delete", "node", node, "--wait=false")
    container = kind_container(provider)
    if container:
        subprocess.run(["docker", "restart", container], check=True, capture_output=True)


@dataclass
class Repeat:
    seconds: float
    succeeded: int
    samples: list[Sample]
    killed: str | None


def run_repeat(
    kube: Kube,
    namespace: str,
    job: dict,
    runs: int,
    selector: dict[str, str] | None,
    poll_s: float,
    kill: bool,
    clock: Callable[[], float] = time.monotonic,
) -> Repeat:
    name = kube.create(job).split("/")[-1]
    start, samples, killed = clock(), [], None
    while True:
        status = kube.json("-n", namespace, "get", "job", name).get("status", {})
        pods = kube.json("-n", namespace, "get", "pods", "-l", f"job-name={name}")["items"]
        running = [p for p in pods if p.get("status", {}).get("phase") == "Running"]
        succeeded = status.get("succeeded", 0)
        samples.append(Sample(clock() - start, len(running), succeeded, kube.node_count(selector)))
        if kill and killed is None and succeeded >= runs // 4 and running:
            killed = running[0]["spec"]["nodeName"]
            print(f"  killing node {killed}", flush=True)
            kill_node(kube, killed)
        if any(c["type"] == "Failed" and c["status"] == "True"
               for c in status.get("conditions", [])):  # fmt: skip
            raise RuntimeError(f"job {name} failed: {status}")
        if succeeded >= runs and status.get("completionTime"):
            break
        time.sleep(poll_s)
    kube.run("-n", namespace, "delete", "job", name, "--wait=false")
    seconds = seconds_between(status.get("startTime"), status.get("completionTime"))
    return Repeat(float(seconds or samples[-1].seconds), succeeded, samples, killed)


def run_digests(command: str) -> dict:
    out = subprocess.run(command, shell=True, check=True, capture_output=True, text=True)
    return json.loads(out.stdout)


def wait_zero(
    kube: Kube, selector: dict[str, str] | None, timeout_s: float, poll_s: float
) -> float:
    start = time.monotonic()
    while kube.node_count(selector) > 0:
        if time.monotonic() - start > timeout_s:
            raise TimeoutError(f"nodes still up after {timeout_s:.0f} s")
        time.sleep(poll_s)
    return time.monotonic() - start


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--context", required=True)
    parser.add_argument("--namespace", default="jobs")
    parser.add_argument("--generation", type=int, default=0)
    parser.add_argument("--runs", type=int, required=True, help="planned collection runs of g")
    parser.add_argument("--levels", type=int, nargs="+", default=[32, 16, 8, 4, 2, 1])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--single", type=int, nargs="*", default=[], help="levels run once")
    parser.add_argument("--kill", type=int, help="level of the E5b repeat")
    parser.add_argument("--digest-cmd", help="prints digests.py JSON; needed with --kill")
    parser.add_argument("--wait-zero", type=float, default=0, help="E4: seconds to wait for 0")
    parser.add_argument("--poll", type=float, default=2.0)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.kill is not None and not args.digest_cmd:
        parser.error("--kill needs --digest-cmd")

    kube = Kube(args.context)
    params = {
        "workflow.parameters.generation": str(args.generation),
        "inputs.parameters.stage": "collect",
        "inputs.parameters.count": str(args.runs),
    }
    job = template_manifest(kube.workflow_template("generation", args.namespace), "simulate",
                            params)  # fmt: skip
    selector = job["spec"]["template"]["spec"].get("nodeSelector")
    tag = kube.image_tag(args.namespace)
    level_seconds: dict[int, list[float]] = {}
    killed: tuple[Repeat, int] | None = None
    if args.wait_zero:  # E4 starts from an empty pool, after the generation that planned g
        print("waiting for the pool to reach 0 nodes", flush=True)
        wait_zero(kube, selector, args.wait_zero, 10)

    for step in schedule(args.levels, args.repeats, args.single, args.kill):
        print(f"{step.kind} workers={step.workers} repeat={step.repeat}", flush=True)
        before = run_digests(args.digest_cmd) if step.kind == "kill" else None
        repeat = run_repeat(kube, args.namespace, bench_job(job, step.workers), args.runs,
                            selector, args.poll, kill=step.kind == "kill")  # fmt: skip
        print(f"  {repeat.seconds:.0f} s", flush=True)
        params = {"workers": step.workers, "runs": args.runs}
        if step.kind == "cold":
            metrics = {"seconds": repeat.seconds,
                       **track_metrics(repeat.samples, step.workers, args.runs)}  # fmt: skip
            append_results(args.results, result_rows("E4", params, 0, metrics, tag))
        elif step.kind == "kill":
            same = same_runs(before or {}, run_digests(args.digest_cmd))
            killed = (repeat, len(same))
        else:
            level_seconds.setdefault(step.workers, []).append(repeat.seconds)
            append_results(args.results, result_rows("E1", params, step.repeat,
                                                     {"seconds": repeat.seconds}, tag))  # fmt: skip

    if killed:
        repeat, same = killed
        metrics = e5b_metrics(repeat.seconds, level_seconds[args.kill], repeat.succeeded,
                              args.runs, same)  # fmt: skip
        append_results(args.results, result_rows(
            "E5b", {"workers": args.kill, "runs": args.runs}, 1, metrics, tag))  # fmt: skip
        print(f"E5b: {metrics}", flush=True)

    if args.wait_zero:
        seconds = wait_zero(kube, selector, args.wait_zero, 10)
        append_results(args.results, result_rows(
            "E4", {"workers": args.levels[0], "runs": args.runs}, 0,
            {"scale_to_zero_s": seconds}, tag))  # fmt: skip
        print(f"pool back to 0 nodes after {seconds:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
