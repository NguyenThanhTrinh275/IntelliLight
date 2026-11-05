"""Spark Structured Streaming: congestion per light and minute, and jam alerts (architecture:
Đường giám sát streaming; D-033, D-047).

lane_obs events come from Kafka (the Live Simulator, and the Replay Producer with region prefixes).
Each event joins dim_lane on (lane_id, tls_id) of the map, the region prefix taken off, incoming
lanes only. A stateful aggregation keeps the max queue_ratio per light, phase and grid point in
one-minute windows of the stream clock (intellilight_core.stream) with a 30-second watermark, and
emits each window once the watermark passes it. Every micro-batch then turns the closed windows
into the congestion level, the mean of -r(tau) built from REWARD_SPEC (invariant 1), upserts
live_congestion and writes an alert for a light red three windows in a row. Both writes are keyed
by (tls_id, window_start), so a micro-batch replayed from the checkpoint writes nothing twice.

Live and replayed events run as two queries, `live` and `replay`, each with its own watermark and
checkpoint under checkpoints/streaming/ in the lake: their clocks have nothing in common. Spark
Streaming never writes bronze/live/; the Live Simulator is its only writer.

    python -m intellilight_spark_jobs.streaming --map dbp --bootstrap kafka:9092 [--cluster]
"""

from __future__ import annotations

import argparse
import io
import json
import os
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

import pyarrow as pa
import pyarrow.parquet as pq
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T
from pyspark.sql.streaming import StreamingQuery

from intellilight_core.config import CONFIG
from intellilight_core.schema import EVENT_SCHEMAS
from intellilight_core.storage import LakeLayout, join, lake_root_from_env, read_bytes, reset_dir
from intellilight_core.stream import RUNS_PER_GENERATION, alert_due
from intellilight_core.webdb import ALERT_COLUMNS, LIVE_CONGESTION_COLUMNS, STREAM_SQL

from .rewards import aggregate, reward_spec
from .session import hadoop_path, job_session

QUERIES: dict[str, bool] = {"live": False, "replay": True}  # query name -> replayed events
REGION_PATTERN = r"^r[0-9]+-"  # intellilight_core.ids.region_id
_RUN_PATTERN = r"^g([0-9]+)-[a-z]+-([0-9]+)$"

_SPARK_TYPES: dict[pa.DataType, T.DataType] = {
    pa.string(): T.StringType(),
    pa.int8(): T.ByteType(),
    pa.int16(): T.ShortType(),
    pa.int32(): T.IntegerType(),
    pa.float32(): T.FloatType(),
    pa.float64(): T.DoubleType(),
    pa.bool_(): T.BooleanType(),
    pa.list_(pa.float32()): T.ArrayType(T.FloatType()),
}


def event_struct(topic: str) -> T.StructType:
    """The JSON of an event of `topic`, from intellilight_core.schema.EVENT_SCHEMAS."""
    return T.StructType([T.StructField(f.name, _SPARK_TYPES[f.type], f.nullable)
                         for f in EVENT_SCHEMAS[topic]])  # fmt: skip


def parse_kafka(raw: DataFrame, topic: str) -> DataFrame:
    return raw.select(F.from_json(F.col("value").cast("string"), event_struct(topic)).alias("e"))\
        .select("e.*")  # fmt: skip


def kafka_events(spark: SparkSession, bootstrap: str, topic: str = "lane_obs") -> DataFrame:
    """Events from where the query left off (its checkpoint), or from now on a first start."""
    raw = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", bootstrap)
        .option("subscribe", topic)
        .option("startingOffsets", "latest")
        .option("failOnDataLoss", "false")
        .load()
    )
    return parse_kafka(raw, topic)


def with_stream_time(events: DataFrame) -> DataFrame:
    """ts: the stream clock of intellilight_core.stream.stream_clock as a timestamp."""
    generation = F.regexp_extract("run_id", _RUN_PATTERN, 1).cast("long")
    index = F.regexp_extract("run_id", _RUN_PATTERN, 2).cast("long")
    clock = (generation * RUNS_PER_GENERATION + index) * CONFIG.stream_run_span_s \
        + F.col("event_time")  # fmt: skip
    return events.withColumn("ts", F.timestamp_seconds(clock))


def lane_phases(spark: SparkSession, dim_lane: pa.Table) -> DataFrame:
    """(map_lane, map_tls, phase) of the lanes REWARD_SPEC uses."""
    role = reward_spec()["lane_role"]
    rows = [(r["lane_id"], r["tls_id"], int(p)) for r in dim_lane.to_pylist()
            if r["role"] == role for p in r["phases"]]  # fmt: skip
    return spark.createDataFrame(rows, "map_lane string, map_tls string, phase int")


def phase_maxima(events: DataFrame, lane_phase: DataFrame) -> DataFrame:
    """Per one-minute window, light, grid point and green phase: the phase aggregate of
    queue_ratio over its incoming lanes. Streaming: rows leave once the watermark passes."""
    spec = reward_spec()
    on_map = (
        events.withWatermark("ts", f"{CONFIG.stream_watermark_s} seconds")
        .withColumn("map_lane", F.regexp_replace("lane_id", REGION_PATTERN, ""))
        .withColumn("map_tls", F.regexp_replace("tls_id", REGION_PATTERN, ""))
    )
    return (
        on_map.join(F.broadcast(lane_phase), ["map_lane", "map_tls"])
        .groupBy(
            F.window("ts", f"{CONFIG.congestion_window_s} seconds"),
            "tls_id",
            "run_id",
            "replayed",
            "sim_time",
            "phase",
        )  # fmt: skip
        .agg(aggregate(spec["phase_agg"])("queue_ratio").alias("q_phase"))
    )


def window_levels(maxima: DataFrame) -> DataFrame:
    """Congestion level of each closed window: mean over its grid points of -r(tau)."""
    spec = reward_spec()
    keys = ["window", "tls_id", "run_id", "replayed"]
    steps = maxima.groupBy(*keys, "sim_time").agg(
        (F.lit(float(spec["sign"])) * aggregate(spec["tls_agg"])("q_phase")).alias("r")
    )
    level = F.col("level")
    window_start = F.col("window.start").cast("long")
    return (
        steps.groupBy(*keys)
        .agg((-F.avg("r")).alias("level"), F.count("*").cast("int").alias("n_points"))
        .select(
            "tls_id",
            window_start.alias("window_start"),
            "run_id",
            (window_start % CONFIG.stream_run_span_s).cast("int").alias("sim_window_start"),
            "level",
            F.when(level > CONFIG.congestion_red, "red")
            .when(level >= CONFIG.congestion_yellow, "yellow")
            .otherwise("green")
            .alias("colour"),
            "replayed",
            "n_points",
        )
    )


def new_alerts(
    rows: Sequence[Mapping[str, Any]], levels: Mapping[tuple[str, int], float]
) -> list[dict[str, Any]]:
    """Alerts of the windows in rows, given the levels already known (D-033: three red in a row)."""
    by_light: dict[str, dict[int, float]] = defaultdict(dict)
    for (tls_id, window_start), level in levels.items():
        by_light[tls_id][window_start] = level
    for r in rows:
        by_light[r["tls_id"]][r["window_start"]] = r["level"]
    return [{c: r[c] for c in ALERT_COLUMNS}
            for r in sorted(rows, key=lambda r: (r["window_start"], r["tls_id"]))
            if alert_due(r["window_start"], by_light[r["tls_id"]])]  # fmt: skip


class Sink(Protocol):
    def write(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Upsert the windows, write and return the alerts that are new."""
        ...


class MemorySink:
    """Postgres of the stream, in memory (tests)."""

    def __init__(self) -> None:
        self.congestion: dict[tuple[str, int], dict[str, Any]] = {}
        self.alerts: list[dict[str, Any]] = []
        self.writes = 0

    def write(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.writes += 1
        for r in rows:
            self.congestion[(r["tls_id"], r["window_start"])] = dict(r)
        known = {(a["tls_id"], a["window_start"]) for a in self.alerts}
        levels = {key: r["level"] for key, r in self.congestion.items()}
        new = [a for a in new_alerts(rows, levels) if (a["tls_id"], a["window_start"]) not in known]
        self.alerts += new
        return new


UPSERT_SQL = (
    f"INSERT INTO live_congestion ({', '.join(LIVE_CONGESTION_COLUMNS)}, updated_at) "
    f"VALUES ({', '.join(['%s'] * len(LIVE_CONGESTION_COLUMNS))}, now()) "
    "ON CONFLICT (tls_id, window_start) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in (*LIVE_CONGESTION_COLUMNS[2:], "updated_at"))
)
ALERT_SQL = (
    f"INSERT INTO alerts ({', '.join(ALERT_COLUMNS)}) "
    f"VALUES ({', '.join(['%s'] * len(ALERT_COLUMNS))}) ON CONFLICT DO NOTHING"
)
PREVIOUS_SQL = (
    "SELECT tls_id, window_start, level FROM live_congestion "
    "WHERE tls_id = ANY(%s) AND window_start >= %s"
)


class PostgresSink:
    """Writes a micro-batch in one transaction; a failure fails the batch, which Spark runs again
    from the checkpoint, so nothing is lost and the keys keep it from counting twice."""

    def __init__(self, conninfo: str = "", connect: Callable[[], Any] | None = None) -> None:
        self.conninfo = conninfo
        self._connect = connect
        self._created = False

    def connect(self):
        if self._connect is not None:
            return self._connect()
        import psycopg

        return psycopg.connect(self.conninfo, connect_timeout=5)

    def write(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        span = CONFIG.congestion_window_s * CONFIG.alert_red_windows  # one more: one alert a jam
        with self.connect() as conn:
            if not self._created:
                conn.execute(STREAM_SQL)
                self._created = True
            cur = conn.cursor()
            cur.executemany(UPSERT_SQL, [tuple(r[c] for c in LIVE_CONGESTION_COLUMNS)
                                         for r in rows])  # fmt: skip
            lights = sorted({r["tls_id"] for r in rows})
            since = min(r["window_start"] for r in rows) - span
            previous = conn.execute(PREVIOUS_SQL, (lights, since)).fetchall()
            new = []
            for alert in new_alerts(rows, {(t, w): level for t, w, level in previous}):
                cur.execute(ALERT_SQL, tuple(alert[c] for c in ALERT_COLUMNS))
                if cur.rowcount:
                    new.append(alert)
            return new


def _log(event: dict[str, Any]) -> None:
    print(json.dumps({**event, "at": datetime.now(UTC).isoformat(timespec="milliseconds")}),
          flush=True)  # fmt: skip


def start_query(
    events: DataFrame,
    lane_phase: DataFrame,
    sink: Sink,
    checkpoint: str,
    name: str,
    available_now: bool = False,
) -> StreamingQuery:
    """Start query `name` (live or replay) on lane_obs events."""
    replayed = QUERIES[name]
    maxima = phase_maxima(with_stream_time(events.filter(F.col("replayed") == replayed)),
                          lane_phase)  # fmt: skip

    def write(batch: DataFrame, batch_id: int) -> None:
        rows = [r.asDict() for r in window_levels(batch).collect()]
        if not rows:
            return
        alerts = sink.write(rows)
        _log({"event": "batch", "query": name, "batch_id": batch_id, "windows": len(rows),
              "red": sum(r["colour"] == "red" for r in rows), "alerts": len(alerts)})  # fmt: skip
        for alert in alerts:
            _log({"event": "alert", "query": name, **alert})

    writer = (
        maxima.writeStream.outputMode("append")
        .foreachBatch(write)
        .option("checkpointLocation", checkpoint)
        .queryName(name)
    )
    if available_now:
        return writer.trigger(availableNow=True).start()
    return writer.trigger(processingTime=f"{CONFIG.stream_trigger_s} seconds").start()


def read_dim_lane(lake: LakeLayout, map_id: str) -> pa.Table:
    return pq.read_table(io.BytesIO(read_bytes(join(lake.static_dir(map_id), "dim_lane.parquet"))))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="intellilight_spark_jobs.streaming")
    parser.add_argument("--map", default="dbp")
    parser.add_argument("--bootstrap", default=os.environ.get("KAFKA_BOOTSTRAP", ""))
    parser.add_argument("--queries", nargs="+", choices=sorted(QUERIES), default=sorted(QUERIES))
    parser.add_argument(
        "--reset",
        nargs="*",
        choices=sorted(QUERIES),
        default=[],
        help="start these queries from a fresh checkpoint (replaying a run again)",
    )
    parser.add_argument("--cluster", action="store_true")
    args = parser.parse_args(argv)
    if not args.bootstrap:
        parser.error("--bootstrap or KAFKA_BOOTSTRAP is required")
    lake = lake_root_from_env()
    spark = job_session("intellilight-streaming", lake.root, args.cluster)
    lane_phase = lane_phases(spark, read_dim_lane(lake, args.map)).cache()
    sink = PostgresSink()
    for name in args.queries:
        checkpoint = join(lake.streaming_checkpoints(), name)
        if name in args.reset:
            reset_dir(checkpoint)
        start_query(kafka_events(spark, args.bootstrap), lane_phase, sink,
                    hadoop_path(checkpoint), name)  # fmt: skip
        _log({"event": "query", "query": name, "state": "started"})
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
