"""CLOUD and FALLBACK of one light (architecture: Live Simulator; glossary 5.8; D-020, D-021)."""

from __future__ import annotations

import pytest

from intellilight_core.ids import Mode
from intellilight_sim_worker.live.link import Link, LinkState, mode_of


def _feed(link: Link, outcomes: str) -> list[LinkState | None]:
    return [link.record(c == "+") for c in outcomes]


def test_three_misses_in_a_row_go_to_fallback() -> None:
    link = Link()
    assert _feed(link, "--+--") == [None] * 5  # a success resets the count
    assert link.state is LinkState.CLOUD
    assert link.record(False) is LinkState.FALLBACK
    assert link.state is LinkState.FALLBACK


def test_five_answers_in_a_row_come_back_to_cloud() -> None:
    link = Link()
    _feed(link, "---")
    assert _feed(link, "++++-++++") == [None] * 9  # a miss resets the count
    assert link.record(True) is LinkState.CLOUD
    assert link.state is LinkState.CLOUD
    assert _feed(link, "--") == [None, None]  # misses count again from zero


@pytest.mark.parametrize(
    ("source", "mode"),
    [("model", Mode.MODEL), ("explore", Mode.MODEL), ("binding", Mode.NATIVE),
     ("override", Mode.OVERRIDE)],
)  # fmt: skip
def test_source_to_mode(source: str, mode: Mode) -> None:
    assert mode_of(source) is mode
