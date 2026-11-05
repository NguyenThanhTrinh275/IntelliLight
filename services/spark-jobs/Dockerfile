# syntax=docker/dockerfile:1.7
# Spark etl and analytics for the Spark Operator (milestone 8). Driver and executors use this
# image. Spark is the pyspark 3.5.9 of uv.lock (SPARK_HOME is its package directory) on Java 17
# (D-040), so the job code and Spark always match; the official Spark image ships Python 3.10.
# Added jars for s3a and the magic committer (architecture: PySpark), checked by sha256:
# hadoop-aws matches the Hadoop 3.3.4 inside pyspark. aws-java-sdk-bundle is the last SDK v1
# (1.12.797) instead of the 1.12.262 it was built with: 1.12.262 refuses the EKS Pod Identity
# endpoint (D-045). The Kafka source of Spark Streaming (D-033) is spark-sql-kafka-0-10 of the
# same Spark with the kafka-clients and commons-pool2 versions of its pom (milestone 12).
# World-readable, since the jobs run as uid 185. Build from the root:
#   docker build -f services/spark-jobs/Dockerfile -t intellilight/spark-jobs:<tag> .
ARG PYTHON_IMAGE=python:3.12.12-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.10

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY packages/core/pyproject.toml packages/core/
COPY services/sim-worker/pyproject.toml services/sim-worker/
COPY services/spark-jobs/pyproject.toml services/spark-jobs/
COPY services/trainer/pyproject.toml services/trainer/
COPY services/policy-service/pyproject.toml services/policy-service/
COPY services/backend/pyproject.toml services/backend/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package intellilight-spark-jobs --no-install-workspace
COPY packages/core/src packages/core/src
COPY services/spark-jobs/src services/spark-jobs/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package intellilight-spark-jobs --no-editable
ARG MAVEN=https://repo1.maven.org/maven2
ADD --checksum=sha256:53f9ae03c681a30a50aa17524bd9790ab596b28481858e54efd989a826ed3a4a \
    ${MAVEN}/org/apache/hadoop/hadoop-aws/3.3.4/hadoop-aws-3.3.4.jar /jars/
ADD --checksum=sha256:251115656f2b66ad644b6fc69152db5275ed26d8747fecabe59ac59bc1a4b42b \
    ${MAVEN}/com/amazonaws/aws-java-sdk-bundle/1.12.797/aws-java-sdk-bundle-1.12.797.jar /jars/
ADD --checksum=sha256:961b0196f7e4d088bdc8de5c7708d60ddacbab20a0f298d6841d6fd408104793 \
    ${MAVEN}/org/apache/spark/spark-hadoop-cloud_2.12/3.5.9/spark-hadoop-cloud_2.12-3.5.9.jar /jars/
ADD --checksum=sha256:fed393dcc3ef70611fe3d4f35ae78a8ea7c55301fd4cdd66c5dc97fcfaa5a00f \
    ${MAVEN}/org/apache/spark/spark-sql-kafka-0-10_2.12/3.5.9/spark-sql-kafka-0-10_2.12-3.5.9.jar /jars/
ADD --checksum=sha256:e82612e6070438c5ea48b08c74f367a6d214a390bdf6dcf3ff316dca592ddda5 \
    ${MAVEN}/org/apache/spark/spark-token-provider-kafka-0-10_2.12/3.5.9/spark-token-provider-kafka-0-10_2.12-3.5.9.jar /jars/
ADD --checksum=sha256:9d0a9058c8ede79db6e54ae378ed16fe8d1bead2894635a4aa6aa0b7981668c6 \
    ${MAVEN}/org/apache/kafka/kafka-clients/3.4.1/kafka-clients-3.4.1.jar /jars/
ADD --checksum=sha256:ea0505ee7515e58b1ac0e686e4d1a5d9f7d808e251a61bc371aa0595b9963f83 \
    ${MAVEN}/org/apache/commons/commons-pool2/2.11.1/commons-pool2-2.11.1.jar /jars/
RUN install -m 0644 /jars/*.jar /app/.venv/lib/python3.12/site-packages/pyspark/jars/

FROM ${PYTHON_IMAGE}
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless tini procps \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 185 --create-home spark \
    && mkdir -p /opt/spark/work-dir && chown spark /opt/spark/work-dir
COPY --from=build /app/.venv /app/.venv
COPY services/spark-jobs/docker/entrypoint.sh /opt/entrypoint.sh
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 \
    SPARK_HOME=/app/.venv/lib/python3.12/site-packages/pyspark \
    PYSPARK_PYTHON=/app/.venv/bin/python PYSPARK_DRIVER_PYTHON=/app/.venv/bin/python \
    PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /opt/spark/work-dir
USER 185
ENTRYPOINT ["/opt/entrypoint.sh"]
