"""Kafka events of Live and the Replay Producer (architecture: Đường giám sát streaming; D-033)."""

from __future__ import annotations

from uuid import uuid4

import pyarrow as pa
import pytest

from intellilight_core.ids import split_region
from intellilight_core.schema import SCHEMAS, validate_event
from intellilight_core.storage import LakeLayout, write_parquet
from intellilight_sim_worker.stream.kafka import KafkaEvents, MemoryEvents
from intellilight_sim_worker.stream.replay import replay_run

RUN = "g0-collect-011"


def _lane(t: int, lane: str, tls: str, q: float) -> dict:
    return {"run_id": RUN, "sim_time": t, "lane_id": lane, "tls_id": tls, "jam_length_m": q * 50,
            "detector_len_m": 50.0, "queue_ratio": q, "occupancy": 5.0, "mean_speed": None,
            "vehicle_count": 1}  # fmt: skip


def _probe(t: int, veh: str, edge: str) -> dict:
    return {"run_id": RUN, "sim_time": t, "veh_id": veh, "vtype": "car", "edge_id": edge,
            "lane_id": f"{edge}_0", "pos": 1.0, "speed": 3.0, "x": 1.0, "y": 2.0}  # fmt: skip


@pytest.fixture
def lake() -> LakeLayout:
    lake = LakeLayout(f"memory://replay-{uuid4().hex}")
    lanes = [_lane(t, lane, "T1", 0.5) for t in (905, 900, 910) for lane in ("a", "b")]
    probes = [_probe(t, f"v{t}", "E1") for t in range(898, 912)]
    for name, rows in (("lane_obs", lanes), ("probe", probes)):
        write_parquet(name, pa.Table.from_pylist(rows, schema=SCHEMAS[name]),
                      lake.bronze_run_dir(name, 0, RUN))  # fmt: skip
    return lake


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(round(seconds, 6))
        self.now += seconds


def test_replay_prefixes_every_region_and_keeps_order(lake) -> None:
    sink, clock = MemoryEvents(), FakeClock()
    summary = replay_run(lake, RUN, sink, speed=10, regions=2, start_s=900,
                         topics=("lane_obs", "probe"), clock=clock, sleep=clock.sleep)  # fmt: skip
    assert summary.events == {"lane_obs": 2 * 6, "probe": 2 * 12}  # probe from 900 on
    assert (summary.start_s, summary.end_s) == (900, 911)
    for topic in ("lane_obs", "probe"):
        events = sink.of(topic)
        validate_event(topic, pa.Table.from_pylist(events, schema=pa.schema(
            [*SCHEMAS[topic], pa.field("event_time", pa.int32(), False),
             pa.field("replayed", pa.bool_(), False)])))  # fmt: skip
        assert all(e["replayed"] for e in events)
        for column in ("tls_id", "edge_id", "lane_id"):
            if column in SCHEMAS[topic].names:
                assert {split_region(e[column])[0] for e in events} == {0, 1}
    times = [e["sim_time"] for e in sink.of("lane_obs")]
    assert times == sorted(times)
    keys = {k for t, k, _ in sink.events if t == "probe"}
    assert keys == {"r0-E1", "r1-E1"}
    # paced at 10x: the 11 simulated seconds after 900 take 1.1 s of real time
    assert sum(clock.sleeps) == pytest.approx(1.1)


def test_replay_needs_a_speed_and_a_region(lake) -> None:
    for bad in ({"speed": 0}, {"speed": 10, "regions": 0}):
        with pytest.raises(ValueError):
            replay_run(lake, RUN, MemoryEvents(), **bad)


class FakeProducer:
    def __init__(self, full_once: bool = False, fail: bool = False) -> None:
        self.sent: list[tuple[str, bytes, bytes]] = []
        self.full_once, self.fail = full_once, fail
        self.polls = 0

    def produce(self, topic, value, key, on_delivery) -> None:
        if self.fail:
            raise RuntimeError("broker down")
        if self.full_once:
            self.full_once = False
            raise BufferError("queue full")
        self.sent.append((topic, key, value))
        on_delivery(None, None)

    def poll(self, timeout: float) -> int:
        self.polls += 1
        return 0

    def flush(self, timeout: float) -> int:
        return 0


def test_kafka_events_wait_once_when_the_queue_is_full() -> None:
    producer = FakeProducer(full_once=True)
    events = KafkaEvents(producer=producer)
    assert events.send("lane_obs", [_lane(900, "a", "T1", 0.2)]) == 1
    ((topic, key, value),) = producer.sent
    assert (topic, key) == ("lane_obs", b"T1") and b'"replayed":false' in value
    assert events.failures == 0


def test_kafka_failures_never_stop_the_simulation() -> None:
    events = KafkaEvents(producer=FakeProducer(fail=True))
    assert events.send("lane_obs", [_lane(900, "a", "T1", 0.2)] * 3) == 0
    assert events.failures == 3
