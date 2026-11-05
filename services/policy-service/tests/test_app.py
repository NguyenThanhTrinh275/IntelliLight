"""POST /v1/act (architecture: Policy Service; D-010, D-026, D-043): the contract, the order of
the checks, hot reload of models/current.json, overrides and safe exploration."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient

from intellilight_core.api import ACT_PATH, ActRequest, ActResponse
from intellilight_core.model import (
    Bindings,
    CurrentPointer,
    MlpWeights,
    ModelMetadata,
    compute_signature,
    save_model,
    state_contract,
)
from intellilight_core.storage import LakeLayout, write_bytes
from intellilight_policy_service.app import Policy, create_app
from intellilight_policy_service.models import ModelStore
from intellilight_policy_service.overrides import Override, OverrideCache

P_MAX = 2
DIM = state_contract(P_MAX).state_dim  # 13
SIGNATURE = compute_signature(state_contract(P_MAX))
NOW = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)


def _weights(next_bias: float) -> MlpWeights:
    """Q(KEEP) = 0 and Q(NEXT) = queue_max of the next phase - of the current one + bias."""
    w = np.zeros((DIM, 2), np.float32)
    w[1, 1], w[6, 1] = -1.0, 1.0  # queue_max is feature 1 of each phase block of 5
    return MlpWeights([(w, np.array([0.0, next_bias], np.float32))])


def _state(queue_now: float, queue_next: float) -> list[float]:
    s = [0.0] * DIM
    s[0], s[1], s[5], s[6] = 1.0, queue_now, 1.0, queue_next
    return s


def _publish(lake: LakeLayout, version: str, next_bias: float = 0.0, current: bool = True) -> None:
    generation = int(version[1:])
    metadata = ModelMetadata.create(version, generation, "discrete_cql", state_contract(P_MAX))
    bindings = Bindings({"A": "model", "B": "model", "N": "native"})
    save_model(lake.model_dir(version), _weights(next_bias), metadata, bindings)
    if current:
        pointer = CurrentPointer(version=version, generation=generation, promoted_at=NOW)
        write_bytes(lake.current_pointer(), pointer.model_dump_json().encode())


@pytest.fixture
def lake() -> LakeLayout:
    return LakeLayout(f"memory://ps-{uuid4().hex}")


def _client(
    lake: LakeLayout,
    pinned: str | None = None,
    epsilon: float = 0.0,
    overrides: list[Override] | None = None,
    seed: int = 0,
) -> tuple[TestClient, Policy]:
    store = ModelStore(lake, pinned=pinned)
    store.refresh()
    cache = OverrideCache(None if overrides is None else (lambda: overrides))
    cache.refresh(NOW)
    policy = Policy(store, cache, epsilon, np.random.default_rng(seed), clock=lambda: NOW)
    return TestClient(create_app(policy)), policy


def _act(client: TestClient, tls_id: str = "A", state=None, **extra):
    body = {"tls_id": tls_id, "state": _state(0.1, 0.6) if state is None else state,
            "signature": SIGNATURE, **extra}  # fmt: skip
    return client.post(ACT_PATH, json=body)


def test_openapi_is_the_contract(lake: LakeLayout) -> None:
    client, _ = _client(lake)
    golden = files("intellilight_core") / "contracts" / "policy_service.openapi.json"
    assert client.get("/openapi.json").json() == json.loads(golden.read_text())


def test_native_serves_while_no_model_is_current(lake: LakeLayout) -> None:
    client, _ = _client(lake)
    r = _act(client)
    assert r.status_code == 200
    assert r.json() == {"action": "NATIVE", "source": "binding", "prob": 1.0, "model_version": None}


@pytest.mark.parametrize(("queues", "action"), [((0.1, 0.6), "NEXT"), ((0.6, 0.1), "KEEP")])
def test_the_current_model_answers_greedily(lake: LakeLayout, queues, action: str) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake)
    r = _act(client, state=_state(*queues), sim_time=600)
    assert r.status_code == 200
    assert r.json() == {"action": action, "source": "model", "prob": 1.0, "model_version": "v3"}
    ActResponse.model_validate(r.json())


def test_lights_bound_native_or_unknown_get_native(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake)
    for tls_id in ("N", "not-in-bindings"):
        assert _act(client, tls_id).json() == {
            "action": "NATIVE", "source": "binding", "prob": 1.0, "model_version": None,
        }  # fmt: skip


def test_signature_mismatch_is_409(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake)
    r = _act(client, signature=compute_signature(state_contract(3)))
    assert r.status_code == 409
    assert r.json()["error"] == "signature_mismatch"


def test_signature_is_checked_before_bindings(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake)
    assert _act(client, "N", signature="0" * 12).status_code == 409


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"state": [0.0] * (DIM + 5)}, "bad_state_dim"),
        ({"signature": "not-hex"}, "invalid_request"),
        ({"sim_time": -5}, "invalid_request"),
        ({"extra": 1}, "invalid_request"),
    ],
)
def test_malformed_requests_are_422(lake: LakeLayout, body: dict, error: str) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake)
    r = _act(client, **body)
    assert r.status_code == 422
    assert set(r.json()) == {"error", "detail"} and r.json()["error"] == error


def test_a_body_that_is_not_json_is_422(lake: LakeLayout) -> None:
    client, _ = _client(lake)
    r = client.post(ACT_PATH, content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"] == "invalid_request"


def test_hot_reload_follows_current_json(lake: LakeLayout) -> None:
    _publish(lake, "v3", next_bias=-5.0)  # v3 always keeps
    client, policy = _client(lake)
    assert _act(client).json()["action"] == "KEEP"
    _publish(lake, "v4", next_bias=+5.0)  # v4 always switches
    assert policy.store.refresh() is True
    assert policy.store.refresh() is False  # same version: nothing reloaded
    assert _act(client).json() == {"action": "NEXT", "source": "model", "prob": 1.0,
                                   "model_version": "v4"}  # fmt: skip


def test_a_broken_model_keeps_the_one_in_memory(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, policy = _client(lake)
    write_bytes(lake.current_pointer(), CurrentPointer(
        version="v9", generation=9, promoted_at=NOW).model_dump_json().encode())  # fmt: skip
    assert policy.store.refresh() is False  # models/v9/ does not exist
    assert _act(client).json()["model_version"] == "v3"


def test_a_pinned_version_ignores_current_json(lake: LakeLayout) -> None:
    # kind and tests only: v1 was rejected, so no current.json exists (D-043)
    _publish(lake, "v1", current=False)
    client, policy = _client(lake, pinned="v1")
    assert policy.store.pinned == "v1"
    assert _act(client).json()["model_version"] == "v1"
    _publish(lake, "v2")  # a promotion does not move a pinned service
    policy.store.refresh()
    assert _act(client).json()["model_version"] == "v1"


def test_overrides_return_native(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    later = NOW + timedelta(minutes=5)
    overrides = [
        Override("A", "manual", until=later, until_sim_time=None),
        Override("B", "jam", until=None, until_sim_time=1200),
    ]
    client, _ = _client(lake, overrides=overrides)
    native = {"action": "NATIVE", "source": "override", "prob": 1.0, "model_version": None}
    assert _act(client, "A").json() == native
    assert _act(client, "B", sim_time=1195).json() == native
    assert _act(client, "B").json() == native  # no sim_time: cannot tell, stay safe
    assert _act(client, "B", sim_time=1200).json()["source"] == "model"  # expired


def test_an_expired_manual_override_ends(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake, overrides=[Override("A", "manual", NOW, None)])
    assert _act(client, "A").json()["source"] == "model"


def test_safe_exploration_flips_with_epsilon_live(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    _, policy = _client(lake, epsilon=0.05, seed=1)
    request = ActRequest(tls_id="A", state=_state(0.1, 0.6), signature=SIGNATURE)
    answers = [policy.act(request).model_dump() for _ in range(4000)]
    explore = [a for a in answers if a["source"] == "explore"]
    model = [a for a in answers if a["source"] == "model"]
    assert len(explore) + len(model) == 4000
    assert 150 <= len(explore) <= 250  # about 5 %
    assert {a["action"] for a in explore} == {"KEEP"}  # always the other action
    assert all(a["prob"] == pytest.approx(0.05) for a in explore)
    assert {a["action"] for a in model} == {"NEXT"}
    assert all(a["prob"] == pytest.approx(0.95) for a in model)


def test_no_exploration_on_overridden_or_native_lights(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake, epsilon=1.0, overrides=[Override("A", "manual", None, None)])
    assert _act(client, "A").json()["source"] == "override"
    assert _act(client, "N").json()["source"] == "binding"
    assert _act(client, "B").json()["source"] == "explore"


def test_metrics_and_health(lake: LakeLayout) -> None:
    _publish(lake, "v3")
    client, _ = _client(lake)
    _act(client)
    _act(client, signature="0" * 12)
    assert client.get("/healthz").json() == {"model_version": "v3", "pinned": False}
    text = client.get("/metrics").text
    assert "act_latency_seconds_count 2.0" in text
    assert 'act_responses_total{source="model"} 1.0' in text
    assert 'act_errors_total{error="signature_mismatch"} 1.0' in text
    assert "overrides_stale_seconds 0.0" in text


def test_only_the_contract_path_is_documented(lake: LakeLayout) -> None:
    client, _ = _client(lake)
    assert list(client.get("/openapi.json").json()["paths"]) == [ACT_PATH]
