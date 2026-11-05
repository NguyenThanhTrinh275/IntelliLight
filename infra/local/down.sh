#!/usr/bin/env bash
# make local-down: delete the kind cluster with its MinIO lake and Postgres.
set -euo pipefail
CLUSTER=${CLUSTER:-intellilight}
kind delete cluster --name "$CLUSTER"
