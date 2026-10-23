"""Promoter: the last step of a generation (architecture: Bốn điều kiện thăng cấp, D-025).

Reads gold/promotion_decision/generation=<g>/. When all four conditions hold, the previous
models/current.json is copied to models/history/<promoted_at>.json, then current.json points at
the candidate v<g>; both go through fsspec (invariant 7). A rejected candidate changes nothing:
the current model keeps serving. A rerun after the promotion changes nothing either. The decision
must have been made against the model that is current now, or it is refused as stale.
Rollback (`promote --rollback`) comes with the promotions table in Postgres (milestone 8).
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


@dataclass(frozen=True)
class PromoteResult:
    status: Literal["promoted", "rejected", "unchanged"]
    generation: int
    candidate: str
    current: str | None  # serving after this step; None while native serves


def promote(lake: LakeLayout, generation: int, now: datetime | None = None) -> PromoteResult:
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
        return PromoteResult("unchanged", generation, candidate, serving)
    if decision["current_version"] != serving:
        raise RuntimeError(f"generation {generation} was judged against "
                           f"{decision['current_version'] or 'native'}, but "
                           f"{serving or 'native'} is current now")  # fmt: skip
    if not decision["promoted"]:
        return PromoteResult("rejected", generation, candidate, serving)

    model_dir = lake.model_dir(candidate)
    fs, path = url_to_fs(join(model_dir, METADATA_FILE))
    if not fs.exists(path):
        raise FileNotFoundError(f"{model_dir} holds no model to promote")
    metadata = ModelMetadata.model_validate_json(read_bytes(join(model_dir, METADATA_FILE)))
    if metadata.version != candidate:
        raise ValueError(f"{model_dir} holds metadata of {metadata.version}")
    promoted_at = now or datetime.now(UTC)
    if pointer is not None:  # keep the pointer being replaced (D-025)
        write_bytes(lake.history_pointer(promoted_at), read_bytes(lake.current_pointer()))
    new = CurrentPointer(version=candidate, generation=generation, promoted_at=promoted_at)
    write_bytes(lake.current_pointer(), new.model_dump_json(indent=2).encode())
    return PromoteResult("promoted", generation, candidate, candidate)
