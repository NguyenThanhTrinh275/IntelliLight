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
from intellilight_trainer.promote import promote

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
