"""Spark etl: bronze logs of a generation to gold.transitions (architecture: Từ log đến bài học,
D-011, D-015, D-016, D-038).

    python -m intellilight_spark_jobs.etl --generation 0 [--source sim+live] [--cluster]

A lesson is a decision point t (forced_reason null) of a collection run or a Live round, with t
in the measured
window, on a light with two green phases or more. Its next_state is the obs of the next decision
point t_next of the same light; its reward is the discounted sum of r(tau) over every grid point
tau in (t, t_next], with r built from REWARD_SPEC over the incoming lanes of the light, joined
on (lane_id, tls_id). Forced points are merged into the step; the last decision of each run and
light has no lesson. Only runs listed in the generation manifest whose bronze directories all
have _SUCCESS are read (architecture: Silver và gold; invariant 8).

Live rounds (architecture: Bốn thay đổi, D-046): every finished round under bronze/live/ that no
other generation has taken, with source = live. The rounds a generation takes are recorded in
gold/live_rounds/generation=<g>/rounds.json; a rerun keeps them and adds rounds finished since,
so a round feeds exactly one generation and the Trainer, which reads the last generations
together, never learns it twice. Its fallback and native rows are lessons like any other: the
action that happened, with prob 1 (D-043). --source picks sim, live or both (E8b, D-032).

E3 (D-050): --bench-share takes the first share of the collection runs in run_id order and
writes under bench/e3/ instead of gold/, so the measurement of Spark never changes the lessons;
it prints the seconds of the job body beside the run and row counts.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time

from fsspec.core import url_to_fs
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.ids import Stage
from intellilight_core.storage import (
    LakeLayout,
    join,
    lake_root_from_env,
    read_bytes,
    read_parquet,
    write_bytes,
)

from .inputs import RunRef, complete_live_rounds, complete_runs, read_bronze, static_tables
from .rewards import reward_spec, step_rewards
from .session import hadoop_path, job_session

INPUT_TABLES = ("signal_decision", "lane_obs", "run_meta")
LESSON_STAGES = (Stage.COLLECT,)  # exam and final-test logs never become lessons
SOURCES = ("sim", "live", "sim+live")
ROWS_PER_FILE = 600_000  # about 128 MB of Parquet per output file


def lesson_runs(lake: LakeLayout, generation: int) -> list[str]:
    """Complete collection runs of the generation manifest, in run_id order."""
    return complete_runs(lake, generation, LESSON_STAGES, INPUT_TABLES)


def _claimed(lake: LakeLayout) -> dict[int, list[str]]:
    """Live rounds already taken, by generation."""
    fs, root = url_to_fs(join(lake.root, "gold", "live_rounds"))
    out = {}
    for path in fs.glob(f"{root}/generation=*/rounds.json"):
        generation = int(path.rstrip("/").split("/")[-2].removeprefix("generation="))
        out[generation] = json.loads(read_bytes(lake.live_rounds(generation)))
    return out


def live_rounds(lake: LakeLayout, generation: int) -> list[RunRef]:
    """The rounds of this generation: those it took before plus finished ones nobody took."""
    claimed = _claimed(lake)
    own = set(claimed.get(generation, []))
    others = {r for g, rounds in claimed.items() if g != generation for r in rounds}
    finished = complete_live_rounds(lake, INPUT_TABLES)
    if own - {r.run_id for r in finished}:
        raise FileNotFoundError(f"live rounds of generation {generation} are gone: "
                                f"{sorted(own - {r.run_id for r in finished})}")  # fmt: skip
    return [r for r in finished if r.run_id in own or r.run_id not in others]


def build_transitions(
    decisions: DataFrame,
    lane_obs: DataFrame,
    run_map: DataFrame,
    dim_tls: DataFrame,
    dim_lane: DataFrame,
    config: CoreConfig = CONFIG,
) -> DataFrame:
    """gold.transitions rows plus n_owned, the number of grid points summed in each reward."""
    gamma, period = float(reward_spec(config)["gamma"]), config.decision_period_s
    start, end = config.measure_window
    keys = ["run_id", "tls_id"]

    controlled = dim_tls.filter(F.col("n_green_phases") >= 2).select("map_id", "tls_id")
    # Decision points of multi-phase lights (D-005, D-016); forced points are not lessons
    points = (
        decisions.filter(F.col("forced_reason").isNull())
        .join(F.broadcast(run_map), "run_id")
        .join(F.broadcast(controlled), ["map_id", "tls_id"])
        .repartition(*keys)
    )
    w = Window.partitionBy(*keys).orderBy("sim_time")
    lessons = (
        points.withColumn("next_state", F.lead("obs").over(w))
        .withColumn("t_next", F.lead("sim_time").over(w))
        .filter(F.col("next_state").isNotNull())  # the last decision has no next state
        .withColumn("dt", F.col("t_next") - F.col("sim_time"))
        .withColumn("n_steps", (F.col("dt") / period).cast("int"))
        # measured window after lead, so the last lessons keep a t_next in the drain (D-038)
        .filter((F.col("sim_time") >= start) & (F.col("sim_time") < end))
    )

    step_reward = step_rewards(lane_obs, run_map, dim_lane, config)

    # Each tau belongs to the latest decision point strictly before it: tau in (t, t_next]
    marks = points.select(*keys, F.col("sim_time").alias("step_time"),
                          F.col("sim_time").alias("t_mark"))  # fmt: skip
    w_owner = (Window.partitionBy(*keys).orderBy("step_time")
               .rowsBetween(Window.unboundedPreceding, -1))  # fmt: skip
    owned = (
        step_reward.join(marks, [*keys, "step_time"], "left")
        .withColumn("t", F.last("t_mark", ignorenulls=True).over(w_owner))
        .filter(F.col("t").isNotNull())
    )
    j: Column = ((F.col("step_time") - F.col("t")) / period).cast("int")
    reward = owned.groupBy(*keys, F.col("t").alias("sim_time")).agg(
        F.sum(F.pow(F.lit(gamma), j - 1) * F.col("r")).alias("reward"),
        F.count(F.lit(1)).alias("n_owned"),
    )

    return lessons.join(reward, [*keys, "sim_time"]).select(
        F.col("run_id").cast(T.StringType()),
        F.col("tls_id").cast(T.StringType()),
        F.col("sim_time").cast(T.IntegerType()),
        F.col("obs").cast(T.ArrayType(T.FloatType())),
        F.col("action_applied").cast(T.ByteType()),
        F.col("reward").cast(T.DoubleType()),
        F.col("next_state").cast(T.ArrayType(T.FloatType())),
        F.col("dt").cast(T.IntegerType()),
        F.col("n_steps").cast(T.IntegerType()),
        F.col("mode").cast(T.StringType()),
        F.col("prob").cast(T.FloatType()),
        F.col("source").cast(T.StringType()),
        F.col("n_owned"),
    )


def bench_runs(run_ids: list[str], share: float) -> list[str]:
    """The first ceil(share x N) runs: E3 cuts the data by run (architecture: Thí nghiệm)."""
    if not 0 < share <= 1:
        raise ValueError(f"the bench share must be in (0, 1], got {share}")
    return run_ids[: math.ceil(share * len(run_ids))]


def bench_dir(lake: LakeLayout, generation: int) -> str:
    return join(lake.root, "bench", "e3", "transitions", f"generation={generation}")


def run_etl(
    spark: SparkSession,
    lake: LakeLayout,
    generation: int,
    source: str = "sim+live",
    bench_share: float | None = None,
) -> str:
    """Write gold/transitions/generation=<g>/ from the collection runs of g and/or the Live
    rounds it takes; with bench_share, a share of the collection runs to bench/e3/ (E3)."""
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}, got {source!r}")
    if bench_share is not None and source != "sim":
        raise ValueError("the E3 bench reads collection runs only: it must never claim rounds")
    runs = []
    if source in ("sim", "sim+live"):
        ids = lesson_runs(lake, generation)
        ids = ids if bench_share is None else bench_runs(ids, bench_share)
        runs += [RunRef(r, generation) for r in ids]
    rounds = live_rounds(lake, generation) if source in ("live", "sim+live") else []
    runs += rounds
    if not runs:
        raise FileNotFoundError(f"no complete {source} run for generation {generation}")
    run_map, dim_tls, dim_lane = static_tables(spark, lake, runs)
    lessons = build_transitions(
        read_bronze(spark, lake, "signal_decision", runs),
        read_bronze(spark, lake, "lane_obs", runs),
        run_map,
        dim_tls,
        dim_lane,
    ).cache()
    try:
        broken = lessons.filter(F.col("n_owned") != F.col("n_steps")).count()
        if broken:  # a grid point without lane_obs would shift the reward by a step
            raise ValueError(f"{broken} lessons do not sum exactly n_steps grid points")
        n_rows = lessons.count()
        out = lake.gold_dir("transitions", generation) if bench_share is None else \
            bench_dir(lake, generation)  # fmt: skip
        (
            lessons.drop("n_owned")
            .coalesce(max(1, math.ceil(n_rows / ROWS_PER_FILE)))
            .write.mode("overwrite")  # exactly gold/transitions/generation=<g>/ (D-014)
            .parquet(hadoop_path(out))
        )
    finally:
        lessons.unpersist()
    if rounds:
        write_bytes(lake.live_rounds(generation), json.dumps([r.run_id for r in rounds]).encode())
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_spark_jobs.etl")
    parser.add_argument("--generation", type=int, required=True)
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    parser.add_argument("--source", choices=SOURCES, default="sim+live",
                        help="lessons from collection runs, Live rounds or both")  # fmt: skip
    parser.add_argument("--cluster", action="store_true", help="submitted by the Spark Operator")
    parser.add_argument("--bench-share", type=float, help="E3: share of the runs, to bench/e3/")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    spark = job_session("intellilight-etl", lake.root, args.cluster)
    try:
        start = time.monotonic()
        out = run_etl(spark, lake, args.generation, args.source, args.bench_share)
        seconds = time.monotonic() - start
    finally:
        spark.stop()
    if args.bench_share is not None:  # one JSON line for infra/measure/e3.py to read
        print(json.dumps({"bench": "e3", "share": args.bench_share, "seconds": seconds,
                          "runs": len(bench_runs(lesson_runs(lake, args.generation),
                                                 args.bench_share))}), flush=True)  # fmt: skip
        return 0
    transitions = read_parquet("transitions", out)
    print(json.dumps({"generation": args.generation, "out": out, "rows": transitions.num_rows,
                      "runs": len(set(transitions["run_id"].to_pylist())),
                      "live_rows": transitions["source"].to_pylist().count("live")}))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
