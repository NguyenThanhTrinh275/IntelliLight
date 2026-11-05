import pytest

from intellilight_core.ids import Demand, Stage
from intellilight_core.schema import BRONZE_TABLES
from intellilight_sim_worker.worker.__main__ import native_entry
from intellilight_sim_worker.worker.report import GENERATION_RUNS, render_report
from intellilight_sim_worker.worker.run import RunSummary


def summary(index: int, scenario: str, wall: float, probe: int, args=()) -> RunSummary:
    rows = dict.fromkeys(BRONZE_TABLES, 1) | {"probe": probe}
    return RunSummary(
        run_id=f"g0-collect-{index:03d}", scenario_id=scenario, policy="native",
        sumo_args=list(args), sim_end_s=4800, cooldown_s=300, n_loaded=100, n_teleports=0,
        wall_sim_s=wall, wall_total_s=wall, sim_speed=4800 / wall, rows=rows,
        bytes=dict.fromkeys(BRONZE_TABLES, 1024 * 1024),
    )  # fmt: skip


def test_generation_estimate_weighs_levels_equally(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("intellilight_sim_worker.scenario.sumo.version", lambda: "SUMO test")
    runs = [
        summary(0, "dbp-low-hcm-r1", 4.0, 100),
        summary(1, "dbp-high-hcm-r1", 10.0, 300),
        summary(2, "dbp-high-hcm-r2", 12.0, 500),
        summary(3, "dbp-high-hcm-r3", 30.0, 900),
        summary(4, "dbp-high-hcm-r1", 16.0, 300, ["--lateral-resolution", "0.8"]),
    ]
    report = render_report("dbp", runs)
    # probe: mean of the medians of low (100) and high (500) = 300 per run
    assert f"| Dòng `probe` | 300 | {300 * GENERATION_RUNS:,} |" in report
    assert "| Thời gian thật trên một lõi | 8.0 s |" in report  # mean of 4 and 12
    assert "gấp 1.6 lần" in report  # 16 s against the median of the same scenario (10 s)


def test_native_entry_is_a_generation_0_collection_run() -> None:
    entry = native_entry("dbp", Demand.MID, "hcm", 1, 4)
    assert (entry.run_id, entry.stage, entry.policy) == ("g0-collect-004", Stage.COLLECT, "native")
    assert (entry.scenario_id, entry.sumo_seed, entry.epsilon) == ("dbp-mid-hcm-r1", 1, 0.0)
