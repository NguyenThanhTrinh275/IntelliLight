"""Lessons for the Trainer: gold.transitions of the last collection generations (architecture:
Nguồn dữ liệu cho mỗi thế hệ). The Trainer reads no other table, never exam logs (D-024)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.schema import validate
from intellilight_core.storage import LakeLayout, has_success, read_parquet


@dataclass(frozen=True)
class Lessons:
    obs: np.ndarray  # (n, dim) float32
    action: np.ndarray  # (n,) int64, 0 = KEEP, 1 = NEXT
    reward: np.ndarray  # (n,) float32, discounted over the n_steps grid points (D-015)
    next_obs: np.ndarray  # (n, dim) float32
    n_steps: np.ndarray  # (n,) int64, the bootstrap discount is gamma^n_steps (D-017)

    def __len__(self) -> int:
        return len(self.action)

    @property
    def dim(self) -> int:
        return int(self.obs.shape[1])

    @classmethod
    def from_table(cls, table: pa.Table) -> Lessons:
        def matrix(column: str) -> np.ndarray:
            col = table[column].combine_chunks()
            width = pc.list_value_length(col)[0].as_py() if len(col) else 0
            return col.flatten().to_numpy().astype(np.float32).reshape(len(col), width)

        return cls(
            obs=matrix("obs"),
            action=table["action_applied"].to_numpy().astype(np.int64),
            reward=table["reward"].to_numpy().astype(np.float32),
            next_obs=matrix("next_state"),
            n_steps=table["n_steps"].to_numpy().astype(np.int64),
        )


def load_lessons(
    lake: LakeLayout, generation: int, config: CoreConfig = CONFIG, source: str | None = None
) -> tuple[Lessons, list[int]]:
    """Lessons for the model of `generation`: transitions of the last train_generations before it.

    Returns the lessons and the generations they came from; a generation without a complete
    gold/transitions directory is skipped. `source` keeps the rows of one source only (FQE reads
    the live ones); a generation is listed when it has rows of that source.
    """
    tables, used = [], []
    for g in range(max(0, generation - config.train_generations), generation):
        out = lake.gold_dir("transitions", g)
        if has_success(out):
            table = read_parquet("transitions", out)
            validate("transitions", table)
            if source is not None:
                table = table.filter(pc.equal(table["source"], source))
            if table.num_rows:
                tables.append(table)
                used.append(g)
    if not tables:
        what = "gold/transitions" if source is None else f"{source} lessons"
        raise FileNotFoundError(f"no {what} before generation {generation}")
    table = pa.concat_tables(tables)
    sizes = pc.unique(pc.list_value_length(table["obs"])).to_pylist()
    if len(sizes) != 1:
        raise ValueError(f"lessons mix state sizes {sizes}: the state contract changed")
    return Lessons.from_table(table), used
