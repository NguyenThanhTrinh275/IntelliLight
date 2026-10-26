"""E8b (D-032, D-046): the three candidates, v_g and native on shifted and normal scenarios, and
FQE's ranking beside the exam's."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from spark_synthetic import Light, SyntheticRun, drive_light, lane_rows, trip_row, write_lake

from intellilight_core.config import CONFIG
from intellilight_core.storage import join, write_bytes

pytestmark = pytest.mark.usefixtures("spark")
A = Light("A", [["a_0"], ["b_0"]])
P_MAX, PERIOD = 2, CONFIG.decision_period_s
# wait scale per version: (c) best on shifted, (a) best on normal scenarios
SCALE = {
    "v21": {"shifted": 0.9, "normal": 0.6},
    "v22": {"shifted": 0.7, "normal": 0.7},
    "v23": {"shifted": 0.5, "normal": 1.1},
    "v1": {"shifted": 1.0, "normal": 0.8},
    None: {"shifted": 1.2, "normal": 1.0},
}
SCENARIOS = [f"toy-{d}-hcm-r{s}" for d in ("shifted", "low") for s in (1001, 1002)]


def _run(run_id: str, scenario: str, version: str | None, seed: int) -> SyntheticRun:
    run = SyntheticRun(run_id, scenario, policy="model" if version else "native",
                       model_version=version, cooldown_s=100)  # fmt: skip
    rng = np.random.default_rng(seed)
    drive_light(run, A, run.end_s, P_MAX, rng)
    for t in range(PERIOD, run.end_s + 1, PERIOD):
        run.lane_obs += lane_rows(run_id, t, A, {"a_0": float(rng.random()),
                                                 "b_0": float(rng.random())})  # fmt: skip
    group = "shifted" if "-shifted-" in scenario else "normal"
    wait = 100 * SCALE[version][group]
    run.trips = [trip_row(run_id, f"v{i}", 1000.0 + i, 0.0, 200.0, wait) for i in range(4)]
    return run


@pytest.fixture(scope="module")
def e8b(spark, tmp_path_factory: pytest.TempPathFactory):
    from intellilight_spark_jobs.e8b import run_e8b

    runs = [_run(f"g2-eval-{i:03d}", scenario, version, i)
            for i, (version, scenario) in enumerate(
                (v, s) for v in ("v21", "v22", "v23", "v1", None) for s in SCENARIOS)]  # fmt: skip
    lake = write_lake(tmp_path_factory.mktemp("lake"), "toy", [A], runs, generation=2)
    for version, value in (("v21", -3.0), ("v22", -2.0), ("v23", -1.0)):
        fqe = {"version": version, "generation": 2, "value": value, "lessons": 500,
               "generations": [2], "source": "live"}  # fmt: skip
        write_bytes(join(lake.model_dir(version), "fqe.json"), json.dumps(fqe).encode())
    return run_e8b(spark, lake, 2, ["v21", "v22", "v23"], "v1")


def test_each_candidate_is_compared_on_shifted_and_normal_scenarios(e8b) -> None:
    rows = {(c["policy"], c["baseline"], c["group"]): c for c in e8b["compare"]}
    policies, groups = ("v21", "v22", "v23", "v1"), ("shifted", "normal")
    assert set(rows) == {(p, b, g) for p in policies for b in ("v1", "native") if p != b
                         for g in groups}  # fmt: skip
    c_shift = rows[("v23", "v1", "shifted")]
    assert c_shift["n_pairs"] == 2 and c_shift["mean_d"] == pytest.approx(np.log(0.5), abs=0.02)
    assert rows[("v21", "v1", "normal")]["mean_d"] < 0 < rows[("v23", "v1", "normal")]["mean_d"]


def test_fqe_ranking_beside_the_exam_ranking(e8b) -> None:
    ranking = {r["version"]: r for r in e8b["ranking"]}
    assert [ranking[v]["fqe_rank"] for v in ("v21", "v22", "v23")] == [3, 2, 1]
    assert {r["exam_rank"] for r in e8b["ranking"]} == {1, 2, 3}
    assert all(r["fqe_value"] is not None for r in e8b["ranking"])


def test_report(e8b, tmp_path: Path) -> None:
    from intellilight_spark_jobs.e8b import render

    text = render(e8b, "toy")
    assert "# E8b" in text and "(c) chỉ thành phố" in text and "FQE" in text
    assert "never promoted" not in text and "không bao giờ được thăng cấp" in text
