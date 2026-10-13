"""Reference reward (invariant 1, D-011).

Spark builds its expression from REWARD_SPEC and must reproduce contracts/reward_vectors.json.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

from .config import CONFIG, CoreConfig


@dataclass(frozen=True)
class RewardSpec:
    lane_role: str  # dim_lane rows used for the reward
    phase_agg: str  # aggregate of queue_ratio over the lanes of one phase
    tls_agg: str  # aggregate over the green phases of one light
    sign: int

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


REWARD_SPEC = RewardSpec(lane_role="in", phase_agg="max", tls_agg="mean", sign=-1)


def reward(queue_ratio_by_lane: Mapping[str, float], phase_lanes: Sequence[Sequence[str]]) -> float:
    """r = -mean over green phases of max queue_ratio over the incoming lanes of that phase.

    queue_ratio_by_lane holds lane_obs at t_next; a lane served by several phases counts in each.
    """
    if not phase_lanes:
        raise ValueError("a light needs at least one green phase")
    per_phase = []
    for lanes in phase_lanes:
        if not lanes:
            raise ValueError("every green phase must serve at least one incoming lane")
        values = [queue_ratio_by_lane[lane] for lane in lanes]
        if any(not 0.0 <= v <= 1.0 for v in values):
            raise ValueError(f"queue_ratio outside [0, 1]: {values}")
        per_phase.append(max(values))
    return REWARD_SPEC.sign * sum(per_phase) / len(per_phase)


def discount(dt_s: int, config: CoreConfig = CONFIG) -> float:
    """gamma per decision period, raised to dt / period; dt is a positive multiple of 5 (D-003)."""
    period = config.decision_period_s
    if dt_s <= 0 or dt_s % period:
        raise ValueError(f"dt must be a positive multiple of {period}, got {dt_s}")
    return config.gamma ** (dt_s // period)
