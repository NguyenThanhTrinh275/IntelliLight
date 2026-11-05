"""Results CSV, WorkflowTemplate manifests and the E5b digests (milestone 13, D-050)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from common import (
    RESULT_COLUMNS,
    append_results,
    params_text,
    read_results,
    result_rows,
    seconds_between,
    template_manifest,
)
from digests import DATA_TABLES, digests, same_runs

from intellilight_core.storage import LakeLayout, join, write_bytes

AT = datetime(2026, 10, 30, 8, 0, tzinfo=UTC)


def test_rows_append_under_one_header(tmp_path: Path) -> None:
    path = tmp_path / "results.csv"
    rows = result_rows("E1", {"workers": 32, "runs": 64}, 1, {"seconds": 81.5, "skipped": None},
                       "abc1234", AT)  # fmt: skip
    assert rows == [{"experiment": "E1", "params": "runs=64;workers=32", "repeat": 1,
                     "metric": "seconds", "value": 81.5, "image_tag": "abc1234",
                     "at": "2026-10-30T08:00:00Z"}]  # fmt: skip
    append_results(path, rows)
    append_results(path, result_rows("E1", {"workers": 16, "runs": 64}, 1, {"seconds": 120},
                                     "abc1234", AT))  # fmt: skip
    text = path.read_text().splitlines()
    assert text[0] == ",".join(RESULT_COLUMNS)
    assert [r["params"] for r in read_results(path)] == ["runs=64;workers=32", "runs=64;workers=16"]
    assert params_text({"b": 1, "a": "x"}) == "a=x;b=1"


WORKFLOW_TEMPLATE = {
    "spec": {
        "templates": [
            {"name": "static", "container": {"image": "r/sim-worker:abc1234"}},
            {"name": "simulate", "resource": {"manifest": (
                "kind: Job\nmetadata:\n  generateName: g{{workflow.parameters.generation}}-"
                "{{inputs.parameters.stage}}-\nspec:\n  completions: {{inputs.parameters.count}}\n"
                "  parallelism: 32\n")}},
        ]
    }
}  # fmt: skip


def test_manifest_of_a_template_with_its_parameters() -> None:
    params = {"workflow.parameters.generation": "0", "inputs.parameters.stage": "collect",
              "inputs.parameters.count": "64"}  # fmt: skip
    job = template_manifest(WORKFLOW_TEMPLATE, "simulate", params)
    assert job == {"kind": "Job", "metadata": {"generateName": "g0-collect-"},
                   "spec": {"completions": 64, "parallelism": 32}}  # fmt: skip
    with pytest.raises(ValueError, match="unsubstituted"):
        template_manifest(WORKFLOW_TEMPLATE, "simulate", {"inputs.parameters.count": "64"})
    with pytest.raises(KeyError):
        template_manifest(WORKFLOW_TEMPLATE, "static", params)


def test_seconds_between_kubernetes_times() -> None:
    assert seconds_between("2026-10-30T08:00:00Z", "2026-10-30T08:01:21Z") == 81
    assert seconds_between("2026-10-30T08:00:00Z", None) is None


def test_digests_ignore_run_meta_and_compare_runs() -> None:
    lake = LakeLayout(f"memory://digests-{uuid4().hex}")
    for i, run_id in enumerate(("g0-collect-000", "g0-collect-001")):
        for table in DATA_TABLES:
            write_bytes(join(lake.bronze_run_dir(table, 0, run_id), "part-00000.parquet"),
                        f"{table}{i}".encode())  # fmt: skip
        write_bytes(join(lake.bronze_run_dir("run_meta", 0, run_id), "part-00000.parquet"),
                    f"started at {i}".encode())  # fmt: skip
    before = digests(lake, 0, 3)
    assert set(before) == {"g0-collect-000", "g0-collect-001", "g0-collect-002"}
    assert sorted(before["g0-collect-000"]) == sorted(f"{t}/part-00000.parquet"
                                                      for t in DATA_TABLES)  # fmt: skip
    assert before["g0-collect-002"] == {}
    # a rerun rewrites run_meta with another start: still the same run
    write_bytes(join(lake.bronze_run_dir("run_meta", 0, "g0-collect-000"), "part-00000.parquet"),
                b"started later")  # fmt: skip
    write_bytes(join(lake.bronze_run_dir("lane_obs", 0, "g0-collect-001"), "part-00000.parquet"),
                b"other data")  # fmt: skip
    assert same_runs(before, digests(lake, 0, 3)) == ["g0-collect-000"]


def test_fetch_copies_a_lake_prefix(tmp_path: Path) -> None:
    from fetch import fetch

    lake = LakeLayout(f"memory://fetch-{uuid4().hex}")
    write_bytes(join(lake.root, "reports", "final_test", "generation=5", "report.md"), b"# r")
    write_bytes(join(lake.root, "reports", "final_test", "generation=5", "a", "b.json"), b"{}")
    got = fetch(lake, "reports/final_test/generation=5", tmp_path / "out")
    assert [p.relative_to(tmp_path / "out").as_posix() for p in got] == ["a/b.json", "report.md"]
    assert (tmp_path / "out" / "report.md").read_bytes() == b"# r"
    with pytest.raises(FileNotFoundError):
        fetch(lake, "reports/none", tmp_path)
