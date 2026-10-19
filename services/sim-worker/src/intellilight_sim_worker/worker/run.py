"""One SUMO run through libsumo, written as the five bronze tables (architecture: Simulation
Worker và điều khiển đèn, Ghi đúng một lần).

Layout (D-018): vehicles depart in [0, warmup_s + measure_s), then the drain runs until the
network is empty, at most cooldown_max_s. The worker steps the grid every 5 s: it reads every
detector, logs lane_obs, and logs signal_decision for each light that shows a green phase.

Writing (D-014, invariant 8): the run first resets its own run_id= directory of every bronze
table, then writes deterministic part-00000.parquet files, and _SUCCESS last.
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from fsspec.core import url_to_fs
from pydantic import BaseModel, ConfigDict

from intellilight_core.config import CONFIG
from intellilight_core.schema import BRONZE_TABLES, SCHEMAS
from intellilight_core.storage import (
    LakeLayout,
    has_success,
    join,
    mark_success,
    reset_dir,
    write_parquet,
)

from ..scenario import sumo
from ..scenario.builder import fetch
from ..scenario.demand import ROUTES_FILE, SCENARIO_FILE, VTYPES_FILE
from ..scenario.network import parse_network
from ..scenario.static import DETECTORS_FILE, DIM_LANE_FILE, DIM_TLS_FILE, NET_FILE
from .manifest import ManifestEntry
from .observe import LaneObsLog, MapView, read_detectors
from .outputs import FCD_ATTRIBUTES, RunStats, read_probe, read_stats, read_trips
from .tracker import NativeDecisions, green_state

POD_ENV = "POD_NAME"  # set from the pod name by the Helm chart (downward API); unset on a laptop
FCD_FILE = "fcd.csv"
TRIPINFO_FILE = "tripinfo.xml"
STATS_FILE = "stats.xml"
LOG_FILE = "sumo.log"


class RunSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    scenario_id: str
    policy: str
    sumo_args: list[str]
    sim_end_s: int
    cooldown_s: int
    n_loaded: int
    n_teleports: int
    wall_sim_s: float  # SUMO and the 5 s loop
    wall_total_s: float  # also fetching inputs, parsing outputs and writing bronze
    sim_speed: float
    rows: dict[str, int]
    bytes: dict[str, int]


def sumo_command(work: Path, entry: ManifestEntry, extra_args: Sequence[str] = ()) -> list[str]:
    static, scenario = work / "static", work / "scenario"
    return [
        sumo.binary("sumo"),
        "-n", str(static / NET_FILE),
        "-a", f"{static / DETECTORS_FILE},{scenario / VTYPES_FILE}",
        "-r", str(scenario / ROUTES_FILE),
        "--begin", "0",
        "--seed", str(entry.sumo_seed),
        "--time-to-teleport", str(CONFIG.time_to_teleport_s),
        "--no-step-log", "--duration-log.disable",
        "--log", str(work / LOG_FILE),
        "--statistic-output", str(work / STATS_FILE),
        "--tripinfo-output", str(work / TRIPINFO_FILE),
        "--tripinfo-output.write-unfinished", "true",
        "--tripinfo-output.write-undeparted", "true",
        "--fcd-output", str(work / FCD_FILE),
        "--fcd-output.attributes", ",".join(FCD_ATTRIBUTES),
        "--fcd-output.skip-empty", "true",  # a CSV row per empty time step breaks the columns
        "--device.fcd.begin", str(CONFIG.warmup_s),  # probe only from warm-up end (D-018)
        *extra_args,
    ]  # fmt: skip


def _simulate(
    work: Path, entry: ManifestEntry, view: MapView, extra_args: Sequence[str]
) -> tuple[LaneObsLog, NativeDecisions, int]:
    """Step the grid until the drain ends; return the logs and the last grid point."""
    ls = sumo.libsumo()
    lane_log = LaneObsLog(entry.run_id, view)
    decisions = NativeDecisions(entry.run_id)
    period = CONFIG.decision_period_s
    demand_end = CONFIG.warmup_s + CONFIG.measure_s
    hard_end = demand_end + CONFIG.cooldown_max_s
    ls.start(sumo_command(work, entry, extra_args))
    try:
        t = period  # detectors have a complete interval from the first grid point on
        while True:
            ls.simulationStep(t)
            lanes = lane_log.add(t, read_detectors(ls.lanearea, view.detector_ids))
            for light in view.controlled:
                green = green_state(
                    light.green,
                    ls.trafficlight.getPhase(light.tls_id),
                    ls.trafficlight.getSpentDuration(light.tls_id),
                )
                obs = None if green is None else view.state(light, lanes, green)
                decisions.observe(t, light.tls_id, green, obs)
            drained = ls.simulation.getMinExpectedNumber() == 0
            if t >= demand_end and (drained or t >= hard_end):
                return lane_log, decisions, t
            t += period
    finally:
        ls.close()  # SUMO writes fcd, tripinfo and statistics here


def _run_meta(
    entry: ManifestEntry,
    stats: RunStats,
    sim_end_s: int,
    wall_sim_s: float,
    started_at: datetime,
    finished_at: datetime,
) -> pa.Table:
    demand_end = CONFIG.warmup_s + CONFIG.measure_s
    row = {
        "run_id": entry.run_id,
        "generation": entry.generation,
        "stage": entry.stage.value,
        "policy": entry.policy,
        "model_version": entry.model_version,
        "scenario_id": entry.scenario_id,
        "demand": entry.demand.value,
        "mix": entry.mix,
        "route_seed": entry.route_seed,
        "sumo_seed": entry.sumo_seed,
        "epsilon": entry.epsilon,
        "warmup_s": CONFIG.warmup_s,
        "duration_s": demand_end,  # the drain is in cooldown_s (D-035)
        "n_teleports": stats.n_teleports,
        "sim_speed": sim_end_s / wall_sim_s,
        "pod": os.environ.get(POD_ENV),
        "started_at": started_at,
        "finished_at": finished_at,
        "cooldown_s": sim_end_s - demand_end,
        "n_inserted": stats.n_inserted,
        "n_pending_insert": stats.n_pending_insert,
    }
    return pa.Table.from_pylist([row], schema=SCHEMAS["run_meta"])


def _size(dir_url: str) -> int:
    fs, path = url_to_fs(dir_url)
    return sum(fs.size(p) for p in fs.find(path))


def run_entry(
    entry: ManifestEntry, lake: LakeLayout, work: Path, extra_sumo_args: Sequence[str] = ()
) -> RunSummary:
    """Run one manifest entry and write its bronze tables; work is a scratch directory."""
    if entry.policy != "native":
        raise NotImplementedError(
            "model and random policies need the signal controller and PolicyClient (milestone 5)"
        )
    started = time.monotonic()
    started_at = datetime.now(UTC)
    dirs = {t: lake.bronze_run_dir(t, entry.generation, entry.run_id) for t in BRONZE_TABLES}
    for dir_url in dirs.values():
        reset_dir(dir_url)

    static_url = lake.static_dir(entry.map_id)
    if not has_success(static_url):
        raise FileNotFoundError(f"{static_url} is incomplete; run make map-static first")
    scenario_url = lake.scenario_dir(entry.scenario_id)
    work.mkdir(parents=True, exist_ok=True)
    fetch(static_url, (NET_FILE, DETECTORS_FILE, DIM_TLS_FILE, DIM_LANE_FILE), work / "static")
    fetch(scenario_url, (ROUTES_FILE, VTYPES_FILE, SCENARIO_FILE), work / "scenario")
    view = MapView.from_static(
        parse_network(work / "static" / NET_FILE),
        pq.read_table(work / "static" / DIM_TLS_FILE),
        pq.read_table(work / "static" / DIM_LANE_FILE),
    )

    sim_started = time.monotonic()
    lane_log, decisions, sim_end = _simulate(work, entry, view, extra_sumo_args)
    wall_sim = time.monotonic() - sim_started
    stats = read_stats(work / STATS_FILE)
    tables = {
        "signal_decision": decisions.table(),
        "lane_obs": lane_log.table(),
        "probe": read_probe(work / FCD_FILE, entry.run_id),
        "trip": read_trips(work / TRIPINFO_FILE, entry.run_id),
        "run_meta": _run_meta(entry, stats, sim_end, wall_sim, started_at, datetime.now(UTC)),
    }
    for name, table in tables.items():
        write_parquet(name, table, dirs[name])
    for dir_url in dirs.values():
        mark_success(dir_url)
    return RunSummary(
        run_id=entry.run_id,
        scenario_id=entry.scenario_id,
        policy=entry.policy,
        sumo_args=list(extra_sumo_args),
        sim_end_s=sim_end,
        cooldown_s=sim_end - CONFIG.warmup_s - CONFIG.measure_s,
        n_loaded=stats.n_loaded,
        n_teleports=stats.n_teleports,
        wall_sim_s=round(wall_sim, 2),
        wall_total_s=round(time.monotonic() - started, 2),
        sim_speed=round(sim_end / wall_sim, 1),
        rows={name: table.num_rows for name, table in tables.items()},
        bytes={name: _size(join(d)) for name, d in dirs.items()},
    )
