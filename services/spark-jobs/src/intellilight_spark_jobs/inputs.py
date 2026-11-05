"""Inputs of the batch jobs: complete runs of a generation manifest, their bronze tables, and the
static tables of their maps (architecture: Silver và gold; invariant 8).

Spark does not filter on marker files, so the runs are listed first: those of the manifest whose
bronze directories all have _SUCCESS, and the finished Live rounds under bronze/live/. Every join
with a static table goes through map_id, taken from run_meta.scenario_id, and (lane_id, tls_id)
for lanes.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

import pyarrow.parquet as pq
from fsspec.core import url_to_fs
from pyspark.sql import DataFrame, SparkSession

from intellilight_core.ids import Stage, parse_run_id, parse_scenario_id
from intellilight_core.storage import LakeLayout, has_success, join, read_bytes, read_parquet

from .session import hadoop_path


@dataclass(frozen=True)
class RunRef:
    """A run to read: a manifest run of a generation, or a Live round (day set)."""

    run_id: str
    generation: int = 0
    day: date | None = None

    @property
    def source(self) -> str:
        """gold.transitions.source of its lessons (D-032)."""
        return "sim" if self.day is None else "live"

    def dir(self, lake: LakeLayout, table: str) -> str:
        if self.day is None:
            return lake.bronze_run_dir(table, self.generation, self.run_id)
        return lake.bronze_live_dir(table, self.day, self.run_id)


def complete_runs(
    lake: LakeLayout, generation: int, stages: Iterable[Stage], tables: Iterable[str]
) -> list[str]:
    """Runs of the generation manifest in `stages` with _SUCCESS in every table, by run_id."""
    stages, tables = tuple(stages), tuple(tables)
    manifest = json.loads(read_bytes(lake.manifest(generation)))
    run_ids = sorted(entry["run_id"] for entry in manifest.values())
    return [
        run_id
        for run_id in run_ids
        if parse_run_id(run_id)[1] in stages
        and all(has_success(lake.bronze_run_dir(t, generation, run_id)) for t in tables)
    ]


def complete_live_rounds(lake: LakeLayout, tables: Iterable[str]) -> list[RunRef]:
    """Live rounds with _SUCCESS in every table, by run_id; a round still running has none and
    a round stopped midway writes nothing (D-043)."""
    tables = tuple(tables)
    fs, root = url_to_fs(join(lake.bronze_live_root(), "run_meta"))
    refs = []
    for path in fs.glob(f"{root}/date=*/run_id=*"):
        day, run_id = path.rstrip("/").split("/")[-2:]
        ref = RunRef(run_id.removeprefix("run_id="), day=date.fromisoformat(day[len("date=") :]))
        if all(has_success(ref.dir(lake, t)) for t in tables):
            refs.append(ref)
    return sorted(refs, key=lambda r: r.run_id)


def read_bronze(spark: SparkSession, lake: LakeLayout, table: str, runs: list[RunRef]) -> DataFrame:
    dirs = [hadoop_path(run.dir(lake, table)) for run in runs]
    return spark.read.option("recursiveFileLookup", "true").parquet(*dirs)


def run_maps(lake: LakeLayout, runs: list[RunRef]) -> list[tuple[str, str, str]]:
    """(run_id, map_id, source) from each run's run_meta."""
    out = []
    for run in runs:
        meta = read_parquet("run_meta", run.dir(lake, "run_meta"))
        out.append((run.run_id, parse_scenario_id(meta["scenario_id"][0].as_py())[0], run.source))
    return out


def static_tables(
    spark: SparkSession, lake: LakeLayout, runs: list[RunRef]
) -> tuple[DataFrame, DataFrame, DataFrame]:
    """run_id -> map_id and source, and dim_tls / dim_lane of those maps with map_id."""
    run_map = run_maps(lake, runs)
    tls_rows, lane_rows = [], []
    for map_id in sorted({m for _, m, _ in run_map}):
        static = lake.static_dir(map_id)
        if not has_success(static):
            raise FileNotFoundError(f"{static} is incomplete; run make map-static first")
        for name, rows in (("dim_tls", tls_rows), ("dim_lane", lane_rows)):
            table = pq.read_table(io.BytesIO(read_bytes(join(static, f"{name}.parquet"))))
            rows += [{**r, "map_id": map_id} for r in table.to_pylist()]
    run_df = spark.createDataFrame(run_map, "run_id string, map_id string, source string")
    tls_df = spark.createDataFrame(
        [(r["map_id"], r["tls_id"], int(r["n_green_phases"])) for r in tls_rows],
        "map_id string, tls_id string, n_green_phases int",
    )
    lane_df = spark.createDataFrame(
        [(r["map_id"], r["lane_id"], r["tls_id"], r["role"], [int(p) for p in r["phases"]],
          list(r["detector_lanes"])) for r in lane_rows],
        "map_id string, lane_id string, tls_id string, role string, phases array<int>, "
        "detector_lanes array<string>",
    )  # fmt: skip
    return run_df, tls_df, lane_df
