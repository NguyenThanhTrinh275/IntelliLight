"""Train the model of a generation and write models/<version>/ (architecture: Hợp đồng model).

The candidate gets model.npz (numpy only at inference), metadata.json with the signature of
the state contract its lessons were computed with, and the bindings of the map. A version
directory is never overwritten: a promoted model must stay as it was (D-025). A rerun of the
generation workflow passes keep_existing and goes on with the candidate already trained (D-042).
"""

from __future__ import annotations

from fsspec.core import url_to_fs

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.features import FEATURE_ORDER, GLOBAL_FEATURES
from intellilight_core.model import (
    BINDINGS_FILE,
    METADATA_FILE,
    Bindings,
    ModelMetadata,
    save_model,
    state_contract,
)
from intellilight_core.storage import LakeLayout, join, read_bytes

from .data import load_lessons
from .qlearning import train_q


def p_max_of(state_dim: int) -> int:
    width, extra = len(FEATURE_ORDER), len(GLOBAL_FEATURES)
    if (state_dim - extra) % width or (state_dim - extra) // width < 2:
        raise ValueError(f"state size {state_dim} is not {width} * p_max + {extra}")
    return (state_dim - extra) // width


def train_model(
    lake: LakeLayout,
    generation: int,
    version: str,
    algo: str,
    map_id: str,
    config: CoreConfig = CONFIG,
    seed: int | None = None,
    keep_existing: bool = False,
    source: str | None = None,
) -> str:
    """Learn from the lessons before `generation` and write the candidate; returns its URL."""
    out = lake.model_dir(version)
    fs, path = url_to_fs(join(out, METADATA_FILE))
    if fs.exists(path):
        if keep_existing:
            return out
        raise FileExistsError(f"{out} already holds a model; pick a new version")
    data, _ = load_lessons(lake, generation, config, source)
    weights = train_q(data, algo, config, seed=generation if seed is None else seed)
    metadata = ModelMetadata.create(version, generation, algo, state_contract(p_max_of(data.dim),
                                                                              config))  # fmt: skip
    bindings = Bindings.model_validate_json(
        read_bytes(join(lake.static_dir(map_id), BINDINGS_FILE))
    )
    save_model(out, weights, metadata, bindings)
    return out
