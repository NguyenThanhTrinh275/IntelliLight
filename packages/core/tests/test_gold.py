"""gold.transitions: one lesson per decision point (architecture: Từ log đến bài học, D-015)."""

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
    assert GOLD_TABLES == ("transitions",)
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
