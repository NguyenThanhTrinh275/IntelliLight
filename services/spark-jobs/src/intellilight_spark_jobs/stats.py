"""Exam statistics and the promotion conditions (architecture: Thống kê, Bốn điều kiện thăng cấp;
D-023). Plain numpy over a few dozen numbers, run on the analytics driver.

d_i = ln(max(W_i^policy, 1) / max(W_i^base, 1)) per exam scenario i; the 95 % interval of the
mean d comes from a stratified percentile bootstrap that resamples the seeds within each demand
level, so every resample keeps 3 levels x 8 seeds.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from intellilight_core.config import CONFIG, CoreConfig

Cell = tuple[str, str]  # (tls_id, in_edge_id)


def log_ratio(w_policy: np.ndarray, w_base: np.ndarray, config: CoreConfig = CONFIG) -> np.ndarray:
    floor = config.wait_floor_s
    return np.log(np.maximum(w_policy, floor) / np.maximum(w_base, floor))


def stratified_bootstrap(
    d: np.ndarray, strata: np.ndarray, config: CoreConfig = CONFIG
) -> tuple[float, float]:
    """Percentile interval of mean(d), resampling within each stratum (D-023)."""
    d, strata = np.asarray(d, dtype=np.float64), np.asarray(strata)
    rng = np.random.default_rng(config.bootstrap_seed)
    sums = np.zeros(config.bootstrap_resamples)
    for stratum in sorted(set(strata.tolist())):
        values = d[strata == stratum]
        picks = rng.integers(0, len(values), size=(config.bootstrap_resamples, len(values)))
        sums += values[picks].sum(axis=1)
    means = sums / len(d)
    tail = (1 - config.ci_level) / 2
    low, high = np.quantile(means, [tail, 1 - tail])
    return float(low), float(high)


@dataclass(frozen=True)
class Comparison:
    n_pairs: int
    mean_d: float
    ci_low: float
    ci_high: float

    @property
    def pct_change(self) -> float:
        """The reported change, exp(mean d) - 1."""
        return float(np.expm1(self.mean_d))


def compare(d: np.ndarray, strata: np.ndarray, config: CoreConfig = CONFIG) -> Comparison:
    if len(d) == 0:
        raise ValueError("no exam pairs to compare")
    low, high = stratified_bootstrap(d, strata, config)
    return Comparison(n_pairs=len(d), mean_d=float(np.mean(d)), ci_low=low, ci_high=high)


def arrival_condition(
    candidate: float, current: float, config: CoreConfig = CONFIG
) -> tuple[bool, float]:
    """Condition 2: the mean arrival rate drops by at most 2 percentage points."""
    drop_pp = 100 * (current - candidate)
    return bool(drop_pp <= config.max_arrival_drop_pp + 1e-9), float(drop_pp)


def teleport_condition(
    candidate: int, current: int, config: CoreConfig = CONFIG
) -> tuple[bool, float]:
    """Condition 3: total teleports at most max(1.1 x current, current + 5)."""
    limit = max(config.teleport_factor * current, current + config.teleport_slack)
    return bool(candidate <= limit + 1e-9), float(limit)


def bad_cells(
    candidate: Mapping[Cell, tuple[int, float]],
    native: Mapping[Cell, tuple[int, float]],
    config: CoreConfig = CONFIG,
) -> int:
    """Condition 4: cells with 200 vehicles or more under both policies whose median delay
    exceeds 1.2 x native, with the 1 s floor of D-023 on both medians (D-041)."""
    floor, bad = config.wait_floor_s, 0
    for cell, (n_cand, median_cand) in candidate.items():
        if cell not in native:
            continue
        n_native, median_native = native[cell]
        if min(n_cand, n_native) < config.node_min_vehicles:
            continue
        if max(median_cand, floor) > config.node_delay_factor * max(median_native, floor) + 1e-9:
            bad += 1
    return bad
