#!/bin/sh
# Pull the images for IMAGE_TAG from ECR and (re)start CloudPilot on this host.
#   sh deploy/aws-ec2/deploy.sh [IMAGE_TAG]
# deploy/aws-ec2/.env holds APP_HOST, REGISTRY, IMAGE_TAG, POSTGRES_PASSWORD, JWT_SECRET_KEY and
# GITHUB_* (written once at first boot, never committed). A tag given here is saved to .env.
set -eu
cd "$(dirname "$0")"
[ -f .env ] || { echo "deploy/aws-ec2/.env is missing" >&2; exit 1; }

if [ "${1:-}" != "" ]; then
  if grep -q '^IMAGE_TAG=' .env; then sed -i "s/^IMAGE_TAG=.*/IMAGE_TAG=$1/" .env; else echo "IMAGE_TAG=$1" >> .env; fi
fi
# shellcheck disable=SC1091
. ./.env
: "${REGISTRY:?REGISTRY missing in .env}" "${IMAGE_TAG:?IMAGE_TAG missing in .env}" "${APP_HOST:?}"

REGION=$(echo "$REGISTRY" | cut -d. -f4)
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null

COMPOSE="docker compose -f docker-compose.aws.yml --env-file .env"
$COMPOSE pull --quiet
$COMPOSE up -d --remove-orphans --wait --wait-timeout 300
$COMPOSE ps --format '{{.Service}}\t{{.Status}}'
docker image prune -af --filter "until=168h" >/dev/null || true

# Smoke test through Caddy (public name, real certificate).
curl -fsS -o /dev/null "https://$APP_HOST/" && curl -fsS "https://$APP_HOST:8443/health/db"
echo
echo "deployed $IMAGE_TAG to https://$APP_HOST"
