"""live_state rows reach Postgres one per light, and a broken Postgres never stops Live."""

from __future__ import annotations

from typing import Any

from intellilight_core.webdb import LIVE_STATE_COLUMNS
from intellilight_sim_worker.live.state import UPSERT_SQL, PostgresLiveState

ROW = {"tls_id": "C1", "run_id": "g0-live-000", "sim_time": 10, "link": "cloud", "program": "rl",
       "mode": "model", "model_version": "v1", "queue_ratio": 0.25}  # fmt: skip


class FakeConn:
    def __init__(self, log: list) -> None:
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass

    def execute(self, sql: str) -> None:
        self.log.append(("execute", sql.split("(")[0].strip()))

    def cursor(self):
        return self

    def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        self.log.append(("upsert", rows))


def test_upsert_one_row_per_light_and_create_the_table_once() -> None:
    log: list = []
    sink = PostgresLiveState(connect=lambda: FakeConn(log))
    sink(10, [ROW, ROW | {"tls_id": "C2"}])
    sink(20, [ROW | {"sim_time": 20}])
    assert log[0] == ("execute", "CREATE TABLE IF NOT EXISTS live_state")
    assert [kind for kind, _ in log] == ["execute", "upsert", "upsert"]
    assert log[1][1][1] == tuple((ROW | {"tls_id": "C2"})[c] for c in LIVE_STATE_COLUMNS)
    assert "ON CONFLICT (tls_id) DO UPDATE" in UPSERT_SQL


def test_a_failed_write_is_dropped() -> None:
    def broken():
        raise OSError("connection refused")

    sink = PostgresLiveState(connect=broken)
    sink(10, [ROW])
    sink(20, [ROW])
    assert sink.failures == 2
