"""PolicyClient in local mode: random policy of generation 0 and epsilon-greedy model (D-027)."""

from uuid import uuid4

import numpy as np
import pytest

from intellilight_core.config import CONFIG
from intellilight_core.features import state_dim
from intellilight_core.ids import Mode
from intellilight_core.model import (
    Bindings,
    MlpWeights,
    ModelMetadata,
    SignatureMismatch,
    save_model,
    state_contract,
)
from intellilight_core.phases import Action
from intellilight_core.storage import LakeLayout
from intellilight_sim_worker.worker.policy import ModelPolicy, RandomPolicy, light_rng, load_policy

P_MAX = 3
OBS = np.zeros(state_dim(P_MAX), dtype=np.float32)


def constant_weights(p_max: int, prefer: Action) -> MlpWeights:
    """A one-layer model whose Q prefers one action whatever the state."""
    w = np.zeros((state_dim(p_max), 2), dtype=np.float32)
    b = np.zeros(2, dtype=np.float32)
    b[prefer] = 1.0
    return MlpWeights([(w, b)])


def publish_model(lake: LakeLayout, version: str, p_max: int, prefer: Action) -> None:
    metadata = ModelMetadata.create(version, 1, "discrete_cql", state_contract(p_max))
    save_model(lake.model_dir(version), constant_weights(p_max, prefer), metadata, Bindings({}))


def test_light_rng_follows_d027() -> None:
    # 8 first bytes of sha256(run_id \0 tls_id), big-endian, one Generator per light
    import hashlib

    digest = hashlib.sha256(b"g0-collect-001\x00T1").digest()
    expected = np.random.default_rng(int.from_bytes(digest[:8], "big")).random(4)
    assert np.array_equal(light_rng("g0-collect-001", "T1").random(4), expected)
    assert light_rng("g1-collect-112", "34").random() != light_rng("g1-collect-1123", "4").random()


def test_random_policy_is_reproducible_per_run_and_light() -> None:
    def draws(run_id: str, tls_id: str) -> list[Action]:
        policy = RandomPolicy(run_id)
        return [policy.act(tls_id, OBS).action for _ in range(50)]

    assert draws("g0-collect-001", "A") == draws("g0-collect-001", "A")
    assert draws("g0-collect-001", "A") != draws("g0-collect-001", "B")
    assert draws("g0-collect-001", "A") != draws("g0-collect-002", "A")


def test_random_policy_next_probability() -> None:
    policy = RandomPolicy("g0-collect-001")
    assert (policy.mode, policy.model_version) == (Mode.RANDOM, None)
    proposals = [policy.act("A", OBS) for _ in range(20_000)]
    p = CONFIG.random_next_prob
    for proposal in proposals:
        expected = p if proposal.action is Action.NEXT else 1 - p
        assert proposal.prob == pytest.approx(expected)
    share = np.mean([proposal.action is Action.NEXT for proposal in proposals])
    assert share == pytest.approx(p, abs=0.02)


def test_lights_draw_from_their_own_stream() -> None:
    # interleaving lights does not change the sequence of each light
    alone = RandomPolicy("g0-collect-001")
    a_alone = [alone.act("A", OBS).action for _ in range(30)]
    mixed = RandomPolicy("g0-collect-001")
    a_mixed = []
    for _ in range(30):
        mixed.act("B", OBS)
        a_mixed.append(mixed.act("A", OBS).action)
    assert a_mixed == a_alone


@pytest.mark.parametrize("prefer", [Action.KEEP, Action.NEXT])
def test_greedy_model_without_exploration(prefer: Action) -> None:
    policy = ModelPolicy("g1-eval-000", constant_weights(P_MAX, prefer), "v1", epsilon=0.0)
    assert (policy.mode, policy.model_version) == (Mode.MODEL, "v1")
    for _ in range(100):
        assert policy.act("A", OBS).action is prefer
        assert policy.act("A", OBS).prob == 1.0


def test_epsilon_greedy_probabilities() -> None:
    eps = 0.3
    policy = ModelPolicy("g1-collect-000", constant_weights(P_MAX, Action.NEXT), "v1", eps)
    proposals = [policy.act("A", OBS) for _ in range(20_000)]
    for proposal in proposals:
        greedy = proposal.action is Action.NEXT
        assert proposal.prob == pytest.approx(1 - eps + eps / 2 if greedy else eps / 2)
    share_keep = np.mean([proposal.action is Action.KEEP for proposal in proposals])
    assert share_keep == pytest.approx(eps / 2, abs=0.02)


def test_model_policy_rejects_a_wrong_state_size() -> None:
    with pytest.raises(ValueError, match="state dim"):
        ModelPolicy("g1-eval-000", constant_weights(2, Action.KEEP), "v1", 0.0).act("A", OBS)


def test_load_policy_reads_the_model_and_checks_it() -> None:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    publish_model(lake, "v2", P_MAX, Action.NEXT)
    policy = load_policy("model", "g2-collect-000", lake, P_MAX, model_version="v2", epsilon=0.1)
    assert isinstance(policy, ModelPolicy) and policy.model_version == "v2"
    with pytest.raises(SignatureMismatch):  # the map computes a 2-phase state, not 3
        load_policy("model", "g2-collect-000", lake, 2, model_version="v2", epsilon=0.1)
    assert isinstance(load_policy("random", "g0-collect-000", lake, P_MAX), RandomPolicy)
    with pytest.raises(ValueError, match="native"):
        load_policy("native", "g0-collect-000", lake, P_MAX)
