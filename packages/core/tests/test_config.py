import pytest
from pydantic import ValidationError

from intellilight_core.config import CONFIG, CoreConfig, collect_epsilon, in_measure_window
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
    assert CONFIG.random_next_prob == 0.5  # D-039
    assert (CONFIG.train_generations, CONFIG.hidden_units) == (3, 128)
    assert (CONFIG.learning_rate, CONFIG.batch_size, CONFIG.target_update_steps) == (
        1e-3,
        512,
        1000,
    )
    assert (CONFIG.gradient_steps, CONFIG.cql_alpha) == (50_000, 1.0)
    assert CONFIG.demand_factors == {"low": 0.6, "mid": 1.0, "high": 1.4, "shifted": 1.0}


def test_promotion_constants() -> None:
    # architecture: Thống kê, Bốn điều kiện thăng cấp (D-023, D-024, D-041)
    assert (CONFIG.wait_floor_s, CONFIG.bootstrap_resamples, CONFIG.ci_level) == (1.0, 10_000, 0.95)
    assert CONFIG.max_arrival_drop_pp == 2.0
    assert (CONFIG.teleport_factor, CONFIG.teleport_slack) == (1.1, 5)
    assert (CONFIG.node_min_vehicles, CONFIG.node_delay_factor) == (200, 1.2)
    # D-048: a cell is bad only more than 5 s above native; 10 % of judged cells may be bad
    assert (CONFIG.node_delay_min_excess_s, CONFIG.node_max_bad_share) == (5.0, 0.10)
    assert CONFIG.free_flow_quantile == 0.1
    assert CONFIG.return_tail_s == 300


def test_control_path_constants() -> None:
    # architecture: Đường điều khiển, Live Simulator (D-020, D-026)
    assert CONFIG.act_timeout_s == 0.2
    assert (CONFIG.fallback_after_failures, CONFIG.recover_after_successes) == (3, 5)
    assert CONFIG.live_speedup_max == 4.0
    assert (CONFIG.model_reload_s, CONFIG.overrides_reload_s) == (10.0, 2.0)
    assert CONFIG.epsilon_live == 0.05
    # an answer in time lands within 0.8 simulated seconds, inside one SUMO step
    assert CONFIG.max_apply_delay_s == pytest.approx(0.8)


def test_an_answer_in_time_must_fit_in_one_sumo_step() -> None:
    with pytest.raises(ValidationError, match="one simulated second"):
        CoreConfig(act_timeout_s=0.3, live_speedup_max=4.0)


def test_every_demand_has_a_factor() -> None:
    assert set(CONFIG.demand_factors) == {d.value for d in Demand}


def test_config_is_frozen() -> None:
    with pytest.raises(ValidationError):
        CONFIG.max_green_s = 60  # type: ignore[misc]


def test_min_green_must_not_exceed_max_green() -> None:
    with pytest.raises(ValidationError):
        CoreConfig(min_green_s=130)


@pytest.mark.parametrize("share", [-0.1, 1.0])
def test_node_max_bad_share_is_a_fraction(share: float) -> None:
    with pytest.raises(ValidationError):
        CoreConfig(node_max_bad_share=share)


@pytest.mark.parametrize(
    ("generation", "epsilon"),
    [(1, 0.30), (2, 0.25), (3, 0.20), (4, 0.15), (5, 0.10), (6, 0.05), (7, 0.05), (20, 0.05)],
)
def test_collect_epsilon_schedule(generation: int, epsilon: float) -> None:
    assert collect_epsilon(generation) == pytest.approx(epsilon)


def test_generation_zero_has_no_epsilon() -> None:
    with pytest.raises(ValueError):
        collect_epsilon(0)


def test_native_min_green_covers_one_grid_step() -> None:
    # A native switch at green_elapsed >= 15 lies in (t, t + 5] of a grid point t at or past
    # min green, so a forced point never carries a native NEXT (D-038)
    assert CONFIG.native_min_green_s == CONFIG.min_green_s + CONFIG.decision_period_s == 15
    assert CoreConfig(min_green_s=20).native_min_green_s == 25


@pytest.mark.parametrize(
    ("sim_time", "inside"),
    [(5, False), (895, False), (900, True), (4495, True), (4500, False), (4800, False)],
)
def test_measure_window(sim_time: int, inside: bool) -> None:
    # Same half-open window as the KPI departures (D-018): [warmup_s, warmup_s + measure_s)
    assert CONFIG.measure_window == (900, 4500)
    assert in_measure_window(sim_time) is inside


def test_measure_window_follows_the_config() -> None:
    config = CoreConfig(warmup_s=100, measure_s=200)
    assert config.measure_window == (100, 300)
    assert in_measure_window(299, config) and not in_measure_window(300, config)
