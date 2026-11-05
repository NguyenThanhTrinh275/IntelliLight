"""Phase and action semantics (architecture: Ngữ nghĩa pha và hành động, D-003, D-016)."""

from __future__ import annotations

from collections.abc import Sequence
from enum import IntEnum, StrEnum

from .config import CONFIG, CoreConfig


class Action(IntEnum):
    KEEP = 0
    NEXT = 1


class ForcedReason(StrEnum):
    """Why a grid point in green has a single valid action and is not a decision point."""

    MIN_GREEN = "min_green"
    MAX_GREEN = "max_green"


FORCED_ACTION: dict[ForcedReason, Action] = {
    ForcedReason.MIN_GREEN: Action.KEEP,
    ForcedReason.MAX_GREEN: Action.NEXT,
}


def is_green(state: str) -> bool:
    return "y" not in state and any(c in "Gg" for c in state)


def green_phases(states: Sequence[str]) -> list[int]:
    """Indices of green phases in their native order, given the tlLogic phase states."""
    return [i for i, state in enumerate(states) if is_green(state)]


def label_action(previous_green: int, current_green: int) -> Action:
    """Action label when the model did not decide (native, fallback, override)."""
    return Action.NEXT if current_green != previous_green else Action.KEEP


def on_grid(sim_time: int, config: CoreConfig = CONFIG) -> bool:
    return sim_time % config.decision_period_s == 0


def forced_reason(green_elapsed: int, config: CoreConfig = CONFIG) -> ForcedReason | None:
    """None at a decision point, where NEXT (>= min green) and KEEP (+5 <= max green) are valid."""
    if green_elapsed < 0:
        raise ValueError(f"green_elapsed must be non-negative, got {green_elapsed}")
    if green_elapsed < config.min_green_s:
        return ForcedReason.MIN_GREEN
    if green_elapsed + config.decision_period_s > config.max_green_s:
        return ForcedReason.MAX_GREEN
    return None


def first_decision_time(green_start_s: int, config: CoreConfig = CONFIG) -> int:
    """First grid point past min green in the new green phase; earlier grid points are forced."""
    period = config.decision_period_s
    return -(-(green_start_s + config.min_green_s) // period) * period
