import pytest
from pydantic import ValidationError

from intellilight_core.api import ActRequest, ActResponse, ErrorResponse, build_openapi

SIG = "a3f9c1d2e4b5"


def test_documented_request() -> None:
    req = ActRequest.model_validate(
        {"tls_id": "A", "state": [1, 0.45, 0.30, 0.15], "signature": SIG}
    )
    assert req.state == [1.0, 0.45, 0.30, 0.15]
    assert req.sim_time is None


def test_request_with_sim_time() -> None:
    # D-026: Live sends sim_time so auto overrides expire in simulated time
    req = ActRequest.model_validate(
        {"tls_id": "A", "state": [1.0], "signature": SIG, "sim_time": 600}
    )
    assert req.sim_time == 600


@pytest.mark.parametrize(
    "payload",
    [
        {"tls_id": "", "state": [1.0], "signature": SIG},
        {"tls_id": "A", "state": [], "signature": SIG},
        {"tls_id": "A", "state": [float("nan")], "signature": SIG},
        {"tls_id": "A", "state": [1.0], "signature": "a3f9c1"},
        {"tls_id": "A", "state": [1.0], "signature": SIG, "extra": 1},
        {"tls_id": "A", "state": [1.0], "signature": SIG, "sim_time": -5},
        {"tls_id": "A", "state": [1.0], "signature": SIG, "sim_time": 600.5},
    ],
)
def test_bad_requests(payload: dict) -> None:
    with pytest.raises(ValidationError):
        ActRequest.model_validate(payload)


def test_documented_response() -> None:
    resp = ActResponse.model_validate(
        {"action": "NEXT", "source": "model", "prob": 0.95, "model_version": "v3"}
    )
    assert resp.action == "NEXT"


@pytest.mark.parametrize("source", ["binding", "override"])
def test_native_response(source: str) -> None:
    resp = ActResponse(action="NATIVE", source=source, prob=1.0, model_version=None)
    assert resp.prob == 1.0


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "NATIVE", "source": "binding", "prob": 0.5, "model_version": None},
        {"action": "NATIVE", "source": "model", "prob": 1.0, "model_version": "v3"},
        {"action": "KEEP", "source": "override", "prob": 1.0, "model_version": None},
        {"action": "KEEP", "source": "model", "prob": 0.95, "model_version": None},
        {"action": "KEEP", "source": "explore", "prob": 0.0, "model_version": "v3"},
        {"action": "WAIT", "source": "model", "prob": 1.0, "model_version": "v3"},
    ],
)
def test_inconsistent_responses(payload: dict) -> None:
    with pytest.raises(ValidationError):
        ActResponse.model_validate(payload)


def test_error_codes() -> None:
    assert ErrorResponse(error="signature_mismatch", detail="x").error == "signature_mismatch"
    with pytest.raises(ValidationError):
        ErrorResponse(error="boom", detail="x")


def test_openapi_document() -> None:
    doc = build_openapi()
    assert doc["openapi"].startswith("3.1")
    post = doc["paths"]["/v1/act"]["post"]
    assert set(post["responses"]) == {"200", "409", "422"}
    body = post["requestBody"]["content"]["application/json"]["schema"]
    assert body == {"$ref": "#/components/schemas/ActRequest"}
    assert {"ActRequest", "ActResponse", "ErrorResponse"} <= set(doc["components"]["schemas"])
    request = doc["components"]["schemas"]["ActRequest"]
    assert "sim_time" in request["properties"]
    assert "sim_time" not in request["required"]
