"""Spark etl: bronze logs to gold.transitions (architecture: Từ log đến bài học, D-015, D-016,
D-038; invariant 1 and 5).

Two oracles: the reward vectors of the core contract, and a plain Python reference built on
intellilight_core.reward over random runs with every trap of CLAUDE.md in them.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow.compute as pc
import pytest
from spark_synthetic import (
    Light,
    SyntheticRun,
    decision_row,
    drive_light,
    lane_rows,
    write_lake,
    write_live,
)

from intellilight_core.config import CONFIG, in_measure_window
from intellilight_core.contracts import load_contract
from intellilight_core.phases import Action
from intellilight_core.reward import lesson_reward, reward
from intellilight_core.schema import validate
from intellilight_core.storage import has_success, read_bytes, read_parquet

pytestmark = pytest.mark.usefixtures("spark")
PERIOD = CONFIG.decision_period_s
SHIFT = 900  # the vectors use t = 600; move them into the measured window [900, 4500)


def _etl(spark, lake, generation: int = 0, source: str = "sim+live"):
    from intellilight_spark_jobs.etl import run_etl

    out = run_etl(spark, lake, generation, source)
    return out, read_parquet("transitions", out)


def _case_light(case: dict) -> Light:
    return Light(case["name"], case["phase_lanes"])


def test_reward_vectors(spark, lake_root: Path) -> None:
    cases = load_contract("reward_vectors.json")["lesson_cases"]
    lights = [_case_light(c) for c in cases]
    p_max = max(light.n_green for light in lights)
    run = SyntheticRun("g0-collect-000")
    for case, light in zip(cases, lights, strict=True):
        t, k = case["t"] + SHIFT, case["n_steps"]
        assert case["t_next"] + SHIFT == t + PERIOD * k
        action = Action.NEXT if k > 1 else Action.KEEP
        run.decisions.append(decision_row(run.run_id, light.tls_id, t, 0, 20, action, p_max))
        for j in range(1, k):  # forced min_green points are merged into the lesson (D-016)
            run.decisions.append(decision_row(run.run_id, light.tls_id, t + PERIOD * j, 1, j,
                                              Action.KEEP, p_max))  # fmt: skip
        run.decisions.append(decision_row(run.run_id, light.tls_id, t + PERIOD * k, 1, 20,
                                          Action.KEEP, p_max))  # fmt: skip
        run.lane_obs += lane_rows(run.run_id, t, light, {})
        for step in case["steps"]:
            run.lane_obs += lane_rows(run.run_id, step["sim_time"] + SHIFT, light,
                                      step["queue_ratio"])  # fmt: skip
    lake = write_lake(lake_root, "toy", lights, [run])
    _, transitions = _etl(spark, lake)
    got = {(r["tls_id"], r["sim_time"]): r for r in transitions.to_pylist()}
    assert len(got) == len(cases)  # the last decision of each light has no lesson
    for case in cases:
        row = got[(case["name"], case["t"] + SHIFT)]
        assert row["reward"] == pytest.approx(case["expected"], abs=1e-6), case["name"]
        assert (row["n_steps"], row["dt"]) == (case["n_steps"], case["n_steps"] * PERIOD)
    assert got[("architecture_next_600_615", 1500)]["reward"] == pytest.approx(-0.68, abs=0.005)


# --- random runs against a plain Python reference ----------------------------------------------

A = Light("A", [["a1", "a2"], ["b1"], ["c1", "c2", "shared"]], out_lanes=["x"])
B = Light("B", [["x", "shared"], ["y"]], out_lanes=["z"])  # x leaves A and enters B
S = Light("S", [["s1"]])  # one green phase: never a lesson, even if it had rows (D-005)
LIGHTS = [A, B, S]
P_MAX = 3
END_S = 5000


def _random_run(run_id: str, seed: int, complete: bool = True, **kw) -> SyntheticRun:
    rng = np.random.default_rng(seed)
    run = SyntheticRun(run_id, complete=complete, **kw)
    for light in LIGHTS:
        drive_light(run, light, END_S, P_MAX, rng)
    for t in range(PERIOD, END_S + 1, PERIOD):
        for light in LIGHTS:
            lanes = {lane for lanes in light.phase_lanes for lane in lanes} | set(light.out_lanes)
            queue = {lane: float(rng.random()) for lane in lanes}
            if light is A:
                queue["x"] = 0.9  # A's outgoing detector on x; B's reward must not see it
            run.lane_obs += lane_rows(run.run_id, t, light, queue)
    return run


def reference(runs: list[SyntheticRun]) -> dict[tuple[str, str, int], dict]:
    """Lessons computed from the rows with the core reward, one light and run at a time."""
    lessons = {}
    for run in runs:
        if not run.complete or not ("-collect-" in run.run_id or "-live-" in run.run_id):
            continue
        queue = {(r["sim_time"], r["lane_id"], r["tls_id"]): r["queue_ratio"]
                 for r in run.lane_obs}  # fmt: skip
        for light in (A, B):
            rows = sorted((r for r in run.decisions if r["tls_id"] == light.tls_id),
                          key=lambda r: r["sim_time"])  # fmt: skip
            points = [r for r in rows if r["forced_reason"] is None]
            for a, b in zip(points, points[1:], strict=False):
                t, t_next = a["sim_time"], b["sim_time"]
                if not in_measure_window(t):
                    continue
                steps = [
                    reward({lane: queue[(tau, lane, light.tls_id)]
                            for lanes in light.phase_lanes for lane in lanes},
                           light.phase_lanes)
                    for tau in range(t + PERIOD, t_next + 1, PERIOD)
                ]  # fmt: skip
                lessons[(run.run_id, light.tls_id, t)] = {
                    "obs": a["obs"], "action_applied": a["action_applied"],
                    "reward": lesson_reward(steps), "next_state": b["obs"], "dt": t_next - t,
                    "n_steps": (t_next - t) // PERIOD, "mode": a["mode"], "prob": a["prob"],
                }  # fmt: skip
    return lessons


@pytest.fixture(scope="module")
def random_lake(tmp_path_factory: pytest.TempPathFactory):
    runs = [
        _random_run("g0-collect-000", 1),
        _random_run("g0-collect-001", 2),
        _random_run("g0-eval-000", 3),  # exam logs never become lessons
        _random_run("g0-collect-002", 4, complete=False),  # no _SUCCESS: still running
    ]
    lake = write_lake(tmp_path_factory.mktemp("lake"), "toy", LIGHTS, runs)
    # a stale run left in bronze by an older manifest is never read
    stale = _random_run("g0-collect-009", 5)
    write_lake(Path(lake.root.removeprefix("file://")), "toy", LIGHTS, [stale])
    import json

    from intellilight_core.storage import write_bytes

    write_bytes(lake.manifest(0), json.dumps({str(i): {"run_id": r.run_id}
                                              for i, r in enumerate(runs)}).encode())  # fmt: skip
    return lake, runs


def test_matches_the_reference(spark, random_lake) -> None:
    lake, runs = random_lake
    _, transitions = _etl(spark, lake)
    expected = reference(runs)
    got = {(r["run_id"], r["tls_id"], r["sim_time"]): r for r in transitions.to_pylist()}
    assert set(got) == set(expected)
    assert {key[0] for key in got} == {"g0-collect-000", "g0-collect-001"}
    assert {key[1] for key in got} == {"A", "B"}
    for key, want in expected.items():
        row = got[key]
        assert row["reward"] == pytest.approx(want["reward"], abs=1e-6), key
        assert row["obs"] == pytest.approx(want["obs"]), key
        assert row["next_state"] == pytest.approx(want["next_state"]), key
        for column in ("action_applied", "dt", "n_steps", "mode"):
            assert row[column] == want[column], (key, column)
        assert row["prob"] == pytest.approx(want["prob"])
        assert row["source"] == "sim"


def test_window_and_steps(spark, random_lake) -> None:
    lake, _ = random_lake
    _, transitions = _etl(spark, lake)
    rows = transitions.to_pylist()
    start, end = CONFIG.measure_window
    assert all(start <= r["sim_time"] < end for r in rows)
    # the last lessons of the window reach into the drain for t_next (D-038)
    assert any(r["sim_time"] + r["dt"] > end for r in rows)
    for r in rows:
        if r["action_applied"] == int(Action.NEXT):
            assert r["n_steps"] >= 3  # a new green passes min green first (D-016)


def test_output_contract_and_rerun(spark, random_lake) -> None:
    lake, _ = random_lake
    out, first = _etl(spark, lake)
    validate("transitions", first)
    assert has_success(out)
    _, second = _etl(spark, lake)  # a rerun overwrites exactly generation=0
    assert second.num_rows == first.num_rows
    assert sorted(second["sim_time"].to_pylist()) == sorted(first["sim_time"].to_pylist())


def test_hadoop_paths() -> None:
    from intellilight_spark_jobs.session import hadoop_path

    assert hadoop_path("file:///tmp/lake/gold") == "file:///tmp/lake/gold"
    assert hadoop_path("s3://team-lake/gold/transitions") == "s3a://team-lake/gold/transitions"
    with pytest.raises(ValueError, match="memory"):
        hadoop_path("memory://lake/gold")


# --- Live rounds join the lessons (D-046) -------------------------------------------------------

DAY = date(2026, 10, 27)


def _live(run_id: str, seed: int, complete: bool = True) -> SyntheticRun:
    return _random_run(run_id, seed, complete, policy="model", model_version="v1",
                       scenario_id="toy-low-hcm-r3001")  # fmt: skip


@pytest.fixture(scope="module")
def live_lake(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("lake")
    sim = [_random_run("g0-collect-000", 11)]
    lake = write_lake(root, "toy", LIGHTS, sim)
    rounds = [_live("g0-live-000", 12), _live("g0-live-001", 13),
              _live("g0-live-002", 14, complete=False)]  # still running: never read  # fmt: skip
    write_live(lake, rounds, DAY)
    return lake, sim, rounds


def test_live_rounds_become_lessons(spark, live_lake) -> None:
    lake, sim, rounds = live_lake
    _, transitions = _etl(spark, lake)
    expected = reference(sim + rounds)
    got = {(r["run_id"], r["tls_id"], r["sim_time"]): r for r in transitions.to_pylist()}
    assert set(got) == set(expected)
    assert {k[0] for k in got} == {"g0-collect-000", "g0-live-000", "g0-live-001"}
    for key, want in expected.items():
        assert got[key]["reward"] == pytest.approx(want["reward"], abs=1e-6), key
        assert got[key]["source"] == ("live" if "-live-" in key[0] else "sim")
    assert json.loads(read_bytes(lake.live_rounds(0))) == ["g0-live-000", "g0-live-001"]


def test_source_selects_the_logs(spark, live_lake) -> None:
    lake, _, _ = live_lake
    _, sim_only = _etl(spark, lake, source="sim")
    assert set(sim_only["source"].to_pylist()) == {"sim"}
    _, live_only = _etl(spark, lake, source="live")
    assert set(live_only["source"].to_pylist()) == {"live"}
    _, both = _etl(spark, lake)
    assert both.num_rows == sim_only.num_rows + live_only.num_rows
    with pytest.raises(ValueError, match="source"):
        _etl(spark, lake, source="exam")


def test_each_live_round_feeds_one_generation(spark, tmp_path: Path) -> None:
    """The Trainer reads the last generations together: a round in two would count twice."""
    lake = write_lake(tmp_path, "toy", LIGHTS, [_random_run("g0-collect-000", 21)])
    write_live(lake, [_live("g0-live-000", 22)], DAY)
    _etl(spark, lake, 0)
    write_lake(tmp_path, "toy", LIGHTS, [_random_run("g1-collect-000", 23)], generation=1)
    write_live(lake, [_live("g0-live-001", 24)], DAY)  # finished after generation 0's etl
    _, g1 = _etl(spark, lake, 1)
    assert set(g1.filter(pc.equal(g1["source"], "live"))["run_id"].to_pylist()) == {"g0-live-001"}
    _, g0 = _etl(spark, lake, 0)  # a rerun keeps its rounds and takes none of generation 1
    assert set(g0.filter(pc.equal(g0["source"], "live"))["run_id"].to_pylist()) == {"g0-live-000"}
    assert json.loads(read_bytes(lake.live_rounds(1))) == ["g0-live-001"]


def test_bench_takes_a_share_of_the_runs_and_leaves_gold_alone(spark, live_lake) -> None:
    """E3 (D-050): the first ceil(share x N) collection runs in run_id order, written under
    bench/; gold/transitions and the Live rounds a generation took are never touched."""
    from fsspec.core import url_to_fs

    from intellilight_spark_jobs.etl import bench_runs, run_etl

    assert bench_runs([f"r{i}" for i in range(10)], 0.1) == ["r0"]
    assert bench_runs([f"r{i}" for i in range(10)], 0.5) == [f"r{i}" for i in range(5)]
    assert bench_runs(["r0", "r1", "r2"], 1.0) == ["r0", "r1", "r2"]
    with pytest.raises(ValueError, match="share"):
        bench_runs(["r0"], 0)
    lake, _, _ = live_lake
    fs, gold = url_to_fs(lake.gold_dir("transitions", 0))
    before = sorted(fs.find(gold)) if fs.exists(gold) else []
    rounds = lake.live_rounds(0)
    taken = read_bytes(rounds) if url_to_fs(rounds)[0].exists(url_to_fs(rounds)[1]) else None
    out = run_etl(spark, lake, 0, "sim", bench_share=1.0)
    assert out.endswith("/bench/e3/transitions/generation=0")
    assert set(read_parquet("transitions", out)["run_id"].to_pylist()) == {"g0-collect-000"}
    assert (sorted(fs.find(gold)) if fs.exists(gold) else []) == before
    after = read_bytes(rounds) if url_to_fs(rounds)[0].exists(url_to_fs(rounds)[1]) else None
    assert after == taken
