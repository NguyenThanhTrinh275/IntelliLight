"""The demo Backend of `make ui-dev`: every endpoint the web calls answers with made-up data."""

from __future__ import annotations

import gzip
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from fastapi.testclient import TestClient

from intellilight_backend.demo import PASSWORD, DemoKube, DemoStore, demo_app, light_ids
from intellilight_core.storage import LakeLayout, join, write_bytes

REPO = Path(__file__).resolve().parents[3]
AUTH = ("admin", PASSWORD)


def _lake() -> LakeLayout:
    lake = LakeLayout(f"memory://demo-{uuid4().hex}")
    static = lake.static_dir("dbp")
    write_bytes(
        join(static, "net.xml"), gzip.decompress((REPO / "scenarios/dbp/net.xml.gz").read_bytes())
    )
    with pa.BufferOutputStream() as out:
        pq.write_table(
            pa.table({"tls_id": ["A", "B", "C"], "n_green_phases": pa.array([2, 3, 1], pa.int8())}),
            out,
        )
        write_bytes(join(static, "dim_tls.parquet"), out.getvalue().to_pybytes())
    return lake


def test_light_ids_split_controlled_and_native() -> None:
    assert light_ids(_lake(), "dbp") == (["A", "B"], ["C"])


def test_every_endpoint_of_the_web_answers() -> None:
    client = TestClient(demo_app(_lake(), "dbp"))
    gens = client.get("/api/generations").json()
    assert [g["generation"] for g in gens] == [1, 2, 3, 4, 5]
    assert any(g["promoted"] for g in gens) and not all(g["promoted"] for g in gens)
    detail = client.get("/api/generations/3").json()
    assert {k["role"] for k in detail["kpi"]} == {"candidate", "current", "native"}
    assert {k["demand"] for k in detail["kpi"]} == {"all", "low", "mid", "high"}
    assert client.get("/api/generations/9").status_code == 404
    assert client.get("/api/workflows").json()[0]["steps"]
    assert client.get("/api/map").json()["lights"]
    live = client.get("/api/live").json()
    assert {lt["tls_id"] for lt in live["lights"]} == {"A", "B"}
    assert {lt["link"] for lt in live["lights"]} == {"cloud"}
    assert any(c["replayed"] for c in live["congestion"]) and live["alerts"]
    assert client.get("/api/serving").json() == {"replicas": 1}


def test_changes_need_the_demo_password_and_stay_in_memory() -> None:
    client = TestClient(demo_app(_lake(), "dbp"))
    body = {"tls_id": "A", "reason": "thử", "minutes": 5}
    assert client.post("/api/overrides", json=body).status_code == 401
    assert client.post("/api/overrides", json=body, auth=AUTH).status_code == 201
    light = next(lt for lt in client.get("/api/live").json()["lights"] if lt["tls_id"] == "A")
    assert (light["program"], light["mode"]) == ("native", "override")
    assert client.delete("/api/overrides/A", auth=AUTH).json() == {"removed": 1}
    gen = client.post("/api/generations", json={"generation": 6, "collect_runs": 12}, auth=AUTH)
    assert gen.json()["workflow"] in {w["name"] for w in client.get("/api/workflows").json()}


def test_the_fault_demo_turns_the_lights_to_fallback_and_back() -> None:
    client = TestClient(demo_app(_lake(), "dbp"))
    assert client.post("/api/serving", json={"replicas": 0}, auth=AUTH).json() == {"replicas": 0}
    links = {(lt["link"], lt["mode"]) for lt in client.get("/api/live").json()["lights"]}
    assert links == {("fallback", "fallback")}
    client.post("/api/serving", json={"replicas": 1}, auth=AUTH)
    assert {lt["link"] for lt in client.get("/api/live").json()["lights"]} == {"cloud"}


def test_pending_alerts_become_automatic_overrides() -> None:
    store = DemoStore(["A"], DemoKube())
    pending = [a for a in store.alerts() if a["override_at"] is None]
    made = store.apply_alerts(override_sim_s=600, window_s=60)
    assert [m["tls_id"] for m in made] == [a["tls_id"] for a in pending]
    assert all(a["override_at"] is not None for a in store.alerts())
    assert store.apply_alerts(override_sim_s=600, window_s=60) == []
