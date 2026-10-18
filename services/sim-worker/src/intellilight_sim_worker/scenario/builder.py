"""Scenario Builder orchestration over the lake: build once, skip what exists, fetch for SUMO."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from fsspec.core import url_to_fs

from intellilight_core.ids import Demand, format_scenario_id
from intellilight_core.storage import LakeLayout, join, read_bytes, write_bytes

from .demand import (
    ROUTES_FILE,
    SCENARIO_FILE,
    VTYPES_FILE,
    MapSpec,
    generate,
    insertion_rates,
    load_map_spec,
    sha256,
)

SPEC_FILE = "scenarios.toml"


def map_dir(maps_root: Path, map_id: str) -> Path:
    return maps_root / map_id


def load_map(maps_root: Path, map_id: str) -> tuple[MapSpec, Path]:
    spec = load_map_spec(map_dir(maps_root, map_id) / SPEC_FILE)
    if spec.map_id != map_id:
        raise ValueError(f"{SPEC_FILE} of {map_id} declares map_id {spec.map_id!r}")
    return spec, map_dir(maps_root, map_id) / spec.net


class StaleScenario(RuntimeError):
    """The lake holds this scenario_id built from other parameters."""


def _expected_inputs(spec: MapSpec, net_path: Path, demand: Demand, mix: str) -> dict:
    return {
        "base_rate_veh_h": spec.demand.base_rate_veh_h,
        "profile": spec.demand.profile,
        "insertion_rate_veh_h": insertion_rates(spec.demand, demand),
        "fringe_factor": spec.demand.fringe_factor,
        "min_distance_m": spec.demand.min_distance_m,
        "mix_shares": spec.mixes[mix],
        "net_sha256": sha256(net_path),
    }


def _exists(url: str) -> bool:
    fs, path = url_to_fs(url)
    return fs.exists(path)


def ensure_scenario(
    spec: MapSpec,
    net_path: Path,
    demand: Demand,
    mix: str,
    route_seed: int,
    lake: LakeLayout,
    force: bool = False,
) -> str:
    """scenarios/<scenario_id>/ in the lake; an existing scenario is skipped unless forced.

    scenario.json is written last, so a scenario without it is incomplete and gets rebuilt. An
    existing scenario built from other inputs raises StaleScenario instead of being reused.
    """
    scenario_id = format_scenario_id(spec.map_id, demand, mix, route_seed)
    out = lake.scenario_dir(scenario_id)
    meta_url = join(out, SCENARIO_FILE)
    if not force and _exists(meta_url):
        saved = json.loads(read_bytes(meta_url))
        expected = _expected_inputs(spec, net_path, demand, mix)
        changed = sorted(k for k, v in expected.items() if saved.get(k) != v)
        if changed:
            raise StaleScenario(
                f"{scenario_id} exists with different {', '.join(changed)}; rerun with --force"
            )
        return out
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp)
        generate(spec, net_path, demand, mix, route_seed, local)
        for name in (VTYPES_FILE, ROUTES_FILE, SCENARIO_FILE):
            write_bytes(join(out, name), (local / name).read_bytes())
    return out


def fetch(dir_url: str, names: tuple[str, ...], local_dir: Path) -> Path:
    """Copy files of a lake directory next to each other so SUMO can read them."""
    local_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        (local_dir / name).write_bytes(read_bytes(join(dir_url, name)))
    return local_dir
