"""PolicyClient: state in, action and the probability of choosing it out (architecture: Ba bộ
phận bên trong worker, Chính sách theo thế hệ).

Local mode only: the random policy of generation 0 and a model read from model.npz with
epsilon-greedy exploration. Remote mode (Policy Service, Live Simulator) comes with milestone 9.
Each light draws from its own numpy Generator, seeded by the first 8 bytes (big-endian) of
sha256(run_id \\0 tls_id), so a rerun of a run makes the same choices (D-027, D-039).
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from intellilight_core.config import CONFIG
from intellilight_core.ids import Mode
from intellilight_core.model import (
    Bindings,
    LoadedModel,
    MlpWeights,
    compute_signature,
    greedy_action,
    load_model,
    q_values,
    state_contract,
)
from intellilight_core.phases import Action
from intellilight_core.storage import LakeLayout


def light_rng(run_id: str, tls_id: str) -> np.random.Generator:
    digest = hashlib.sha256(f"{run_id}\0{tls_id}".encode()).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "big"))


@dataclass(frozen=True)
class Proposal:
    action: Action
    prob: float  # probability that the policy chose this action


class PolicyClient(ABC):
    mode: Mode
    model_version: str | None = None

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._rngs: dict[str, np.random.Generator] = {}

    def rng(self, tls_id: str) -> np.random.Generator:
        if tls_id not in self._rngs:
            self._rngs[tls_id] = light_rng(self.run_id, tls_id)
        return self._rngs[tls_id]

    @abstractmethod
    def act(self, tls_id: str, obs: np.ndarray) -> Proposal:
        """The action for a light at a decision point; never called at forced points (D-016)."""


class RandomPolicy(PolicyClient):
    """Generation 0: NEXT with probability random_next_prob once past min green."""

    mode = Mode.RANDOM

    def __init__(self, run_id: str, next_prob: float = CONFIG.random_next_prob) -> None:
        super().__init__(run_id)
        self.next_prob = next_prob

    def act(self, tls_id: str, obs: np.ndarray) -> Proposal:
        if self.rng(tls_id).random() < self.next_prob:
            return Proposal(Action.NEXT, self.next_prob)
        return Proposal(Action.KEEP, 1.0 - self.next_prob)


class ModelPolicy(PolicyClient):
    """Greedy on the model's Q; with probability epsilon a uniformly random action instead."""

    mode = Mode.MODEL

    def __init__(
        self,
        run_id: str,
        weights: MlpWeights,
        version: str,
        epsilon: float,
        bindings: Bindings | None = None,
    ) -> None:
        super().__init__(run_id)
        self.bindings = bindings  # which lights the model controls (models/<version>/bindings.json)
        if not 0 <= epsilon <= 1:
            raise ValueError(f"epsilon must be in [0, 1], got {epsilon}")
        self.weights = weights
        self.model_version = version
        self.epsilon = epsilon

    def act(self, tls_id: str, obs: np.ndarray) -> Proposal:
        self.weights.check_input_dim(obs.shape[0])
        greedy = greedy_action(q_values(self.weights, obs))
        action = greedy
        if self.epsilon > 0:  # epsilon = 0 (exam, final test) draws nothing
            rng = self.rng(tls_id)
            if rng.random() < self.epsilon:
                action = Action(int(rng.integers(len(Action))))
        explore = self.epsilon / len(Action)
        return Proposal(action, (1.0 - self.epsilon + explore) if action is greedy else explore)


def load_policy(
    policy: str,
    run_id: str,
    lake: LakeLayout,
    p_max: int,
    model_version: str | None = None,
    epsilon: float = 0.0,
) -> PolicyClient:
    """The local PolicyClient of a run; a model must match the map's state contract."""
    if policy == "random":
        return RandomPolicy(run_id)
    if policy == "model":
        if model_version is None:
            raise ValueError("a model run needs model_version")
        model: LoadedModel = load_model(
            lake.model_dir(model_version), compute_signature(state_contract(p_max))
        )
        if model.metadata.version != model_version:
            raise ValueError(f"models/{model_version} holds metadata of {model.metadata.version}")
        return ModelPolicy(run_id, model.weights, model_version, epsilon, model.bindings)
    raise ValueError(f"no PolicyClient for policy {policy!r}; native runs keep native programs")
