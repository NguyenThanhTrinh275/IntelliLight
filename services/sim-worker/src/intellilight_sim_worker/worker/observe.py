"""Detector readings to lane_obs rows and state vectors (architecture: Chu trình mỗi 5 giây).

Every grid point reads each E2 detector once. A lane_obs row at t holds the detector's last
complete interval, (t - 5, t] (architecture: Quy ước thời gian), for every (lane_id, tls_id) row
of dim_lane, incoming and outgoing. queue_ratio and the state vector come from
intellilight_core.features only (invariant 1); the worker logs exactly the vector it computed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import pyarrow as pa

from intellilight_core.features import LaneReading, PhaseReading, encode, queue_ratio
from intellilight_core.schema import SCHEMAS

from ..scenario.network import Network
from .tracker import GreenState


@dataclass(frozen=True)
class DetectorReading:
    """One E2 detector over its last interval, in SUMO units (D-012)."""

    jam_length_m: float  # longest jam seen in the interval
    occupancy_pct: float
    mean_speed_mps: float | None  # None when the detector saw no vehicle
    vehicle_count: int


class LaneAreaApi(Protocol):
    """The part of libsumo.lanearea the worker reads."""

    def getLastIntervalMaxJamLengthInMeters(self, detector_id: str) -> float: ...  # noqa: N802
    def getLastIntervalOccupancy(self, detector_id: str) -> float: ...  # noqa: N802
    def getLastIntervalMeanSpeed(self, detector_id: str) -> float: ...  # noqa: N802
    def getLastIntervalVehicleNumber(self, detector_id: str) -> int: ...  # noqa: N802


def read_detectors(
    lanearea: LaneAreaApi, detector_ids: Sequence[str]
) -> dict[str, DetectorReading]:
    out = {}
    for d in detector_ids:
        speed = lanearea.getLastIntervalMeanSpeed(d)
        out[d] = DetectorReading(
            jam_length_m=lanearea.getLastIntervalMaxJamLengthInMeters(d),
            occupancy_pct=lanearea.getLastIntervalOccupancy(d),
            mean_speed_mps=None if speed < 0 else speed,  # SUMO returns -1 without vehicles
            vehicle_count=lanearea.getLastIntervalVehicleNumber(d),
        )
    return out


@dataclass(frozen=True)
class LaneView:
    """One dim_lane row, plus the speed limit of the lane for speed_ratio."""

    lane_id: str
    tls_id: str
    role: str
    detector_id: str
    detector_len_m: float
    speed_limit_mps: float


@dataclass(frozen=True)
class LightView:
    tls_id: str
    green: tuple[int, ...]  # tlLogic indices of the green phases, phase_index order
    incoming: tuple[tuple[int, ...], ...]  # per green phase: indices into MapView.lanes
    outgoing: tuple[tuple[int, ...], ...]


@dataclass(frozen=True)
class MapView:
    lanes: tuple[LaneView, ...]
    lights: tuple[LightView, ...]
    detector_ids: tuple[str, ...]
    p_max: int | None  # None when no light has two green phases

    @property
    def controlled(self) -> tuple[LightView, ...]:
        """Lights with a state vector; single-green lights only get lane_obs (D-005, D-037)."""
        return tuple(light for light in self.lights if len(light.green) >= 2)

    @classmethod
    def from_static(cls, net: Network, dim_tls: pa.Table, dim_lane: pa.Table) -> MapView:
        lanes = tuple(
            LaneView(
                lane_id=r["lane_id"],
                tls_id=r["tls_id"],
                role=r["role"],
                detector_id=r["detector_id"],
                detector_len_m=r["detector_len_m"],
                speed_limit_mps=net.lanes[r["lane_id"]].speed,
            )
            for r in dim_lane.to_pylist()
        )
        phases = [r["phases"] for r in dim_lane.to_pylist()]
        lights = []
        for row in sorted(dim_tls.to_pylist(), key=lambda r: r["tls_id"]):
            light = net.lights[row["tls_id"]]
            if light.n_green_phases != row["n_green_phases"]:
                raise ValueError(f"dim_tls does not match net.xml for light {light.id}")
            by_role = {
                role: tuple(
                    tuple(
                        i
                        for i, lane in enumerate(lanes)
                        if lane.tls_id == light.id and lane.role == role and k in phases[i]
                    )
                    for k in range(light.n_green_phases)
                )
                for role in ("in", "out")
            }
            lights.append(LightView(light.id, tuple(light.green), by_role["in"], by_role["out"]))
        multi = [len(light.green) for light in lights if len(light.green) >= 2]
        return cls(
            lanes=lanes,
            lights=tuple(lights),
            detector_ids=tuple(dict.fromkeys(lane.detector_id for lane in lanes)),
            p_max=max(multi) if multi else None,
        )

    def state(
        self, light: LightView, lanes: Sequence[LaneReading], green: GreenState
    ) -> np.ndarray:
        """State vector of a light at a grid point, given the readings of every lane row."""
        if self.p_max is None:
            raise ValueError("the map has no light with two green phases")
        phases = [
            PhaseReading(
                incoming=[lanes[i] for i in light.incoming[k]],
                outgoing_occupancy_pct=[lanes[i].occupancy_pct for i in light.outgoing[k]],
            )
            for k in range(len(light.green))
        ]
        return encode(phases, green.phase_index, green.green_elapsed, self.p_max)


class LaneObsLog:
    """lane_obs rows of one run, kept as columns."""

    def __init__(self, run_id: str, view: MapView) -> None:
        self.run_id = run_id
        self.view = view
        self._times: list[int] = []
        self._columns: dict[str, list] = {
            name: [] for name in ("jam", "ratio", "occupancy", "speed", "count")
        }

    def add(self, sim_time: int, readings: Mapping[str, DetectorReading]) -> list[LaneReading]:
        """Log every lane row at sim_time and return their readings for the state vectors."""
        self._times.append(sim_time)
        out = []
        c = self._columns
        for lane in self.view.lanes:
            r = readings[lane.detector_id]
            c["jam"].append(r.jam_length_m)
            c["ratio"].append(queue_ratio(r.jam_length_m, lane.detector_len_m))
            c["occupancy"].append(r.occupancy_pct)
            c["speed"].append(r.mean_speed_mps)
            c["count"].append(r.vehicle_count)
            out.append(
                LaneReading(
                    jam_length_m=r.jam_length_m,
                    detector_len_m=lane.detector_len_m,
                    occupancy_pct=r.occupancy_pct,
                    mean_speed_mps=r.mean_speed_mps,
                    speed_limit_mps=lane.speed_limit_mps,
                )
            )
        return out

    def last_rows(self) -> list[dict]:
        """The rows of the last grid point, as table() writes them (Live events, D-047)."""
        if not self._times:
            return []
        start = (len(self._times) - 1) * len(self.view.lanes)
        c = self._columns
        return [
            {"run_id": self.run_id, "sim_time": self._times[-1], "lane_id": lane.lane_id,
             "tls_id": lane.tls_id, "jam_length_m": c["jam"][start + i],
             "detector_len_m": lane.detector_len_m, "queue_ratio": c["ratio"][start + i],
             "occupancy": c["occupancy"][start + i], "mean_speed": c["speed"][start + i],
             "vehicle_count": c["count"][start + i]}
            for i, lane in enumerate(self.view.lanes)
        ]  # fmt: skip

    def table(self) -> pa.Table:
        n_lanes, n_times = len(self.view.lanes), len(self._times)
        c = self._columns
        columns = {
            "run_id": pa.array([self.run_id] * (n_lanes * n_times)),
            "sim_time": np.repeat(np.asarray(self._times, dtype=np.int32), n_lanes),
            "lane_id": [lane.lane_id for lane in self.view.lanes] * n_times,
            "tls_id": [lane.tls_id for lane in self.view.lanes] * n_times,
            "jam_length_m": c["jam"],
            "detector_len_m": [lane.detector_len_m for lane in self.view.lanes] * n_times,
            "queue_ratio": c["ratio"],
            "occupancy": c["occupancy"],
            "mean_speed": c["speed"],
            "vehicle_count": c["count"],
        }
        schema = SCHEMAS["lane_obs"]
        return pa.Table.from_arrays(
            [pa.array(columns[f.name], type=f.type) for f in schema], schema=schema
        )
