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


def test_final_test_runs_the_current_model_and_native_once_on_the_test_seeds() -> None:
    """Tập kiểm tra cuối (architecture: Kỳ thi, D-050): the current model and native on 3 levels x
    seeds 2001-2008, epsilon 0, appended once to the manifest of the last generation."""
    from intellilight_sim_worker.worker.manifest import final_test, stage_entries

    collect = ManifestEntry.model_validate({**ENTRY, "run_id": "g5-collect-000",
                                            "model_version": "v4"})  # fmt: skip
    manifest = final_test(5, "dbp", "v4", Manifest({"0": collect}))
    runs = stage_entries(manifest, Stage.TEST)
    assert len(runs) == 48 and manifest.entry(0) == collect
    assert runs[0].run_id == "g5-test-001" and all(r.epsilon == 0 for r in runs)
    assert {(r.policy, r.model_version) for r in runs} == {("model", "v4"), ("native", None)}
    assert sorted({r.sumo_seed for r in runs}) == list(range(2001, 2009))
    assert {r.demand for r in runs} == {Demand.LOW, Demand.MID, Demand.HIGH}
    assert all(r.route_seed == r.sumo_seed for r in runs)
    assert final_test(5, "dbp", "v4", manifest) == manifest  # planning again changes nothing
    with pytest.raises(ValueError, match="current"):
        final_test(5, "dbp", None)  # nothing to test while native serves


def test_generation0_is_the_collection_of_generation_0_without_a_model() -> None:
    from intellilight_sim_worker.worker.manifest import collect, generation0

    assert collect(0, "dbp", None, 12) == generation0("dbp", 12)
    assert [generation0("dbp", 12).entry(i).sumo_seed for i in range(4)] == [1, 1, 2, 2]


def test_collection_with_a_current_model_uses_its_epsilon_and_new_seeds() -> None:
    from intellilight_sim_worker.worker.manifest import collect

    manifest = collect(2, "dbp", "v1", 6)
    entries = [manifest.entry(i) for i in range(6)]
    assert [e.run_id for e in entries] == [f"g2-collect-{i:03d}" for i in range(6)]
    assert {(e.policy, e.model_version, e.epsilon) for e in entries} == {("model", "v1", 0.25)}
    # Seeds 100 g + i + 1 (D-042): new every generation, never the seeds of another one
    assert [e.sumo_seed for e in entries] == [201, 202, 203, 204, 205, 206]
    assert all(e.route_seed == e.sumo_seed for e in entries)
    assert [e.demand for e in entries] == [Demand.LOW, Demand.MID, Demand.HIGH] * 2
    with pytest.raises(ValueError, match="at most 100"):
        collect(2, "dbp", "v1", 101)
    with pytest.raises(ValueError, match="generation 1"):
        collect(0, "dbp", "v1", 6)  # generation 0 has no model to collect with


def test_collection_while_native_serves_pairs_native_and_random() -> None:
    from intellilight_sim_worker.worker.manifest import collect

    manifest = collect(1, "dbp", None, 6)
    entries = [manifest.entry(i) for i in range(6)]
    assert [e.policy for e in entries] == ["native", "random"] * 3
    assert [e.sumo_seed for e in entries] == [101, 101, 102, 102, 103, 103]
    assert {e.epsilon for e in entries} == {0.0} and {e.model_version for e in entries} == {None}
    assert [e.demand for e in entries[::2]] == [Demand.LOW, Demand.MID, Demand.HIGH]
    with pytest.raises(ValueError, match="even"):
        collect(1, "dbp", None, 5)
    with pytest.raises(ValueError, match="at most 100"):
        collect(1, "dbp", None, 202)


def test_collection_appends_after_the_exam_once() -> None:
    from intellilight_sim_worker.worker.manifest import collect, exam

    planned = exam(1, "dbp", None)
    manifest = collect(1, "dbp", None, 4, planned)
    assert {k: manifest.root[k] for k in planned.root} == planned.root  # exam untouched
    assert [manifest.entry(i).run_id for i in range(48, 52)] == [
        f"g1-collect-{i:03d}" for i in range(48, 52)
    ]
    assert collect(1, "dbp", None, 4, manifest) == manifest  # planning again changes nothing
    with pytest.raises(ValueError, match="already"):
        collect(1, "dbp", None, 6, manifest)


def test_stage_entries_map_job_indices_of_one_stage() -> None:
    from intellilight_sim_worker.worker.manifest import collect, exam, stage_entries, stage_entry

    manifest = collect(1, "dbp", None, 4, exam(1, "dbp", None))
    assert [e.run_id for e in stage_entries(manifest, Stage.COLLECT)] == [
        f"g1-collect-{i:03d}" for i in range(48, 52)
    ]
    assert len(stage_entries(manifest, Stage.EVAL)) == 48
    # The k-th pod of the collection Job runs the k-th collection entry
    assert stage_entry(manifest, Stage.COLLECT, 0).run_id == "g1-collect-048"
    assert stage_entry(manifest, Stage.EVAL, 47).run_id == "g1-eval-047"
    with pytest.raises(KeyError, match="4 collect"):
        stage_entry(manifest, Stage.COLLECT, 4)
    unordered = Manifest({"10": manifest.entry(49), "9": manifest.entry(48)})
    assert [e.run_id for e in stage_entries(unordered, Stage.COLLECT)] == [
        "g1-collect-048", "g1-collect-049",
    ]  # fmt: skip


def test_e8b_exam_runs_every_policy_on_shifted_and_normal_scenarios() -> None:
    """E8b (D-032): (a), (b), (c), v_g and native on 8 shifted and the 24 exam scenarios."""
    from intellilight_sim_worker.worker.manifest import e8b_exam

    manifest = e8b_exam(2, "dbp", ["v21", "v22", "v23", "v1"])
    entries = list(manifest.root.values())
    assert len(entries) == 5 * 32
    policies = {(e.policy, e.model_version) for e in entries}
    assert policies == {("model", v) for v in ("v21", "v22", "v23", "v1")} | {("native", None)}
    by_demand = {d: sum(e.demand is d for e in entries) // 5 for d in Demand}
    assert by_demand == {Demand.SHIFTED: 8, Demand.LOW: 8, Demand.MID: 8, Demand.HIGH: 8}
    assert all(e.stage is Stage.EVAL and e.epsilon == 0 for e in entries)
    assert {e.sumo_seed for e in entries} == set(range(1001, 1009))
    assert e8b_exam(2, "dbp", ["v21", "v22", "v23", "v1"], manifest) == manifest
