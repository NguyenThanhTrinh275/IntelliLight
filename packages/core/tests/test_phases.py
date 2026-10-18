import pytest

from intellilight_core.phases import (
    FORCED_ACTION,
    Action,
    ForcedReason,
    first_decision_time,
    forced_reason,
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
    ("elapsed", "reason"),
    [
        (0, ForcedReason.MIN_GREEN),
        (1, ForcedReason.MIN_GREEN),
        (9, ForcedReason.MIN_GREEN),
        (10, None),
        (11, None),
        (115, None),
        (116, ForcedReason.MAX_GREEN),
        (120, ForcedReason.MAX_GREEN),
    ],
)
def test_forced_reason(elapsed: int, reason: ForcedReason | None) -> None:
    # D-016: a decision point needs NEXT valid (>= min green) and KEEP valid (+5 <= max green)
    assert forced_reason(elapsed) == reason


def test_forced_reason_rejects_negative_elapsed() -> None:
    with pytest.raises(ValueError):
        forced_reason(-1)


def test_forced_action() -> None:
    assert FORCED_ACTION[ForcedReason.MIN_GREEN] is Action.KEEP
    assert FORCED_ACTION[ForcedReason.MAX_GREEN] is Action.NEXT


@pytest.mark.parametrize(
    ("green_start", "decision"),
    [
        (604, 615),  # architecture "Ví dụ số": NEXT at 600, green at 604, next decision 615
        (611, 625),  # 11 s transition: 615 and 620 forced, dt = 25
        (605, 615),
        (600, 610),
        (606, 620),
    ],
)
def test_first_decision_time_is_first_grid_point_past_min_green(
    green_start: int, decision: int
) -> None:
    assert first_decision_time(green_start) == decision
    assert forced_reason(decision - green_start) is None
    assert forced_reason(decision - 5 - green_start) is ForcedReason.MIN_GREEN
