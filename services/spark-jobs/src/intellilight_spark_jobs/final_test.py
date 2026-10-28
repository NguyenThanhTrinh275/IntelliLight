"""Final test set (architecture: Kỳ thi, D-050): the current model against native, once.

    launch.py final-test --generation 5 --cluster          (WorkflowTemplate final-test)
    python -m intellilight_spark_jobs.final_test --generation 5 --report experiments/m13_aws/dbp

The worker's final-test step appended the current model and native on 3 levels x seeds 2001-2008
to the manifest of the last generation; no model was ever chosen on these scenarios, so this is
the clean number of the report (E8). The comparison is the exam's: the paired log ratio of
waiting time with its stratified bootstrap (D-023), overall and per level. The result and its
report go to reports/final_test/generation=<g>/ in the lake; nothing touches gold/ or models/.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from pyspark.sql import SparkSession

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.ids import EXAM_DEMANDS, Stage, parse_scenario_id
from intellilight_core.storage import LakeLayout, join, lake_root_from_env, write_bytes

from .analytics import paired
from .e8b import e8b_kpi
from .session import job_session

LEVELS = [d.value for d in EXAM_DEMANDS]


def final_test_dir(lake: LakeLayout, generation: int) -> str:
    return join(lake.root, "reports", "final_test", f"generation={generation}")


def _kpi_rows(kpi: list[dict[str, Any]], roles: list[str]) -> list[dict[str, Any]]:
    rows = []
    for role in roles:
        for demand in ["all", *LEVELS]:
            runs = [r for r in kpi if r["role"] == role and demand in ("all", r["demand"])]
            rows.append({
                "role": role, "demand": demand, "n_runs": len(runs),
                "mean_wait_s": float(np.mean([r["mean_wait_s"] for r in runs])),
                "mean_travel_time_s": float(np.mean([r["mean_travel_time_s"] for r in runs])),
                "arrival_rate": float(np.mean([r["arrival_rate"] for r in runs])),
                "n_teleports": int(sum(r["n_teleports"] for r in runs)),
            })  # fmt: skip
    return rows


def run_final_test(
    spark: SparkSession, lake: LakeLayout, generation: int, config: CoreConfig = CONFIG
) -> dict[str, Any]:
    kpi = e8b_kpi(spark, lake, generation, config, stage=Stage.TEST)
    models = sorted({r["role"] for r in kpi} - {"native"})
    if len(models) != 1:
        raise ValueError(f"the final test runs one current model against native, got {models}")
    current = models[0]
    compares = []
    for demand in ["all", *LEVELS]:
        c = paired(kpi, current, "native", None if demand == "all" else [demand], config)
        compares.append({"demand": demand, "n_pairs": c.n_pairs, "mean_d": c.mean_d,
                         "ci_low": c.ci_low, "ci_high": c.ci_high,
                         "pct_change": c.pct_change})  # fmt: skip
    return {"generation": generation, "current": current, "runs": len(kpi),
            "map": parse_scenario_id(kpi[0]["scenario_id"])[0],
            "compare": compares, "kpi": _kpi_rows(kpi, [current, "native"])}  # fmt: skip


def _pct(row: dict[str, Any]) -> str:
    return (f"{100 * row['pct_change']:+.1f} % [{100 * np.expm1(row['ci_low']):+.1f}; "
            f"{100 * np.expm1(row['ci_high']):+.1f}]")  # fmt: skip


def render(result: dict[str, Any]) -> str:
    current = result["current"]
    lines = [
        f"# Tập kiểm tra cuối trên `{result['map']}`: {current} so với native",
        "",
        f"Sinh bởi `intellilight_spark_jobs.final_test` (D-050); {result['runs']} run, thế hệ "
        f"{result['generation']}, seed 2001–2008 × 3 mức, chạy đúng một lần sau thế hệ cuối. "
        "Thay đổi thời gian chờ là exp(trung bình d) − 1 với CI 95 % bootstrap phân tầng "
        "(D-023); âm là chờ ít hơn native.",
        "",
        "## Thời gian chờ so với native",
        "",
        "| Mức | Cặp | Thay đổi [CI 95 %] |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {c['demand']} | {c['n_pairs']} | {_pct(c)} |" for c in result["compare"]]
    lines += [
        "",
        "## KPI trung bình",
        "",
        "| Chính sách | Mức | Run | Chờ (giây) | Thời gian đi (giây) | Đến đích | Teleport |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    lines += [f"| {k['role']} | {k['demand']} | {k['n_runs']} | {k['mean_wait_s']:.1f} | "
              f"{k['mean_travel_time_s']:.1f} | {100 * k['arrival_rate']:.1f} % | "
              f"{k['n_teleports']} |" for k in result["kpi"]]  # fmt: skip
    return "\n".join([*lines, ""])


def write_result(
    lake: LakeLayout, result: dict[str, Any], map_id: str | None = None, report: Path | None = None
) -> None:
    text = render({**result, "map": map_id or result["map"]})
    out = final_test_dir(lake, result["generation"])
    write_bytes(join(out, "final_test.json"), (json.dumps(result, indent=2) + "\n").encode())
    write_bytes(join(out, "report.md"), text.encode())
    if report:
        report.mkdir(parents=True, exist_ok=True)
        (report / "report.md").write_text(text, encoding="utf-8")
        (report / "final_test.json").write_text(json.dumps(result, indent=2) + "\n",
                                                encoding="utf-8")  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_spark_jobs.final_test")
    parser.add_argument("--generation", type=int, required=True, help="the last generation")
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    parser.add_argument("--cluster", action="store_true", help="submitted by the Spark Operator")
    parser.add_argument("--report", type=Path, help="also write report.md and the JSON here")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    spark = job_session("intellilight-final-test", lake.root, cluster=args.cluster)
    try:
        result = run_final_test(spark, lake, args.generation)
    finally:
        spark.stop()
    write_result(lake, result, report=args.report)
    print(json.dumps(result["compare"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
