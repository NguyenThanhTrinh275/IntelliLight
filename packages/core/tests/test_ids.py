import pytest

from intellilight_core.ids import (
    Demand,
    Stage,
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


def test_run_id_round_trip() -> None:
    run_id = format_run_id(3, Stage.COLLECT, 17)
    assert run_id == "g3-collect-017"
    assert parse_run_id(run_id) == (3, Stage.COLLECT, 17)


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
    ],
)
def test_seed_outside_stage_range(stage: Stage, seed: int) -> None:
    with pytest.raises(ValueError):
        check_seed(stage, seed)
