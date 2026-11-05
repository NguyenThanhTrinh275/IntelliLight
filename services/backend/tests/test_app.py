"""The Backend API of the web (architecture: Thành phần, Backend API; D-031, D-046)."""

from __future__ import annotations

import gzip
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from intellilight_backend.app import create_app
from intellilight_backend.kube import Kube
from intellilight_core.storage import LakeLayout, join, write_bytes

REPO = Path(__file__).resolve().parents[3]
AUTH = ("admin", "s3cret-for-tests")
NOW = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)


class MemoryStore:
    """The Postgres store of the Backend, in memory."""

    def __init__(self) -> None:
        self.gens = [{"generation": 1, "candidate_version": "v1", "promoted": False,
                      "previous_version": None, "current_version": None,
                      "vs_native_pct_change": None, "vs_native_ci_low": None,
                      "vs_native_ci_high": None, "wait_ci_high": 0.02, "n_bad_cells": 51,
                      "fqe_value": None, "exam_discounted_return": -1.2}]  # fmt: skip
        self.state = [{"tls_id": "A", "run_id": "g0-live-001", "sim_time": 1200, "link": "cloud",
                       "program": "rl", "mode": "model", "model_version": "v1",
                       "queue_ratio": 0.3}]  # fmt: skip
        self.rows: list[dict[str, Any]] = []
        self.congestion_rows = [{"tls_id": "r0-A", "window_start": 120, "run_id": "g0-collect-011",
                                 "sim_window_start": 120, "level": 0.9, "colour": "red",
                                 "replayed": True, "n_points": 12}]  # fmt: skip
        self.alert_rows: list[dict[str, Any]] = []

    def generations(self) -> list[dict[str, Any]]:
        return self.gens

    def generation(self, generation: int) -> dict[str, Any] | None:
        match = [g for g in self.gens if g["generation"] == generation]
        if not match:
            return None
        return {**match[0], "kpi": [{"role": "candidate", "demand": "all", "n_runs": 24}],
                "runs": [], "hotspot": []}  # fmt: skip

    def live_state(self) -> list[dict[str, Any]]:
        return self.state

    def overrides(self) -> list[dict[str, Any]]:
        return self.rows

    def add_override(self, tls_id: str, reason: str, until: datetime | None,
                     until_sim_time: int | None) -> dict[str, Any]:  # fmt: skip
        row = {"tls_id": tls_id, "reason": reason, "until": until, "until_sim_time": until_sim_time}
        self.rows.append(row)
        return row

    def congestion(self) -> list[dict[str, Any]]:
        return self.congestion_rows

    def alerts(self) -> list[dict[str, Any]]:
        return self.alert_rows

    def apply_alerts(self, override_sim_s: int, window_s: int) -> list[dict[str, Any]]:
        """Like the SQL: every alert without override_at gets one override for its own tls_id."""
        made = []
        for alert in self.alert_rows:
            if alert.get("override_at") is None:
                alert["override_at"] = NOW
                made.append(self.add_override(alert["tls_id"], "auto", None,
                                              alert["sim_window_start"] + window_s
                                              + override_sim_s))  # fmt: skip
        return made

    def remove_override(self, tls_id: str) -> int:
        before = len(self.rows)
        self.rows = [r for r in self.rows if r["tls_id"] != tls_id]
        return before - len(self.rows)


class FakeApiServer:
    """The Kubernetes API, as httpx.MockTransport."""

    def __init__(self) -> None:
        self.created: list[dict] = []
        self.replicas = 1

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/namespaces/jobs/workflows") and request.method == "POST":
            body = json.loads(request.content)
            self.created.append(body)
            return httpx.Response(201, json={**body, "metadata": {"name": "generation-abcde"}})
        if path.endswith("/namespaces/jobs/workflows"):
            return httpx.Response(200, json={"items": [{
                "metadata": {"name": "generation-xyz", "creationTimestamp": "2026-10-27T08:00:00Z",
                             "labels": {"workflows.argoproj.io/workflow-template": "generation"}},
                "spec": {"arguments": {"parameters": [{"name": "generation", "value": "2"}]}},
                "status": {"phase": "Running", "startedAt": "2026-10-27T08:00:00Z",
                           "nodes": {"n1": {"displayName": "train", "type": "Pod",
                                            "phase": "Succeeded",
                                            "startedAt": "2026-10-27T08:00:10Z",
                                            "finishedAt": "2026-10-27T08:03:00Z"}}}}]})  # fmt: skip
        if path.endswith("/deployments/policy-service/scale"):
            if request.method == "PATCH":
                self.replicas = json.loads(request.content)["spec"]["replicas"]
            # like the API server, which leaves out a zero (the default) from the JSON
            spec = {"replicas": self.replicas} if self.replicas else {}
            return httpx.Response(200, json={"spec": spec, "status": spec})
        return httpx.Response(404, json={"message": path})


@pytest.fixture
def api():
    lake = LakeLayout(f"memory://backend-{uuid4().hex}")
    net = gzip.decompress((REPO / "scenarios" / "dbp" / "net.xml.gz").read_bytes())
    write_bytes(join(lake.static_dir("dbp"), "net.xml"), net)
    store, server = MemoryStore(), FakeApiServer()
    kube = Kube(httpx.Client(base_url="https://k8s", transport=httpx.MockTransport(server)))
    app = create_app(store, kube, lake, map_id="dbp", password=AUTH[1], clock=lambda: NOW,
                     push_every_s=0.01, auto_every_s=0.01)  # fmt: skip
    return TestClient(app), store, server


def test_generations_and_one_generation(api) -> None:
    client, _, _ = api
    assert client.get("/api/generations").json()[0]["candidate_version"] == "v1"
    detail = client.get("/api/generations/1").json()
    assert detail["kpi"][0]["n_runs"] == 24
    assert client.get("/api/generations/9").status_code == 404


def test_running_a_generation_needs_the_password(api) -> None:
    client, _, server = api
    assert client.post("/api/generations", json={"generation": 2}).status_code == 401
    assert client.post("/api/generations", json={"generation": 2},
                       auth=("admin", "wrong")).status_code == 401  # fmt: skip
    r = client.post("/api/generations", json={"generation": 2, "collect_runs": 16}, auth=AUTH)
    assert r.status_code == 201 and r.json() == {"workflow": "generation-abcde"}
    (wf,) = server.created
    assert wf["spec"]["workflowTemplateRef"] == {"name": "generation"}
    params = {p["name"]: p["value"] for p in wf["spec"]["arguments"]["parameters"]}
    assert params == {"generation": "2", "map": "dbp", "collect-runs": "16"}


def test_workflows_show_their_steps(api) -> None:
    client, _, _ = api
    (wf,) = client.get("/api/workflows").json()
    assert (wf["name"], wf["generation"], wf["phase"]) == ("generation-xyz", 2, "Running")
    assert wf["steps"] == [{"name": "train", "phase": "Succeeded", "seconds": 170.0}]


def test_map_of_the_lake(api) -> None:
    client, _, _ = api
    geo = client.get("/api/map").json()
    assert len(geo["lights"]) == 56 and geo["bounds"][0][0] == pytest.approx(10.7739, abs=1e-3)


def test_live_and_its_websocket(api) -> None:
    client, store, _ = api
    live = client.get("/api/live").json()
    assert live["lights"] == store.state and live["overrides"] == []
    with client.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["lights"][0]["tls_id"] == "A"
        store.state = [store.state[0] | {"link": "fallback"}]
        assert ws.receive_json()["lights"][0]["link"] == "fallback"


def test_overrides_go_one_way_back_to_native(api) -> None:
    client, store, _ = api
    body = {"tls_id": "A", "reason": "roadworks", "minutes": 30}
    assert client.post("/api/overrides", json=body).status_code == 401
    assert client.post("/api/overrides", json=body, auth=AUTH).status_code == 201
    until = NOW + timedelta(minutes=30)
    assert store.rows == [{"tls_id": "A", "reason": "roadworks", "until": until,
                           "until_sim_time": None}]  # fmt: skip
    assert client.get("/api/overrides").json()[0]["reason"] == "roadworks"
    for bad in ({**body, "reason": "  "}, {**body, "minutes": 0}, {**body, "action": "NEXT"}):
        assert client.post("/api/overrides", json=bad, auth=AUTH).status_code == 422
    assert client.delete("/api/overrides/A").status_code == 401
    assert client.delete("/api/overrides/A", auth=AUTH).json() == {"removed": 1}


def test_policy_service_replicas_for_the_fault_demo(api) -> None:
    client, _, server = api
    assert client.get("/api/serving").json() == {"replicas": 1}
    assert client.post("/api/serving", json={"replicas": 0}).status_code == 401
    assert client.post("/api/serving", json={"replicas": 0}, auth=AUTH).json() == {"replicas": 0}
    assert server.replicas == 0
    assert client.get("/api/serving").json() == {"replicas": 0}
    assert client.post("/api/serving", json={"replicas": 9}, auth=AUTH).status_code == 422


def test_without_a_password_nothing_changes(api) -> None:
    _, store, _ = api
    lake = LakeLayout(f"memory://backend-{uuid4().hex}")
    client = TestClient(create_app(store, None, lake, map_id="dbp", password=None))
    r = client.post("/api/overrides", json={"tls_id": "A", "reason": "x", "minutes": 5},
                    auth=AUTH)  # fmt: skip
    assert r.status_code == 503


def test_live_carries_congestion_and_alerts(api) -> None:
    client, store, _ = api
    store.alert_rows = [{"tls_id": "r0-A", "window_start": 120, "override_at": NOW}]
    live = client.get("/api/live").json()
    assert live["congestion"][0]["tls_id"] == "r0-A" and live["alerts"][0]["tls_id"] == "r0-A"


def test_an_alert_puts_only_its_own_light_on_native(api) -> None:
    """A replayed alert (r0-A) overrides r0-A, never the live light A (D-033)."""
    client, store, _ = api
    store.alert_rows = [{"tls_id": "r0-A", "window_start": 3 * 60, "run_id": "g0-collect-011",
                         "sim_window_start": 1320, "level": 0.95, "replayed": True,
                         "override_at": None}]  # fmt: skip
    with client:  # starts the loop of automatic overrides
        for _ in range(200):
            if store.rows:
                break
            time.sleep(0.01)
    assert [(r["tls_id"], r["until_sim_time"]) for r in store.rows] == [("r0-A", 1320 + 60 + 600)]
    assert store.alert_rows[0]["override_at"] is not None
