"""Scenario Builder CLI.

    python -m intellilight_sim_worker.scenario static   --map dbp
    python -m intellilight_sim_worker.scenario scenario --map dbp --demand high --mix hcm --seed 101
    python -m intellilight_sim_worker.scenario check    --map dbp --demand high --seeds 1001-1008

The lake root comes from INTELLILIGHT_LAKE_URL (or --lake).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from intellilight_core.ids import Demand
from intellilight_core.storage import LakeLayout, lake_root_from_env

from .builder import ensure_scenario, fetch, load_map
from .check import render_report, run_native
from .demand import ROUTES_FILE, VTYPES_FILE
from .static import DETECTORS_FILE, NET_FILE, build_static, publish_static


def _seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        low, _, high = part.partition("-")
        seeds += list(range(int(low), int(high or low) + 1))
    return seeds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_sim_worker.scenario")
    parser.add_argument("--maps", type=Path, default=Path("scenarios"), help="repo scenarios/")
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("static", "scenario", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--map", required=True)
        if name != "static":
            cmd.add_argument("--demand", type=Demand, default=Demand.HIGH)
            cmd.add_argument("--mix", default="hcm")
            cmd.add_argument("--force", action="store_true", help="rebuild existing scenarios")
        if name == "scenario":
            cmd.add_argument("--seed", type=int, required=True)
        if name == "check":
            cmd.add_argument("--seeds", type=_seeds, default=_seeds("1001-1008"))
            cmd.add_argument("--report", type=Path, required=True, help="report directory")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()
    spec, net_path = load_map(args.maps, args.map)

    if args.command == "scenario":
        print(ensure_scenario(spec, net_path, args.demand, args.mix, args.seed, lake, args.force))
        return 0

    static = build_static(net_path)
    static_url = publish_static(static, net_path, spec.map_id, lake)
    print(f"static: {static_url}")
    if args.command == "static":
        return 0

    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        fetch(static_url, (NET_FILE, DETECTORS_FILE), work / "static")
        for seed in args.seeds:
            url = ensure_scenario(spec, net_path, args.demand, args.mix, seed, lake, args.force)
            local = fetch(url, (ROUTES_FILE, VTYPES_FILE), work / f"scenario-{seed}")
            run = run_native(
                static.network,
                work / "static" / NET_FILE,
                work / "static" / DETECTORS_FILE,
                local,
                url.rsplit("/", 1)[-1],
                seed,
                work / f"run-{seed}",
            )
            runs.append(run)
            print(
                f"{run.scenario_id}: teleports {run.teleports} ({run.teleport_share:.2%}), "
                f"W {run.mean_wait_s:.0f} s, {'ok' if run.passed else 'FAIL'}"
            )
    args.report.mkdir(parents=True, exist_ok=True)
    (args.report / "report.md").write_text(
        render_report(spec.map_id, static.network, static.lane_rows, runs, args.demand.value),
        encoding="utf-8",
    )
    (args.report / "runs.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in runs], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"report: {args.report / 'report.md'}")
    return 0 if all(r.passed for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
