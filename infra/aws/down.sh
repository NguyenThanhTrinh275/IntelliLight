#!/usr/bin/env bash
# make aws-down, in the order of D-028:
#   0. wait for the batch and serving pools to be back at 0 nodes (the Cluster Autoscaler's job);
#   1. export the Prometheus series of the session to reports/ and the lake (make export-metrics);
#   2. remove what controllers created outside Terraform: workflows and Spark jobs, Ingresses,
#      Services of type LoadBalancer, then every PVC, and wait until their EBS volumes are gone;
#   3. terraform destroy platform, then cluster;
#   4. check that nothing of the cluster is left (make aws-leftovers).
# The data stack (lake, ECR, budget) stays. SKIP_EXPORT=1 goes on without the metrics, for a
# cluster whose Prometheus is broken; every other failure stops here.
set -euo pipefail

CLUSTER=${CLUSTER:-intellilight}
EKS_CONTEXT=${EKS_CONTEXT:-intellilight-eks}
SUMMARY_DIR=${SUMMARY_DIR:?set SUMMARY_DIR (e.g. experiments/m10_aws/dbp)}
SKIP_EXPORT=${SKIP_EXPORT:-0}
HERE=$(cd "$(dirname "$0")" && pwd)
REGION=${AWS_REGION:-us-east-1}
began=$(date +%s)

k() { kubectl --context "$EKS_CONTEXT" "$@"; }
wait_until_empty() {  # what timeout_s command...
  local what=$1 timeout=$2; shift 2
  local deadline=$(( $(date +%s) + timeout ))
  while [ -n "$("$@" 2>/dev/null)" ]; do
    if [ "$(date +%s)" -ge "$deadline" ]; then
      echo "still waiting for $what after ${timeout}s" >&2
      return 1
    fi
    sleep 10
  done
}

if aws eks describe-cluster --region "$REGION" --name "$CLUSTER" >/dev/null 2>&1; then
  echo "0. waiting for the batch and serving pools to reach 0 nodes"
  wait_until_empty "pools at 0" 1200 \
    k get nodes -l 'intellilight.io/pool in (batch,serving)' -o name

  echo "1. exporting the metrics of the session"
  since=$(aws eks describe-cluster --region "$REGION" --name "$CLUSTER" \
    --query cluster.createdAt --output text)
  lake_url=$("$HERE/tf.sh" data output -raw lake_url)
  # s3fs cannot read an `aws login` session; the CLI hands it short-lived keys in the
  # environment of this one command (a subshell), never on disk (invariant 10). Left in the
  # script's environment they expire during terraform destroy.
  if ! (eval "$(aws configure export-credentials --format env)"
        INTELLILIGHT_LAKE_URL=$lake_url uv run python "$HERE/export_metrics.py" \
          --context "$EKS_CONTEXT" --since "$since" --summary "$SUMMARY_DIR/session.json"); then
    [ "$SKIP_EXPORT" = 1 ] || { echo "export failed; rerun, or SKIP_EXPORT=1 to go on" >&2; exit 1; }
  fi

  echo "2. removing what controllers created outside Terraform"
  k -n jobs delete workflows.argoproj.io,sparkapplications.sparkoperator.k8s.io --all \
    --ignore-not-found --wait=true --timeout=5m
  k delete ingress --all-namespaces --all --wait=true --timeout=10m
  k get services --all-namespaces -o \
    'jsonpath={range .items[?(@.spec.type=="LoadBalancer")]}{.metadata.namespace} {.metadata.name}{"\n"}{end}' \
    | while read -r ns name; do [ -z "$name" ] || k -n "$ns" delete service "$name" --wait=true; done
  helm uninstall intellilight --kube-context "$EKS_CONTEXT" -n platform --wait --ignore-not-found
  k -n observability delete prometheuses.monitoring.coreos.com --all --ignore-not-found --wait=true
  k delete pvc --all-namespaces --all --wait=true --timeout=10m
  wait_until_empty "persistent volumes" 600 k get pv -o name

  echo "3. terraform destroy platform, then cluster"
  "$HERE/tf.sh" platform destroy -input=false -auto-approve -var "cluster_name=$CLUSTER"
fi
"$HERE/tf.sh" cluster destroy -input=false -auto-approve -var "name=$CLUSTER"
kubectl config delete-context "$EKS_CONTEXT" >/dev/null 2>&1 || true
"$HERE/timing.sh" "$SUMMARY_DIR/timings.json" aws-down $(( $(date +%s) - began ))

echo "4. checking for leftovers"
uv run python "$HERE/leftovers.py" --cluster "$CLUSTER" --json "$SUMMARY_DIR/leftovers.json"
