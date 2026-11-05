"""One run of a generation, read from runs/generation=<g>/manifest.json (architecture: Manifest
của run). Each pod of the Indexed Job runs the entry at its JOB_COMPLETION_INDEX."""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field, RootModel, field_validator, model_validator

from intellilight_core.config import CONFIG, CoreConfig, collect_epsilon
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


COLLECT_DEMANDS = (Demand.LOW, Demand.MID, Demand.HIGH)


def generation0(map_id: str, n_runs: int, mix: str = "hcm") -> Manifest:
    """Generation 0: half native, half random (architecture: Chính sách theo thế hệ)."""
    return collect(0, map_id, None, n_runs, mix=mix)


def _planned_once(
    generation: int, stage: Stage, existing: Manifest | None, entries: list[ManifestEntry]
) -> Manifest:
    """Append the entries of one stage to a manifest, keyed by job completion index.

    The run_id number is the job index. Existing entries are never changed; planning the same
    stage again returns the manifest as it is, and planning it with other runs raises.
    """
    old = dict(existing.root) if existing else {}
    planned = {k: e for k, e in old.items() if e.stage is stage}
    others = [int(k) for k in old if k not in planned]
    start = min(map(int, planned)) if planned else max(others, default=-1) + 1
    new = {
        str(start + i): e.model_copy(update={"run_id": format_run_id(generation, stage, start + i)})
        for i, e in enumerate(entries)
    }
    if planned:
        if planned != new:
            raise ValueError(f"the {stage} runs of generation {generation} are already planned "
                             "with other runs")  # fmt: skip
        return Manifest(old)
    return Manifest({**old, **new})


def collect(
    generation: int,
    map_id: str,
    current: str | None,
    n_runs: int,
    manifest: Manifest | None = None,
    mix: str = "hcm",
    config: CoreConfig = CONFIG,
) -> Manifest:
    """The collection runs of generation g appended to its manifest (D-041, D-042).

    With a current model, every run drives it with the epsilon of generation g on the scenario
    of seed 100 g + i + 1. While native serves (generation 0, or no promotion yet) there is no
    model to explore around, so the runs pair native and random on the same scenario as in
    generation 0: runs 2i and 2i + 1 use seed 100 g + i + 1. The demand level cycles low, mid,
    high over the scenarios, and route_seed = sumo_seed.
    """
    paired = current is None
    if paired and (n_runs <= 0 or n_runs % 2):
        raise ValueError(f"native and random runs come in pairs: an even number, got {n_runs}")
    epsilon = 0.0 if paired else collect_epsilon(generation, config)
    block = config.collect_seed_block
    n_scenarios = n_runs // 2 if paired else n_runs
    if not 0 < n_scenarios <= block:
        raise ValueError(f"a generation collects on at most {block} scenarios, got {n_scenarios}")
    entries = []
    for i in range(n_runs):
        scenario = i // 2 if paired else i
        seed = block * generation + scenario + 1
        entries.append(ManifestEntry(
            run_id=format_run_id(generation, Stage.COLLECT, i),  # renumbered when appended
            stage=Stage.COLLECT,
            policy=("native" if i % 2 == 0 else "random") if paired else "model",
            model_version=None if paired else current,
            scenario_id=format_scenario_id(
                map_id, COLLECT_DEMANDS[scenario % len(COLLECT_DEMANDS)], mix, seed),
            sumo_seed=seed,
            epsilon=epsilon,
        ))  # fmt: skip
    return _planned_once(generation, Stage.COLLECT, manifest, entries)


def stage_entries(manifest: Manifest, stage: Stage) -> list[ManifestEntry]:
    """Entries of one stage in job index order; the stage's Indexed Job runs one pod each."""
    keys = sorted((int(k) for k, e in manifest.root.items() if e.stage is stage))
    return [manifest.root[str(k)] for k in keys]


def stage_entry(manifest: Manifest, stage: Stage, index: int) -> ManifestEntry:
    """The entry that pod `index` of the stage's Indexed Job runs."""
    entries = stage_entries(manifest, stage)
    if not 0 <= index < len(entries):
        raise KeyError(f"manifest has {len(entries)} {stage} runs, no index {index}")
    return entries[index]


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
    policies = [("model", candidate), *([("model", current)] if current else []), ("native", None)]
    entries = [
        ManifestEntry(
            run_id=format_run_id(generation, Stage.EVAL, 0),  # renumbered when appended
            stage=Stage.EVAL,
            policy=policy,
            model_version=version,
            scenario_id=format_scenario_id(map_id, demand, mix, seed),
            sumo_seed=seed,
            epsilon=0.0,
        )
        for policy, version in policies
        for demand in EXAM_DEMANDS
        for seed in SEED_RANGES[Stage.EVAL]
    ]
    return _planned_once(generation, Stage.EVAL, manifest, entries)


def final_test(
    generation: int,
    map_id: str,
    current: str | None,
    manifest: Manifest | None = None,
    mix: str = "hcm",
) -> Manifest:
    """The final test set appended to the manifest of the last generation (architecture: Kỳ thi,
    D-050): the current model and native on 3 levels x seeds 2001-2008, epsilon 0. It runs once,
    after the last generation, so no model is ever chosen on it."""
    if current is None:
        raise ValueError("the final test compares the current model with native: promote one first")
    entries = [
        ManifestEntry(
            run_id=format_run_id(generation, Stage.TEST, 0),  # renumbered when appended
            stage=Stage.TEST,
            policy=policy,
            model_version=version,
            scenario_id=format_scenario_id(map_id, demand, mix, seed),
            sumo_seed=seed,
            epsilon=0.0,
        )
        for policy, version in (("model", current), ("native", None))
        for demand in EXAM_DEMANDS
        for seed in SEED_RANGES[Stage.TEST]
    ]
    return _planned_once(generation, Stage.TEST, manifest, entries)


def e8b_exam(
    generation: int,
    map_id: str,
    versions: list[str],
    manifest: Manifest | None = None,
    mix: str = "hcm",
) -> Manifest:
    """The exam of E8b (D-032, D-046) appended to the manifest of its generation: every version
    and native on the 8 shifted scenarios and the 24 exam scenarios, seeds 1001-1008, epsilon 0.
    Its candidates are never promoted, so analytics and promote never read this manifest."""
    policies = [*(("model", v) for v in versions), ("native", None)]
    entries = [
        ManifestEntry(
            run_id=format_run_id(generation, Stage.EVAL, 0),  # renumbered when appended
            stage=Stage.EVAL,
            policy=policy,
            model_version=version,
            scenario_id=format_scenario_id(map_id, demand, mix, seed),
            sumo_seed=seed,
            epsilon=0.0,
        )
        for policy, version in policies
        for demand in (Demand.SHIFTED, *EXAM_DEMANDS)
        for seed in SEED_RANGES[Stage.EVAL]
    ]
    return _planned_once(generation, Stage.EVAL, manifest, entries)


def job_index(index: int | None = None) -> int:
    """The explicit index, else the Indexed Job's JOB_COMPLETION_INDEX."""
    if index is not None:
        return index
    value = os.environ.get(JOB_INDEX_ENV)
    if value is None:
        raise RuntimeError(f"pass --index or set {JOB_INDEX_ENV}")
    return int(value)
