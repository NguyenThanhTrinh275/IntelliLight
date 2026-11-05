"""A whole generation in a lake (milestone 8): every planned run complete, its lessons, and for
g >= 1 the candidate, the decision and the pointer that follow from it. Runs only when
INTELLILIGHT_E2E_GENERATION names the generation, for example on the kind lake:

    INTELLILIGHT_E2E_GENERATION=1 infra/local/with-lake.sh uv run pytest tests/e2e -q
"""

from __future__ import annotations

import os

import pytest
from fsspec.core import url_to_fs

from intellilight_core.ids import Stage, candidate_version
from intellilight_core.model import read_current
from intellilight_core.schema import BRONZE_TABLES
from intellilight_core.storage import (
    LakeLayout,
    has_success,
    join,
    lake_root_from_env,
    read_parquet,
)
from intellilight_sim_worker.worker.manifest import read_manifest, stage_entries

GENERATION = os.environ.get("INTELLILIGHT_E2E_GENERATION")
pytestmark = pytest.mark.skipif(GENERATION is None, reason="set INTELLILIGHT_E2E_GENERATION")


@pytest.fixture(scope="module")
def lake() -> LakeLayout:
    return lake_root_from_env()


@pytest.fixture(scope="module")
def g() -> int:
    return int(GENERATION or 0)


def test_every_planned_run_is_complete(lake: LakeLayout, g: int) -> None:
    manifest = read_manifest(lake, g)
    stages = {Stage.COLLECT} | ({Stage.EVAL} if g > 0 else set())
    assert {e.stage for e in manifest.root.values()} == stages
    for entry in manifest.root.values():
        for table in BRONZE_TABLES:
            assert has_success(lake.bronze_run_dir(table, g, entry.run_id)), (table, entry.run_id)
        meta = read_parquet("run_meta", lake.bronze_run_dir("run_meta", g, entry.run_id))
        assert meta["policy"][0].as_py() == entry.policy
        assert meta["model_version"][0].as_py() == entry.model_version


def test_lessons_come_from_the_collection_runs(lake: LakeLayout, g: int) -> None:
    out = lake.gold_dir("transitions", g)
    assert has_success(out)
    lessons = read_parquet("transitions", out)
    assert lessons.num_rows > 0
    collect = {e.run_id for e in stage_entries(read_manifest(lake, g), Stage.COLLECT)}
    assert set(lessons["run_id"].to_pylist()) == collect  # never an exam run (architecture)


def test_learning_steps_of_later_generations(lake: LakeLayout, g: int) -> None:
    if g == 0:
        pytest.skip("generation 0 only collects")
    fs, path = url_to_fs(join(lake.model_dir(candidate_version(g)), "model.npz"))
    assert fs.exists(path)
    assert len(stage_entries(read_manifest(lake, g), Stage.EVAL)) in (48, 72)
    decision = read_parquet("promotion_decision", lake.gold_dir("promotion_decision", g))
    promoted = decision["promoted"][0].as_py()
    pointer = read_current(lake)
    if promoted:
        assert pointer is not None and pointer.version == candidate_version(g)
    # The collection after the decision drives whatever is current then (D-041, D-042)
    collect = stage_entries(read_manifest(lake, g), Stage.COLLECT)
    if pointer is None:
        assert {e.policy for e in collect} == {"native", "random"}
    else:
        assert {(e.policy, e.model_version) for e in collect} == {("model", pointer.version)}
