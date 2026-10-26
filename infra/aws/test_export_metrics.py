"""make export-metrics (D-028 step 1) against canned Prometheus answers."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from intellilight_core.storage import LakeLayout, read_bytes

_SPEC = importlib.util.spec_from_file_location(
    "export_metrics", Path(__file__).with_name("export_metrics.py")
)
export_metrics = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = export_metrics
_SPEC.loader.exec_module(export_metrics)

T0 = datetime(2026, 10, 27, 8, 0, tzinfo=UTC)


def _ts(minutes: float) -> float:
    return (T0 + timedelta(minutes=minutes)).timestamp()


# batch nodes: 0, then 2 for the collect step, then back to 0
BATCH = [
    [_ts(m), str(n)] for m, n in [(0, 0), (1, 0), (2, 1), (3, 2), (6, 2), (9, 1), (11, 0), (12, 0)]
]


def fake_fetch(url: str) -> dict:
    if "nodegroup%3D%22batch%22" in url or 'nodegroup="batch"' in url:
        series = [{"metric": {}, "values": BATCH}]
    else:
        series = [{"metric": {"label_eks_amazonaws_com_nodegroup": "system"},
                   "values": [[_ts(0), "3"], [_ts(12), "3"]]}]  # fmt: skip
    return {"status": "success", "data": {"resultType": "matrix", "result": series}}


def test_batch_pool_goes_up_and_back_to_zero() -> None:
    summary = export_metrics.summarise_pool(BATCH)
    # node-hours by the trapezoid rule: 0.5 + 1.5 + 6 + 4.5 + 1 node-minutes
    assert summary == {
        "max_nodes": 2,
        "first_up": (T0 + timedelta(minutes=2)).isoformat(),
        "back_to_zero": (T0 + timedelta(minutes=11)).isoformat(),
        "node_hours": pytest.approx(13.5 / 60),
    }


def test_a_pool_that_never_scaled() -> None:
    flat = [[_ts(m), "0"] for m in range(5)]
    assert export_metrics.summarise_pool(flat) == {
        "max_nodes": 0, "first_up": None, "back_to_zero": None, "node_hours": 0.0,
    }  # fmt: skip


def test_a_pool_still_up_at_the_end_has_not_come_back() -> None:
    assert export_metrics.summarise_pool(BATCH[:5])["back_to_zero"] is None


def test_export_writes_the_series_locally_and_to_the_lake(tmp_path: Path) -> None:
    lake = LakeLayout(f"memory://metrics-{uuid4().hex}")
    end = T0 + timedelta(minutes=12)
    result = export_metrics.export("http://prom", T0, end, 15, fetch=fake_fetch)
    assert set(result["queries"]) == set(export_metrics.QUERIES)
    assert result["window"] == {"start": T0.isoformat(), "end": end.isoformat(), "step_s": 15}
    assert result["pools"]["batch"]["max_nodes"] == 2

    paths = export_metrics.save(result, tmp_path / "reports", lake)
    local = json.loads(paths["local"].read_text())
    assert local == json.loads(read_bytes(paths["lake"]))
    assert paths["lake"] == lake.session_metrics(T0)
    assert (
        paths["local"]
        == tmp_path / "reports" / "sessions" / "2026-10-27T08:00:00Z" / "metrics.json"
    )


def test_the_batch_query_is_the_architecture_one() -> None:
    # architecture: Nguồn số liệu
    assert 'label_eks_amazonaws_com_nodegroup="batch"' in export_metrics.QUERIES["batch_nodes"]
    assert "act_latency_seconds_bucket" in export_metrics.QUERIES["act_latency_p95"]
