"""Promoter: the last step of a generation (architecture: Bốn điều kiện thăng cấp, D-025).

Reads gold/promotion_decision/generation=<g>/. When all four conditions hold, the previous
models/current.json is copied to models/history/<promoted_at>.json, then current.json points at
the candidate v<g>; both go through fsspec (invariant 7). A rejected candidate changes nothing:
the current model keeps serving. A rerun after the promotion changes nothing either. The decision
must have been made against the model that is current now, or it is refused as stale.

Rollback (`promote --rollback <version>`, D-025) points current.json back at a version that was
current before, without an exam: the only exception to "every model passes the exam", so it needs
the promotions table in Postgres for its reason and refuses to run without it (D-041). With a
registry, every step also brings the models and promotions tables in line with the bucket
(D-042); the bucket is written first and stays the source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from fsspec.core import url_to_fs

from intellilight_core.model import (
    METADATA_FILE,
    CurrentPointer,
    ModelMetadata,
    read_current,
)
from intellilight_core.schema import validate
from intellilight_core.storage import (
    LakeLayout,
    has_success,
    join,
    read_bytes,
    read_parquet,
    write_bytes,
)

from .registry import Promotion, Registry


@dataclass(frozen=True)
class PromoteResult:
    status: Literal["promoted", "rejected", "unchanged", "rolled_back"]
    generation: int
    candidate: str
    current: str | None  # serving after this step; None while native serves


def _metadata(lake: LakeLayout, version: str) -> ModelMetadata:
    model_dir = lake.model_dir(version)
    fs, path = url_to_fs(join(model_dir, METADATA_FILE))
    if not fs.exists(path):
        raise FileNotFoundError(f"{model_dir} holds no model to promote")
    metadata = ModelMetadata.model_validate_json(read_bytes(join(model_dir, METADATA_FILE)))
    if metadata.version != version:
        raise ValueError(f"{model_dir} holds metadata of {metadata.version}")
    return metadata


def _point_at(lake: LakeLayout, pointer: CurrentPointer) -> None:
    """Keep the pointer being replaced in models/history/<promoted_at>.json, then replace it."""
    if read_current(lake) is not None:
        write_bytes(lake.history_pointer(pointer.promoted_at), read_bytes(lake.current_pointer()))
    write_bytes(lake.current_pointer(), pointer.model_dump_json(indent=2).encode())


def _promotion(
    lake: LakeLayout,
    pointer: CurrentPointer,
    kind: Literal["promote", "rollback"] = "promote",
    reason: str | None = None,
) -> Promotion:
    """The promotions row of a pointer; the one it replaced sits in history at the same stamp."""
    fs, path = url_to_fs(lake.history_pointer(pointer.promoted_at))
    previous = None
    if fs.exists(path):
        previous = CurrentPointer.model_validate_json(
            read_bytes(lake.history_pointer(pointer.promoted_at))
        ).version
    return Promotion(kind, pointer.version, pointer.generation, previous, reason,
                     pointer.promoted_at)  # fmt: skip


def promote(
    lake: LakeLayout,
    generation: int,
    now: datetime | None = None,
    registry: Registry | None = None,
) -> PromoteResult:
    out = lake.gold_dir("promotion_decision", generation)
    if not has_success(out):
        raise FileNotFoundError(f"{out} is incomplete; run analytics for generation {generation}")
    table = read_parquet("promotion_decision", out)
    validate("promotion_decision", table)
    if table.num_rows != 1:
        raise ValueError(f"{out} holds {table.num_rows} decisions, expected one")
    decision = table.to_pylist()[0]
    candidate = decision["candidate_version"]
    pointer = read_current(lake)
    serving = None if pointer is None else pointer.version
    if pointer is not None and (pointer.version, pointer.generation) == (candidate, generation):
        if registry is not None:  # fills in a row the registry missed
            registry.make_current(_metadata(lake, candidate), _promotion(lake, pointer))
        return PromoteResult("unchanged", generation, candidate, serving)
    if decision["current_version"] != serving:
        raise RuntimeError(f"generation {generation} was judged against "
                           f"{decision['current_version'] or 'native'}, but "
                           f"{serving or 'native'} is current now")  # fmt: skip
    if not decision["promoted"]:
        if registry is not None:
            fs, path = url_to_fs(join(lake.model_dir(candidate), METADATA_FILE))
            if fs.exists(path):
                registry.reject(_metadata(lake, candidate))
        return PromoteResult("rejected", generation, candidate, serving)

    metadata = _metadata(lake, candidate)
    new = CurrentPointer(version=candidate, generation=generation,
                         promoted_at=now or datetime.now(UTC))  # fmt: skip
    _point_at(lake, new)
    if registry is not None:
        registry.make_current(metadata, _promotion(lake, new))
    return PromoteResult("promoted", generation, candidate, candidate)


def been_current(lake: LakeLayout) -> set[str]:
    """Versions models/current.json has pointed at: the current one and those in history."""
    versions = set()
    pointer = read_current(lake)
    if pointer is not None:
        versions.add(pointer.version)
    fs, path = url_to_fs(join(lake.root, "models", "history"))
    if fs.exists(path):
        for item in fs.ls(path, detail=False):
            with fs.open(item, "rb") as f:
                versions.add(CurrentPointer.model_validate_json(f.read()).version)
    return versions


def rollback(
    lake: LakeLayout,
    version: str,
    reason: str,
    registry: Registry | None,
    now: datetime | None = None,
) -> PromoteResult:
    """Point current.json back at a version that was current before, with a recorded reason."""
    if registry is None:
        raise RuntimeError("rollback records its reason in the promotions table: set PGHOST and "
                           "the other PG* variables of the Postgres registry")  # fmt: skip
    if not reason.strip():
        raise ValueError("a rollback needs a reason")
    registry.check()  # before the bucket changes, so the reason cannot be lost
    pointer = read_current(lake)
    if pointer is not None and pointer.version == version:
        raise ValueError(f"{version} is already current")
    if version not in been_current(lake):
        raise ValueError(f"{version} was never current; only a version that passed an exam can "
                         "come back without one")  # fmt: skip
    metadata = _metadata(lake, version)
    new = CurrentPointer(version=version, generation=metadata.generation,
                         promoted_at=now or datetime.now(UTC))  # fmt: skip
    _point_at(lake, new)
    registry.make_current(metadata, _promotion(lake, new, "rollback", reason.strip()))
    return PromoteResult("rolled_back", metadata.generation, version, version)
