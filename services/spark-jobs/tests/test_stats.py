"""Exam statistics and the four promotion conditions (architecture: Thống kê, Bốn điều kiện
thăng cấp; D-023), with the numbers of the documents as oracles."""

from __future__ import annotations

import math

import numpy as np
import pytest

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_spark_jobs.stats import (
    Comparison,
    arrival_condition,
    compare,
    log_ratio,
    node_condition,
    stratified_bootstrap,
    teleport_condition,
    wait_condition,
)


def test_log_ratio_with_the_one_second_floor() -> None:
    d = log_ratio(np.array([90.0, 0.0, 0.5, 30.0]), np.array([100.0, 0.0, 2.0, 0.2]))
    assert d[0] == pytest.approx(math.log(0.9))
    assert d[1] == 0.0  # both below the floor: no difference
    assert d[2] == pytest.approx(math.log(1 / 2))  # 0.5 s counts as 1 s
    assert d[3] == pytest.approx(math.log(30.0))  # 0.2 s counts as 1 s


def test_minus_point_one_is_minus_nine_point_five_percent() -> None:
    # glossary 12.2: d = -0.1 means about 9.5 % less waiting (exp(-0.1) - 1)
    d = np.full(24, -0.1)
    strata = np.repeat(["low", "mid", "high"], 8)
    result = compare(d, strata)
    assert result.n_pairs == 24
    assert result.mean_d == pytest.approx(-0.1)
    assert result.pct_change == pytest.approx(-0.09516, abs=1e-5)
    assert (result.ci_low, result.ci_high) == pytest.approx((-0.1, -0.1))


def test_bootstrap_keeps_three_levels_of_eight() -> None:
    # every level is constant, so a stratified resample always has mean 0; a plain one would not
    d = np.repeat([-1.0, 0.0, 1.0], 8)
    strata = np.repeat(["low", "mid", "high"], 8)
    low, high = stratified_bootstrap(d, strata)
    assert (low, high) == pytest.approx((0.0, 0.0), abs=1e-12)


def test_bootstrap_is_reproducible_and_brackets_the_mean() -> None:
    rng = np.random.default_rng(7)
    d = rng.normal(-0.05, 0.1, 24)
    strata = np.repeat(["low", "mid", "high"], 8)
    first = stratified_bootstrap(d, strata)
    assert stratified_bootstrap(d, strata) == first
    assert first[0] < d.mean() < first[1]
    wider = stratified_bootstrap(d, strata, CoreConfig(ci_level=0.99))
    assert wider[0] < first[0] and wider[1] > first[1]


def test_wait_condition_needs_the_upper_bound_below_zero() -> None:
    strata = np.repeat(["low", "mid", "high"], 8)
    better = compare(np.linspace(-0.3, -0.1, 24), strata)
    assert better.ci_high < 0
    noise = np.random.default_rng(3).normal(0.0, 0.2, 24)
    mixed = compare(noise - noise.mean(), strata)  # mean exactly 0, spread within each level
    assert mixed.ci_low < 0 < mixed.ci_high


def test_wait_condition_needs_the_mean_below_zero() -> None:
    """D-051: v1 of EKS session 1 (mean d -0.025, upper bound +0.019) now passes."""
    v1 = Comparison(n_pairs=24, mean_d=-0.0247, ci_low=-0.0761, ci_high=0.0186)
    assert wait_condition(v1)
    assert not wait_condition(Comparison(n_pairs=24, mean_d=0.0, ci_low=-0.1, ci_high=0.1))
    assert not wait_condition(Comparison(n_pairs=24, mean_d=0.02, ci_low=-0.03, ci_high=0.07))


@pytest.mark.parametrize(
    ("current", "candidate", "ok", "limit"),
    [
        (0, 5, True, 5.0),  # 1.1 x 0 is no limit at all; the +5 floor applies
        (0, 6, False, 5.0),
        (100, 110, True, 110.0),  # 1.1 x 100 beats 100 + 5
        (100, 111, False, 110.0),
        (20, 25, True, 25.0),  # 20 + 5 beats 1.1 x 20 = 22
    ],
)
def test_teleport_condition(current: int, candidate: int, ok: bool, limit: float) -> None:
    assert teleport_condition(candidate, current) == (ok, pytest.approx(limit))


@pytest.mark.parametrize(
    ("current", "candidate", "ok"),
    [(0.99, 0.97, True), (0.99, 0.969, False), (0.95, 0.99, True)],
)
def test_arrival_condition_allows_two_points(current: float, candidate: float, ok: bool) -> None:
    got_ok, drop_pp = arrival_condition(candidate, current)
    assert got_ok is ok
    assert drop_pp == pytest.approx(100 * (current - candidate))


def test_node_condition_counts_busy_cells_clearly_worse_than_native() -> None:
    native = {("A", "e1"): (250, 10.0), ("A", "e2"): (300, 10.0), ("B", "e3"): (150, 1.0),
              ("B", "e4"): (400, 0.0), ("C", "e5"): (500, 3.0),
              ("C", "e6"): (500, 20.0)}  # fmt: skip
    candidate = {
        ("A", "e1"): (240, 12.0),  # exactly 1.2 x native: not worse
        ("A", "e2"): (300, 15.5),  # 1.55 x and 5.5 s more: bad
        ("B", "e3"): (150, 50.0),  # worse, but fewer than 200 vehicles: not judged
        ("B", "e4"): (400, 5.9),  # native 0 s counts as 1 s, so only 4.9 s more: not bad
        ("C", "e5"): (500, 7.9),  # 2.6 x but only 4.9 s more: not bad (D-048)
        ("D", "e7"): (999, 99.0),  # no native cell to compare with
    }
    # 4 judged cells allow floor(10 % x 4) = 0 bad ones
    assert node_condition(candidate, native) == (False, 1, 0)
    candidate[("A", "e2")] = (300, 15.0)  # exactly 5 s more than native: not bad
    assert node_condition(candidate, native) == (True, 0, 0)


def test_node_condition_allows_ten_percent_of_judged_cells() -> None:
    # v1 of make loop: 9 bad cells out of 117 judged, limit 11 (D-048)
    native = {("T", f"e{i}"): (300, 3.0) for i in range(20)}
    candidate = {cell: (300, 3.0) for cell in native}
    for i in range(2):
        candidate[("T", f"e{i}")] = (300, 17.0)
    assert node_condition(candidate, native) == (True, 2, 2)
    candidate[("T", "e2")] = (300, 17.0)
    assert node_condition(candidate, native) == (False, 3, 2)
    assert (CONFIG.node_delay_min_excess_s, CONFIG.node_max_bad_share) == (5.0, 0.10)
