"""Live Simulator rounds (architecture: Live Simulator; D-020, D-021, D-022, D-043).

A round runs one live scenario (seeds 3001-3999, demand rotating low, mid, high) for its 4500 s
and the drain, k times faster than real time (k <= 4), as run g<g>-live-<NNN>: g is the
generation of models/current.json when the round starts (0 while native serves) and NNN counts
the rounds of g. It writes the five bronze tables to bronze/live/<table>/date=<d>/run_id=<r>/
with _SUCCESS last; a round stopped early writes nothing.

SUMO steps one second at a time. At a grid point each light bound to `model` that shows a green
decision point sends POST /v1/act; the requests go out together and the simulation waits for
them at most act_timeout_s of real time, which is less than one simulated second at k <= 4
(CoreConfig), so an answer in time applies before the next step; applied_sim_time is the grid
point plus the real wait times k. Forced points never ask (D-016).

Per light (glossary 5.8):
- CLOUD on rl: a KEEP or NEXT answer is applied (mode model). A step without a valid answer in
  time applies the default action of D-020 through the controller (mode fallback); a NATIVE
  answer does too (mode native or override) and sends the light to its native program.
- FALLBACK after fallback_after_failures misses in a row: default actions until the next green
  boundary, then the native program. Requests continue at the native decision points without
  being applied; recover_after_successes answers in a row return the light to CLOUD, and to rl at
  the next green boundary.
- Rows of the native program are labelled from what happened, as for native runs, with mode
  fallback, native or override and no applied_sim_time.
- Forced points on rl log the mode of the light; before its first answer a light's forced rows
  wait for that answer to know its model version, and stay fallback without one.

Events (link changes, program switches, a status every 60 s) go to on_event as dicts; the CLI
prints them as JSON lines for the fault report of milestone 9.

With on_events (Kafka, D-047), every grid point sends its lane_obs rows and the signal_decision
rows logged since the last one, as bronze will keep them; probe is left to the Replay Producer.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from fsspec.core import url_to_fs
from pydantic import BaseModel, ConfigDict

from intellilight_core.api import ActRequest
from intellilight_core.config import CONFIG
from intellilight_core.features import queue_ratio
from intellilight_core.ids import (
    SEED_RANGES,
    Demand,
    Mode,
    Stage,
    format_run_id,
    format_scenario_id,
    parse_run_id,
    parse_scenario_id,
)
from intellilight_core.model import (
    BINDINGS_FILE,
    Bindings,
    compute_signature,
    read_current,
    state_contract,
)
from intellilight_core.phases import Action, forced_reason
from intellilight_core.schema import BRONZE_TABLES
from intellilight_core.storage import LakeLayout, join, reset_dir

from ..scenario import sumo
from ..scenario.builder import ensure_scenario
from ..scenario.demand import MapSpec
from ..stream.kafka import EventSink
from ..worker.controller import SignalController
from ..worker.manifest import COLLECT_DEMANDS
from ..worker.observe import LaneObsLog, LightView, MapView, read_detectors
from ..worker.outputs import read_stats
from ..worker.run import STATS_FILE, bronze_tables, prepare_inputs, sumo_command, write_bronze
from ..worker.tracker import DecisionRow, GreenState, NativeDecisions, decision_table, green_state
from .link import Link, LinkState, mode_of
from .remote import Answer, RemotePolicy

STATUS_EVERY_S = 60

Event = dict[str, object]
StateSink = Callable[[int, list[dict[str, Any]]], None]  # live_state rows (D-046)


@dataclass(frozen=True)
class LiveRound:
    """A Live round, with the fields of a manifest entry that run_meta and SUMO read."""

    run_id: str
    scenario_id: str
    sumo_seed: int
    epsilon: float  # epsilon_live of the Policy Service
    policy: str = "model"
    model_version: str | None = None  # the version that answered most, set at the end
    stage: Stage = Stage.LIVE

    @property
    def generation(self) -> int:
        return parse_run_id(self.run_id)[0]

    @property
    def demand(self) -> Demand:
        return parse_scenario_id(self.scenario_id)[1]

    @property
    def mix(self) -> str:
        return parse_scenario_id(self.scenario_id)[2]

    @property
    def route_seed(self) -> int:
        return parse_scenario_id(self.scenario_id)[3]


def live_run_ids(lake: LakeLayout) -> set[str]:
    """Run ids with anything under bronze/live, finished or not."""
    fs, root = url_to_fs(lake.bronze_live_root())
    if not fs.exists(root):
        return set()
    return {p.rstrip("/").rsplit("run_id=", 1)[1]
            for p in fs.glob(join(root, "*", "date=*", "run_id=*"))}  # fmt: skip


def plan_round(
    lake: LakeLayout, map_id: str, mix: str, epsilon: float, demand: Demand | None = None
) -> LiveRound:
    """The next round: g from models/current.json, NNN after the rounds of g, a new seed; the
    level turns low, mid, high unless `demand` fixes it (E8b runs shifted rounds, D-046)."""
    pointer = read_current(lake)
    generation = 0 if pointer is None else pointer.generation
    existing = live_run_ids(lake)
    index = 1 + max(
        (parse_run_id(r)[2] for r in existing if parse_run_id(r)[0] == generation), default=-1
    )
    seeds = SEED_RANGES[Stage.LIVE]
    seed = seeds[len(existing) % len(seeds)]
    if demand is None:
        demand = COLLECT_DEMANDS[len(existing) % len(COLLECT_DEMANDS)]
    return LiveRound(
        run_id=format_run_id(generation, Stage.LIVE, index),
        scenario_id=format_scenario_id(map_id, demand, mix, seed),
        sumo_seed=seed,
        epsilon=epsilon,
    )


class Pacer:
    """Holds simulated time to k times real time; speed None runs as fast as possible."""

    def __init__(
        self,
        speed: float | None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        top = CONFIG.live_speedup_max
        if speed is not None and not 0 < speed <= top:
            raise ValueError(f"Live runs at 0 < k <= {top:g}, got {speed}")
        self.speed, self.clock, self._sleep = speed, clock, sleep
        self._start = 0.0

    @property
    def k(self) -> float:
        """Simulated seconds per real second for applied_sim_time (the top speed when unpaced)."""
        return CONFIG.live_speedup_max if self.speed is None else self.speed

    def start(self) -> None:
        self._start = self.clock()

    def elapsed(self) -> float:
        return self.clock() - self._start

    def wait(self, sim_time: int) -> None:
        if self.speed is None:
            return
        delay = self._start + sim_time / self.speed - self.clock()
        if delay > 0:
            self._sleep(delay)


@dataclass
class LiveLight:
    view: LightView
    controller: SignalController
    link: Link = field(default_factory=Link)
    want_rl: bool = True
    native_mode: Mode = Mode.FALLBACK  # why the native program runs, when it does
    version: str | None = None  # model version of the last answer
    awaiting: list[int] | None = field(default_factory=list)  # forced rows before 1st answer
    fell_back: bool = False

    def rl_mode(self) -> tuple[Mode, str | None]:
        """Mode of a forced row on rl."""
        if not self.want_rl:
            return self.native_mode, None
        if self.link.state is LinkState.FALLBACK or self.version is None:
            return Mode.FALLBACK, None
        return Mode.MODEL, self.version


class LiveSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    scenario_id: str
    model_version: str | None
    sim_end_s: int
    wall_sim_s: float
    sim_speed: float
    n_requests: int
    n_misses: int
    n_fallback_lights: int
    rows: dict[str, int]


class _Round:
    def __init__(
        self,
        rnd: LiveRound,
        view: MapView,
        bound: frozenset[str],
        remote: RemotePolicy,
        pacer: Pacer,
        on_event: Callable[[Event], None],
        on_state: StateSink | None = None,
        on_events: EventSink | None = None,
    ) -> None:
        self.rnd, self.view, self.bound = rnd, view, bound
        self.remote, self.pacer, self.on_event = remote, pacer, on_event
        self.on_state, self.on_events = on_state, on_events
        self.sent_rows = self.sent_native = 0
        self.signature = compute_signature(state_contract(view.p_max))
        self.lane_log = LaneObsLog(rnd.run_id, view)
        self.native = NativeDecisions(rnd.run_id)
        self.rows: list[DecisionRow] = []
        self.lights: dict[str, LiveLight] = {}
        self.n_requests = self.n_misses = 0

    def event(self, kind: str, sim_time: int, **fields: object) -> None:
        self.on_event({"event": kind, "run_id": self.rnd.run_id, "sim_time": sim_time,
                       "at": datetime.now(UTC).isoformat(timespec="milliseconds"),
                       "wall_s": round(self.pacer.elapsed(), 3), **fields})  # fmt: skip

    def run(self, work: Path, on_step: Callable[[int], None] | None) -> int:
        """Step SUMO until the drain ends; return the last grid point."""
        ls = sumo.libsumo()
        period = CONFIG.decision_period_s
        demand_end = CONFIG.warmup_s + CONFIG.measure_s
        hard_end = demand_end + CONFIG.cooldown_max_s
        ls.start(sumo_command(work, self.rnd))
        try:
            self.tl = ls.trafficlight
            for light in self.view.controlled:
                if light.tls_id in self.bound:
                    controller = SignalController(self.tl, light.tls_id, light.green)
                    controller.install()  # t = 0: a phase boundary of every light
                    self.lights[light.tls_id] = LiveLight(light, controller)
            # before the clock starts: answers are ignored, nothing in the simulation changes
            zeros = [0.0] * state_contract(self.view.p_max).state_dim
            warm = self.remote.warm_up({
                tls_id: ActRequest(tls_id=tls_id, state=zeros, signature=self.signature)
                for tls_id in self.lights
            })  # fmt: skip
            self.pacer.start()
            self.event("round", 0, state="start", scenario_id=self.rnd.scenario_id,
                       lights=len(self.lights), warm_up_bursts=warm)  # fmt: skip
            t = 0
            while True:
                t += 1
                ls.simulationStep(t)
                if t % period == 0:
                    lanes = self.lane_log.add(
                        t, read_detectors(ls.lanearea, self.view.detector_ids)
                    )
                    drained = ls.simulation.getMinExpectedNumber() == 0
                    end = t >= demand_end and (drained or t >= hard_end)
                    self.grid(t, lanes, end)
                    self.send_events()
                    if end:
                        return t
                    if t % STATUS_EVERY_S == 0:
                        self.status(t)
                self.switch(t)
                if on_step is not None:
                    on_step(t)
                self.pacer.wait(t)
        finally:
            ls.close()  # SUMO writes fcd, tripinfo and statistics here

    def grid(self, t: int, lanes, end: bool) -> None:
        asking: dict[str, tuple[GreenState, np.ndarray]] = {}
        requests: dict[str, ActRequest] = {}
        for light in self.view.controlled:
            tls_id = light.tls_id
            green = green_state(light.green, self.tl.getPhase(tls_id),
                                self.tl.getSpentDuration(tls_id))  # fmt: skip
            obs = None if green is None else self.view.state(light, lanes, green)
            live = self.lights.get(tls_id)
            if live is None:  # bound native: never asks
                self.native.observe(t, tls_id, green, obs)
                continue
            if not live.controller.on_rl:
                self.native.observe(t, tls_id, green, obs, live.native_mode)
                if green is not None and not end and forced_reason(green.green_elapsed) is None:
                    requests[tls_id] = self.request(tls_id, obs, t)  # a probe, not applied
                continue
            self.native.observe(t, tls_id, None, None)  # a row of the native program ends
            if green is None or end:
                continue  # the last grid point of a run has no row
            if forced_reason(green.green_elapsed) is not None:
                self.forced(t, live, green, obs)
            else:
                asking[tls_id] = (green, obs)
                requests[tls_id] = self.request(tls_id, obs, t)
        if end:
            return
        answers = self.remote.ask(requests)
        self.n_requests += len(answers)
        for tls_id, answer in answers.items():
            self.answer(t, self.lights[tls_id], answer, asking.get(tls_id))
        if self.on_state is not None and t % CONFIG.live_state_every_s == 0:
            self.on_state(t, self.state_rows(t, lanes))

    def state_rows(self, t: int, lanes) -> list[dict[str, Any]]:
        """One live_state row per controlled light (D-046)."""
        rows = []
        for light in self.view.controlled:
            incoming = {i for phase in light.incoming for i in phase}
            queue = [queue_ratio(lanes[i].jam_length_m, lanes[i].detector_len_m) for i in incoming]
            row = {"tls_id": light.tls_id, "run_id": self.rnd.run_id, "sim_time": t,
                   "queue_ratio": float(sum(queue) / len(queue)) if queue else 0.0}  # fmt: skip
            live = self.lights.get(light.tls_id)
            if live is None:
                row |= {"link": "native", "program": "native", "mode": Mode.NATIVE.value,
                        "model_version": None}  # fmt: skip
            else:
                on_rl = live.controller.on_rl
                mode, version = live.rl_mode() if on_rl else (live.native_mode, None)
                row |= {"link": live.link.state.value, "program": "rl" if on_rl else "native",
                        "mode": mode.value, "model_version": version}  # fmt: skip
            rows.append(row)
        return rows

    def send_events(self, lanes: bool = True) -> None:
        """lane_obs of the last grid point and the decision rows logged since the last call."""
        if self.on_events is None:
            return
        if lanes:
            self.on_events.send("lane_obs", self.lane_log.last_rows())
        new = self.rows[self.sent_rows :] + self.native.rows[self.sent_native :]
        self.sent_rows, self.sent_native = len(self.rows), len(self.native.rows)
        if new:
            self.on_events.send("signal_decision",
                                decision_table(self.rnd.run_id, new).to_pylist())  # fmt: skip

    def request(self, tls_id: str, obs: np.ndarray, t: int) -> ActRequest:
        return ActRequest(tls_id=tls_id, state=obs.astype(float).tolist(),
                          signature=self.signature, sim_time=t)  # fmt: skip

    def forced(self, t: int, live: LiveLight, green: GreenState, obs: np.ndarray) -> None:
        applied = live.controller.apply(green, None)
        mode, version = live.rl_mode()
        if live.awaiting is not None and mode is Mode.FALLBACK and live.want_rl:
            live.awaiting.append(len(self.rows))
        self.rows.append(DecisionRow(t, live.view.tls_id, mode, green, obs, applied.action,
                                     rejected_reason=applied.rejected_reason,
                                     model_version=version, applied_sim_time=float(t)))  # fmt: skip

    def answer(
        self, t: int, live: LiveLight, answer: Answer, asked: tuple[GreenState, np.ndarray] | None
    ) -> None:
        tls_id, r = live.view.tls_id, answer.response
        self.n_misses += not answer.ok
        change = live.link.record(answer.ok)
        if change is not None:
            live.fell_back |= change is LinkState.FALLBACK
            self.event("link", t, tls_id=tls_id, state=change.value, error=answer.error)
        cloud = live.link.state is LinkState.CLOUD
        model_answer = cloud and r is not None and r.action != "NATIVE"
        if not cloud:
            live.want_rl, live.native_mode = False, Mode.FALLBACK
        elif r is not None:
            live.want_rl = r.action != "NATIVE"
            if live.want_rl:
                live.version = r.model_version
            else:
                live.native_mode = mode_of(r.source)
        if live.awaiting is not None:  # the first outcome names the forced rows before it
            if model_answer:
                for i in live.awaiting:
                    self.rows[i] = replace(self.rows[i], mode=Mode.MODEL,
                                           model_version=r.model_version)  # fmt: skip
            live.awaiting = None
        if asked is None:
            return
        green, obs = asked
        applied_at = t + answer.latency_s * self.pacer.k
        if model_answer:
            requested = Action[r.action]
            applied = live.controller.apply(green, requested)
            self.rows.append(DecisionRow(t, tls_id, Mode.MODEL, green, obs, applied.action,
                                         requested, r.prob, applied.rejected_reason,
                                         r.model_version, applied_at))  # fmt: skip
            return
        mode = Mode.FALLBACK if (r is None or not cloud) else mode_of(r.source)
        applied = live.controller.apply(green, live.controller.default_action(green))
        self.rows.append(DecisionRow(t, tls_id, mode, green, obs, applied.action,
                                     rejected_reason=applied.rejected_reason,
                                     applied_sim_time=applied_at))  # fmt: skip

    def switch(self, t: int) -> None:
        """Move a light to the program it wants, at a green boundary only."""
        for live in self.lights.values():
            controller = live.controller
            if live.want_rl != controller.on_rl and controller.at_green_boundary():
                controller.to_rl() if live.want_rl else controller.to_native()
                self.event("program", t, tls_id=live.view.tls_id,
                           program="rl" if live.want_rl else "native")  # fmt: skip

    def status(self, t: int) -> None:
        links = Counter(live.link.state.value for live in self.lights.values())
        self.event("status", t, cloud=links["cloud"], fallback=links["fallback"],
                   on_rl=sum(live.controller.on_rl for live in self.lights.values()),
                   requests=self.n_requests, misses=self.n_misses)  # fmt: skip

    def decisions(self):
        return decision_table(self.rnd.run_id, self.native.rows + self.rows)


def print_event(event: Event) -> None:
    import json

    print(json.dumps(event), flush=True)


def run_round(
    lake: LakeLayout,
    spec: MapSpec,
    net_path: Path,
    mix: str,
    remote: RemotePolicy,
    work: Path,
    epsilon: float = CONFIG.epsilon_live,
    pacer: Pacer | None = None,
    on_step: Callable[[int], None] | None = None,
    on_event: Callable[[Event], None] = print_event,
    demand: Demand | None = None,
    on_state: StateSink | None = None,
    on_events: EventSink | None = None,
) -> LiveSummary:
    """Plan, run and write one Live round."""
    pacer = pacer if pacer is not None else Pacer(1.0)
    rnd = plan_round(lake, spec.map_id, mix, epsilon, demand)
    ensure_scenario(spec, net_path, rnd.demand, mix, rnd.route_seed, lake)
    started_at = datetime.now(UTC)
    dirs = {t: lake.bronze_live_dir(t, started_at.date(), rnd.run_id) for t in BRONZE_TABLES}
    for dir_url in dirs.values():
        reset_dir(dir_url)
    view = prepare_inputs(lake, spec.map_id, rnd.scenario_id, work)
    if view.p_max is None:
        raise ValueError(f"{spec.map_id} has no light with two green phases")
    bindings = Bindings.model_validate_json((work / "static" / BINDINGS_FILE).read_bytes())
    bound = frozenset(k for k, v in bindings.root.items() if v == "model")

    live = _Round(rnd, view, bound, remote, pacer, on_event, on_state, on_events)
    sim_end = live.run(work, on_step)
    wall_sim = pacer.elapsed()
    decisions = live.decisions()
    live.send_events(lanes=False)  # rows the native labelling closed after the last grid
    if on_events is not None:
        on_events.flush()
    versions = Counter(v for v in decisions["model_version"].to_pylist() if v is not None)
    version = versions.most_common(1)[0][0] if versions else None
    rnd = replace(rnd, policy="model" if version else "native", model_version=version)
    tables = bronze_tables(work, rnd, decisions, live.lane_log, read_stats(work / STATS_FILE),
                           sim_end, wall_sim, started_at)  # fmt: skip
    write_bronze(tables, dirs)
    live.event("round", sim_end, state="end", model_version=version)
    return LiveSummary(
        run_id=rnd.run_id,
        scenario_id=rnd.scenario_id,
        model_version=version,
        sim_end_s=sim_end,
        wall_sim_s=round(wall_sim, 2),
        sim_speed=round(sim_end / wall_sim, 2),
        n_requests=live.n_requests,
        n_misses=live.n_misses,
        n_fallback_lights=sum(light.fell_back for light in live.lights.values()),
        rows={name: table.num_rows for name, table in tables.items()},
    )
