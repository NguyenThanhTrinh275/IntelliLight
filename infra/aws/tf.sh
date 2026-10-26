#!/usr/bin/env bash
# tf.sh <stack> <terraform args...>: run Terraform on infra/terraform/<stack> with the state bucket
# of the bootstrap stack (milestone 10). The bucket name is derived from the account, as bootstrap
# names it, so a lost local bootstrap state does not lose the other stacks.
set -euo pipefail

STACK=${1:?usage: tf.sh <data|cluster|platform> <terraform args...>}
shift
HERE=$(cd "$(dirname "$0")" && pwd)
DIR="$HERE/../terraform/$STACK"
REGION=${AWS_REGION:-us-east-1}

account=$(aws sts get-caller-identity --query Account --output text)
export TF_VAR_state_bucket="intellilight-tfstate-$account"
terraform -chdir="$DIR" init -input=false -reconfigure \
  -backend-config="bucket=$TF_VAR_state_bucket" -backend-config="region=$REGION" >/dev/null
terraform -chdir="$DIR" "$@"
