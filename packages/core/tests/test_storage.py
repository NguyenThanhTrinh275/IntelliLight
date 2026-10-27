import uuid
from datetime import UTC, date, datetime, timedelta, timezone

import pyarrow as pa
import pytest

from intellilight_core.schema import SCHEMAS, SchemaError
from intellilight_core.storage import (
    LakeLayout,
    has_success,
    lake_root_from_env,
    mark_success,
    read_parquet,
    reset_dir,
    write_parquet,
)

ROW = {
    "run_id": "g1-collect-000",
    "sim_time": 605,
    "lane_id": "e1_0",
    "tls_id": "A",
    "jam_length_m": 37.5,
    "detector_len_m": 150.0,
    "queue_ratio": 0.25,
    "occupancy": 42.0,
    "mean_speed": 3.2,
    "vehicle_count": 9,
}


def lane_obs(n: int = 1) -> pa.Table:
    return pa.Table.from_pylist([ROW] * n, schema=SCHEMAS["lane_obs"])


@pytest.fixture(params=["memory", "file"])
def root(request: pytest.FixtureRequest, tmp_path) -> str:
    if request.param == "memory":
        return f"memory://lake-{uuid.uuid4().hex}"
    return f"file://{tmp_path}/lake"


def test_layout_matches_bucket_layout() -> None:
    lake = LakeLayout("s3://bucket")
    assert lake.static_dir("dbp") == "s3://bucket/static/dbp"
    assert lake.scenario_dir("dbp-high-hcm-r101") == "s3://bucket/scenarios/dbp-high-hcm-r101"
    assert lake.manifest(3) == "s3://bucket/runs/generation=3/manifest.json"
    assert (
        lake.bronze_run_dir("lane_obs", 3, "g3-collect-017")
        == "s3://bucket/bronze/lane_obs/generation=3/run_id=g3-collect-017"
    )
    assert (
        lake.bronze_live_dir("signal_decision", date(2026, 11, 20), "g3-live-002")
        == "s3://bucket/bronze/live/signal_decision/date=2026-11-20/run_id=g3-live-002"
    )
    assert lake.bronze_live_root() == "s3://bucket/bronze/live"
    assert lake.silver_dir("lane_obs", 3) == "s3://bucket/silver/lane_obs/generation=3"
    assert lake.gold_dir("transitions", 3) == "s3://bucket/gold/transitions/generation=3"
    assert lake.model_dir("v3") == "s3://bucket/models/v3"
    assert lake.current_pointer() == "s3://bucket/models/current.json"
    assert (
        lake.history_pointer(datetime(2026, 11, 20, 8, 30, 5, tzinfo=UTC))
        == "s3://bucket/models/history/2026-11-20T08:30:05Z.json"
    )
    assert lake.streaming_checkpoints() == "s3://bucket/checkpoints/streaming"
    assert lake.results_csv() == "s3://bucket/reports/results.csv"
    started = datetime(2026, 10, 27, 15, 4, 5, tzinfo=timezone(timedelta(hours=7)))
    assert lake.live_rounds(3) == "s3://bucket/gold/live_rounds/generation=3/rounds.json"
    assert lake.session_metrics(started) == (
        "s3://bucket/reports/sessions/2026-10-27T08:04:05Z/metrics.json"
    )


def test_layout_rejects_bad_names() -> None:
    lake = LakeLayout("memory://lake")
    with pytest.raises(ValueError):
        lake.bronze_run_dir("transitions", 1, "g1-collect-000")
    with pytest.raises(ValueError):
        lake.bronze_run_dir("lane_obs", 1, "run-1")
    with pytest.raises(ValueError):
        lake.bronze_live_dir("lane_obs", date(2026, 11, 20), "g3-collect-002")
    with pytest.raises(ValueError):
        lake.history_pointer(datetime(2026, 11, 20, 8, 30, 5))
    with pytest.raises(ValueError):
        lake.model_dir("latest")
    with pytest.raises(ValueError):
        lake.session_metrics(datetime(2026, 10, 27, 8, 4, 5))
    with pytest.raises(ValueError):
        LakeLayout("bucket/no-scheme")


def test_root_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTELLILIGHT_LAKE_URL", "memory://lake/")
    assert lake_root_from_env().root == "memory://lake"
    monkeypatch.delenv("INTELLILIGHT_LAKE_URL")
    with pytest.raises(RuntimeError):
        lake_root_from_env()


def test_write_read_success_cycle(root: str) -> None:
    run_dir = LakeLayout(root).bronze_run_dir("lane_obs", 1, "g1-collect-000")
    assert not has_success(run_dir)
    write_parquet("lane_obs", lane_obs(3), run_dir, part=0)
    write_parquet("lane_obs", lane_obs(2), run_dir, part=1)
    assert not has_success(run_dir)
    mark_success(run_dir)
    assert has_success(run_dir)
    table = read_parquet("lane_obs", run_dir)
    assert table.num_rows == 5
    assert table.schema.equals(SCHEMAS["lane_obs"])


def test_rerun_overwrites_only_its_directory(root: str) -> None:
    lake = LakeLayout(root)
    first = lake.bronze_run_dir("lane_obs", 1, "g1-collect-000")
    other = lake.bronze_run_dir("lane_obs", 1, "g1-collect-001")
    for run_dir in (first, other):
        write_parquet("lane_obs", lane_obs(3), run_dir)
        mark_success(run_dir)
    reset_dir(first)
    assert not has_success(first)
    write_parquet("lane_obs", lane_obs(1), first)
    assert read_parquet("lane_obs", first).num_rows == 1
    assert has_success(other)
    assert read_parquet("lane_obs", other).num_rows == 3


def test_reset_missing_directory_is_a_no_op(root: str) -> None:
    reset_dir(LakeLayout(root).bronze_run_dir("trip", 1, "g1-collect-005"))


def test_write_rejects_invalid_table(root: str) -> None:
    run_dir = LakeLayout(root).bronze_run_dir("lane_obs", 1, "g1-collect-000")
    bad = lane_obs().drop_columns(["queue_ratio"])
    with pytest.raises(SchemaError):
        write_parquet("lane_obs", bad, run_dir)


def test_read_empty_directory_fails(root: str) -> None:
    with pytest.raises(FileNotFoundError):
        read_parquet("lane_obs", LakeLayout(root).bronze_run_dir("lane_obs", 1, "g1-collect-009"))
