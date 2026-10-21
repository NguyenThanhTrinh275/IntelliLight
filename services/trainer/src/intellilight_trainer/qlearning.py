"""Offline Double DQN and Discrete CQL in PyTorch (architecture: Thiết kế RL, D-017, D-040).

Every lesson is discounted by its own gamma^n_steps: target = R + gamma^k * Q_target(s', a*)
with a* = argmax_a Q_online(s', a) (Double DQN). Discrete CQL adds
alpha * (logsumexp_a Q(s, a) - Q(s, a_data)), which pushes down actions the data never tried.
The network is re-initialised from the seed every generation, so a model can be rebuilt.
"""

from __future__ import annotations

import copy

import numpy as np
import torch
from torch import nn

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.model import Algo, MlpWeights
from intellilight_core.phases import Action

from .data import Lessons

ALGOS: tuple[Algo, ...] = ("double_dqn", "discrete_cql")


class QNetwork(nn.Module):
    """MLP state -> hidden -> hidden -> Q(KEEP), Q(NEXT), ReLU; the model.npz layout."""

    def __init__(self, state_dim: int, hidden: int) -> None:
        super().__init__()
        self.layers = nn.Sequential(
            nn.Linear(state_dim, hidden),
            nn.ReLU(),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Linear(hidden, len(Action)),
        )

    def forward(self, state: torch.Tensor) -> torch.Tensor:
        return self.layers(state)


def to_weights(net: QNetwork) -> MlpWeights:
    """The numpy weights of model.npz: W_i is (in, out), as intellilight_core.model.q_values."""
    linears = [m for m in net.layers if isinstance(m, nn.Linear)]
    return MlpWeights(
        [
            (
                lin.weight.detach().cpu().numpy().T.astype(np.float32).copy(),
                lin.bias.detach().cpu().numpy().astype(np.float32).copy(),
            )
            for lin in linears
        ]
    )


def train_q(data: Lessons, algo: str, config: CoreConfig = CONFIG, seed: int = 0) -> MlpWeights:
    if algo not in ALGOS:
        raise ValueError(f"algo must be one of {ALGOS}, got {algo!r}")
    if not len(data):
        raise ValueError("no lessons to learn from")
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    obs = torch.from_numpy(data.obs)
    action = torch.from_numpy(data.action)
    reward = torch.from_numpy(data.reward)
    next_obs = torch.from_numpy(data.next_obs)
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
        q = online(obs[idx])
        q_data = q.gather(1, action[idx].unsqueeze(1)).squeeze(1)
        with torch.no_grad():
            best = online(next_obs[idx]).argmax(dim=1, keepdim=True)
            y = reward[idx] + discount[idx] * target(next_obs[idx]).gather(1, best).squeeze(1)
        loss = huber(q_data, y)
        if algo == "discrete_cql":
            loss = loss + config.cql_alpha * (torch.logsumexp(q, dim=1) - q_data).mean()
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        if (step + 1) % config.target_update_steps == 0:
            target.load_state_dict(online.state_dict())
    return to_weights(online)
