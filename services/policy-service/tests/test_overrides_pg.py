"""The overrides SQL against a real database when PGHOST points at one; skipped otherwise."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from intellilight_policy_service.overrides import Override, PostgresOverrides

pytestmark = pytest.mark.skipif(not os.environ.get("PGHOST"), reason="needs a Postgres (PGHOST)")

UNTIL = datetime(2026, 10, 27, 9, 10, tzinfo=UTC)


@pytest.fixture
def source():
    import psycopg

    schema = f"test_{uuid4().hex[:12]}"
    with psycopg.connect("", autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    yield PostgresOverrides(f"options=-csearch_path={schema}")
    with psycopg.connect("", autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")


def test_create_then_read(source: PostgresOverrides) -> None:
    import psycopg

    source.create_table()
    source.create_table()  # init-db runs on every pod start
    assert source() == []
    with psycopg.connect(source.conninfo) as conn:
        conn.execute("INSERT INTO overrides VALUES ('A', 'manual', %s, NULL), "
                     "('B', 'jam', NULL, 1200)", (UNTIL,))  # fmt: skip
    assert sorted(source(), key=lambda o: o.tls_id) == [
        Override("A", "manual", UNTIL, None), Override("B", "jam", None, 1200),
    ]  # fmt: skip
