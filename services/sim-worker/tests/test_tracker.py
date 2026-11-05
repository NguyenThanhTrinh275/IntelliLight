import numpy as np
import pytest

from intellilight_core.features import state_dim
from intellilight_core.schema import validate
from intellilight_sim_worker.worker.tracker import GreenState, NativeDecisions, green_state

GREEN = [0, 2, 4]  # tlLogic indices of the green phases; 1, 3, 5 are yellow
OBS = np.zeros(state_dim(3), dtype=np.float32)


def test_green_state_maps_tl_phase_to_phase_index() -> None:
    assert green_state(GREEN, 2, 31.0) == GreenState(phase_index=1, green_elapsed=31)
    assert green_state(GREEN, 3, 2.0) is None  # yellow: no decision row


def run(steps: list[tuple[int, GreenState | None]]) -> list[dict]:
    log = NativeDecisions("g0-collect-000")
    for t, state in steps:
        log.observe(t, "A", state, None if state is None else OBS)
    table = log.table()
    validate("signal_decision", table)
    return table.to_pylist()


def test_green_that_continues_is_keep() -> None:
    rows = run([(600, GreenState(0, 30)), (605, GreenState(0, 35)), (610, GreenState(0, 40))])
    assert [(r["sim_time"], r["action_applied"]) for r in rows] == [(600, 0), (605, 0)]
    row = rows[0]
    assert (row["mode"], row["prob"], row["action_requested"], row["model_version"]) == (
        "native", 1.0, None, None,
    )  # fmt: skip
    assert row["forced_reason"] is None and row["rejected_reason"] is None
    assert row["applied_sim_time"] is None
    assert len(row["obs"]) == state_dim(3)


def test_leaving_green_in_the_step_is_next_and_yellow_has_no_row() -> None:
    rows = run([(600, GreenState(0, 30)), (605, None), (610, GreenState(1, 6)),
                (615, GreenState(1, 11)), (620, GreenState(1, 16))])  # fmt: skip
    assert [(r["sim_time"], r["action_applied"], r["forced_reason"]) for r in rows] == [
        (600, 1, None), (610, 0, "min_green"), (615, 0, None),
    ]  # fmt: skip
    assert [r["phase_index"] for r in rows] == [0, 1, 1]


def test_next_green_already_shown_at_the_following_grid_point() -> None:
    # Transition of 4 s: NEXT at 600, new green from 604 (architecture: Ví dụ số)
    rows = run([(600, GreenState(0, 30)), (605, GreenState(1, 1)), (610, GreenState(1, 6))])
    assert [(r["sim_time"], r["action_applied"]) for r in rows] == [(600, 1), (605, 0)]
    assert rows[1]["forced_reason"] == "min_green"


def test_native_may_leave_green_before_min_green() -> None:
    # 48 of 106 native greens of dbp have minDur 5 or 7 s; the log keeps what happened
    rows = run([(605, GreenState(1, 1)), (610, None)])
    assert (rows[0]["forced_reason"], rows[0]["action_applied"]) == ("min_green", 1)


def test_same_green_restarted_within_a_step_is_next() -> None:
    # green_elapsed must grow by exactly 5 for the same green to count as kept
    rows = run([(600, GreenState(0, 30)), (605, GreenState(0, 2))])
    assert rows[0]["action_applied"] == 1


def test_native_green_past_max_green_is_logged_as_forced() -> None:
    rows = run([(700, GreenState(0, 116)), (705, GreenState(0, 121)), (710, GreenState(0, 126))])
    assert [r["forced_reason"] for r in rows] == ["max_green", "max_green"]
    assert [r["action_applied"] for r in rows] == [0, 0]


def test_last_grid_point_has_no_row() -> None:
    assert run([(600, GreenState(0, 30))]) == []


def test_every_grid_point_must_be_observed() -> None:
    log = NativeDecisions("g0-collect-000")
    log.observe(600, "A", GreenState(0, 30), OBS)
    with pytest.raises(ValueError, match="every grid point"):
        log.observe(610, "A", GreenState(0, 40), OBS)


def test_green_needs_its_state() -> None:
    with pytest.raises(ValueError, match="obs"):
        NativeDecisions("g0-collect-000").observe(600, "A", GreenState(0, 30), None)


def test_lights_are_independent_and_rows_sorted() -> None:
    log = NativeDecisions("g0-collect-000")
    for t in (600, 605):
        log.observe(t, "B", GreenState(0, t - 570), OBS)
        log.observe(t, "A", GreenState(1, t - 590), OBS)
    log.observe(610, "B", None, None)
    log.observe(610, "A", GreenState(1, 20), OBS)
    rows = log.table().to_pylist()
    assert [(r["sim_time"], r["tls_id"], r["action_applied"]) for r in rows] == [
        (600, "A", 0), (600, "B", 0), (605, "A", 0), (605, "B", 1),
    ]  # fmt: skip
