"""Demand: scenarios.toml, vehicle mix and route generation (architecture: Scenario Builder).

Rates for a level are base_rate_veh_h x CONFIG.demand_factors[level] x profile[i], with the
profile applied to equal intervals of [0, warmup_s + measure_s). Trips come from randomTrips
(--seed route_seed, weighted to the fringe of the map) and are routed by duarouter.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import tomllib
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import quoteattr

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand, format_scenario_id

from . import sumo

VCLASSES = ("motorcycle", "passenger", "bus", "truck")
ROUTES_FILE = "routes.rou.xml"
VTYPES_FILE = "vtypes.add.xml"
SCENARIO_FILE = "scenario.json"


class DemandSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    base_rate_veh_h: float = Field(gt=0)
    profile: list[float] = Field(min_length=1)
    fringe_factor: float = Field(ge=1)
    min_distance_m: float = Field(ge=0)

    @field_validator("profile")
    @classmethod
    def _positive(cls, profile: list[float]) -> list[float]:
        if any(x <= 0 for x in profile):
            raise ValueError("profile values must be positive")
        return profile


class MapSpec(BaseModel):
    """Contents of scenarios/<map>/scenarios.toml."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    map_id: str = Field(pattern=r"^[a-z0-9]+$")
    net: str
    demand: DemandSpec
    mixes: dict[str, dict[str, float]]

    @model_validator(mode="after")
    def _check_mixes(self) -> MapSpec:
        for name, shares in self.mixes.items():
            if not re.fullmatch(r"[a-z0-9]+", name):
                raise ValueError(f"mix name {name!r} must be lowercase alphanumeric")
            unknown = set(shares) - set(VCLASSES)
            if unknown:
                raise ValueError(f"mix {name}: unknown vehicle classes {sorted(unknown)}")
            if any(v <= 0 for v in shares.values()) or abs(sum(shares.values()) - 1) > 1e-9:
                raise ValueError(f"mix {name}: shares must be positive and sum to 1")
        return self


class ScenarioMeta(BaseModel):
    """scenario.json: everything needed to tell two scenarios apart or rebuild one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: str
    map_id: str
    demand: Demand
    demand_factor: float
    mix: str
    mix_shares: dict[str, float]
    route_seed: int
    base_rate_veh_h: float
    profile: list[float]
    insertion_rate_veh_h: list[float]
    fringe_factor: float
    min_distance_m: float
    end_s: int
    n_trips: int
    n_vehicles: int
    n_by_vtype: dict[str, int]
    net_sha256: str
    routes_sha256: str
    sumo_version: str


def load_map_spec(path: Path) -> MapSpec:
    return MapSpec.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def insertion_rates(spec: DemandSpec, demand: Demand) -> list[float]:
    if Demand(demand) is Demand.SHIFTED:
        raise NotImplementedError("the shifted E8b profile is built with milestone 11 (D-032)")
    factor = CONFIG.demand_factors[Demand(demand).value]
    return [round(spec.base_rate_veh_h * factor * x, 6) for x in spec.profile]


def vtypes_xml(mix: str, shares: dict[str, float]) -> str:
    """One vTypeDistribution named after the mix; SUMO defaults per vClass (assumption)."""
    lines = ["<additional>", f"    <vTypeDistribution id={quoteattr(mix)}>"]
    for vclass in VCLASSES:
        if vclass in shares:
            lines.append(
                f'        <vType id="{vclass}" vClass="{vclass}" probability="{shares[vclass]}"/>'
            )
    lines += ["    </vTypeDistribution>", "</additional>"]
    return "\n".join(lines) + "\n"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


_VEHICLE_TYPE = re.compile(rb'<vehicle id="[^"]*" type="([^"]+)"')
_HEADER_COMMENT = re.compile(rb"<!--.*?-->\s*", re.DOTALL)


def generate(
    spec: MapSpec, net: Path, demand: Demand, mix: str, route_seed: int, out_dir: Path
) -> ScenarioMeta:
    """Write routes.rou.xml, vtypes.add.xml and scenario.json for one scenario into out_dir."""
    if mix not in spec.mixes:
        raise ValueError(f"unknown mix {mix!r}; scenarios.toml defines {sorted(spec.mixes)}")
    scenario_id = format_scenario_id(spec.map_id, demand, mix, route_seed)
    rates = insertion_rates(spec.demand, demand)
    net, out_dir = net.resolve(), out_dir.resolve()  # the SUMO tools run in a temporary cwd
    end_s = CONFIG.warmup_s + CONFIG.measure_s
    out_dir.mkdir(parents=True, exist_ok=True)
    vtypes = out_dir / VTYPES_FILE
    vtypes.write_text(vtypes_xml(mix, spec.mixes[mix]), encoding="utf-8")
    routes = out_dir / ROUTES_FILE
    with tempfile.TemporaryDirectory() as tmp:
        trips = Path(tmp) / "trips.xml"
        sumo.run_tool(
            "randomTrips.py",
            [
                "-n", str(net), "-o", str(trips), "--seed", str(route_seed),
                "-b", "0", "-e", str(end_s), "--insertion-rate", *map(str, rates),
                "--random-depart", "--fringe-factor", str(spec.demand.fringe_factor),
                "--min-distance", str(spec.demand.min_distance_m), "--vclass", "passenger",
                "--trip-attributes", f'type="{mix}"',
            ],
            cwd=Path(tmp),  # randomTrips may write side outputs into its working directory
        )  # fmt: skip
        sumo.run(
            [
                sumo.binary("duarouter"), "-n", str(net), "--route-files", str(trips),
                "--additional-files", str(vtypes), "-o", str(routes),
                "--vtype-output", str(Path(tmp) / "used.vtypes.xml"), "--seed", str(route_seed),
                "--ignore-errors", "--remove-loops", "--no-step-log", "--no-warnings",
            ],
        )  # fmt: skip
        n_trips = trips.read_bytes().count(b"<trip ")
    # duarouter's header comment holds the wall-clock time and local paths; drop it so the same
    # route_seed always yields the same file
    routes.write_bytes(_HEADER_COMMENT.sub(b"", routes.read_bytes(), count=1))
    by_type = Counter(t.decode() for t in _VEHICLE_TYPE.findall(routes.read_bytes()))
    meta = ScenarioMeta(
        scenario_id=scenario_id,
        map_id=spec.map_id,
        demand=demand,
        demand_factor=CONFIG.demand_factors[Demand(demand).value],
        mix=mix,
        mix_shares=spec.mixes[mix],
        route_seed=route_seed,
        base_rate_veh_h=spec.demand.base_rate_veh_h,
        profile=spec.demand.profile,
        insertion_rate_veh_h=rates,
        fringe_factor=spec.demand.fringe_factor,
        min_distance_m=spec.demand.min_distance_m,
        end_s=end_s,
        n_trips=n_trips,
        n_vehicles=sum(by_type.values()),
        n_by_vtype=dict(sorted(by_type.items())),
        net_sha256=sha256(net),
        routes_sha256=sha256(routes),
        sumo_version=sumo.version(),
    )
    (out_dir / SCENARIO_FILE).write_text(
        json.dumps(meta.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return meta
