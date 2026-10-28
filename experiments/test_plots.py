"""Tables and charts of milestone 13 from results.csv (rule 6, D-050)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from plots import e1_table, e2_table, e3_table, render_all

ROWS = [
    # E1: T(1) = 600 s; 3 repeats at 4 workers, median 160 s
    *[{"experiment": "E1", "params": f"runs=64;workers={w}", "repeat": str(r),
       "metric": "seconds", "value": str(v)}
      for w, r, v in [(1, 1, 600), (4, 1, 150), (4, 2, 160), (4, 3, 200), (32, 1, 40)]],
    {"experiment": "E4", "params": "runs=64;workers=32", "repeat": "0",
     "metric": "first_pod_running_s", "value": "95"},
    {"experiment": "E4", "params": "runs=64;workers=32", "repeat": "0",
     "metric": "scale_to_zero_s", "value": "420"},
    *[{"experiment": "E2", "params": f"hpa={h};lights={n}", "repeat": "1", "metric": m,
       "value": str(v)}
      for h, n, m, v in [("off", 100, "p95_ms", 8), ("off", 1000, "p95_ms", 90),
                         ("on", 100, "p95_ms", 8), ("on", 1000, "p95_ms", 20),
                         ("off", 1000, "error_rate", 0.01), ("on", 1000, "max_replicas", 4)]],
    *[{"experiment": "E3", "params": f"executors={x};share={s}", "repeat": "1",
       "metric": "seconds", "value": str(v)}
      for x, s, v in [(1, 1.0, 400), (2, 1.0, 220), (8, 1.0, 80), (1, 0.1, 50), (8, 0.1, 40)]],
    {"experiment": "E5b", "params": "runs=64;workers=16", "repeat": "1",
     "metric": "extra_seconds", "value": "35"},
    {"experiment": "E5b", "params": "runs=64;workers=16", "repeat": "1",
     "metric": "same_data_runs", "value": "64"},
]  # fmt: skip


def test_e1_speedup_from_medians() -> None:
    table = e1_table(ROWS)
    assert [r["workers"] for r in table] == [1, 4, 32]
    four = table[1]
    assert (four["median_s"], four["min_s"], four["max_s"], four["repeats"]) == (160, 150, 200, 3)
    assert four["speedup"] == pytest.approx(600 / 160)
    assert four["efficiency"] == pytest.approx(600 / 160 / 4)
    assert table[2]["runs_per_hour"] == pytest.approx(64 / 40 * 3600)


def test_e2_by_hpa_and_lights() -> None:
    table = {(r["hpa"], r["lights"]): r for r in e2_table(ROWS)}
    assert table[("off", 1000)]["p95_ms"] == 90 and table[("on", 1000)]["p95_ms"] == 20
    assert table[("on", 1000)]["max_replicas"] == 4
    assert table[("off", 100)].get("error_rate") is None


def test_e3_speedup_against_one_executor_per_share() -> None:
    table = {(r["share"], r["executors"]): r for r in e3_table(ROWS)}
    assert table[(1.0, 8)]["speedup"] == pytest.approx(5.0)
    assert table[(0.1, 8)]["speedup"] == pytest.approx(1.25)


def test_render_all_writes_one_chart_per_experiment_and_a_summary(tmp_path: Path) -> None:
    results = tmp_path / "results.csv"
    with results.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["experiment", "params", "repeat", "metric",
                                               "value", "image_tag", "at"])  # fmt: skip
        writer.writeheader()
        writer.writerows({**r, "image_tag": "t", "at": "2026-10-30T08:00:00Z"} for r in ROWS)
    out = tmp_path / "charts"
    written = render_all(results, out)
    assert {p.name for p in written} == {"e1.png", "e2.png", "e3.png", "summary.md"}
    summary = (out / "summary.md").read_text()
    assert "S(32) = 15.0" in summary and "p95" in summary and "64/64" in summary


def test_learning_curve_turns_log_ratios_into_percent() -> None:
    """generation_summary keeps the interval in d = ln(W / W_native) (D-023): the band is
    exp(d) - 1, as pct_change is."""
    import math

    from plots import curve_points

    curve = [{"generation": 2, "vs_native_pct_change": math.expm1(-0.13),
              "vs_native_ci_low": -0.17, "vs_native_ci_high": -0.08},
             {"generation": 1, "vs_native_pct_change": None}]  # fmt: skip
    ((x, pct, low, high),) = curve_points(curve)
    assert x == 2 and pct == pytest.approx(100 * math.expm1(-0.13))
    assert (low, high) == pytest.approx((100 * math.expm1(-0.17), 100 * math.expm1(-0.08)))
