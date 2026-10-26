"""Rules of the aws shell scripts learnt on the first EKS session (milestone 10, D-045)."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).parent


def test_exported_keys_live_in_a_subshell_only() -> None:
    """Keys from `aws configure export-credentials` expire within the hour; left in the script's
    environment they took over from the login session and broke terraform destroy midway."""
    for script in HERE.glob("*.sh"):
        for line in script.read_text().splitlines():
            if "export-credentials" in line and not line.lstrip().startswith("#"):
                assert re.search(r"\(\s*eval", line), f"{script.name}: {line.strip()}"


def test_image_tags_are_passed_as_strings() -> None:
    """An all-digit commit such as 8344753 is a number to helm --set."""
    for script in (HERE / "up.sh", HERE.parent / "local" / "up.sh"):
        text = script.read_text()
        assert '--set-string "images.tag=' in text and '--set "images.tag=' not in text


def test_destroy_order_follows_d028() -> None:
    text = (HERE / "down.sh").read_text()
    steps = ["export_metrics.py", "delete pvc", "tf.sh\" platform destroy",
             "tf.sh\" cluster destroy", "leftovers.py"]  # fmt: skip
    positions = [text.index(s) for s in steps]
    assert positions == sorted(positions)
