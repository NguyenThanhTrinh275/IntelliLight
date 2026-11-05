#!/usr/bin/env bash
# make images-push: tag the six images of IMAGE_TAG with the ECR registry of the data stack and
# push them (milestone 10). Docker logs in with a short-lived ECR token on stdin; no key is stored
# in the repo or an image (invariant 10).
set -euo pipefail

IMAGE_TAG=${IMAGE_TAG:?set IMAGE_TAG (make images prints it)}
HERE=$(cd "$(dirname "$0")" && pwd)
REGION=${AWS_REGION:-us-east-1}

registry=$("$HERE/tf.sh" data output -raw registry)
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "${registry%/}" >/dev/null
for image in sim-worker spark-jobs trainer policy-service backend web; do
  docker tag "intellilight/$image:$IMAGE_TAG" "${registry}intellilight/$image:$IMAGE_TAG"
  docker push --quiet "${registry}intellilight/$image:$IMAGE_TAG"
done
echo "pushed $IMAGE_TAG to ${registry}"
