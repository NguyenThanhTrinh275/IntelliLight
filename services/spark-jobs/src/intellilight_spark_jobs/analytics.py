"""Spark analytics: the exam runs of a generation to the gold tables of the promotion decision
(architecture: Đánh giá và thăng cấp, Các bảng do Spark analytics tạo; D-018, D-023, D-024,
D-041).

    python -m intellilight_spark_jobs.analytics --generation 1 [--report experiments/m7_loop/dbp]
    python -m intellilight_spark_jobs.analytics --generation 1 --cluster

The exam is every eval run of the generation manifest; it must be complete, since the comparison
is paired by scenario. Roles: native runs are `native`, model runs of v<g> are the `candidate`,
other model runs the `current` model. While native is current (generation 1), the current
baseline is the native runs.

- run_kpi: per run, over KPI vehicles only, whose planned departure (depart, or the run end for
  a vehicle never inserted, minus depart_delay) lies in the measured window (D-018). Travel time,
  waiting time W and time loss all add depart_delay. discounted_return averages, over the
  decision points of multi-phase lights in the measured window that lie at least 300 s before
  the run end, the discounted return from that point to the run end (D-024).
- node_delay: time on the approach of a light (its incoming edge and the edges its detectors
  chain over) minus the free-flow time of that approach and vehicle type, the 10th percentile in
  native low exam runs. Vehicles that teleported (a gap in their probe rows) are dropped, as are
  approaches holding a vehicle's first or last edge, or never reaching the incoming edge.
- policy_compare, promotion_decision, generation_summary: on the driver, from run_kpi and
  node_delay (intellilight_spark_jobs.stats).
- tls_hotspot: mean queue_ratio of the incoming lanes per role, light and 5-minute window of the
  measured window, for the heat map of the web (D-041, D-046).
- ope_compare: the FQE value of the candidate on live logs (models/<candidate>/fqe.json, written
  by the fqe step before the exam) beside the mean discounted_return of its exam runs (D-024).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from fsspec.core import url_to_fs
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.ids import Stage, candidate_version
from intellilight_core.schema import BRONZE_TABLES, GOLD_SCHEMAS
from intellilight_core.storage import (
    LakeLayout,
    join,
    lake_root_from_env,
    mark_success,
    read_bytes,
    read_parquet,
    reset_dir,
    write_parquet,
)

from .inputs import RunRef, complete_runs, read_bronze, static_tables
from .report import render_report
from .rewards import reward_spec, step_rewards
from .session import job_session
from .stats import (
    Comparison,
    arrival_condition,
    compare,
    log_ratio,
    node_condition,
    teleport_condition,
    wait_condition,
)

EXAM_STAGES = (Stage.EVAL,)
EXAM_GOLD = ("run_kpi", "node_delay", "policy_compare", "tls_hotspot", "ope_compare",
             "promotion_decision", "generation_summary")  # fmt: skip
FQE_FILE = "fqe.json"  # written by intellilight_trainer fqe beside the candidate
_META = ("run_id", "policy", "model_version", "scenario_id", "demand", "sumo_seed",
         "n_teleports", "duration_s", "cooldown_s")  # fmt: skip
_META_DDL = (
    "run_id string, role string, policy string, model_version string, scenario_id string, "
    "demand string, sumo_seed int, n_teleports int, end_s int"
)
_META_COLUMNS = tuple(c.split()[0] for c in _META_DDL.split(", "))


def exam_runs(lake: LakeLayout, generation: int) -> list[str]:
    """Every eval run of the generation manifest; all of them must be complete."""
    manifest = json.loads(read_bytes(lake.manifest(generation)))
    listed = sorted(e["run_id"] for e in manifest.values() if e["stage"] == Stage.EVAL.value)
    if not listed:
        raise FileNotFoundError(f"generation {generation} has no exam runs in its manifest")
    complete = complete_runs(lake, generation, EXAM_STAGES, BRONZE_TABLES)
    missing = sorted(set(listed) - set(complete))
    if missing:
        raise RuntimeError(f"exam of generation {generation} is incomplete: {missing}")
    return listed


def run_metas(lake: LakeLayout, generation: int, run_ids: list[str]) -> list[dict[str, Any]]:
    """run_meta of each exam run with its role and run end (start of the drain + drain)."""
    candidate = candidate_version(generation)
    metas = []
    for run_id in run_ids:
        row = read_parquet("run_meta", lake.bronze_run_dir("run_meta", generation, run_id))
        meta = {k: row[k][0].as_py() for k in _META}
        if meta["policy"] not in ("model", "native"):
            raise ValueError(f"{run_id}: exam runs are model or native, not {meta['policy']}")
        if meta["policy"] == "native":
            meta["role"] = "native"
        else:
            meta["role"] = "candidate" if meta["model_version"] == candidate else "current"
        meta["end_s"] = meta.pop("duration_s") + meta.pop("cooldown_s")
        metas.append(meta)
    current = {m["model_version"] for m in metas if m["role"] == "current"}
    if len(current) > 1:
        raise ValueError(f"exam of generation {generation} has several current models {current}")
    if not any(m["role"] == "candidate" for m in metas):
        raise ValueError(f"exam of generation {generation} has no run of {candidate}")
    return metas


def _edge(lane: F.Column) -> F.Column:
    """SUMO lane ids are <edge>_<index>, internal ones included (:<junction>_<n>_<index>)."""
    return F.regexp_extract(lane, r"^(.*)_\d+$", 1)


def kpi_vehicles(trip: DataFrame, meta: DataFrame, config: CoreConfig = CONFIG) -> DataFrame:
    """Vehicles whose planned departure lies in the measured window (D-018)."""
    start, end = config.measure_window
    planned = F.coalesce(F.col("depart"), F.col("end_s").cast("double")) - F.col("depart_delay")
    return (
        trip.join(F.broadcast(meta.select("run_id", "end_s")), "run_id")
        .withColumn("planned", planned)
        .filter((F.col("planned") >= start) & (F.col("planned") < end))
    )


def discounted_returns(
    decisions: DataFrame,
    lane_obs: DataFrame,
    meta: DataFrame,
    run_map: DataFrame,
    dim_tls: DataFrame,
    dim_lane: DataFrame,
    config: CoreConfig = CONFIG,
) -> DataFrame:
    """(run_id, discounted_return): mean return from each decision point to the run end.

    G_t = sum over grid points tau in (t, end] of gamma^((tau - t) / 5 - 1) r(tau), written as a
    suffix sum of gamma^(tau / 5) r(tau) divided by gamma^(t / 5 + 1). Every term has the sign
    of r, so the sum loses no precision; gamma^(tau / 5) stays a normal double for any run
    shorter than about nine hours.
    """
    gamma, period = float(reward_spec(config)["gamma"]), config.decision_period_s
    start, end = config.measure_window
    controlled = dim_tls.filter(F.col("n_green_phases") >= 2).select("map_id", "tls_id")
    keys = ["run_id", "tls_id"]
    r = (
        step_rewards(lane_obs, run_map, dim_lane, config)
        .join(F.broadcast(run_map), "run_id")
        .join(F.broadcast(controlled), ["map_id", "tls_id"])
    )
    after = Window.partitionBy(*keys).orderBy("step_time").rowsBetween(1, Window.unboundedFollowing)
    tails = r.withColumn(
        "tail", F.sum(F.pow(F.lit(gamma), F.col("step_time") / period) * F.col("r")).over(after)
    ).select(*keys, F.col("step_time").alias("sim_time"), "tail")
    points = (
        decisions.filter(F.col("forced_reason").isNull())
        .filter((F.col("sim_time") >= start) & (F.col("sim_time") < end))
        .join(F.broadcast(meta.select("run_id", "end_s")), "run_id")
        .filter(F.col("end_s") - F.col("sim_time") >= config.return_tail_s)
        .select(*keys, "sim_time")
    )
    g = F.coalesce(F.col("tail"), F.lit(0.0)) / F.pow(F.lit(gamma), F.col("sim_time") / period + 1)
    return (
        points.join(tails, [*keys, "sim_time"])
        .groupBy("run_id")
        .agg(F.avg(g).alias("discounted_return"))
    )


def run_kpi(
    trip: DataFrame,
    lane_obs: DataFrame,
    decisions: DataFrame,
    meta: DataFrame,
    run_map: DataFrame,
    dim_tls: DataFrame,
    dim_lane: DataFrame,
    config: CoreConfig = CONFIG,
) -> DataFrame:
    start, end = config.measure_window
    vehicles = kpi_vehicles(trip, meta, config).select(
        "run_id",
        (F.col("duration") + F.col("depart_delay")).alias("travel"),
        (F.col("waiting_time") + F.col("depart_delay")).alias("wait"),
        (F.col("time_loss") + F.col("depart_delay")).alias("loss"),
        F.col("finished").cast("double").alias("arrived"),
    )
    trips = vehicles.groupBy("run_id").agg(
        F.count(F.lit(1)).alias("n_vehicles"),
        F.avg("travel").alias("mean_travel_time_s"),
        F.expr("percentile(travel, 0.95)").alias("p95_travel_time_s"),
        F.avg("wait").alias("mean_wait_s"),
        F.avg("loss").alias("mean_time_loss_s"),
        F.avg("arrived").alias("arrival_rate"),
    )
    incoming = dim_lane.filter(F.col("role") == "in").select("map_id", "lane_id", "tls_id")
    queue = (
        lane_obs.filter((F.col("sim_time") >= start) & (F.col("sim_time") < end))
        .join(F.broadcast(run_map), "run_id")
        .join(F.broadcast(incoming), ["map_id", "lane_id", "tls_id"])
        .groupBy("run_id")
        .agg(F.avg("queue_ratio").alias("mean_queue_ratio"))
    )
    rejected = (
        decisions.filter(F.col("action_requested").isNotNull())
        .groupBy("run_id")
        .agg(F.avg(F.col("rejected_reason").isNotNull().cast("double")).alias("rejected_share"))
    )
    returns = discounted_returns(decisions, lane_obs, meta, run_map, dim_tls, dim_lane, config)
    zero = {"n_vehicles": 0, "mean_travel_time_s": 0.0, "p95_travel_time_s": 0.0,
            "mean_wait_s": 0.0, "mean_time_loss_s": 0.0, "arrival_rate": 0.0,
            "mean_queue_ratio": 0.0, "rejected_share": 0.0}  # fmt: skip
    return (
        meta.join(trips, "run_id", "left")
        .join(queue, "run_id", "left")
        .join(rejected, "run_id", "left")
        .join(returns, "run_id", "left")
        .fillna(zero)
        .select(*GOLD_SCHEMAS["run_kpi"].names)
    )


def tls_hotspot(
    lane_obs: DataFrame,
    meta: DataFrame,
    run_map: DataFrame,
    dim_lane: DataFrame,
    config: CoreConfig = CONFIG,
) -> DataFrame:
    """(role, tls_id, window_start, mean_queue_ratio, n_samples) over the incoming lanes."""
    start, end = config.measure_window
    step = config.hotspot_window_s
    incoming = dim_lane.filter(F.col("role") == "in").select("map_id", "lane_id", "tls_id")
    window = (F.lit(start) + F.floor((F.col("sim_time") - start) / step) * step).cast("int")
    return (
        lane_obs.filter((F.col("sim_time") >= start) & (F.col("sim_time") < end))
        .join(F.broadcast(run_map), "run_id")
        .join(F.broadcast(incoming), ["map_id", "lane_id", "tls_id"])
        .join(F.broadcast(meta.select("run_id", "role")), "run_id")
        .groupBy("role", "tls_id", window.alias("window_start"))
        .agg(
            F.avg("queue_ratio").alias("mean_queue_ratio"),
            F.count(F.lit(1)).cast("int").alias("n_samples"),
        )  # fmt: skip
        .select(*GOLD_SCHEMAS["tls_hotspot"].names)
    )


def ope_compare(lake: LakeLayout, generation: int, kpi: list[dict[str, Any]]) -> dict[str, Any]:
    """FQE of the candidate on live logs beside its exam; FQE stays null without live lessons."""
    version = candidate_version(generation)
    path = join(lake.model_dir(version), FQE_FILE)
    fs, local = url_to_fs(path)
    fqe = json.loads(read_bytes(path)) if fs.exists(local) else {"value": None, "lessons": 0}
    returns = [r["discounted_return"] for r in kpi
               if r["role"] == "candidate" and r["discounted_return"] is not None]  # fmt: skip
    exam = float(np.mean(returns)) if returns else None
    gap = None if fqe["value"] is None or exam is None else fqe["value"] - exam
    return {"generation": generation, "candidate_version": version, "fqe_value": fqe["value"],
            "fqe_lessons": fqe["lessons"], "exam_discounted_return": exam,
            "exam_runs": len(returns), "gap": gap}  # fmt: skip


def node_delay(
    probe: DataFrame,
    trip: DataFrame,
    meta: DataFrame,
    run_map: DataFrame,
    dim_lane: DataFrame,
    config: CoreConfig = CONFIG,
) -> DataFrame:
    """(role, tls_id, in_edge_id, n_vehicles, median_delay_s, mean_delay_s)."""
    approach = (
        dim_lane.filter(F.col("role") == "in")
        .select(
            "map_id",
            "tls_id",
            _edge(F.col("lane_id")).alias("in_edge_id"),
            F.explode("detector_lanes").alias("lane"),
        )  # fmt: skip
        .select("map_id", "tls_id", "in_edge_id", _edge(F.col("lane")).alias("edge_id"))
        .distinct()
    )
    vehicles = kpi_vehicles(trip, meta, config).select("run_id", "veh_id")
    rows = probe.join(vehicles, ["run_id", "veh_id"])
    per_vehicle = rows.groupBy("run_id", "veh_id").agg(
        F.count(F.lit(1)).alias("n"),
        F.min("sim_time").alias("t_min"),
        F.max("sim_time").alias("t_max"),
        F.min_by("edge_id", "sim_time").alias("first_edge"),
        F.max_by("edge_id", "sim_time").alias("last_edge"),
    )
    # probe has a row per second while a vehicle is in the network; a teleport leaves a gap
    whole = per_vehicle.filter(F.col("n") == F.col("t_max") - F.col("t_min") + 1)
    passes = (
        rows.join(
            whole.select("run_id", "veh_id", "first_edge", "last_edge"), ["run_id", "veh_id"]
        )  # fmt: skip
        .join(F.broadcast(run_map), "run_id")
        .join(F.broadcast(approach), ["map_id", "edge_id"])
        .groupBy("run_id", "veh_id", "vtype", "map_id", "tls_id", "in_edge_id")
        .agg(
            F.count(F.lit(1)).alias("seconds"),
            F.max((F.col("edge_id") == F.col("in_edge_id")).cast("int")).alias("reached"),
            F.max(
                (
                    (F.col("edge_id") == F.col("first_edge"))
                    | (F.col("edge_id") == F.col("last_edge"))
                ).cast("int")
            ).alias("trip_end"),
        )  # fmt: skip
        .filter((F.col("reached") == 1) & (F.col("trip_end") == 0))
        .join(F.broadcast(meta.select("run_id", "role", "demand")), "run_id")
    )
    cell = ["map_id", "tls_id", "in_edge_id", "vtype"]
    free_flow = (
        passes.filter((F.col("role") == "native") & (F.col("demand") == "low"))
        .groupBy(*cell)
        .agg(F.expr(f"percentile(seconds, {config.free_flow_quantile})").alias("free_flow"))
    )
    delay = passes.join(free_flow, cell).withColumn("delay", F.col("seconds") - F.col("free_flow"))
    return delay.groupBy("role", "tls_id", "in_edge_id").agg(
        F.count(F.lit(1)).alias("n_vehicles"),
        F.expr("percentile(delay, 0.5)").alias("median_delay_s"),
        F.avg("delay").alias("mean_delay_s"),
    )


def _rows(df: DataFrame, name: str) -> list[dict[str, Any]]:
    names = GOLD_SCHEMAS[name].names
    return sorted((r.asDict() for r in df.select(*names).collect()),
                  key=lambda r: tuple(str(r[n]) for n in names))  # fmt: skip


def _by_scenario(kpi: list[dict[str, Any]], role: str) -> dict[str, dict[str, Any]]:
    """Runs of a role by scenario; the current baseline is native while native is current."""
    if role == "current" and not any(r["role"] == "current" for r in kpi):
        role = "native"
    return {r["scenario_id"]: r for r in kpi if r["role"] == role}


def paired(
    kpi: list[dict[str, Any]],
    policy: str,
    baseline: str,
    demands: Iterable[str] | None = None,
    config: CoreConfig = CONFIG,
) -> Comparison:
    a, b = _by_scenario(kpi, policy), _by_scenario(kpi, baseline)
    if set(a) != set(b):
        raise ValueError(f"{policy} and {baseline} ran different scenarios: "
                         f"{sorted(set(a) ^ set(b))}")  # fmt: skip
    keep = sorted(s for s in a if demands is None or a[s]["demand"] in set(demands))
    w_a = np.array([a[s]["mean_wait_s"] for s in keep])
    w_b = np.array([b[s]["mean_wait_s"] for s in keep])
    strata = np.array([a[s]["demand"] for s in keep])
    return compare(log_ratio(w_a, w_b, config), strata, config)


def policy_compare(kpi: list[dict[str, Any]], config: CoreConfig = CONFIG) -> list[dict]:
    pairs = [("candidate", "current"), ("candidate", "native")]
    if any(r["role"] == "current" for r in kpi):
        pairs.append(("current", "native"))
    rows = []
    for policy, baseline in pairs:
        levels = sorted({r["demand"] for r in kpi}, key=["low", "mid", "high"].index)
        for demand in ["all", *levels]:
            c = paired(kpi, policy, baseline, None if demand == "all" else [demand], config)
            rows.append({"policy": policy, "baseline": baseline, "demand": demand,
                         "n_pairs": c.n_pairs, "mean_d": c.mean_d, "ci_low": c.ci_low,
                         "ci_high": c.ci_high, "pct_change": c.pct_change})  # fmt: skip
    return rows


def _compare_row(rows: list[dict], policy: str, baseline: str) -> dict:
    return next(r for r in rows if (r["policy"], r["baseline"], r["demand"])
                == (policy, baseline, "all"))  # fmt: skip


def promotion(
    generation: int,
    kpi: list[dict[str, Any]],
    compares: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    config: CoreConfig = CONFIG,
) -> dict[str, Any]:
    """The four conditions of architecture Bốn điều kiện thăng cấp."""
    current_runs = list(_by_scenario(kpi, "current").values())
    candidate_runs = list(_by_scenario(kpi, "candidate").values())
    current_version = next((r["model_version"] for r in kpi if r["role"] == "current"), None)
    wait = _compare_row(compares, "candidate", "current")
    wait_ci_high = wait["ci_high"]
    arrival_ok, drop_pp = arrival_condition(
        float(np.mean([r["arrival_rate"] for r in candidate_runs])),
        float(np.mean([r["arrival_rate"] for r in current_runs])), config)  # fmt: skip
    teleports_cand = sum(r["n_teleports"] for r in candidate_runs)
    teleports_curr = sum(r["n_teleports"] for r in current_runs)
    teleport_ok, limit = teleport_condition(teleports_cand, teleports_curr, config)
    cells = {
        role: {(n["tls_id"], n["in_edge_id"]): (n["n_vehicles"], n["median_delay_s"])
               for n in nodes if n["role"] == role}
        for role in ("candidate", "native")
    }  # fmt: skip
    node_ok, n_bad, _ = node_condition(cells["candidate"], cells["native"], config)
    wait_ok = wait_condition(Comparison(wait["n_pairs"], wait["mean_d"], wait["ci_low"],
                                        wait_ci_high))  # fmt: skip
    oks = {"wait_ok": wait_ok, "arrival_ok": arrival_ok,
           "teleport_ok": teleport_ok, "node_ok": node_ok}  # fmt: skip
    return {
        "generation": generation, "candidate_version": candidate_version(generation),
        "current_version": current_version, "wait_ci_high": wait_ci_high,
        "wait_ok": oks["wait_ok"], "arrival_drop_pp": drop_pp, "arrival_ok": arrival_ok,
        "teleports_candidate": teleports_cand, "teleports_current": teleports_curr,
        "teleport_limit": limit, "teleport_ok": teleport_ok, "n_bad_cells": n_bad,
        "node_ok": oks["node_ok"], "promoted": all(oks.values()),
    }  # fmt: skip


def generation_summary(decision: dict[str, Any], compares: list[dict[str, Any]]) -> dict:
    """The model serving after the decision against native; null while native serves."""
    serving = "candidate" if decision["promoted"] else "current"
    version = decision["candidate_version"] if decision["promoted"] else decision[
        "current_version"]  # fmt: skip
    row = {"generation": decision["generation"], "candidate_version": decision["candidate_version"],
           "previous_version": decision["current_version"], "promoted": decision["promoted"],
           "current_version": version}  # fmt: skip
    vs = _compare_row(compares, serving, "native") if version is not None else None
    for key in ("mean_d", "ci_low", "ci_high", "pct_change"):
        row[f"vs_native_{key}"] = None if vs is None else vs[key]
    return row


def _write(lake: LakeLayout, name: str, generation: int, rows: list[dict[str, Any]]) -> str:
    """Rewrite exactly gold/<name>/generation=<g>/ through the core contract (invariant 8)."""
    out = lake.gold_dir(name, generation)
    reset_dir(out)
    write_parquet(name, pa.Table.from_pylist(rows, schema=GOLD_SCHEMAS[name]), out)
    mark_success(out)
    return out


def run_analytics(
    spark: SparkSession, lake: LakeLayout, generation: int, config: CoreConfig = CONFIG
) -> dict[str, list[dict[str, Any]]]:
    """Write the exam gold tables of generation g; promotion_decision is written last."""
    run_ids = exam_runs(lake, generation)
    metas = run_metas(lake, generation, run_ids)
    meta = spark.createDataFrame([tuple(m[c] for c in _META_COLUMNS) for m in metas],
                                 _META_DDL)  # fmt: skip
    runs = [RunRef(r, generation) for r in run_ids]
    run_map, dim_tls, dim_lane = static_tables(spark, lake, runs)
    bronze = {t: read_bronze(spark, lake, t, runs) for t in BRONZE_TABLES}
    kpi = _rows(run_kpi(bronze["trip"], bronze["lane_obs"], bronze["signal_decision"], meta,
                        run_map, dim_tls, dim_lane, config), "run_kpi")  # fmt: skip
    nodes = _rows(node_delay(bronze["probe"], bronze["trip"], meta, run_map, dim_lane, config),
                  "node_delay")  # fmt: skip
    hotspot = _rows(tls_hotspot(bronze["lane_obs"], meta, run_map, dim_lane, config),
                    "tls_hotspot")  # fmt: skip
    compares = policy_compare(kpi, config)
    decision = promotion(generation, kpi, compares, nodes, config)
    tables = {"run_kpi": kpi, "node_delay": nodes, "policy_compare": compares,
              "tls_hotspot": hotspot, "ope_compare": [ope_compare(lake, generation, kpi)],
              "generation_summary": [generation_summary(decision, compares)],
              "promotion_decision": [decision]}  # fmt: skip
    for name, rows in tables.items():
        _write(lake, name, generation, rows)
    return tables


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_spark_jobs.analytics")
    parser.add_argument("--generation", type=int, required=True)
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    parser.add_argument("--cluster", action="store_true", help="submitted by the Spark Operator")
    parser.add_argument("--report", type=Path, help="write report.md into this directory")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    spark = job_session("intellilight-analytics", lake.root, args.cluster)
    try:
        tables = run_analytics(spark, lake, args.generation)
    finally:
        spark.stop()
    if args.report:
        args.report.mkdir(parents=True, exist_ok=True)
        (args.report / "report.md").write_text(render_report(args.generation, tables),
                                               encoding="utf-8")  # fmt: skip
    print(json.dumps(tables["promotion_decision"][0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
