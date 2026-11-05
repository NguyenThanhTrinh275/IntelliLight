"""Rules of the streaming monitor (architecture: Đường giám sát streaming; D-033, D-047).

The congestion level of a light in a one-minute window is the mean, over its 5-second grid points
in the window, of -r(tau) from intellilight_core.reward (invariant 1); Spark builds the same
expression from REWARD_SPEC. Colours: green below congestion_yellow, red above congestion_red;
congestion_red windows in a row raise an alert.

event_time is the simulated second, and every Live round and every replay starts again at 0, while
a Spark watermark only moves forward. Windows and the watermark therefore run on the stream clock:
the run's place (generation, index of the run id) times stream_run_span_s, plus event_time, which
grows across rounds (D-047). Live and replayed events run in two queries with their own clocks.

Events are the bronze rows plus event_time and replayed. A replayed event always carries its
region prefix on tls_id, edge_id and lane_id, the first region included, so it never shares a
window or an override with a live light (D-033).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any

from .config import CONFIG, CoreConfig
from .ids import parse_run_id, region_id

EVENT_KEYS: dict[str, str] = {"lane_obs": "tls_id", "probe": "edge_id", "signal_decision": "tls_id"}
REGION_COLUMNS: tuple[str, ...] = ("tls_id", "edge_id", "lane_id")
COLOURS: tuple[str, ...] = ("green", "yellow", "red")
RUNS_PER_GENERATION = 1000  # run index < 1000 on the stream clock


def stream_clock(run_id: str, sim_time: int, config: CoreConfig = CONFIG) -> int:
    """Seconds on the clock of the stream: rounds of a later index or generation come later."""
    generation, _, index = parse_run_id(run_id)
    span = config.stream_run_span_s
    if index >= RUNS_PER_GENERATION:
        raise ValueError(
            f"{run_id}: the stream clock holds {RUNS_PER_GENERATION} runs a generation"
        )
    if not 0 <= sim_time < span:
        raise ValueError(f"sim_time {sim_time} outside [0, {span})")
    return (generation * RUNS_PER_GENERATION + index) * span + sim_time


def congestion_level(step_rewards: Sequence[float]) -> float:
    """Mean of -r over the grid points of a window, given r at each of them."""
    if not step_rewards:
        raise ValueError("a window needs at least one grid point")
    return -sum(step_rewards) / len(step_rewards)


def colour(level: float, config: CoreConfig = CONFIG) -> str:
    if level > config.congestion_red:
        return "red"
    return "yellow" if level >= config.congestion_yellow else "green"


def alert_due(window_start: int, levels: Mapping[int, float], config: CoreConfig = CONFIG) -> bool:
    """True when the window at window_start is the alert_red_windows-th red one in a row: one
    alert per jam, however long it stays red (D-033: three red windows raise one alert)."""
    w = config.congestion_window_s

    def red(start: int) -> bool:
        return start in levels and colour(levels[start], config) == "red"

    n = config.alert_red_windows
    return all(red(window_start - k * w) for k in range(n)) and not red(window_start - n * w)


def event_rows(
    topic: str, rows: Iterable[Mapping[str, Any]], replayed: bool, region: int | None
) -> Iterator[tuple[str, dict[str, Any]]]:
    """(Kafka key, event) for bronze rows of `topic`; replayed rows need their region."""
    if replayed != (region is not None):
        raise ValueError("replayed events carry a region prefix, live events never do")
    key = EVENT_KEYS[topic]
    for row in rows:
        event = dict(row)
        if region is not None:
            for column in REGION_COLUMNS:
                if column in event:
                    event[column] = region_id(region, event[column])
        event["event_time"] = event["sim_time"]
        event["replayed"] = replayed
        yield event[key], event


def encode_event(event: Mapping[str, Any]) -> bytes:
    return json.dumps(event, separators=(",", ":"), allow_nan=False).encode()
