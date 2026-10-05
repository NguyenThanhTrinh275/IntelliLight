"""Fast shared-policy traffic world; one SUMO simulation, all signals observed together.

Preserves native yellow/all-red transitions. Only green durations become controllable.
This is an explicit TraCI/libsumo adapter, independent of SUMO-RL's single-agent factory.
"""
from __future__ import annotations

import bisect
import importlib
import json
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import traci
import traci.constants as tc

from .scenario import Scenario, write_json

OBSERVATION_VERSION = "relative-phase-density-queue-downstream-v1"
ACTION_VERSION = "keep-next-native-clearance-v1"
REWARD_VERSION = "negative-mean-normalized-queue-x10-v1"


@dataclass
class WorldConfig:
    seconds: int = 3600
    delta: int = 5
    min_green: int = 10
    max_green: int = 60
    teleport: int = 300
    backend: str = "libsumo"
    sumo_threads: int = 1
    gui: bool = False
    telemetry: bool = False

    def validate(self) -> None:
        if self.seconds <= 0 or self.delta <= 0 or self.seconds % self.delta:
            raise ValueError("seconds must be a positive multiple of delta")
        if self.min_green <= 0 or self.max_green < self.min_green or self.sumo_threads < 1:
            raise ValueError("Invalid green timing or thread count")
        if self.backend not in ("libsumo", "traci"):
            raise ValueError("backend must be libsumo or traci")
        if self.gui and self.backend != "traci":
            raise ValueError("GUI requires backend=traci")


def signature(scenario: Scenario, config: WorldConfig) -> dict:
    return {"net_sha256": scenario.manifest["inputs"][scenario.net.name],
            "controlled_ts_ids": scenario.manifest["controlled_ts_ids"],
            "observation_version": OBSERVATION_VERSION, "observation_size": scenario.max_phases * 4 + 3,
            "action_version": ACTION_VERSION, "action_count": 2, "reward_version": REWARD_VERSION,
            "delta": config.delta, "min_green": config.min_green, "max_green": config.max_green,
            "time_to_teleport": config.teleport}


def encode_observation(spec: dict, phase: int, spent: float, lane_values: dict,
                       capacities: dict[str, float], config: WorldConfig, max_phases: int) -> np.ndarray:
    """Relative ordering makes KEEP/NEXT mean the same thing at every intersection."""
    greens = spec["greens"]
    current = max(0, bisect.bisect_right(greens, phase) - 1)
    observation = []
    for relative in range(max_phases):
        if relative >= len(greens):
            observation.extend([0.0] * 4)
            continue
        served = spec["served"][(current + relative) % len(greens)]
        def average(lanes: list[str], key: int) -> float:
            return float(np.mean([min(lane_values[l][key] / capacities[l], 1.0) for l in lanes])) if lanes else 0.0
        observation.extend([1.0, average(served["incoming"], tc.LAST_STEP_VEHICLE_NUMBER),
                            average(served["incoming"], tc.LAST_STEP_VEHICLE_HALTING_NUMBER),
                            average(served["outgoing"], tc.LAST_STEP_VEHICLE_NUMBER)])
    green = phase in greens
    observation.extend([min(spent / config.max_green, 1.0) if green else 0.0,
                        float(green and spent >= config.min_green), float(not green)])
    return np.asarray(observation, dtype=np.float32)


class TrafficWorld:
    """Owns one simulation and produces one batch of local transitions per decision."""
    def __init__(self, scenario: Scenario, config: WorldConfig, output: Path, policy: str = "dqn", run_id: str | None = None):
        config.validate()
        self.scenario, self.config, self.output = scenario, config, output.resolve()
        self.policy = policy
        self.run_id = run_id or self.output.name
        self.signals = scenario.controlled
        self.connection = None
        self.stream = None
        self.active = False
        self.episode_index = -1
        self.global_step = 0
        self.summaries: list[dict] = []
        self.render_mode = "human" if config.gui else None
        self.capacities = {lane: max(length / 7.5, 1.0) for lane, length in scenario.lane_lengths.items()}
        self.monitored = sorted({lane for s in scenario.signals for lane in s["incoming"]} |
                                {lane for s in self.signals for p in s["served"] for lane in p["outgoing"]})

    def reset(self, seed: int) -> np.ndarray:
        if self.active:
            raise RuntimeError("Finish/close the current episode before reset")
        self.episode_index += 1
        self.episode_dir = self.output / f"episode_{self.episode_index:04d}"
        self.episode_dir.mkdir(parents=True, exist_ok=False)
        self.seed = int(seed)
        self.time = 0
        self.steps = 0
        self.reward_sums = np.zeros(len(self.signals), dtype=np.float64)
        self.queue_sums = np.zeros(len(self.signals), dtype=np.float64)
        self.counters = {"arrived": 0, "departed": 0, "teleport_starts": 0}
        self.started = time.perf_counter()
        command = ["sumo-gui" if self.config.gui else "sumo", "-n", str(self.scenario.net), "-r", str(self.scenario.routes),
                   "--seed", str(seed), "--step-length", "1", "--threads", str(self.config.sumo_threads),
                   "--time-to-teleport", str(self.config.teleport), "--ignore-route-errors", "false",
                   "--no-step-log", "true", "--duration-log.disable", "true",
                   "--tls.actuated.jam-threshold", "30", "--collision.action", "warn", "--collision.check-junctions", "true",
                   "--summary-output", str(self.episode_dir / "sumo_summary.xml"), "--summary-output.period", "1",
                   "--statistic-output", str(self.episode_dir / "sumo_statistics.xml"),
                   "--error-log", str(self.episode_dir / "sumo_warnings.log")]
        if self.config.gui:
            command.extend(["--start", "--quit-on-end", "--delay", "0"])
        write_json(self.episode_dir / "config.json", {"seed": seed, "policy": self.policy, "world": asdict(self.config)})
        try:
            if self.config.backend == "libsumo":
                self.connection = importlib.import_module("libsumo")
                if self.connection.isLoaded():
                    raise RuntimeError("libsumo supports one world per process; run evaluation in another process")
                self.connection.start(command)
            else:
                label = f"intellilight-{uuid.uuid4()}"
                traci.start(command, label=label, doSwitch=False, stdout=None)
                self.connection = traci.getConnection(label)
            self.active = True
            self.sumo_version = self.connection.getVersion()[1]
            if self.policy != "native":
                for spec in self.signals:
                    factory = self.connection.trafficlight
                    phases = [factory.Phase(self.config.max_green if i in spec["greens"] else p["duration"], p["state"])
                              for i, p in enumerate(spec["phases"])]
                    logic = factory.Logic("intellilight_shared", 0, spec["greens"][0], phases)
                    self.connection.trafficlight.setProgramLogic(spec["id"], logic)
                    self.connection.trafficlight.setProgram(spec["id"], "intellilight_shared")
                    self.connection.trafficlight.setPhase(spec["id"], spec["greens"][0])
            for lane in self.monitored:
                self.connection.lane.subscribe(lane, [tc.LAST_STEP_VEHICLE_NUMBER, tc.LAST_STEP_VEHICLE_HALTING_NUMBER])
            for spec in self.scenario.signals:
                self.connection.trafficlight.subscribe(spec["id"], [tc.TL_CURRENT_PHASE, tc.TL_SPENT_DURATION, tc.TL_RED_YELLOW_GREEN_STATE])
            self.connection.simulation.subscribe([tc.VAR_ARRIVED_VEHICLES_NUMBER, tc.VAR_DEPARTED_VEHICLES_NUMBER,
                                                  tc.VAR_TELEPORT_STARTING_VEHICLES_NUMBER])
            if self.config.telemetry:
                self.stream = (self.episode_dir / "steps.jsonl").open("w", buffering=1024 * 1024)
            self._read()
            self.observations = self._observations()
            return self.observations.copy()
        except BaseException:
            self.close()
            raise

    def _read(self) -> None:
        self.lanes = self.connection.lane.getAllSubscriptionResults()
        self.lights = self.connection.trafficlight.getAllSubscriptionResults()

    def _observations(self) -> np.ndarray:
        return np.stack([encode_observation(s, int(self.lights[s["id"]][tc.TL_CURRENT_PHASE]),
                                           self.lights[s["id"]][tc.TL_SPENT_DURATION], self.lanes,
                                           self.capacities, self.config, self.scenario.max_phases) for s in self.signals])

    def step(self, actions: np.ndarray | None) -> tuple[np.ndarray, np.ndarray, bool, dict]:
        if not self.active or self.time >= self.config.seconds:
            raise RuntimeError("reset required before step")
        if self.policy != "native":
            actions = np.asarray(actions)
            if actions.shape != (len(self.signals),) or not np.all((actions == 0) | (actions == 1)):
                raise ValueError(f"Expected {len(self.signals)} KEEP/NEXT actions")
            for spec, action in zip(self.signals, actions):
                light = self.lights[spec["id"]]
                phase = int(light[tc.TL_CURRENT_PHASE])
                if action == 1 and phase in spec["greens"] and light[tc.TL_SPENT_DURATION] >= self.config.min_green:
                    self.connection.trafficlight.setPhase(spec["id"], (phase + 1) % len(spec["phases"]))
        before = self.time
        for _ in range(self.config.delta):
            self.connection.simulationStep()
            counts = self.connection.simulation.getSubscriptionResults()
            self.counters["arrived"] += counts[tc.VAR_ARRIVED_VEHICLES_NUMBER]
            self.counters["departed"] += counts[tc.VAR_DEPARTED_VEHICLES_NUMBER]
            self.counters["teleport_starts"] += counts[tc.VAR_TELEPORT_STARTING_VEHICLES_NUMBER]
        self.time = int(self.connection.simulation.getTime())
        self.steps += 1
        self.global_step += 1
        self._read()
        next_observations = self._observations()
        queues = np.asarray([sum(self.lanes[l][tc.LAST_STEP_VEHICLE_HALTING_NUMBER] for l in s["incoming"]) for s in self.signals])
        rewards = np.asarray([-10 * np.mean([min(self.lanes[l][tc.LAST_STEP_VEHICLE_HALTING_NUMBER] / self.capacities[l], 1.0)
                                             for l in s["incoming"]]) for s in self.signals], dtype=np.float32)
        self.reward_sums += rewards
        self.queue_sums += queues
        metrics = {**self.counters,
                   "running": int(self.connection.simulation.getParameter("", "stats.vehicles.running")),
                   "waiting_to_depart": int(self.connection.simulation.getParameter("", "stats.vehicles.waiting"))}
        done = self.time >= self.config.seconds
        if self.stream:
            local = {}
            controlled_index = {s["id"]: i for i, s in enumerate(self.signals)}
            for spec in self.scenario.signals:
                sid = spec["id"]
                i = controlled_index.get(sid)
                local[sid] = {"controller": self.policy if i is not None else "native",
                              "requested_action": None if actions is None or i is None else int(actions[i]),
                              "observation_before": None if i is None else self.observations[i].tolist(),
                              "observation_after": None if i is None else next_observations[i].tolist(),
                              "reward": None if i is None else float(rewards[i]),
                              "signal_state_after": self.lights[sid][tc.TL_RED_YELLOW_GREEN_STATE],
                              "phase_index_after": int(self.lights[sid][tc.TL_CURRENT_PHASE]),
                              "stopped": sum(self.lanes[l][tc.LAST_STEP_VEHICLE_HALTING_NUMBER] for l in spec["incoming"])}
            event = {"schema_version": 3, "event": "run.step", "run_id": self.run_id,
                     "episode_index": self.episode_index, "step_index": self.global_step - 1,
                     "simulation_time_before": before, "simulation_time_after": self.time,
                     "signals": local, "system_metrics": metrics, "terminated": False, "truncated": done}
            self.stream.write(json.dumps(event, separators=(",", ":"), allow_nan=False) + "\n")
        self.observations = next_observations
        return next_observations.copy(), rewards, done, metrics

    def finish(self, status: str = "COMPLETED") -> dict:
        seconds = self.time
        elapsed = time.perf_counter() - self.started
        self.close()
        steps = ET.parse(self.episode_dir / "sumo_summary.xml").getroot().findall("step")
        statistics = ET.parse(self.episode_dir / "sumo_statistics.xml").getroot()
        safety = statistics.find("safety")
        trip = statistics.find("vehicleTripStatistics")
        last = steps[-1].attrib if steps else {}
        queue_area = sum(float(s.attrib["halting"]) for s in steps)  # native summary period = 1 second
        actual_arrived = int(last.get("arrived", 0))
        if actual_arrived != self.counters["arrived"]:
            raise RuntimeError(f"Arrived counter mismatch: {actual_arrived} != {self.counters['arrived']}")
        row = {"policy": self.policy, "episode": self.episode_index + 1, "seed": self.seed, "status": status,
               "seconds": seconds, "decision_steps": self.steps, "agent_transitions": self.steps * len(self.signals),
               "mean_reward": float(self.reward_sums.mean() / max(1, self.steps)),
               "episode_reward_mean_agent": float(self.reward_sums.mean()),
               "mean_stopped": queue_area / max(1, len(steps)), "queue_area_vehicle_s": queue_area,
               **self.counters, "running": int(last.get("running", 0)), "waiting_to_depart": int(last.get("waiting", 0)),
               "collision_events": int(safety.attrib["collisions"]) if safety is not None else None,
               "completed_trip_wait_s": float(trip.attrib["waitingTime"]) if trip is not None and int(trip.attrib["count"]) else None,
               "completed_trip_duration_s": float(trip.attrib["duration"]) if trip is not None and int(trip.attrib["count"]) else None,
               "wall_seconds": elapsed, "simulation_seconds_per_wall_second": seconds / max(elapsed, 1e-9),
               "backend": self.config.backend, "sumo_version": self.sumo_version}
        per_signal = [{"ts_id": s["id"], "mean_reward": float(self.reward_sums[i] / max(1, self.steps)),
                       "mean_stopped": float(self.queue_sums[i] / max(1, self.steps))} for i, s in enumerate(self.signals)]
        write_json(self.episode_dir / "result.json", {**row, "signals": per_signal})
        self.summaries.append(row)
        return row

    def close(self) -> None:
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        if self.active:
            try:
                self.connection.close()
            finally:
                self.active = False
