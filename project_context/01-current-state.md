# 01 · Current State

> What the code does at the end of batch 1 (branch `feat/fix-gaps`). When this page and the code disagree, the code is right: fix this page in the same change.
> Lists that change with every commit are generated: [endpoints](generated/api-endpoints.md), [tables](generated/database-schema.md). Coverage of the whole product: [21](21-coverage-map.md).

## 1. The parts

| Part | What it is |
|---|---|
| `backend/app/modules` | HTTP routes and their services: auth, teams, projects, repositories, analysis, architectures, environments, aws_accounts, deployments, webhooks, llm |
| `backend/app/jobs` | The worker: analyses, fetching source, checking the health of finished deployments. Internet, no AWS identity |
| `backend/app/deploy` | The deploy runner: builds, plans, policy, apply, releases, destroy. An AWS role per job, no internet beyond AWS |
| `ai/src/cloudpilot_ai` | Analysis, architecture and prices, Dockerfile generator, model gateway, tool registry. No database, no HTTP routes |
| `infrastructure/opentofu` | The stack `web-app` and its four modules: network, edge, service, database |
| `frontend/` | Next.js application: landing page, dashboard, projects, environments, deployments |

## 2. What works, and how it was proven

| Capability | State | Evidence |
|---|---|---|
| Sign-in, teams, roles, tenant isolation | Works | API tests, end-to-end tests |
| Connect a repository by URL, webhook that records commits | Works | API tests against a fake GitHub |
| Analysis with evidence, questions and answers | Works | Golden files, regression tests |
| Architecture: one service, optional PostgreSQL or MySQL, prices, editing | Works | AI tests |
| Dockerfile generation (Python, Node, Java, Go, Ruby, static) | Works | Bench that builds and starts the image of 35 public repositories on GitHub Actions |
| Environments, sizes, variables, secrets, domains | Works | API tests on an in-memory AWS that enforces the real IAM policies |
| Build, plan, policy, approval, apply, release, rollout, promote, rollback, destroy | Works against the in-memory AWS; the stack itself passes `tofu test` | **Not yet run on a real AWS account** since the rewrite |
| Export of the OpenTofu stack | Works | AI tests, `tofu validate` |
| Tools: six read-only tools for models and the command line | Works | AI tests; not used by a model yet |

## 3. Not built

More than one service, workers, schedules, caches, object storage · monitoring, alerts, chat, automatic repair · deployment on push, preview environments, pipelines · billing and plan enforcement beyond the number of projects · admin consoles · deployment to the customer's own server · GitLab and Bitbucket.

## 4. Known problems

| Problem | Effect | Plan |
|---|---|---|
| `orjson` 3.13.0 has four published advisories and no fixed release. It arrives with LangGraph, whose HTTP client and tracing use it; our code reaches neither (0 calls while the orchestrator's tests run) | The Security workflow fails | The owner decides: a reviewed exception until a fix, or removing LangGraph (ADR-014) |
| Five VPCs per region by default, one per environment | The sixth environment in a region fails during apply | Check the quota before the plan |
| A running build cannot be cancelled | The customer waits, or lets it finish | Batch 2 |
| The onboarding template needs a public HTTPS address to offer one-click connection | Without `ONBOARDING_TEMPLATE_URL` the customer runs one command | Needs an S3 bucket in CloudPilot's account |
| Git submodules and LFS files are not part of a build | A warning names them | Building in the customer's CI is the way around |
