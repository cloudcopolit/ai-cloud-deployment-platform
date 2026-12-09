# CloudPilot v1 on AWS (single EC2 host)

The v1 deployment of CloudPilot itself: one EC2 host in `eu-central-1` running Docker Compose
(PostgreSQL, API, worker, frontend) behind Caddy, which issues a Let's Encrypt certificate for an
`sslip.io` name derived from the host's public IP.

| | |
|---|---|
| App | `https://<APP_HOST>` (frontend) |
| API | `https://<APP_HOST>:8443` (same host, so the auth cookie is shared, as on localhost) |
| Images | ECR `cloudpilot/backend`, `cloudpilot/frontend`, `cloudpilot/deploy-runner`, `cloudpilot/egress-proxy`, tagged with the commit SHA and the branch |
| Host | EC2 tagged `project=cloudpilot-v1`, instance profile `cloudpilot-v1-ec2`, no SSH (SSM only) |

## Pipeline (`.github/workflows/deploy.yml`)

```
push to dev ─► Backend checks ─┐
               Frontend checks ┴─► build + push images to ECR ─► deploy (environment: production) ─► smoke test
```

- AWS access is GitHub OIDC (role `cloudpilot-github-deploy`); no AWS keys are stored in GitHub.
- Deploy = SSM Run Command on the host: check out the pushed commit, then
  `sh deploy/aws-ec2/deploy.sh <sha>`, which pulls the images, restarts the stack and smoke-tests it.
- **Rollback:** Actions → Deploy → *Run workflow* with `image_tag` = an older commit SHA (no build).
- Add required reviewers to the `production` environment in the repository settings to gate deploys.

## Secrets

Secrets live only in `deploy/aws-ec2/.env` on the host (`chmod 600`, git-ignored): generated at
first boot, plus the GitHub OAuth app read from SSM Parameter Store
(`/cloudpilot/v1/github_client_id`, `/cloudpilot/v1/github_client_secret`, SecureString), and
CloudPilot's own AWS identity (`/cloudpilot/v1/platform_aws_access_key_id`,
`/cloudpilot/v1/platform_aws_secret_access_key`): the IAM user `cloudpilot-platform`, which may only
call `sts:AssumeRole` on customer `CloudPilotDeployRole-*` roles (ADR-028). Language-model keys
(`/cloudpilot/v1/anthropic_api_key`, `/cloudpilot/v1/groq_api_key`; Claude first, Groq as the
fallback) are optional; without them the providers stay MOCKED-ONLY.
The workflow only changes `IMAGE_TAG`.

## Recreate the host

Launch Amazon Linux 2023 (`t3.medium`, 30 GB gp3) with the instance profile, the tag
`project=cloudpilot-v1`, the security group (80, 443, 8443) and `user-data.sh` as user data.
A new host has a new IP: set the repository variable `APP_HOST` to the new `a-b-c-d.sslip.io`
name, update the GitHub OAuth app URLs, and rerun the workflow (the frontend bakes the API URL in).

## Limits (v1)

No database backups and the IP changes on stop/start (no Elastic IP). The deploy runner and its
egress proxy run on the same host; the only deployable stack is `container-postgres`.
