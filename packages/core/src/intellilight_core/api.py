"""Policy Service contract: POST /v1/act (D-010, D-026).

The FastAPI app in services/policy-service must serve exactly build_openapi()'s paths.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import models_json_schema

API_VERSION = "1"
ACT_PATH = "/v1/act"

NATIVE_SOURCES = ("binding", "override")


class ActRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    tls_id: str = Field(min_length=1)
    state: list[float] = Field(min_length=1)
    signature: str = Field(
        pattern=r"^[0-9a-f]{12}$", description="compute_signature() of the caller"
    )
    sim_time: int | None = Field(
        default=None,
        ge=0,
        description="Simulated time of the caller, compared with overrides.until_sim_time",
    )


class ActResponse(BaseModel):
    """KEEP/NEXT from the model (source model or explore), or NATIVE from bindings/overrides."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["KEEP", "NEXT", "NATIVE"]
    source: Literal["model", "explore", "binding", "override"]
    prob: float = Field(gt=0, le=1, description="Probability the policy chose this action")
    model_version: str | None

    @model_validator(mode="after")
    def _consistent(self) -> ActResponse:
        native = self.source in NATIVE_SOURCES
        if native != (self.action == "NATIVE"):
            raise ValueError("NATIVE is returned exactly when source is binding or override")
        if native and self.prob != 1.0:
            raise ValueError("NATIVE responses have prob 1.0")
        if not native and self.model_version is None:
            raise ValueError("model and explore responses carry model_version")
        return self


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: Literal["signature_mismatch", "bad_state_dim", "invalid_request"]
    detail: str


def build_openapi() -> dict[str, Any]:
    _, schemas = models_json_schema(
        [
            (ActRequest, "validation"),
            (ActResponse, "serialization"),
            (ErrorResponse, "serialization"),
        ],
        ref_template="#/components/schemas/{model}",
    )

    def body(name: str, description: str) -> dict[str, Any]:
        return {
            "description": description,
            "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{name}"}}},
        }

    return {
        "openapi": "3.1.0",
        "info": {"title": "IntelliLight Policy Service", "version": API_VERSION},
        "paths": {
            ACT_PATH: {
                "post": {
                    "operationId": "act",
                    "summary": "KEEP, NEXT or NATIVE for one light at a decision point",
                    "requestBody": {"required": True, **body("ActRequest", "State of one light")},
                    "responses": {
                        "200": body("ActResponse", "Action to apply"),
                        "409": body("ErrorResponse", "Signature differs from the loaded model"),
                        "422": body("ErrorResponse", "Malformed request or wrong state length"),
                    },
                }
            }
        },
        "components": {"schemas": schemas["$defs"]},
    }
