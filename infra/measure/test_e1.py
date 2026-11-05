"""E1, E4 and E5b: the order of the sweep, the bench Job and what each repeat measures (D-050)."""

from __future__ import annotations

import pytest
from e1 import (
    Sample,
    Step,
    bench_job,
    e5b_metrics,
    instance_id,
    kind_container,
    schedule,
    track_metrics,
)


def test_schedule_starts_cold_at_the_widest_level_and_kills_once() -> None:
    """Rule 2: nodes are up before E1 is timed, so the cold first repeat (E4) runs at the widest
    level and the levels go down; rule 3: three repeats, one for the slow levels; the repeat with
    a killed node (E5b) comes on top of the three of its level."""
    steps = schedule([1, 4, 16, 2], repeats=3, single=[1, 2], kill=16)
    assert steps == [
        Step(16, 0, "cold"),
        Step(16, 1, "kill"), Step(16, 1, "e1"), Step(16, 2, "e1"), Step(16, 3, "e1"),
        Step(4, 1, "e1"), Step(4, 2, "e1"), Step(4, 3, "e1"),
        Step(2, 1, "e1"),
        Step(1, 1, "e1"),
    ]  # fmt: skip
    assert schedule([8], repeats=1, single=[], kill=None) == [Step(8, 0, "cold"), Step(8, 1, "e1")]
    with pytest.raises(ValueError, match="kill"):
        schedule([8, 4], repeats=3, single=[], kill=2)


JOB = {
    "apiVersion": "batch/v1", "kind": "Job",
    "metadata": {"generateName": "g0-collect-", "namespace": "jobs",
                 "labels": {"generation": "0", "step": "collect"}},
    "spec": {"completions": 64, "parallelism": 32,
             "template": {"metadata": {"labels": {"generation": "0", "step": "collect"}},
                          "spec": {"nodeSelector": {"intellilight.io/pool": "batch"}}}},
}  # fmt: skip


def test_bench_job_only_changes_the_parallelism_and_its_labels() -> None:
    job = bench_job(JOB, workers=4)
    assert job["spec"]["parallelism"] == 4 and job["spec"]["completions"] == 64
    assert job["metadata"]["generateName"] == "e1-g0-collect-w4-"
    for labels in (job["metadata"]["labels"], job["spec"]["template"]["metadata"]["labels"]):
        assert labels == {"generation": "0", "step": "e1"}  # cost of the bench apart (E6)
    assert job["spec"]["template"]["spec"] == JOB["spec"]["template"]["spec"]
    assert JOB["spec"]["parallelism"] == 32  # the template is not changed


def test_metrics_of_one_repeat() -> None:
    samples = [Sample(0, 0, 0, 0), Sample(40, 3, 0, 1), Sample(95, 32, 0, 4),
               Sample(150, 20, 50, 4), Sample(181, 0, 64, 3)]  # fmt: skip
    got = track_metrics(samples, workers=32, runs=64)
    assert got == {"first_pod_running_s": 40, "full_parallelism_s": 95, "max_running": 32,
                   "max_nodes": 4}  # fmt: skip
    # pods too short to ever run 32 at once: no full_parallelism_s
    short = track_metrics([Sample(0, 0, 0, 2), Sample(5, 10, 54, 2)], workers=32, runs=64)
    assert short["full_parallelism_s"] is None and short["max_running"] == 10


def test_e5b_compares_with_the_median_of_its_level() -> None:
    got = e5b_metrics(130.0, [100.0, 90.0, 110.0], succeeded=64, runs=64, same=64)
    assert got == {"seconds": 130.0, "extra_seconds": 30.0, "succeeded": 64, "runs": 64,
                   "same_data_runs": 64}  # fmt: skip


@pytest.mark.parametrize(
    ("provider", "expected"),
    [("aws:///us-east-1a/i-0123456789abcdef0", "i-0123456789abcdef0"),
     ("kind://docker/intellilight/intellilight-worker", None), ("", None)],
)  # fmt: skip
def test_instance_id(provider: str, expected: str | None) -> None:
    assert instance_id(provider) == expected


@pytest.mark.parametrize(
    ("provider", "expected"),
    [("kind://docker/intellilight/intellilight-worker2", "intellilight-worker2"),
     ("aws:///us-east-1a/i-0123456789abcdef0", None)],
)  # fmt: skip
def test_kind_node_container(provider: str, expected: str | None) -> None:
    """kind has no autoscaler to replace a lost node: E5b restarts its container instead, and
    its kubelet registers the node again with the labels of the kind config."""
    assert kind_container(provider) == expected
