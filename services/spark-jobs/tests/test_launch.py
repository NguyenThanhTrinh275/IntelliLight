"""The file the Spark Operator runs: it runs one job module of this package as __main__."""

from __future__ import annotations

import pytest

from intellilight_spark_jobs import launch


def test_runs_a_job_module_with_its_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def run_module(name: str, **kw) -> None:
        calls.append((name, list(launch.sys.argv), kw))

    monkeypatch.setattr(launch.runpy, "run_module", run_module)
    monkeypatch.setattr(launch.sys, "argv", ["launch.py", "etl", "--generation", "1", "--cluster"])
    launch.main()
    assert calls == [("intellilight_spark_jobs.etl", ["launch.py", "--generation", "1",
                      "--cluster"], {"run_name": "__main__", "alter_sys": True})]  # fmt: skip


def test_refuses_other_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launch.sys, "argv", ["launch.py", "os"])
    with pytest.raises(SystemExit, match="etl, analytics"):
        launch.main()
