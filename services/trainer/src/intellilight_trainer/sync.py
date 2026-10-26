"""sync: rebuild the web tables of a generation in Postgres from its gold tables (D-046).

    python -m intellilight_trainer sync --generation 2

generations (one row: the exam's decision, the learning curve point and FQE beside the exam),
runs (one row per exam run), kpi_summary (means per role and level, plus `all`) and
hotspot_summary (gold.tls_hotspot) of the generation are deleted and written again in one
transaction, so a rerun or a rebuilt Postgres ends up with the same rows: the bucket stays the
only source of truth. The last step of the generation workflow; the connection uses the libpq
variables from a Secret (invariant 10).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
from fsspec.core import url_to_fs

from intellilight_core.storage import LakeLayout, has_success, read_parquet
from intellilight_core.webdb import SYNC_SQL, SYNC_TABLES


def _gold(lake: LakeLayout, name: str, generation: int) -> list[dict[str, Any]] | None:
    out = lake.gold_dir(name, generation)
    fs, path = url_to_fs(out)
    if not (fs.exists(path) and has_success(out)):
        return None
    return read_parquet(name, out).to_pylist()


def _required(lake: LakeLayout, name: str, generation: int) -> list[dict[str, Any]]:
    rows = _gold(lake, name, generation)
    if rows is None:
        raise FileNotFoundError(f"gold/{name}/generation={generation} is missing or incomplete")
    return rows


def _kpi_summary(generation: int, kpi: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    groups = sorted({(r["role"], r["demand"]) for r in kpi} | {(r["role"], "all") for r in kpi})
    for role, demand in groups:
        runs = [r for r in kpi if r["role"] == role and demand in ("all", r["demand"])]
        out.append({
            "generation": generation, "role": role, "demand": demand, "n_runs": len(runs),
            **{c: float(np.mean([r[c] for r in runs]))
               for c in ("mean_wait_s", "mean_travel_time_s", "arrival_rate",
                         "mean_queue_ratio")},
            "n_teleports": int(sum(r["n_teleports"] for r in runs)),
        })  # fmt: skip
    return out


def web_rows(lake: LakeLayout, generation: int) -> dict[str, list[dict[str, Any]]]:
    (summary,) = _required(lake, "generation_summary", generation)
    (decision,) = _required(lake, "promotion_decision", generation)
    ope = (_gold(lake, "ope_compare", generation) or [{}])[0]
    kpi = _required(lake, "run_kpi", generation)
    hotspot = _gold(lake, "tls_hotspot", generation) or []
    rows = {
        "generations": [{
            **{k: summary[k] for k in ("generation", "candidate_version", "promoted",
                                       "previous_version", "current_version",
                                       "vs_native_pct_change", "vs_native_ci_low",
                                       "vs_native_ci_high")},
            "wait_ci_high": decision["wait_ci_high"], "n_bad_cells": decision["n_bad_cells"],
            "fqe_value": ope.get("fqe_value"),
            "exam_discounted_return": ope.get("exam_discounted_return"),
        }],
        "runs": [{"generation": generation, **{k: r[k] for k in SYNC_TABLES["runs"]
                                               if k != "generation"}}
                 for r in sorted(kpi, key=lambda r: r["run_id"])],
        "kpi_summary": _kpi_summary(generation, kpi),
        "hotspot_summary": [{"generation": generation, **{k: r[k] for k in (
            "role", "tls_id", "window_start", "mean_queue_ratio")}} for r in hotspot],
    }  # fmt: skip
    return rows


class PostgresWeb:
    """Writes the web tables with the PG* environment, or with `connect` in tests."""

    def __init__(self, conninfo: str = "", connect: Callable[[], Any] | None = None) -> None:
        self.conninfo = conninfo
        self._connect = connect

    def connect(self):
        if self._connect is not None:
            return self._connect()
        import psycopg

        return psycopg.connect(self.conninfo, connect_timeout=10)

    def write(self, generation: int, rows: dict[str, list[dict[str, Any]]]) -> None:
        with self.connect() as conn, conn.transaction():
            conn.execute(SYNC_SQL)
            for table, columns in SYNC_TABLES.items():
                conn.execute(f"DELETE FROM {table} WHERE generation = %s", (generation,))
                if rows[table]:
                    marks = ", ".join(["%s"] * len(columns))
                    conn.cursor().executemany(
                        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})",
                        [tuple(r[c] for c in columns) for r in rows[table]],
                    )
