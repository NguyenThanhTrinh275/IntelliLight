"""The models and promotions tables in Postgres (architecture: Postgres, Quay lui; D-041, D-042).

The bucket stays the only source of truth: models/<version>/ and models/current.json are written
first, then these tables are brought in line with them, idempotently, so a rerun fills in a row
a crash left out and Postgres can be rebuilt from the bucket. The connection uses the standard
libpq variables (PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD), set from a Kubernetes Secret
(invariant 10); without PGHOST there is no registry and only rollback refuses to run.

models: one row per trained version; status candidate -> current or rejected, and current ->
retired when another version becomes current. promotions: one row per pointer written to
models/current.json, kind promote or rollback, with the reason of a rollback; unique on
(version, promoted_at), the content of that pointer.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from intellilight_core.model import ModelMetadata

PG_HOST_ENV = "PGHOST"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS models (
    version     text PRIMARY KEY,
    generation  integer NOT NULL CHECK (generation >= 0),
    algo        text NOT NULL,
    status      text NOT NULL CHECK (status IN ('candidate', 'current', 'rejected', 'retired')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS promotions (
    id                bigserial PRIMARY KEY,
    kind              text NOT NULL CHECK (kind IN ('promote', 'rollback')),
    version           text NOT NULL REFERENCES models (version),
    generation        integer NOT NULL,
    previous_version  text,
    reason            text,
    promoted_at       timestamptz NOT NULL,
    UNIQUE (version, promoted_at),
    CHECK (kind = 'promote' OR (reason IS NOT NULL AND length(trim(reason)) > 0))
);
"""


@dataclass(frozen=True)
class Promotion:
    """A pointer written to models/current.json; previous_version is None while native served."""

    kind: Literal["promote", "rollback"]
    version: str
    generation: int
    previous_version: str | None
    reason: str | None
    promoted_at: datetime


class Registry(Protocol):
    def check(self) -> None:
        """Reach the database and create the tables if needed; raises when unreachable."""

    def add_candidate(self, metadata: ModelMetadata) -> None: ...

    def reject(self, metadata: ModelMetadata) -> None: ...

    def make_current(self, metadata: ModelMetadata, promotion: Promotion) -> None: ...


class PostgresRegistry:
    def __init__(self, conninfo: str = "") -> None:
        self.conninfo = conninfo  # empty: the PG* environment variables

    def _connect(self):
        import psycopg

        return psycopg.connect(self.conninfo, connect_timeout=10)

    def check(self) -> None:
        with self._connect() as conn:
            conn.execute(SCHEMA_SQL)

    def add_candidate(self, metadata: ModelMetadata) -> None:
        with self._connect() as conn:
            conn.execute(SCHEMA_SQL)
            conn.execute(
                "INSERT INTO models (version, generation, algo, status) "
                "VALUES (%s, %s, %s, 'candidate') ON CONFLICT (version) DO NOTHING",
                (metadata.version, metadata.generation, metadata.algo),
            )

    def reject(self, metadata: ModelMetadata) -> None:
        with self._connect() as conn:
            conn.execute(SCHEMA_SQL)
            conn.execute(
                "INSERT INTO models (version, generation, algo, status) "
                "VALUES (%s, %s, %s, 'rejected') ON CONFLICT (version) DO UPDATE "
                "SET status = 'rejected', updated_at = now() WHERE models.status = 'candidate'",
                (metadata.version, metadata.generation, metadata.algo),
            )

    def make_current(self, metadata: ModelMetadata, promotion: Promotion) -> None:
        with self._connect() as conn:  # one transaction
            conn.execute(SCHEMA_SQL)
            conn.execute(
                "UPDATE models SET status = 'retired', updated_at = now() "
                "WHERE status = 'current' AND version <> %s",
                (metadata.version,),
            )
            conn.execute(
                "INSERT INTO models (version, generation, algo, status) "
                "VALUES (%s, %s, %s, 'current') ON CONFLICT (version) DO UPDATE "
                "SET status = 'current', updated_at = now()",
                (metadata.version, metadata.generation, metadata.algo),
            )
            conn.execute(
                "INSERT INTO promotions (kind, version, generation, previous_version, reason, "
                "promoted_at) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (version, promoted_at) DO NOTHING",
                (promotion.kind, promotion.version, promotion.generation,
                 promotion.previous_version, promotion.reason, promotion.promoted_at),
            )  # fmt: skip


def registry_from_env() -> Registry | None:
    """The Postgres registry when PGHOST is set (on Kubernetes), else None (make loop)."""
    return PostgresRegistry() if os.environ.get(PG_HOST_ENV) else None
