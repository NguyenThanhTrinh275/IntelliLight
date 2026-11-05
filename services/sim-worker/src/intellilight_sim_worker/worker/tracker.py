"""signal_decision rows (architecture: Ngữ nghĩa pha và hành động, D-013, D-016, D-035).

A row is written at every grid point where the light shows a green phase, decision point or
forced point alike (D-016); yellow and all-red grid points have none. The row of the last grid
point of a run is not written.

Lights on the rl program log what the controller applied (mode random or model; in Live also
fallback, native or override for a step without a model answer). Lights running their native
program (mode native; in Live also fallback or override) decide by themselves, so the action is
the label of what
happened: NEXT when the light left the green it showed at t within (t, t + 5], else KEEP. Such
a row is complete one grid point later.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pyarrow as pa

from intellilight_core.config import CONFIG
from intellilight_core.ids import Mode
from intellilight_core.phases import Action, ForcedReason, forced_reason, label_action
from intellilight_core.schema import SCHEMAS

_LEFT_GREEN = -1  # not a phase_index: the light no longer shows the green it had at t


@dataclass(frozen=True)
class GreenState:
    phase_index: int  # position in green_phases(), not the tlLogic index (D-013)
    green_elapsed: int  # whole seconds


def green_state(green: Sequence[int], tl_phase: int, spent_s: float) -> GreenState | None:
    """The light's green at a grid point, or None while it shows yellow or all-red.

    green holds the tlLogic indices of the green phases; spent_s is the time already spent in
    the current tlLogic phase, which equals green_elapsed because two greens are never adjacent.
    """
    if tl_phase not in green:
        return None
    return GreenState(list(green).index(tl_phase), round(spent_s))


@dataclass(frozen=True)
class DecisionRow:
    sim_time: int
    tls_id: str
    mode: Mode
    state: GreenState
    obs: np.ndarray
    action_applied: Action
    action_requested: Action | None = None  # set at decision points of mode random or model
    prob: float = 1.0
    rejected_reason: ForcedReason | None = None
    model_version: str | None = None
    applied_sim_time: float | None = None  # Live only (D-020)


def decision_table(run_id: str, rows: Sequence[DecisionRow]) -> pa.Table:
    rows = sorted(rows, key=lambda r: (r.sim_time, r.tls_id))
    n = len(rows)
    dim = rows[0].obs.shape[0] if rows else 0
    values = np.concatenate([r.obs for r in rows]) if rows else np.zeros(0, np.float32)
    obs = pa.ListArray.from_arrays(
        pa.array(np.arange(n + 1, dtype=np.int32) * dim),
        pa.array(values.astype(np.float32, copy=False)),
    )
    reasons = [forced_reason(r.state.green_elapsed) for r in rows]
    columns = {
        "run_id": [run_id] * n,
        "sim_time": [r.sim_time for r in rows],
        "tls_id": [r.tls_id for r in rows],
        "mode": [r.mode.value for r in rows],
        "obs": obs,
        "action_requested": [
            None if r.action_requested is None else int(r.action_requested) for r in rows
        ],  # fmt: skip
        "action_applied": [int(r.action_applied) for r in rows],
        "prob": [r.prob for r in rows],
        "rejected_reason": [
            None if r.rejected_reason is None else r.rejected_reason.value for r in rows
        ],  # fmt: skip
        "phase_index": [r.state.phase_index for r in rows],
        "green_elapsed": [r.state.green_elapsed for r in rows],
        "forced_reason": [None if reason is None else reason.value for reason in reasons],
        "applied_sim_time": [r.applied_sim_time for r in rows],  # Live only (D-020)
        "model_version": [r.model_version for r in rows],
    }
    schema = SCHEMAS["signal_decision"]
    return pa.Table.from_arrays(
        [pa.array(columns[f.name], type=f.type) for f in schema], schema=schema
    )


@dataclass(frozen=True)
class _Pending:
    sim_time: int
    state: GreenState
    obs: np.ndarray
    mode: Mode


class NativeDecisions:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._pending: dict[str, _Pending] = {}
        self.rows: list[DecisionRow] = []

    def observe(
        self,
        sim_time: int,
        tls_id: str,
        state: GreenState | None,
        obs: np.ndarray | None,
        mode: Mode = Mode.NATIVE,
    ) -> None:
        """Record one light at grid point sim_time; obs is the state vector when green.

        mode is why the native program runs: native, or in Live also fallback and override.
        """
        if (state is None) != (obs is None):
            raise ValueError("obs is given exactly when the light shows a green phase")
        previous = self._pending.pop(tls_id, None)
        if previous is not None:
            if sim_time - previous.sim_time != CONFIG.decision_period_s:
                raise ValueError(f"{tls_id}: observe every grid point, got {sim_time} after "
                                 f"{previous.sim_time}")  # fmt: skip
            kept = (
                state is not None
                and state.phase_index == previous.state.phase_index
                and state.green_elapsed == previous.state.green_elapsed + CONFIG.decision_period_s
            )
            seen = previous.state.phase_index if kept else _LEFT_GREEN
            action = label_action(previous.state.phase_index, seen)
            self.rows.append(
                DecisionRow(
                    previous.sim_time, tls_id, previous.mode, previous.state, previous.obs, action
                )  # fmt: skip
            )
        if state is not None:
            self._pending[tls_id] = _Pending(sim_time, state, obs, mode)

    def table(self) -> pa.Table:
        return decision_table(self.run_id, self.rows)
