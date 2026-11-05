import pytest

from intellilight_core.ids import (
    EXAM_DEMANDS,
    SEED_RANGES,
    Demand,
    Stage,
    candidate_version,
    check_seed,
    format_run_id,
    format_scenario_id,
    parse_run_id,
    parse_scenario_id,
)


def test_scenario_id_round_trip() -> None:
    scenario_id = format_scenario_id("dbp", Demand.HIGH, "hcm", 101)
    assert scenario_id == "dbp-high-hcm-r101"
    assert parse_scenario_id(scenario_id) == ("dbp", Demand.HIGH, "hcm", 101)


@pytest.mark.parametrize(
    "bad", ["dbp-peak-hcm-r101", "dbp-high-hcm-101", "dbp-high-r101", "DBP-high-hcm-r101"]
)
def test_scenario_id_rejects_malformed(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_scenario_id(bad)


def test_shifted_scenario_id() -> None:
    # D-032: E8b demand profile keeps the scenario_id format
    assert format_scenario_id("dbp", Demand.SHIFTED, "hcm", 3001) == "dbp-shifted-hcm-r3001"
    assert parse_scenario_id("dbp-shifted-hcm-r1001") == ("dbp", Demand.SHIFTED, "hcm", 1001)


def test_live_run_id_round_trip() -> None:
    assert format_run_id(2, Stage.LIVE, 4) == "g2-live-004"
    assert parse_run_id("g2-live-004") == (2, Stage.LIVE, 4)


def test_run_id_round_trip() -> None:
    run_id = format_run_id(3, Stage.COLLECT, 17)
    assert run_id == "g3-collect-017"
    assert parse_run_id(run_id) == (3, Stage.COLLECT, 17)


def test_candidate_version_follows_the_generation() -> None:
    # D-041: the candidate trained in generation g is models/v<g>/
    assert candidate_version(1) == "v1"
    assert candidate_version(12) == "v12"
    with pytest.raises(ValueError):
        candidate_version(0)  # generation 0 only collects with native and random


def test_exam_covers_three_levels() -> None:
    assert EXAM_DEMANDS == (Demand.LOW, Demand.MID, Demand.HIGH)
    assert len(SEED_RANGES[Stage.EVAL]) == 8  # 3 levels x 8 seeds = 24 exam scenarios


def test_run_id_rejects_unknown_stage() -> None:
    with pytest.raises(ValueError):
        parse_run_id("g3-train-017")


@pytest.mark.parametrize(
    ("stage", "seed"),
    [
        (Stage.COLLECT, 1),
        (Stage.COLLECT, 999),
        (Stage.EVAL, 1001),
        (Stage.EVAL, 1008),
        (Stage.TEST, 2001),
        (Stage.TEST, 2008),
        (Stage.LIVE, 3001),
        (Stage.LIVE, 3999),
    ],
)
def test_seed_in_stage_range(stage: Stage, seed: int) -> None:
    check_seed(stage, seed)


@pytest.mark.parametrize(
    ("stage", "seed"),
    [
        (Stage.COLLECT, 0),
        (Stage.COLLECT, 1001),
        (Stage.EVAL, 1009),
        (Stage.EVAL, 2001),
        (Stage.TEST, 1001),
        (Stage.TEST, 2009),
        (Stage.LIVE, 3000),
        (Stage.LIVE, 4000),
        (Stage.LIVE, 1001),
    ],
)
def test_seed_outside_stage_range(stage: Stage, seed: int) -> None:
    with pytest.raises(ValueError):
        check_seed(stage, seed)


def test_seed_sets_are_disjoint() -> None:
    # D-022: live logs must never contain collection, evaluation or final-test scenarios
    assert set(SEED_RANGES) == set(Stage)
    stages = list(SEED_RANGES)
    for i, a in enumerate(stages):
        for b in stages[i + 1 :]:
            assert not set(SEED_RANGES[a]) & set(SEED_RANGES[b]), (a, b)
