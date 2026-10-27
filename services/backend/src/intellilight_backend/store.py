"""The Postgres tables the web reads and the overrides it writes (intellilight_core.webdb;
D-026, D-046). Connections use the libpq variables from a Secret (invariant 10)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from intellilight_core.webdb import LIVE_STATE_SQL, OVERRIDES_SQL, STREAM_SQL, SYNC_SQL

# The latest window of each light still being updated, and the last alerts (D-033, D-047)
CONGESTION_SQL = (
    "SELECT DISTINCT ON (tls_id) tls_id, window_start, run_id, sim_window_start, level, colour, "
    "replayed, n_points, updated_at FROM live_congestion "
    "WHERE updated_at > now() - interval '10 minutes' ORDER BY tls_id, window_start DESC"
)
ALERTS_SQL = "SELECT * FROM alerts ORDER BY created_at DESC, tls_id LIMIT 50"
# One statement, so an alert is marked if and only if its override is written: each alert
# without override_at puts exactly its own tls_id on native until the end of its third window
# plus the override span, in simulated seconds (until_sim_time, D-026).
APPLY_ALERTS_SQL = """
WITH taken AS (
    UPDATE alerts SET override_at = now() WHERE override_at IS NULL
    RETURNING tls_id, run_id, sim_window_start, level
)
INSERT INTO overrides (tls_id, reason, until, until_sim_time)
SELECT tls_id, format('auto: jam alert, level %%s in %%s', round(level::numeric, 2), run_id),
       NULL, sim_window_start + %(window_s)s + %(override_sim_s)s
FROM taken
RETURNING tls_id, reason, until, until_sim_time
"""


class PostgresStore:
    def __init__(self, conninfo: str = "") -> None:
        self.conninfo = conninfo

    def _query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(self.conninfo, connect_timeout=5, row_factory=dict_row) as conn:
            return conn.execute(sql, params).fetchall()

    def create_tables(self) -> None:
        import psycopg

        with psycopg.connect(self.conninfo, connect_timeout=10) as conn:
            conn.execute(OVERRIDES_SQL + SYNC_SQL + LIVE_STATE_SQL + STREAM_SQL)

    def generations(self) -> list[dict[str, Any]]:
        return self._query("SELECT * FROM generations ORDER BY generation")

    def generation(self, generation: int) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM generations WHERE generation = %s", (generation,))
        if not rows:
            return None
        g = (generation,)
        return {
            **rows[0],
            "kpi": self._query("SELECT * FROM kpi_summary WHERE generation = %s "
                               "ORDER BY role, demand", g),
            "runs": self._query("SELECT * FROM runs WHERE generation = %s ORDER BY run_id", g),
            "hotspot": self._query("SELECT * FROM hotspot_summary WHERE generation = %s "
                                   "ORDER BY role, tls_id, window_start", g),
        }  # fmt: skip

    def live_state(self) -> list[dict[str, Any]]:
        return self._query("SELECT * FROM live_state ORDER BY tls_id")

    def overrides(self) -> list[dict[str, Any]]:
        return self._query("SELECT tls_id, reason, until, until_sim_time FROM overrides "
                           "ORDER BY tls_id")  # fmt: skip

    def add_override(self, tls_id: str, reason: str, until: datetime | None,
                     until_sim_time: int | None) -> dict[str, Any]:  # fmt: skip
        return self._query("INSERT INTO overrides (tls_id, reason, until, until_sim_time) "
                           "VALUES (%s, %s, %s, %s) RETURNING *",
                           (tls_id, reason, until, until_sim_time))[0]  # fmt: skip

    def congestion(self) -> list[dict[str, Any]]:
        return self._query(CONGESTION_SQL)

    def alerts(self) -> list[dict[str, Any]]:
        return self._query(ALERTS_SQL)

    def apply_alerts(self, override_sim_s: int, window_s: int) -> list[dict[str, Any]]:
        return self._query(APPLY_ALERTS_SQL, {"window_s": window_s,
                                              "override_sim_s": override_sim_s})  # fmt: skip

    def remove_override(self, tls_id: str) -> int:
        return len(self._query("DELETE FROM overrides WHERE tls_id = %s RETURNING tls_id",
                               (tls_id,)))  # fmt: skip
