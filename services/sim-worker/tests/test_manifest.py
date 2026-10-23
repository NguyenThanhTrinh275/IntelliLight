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


def _exam_policies(manifest: Manifest) -> list[tuple[str, str | None]]:
    return [(e.policy, e.model_version) for e in manifest.root.values()]


def test_first_exam_is_candidate_and_native_on_24_scenarios() -> None:
    from intellilight_sim_worker.worker.manifest import exam

    manifest = exam(1, "dbp", current=None)
    entries = [manifest.entry(i) for i in range(48)]
    assert [e.run_id for e in entries] == [f"g1-eval-{i:03d}" for i in range(48)]
    assert {e.stage for e in entries} == {Stage.EVAL} and {e.epsilon for e in entries} == {0.0}
    policies = _exam_policies(manifest)
    assert policies.count(("model", "v1")) == 24 and policies.count(("native", None)) == 24
    by_policy: dict[tuple, set[str]] = {}
    for e in entries:  # same route_seed and sumo_seed for every policy: paired runs
        assert e.route_seed == e.sumo_seed and 1001 <= e.sumo_seed <= 1008
        by_policy.setdefault((e.policy, e.model_version), set()).add(e.scenario_id)
    assert len({frozenset(s) for s in by_policy.values()}) == 1
    assert len(next(iter(by_policy.values()))) == 24
    assert {e.demand for e in entries} == {Demand.LOW, Demand.MID, Demand.HIGH}


def test_exam_with_a_current_model_has_72_runs() -> None:
    from intellilight_sim_worker.worker.manifest import exam

    policies = _exam_policies(exam(3, "dbp", current="v2"))
    assert len(policies) == 72
    assert {p: policies.count(p) for p in set(policies)} == {
        ("model", "v3"): 24, ("model", "v2"): 24, ("native", None): 24,
    }  # fmt: skip
    with pytest.raises(ValueError, match="candidate"):
        exam(2, "dbp", current="v2")  # the current model is never its own candidate


def test_exam_appends_to_a_manifest_once() -> None:
    from intellilight_sim_worker.worker.manifest import exam

    collect = ManifestEntry.model_validate({**ENTRY, "run_id": "g1-collect-000",
                                            "model_version": "v1"})  # fmt: skip
    manifest = exam(1, "dbp", None, Manifest({"0": collect}))
    assert manifest.entry(0) == collect  # existing entries are never changed
    assert manifest.entry(1).run_id == "g1-eval-001" and len(manifest.root) == 49
    assert exam(1, "dbp", None, manifest) == manifest  # planning again changes nothing
    with pytest.raises(ValueError, match="already"):
        exam(1, "dbp", "v0", manifest)  # a different exam for the same generation
