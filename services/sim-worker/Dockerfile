# syntax=docker/dockerfile:1.7
# Scenario Builder and Simulation Worker (milestone 8). Build from the repo root:
#   docker build -f services/sim-worker/Dockerfile -t intellilight/sim-worker:<tag> .
#
# SUMO 1.27.1 comes from the official Eclipse SUMO wheels (eclipse-sumo, libsumo), checked by
# sha256 and unpacked into SUMO_HOME with the layout of the apt package: binaries in bin/, tools
# and libsumo in tools/ (D-042). The SUMO PPA no longer serves 1.27.1, and the wheels stay out of
# the uv workspace, so the code finds SUMO exactly as on a laptop (scenario/sumo.py).
ARG PYTHON_IMAGE=python:3.12.12-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.10
# System libraries the manylinux wheels leave to the OS (the apt package pulls them in too)
ARG SUMO_SYSTEM_LIBS="libgl1 libx11-6 libxext6 libxrender1 libexpat1"

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS sumo
ARG SUMO_SYSTEM_LIBS
RUN apt-get update && apt-get install -y --no-install-recommends unzip ${SUMO_SYSTEM_LIBS} \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:97abddcb7395c25538f22a272ef67ca77c8a625d3eec6010eed5b62dfac011f3 \
    https://files.pythonhosted.org/packages/b2/00/0b88a931c50e277a46ee6110216ef8ca299b064cca82d1fc481d4155754a/eclipse_sumo-1.27.1-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl \
    /tmp/eclipse_sumo.whl
ADD --checksum=sha256:f68e551cbd3a73dbfd76c9ace3156c04db5f7dce45af3909c3891cca7c3a36b9 \
    https://files.pythonhosted.org/packages/3e/f6/70026c1c85f7dfb7759f9272570c0c2d6129fac00594867466f741322d0a/libsumo-1.27.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl \
    /tmp/libsumo.whl
# eclipse_sumo.libs/ must stay next to sumo/, and libsumo.libs/ next to libsumo/ (RPATH $ORIGIN)
RUN unzip -q /tmp/eclipse_sumo.whl -d /opt/sumo-wheel \
    && unzip -q /tmp/libsumo.whl -d /opt/sumo-wheel/sumo/tools \
    && rm -rf /opt/sumo-wheel/*.dist-info /opt/sumo-wheel/sumo/tools/*.dist-info \
        /opt/sumo-wheel/sumo/bin/sumo-gui /opt/sumo-wheel/sumo/bin/netedit \
    && /opt/sumo-wheel/sumo/bin/sumo --version | head -1 | grep -qx "Eclipse SUMO sumo 1.27.1"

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
    uv sync --frozen --no-dev --package intellilight-sim-worker --no-install-workspace
COPY packages/core/src packages/core/src
COPY services/sim-worker/src services/sim-worker/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package intellilight-sim-worker --no-editable

FROM ${PYTHON_IMAGE}
ARG SUMO_SYSTEM_LIBS
RUN apt-get update && apt-get install -y --no-install-recommends ${SUMO_SYSTEM_LIBS} \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home app
COPY --from=sumo /opt/sumo-wheel /opt/sumo-wheel
COPY --from=build /app/.venv /app/.venv
COPY scenarios /app/scenarios
WORKDIR /app
ENV SUMO_HOME=/opt/sumo-wheel/sumo PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER 10001
CMD ["python", "-m", "intellilight_sim_worker.worker", "--help"]
