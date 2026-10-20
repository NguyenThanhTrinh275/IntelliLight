"""signal_decision rows of lights running their native program (mode native).

A row is written at every grid point where the light shows a green phase, decision point or
forced point alike (D-016); yellow and all-red grid points have none. Native decides by itself,
so the action is the label of what happened (architecture: Ngữ nghĩa pha và hành động): NEXT
when the light left the green it showed at t within (t, t + 5], else KEEP. A row is therefore
complete one grid point later; the row of the last grid point of a run is not written.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pyarrow as pa

from intellilight_core.config import CONFIG
from intellilight_core.ids import Mode
from intellilight_core.phases import Action, forced_reason, label_action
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
class _Pending:
    sim_time: int
    state: GreenState
    obs: np.ndarray


class NativeDecisions:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._pending: dict[str, _Pending] = {}
        self._rows: list[tuple[_Pending, str, Action]] = []

    def observe(
        self, sim_time: int, tls_id: str, state: GreenState | None, obs: np.ndarray | None
    ) -> None:
        """Record one light at grid point sim_time; obs is the state vector when green."""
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
            self._rows.append((previous, tls_id, label_action(previous.state.phase_index, seen)))
        if state is not None:
            self._pending[tls_id] = _Pending(sim_time, state, obs)

    def table(self) -> pa.Table:
        rows = sorted(self._rows, key=lambda r: (r[0].sim_time, r[1]))
        n = len(rows)
        dim = rows[0][0].obs.shape[0] if rows else 0
        values = np.concatenate([p.obs for p, _, _ in rows]) if rows else np.zeros(0, np.float32)
        obs = pa.ListArray.from_arrays(
            pa.array(np.arange(n + 1, dtype=np.int32) * dim),
            pa.array(values.astype(np.float32, copy=False)),
        )
        reasons = [forced_reason(p.state.green_elapsed) for p, _, _ in rows]
        columns = {
            "run_id": [self.run_id] * n,
            "sim_time": [p.sim_time for p, _, _ in rows],
            "tls_id": [tls_id for _, tls_id, _ in rows],
            "mode": [Mode.NATIVE.value] * n,
            "obs": obs,
            "action_requested": pa.nulls(n, pa.int8()),
            "action_applied": [int(action) for _, _, action in rows],
            "prob": [1.0] * n,
            "rejected_reason": pa.nulls(n, pa.string()),
            "phase_index": [p.state.phase_index for p, _, _ in rows],
            "green_elapsed": [p.state.green_elapsed for p, _, _ in rows],
            "forced_reason": [None if r is None else r.value for r in reasons],
            "applied_sim_time": pa.nulls(n, pa.float64()),
            "model_version": pa.nulls(n, pa.string()),
        }
        schema = SCHEMAS["signal_decision"]
        return pa.Table.from_arrays(
            [pa.array(columns[f.name], type=f.type) for f in schema], schema=schema
        )
