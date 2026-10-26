"""The SQL of the Postgres registry, against a real database when PGHOST points at one (a
throwaway Postgres container, or the one of the kind cluster); skipped otherwise."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from intellilight_core.model import ModelMetadata, state_contract
from intellilight_trainer.registry import PostgresRegistry, Promotion

pytestmark = pytest.mark.skipif(not os.environ.get("PGHOST"), reason="needs a Postgres (PGHOST)")

T1 = datetime(2026, 10, 23, 9, 0, tzinfo=UTC)
T2 = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)
T3 = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)


@pytest.fixture
def registry():
    import psycopg

    schema = f"test_{uuid4().hex[:12]}"
    with psycopg.connect("", autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    yield PostgresRegistry(f"options=-csearch_path={schema}")
    with psycopg.connect("", autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")


def _rows(registry: PostgresRegistry, sql: str) -> list[tuple]:
    with registry._connect() as conn:
        return conn.execute(sql).fetchall()


def _meta(version: str, generation: int) -> ModelMetadata:
    return ModelMetadata.create(version, generation, "discrete_cql", state_contract(3))


def test_statuses_and_promotions(registry: PostgresRegistry) -> None:
    import psycopg

    registry.check()
    for v, g in (("v1", 1), ("v2", 2)):
        registry.add_candidate(_meta(v, g))
    registry.add_candidate(_meta("v1", 1))  # a rerun adds nothing
    registry.make_current(_meta("v1", 1), Promotion("promote", "v1", 1, None, None, T1))
    registry.reject(_meta("v2", 2))
    registry.reject(_meta("v1", 1))  # only a candidate can be rejected
    registry.make_current(_meta("v2", 2), Promotion("rollback", "v2", 2, "v1", "test", T2))
    registry.make_current(_meta("v2", 2), Promotion("rollback", "v2", 2, "v1", "test", T2))
    assert _rows(registry, "SELECT version, status FROM models ORDER BY version") == [
        ("v1", "retired"), ("v2", "current"),
    ]  # fmt: skip
    assert _rows(registry, "SELECT kind, version, generation, previous_version, reason, "
                           "promoted_at FROM promotions ORDER BY id") == [
        ("promote", "v1", 1, None, None, T1), ("rollback", "v2", 2, "v1", "test", T2),
    ]  # fmt: skip
    with pytest.raises(psycopg.errors.CheckViolation):  # a rollback always has a reason
        registry.make_current(_meta("v1", 1), Promotion("rollback", "v1", 1, "v2", " ", T3))
