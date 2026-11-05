"""Identifiers and seed sets (architecture: Scenario Builder, Ba quy tắc giữ so sánh công bằng)."""

from __future__ import annotations

import re
from enum import StrEnum


class Demand(StrEnum):
    LOW = "low"
    MID = "mid"
    HIGH = "high"
    SHIFTED = "shifted"  # E8b only (D-032)


class Stage(StrEnum):
    COLLECT = "collect"
    EVAL = "eval"
    TEST = "test"
    LIVE = "live"


class Mode(StrEnum):
    """Who decided the action logged in signal_decision."""

    MODEL = "model"
    RANDOM = "random"
    NATIVE = "native"
    FALLBACK = "fallback"
    OVERRIDE = "override"


SEED_RANGES: dict[Stage, range] = {
    Stage.COLLECT: range(1, 1000),
    Stage.EVAL: range(1001, 1009),
    Stage.TEST: range(2001, 2009),
    Stage.LIVE: range(3001, 4000),  # D-022
}

# The exam: 3 levels x the 8 evaluation seeds = 24 fixed scenarios (architecture: Kỳ thi)
EXAM_DEMANDS: tuple[Demand, ...] = (Demand.LOW, Demand.MID, Demand.HIGH)

_SCENARIO_RE = re.compile(r"^([a-z0-9]+)-(low|mid|high|shifted)-([a-z0-9]+)-r(\d+)$")
_RUN_RE = re.compile(r"^g(\d+)-(collect|eval|test|live)-(\d{3,})$")
_REGION_RE = re.compile(r"^r(\d+)-(.+)$", re.DOTALL)


def region_id(region: int, id_: str) -> str:
    """The id of a light, edge or lane in replay region `region`, the first one included: replayed
    events never share a key with live ones (D-033)."""
    if region < 0:
        raise ValueError(f"regions count from 0, got {region}")
    return f"r{region}-{id_}"


def split_region(id_: str) -> tuple[int | None, str]:
    """(region, id on the map); region is None for a live id."""
    match = _REGION_RE.match(id_)
    return (None, id_) if match is None else (int(match.group(1)), match.group(2))


def format_scenario_id(map_id: str, demand: Demand, mix: str, route_seed: int) -> str:
    scenario_id = f"{map_id}-{Demand(demand)}-{mix}-r{route_seed}"
    parse_scenario_id(scenario_id)
    return scenario_id


def parse_scenario_id(scenario_id: str) -> tuple[str, Demand, str, int]:
    match = _SCENARIO_RE.match(scenario_id)
    if not match:
        raise ValueError(f"malformed scenario_id: {scenario_id!r}")
    map_id, demand, mix, seed = match.groups()
    return map_id, Demand(demand), mix, int(seed)


def format_run_id(generation: int, stage: Stage, index: int) -> str:
    if generation < 0 or index < 0:
        raise ValueError("generation and index must be non-negative")
    return f"g{generation}-{Stage(stage)}-{index:03d}"


def parse_run_id(run_id: str) -> tuple[int, Stage, int]:
    match = _RUN_RE.match(run_id)
    if not match:
        raise ValueError(f"malformed run_id: {run_id!r}")
    generation, stage, index = match.groups()
    return int(generation), Stage(stage), int(index)


def check_seed(stage: Stage, seed: int) -> None:
    """Collection, evaluation and final-test seeds must never overlap."""
    allowed = SEED_RANGES.get(Stage(stage))
    if allowed is None:
        raise ValueError(f"stage {stage} has no fixed seed set")
    if seed not in allowed:
        raise ValueError(f"seed {seed} outside {stage} range {allowed.start}-{allowed.stop - 1}")


def candidate_version(generation: int) -> str:
    """The candidate trained in generation g is models/v<g>/ (D-041)."""
    if generation < 1:
        raise ValueError("generation 0 trains no model; candidates start at generation 1")
    return f"v{generation}"
