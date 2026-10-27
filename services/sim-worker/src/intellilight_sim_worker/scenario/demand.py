"""Demand: scenarios.toml, vehicle mix and route generation (architecture: Scenario Builder).

Rates for a level are base_rate_veh_h x CONFIG.demand_factors[level] x profile[i], with the
profile applied to equal intervals of [0, warmup_s + measure_s). Trips come from randomTrips
(--seed route_seed, weighted to the fringe of the map) and are routed by duarouter.

The E8b level `shifted` (D-032, D-046) is what the collection never saw: factor 1.0, the profile
delayed by shifted_delay_s (its first value held before), and half again as many trips from the
main side of the map. The main side is the side of the bounding box with the most lanes entering
the map, a property of the map alone, so every shifted scenario boosts the same side; each trip
from it is copied with probability shifted_boost - 1, drawn from the route seed.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import tempfile
import tomllib
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand, format_scenario_id

from . import sumo
from .network import Network, parse_network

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
    boosted_side: str | None = None  # shifted only: the main side of the map
    boosted_trips: int = 0  # shifted only: trips copied on the main side


def load_map_spec(path: Path) -> MapSpec:
    return MapSpec.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def shifted_profile(profile: list[float]) -> list[float]:
    """The profile delayed by shifted_delay_s, holding its first value before (D-032), on steps
    of gcd(step, delay) so that the rate at t is exactly the base rate at t - delay."""
    end = CONFIG.warmup_s + CONFIG.measure_s
    if end % len(profile):
        raise ValueError(f"profile steps must be whole seconds, got {end / len(profile):g} s")
    step = end // len(profile)
    fine = math.gcd(step, CONFIG.shifted_delay_s)
    return [profile[max(0, t - CONFIG.shifted_delay_s) // step] for t in range(0, end, fine)]


def insertion_rates(spec: DemandSpec, demand: Demand) -> list[float]:
    factor = CONFIG.demand_factors[Demand(demand).value]
    profile = shifted_profile(spec.profile) if Demand(demand) is Demand.SHIFTED else spec.profile
    return [round(spec.base_rate_veh_h * factor * x, 6) for x in profile]


SIDES = ("east", "north", "west", "south")  # tie order


def entry_sides(net: Network) -> dict[str, str]:
    """Edges entering the map, with the side of the bounding box they come from. An edge enters
    when nothing but its own reverse leads into its start node."""
    into: dict[str, set[str]] = {}
    for edge in net.edges.values():
        into.setdefault(edge.to_node, set()).add(edge.from_node)
    xs = [x for _, x, _ in net.junctions.values()]
    ys = [y for _, _, y in net.junctions.values()]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    sides = {}
    for edge in net.edges.values():
        if into.get(edge.from_node, set()) - {edge.to_node}:
            continue
        _, x, y = net.junctions[edge.from_node]
        angle = math.degrees(math.atan2(y - cy, x - cx)) % 360
        sides[edge.id] = SIDES[int(((angle + 45) % 360) // 90)]
    return sides


def main_side(net: Network) -> str:
    lanes = Counter()
    for edge_id, side in entry_sides(net).items():
        lanes[side] += len(net.edges[edge_id].lanes)
    return max(SIDES, key=lambda side: lanes[side])  # max keeps the first on ties


_TRIP = re.compile(r'^(\s*)<trip id="([^"]+)"(.*? from="([^"]+)".*)$')


def boost_side(trips_xml: str, net: Network, side: str, seed: int) -> tuple[str, int]:
    """Copy each trip from `side` with probability shifted_boost - 1, right after it, so the
    departures stay in order; returns the trips and how many were copied."""
    on_side = {e for e, s in entry_sides(net).items() if s == side}
    rng = np.random.default_rng(seed)
    out, added = [], 0
    for line in trips_xml.splitlines(keepends=True):
        out.append(line)
        match = _TRIP.match(line.rstrip("\n"))
        if match and match.group(4) in on_side and rng.random() < CONFIG.shifted_boost - 1:
            indent, trip_id, rest, _ = match.groups()
            out.append(f'{indent}<trip id="{trip_id}_b"{rest}\n')
            added += 1
    return "".join(out), added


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
        boosted, added = None, 0
        if Demand(demand) is Demand.SHIFTED:
            network = parse_network(net)
            boosted = main_side(network)
            text, added = boost_side(trips.read_text(encoding="utf-8"), network, boosted,
                                     route_seed)  # fmt: skip
            trips.write_text(text, encoding="utf-8")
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
        boosted_side=boosted,
        boosted_trips=added,
    )
    (out_dir / SCENARIO_FILE).write_text(
        json.dumps(meta.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return meta
