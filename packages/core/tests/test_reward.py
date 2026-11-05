import pytest

from intellilight_core.config import CONFIG
from intellilight_core.contracts import load_contract
from intellilight_core.reward import REWARD_SPEC, discount, lesson_reward, reward


def test_documented_example() -> None:
    # architecture "Ví dụ số": per-phase max queue 0.25, 0.35, 0.20 -> r(605) = -0.27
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
    assert REWARD_SPEC.step_agg == "discounted_sum"


def test_spec_exports_gamma_from_config() -> None:
    # D-015: gamma is not declared twice; Spark and the Trainer read the same constant
    spec = REWARD_SPEC.as_dict()
    assert spec["gamma"] == CONFIG.gamma
    assert set(spec) == {"lane_role", "phase_agg", "tls_agg", "sign", "step_agg", "gamma"}


def test_documented_lesson() -> None:
    # architecture "Ví dụ số": NEXT at 600, r(605), r(610), r(615) -> R = -0.678 (k = 3)
    value = lesson_reward([-0.8 / 3, -0.25, -0.23])
    assert value == pytest.approx(-0.678, abs=1e-3)
    assert round(value, 2) == -0.68


def test_one_step_lesson_is_the_step_reward() -> None:
    assert lesson_reward([-0.2]) == pytest.approx(-0.2)


def test_lesson_discounts_each_step() -> None:
    assert lesson_reward([-1.0, -1.0, -1.0]) == pytest.approx(-(1 + 0.9 + 0.81))


def test_lesson_needs_a_step() -> None:
    with pytest.raises(ValueError):
        lesson_reward([])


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
    assert len(vectors["step_cases"]) >= 5
    for case in vectors["step_cases"]:
        value = reward(case["queue_ratio"], case["phase_lanes"])
        assert value == pytest.approx(case["expected"], abs=1e-9), case["name"]


def test_lesson_vectors() -> None:
    cases = load_contract("reward_vectors.json")["lesson_cases"]
    assert {1, 2, 3} <= {case["n_steps"] for case in cases}
    for case in cases:
        steps = case["steps"]
        assert len(steps) == case["n_steps"], case["name"]
        times = [step["sim_time"] for step in steps]
        assert times == [case["t"] + 5 * j for j in range(1, case["n_steps"] + 1)], case["name"]
        assert times[-1] == case["t_next"], case["name"]
        rewards = [reward(step["queue_ratio"], case["phase_lanes"]) for step in steps]
        assert lesson_reward(rewards) == pytest.approx(case["expected"], abs=1e-9), case["name"]
