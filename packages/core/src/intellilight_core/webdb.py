"""Postgres tables of the web and the control path (architecture: Postgres; D-026, D-046).

Postgres only holds metadata and small tables for the web; the bucket stays the only source of
truth. `sync` (image trainer) rebuilds generations, runs, kpi_summary and hotspot_summary of a
generation from its gold tables; the Live Simulator keeps live_state, one row per light; the
Backend writes overrides and the Policy Service reads them. Every writer creates the tables it
writes with these statements, so no service has to start first.
"""

from __future__ import annotations

OVERRIDES_SQL = """
CREATE TABLE IF NOT EXISTS overrides (
    tls_id          text NOT NULL,
    reason          text NOT NULL,
    until           timestamptz,
    until_sim_time  integer CHECK (until_sim_time >= 0)
);
CREATE INDEX IF NOT EXISTS overrides_tls_id ON overrides (tls_id);
"""

# Each generation's exam, from gold.generation_summary, promotion_decision and ope_compare
GENERATIONS_SQL = """
CREATE TABLE IF NOT EXISTS generations (
    generation             integer PRIMARY KEY,
    candidate_version      text NOT NULL,
    promoted               boolean NOT NULL,
    previous_version       text,
    current_version        text,
    vs_native_pct_change   double precision,
    vs_native_ci_low       double precision,
    vs_native_ci_high      double precision,
    wait_ci_high           double precision NOT NULL,
    n_bad_cells            integer NOT NULL,
    fqe_value              double precision,
    exam_discounted_return double precision,
    synced_at              timestamptz NOT NULL DEFAULT now()
);
"""

RUNS_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    run_id         text PRIMARY KEY,
    generation     integer NOT NULL,
    role           text NOT NULL,
    policy         text NOT NULL,
    model_version  text,
    scenario_id    text NOT NULL,
    demand         text NOT NULL,
    mean_wait_s    double precision NOT NULL,
    arrival_rate   double precision NOT NULL,
    n_teleports    integer NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_generation ON runs (generation);
"""

KPI_SUMMARY_SQL = """
CREATE TABLE IF NOT EXISTS kpi_summary (
    generation          integer NOT NULL,
    role                text NOT NULL,
    demand              text NOT NULL,
    n_runs              integer NOT NULL,
    mean_wait_s         double precision NOT NULL,
    mean_travel_time_s  double precision NOT NULL,
    arrival_rate        double precision NOT NULL,
    n_teleports         integer NOT NULL,
    mean_queue_ratio    double precision NOT NULL,
    PRIMARY KEY (generation, role, demand)
);
"""

HOTSPOT_SUMMARY_SQL = """
CREATE TABLE IF NOT EXISTS hotspot_summary (
    generation        integer NOT NULL,
    role              text NOT NULL,
    tls_id            text NOT NULL,
    window_start      integer NOT NULL,
    mean_queue_ratio  double precision NOT NULL,
    PRIMARY KEY (generation, role, tls_id, window_start)
);
"""

# One row per light, rewritten by the Live Simulator every live_state_every_s simulated seconds
LIVE_STATE_SQL = """
CREATE TABLE IF NOT EXISTS live_state (
    tls_id         text PRIMARY KEY,
    run_id         text NOT NULL,
    sim_time       integer NOT NULL,
    link           text NOT NULL,
    program        text NOT NULL,
    mode           text NOT NULL,
    model_version  text,
    queue_ratio    double precision NOT NULL,
    updated_at     timestamptz NOT NULL DEFAULT now()
);
"""

# The streaming monitor (D-033, D-047): one row per light and one-minute window, upserted by
# Spark Streaming; window_start is on the stream clock, sim_window_start in the run's seconds.
# An alert is written once per light and window; the Backend sets override_at when it has put
# the light on native.
LIVE_CONGESTION_SQL = """
CREATE TABLE IF NOT EXISTS live_congestion (
    tls_id            text NOT NULL,
    window_start      bigint NOT NULL,
    run_id            text NOT NULL,
    sim_window_start  integer NOT NULL,
    level             double precision NOT NULL,
    colour            text NOT NULL,
    replayed          boolean NOT NULL,
    n_points          integer NOT NULL,
    updated_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tls_id, window_start)
);
CREATE INDEX IF NOT EXISTS live_congestion_updated ON live_congestion (updated_at);
"""

ALERTS_SQL = """
CREATE TABLE IF NOT EXISTS alerts (
    tls_id            text NOT NULL,
    window_start      bigint NOT NULL,
    run_id            text NOT NULL,
    sim_window_start  integer NOT NULL,
    level             double precision NOT NULL,
    replayed          boolean NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    override_at       timestamptz,
    PRIMARY KEY (tls_id, window_start)
);
"""
STREAM_SQL = LIVE_CONGESTION_SQL + ALERTS_SQL
LIVE_CONGESTION_COLUMNS = ("tls_id", "window_start", "run_id", "sim_window_start", "level",
                           "colour", "replayed", "n_points")  # fmt: skip
ALERT_COLUMNS = ("tls_id", "window_start", "run_id", "sim_window_start", "level", "replayed")

# Rebuilt per generation by sync, in this order of columns
SYNC_TABLES: dict[str, tuple[str, ...]] = {
    "generations": ("generation", "candidate_version", "promoted", "previous_version",
                    "current_version", "vs_native_pct_change", "vs_native_ci_low",
                    "vs_native_ci_high", "wait_ci_high", "n_bad_cells", "fqe_value",
                    "exam_discounted_return"),
    "runs": ("run_id", "generation", "role", "policy", "model_version", "scenario_id", "demand",
             "mean_wait_s", "arrival_rate", "n_teleports"),
    "kpi_summary": ("generation", "role", "demand", "n_runs", "mean_wait_s",
                    "mean_travel_time_s", "arrival_rate", "n_teleports", "mean_queue_ratio"),
    "hotspot_summary": ("generation", "role", "tls_id", "window_start", "mean_queue_ratio"),
}  # fmt: skip
SYNC_SQL = GENERATIONS_SQL + RUNS_SQL + KPI_SUMMARY_SQL + HOTSPOT_SUMMARY_SQL
LIVE_STATE_COLUMNS = ("tls_id", "run_id", "sim_time", "link", "program", "mode", "model_version",
                      "queue_ratio")  # fmt: skip
LIVE_LINKS = ("cloud", "fallback", "native")  # native: a light bound native never asks
LIVE_PROGRAMS = ("rl", "native")
