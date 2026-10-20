"""Simulation Worker CLI.

    python -m intellilight_sim_worker.worker run     --generation 3 [--index 17]
    python -m intellilight_sim_worker.worker native  --map dbp --demand mid --seed 1
    python -m intellilight_sim_worker.worker random  --map dbp --demand high --seed 1 --index 1
    python -m intellilight_sim_worker.worker measure --map dbp --report experiments/m3_run/dbp

`run` executes one manifest entry (index from JOB_COMPLETION_INDEX on Kubernetes). `native` and
`random` build the scenario if needed and run it as g0-collect-<index> with that generation 0
policy, without a manifest. `measure` runs the milestone 3 plan and writes its report. The
lake root comes from INTELLILIGHT_LAKE_URL.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from intellilight_core.ids import Demand, Stage, format_run_id, format_scenario_id
from intellilight_core.storage import LakeLayout, lake_root_from_env

from ..scenario.builder import ensure_scenario, load_map
from .manifest import ManifestEntry, job_index, read_manifest
from .report import MEASURE_PLAN, render_report
from .run import RunSummary, run_entry

LATERAL_ARG = "--lateral-resolution"


def native_entry(
    map_id: str, demand: Demand, mix: str, seed: int, index: int, policy: str = "native"
) -> ManifestEntry:
    """A generation 0 collection run: native or random (architecture: Chính sách theo thế hệ)."""
    return ManifestEntry(
        run_id=format_run_id(0, Stage.COLLECT, index),
        stage=Stage.COLLECT,
        policy=policy,
        scenario_id=format_scenario_id(map_id, demand, mix, seed),
        sumo_seed=seed,
        epsilon=0.0,
    )


def _run(entry: ManifestEntry, lake: LakeLayout, extra: list[str]) -> RunSummary:
    with tempfile.TemporaryDirectory() as tmp:
        summary = run_entry(entry, lake, Path(tmp), extra)
    print(summary.model_dump_json(), flush=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_sim_worker.worker")
    parser.add_argument("--maps", type=Path, default=Path("scenarios"), help="repo scenarios/")
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="one manifest entry")
    run.add_argument("--generation", type=int, required=True)
    run.add_argument("--index", type=int, help="default $JOB_COMPLETION_INDEX")
    for policy in ("native", "random"):
        one = sub.add_parser(policy, help=f"one {policy} run as g0-collect-<index>")
        one.add_argument("--map", required=True)
        one.add_argument("--demand", type=Demand, default=Demand.MID)
        one.add_argument("--mix", default="hcm")
        one.add_argument("--seed", type=int, required=True, help="route_seed = sumo_seed")
        one.add_argument("--index", type=int, default=0)
        one.add_argument(LATERAL_ARG, type=float, help="SUMO sublane model (resolution in m)")
    measure = sub.add_parser("measure", help="milestone 3 measurement runs and report")
    measure.add_argument("--map", required=True)
    measure.add_argument("--mix", default="hcm")
    measure.add_argument("--report", type=Path, required=True, help="report directory")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()

    if args.command == "run":
        _run(read_manifest(lake, args.generation).entry(job_index(args.index)), lake, [])
        return 0

    spec, net_path = load_map(args.maps, args.map)
    if args.command in ("native", "random"):
        ensure_scenario(spec, net_path, args.demand, args.mix, args.seed, lake)
        lateral = args.lateral_resolution
        extra = [] if lateral is None else [LATERAL_ARG, str(lateral)]
        entry = native_entry(args.map, args.demand, args.mix, args.seed, args.index, args.command)
        _run(entry, lake, extra)
        return 0

    runs = []
    for index, (demand, seed, lateral) in enumerate(MEASURE_PLAN):
        ensure_scenario(spec, net_path, demand, args.mix, seed, lake)
        extra = [] if lateral is None else [LATERAL_ARG, str(lateral)]
        runs.append(_run(native_entry(args.map, demand, args.mix, seed, index), lake, extra))
    args.report.mkdir(parents=True, exist_ok=True)
    (args.report / "report.md").write_text(render_report(args.map, runs), encoding="utf-8")
    (args.report / "runs.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in runs], indent=2) + "\n", encoding="utf-8"
    )
    print(f"report: {args.report / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
