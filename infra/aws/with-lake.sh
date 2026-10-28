#!/usr/bin/env bash
# with-lake.sh <command...>: run a command on this machine against the S3 lake of the data stack,
# as infra/local/with-lake.sh does for the MinIO lake of kind (milestone 13):
#   infra/aws/with-lake.sh uv run python infra/measure/digests.py --generation 0 --runs 64
# s3fs cannot read an `aws login` session, so the CLI hands short-lived keys to this one command
# in a subshell, never on disk and never to the caller (invariant 10, D-045). Each call takes
# fresh keys, so a long measurement may call it many times.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
lake_url=$("$HERE/tf.sh" data output -raw lake_url)
(eval "$(aws configure export-credentials --format env)"; INTELLILIGHT_LAKE_URL=$lake_url exec "$@")
