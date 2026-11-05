"""Entry file of the SparkApplications (milestone 8).

The Spark Operator runs a file (mainApplicationFile), while etl and analytics are modules of
this package with relative imports. This file takes the job name as its first argument and runs
that module as __main__ with the remaining arguments:

    launch.py etl --generation 1 --cluster
"""

from __future__ import annotations

import runpy
import sys

JOBS = ("etl", "analytics", "streaming", "final-test")  # Kubernetes names: no underscore


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in JOBS:
        raise SystemExit(f"usage: launch.py {{{', '.join(JOBS)}}} [args]")
    job = sys.argv.pop(1)
    module = f"intellilight_spark_jobs.{job.replace('-', '_')}"
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
