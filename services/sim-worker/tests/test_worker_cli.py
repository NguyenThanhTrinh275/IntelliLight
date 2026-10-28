"""The worker CLI as the generation workflow calls it (milestone 8): planning steps write the
number of runs of their stage, and each pod of a stage's Indexed Job runs one entry of it."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from intellilight_core.ids import Stage
from intellilight_core.model import CurrentPointer
from intellilight_core.storage import LakeLayout, join, write_bytes
from intellilight_sim_worker.worker import __main__ as cli
from intellilight_sim_worker.worker.manifest import (
    JOB_INDEX_ENV,
    collect,
    exam,
    generation0,
    read_manifest,
    write_manifest,
)

MAPS = Path(__file__).resolve().parents[3] / "scenarios"


@pytest.fixture
def lake() -> LakeLayout:
    return LakeLayout(f"memory://lake-{uuid4().hex}")


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Scenario ids the CLI asks the Scenario Builder for (SUMO itself is not needed here)."""
    calls: list[str] = []

    def fake_ensure(spec, net_path, demand, mix, route_seed, lake, force=False) -> str:
        calls.append(f"{spec.map_id}-{demand}-{mix}-r{route_seed}")
        return lake.scenario_dir(calls[-1])

    monkeypatch.setattr(cli, "ensure_scenario", fake_ensure)
    return calls


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    runs: list[str] = []
    monkeypatch.setattr(cli, "_run", lambda entry, lake, extra: runs.append(entry.run_id))
    return runs


def _main(lake: LakeLayout, *args: str) -> int:
    return cli.main(["--maps", str(MAPS), "--lake", lake.root, *args])


def test_run_with_a_stage_maps_the_job_index_into_that_stage(
    lake: LakeLayout, ran: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    write_manifest(lake, 1, collect(1, "dbp", None, 4, exam(1, "dbp", None)))
    monkeypatch.setenv(JOB_INDEX_ENV, "1")
    assert _main(lake, "run", "--generation", "1", "--stage", "collect") == 0
    assert _main(lake, "run", "--generation", "1", "--stage", "eval") == 0
    assert _main(lake, "run", "--generation", "1") == 0  # no stage: the manifest key itself
    assert ran == ["g1-collect-049", "g1-eval-001", "g1-eval-001"]


def test_plan_collect_while_native_serves(lake: LakeLayout, built: list[str], tmp_path) -> None:
    write_manifest(lake, 1, exam(1, "dbp", None))
    count = tmp_path / "count"
    args = ("plan-collect", "--generation", "1", "--map", "dbp", "--runs", "4")
    assert _main(lake, *args, "--count-file", str(count)) == 0
    manifest = read_manifest(lake, 1)
    runs = [e for e in manifest.root.values() if e.stage is Stage.COLLECT]
    assert [(e.run_id, e.policy) for e in runs] == [
        ("g1-collect-048", "native"), ("g1-collect-049", "random"),
        ("g1-collect-050", "native"), ("g1-collect-051", "random"),
    ]  # fmt: skip
    assert sorted(built) == ["dbp-low-hcm-r101", "dbp-mid-hcm-r102"]
    assert count.read_text() == "4"
    assert _main(lake, *args) == 0 and read_manifest(lake, 1) == manifest  # a rerun is a no-op


def test_plan_collect_with_a_current_model(lake: LakeLayout, built: list[str], tmp_path) -> None:
    pointer = CurrentPointer(version="v1", generation=1, promoted_at=datetime.now(UTC))
    write_bytes(lake.current_pointer(), pointer.model_dump_json().encode())
    count = tmp_path / "count"
    args = ("plan-collect", "--generation", "2", "--map", "dbp", "--runs", "3")
    assert _main(lake, *args, "--count-file", str(count)) == 0
    runs = list(read_manifest(lake, 2).root.values())
    assert {(e.policy, e.model_version, e.epsilon) for e in runs} == {("model", "v1", 0.25)}
    assert sorted(built) == ["dbp-high-hcm-r203", "dbp-low-hcm-r201", "dbp-mid-hcm-r202"]
    assert count.read_text() == "3"


def test_plan0_and_exam_write_their_run_counts(
    lake: LakeLayout, built: list[str], tmp_path
) -> None:
    plan0, plan_exam = tmp_path / "plan0", tmp_path / "exam"
    assert _main(lake, "plan0", "--map", "dbp", "--runs", "6", "--count-file", str(plan0)) == 0
    assert plan0.read_text() == "6"
    write_bytes(join(lake.model_dir("v1"), "metadata.json"), b"{}")  # a trained candidate
    args = ("exam", "--generation", "1", "--map", "dbp", "--count-file", str(plan_exam))
    assert _main(lake, *args) == 0
    assert plan_exam.read_text() == "48"


def test_final_test_plans_the_current_model_against_native(
    lake: LakeLayout, built: list[str], tmp_path
) -> None:
    count = tmp_path / "count"
    args = ("final-test", "--generation", "5", "--map", "dbp", "--count-file", str(count))
    with pytest.raises(ValueError, match="current"):
        _main(lake, *args)  # native still serves
    pointer = CurrentPointer(version="v4", generation=4, promoted_at=datetime.now(UTC))
    write_bytes(lake.current_pointer(), pointer.model_dump_json().encode())
    assert _main(lake, *args) == 0
    assert count.read_text() == "48"
    assert sorted(built) == sorted(f"dbp-{d}-hcm-r{s}" for d in ("low", "mid", "high")
                                   for s in range(2001, 2009))  # fmt: skip


def test_plan_collect_of_generation_0_is_plan0(lake: LakeLayout, built: list[str]) -> None:
    """One planning step for every generation of the workflow: generation 0 never uses a model,
    even when the lake already has a current one."""
    pointer = CurrentPointer(version="v1", generation=1, promoted_at=datetime.now(UTC))
    write_bytes(lake.current_pointer(), pointer.model_dump_json().encode())
    assert _main(lake, "plan-collect", "--generation", "0", "--map", "dbp", "--runs", "6") == 0
    assert read_manifest(lake, 0) == generation0("dbp", 6)


def test_live_runs_rounds_against_the_policy_url(
    lake: LakeLayout, monkeypatch: pytest.MonkeyPatch
) -> None:
    rounds: list[dict] = []

    def fake_round(lake_, spec, net_path, mix, remote, work, epsilon, pacer, demand=None, **_):
        rounds.append({"map": spec.map_id, "mix": mix, "url": str(remote._client.base_url),
                       "epsilon": epsilon, "speed": pacer.speed, "demand": demand})  # fmt: skip
        return cli.LiveSummary(run_id=f"g0-live-{len(rounds) - 1:03d}", scenario_id="s",
                               model_version="v1", sim_end_s=5, wall_sim_s=1.0, sim_speed=5.0,
                               n_requests=0, n_misses=0, n_fallback_lights=0, rows={})  # fmt: skip

    monkeypatch.setattr(cli, "run_round", fake_round)
    monkeypatch.setenv("INTELLILIGHT_POLICY_URL", "http://policy-service.serving:8080")
    monkeypatch.setenv("INTELLILIGHT_EPSILON_LIVE", "0.05")
    assert _main(lake, "live", "--map", "dbp", "--speed", "4", "--rounds", "2") == 0
    assert rounds == [{"map": "dbp", "mix": "hcm", "url": "http://policy-service.serving:8080",
                       "epsilon": 0.05, "speed": 4.0, "demand": None}] * 2  # fmt: skip
    rounds.clear()
    # E8b city before the model: shifted rounds, all native, unpaced (D-046)
    assert _main(lake, "live", "--map", "dbp", "--speed", "0", "--rounds", "1",
                 "--demand", "shifted") == 0  # fmt: skip
    assert (rounds[0]["speed"], rounds[0]["demand"]) == (None, "shifted")


def test_live_refuses_more_than_k_4(lake: LakeLayout) -> None:
    with pytest.raises(ValueError, match="k <= 4"):
        _main(lake, "live", "--map", "dbp", "--policy-url", "http://x", "--speed", "10")
