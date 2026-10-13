import pytest

from intellilight_core.phases import (
    Action,
    first_decision_time,
    green_phases,
    label_action,
    on_grid,
)


def test_action_codes() -> None:
    assert Action.KEEP == 0
    assert Action.NEXT == 1


def test_green_phases_skips_yellow_and_all_red() -> None:
    states = ["GGrr", "yyrr", "rrrr", "rrGG", "rryy", "rrrr"]
    assert green_phases(states) == [0, 3]


def test_lowercase_g_counts_as_green() -> None:
    assert green_phases(["gGrr", "yyrr", "rrgg", "rryy"]) == [0, 2]


def test_phase_with_green_and_yellow_is_not_green() -> None:
    assert green_phases(["GGyy", "rrrr", "rrGG"]) == [2]


def test_all_red_is_not_green() -> None:
    assert green_phases(["rrrr", "rrrr"]) == []


@pytest.mark.parametrize(
    ("previous", "current", "action"),
    [(0, 0, Action.KEEP), (0, 1, Action.NEXT), (2, 0, Action.NEXT)],
)
def test_label_action(previous: int, current: int, action: Action) -> None:
    assert label_action(previous, current) is action


@pytest.mark.parametrize(("t", "expected"), [(0, True), (600, True), (602, False), (605, True)])
def test_on_grid(t: int, expected: bool) -> None:
    assert on_grid(t) is expected


@pytest.mark.parametrize(
    ("green_start", "decision"), [(604, 605), (605, 605), (606, 610), (609, 610), (610, 610)]
)
def test_first_decision_time_is_first_grid_point_in_new_green(
    green_start: int, decision: int
) -> None:
    assert first_decision_time(green_start) == decision
