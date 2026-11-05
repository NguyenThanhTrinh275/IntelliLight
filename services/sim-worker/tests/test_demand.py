import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand
from intellilight_sim_worker.scenario.demand import (
    DemandSpec,
    MapSpec,
    boost_side,
    entry_sides,
    generate,
    insertion_rates,
    load_map_spec,
    main_side,
    shifted_profile,
    vtypes_xml,
)
from intellilight_sim_worker.scenario.network import parse_network_xml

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


def _rate_at(profile: list[float], t: float) -> float:
    step = (CONFIG.warmup_s + CONFIG.measure_s) / len(profile)
    return profile[int(t // step)]


def test_shifted_moves_the_peak_30_minutes_later() -> None:
    """E8b (D-032): factor 1.0 and the rate at t is the base rate at t - 1800 s, the first value
    held before; the steps shrink to gcd(step, 1800 s) so the shift is exact."""
    end = CONFIG.warmup_s + CONFIG.measure_s
    dbp = load_map_spec(REPO / "scenarios" / "dbp" / "scenarios.toml").demand  # 500 s steps
    shifted = shifted_profile(dbp.profile)
    assert len(shifted) == end // 100
    for t in range(0, end, 50):
        assert _rate_at(shifted, t) == _rate_at(dbp.profile, max(0, t - 1800)), t
    rates = insertion_rates(SPEC.demand, Demand.SHIFTED)  # 1500 s steps -> 300 s
    assert rates == pytest.approx([300.0] * 11 + [600.0] * 4)


def test_the_profile_steps_must_be_whole_seconds() -> None:
    with pytest.raises(ValueError, match="whole seconds"):
        shifted_profile([1.0] * 7)  # 4500 / 7 s


# A cross: two lanes enter from the west, one from each other side (y grows to the north)
_NET = """<net>
  <junction id="W" type="dead_end" x="-100" y="0"/><junction id="E" type="dead_end" x="100" y="0"/>
  <junction id="N" type="dead_end" x="0" y="100"/><junction id="S" type="dead_end" x="0" y="-100"/>
  <junction id="C" type="priority" x="0" y="0"/>
  <edge id="wc" from="W" to="C"><lane id="wc_0" index="0" length="100" speed="13"/>
    <lane id="wc_1" index="1" length="100" speed="13"/></edge>
  <edge id="cw" from="C" to="W"><lane id="cw_0" index="0" length="100" speed="13"/></edge>
  <edge id="ec" from="E" to="C"><lane id="ec_0" index="0" length="100" speed="13"/></edge>
  <edge id="ce" from="C" to="E"><lane id="ce_0" index="0" length="100" speed="13"/></edge>
  <edge id="nc" from="N" to="C"><lane id="nc_0" index="0" length="100" speed="13"/></edge>
  <edge id="sc" from="S" to="C"><lane id="sc_0" index="0" length="100" speed="13"/></edge>
</net>"""


def test_the_main_side_has_the_most_entering_lanes() -> None:
    net = parse_network_xml(_NET)
    assert entry_sides(net) == {"wc": "west", "ec": "east", "nc": "north", "sc": "south"}
    assert main_side(net) == "west"


def test_the_main_side_gets_half_again_as_many_trips() -> None:
    net = parse_network_xml(_NET)
    trips = "<routes>\n" + "".join(
        f'    <trip id="{i}" depart="{i}.00" from="{edge}" to="ce" type="hcm"/>\n'
        for i, edge in enumerate(["wc", "ec", "nc", "sc"] * 200)
    ) + "</routes>\n"  # fmt: skip
    boosted, added = boost_side(trips, net, "west", seed=5)
    again, _ = boost_side(trips, net, "west", seed=5)
    assert boosted == again  # the same route seed gives the same scenario
    ids = re.findall(r'<trip id="([^"]+)"', boosted)
    assert len(ids) == len(set(ids)) == 800 + added
    assert 70 <= added <= 130  # about half of the 200 western trips
    copies = re.findall(r'<trip id="[^"]+_b" depart="[^"]+" from="([^"]+)"', boosted)
    assert set(copies) == {"wc"}
    departs = [float(x) for x in re.findall(r'depart="([\d.]+)"', boosted)]
    assert departs == sorted(departs)  # SUMO wants departures in order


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


def test_a_shifted_scenario_with_sumo(cross_net: Path, tmp_path: Path) -> None:
    meta = generate(SPEC, cross_net, Demand.SHIFTED, "hcm", 3001, tmp_path / "a")
    again = generate(SPEC, cross_net, Demand.SHIFTED, "hcm", 3001, tmp_path / "b")
    assert meta.scenario_id == "cross-shifted-hcm-r3001" and meta.demand_factor == 1.0
    assert meta.boosted_side in ("east", "north", "west", "south") and meta.boosted_trips > 0
    assert meta.routes_sha256 == again.routes_sha256
    assert meta.insertion_rate_veh_h == insertion_rates(SPEC.demand, Demand.SHIFTED)
    routes = (tmp_path / "a" / "routes.rou.xml").read_text()
    assert '_b"' in routes  # copied trips are routed too
