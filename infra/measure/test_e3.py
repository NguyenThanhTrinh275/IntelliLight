"""E3: the Spark etl with 1 to 8 executors on a share of the runs (D-050)."""

from __future__ import annotations

import pytest
from e3 import bench_app, bench_line, schedule

APP = {
    "apiVersion": "sparkoperator.k8s.io/v1beta2", "kind": "SparkApplication",
    "metadata": {"generateName": "g0-etl-", "namespace": "jobs",
                 "labels": {"generation": "0", "step": "etl"}},
    "spec": {"arguments": ["etl", "--generation", "0", "--cluster"],
             "driver": {"labels": {"generation": "0", "step": "etl"}},
             "executor": {"instances": 2, "cores": 2,
                          "labels": {"generation": "0", "step": "etl"}}},
}  # fmt: skip


def test_bench_app_changes_only_executors_and_share() -> None:
    app = bench_app(APP, executors=8, share=0.5)
    assert app["spec"]["executor"]["instances"] == 8 and app["spec"]["executor"]["cores"] == 2
    assert app["spec"]["arguments"] == ["etl", "--generation", "0", "--cluster", "--source", "sim",
                                        "--bench-share", "0.5"]  # fmt: skip
    assert app["metadata"]["generateName"] == "e3-g0-etl-x8-s50-"
    for part in (app["metadata"], app["spec"]["driver"], app["spec"]["executor"]):
        assert part["labels"]["step"] == "e3"
    assert APP["spec"]["executor"]["instances"] == 2


def test_schedule_warms_up_then_sweeps_each_share() -> None:
    steps = schedule([1, 8, 2], [1.0, 0.1], repeats=2)
    assert steps[0] == (8, 1.0, 0)  # rule 4: the first run (JVM, image pull) is not counted
    assert steps[1:] == [(8, 0.1, 1), (8, 0.1, 2), (2, 0.1, 1), (2, 0.1, 2), (1, 0.1, 1),
                         (1, 0.1, 2), (8, 1.0, 1), (8, 1.0, 2), (2, 1.0, 1), (2, 1.0, 2),
                         (1, 1.0, 1), (1, 1.0, 2)]  # fmt: skip


def test_bench_line_of_the_driver_log() -> None:
    log = 'INFO starting\n{"bench": "e3", "share": 0.5, "seconds": 41.2, "runs": 32}\nINFO stop\n'
    assert bench_line(log) == {"bench": "e3", "share": 0.5, "seconds": 41.2, "runs": 32}
    with pytest.raises(ValueError, match="bench"):
        bench_line("INFO nothing\n")
