"""SUMO's own outputs to the probe and trip tables (architecture: Dữ liệu từng xe, D-018).

probe comes from --fcd-output written as CSV (SUMO 1.27.1 supports CSV; its Parquet output
crashes), recorded from warmup_s on. trip comes from --tripinfo-output, read as XML because
unfinished vehicles carry extra attributes that a column-based file cannot hold. SUMO writes -1
for an unknown depart or arrival; the worker writes null (D-012, D-018).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from pyarrow import csv

from intellilight_core.schema import SCHEMAS

FCD_ATTRIBUTES = ("x", "y", "speed", "pos", "lane", "type")
_FCD_COLUMNS = {
    "timestep_time": pa.float64(),
    "vehicle_id": pa.string(),
    "vehicle_x": pa.float64(),
    "vehicle_y": pa.float64(),
    "vehicle_type": pa.string(),
    "vehicle_speed": pa.float32(),
    "vehicle_pos": pa.float32(),
    "vehicle_lane": pa.string(),
}


@dataclass(frozen=True)
class RunStats:
    """From --statistic-output, written when the simulation closes."""

    n_loaded: int
    n_inserted: int
    n_running: int  # still in the network when the run stopped
    n_pending_insert: int  # generated but never inserted (D-018)
    n_teleports: int  # whole run, drain phase included


def read_stats(path: Path) -> RunStats:
    root = ET.parse(path).getroot()
    vehicles = root.find("vehicles").attrib
    return RunStats(
        n_loaded=int(vehicles["loaded"]),
        n_inserted=int(vehicles["inserted"]),
        n_running=int(vehicles["running"]),
        n_pending_insert=int(vehicles["waiting"]),
        n_teleports=int(root.find("teleports").attrib["total"]),
    )


def _time_or_null(value: str) -> float | None:
    time = float(value)
    return None if time < 0 else time


def read_trips(path: Path, run_id: str) -> pa.Table:
    rows = []
    for _, element in ET.iterparse(path):
        if element.tag != "tripinfo":
            continue
        a = element.attrib
        arrival = _time_or_null(a["arrival"])
        rows.append(
            {
                "run_id": run_id,
                "veh_id": a["id"],
                "vtype": a["vType"],
                "depart": _time_or_null(a["depart"]),
                "arrival": arrival,
                "duration": float(a["duration"]),
                "waiting_time": float(a["waitingTime"]),
                "time_loss": float(a["timeLoss"]),
                "route_length": float(a["routeLength"]),
                "depart_delay": float(a["departDelay"]),
                "finished": arrival is not None,
            }
        )
        element.clear()
    return pa.Table.from_pylist(rows, schema=SCHEMAS["trip"])


def read_probe(path: Path, run_id: str) -> pa.Table:
    raw = csv.read_csv(
        path,
        parse_options=csv.ParseOptions(delimiter=";"),
        convert_options=csv.ConvertOptions(
            column_types=_FCD_COLUMNS, include_columns=list(_FCD_COLUMNS)
        ),
    )
    times = raw["timestep_time"].to_numpy()
    if np.any(times != np.round(times)):
        raise ValueError("probe is recorded every second; fcd time steps must be whole seconds")
    lanes = raw["vehicle_lane"]
    columns = {
        "run_id": pa.array([run_id] * raw.num_rows, pa.string()),
        "sim_time": pa.array(times.astype(np.int32)),
        "veh_id": raw["vehicle_id"],
        "vtype": raw["vehicle_type"],
        "edge_id": pc.replace_substring_regex(lanes, r"_\d+$", ""),  # lane ids are <edge>_<index>
        "lane_id": lanes,
        "pos": raw["vehicle_pos"],
        "speed": raw["vehicle_speed"],
        "x": raw["vehicle_x"],
        "y": raw["vehicle_y"],
    }
    schema = SCHEMAS["probe"]
    return pa.Table.from_arrays([columns[f.name] for f in schema], schema=schema)
