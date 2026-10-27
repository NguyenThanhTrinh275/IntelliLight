"""Replay Producer (architecture: Đường giám sát streaming, Luồng and Tải; D-033).

Replays the bronze of an old run as events, `speed` times faster than simulated time, from
`start_s` on. Each row goes out once per region r0, r1, ... with the region prefix on tls_id,
edge_id and lane_id, the first region included, and replayed = true: a replayed event never shares
a window, an alert or an override with a live light. Ten regions of one run stand for a city of
about 300 lights (E9).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict

from intellilight_core.ids import parse_run_id
from intellilight_core.storage import LakeLayout, read_parquet

from .kafka import EventSink

REPLAY_TOPICS: tuple[str, ...] = ("lane_obs", "signal_decision", "probe")
PROGRESS_EVERY_S = 300


class ReplaySummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    regions: int
    speed: float
    start_s: int
    end_s: int
    events: dict[str, int]
    wall_s: float
    events_per_s: float


def replay_run(
    lake: LakeLayout,
    run_id: str,
    sink: EventSink,
    speed: float,
    regions: int = 1,
    start_s: int = 0,
    topics: Sequence[str] = REPLAY_TOPICS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    on_progress: Callable[[int, dict[str, int]], None] | None = None,
) -> ReplaySummary:
    if speed <= 0 or regions < 1:
        raise ValueError("replay needs speed > 0 and at least one region")
    generation = parse_run_id(run_id)[0]
    tables, times = {}, {}
    for topic in topics:
        table = read_parquet(topic, lake.bronze_run_dir(topic, generation, run_id))
        table = table.sort_by("sim_time")
        sim = table.column("sim_time").to_numpy()
        keep = int(np.searchsorted(sim, start_s, side="left"))
        tables[topic], times[topic] = table.slice(keep), sim[keep:]
    seconds = np.unique(np.concatenate([t for t in times.values()] or [np.zeros(0, int)]))
    counts = dict.fromkeys(topics, 0)
    t0 = clock()
    for s in seconds.tolist():
        delay = t0 + (s - start_s) / speed - clock()
        if delay > 0:
            sleep(delay)
        for topic in topics:
            lo, hi = np.searchsorted(times[topic], [s, s + 1])
            if hi > lo:
                rows = tables[topic].slice(int(lo), int(hi - lo)).to_pylist()
                for region in range(regions):
                    counts[topic] += sink.send(topic, rows, replayed=True, region=region)
        if on_progress is not None and s % PROGRESS_EVERY_S == 0:
            on_progress(s, dict(counts))
    sink.flush()
    wall = clock() - t0
    total = sum(counts.values())
    return ReplaySummary(
        run_id=run_id,
        regions=regions,
        speed=speed,
        start_s=start_s,
        end_s=int(seconds[-1]) if len(seconds) else start_s,
        events=counts,
        wall_s=round(wall, 2),
        events_per_s=round(total / wall, 1) if wall > 0 else 0.0,
    )
