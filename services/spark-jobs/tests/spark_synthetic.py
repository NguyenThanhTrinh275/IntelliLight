"""A small synthetic lake written through the core contracts, for the Spark job tests."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from intellilight_core.config import CONFIG
from intellilight_core.ids import parse_run_id
from intellilight_core.phases import FORCED_ACTION, Action, forced_reason
from intellilight_core.schema import SCHEMAS, validate
from intellilight_core.storage import LakeLayout, join, mark_success, write_bytes, write_parquet

T0 = datetime(2026, 10, 21, 8, 0, tzinfo=UTC)
TRANSITION_S = 4  # yellow + all-red after NEXT: a new green starts 4 s later


@dataclass
class Light:
    tls_id: str
    phase_lanes: list[list[str]]  # incoming lanes per green phase
    out_lanes: list[str] = field(default_factory=list)
    chains: dict[str, list[str]] = field(default_factory=dict)  # lane -> detector_lanes

    @property
    def n_green(self) -> int:
        return len(self.phase_lanes)


@dataclass
class SyntheticRun:
    run_id: str
    scenario_id: str = "toy-mid-hcm-r1"
    decisions: list[dict] = field(default_factory=list)
    lane_obs: list[dict] = field(default_factory=list)
    complete: bool = True
    policy: str = "random"
    model_version: str | None = None
    trips: list[dict] = field(default_factory=list)
    probe: list[dict] = field(default_factory=list)
    n_teleports: int = 0
    cooldown_s: int = 0

    @property
    def mode(self) -> str:
        return self.policy  # model, random or native, as the worker logs it

    @property
    def end_s(self) -> int:
        return CONFIG.warmup_s + CONFIG.measure_s + self.cooldown_s


def _obs(p_max: int, sim_time: int, phase: int, elapsed: int) -> list[float]:
    """Finite stand-in state vectors that identify their grid point."""
    vector = [0.0] * (5 * p_max + 3)
    vector[0], vector[1], vector[2] = sim_time / 10_000, float(phase), elapsed / 120
    return vector


def decision_row(
    run_id: str,
    tls_id: str,
    t: int,
    phase: int,
    elapsed: int,
    action: Action,
    p_max: int,
    mode: str = "random",
    model_version: str | None = None,
) -> dict:
    reason = forced_reason(elapsed)
    requested = mode != "native" and reason is None
    return {
        "run_id": run_id,
        "sim_time": t,
        "tls_id": tls_id,
        "mode": mode,
        "obs": _obs(p_max, t, phase, elapsed),
        "action_requested": int(action) if requested else None,
        "action_applied": int(action),
        "prob": 0.5 if requested else 1.0,
        "rejected_reason": None,
        "phase_index": phase,
        "green_elapsed": elapsed,
        "forced_reason": None if reason is None else reason.value,
        "applied_sim_time": None,
        "model_version": model_version,
    }


def drive_light(
    run: SyntheticRun, light: Light, end_s: int, p_max: int, rng: np.random.Generator
) -> None:
    """Rows of a light under a random policy, with the controller's timing (D-016)."""
    phase, green_start = 0, 0
    for t in range(CONFIG.decision_period_s, end_s + 1, CONFIG.decision_period_s):
        if t < green_start:
            continue  # yellow or all-red: no row
        elapsed = t - green_start
        reason = forced_reason(elapsed)
        if reason is not None:
            action = FORCED_ACTION[reason]
        else:
            action = Action.NEXT if rng.random() < 0.4 else Action.KEEP
        run.decisions.append(decision_row(run.run_id, light.tls_id, t, phase, elapsed, action,
                                          p_max, run.mode, run.model_version))  # fmt: skip
        if action is Action.NEXT:
            phase, green_start = (phase + 1) % light.n_green, t + TRANSITION_S


def lane_rows(run_id: str, t: int, light: Light, queue: dict[str, float]) -> list[dict]:
    rows = []
    for lane in sorted({lane for lanes in light.phase_lanes for lane in lanes} | set(
            light.out_lanes)):  # fmt: skip
        q = float(np.float32(queue.get(lane, 0.0)))
        rows.append({
            "run_id": run_id, "sim_time": t, "lane_id": lane, "tls_id": light.tls_id,
            "jam_length_m": q * 100.0, "detector_len_m": 100.0, "queue_ratio": q,
            "occupancy": 10.0, "mean_speed": 5.0, "vehicle_count": 1,
        })  # fmt: skip
    return rows


def dim_tables(lights: list[Light]) -> tuple[pa.Table, pa.Table]:
    tls = [{"tls_id": light.tls_id, "x": 0.0, "y": 0.0, "n_green_phases": light.n_green,
            "native_type": "actuated"} for light in lights]  # fmt: skip
    lanes = []
    for light in lights:
        served: dict[str, list[int]] = {}
        for k, phase_lanes in enumerate(light.phase_lanes):
            for lane in phase_lanes:
                served.setdefault(lane, []).append(k)
        for lane, phases in served.items():
            lanes.append({"lane_id": lane, "tls_id": light.tls_id, "role": "in",
                          "phases": phases, "length_m": 100.0, "detector_len_m": 100.0,
                          "detector_id": f"e2_{light.tls_id}_{lane}",
                          "detector_lanes": light.chains.get(lane, [lane])})  # fmt: skip
        for lane in light.out_lanes:
            lanes.append({"lane_id": lane, "tls_id": light.tls_id, "role": "out",
                          "phases": [0], "length_m": 100.0, "detector_len_m": 100.0,
                          "detector_id": f"e2o_{light.tls_id}_{lane}",
                          "detector_lanes": [lane]})  # fmt: skip
    dim_tls = pa.Table.from_pylist(tls, schema=SCHEMAS["dim_tls"])
    dim_lane = pa.Table.from_pylist(lanes, schema=SCHEMAS["dim_lane"])
    validate("dim_tls", dim_tls)
    validate("dim_lane", dim_lane)
    return dim_tls, dim_lane


def run_meta(run: SyntheticRun, generation: int) -> pa.Table:
    from intellilight_core.ids import parse_scenario_id

    _, stage, _ = parse_run_id(run.run_id)
    _, demand, mix, seed = parse_scenario_id(run.scenario_id)
    row = {
        "run_id": run.run_id, "generation": generation, "stage": stage.value,
        "policy": run.policy, "model_version": run.model_version, "scenario_id": run.scenario_id,
        "demand": demand.value, "mix": mix, "route_seed": seed, "sumo_seed": seed,
        "epsilon": 0.0, "warmup_s": CONFIG.warmup_s,
        "duration_s": CONFIG.warmup_s + CONFIG.measure_s, "n_teleports": run.n_teleports,
        "sim_speed": 100.0, "pod": None, "started_at": T0, "finished_at": T0,
        "cooldown_s": run.cooldown_s, "n_inserted": 1,
        "n_pending_insert": 0,
    }  # fmt: skip
    return pa.Table.from_pylist([row], schema=SCHEMAS["run_meta"])


def _parquet(table: pa.Table) -> bytes:
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    return buffer.getvalue()


def write_lake(
    root: Path, map_id: str, lights: list[Light], runs: list[SyntheticRun], generation: int = 0
) -> LakeLayout:
    lake = LakeLayout(f"file://{root}")
    static = lake.static_dir(map_id)
    dim_tls, dim_lane = dim_tables(lights)
    write_bytes(join(static, "dim_tls.parquet"), _parquet(dim_tls))
    write_bytes(join(static, "dim_lane.parquet"), _parquet(dim_lane))
    mark_success(static)
    manifest = {str(i): {"run_id": run.run_id, "stage": parse_run_id(run.run_id)[1].value}
                for i, run in enumerate(runs)}  # fmt: skip
    write_bytes(lake.manifest(generation), json.dumps(manifest).encode())
    for run in runs:
        tables = {
            "signal_decision": pa.Table.from_pylist(run.decisions,
                                                    schema=SCHEMAS["signal_decision"]),
            "lane_obs": pa.Table.from_pylist(run.lane_obs, schema=SCHEMAS["lane_obs"]),
            "run_meta": run_meta(run, generation),
            "trip": pa.Table.from_pylist(run.trips, schema=SCHEMAS["trip"]),
            "probe": pa.Table.from_pylist(run.probe, schema=SCHEMAS["probe"]),
        }  # fmt: skip
        for name, table in tables.items():
            out = lake.bronze_run_dir(name, generation, run.run_id)
            write_parquet(name, table, out)
            if run.complete:
                mark_success(out)
    return lake


def write_live(lake: LakeLayout, runs: list[SyntheticRun], day: date) -> None:
    """Live rounds under bronze/live/<table>/date=<day>/run_id=<r>/, _SUCCESS when complete."""
    from intellilight_core.ids import parse_run_id as _parse

    for run in runs:
        tables = {
            "signal_decision": pa.Table.from_pylist(run.decisions,
                                                    schema=SCHEMAS["signal_decision"]),
            "lane_obs": pa.Table.from_pylist(run.lane_obs, schema=SCHEMAS["lane_obs"]),
            "run_meta": run_meta(run, _parse(run.run_id)[0]),
            "trip": pa.Table.from_pylist(run.trips, schema=SCHEMAS["trip"]),
            "probe": pa.Table.from_pylist(run.probe, schema=SCHEMAS["probe"]),
        }  # fmt: skip
        for name, table in tables.items():
            out = lake.bronze_live_dir(name, day, run.run_id)
            write_parquet(name, table, out)
            if run.complete:
                mark_success(out)


def trip_row(run_id: str, veh_id: str, depart: float | None, depart_delay: float,
             duration: float, waiting: float, finished: bool = True,
             vtype: str = "passenger") -> dict:  # fmt: skip
    """A tripinfo row as the worker writes it (D-018): an undeparted vehicle has no depart."""
    arrival = depart + duration if finished and depart is not None else None
    return {"run_id": run_id, "veh_id": veh_id, "vtype": vtype, "depart": depart,
            "arrival": arrival, "duration": duration, "waiting_time": waiting,
            "time_loss": waiting + 1.0, "route_length": 500.0, "depart_delay": depart_delay,
            "finished": arrival is not None}  # fmt: skip


def probe_rows(run_id: str, veh_id: str, t0: int, edges: list[tuple[str, int]],
               vtype: str = "passenger", gap_after: int | None = None) -> list[dict]:  # fmt: skip
    """One row per second on each (edge, seconds); `gap_after` drops seconds like a teleport."""
    rows, t = [], t0
    for i, (edge, seconds) in enumerate(edges):
        for _ in range(seconds):
            rows.append({"run_id": run_id, "sim_time": t, "veh_id": veh_id, "vtype": vtype,
                         "edge_id": edge, "lane_id": f"{edge}_0", "pos": 1.0, "speed": 5.0,
                         "x": 0.0, "y": 0.0})  # fmt: skip
            t += 1
        if gap_after == i:
            t += 30
    return rows
