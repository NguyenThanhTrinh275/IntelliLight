"""r(tau) at every grid point, built from REWARD_SPEC (invariant 1, D-011): the Spark form of
intellilight_core.reward.reward, shared by etl (lessons) and analytics (discounted_return).

Incoming lanes join lane_obs on (map_id, lane_id, tls_id), never lane_id alone: a lane can leave
one light and enter the next.
"""

from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.reward import REWARD_SPEC

_AGGREGATES = {"max": F.max, "mean": F.avg, "min": F.min}


def _aggregate(name: str):
    if name not in _AGGREGATES:
        raise ValueError(f"REWARD_SPEC aggregate {name!r} has no Spark expression yet")
    return _AGGREGATES[name]


def reward_spec(config: CoreConfig = CONFIG) -> dict:
    spec = REWARD_SPEC.as_dict(config)
    if spec["step_agg"] != "discounted_sum":
        raise ValueError(f"REWARD_SPEC step_agg {spec['step_agg']!r} has no Spark expression")
    return spec


def step_rewards(
    lane_obs: DataFrame, run_map: DataFrame, dim_lane: DataFrame, config: CoreConfig = CONFIG
) -> DataFrame:
    """(run_id, tls_id, step_time, r) for every light and grid point with lane_obs rows."""
    spec = reward_spec(config)
    lane_phase = dim_lane.filter(F.col("role") == spec["lane_role"]).select(
        "map_id", "lane_id", "tls_id", F.explode("phases").alias("phase")
    )
    return (
        lane_obs.join(F.broadcast(run_map), "run_id")
        .join(F.broadcast(lane_phase), ["map_id", "lane_id", "tls_id"])
        .groupBy("run_id", "tls_id", "sim_time", "phase")
        .agg(_aggregate(spec["phase_agg"])("queue_ratio").alias("q_phase"))
        .groupBy("run_id", "tls_id", "sim_time")
        .agg((F.lit(float(spec["sign"])) * _aggregate(spec["tls_agg"])("q_phase")).alias("r"))
        .withColumnRenamed("sim_time", "step_time")
    )
