"""Spark sessions and lake paths for the batch jobs.

The lake root stays a fsspec URL everywhere (invariant 7); Spark reads and writes it through
Hadoop, so s3:// becomes s3a:// here and file:// is used as is. The S3A committer settings of
the cluster (architecture: PySpark) come with the Spark Operator in milestone 8.
"""

from __future__ import annotations

from pyspark.sql import SparkSession


def local_session(app: str, shuffle_partitions: int = 8, driver_memory: str = "4g") -> SparkSession:
    """A Spark session on this machine (laptop runs, make loop, tests)."""
    return (
        SparkSession.builder.appName(app)
        .master("local[*]")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.driver.memory", driver_memory)
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )


def hadoop_path(url: str) -> str:
    """The Hadoop URI Spark uses for a lake URL."""
    if url.startswith("file://"):
        return url
    if url.startswith("s3://"):
        return "s3a://" + url[len("s3://") :]
    raise ValueError(f"Spark cannot reach {url!r}; use a file:// or s3:// lake (not memory://)")
