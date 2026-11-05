"""Constants shared by every service. Change them here, never inline."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator


class CoreConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Decision grid and safety limits (architecture: Simulation Worker)
    decision_period_s: int = 5
    min_green_s: int = 10
    max_green_s: int = 120

    # RL (architecture: Thiết kế RL)
    gamma: float = 0.9

    # Detectors (architecture: Scenario Builder)
    detector_max_len_m: float = 150.0

    # Run layout (architecture: Ba quy tắc giữ so sánh công bằng)
    warmup_s: int = 900
    measure_s: int = 3600
    cooldown_max_s: int = 900  # drain phase after the measured window (D-018)
    time_to_teleport_s: int = 300
    # Map check (milestone 2): native runs at level high stay below this share of teleports
    map_max_teleport_share: float = 0.01
    # "shifted" is the E8b profile: factor 1.0 on a shifted demand curve (D-032)
    demand_factors: dict[str, float] = {"low": 0.6, "mid": 1.0, "high": 1.4, "shifted": 1.0}
    shifted_delay_s: int = 1800  # E8b: the peak 30 minutes later (D-032)
    shifted_boost: float = 1.5  # E8b: half again as many trips from the main side (D-032)

    # Exploration (architecture: Chính sách theo thế hệ, Nối nhánh Live)
    epsilon_first: float = 0.30
    epsilon_step: float = 0.05
    epsilon_min: float = 0.05
    random_next_prob: float = 0.5  # chosen by trial runs on dbp (D-039)
    epsilon_live: float = 0.05
    # Collection run i of generation g uses route_seed = sumo_seed = 100 g + i + 1 (D-042)
    collect_seed_block: int = 100

    # Control path (architecture: Đường điều khiển, Live Simulator; D-020, D-026)
    act_timeout_s: float = 0.2  # real time a light waits for POST /v1/act
    fallback_after_failures: int = 3  # misses in a row that put a light in FALLBACK
    recover_after_successes: int = 5  # answers in a row that bring it back to CLOUD
    live_speedup_max: float = 4.0  # k: simulated seconds per real second in Live
    model_reload_s: float = 10.0  # Policy Service rereads models/current.json
    live_state_every_s: int = 10  # Live rewrites live_state every 10 simulated seconds (D-046)
    overrides_reload_s: float = 2.0  # Policy Service rereads the overrides table

    # Trainer (architecture: Thiết kế RL; starting point, D-017)
    train_generations: int = 3  # transitions of the last 3 collection generations
    hidden_units: int = 128  # MLP (5 * P_max + 3) -> 128 -> 128 -> 2, ReLU
    learning_rate: float = 1e-3
    batch_size: int = 512
    target_update_steps: int = 1000
    gradient_steps: int = 50_000
    cql_alpha: float = 1.0

    # Exam statistics and promotion (architecture: Thống kê, Bốn điều kiện thăng cấp; D-023)
    wait_floor_s: float = 1.0  # floor of W in d_i = ln(W_cand / W_base)
    bootstrap_resamples: int = 10_000
    bootstrap_seed: int = 0
    ci_level: float = 0.95
    max_arrival_drop_pp: float = 2.0
    teleport_factor: float = 1.1
    teleport_slack: int = 5  # teleport limit = max(factor x current, current + slack)
    node_min_vehicles: int = 200  # cells (light x incoming edge) with fewer are not judged
    node_delay_factor: float = 1.2
    node_delay_min_excess_s: float = 5.0  # a bad cell is also more than this above native (D-048)
    node_max_bad_share: float = 0.10  # of the judged cells, rounded down (D-048)
    free_flow_quantile: float = 0.1  # of approach times in native low exam runs (D-041)
    return_tail_s: int = 300  # decision points this close to the run end have no return (D-024)
    hotspot_window_s: int = 300  # tls_hotspot: 5-minute windows of the measured window (D-041)

    # Streaming monitor (architecture: Đường giám sát streaming; D-033, D-047)
    congestion_window_s: int = 60  # one-minute event-time windows per light
    congestion_yellow: float = 0.3  # level >= this is yellow
    congestion_red: float = 0.7  # level > this is red
    alert_red_windows: int = 3  # red windows in a row that raise an alert
    stream_watermark_s: int = 30
    stream_trigger_s: int = 10  # one micro-batch every 10 real seconds
    stream_run_span_s: int = 10_800  # sim seconds a run takes on the stream clock (D-047)
    auto_override_sim_s: int = 600  # an alert puts its light on native for 10 simulated minutes

    @property
    def native_min_green_s(self) -> int:
        """Lower bound on native green phases (minDur and duration), see D-038.

        A native switch at green_elapsed >= min green + 5 falls in (t, t + 5] of a grid point t
        that is past min green, so a forced min_green point never carries a native NEXT.
        """
        return self.min_green_s + self.decision_period_s

    @property
    def max_apply_delay_s(self) -> float:
        """Simulated seconds between a request and its answer at most, at the top speed k."""
        return self.act_timeout_s * self.live_speedup_max

    @property
    def measure_window(self) -> tuple[int, int]:
        """[start, end) of the measured window in sim seconds, as for KPI departures (D-018)."""
        return self.warmup_s, self.warmup_s + self.measure_s

    @model_validator(mode="after")
    def _check(self) -> CoreConfig:
        if self.decision_period_s <= 0:
            raise ValueError("decision_period_s must be positive")
        if not 0 < self.min_green_s <= self.max_green_s:
            raise ValueError("require 0 < min_green_s <= max_green_s")
        if not 0 < self.gamma < 1:
            raise ValueError("gamma must be in (0, 1)")
        # Live waits for the answers of a grid point before its next SUMO step (D-020, D-043)
        if not 0 < self.max_apply_delay_s < 1:
            raise ValueError(
                "act_timeout_s x live_speedup_max must stay below one simulated second"
            )
        if self.stream_run_span_s <= self.warmup_s + self.measure_s + self.cooldown_max_s:
            raise ValueError("stream_run_span_s must hold a whole run with its drain")
        if self.stream_run_span_s % self.congestion_window_s:
            raise ValueError("windows of the stream clock must start on a minute of the run")
        if not 0 < self.congestion_yellow < self.congestion_red < 1:
            raise ValueError("require 0 < congestion_yellow < congestion_red < 1")
        if not 0 <= self.node_max_bad_share < 1:
            raise ValueError("node_max_bad_share must be in [0, 1)")
        return self


CONFIG = CoreConfig()


def in_measure_window(sim_time: int, config: CoreConfig = CONFIG) -> bool:
    """Decision points that become transitions and KPI departures lie in this window (D-038).

    Rows before (warm-up) and after (drain) stay in bronze; readers filter with this rule.
    """
    start, end = config.measure_window
    return start <= sim_time < end


def collect_epsilon(generation: int, config: CoreConfig = CONFIG) -> float:
    """Epsilon for collection runs; generation 0 uses native/random policies instead."""
    if generation < 1:
        raise ValueError("epsilon-greedy collection starts at generation 1")
    epsilon = config.epsilon_first - config.epsilon_step * (generation - 1)
    return round(max(config.epsilon_min, epsilon), 10)
