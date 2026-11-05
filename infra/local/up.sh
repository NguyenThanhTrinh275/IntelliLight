#!/usr/bin/env bash
# make local-up: the kind cluster of milestone 8 with MinIO, Argo Workflows, the Spark Operator,
# the Strimzi operator (milestone 12) and the intellilight chart (Postgres, WorkflowTemplates; from
# milestone 9 the Policy Service and the Live Simulator in namespace serving), then the images of
# IMAGE_TAG.
# Safe to rerun. Keys are random, made once and kept only in Secrets of the cluster
# (invariant 10); they are passed to kubectl on stdin, never on the command line.
set -euo pipefail

CLUSTER=${CLUSTER:-intellilight}
IMAGE_TAG=${IMAGE_TAG:?set IMAGE_TAG (make images prints it)}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
CTX=kind-$CLUSTER
ARGO_CHART_VERSION=2.0.14          # Argo Workflows v4.1.6
SPARK_OPERATOR_CHART_VERSION=2.2.1 # submission client Spark 3.5.5 (D-042)
STRIMZI_CHART_VERSION=1.3.0        # Kafka in KRaft mode for the streaming monitor (D-047)

k() { kubectl --context "$CTX" "$@"; }

if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER" --config "$HERE/kind.yaml"
fi
for ns in platform jobs serving; do
  k create namespace "$ns" --dry-run=client -o yaml | k apply -f - >/dev/null
done

secret_key() {  # namespace secret key -> decoded value, empty if missing
  k -n "$1" get secret "$2" -o "jsonpath={.data.$3}" 2>/dev/null | base64 -d || true
}
apply_secret() {  # namespace name; KEY=value lines on stdin
  k -n "$1" create secret generic "$2" --from-env-file=/dev/stdin --dry-run=client -o yaml \
    | k apply -f - >/dev/null
}

user=$(secret_key platform minio-credentials root-user)
password=$(secret_key platform minio-credentials root-password)
if [ -z "$user" ] || [ -z "$password" ]; then
  user="intellilight-$(openssl rand -hex 4)"
  password=$(openssl rand -hex 24)
fi
printf 'root-user=%s\nroot-password=%s\n' "$user" "$password" | apply_secret platform minio-credentials
for ns in platform jobs serving; do  # platform: the Backend reads the map in static/
  printf 'AWS_ACCESS_KEY_ID=%s\nAWS_SECRET_ACCESS_KEY=%s\n' "$user" "$password" \
    | apply_secret "$ns" lake-credentials
done

pg_password=$(secret_key platform postgres-credentials password)
[ -n "$pg_password" ] || pg_password=$(openssl rand -hex 24)
for ns in platform jobs serving; do
  printf 'password=%s\n' "$pg_password" | apply_secret "$ns" postgres-credentials
done

# The operator's password of the web (D-031): `make ui-password` prints it
web_password=$(secret_key platform backend-credentials password)
[ -n "$web_password" ] || web_password=$(openssl rand -hex 12)
printf 'password=%s\n' "$web_password" | apply_secret platform backend-credentials

k apply -f "$HERE/minio.yaml" >/dev/null

helm upgrade --install argo-workflows argo-workflows --kube-context "$CTX" -n platform \
  --repo https://argoproj.github.io/argo-helm --version "$ARGO_CHART_VERSION" \
  -f "$HERE/argo-values.yaml" --wait --timeout 10m
helm upgrade --install spark-operator spark-operator --kube-context "$CTX" -n platform \
  --repo https://kubeflow.github.io/spark-operator --version "$SPARK_OPERATOR_CHART_VERSION" \
  -f "$HERE/spark-operator-values.yaml" --wait --timeout 10m
# the operator only: Kafka itself starts with the chart's streaming.enabled (make m12-stream)
helm upgrade --install strimzi strimzi-kafka-operator --kube-context "$CTX" -n platform \
  --repo https://strimzi.io/charts/ --version "$STRIMZI_CHART_VERSION" --wait --timeout 10m

for image in sim-worker spark-jobs trainer policy-service backend web; do
  kind load docker-image --name "$CLUSTER" "intellilight/$image:$IMAGE_TAG"
done

helm upgrade --install intellilight "$ROOT/infra/helm/intellilight" --kube-context "$CTX" \
  -n platform -f "$ROOT/infra/helm/intellilight/values-kind.yaml" \
  --set-string "images.tag=$IMAGE_TAG" --wait --timeout 10m
k -n platform rollout status deployment/minio --timeout 5m
k -n platform rollout status statefulset/postgres --timeout 5m
k -n serving rollout status deployment/policy-service --timeout 5m
k -n platform rollout status deployment/backend --timeout 5m
echo "kind cluster $CLUSTER ready with images $IMAGE_TAG (context $CTX)"
