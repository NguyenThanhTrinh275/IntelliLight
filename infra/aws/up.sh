#!/usr/bin/env bash
# make aws-up: the stacks cluster then platform, the kubeconfig context EKS_CONTEXT, the Postgres
# Secret, and the intellilight chart with the images of IMAGE_TAG from ECR (milestone 10). The
# cluster bills from here until make aws-down (architecture: Ngân sách).
#
# Lake access comes from EKS Pod Identity, so the chart gets no lake Secret. The Postgres password
# is random, made once per cluster and kept only in Secrets (invariant 10); Postgres goes with the
# cluster, the bucket stays the source of truth (D-042).
#
# WEB_PUBLIC=1 adds the load balancer web-public in front of the Web, open to WEB_ALLOW (CIDRs,
# comma separated) or else to this machine's public address only. It is plain HTTP, so the
# operator's password crosses it unencrypted; make aws-down deletes it before the cluster (D-028).
set -euo pipefail

IMAGE_TAG=${IMAGE_TAG:?set IMAGE_TAG (make images prints it)}
CLUSTER=${CLUSTER:-intellilight}
EKS_CONTEXT=${EKS_CONTEXT:-intellilight-eks}
TIMINGS=${TIMINGS:-}
WEB_PUBLIC=${WEB_PUBLIC:-0}
WEB_ALLOW=${WEB_ALLOW:-}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
REGION=${AWS_REGION:-us-east-1}
began=$(date +%s)

k() { kubectl --context "$EKS_CONTEXT" "$@"; }

"$HERE/tf.sh" cluster apply -input=false -auto-approve -var "name=$CLUSTER"
aws eks update-kubeconfig --region "$REGION" --name "$CLUSTER" --alias "$EKS_CONTEXT" >/dev/null
# The system nodes start before their ASG propagates the project tag; tag them for Cost Explorer
nodes=$(aws ec2 describe-instances --region "$REGION" --output text \
  --filters "Name=tag:eks:cluster-name,Values=$CLUSTER" "Name=instance-state-name,Values=pending,running" \
  --query 'Reservations[].Instances[].InstanceId')
# shellcheck disable=SC2086 # one argument per instance id
[ -z "$nodes" ] || aws ec2 create-tags --region "$REGION" --resources $nodes --tags Key=project,Value=intellilight
"$HERE/tf.sh" platform apply -input=false -auto-approve -var "cluster_name=$CLUSTER"

pg_password=$(k -n platform get secret postgres-credentials -o 'jsonpath={.data.password}' \
  2>/dev/null | base64 -d || true)
[ -n "$pg_password" ] || pg_password=$(openssl rand -hex 24)
for ns in platform jobs serving; do
  printf 'password=%s\n' "$pg_password" \
    | k -n "$ns" create secret generic postgres-credentials --from-env-file=/dev/stdin \
      --dry-run=client -o yaml | k apply -f - >/dev/null
done

web_password=$(k -n platform get secret backend-credentials -o 'jsonpath={.data.password}' \
  2>/dev/null | base64 -d || true)
[ -n "$web_password" ] || web_password=$(openssl rand -hex 12)
printf 'password=%s\n' "$web_password" \
  | k -n platform create secret generic backend-credentials --from-env-file=/dev/stdin \
    --dry-run=client -o yaml | k apply -f - >/dev/null

web_args=()
if [ "$WEB_PUBLIC" = 1 ]; then
  [ -n "$WEB_ALLOW" ] || WEB_ALLOW="$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')/32"
  web_args=(--set web.public.enabled=true --set "web.public.sourceRanges={$WEB_ALLOW}")
fi

registry=$("$HERE/tf.sh" data output -raw registry)
lake_url=$("$HERE/tf.sh" data output -raw lake_url)
helm upgrade --install intellilight "$ROOT/infra/helm/intellilight" --kube-context "$EKS_CONTEXT" \
  -n platform --set "images.registry=$registry" --set-string "images.tag=$IMAGE_TAG" \
  --set "lake.url=$lake_url" "${web_args[@]}" --wait --timeout 15m
k -n platform rollout status statefulset/postgres --timeout 5m
k -n serving rollout status deployment/policy-service --timeout 5m

if [ "$WEB_PUBLIC" = 1 ]; then
  host=""
  for _ in $(seq 60); do
    host=$(k -n platform get service web-public \
      -o 'jsonpath={.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true)
    [ -z "$host" ] || break
    sleep 5
  done
  echo "web: http://${host:-<pending: kubectl -n platform get service web-public>} (open to $WEB_ALLOW; its DNS name takes a few minutes)"
fi

[ -z "$TIMINGS" ] || "$HERE/timing.sh" "$TIMINGS" aws-up $(( $(date +%s) - began ))
echo "EKS cluster $CLUSTER ready with images $IMAGE_TAG (context $EKS_CONTEXT, lake $lake_url)"
