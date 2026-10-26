"""sync: the web tables of a generation rebuilt in Postgres from its gold tables (D-046)."""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import pyarrow as pa
import pytest

from intellilight_core.schema import GOLD_SCHEMAS
from intellilight_core.storage import LakeLayout, mark_success, write_parquet
from intellilight_core.webdb import SYNC_TABLES
from intellilight_trainer.sync import PostgresWeb, web_rows

G = 2


def _kpi(run_id: str, role: str, demand: str, wait: float, **kw: Any) -> dict[str, Any]:
    version = {"candidate": "v2", "current": None, "native": None}[role]
    return {"run_id": run_id, "role": role, "policy": "native" if version is None else "model",
            "model_version": version, "scenario_id": f"dbp-{demand}-hcm-r1001", "demand": demand,
            "sumo_seed": 1001, "n_vehicles": 1800, "mean_travel_time_s": 2 * wait,
            "p95_travel_time_s": 4 * wait, "mean_wait_s": wait, "mean_time_loss_s": wait,
            "arrival_rate": 0.99, "n_teleports": 1, "mean_queue_ratio": 0.2,
            "rejected_share": 0.0, "discounted_return": -1.0, **kw}  # fmt: skip


GOLD = {
    "generation_summary": [{"generation": G, "candidate_version": "v2", "previous_version": None,
                            "promoted": False, "current_version": None, "vs_native_mean_d": None,
                            "vs_native_ci_low": None, "vs_native_ci_high": None,
                            "vs_native_pct_change": None}],
    "promotion_decision": [{"generation": G, "candidate_version": "v2", "current_version": None,
                            "wait_ci_high": 0.03, "wait_ok": False, "arrival_drop_pp": 0.1,
                            "arrival_ok": True, "teleports_candidate": 2, "teleports_current": 2,
                            "teleport_limit": 7.0, "teleport_ok": True, "n_bad_cells": 4,
                            "node_ok": False, "promoted": False}],
    "ope_compare": [{"generation": G, "candidate_version": "v2", "fqe_value": -2.0,
                     "fqe_lessons": 900, "exam_discounted_return": -1.0, "exam_runs": 2,
                     "gap": -1.0}],
    "run_kpi": [_kpi("g2-eval-000", "candidate", "low", 30.0),
                _kpi("g2-eval-001", "candidate", "low", 50.0, n_teleports=3),
                _kpi("g2-eval-002", "native", "low", 60.0)],
    "tls_hotspot": [{"role": "native", "tls_id": "A", "window_start": 900,
                     "mean_queue_ratio": 0.4, "n_samples": 12}],
}  # fmt: skip


@pytest.fixture
def lake() -> LakeLayout:
    lake = LakeLayout(f"memory://sync-{uuid4().hex}")
    for name, rows in GOLD.items():
        out = lake.gold_dir(name, G)
        write_parquet(name, pa.Table.from_pylist(rows, schema=GOLD_SCHEMAS[name]), out)
        mark_success(out)
    return lake


def test_rows_of_every_web_table(lake: LakeLayout) -> None:
    rows = web_rows(lake, G)
    assert set(rows) == set(SYNC_TABLES)
    (gen,) = rows["generations"]
    assert gen | {} == {"generation": 2, "candidate_version": "v2", "promoted": False,
                        "previous_version": None, "current_version": None,
                        "vs_native_pct_change": None, "vs_native_ci_low": None,
                        "vs_native_ci_high": None, "wait_ci_high": 0.03, "n_bad_cells": 4,
                        "fqe_value": -2.0, "exam_discounted_return": -1.0}  # fmt: skip
    kpi = {(r["role"], r["demand"]): r for r in rows["kpi_summary"]}
    assert kpi[("candidate", "low")] | {} == {
        "generation": 2, "role": "candidate", "demand": "low", "n_runs": 2, "mean_wait_s": 40.0,
        "mean_travel_time_s": 80.0, "arrival_rate": 0.99, "n_teleports": 4,
        "mean_queue_ratio": 0.2}  # fmt: skip
    assert kpi[("candidate", "all")]["n_runs"] == 2 and kpi[("native", "all")]["n_runs"] == 1
    assert [r["run_id"] for r in rows["runs"]] == ["g2-eval-000", "g2-eval-001", "g2-eval-002"]
    assert rows["hotspot_summary"] == [{"generation": 2, "role": "native", "tls_id": "A",
                                        "window_start": 900, "mean_queue_ratio": 0.4}]  # fmt: skip
    for table, columns in SYNC_TABLES.items():
        assert all(set(r) == set(columns) for r in rows[table]), table


def test_a_generation_without_ope_compare_has_no_fqe(lake: LakeLayout) -> None:
    from intellilight_core.storage import reset_dir

    reset_dir(lake.gold_dir("ope_compare", G))
    (gen,) = web_rows(lake, G)["generations"]
    assert (gen["fqe_value"], gen["exam_discounted_return"]) == (None, None)


class FakeConn:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass

    def transaction(self):
        self.calls.append(("BEGIN", None))
        return self

    def execute(self, sql: str, params: Any = None) -> None:
        self.calls.append((" ".join(sql.split())[:40], params))

    def cursor(self):
        return self

    def executemany(self, sql: str, rows: list) -> None:
        self.calls.append((" ".join(sql.split())[:40], len(rows)))


def test_write_replaces_exactly_the_generation(lake: LakeLayout) -> None:
    conn = FakeConn()
    PostgresWeb(connect=lambda: conn).write(G, web_rows(lake, G))
    statements = [c for c, _ in conn.calls]
    assert statements[0] == "BEGIN" and statements[1].startswith("CREATE TABLE IF NOT EXISTS")
    for table in SYNC_TABLES:
        delete = statements.index(f"DELETE FROM {table} WHERE generation = %s"[:40])
        assert conn.calls[delete][1] == (G,)
        assert statements[delete + 1].startswith(f"INSERT INTO {table}")


@pytest.mark.skipif(not os.environ.get("PGHOST"), reason="needs a Postgres (PGHOST)")
def test_sync_twice_against_postgres(lake: LakeLayout) -> None:
    import psycopg

    schema = f"test_{uuid4().hex[:12]}"
    with psycopg.connect("", autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    web = PostgresWeb(f"options=-csearch_path={schema}")
    try:
        web.write(G, web_rows(lake, G))
        web.write(G, web_rows(lake, G))  # idempotent
        with psycopg.connect(f"options=-csearch_path={schema}") as conn:
            assert conn.execute("SELECT count(*) FROM runs").fetchone() == (3,)
            assert conn.execute("SELECT fqe_value FROM generations").fetchone() == (-2.0,)
    finally:
        with psycopg.connect("", autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")
