"""Inputs of the batch jobs: complete runs of a generation manifest, their bronze tables, and the
static tables of their maps (architecture: Silver và gold; invariant 8).

Spark does not filter on marker files, so the runs are listed first: those of the manifest whose
bronze directories all have _SUCCESS. Every join with a static table goes through map_id, taken
from run_meta.scenario_id, and (lane_id, tls_id) for lanes.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterable

import pyarrow.parquet as pq
from pyspark.sql import DataFrame, SparkSession

from intellilight_core.ids import Stage, parse_run_id, parse_scenario_id
from intellilight_core.storage import LakeLayout, has_success, join, read_bytes, read_parquet

from .session import hadoop_path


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


def read_bronze(
    spark: SparkSession, lake: LakeLayout, table: str, generation: int, run_ids: list[str]
) -> DataFrame:
    dirs = [hadoop_path(lake.bronze_run_dir(table, generation, r)) for r in run_ids]
    return spark.read.option("recursiveFileLookup", "true").parquet(*dirs)


def run_maps(lake: LakeLayout, generation: int, run_ids: list[str]) -> list[tuple[str, str]]:
    """(run_id, map_id) from each run's run_meta."""
    out = []
    for run_id in run_ids:
        meta = read_parquet("run_meta", lake.bronze_run_dir("run_meta", generation, run_id))
        out.append((run_id, parse_scenario_id(meta["scenario_id"][0].as_py())[0]))
    return out


def static_tables(
    spark: SparkSession, lake: LakeLayout, run_ids: list[str], generation: int
) -> tuple[DataFrame, DataFrame, DataFrame]:
    """run_id -> map_id, and dim_tls / dim_lane of those maps with map_id."""
    run_map = run_maps(lake, generation, run_ids)
    tls_rows, lane_rows = [], []
    for map_id in sorted({m for _, m in run_map}):
        static = lake.static_dir(map_id)
        if not has_success(static):
            raise FileNotFoundError(f"{static} is incomplete; run make map-static first")
        for name, rows in (("dim_tls", tls_rows), ("dim_lane", lane_rows)):
            table = pq.read_table(io.BytesIO(read_bytes(join(static, f"{name}.parquet"))))
            rows += [{**r, "map_id": map_id} for r in table.to_pylist()]
    run_df = spark.createDataFrame(run_map, "run_id string, map_id string")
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
