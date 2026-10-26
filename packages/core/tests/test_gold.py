"""Gold tables: transitions, one lesson per decision point (architecture: Từ log đến bài học,
D-015), and the exam tables of Spark analytics (architecture: Đánh giá và thăng cấp, D-041)."""

from typing import Any
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from intellilight_core.contracts.__main__ import generated
from intellilight_core.schema import GOLD_SCHEMAS, GOLD_TABLES, SchemaError, describe_gold, validate
from intellilight_core.storage import LakeLayout, join, read_parquet, write_bytes

# p_max = 2: 5 features x 2 phases + 3 globals
OBS_600 = [1.0, 0.45, 0.3, 0.8, 0.1, 1.0, 0.2, 0.1, 1.0, 0.0, 0.2, 1.0, 1.0]
OBS_615 = [1.0, 0.15, 0.2, 0.9, 0.1, 1.0, 0.3, 0.2, 0.7, 0.1, 0.09, 1.0, 1.0]


def lesson(**overrides: Any) -> dict[str, Any]:
    """The architecture example: NEXT at 600, next decision at 615, R = -0.678 (D-015)."""
    row = {
        "run_id": "g0-collect-001",
        "tls_id": "A",
        "sim_time": 600,
        "obs": OBS_600,
        "action_applied": 1,
        "reward": -0.6779666666666667,
        "next_state": OBS_615,
        "dt": 15,
        "n_steps": 3,
        "mode": "random",
        "prob": 0.5,
        "source": "sim",
    }
    return {**row, **overrides}


def table(*rows: dict[str, Any]) -> pa.Table:
    return pa.Table.from_pylist(list(rows), schema=GOLD_SCHEMAS["transitions"])


def test_transitions_is_the_gold_table() -> None:
    assert GOLD_TABLES[0] == "transitions"
    names = GOLD_SCHEMAS["transitions"].names
    assert names == ["run_id", "tls_id", "sim_time", "obs", "action_applied", "reward",
                     "next_state", "dt", "n_steps", "mode", "prob", "source"]  # fmt: skip


def test_architecture_example_is_valid() -> None:
    validate("transitions", table(lesson(), lesson(sim_time=615, action_applied=0, reward=-0.23,
                                                   dt=5, n_steps=1)))  # fmt: skip


@pytest.mark.parametrize(
    ("overrides", "rule"),
    [
        ({"dt": 12, "n_steps": 2}, "dt"),
        ({"dt": 15, "n_steps": 2}, "n_steps"),
        ({"dt": 0, "n_steps": 0}, "dt"),
        ({"sim_time": 602}, "grid"),
        ({"action_applied": 2}, "action_applied"),
        ({"prob": 0.0}, "prob"),
        ({"source": "replay"}, "source"),
        ({"mode": "teacher"}, "mode"),
        ({"reward": 0.1}, "reward"),
        ({"reward": -3.0}, "reward"),  # below -(1 + 0.9 + 0.81) for k = 3
        ({"next_state": OBS_615[:-1]}, "next_state"),
        ({"obs": [float("nan")] * 13}, "finite"),
    ],
)
def test_broken_lessons_are_rejected(overrides: dict[str, Any], rule: str) -> None:
    with pytest.raises(SchemaError, match=rule):
        validate("transitions", table(lesson(**overrides)))


def test_reward_bound_follows_n_steps() -> None:
    # every grid point scores in [-1, 0], so k steps score at least -(1 - g^k) / (1 - g)
    validate("transitions", table(lesson(reward=-2.71, dt=15, n_steps=3)))
    validate("transitions", table(lesson(reward=-1.0, dt=5, n_steps=1)))


def test_read_parquet_conforms_spark_output() -> None:
    # Spark writes nullable columns and lists whose item is called "element"
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    out = lake.gold_dir("transitions", 0)
    spark_like = pa.schema(
        [
            pa.field(f.name, pa.list_(pa.field("element", f.type.value_type)), nullable=True)
            if pa.types.is_list(f.type)
            else pa.field(f.name, f.type, nullable=True)
            for f in GOLD_SCHEMAS["transitions"]
        ]
    )
    import io

    buffer = io.BytesIO()
    pq.write_table(pa.Table.from_pylist([lesson()], schema=spark_like), buffer)
    write_bytes(join(out, "part-00000-1a2b-c000.snappy.parquet"), buffer.getvalue())
    got = read_parquet("transitions", out)
    assert got.schema.equals(GOLD_SCHEMAS["transitions"])
    validate("transitions", got)


def test_gold_schema_is_a_golden_file() -> None:
    assert generated()["gold_schema.json"] == describe_gold()
    assert [c["name"] for c in describe_gold()["transitions"]][-1] == "source"


# --- exam tables (D-041) ------------------------------------------------------------------------


def kpi(**overrides: Any) -> dict[str, Any]:
    row = {
        "run_id": "g1-eval-000", "role": "candidate", "policy": "model", "model_version": "v1",
        "scenario_id": "dbp-low-hcm-r1001", "demand": "low", "sumo_seed": 1001,
        "n_vehicles": 1800, "mean_travel_time_s": 210.0, "p95_travel_time_s": 480.0,
        "mean_wait_s": 35.0, "mean_time_loss_s": 80.0, "arrival_rate": 0.99, "n_teleports": 0,
        "mean_queue_ratio": 0.12, "rejected_share": 0.0, "discounted_return": -1.4,
    }  # fmt: skip
    return {**row, **overrides}


def compare(**overrides: Any) -> dict[str, Any]:
    row = {"policy": "candidate", "baseline": "native", "demand": "all", "n_pairs": 24,
           "mean_d": -0.1, "ci_low": -0.15, "ci_high": -0.05, "pct_change": -0.0952}  # fmt: skip
    return {**row, **overrides}


def decision(**overrides: Any) -> dict[str, Any]:
    row = {
        "generation": 1, "candidate_version": "v1", "current_version": None,
        "wait_ci_high": -0.05, "wait_ok": True, "arrival_drop_pp": 0.3, "arrival_ok": True,
        "teleports_candidate": 3, "teleports_current": 0, "teleport_limit": 5.0,
        "teleport_ok": True, "n_bad_cells": 1, "node_ok": True, "promoted": True,
    }  # fmt: skip
    return {**row, **overrides}


def summary(**overrides: Any) -> dict[str, Any]:
    row = {"generation": 1, "candidate_version": "v1", "previous_version": None,
           "promoted": True, "current_version": "v1", "vs_native_mean_d": -0.1,
           "vs_native_ci_low": -0.15, "vs_native_ci_high": -0.05,
           "vs_native_pct_change": -0.0952}  # fmt: skip
    return {**row, **overrides}


def gold(name: str, *rows: dict[str, Any]) -> pa.Table:
    return pa.Table.from_pylist(list(rows), schema=GOLD_SCHEMAS[name])


def test_exam_tables_are_gold_tables() -> None:
    assert GOLD_TABLES == ("transitions", "run_kpi", "policy_compare", "node_delay",
                           "promotion_decision", "generation_summary", "tls_hotspot",
                           "ope_compare")  # fmt: skip


def test_valid_exam_rows() -> None:
    native = kpi(run_id="g1-eval-024", role="native", policy="native", model_version=None)
    validate("run_kpi", gold("run_kpi", kpi(), native))
    validate("policy_compare", gold("policy_compare", compare(), compare(demand="high")))
    cell = {"role": "native", "tls_id": "A", "in_edge_id": "e1", "n_vehicles": 250,
            "median_delay_s": 12.0, "mean_delay_s": 15.5}  # fmt: skip
    validate("node_delay", gold("node_delay", cell))
    validate("promotion_decision", gold("promotion_decision", decision()))
    validate("promotion_decision", gold("promotion_decision", decision(
        teleports_candidate=9, teleport_ok=False, promoted=False)))  # fmt: skip
    validate("generation_summary", gold("generation_summary", summary()))
    validate("generation_summary", gold("generation_summary", summary(
        promoted=False, current_version=None, vs_native_mean_d=None, vs_native_ci_low=None,
        vs_native_ci_high=None, vs_native_pct_change=None)))  # fmt: skip


@pytest.mark.parametrize(
    ("name", "row", "rule"),
    [
        ("run_kpi", kpi(role="teacher"), "role"),
        ("run_kpi", kpi(role="native"), "native"),  # a model run is never the native role
        ("run_kpi", kpi(model_version=None), "model_version"),
        ("run_kpi", kpi(arrival_rate=1.2), "arrival_rate"),
        ("run_kpi", kpi(mean_queue_ratio=-0.1), "mean_queue_ratio"),
        ("run_kpi", kpi(rejected_share=2.0), "rejected_share"),
        ("run_kpi", kpi(discounted_return=0.5), "discounted_return"),
        ("run_kpi", kpi(discounted_return=-11.0), "discounted_return"),  # below -1 / (1 - 0.9)
        ("run_kpi", kpi(run_id="g1-collect-000"), "eval"),
        ("run_kpi", kpi(mean_wait_s=-1.0), "mean_wait_s"),
        ("policy_compare", compare(baseline="candidate"), "baseline"),
        ("policy_compare", compare(policy="current", baseline="current"), "itself"),
        ("policy_compare", compare(demand="shifted"), "demand"),
        ("policy_compare", compare(ci_low=0.1), "ci_low"),
        ("policy_compare", compare(n_pairs=0), "n_pairs"),
        ("promotion_decision", decision(wait_ok=False), "promoted"),
        ("promotion_decision", decision(candidate_version="v2"), "candidate_version"),
        ("generation_summary", summary(current_version="v0"), "current_version"),
    ],
)
def test_broken_exam_rows_are_rejected(name: str, row: dict[str, Any], rule: str) -> None:
    with pytest.raises(SchemaError, match=rule):
        validate(name, gold(name, row))


def test_hotspot_and_ope_rows() -> None:
    """tls_hotspot: mean incoming queue per light, 5-minute window and exam role (D-041);
    ope_compare: FQE on live logs next to the exam's discounted return (D-024, D-046)."""
    cell = {"role": "candidate", "tls_id": "A", "window_start": 900, "mean_queue_ratio": 0.4,
            "n_samples": 120}  # fmt: skip
    validate("tls_hotspot", gold("tls_hotspot", cell))
    for bad in ({"window_start": 903}, {"window_start": 4500}, {"mean_queue_ratio": 1.5},
                {"role": "explore"}):  # fmt: skip
        with pytest.raises(SchemaError):
            validate("tls_hotspot", gold("tls_hotspot", cell | bad))
    ope = {"generation": 2, "candidate_version": "v2", "fqe_value": -3.1, "fqe_lessons": 9000,
           "exam_discounted_return": -2.9, "exam_runs": 24, "gap": -0.2}  # fmt: skip
    validate("ope_compare", gold("ope_compare", ope))
    no_live = ope | {"fqe_value": None, "fqe_lessons": 0, "gap": None}
    validate("ope_compare", gold("ope_compare", no_live))
    with pytest.raises(SchemaError):
        validate("ope_compare", gold("ope_compare", ope | {"gap": 0.5}))
