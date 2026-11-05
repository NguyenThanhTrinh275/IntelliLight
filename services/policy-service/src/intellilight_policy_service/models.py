"""The model the Policy Service serves (architecture: Hai điểm nối giữa học và điều khiển).

models/current.json names it; the service rereads the pointer every model_reload_s and loads the
new version in memory when it changes, without restarting the pod. Before the first promotion
there is no pointer and native serves every light. A version that fails to load leaves the one
in memory serving.

A pinned version (POLICY_MODEL_VERSION) replaces the pointer on kind and in tests only, so the
control path can be tried with a model while native serves (D-043); it never changes
models/current.json and never goes in the EKS values.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from intellilight_core.model import (
    METADATA_FILE,
    Bindings,
    MlpWeights,
    ModelMetadata,
    load_model,
    read_current,
)
from intellilight_core.storage import LakeLayout, join, read_bytes

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Served:
    version: str
    signature: str
    weights: MlpWeights
    bindings: Bindings

    def controls(self, tls_id: str) -> bool:
        """A light missing from bindings.json is native (D-010)."""
        return self.bindings.root.get(tls_id) == "model"


class ModelStore:
    def __init__(self, lake: LakeLayout, pinned: str | None = None) -> None:
        self.lake = lake
        self.pinned = pinned
        self._served: Served | None = None
        self._lock = threading.Lock()

    @property
    def served(self) -> Served | None:
        return self._served

    def _wanted(self) -> str | None:
        if self.pinned is not None:
            return self.pinned
        pointer = read_current(self.lake)
        return None if pointer is None else pointer.version

    def refresh(self) -> bool:
        """Load the wanted version if it differs from the one in memory; True when it changed."""
        with self._lock:
            try:
                version = self._wanted()
                if version == (None if self._served is None else self._served.version):
                    return False
                if version is None:
                    log.warning("models/current.json is gone: native serves every light")
                    self._served = None
                    return True
                model_dir = self.lake.model_dir(version)
                metadata = ModelMetadata.model_validate_json(
                    read_bytes(join(model_dir, METADATA_FILE))
                )
                model = load_model(model_dir, metadata.signature)
            except Exception:
                log.exception("model reload failed; the model in memory keeps serving")
                return False
            self._served = Served(version, metadata.signature, model.weights, model.bindings)
            log.info("serving %s (signature %s)", version, metadata.signature)
            return True
