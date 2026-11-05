"""Spark analytics: exam runs to run_kpi, node_delay and the promotion decision (architecture:
Đánh giá và thăng cấp; D-018, D-023, D-024, D-041).

Oracles: KPI numbers worked out by hand, discounted returns from intellilight_core.reward, and
approach times counted from the probe rows written by the test.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from spark_synthetic import (
    Light,
    SyntheticRun,
    drive_light,
    lane_rows,
    probe_rows,
    trip_row,
    write_lake,
)

from intellilight_core.config import CONFIG, in_measure_window
from intellilight_core.reward import reward
from intellilight_core.schema import GOLD_SCHEMAS, validate
from intellilight_core.storage import has_success, join, read_parquet, write_bytes
from intellilight_spark_jobs.report import render_report

pytestmark = pytest.mark.usefixtures("spark")
PERIOD = CONFIG.decision_period_s
A = Light("A", [["a_0"], ["b_0"]], out_lanes=["out_0"], chains={"a_0": ["far_0", "a_0"]})
S = Light("S", [["s_0"]])  # one green phase: no decision points count towards the return
LIGHTS = [A, S]
P_MAX = 2
COOLDOWN = 100
LEVELS = ("low", "mid", "high")


def _trips(run_id: str, scale: float) -> list[dict]:
    """Eight vehicles, four of them KPI vehicles (planned departure in [900, 4500))."""
    return [
        trip_row(run_id, "early", 800.0, 0.0, 100.0, 10.0),  # planned 800: warm-up
        trip_row(run_id, "in", 900.0, 0.0, 100.0, 40.0 * scale),
        trip_row(run_id, "late", 4499.5, 0.0, 50.0, 20.0 * scale),
        trip_row(run_id, "out", 4500.0, 0.0, 50.0, 5.0),  # planned 4500: after the window
        trip_row(run_id, "delayed", 1000.0, 200.0, 80.0, 5.0),  # planned 800
        # never inserted: planned = run end (4600) - depart_delay
        trip_row(run_id, "pending", None, 600.0, 0.0, 0.0, finished=False),  # planned 4000
        trip_row(run_id, "pending_late", None, 50.0, 0.0, 0.0, finished=False),  # planned 4550
        trip_row(run_id, "unfinished", 4400.0, 0.0, 200.0, 30.0 * scale, finished=False),
    ]


def _exam_run(run_id: str, scenario_id: str, policy: str, version: str | None, seed: int,
              scale: float, teleports: int = 0) -> SyntheticRun:  # fmt: skip
    run = SyntheticRun(run_id, scenario_id, policy=policy, model_version=version,
                       n_teleports=teleports, cooldown_s=COOLDOWN)  # fmt: skip
    rng = np.random.default_rng(seed)
    for light in LIGHTS:
        drive_light(run, light, run.end_s, P_MAX, rng)
    for t in range(PERIOD, run.end_s + 1, PERIOD):
        for light in LIGHTS:
            lanes = {lane for lanes in light.phase_lanes for lane in lanes} | set(light.out_lanes)
            run.lane_obs += lane_rows(run_id, t, light, {lane: float(rng.random())
                                                          for lane in lanes})  # fmt: skip
    run.trips = _trips(run_id, scale)
    return run


def _exam(generation: int, roles: dict[str, tuple[str, str | None, float, int]],
          seeds: tuple[int, ...] = (1001, 1002)) -> list[SyntheticRun]:  # fmt: skip
    """Every role on every scenario; roles: name -> (policy, model_version, scale, teleports)."""
    runs = []
    for role, (policy, version, scale, teleports) in roles.items():
        for level in LEVELS:
            for seed in seeds:
                run_id = f"g{generation}-eval-{len(runs):03d}"
                runs.append(_exam_run(run_id, f"toy-{level}-hcm-r{seed}", policy, version,
                                      seed + hash(role) % 7, scale, teleports))  # fmt: skip
    return runs


def _analytics(spark, lake, generation: int):
    from intellilight_spark_jobs.analytics import run_analytics

    return run_analytics(spark, lake, generation)


@pytest.fixture(scope="module")
def first_exam(spark, tmp_path_factory: pytest.TempPathFactory):
    """Generation 1: candidate v1 against native, which is also the current policy."""
    runs = _exam(1, {"candidate": ("model", "v1", 0.5, 0), "native": ("native", None, 1.0, 0)})
    collect = SyntheticRun("g1-collect-000", "toy-mid-hcm-r5")  # never part of the exam
    lake = write_lake(tmp_path_factory.mktemp("lake"), "toy", LIGHTS, [*runs, collect], 1)
    return lake, runs, _analytics(spark, lake, 1)


def test_kpi_counts_vehicles_by_planned_departure(first_exam) -> None:
    _, runs, tables = first_exam
    kpi = {r["run_id"]: r for r in tables["run_kpi"]}
    assert set(kpi) == {r.run_id for r in runs}  # the collect run is not part of the exam
    native = next(r for r in tables["run_kpi"] if r["role"] == "native")
    # KPI vehicles: in, late, pending (planned 4000) and unfinished
    assert native["n_vehicles"] == 4
    assert native["mean_wait_s"] == pytest.approx((40 + 20 + 600 + 30) / 4)  # W adds the delay
    assert native["mean_travel_time_s"] == pytest.approx((100 + 50 + 600 + 200) / 4)
    assert native["p95_travel_time_s"] == pytest.approx(200 + 0.85 * 400)  # linear percentile
    assert native["mean_time_loss_s"] == pytest.approx((41 + 21 + 601 + 31) / 4)
    assert native["arrival_rate"] == pytest.approx(0.5)
    candidate = next(r for r in tables["run_kpi"] if r["role"] == "candidate")
    assert candidate["mean_wait_s"] == pytest.approx((20 + 10 + 600 + 15) / 4)
    assert (candidate["policy"], candidate["model_version"]) == ("model", "v1")
    assert all(r["rejected_share"] == 0.0 for r in tables["run_kpi"])


def _reference_return(run: SyntheticRun) -> float:
    start, end = CONFIG.measure_window
    queue = {(r["sim_time"], r["lane_id"], r["tls_id"]): r["queue_ratio"] for r in run.lane_obs}
    r_at = {
        t: reward({lane: queue[(t, lane, "A")] for lanes in A.phase_lanes for lane in lanes},
                  A.phase_lanes)
        for t in range(PERIOD, run.end_s + 1, PERIOD)
    }  # fmt: skip
    returns = []
    for row in run.decisions:
        t = row["sim_time"]
        if row["tls_id"] != "A" or row["forced_reason"] is not None or not in_measure_window(t):
            continue
        if run.end_s - t < CONFIG.return_tail_s:
            continue
        returns.append(sum(CONFIG.gamma ** ((tau - t) // PERIOD - 1) * r_at[tau]
                           for tau in range(t + PERIOD, run.end_s + 1, PERIOD)))  # fmt: skip
    assert start < end
    return float(np.mean(returns))


def test_discounted_return_matches_the_core_reward(first_exam) -> None:
    _, runs, tables = first_exam
    kpi = {r["run_id"]: r for r in tables["run_kpi"]}
    for run in runs[:3]:
        assert kpi[run.run_id]["discounted_return"] == pytest.approx(
            _reference_return(run), abs=1e-9)  # fmt: skip


def test_mean_queue_ratio_reads_incoming_lanes_in_the_window(first_exam) -> None:
    _, runs, tables = first_exam
    run = runs[0]
    incoming = {("a_0", "A"), ("b_0", "A"), ("s_0", "S")}
    values = [
        r["queue_ratio"]
        for r in run.lane_obs
        if (r["lane_id"], r["tls_id"]) in incoming and in_measure_window(r["sim_time"])
    ]
    got = next(r for r in tables["run_kpi"] if r["run_id"] == run.run_id)
    assert got["mean_queue_ratio"] == pytest.approx(float(np.mean(values)), abs=1e-6)


def test_first_generation_promotes_against_native(first_exam) -> None:
    lake, _, tables = first_exam
    decision = tables["promotion_decision"][0]
    d = np.log(((20 + 10 + 600 + 15) / 4) / ((40 + 20 + 600 + 30) / 4))
    assert decision["current_version"] is None  # native serves before the first promotion
    assert decision["wait_ci_high"] == pytest.approx(d)  # the same d on every scenario
    assert decision["wait_ok"] and decision["arrival_ok"] and decision["teleport_ok"]
    assert (decision["teleports_candidate"], decision["teleport_limit"]) == (0, 5.0)
    assert decision["n_bad_cells"] == 0 and decision["promoted"]
    compares = {(c["policy"], c["baseline"], c["demand"]): c for c in tables["policy_compare"]}
    assert set(compares) == {(p, b, d) for p, b in (("candidate", "current"),
                                                    ("candidate", "native"))
                             for d in ("all", *LEVELS)}  # fmt: skip
    assert compares[("candidate", "current", "all")]["n_pairs"] == 6
    assert compares[("candidate", "native", "low")]["n_pairs"] == 2
    assert compares[("candidate", "current", "all")]["pct_change"] == pytest.approx(np.expm1(d))
    summary = tables["generation_summary"][0]
    assert (summary["previous_version"], summary["current_version"]) == (None, "v1")
    assert summary["vs_native_mean_d"] == pytest.approx(d)
    for name, rows in tables.items():
        out = lake.gold_dir(name, 1)
        assert has_success(out)
        validate(name, read_parquet(name, out))
        assert read_parquet(name, out).num_rows == len(rows)


def test_teleports_block_the_promotion(spark, tmp_path: Path) -> None:
    """Generation 2: candidate v2, current v1 and native; v2 waits less but jams."""
    runs = _exam(2, {"candidate": ("model", "v2", 0.5, 1), "current": ("model", "v1", 1.0, 0),
                     "native": ("native", None, 1.2, 0)})  # fmt: skip
    lake = write_lake(tmp_path / "lake", "toy", LIGHTS, runs, 2)
    tables = _analytics(spark, lake, 2)
    decision = tables["promotion_decision"][0]
    assert decision["current_version"] == "v1"
    assert decision["wait_ok"] and not decision["teleport_ok"]
    assert (decision["teleports_candidate"], decision["teleports_current"]) == (6, 0)
    assert not decision["promoted"]
    pairs = {(c["policy"], c["baseline"]) for c in tables["policy_compare"]}
    assert pairs == {("candidate", "current"), ("candidate", "native"), ("current", "native")}
    summary = tables["generation_summary"][0]
    assert (summary["previous_version"], summary["current_version"]) == ("v1", "v1")
    current_vs_native = next(c for c in tables["policy_compare"]
                             if (c["policy"], c["baseline"], c["demand"])
                             == ("current", "native", "all"))  # fmt: skip
    assert summary["vs_native_mean_d"] == pytest.approx(current_vs_native["mean_d"])
    assert current_vs_native["mean_d"] < 0  # v1 still beats native


def test_an_incomplete_exam_is_refused(spark, tmp_path: Path) -> None:
    from intellilight_spark_jobs.analytics import run_analytics

    runs = _exam(1, {"candidate": ("model", "v1", 0.5, 0), "native": ("native", None, 1.0, 0)},
                 seeds=(1001,))  # fmt: skip
    runs[-1].complete = False  # one pod still running
    lake = write_lake(tmp_path / "lake", "toy", LIGHTS, runs, 1)
    with pytest.raises(RuntimeError, match="incomplete"):
        run_analytics(spark, lake, 1)


# --- node_delay over probe ---------------------------------------------------------------------


def _vehicle(run: SyntheticRun, veh_id: str, edges: list[tuple[str, int]],
             gap_after: int | None = None) -> None:  # fmt: skip
    run.trips.append(trip_row(run.run_id, veh_id, 1000.0, 0.0, 60.0, 0.0))
    run.probe += probe_rows(run.run_id, veh_id, 1000, edges, gap_after=gap_after)


def test_node_delay_against_native_free_flow(spark, tmp_path: Path) -> None:
    native = SyntheticRun("g1-eval-000", "toy-low-hcm-r1001", policy="native")
    candidate = SyntheticRun("g1-eval-001", "toy-low-hcm-r1001", policy="model",
                             model_version="v1")  # fmt: skip
    for run in (native, candidate):
        drive_light(run, A, CONFIG.warmup_s + CONFIG.measure_s, P_MAX, np.random.default_rng(1))
    # approach of (A, a) is the edges far and a (detector chain); (A, b) is the edge b
    _vehicle(native, "n1", [("start", 3), ("far", 10), ("a", 5), (":A_0", 2), ("out", 4)])
    _vehicle(native, "n2", [("start", 3), ("far", 20), ("a", 10), ("out", 4)])
    _vehicle(native, "n3", [("start", 3), ("far", 12), ("a", 8), ("out", 3)])
    _vehicle(native, "tele", [("start", 3), ("far", 5), ("a", 50), ("out", 3)], gap_after=1)
    _vehicle(native, "first", [("far", 10), ("a", 5), ("out", 3)])  # trip starts on far
    _vehicle(native, "turned", [("start", 3), ("far", 10), ("side", 5)])  # never reaches a
    _vehicle(native, "nb", [("start", 2), ("b", 6), ("out", 2)])
    _vehicle(candidate, "c1", [("start", 3), ("far", 16), ("a", 10), ("out", 4)])
    _vehicle(candidate, "c2", [("start", 3), ("far", 26), ("a", 10), ("out", 4)])
    _vehicle(candidate, "cb", [("start", 2), ("b", 10), ("out", 2)])
    lake = write_lake(tmp_path / "lake", "toy", LIGHTS, [native, candidate], 1)
    nodes = {(n["role"], n["in_edge_id"]): n for n in _analytics(spark, lake, 1)["node_delay"]}
    free_flow = 15 + 0.2 * (20 - 15)  # 10th percentile of 15, 20, 30 s, linear
    assert nodes[("native", "a")]["n_vehicles"] == 3  # tele, first and turned are dropped
    assert nodes[("native", "a")]["median_delay_s"] == pytest.approx(20 - free_flow)
    assert nodes[("native", "a")]["mean_delay_s"] == pytest.approx(
        np.mean([15, 30, 20]) - free_flow)  # fmt: skip
    assert nodes[("candidate", "a")]["median_delay_s"] == pytest.approx(31 - free_flow)
    assert nodes[("candidate", "b")]["median_delay_s"] == pytest.approx(4.0)
    assert {n[1] for n in nodes} == {"a", "b"}
    assert all(n["tls_id"] == "A" for n in nodes.values())


def test_hotspot_averages_incoming_lanes_per_window(first_exam) -> None:
    """tls_hotspot: mean queue_ratio of the incoming lanes per light, 5-minute window and role
    (D-041, D-046), for the heat map of the web."""
    _, runs, tables = first_exam
    validate("tls_hotspot", pa.Table.from_pylist(tables["tls_hotspot"],
                                                 schema=GOLD_SCHEMAS["tls_hotspot"]))  # fmt: skip
    incoming = {("a_0", "A"), ("b_0", "A"), ("s_0", "S")}
    native = [r for r in runs if r.policy == "native"]
    start, step = CONFIG.measure_window[0], CONFIG.hotspot_window_s
    values = [row["queue_ratio"] for run in native for row in run.lane_obs
              if (row["lane_id"], row["tls_id"]) in incoming and row["tls_id"] == "A"
              and start <= row["sim_time"] < start + step]  # fmt: skip
    key = ("native", "A", start)
    cell = next(c for c in tables["tls_hotspot"]
                if (c["role"], c["tls_id"], c["window_start"]) == key)  # fmt: skip
    assert cell["mean_queue_ratio"] == pytest.approx(float(np.mean(values)), abs=1e-6)
    assert cell["n_samples"] == len(values)
    windows = {c["window_start"] for c in tables["tls_hotspot"]}
    assert windows == set(range(start, CONFIG.measure_window[1], step))


def test_ope_compare_sets_fqe_beside_the_exam(spark, first_exam) -> None:
    lake, _, tables = first_exam
    candidate = [r for r in tables["run_kpi"] if r["role"] == "candidate"]
    exam_return = float(np.mean([r["discounted_return"] for r in candidate]))
    (row,) = tables["ope_compare"]
    assert row == {"generation": 1, "candidate_version": "v1", "fqe_value": None, "fqe_lessons": 0,
                   "exam_discounted_return": pytest.approx(exam_return), "exam_runs": 6,
                   "gap": None}  # no fqe.json: no live lessons were there  # fmt: skip
    fqe = {"version": "v1", "generation": 1, "value": -2.5, "lessons": 300, "generations": [0],
           "source": "live"}  # fmt: skip
    write_bytes(join(lake.model_dir("v1"), "fqe.json"), json.dumps(fqe).encode())
    (row,) = _analytics(spark, lake, 1)["ope_compare"]
    assert (row["fqe_value"], row["fqe_lessons"]) == (-2.5, 300)
    assert row["gap"] == pytest.approx(-2.5 - exam_return)
    assert "FQE" in render_report(1, _analytics(spark, lake, 1))
