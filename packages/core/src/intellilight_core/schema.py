"""Bronze, static, gold and streaming event schemas (architecture: Dữ liệu, D-012, D-013).

The contract was raised once for D-016, D-018, D-019, D-020, D-021 and D-033.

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
from .phases import FORCED_ACTION, ForcedReason

REJECTED_REASONS: tuple[str, ...] = ("min_green", "max_green")
FORCED_REASONS: tuple[str, ...] = tuple(r.value for r in ForcedReason)
LANE_ROLES: tuple[str, ...] = ("in", "out")
POLICIES: tuple[str, ...] = ("model", "native", "random")
TRANSITION_SOURCES: tuple[str, ...] = ("sim", "live")  # gold.transitions.source (D-032)
# Modes in which a policy proposes an action at decision points; other modes log
# action_requested = null and prob = 1.0 (D-013, D-016, D-020)
REQUESTING_MODES: tuple[str, ...] = (Mode.MODEL.value, Mode.RANDOM.value)
# Modes whose forced points must apply the forced action. Native and override run the native
# program, which may change phase before min green (architecture: Quyết định còn mở).
CONTROLLED_MODES: tuple[str, ...] = (Mode.MODEL.value, Mode.RANDOM.value, Mode.FALLBACK.value)
_LIVE_RUN_ID = rf"^g\d+-{Stage.LIVE.value}-\d{{3,}}$"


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
            _f("forced_reason", pa.string(), nullable=True),
            _f("applied_sim_time", pa.float64(), nullable=True, unit="s"),
            _f("model_version", pa.string(), nullable=True),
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
            _f("depart", pa.float64(), nullable=True, unit="s"),
            _f("arrival", pa.float64(), nullable=True, unit="s"),
            _f("duration", pa.float64(), unit="s"),
            _f("waiting_time", pa.float64(), unit="s"),
            _f("time_loss", pa.float64(), unit="s"),
            _f("route_length", pa.float64(), unit="m"),
            _f("depart_delay", pa.float64(), unit="s"),
            _f("finished", pa.bool_()),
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
            _f("cooldown_s", pa.int32(), unit="s"),
            _f("n_inserted", pa.int32()),
            _f("n_pending_insert", pa.int32()),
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
            _f("detector_lanes", pa.list_(pa.string())),
        ]
    ),
}

BRONZE_TABLES: tuple[str, ...] = ("signal_decision", "lane_obs", "probe", "trip", "run_meta")
STATIC_TABLES: tuple[str, ...] = ("dim_tls", "dim_lane")

# Gold tables written by Spark (architecture: Từ log đến bài học, D-015, D-040); a lesson per
# decision point t with t in the measured window, next_state at the next decision point t_next
GOLD_SCHEMAS: dict[str, pa.Schema] = {
    "transitions": pa.schema(
        [
            _f("run_id", pa.string()),
            _f("tls_id", pa.string()),
            _f("sim_time", pa.int32(), unit="s"),
            _f("obs", pa.list_(pa.float32())),
            _f("action_applied", pa.int8()),
            _f("reward", pa.float64()),
            _f("next_state", pa.list_(pa.float32())),
            _f("dt", pa.int32(), unit="s"),
            _f("n_steps", pa.int32()),
            _f("mode", pa.string()),
            _f("prob", pa.float32()),
            _f("source", pa.string()),
        ]
    ),
}
GOLD_TABLES: tuple[str, ...] = tuple(GOLD_SCHEMAS)

# Streaming events (D-033): the bronze row plus event_time (= sim_time) and replayed
EVENT_TOPICS: tuple[str, ...] = ("lane_obs", "probe", "signal_decision")
EVENT_FIELDS: tuple[pa.Field, ...] = (
    _f("event_time", pa.int32(), unit="s"),
    _f("replayed", pa.bool_()),
)
EVENT_SCHEMAS: dict[str, pa.Schema] = {
    topic: pa.schema([*SCHEMAS[topic], *EVENT_FIELDS]) for topic in EVENT_TOPICS
}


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


def _implies(condition: pa.ChunkedArray, consequence: pa.ChunkedArray) -> pa.ChunkedArray:
    return pc.or_(pc.invert(condition), consequence)


def _expected_forced_reason(green_elapsed: pa.ChunkedArray) -> pa.ChunkedArray:
    """Vectorized phases.forced_reason()."""
    period, min_green, max_green = CONFIG.decision_period_s, CONFIG.min_green_s, CONFIG.max_green_s
    null = pa.scalar(None, pa.string())
    return pc.if_else(
        pc.less(green_elapsed, min_green),
        ForcedReason.MIN_GREEN.value,
        pc.if_else(
            pc.greater(pc.add(green_elapsed, period), max_green),
            ForcedReason.MAX_GREEN.value,
            null,
        ),
    )


def _check_signal_decision(t: pa.Table) -> None:
    name = "signal_decision"
    _require(name, f"sim_time on the {CONFIG.decision_period_s} s grid", _on_grid(t["sim_time"]))
    _require(name, "mode is a known Mode", _in(t["mode"], [m.value for m in Mode]))
    _require(name, "action_applied in {0, 1}", _in(t["action_applied"], [0, 1]))
    _require(name, "action_requested in {0, 1}", _in(t["action_requested"], [0, 1]))
    _require(name, f"forced_reason in {FORCED_REASONS}", _in(t["forced_reason"], FORCED_REASONS))
    expected = _expected_forced_reason(t["green_elapsed"])
    _require(
        name,
        "forced_reason follows green_elapsed: min_green below min green, max_green when "
        "green_elapsed + 5 exceeds max green, null at decision points",
        pc.and_(
            pc.equal(pc.is_valid(expected), pc.is_valid(t["forced_reason"])),
            pc.fill_null(pc.equal(expected, t["forced_reason"]), True),
        ),
    )
    forced = pc.is_valid(t["forced_reason"])
    requesting = _in(t["mode"], REQUESTING_MODES)
    _require(
        name,
        "action_requested set exactly at decision points of mode model or random",
        pc.equal(pc.and_(requesting, pc.invert(forced)), pc.is_valid(t["action_requested"])),
    )
    _require(name, "prob in (0, 1]", pc.and_(pc.greater(t["prob"], 0), pc.less_equal(t["prob"], 1)))
    _require(
        name,
        "prob is 1.0 at forced points and in modes without a policy",
        _implies(pc.or_(forced, pc.invert(requesting)), pc.equal(t["prob"], 1.0)),
    )
    for reason, action in FORCED_ACTION.items():
        _require(
            name,
            f"{reason.value} forces {action.name} in modes {CONTROLLED_MODES}",
            _implies(
                pc.and_(
                    pc.fill_null(pc.equal(t["forced_reason"], reason.value), False),
                    _in(t["mode"], CONTROLLED_MODES),
                ),
                pc.equal(t["action_applied"], int(action)),
            ),
        )
    _require(
        name,
        "model_version set exactly when mode is model",
        pc.equal(pc.equal(t["mode"], Mode.MODEL.value), pc.is_valid(t["model_version"])),
    )
    _require(
        name,
        "applied_sim_time is null outside live runs",
        _implies(
            pc.is_valid(t["applied_sim_time"]), pc.match_substring_regex(t["run_id"], _LIVE_RUN_ID)
        ),
    )
    _require(
        name,
        "applied_sim_time >= sim_time",
        pc.greater_equal(t["applied_sim_time"], pc.cast(t["sim_time"], pa.float64())),
    )
    _require(
        name, f"rejected_reason in {REJECTED_REASONS}", _in(t["rejected_reason"], REJECTED_REASONS)
    )
    _require(name, "phase_index >= 0", pc.greater_equal(t["phase_index"], 0))
    _require(name, "green_elapsed >= 0", pc.greater_equal(t["green_elapsed"], 0))
    _check_state(name, "obs", t["obs"])


def _check_state(name: str, column: str, col: pa.ChunkedArray) -> None:
    """A state vector column: finite values, 5 * p_max + 3 of them, the same in every row."""
    values = pc.list_flatten(col)
    if values.null_count:
        raise SchemaError(f"{name}: rule violated: {column} must not contain nulls")
    _require(name, f"{column} values are finite", pc.is_finite(values))
    if len(col):
        lengths = pc.unique(pc.list_value_length(col)).to_pylist()
        width = len(FEATURE_ORDER)
        extra = len(GLOBAL_FEATURES)
        if len(lengths) != 1 or (lengths[0] - extra) % width or (lengths[0] - extra) // width < 2:
            raise SchemaError(
                f"{name}: rule violated: {column} length must be {width} * p_max + {extra} with "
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


def _check_trip(t: pa.Table) -> None:
    name = "trip"
    _require(name, "depart_delay >= 0", pc.greater_equal(t["depart_delay"], 0))
    _require(
        name,
        "finished exactly when arrival is set",
        pc.equal(t["finished"], pc.is_valid(t["arrival"])),
    )
    _require(
        name,
        "a vehicle that arrived has departed",
        _implies(pc.is_valid(t["arrival"]), pc.is_valid(t["depart"])),
    )


def _check_run_meta(t: pa.Table) -> None:
    name = "run_meta"
    _require(name, "stage is a known Stage", _in(t["stage"], [s.value for s in Stage]))
    _require(name, "demand is a known Demand", _in(t["demand"], [d.value for d in Demand]))
    _require(name, f"policy in {POLICIES}", _in(t["policy"], POLICIES))
    _require(name, "epsilon in [0, 1]", _between(t["epsilon"], 0, 1))
    _require(name, "n_teleports >= 0", pc.greater_equal(t["n_teleports"], 0))
    _require(
        name,
        f"cooldown_s in [0, {CONFIG.cooldown_max_s}]",
        _between(t["cooldown_s"], 0, CONFIG.cooldown_max_s),
    )
    _require(name, "n_inserted >= 0", pc.greater_equal(t["n_inserted"], 0))
    _require(name, "n_pending_insert >= 0", pc.greater_equal(t["n_pending_insert"], 0))


def _check_dim_tls(t: pa.Table) -> None:
    _require("dim_tls", "n_green_phases >= 1", pc.greater_equal(t["n_green_phases"], 1))


def _check_dim_lane(t: pa.Table) -> None:
    name = "dim_lane"
    _require(name, f"role in {LANE_ROLES}", _in(t["role"], LANE_ROLES))
    _require(
        name,
        f"detector_len_m in (0, {CONFIG.detector_max_len_m}]",
        pc.and_(
            pc.greater(t["detector_len_m"], 0),
            pc.less_equal(t["detector_len_m"], CONFIG.detector_max_len_m),
        ),
    )
    covered = [
        lane in (lanes or ())
        for lane, lanes in zip(
            t["lane_id"].to_pylist(), t["detector_lanes"].to_pylist(), strict=True
        )
    ]
    _require(name, "detector_lanes contains lane_id", pa.array(covered, type=pa.bool_()))


def _check_transitions(t: pa.Table) -> None:
    name = "transitions"
    period = CONFIG.decision_period_s
    _require(name, f"sim_time on the {period} s grid", _on_grid(t["sim_time"]))
    _require(name, "dt is a positive multiple of the grid", pc.and_(
        pc.greater(t["dt"], 0), _on_grid(t["dt"])))  # fmt: skip
    _require(name, "n_steps = dt / 5", pc.equal(pc.multiply(t["n_steps"], period), t["dt"]))
    _require(name, "action_applied in {0, 1}", _in(t["action_applied"], [0, 1]))
    _require(name, "mode is a known Mode", _in(t["mode"], [m.value for m in Mode]))
    _require(name, "prob in (0, 1]", pc.and_(pc.greater(t["prob"], 0), pc.less_equal(t["prob"], 1)))
    _require(name, f"source in {TRANSITION_SOURCES}", _in(t["source"], TRANSITION_SOURCES))
    # every grid point scores r in [-1, 0], so k of them discount to [-(1 - g^k) / (1 - g), 0]
    gamma = CONFIG.gamma
    k = t["n_steps"].to_numpy()
    floor = pa.array(-(1 - gamma**k) / (1 - gamma) - 1e-9)
    _require(name, "reward in [-(1 - gamma^n_steps) / (1 - gamma), 0]", pc.and_(
        pc.less_equal(t["reward"], 0), pc.greater_equal(t["reward"], floor)))  # fmt: skip
    _check_state(name, "obs", t["obs"])
    _check_state(name, "next_state", t["next_state"])
    if (
        t.num_rows
        and pc.unique(pc.list_value_length(t["obs"])).to_pylist()
        != pc.unique(pc.list_value_length(t["next_state"])).to_pylist()
    ):
        raise SchemaError(f"{name}: rule violated: next_state has the length of obs")


_CHECKS: dict[str, Callable[[pa.Table], None]] = {
    "signal_decision": _check_signal_decision,
    "lane_obs": _check_lane_obs,
    "trip": _check_trip,
    "run_meta": _check_run_meta,
    "dim_tls": _check_dim_tls,
    "dim_lane": _check_dim_lane,
    "transitions": _check_transitions,
}


def table_schema(table_name: str) -> pa.Schema:
    """The contract of a bronze, static or gold table."""
    for schemas in (SCHEMAS, GOLD_SCHEMAS):
        if table_name in schemas:
            return schemas[table_name]
    raise SchemaError(f"unknown table {table_name!r}")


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


def _check_columns(name: str, expected: pa.Schema, table: pa.Table) -> None:
    diff = _schema_diff(expected, table.schema)
    if diff:
        raise SchemaError(f"{name}: {diff}")
    for field in expected:
        if not field.nullable and table[field.name].null_count:
            raise SchemaError(f"{name}: column {field.name} must not contain nulls")


def validate(table_name: str, table: pa.Table) -> None:
    """Raise SchemaError unless `table` matches the contract for `table_name` exactly."""
    _check_columns(table_name, table_schema(table_name), table)
    check = _CHECKS.get(table_name)
    if check:
        check(table)


def validate_event(topic: str, events: pa.Table) -> None:
    """Raise SchemaError unless `events` match the streaming event contract of `topic` (D-033)."""
    if topic not in EVENT_SCHEMAS:
        raise SchemaError(f"unknown event topic {topic!r}")
    name = f"event {topic}"
    _check_columns(name, EVENT_SCHEMAS[topic], events)
    _require(name, "event_time equals sim_time", pc.equal(events["event_time"], events["sim_time"]))
    validate(topic, events.drop_columns([f.name for f in EVENT_FIELDS]))


def _describe(schemas: dict[str, pa.Schema]) -> dict[str, list[dict[str, object]]]:
    out: dict[str, list[dict[str, object]]] = {}
    for name, schema in schemas.items():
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


def describe() -> dict[str, list[dict[str, object]]]:
    """Plain-JSON view of every table schema, written to contracts/bronze_schema.json."""
    return _describe(SCHEMAS)


def describe_gold() -> dict[str, list[dict[str, object]]]:
    """Plain-JSON view of every gold table schema, written to contracts/gold_schema.json."""
    return _describe(GOLD_SCHEMAS)


def describe_events() -> dict[str, list[dict[str, object]]]:
    """Plain-JSON view of every event schema, written to contracts/event_schema.json."""
    return _describe(EVENT_SCHEMAS)
