"""End-to-end native run on a two-light map (make sim-smoke; milestone 3)."""

from pathlib import Path
from uuid import uuid4

import pyarrow.compute as pc
import pytest
from fsspec.core import url_to_fs

from intellilight_core.config import CONFIG
from intellilight_core.ids import Demand, Stage
from intellilight_core.phases import FORCED_ACTION, ForcedReason
from intellilight_core.schema import BRONZE_TABLES, validate
from intellilight_core.storage import LakeLayout, has_success, join, read_parquet
from intellilight_sim_worker.scenario.builder import ensure_scenario
from intellilight_sim_worker.scenario.demand import DemandSpec, MapSpec
from intellilight_sim_worker.scenario.static import build_static, publish_static
from intellilight_sim_worker.worker.manifest import ManifestEntry
from intellilight_sim_worker.worker.run import run_entry

pytestmark = pytest.mark.usefixtures("need_libsumo")

SPEC = MapSpec(
    map_id="corridor",
    net="net.xml.gz",
    demand=DemandSpec(base_rate_veh_h=500, profile=[1.0], fringe_factor=10, min_distance_m=0),
    mixes={"hcm": {"motorcycle": 0.8, "passenger": 0.2}},
)
ENTRY = ManifestEntry(
    run_id="g0-collect-000",
    stage=Stage.COLLECT,
    policy="native",
    scenario_id="corridor-mid-hcm-r7",
    sumo_seed=7,
    epsilon=0.0,
)


@pytest.fixture(scope="module")
def lake(corridor_net: Path) -> LakeLayout:
    lake = LakeLayout(f"memory://lake-{uuid4().hex}")
    publish_static(build_static(corridor_net), corridor_net, "corridor", lake)
    ensure_scenario(SPEC, corridor_net, Demand.MID, "hcm", 7, lake)
    return lake


@pytest.fixture(scope="module")
def first_run(lake: LakeLayout, tmp_path_factory: pytest.TempPathFactory):
    summary = run_entry(ENTRY, lake, tmp_path_factory.mktemp("run"))
    tables = {t: read_parquet(t, lake.bronze_run_dir(t, 0, ENTRY.run_id)) for t in BRONZE_TABLES}
    return summary, tables


def test_all_five_tables_follow_the_contract(lake: LakeLayout, first_run) -> None:
    summary, tables = first_run
    for name, table in tables.items():
        validate(name, table)
        assert has_success(lake.bronze_run_dir(name, 0, ENTRY.run_id))
        assert summary.rows[name] == table.num_rows > 0
        assert pc.all(pc.equal(table["run_id"], ENTRY.run_id)).as_py()


def test_run_layout_and_meta(first_run) -> None:
    summary, tables = first_run
    meta = tables["run_meta"].to_pylist()
    assert len(meta) == 1
    meta = meta[0]
    demand_end = CONFIG.warmup_s + CONFIG.measure_s
    assert (meta["generation"], meta["stage"], meta["policy"], meta["model_version"]) == (
        0, "collect", "native", None,
    )  # fmt: skip
    assert (meta["scenario_id"], meta["demand"], meta["mix"]) == (ENTRY.scenario_id, "mid", "hcm")
    assert (meta["route_seed"], meta["sumo_seed"], meta["epsilon"]) == (7, 7, 0.0)
    assert (meta["warmup_s"], meta["duration_s"]) == (CONFIG.warmup_s, demand_end)
    assert 0 <= meta["cooldown_s"] <= CONFIG.cooldown_max_s
    assert meta["cooldown_s"] % CONFIG.decision_period_s == 0
    assert meta["n_teleports"] == 0 and meta["n_pending_insert"] == 0
    assert meta["pod"] is None and meta["sim_speed"] > 0
    assert meta["started_at"] < meta["finished_at"]
    # trip holds every generated vehicle (D-018); the light network drains before 5400 s
    trips = tables["trip"]
    assert trips.num_rows == meta["n_inserted"] + meta["n_pending_insert"]
    assert pc.all(trips["finished"]).as_py()
    assert summary.sim_end_s == demand_end + meta["cooldown_s"]


def test_grid_rows(lake: LakeLayout, first_run) -> None:
    summary, tables = first_run
    period = CONFIG.decision_period_s
    n_grid = summary.sim_end_s // period
    dim_lane_rows = read_parquet_static(lake)
    lane_obs = tables["lane_obs"]
    assert lane_obs.num_rows == n_grid * dim_lane_rows
    assert pc.min(lane_obs["sim_time"]).as_py() == period
    assert pc.max(lane_obs["sim_time"]).as_py() == summary.sim_end_s
    decisions = tables["signal_decision"]
    assert set(decisions["tls_id"].to_pylist()) == {"C1", "C2"}
    assert pc.max(decisions["sim_time"]).as_py() < summary.sim_end_s  # last point unlabeled
    applied = decisions["action_applied"].to_pylist()
    assert 0 < sum(applied) < len(applied)  # native both keeps and switches
    forced = decisions["forced_reason"].to_pylist()
    assert "min_green" in forced and None in forced
    # native greens are held to the controller limits, so a forced point always carries the
    # only valid action and NEXT happens only at decision points (D-038)
    for reason, action in zip(forced, applied, strict=True):
        if reason is not None:
            assert action == FORCED_ACTION[ForcedReason(reason)]
    greens = decisions["green_elapsed"].to_pylist()
    switched = [g for g, a in zip(greens, applied, strict=True) if a == 1]
    assert min(switched) >= CONFIG.min_green_s


def read_parquet_static(lake: LakeLayout) -> int:
    import pyarrow.parquet as pq

    fs, path = url_to_fs(join(lake.static_dir("corridor"), "dim_lane.parquet"))
    with fs.open(path, "rb") as f:
        return pq.read_table(f).num_rows


def test_probe_starts_after_warmup(first_run) -> None:
    summary, tables = first_run
    probe = tables["probe"]
    assert pc.min(probe["sim_time"]).as_py() >= CONFIG.warmup_s
    assert pc.max(probe["sim_time"]).as_py() <= summary.sim_end_s


def test_rerun_overwrites_exactly_its_directories(lake, first_run, tmp_path: Path) -> None:
    _, tables = first_run
    fs, path = url_to_fs(lake.bronze_run_dir("probe", 0, ENTRY.run_id))
    fs.pipe(join(path, "part-00007.parquet"), b"left by a pod that was evicted")
    other = lake.bronze_run_dir("trip", 0, "g0-collect-001")
    fs.pipe(join(url_to_fs(other)[1], "part-00000.parquet"), b"another run")
    run_entry(ENTRY, lake, tmp_path)
    assert not fs.exists(join(path, "part-00007.parquet"))
    assert fs.exists(join(url_to_fs(other)[1], "part-00000.parquet"))
    for name in ("signal_decision", "lane_obs", "probe", "trip"):  # same seeds, same data
        again = read_parquet(name, lake.bronze_run_dir(name, 0, ENTRY.run_id))
        assert again.equals(tables[name]), name


def test_only_native_runs_until_milestone_5(lake: LakeLayout, tmp_path: Path) -> None:
    entry = ENTRY.model_copy(update={"policy": "random", "run_id": "g0-collect-002"})
    with pytest.raises(NotImplementedError, match="milestone 5"):
        run_entry(entry, lake, tmp_path)
