"""E2: k6 in the cluster against the Policy Service, with and without its HPA (D-050)."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from e2 import K6_IMAGE, k6_job, rate, summary_line
from e2_states import sample_states

from intellilight_core.storage import LakeLayout, join, write_bytes

POD = {"nodeSelector": {"intellilight.io/pool": "batch"},
       "tolerations": [{"key": "batch", "operator": "Exists", "effect": "NoSchedule"}],
       "containers": [{"name": "worker"}], "restartPolicy": "Never"}  # fmt: skip


def test_one_request_per_light_every_five_seconds() -> None:
    assert [rate(n) for n in (100, 1000, 5000, 7)] == [20, 200, 1000, 2]


def test_k6_job_runs_on_the_batch_pool_with_the_script_and_states() -> None:
    """Rule 5: k6 runs inside the cluster, on batch nodes, so the network from Vietnam does not
    hide the service's latency."""
    job = k6_job(POD, lights=1000, duration_s=120, url="http://policy-service.serving:8080",
                 configmap="e2-k6")  # fmt: skip
    assert job["metadata"]["generateName"] == "e2-k6-1000-"
    assert job["metadata"]["labels"]["step"] == "e2"
    pod = job["spec"]["template"]["spec"]
    assert (pod["nodeSelector"], pod["tolerations"]) == (POD["nodeSelector"], POD["tolerations"])
    assert job["spec"]["backoffLimit"] == 0 and pod["restartPolicy"] == "Never"
    (k6,) = pod["containers"]
    assert k6["image"] == K6_IMAGE and "@sha256:" in K6_IMAGE
    assert k6["args"] == ["run", "--quiet", "/scripts/act.js"]
    env = {e["name"]: e["value"] for e in k6["env"]}
    assert env == {"RATE": "200", "DURATION": "120s", "LIGHTS": "1000",
                   "URL": "http://policy-service.serving:8080/v1/act"}  # fmt: skip
    assert pod["volumes"] == [{"name": "scripts", "configMap": {"name": "e2-k6"}}]
    assert k6["volumeMounts"] == [{"name": "scripts", "mountPath": "/scripts"}]


def test_summary_line_of_the_k6_log() -> None:
    log = 'time=... level=info\n{"k6": "e2", "p95_ms": 12.5, "requests": 2400}\n'
    assert summary_line(log) == {"k6": "e2", "p95_ms": 12.5, "requests": 2400}
    with pytest.raises(ValueError, match="k6"):
        summary_line("nothing\n")


def test_states_are_real_lessons_with_the_model_signature() -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    lake = LakeLayout(f"memory://e2-{uuid4().hex}")
    rows = [{"tls_id": f"t{i % 3}", "obs": [float(i), 0.5]} for i in range(50)]
    table = pa.Table.from_pylist(rows)
    with pa.BufferOutputStream() as sink:
        pq.write_table(table, sink)
        data = sink.getvalue().to_pybytes()
    write_bytes(join(lake.gold_dir("transitions", 2), "part-0.parquet"), data)
    write_bytes(join(lake.model_dir("v1"), "metadata.json"),
                json.dumps({"signature": "6af438e23b66"}).encode())  # fmt: skip
    got = sample_states(lake, 2, "v1", 10, seed=0)
    assert got["signature"] == "6af438e23b66" and len(got["states"]) == 10
    assert all(s["tls_id"] in {"t0", "t1", "t2"} and len(s["state"]) == 2 for s in got["states"])
    assert got == sample_states(lake, 2, "v1", 10, seed=0)  # the same sample every time
