"""The overrides table in Postgres (architecture: Ghi đè về native; D-026).

A row puts a light back on its native program until its end: `until` in real time for an
operator's override, `until_sim_time` in simulated time for an automatic one. The service reads
the table every overrides_reload_s into a snapshot in memory; a failed read keeps the last
snapshot, never blocks a request, and shows up as overrides_stale_seconds. Without PGHOST there
is no table and nothing is overridden.

The service only reads; SCHEMA_SQL is applied by `init-db` (an init container) and the writers
(Backend, milestones 11 and 12).
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger(__name__)

PG_HOST_ENV = "PGHOST"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS overrides (
    tls_id          text NOT NULL,
    reason          text NOT NULL,
    until           timestamptz,
    until_sim_time  integer CHECK (until_sim_time >= 0)
);
CREATE INDEX IF NOT EXISTS overrides_tls_id ON overrides (tls_id);
"""
SELECT_SQL = "SELECT tls_id, reason, until, until_sim_time FROM overrides"


@dataclass(frozen=True)
class Override:
    tls_id: str
    reason: str
    until: datetime | None
    until_sim_time: int | None

    def active(self, now: datetime, sim_time: int | None) -> bool:
        """Ended once an end that is set has passed; an unknown sim_time keeps it (stay native)."""
        if self.until is not None and now >= self.until:
            return False
        return not (
            self.until_sim_time is not None and sim_time is not None
            and sim_time >= self.until_sim_time
        )  # fmt: skip


Source = Callable[[], list[Override]]


class OverrideCache:
    def __init__(self, source: Source | None, started: datetime | None = None) -> None:
        self.source = source  # None: no Postgres, nothing is ever overridden
        self._by_light: dict[str, tuple[Override, ...]] = {}
        self._read_at = started
        self._lock = threading.Lock()

    def refresh(self, now: datetime) -> bool:
        """Read the table; on failure keep the last snapshot and return False."""
        if self.source is None:
            return True
        try:
            rows = self.source()
        except Exception:
            log.exception("reading overrides failed; the last snapshot stays in use")
            return False
        by_light: dict[str, list[Override]] = {}
        for row in rows:
            by_light.setdefault(row.tls_id, []).append(row)
        with self._lock:
            self._by_light = {k: tuple(v) for k, v in by_light.items()}
            self._read_at = now
        return True

    def active(self, tls_id: str, now: datetime, sim_time: int | None) -> Override | None:
        return next((o for o in self._by_light.get(tls_id, ()) if o.active(now, sim_time)), None)

    def stale_seconds(self, now: datetime) -> float:
        """Age of the snapshot in use; 0 without Postgres."""
        if self.source is None or self._read_at is None:
            return 0.0
        return max(0.0, (now - self._read_at).total_seconds())


class PostgresOverrides:
    """Reads the table with the PG* environment (invariant 10: the password is a Secret)."""

    def __init__(self, conninfo: str = "", timeout_s: int = 2) -> None:
        self.conninfo = conninfo
        self.timeout_s = timeout_s

    def __call__(self) -> list[Override]:
        import psycopg

        with psycopg.connect(self.conninfo, connect_timeout=self.timeout_s) as conn:
            return [Override(*row) for row in conn.execute(SELECT_SQL).fetchall()]

    def create_table(self) -> None:
        import psycopg

        with psycopg.connect(self.conninfo, connect_timeout=10) as conn:
            conn.execute(SCHEMA_SQL)


def overrides_from_env() -> PostgresOverrides | None:
    return PostgresOverrides() if os.environ.get(PG_HOST_ENV) else None
