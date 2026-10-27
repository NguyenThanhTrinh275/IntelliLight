"""The two Kubernetes actions of the Backend, through the API server with its service account
(architecture: Namespace và quyền): create a Workflow from the WorkflowTemplate `generation` in
namespace jobs, and read or change the replicas of the Policy Service in serving (the fault
demo). Its Role allows nothing else. Plain HTTPS with httpx: no Kubernetes client library.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
ARGO = "/apis/argoproj.io/v1alpha1/namespaces/{ns}/workflows"
SCALE = "/apis/apps/v1/namespaces/{ns}/deployments/policy-service/scale"


def _seconds(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return (parse(end) - parse(start)).total_seconds()


class Kube:
    def __init__(self, client: httpx.Client, jobs: str = "jobs", serving: str = "serving") -> None:
        self.client, self.jobs, self.serving = client, jobs, serving

    @classmethod
    def in_cluster(cls) -> Kube:
        host, port = os.environ["KUBERNETES_SERVICE_HOST"], os.environ["KUBERNETES_SERVICE_PORT"]
        token = (SA_DIR / "token").read_text().strip()
        client = httpx.Client(base_url=f"https://{host}:{port}", verify=str(SA_DIR / "ca.crt"),
                              headers={"Authorization": f"Bearer {token}"}, timeout=10)  # fmt: skip
        return cls(client)

    def submit_generation(self, generation: int, map_id: str, collect_runs: int) -> str:
        params = {"generation": str(generation), "map": map_id, "collect-runs": str(collect_runs)}
        body = {
            "apiVersion": "argoproj.io/v1alpha1",
            "kind": "Workflow",
            "metadata": {"generateName": "generation-", "namespace": self.jobs},
            "spec": {"workflowTemplateRef": {"name": "generation"},
                     "arguments": {"parameters": [{"name": k, "value": v}
                                                  for k, v in params.items()]}},
        }  # fmt: skip
        r = self.client.post(ARGO.format(ns=self.jobs), json=body)
        r.raise_for_status()
        return r.json()["metadata"]["name"]

    def workflows(self, limit: int = 10) -> list[dict[str, Any]]:
        """The latest generation workflows with the duration of their steps (pods)."""
        r = self.client.get(ARGO.format(ns=self.jobs))
        r.raise_for_status()
        out = []
        for wf in r.json().get("items", []):
            params = {p["name"]: p.get("value") for p in
                      wf.get("spec", {}).get("arguments", {}).get("parameters", [])}  # fmt: skip
            status = wf.get("status", {})
            steps = sorted(
                ({"name": n.get("displayName"), "phase": n.get("phase"),
                  "seconds": _seconds(n.get("startedAt"), n.get("finishedAt")),
                  "_start": n.get("startedAt") or ""}
                 for n in status.get("nodes", {}).values() if n.get("type") == "Pod"),
                key=lambda s: s["_start"],
            )  # fmt: skip
            out.append({
                "name": wf["metadata"]["name"],
                "generation": int(params["generation"]) if "generation" in params else None,
                "phase": status.get("phase"), "started": status.get("startedAt"),
                "finished": status.get("finishedAt"),
                "steps": [{k: v for k, v in s.items() if k != "_start"} for s in steps],
            })  # fmt: skip
        out.sort(key=lambda w: w["started"] or "", reverse=True)
        return out[:limit]

    def policy_replicas(self) -> int:
        r = self.client.get(SCALE.format(ns=self.serving))
        r.raise_for_status()
        return int(r.json()["spec"].get("replicas", 0))  # 0 is left out of the JSON

    def scale_policy(self, replicas: int) -> int:
        r = self.client.patch(SCALE.format(ns=self.serving), json={"spec": {"replicas": replicas}},
                              headers={"Content-Type": "application/merge-patch+json"})  # fmt: skip
        r.raise_for_status()
        return int(r.json()["spec"].get("replicas", 0))  # 0 is left out of the JSON
