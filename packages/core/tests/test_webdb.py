"""The Postgres tables of the web: every column a writer fills exists in its CREATE (D-046)."""

from __future__ import annotations

import re

import pytest

from intellilight_core import webdb


def _columns(sql: str, table: str) -> list[str]:
    body = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);", sql, re.DOTALL)
    assert body, table
    return [line.split()[0] for line in body.group(1).strip().splitlines()
            if line.strip() and not line.strip().startswith("PRIMARY KEY")]  # fmt: skip


@pytest.mark.parametrize("table", list(webdb.SYNC_TABLES))
def test_sync_columns_exist(table: str) -> None:
    columns = _columns(webdb.SYNC_SQL, table)
    assert set(webdb.SYNC_TABLES[table]) <= set(columns)
    assert all(c in ("synced_at",) or c in webdb.SYNC_TABLES[table] for c in columns)


def test_live_state_columns_exist() -> None:
    assert _columns(webdb.LIVE_STATE_SQL, "live_state") == [*webdb.LIVE_STATE_COLUMNS,
                                                            "updated_at"]  # fmt: skip


def test_streaming_tables() -> None:
    """Keyed by (tls_id, window_start) so a rerun of a micro-batch writes nothing twice (D-033)."""
    assert _columns(webdb.STREAM_SQL, "live_congestion") == [*webdb.LIVE_CONGESTION_COLUMNS,
                                                             "updated_at"]  # fmt: skip
    assert _columns(webdb.STREAM_SQL, "alerts") == [*webdb.ALERT_COLUMNS, "created_at",
                                                    "override_at"]  # fmt: skip
    for table in ("live_congestion", "alerts"):
        assert re.search(rf"{table} \(.*PRIMARY KEY \(tls_id, window_start\)", webdb.STREAM_SQL,
                         re.DOTALL)  # fmt: skip


def test_overrides_keep_the_d026_columns() -> None:
    assert _columns(webdb.OVERRIDES_SQL, "overrides") == ["tls_id", "reason", "until",
                                                          "until_sim_time"]  # fmt: skip
