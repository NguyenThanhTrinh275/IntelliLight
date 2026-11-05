"""A local Spark session for the job tests; spark_synthetic builds their lakes."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # lets the tests import spark_synthetic


@pytest.fixture(scope="session")
def spark():
    if shutil.which("java") is None:
        pytest.skip("Spark needs Java 17")
    from intellilight_spark_jobs.session import local_session

    session = local_session("intellilight-tests", shuffle_partitions=4)
    yield session
    session.stop()


@pytest.fixture
def lake_root(tmp_path: Path) -> Iterator[Path]:
    yield tmp_path / "lake"
