"""Reference reward (invariant 1, D-011, D-015).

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
    step_agg: str  # how the grid points in (t, t_next] combine into one lesson reward

    def as_dict(self, config: CoreConfig = CONFIG) -> dict[str, object]:
        """Spec plus gamma, which lives only in CoreConfig so etl and the Trainer share it."""
        return {**asdict(self), "gamma": config.gamma}


REWARD_SPEC = RewardSpec(
    lane_role="in", phase_agg="max", tls_agg="mean", sign=-1, step_agg="discounted_sum"
)


def reward(queue_ratio_by_lane: Mapping[str, float], phase_lanes: Sequence[Sequence[str]]) -> float:
    """r(tau) = -mean over green phases of max queue_ratio over the incoming lanes of that phase.

    queue_ratio_by_lane holds lane_obs at one grid point; a lane served by several phases counts
    in each.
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


def lesson_reward(step_rewards: Sequence[float], config: CoreConfig = CONFIG) -> float:
    """R_t = sum_{j=1..k} gamma^(j-1) * r(t + 5j), given r at every grid point in (t, t_next]."""
    if not step_rewards:
        raise ValueError("a lesson spans at least one grid point")
    return sum(config.gamma**j * r for j, r in enumerate(step_rewards))


def discount(dt_s: int, config: CoreConfig = CONFIG) -> float:
    """gamma^k with k = dt / 5, the bootstrap factor of a lesson; dt is a positive multiple of 5."""
    period = config.decision_period_s
    if dt_s <= 0 or dt_s % period:
        raise ValueError(f"dt must be a positive multiple of {period}, got {dt_s}")
    return config.gamma ** (dt_s // period)
