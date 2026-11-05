"""Submitting a generation from a WorkflowTemplate and reading its steps back (milestone 8)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "generation", Path(__file__).with_name("generation.py")
)
generation = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generation)  # type: ignore[union-attr]


def test_workflow_from_a_template() -> None:
    wf = generation.workflow_manifest("generation", {"generation": "1", "map": "dbp"}, "jobs")
    assert wf == {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Workflow",
        "metadata": {"generateName": "generation-", "namespace": "jobs",
                     "labels": {"app.kubernetes.io/part-of": "intellilight"}},
        "spec": {"workflowTemplateRef": {"name": "generation"},
                 "arguments": {"parameters": [{"name": "generation", "value": "1"},
                                              {"name": "map", "value": "dbp"}]}},
    }  # fmt: skip


def test_parameters_parse() -> None:
    assert generation.parse_params(["generation=1", "reason=v2 stalls at 7=00"]) == {
        "generation": "1", "reason": "v2 stalls at 7=00"}  # fmt: skip
    with pytest.raises(ValueError, match="name=value"):
        generation.parse_params(["generation"])


WORKFLOW = {
    "metadata": {"name": "generation-abc"},
    "status": {
        "phase": "Succeeded", "startedAt": "2026-10-26T01:00:00Z",
        "finishedAt": "2026-10-26T01:10:30Z",
        "nodes": {
            "a": {"type": "Steps", "displayName": "generation-abc", "phase": "Succeeded"},
            "b": {"type": "Pod", "displayName": "static", "templateName": "static",
                  "phase": "Succeeded", "startedAt": "2026-10-26T01:00:05Z",
                  "finishedAt": "2026-10-26T01:00:35Z"},
            "c": {"type": "Skipped", "displayName": "learn", "phase": "Skipped"},
            "d": {"type": "Retry", "displayName": "plan-collect", "phase": "Succeeded",
                  "startedAt": "2026-10-26T01:00:40Z", "finishedAt": "2026-10-26T01:01:00Z"},
            "e": {"type": "Pod", "displayName": "plan-collect(0)", "templateName": "plan",
                  "phase": "Succeeded", "startedAt": "2026-10-26T01:00:40Z",
                  "finishedAt": "2026-10-26T01:01:00Z",
                  "outputs": {"parameters": [{"name": "count", "value": "12"}]}},
            "f": {"type": "Pod", "displayName": "collect", "templateName": "simulate",
                  "phase": "Running", "startedAt": "2026-10-26T01:01:05Z"},
        },
    },
}  # fmt: skip


def test_steps_in_start_order_with_durations() -> None:
    rows = generation.step_rows(WORKFLOW)
    assert [(r["step"], r["phase"], r["seconds"]) for r in rows] == [
        ("static", "Succeeded", 30.0), ("plan-collect(0)", "Succeeded", 20.0),
        ("collect", "Running", None),
    ]  # fmt: skip
    assert rows[1]["outputs"] == {"count": "12"}
    summary = generation.summary(WORKFLOW)
    assert (summary["workflow"], summary["phase"], summary["seconds"]) == (
        "generation-abc", "Succeeded", 630.0)  # fmt: skip
