"""E8b (D-032, D-046): does learning from the city's serving logs help when traffic shifts?

    python -m intellilight_spark_jobs.e8b --generation 2 --candidates v21 v22 v23 \
        --reference v1 --report experiments/e8b/dbp

The city is the shifted demand: native rounds, then Live rounds of v_g (the reference). Three
candidates of one generation learn from (a) the collection runs only, (b) those plus the city's
logs, (c) the city's logs only. With v_g and native they sit the E8b exam (worker e8b-exam):
8 shifted scenarios and the 24 exam scenarios. Each policy is compared with v_g and with native by
the paired log ratio of waiting time with its stratified bootstrap (D-023), on shifted and on
normal scenarios apart; FQE of each candidate on the city's live lessons (fqe.json) is ranked
beside the exam's mean discounted return on shifted scenarios. The candidates are never promoted:
nothing here touches gold/ or models/current.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from fsspec.core import url_to_fs
from pyspark.sql import SparkSession

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.ids import Demand, Stage
from intellilight_core.schema import BRONZE_TABLES, GOLD_SCHEMAS
from intellilight_core.storage import LakeLayout, join, lake_root_from_env, read_bytes, read_parquet

from .analytics import _META, _META_COLUMNS, _META_DDL, paired, run_kpi
from .inputs import RunRef, complete_runs, read_bronze, static_tables
from .session import job_session

LABELS = {"a": "(a) chỉ mô phỏng", "b": "(b) mô phỏng + thành phố", "c": "(c) chỉ thành phố"}
GROUPS = {"shifted": [Demand.SHIFTED.value], "normal": ["low", "mid", "high"]}


def _metas(lake: LakeLayout, generation: int, run_ids: list[str]) -> list[dict[str, Any]]:
    """run_meta of each exam run; its role is the model version, or native."""
    metas = []
    for run_id in run_ids:
        row = read_parquet("run_meta", lake.bronze_run_dir("run_meta", generation, run_id))
        meta = {k: row[k][0].as_py() for k in _META}
        meta["role"] = meta["model_version"] or "native"
        meta["end_s"] = meta.pop("duration_s") + meta.pop("cooldown_s")
        metas.append(meta)
    return metas


def e8b_kpi(
    spark: SparkSession,
    lake: LakeLayout,
    generation: int,
    config: CoreConfig = CONFIG,
    stage: Stage = Stage.EVAL,
) -> list[dict[str, Any]]:
    """run_kpi of every complete run of a stage, with the model version (or native) as role; the
    final test set (stage test) reuses it."""
    run_ids = complete_runs(lake, generation, (stage,), BRONZE_TABLES)
    if not run_ids:
        raise FileNotFoundError(f"generation {generation} has no complete {stage} run")
    metas = _metas(lake, generation, run_ids)
    meta = spark.createDataFrame([tuple(m[c] for c in _META_COLUMNS) for m in metas],
                                 _META_DDL)  # fmt: skip
    runs = [RunRef(r, generation) for r in run_ids]
    run_map, dim_tls, dim_lane = static_tables(spark, lake, runs)
    bronze = {t: read_bronze(spark, lake, t, runs) for t in ("trip", "lane_obs", "signal_decision")}
    df = run_kpi(bronze["trip"], bronze["lane_obs"], bronze["signal_decision"], meta, run_map,
                 dim_tls, dim_lane, config)  # fmt: skip
    return [r.asDict() for r in df.select(*GOLD_SCHEMAS["run_kpi"].names).collect()]


def _fqe(lake: LakeLayout, version: str) -> dict[str, Any] | None:
    path = join(lake.model_dir(version), "fqe.json")
    fs, local = url_to_fs(path)
    return json.loads(read_bytes(path)) if fs.exists(local) else None


def _ranks(values: dict[str, float | None]) -> dict[str, int | None]:
    """1 for the highest value (rewards are negative: the least waiting)."""
    order = sorted((v for v in values if values[v] is not None), key=lambda v: -values[v])
    return {v: (order.index(v) + 1 if v in order else None) for v in values}


def summarise(
    lake: LakeLayout,
    kpi: list[dict[str, Any]],
    candidates: list[str],
    reference: str,
    config: CoreConfig = CONFIG,
) -> dict[str, Any]:
    compares = []
    for policy in [*candidates, reference]:
        for baseline in (reference, "native"):
            if policy == baseline:
                continue
            for group, demands in GROUPS.items():
                c = paired(kpi, policy, baseline, demands, config)
                compares.append({"policy": policy, "baseline": baseline, "group": group,
                                 "n_pairs": c.n_pairs, "mean_d": c.mean_d, "ci_low": c.ci_low,
                                 "ci_high": c.ci_high, "pct_change": c.pct_change})  # fmt: skip
    returns = {}
    for version in candidates:
        values = [r["discounted_return"] for r in kpi
                  if r["role"] == version and r["demand"] == Demand.SHIFTED.value]  # fmt: skip
        returns[version] = float(np.mean(values)) if values else None
    fqe = {v: _fqe(lake, v) for v in candidates}
    fqe_values = {v: (f or {}).get("value") for v, f in fqe.items()}
    fqe_rank, exam_rank = _ranks(fqe_values), _ranks(returns)
    ranking = [{"version": v, "fqe_value": fqe_values[v],
                "fqe_lessons": (fqe[v] or {}).get("lessons", 0),
                "exam_shifted_return": returns[v], "fqe_rank": fqe_rank[v],
                "exam_rank": exam_rank[v]} for v in candidates]  # fmt: skip
    return {"candidates": candidates, "reference": reference, "compare": compares,
            "ranking": ranking, "runs": len(kpi)}  # fmt: skip


def run_e8b(
    spark: SparkSession,
    lake: LakeLayout,
    generation: int,
    candidates: list[str],
    reference: str,
    config: CoreConfig = CONFIG,
) -> dict[str, Any]:
    return summarise(lake, e8b_kpi(spark, lake, generation, config), candidates, reference, config)


def _pct(row: dict[str, Any]) -> str:
    return (f"{100 * row['pct_change']:+.1f} % [{100 * np.expm1(row['ci_low']):+.1f}; "
            f"{100 * np.expm1(row['ci_high']):+.1f}]")  # fmt: skip


def render(result: dict[str, Any], map_id: str) -> str:
    names = dict(zip(result["candidates"], LABELS.values(), strict=False))
    names[result["reference"]] = f"v_g = {result['reference']}"
    names["native"] = "native"
    rows = {(c["policy"], c["baseline"], c["group"]): c for c in result["compare"]}
    lines = [
        f"# E8b trên `{map_id}`: học từ log phục vụ khi lệch phân phối",
        "",
        f"Sinh bởi `intellilight_spark_jobs.e8b` (D-032, D-046); {result['runs']} run thi. "
        "Ba ứng viên học từ cùng thế hệ, cùng siêu tham số và seed; chúng không bao giờ được "
        "thăng cấp. Thay đổi thời gian chờ là exp(trung bình d) − 1 với CI 95 % bootstrap phân "
        "tầng (D-023); âm là chờ ít hơn.",
        "",
        "## Thời gian chờ so với v_g và native",
        "",
        "| Chính sách | so với v_g, `shifted` | so với v_g, thường | so với native, `shifted` "
        "| so với native, thường |",
        "| --- | --- | --- | --- | --- |",
    ]
    for policy in [*result["candidates"], result["reference"]]:
        cells = []
        for baseline in (result["reference"], "native"):
            for group in GROUPS:
                row = rows.get((policy, baseline, group))
                cells.append("–" if row is None else _pct(row))
        lines.append(f"| {names[policy]} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## FQE trên log Live của thành phố so với kỳ thi",
        "",
        "Hạng 1 là giá trị cao nhất (reward âm: chờ ít nhất). Return kỳ thi là trung bình "
        "`discounted_return` trên 8 kịch bản `shifted`.",
        "",
        "| Ứng viên | FQE | Bài học Live | Hạng FQE | Return kỳ thi | Hạng kỳ thi |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in result["ranking"]:
        fqe = "–" if r["fqe_value"] is None else f"{r['fqe_value']:.3f}"
        ret = "–" if r["exam_shifted_return"] is None else f"{r['exam_shifted_return']:.3f}"
        lines.append(f"| {names[r['version']]} | {fqe} | {r['fqe_lessons']} | "
                     f"{r['fqe_rank'] or '–'} | {ret} | {r['exam_rank'] or '–'} |")  # fmt: skip
    same = [r["fqe_rank"] == r["exam_rank"] for r in result["ranking"]]
    lines += ["", f"FQE xếp hạng **{'giống' if all(same) else 'khác'}** kỳ thi "
              f"({sum(same)}/{len(same)} ứng viên cùng hạng).", ""]  # fmt: skip
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_spark_jobs.e8b")
    parser.add_argument("--generation", type=int, required=True)
    parser.add_argument("--candidates", nargs=3, required=True, help="(a) (b) (c)")
    parser.add_argument("--reference", required=True, help="v_g, the model serving the city")
    parser.add_argument("--map", default="dbp")
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    parser.add_argument("--report", type=Path, help="write report.md and e8b.json here")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    spark = job_session("intellilight-e8b", lake.root, cluster=False)
    try:
        result = run_e8b(spark, lake, args.generation, args.candidates, args.reference)
    finally:
        spark.stop()
    if args.report:
        args.report.mkdir(parents=True, exist_ok=True)
        (args.report / "report.md").write_text(render(result, args.map), encoding="utf-8")
        (args.report / "e8b.json").write_text(json.dumps(result, indent=2) + "\n",
                                              encoding="utf-8")  # fmt: skip
    print(json.dumps(result["ranking"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
