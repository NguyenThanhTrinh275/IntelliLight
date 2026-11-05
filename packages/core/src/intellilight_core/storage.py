"""All storage access goes through fsspec (invariant 7): file:// locally, s3:// on AWS.

Paths follow architecture "Bố cục bucket". A run writes into its own directories and writes
_SUCCESS last; a rerun resets exactly those directories (invariant 8).
"""

from __future__ import annotations

import io
import os
from datetime import UTC, date, datetime

import fsspec
import pyarrow as pa
import pyarrow.parquet as pq
from fsspec.core import url_to_fs

from .ids import Stage, parse_run_id
from .schema import BRONZE_TABLES, table_schema, validate

LAKE_URL_ENV = "INTELLILIGHT_LAKE_URL"
SUCCESS_FILE = "_SUCCESS"


def join(url: str, *parts: str) -> str:
    return "/".join([url.rstrip("/"), *(p.strip("/") for p in parts)])


def read_bytes(url: str) -> bytes:
    with fsspec.open(url, "rb") as f:
        return f.read()


def write_bytes(url: str, data: bytes) -> None:
    with fsspec.open(url, "wb", auto_mkdir=True) as f:
        f.write(data)


class LakeLayout:
    def __init__(self, root: str) -> None:
        if "://" not in root:
            raise ValueError(f"lake root must be a URL with a scheme, got {root!r}")
        self.root = root.rstrip("/")

    def _bronze_table(self, table: str) -> str:
        if table not in BRONZE_TABLES:
            raise ValueError(f"{table!r} is not a bronze table")
        return table

    def static_dir(self, map_id: str) -> str:
        return join(self.root, "static", map_id)

    def scenario_dir(self, scenario_id: str) -> str:
        return join(self.root, "scenarios", scenario_id)

    def manifest(self, generation: int) -> str:
        return join(self.root, "runs", f"generation={generation}", "manifest.json")

    def bronze_run_dir(self, table: str, generation: int, run_id: str) -> str:
        parse_run_id(run_id)
        return join(
            self.root,
            "bronze",
            self._bronze_table(table),
            f"generation={generation}",
            f"run_id={run_id}",
        )

    def bronze_live_root(self) -> str:
        """bronze/live/<table>/date=<d>/run_id=<r>/, written by the Live Simulator only."""
        return join(self.root, "bronze", "live")

    def bronze_live_dir(self, table: str, day: date, run_id: str) -> str:
        """One Live round per run_id, so etl windows never span two rounds (D-022)."""
        if parse_run_id(run_id)[1] is not Stage.LIVE:
            raise ValueError(f"bronze/live holds live runs only, got {run_id!r}")
        return join(
            self.bronze_live_root(),
            self._bronze_table(table),
            f"date={day.isoformat()}",
            f"run_id={run_id}",
        )

    def silver_dir(self, table: str, generation: int) -> str:
        return join(self.root, "silver", table, f"generation={generation}")

    def gold_dir(self, table: str, generation: int) -> str:
        return join(self.root, "gold", table, f"generation={generation}")

    def model_dir(self, version: str) -> str:
        if not (version.startswith("v") and version[1:].isdigit()):
            raise ValueError(f"model version must look like v3, got {version!r}")
        return join(self.root, "models", version)

    def current_pointer(self) -> str:
        return join(self.root, "models", "current.json")

    def history_pointer(self, promoted_at: datetime) -> str:
        """Copy of current.json taken before a promotion or rollback replaces it (D-025)."""
        if promoted_at.utcoffset() is None:
            raise ValueError("promoted_at must be timezone-aware")
        stamp = promoted_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return join(self.root, "models", "history", f"{stamp}.json")

    def streaming_checkpoints(self) -> str:
        return join(self.root, "checkpoints", "streaming")

    def live_rounds(self, generation: int) -> str:
        """Live rounds whose lessons are in gold/transitions of this generation: each round goes
        to exactly one generation, so the Trainer never learns it twice (D-046)."""
        return join(self.root, "gold", "live_rounds", f"generation={generation}", "rounds.json")

    def results_csv(self) -> str:
        return join(self.root, "reports", "results.csv")

    def session_metrics(self, started_at: datetime) -> str:
        """Prometheus series of one AWS session, kept before the cluster goes (D-028)."""
        if started_at.utcoffset() is None:
            raise ValueError("started_at must be timezone-aware")
        stamp = started_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return join(self.root, "reports", "sessions", stamp, "metrics.json")


def lake_root_from_env() -> LakeLayout:
    root = os.environ.get(LAKE_URL_ENV)
    if not root:
        raise RuntimeError(f"set {LAKE_URL_ENV}, e.g. file://$PWD/data or s3://<bucket>")
    return LakeLayout(root)


def write_parquet(table_name: str, table: pa.Table, dir_url: str, part: int = 0) -> str:
    """Validate against the contract, then write dir_url/part-NNNNN.parquet."""
    validate(table_name, table)
    url = join(dir_url, f"part-{part:05d}.parquet")
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    write_bytes(url, buffer.getvalue())
    return url


def read_parquet(table_name: str, dir_url: str) -> pa.Table:
    fs, path = url_to_fs(dir_url)
    parts = sorted(fs.glob(join(path, "part-*.parquet")))
    if not parts:
        raise FileNotFoundError(f"no parquet parts in {dir_url}")
    tables = []
    for part in parts:
        with fs.open(part, "rb") as f:
            tables.append(pq.read_table(f).cast(table_schema(table_name)))
    return pa.concat_tables(tables)


def reset_dir(dir_url: str) -> None:
    fs, path = url_to_fs(dir_url)
    if fs.exists(path):
        fs.rm(path, recursive=True)


def mark_success(dir_url: str) -> None:
    write_bytes(join(dir_url, SUCCESS_FILE), b"")


def has_success(dir_url: str) -> bool:
    fs, path = url_to_fs(dir_url)
    return fs.exists(join(path, SUCCESS_FILE))
