"""Spark sessions and lake paths for the batch jobs.

The lake root stays a fsspec URL everywhere (invariant 7); Spark reads and writes it through
Hadoop, so s3:// becomes s3a:// here and file:// is used as is. An s3 lake is written through the
S3A magic committer (architecture: PySpark, D-014); the endpoint of an S3-compatible store such as
MinIO on kind comes from FSSPEC_S3_ENDPOINT_URL, the variable s3fs reads too, so Python and Spark
always reach the same lake. Keys come from the pod environment, never from Spark settings
(invariant 10).

On this machine the jobs run in local mode (`local_session`). On Kubernetes the Spark Operator
submits them (`--cluster`): master, driver and executors come from the SparkApplication.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from pyspark.sql import SparkSession

S3_ENDPOINT_ENV = "FSSPEC_S3_ENDPOINT_URL"

_MAGIC_COMMITTER = {
    "spark.hadoop.fs.s3a.committer.name": "magic",
    "spark.hadoop.fs.s3a.committer.magic.enabled": "true",
    "spark.sql.sources.commitProtocolClass":
        "org.apache.spark.internal.io.cloud.PathOutputCommitProtocol",
    "spark.sql.parquet.output.committer.class":
        "org.apache.spark.internal.io.cloud.BindingParquetOutputCommitter",
}  # fmt: skip


def lake_conf(lake_root: str, environ: Mapping[str, str] = os.environ) -> dict[str, str]:
    """Spark settings needed to read and write the lake at lake_root."""
    if not lake_root.startswith("s3://"):
        return {}
    conf = {
        **_MAGIC_COMMITTER,
        "spark.hadoop.fs.s3a.impl": "org.apache.hadoop.fs.s3a.S3AFileSystem",
    }
    endpoint = environ.get(S3_ENDPOINT_ENV)
    if endpoint:
        conf |= {
            "spark.hadoop.fs.s3a.endpoint": endpoint,
            "spark.hadoop.fs.s3a.path.style.access": "true",
            "spark.hadoop.fs.s3a.connection.ssl.enabled": str(endpoint.startswith("https")).lower(),
        }
    return conf


def _with_conf(builder: SparkSession.Builder, conf: Mapping[str, str]) -> SparkSession.Builder:
    for key, value in conf.items():
        builder = builder.config(key, value)
    return builder


def local_session(
    app: str, shuffle_partitions: int = 8, driver_memory: str = "4g", lake_root: str = ""
) -> SparkSession:
    """A Spark session on this machine (laptop runs, make loop, tests)."""
    builder = (
        SparkSession.builder.appName(app)
        .master("local[*]")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.driver.memory", driver_memory)
        .config("spark.ui.enabled", "false")
    )
    return _with_conf(builder, lake_conf(lake_root)).getOrCreate()


def cluster_session(app: str, lake_root: str) -> SparkSession:
    """The session of a job submitted by the Spark Operator; resources come from its spec."""
    builder = SparkSession.builder.appName(app).config("spark.sql.session.timeZone", "UTC")
    return _with_conf(builder, lake_conf(lake_root)).getOrCreate()


def job_session(app: str, lake_root: str, cluster: bool) -> SparkSession:
    return cluster_session(app, lake_root) if cluster else local_session(app, lake_root=lake_root)


def hadoop_path(url: str) -> str:
    """The Hadoop URI Spark uses for a lake URL."""
    if url.startswith("file://"):
        return url
    if url.startswith("s3://"):
        return "s3a://" + url[len("s3://") :]
    raise ValueError(f"Spark cannot reach {url!r}; use a file:// or s3:// lake (not memory://)")
