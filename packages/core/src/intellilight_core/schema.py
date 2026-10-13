"""Bronze and static table schemas (architecture: Dữ liệu, D-012, D-013).

Changing a schema is a contract change: update this module, run `make contracts`, and say so in
the PR description (invariant 3).
"""

from __future__ import annotations

from collections.abc import Callable

import pyarrow as pa
import pyarrow.compute as pc

from .config import CONFIG
from .features import FEATURE_ORDER, GLOBAL_FEATURES
from .ids import Demand, Mode, Stage

REJECTED_REASONS: tuple[str, ...] = ("min_green", "max_green")
LANE_ROLES: tuple[str, ...] = ("in", "out")
POLICIES: tuple[str, ...] = ("model", "native", "random")
# Modes in which a policy proposed an action; other modes log action_requested = null (D-013)
REQUESTING_MODES: tuple[str, ...] = (Mode.MODEL.value, Mode.RANDOM.value)


class SchemaError(ValueError):
    pass


def _f(name: str, type_: pa.DataType, nullable: bool = False, unit: str | None = None) -> pa.Field:
    return pa.field(name, type_, nullable=nullable, metadata={"unit": unit} if unit else None)


_UTC_MS = pa.timestamp("ms", tz="UTC")

SCHEMAS: dict[str, pa.Schema] = {
    "signal_decision": pa.schema(
        [
            _f("run_id", pa.string()),
            _f("sim_time", pa.int32(), unit="s"),
            _f("tls_id", pa.string()),
            _f("mode", pa.string()),
            _f("obs", pa.list_(pa.float32())),
            _f("action_requested", pa.int8(), nullable=True),
            _f("action_applied", pa.int8()),
            _f("prob", pa.float32()),
            _f("rejected_reason", pa.string(), nullable=True),
            _f("phase_index", pa.int16()),
            _f("green_elapsed", pa.int32(), unit="s"),
        ]
    ),
    "lane_obs": pa.schema(
        [
            _f("run_id", pa.string()),
            _f("sim_time", pa.int32(), unit="s"),
            _f("lane_id", pa.string()),
            _f("tls_id", pa.string()),
            _f("jam_length_m", pa.float32(), unit="m"),
            _f("detector_len_m", pa.float32(), unit="m"),
            _f("queue_ratio", pa.float32()),
            _f("occupancy", pa.float32(), unit="percent"),
            _f("mean_speed", pa.float32(), nullable=True, unit="m/s"),
            _f("vehicle_count", pa.int32()),
        ]
    ),
    "probe": pa.schema(
        [
            _f("run_id", pa.string()),
            _f("sim_time", pa.int32(), unit="s"),
            _f("veh_id", pa.string()),
            _f("vtype", pa.string()),
            _f("edge_id", pa.string()),
            _f("lane_id", pa.string()),
            _f("pos", pa.float32(), unit="m"),
            _f("speed", pa.float32(), unit="m/s"),
            _f("x", pa.float64(), unit="m"),
            _f("y", pa.float64(), unit="m"),
        ]
    ),
    "trip": pa.schema(
        [
            _f("run_id", pa.string()),
            _f("veh_id", pa.string()),
            _f("vtype", pa.string()),
            _f("depart", pa.float64(), unit="s"),
            _f("arrival", pa.float64(), unit="s"),
            _f("duration", pa.float64(), unit="s"),
            _f("waiting_time", pa.float64(), unit="s"),
            _f("time_loss", pa.float64(), unit="s"),
            _f("route_length", pa.float64(), unit="m"),
        ]
    ),
    "run_meta": pa.schema(
        [
            _f("run_id", pa.string()),
            _f("generation", pa.int32()),
            _f("stage", pa.string()),
            _f("policy", pa.string()),
            _f("model_version", pa.string(), nullable=True),
            _f("scenario_id", pa.string()),
            _f("demand", pa.string()),
            _f("mix", pa.string()),
            _f("route_seed", pa.int32()),
            _f("sumo_seed", pa.int32()),
            _f("epsilon", pa.float32()),
            _f("warmup_s", pa.int32(), unit="s"),
            _f("duration_s", pa.int32(), unit="s"),
            _f("n_teleports", pa.int32()),
            _f("sim_speed", pa.float32(), unit="sim_s/wall_s"),
            _f("pod", pa.string(), nullable=True),
            _f("started_at", _UTC_MS),
            _f("finished_at", _UTC_MS),
        ]
    ),
    "dim_tls": pa.schema(
        [
            _f("tls_id", pa.string()),
            _f("x", pa.float64(), unit="m"),
            _f("y", pa.float64(), unit="m"),
            _f("n_green_phases", pa.int8()),
            _f("native_type", pa.string()),
        ]
    ),
    "dim_lane": pa.schema(
        [
            _f("lane_id", pa.string()),
            _f("tls_id", pa.string()),
            _f("role", pa.string()),
            _f("phases", pa.list_(pa.int16())),
            _f("length_m", pa.float32(), unit="m"),
            _f("detector_len_m", pa.float32(), unit="m"),
            _f("detector_id", pa.string()),
        ]
    ),
}

BRONZE_TABLES: tuple[str, ...] = ("signal_decision", "lane_obs", "probe", "trip", "run_meta")
STATIC_TABLES: tuple[str, ...] = ("dim_tls", "dim_lane")


def _require(table_name: str, rule: str, ok: pa.Array | pa.ChunkedArray) -> None:
    """Fail when any non-null element of `ok` is false."""
    if pc.any(pc.invert(ok)).as_py() is True:
        raise SchemaError(f"{table_name}: rule violated: {rule}")


def _on_grid(col: pa.ChunkedArray) -> pa.Array:
    times = col.to_numpy()
    return pa.array((times >= 0) & (times % CONFIG.decision_period_s == 0))


def _in(col: pa.ChunkedArray, values: tuple | list) -> pa.ChunkedArray:
    """True where the value is in `values`; nulls pass (non-null columns are checked earlier)."""
    found = pc.is_in(col, value_set=pa.array(list(values), type=col.type))
    return pc.or_(pc.is_null(col), found)


def _between(col: pa.ChunkedArray, low: float, high: float) -> pa.ChunkedArray:
    return pc.and_(pc.greater_equal(col, low), pc.less_equal(col, high))


def _check_signal_decision(t: pa.Table) -> None:
    name = "signal_decision"
    _require(name, f"sim_time on the {CONFIG.decision_period_s} s grid", _on_grid(t["sim_time"]))
    _require(name, "mode is a known Mode", _in(t["mode"], [m.value for m in Mode]))
    _require(name, "action_applied in {0, 1}", _in(t["action_applied"], [0, 1]))
    _require(name, "action_requested in {0, 1}", _in(t["action_requested"], [0, 1]))
    requesting = _in(t["mode"], REQUESTING_MODES)
    _require(
        name,
        "action_requested set exactly when mode is model or random",
        pc.equal(requesting, pc.is_valid(t["action_requested"])),
    )
    _require(name, "prob in (0, 1]", pc.and_(pc.greater(t["prob"], 0), pc.less_equal(t["prob"], 1)))
    _require(
        name, f"rejected_reason in {REJECTED_REASONS}", _in(t["rejected_reason"], REJECTED_REASONS)
    )
    _require(name, "phase_index >= 0", pc.greater_equal(t["phase_index"], 0))
    _require(name, "green_elapsed >= 0", pc.greater_equal(t["green_elapsed"], 0))
    values = pc.list_flatten(t["obs"])
    if values.null_count:
        raise SchemaError(f"{name}: rule violated: obs must not contain nulls")
    _require(name, "obs values are finite", pc.is_finite(values))
    if t.num_rows:
        lengths = pc.unique(pc.list_value_length(t["obs"])).to_pylist()
        width = len(FEATURE_ORDER)
        extra = len(GLOBAL_FEATURES)
        if len(lengths) != 1 or (lengths[0] - extra) % width or (lengths[0] - extra) // width < 2:
            raise SchemaError(
                f"{name}: rule violated: obs length must be {width} * p_max + {extra} with "
                f"p_max >= 2, identical for all rows; got {lengths}"
            )


def _check_lane_obs(t: pa.Table) -> None:
    name = "lane_obs"
    _require(name, f"sim_time on the {CONFIG.decision_period_s} s grid", _on_grid(t["sim_time"]))
    _require(name, "queue_ratio in [0, 1]", _between(t["queue_ratio"], 0, 1))
    _require(name, "detector_len_m > 0", pc.greater(t["detector_len_m"], 0))
    _require(name, "jam_length_m >= 0", pc.greater_equal(t["jam_length_m"], 0))
    _require(name, "occupancy in [0, 100] percent", _between(t["occupancy"], 0, 100))
    _require(name, "mean_speed >= 0 or null", pc.greater_equal(t["mean_speed"], 0))
    _require(name, "vehicle_count >= 0", pc.greater_equal(t["vehicle_count"], 0))


def _check_run_meta(t: pa.Table) -> None:
    name = "run_meta"
    _require(name, "stage is a known Stage", _in(t["stage"], [s.value for s in Stage]))
    _require(name, "demand is a known Demand", _in(t["demand"], [d.value for d in Demand]))
    _require(name, f"policy in {POLICIES}", _in(t["policy"], POLICIES))
    _require(name, "epsilon in [0, 1]", _between(t["epsilon"], 0, 1))
    _require(name, "n_teleports >= 0", pc.greater_equal(t["n_teleports"], 0))


def _check_dim_tls(t: pa.Table) -> None:
    _require("dim_tls", "n_green_phases >= 1", pc.greater_equal(t["n_green_phases"], 1))


def _check_dim_lane(t: pa.Table) -> None:
    _require("dim_lane", f"role in {LANE_ROLES}", _in(t["role"], LANE_ROLES))
    _require("dim_lane", "detector_len_m > 0", pc.greater(t["detector_len_m"], 0))


_CHECKS: dict[str, Callable[[pa.Table], None]] = {
    "signal_decision": _check_signal_decision,
    "lane_obs": _check_lane_obs,
    "run_meta": _check_run_meta,
    "dim_tls": _check_dim_tls,
    "dim_lane": _check_dim_lane,
}


def _schema_diff(expected: pa.Schema, actual: pa.Schema) -> str:
    problems = []
    for field in expected:
        if field.name not in actual.names:
            problems.append(f"missing column {field.name}")
            continue
        got = actual.field(field.name)
        if got.type != field.type:
            problems.append(f"column {field.name}: expected {field.type}, got {got.type}")
        if got.nullable != field.nullable:
            problems.append(f"column {field.name}: nullable must be {field.nullable}")
    problems += [f"unexpected column {n}" for n in actual.names if n not in expected.names]
    if not problems and actual.names != expected.names:
        problems.append(f"column order must be {expected.names}")
    return "; ".join(problems)


def validate(table_name: str, table: pa.Table) -> None:
    """Raise SchemaError unless `table` matches the contract for `table_name` exactly."""
    if table_name not in SCHEMAS:
        raise SchemaError(f"unknown table {table_name!r}")
    diff = _schema_diff(SCHEMAS[table_name], table.schema)
    if diff:
        raise SchemaError(f"{table_name}: {diff}")
    for field in SCHEMAS[table_name]:
        if not field.nullable and table[field.name].null_count:
            raise SchemaError(f"{table_name}: column {field.name} must not contain nulls")
    check = _CHECKS.get(table_name)
    if check:
        check(table)


def describe() -> dict[str, list[dict[str, object]]]:
    """Plain-JSON view of every schema, written to contracts/bronze_schema.json."""
    out: dict[str, list[dict[str, object]]] = {}
    for name, schema in SCHEMAS.items():
        out[name] = [
            {
                "name": f.name,
                "type": str(f.type),
                "nullable": f.nullable,
                "unit": (f.metadata or {}).get(b"unit", b"").decode() or None,
            }
            for f in schema
        ]
    return out
