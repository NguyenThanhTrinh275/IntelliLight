"""Trainer end to end: gold.transitions in, models/<version>/ out, readable with numpy only."""

from __future__ import annotations

from uuid import uuid4

import numpy as np
import pyarrow as pa
import pytest

from intellilight_core.config import CoreConfig
from intellilight_core.features import state_dim
from intellilight_core.model import (
    Bindings,
    compute_signature,
    load_model,
    q_values,
    state_contract,
)
from intellilight_core.schema import GOLD_SCHEMAS
from intellilight_core.storage import (
    LakeLayout,
    join,
    mark_success,
    read_bytes,
    write_bytes,
    write_parquet,
)
from intellilight_trainer.data import load_lessons
from intellilight_trainer.train import train_model

P_MAX = 3
SMALL = CoreConfig(batch_size=64, target_update_steps=50, gradient_steps=300, hidden_units=16)


def _gold(lake: LakeLayout, generation: int, n: int, seed: int, live: int = 0) -> None:
    rng = np.random.default_rng(seed)
    dim = state_dim(P_MAX)
    k = rng.integers(1, 5, size=n)
    rows = [
        {"run_id": f"g{generation}-collect-000", "tls_id": "A", "sim_time": 900 + 5 * i,
         "obs": rng.random(dim).tolist(), "action_applied": int(rng.integers(2)),
         "reward": float(-rng.random() * k[i] * 0.5), "next_state": rng.random(dim).tolist(),
         "dt": int(5 * k[i]), "n_steps": int(k[i]), "mode": "random", "prob": 0.5,
         "source": "live" if i < live else "sim"}
        for i in range(n)
    ]  # fmt: skip
    out = lake.gold_dir("transitions", generation)
    write_parquet("transitions", pa.Table.from_pylist(rows, schema=GOLD_SCHEMAS["transitions"]),
                  out)  # fmt: skip
    mark_success(out)


def _static(lake: LakeLayout) -> None:
    bindings = Bindings({"A": "model", "S": "native"})
    write_bytes(join(lake.static_dir("toy"), "bindings.json"), bindings.model_dump_json().encode())
    mark_success(lake.static_dir("toy"))


@pytest.fixture
def lake() -> LakeLayout:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    _static(lake)
    return lake


def test_reads_the_last_three_collection_generations(lake: LakeLayout) -> None:
    for g, n in ((1, 10), (2, 20), (3, 30), (4, 40)):
        _gold(lake, g, n, seed=g)
    data, used = load_lessons(lake, 5, SMALL)  # generation 5 learns from 4, 3 and 2
    assert used == [2, 3, 4] and len(data) == 90
    data, used = load_lessons(lake, 2, SMALL)  # missing generations are skipped
    assert used == [1] and len(data) == 10
    with pytest.raises(FileNotFoundError):
        load_lessons(lake, 1, SMALL)


def test_train_writes_a_model_numpy_can_read(lake: LakeLayout) -> None:
    _gold(lake, 0, 200, seed=0)
    out = train_model(lake, generation=1, version="v1", algo="discrete_cql", map_id="toy",
                      config=SMALL, seed=0)  # fmt: skip
    assert out == lake.model_dir("v1")
    model = load_model(out, compute_signature(state_contract(P_MAX)))
    meta = model.metadata
    assert (meta.version, meta.generation, meta.algo, meta.p_max) == ("v1", 1, "discrete_cql", 3)
    assert model.bindings == Bindings({"A": "model", "S": "native"})
    assert [w.shape for w, _ in model.weights.layers] == [
        (state_dim(P_MAX), 16), (16, 16), (16, 2)]  # fmt: skip
    q = q_values(model.weights, np.zeros(state_dim(P_MAX), dtype=np.float32))
    assert q.shape == (2,) and np.isfinite(q).all()


def test_train_refuses_mixed_state_sizes(lake: LakeLayout) -> None:
    _gold(lake, 0, 20, seed=0)
    rows = [{"run_id": "g1-collect-000", "tls_id": "A", "sim_time": 900, "obs": [0.0] * 13,
             "action_applied": 0, "reward": -0.1, "next_state": [0.0] * 13, "dt": 5,
             "n_steps": 1, "mode": "native", "prob": 1.0, "source": "sim"}]  # fmt: skip
    write_parquet("transitions", pa.Table.from_pylist(rows, schema=GOLD_SCHEMAS["transitions"]),
                  lake.gold_dir("transitions", 1))  # fmt: skip
    mark_success(lake.gold_dir("transitions", 1))
    with pytest.raises(ValueError, match="state size"):
        load_lessons(lake, 2, SMALL)


def test_a_rerun_keeps_the_candidate_it_already_trained(lake: LakeLayout) -> None:
    _gold(lake, 0, 200, seed=0)
    out = train_model(lake, generation=1, version="v1", algo="discrete_cql", map_id="toy",
                      config=SMALL, seed=0)  # fmt: skip
    weights = read_bytes(join(out, "model.npz"))
    with pytest.raises(FileExistsError, match="v1"):  # a version is never overwritten
        train_model(lake, 1, "v1", "discrete_cql", "toy", SMALL, seed=1)
    # A rerun of the generation workflow keeps it instead (D-042)
    assert train_model(lake, 1, "v1", "discrete_cql", "toy", SMALL, seed=1,
                       keep_existing=True) == out  # fmt: skip
    assert read_bytes(join(out, "model.npz")) == weights


def test_source_picks_the_lessons_of_one_source(lake: LakeLayout) -> None:
    """E8b trains (a) on sim, (b) on both, (c) on live lessons of the same generations (D-032)."""
    _gold(lake, 0, 60, seed=0)
    _gold(lake, 1, 80, seed=1, live=30)
    assert len(load_lessons(lake, 2, SMALL)[0]) == 140
    assert load_lessons(lake, 2, SMALL, source="sim")[1] == [0, 1]
    assert len(load_lessons(lake, 2, SMALL, source="sim")[0]) == 110
    data, used = load_lessons(lake, 2, SMALL, source="live")
    assert (len(data), used) == (30, [1])
    out = train_model(lake, generation=2, version="v23", algo="discrete_cql", map_id="toy",
                      config=SMALL, seed=2, source="live")  # fmt: skip
    assert load_model(out, compute_signature(state_contract(P_MAX))).metadata.generation == 2
