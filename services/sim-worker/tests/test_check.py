from pathlib import Path

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand
from intellilight_sim_worker.scenario.check import length_histogram, render_report, run_native
from intellilight_sim_worker.scenario.demand import DemandSpec, MapSpec, generate
from intellilight_sim_worker.scenario.detectors import detectors_xml
from intellilight_sim_worker.scenario.static import build_static

SPEC = MapSpec(
    map_id="cross",
    net="net.xml.gz",
    demand=DemandSpec(base_rate_veh_h=300, profile=[1.0], fringe_factor=10, min_distance_m=0),
    mixes={"hcm": {"motorcycle": 0.8, "passenger": 0.2}},
)


def test_native_run_on_a_small_map(cross_net: Path, tmp_path: Path) -> None:
    static = build_static(cross_net)
    (tmp_path / "det.add.xml").write_text(detectors_xml(static.detectors))
    meta = generate(SPEC, cross_net, Demand.LOW, "hcm", 5, tmp_path / "scenario")
    run = run_native(static.network, cross_net, tmp_path / "det.add.xml", tmp_path / "scenario",
                     meta.scenario_id, 5, tmp_path / "run")  # fmt: skip
    assert run.n_loaded == meta.n_vehicles
    assert run.teleports == 0 and run.passed
    assert run.n_arrived == run.n_loaded and run.arrival_share == 1.0
    assert run.drained_at_s is not None
    assert CONFIG.warmup_s + CONFIG.measure_s - 600 < run.drained_at_s
    report = render_report("cross", static.network, static.lane_rows, [run], "low")
    assert "**đạt**" in report and meta.scenario_id in report


def test_cross_map_detectors(cross_net: Path) -> None:
    static = build_static(cross_net)
    west = next(r for r in static.lane_rows if r.lane_id == "wc_0" and r.role == "in")
    assert west.detector_lanes == ["w2w_0", "wc_0"]  # chained upstream through node W
    assert west.detector_len_m == 150.0


def test_length_histogram_bins() -> None:
    class Row:
        def __init__(self, x: float) -> None:
            self.detector_len_m = x

    bins = dict(length_histogram([Row(x) for x in (1, 14.9, 15, 60, 149.9, 150)]))
    assert list(bins.values()) == [2, 1, 1, 1, 1]
