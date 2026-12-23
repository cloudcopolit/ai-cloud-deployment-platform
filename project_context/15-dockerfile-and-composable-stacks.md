# 15 · Dockerfile generation and repo-driven composable stacks (plan, Dec 22, 2026)

Owner decisions: generate a Dockerfile when missing and build the image; support **all** app shapes the analysis finds. Same pipeline for AWS and hosts.

## 1. Dockerfile generation

- Reuse `ai/src/cloudpilot_ai/deployment/cicd_generator.py` (has a multi-stage, non-root Dockerfile generator + validation at ~line 511/734). Move the Dockerfile part into a focused module (e.g. `deployment/dockerfile.py`) with deterministic templates per language/framework: Node (npm/pnpm/yarn, Next.js standalone), Python (pip/poetry/uv; Django, Flask, FastAPI with gunicorn/uvicorn), Go, Java (Maven/Gradle, Spring Boot jar), Ruby (Rails/puma), PHP (Laravel, php-fpm + Caddy), .NET, static (Vite/CRA build → Caddy/nginx).
- Inputs come from the analysis report (language, framework, package manager, start command, port, build command, health endpoint). The LLM may only fill gaps through the GroundingGate, never invent commands without evidence.
- Validate: hadolint-style checks in code (non-root USER, pinned base image tags, EXPOSE matches port, no secrets in ARG/ENV, `.dockerignore` generated).
- Show the Dockerfile in the plan (diff-style), include it in the plan hash, and offer "open a PR with this Dockerfile" to the client's repo (GitHub App permission `contents:write` + `pull_requests:write`, opt-in).
- Remove the analysis text "CloudPilot does not generate Dockerfiles yet" and the `NO_DOCKERFILE` refusal once wired.

## 2. Image build

- **AWS:** build inside the client's account: CodeBuild project created by the stack (source: S3 zip of the repo at the approved commit SHA, uploaded by the runner; or GitHub source with the installation token), pushes to the client's ECR, returns the digest. `preflight.py` keeps requiring a digest in the target ECR, now produced by CloudPilot itself. Keep "bring your own image" as an advanced option.
- **Hosts:** `docker build` on the host by the agent (see 14-onprem-host-agent.md).
- Build logs streamed to the deployment page; build failures feed the analysis (lessons) and can trigger a "fix Dockerfile" plan.

## 3. Repo-driven composable stacks

Replace the single `container-postgres` archetype with composition of blocks selected from `AppSpec.services` and `data_stores`:

| Block | AWS (OpenTofu module) | Host (compose service) |
|---|---|---|
| network | VPC, subnets, NAT (or public-subnet Fargate for cost) | docker network |
| web service (port) | ECS Fargate service + shared ALB rule (host/path) | container + Caddy route |
| worker (no port) | ECS service without LB | container, restart always |
| cron | EventBridge Scheduler → ECS task | systemd timer / ofelia |
| static site | S3 + CloudFront (+ ACM) | Caddy file server |
| postgres / mysql | RDS engine variants | official image + volume |
| mongodb | DocumentDB (warn about compatibility) or MongoDB Atlas link | official image |
| redis | ElastiCache | official image |
| object storage | S3 bucket | MinIO (optional) |
| secrets | Secrets Manager | sealed files / docker secrets |
| TLS + domain | ACM + Route 53 / CNAME check | Caddy automatic HTTPS |

- The planner composes blocks, the policy engine checks the composed plan, cost is computed per block (`plan_cost`), the deploy guard checks "every component maps to a block" instead of "archetype == container-postgres".
- Consider building the AWS web-service block on **Amazon ECS Express Mode** (no extra charge; one ALB shared by up to 25 services; HTTPS; autoscaling) to cut code and cost. App Runner closed to new customers on Apr 30, 2026, so do not target it.
- Keep each block a reviewed module with tests (`tofu validate`, policy tests, cost tests) and an example repo in the benchmark set.

## Acceptance

Re-run the 8-repo benchmark (8 real repos): ≥5/8 deployable unattended after Dockerfile + build + no-DB/MySQL stacks; 8/8 after Redis/workers/multi-service/static; Rails secret blocker answerable.
