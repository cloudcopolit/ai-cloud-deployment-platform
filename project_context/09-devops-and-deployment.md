# 09 · DevOps & Deployment

> How the team builds, checks and runs CloudPilot. How CloudPilot deploys a customer's application is in [07](07-workflows-and-sequences.md) §6 and [ADR-036 to 041](12-decisions-adr.md).

## 1. Local environment

The [README](../README.md#local-development) has the commands, [docs/environments.md](../docs/environments.md) the Compose files. Use `localhost` everywhere: cookies are bound to the host name.

## 2. Processes

| Process | Command | Needs |
|---|---|---|
| API | `uvicorn app.main:app` | Database; CloudPilot's AWS identity for verifying accounts, secrets and certificates |
| Worker | `python -m app.jobs.worker` | Database, GitHub, a model key if one is used. **No AWS identity** |
| Deploy runner | `python -m app.deploy.runner` | Database, CloudPilot's AWS identity, the egress proxy. One job per container, then a fresh one |
| Migrations | `alembic upgrade head` | Once, before the new version starts; never in every replica |

Settings are listed in the `.env.example` files. No secret has a default value, and the application refuses to start without a required one.

| Setting | Meaning |
|---|---|
| `CLOUDPILOT_AWS_*` | CloudPilot's own identity, allowed only to assume customers' roles (ADR-028) |
| `PLATFORM_EGRESS_CIDRS` | CloudPilot's public addresses, added to private environments so health checks pass. Detected when empty |
| `ONBOARDING_TEMPLATE_URL` | Public address of the onboarding template; with it customers connect with one click, without it with one command |
| `LLM_PROVIDER_PRIORITY` | Order of model providers; Claude first (ADR-035) |

## 3. Checks

| When | What | Where |
|---|---|---|
| While working | Lint, types and tests of what changed | `scripts/dev/quick-check.sh` |
| End of a batch | Every suite once, audits, build, generated files | `scripts/dev/gate.sh` |
| Pull request | The same, plus end-to-end tests, image builds, OpenTofu tests, scanners | GitHub Actions |
| A change to the Dockerfile generator | Builds and starts the image of every repository in the corpus | `dockerfile-bench.yml` |
| On a schedule | New AWS prices and base image digests, as pull requests | `aws-prices.yml`, `base-images.yml` |

## 4. How CloudPilot itself ships

One EC2 host with Docker Compose behind Caddy: [deploy/aws-ec2](../deploy/aws-ec2/README.md). GitHub signs in to AWS with OIDC, images are tagged with the commit, and a rollback is a deployment of an older commit's images. The environment was destroyed on 2026-12-10 to stop its cost, so the Deploy workflow has no target now.

A migration must work with the version before it for one release: add columns as nullable first, remove them later.

## 5. What is missing

Traces, metrics and alerts for CloudPilot itself; backups of its database with a practised restore; more than one host. The design is in [25](25-scaling-platform-and-apps.md).

## 6. Definition of done for a change

Ruff and mypy clean · tests for the behaviour, coverage at least 90% · a migration that goes up and down · generated files fresh · documents updated in the same pull request · no secrets in the diff.
