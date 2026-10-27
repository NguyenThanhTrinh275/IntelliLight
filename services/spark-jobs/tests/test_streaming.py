"""Spark Structured Streaming: congestion per light and minute, alerts (D-033, D-047)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from spark_synthetic import Light, dim_tables, lane_rows

from intellilight_core.config import CONFIG
from intellilight_core.reward import reward
from intellilight_core.stream import congestion_level, event_rows, stream_clock
from intellilight_spark_jobs.streaming import (
    MemorySink,
    event_struct,
    lane_phases,
    new_alerts,
    phase_maxima,
    start_query,
    window_levels,
    with_stream_time,
)

W = CONFIG.congestion_window_s
# x leaves A and enters B: joining lane_obs on lane_id alone would mix the two lights
A = Light("A", [["a1", "a2"], ["b1"]], out_lanes=["x"])
B = Light("B", [["x"], ["y"]])
_, DIM_LANE = dim_tables([A, B])


def _events(run_id: str, t: int, light: Light, queue: dict[str, float], region: int | None):
    rows = lane_rows(run_id, t, light, queue)
    return [e for _, e in event_rows("lane_obs", rows, replayed=region is not None, region=region)]


def _feed(folder: Path, name: str, events: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text("\n".join(json.dumps(e) for e in events))


def test_event_struct_covers_every_event_field() -> None:
    from intellilight_core.schema import EVENT_SCHEMAS

    for topic, schema in EVENT_SCHEMAS.items():
        assert event_struct(topic).fieldNames() == schema.names


def test_stream_time_matches_the_core_clock(spark) -> None:
    rows = [("g0-live-000", 0), ("g0-live-001", 35), ("g3-collect-011", 5395), ("g12-live-999", 60)]
    df = with_stream_time(spark.createDataFrame(rows, "run_id string, event_time int"))
    got = [(r.run_id, int(r.ts.timestamp())) for r in df.collect()]
    assert got == [(run, stream_clock(run, t)) for run, t in rows]


def test_levels_match_the_core_reward(spark) -> None:
    """Spark builds -r from REWARD_SPEC; it must equal intellilight_core.reward (invariant 1)."""
    rng = random.Random(7)
    events, expected = [], {}
    for t in range(905, 905 + 2 * W, CONFIG.decision_period_s):
        for light in (A, B):
            queue = {lane: rng.random() for lanes in light.phase_lanes for lane in lanes}
            queue.setdefault("x", rng.random())
            step = _events("g0-live-000", t, light, queue, None)
            events += step
            logged = {e["lane_id"]: e["queue_ratio"] for e in step}
            key = (light.tls_id, t // W * W)
            expected.setdefault(key, []).append(reward(logged, light.phase_lanes))
    df = with_stream_time(spark.createDataFrame(events, event_struct("lane_obs")))
    rows = window_levels(phase_maxima(df, lane_phases(spark, DIM_LANE))).collect()
    got = {(r.tls_id, r.sim_window_start): r for r in rows}
    assert set(got) == set(expected)
    for key, steps in expected.items():
        assert got[key].level == pytest.approx(congestion_level(steps), abs=1e-6)
        assert got[key].n_points == len(steps)
        assert got[key].window_start == stream_clock("g0-live-000", key[1])


def test_new_alerts_need_three_red_windows_of_one_light() -> None:
    ws = 10 * W
    rows = [{"tls_id": "r0-A", "window_start": ws, "run_id": "g0-collect-011",
             "sim_window_start": ws, "level": 0.9, "colour": "red", "replayed": True,
             "n_points": 12}]  # fmt: skip
    previous = {("r0-A", ws - W): 0.8, ("r0-A", ws - 2 * W): 0.95, ("A", ws - W): 0.1}
    (alert,) = new_alerts(rows, previous)
    assert (alert["tls_id"], alert["window_start"], alert["replayed"]) == ("r0-A", ws, True)
    assert new_alerts(rows, {("r0-A", ws - W): 0.8, ("A", ws - 2 * W): 0.95}) == []


def _red_minutes(run_id, light, start, minutes, region):
    out = []
    for t in range(start, start + minutes * W, CONFIG.decision_period_s):
        out += _events(run_id, t, light, {"a1": 1.0, "a2": 0.9, "b1": 0.95, "x": 0.0}, region)
    return out


def test_replay_raises_alerts_once_and_survives_a_restart(spark, tmp_path: Path) -> None:
    """End to end on a file source: watermark, late events, alerts, checkpoint (D-033)."""
    source, checkpoint = tmp_path / "events", tmp_path / "checkpoint"
    phases = lane_phases(spark, DIM_LANE)
    sink = MemorySink()

    def run_once() -> None:
        events = spark.readStream.schema(event_struct("lane_obs")).json(str(source))
        query = start_query(events, phases, sink, str(checkpoint), "replay", available_now=True)
        query.awaitTermination()

    run_id, start = "g0-collect-011", 1200
    _feed(source, "0", _red_minutes(run_id, A, start, 3, region=0))
    run_once()
    assert sink.alerts == []  # the third minute is still open: the watermark has not passed it

    # 90 s later the watermark (30 s) passes the third minute; an event of B in minute one is late
    late = _events(run_id, start + 5, B, {"x": 1.0, "y": 1.0}, region=0)
    _feed(source, "1", _red_minutes(run_id, A, start + 3 * W, 1, region=0)[:-12] + late)
    run_once()
    assert [(a["tls_id"], a["sim_window_start"]) for a in sink.alerts] == [("r0-A", start + 2 * W)]
    levels = {r["sim_window_start"]: r["level"] for r in sink.congestion.values()}
    assert levels[start] == pytest.approx(0.975)  # mean over the phases of the max: (1 + 0.95) / 2
    # the late event of B was dropped, and A's outgoing lane x (B's incoming) was not mixed in
    assert {r["tls_id"] for r in sink.congestion.values()} == {"r0-A"}

    writes = sink.writes
    run_once()  # a restart on the same checkpoint reads nothing again
    assert sink.writes == writes and len(sink.alerts) == 1


def test_a_new_round_is_not_late(spark, tmp_path: Path) -> None:
    """Round 001 starts again at sim second 0; on the stream clock it still comes after 000."""
    source, checkpoint = tmp_path / "events", tmp_path / "checkpoint"
    phases, sink = lane_phases(spark, DIM_LANE), MemorySink()

    def run_once() -> None:
        events = spark.readStream.schema(event_struct("lane_obs")).json(str(source))
        start_query(events, phases, sink, str(checkpoint), "live",
                    available_now=True).awaitTermination()  # fmt: skip

    _feed(source, "0", _red_minutes("g0-live-000", A, 4800, 3, None))
    run_once()
    _feed(source, "1", _red_minutes("g0-live-001", A, 0, 4, None))
    run_once()
    by_run = {(r["run_id"], r["sim_window_start"]) for r in sink.congestion.values()}
    assert {("g0-live-000", 4800 + W), ("g0-live-001", 0), ("g0-live-001", 2 * W)} <= by_run
    assert [(a["run_id"], a["tls_id"]) for a in sink.alerts] == [("g0-live-000", "A"),
                                                                 ("g0-live-001", "A")]  # fmt: skip


def test_kafka_values_parse_into_events(spark) -> None:
    from intellilight_core.stream import encode_event
    from intellilight_spark_jobs.streaming import parse_kafka

    events = _events("g0-live-000", 905, A, {"a1": 0.5}, None)
    raw = spark.createDataFrame([(encode_event(e),) for e in events], "value binary")
    (row, *_) = parse_kafka(raw, "lane_obs").orderBy("lane_id").collect()
    assert (row.tls_id, row.lane_id, row.event_time, row.replayed) == ("A", "a1", 905, False)
    assert row.queue_ratio == pytest.approx(0.5)


class FakeConnection:
    """Postgres for PostgresSink: live_congestion and alerts keyed as in webdb."""

    def __init__(self) -> None:
        self.congestion: dict[tuple[str, int], float] = {}
        self.alerts: set[tuple[str, int]] = set()
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return self

    def executemany(self, sql: str, rows) -> None:
        for r in rows:
            self.congestion[(r[0], r[1])] = r[4]

    def execute(self, sql: str, params=()):
        from intellilight_spark_jobs.streaming import ALERT_SQL, PREVIOUS_SQL

        if sql == PREVIOUS_SQL:
            lights, since = params
            self.found = [(t, w, v) for (t, w), v in self.congestion.items()
                          if t in lights and w >= since]  # fmt: skip
        elif sql == ALERT_SQL:
            key = (params[0], params[1])
            self.rowcount = int(key not in self.alerts)
            self.alerts.add(key)
        return self

    def fetchall(self):
        return self.found


def test_postgres_sink_raises_one_alert_a_jam_across_batches() -> None:
    """One window a batch: the sink reads back far enough (a bug found on Postgres)."""
    from intellilight_spark_jobs.streaming import PostgresSink

    conn = FakeConnection()
    sink = PostgresSink(connect=lambda: conn)
    sink._created = True
    alerts = []
    for k in range(5):
        row = {"tls_id": "r0-A", "window_start": 1200 + k * W, "run_id": "g0-collect-011",
               "sim_window_start": 1200 + k * W, "level": 0.9, "colour": "red",
               "replayed": True, "n_points": 12}  # fmt: skip
        alerts += sink.write([row])
    assert [a["window_start"] for a in alerts] == [1200 + 2 * W]
