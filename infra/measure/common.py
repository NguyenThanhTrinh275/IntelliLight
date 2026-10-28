"""Shared pieces of the milestone 13 measurements (architecture: Thí nghiệm và cách đo, D-050).

Every measurement appends rows to one CSV (rule 6): experiment, parameters, repeat, metric,
value, image tag and time. Jobs and SparkApplications are built from the manifests of the
WorkflowTemplate deployed in the cluster, so a measurement runs exactly what a generation runs,
with one knob changed.
"""

from __future__ import annotations

import csv
import json
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

RESULT_COLUMNS = ("experiment", "params", "repeat", "metric", "value", "image_tag", "at")


def params_text(params: dict[str, object]) -> str:
    """workers=32;runs=64: one cell, stable order."""
    return ";".join(f"{k}={params[k]}" for k in sorted(params))


def result_rows(
    experiment: str,
    params: dict[str, object],
    repeat: int,
    metrics: dict[str, float | int | None],
    image_tag: str,
    at: datetime | None = None,
) -> list[dict[str, object]]:
    stamp = (at or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {"experiment": experiment, "params": params_text(params), "repeat": repeat,
         "metric": name, "value": value, "image_tag": image_tag, "at": stamp}
        for name, value in metrics.items() if value is not None
    ]  # fmt: skip


def append_results(path: Path, rows: Iterable[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RESULT_COLUMNS)
        if new:
            writer.writeheader()
        writer.writerows(rows)


def read_results(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def template_manifest(workflow_template: dict, template: str, params: dict[str, str]) -> dict:
    """The resource manifest of one template after Argo would substitute its parameters."""
    found = [t for t in workflow_template["spec"]["templates"] if t["name"] == template]
    if not found or "resource" not in found[0]:
        raise KeyError(f"no resource template {template!r}")
    manifest = found[0]["resource"]["manifest"]
    for name, value in params.items():
        manifest = manifest.replace("{{" + name + "}}", value)
    if "{{" in manifest:
        raise ValueError(f"unsubstituted parameters left in {template}: {manifest}")
    return yaml.safe_load(manifest)


def parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def seconds_between(start: str | None, end: str | None) -> float | None:
    a, b = parse_time(start), parse_time(end)
    return None if a is None or b is None else (b - a).total_seconds()


def label_selector(labels: dict[str, str] | None) -> str:
    return ",".join(f"{k}={v}" for k, v in sorted((labels or {}).items()))


class Kube:
    """kubectl in one context; every call raises on failure."""

    def __init__(self, context: str) -> None:
        self.context = context

    def run(self, *args: str, stdin: str | None = None) -> str:
        result = subprocess.run(["kubectl", "--context", self.context, *args], input=stdin,
                                capture_output=True, text=True, check=True)  # fmt: skip
        return result.stdout

    def json(self, *args: str) -> Any:
        return json.loads(self.run(*args, "-o", "json"))

    def create(self, manifest: dict) -> str:
        """kind/name of the created object."""
        return self.run("create", "-f", "-", "-o", "name", stdin=json.dumps(manifest)).strip()

    def workflow_template(self, name: str, namespace: str = "jobs") -> dict:
        return self.json("-n", namespace, "get", "workflowtemplates.argoproj.io", name)

    def image_tag(self, namespace: str = "jobs") -> str:
        """Tag of the images the generation runs, from its static step."""
        templates = self.workflow_template("generation", namespace)["spec"]["templates"]
        static = next(t for t in templates if t["name"] == "static")
        return static["container"]["image"].rsplit(":", 1)[-1]

    def node_count(self, selector: dict[str, str] | None) -> int:
        nodes = self.json("get", "nodes", "-l", label_selector(selector)) if selector else \
            self.json("get", "nodes")  # fmt: skip
        return len(nodes["items"])
