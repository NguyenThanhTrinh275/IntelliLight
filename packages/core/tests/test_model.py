import json

import fsspec
import numpy as np
import pytest
from pydantic import ValidationError

from intellilight_core.features import state_dim
from intellilight_core.model import (
    Bindings,
    CurrentPointer,
    MlpWeights,
    ModelMetadata,
    SignatureMismatch,
    compute_signature,
    greedy_action,
    load_model,
    q_values,
    read_current,
    save_model,
    state_contract,
)
from intellilight_core.phases import Action


def random_weights(p_max: int, hidden: int = 8, seed: int = 0) -> MlpWeights:
    rng = np.random.default_rng(seed)
    sizes = [state_dim(p_max), hidden, hidden, 2]
    return MlpWeights(
        [
            (rng.normal(size=(a, b)).astype(np.float32), rng.normal(size=b).astype(np.float32))
            for a, b in zip(sizes, sizes[1:], strict=False)
        ]
    )


def test_signature_is_stable_and_short() -> None:
    contract = state_contract(3)
    assert compute_signature(contract) == compute_signature(state_contract(3))
    assert len(compute_signature(contract)) == 12
    assert compute_signature(contract) != compute_signature(state_contract(4))


def test_signature_ignores_version_generation_and_algo() -> None:
    a = ModelMetadata.create("v1", 1, "discrete_cql", state_contract(3))
    b = ModelMetadata.create("v7", 7, "double_dqn", state_contract(3))
    assert a.signature == b.signature


def test_signature_changes_with_feature_order() -> None:
    contract = state_contract(3)
    reordered = contract.model_copy(
        update={"feature_order": tuple(reversed(contract.feature_order))}
    )
    assert compute_signature(reordered) != compute_signature(contract)


def test_contract_matches_features_module() -> None:
    contract = state_contract(3)
    assert contract.feature_order[-1] == "downstream_occupancy"
    assert contract.phase_rotation == "current_first"
    assert contract.norm.max_green_s == 120
    assert contract.state_dim == 18


def test_metadata_rejects_tampered_signature() -> None:
    data = ModelMetadata.create("v3", 3, "discrete_cql", state_contract(3)).model_dump(mode="json")
    data["signature"] = "000000000000"
    with pytest.raises(ValidationError):
        ModelMetadata.model_validate(data)


def test_metadata_json_shape() -> None:
    meta = ModelMetadata.create("v3", 3, "discrete_cql", state_contract(3))
    data = json.loads(meta.model_dump_json())
    assert set(data) == {
        "version",
        "generation",
        "algo",
        "p_max",
        "feature_order",
        "global_features",
        "phase_rotation",
        "norm",
        "signature",
    }


def test_q_values_match_hand_computation() -> None:
    w0 = np.array([[1.0, -1.0], [0.5, 2.0]], dtype=np.float32)
    b0 = np.array([0.0, 0.5], dtype=np.float32)
    w1 = np.eye(2, dtype=np.float32)
    b1 = np.array([-1.0, 0.0], dtype=np.float32)
    w2 = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    b2 = np.array([0.1, -0.1], dtype=np.float32)
    weights = MlpWeights([(w0, b0), (w1, b1), (w2, b2)])
    x = np.array([2.0, 1.0], dtype=np.float32)
    # h0 = relu([2.5, 0.5]) ; h1 = relu([1.5, 0.5]) ; q = [1.6, 0.4]
    np.testing.assert_allclose(q_values(weights, x), [1.6, 0.4], rtol=1e-6)
    batch = np.stack([x, x])
    assert q_values(weights, batch).shape == (2, 2)


def test_greedy_action_prefers_keep_on_tie() -> None:
    assert greedy_action(np.array([0.3, 0.3])) is Action.KEEP
    assert greedy_action(np.array([0.3, 0.4])) is Action.NEXT
    assert greedy_action(np.array([0.5, 0.4])) is Action.KEEP


def test_weights_reject_bad_shapes() -> None:
    w = random_weights(3)
    w0, b0 = w.layers[0]
    with pytest.raises(ValueError):
        MlpWeights([(w0, b0[:-1]), *w.layers[1:]])
    with pytest.raises(ValueError):
        MlpWeights([*w.layers[:-1], (np.zeros((8, 3), np.float32), np.zeros(3, np.float32))])
    with pytest.raises(ValueError):
        w.check_input_dim(state_dim(4))


def test_save_and_load_round_trip() -> None:
    root = "memory://lake/models/v3"
    meta = ModelMetadata.create("v3", 3, "discrete_cql", state_contract(3))
    weights = random_weights(3)
    bindings = Bindings({"A": "model", "S": "native"})
    save_model(root, weights, meta, bindings)
    fs = fsspec.filesystem("memory")
    assert sorted(p.rsplit("/", 1)[-1] for p in fs.ls("/lake/models/v3", detail=False)) == [
        "bindings.json",
        "metadata.json",
        "model.npz",
    ]
    loaded = load_model(root, expected_signature=compute_signature(state_contract(3)))
    assert loaded.metadata == meta
    assert loaded.bindings.root == {"A": "model", "S": "native"}
    x = np.zeros(state_dim(3), dtype=np.float32)
    np.testing.assert_allclose(q_values(loaded.weights, x), q_values(weights, x))


def test_load_rejects_signature_mismatch() -> None:
    root = "memory://lake/models/v4"
    meta = ModelMetadata.create("v4", 4, "discrete_cql", state_contract(3))
    save_model(root, random_weights(3), meta, Bindings({"A": "model"}))
    with pytest.raises(SignatureMismatch):
        load_model(root, expected_signature=compute_signature(state_contract(4)))


def test_save_rejects_weights_not_matching_metadata() -> None:
    meta = ModelMetadata.create("v5", 5, "discrete_cql", state_contract(3))
    with pytest.raises(ValueError):
        save_model("memory://lake/models/v5", random_weights(4), meta, Bindings({}))


def test_bindings_only_accept_model_or_native() -> None:
    with pytest.raises(ValidationError):
        Bindings({"A": "random"})


def test_current_pointer() -> None:
    pointer = CurrentPointer.model_validate(
        {"version": "v3", "generation": 3, "promoted_at": "2026-11-20T10:00:00Z"}
    )
    assert pointer.version == "v3"


def test_read_current_is_none_while_native_serves() -> None:
    from uuid import uuid4

    from intellilight_core.storage import LakeLayout, write_bytes

    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    assert read_current(lake) is None  # before the first promotion native is current
    pointer = CurrentPointer.model_validate(
        {"version": "v1", "generation": 1, "promoted_at": "2026-10-23T10:00:00Z"}
    )
    write_bytes(lake.current_pointer(), pointer.model_dump_json().encode())
    assert read_current(lake) == pointer
