import numpy as np
import pytest

from intellilight_core.features import (
    FEATURE_ORDER,
    GLOBAL_FEATURES,
    LaneReading,
    PhaseReading,
    encode,
    queue_ratio,
    state_dim,
)


def lane(jam: float = 0.0, occ: float = 0.0, speed: float | None = None, limit: float = 10.0):
    return LaneReading(
        jam_length_m=jam,
        detector_len_m=100.0,
        occupancy_pct=occ,
        mean_speed_mps=speed,
        speed_limit_mps=limit,
    )


def block(state: np.ndarray, slot: int) -> np.ndarray:
    width = len(FEATURE_ORDER)
    return state[slot * width : (slot + 1) * width]


def test_queue_ratio() -> None:
    assert queue_ratio(30.0, 150.0) == pytest.approx(0.2)
    assert queue_ratio(0.0, 150.0) == 0.0
    assert queue_ratio(200.0, 150.0) == 1.0


@pytest.mark.parametrize("length", [0.0, -5.0])
def test_queue_ratio_rejects_non_positive_detector(length: float) -> None:
    with pytest.raises(ValueError):
        queue_ratio(10.0, length)


def test_feature_order_and_dimension() -> None:
    assert FEATURE_ORDER == (
        "phase_exists",
        "queue_max",
        "occupancy",
        "speed_ratio",
        "downstream_occupancy",
    )
    assert GLOBAL_FEATURES == ("green_elapsed_ratio", "past_min_green", "n_phases_ratio")
    assert state_dim(3) == 18
    assert state_dim(4) == 23


def test_per_phase_features() -> None:
    phases = [
        PhaseReading(
            incoming=[lane(jam=45.0, occ=40.0, speed=5.0), lane(jam=10.0, occ=20.0, speed=None)],
            outgoing_occupancy_pct=[10.0, 30.0],
        ),
        PhaseReading(incoming=[lane()]),
    ]
    state = encode(phases, current=0, green_elapsed_s=30, p_max=2)
    assert state.dtype == np.float32
    assert state.shape == (13,)
    # queue_max = max(0.45, 0.10); occupancy = mean(40, 20) / 100;
    # speed_ratio = mean(5/10, empty lane -> 1.0); downstream = mean(10, 30) / 100
    np.testing.assert_allclose(block(state, 0), [1.0, 0.45, 0.30, 0.75, 0.20], rtol=1e-6)
    # Phase without outgoing lanes has downstream_occupancy 0
    np.testing.assert_allclose(block(state, 1), [1.0, 0.0, 0.0, 1.0, 0.0])


def test_missing_phases_are_zero_filled() -> None:
    phases = [PhaseReading(incoming=[lane(jam=50.0)]), PhaseReading(incoming=[lane(jam=20.0)])]
    state = encode(phases, current=0, green_elapsed_s=0, p_max=3)
    assert state.shape == (18,)
    np.testing.assert_array_equal(state[10:15], np.zeros(5))
    assert state[17] == pytest.approx(2 / 3)


def test_rotation_puts_current_phase_first() -> None:
    phases = [PhaseReading(incoming=[lane(jam=10.0 * (i + 1))]) for i in range(3)]
    queues = [
        block(encode(phases, current=c, green_elapsed_s=0, p_max=3), s)[1]
        for c in range(3)
        for s in range(3)
    ]
    # current=0 -> 0.1, 0.2, 0.3; current=1 -> 0.2, 0.3, 0.1; current=2 -> 0.3, 0.1, 0.2
    np.testing.assert_allclose(queues, [0.1, 0.2, 0.3, 0.2, 0.3, 0.1, 0.3, 0.1, 0.2], rtol=1e-6)


@pytest.mark.parametrize(
    ("elapsed", "ratio", "past_min"),
    [(0, 0.0, 0.0), (9, 9 / 120, 0.0), (10, 10 / 120, 1.0), (120, 1.0, 1.0), (150, 1.0, 1.0)],
)
def test_global_features(elapsed: int, ratio: float, past_min: float) -> None:
    phases = [PhaseReading(incoming=[lane()]), PhaseReading(incoming=[lane()])]
    state = encode(phases, current=0, green_elapsed_s=elapsed, p_max=2)
    np.testing.assert_allclose(state[-3:], [ratio, past_min, 1.0], rtol=1e-6)


def test_values_are_clamped() -> None:
    phases = [
        PhaseReading(
            incoming=[lane(jam=500.0, occ=150.0, speed=20.0)], outgoing_occupancy_pct=[120]
        ),
        PhaseReading(incoming=[lane(speed=0.0)]),
    ]
    state = encode(phases, current=0, green_elapsed_s=0, p_max=2)
    np.testing.assert_allclose(block(state, 0), [1.0, 1.0, 1.0, 1.0, 1.0])
    assert block(state, 1)[3] == 0.0


@pytest.mark.parametrize(
    ("n_phases", "current", "p_max"),
    [(1, 0, 3), (4, 0, 3), (2, 2, 3), (2, -1, 3)],
)
def test_encode_rejects_bad_shape(n_phases: int, current: int, p_max: int) -> None:
    phases = [PhaseReading(incoming=[lane()]) for _ in range(n_phases)]
    with pytest.raises(ValueError):
        encode(phases, current=current, green_elapsed_s=0, p_max=p_max)


def test_encode_rejects_phase_without_incoming_lanes() -> None:
    phases = [PhaseReading(incoming=[lane()]), PhaseReading(incoming=[])]
    with pytest.raises(ValueError):
        encode(phases, current=0, green_elapsed_s=0, p_max=2)


def test_encode_rejects_negative_elapsed() -> None:
    phases = [PhaseReading(incoming=[lane()]), PhaseReading(incoming=[lane()])]
    with pytest.raises(ValueError):
        encode(phases, current=0, green_elapsed_s=-1, p_max=2)
