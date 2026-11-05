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


def _compare_dir(tmp_path: Path) -> Path:
    """gold/policy_compare has no generation column: it is in the directory name."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    rows = {
        1: [("candidate", "native", "all", -0.02, -0.07, 0.02, -0.0198),
            ("candidate", "native", "low", 0.1, 0.0, 0.2, 0.105)],
        4: [("candidate", "native", "all", -0.14, -0.18, -0.09, -0.13),
            ("candidate", "current", "all", 0.03, 0.01, 0.06, 0.03),
            ("current", "native", "all", -0.17, -0.22, -0.11, -0.16)],
    }  # fmt: skip
    names = ["policy", "baseline", "demand", "mean_d", "ci_low", "ci_high", "pct_change"]
    for generation, values in rows.items():
        directory = tmp_path / "compare" / f"generation={generation}"
        directory.mkdir(parents=True)
        table = pa.table({n: [v[i] for v in values] for i, n in enumerate(names)})
        pq.write_table(table, directory / "part-00000.parquet")
    return tmp_path / "compare"


def test_candidates_come_from_policy_compare(tmp_path: Path) -> None:
    import math

    from plots import candidate_scores

    scores = candidate_scores(_compare_dir(tmp_path))
    assert [s["generation"] for s in scores] == [1, 4]
    assert scores[1]["vs_native"] == pytest.approx(-13.0)
    assert scores[1]["vs_current"] == pytest.approx(3.0)
    assert scores[1]["low"] == pytest.approx(100 * math.expm1(-0.18))
    assert scores[0]["vs_native"] == pytest.approx(-1.98)  # the row of all levels, not `low`


def _write_results(tmp_path: Path, rows: list[dict[str, str]]) -> Path:
    results = tmp_path / "results.csv"
    with results.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["experiment", "params", "repeat", "metric",
                                               "value", "image_tag", "at"])  # fmt: skip
        writer.writeheader()
        writer.writerows({**r, "image_tag": "t", "at": "2026-10-30T08:00:00Z"} for r in rows)
    return results


def test_summary_states_a_conclusion_with_numbers(tmp_path: Path) -> None:
    bill = {"experiment": "E6", "params": "from=2026-11-04;scope=bill;to=2026-11-05",
            "repeat": "1", "metric": "billed", "value": "2.55"}  # fmt: skip
    gen = {"experiment": "E6", "params": "scope=generation;workflow=g", "repeat": "1",
           "metric": "per_1000_runs", "value": "2.5"}  # fmt: skip
    out = tmp_path / "charts"
    render_all(_write_results(tmp_path, [*ROWS, bill, gen]), out)
    summary = (out / "summary.md").read_text()
    # one replica holds 100 lights (1000 misses 50 ms); with the HPA 1000 lights on 4 replicas
    assert "Một bản sao: tới 100 đèn" in summary
    assert "HPA bật: tới 1000 đèn với 4 bản sao" in summary
    assert "nhanh nhất ở 8 executor, speedup 5.00" in summary
    assert "Hóa đơn" in summary and "$2.55" in summary


def test_an_error_rate_disqualifies_a_level_of_e2(tmp_path: Path) -> None:
    from plots import e2_conclusion

    rows = [{"hpa": "off", "lights": n, "p95_ms": p95, "error_rate": err, "max_replicas": 1}
            for n, p95, err in [(100, 2.0, 0.0), (5000, 9.0, 0.0), (10000, 40.0, 0.2)]]  # fmt: skip
    assert "tới 5000 đèn" in e2_conclusion(rows)


def test_candidates_and_batch_nodes_add_to_the_charts(tmp_path: Path) -> None:
    import json

    metrics = tmp_path / "metrics.json"
    metrics.write_text(json.dumps({"queries": {"batch_nodes": {"series": [
        {"values": [[0, "0"], [600, "4"], [1200, "0"]]}]}}}))  # fmt: skip
    curve_dir = tmp_path / "curve" / "generation=4"
    curve_dir.mkdir(parents=True)
    import pyarrow as pa
    import pyarrow.parquet as pq

    pq.write_table(pa.table({"generation": [4], "candidate_version": ["v4"],
                             "previous_version": ["v3"], "promoted": [False],
                             "vs_native_pct_change": [-0.16], "vs_native_ci_low": [-0.22],
                             "vs_native_ci_high": [-0.11]}), curve_dir / "p.parquet")  # fmt: skip
    out = tmp_path / "charts"
    written = render_all(_write_results(tmp_path, ROWS), out, tmp_path / "curve",
                         compare=_compare_dir(tmp_path), e4_metrics=metrics)  # fmt: skip
    assert {"e4.png", "e8.png"} <= {p.name for p in written}
    summary = (out / "summary.md").read_text()
    assert "Ứng viên so với native" in summary and "-13.0 %" in summary and "+3.0 %" in summary
