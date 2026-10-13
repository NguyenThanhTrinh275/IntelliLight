from datetime import UTC, datetime
from typing import Any

import pyarrow as pa
import pytest

from intellilight_core.schema import (
    BRONZE_TABLES,
    SCHEMAS,
    STATIC_TABLES,
    SchemaError,
    validate,
)

T0 = datetime(2026, 10, 13, 8, 0, tzinfo=UTC)
# p_max = 2: 5 features x 2 phases + 3 globals
OBS_A = [1.0, 0.45, 0.3, 0.8, 0.1, 1.0, 0.2, 0.1, 1.0, 0.0, 0.2, 1.0, 1.0]

VALID_ROWS: dict[str, list[dict[str, Any]]] = {
    "signal_decision": [
        {
            "run_id": "g1-collect-000",
            "sim_time": 600,
            "tls_id": "A",
            "mode": "model",
            "obs": OBS_A,
            "action_requested": 1,
            "action_applied": 1,
            "prob": 0.95,
            "rejected_reason": None,
            "phase_index": 0,
            "green_elapsed": 25,
        },
        {
            "run_id": "g1-collect-000",
            "sim_time": 605,
            "tls_id": "A",
            "mode": "native",
            "obs": OBS_A,
            "action_requested": None,
            "action_applied": 0,
            "prob": 1.0,
            "rejected_reason": None,
            "phase_index": 1,
            "green_elapsed": 1,
        },
        {
            "run_id": "g1-collect-000",
            "sim_time": 605,
            "tls_id": "B",
            "mode": "random",
            "obs": OBS_A,
            "action_requested": 1,
            "action_applied": 0,
            "prob": 0.3,
            "rejected_reason": "min_green",
            "phase_index": 0,
            "green_elapsed": 5,
        },
    ],
    "lane_obs": [
        {
            "run_id": "g1-collect-000",
            "sim_time": 605,
            "lane_id": "e1_0",
            "tls_id": "A",
            "jam_length_m": 37.5,
            "detector_len_m": 150.0,
            "queue_ratio": 0.25,
            "occupancy": 42.0,
            "mean_speed": 3.2,
            "vehicle_count": 9,
        },
        {
            "run_id": "g1-collect-000",
            "sim_time": 605,
            "lane_id": "e2_0",
            "tls_id": "A",
            "jam_length_m": 0.0,
            "detector_len_m": 80.0,
            "queue_ratio": 0.0,
            "occupancy": 0.0,
            "mean_speed": None,
            "vehicle_count": 0,
        },
    ],
    "probe": [
        {
            "run_id": "g1-collect-000",
            "sim_time": 601,
            "veh_id": "m12",
            "vtype": "motorcycle",
            "edge_id": "e1",
            "lane_id": "e1_0",
            "pos": 12.5,
            "speed": 4.1,
            "x": 100.0,
            "y": 200.0,
        },
    ],
    "trip": [
        {
            "run_id": "g1-collect-000",
            "veh_id": "m12",
            "vtype": "motorcycle",
            "depart": 950.0,
            "arrival": 1130.0,
            "duration": 180.0,
            "waiting_time": 40.0,
            "time_loss": 55.0,
            "route_length": 1200.0,
        },
    ],
    "run_meta": [
        {
            "run_id": "g1-collect-000",
            "generation": 1,
            "stage": "collect",
            "policy": "model",
            "model_version": "v0",
            "scenario_id": "dbp-high-hcm-r101",
            "demand": "high",
            "mix": "hcm",
            "route_seed": 101,
            "sumo_seed": 17,
            "epsilon": 0.3,
            "warmup_s": 900,
            "duration_s": 3600,
            "n_teleports": 2,
            "sim_speed": 45.0,
            "pod": None,
            "started_at": T0,
            "finished_at": T0,
        },
    ],
    "dim_tls": [
        {"tls_id": "A", "x": 10.0, "y": 20.0, "n_green_phases": 2, "native_type": "actuated"},
        {"tls_id": "S", "x": 30.0, "y": 40.0, "n_green_phases": 1, "native_type": "actuated"},
    ],
    "dim_lane": [
        {
            "lane_id": "e1_0",
            "tls_id": "A",
            "role": "in",
            "phases": [0],
            "length_m": 210.0,
            "detector_len_m": 150.0,
            "detector_id": "e2_in_e1_0",
        },
        {
            "lane_id": "e3_0",
            "tls_id": "A",
            "role": "out",
            "phases": [0, 1],
            "length_m": 60.0,
            "detector_len_m": 60.0,
            "detector_id": "e2_out_e3_0",
        },
    ],
}


def make(name: str, **overrides: Any) -> pa.Table:
    rows = [dict(row) for row in VALID_ROWS[name]]
    rows[0].update(overrides)
    return pa.Table.from_pylist(rows, schema=SCHEMAS[name])


def test_table_inventory() -> None:
    assert BRONZE_TABLES == ("signal_decision", "lane_obs", "probe", "trip", "run_meta")
    assert STATIC_TABLES == ("dim_tls", "dim_lane")
    assert set(SCHEMAS) == set(BRONZE_TABLES) | set(STATIC_TABLES)


@pytest.mark.parametrize("name", sorted(VALID_ROWS))
def test_valid_tables_pass(name: str) -> None:
    validate(name, make(name))


@pytest.mark.parametrize("name", sorted(VALID_ROWS))
def test_empty_tables_pass(name: str) -> None:
    validate(name, SCHEMAS[name].empty_table())


def test_units_are_recorded() -> None:
    lane_obs = SCHEMAS["lane_obs"]
    assert lane_obs.field("occupancy").metadata == {b"unit": b"percent"}
    assert lane_obs.field("mean_speed").metadata == {b"unit": b"m/s"}
    assert SCHEMAS["signal_decision"].field("sim_time").metadata == {b"unit": b"s"}


@pytest.mark.parametrize(
    ("name", "overrides"),
    [
        ("signal_decision", {"sim_time": 602}),
        ("signal_decision", {"sim_time": -5}),
        ("signal_decision", {"action_applied": 2}),
        ("signal_decision", {"action_requested": 3}),
        ("signal_decision", {"action_requested": None}),
        ("signal_decision", {"mode": "teleport"}),
        ("signal_decision", {"prob": 0.0}),
        ("signal_decision", {"prob": 1.5}),
        ("signal_decision", {"rejected_reason": "too_soon"}),
        ("signal_decision", {"phase_index": -1}),
        ("signal_decision", {"green_elapsed": -1}),
        ("signal_decision", {"obs": [1.0, 0.5]}),
        ("signal_decision", {"obs": OBS_A + [0.0] * 5}),
        ("signal_decision", {"obs": [float("nan")] + OBS_A[1:]}),
        ("signal_decision", {"obs": [None] + OBS_A[1:]}),
        ("lane_obs", {"sim_time": 603}),
        ("lane_obs", {"queue_ratio": 1.2}),
        ("lane_obs", {"queue_ratio": -0.1}),
        ("lane_obs", {"detector_len_m": 0.0}),
        ("lane_obs", {"occupancy": 101.0}),
        ("lane_obs", {"mean_speed": -1.0}),
        ("lane_obs", {"vehicle_count": -1}),
        ("run_meta", {"stage": "train"}),
        ("run_meta", {"demand": "peak"}),
        ("run_meta", {"policy": "dqn"}),
        ("run_meta", {"epsilon": 1.5}),
        ("dim_lane", {"role": "side"}),
        ("dim_tls", {"n_green_phases": 0}),
    ],
)
def test_domain_violations(name: str, overrides: dict[str, Any]) -> None:
    with pytest.raises(SchemaError):
        validate(name, make(name, **overrides))


def test_native_row_must_not_have_requested_action() -> None:
    rows = [dict(VALID_ROWS["signal_decision"][1], action_requested=0)]
    table = pa.Table.from_pylist(rows, schema=SCHEMAS["signal_decision"])
    with pytest.raises(SchemaError):
        validate("signal_decision", table)


def test_missing_column_fails() -> None:
    table = make("lane_obs").drop_columns(["queue_ratio"])
    with pytest.raises(SchemaError, match="queue_ratio"):
        validate("lane_obs", table)


def test_wrong_type_fails() -> None:
    table = make("lane_obs")
    index = table.schema.get_field_index("sim_time")
    table = table.set_column(index, "sim_time", table["sim_time"].cast(pa.float64()))
    with pytest.raises(SchemaError, match="sim_time"):
        validate("lane_obs", table)


def test_unknown_table_fails() -> None:
    with pytest.raises(SchemaError):
        validate("transitions", make("lane_obs"))
