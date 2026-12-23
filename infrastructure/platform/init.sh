#!/bin/sh
# Connect this folder to the state of one stage: BUCKET and AWS_REGION say where, STAGE which one.
set -eu
tofu -chdir="$(dirname "$0")" init -input=false -no-color \
  -backend-config="bucket=${BUCKET:?}" \
  -backend-config="region=${AWS_REGION:?}" \
  -backend-config="key=platform/${STAGE:-production}.tfstate" > /dev/null
