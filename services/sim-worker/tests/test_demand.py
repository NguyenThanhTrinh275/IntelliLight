import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand
from intellilight_sim_worker.scenario.demand import (
    DemandSpec,
    MapSpec,
    generate,
    insertion_rates,
    load_map_spec,
    vtypes_xml,
)

REPO = Path(__file__).resolve().parents[3]
SPEC = MapSpec(
    map_id="cross",
    net="net.xml.gz",
    demand=DemandSpec(base_rate_veh_h=600, profile=[0.5, 1.0, 0.5], fringe_factor=10,
                      min_distance_m=0),
    mixes={"hcm": {"motorcycle": 0.8, "passenger": 0.2}},
)  # fmt: skip


def test_dbp_spec_is_valid() -> None:
    spec = load_map_spec(REPO / "scenarios" / "dbp" / "scenarios.toml")
    assert spec.map_id == "dbp"
    assert (REPO / "scenarios" / "dbp" / spec.net).is_file()
    assert sum(spec.mixes["hcm"].values()) == pytest.approx(1.0)
    assert max(spec.mixes["hcm"], key=spec.mixes["hcm"].get) == "motorcycle"


@pytest.mark.parametrize("level", [Demand.LOW, Demand.MID, Demand.HIGH])
def test_rates_scale_the_profile_by_the_level_factor(level: Demand) -> None:
    factor = CONFIG.demand_factors[level.value]
    assert insertion_rates(SPEC.demand, level) == pytest.approx([300 * factor, 600 * factor,
                                                                 300 * factor])  # fmt: skip


def test_shifted_profile_is_not_built_yet() -> None:
    with pytest.raises(NotImplementedError):
        insertion_rates(SPEC.demand, Demand.SHIFTED)


@pytest.mark.parametrize(
    "mixes",
    [
        {"hcm": {"motorcycle": 0.8, "passenger": 0.3}},
        {"hcm": {"motorcycle": 0.8, "tram": 0.2}},
        {"HCM": {"motorcycle": 1.0}},
    ],
)
def test_bad_mixes_are_rejected(mixes) -> None:
    with pytest.raises(ValidationError):
        MapSpec(map_id="x", net="n", demand=SPEC.demand, mixes=mixes)


def test_profile_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        DemandSpec(base_rate_veh_h=1, profile=[1.0, 0.0], fringe_factor=1, min_distance_m=0)


def test_vtypes_distribution_is_named_after_the_mix() -> None:
    xml = vtypes_xml("hcm", {"motorcycle": 0.8, "passenger": 0.2})
    assert '<vTypeDistribution id="hcm">' in xml
    assert '<vType id="motorcycle" vClass="motorcycle" probability="0.8"/>' in xml


def test_generate_is_deterministic_per_route_seed(cross_net: Path, tmp_path: Path) -> None:
    first = generate(SPEC, cross_net, Demand.HIGH, "hcm", 101, tmp_path / "a")
    again = generate(SPEC, cross_net, Demand.HIGH, "hcm", 101, tmp_path / "b")
    other = generate(SPEC, cross_net, Demand.HIGH, "hcm", 102, tmp_path / "c")
    assert first.scenario_id == "cross-high-hcm-r101"
    assert first.routes_sha256 == again.routes_sha256
    assert first.routes_sha256 != other.routes_sha256
    assert 0 < first.n_vehicles <= first.n_trips
    assert set(first.n_by_vtype) <= {"motorcycle", "passenger"}
    assert first.end_s == CONFIG.warmup_s + CONFIG.measure_s
    saved = json.loads((tmp_path / "a" / "scenario.json").read_text())
    assert saved["route_seed"] == 101 and saved["demand_factor"] == 1.4
    routes = (tmp_path / "a" / "routes.rou.xml").read_text()
    assert "<vType" not in routes  # types live in vtypes.add.xml only


def test_departures_stay_inside_the_demand_window(cross_net: Path, tmp_path: Path) -> None:
    generate(SPEC, cross_net, Demand.LOW, "hcm", 7, tmp_path)
    import re

    departs = [float(x) for x in re.findall(r'depart="([\d.]+)"',
                                            (tmp_path / "routes.rou.xml").read_text())]  # fmt: skip
    assert departs and 0 <= min(departs) and max(departs) < CONFIG.warmup_s + CONFIG.measure_s


def test_existing_scenario_is_reused_but_never_silently_stale(cross_net: Path) -> None:
    from uuid import uuid4

    from intellilight_core.storage import LakeLayout, join, read_bytes
    from intellilight_sim_worker.scenario.builder import StaleScenario, ensure_scenario

    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    url = ensure_scenario(SPEC, cross_net, Demand.MID, "hcm", 9, lake)
    stamp = read_bytes(join(url, "scenario.json"))
    assert ensure_scenario(SPEC, cross_net, Demand.MID, "hcm", 9, lake) == url
    assert read_bytes(join(url, "scenario.json")) == stamp
    demand = SPEC.demand.model_copy(update={"base_rate_veh_h": 900})
    changed = SPEC.model_copy(update={"demand": demand})
    with pytest.raises(StaleScenario):
        ensure_scenario(changed, cross_net, Demand.MID, "hcm", 9, lake)
    ensure_scenario(changed, cross_net, Demand.MID, "hcm", 9, lake, force=True)
    assert json.loads(read_bytes(join(url, "scenario.json")))["base_rate_veh_h"] == 900


def test_generate_accepts_relative_paths(
    cross_net: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(cross_net.parent)
    meta = generate(SPEC, Path(cross_net.name), Demand.LOW, "hcm", 3, Path("out"))
    assert meta.n_vehicles > 0
    assert (cross_net.parent / "out" / "routes.rou.xml").is_file()
    assert not (cross_net.parent / "routes.rou.xml").exists()  # no side outputs in the cwd
