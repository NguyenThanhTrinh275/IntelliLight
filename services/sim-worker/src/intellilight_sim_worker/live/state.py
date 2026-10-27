"""live_state for the web (architecture: Live Simulator, ảnh chụp cho Backend; D-046).

Every live_state_every_s simulated seconds the round hands one row per light to on_state: the
link (cloud, fallback, or native for a light bound native that never asks), the program it runs,
why (mode), the model version of its last answer and the mean queue_ratio of its incoming lanes.
PostgresLiveState upserts them, one row per light, so the Backend reads the latest state without
following the round. A failed write is logged and dropped: Postgres never stops the simulation.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from typing import Any

from intellilight_core.webdb import LIVE_STATE_COLUMNS, LIVE_STATE_SQL

log = logging.getLogger(__name__)

UPSERT_SQL = (
    f"INSERT INTO live_state ({', '.join(LIVE_STATE_COLUMNS)}, updated_at) "
    f"VALUES ({', '.join(['%s'] * len(LIVE_STATE_COLUMNS))}, now()) "
    "ON CONFLICT (tls_id) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in (*LIVE_STATE_COLUMNS[1:], "updated_at"))
)


class PostgresLiveState:
    def __init__(self, conninfo: str = "", connect: Callable[[], Any] | None = None) -> None:
        self.conninfo = conninfo
        self._connect = connect
        self._created = False
        self.failures = 0

    def connect(self):
        if self._connect is not None:
            return self._connect()
        import psycopg

        return psycopg.connect(self.conninfo, connect_timeout=2)

    def __call__(self, sim_time: int, rows: Sequence[dict[str, Any]]) -> None:
        try:
            with self.connect() as conn:
                if not self._created:
                    conn.execute(LIVE_STATE_SQL)
                    self._created = True
                conn.cursor().executemany(
                    UPSERT_SQL, [tuple(r[c] for c in LIVE_STATE_COLUMNS) for r in rows]
                )
        except Exception as exc:  # noqa: BLE001 - the simulation goes on without the web
            self.failures += 1
            if self.failures == 1 or self.failures % 100 == 0:
                log.warning("live_state not written at %s s (%d failures): %s", sim_time,
                            self.failures, exc)  # fmt: skip


def live_state_from_env() -> PostgresLiveState | None:
    return PostgresLiveState() if os.environ.get("PGHOST") else None
