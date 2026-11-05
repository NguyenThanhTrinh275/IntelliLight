"""Model contract: metadata.json, signature, model.npz, bindings.json, current.json (D-009).

Inference is plain numpy so neither the worker nor the Policy Service needs PyTorch.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import numpy as np
from fsspec.core import url_to_fs
from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from .config import CONFIG, CoreConfig
from .features import FEATURE_ORDER, GLOBAL_FEATURES, PHASE_ROTATION
from .phases import Action
from .storage import LakeLayout, join, read_bytes, write_bytes

MODEL_FILE = "model.npz"
METADATA_FILE = "metadata.json"
BINDINGS_FILE = "bindings.json"

Algo = Literal["discrete_cql", "double_dqn"]


class SignatureMismatch(ValueError):
    pass


class Norm(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    decision_period_s: int
    min_green_s: int
    max_green_s: int


class StateContract(BaseModel):
    """Everything that decides how a state vector is computed; the signature hashes only this."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    p_max: int = Field(ge=2)
    feature_order: tuple[str, ...]
    global_features: tuple[str, ...]
    phase_rotation: str
    norm: Norm

    @property
    def state_dim(self) -> int:
        return len(self.feature_order) * self.p_max + len(self.global_features)


def state_contract(p_max: int, config: CoreConfig = CONFIG) -> StateContract:
    """The contract implemented by intellilight_core.features for a map with this p_max."""
    return StateContract(
        p_max=p_max,
        feature_order=FEATURE_ORDER,
        global_features=GLOBAL_FEATURES,
        phase_rotation=PHASE_ROTATION,
        norm=Norm(
            decision_period_s=config.decision_period_s,
            min_green_s=config.min_green_s,
            max_green_s=config.max_green_s,
        ),
    )


def compute_signature(contract: StateContract) -> str:
    canonical = json.dumps(contract.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]


class ModelMetadata(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(pattern=r"^v\d+$")
    generation: int = Field(ge=0)
    algo: Algo
    p_max: int = Field(ge=2)
    feature_order: tuple[str, ...]
    global_features: tuple[str, ...]
    phase_rotation: str
    norm: Norm
    signature: str

    @property
    def contract(self) -> StateContract:
        return StateContract(
            p_max=self.p_max,
            feature_order=self.feature_order,
            global_features=self.global_features,
            phase_rotation=self.phase_rotation,
            norm=self.norm,
        )

    @model_validator(mode="after")
    def _check_signature(self) -> ModelMetadata:
        expected = compute_signature(self.contract)
        if self.signature != expected:
            raise ValueError(f"signature {self.signature} does not match contract ({expected})")
        return self

    @classmethod
    def create(
        cls, version: str, generation: int, algo: Algo, contract: StateContract
    ) -> ModelMetadata:
        return cls(
            version=version,
            generation=generation,
            algo=algo,
            signature=compute_signature(contract),
            **contract.model_dump(),
        )


class Bindings(RootModel[dict[str, Literal["model", "native"]]]):
    """tls_id -> who controls the light; single-green-phase lights are always native (D-005)."""


class CurrentPointer(BaseModel):
    """models/current.json, written only by the promote command."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(pattern=r"^v\d+$")
    generation: int = Field(ge=0)
    promoted_at: datetime


def read_current(lake: LakeLayout) -> CurrentPointer | None:
    """models/current.json, or None while native serves (before the first promotion)."""
    fs, path = url_to_fs(lake.current_pointer())
    if not fs.exists(path):
        return None
    return CurrentPointer.model_validate_json(read_bytes(lake.current_pointer()))


@dataclass(frozen=True)
class MlpWeights:
    """Dense ReLU MLP: layers[i] = (W_i (in, out), b_i (out,)); the last layer outputs 2 Q."""

    layers: Sequence[tuple[np.ndarray, np.ndarray]]

    def __post_init__(self) -> None:
        if not self.layers:
            raise ValueError("MLP needs at least one layer")
        previous = None
        for i, (w, b) in enumerate(self.layers):
            if w.ndim != 2 or b.shape != (w.shape[1],):
                raise ValueError(f"layer {i}: W {w.shape} and b {b.shape} do not match")
            if previous is not None and w.shape[0] != previous:
                raise ValueError(f"layer {i}: input {w.shape[0]} != previous output {previous}")
            previous = w.shape[1]
        if previous != len(Action):
            raise ValueError(f"output size must be {len(Action)}, got {previous}")

    @property
    def input_dim(self) -> int:
        return int(self.layers[0][0].shape[0])

    def check_input_dim(self, dim: int) -> None:
        if self.input_dim != dim:
            raise ValueError(f"model input {self.input_dim} != state dim {dim}")

    def to_npz(self) -> bytes:
        arrays = {}
        for i, (w, b) in enumerate(self.layers):
            arrays[f"W{i}"] = w.astype(np.float32)
            arrays[f"b{i}"] = b.astype(np.float32)
        buffer = io.BytesIO()
        np.savez(buffer, **arrays)
        return buffer.getvalue()

    @classmethod
    def from_npz(cls, data: bytes) -> MlpWeights:
        with np.load(io.BytesIO(data), allow_pickle=False) as npz:
            n = len(npz.files) // 2
            if sorted(npz.files) != sorted(
                [f"W{i}" for i in range(n)] + [f"b{i}" for i in range(n)]
            ):
                raise ValueError(f"unexpected arrays in {MODEL_FILE}: {npz.files}")
            return cls([(npz[f"W{i}"], npz[f"b{i}"]) for i in range(n)])


def q_values(weights: MlpWeights, state: np.ndarray) -> np.ndarray:
    """Q(s, ·) for one state (dim,) or a batch (n, dim)."""
    h = np.asarray(state, dtype=np.float32)
    last = len(weights.layers) - 1
    for i, (w, b) in enumerate(weights.layers):
        h = h @ w + b
        if i < last:
            h = np.maximum(h, 0.0)
    return h


def greedy_action(q: np.ndarray) -> Action:
    """NEXT only when strictly better; ties keep the current green."""
    return Action.NEXT if q[Action.NEXT] > q[Action.KEEP] else Action.KEEP


@dataclass(frozen=True)
class LoadedModel:
    weights: MlpWeights
    metadata: ModelMetadata
    bindings: Bindings


def save_model(
    model_dir: str, weights: MlpWeights, metadata: ModelMetadata, bindings: Bindings
) -> None:
    weights.check_input_dim(metadata.contract.state_dim)
    write_bytes(join(model_dir, MODEL_FILE), weights.to_npz())
    write_bytes(join(model_dir, BINDINGS_FILE), bindings.model_dump_json(indent=2).encode())
    write_bytes(join(model_dir, METADATA_FILE), metadata.model_dump_json(indent=2).encode())


def load_model(model_dir: str, expected_signature: str) -> LoadedModel:
    """Load a model and refuse it unless it was trained on the caller's state contract."""
    metadata = ModelMetadata.model_validate_json(read_bytes(join(model_dir, METADATA_FILE)))
    if metadata.signature != expected_signature:
        raise SignatureMismatch(
            f"model {metadata.version} has signature {metadata.signature}, "
            f"caller computes state as {expected_signature}"
        )
    weights = MlpWeights.from_npz(read_bytes(join(model_dir, MODEL_FILE)))
    weights.check_input_dim(metadata.contract.state_dim)
    bindings = Bindings.model_validate_json(read_bytes(join(model_dir, BINDINGS_FILE)))
    return LoadedModel(weights=weights, metadata=metadata, bindings=bindings)
