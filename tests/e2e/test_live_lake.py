"""Finished Live rounds in a lake (milestone 9): five tables under bronze/live/ with _SUCCESS, the
contract, and the control path in signal_decision. Runs only when INTELLILIGHT_E2E_LIVE is set,
for example on the kind lake once a round has ended:

    INTELLILIGHT_E2E_LIVE=1 infra/local/with-lake.sh uv run pytest tests/e2e -q
"""

from __future__ import annotations

import os

import pyarrow.compute as pc
import pytest
from fsspec.core import url_to_fs

from intellilight_core.config import CONFIG
from intellilight_core.ids import Stage, parse_run_id
from intellilight_core.schema import BRONZE_TABLES, validate
from intellilight_core.storage import (
    LakeLayout,
    has_success,
    join,
    lake_root_from_env,
    read_parquet,
)

pytestmark = pytest.mark.skipif(not os.environ.get("INTELLILIGHT_E2E_LIVE"),
                                reason="set INTELLILIGHT_E2E_LIVE")  # fmt: skip


@pytest.fixture(scope="module")
def rounds() -> list[tuple[LakeLayout, str]]:
    """(lake, run_meta directory) of every finished round."""
    lake = lake_root_from_env()
    fs, root = url_to_fs(join(lake.bronze_live_root(), "run_meta"))
    dirs = [f"{lake.root.split('://')[0]}://{d}" for d in fs.glob(join(root, "date=*", "run_id=*"))]
    done = [(lake, d) for d in sorted(dirs) if has_success(d)]
    if not done:
        pytest.skip("no finished Live round yet")
    return done


def test_every_finished_round_has_five_tables(rounds) -> None:
    for _, meta_dir in rounds:
        for table in BRONZE_TABLES:
            table_dir = meta_dir.replace("/run_meta/", f"/{table}/")
            assert has_success(table_dir), table_dir
            validate(table, read_parquet(table, table_dir))


def test_round_meta(rounds) -> None:
    for _, meta_dir in rounds:
        meta = read_parquet("run_meta", meta_dir).to_pylist()[0]
        assert parse_run_id(meta["run_id"])[1] is Stage.LIVE and meta["stage"] == "live"
        assert 3001 <= meta["route_seed"] == meta["sumo_seed"] <= 3999


def test_answers_land_within_one_step(rounds) -> None:
    for _, meta_dir in rounds:
        rows = read_parquet("signal_decision", meta_dir.replace("/run_meta/", "/signal_decision/"))
        asked = rows.filter(pc.is_valid(rows["applied_sim_time"]))
        delay = pc.subtract(asked["applied_sim_time"], pc.cast(asked["sim_time"], "float64"))
        assert pc.min(delay).as_py() >= 0
        assert pc.max(delay).as_py() <= CONFIG.max_apply_delay_s + 1e-9
