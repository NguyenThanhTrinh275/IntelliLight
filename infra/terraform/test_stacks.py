"""The four Terraform stacks of milestone 10 are formatted and valid (architecture: Ứng dụng và
CI/CD, terraform fmt and validate on every PR). Nothing reaches AWS: init skips the backend."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
STACKS = ("bootstrap", "data", "cluster", "platform")
pytestmark = pytest.mark.skipif(shutil.which("terraform") is None, reason="needs terraform")


def _tf(*args: str, stack: str | None = None, env: dict[str, str] | None = None
        ) -> subprocess.CompletedProcess:  # fmt: skip
    chdir = [f"-chdir={HERE / stack}"] if stack else []
    return subprocess.run(["terraform", *chdir, *args], capture_output=True, text=True, env=env)


def _data_dir(stack: str, tmp_path: Path) -> dict[str, str]:
    """A fresh data dir: a stack once initialised for make aws-up keeps its S3 backend in
    .terraform, and init then asks for AWS credentials even with -backend=false. The providers
    already downloaded there are linked, not fetched again."""
    data = tmp_path / ".terraform"
    data.mkdir()
    if (HERE / stack / ".terraform" / "providers").is_dir():
        (data / "providers").symlink_to(HERE / stack / ".terraform" / "providers")
    return {**os.environ, "TF_DATA_DIR": str(data)}


def test_formatted() -> None:
    result = subprocess.run(["terraform", "fmt", "-check", "-recursive", str(HERE)],
                            capture_output=True, text=True)  # fmt: skip
    assert result.returncode == 0, f"terraform fmt would change: {result.stdout}"


@pytest.mark.parametrize("stack", STACKS)
def test_valid(stack: str, tmp_path: Path) -> None:
    env = _data_dir(stack, tmp_path)
    init = _tf("init", "-backend=false", "-input=false", stack=stack, env=env)
    assert init.returncode == 0, init.stderr
    result = _tf("validate", "-no-color", stack=stack, env=env)
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_stack_tags_its_resources() -> None:
    """make aws-down finds leftovers by the project and cluster tags (D-028)."""
    for stack in STACKS:
        text = (HERE / stack / "main.tf").read_text()
        assert 'project = "intellilight"' in text, stack
    for stack in ("cluster", "platform"):
        assert "cluster = var." in (HERE / stack / "main.tf").read_text(), stack


def test_node_instances_carry_the_project_tag() -> None:
    """Managed node groups do not tag their instances; the ASG must propagate project, or
    Cost Explorer misses the EC2 bill of every session (E6, D-050)."""
    text = (HERE / "cluster" / "main.tf").read_text()
    block = text[text.index('resource "aws_autoscaling_group_tag" "project"') :]
    assert "propagate_at_launch = true" in block.split("\n}\n")[0]
