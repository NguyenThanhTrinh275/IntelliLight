"""The web builds: TypeScript types check (milestone 11, D-046). Skipped without node_modules."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.mark.skipif(shutil.which("npm") is None or not (HERE / "node_modules").is_dir(),
                    reason="needs npm and `npm ci` in services/web")  # fmt: skip
def test_typescript_types_check() -> None:
    result = subprocess.run(["npm", "run", "--silent", "typecheck"], cwd=HERE,
                            capture_output=True, text=True)  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
