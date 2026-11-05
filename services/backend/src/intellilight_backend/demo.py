"""The Backend with made-up data, to work on the web without a cluster (`make ui-dev`).

The real API of `create_app` over a DemoStore and a DemoKube kept in memory: five generations
(some promoted), their exam KPI, generation workflows, the Live state of the real lights of the
map, the congestion of Live and of one replay region, and jam alerts that turn into automatic
overrides. The queues move with the clock, so the WebSocket shows changes; taking the Policy
Service down puts every light in FALLBACK until it is back, as in the fault demo. Changes ask for
the password `dev` and are lost on restart. Only static/<map>/ of the lake is read.
"""

from __future__ import annotations

import io
import math
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pyarrow.parquet as pq
from fastapi import FastAPI

from intellilight_core.config import CONFIG
from intellilight_core.storage import LakeLayout, join, read_bytes

from .app import create_app

PASSWORD = "dev"  # a made-up password for a made-up Backend, never a real one (invariant 10)
LIVE_RUN = "g5-live-002"
REPLAY = "r0"
SIM_START = 900  # the Live round is in its measurement window from the start
SIM_PER_S = 4  # k = 4 (D-043)
DEMANDS = ("low", "mid", "high")

# generation, candidate, promoted, serving before, change vs native, CI low, CI high,
# wait_ci_high, bad cells, FQE, exam return
GENERATIONS = (
    (1, "v1", False, None, None, None, None, 0.019, 14, None, -1.42),
    (2, "v2", True, None, -0.117, -0.158, -0.094, -0.031, 9, None, -1.31),
    (3, "v3", False, "v2", -0.117, -0.158, -0.094, 0.004, 12, -0.076, -1.28),
    (4, "v4", True, "v2", -0.142, -0.181, -0.103, -0.022, 7, -0.069, -1.19),
    (5, "v5", False, "v4", -0.142, -0.181, -0.103, 0.011, 15, -0.071, -1.22),
)
STEPS = ("static", "train", "fqe", "plan-exam", "exam", "analytics", "promote", "sync",
         "plan-collect", "collect", "etl")  # fmt: skip
STEP_S = (73, 143, 6, 68, 109, 199, 33, 9, 30, 98, 83)  # generation 1 of EKS session 1


def light_ids(lake: LakeLayout, map_id: str) -> tuple[list[str], list[str]]:
    """The lights with 2 or more green phases (the model drives them) and those bound native."""
    table = pq.read_table(io.BytesIO(read_bytes(join(lake.static_dir(map_id), "dim_tls.parquet"))),
                          columns=["tls_id", "n_green_phases"])  # fmt: skip
    rows = sorted(zip(*(table.column(c).to_pylist() for c in table.column_names), strict=True))
    return [t for t, n in rows if n >= 2], [t for t, n in rows if n < 2]


def _wave(i: int, t: float) -> float:
    """A queue ratio in [0, 1] that moves slowly with time, different for each light."""
    return round(0.5 + 0.45 * math.sin(0.7 * i + t / 20) * math.cos(0.3 * i + t / 47), 3)


class DemoKube:
    """The Kubernetes actions of the Backend: workflows of Argo and the Policy Service replicas."""

    def __init__(self) -> None:
        self.replicas = 1
        start = datetime(2026, 10, 28, 10, 28, 5, tzinfo=UTC)
        self.runs = [self._workflow(f"generation-{g:05d}", g, start + timedelta(hours=g), True)
                     for g in range(1, 6)]  # fmt: skip

    @staticmethod
    def _workflow(name: str, generation: int, started: datetime, done: bool) -> dict[str, Any]:
        steps = [{"name": f"{s}(0)" if s not in ("exam", "analytics", "collect", "etl") else s,
                  "phase": "Succeeded", "seconds": float(sec)}
                 for s, sec in zip(STEPS, STEP_S, strict=True)]  # fmt: skip
        if not done:  # a new generation: two steps done, the third running
            steps = steps[:3]
            steps[2] = {**steps[2], "phase": "Running", "seconds": None}
        finished = started + timedelta(seconds=sum(STEP_S)) if done else None
        return {"name": name, "generation": generation, "phase": "Succeeded" if done else "Running",
                "started": started.isoformat(), "finished": finished and finished.isoformat(),
                "steps": steps}  # fmt: skip

    def submit_generation(self, generation: int, map_id: str, collect_runs: int) -> str:
        name = f"generation-demo{len(self.runs):02d}"
        self.runs.append(self._workflow(name, generation, datetime.now(UTC), False))
        return name

    def workflows(self, limit: int = 10) -> list[dict[str, Any]]:
        return sorted(self.runs, key=lambda w: w["started"], reverse=True)[:limit]

    def policy_replicas(self) -> int:
        return self.replicas

    def scale_policy(self, replicas: int) -> int:
        self.replicas = replicas
        return replicas


class DemoStore:
    """The web tables of Postgres, made up and kept in memory."""

    def __init__(self, controlled: list[str], kube: DemoKube,
                 clock=time.monotonic) -> None:  # fmt: skip
        self.controlled, self.kube, self.clock = controlled, kube, clock
        self.started = clock()
        self.rows: list[dict[str, Any]] = []
        replayed = [f"{REPLAY}-{t}" for t in controlled[:2]]
        at = datetime(2026, 10, 28, 11, 2, tzinfo=UTC)
        self.alert_rows = [{"tls_id": t, "run_id": "g0-collect-011",
                            "sim_window_start": 1260 + 60 * i, "level": 0.86 - 0.05 * i,
                            "replayed": True,
                            "created_at": at + timedelta(minutes=i),
                            "override_at": at + timedelta(minutes=i) if i == 0 else None}
                           for i, t in enumerate(replayed)]  # fmt: skip
        for alert in self.alert_rows:  # the override made for the alert already handled
            if alert["override_at"] is not None:
                self.add_override(
                    alert["tls_id"],
                    "auto",
                    None,
                    alert["sim_window_start"]
                    + CONFIG.congestion_window_s
                    + CONFIG.auto_override_sim_s,
                )

    def _elapsed(self) -> float:
        return self.clock() - self.started

    def generations(self) -> list[dict[str, Any]]:
        keys = ("generation", "candidate_version", "promoted", "previous_version",
                "vs_native_pct_change", "vs_native_ci_low", "vs_native_ci_high", "wait_ci_high",
                "n_bad_cells", "fqe_value", "exam_discounted_return")  # fmt: skip
        out = []
        for row in GENERATIONS:
            g = dict(zip(keys, row, strict=True))
            g["current_version"] = (
                g["candidate_version"] if g["promoted"] else g["previous_version"]
            )
            out.append(g)
        return out

    def generation(self, generation: int) -> dict[str, Any] | None:
        match = [g for g in self.generations() if g["generation"] == generation]
        if not match:
            return None
        roles = ["candidate", "native"] + (["current"] if match[0]["previous_version"] else [])
        kpi = []
        for r, role in enumerate(roles):
            for d, demand in enumerate(("all", *DEMANDS)):
                wait = 38.0 + 14 * d - 3.5 * r + 0.8 * generation
                kpi.append({"generation": generation, "role": role, "demand": demand,
                            "n_runs": 24 if demand == "all" else 8, "mean_wait_s": wait,
                            "mean_travel_time_s": 3.1 * wait + 140,
                            "arrival_rate": 0.97 - 0.01 * d, "n_teleports": 3 * d + r,
                            "mean_queue_ratio": 0.2 + 0.08 * d})  # fmt: skip
        return {**match[0], "kpi": kpi, "runs": [], "hotspot": []}

    def live_state(self) -> list[dict[str, Any]]:
        t = self._elapsed()
        sim = SIM_START + 5 * int(t * SIM_PER_S / 5)
        overridden = {o["tls_id"] for o in self.rows}
        down = self.kube.replicas == 0
        out = []
        for i, tls in enumerate(self.controlled):
            if tls in overridden:
                link, program, mode, version = "cloud", "native", "override", None
            elif down:
                link, program, mode, version = "fallback", "native", "fallback", None
            else:
                link, program, mode, version = "cloud", "rl", "model", "v4"
            out.append({"tls_id": tls, "run_id": LIVE_RUN, "sim_time": sim, "link": link,
                        "program": program, "mode": mode, "model_version": version,
                        "queue_ratio": _wave(i, t)})  # fmt: skip
        return out

    def overrides(self) -> list[dict[str, Any]]:
        return self.rows

    def add_override(self, tls_id: str, reason: str, until: datetime | None,
                     until_sim_time: int | None) -> dict[str, Any]:  # fmt: skip
        row = {"tls_id": tls_id, "reason": reason, "until": until, "until_sim_time": until_sim_time}
        self.rows.append(row)
        return row

    def remove_override(self, tls_id: str) -> int:
        before = len(self.rows)
        self.rows = [r for r in self.rows if r["tls_id"] != tls_id]
        return before - len(self.rows)

    def congestion(self) -> list[dict[str, Any]]:
        t = self._elapsed()
        minute = 60 * int((SIM_START + t * SIM_PER_S) // 60) - 60
        out = []
        for region, ids, bias in (
            ("", self.controlled, 0.0),
            (f"{REPLAY}-", self.controlled[:12], 0.35),
        ):
            for i, tls in enumerate(ids):
                level = min(1.0, max(0.0, _wave(i, t) - 0.25 + bias))
                colour = "red" if level > 0.7 else "yellow" if level >= 0.3 else "green"
                out.append({"tls_id": region + tls, "window_start": minute, "run_id": LIVE_RUN
                            if not region else "g0-collect-011", "sim_window_start": minute,
                            "level": round(level, 3), "colour": colour, "replayed": bool(region),
                            "n_points": 12})  # fmt: skip
        return out

    def alerts(self) -> list[dict[str, Any]]:
        return sorted(self.alert_rows, key=lambda a: a["created_at"], reverse=True)

    def apply_alerts(self, override_sim_s: int, window_s: int) -> list[dict[str, Any]]:
        """Like the SQL: every alert without override_at gets one override for its own tls_id."""
        made = []
        for alert in self.alert_rows:
            if alert["override_at"] is None:
                alert["override_at"] = datetime.now(UTC)
                until_sim_time = alert["sim_window_start"] + window_s + override_sim_s
                made.append(self.add_override(alert["tls_id"], "auto", None, until_sim_time))
        return made


def demo_app(lake: LakeLayout, map_id: str) -> FastAPI:
    controlled, _ = light_ids(lake, map_id)
    kube = DemoKube()
    return create_app(DemoStore(controlled, kube), kube, lake, map_id, PASSWORD)  # type: ignore[arg-type]
