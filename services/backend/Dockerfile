# syntax=docker/dockerfile:1.7
# Backend API of the web (milestone 11): `python -m intellilight_backend serve|init-db`.
# Build from the repo root:
#   docker build -f services/backend/Dockerfile -t intellilight/backend:<tag> .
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
    uv sync --frozen --no-dev --package intellilight-backend --no-install-workspace
COPY packages/core/src packages/core/src
COPY services/backend/src services/backend/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package intellilight-backend --no-editable

FROM ${PYTHON_IMAGE}
RUN useradd --uid 10001 --create-home app
COPY --from=build /app/.venv /app/.venv
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
CMD ["python", "-m", "intellilight_backend", "serve", "--port", "8080"]
