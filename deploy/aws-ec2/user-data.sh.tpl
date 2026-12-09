#!/bin/bash
# EC2 user data (Amazon Linux 2023): installs Docker, checks out CloudPilot, applies the v1 patch,
# writes deploy/aws-ec2/.env with generated secrets, and starts the stack. Log: /var/log/cloudpilot-boot.log
set -euxo pipefail
exec > /var/log/cloudpilot-boot.log 2>&1

dnf install -y docker git
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL https://github.com/docker/compose/releases/download/v2.39.4/docker-compose-linux-x86_64 \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
curl -fsSL https://github.com/docker/buildx/releases/download/v0.29.1/buildx-v0.29.1.linux-amd64 \
  -o /usr/local/lib/docker/cli-plugins/docker-buildx
chmod +x /usr/local/lib/docker/cli-plugins/docker-buildx
systemctl enable --now docker

# 2 GB swap so the Next.js production build fits on a small instance.
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile

git clone --branch __BRANCH__ https://github.com/cloudcopolit/ai-cloud-deployment-platform /opt/cloudpilot
cd /opt/cloudpilot
git checkout __COMMIT__
echo '__PATCH_B64__' | base64 -d > /tmp/v1.patch
[ -s /tmp/v1.patch ] && git apply /tmp/v1.patch

TOKEN=$(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 300')
IP=$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)
REGION=$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/placement/region)
param() { aws ssm get-parameter --region "$REGION" --with-decryption --name "/cloudpilot/v1/$1" \
          --query Parameter.Value --output text 2>/dev/null || true; }

cat > deploy/aws-ec2/.env <<ENV
APP_HOST=$(echo "$IP" | tr . -).sslip.io
POSTGRES_PASSWORD=$(openssl rand -hex 24)
JWT_SECRET_KEY=$(openssl rand -hex 32)
GITHUB_CLIENT_ID=$(param github_client_id)
GITHUB_CLIENT_SECRET=$(param github_client_secret)
ENV
chmod 600 deploy/aws-ec2/.env
sh deploy/aws-ec2/deploy.sh
echo "CLOUDPILOT READY: https://$(echo "$IP" | tr . -).sslip.io"
