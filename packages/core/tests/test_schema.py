from datetime import UTC, datetime
from typing import Any

import pyarrow as pa
import pytest

from intellilight_core.schema import (
    BRONZE_TABLES,
    EVENT_FIELDS,
    EVENT_SCHEMAS,
    EVENT_TOPICS,
    SCHEMAS,
    STATIC_TABLES,
    SchemaError,
    describe_events,
    validate,
    validate_event,
)

T0 = datetime(2026, 10, 13, 8, 0, tzinfo=UTC)
# p_max = 2: 5 features x 2 phases + 3 globals
OBS_A = [1.0, 0.45, 0.3, 0.8, 0.1, 1.0, 0.2, 0.1, 1.0, 0.0, 0.2, 1.0, 1.0]

VALID_ROWS: dict[str, list[dict[str, Any]]] = {
    "signal_decision": [
        {  # decision point: the model proposed NEXT and it was applied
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
            "forced_reason": None,
            "applied_sim_time": None,
            "model_version": "v1",
        },
        {  # native rows are labelled from the phase change; forced before min green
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
            "forced_reason": "min_green",
            "applied_sim_time": None,
            "model_version": None,
        },
        {  # forced point of a random run: policy not asked, KEEP applied
            "run_id": "g1-collect-000",
            "sim_time": 605,
            "tls_id": "B",
            "mode": "random",
            "obs": OBS_A,
            "action_requested": None,
            "action_applied": 0,
            "prob": 1.0,
            "rejected_reason": None,
            "phase_index": 0,
            "green_elapsed": 5,
            "forced_reason": "min_green",
            "applied_sim_time": None,
            "model_version": None,
        },
        {  # forced point at max green of a model run: NEXT applied, model_version kept
            "run_id": "g1-collect-000",
            "sim_time": 720,
            "tls_id": "C",
            "mode": "model",
            "obs": OBS_A,
            "action_requested": None,
            "action_applied": 1,
            "prob": 1.0,
            "rejected_reason": None,
            "phase_index": 0,
            "green_elapsed": 116,
            "forced_reason": "max_green",
            "applied_sim_time": None,
            "model_version": "v1",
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
            "depart_delay": 0.0,
            "finished": True,
        },
        {  # still in the network when the run stopped (D-018)
            "run_id": "g1-collect-000",
            "veh_id": "p7",
            "vtype": "passenger",
            "depart": 4400.0,
            "arrival": None,
            "duration": 900.0,
            "waiting_time": 300.0,
            "time_loss": 420.0,
            "route_length": 800.0,
            "depart_delay": 12.0,
            "finished": False,
        },
        {  # never inserted into the network
            "run_id": "g1-collect-000",
            "veh_id": "b3",
            "vtype": "bus",
            "depart": None,
            "arrival": None,
            "duration": 0.0,
            "waiting_time": 0.0,
            "time_loss": 0.0,
            "route_length": 0.0,
            "depart_delay": 250.0,
            "finished": False,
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
            "cooldown_s": 420,
            "n_inserted": 5200,
            "n_pending_insert": 3,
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
            "detector_lanes": ["e0_0", "e1_0"],
        },
        {
            "lane_id": "e3_0",
            "tls_id": "A",
            "role": "out",
            "phases": [0, 1],
            "length_m": 60.0,
            "detector_len_m": 60.0,
            "detector_id": "e2_out_e3_0",
            "detector_lanes": ["e3_0"],
        },
    ],
}


LIVE_DECISION: dict[str, Any] = dict(
    VALID_ROWS["signal_decision"][0],
    run_id="g1-live-000",
    prob=0.05,
    applied_sim_time=600.4,
)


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
        ("signal_decision", {"forced_reason": "too_soon"}),
        ("signal_decision", {"forced_reason": "min_green"}),
        ("signal_decision", {"green_elapsed": 9}),
        ("signal_decision", {"green_elapsed": 116}),
        ("signal_decision", {"model_version": None}),
        ("signal_decision", {"mode": "fallback", "action_requested": None, "prob": 1.0}),
        ("signal_decision", {"applied_sim_time": 600.0}),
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
        ("run_meta", {"cooldown_s": -1}),
        ("run_meta", {"cooldown_s": 901}),
        ("run_meta", {"n_inserted": -1}),
        ("run_meta", {"n_pending_insert": -1}),
        ("trip", {"depart_delay": -1.0}),
        ("trip", {"finished": False}),
        ("trip", {"depart": None}),
        ("dim_lane", {"role": "side"}),
        ("dim_lane", {"detector_lanes": []}),
        ("dim_lane", {"detector_lanes": ["e0_0"]}),
        ("dim_lane", {"detector_len_m": 150.5}),
        ("dim_tls", {"n_green_phases": 0}),
    ],
)
def test_domain_violations(name: str, overrides: dict[str, Any]) -> None:
    with pytest.raises(SchemaError):
        validate(name, make(name, **overrides))


@pytest.mark.parametrize(
    "overrides",
    [
        {"action_requested": 1},  # forced points do not ask the policy
        {"prob": 0.3},  # forced points have a single action
        {"action_applied": 1},  # min green forces KEEP in a random run
    ],
)
def test_forced_point_violations(overrides: dict[str, Any]) -> None:
    rows = [dict(VALID_ROWS["signal_decision"][2], **overrides)]
    with pytest.raises(SchemaError):
        validate("signal_decision", pa.Table.from_pylist(rows, schema=SCHEMAS["signal_decision"]))


def test_max_green_forces_next() -> None:
    rows = [dict(VALID_ROWS["signal_decision"][3], action_applied=0)]
    with pytest.raises(SchemaError):
        validate("signal_decision", pa.Table.from_pylist(rows, schema=SCHEMAS["signal_decision"]))


@pytest.mark.parametrize("mode", ["native", "override"])
def test_native_may_change_phase_before_min_green(mode: str) -> None:
    # Labelling of these steps is still open (architecture: Quyết định còn mở); keep them valid
    rows = [dict(VALID_ROWS["signal_decision"][1], mode=mode, action_applied=1)]
    validate("signal_decision", pa.Table.from_pylist(rows, schema=SCHEMAS["signal_decision"]))


@pytest.mark.parametrize("mode", ["native", "fallback", "override"])
def test_modes_without_a_policy_have_prob_one(mode: str) -> None:
    row = dict(VALID_ROWS["signal_decision"][1], mode=mode, prob=0.5)
    with pytest.raises(SchemaError):
        validate("signal_decision", pa.Table.from_pylist([row], schema=SCHEMAS["signal_decision"]))


def test_live_rows_record_when_the_action_was_applied() -> None:
    fallback = dict(
        LIVE_DECISION, mode="fallback", action_requested=None, prob=1.0, model_version=None
    )
    rows = [LIVE_DECISION, fallback]
    validate("signal_decision", pa.Table.from_pylist(rows, schema=SCHEMAS["signal_decision"]))


def test_action_cannot_be_applied_before_the_decision() -> None:
    rows = [dict(LIVE_DECISION, applied_sim_time=599.5)]
    with pytest.raises(SchemaError):
        validate("signal_decision", pa.Table.from_pylist(rows, schema=SCHEMAS["signal_decision"]))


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


def event(topic: str, **overrides: Any) -> pa.Table:
    rows = [dict(row, event_time=row["sim_time"], replayed=False) for row in VALID_ROWS[topic]]
    rows[0].update(overrides)
    return pa.Table.from_pylist(rows, schema=EVENT_SCHEMAS[topic])


def test_event_schemas_extend_bronze() -> None:
    # D-033: event = bronze row + event_time (= sim_time) + replayed
    assert EVENT_TOPICS == ("lane_obs", "probe", "signal_decision")
    assert [f.name for f in EVENT_FIELDS] == ["event_time", "replayed"]
    for topic in EVENT_TOPICS:
        schema = EVENT_SCHEMAS[topic]
        assert schema.names == SCHEMAS[topic].names + ["event_time", "replayed"]
        assert schema.field("event_time").type == SCHEMAS[topic].field("sim_time").type
        assert schema.field("replayed").type == pa.bool_()
    assert set(describe_events()) == set(EVENT_TOPICS)


@pytest.mark.parametrize("topic", EVENT_TOPICS)
def test_valid_events_pass(topic: str) -> None:
    validate_event(topic, event(topic))
    validate_event(topic, EVENT_SCHEMAS[topic].empty_table())


def test_replayed_events_carry_a_region_prefix_and_stay_valid() -> None:
    validate_event("lane_obs", event("lane_obs", tls_id="r0-A", lane_id="r0-e1_0", replayed=True))


@pytest.mark.parametrize(
    ("topic", "overrides"),
    [
        ("lane_obs", {"event_time": 600}),
        ("lane_obs", {"queue_ratio": 1.5}),
        ("signal_decision", {"forced_reason": "min_green"}),
        ("probe", {"replayed": None}),
    ],
)
def test_event_violations(topic: str, overrides: dict[str, Any]) -> None:
    with pytest.raises(SchemaError):
        validate_event(topic, event(topic, **overrides))


def test_unknown_topic_fails() -> None:
    with pytest.raises(SchemaError):
        validate_event("trip", event("lane_obs"))


def test_event_needs_the_extra_columns() -> None:
    with pytest.raises(SchemaError, match="replayed"):
        validate_event("probe", event("probe").drop_columns(["replayed"]))
