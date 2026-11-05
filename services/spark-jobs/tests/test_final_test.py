"""Final test set (architecture: Kỳ thi, D-050): the current model against native on the test
seeds, once after the last generation, compared as the exam is (D-023)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from spark_synthetic import Light, SyntheticRun, drive_light, lane_rows, trip_row, write_lake

from intellilight_core.config import CONFIG
from intellilight_core.storage import read_bytes

pytestmark = pytest.mark.usefixtures("spark")
A = Light("A", [["a_0"], ["b_0"]])
P_MAX, PERIOD = 2, CONFIG.decision_period_s
WAIT = {"v4": 80.0, None: 100.0}  # the current model waits 20 % less than native
SCENARIOS = [f"toy-{d}-hcm-r{s}" for d in ("low", "mid", "high") for s in (2001, 2002)]


def _run(run_id: str, scenario: str, version: str | None, seed: int) -> SyntheticRun:
    run = SyntheticRun(run_id, scenario, policy="model" if version else "native",
                       model_version=version, cooldown_s=100)  # fmt: skip
    rng = np.random.default_rng(seed)
    drive_light(run, A, run.end_s, P_MAX, rng)
    for t in range(PERIOD, run.end_s + 1, PERIOD):
        run.lane_obs += lane_rows(run_id, t, A, {"a_0": float(rng.random()),
                                                 "b_0": float(rng.random())})  # fmt: skip
    run.trips = [trip_row(run_id, f"v{i}", 1000.0 + i, 0.0, 200.0, WAIT[version])
                 for i in range(4)]  # fmt: skip
    return run


@pytest.fixture(scope="module")
def final(spark, tmp_path_factory: pytest.TempPathFactory):
    from intellilight_spark_jobs.final_test import run_final_test

    pairs = [(v, s) for v in ("v4", None) for s in SCENARIOS]
    runs = [_run(f"g5-test-{i:03d}", s, v, i) for i, (v, s) in enumerate(pairs)]
    lake = write_lake(tmp_path_factory.mktemp("lake"), "toy", [A], runs, generation=5)
    return lake, run_final_test(spark, lake, 5)


def test_current_model_against_native_overall_and_per_level(final) -> None:
    _, result = final
    assert (result["generation"], result["current"], result["runs"]) == (5, "v4", 12)
    rows = {c["demand"]: c for c in result["compare"]}
    assert list(rows) == ["all", "low", "mid", "high"]
    assert rows["all"]["n_pairs"] == 6 and rows["low"]["n_pairs"] == 2
    assert rows["all"]["mean_d"] == pytest.approx(np.log(0.8), abs=0.01)
    assert rows["all"]["pct_change"] == pytest.approx(-0.2, abs=0.01)
    kpi = {(k["role"], k["demand"]): k for k in result["kpi"]}
    assert kpi[("v4", "mid")]["mean_wait_s"] == pytest.approx(80.0)
    assert kpi[("native", "all")]["n_runs"] == 6


def test_result_and_report_go_to_the_lake(final, tmp_path: Path) -> None:
    from intellilight_spark_jobs.final_test import final_test_dir, write_result

    lake, result = final
    write_result(lake, result, "toy", tmp_path)
    stored = json.loads(read_bytes(f"{final_test_dir(lake, 5)}/final_test.json"))
    assert stored["compare"] == result["compare"]
    text = (tmp_path / "report.md").read_text()
    assert text.startswith("# Tập kiểm tra cuối") and "v4" in text and "−20.0 %" not in text
    assert "-20.0 %" in text
