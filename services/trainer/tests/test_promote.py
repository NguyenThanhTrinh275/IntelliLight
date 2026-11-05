"""Promoter: promotion_decision in, models/current.json and models/history/ out (architecture:
Bốn điều kiện thăng cấp, D-025)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pyarrow as pa
import pytest
from fsspec.core import url_to_fs

from intellilight_core.model import CurrentPointer, ModelMetadata, read_current, state_contract
from intellilight_core.schema import GOLD_SCHEMAS
from intellilight_core.storage import (
    LakeLayout,
    join,
    mark_success,
    read_bytes,
    write_bytes,
    write_parquet,
)
from intellilight_trainer.promote import promote, rollback
from intellilight_trainer.registry import Promotion

T1 = datetime(2026, 10, 23, 9, 0, tzinfo=UTC)
T2 = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)


def _decision(lake: LakeLayout, generation: int, current: str | None, promoted: bool) -> None:
    row: dict[str, Any] = {
        "generation": generation, "candidate_version": f"v{generation}",
        "current_version": current, "wait_ci_high": -0.05 if promoted else 0.02,
        "wait_ok": promoted, "arrival_drop_pp": 0.1, "arrival_ok": True,
        "teleports_candidate": 0, "teleports_current": 0, "teleport_limit": 5.0,
        "teleport_ok": True, "n_bad_cells": 0, "node_ok": True, "promoted": promoted,
    }  # fmt: skip
    out = lake.gold_dir("promotion_decision", generation)
    table = pa.Table.from_pylist([row], schema=GOLD_SCHEMAS["promotion_decision"])
    write_parquet("promotion_decision", table, out)
    mark_success(out)


def _model(lake: LakeLayout, version: str, generation: int) -> None:
    metadata = ModelMetadata.create(version, generation, "discrete_cql", state_contract(3))
    write_bytes(join(lake.model_dir(version), "metadata.json"), metadata.model_dump_json().encode())


@pytest.fixture
def lake() -> LakeLayout:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    for g in (1, 2, 3):
        _model(lake, f"v{g}", g)
    return lake


def _history(lake: LakeLayout) -> list[str]:
    fs, path = url_to_fs(join(lake.root, "models", "history"))
    return sorted(fs.ls(path, detail=False)) if fs.exists(path) else []


def test_first_promotion_replaces_native(lake: LakeLayout) -> None:
    _decision(lake, 1, None, True)
    result = promote(lake, 1, now=T1)
    assert result.status == "promoted"
    assert read_current(lake) == CurrentPointer(version="v1", generation=1, promoted_at=T1)
    assert _history(lake) == []  # native had no current.json to keep


def test_promotion_keeps_the_previous_pointer(lake: LakeLayout) -> None:
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1)
    first = read_bytes(lake.current_pointer())
    _decision(lake, 2, "v1", True)
    assert promote(lake, 2, now=T2).status == "promoted"
    assert read_current(lake).version == "v2"  # type: ignore[union-attr]
    history = _history(lake)
    assert [h.rsplit("/", 1)[-1] for h in history] == ["2026-10-30T09:00:00Z.json"]
    assert read_bytes(lake.history_pointer(T2)) == first


def test_rejected_candidate_changes_nothing(lake: LakeLayout) -> None:
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1)
    before = read_bytes(lake.current_pointer())
    _decision(lake, 2, "v1", False)
    assert promote(lake, 2, now=T2).status == "rejected"
    assert read_bytes(lake.current_pointer()) == before and _history(lake) == []


def test_rerun_is_a_no_op(lake: LakeLayout) -> None:
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1)
    assert promote(lake, 1, now=T2).status == "unchanged"
    assert read_current(lake).promoted_at == T1  # type: ignore[union-attr]


def test_a_stale_decision_is_refused(lake: LakeLayout) -> None:
    # generation 3 was judged against v1, but v2 has been promoted since
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1)
    _decision(lake, 2, "v1", True)
    promote(lake, 2, now=T2)
    _decision(lake, 3, "v1", True)
    with pytest.raises(RuntimeError, match="v2"):
        promote(lake, 3)


def test_missing_decision_or_model_is_refused(lake: LakeLayout) -> None:
    with pytest.raises(FileNotFoundError, match="promotion_decision"):
        promote(lake, 1)
    _decision(lake, 4, None, True)  # there is no models/v4/
    with pytest.raises(FileNotFoundError, match="v4"):
        promote(lake, 4)


class MemoryRegistry:
    """The models and promotions tables, as the Postgres registry keeps them (D-042)."""

    def __init__(self) -> None:
        self.models: dict[str, str] = {}
        self.promotions: dict[tuple[str, datetime], Promotion] = {}
        self.checked = False

    def check(self) -> None:
        self.checked = True

    def add_candidate(self, metadata: ModelMetadata) -> None:
        self.models.setdefault(metadata.version, "candidate")

    def reject(self, metadata: ModelMetadata) -> None:
        if self.models.get(metadata.version, "candidate") == "candidate":
            self.models[metadata.version] = "rejected"

    def make_current(self, metadata: ModelMetadata, promotion: Promotion) -> None:
        for version, status in self.models.items():
            if status == "current" and version != metadata.version:
                self.models[version] = "retired"
        self.models[metadata.version] = "current"
        self.promotions.setdefault((promotion.version, promotion.promoted_at), promotion)


T3 = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)


def test_promotions_are_recorded(lake: LakeLayout) -> None:
    registry = MemoryRegistry()
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1, registry=registry)
    _decision(lake, 2, "v1", False)
    promote(lake, 2, now=T2, registry=registry)
    _decision(lake, 3, "v1", True)
    promote(lake, 3, now=T3, registry=registry)
    assert registry.models == {"v1": "retired", "v2": "rejected", "v3": "current"}
    assert list(registry.promotions.values()) == [
        Promotion("promote", "v1", 1, None, None, T1),
        Promotion("promote", "v3", 3, "v1", None, T3),
    ]


def test_a_rerun_records_a_promotion_the_registry_missed(lake: LakeLayout) -> None:
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1)
    _decision(lake, 2, "v1", True)
    promote(lake, 2, now=T2)  # Postgres was not reachable when v2 was promoted
    registry = MemoryRegistry()
    assert promote(lake, 2, now=T3, registry=registry).status == "unchanged"
    assert registry.models == {"v2": "current"}
    assert list(registry.promotions.values()) == [Promotion("promote", "v2", 2, "v1", None, T2)]
    promote(lake, 2, now=T3, registry=registry)
    assert len(registry.promotions) == 1  # recorded once


def _two_promotions(lake: LakeLayout, registry: MemoryRegistry) -> None:
    _decision(lake, 1, None, True)
    promote(lake, 1, now=T1, registry=registry)
    _decision(lake, 2, "v1", True)
    promote(lake, 2, now=T2, registry=registry)


def test_rollback_to_a_version_that_was_current(lake: LakeLayout) -> None:
    registry = MemoryRegistry()
    _two_promotions(lake, registry)
    before = read_bytes(lake.current_pointer())
    result = rollback(lake, "v1", "v2 stalls the morning peak", registry, now=T3)
    assert result.status == "rolled_back" and result.current == "v1"
    assert read_current(lake) == CurrentPointer(version="v1", generation=1, promoted_at=T3)
    assert read_bytes(lake.history_pointer(T3)) == before  # the replaced pointer is kept
    assert registry.checked and registry.models == {"v1": "current", "v2": "retired"}
    assert registry.promotions[("v1", T3)] == Promotion(
        "rollback", "v1", 1, "v2", "v2 stalls the morning peak", T3
    )


def test_rollback_refusals(lake: LakeLayout) -> None:
    registry = MemoryRegistry()
    with pytest.raises(RuntimeError, match="Postgres"):
        rollback(lake, "v1", "reason", None)  # no promotions table, no rollback (D-041)
    _two_promotions(lake, registry)
    with pytest.raises(ValueError, match="never current"):
        rollback(lake, "v3", "reason", registry)  # v3 never passed an exam
    with pytest.raises(ValueError, match="already current"):
        rollback(lake, "v2", "reason", registry)
    with pytest.raises(ValueError, match="reason"):
        rollback(lake, "v1", "  ", registry)
    assert read_current(lake).version == "v2"  # type: ignore[union-attr]
