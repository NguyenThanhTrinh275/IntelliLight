"""Locate external scenario/config/output data for the repository CLI."""
from __future__ import annotations

import os
from pathlib import Path


def repository_root() -> Path:
    """Use an explicit data root or find the checkout containing this package.

    The CLI keeps scenario/config/output files outside the Python distribution.
    A wheel installation therefore needs INTELLILIGHT_ROOT set to a directory
    containing those files. Importing the runtime itself needs no checkout.
    """
    configured = os.environ.get("INTELLILIGHT_ROOT")
    if configured:
        root = Path(configured).expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"INTELLILIGHT_ROOT is not a directory: {root}")
        return root
    for root in Path(__file__).resolve().parents:
        if (root / "packages/rl/pyproject.toml").is_file() and (root / "scenarios").is_dir():
            return root
    raise RuntimeError(
        "Set INTELLILIGHT_ROOT to the directory containing packages/rl/configs, "
        "scenarios and outputs when running the CLI outside an editable checkout."
    )
