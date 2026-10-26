#!/usr/bin/env bash
# Run a command on this machine against the MinIO lake of the kind cluster, through a
# port-forward, with the same variables as the pods (keys read from the cluster, never stored):
#   infra/local/with-lake.sh uv run python -c "..."
set -euo pipefail
CLUSTER=${CLUSTER:-intellilight}
CTX=kind-$CLUSTER
PORT=${LAKE_PORT:-19000}
k() { kubectl --context "$CTX" "$@"; }
k -n platform port-forward svc/minio "$PORT:9000" >/dev/null 2>&1 &
forward=$!
trap 'kill $forward 2>/dev/null || true' EXIT
for _ in $(seq 1 50); do
  (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null && break
  sleep 0.2
done
INTELLILIGHT_LAKE_URL=s3://intellilight-lake \
FSSPEC_S3_ENDPOINT_URL="http://127.0.0.1:$PORT" \
AWS_DEFAULT_REGION=us-east-1 \
AWS_ACCESS_KEY_ID=$(k -n jobs get secret lake-credentials -o jsonpath='{.data.AWS_ACCESS_KEY_ID}' | base64 -d) \
AWS_SECRET_ACCESS_KEY=$(k -n jobs get secret lake-credentials -o jsonpath='{.data.AWS_SECRET_ACCESS_KEY}' | base64 -d) \
  "$@"
