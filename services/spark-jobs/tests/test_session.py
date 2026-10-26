"""Spark settings for the lake: nothing for file://, S3A with the magic committer for s3://, and
the MinIO endpoint of kind from the same variable s3fs reads (milestone 8)."""

from __future__ import annotations

import pytest

from intellilight_spark_jobs.session import S3_ENDPOINT_ENV, hadoop_path, lake_conf

COMMITTER = {
    "spark.hadoop.fs.s3a.committer.name": "magic",
    "spark.hadoop.fs.s3a.committer.magic.enabled": "true",
    "spark.sql.sources.commitProtocolClass":
        "org.apache.spark.internal.io.cloud.PathOutputCommitProtocol",
    "spark.sql.parquet.output.committer.class":
        "org.apache.spark.internal.io.cloud.BindingParquetOutputCommitter",
}  # fmt: skip


def test_a_file_lake_needs_no_settings() -> None:
    assert lake_conf("file:///tmp/data", {S3_ENDPOINT_ENV: "http://minio:9000"}) == {}


def test_an_s3_lake_on_aws_uses_the_magic_committer() -> None:
    conf = lake_conf("s3://intellilight-lake", {})
    assert conf == {
        **COMMITTER,
        "spark.hadoop.fs.s3a.impl": "org.apache.hadoop.fs.s3a.S3AFileSystem",
    }


def test_an_s3_lake_on_minio_uses_its_endpoint_and_path_style() -> None:
    conf = lake_conf("s3://intellilight-lake", {S3_ENDPOINT_ENV: "http://minio.platform:9000"})
    assert conf["spark.hadoop.fs.s3a.endpoint"] == "http://minio.platform:9000"
    assert conf["spark.hadoop.fs.s3a.path.style.access"] == "true"
    assert conf["spark.hadoop.fs.s3a.connection.ssl.enabled"] == "false"
    assert {k: conf[k] for k in COMMITTER} == COMMITTER
    https = lake_conf("s3://lake", {S3_ENDPOINT_ENV: "https://s3.example:443"})
    assert https["spark.hadoop.fs.s3a.connection.ssl.enabled"] == "true"


def test_no_credentials_in_the_settings() -> None:
    """Keys come from the environment of the pod (invariant 10), never from Spark settings."""
    environ = {S3_ENDPOINT_ENV: "http://minio:9000", "AWS_ACCESS_KEY_ID": "x",
               "AWS_SECRET_ACCESS_KEY": "y"}  # fmt: skip
    conf = lake_conf("s3://lake", environ)
    assert not [k for k in conf if "key" in k.lower() or "secret" in k.lower()]


def test_hadoop_paths() -> None:
    assert hadoop_path("s3://lake/gold/x") == "s3a://lake/gold/x"
    assert hadoop_path("file:///tmp/x") == "file:///tmp/x"
    with pytest.raises(ValueError, match="memory"):
        hadoop_path("memory://x")
