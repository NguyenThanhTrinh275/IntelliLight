"""Exam statistics and the four promotion conditions (architecture: Thống kê, Bốn điều kiện
thăng cấp; D-023), with the numbers of the documents as oracles."""

from __future__ import annotations

import math

import numpy as np
import pytest

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_spark_jobs.stats import (
    arrival_condition,
    bad_cells,
    compare,
    log_ratio,
    stratified_bootstrap,
    teleport_condition,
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


def test_bad_cells_count_busy_cells_only() -> None:
    native = {("A", "e1"): (250, 10.0), ("A", "e2"): (300, 10.0), ("B", "e3"): (150, 1.0),
              ("B", "e4"): (400, 0.0), ("C", "e5"): (500, 20.0)}  # fmt: skip
    candidate = {
        ("A", "e1"): (240, 12.0),  # exactly 1.2 x native: not worse
        ("A", "e2"): (300, 12.5),  # worse than 1.2 x
        ("B", "e3"): (150, 50.0),  # worse, but fewer than 200 vehicles: not judged
        ("B", "e4"): (400, 1.1),  # native 0 s counts as 1 s, 1.1 s is within 1.2 x
        ("D", "e6"): (999, 99.0),  # no native cell to compare with
    }
    assert bad_cells(candidate, native) == 1
    candidate[("C", "e5")] = (500, 30.0)
    assert bad_cells(candidate, native) == 2
    assert CONFIG.node_max_bad_cells == 1  # so two bad cells fail condition 4
