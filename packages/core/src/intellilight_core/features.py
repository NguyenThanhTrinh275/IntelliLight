"""The only place that computes queue_ratio and the state vector (invariant 1, D-002, D-007).

State layout, for each slot k < p_max (slot 0 = current green, slot 1 = next green, ...):
    phase_exists, queue_max, occupancy, speed_ratio, downstream_occupancy
followed by: green_elapsed_ratio, past_min_green, n_phases_ratio.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from .config import CONFIG, CoreConfig

FEATURE_ORDER: tuple[str, ...] = (
    "phase_exists",
    "queue_max",
    "occupancy",
    "speed_ratio",
    "downstream_occupancy",
)
GLOBAL_FEATURES: tuple[str, ...] = ("green_elapsed_ratio", "past_min_green", "n_phases_ratio")
PHASE_ROTATION = "current_first"


@dataclass(frozen=True)
class LaneReading:
    """One E2 detector reading on an incoming lane, in SUMO units (D-012)."""

    jam_length_m: float
    detector_len_m: float
    occupancy_pct: float
    mean_speed_mps: float | None  # None when the detector saw no vehicle
    speed_limit_mps: float


@dataclass(frozen=True)
class PhaseReading:
    """Readings for one green phase: lanes it serves and outgoing lanes it feeds."""

    incoming: Sequence[LaneReading]
    outgoing_occupancy_pct: Sequence[float] = field(default_factory=tuple)


def _clamp01(value: float) -> float:
    return min(max(value, 0.0), 1.0)


def queue_ratio(jam_length_m: float, detector_len_m: float) -> float:
    if detector_len_m <= 0:
        raise ValueError(f"detector length must be positive, got {detector_len_m}")
    return _clamp01(jam_length_m / detector_len_m)


def speed_ratio(lane: LaneReading) -> float:
    if lane.speed_limit_mps <= 0:
        raise ValueError(f"speed limit must be positive, got {lane.speed_limit_mps}")
    if lane.mean_speed_mps is None:
        return 1.0  # empty lane counts as free flow (D-012)
    return _clamp01(lane.mean_speed_mps / lane.speed_limit_mps)


def state_dim(p_max: int) -> int:
    return len(FEATURE_ORDER) * p_max + len(GLOBAL_FEATURES)


def _phase_block(phase: PhaseReading) -> list[float]:
    if not phase.incoming:
        raise ValueError("every green phase must serve at least one incoming lane")
    lanes = phase.incoming
    outgoing = phase.outgoing_occupancy_pct
    return [
        1.0,
        max(queue_ratio(lane.jam_length_m, lane.detector_len_m) for lane in lanes),
        _clamp01(float(np.mean([lane.occupancy_pct for lane in lanes])) / 100.0),
        float(np.mean([speed_ratio(lane) for lane in lanes])),
        _clamp01(float(np.mean(outgoing)) / 100.0) if len(outgoing) else 0.0,
    ]


def encode(
    phases: Sequence[PhaseReading],
    current: int,
    green_elapsed_s: float,
    p_max: int,
    config: CoreConfig = CONFIG,
) -> np.ndarray:
    """State vector for one light at a decision point; `current` indexes green_phases()."""
    n = len(phases)
    if not 2 <= n <= p_max:
        raise ValueError(f"need 2 <= n_phases <= p_max, got n_phases={n}, p_max={p_max}")
    if not 0 <= current < n:
        raise ValueError(f"current green index {current} out of range for {n} phases")
    if green_elapsed_s < 0:
        raise ValueError("green_elapsed_s must be non-negative")
    state: list[float] = []
    for slot in range(p_max):
        if slot < n:
            state.extend(_phase_block(phases[(current + slot) % n]))
        else:
            state.extend([0.0] * len(FEATURE_ORDER))
    state.extend(
        [
            _clamp01(green_elapsed_s / config.max_green_s),
            float(green_elapsed_s >= config.min_green_s),
            n / p_max,
        ]
    )
    return np.asarray(state, dtype=np.float32)
