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
| Release step | `python -m app.db.release` | Once for each release: tables, plans, the guide, the console's role. The other processes wait for it (`WAIT_FOR_MIGRATIONS=true`) |
| Operations console | `uvicorn app.ops.main:app` | Its own database role and address (ADR-057) |

Settings are listed in the `.env.example` files. No secret has a default value, and the application refuses to start without a required one.

| Setting | Meaning |
|---|---|
| `CLOUDPILOT_AWS_ROLE_ARN` | In AWS: the role customers trust, which the task takes with its own identity (ADR-060) |
| `CLOUDPILOT_AWS_ACCESS_KEY_ID`, `…_SECRET_ACCESS_KEY` | Outside AWS: CloudPilot's identity as a key, allowed only to assume customers' roles (ADR-028) |
| `METRICS_ENABLED` | Write metrics as log lines for CloudWatch (ADR-061) |
| `TRUSTED_PROXIES` | Networks whose `X-Forwarded-For` is believed |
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

This repository ends with images. A push to `dev` and a tag `v*` build the five images of the commit and publish them at `ghcr.io/cloudcopolit/cloudpilot-<name>:<commit>` ([images.yml](../.github/workflows/images.yml)). They hold no address and no secret, and no workflow here has a way into AWS.

Where they run is the repository `cloudpilot-infrastructure` ([ADR-089](12-decisions-adr.md)): one virtual machine now, and the larger setup on Fargate ([ADR-060](12-decisions-adr.md)) for later. It picks a commit, names its images by digest, and releases them. Its runbook has the setup, the keys, releases, backups and alarms.

A migration must work with the version before it for one release: add columns as nullable first, remove them later. The machine relies on that when it goes back to the version before.

## 5. What is missing

A practised restore of the real database; grouped error tracking.

## 6. Definition of done for a change

Ruff and mypy clean · tests for the behaviour, coverage at least 90% · a migration that goes up and down · generated files fresh · documents updated in the same pull request · no secrets in the diff.
