"""Simulation Worker CLI.

    python -m intellilight_sim_worker.worker run     --generation 3 [--stage collect] [--index 17]
    python -m intellilight_sim_worker.worker native  --map dbp --demand mid --seed 1
    python -m intellilight_sim_worker.worker random  --map dbp --demand high --seed 1 --index 1
    python -m intellilight_sim_worker.worker measure --map dbp --report experiments/m3_run/dbp
    python -m intellilight_sim_worker.worker plan0   --map dbp --runs 12
    python -m intellilight_sim_worker.worker local   --generation 0 --jobs 12
    python -m intellilight_sim_worker.worker exam    --generation 1 --map dbp
    python -m intellilight_sim_worker.worker local   --generation 1 --stage eval
    python -m intellilight_sim_worker.worker plan-collect --generation 1 --map dbp
    python -m intellilight_sim_worker.worker live    --map dbp --speed 4 [--rounds 1]

`run` executes one manifest entry (index from JOB_COMPLETION_INDEX on Kubernetes); with --stage,
the index counts the entries of that stage only, so each stage's Indexed Job has pods 0..n-1.
`native` and `random` build the scenario if needed and run it as g0-collect-<index> with that
generation 0 policy, without a manifest. `measure` runs the milestone 3 plan and writes its
report. `plan0` writes the generation 0 manifest (half native, half random) and builds its
scenarios; `exam` appends the exam of generation g (candidate v<g>, models/current.json or
native, and native on the 24 exam scenarios) to its manifest and builds those scenarios.
`plan-collect` appends the collection runs of a generation, driven by models/current.json (or
native and random pairs while native serves, D-042; generation 0 gets the plan0 manifest).
The planning commands write the number of runs of their stage to --count-file for the workflow.
`local` runs the entries of a manifest, optionally of one stage, in parallel processes on this
machine, as the Indexed Job does on Kubernetes. `live` runs Live Simulator rounds against the
Policy Service at --policy-url (default INTELLILIGHT_POLICY_URL), k = --speed times faster than
real time, until --rounds are done (0: forever, as the Deployment does), printing its events as
JSON lines; epsilon_live of run_meta comes from INTELLILIGHT_EPSILON_LIVE, as for the Policy
Service. The lake root comes from INTELLILIGHT_LAKE_URL.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from fsspec.core import url_to_fs

from intellilight_core.config import CONFIG
from intellilight_core.ids import (
    Demand,
    Stage,
    candidate_version,
    format_run_id,
    format_scenario_id,
)
from intellilight_core.model import METADATA_FILE, read_current
from intellilight_core.storage import LakeLayout, join, lake_root_from_env

from ..live.remote import RemotePolicy
from ..live.simulate import LiveSummary, Pacer, run_round
from ..live.state import live_state_from_env
from ..scenario.builder import ensure_scenario, load_map
from ..stream.kafka import BOOTSTRAP_ENV, KafkaEvents, kafka_events_from_env
from ..stream.replay import REPLAY_TOPICS, replay_run
from .manifest import (
    Manifest,
    ManifestEntry,
    collect,
    e8b_exam,
    exam,
    final_test,
    generation0,
    job_index,
    read_manifest,
    stage_entries,
    stage_entry,
    write_manifest,
)
from .report import MEASURE_PLAN, render_report
from .run import RunSummary, run_entry, run_in_process

LATERAL_ARG = "--lateral-resolution"
POLICY_URL_ENV = "INTELLILIGHT_POLICY_URL"
EPSILON_LIVE_ENV = "INTELLILIGHT_EPSILON_LIVE"  # shared with the Policy Service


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


def run_local(
    lake: LakeLayout, generation: int, jobs: int, stage: Stage | None = None
) -> list[dict]:
    entries = [e for e in read_manifest(lake, generation).root.values()
               if stage is None or e.stage is stage]  # fmt: skip
    spawn = multiprocessing.get_context("spawn")  # not fork: an s3 lake runs an fsspec I/O thread
    with ProcessPoolExecutor(max_workers=jobs, mp_context=spawn) as pool:
        futures = [pool.submit(run_in_process, e.model_dump_json(), lake.root) for e in entries]
        summaries = []
        for future in futures:
            summary = future.result()
            print(json.dumps(summary), flush=True)
            summaries.append(summary)
    return summaries


def _existing_manifest(lake: LakeLayout, generation: int) -> Manifest:
    fs, path = url_to_fs(lake.manifest(generation))
    return read_manifest(lake, generation) if fs.exists(path) else Manifest({})


def _build_scenarios(manifest: Manifest, stage: Stage, spec, net_path: Path, lake) -> None:
    """Every scenario the runs of a stage drive, built once in the lake (Scenario Builder)."""
    for scenario_id in sorted({e.scenario_id for e in stage_entries(manifest, stage)}):
        entry = next(e for e in manifest.root.values() if e.scenario_id == scenario_id)
        ensure_scenario(spec, net_path, entry.demand, entry.mix, entry.route_seed, lake)


def _write_count(path: Path | None, manifest: Manifest, stage: Stage) -> None:
    """The size of the stage's Indexed Job, read by the generation workflow."""
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(len(stage_entries(manifest, stage))), encoding="utf-8")


def plan_exam_runs(
    lake: LakeLayout, generation: int, map_id: str, mix: str, spec, net_path: Path
) -> Manifest:
    """Append the exam to the generation manifest and build its scenarios (architecture: Kỳ thi).

    The candidate must already be trained; the current model is models/current.json, or native
    before the first promotion.
    """
    candidate = lake.model_dir(candidate_version(generation))
    fs, path = url_to_fs(join(candidate, METADATA_FILE))
    if not fs.exists(path):
        raise FileNotFoundError(f"{candidate} holds no model; train it first")
    pointer = read_current(lake)
    manifest = exam(generation, map_id, None if pointer is None else pointer.version,
                    _existing_manifest(lake, generation), mix)  # fmt: skip
    _build_scenarios(manifest, Stage.EVAL, spec, net_path, lake)
    write_manifest(lake, generation, manifest)
    return manifest


def plan_e8b_exam(
    lake: LakeLayout, generation: int, map_id: str, versions: list[str], mix: str, spec,
    net_path: Path,
) -> Manifest:  # fmt: skip
    """Append the E8b exam (D-032) to the generation manifest and build its scenarios."""
    for version in versions:
        fs, path = url_to_fs(join(lake.model_dir(version), METADATA_FILE))
        if not fs.exists(path):
            raise FileNotFoundError(f"{lake.model_dir(version)} holds no model; train it first")
    manifest = e8b_exam(generation, map_id, versions, _existing_manifest(lake, generation), mix)
    _build_scenarios(manifest, Stage.EVAL, spec, net_path, lake)
    write_manifest(lake, generation, manifest)
    return manifest


def plan_final_test(
    lake: LakeLayout, generation: int, map_id: str, mix: str, spec, net_path: Path
) -> Manifest:
    """Append the final test set to the manifest of the last generation and build its scenarios:
    the current model (models/current.json) against native, once (architecture: Kỳ thi, D-050)."""
    pointer = read_current(lake)
    manifest = final_test(generation, map_id, None if pointer is None else pointer.version,
                          _existing_manifest(lake, generation), mix)  # fmt: skip
    _build_scenarios(manifest, Stage.TEST, spec, net_path, lake)
    write_manifest(lake, generation, manifest)
    return manifest


def plan_collect_runs(
    lake: LakeLayout, generation: int, map_id: str, n_runs: int, mix: str, spec, net_path: Path
) -> Manifest:
    """Append the collection of a generation, after its promotion step (D-041, D-042).

    Generation 0 gets the plan0 manifest: it never drives a model, whatever models/current.json
    says. Later generations drive the current model, or pair native and random while native
    serves.
    """
    pointer = read_current(lake) if generation > 0 else None
    manifest = collect(generation, map_id, None if pointer is None else pointer.version, n_runs,
                       _existing_manifest(lake, generation), mix)  # fmt: skip
    _build_scenarios(manifest, Stage.COLLECT, spec, net_path, lake)
    write_manifest(lake, generation, manifest)
    return manifest


def live_rounds(lake: LakeLayout, spec, net_path: Path, args: argparse.Namespace) -> None:
    if not args.policy_url:
        raise SystemExit(f"set --policy-url or {POLICY_URL_ENV}")
    # --speed 0 runs unpaced: only for rounds whose lights all stay native (E8b, D-046)
    pacer = Pacer(args.speed or None)
    demand = Demand(args.demand) if args.demand else None
    epsilon = float(os.environ.get(EPSILON_LIVE_ENV) or CONFIG.epsilon_live)
    remote = RemotePolicy(args.policy_url)
    on_state = live_state_from_env()  # live_state for the web when Postgres is there (D-046)
    on_events = kafka_events_from_env()  # events for the streaming monitor (D-047)
    try:
        done = 0
        while args.rounds == 0 or done < args.rounds:
            with tempfile.TemporaryDirectory() as tmp:
                summary: LiveSummary = run_round(lake, spec, net_path, args.mix, remote, Path(tmp),
                                                 epsilon=epsilon, pacer=pacer,
                                                 demand=demand, on_state=on_state,
                                                 on_events=on_events)  # fmt: skip
            print(json.dumps({"event": "summary", **summary.model_dump(mode="json")}), flush=True)
            done += 1
    finally:
        remote.close()


def replay(lake: LakeLayout, args: argparse.Namespace) -> None:
    """The Replay Producer (D-033): one old run as events of `regions` prefixed regions."""
    if not args.bootstrap:
        raise SystemExit(f"set --bootstrap or {BOOTSTRAP_ENV}")
    sink = KafkaEvents(args.bootstrap)

    def progress(sim_time: int, counts: dict[str, int]) -> None:
        print(json.dumps({"event": "replay", "sim_time": sim_time, "events": counts}), flush=True)

    summary = replay_run(lake, args.run_id, sink, args.speed, args.regions, args.start,
                         tuple(args.topics), on_progress=progress)  # fmt: skip
    print(json.dumps({"event": "summary", **summary.model_dump(mode="json"),
                      "failures": sink.failures}), flush=True)  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intellilight_sim_worker.worker")
    parser.add_argument("--maps", type=Path, default=Path("scenarios"), help="repo scenarios/")
    parser.add_argument("--lake", help="lake root URL; default $INTELLILIGHT_LAKE_URL")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="one manifest entry")
    run.add_argument("--generation", type=int, required=True)
    run.add_argument("--index", type=int, help="default $JOB_COMPLETION_INDEX")
    run.add_argument("--stage", type=Stage, help="the index counts the entries of this stage")
    for policy in ("native", "random"):
        one = sub.add_parser(policy, help=f"one {policy} run as g0-collect-<index>")
        one.add_argument("--map", required=True)
        one.add_argument("--demand", type=Demand, default=Demand.MID)
        one.add_argument("--mix", default="hcm")
        one.add_argument("--seed", type=int, required=True, help="route_seed = sumo_seed")
        one.add_argument("--index", type=int, default=0)
        one.add_argument(LATERAL_ARG, type=float, help="SUMO sublane model (resolution in m)")
    plan0 = sub.add_parser("plan0", help="write the generation 0 manifest and its scenarios")
    plan0.add_argument("--map", required=True)
    plan0.add_argument("--runs", type=int, default=12, help="even: half native, half random")
    plan0.add_argument("--mix", default="hcm")
    plan0.add_argument("--count-file", type=Path, help="write the number of runs here")
    local = sub.add_parser("local", help="run every entry of a manifest on this machine")
    local.add_argument("--generation", type=int, required=True)
    local.add_argument("--jobs", type=int, default=8, help="parallel SUMO processes")
    local.add_argument("--stage", type=Stage, help="only the entries of this stage")
    plan_exam = sub.add_parser("exam", help="append the exam of a generation to its manifest")
    plan_exam.add_argument("--generation", type=int, required=True)
    plan_exam.add_argument("--map", required=True)
    plan_exam.add_argument("--mix", default="hcm")
    plan_exam.add_argument("--count-file", type=Path, help="write the number of runs here")
    plan_e8b = sub.add_parser("e8b-exam", help="append the E8b exam (D-032) to a manifest")
    plan_e8b.add_argument("--generation", type=int, required=True)
    plan_e8b.add_argument("--map", required=True)
    plan_e8b.add_argument("--versions", nargs="+", required=True, help="models besides native")
    plan_e8b.add_argument("--mix", default="hcm")
    plan_final = sub.add_parser("final-test", help="append the final test set to a manifest")
    plan_final.add_argument("--generation", type=int, required=True, help="the last generation")
    plan_final.add_argument("--map", required=True)
    plan_final.add_argument("--mix", default="hcm")
    plan_final.add_argument("--count-file", type=Path, help="write the number of runs here")
    plan_collect = sub.add_parser("plan-collect", help="append the collection of a generation")
    plan_collect.add_argument("--generation", type=int, required=True)
    plan_collect.add_argument("--map", required=True)
    plan_collect.add_argument("--runs", type=int, default=12)
    plan_collect.add_argument("--mix", default="hcm")
    plan_collect.add_argument("--count-file", type=Path, help="write the number of runs here")
    live = sub.add_parser("live", help="Live Simulator rounds against the Policy Service")
    live.add_argument("--map", required=True)
    live.add_argument("--mix", default="hcm")
    live.add_argument("--policy-url", default=os.environ.get(POLICY_URL_ENV))
    live.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="k <= 4 (D-020); 0 runs unpaced, for all-native rounds (E8b)",
    )
    live.add_argument(
        "--demand",
        choices=[d.value for d in Demand],
        help="fix the level of every round (E8b: shifted); default low, mid, high",
    )
    live.add_argument("--rounds", type=int, default=0, help="0: until stopped")
    rep = sub.add_parser("replay", help="Replay Producer: an old run as Kafka events (D-033)")
    rep.add_argument("--run-id", required=True, help="a run of bronze, e.g. g0-collect-011")
    rep.add_argument("--speed", type=float, default=10.0, help="simulated seconds per second")
    rep.add_argument("--regions", type=int, default=1, help="copies r0-, r1-, ... of the run")
    rep.add_argument("--start", type=int, default=0, help="first simulated second to replay")
    rep.add_argument("--topics", nargs="+", choices=REPLAY_TOPICS, default=list(REPLAY_TOPICS))
    rep.add_argument("--bootstrap", default=os.environ.get(BOOTSTRAP_ENV))
    measure = sub.add_parser("measure", help="milestone 3 measurement runs and report")
    measure.add_argument("--map", required=True)
    measure.add_argument("--mix", default="hcm")
    measure.add_argument("--report", type=Path, required=True, help="report directory")
    args = parser.parse_args(argv)
    lake = LakeLayout(args.lake) if args.lake else lake_root_from_env()

    if args.command == "run":
        manifest, index = read_manifest(lake, args.generation), job_index(args.index)
        entry = manifest.entry(index) if args.stage is None else stage_entry(
            manifest, args.stage, index)  # fmt: skip
        _run(entry, lake, [])
        return 0
    if args.command == "local":
        run_local(lake, args.generation, args.jobs, args.stage)
        return 0
    if args.command == "replay":
        replay(lake, args)
        return 0

    spec, net_path = load_map(args.maps, args.map)
    if args.command == "plan0":
        manifest = generation0(args.map, args.runs, args.mix)
        _build_scenarios(manifest, Stage.COLLECT, spec, net_path, lake)
        print(write_manifest(lake, 0, manifest))
        _write_count(args.count_file, manifest, Stage.COLLECT)
        return 0
    if args.command == "exam":
        manifest = plan_exam_runs(lake, args.generation, args.map, args.mix, spec, net_path)
        print(lake.manifest(args.generation))
        _write_count(args.count_file, manifest, Stage.EVAL)
        return 0
    if args.command == "e8b-exam":
        plan_e8b_exam(lake, args.generation, args.map, args.versions, args.mix, spec, net_path)
        print(lake.manifest(args.generation))
        return 0
    if args.command == "final-test":
        manifest = plan_final_test(lake, args.generation, args.map, args.mix, spec, net_path)
        print(lake.manifest(args.generation))
        _write_count(args.count_file, manifest, Stage.TEST)
        return 0
    if args.command == "plan-collect":
        manifest = plan_collect_runs(lake, args.generation, args.map, args.runs, args.mix, spec,
                                     net_path)  # fmt: skip
        print(lake.manifest(args.generation))
        _write_count(args.count_file, manifest, Stage.COLLECT)
        return 0
    if args.command == "live":
        live_rounds(lake, spec, net_path, args)
        return 0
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
