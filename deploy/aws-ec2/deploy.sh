#!/bin/sh
# Build and (re)start CloudPilot on this host. Run from the repository root:
#   sh deploy/aws-ec2/deploy.sh
# Reads deploy/aws-ec2/.env (APP_HOST, POSTGRES_PASSWORD, JWT_SECRET_KEY, GITHUB_*).
set -eu
cd "$(dirname "$0")"
[ -f .env ] || { echo "deploy/aws-ec2/.env is missing" >&2; exit 1; }
docker compose -f docker-compose.aws.yml --env-file .env up -d --build --remove-orphans
docker compose -f docker-compose.aws.yml --env-file .env ps
