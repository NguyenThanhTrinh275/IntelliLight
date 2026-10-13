"""Phase and action semantics (architecture: Ngữ nghĩa pha và hành động, D-003)."""

from __future__ import annotations

from collections.abc import Sequence
from enum import IntEnum

from .config import CONFIG, CoreConfig


class Action(IntEnum):
    KEEP = 0
    NEXT = 1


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


def first_decision_time(green_start_s: int, config: CoreConfig = CONFIG) -> int:
    """First grid point at which the light is already in its new green phase."""
    period = config.decision_period_s
    return -(-green_start_s // period) * period
