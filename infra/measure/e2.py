"""E2: k6 in the cluster against the Policy Service, with and without its HPA (D-050).

    python infra/measure/e2.py --context intellilight-eks --levels 100 500 1000 2000 5000 \
        --hpa off on --states-cmd "infra/aws/with-lake.sh uv run python \
            infra/measure/e2_states.py --generation 2" \
        --results experiments/m13_aws/dbp/results.csv

Each level is N lights asking once every 5 s, a constant arrival rate of N / 5 requests a
second, for --duration seconds, from a k6 Job on the batch pool (rule 5) with the k6 script and
real states in a ConfigMap. `off` pins the HorizontalPodAutoscaler to one replica, `on` gives it
back its range. Each level reports p50, p95, p99 and max latency, the error rate, the requests
a second k6 reached, the requests it could not start, and the most replicas seen.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from common import Kube, append_results, result_rows, template_manifest

from intellilight_core.config import CONFIG

HERE = Path(__file__).parent
K6_IMAGE = (
    "grafana/k6:1.3.0@sha256:3ddc8b1a33a2c3d8edc6e99b6a762ae36cba08788463458f5e6a7703e14eb77d"
)
CONFIGMAP = "e2-k6"


def rate(lights: int) -> int:
    """Requests a second: every light asks once per decision period."""
    return math.ceil(lights / CONFIG.decision_period_s)


def k6_job(pod: dict, lights: int, duration_s: int, url: str, configmap: str) -> dict:
    spec = {key: copy.deepcopy(pod[key]) for key in ("nodeSelector", "tolerations") if key in pod}
    env = {"RATE": str(rate(lights)), "DURATION": f"{duration_s}s", "LIGHTS": str(lights),
           "URL": f"{url.rstrip('/')}/v1/act"}  # fmt: skip
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {"generateName": f"e2-k6-{lights}-", "namespace": "jobs",
                     "labels": {"app.kubernetes.io/part-of": "intellilight", "step": "e2"}},
        "spec": {
            "backoffLimit": 0,
            "template": {
                "metadata": {"labels": {"app.kubernetes.io/part-of": "intellilight",
                                        "step": "e2"}},
                "spec": {
                    **spec,
                    "restartPolicy": "Never",
                    "containers": [{
                        "name": "k6", "image": K6_IMAGE,
                        "args": ["run", "--quiet", "/scripts/act.js"],
                        "env": [{"name": k, "value": v} for k, v in env.items()],
                        "volumeMounts": [{"name": "scripts", "mountPath": "/scripts"}],
                        "resources": {"requests": {"cpu": "2", "memory": "1Gi"}},
                    }],
                    "volumes": [{"name": "scripts", "configMap": {"name": configmap}}],
                },
            },
        },
    }  # fmt: skip


def summary_line(log: str) -> dict:
    for line in reversed(log.splitlines()):
        line = line.strip()
        if line.startswith("{") and '"k6"' in line:
            return json.loads(line)
    raise ValueError("no k6 summary line in the log")


def put_configmap(kube: Kube, namespace: str, states: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "states.json").write_text(states, encoding="utf-8")
        manifest = kube.run("-n", namespace, "create", "configmap", CONFIGMAP,
                            f"--from-file=act.js={HERE / 'k6' / 'act.js'}",
                            f"--from-file=states.json={Path(tmp) / 'states.json'}",
                            "--dry-run=client", "-o", "json")  # fmt: skip
    kube.run("apply", "-f", "-", stdin=manifest)


def set_hpa(kube: Kube, mode: str, original: dict | None) -> None:
    if original is None:
        if mode == "on":
            raise SystemExit("this cluster has no HPA for the Policy Service (kind): use --hpa off")
        return
    low, high = (1, 1) if mode == "off" else (original["minReplicas"], original["maxReplicas"])
    patch = {"spec": {"minReplicas": low, "maxReplicas": high}}
    kube.run("-n", "serving", "patch", "hpa", "policy-service", "--type", "merge",
             "-p", json.dumps(patch))  # fmt: skip


def run_level(kube: Kube, namespace: str, job: dict, poll_s: float) -> tuple[dict, int]:
    name = kube.create(job).split("/")[-1]
    replicas = 0
    while True:
        deploy = kube.json("-n", "serving", "get", "deployment", "policy-service")
        replicas = max(replicas, deploy.get("status", {}).get("replicas", 0))
        status = kube.json("-n", namespace, "get", "job", name).get("status", {})
        if status.get("succeeded") or status.get("failed"):
            break
        time.sleep(poll_s)
    log = kube.run("-n", namespace, "logs", f"job/{name}")
    kube.run("-n", namespace, "delete", "job", name, "--wait=false")
    if not status.get("succeeded"):
        raise RuntimeError(f"k6 job {name} failed:\n{log[-2000:]}")
    return summary_line(log), replicas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--context", required=True)
    parser.add_argument("--namespace", default="jobs")
    parser.add_argument("--levels", type=int, nargs="+", default=[100, 500, 1000, 2000, 5000])
    parser.add_argument("--hpa", nargs="+", choices=("off", "on"), default=["off", "on"])
    parser.add_argument("--duration", type=int, default=120, help="seconds per level")
    parser.add_argument("--url", default="http://policy-service.serving:8080")
    parser.add_argument("--states-cmd", required=True, help="prints e2_states.py JSON")
    parser.add_argument("--poll", type=float, default=5.0)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)

    kube = Kube(args.context)
    states = subprocess.run(args.states_cmd, shell=True, check=True, capture_output=True,
                            text=True).stdout  # fmt: skip
    put_configmap(kube, args.namespace, states)
    pod = template_manifest(kube.workflow_template("generation", args.namespace), "simulate", {
        "workflow.parameters.generation": "0", "inputs.parameters.stage": "collect",
        "inputs.parameters.count": "1"})["spec"]["template"]["spec"]  # fmt: skip
    tag = kube.image_tag(args.namespace)
    try:
        original = kube.json("-n", "serving", "get", "hpa", "policy-service")["spec"]
    except subprocess.CalledProcessError:
        original = None
    try:
        for mode in args.hpa:
            set_hpa(kube, mode, original)
            for lights in args.levels:
                print(f"hpa={mode} lights={lights} ({rate(lights)} requests/s)", flush=True)
                job = k6_job(pod, lights, args.duration, args.url, CONFIGMAP)
                summary, replicas = run_level(kube, args.namespace, job, args.poll)
                print(f"  p95 {summary['p95_ms']:.1f} ms, errors {summary['error_rate']:.4f}, "
                      f"{replicas} replicas", flush=True)  # fmt: skip
                metrics = {
                    k: summary[k]
                    for k in (
                        "p50_ms",
                        "p95_ms",
                        "p99_ms",
                        "max_ms",
                        "error_rate",
                        "rps",
                        "requests",
                        "dropped",
                    )
                }
                metrics["max_replicas"] = replicas
                append_results(args.results, result_rows(
                    "E2", {"lights": lights, "hpa": mode}, 1, metrics, tag))  # fmt: skip
    finally:
        if original is not None:
            set_hpa(kube, "on", original)
        kube.run("-n", args.namespace, "delete", "configmap", CONFIGMAP, "--ignore-not-found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
