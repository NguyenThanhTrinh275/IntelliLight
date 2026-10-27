"""The Postgres tables the web reads and the overrides it writes (intellilight_core.webdb;
D-026, D-046). Connections use the libpq variables from a Secret (invariant 10)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from intellilight_core.webdb import LIVE_STATE_SQL, OVERRIDES_SQL, SYNC_SQL


class PostgresStore:
    def __init__(self, conninfo: str = "") -> None:
        self.conninfo = conninfo

    def _query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(self.conninfo, connect_timeout=5, row_factory=dict_row) as conn:
            return conn.execute(sql, params).fetchall()

    def create_tables(self) -> None:
        import psycopg

        with psycopg.connect(self.conninfo, connect_timeout=10) as conn:
            conn.execute(OVERRIDES_SQL + SYNC_SQL + LIVE_STATE_SQL)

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

    def remove_override(self, tls_id: str) -> int:
        return len(self._query("DELETE FROM overrides WHERE tls_id = %s RETURNING tls_id",
                               (tls_id,)))  # fmt: skip
