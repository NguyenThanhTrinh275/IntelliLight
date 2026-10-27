"""Live on the two-light corridor against a real Policy Service over HTTP (milestone 9).

The service is stopped at 1200 s and started again at 1500 s: each light misses three answers,
goes to FALLBACK and its native program at a green boundary, then after five answers comes back
to CLOUD and to rl (architecture: Live Simulator; D-020, D-021, D-022, D-043).
"""

from __future__ import annotations

import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pytest
import uvicorn

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand
from intellilight_core.model import (
    Bindings,
    CurrentPointer,
    MlpWeights,
    ModelMetadata,
    save_model,
    state_contract,
)
from intellilight_core.schema import BRONZE_TABLES, EVENT_FIELDS, SCHEMAS, validate, validate_event
from intellilight_core.storage import LakeLayout, has_success, read_parquet, write_bytes
from intellilight_policy_service.app import Policy, create_app
from intellilight_policy_service.models import ModelStore
from intellilight_policy_service.overrides import OverrideCache
from intellilight_sim_worker.live.remote import RemotePolicy
from intellilight_sim_worker.live.simulate import Pacer, plan_round, run_round
from intellilight_sim_worker.scenario import sumo
from intellilight_sim_worker.scenario.demand import DemandSpec, MapSpec
from intellilight_sim_worker.scenario.static import build_static, publish_static
from intellilight_sim_worker.stream.kafka import MemoryEvents
from intellilight_sim_worker.worker.observe import MapView

SPEC = MapSpec(
    map_id="corridor",
    net="net.xml.gz",
    demand=DemandSpec(base_rate_veh_h=500, profile=[1.0], fringe_factor=10, min_distance_m=0),
    mixes={"hcm": {"motorcycle": 0.8, "passenger": 0.2}},
)
DOWN, UP = 1200, 1500
TODAY = datetime.now(UTC).date()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Service:
    """The Policy Service app on a real port, stopped and started at will."""

    def __init__(self, app) -> None:
        self.app, self.port, self.server = app, _free_port(), None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning",
                                lifespan="off")  # fmt: skip
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            time.sleep(0.01)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join()


def _model(lake: LakeLayout, p_max: int) -> None:
    """v1: switch when the next phase queues more than the current one; not current (D-043)."""
    dim = state_contract(p_max).state_dim
    w = np.zeros((dim, 2), np.float32)
    w[1, 1], w[6, 1] = -1.0, 1.0
    weights = MlpWeights([(w, np.array([0.0, -0.05], np.float32))])
    metadata = ModelMetadata.create("v1", 1, "discrete_cql", state_contract(p_max))
    save_model(lake.model_dir("v1"), weights, metadata, Bindings({"C1": "model", "C2": "model"}))


@pytest.fixture(scope="module")
def live(corridor_net: Path, tmp_path_factory: pytest.TempPathFactory):
    if not (sumo.available() and sumo.libsumo_available()):
        pytest.skip("SUMO with libsumo is not installed")
    lake = LakeLayout(f"memory://live-{uuid4().hex}")
    static = build_static(corridor_net)
    publish_static(static, corridor_net, "corridor", lake)
    view = MapView.from_static(static.network, static.dim_tls, static.dim_lane)
    _model(lake, view.p_max)
    store = ModelStore(lake, pinned="v1")
    store.refresh()
    service = Service(create_app(Policy(store, OverrideCache(None), epsilon=0.05,
                                        rng=np.random.default_rng(0))))  # fmt: skip
    service.start()
    events: list[dict] = []
    states: list[tuple[int, list[dict]]] = []
    kafka = MemoryEvents()

    def outage(t: int) -> None:
        if t == DOWN:
            service.stop()
        elif t == UP:
            service.start()

    remote = RemotePolicy(service.url)
    try:
        summary = run_round(lake, SPEC, corridor_net, "hcm", remote,
                            tmp_path_factory.mktemp("live"), epsilon=0.05,
                            pacer=Pacer(None), on_step=outage, on_event=events.append,
                            on_state=lambda t, rows: states.append((t, rows)),
                            on_events=kafka)  # fmt: skip
    finally:
        remote.close()
        service.stop()
    tables = {t: read_parquet(t, lake.bronze_live_dir(t, TODAY, summary.run_id))
              for t in BRONZE_TABLES}  # fmt: skip
    return lake, summary, events, tables, states, kafka


def _events(events: list[dict], kind: str) -> list[dict]:
    return [e for e in events if e["event"] == kind]


def test_the_round_writes_five_tables_under_bronze_live(live) -> None:
    lake, summary, _, tables, *_ = live
    assert summary.run_id == "g0-live-000"  # no current.json: generation 0 (D-022)
    for name, table in tables.items():
        validate(name, table)
        assert has_success(lake.bronze_live_dir(name, TODAY, summary.run_id))
        assert table.num_rows > 0
    meta = tables["run_meta"].to_pylist()[0]
    assert (meta["stage"], meta["policy"], meta["model_version"]) == ("live", "model", "v1")
    assert (meta["generation"], meta["demand"], meta["route_seed"], meta["sumo_seed"]) == (
        0, "low", 3001, 3001,
    )  # fmt: skip
    assert meta["epsilon"] == pytest.approx(0.05)


def test_every_light_falls_back_then_recovers(live) -> None:
    _, summary, events, *_ = live
    for tls_id in ("C1", "C2"):
        link = [(e["state"], e["sim_time"]) for e in _events(events, "link")
                if e["tls_id"] == tls_id]  # fmt: skip
        assert [s for s, _ in link] == ["fallback", "cloud"], link
        (_, down), (_, up) = link
        assert DOWN < down <= DOWN + 60  # three missed decision points
        assert UP < up <= UP + 300  # five answered decision points of the native program
        programs = [(e["program"], e["sim_time"]) for e in _events(events, "program")
                    if e["tls_id"] == tls_id]  # fmt: skip
        assert [p for p, _ in programs] == ["native", "rl"]
        assert down <= programs[0][1] <= down + CONFIG.max_green_s + 15
        assert up <= programs[1][1]
    assert summary.n_fallback_lights == 2
    (start,) = [e for e in _events(events, "round") if e["state"] == "start"]
    assert start["lights"] == 2 and 1 <= start["warm_up_bursts"] <= 5


def test_modes_follow_the_link(live) -> None:
    _, _, events, tables, *_ = live
    rows = tables["signal_decision"]
    first_down = min(e["sim_time"] for e in _events(events, "link") if e["state"] == "fallback")
    before = rows.filter(pc.less(rows["sim_time"], DOWN))
    assert set(before["mode"].to_pylist()) == {"model"}  # forced rows too, once answered
    during = rows.filter(pc.and_(pc.greater_equal(rows["sim_time"], first_down),
                                 pc.less(rows["sim_time"], UP)))  # fmt: skip
    assert "fallback" in during["mode"].to_pylist()
    after = rows.filter(pc.greater(rows["sim_time"], UP + 300))
    assert set(after["mode"].to_pylist()) == {"model"}
    assert set(rows["model_version"].drop_null().to_pylist()) == {"v1"}


def test_applied_sim_time(live) -> None:
    rows = live[3]["signal_decision"]
    model = rows.filter(pc.equal(rows["mode"], "model"))
    delay = pc.subtract(model["applied_sim_time"], pc.cast(model["sim_time"], "float64"))
    assert pc.min(delay).as_py() >= 0
    assert pc.max(delay).as_py() <= CONFIG.max_apply_delay_s
    asked = model.filter(pc.is_valid(model["action_requested"]))
    assert pc.all(pc.equal(asked["action_requested"], asked["action_applied"])).as_py()


def test_native_program_rows_are_labelled_without_a_request(live) -> None:
    rows = live[3]["signal_decision"]
    fallback = rows.filter(pc.equal(rows["mode"], "fallback"))
    assert fallback.num_rows > 0
    assert fallback["action_requested"].null_count == fallback.num_rows
    assert set(fallback["prob"].to_pylist()) == {1.0}
    assert fallback["model_version"].null_count == fallback.num_rows


def test_next_round_number_and_seed(live) -> None:
    lake, *_ = live
    second = plan_round(lake, "corridor", "hcm", epsilon=0.05)
    assert (second.run_id, second.route_seed, second.demand) == ("g0-live-001", 3002, Demand.MID)
    pointer = CurrentPointer(version="v1", generation=2, promoted_at=datetime.now(UTC))
    write_bytes(lake.current_pointer(), pointer.model_dump_json().encode())
    third = plan_round(lake, "corridor", "hcm", epsilon=0.05)
    assert (third.run_id, third.route_seed) == ("g2-live-000", 3002)
    fixed = plan_round(lake, "corridor", "hcm", epsilon=0.05, demand=Demand.SHIFTED)  # E8b
    assert (fixed.demand, fixed.scenario_id) == (Demand.SHIFTED, "corridor-shifted-hcm-r3002")


def test_pacer_keeps_real_time() -> None:
    clock = [100.0]
    slept: list[float] = []

    def sleep(s: float) -> None:
        slept.append(s)
        clock[0] += s

    pacer = Pacer(4.0, clock=lambda: clock[0], sleep=sleep)
    pacer.start()
    clock[0] += 0.05  # the step took 50 ms
    pacer.wait(1)
    assert slept == [pytest.approx(0.2)]
    clock[0] += 0.5  # running late: no sleep
    pacer.wait(2)
    assert len(slept) == 1
    with pytest.raises(ValueError, match="k <= 4"):
        Pacer(10.0)


def test_live_state_follows_every_light(live) -> None:
    """live_state for the web (D-046): one row per light every live_state_every_s."""
    *_, states, _ = live
    times = [t for t, _ in states]
    assert times == sorted(times) and all(t % CONFIG.live_state_every_s == 0 for t in times)
    by_time = {t: {r["tls_id"]: r for r in rows} for t, rows in states}
    assert all(set(rows) == {"C1", "C2"} for rows in by_time.values())
    before, during = by_time[DOWN - 100], by_time[UP - 10]
    assert {(r["link"], r["mode"], r["model_version"]) for r in before.values()} == {
        ("cloud", "model", "v1")}  # fmt: skip
    assert {r["link"] for r in during.values()} == {"fallback"}
    assert {r["program"] for r in during.values()} == {"native"}
    assert all(0 <= r["queue_ratio"] <= 1 for rows in by_time.values() for r in rows.values())
    assert all(r["run_id"] == "g0-live-000" for _, rows in states for r in rows)


def test_live_sends_every_lane_obs_and_decision_row_to_kafka(live) -> None:
    """The streaming monitor sees what bronze/live keeps: no prefix, replayed false (D-047)."""
    *_, tables, _, kafka = live
    for topic in ("lane_obs", "signal_decision"):
        events = kafka.of(topic)
        schema = pa.schema([*SCHEMAS[topic], *EVENT_FIELDS])
        validate_event(topic, pa.Table.from_pylist(events, schema=schema))
        assert not any(e["replayed"] for e in events)
        key = lambda r: (r["sim_time"], r["tls_id"], r.get("lane_id", ""))  # noqa: E731
        assert sorted(map(key, events)) == sorted(map(key, tables[topic].to_pylist()))
    assert kafka.of("probe") == []
