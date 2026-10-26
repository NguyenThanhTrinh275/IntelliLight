"""The four Terraform stacks of milestone 10 are formatted and valid (architecture: Ứng dụng và
CI/CD, terraform fmt and validate on every PR). Nothing reaches AWS: init skips the backend."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
STACKS = ("bootstrap", "data", "cluster", "platform")
pytestmark = pytest.mark.skipif(shutil.which("terraform") is None, reason="needs terraform")


def _tf(*args: str, stack: str | None = None) -> subprocess.CompletedProcess:
    chdir = [f"-chdir={HERE / stack}"] if stack else []
    return subprocess.run(["terraform", *chdir, *args], capture_output=True, text=True)


def test_formatted() -> None:
    result = subprocess.run(["terraform", "fmt", "-check", "-recursive", str(HERE)],
                            capture_output=True, text=True)  # fmt: skip
    assert result.returncode == 0, f"terraform fmt would change: {result.stdout}"


@pytest.mark.parametrize("stack", STACKS)
def test_valid(stack: str) -> None:
    init = _tf("init", "-backend=false", "-input=false", stack=stack)
    assert init.returncode == 0, init.stderr
    result = _tf("validate", "-no-color", stack=stack)
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_stack_tags_its_resources() -> None:
    """make aws-down finds leftovers by the project and cluster tags (D-028)."""
    for stack in STACKS:
        text = (HERE / stack / "main.tf").read_text()
        assert 'project = "intellilight"' in text, stack
    for stack in ("cluster", "platform"):
        assert "cluster = var." in (HERE / stack / "main.tf").read_text(), stack
