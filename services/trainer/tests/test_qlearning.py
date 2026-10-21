"""Double DQN and Discrete CQL with per-row discount gamma^n_steps (D-015, D-017).

The required test: a small data set with different k whose learned Q matches the hand-computed
solution. Two states s0 and s1, every action seen:

    s0 KEEP: r = -1.0, back to s0, k = 1      s1 KEEP: r = -0.2, back to s1, k = 1
    s0 NEXT: r = -0.5, to s1,     k = 3      s1 NEXT: r = -0.9, to s0,     k = 3

    V(s1) = max(-0.2 / (1 - 0.9), -0.9 + 0.729 V(s0)) = -2        (KEEP forever)
    Q(s0, NEXT) = -0.5 + 0.729 * (-2) = -1.958                     V(s0) = -1.958
    Q(s0, KEEP) = -1.0 + 0.9 * (-1.958) = -2.7622
    Q(s1, NEXT) = -0.9 + 0.729 * (-1.958) = -2.327382
    Q(s1, KEEP) = -2.0

With gamma instead of gamma^k, Q(s0, NEXT) would be -0.5 + 0.9 * (-2) = -2.3, far off.
"""

from __future__ import annotations

import numpy as np
import pytest

from intellilight_core.config import CoreConfig
from intellilight_core.features import state_dim
from intellilight_core.model import q_values
from intellilight_core.phases import Action
from intellilight_trainer.data import Lessons
from intellilight_trainer.qlearning import QNetwork, to_weights, train_q

P_MAX = 2
DIM = state_dim(P_MAX)
FAST = CoreConfig(learning_rate=3e-3, batch_size=64, target_update_steps=50, gradient_steps=6000,
                  hidden_units=32)  # fmt: skip
EXPECTED = {
    ("s0", Action.KEEP): -2.7622,
    ("s0", Action.NEXT): -1.958,
    ("s1", Action.KEEP): -2.0,
    ("s1", Action.NEXT): -2.327382,
}


def state(name: str) -> np.ndarray:
    v = np.zeros(DIM, dtype=np.float32)
    v[{"s0": 0, "s1": 1, "s2": 2}[name]] = 1.0
    return v


def lessons(rows: list[tuple[str, Action, float, str, int]], repeat: int = 100) -> Lessons:
    rows = rows * repeat
    return Lessons(
        obs=np.stack([state(s) for s, _, _, _, _ in rows]),
        action=np.array([int(a) for _, a, _, _, _ in rows], dtype=np.int64),
        reward=np.array([r for _, _, r, _, _ in rows], dtype=np.float32),
        next_obs=np.stack([state(s2) for _, _, _, s2, _ in rows]),
        n_steps=np.array([k for _, _, _, _, k in rows], dtype=np.int64),
    )


TWO_STATES = [
    ("s0", Action.KEEP, -1.0, "s0", 1),
    ("s0", Action.NEXT, -0.5, "s1", 3),
    ("s1", Action.KEEP, -0.2, "s1", 1),
    ("s1", Action.NEXT, -0.9, "s0", 3),
]


def q_of(weights, name: str) -> np.ndarray:
    return q_values(weights, state(name))


def test_double_dqn_matches_the_hand_computed_q() -> None:
    weights = train_q(lessons(TWO_STATES), "double_dqn", FAST, seed=0)
    for (name, action), expected in EXPECTED.items():
        assert q_of(weights, name)[action] == pytest.approx(expected, abs=0.05), (name, action)
    assert q_of(weights, "s0").argmax() == Action.NEXT
    assert q_of(weights, "s1").argmax() == Action.KEEP


def test_cql_keeps_the_order_and_distrusts_unseen_actions() -> None:
    # s2 only ever kept its green: CQL pushes the never-tried NEXT down (conservative)
    rows = [*TWO_STATES, ("s2", Action.KEEP, -0.3, "s2", 1)]
    cql = train_q(lessons(rows), "discrete_cql", FAST, seed=0)
    dqn = train_q(lessons(rows), "double_dqn", FAST, seed=0)
    assert q_of(cql, "s0").argmax() == Action.NEXT and q_of(cql, "s1").argmax() == Action.KEEP
    gap_cql = q_of(cql, "s2")[Action.KEEP] - q_of(cql, "s2")[Action.NEXT]
    gap_dqn = q_of(dqn, "s2")[Action.KEEP] - q_of(dqn, "s2")[Action.NEXT]
    assert gap_cql > 0.5 and gap_cql > gap_dqn + 0.3
    # The penalty also narrows the gap between two seen actions, and bootstrapping carries that
    # shift, so CQL values are not the Bellman values; only the order and the distrust matter.


def test_numpy_inference_matches_torch() -> None:
    import torch

    torch.manual_seed(3)
    net = QNetwork(DIM, 16)
    states = np.random.default_rng(0).normal(size=(50, DIM)).astype(np.float32)
    with torch.no_grad():
        expected = net(torch.from_numpy(states)).numpy()
    weights = to_weights(net)
    assert [w.shape for w, _ in weights.layers] == [(DIM, 16), (16, 16), (16, 2)]
    assert np.allclose(q_values(weights, states), expected, atol=1e-5)


def test_same_seed_same_model() -> None:
    small = CoreConfig(batch_size=32, target_update_steps=20, gradient_steps=200, hidden_units=16)
    a = train_q(lessons(TWO_STATES, 5), "discrete_cql", small, seed=7)
    b = train_q(lessons(TWO_STATES, 5), "discrete_cql", small, seed=7)
    c = train_q(lessons(TWO_STATES, 5), "discrete_cql", small, seed=8)
    for (wa, ba), (wb, bb) in zip(a.layers, b.layers, strict=True):
        assert np.array_equal(wa, wb) and np.array_equal(ba, bb)
    assert not np.array_equal(a.layers[0][0], c.layers[0][0])


def test_unknown_algorithm() -> None:
    with pytest.raises(ValueError, match="algo"):
        train_q(lessons(TWO_STATES, 1), "sarsa", FAST, seed=0)
