import pytest

from intellilight_core.contracts import load_contract
from intellilight_core.reward import REWARD_SPEC, discount, reward


def test_documented_example() -> None:
    # architecture "Ví dụ số": per-phase max queue 0.25, 0.35, 0.20 -> reward -0.27
    queues = {"a1": 0.25, "a2": 0.10, "b1": 0.35, "c1": 0.20, "c2": 0.05}
    value = reward(queues, [["a1", "a2"], ["b1"], ["c1", "c2"]])
    assert value == pytest.approx(-0.266667, abs=1e-6)
    assert round(value, 2) == -0.27


def test_lane_served_by_two_phases_counts_in_each() -> None:
    queues = {"shared": 0.6, "x": 0.2, "y": 0.1}
    assert reward(queues, [["shared", "x"], ["shared", "y"]]) == pytest.approx(-0.6)


def test_empty_intersection_is_zero() -> None:
    assert reward({"a": 0.0, "b": 0.0}, [["a"], ["b"]]) == 0.0


def test_missing_lane_is_an_error() -> None:
    with pytest.raises(KeyError):
        reward({"a": 0.1}, [["a"], ["b"]])


@pytest.mark.parametrize("phase_lanes", [[], [["a"], []]])
def test_phases_must_have_lanes(phase_lanes: list[list[str]]) -> None:
    with pytest.raises(ValueError):
        reward({"a": 0.1}, phase_lanes)


def test_queue_ratio_out_of_range_is_an_error() -> None:
    with pytest.raises(ValueError):
        reward({"a": 1.2, "b": 0.0}, [["a"], ["b"]])


def test_spec_describes_the_formula() -> None:
    assert REWARD_SPEC.lane_role == "in"
    assert REWARD_SPEC.phase_agg == "max"
    assert REWARD_SPEC.tls_agg == "mean"
    assert REWARD_SPEC.sign == -1


@pytest.mark.parametrize(("dt", "factor"), [(5, 0.9), (10, 0.81), (15, 0.729)])
def test_discount_per_five_seconds(dt: int, factor: float) -> None:
    assert discount(dt) == pytest.approx(factor)


@pytest.mark.parametrize("dt", [0, -5, 7])
def test_discount_rejects_off_grid_dt(dt: int) -> None:
    with pytest.raises(ValueError):
        discount(dt)


def test_reward_vectors() -> None:
    vectors = load_contract("reward_vectors.json")
    assert vectors["spec"] == REWARD_SPEC.as_dict()
    assert len(vectors["cases"]) >= 5
    for case in vectors["cases"]:
        value = reward(case["queue_ratio"], case["phase_lanes"])
        assert value == pytest.approx(case["expected"], abs=1e-9), case["name"]
