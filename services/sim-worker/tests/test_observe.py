import numpy as np
import pytest

from intellilight_core.features import LaneReading, PhaseReading, encode
from intellilight_core.schema import validate
from intellilight_sim_worker.scenario.static import build_static_from_network
from intellilight_sim_worker.worker.observe import (
    DetectorReading,
    LaneObsLog,
    MapView,
    read_detectors,
)
from intellilight_sim_worker.worker.tracker import GreenState

TWO = ["Gr", "yr", "rG", "ry"]


def two_lights(make_net):
    """Light T (2 greens, in0 -> out1 and in1 -> out0) and single-green light S (j -> p)."""
    edges = {"in0": ("A0", "C", 50.0), "in1": ("A1", "C", 80.0), "out0": ("C", "B0", 60.0),
             "out1": ("C", "B1", 300.0), "j": ("E", "F", 40.0), "p": ("F", "G", 40.0)}  # fmt: skip
    conns = [("in0_0", "out1_0", "s", "T", 0), ("in1_0", "out0_0", "s", "T", 1)]
    conns += [("j_0", "p_0", "s", "S", 0)]
    return make_net(edges, conns, {"T": TWO, "S": ["G"]})


@pytest.fixture
def view(make_net) -> MapView:
    static = build_static_from_network(two_lights(make_net))
    return MapView.from_static(static.network, static.dim_tls, static.dim_lane)


def test_map_view(view: MapView) -> None:
    assert view.p_max == 2
    assert [light.tls_id for light in view.controlled] == ["T"]
    assert {(lane.lane_id, lane.tls_id, lane.role) for lane in view.lanes} == {
        ("in0_0", "T", "in"), ("in1_0", "T", "in"), ("out0_0", "T", "out"),
        ("out1_0", "T", "out"), ("j_0", "S", "in"), ("p_0", "S", "out"),
    }  # fmt: skip
    assert view.lanes[0].speed_limit_mps == 13.9
    assert len(view.detector_ids) == len(set(view.detector_ids))


def readings(view: MapView) -> dict[str, DetectorReading]:
    values = {
        "e2in_in0_0": DetectorReading(25.0, 40.0, 3.0, 4),
        "e2in_in1_0": DetectorReading(100.0, 90.0, None, 9),  # jam longer than the detector
        "e2out_out0_0": DetectorReading(0.0, 20.0, 10.0, 1),
        "e2out_out1_0": DetectorReading(0.0, 50.0, 6.0, 5),
    }
    return {d: values.get(d, DetectorReading(0.0, 0.0, None, 0)) for d in view.detector_ids}


def test_lane_obs_rows_cover_every_dim_lane_row(view: MapView) -> None:
    log = LaneObsLog("g0-collect-000", view)
    log.add(5, readings(view))
    log.add(10, readings(view))
    table = log.table()
    validate("lane_obs", table)
    rows = {(r["sim_time"], r["lane_id"], r["tls_id"]): r for r in table.to_pylist()}
    assert len(rows) == 2 * len(view.lanes)
    in1 = rows[10, "in1_0", "T"]
    assert (in1["jam_length_m"], in1["detector_len_m"], in1["queue_ratio"]) == (100.0, 80.0, 1.0)
    assert in1["mean_speed"] is None and in1["vehicle_count"] == 9
    assert rows[5, "in0_0", "T"]["queue_ratio"] == pytest.approx(0.5)
    assert rows[5, "out1_0", "T"]["occupancy"] == 50.0


def test_state_is_features_encode_of_the_light(view: MapView) -> None:
    log = LaneObsLog("g0-collect-000", view)
    lanes = log.add(5, readings(view))
    light = view.controlled[0]
    obs = view.state(light, lanes, GreenState(phase_index=1, green_elapsed=12))
    expected = encode(
        [
            PhaseReading([LaneReading(25.0, 50.0, 40.0, 3.0, 13.9)], [50.0]),  # in0 feeds out1
            PhaseReading([LaneReading(100.0, 80.0, 90.0, None, 13.9)], [20.0]),
        ],
        current=1,
        green_elapsed_s=12,
        p_max=2,
    )
    np.testing.assert_array_equal(obs, expected)


class FakeLaneArea:
    def __init__(self, values: dict[str, tuple[float, float, float, int]]) -> None:
        self.values = values

    def getLastIntervalMaxJamLengthInMeters(self, d: str) -> float:  # noqa: N802 (SUMO API)
        return self.values[d][0]

    def getLastIntervalOccupancy(self, d: str) -> float:  # noqa: N802
        return self.values[d][1]

    def getLastIntervalMeanSpeed(self, d: str) -> float:  # noqa: N802
        return self.values[d][2]

    def getLastIntervalVehicleNumber(self, d: str) -> int:  # noqa: N802
        return self.values[d][3]


def test_read_detectors_turns_missing_speed_into_none() -> None:
    fake = FakeLaneArea({"a": (12.5, 30.0, 4.2, 3), "b": (0.0, 0.0, -1.0, 0)})
    got = read_detectors(fake, ["a", "b"])
    assert got["a"] == DetectorReading(12.5, 30.0, 4.2, 3)
    assert got["b"].mean_speed_mps is None  # SUMO returns -1 without vehicles (D-012)
