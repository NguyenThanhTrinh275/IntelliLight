"""The streaming monitor's shared rules (architecture: Đường giám sát streaming; D-033, D-047)."""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest

from intellilight_core.config import CONFIG
from intellilight_core.ids import region_id, split_region
from intellilight_core.reward import reward
from intellilight_core.schema import EVENT_SCHEMAS
from intellilight_core.stream import (
    EVENT_KEYS,
    REGION_COLUMNS,
    alert_due,
    colour,
    congestion_level,
    encode_event,
    event_rows,
    stream_clock,
)

REPO = Path(__file__).resolve().parents[3]
CONTRACTS = REPO / "packages" / "core" / "src" / "intellilight_core" / "contracts"


def test_region_prefix_round_trip() -> None:
    assert region_id(0, "411925946") == "r0-411925946"
    assert region_id(9, "-1234#0_1") == "r9--1234#0_1"
    assert split_region("r0-411925946") == (0, "411925946")
    assert split_region("r12-a_b") == (12, "a_b")
    assert split_region("411925946") == (None, "411925946")
    with pytest.raises(ValueError):
        region_id(-1, "x")


def test_no_id_of_dbp_looks_like_a_region() -> None:
    """A real id that matched r<n>- would be taken for replayed data (D-033)."""
    net = gzip.decompress((REPO / "scenarios" / "dbp" / "net.xml.gz").read_bytes()).decode()
    ids = re.findall(r'<(?:edge|lane|tlLogic) id="([^"]+)"', net)
    assert len(ids) > 100
    assert [i for i in ids if split_region(i)[0] is not None] == []


def test_stream_clock_grows_across_rounds() -> None:
    """Every round starts at sim second 0; the clock of the stream never goes back (D-047)."""
    span = CONFIG.stream_run_span_s
    assert stream_clock("g0-live-000", 0) == 0
    assert stream_clock("g0-live-000", 5395) == 5395
    assert stream_clock("g0-live-001", 0) == span
    assert stream_clock("g2-live-000", 5) == 2 * 1000 * span + 5
    last = stream_clock("g0-live-999", CONFIG.warmup_s + CONFIG.measure_s + CONFIG.cooldown_max_s)
    assert last < stream_clock("g1-live-000", 0)
    for bad in (("g0-live-000", -5), ("g0-live-000", span), ("g0-live-1000", 0)):
        with pytest.raises(ValueError):
            stream_clock(*bad)


def test_congestion_is_minus_the_reward() -> None:
    """Invariant 1: the level is the mean of -r over the grid points of a window."""
    phases = [["a", "b"], ["c"]]
    steps = [
        reward({"a": 0.2, "b": 0.9, "c": 0.5}, phases),
        reward({"a": 1, "b": 1, "c": 1}, phases),
    ]
    assert steps[0] == pytest.approx(-0.7)
    assert congestion_level(steps) == pytest.approx(0.85)
    vectors = json.loads((CONTRACTS / "reward_vectors.json").read_text())
    cases = vectors["step_cases"]
    level = congestion_level([reward(c["queue_ratio"], c["phase_lanes"]) for c in cases])
    assert level == pytest.approx(-sum(c["expected"] for c in cases) / len(cases))
    with pytest.raises(ValueError):
        congestion_level([])


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (0.0, "green"),
        (0.299, "green"),
        (0.3, "yellow"),
        (0.7, "yellow"),
        (0.701, "red"),
        (1.0, "red"),
    ],
)
def test_colours(level: float, expected: str) -> None:
    assert colour(level) == expected


def test_alert_after_three_red_windows_in_a_row() -> None:
    w = CONFIG.congestion_window_s
    red, yellow = 0.8, 0.5
    assert alert_due(2 * w, {0: red, w: red, 2 * w: red})
    assert not alert_due(2 * w, {0: red, w: yellow, 2 * w: red})
    assert not alert_due(w, {0: red, w: red})  # two windows only
    assert not alert_due(3 * w, {0: red, w: red, 3 * w: red})  # a gap is not "in a row"
    assert not alert_due(2 * w, {0: red, w: red, 2 * w: 0.7})  # 0.7 is yellow
    # one alert per jam: the fourth red window in a row raises nothing new
    assert not alert_due(3 * w, {0: red, w: red, 2 * w: red, 3 * w: red})
    # a new jam after a window that is not red raises a new alert
    again = {0: red, w: red, 2 * w: red, 3 * w: yellow, 4 * w: red, 5 * w: red, 6 * w: red}
    assert [k for k in again if alert_due(k, again)] == [2 * w, 6 * w]


def test_replayed_events_always_carry_a_region() -> None:
    row = {"run_id": "g0-collect-011", "sim_time": 1200, "lane_id": "L1", "tls_id": "T1",
           "jam_length_m": 10.0, "detector_len_m": 50.0, "queue_ratio": 0.2, "occupancy": 3.0,
           "mean_speed": None, "vehicle_count": 2}  # fmt: skip
    ((key, event),) = event_rows("lane_obs", [row], replayed=True, region=0)
    assert key == "r0-T1" and event["tls_id"] == "r0-T1" and event["lane_id"] == "r0-L1"
    assert event["event_time"] == 1200 and event["replayed"] is True
    assert set(event) == set(EVENT_SCHEMAS["lane_obs"].names)
    assert row["tls_id"] == "T1"  # the bronze row is not changed
    with pytest.raises(ValueError):
        list(event_rows("lane_obs", [row], replayed=True, region=None))
    ((key, event),) = event_rows("lane_obs", [row], replayed=False, region=None)
    assert key == "T1" and event["replayed"] is False and event["tls_id"] == "T1"
    with pytest.raises(ValueError):
        list(event_rows("lane_obs", [row], replayed=False, region=3))


def test_every_region_column_of_every_topic_gets_the_prefix() -> None:
    probe = {"run_id": "g0-collect-011", "sim_time": 901, "veh_id": "v1", "vtype": "car",
             "edge_id": "E1", "lane_id": "E1_0", "pos": 1.0, "speed": 2.0,
             "x": 1.0, "y": 2.0}  # fmt: skip
    ((key, event),) = event_rows("probe", [probe], replayed=True, region=4)
    assert key == "r4-E1" and (event["edge_id"], event["lane_id"]) == ("r4-E1", "r4-E1_0")
    assert event["veh_id"] == "v1"
    for topic, schema in EVENT_SCHEMAS.items():
        assert EVENT_KEYS[topic] in schema.names
        assert [c for c in REGION_COLUMNS if c in schema.names]


def test_events_encode_as_compact_json() -> None:
    event = {"tls_id": "r0-T1", "obs": [0.5, 1.0], "mean_speed": None}
    assert json.loads(encode_event(event)) == event
    assert b" " not in encode_event(event)
