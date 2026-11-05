"""Fitted Q Evaluation of a candidate on Live logs (architecture: Bốn thay đổi; D-017, D-024).

FQE learns Q of a fixed policy pi, not of the best one: target = R + gamma^k Q(s', pi(s')). On the
two-state data set of test_qlearning, with pi(s0) = KEEP and pi(s1) = NEXT (not the best policy):

    V(s0) = -1.0 + 0.9 V(s0)                     = -10           (KEEP forever)
    V(s1) = Q(s1, NEXT) = -0.9 + 0.729 V(s0)     = -8.19
    Q(s0, NEXT) = -0.5 + 0.729 V(s1)             = -6.47051
    Q(s1, KEEP) = -0.2 + 0.9 V(s1)               = -7.571

The value of pi on the data is the mean of Q(s, pi(s)) over its states, as discounted_return of
the exam averages over decision points (D-024).
"""

from __future__ import annotations

import json
from uuid import uuid4

import numpy as np
import pyarrow as pa
import pytest

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.features import state_dim
from intellilight_core.model import Bindings, MlpWeights, ModelMetadata, q_values, save_model
from intellilight_core.model import state_contract as contract
from intellilight_core.phases import Action
from intellilight_core.schema import GOLD_SCHEMAS
from intellilight_core.storage import LakeLayout, join, mark_success, read_bytes, write_parquet
from intellilight_trainer.data import Lessons
from intellilight_trainer.fqe import FQE_FILE, fit_fqe, policy_value, run_fqe

P_MAX = 2
DIM = state_dim(P_MAX)
FAST = CoreConfig(learning_rate=3e-3, batch_size=64, target_update_steps=50, gradient_steps=6000,
                  hidden_units=32)  # fmt: skip
# the data set of test_qlearning: (state, action, reward, next state, k)
TWO_STATES = [
    ("s0", Action.KEEP, -1.0, "s0", 1),
    ("s0", Action.NEXT, -0.5, "s1", 3),
    ("s1", Action.KEEP, -0.2, "s1", 1),
    ("s1", Action.NEXT, -0.9, "s0", 3),
]
V0, V1 = -10.0, -8.19
EXPECTED = {
    ("s0", Action.KEEP): V0,
    ("s0", Action.NEXT): -6.47051,
    ("s1", Action.KEEP): -7.571,
    ("s1", Action.NEXT): V1,
}


def state(name: str) -> np.ndarray:
    v = np.zeros(DIM, dtype=np.float32)
    v[{"s0": 0, "s1": 1}[name]] = 1.0
    return v


def lessons(rows: list, repeat: int = 100) -> Lessons:
    rows = rows * repeat
    return Lessons(
        obs=np.stack([state(s) for s, _, _, _, _ in rows]),
        action=np.array([int(a) for _, a, _, _, _ in rows], dtype=np.int64),
        reward=np.array([r for _, _, r, _, _ in rows], dtype=np.float32),
        next_obs=np.stack([state(s2) for _, _, _, s2, _ in rows]),
        n_steps=np.array([k for _, _, _, _, k in rows], dtype=np.int64),
    )


def _policy() -> MlpWeights:
    """Linear Q whose greedy choice is KEEP in s0 and NEXT in s1."""
    w = np.zeros((DIM, 2), np.float32)
    w[0, Action.KEEP], w[1, Action.NEXT] = 1.0, 1.0
    return MlpWeights([(w, np.zeros(2, np.float32))])


def test_fqe_matches_the_hand_computed_q_of_the_policy() -> None:
    data = lessons(TWO_STATES)
    q = fit_fqe(data, _policy(), FAST.model_copy(update={"gradient_steps": 12000}), seed=0)
    for (name, action), expected in EXPECTED.items():
        got = q_values(q, state(name))[action]
        assert got == pytest.approx(expected, abs=0.2), (name, action)
    # every state appears equally often in TWO_STATES
    assert policy_value(q, _policy(), data.obs) == pytest.approx((V0 + V1) / 2, abs=0.2)


def _transitions(lake: LakeLayout, generation: int, rows: list[tuple[str, str, int]]) -> None:
    """(source, state name, sim_time) rows of the two-state chain."""
    table = []
    for i, (source, _name, t) in enumerate(rows):
        s, a, r, s2, k = TWO_STATES[i % len(TWO_STATES)]
        table.append({"run_id": f"g{generation}-{'live' if source == 'live' else 'collect'}-000",
                      "tls_id": "A", "sim_time": t, "obs": state(s).tolist(),
                      "action_applied": int(a), "reward": r, "next_state": state(s2).tolist(),
                      "dt": 5 * k, "n_steps": k, "mode": "model", "prob": 0.95,
                      "source": source})  # fmt: skip
    out = lake.gold_dir("transitions", generation)
    write_parquet("transitions", pa.Table.from_pylist(table, schema=GOLD_SCHEMAS["transitions"]),
                  out)  # fmt: skip
    mark_success(out)


def _candidate(lake: LakeLayout) -> None:
    metadata = ModelMetadata.create("v2", 2, "discrete_cql", contract(P_MAX))
    save_model(lake.model_dir("v2"), _policy(), metadata, Bindings({"A": "model"}))


def test_run_fqe_uses_live_lessons_only_and_writes_beside_the_model() -> None:
    lake = LakeLayout(f"memory://fqe-{uuid4().hex}")
    _candidate(lake)
    start, _ = CONFIG.measure_window
    live = [("live", "", start + 5 * i) for i in range(400)]
    sim = [("sim", "", start + 5 * i) for i in range(400)]
    _transitions(lake, 0, sim)
    _transitions(lake, 1, live + sim)
    result = run_fqe(lake, 2, "v2", FAST.model_copy(update={"gradient_steps": 12000}))
    assert result.lessons == 400 and result.generations == [1]  # generation 0 has no live row
    assert result.value == pytest.approx((V0 + V1) / 2, abs=0.25)
    stored = json.loads(read_bytes(join(lake.model_dir("v2"), FQE_FILE)))
    assert stored == {"version": "v2", "generation": 2, "value": result.value, "lessons": 400,
                      "generations": [1], "source": "live"}  # fmt: skip


def test_without_live_lessons_the_value_is_null() -> None:
    lake = LakeLayout(f"memory://fqe-{uuid4().hex}")
    _candidate(lake)
    _transitions(lake, 1, [("sim", "", 900 + 5 * i) for i in range(40)])
    result = run_fqe(lake, 2, "v2", FAST)
    assert (result.value, result.lessons) == (None, 0)
    assert json.loads(read_bytes(join(lake.model_dir("v2"), FQE_FILE)))["value"] is None
