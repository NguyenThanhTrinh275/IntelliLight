import pytest
from pydantic import ValidationError

from intellilight_core.config import CONFIG, CoreConfig, collect_epsilon
from intellilight_core.ids import Demand


def test_documented_constants() -> None:
    assert CONFIG.decision_period_s == 5
    assert CONFIG.min_green_s == 10
    assert CONFIG.max_green_s == 120
    assert CONFIG.gamma == 0.9
    assert CONFIG.detector_max_len_m == 150.0
    assert CONFIG.warmup_s == 900
    assert CONFIG.measure_s == 3600
    assert CONFIG.time_to_teleport_s == 300
    assert CONFIG.map_max_teleport_share == 0.01
    assert CONFIG.cooldown_max_s == 900
    assert CONFIG.demand_factors == {"low": 0.6, "mid": 1.0, "high": 1.4, "shifted": 1.0}


def test_every_demand_has_a_factor() -> None:
    assert set(CONFIG.demand_factors) == {d.value for d in Demand}


def test_config_is_frozen() -> None:
    with pytest.raises(ValidationError):
        CONFIG.max_green_s = 60  # type: ignore[misc]


def test_min_green_must_not_exceed_max_green() -> None:
    with pytest.raises(ValidationError):
        CoreConfig(min_green_s=130)


@pytest.mark.parametrize(
    ("generation", "epsilon"),
    [(1, 0.30), (2, 0.25), (3, 0.20), (4, 0.15), (5, 0.10), (6, 0.05), (7, 0.05), (20, 0.05)],
)
def test_collect_epsilon_schedule(generation: int, epsilon: float) -> None:
    assert collect_epsilon(generation) == pytest.approx(epsilon)


def test_generation_zero_has_no_epsilon() -> None:
    with pytest.raises(ValueError):
        collect_epsilon(0)
