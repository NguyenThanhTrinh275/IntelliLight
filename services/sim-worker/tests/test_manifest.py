import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from intellilight_core.ids import Demand, Stage
from intellilight_core.storage import LakeLayout, write_bytes
from intellilight_sim_worker.worker.manifest import (
    JOB_INDEX_ENV,
    Manifest,
    ManifestEntry,
    job_index,
    read_manifest,
)

ENTRY = {
    "run_id": "g3-collect-017",
    "stage": "collect",
    "policy": "model",
    "model_version": "v2",
    "scenario_id": "dbp-high-hcm-r101",
    "sumo_seed": 17,
    "epsilon": 0.2,
}


def test_architecture_example_entry() -> None:
    entry = ManifestEntry.model_validate(ENTRY)
    assert entry.stage is Stage.COLLECT
    assert entry.generation == 3
    assert (entry.map_id, entry.demand, entry.mix, entry.route_seed) == (
        "dbp", Demand.HIGH, "hcm", 101,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"stage": "eval"}, "stage"),
        ({"policy": "greedy"}, "policy"),
        ({"model_version": None}, "model_version"),
        ({"policy": "native"}, "model_version"),
        ({"scenario_id": "dbp-high-hcm-r1001"}, "seed"),  # evaluation route seed in collection
        ({"sumo_seed": 2001}, "seed"),
        (
            {
                "run_id": "g3-eval-017",
                "stage": "eval",
                "scenario_id": "dbp-high-hcm-r1001",
                "sumo_seed": 1001,
            },
            "epsilon",
        ),
        ({"epsilon": 1.5}, "epsilon"),
    ],
)
def test_invalid_entries(change: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ManifestEntry.model_validate(ENTRY | change)


def test_native_entry_needs_no_model() -> None:
    entry = ManifestEntry.model_validate(ENTRY | {"policy": "native", "model_version": None})
    assert entry.model_version is None


def test_manifest_lookup_and_generation(tmp_path) -> None:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    write_bytes(lake.manifest(3), json.dumps({"17": ENTRY}).encode())
    manifest = read_manifest(lake, 3)
    assert manifest.entry(17).run_id == "g3-collect-017"
    with pytest.raises(KeyError, match="no entry 5"):
        manifest.entry(5)
    write_bytes(lake.manifest(4), json.dumps({"17": ENTRY}).encode())
    with pytest.raises(ValueError, match="generation"):
        read_manifest(lake, 4)


def test_manifest_rejects_duplicate_run_ids() -> None:
    with pytest.raises(ValidationError, match="run_id"):
        Manifest.model_validate({"0": ENTRY, "1": ENTRY})


def test_job_index_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(JOB_INDEX_ENV, "17")
    assert job_index() == 17
    assert job_index(3) == 3
    monkeypatch.delenv(JOB_INDEX_ENV)
    with pytest.raises(RuntimeError, match=JOB_INDEX_ENV):
        job_index()


def test_generation0_plan_is_half_native_half_random() -> None:
    from intellilight_sim_worker.worker.manifest import generation0

    manifest = generation0("dbp", 12)
    entries = [manifest.entry(i) for i in range(12)]
    assert [e.run_id for e in entries] == [f"g0-collect-{i:03d}" for i in range(12)]
    assert [e.policy for e in entries].count("native") == 6
    assert [e.policy for e in entries].count("random") == 6
    assert {e.stage for e in entries} == {Stage.COLLECT} and {e.epsilon for e in entries} == {0.0}
    by_scenario: dict[str, set[str]] = {}
    for e in entries:  # native and random drive the same scenario: paired data
        by_scenario.setdefault(e.scenario_id, set()).add(e.policy)
        assert e.route_seed == e.sumo_seed and 1 <= e.sumo_seed <= 999
    assert set(map(frozenset, by_scenario.values())) == {frozenset({"native", "random"})}
    demands = [Demand.LOW, Demand.MID, Demand.HIGH]
    assert sorted({e.demand for e in entries}, key=demands.index) == demands
    with pytest.raises(ValueError, match="even"):
        generation0("dbp", 5)


def test_write_then_read_manifest() -> None:
    from intellilight_sim_worker.worker.manifest import generation0, write_manifest

    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    write_manifest(lake, 0, generation0("dbp", 4))
    assert read_manifest(lake, 0) == generation0("dbp", 4)
    with pytest.raises(ValueError, match="generation 1"):
        write_manifest(lake, 1, generation0("dbp", 4))
