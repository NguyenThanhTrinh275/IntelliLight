"""End-to-end native run on a two-light map (make sim-smoke; milestone 3)."""

import json
import subprocess
import sys
import threading
import warnings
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


RANDOM = ENTRY.model_copy(update={"policy": "random", "run_id": "g0-collect-001"})
MODEL = ManifestEntry(
    run_id="g1-collect-000",
    stage=Stage.COLLECT,
    policy="model",
    model_version="v1",
    scenario_id=ENTRY.scenario_id,
    sumo_seed=ENTRY.sumo_seed,
    epsilon=0.3,
)


def _p_max(lake: LakeLayout) -> int:
    import pyarrow.parquet as pq

    fs, path = url_to_fs(join(lake.static_dir("corridor"), "dim_tls.parquet"))
    with fs.open(path, "rb") as f:
        return max(n for n in pq.read_table(f)["n_green_phases"].to_pylist() if n >= 2)


@pytest.fixture(scope="module")
def random_run(lake: LakeLayout, tmp_path_factory: pytest.TempPathFactory):
    summary = run_entry(RANDOM, lake, tmp_path_factory.mktemp("random"))
    return summary, read_parquet("signal_decision", lake.bronze_run_dir(
        "signal_decision", 0, RANDOM.run_id))  # fmt: skip


def _check_controlled(rows: list[dict]) -> None:
    """Invariant 6 and D-016 on the rows of controlled lights (mode random or model)."""
    by_light: dict[str, list[dict]] = {}
    for r in rows:
        by_light.setdefault(r["tls_id"], []).append(r)
        assert r["rejected_reason"] is None  # the worker only asks at decision points
        assert r["green_elapsed"] <= CONFIG.max_green_s
        if r["forced_reason"] is not None:
            assert r["action_requested"] is None and r["prob"] == 1.0
            assert r["action_applied"] == FORCED_ACTION[ForcedReason(r["forced_reason"])]
        else:
            assert r["action_applied"] == r["action_requested"]
        if r["action_applied"] == 1:
            assert r["green_elapsed"] >= CONFIG.min_green_s
    for light_rows in by_light.values():
        decisions = [r for r in light_rows if r["forced_reason"] is None]
        for a, b in zip(decisions, decisions[1:], strict=False):
            if a["action_applied"] == 1:  # after NEXT the next decision is >= 3 steps away
                assert b["sim_time"] - a["sim_time"] >= 3 * CONFIG.decision_period_s
            else:  # after KEEP the same green goes on 5 s later
                assert b["sim_time"] - a["sim_time"] == CONFIG.decision_period_s
                assert b["green_elapsed"] == a["green_elapsed"] + CONFIG.decision_period_s


def test_random_run_follows_the_controller_rules(random_run) -> None:
    summary, decisions = random_run
    validate("signal_decision", decisions)
    rows = decisions.to_pylist()
    assert {r["mode"] for r in rows} == {"random"}  # C1 and C2 are bound to model
    assert {r["model_version"] for r in rows} == {None}
    _check_controlled(rows)
    asked = [r for r in rows if r["forced_reason"] is None]
    p = CONFIG.random_next_prob
    for r in asked:
        assert r["prob"] == pytest.approx(p if r["action_requested"] == 1 else 1 - p)
    share = sum(r["action_requested"] for r in asked) / len(asked)
    assert share == pytest.approx(p, abs=0.08)
    assert summary.policy == "random" and summary.n_teleports == 0


def test_random_run_is_reproducible(lake: LakeLayout, random_run, tmp_path: Path) -> None:
    _, decisions = random_run
    run_entry(RANDOM, lake, tmp_path)
    again = read_parquet("signal_decision", lake.bronze_run_dir("signal_decision", 0,
                                                                  RANDOM.run_id))  # fmt: skip
    assert again.equals(decisions)


def test_model_run_with_a_native_light(lake: LakeLayout, tmp_path: Path) -> None:
    import numpy as np

    from intellilight_core.features import state_dim
    from intellilight_core.model import (
        Bindings,
        MlpWeights,
        ModelMetadata,
        save_model,
        state_contract,
    )

    p_max = _p_max(lake)
    w = np.zeros((state_dim(p_max), 2), dtype=np.float32)
    b = np.array([0.0, 1.0], dtype=np.float32)  # prefers NEXT
    metadata = ModelMetadata.create("v1", 1, "discrete_cql", state_contract(p_max))
    save_model(lake.model_dir("v1"), MlpWeights([(w, b)]), metadata,
               Bindings({"C1": "model", "C2": "native"}))  # fmt: skip
    summary = run_entry(MODEL, lake, tmp_path)
    tables = {t: read_parquet(t, lake.bronze_run_dir(t, 1, MODEL.run_id)) for t in BRONZE_TABLES}
    for name, table in tables.items():
        validate(name, table)
    rows = tables["signal_decision"].to_pylist()
    model_rows = [r for r in rows if r["tls_id"] == "C1"]
    assert {(r["mode"], r["model_version"]) for r in model_rows} == {("model", "v1")}
    assert {(r["mode"], r["model_version"]) for r in rows if r["tls_id"] == "C2"} == {
        ("native", None)
    }
    _check_controlled(model_rows)
    eps = MODEL.epsilon
    for r in model_rows:
        if r["forced_reason"] is None:
            greedy = r["action_requested"] == 1
            assert r["prob"] == pytest.approx(1 - eps / 2 if greedy else eps / 2)
    meta = tables["run_meta"].to_pylist()[0]
    assert (meta["policy"], meta["model_version"]) == ("model", "v1")
    assert meta["epsilon"] == pytest.approx(eps)  # float32 in run_meta
    assert summary.policy == "model"


def test_model_run_refuses_another_state_contract(lake: LakeLayout, tmp_path: Path) -> None:
    import numpy as np

    from intellilight_core.features import state_dim
    from intellilight_core.model import (
        Bindings,
        MlpWeights,
        ModelMetadata,
        SignatureMismatch,
        save_model,
        state_contract,
    )

    p_max = _p_max(lake) + 1
    weights = MlpWeights([(np.zeros((state_dim(p_max), 2), np.float32), np.zeros(2, np.float32))])
    metadata = ModelMetadata.create("v2", 1, "discrete_cql", state_contract(p_max))
    save_model(lake.model_dir("v2"), weights, metadata, Bindings({}))
    entry = MODEL.model_copy(update={"model_version": "v2", "run_id": "g1-collect-001"})
    with pytest.raises(SignatureMismatch):
        run_entry(entry, lake, tmp_path)


def test_local_runs_a_manifest_in_parallel(corridor_net: Path, tmp_path: Path) -> None:
    from intellilight_sim_worker.worker.__main__ import run_local
    from intellilight_sim_worker.worker.manifest import Manifest, write_manifest

    lake = LakeLayout(f"file://{tmp_path / 'lake'}")  # processes share a file lake, not memory
    publish_static(build_static(corridor_net), corridor_net, "corridor", lake)
    ensure_scenario(SPEC, corridor_net, Demand.MID, "hcm", 7, lake)
    write_manifest(lake, 0, Manifest({"0": ENTRY, "1": RANDOM}))
    # an s3 lake keeps an fsspec I/O thread alive; forking then may deadlock the children
    stop = threading.Event()
    io_thread = threading.Thread(target=stop.wait, daemon=True)
    io_thread.start()
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            summaries = run_local(lake, 0, jobs=2)
    finally:
        stop.set()
    assert not [w for w in caught if "fork()" in str(w.message)]
    assert [s["policy"] for s in summaries] == ["native", "random"]
    for entry in (ENTRY, RANDOM):
        for table in BRONZE_TABLES:
            assert has_success(lake.bronze_run_dir(table, 0, entry.run_id))

    # the command line too: spawned children must find the task outside __main__
    cli = subprocess.run([sys.executable, "-m", "intellilight_sim_worker.worker", "--lake",
                          lake.root, "local", "--generation", "0", "--jobs", "2"],
                         capture_output=True, text=True, timeout=300)  # fmt: skip
    assert cli.returncode == 0, cli.stderr
    printed = [json.loads(line) for line in cli.stdout.splitlines() if line.startswith("{")]
    assert [s["policy"] for s in printed] == ["native", "random"]
