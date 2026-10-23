"""One run of a generation, read from runs/generation=<g>/manifest.json (architecture: Manifest
của run). Each pod of the Indexed Job runs the entry at its JOB_COMPLETION_INDEX."""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field, RootModel, field_validator, model_validator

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
from intellilight_core.schema import POLICIES
from intellilight_core.storage import LakeLayout, read_bytes, write_bytes

JOB_INDEX_ENV = "JOB_COMPLETION_INDEX"


class ManifestEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    stage: Stage
    policy: str
    model_version: str | None = Field(default=None, pattern=r"^v\d+$")
    scenario_id: str
    sumo_seed: int
    epsilon: float = Field(ge=0, le=1)

    @field_validator("policy")
    @classmethod
    def _known_policy(cls, policy: str) -> str:
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}, got {policy!r}")
        return policy

    @model_validator(mode="after")
    def _consistent(self) -> ManifestEntry:
        if parse_run_id(self.run_id)[1] is not self.stage:
            raise ValueError(f"stage {self.stage} does not match run_id {self.run_id}")
        if (self.policy == "model") != (self.model_version is not None):
            raise ValueError("model_version is set exactly when policy is model")
        # Collection, evaluation, final-test and live seeds never overlap (D-022)
        check_seed(self.stage, self.route_seed)
        check_seed(self.stage, self.sumo_seed)
        if self.stage is not Stage.COLLECT and self.epsilon != 0:
            raise ValueError(f"epsilon must be 0 outside collection, got {self.epsilon}")
        return self

    @property
    def generation(self) -> int:
        return parse_run_id(self.run_id)[0]

    @property
    def map_id(self) -> str:
        return parse_scenario_id(self.scenario_id)[0]

    @property
    def demand(self) -> Demand:
        return parse_scenario_id(self.scenario_id)[1]

    @property
    def mix(self) -> str:
        return parse_scenario_id(self.scenario_id)[2]

    @property
    def route_seed(self) -> int:
        return parse_scenario_id(self.scenario_id)[3]


class Manifest(RootModel[dict[str, ManifestEntry]]):
    """Job completion index (as a string key) -> run."""

    @model_validator(mode="after")
    def _unique(self) -> Manifest:
        if any(not key.isdigit() for key in self.root):
            raise ValueError("manifest keys are job completion indices")
        run_ids = [entry.run_id for entry in self.root.values()]
        if len(run_ids) != len(set(run_ids)):
            raise ValueError("every manifest entry needs its own run_id")
        return self

    def entry(self, index: int) -> ManifestEntry:
        if str(index) not in self.root:
            raise KeyError(f"manifest has no entry {index}")
        return self.root[str(index)]


def read_manifest(lake: LakeLayout, generation: int) -> Manifest:
    manifest = Manifest.model_validate_json(read_bytes(lake.manifest(generation)))
    wrong = [e.run_id for e in manifest.root.values() if e.generation != generation]
    if wrong:
        raise ValueError(f"manifest of generation {generation} lists runs {wrong}")
    return manifest


def write_manifest(lake: LakeLayout, generation: int, manifest: Manifest) -> str:
    wrong = [e.run_id for e in manifest.root.values() if e.generation != generation]
    if wrong:
        raise ValueError(f"manifest of generation {generation} lists runs {wrong}")
    url = lake.manifest(generation)
    write_bytes(url, manifest.model_dump_json(indent=2).encode())
    return url


GENERATION0_DEMANDS = (Demand.LOW, Demand.MID, Demand.HIGH)


def generation0(map_id: str, n_runs: int, mix: str = "hcm") -> Manifest:
    """Generation 0: half native, half random (architecture: Chính sách theo thế hệ).

    Run 2i is native and run 2i + 1 random on the same scenario (route_seed = sumo_seed = i + 1),
    so both policies see the same traffic; the demand level cycles low, mid, high.
    """
    if n_runs <= 0 or n_runs % 2:
        raise ValueError(f"generation 0 needs an even number of runs, got {n_runs}")
    entries = {}
    for i in range(n_runs):
        seed = i // 2 + 1
        demand = GENERATION0_DEMANDS[(i // 2) % len(GENERATION0_DEMANDS)]
        entries[str(i)] = ManifestEntry(
            run_id=format_run_id(0, Stage.COLLECT, i),
            stage=Stage.COLLECT,
            policy="native" if i % 2 == 0 else "random",
            scenario_id=format_scenario_id(map_id, demand, mix, seed),
            sumo_seed=seed,
            epsilon=0.0,
        )
    return Manifest(entries)


def exam(
    generation: int,
    map_id: str,
    current: str | None,
    manifest: Manifest | None = None,
    mix: str = "hcm",
) -> Manifest:
    """The exam of generation g appended to its manifest (architecture: Kỳ thi, D-041).

    The candidate v<g>, the current model (none while native serves) and native each run the 24
    exam scenarios (3 levels x seeds 1001-1008, route_seed = sumo_seed), with epsilon 0. The
    run_id number is the job completion index. Existing entries are never changed, and planning
    the same exam again returns the manifest as it is.
    """
    candidate = candidate_version(generation)
    if current == candidate:
        raise ValueError(f"the current model {current} cannot be the candidate of generation "
                         f"{generation}")  # fmt: skip
    existing = dict(manifest.root) if manifest else {}
    planned = {k: e for k, e in existing.items() if e.stage is Stage.EVAL}
    others = [int(k) for k in existing if k not in planned]
    start = min(map(int, planned)) if planned else max(others, default=-1) + 1
    policies = [("model", candidate), *([("model", current)] if current else []), ("native", None)]
    entries: dict[str, ManifestEntry] = {}
    for policy, version in policies:
        for demand in EXAM_DEMANDS:
            for seed in SEED_RANGES[Stage.EVAL]:
                index = start + len(entries)
                entries[str(index)] = ManifestEntry(
                    run_id=format_run_id(generation, Stage.EVAL, index),
                    stage=Stage.EVAL,
                    policy=policy,
                    model_version=version,
                    scenario_id=format_scenario_id(map_id, demand, mix, seed),
                    sumo_seed=seed,
                    epsilon=0.0,
                )
    if planned:
        if planned != entries:
            raise ValueError(f"the exam of generation {generation} is already planned with "
                             "other runs")  # fmt: skip
        return Manifest(existing)
    return Manifest({**existing, **entries})


def job_index(index: int | None = None) -> int:
    """The explicit index, else the Indexed Job's JOB_COMPLETION_INDEX."""
    if index is not None:
        return index
    value = os.environ.get(JOB_INDEX_ENV)
    if value is None:
        raise RuntimeError(f"pass --index or set {JOB_INDEX_ENV}")
    return int(value)
