"""Fitted Q Evaluation of a candidate on Live logs (architecture: Bốn thay đổi; D-017, D-024).

Before the exam, FQE estimates what the candidate's greedy policy pi would earn on the states of
the Live rounds: Q is fitted to R + gamma^k Q_target(s', pi(s')) with the network and per-row
discount of the Trainer, and the value is the mean of Q(s, pi(s)) over the lessons' states, the
definition of run_kpi.discounted_return (D-024). It is set beside the exam result, never instead
of it. The result goes to models/<version>/fqe.json, next to the model it judges; the model
files themselves are never rewritten (D-025).
"""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass

import numpy as np
import torch
from torch import nn

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.model import METADATA_FILE, MODEL_FILE, MlpWeights, ModelMetadata, q_values
from intellilight_core.phases import Action
from intellilight_core.storage import LakeLayout, join, read_bytes, write_bytes

from .data import Lessons, load_lessons
from .qlearning import QNetwork, to_weights

FQE_FILE = "fqe.json"


@dataclass(frozen=True)
class FqeResult:
    version: str
    generation: int
    value: float | None  # None without live lessons
    lessons: int
    generations: list[int]
    source: str = "live"


def greedy(policy: MlpWeights, obs: np.ndarray) -> np.ndarray:
    """pi(s) for a batch, as Policy Service chooses: NEXT only when strictly better."""
    q = q_values(policy, obs)
    return (q[:, Action.NEXT] > q[:, Action.KEEP]).astype(np.int64)


def fit_fqe(
    data: Lessons, policy: MlpWeights, config: CoreConfig = CONFIG, seed: int = 0
) -> MlpWeights:
    if not len(data):
        raise ValueError("no lessons to evaluate on")
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    obs = torch.from_numpy(data.obs)
    action = torch.from_numpy(data.action)
    reward = torch.from_numpy(data.reward)
    next_obs = torch.from_numpy(data.next_obs)
    pi_next = torch.from_numpy(greedy(policy, data.next_obs))
    discount = torch.from_numpy(
        (config.gamma ** data.n_steps.astype(np.float64)).astype(np.float32)
    )

    online = QNetwork(data.dim, config.hidden_units)
    target = copy.deepcopy(online)
    target.requires_grad_(False)
    optimizer = torch.optim.Adam(online.parameters(), lr=config.learning_rate)
    huber = nn.SmoothL1Loss()
    for step in range(config.gradient_steps):
        idx = torch.from_numpy(rng.integers(0, len(data), size=config.batch_size))
        q_data = online(obs[idx]).gather(1, action[idx].unsqueeze(1)).squeeze(1)
        with torch.no_grad():
            nxt = target(next_obs[idx]).gather(1, pi_next[idx].unsqueeze(1)).squeeze(1)
            y = reward[idx] + discount[idx] * nxt
        loss = huber(q_data, y)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        if (step + 1) % config.target_update_steps == 0:
            target.load_state_dict(online.state_dict())
    return to_weights(online)


def policy_value(q: MlpWeights, policy: MlpWeights, obs: np.ndarray) -> float:
    """Mean of Q(s, pi(s)) over the states."""
    chosen = greedy(policy, obs)
    return float(np.take_along_axis(q_values(q, obs), chosen[:, None], axis=1).mean())


def run_fqe(
    lake: LakeLayout,
    generation: int,
    version: str,
    config: CoreConfig = CONFIG,
    seed: int | None = None,
) -> FqeResult:
    """FQE of models/<version>/ on the live lessons the candidate of `generation` could learn
    from; writes models/<version>/fqe.json."""
    out = lake.model_dir(version)
    ModelMetadata.model_validate_json(read_bytes(join(out, METADATA_FILE)))  # the model exists
    policy = MlpWeights.from_npz(read_bytes(join(out, MODEL_FILE)))
    try:
        data, used = load_lessons(lake, generation, config, source="live")
    except FileNotFoundError:
        result = FqeResult(version, generation, None, 0, [])
    else:
        q = fit_fqe(data, policy, config, seed=generation if seed is None else seed)
        result = FqeResult(version, generation, policy_value(q, policy, data.obs), len(data), used)
    write_bytes(join(out, FQE_FILE), json.dumps(asdict(result)).encode())
    return result
