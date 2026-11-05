"""The overrides snapshot (D-026): a failed read keeps the last one and reports its age."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from intellilight_policy_service.overrides import SCHEMA_SQL, SELECT_SQL, Override, OverrideCache

T0 = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)


class Flaky:
    def __init__(self, rows: list[Override]) -> None:
        self.rows = rows
        self.fail = False

    def __call__(self) -> list[Override]:
        if self.fail:
            raise ConnectionError("postgres is down")
        return self.rows


def test_without_postgres_nothing_is_overridden_and_nothing_is_stale() -> None:
    cache = OverrideCache(None)
    assert cache.refresh(T0) is True
    assert cache.active("A", T0, None) is None
    assert cache.stale_seconds(T0 + timedelta(hours=1)) == 0.0


def test_a_failed_read_keeps_the_last_snapshot() -> None:
    source = Flaky([Override("A", "manual", None, None)])
    cache = OverrideCache(source)
    assert cache.refresh(T0) is True
    source.fail = True
    assert cache.refresh(T0 + timedelta(seconds=2)) is False
    assert cache.active("A", T0 + timedelta(seconds=2), None) is not None
    assert cache.stale_seconds(T0 + timedelta(seconds=7)) == pytest.approx(7.0)
    source.fail, source.rows = False, []
    assert cache.refresh(T0 + timedelta(seconds=8)) is True
    assert cache.active("A", T0 + timedelta(seconds=8), None) is None
    assert cache.stale_seconds(T0 + timedelta(seconds=9)) == pytest.approx(1.0)


def test_stale_counts_from_start_until_the_first_read() -> None:
    source = Flaky([])
    source.fail = True
    cache = OverrideCache(source, started=T0)
    assert cache.refresh(T0 + timedelta(seconds=3)) is False
    assert cache.stale_seconds(T0 + timedelta(seconds=3)) == pytest.approx(3.0)


@pytest.mark.parametrize(
    ("override", "sim_time", "active"),
    [
        (Override("A", "r", None, None), None, True),  # no end set: until removed
        (Override("A", "r", T0 + timedelta(seconds=1), None), None, True),
        (Override("A", "r", T0, None), None, False),
        (Override("A", "r", None, 600), 595, True),
        (Override("A", "r", None, 600), 600, False),
        (Override("A", "r", None, 600), None, True),  # sim time unknown: stay native
        (Override("A", "r", T0, 600), 100, False),  # either end set and passed ends it
    ],
)
def test_an_override_ends_when_its_end_passes(override, sim_time, active: bool) -> None:
    assert override.active(T0, sim_time) is active


def test_the_service_only_reads_overrides() -> None:
    assert SELECT_SQL.lstrip().upper().startswith("SELECT")
    assert "CREATE TABLE IF NOT EXISTS overrides" in SCHEMA_SQL
