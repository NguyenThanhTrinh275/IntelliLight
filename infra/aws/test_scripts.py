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
    steps = ["export_metrics.py", 'type=="LoadBalancer"', "delete pvc",
             "tf.sh\" platform destroy", "tf.sh\" cluster destroy", "leftovers.py"]  # fmt: skip
    positions = [text.index(s) for s in steps]
    assert positions == sorted(positions)


def test_public_web_is_opt_in_and_never_open_to_all() -> None:
    """WEB_PUBLIC=1 adds the load balancer web-public, open to WEB_ALLOW or else to this machine's
    address only; the operator's password crosses it in plain HTTP."""
    text = (HERE / "up.sh").read_text()
    assert "WEB_PUBLIC=${WEB_PUBLIC:-0}" in text
    assert "web.public.enabled=true" in text and "web.public.sourceRanges=" in text
    assert "checkip.amazonaws.com" in text and "0.0.0.0/0" not in text


def test_nodes_running_before_the_asg_tag_get_the_project_tag() -> None:
    """The system pool starts with the cluster, before its ASG propagates project (E6)."""
    text = (HERE / "up.sh").read_text()
    tag = text.index("Key=project,Value=intellilight")
    assert text.index('tf.sh" cluster apply') < tag < text.index('tf.sh" platform apply')
    assert "tag:eks:cluster-name,Values=$CLUSTER" in text
