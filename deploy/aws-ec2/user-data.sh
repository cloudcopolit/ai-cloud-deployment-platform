#!/bin/bash
# EC2 user data (Amazon Linux 2023) to (re)create the CloudPilot v1 host from scratch:
# installs Docker + Compose, checks out the repository, writes deploy/aws-ec2/.env with generated
# secrets, then pulls the images that GitHub Actions pushed to ECR and starts the stack.
# Needs the instance profile cloudpilot-v1-ec2 (SSM core, ECR read, /cloudpilot/v1/* parameters)
# and the tag project=cloudpilot-v1 (the deploy workflow finds the host by it). Log: /var/log/cloudpilot-boot.log
set -euxo pipefail
exec > /var/log/cloudpilot-boot.log 2>&1

BRANCH=dev
IMAGE_TAG=dev
dnf install -y docker git
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL https://github.com/docker/compose/releases/download/v2.39.4/docker-compose-linux-x86_64 \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
systemctl enable --now docker

git clone --depth 1 --branch "$BRANCH" https://github.com/cloudcopolit/ai-cloud-deployment-platform /opt/cloudpilot
cd /opt/cloudpilot

TOKEN=$(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 300')
md() { curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" "http://169.254.169.254/latest/meta-data/$1"; }
IP=$(md public-ipv4)
REGION=$(md placement/region)
ACCOUNT=$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/dynamic/instance-identity/document | sed -n 's/.*"accountId" *: *"\([0-9]*\)".*/\1/p')
param() { aws ssm get-parameter --region "$REGION" --with-decryption --name "/cloudpilot/v1/$1" \
          --query Parameter.Value --output text 2>/dev/null || true; }

cat > deploy/aws-ec2/.env <<ENV
APP_HOST=$(echo "$IP" | tr . -).sslip.io
REGISTRY=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com
IMAGE_TAG=$IMAGE_TAG
POSTGRES_PASSWORD=$(openssl rand -hex 24)
JWT_SECRET_KEY=$(openssl rand -hex 32)
GITHUB_CLIENT_ID=$(param github_client_id)
GITHUB_CLIENT_SECRET=$(param github_client_secret)
CLOUDPILOT_AWS_ACCESS_KEY_ID=$(param platform_aws_access_key_id)
CLOUDPILOT_AWS_SECRET_ACCESS_KEY=$(param platform_aws_secret_access_key)
GROQ_API_KEY=$(param groq_api_key)
ANTHROPIC_API_KEY=$(param anthropic_api_key)
ENV
chmod 600 deploy/aws-ec2/.env
sh deploy/aws-ec2/deploy.sh
