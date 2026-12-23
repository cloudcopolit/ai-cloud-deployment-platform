<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-full-on-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo-full-on-light.svg">
    <img alt="CloudPilot" src="assets/logo-full-on-light.svg" width="420">
  </picture>
</p>

<p align="center">
  <strong>From a GitHub repository to a running application in your own AWS account, with a person approving every change.</strong>
</p>

<p align="center">
  <a href="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/backend.yml"><img alt="Backend" src="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/backend.yml/badge.svg?branch=dev"></a>
  <a href="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/frontend.yml"><img alt="Frontend" src="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/frontend.yml/badge.svg?branch=dev"></a>
  <a href="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/ai.yml"><img alt="AI" src="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/ai.yml/badge.svg?branch=dev"></a>
  <a href="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/infrastructure.yml"><img alt="Infrastructure" src="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/infrastructure.yml/badge.svg?branch=dev"></a>
  <a href="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/security.yml"><img alt="Security" src="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/security.yml/badge.svg?branch=dev"></a>
  <a href="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/repository.yml"><img alt="Repository" src="https://github.com/cloudcopolit/ai-cloud-deployment-platform/actions/workflows/repository.yml/badge.svg?branch=dev"></a>
</p>

<p align="center">
  <a href="#what-works-today">What works</a> &middot;
  <a href="#how-it-works">How it works</a> &middot;
  <a href="#repository-structure">Structure</a> &middot;
  <a href="#local-development">Local development</a> &middot;
  <a href="#quality-checks">Quality checks</a> &middot;
  <a href="#limits">Limits</a>
</p>

---

## What works today

| Step | What CloudPilot does |
|---|---|
| Connect | GitHub sign-in, teams with roles, a repository by URL (public, or private through the GitHub App), an AWS account through a CloudFormation stack the customer reviews. No access keys. |
| Understand | Reads files as text and never runs them. Rules find services, ports, health paths, databases and variables, each with the file that proves it. A model is asked only about what the rules cannot decide. What is missing becomes a question. |
| Design | A static site, one or several services, background workers, PostgreSQL or MySQL, and a cache: drawn, priced from a dated AWS price table, and editable. Every part names what in the code asked for it, and the ways to run it are compared with scores. |
| Build | Generates a Dockerfile when there is none (Python, Node, Java, Go, Ruby, static sites) and builds the image with CodeBuild inside the customer's account. An image built elsewhere works too. |
| Environments | `development`, `staging` and `production` sizes, every value adjustable. Variables and secrets per environment; secret values live only in the customer's Secrets Manager. |
| Deploy | An OpenTofu plan, policy checks and its monthly cost, bound by hash to one person's approval. HTTPS on a `cloudfront.net` address from the first deployment, custom domains by one DNS record, private environments by address list. |
| Release | Migrations run first, then a rolling update that undoes itself when the new version is not healthy. Promote the same image to the next environment, or roll back to an earlier release. |
| On push | A rule per environment, off by default: which branch, which checks of your CI have to pass, and what may be deployed without asking. Going back by itself after a failed health check is an option. |
| Your own server | A VPS or a machine in your building instead of AWS: a small agent calls CloudPilot, no port is opened, every order is signed and names only what was approved. HTTPS, database, daily backups. |
| Team | Six roles, other roles for single projects or environments, invitations, two-person approval, tokens, the `cloudpilot` command, and a log that shows who approved what. |
| Leave | Download the OpenTofu that runs the application, or destroy the environment; destroying ends with a check that nothing tagged is left. |

Not built yet: logs, metrics, alerts and chat after deployment, preview environments, schedules, billing, and GitLab. The order of work is in [the roadmap](project_context/27-implementation-roadmap-2027.md); a feature is listed above only when it runs.

**Safety principle:** a model may propose; code validates, a person approves the exact plan, and AWS permissions limit what can run.

## How it works

```mermaid
flowchart LR
    U[Browser] --> F["Frontend<br/>Next.js"]
    F --> B["API<br/>FastAPI"]
    B --> D[("PostgreSQL<br/>data and job queue")]
    W["Worker<br/>internet, no AWS identity"] --> D
    R["Deploy runner<br/>AWS role, no internet"] --> D
    W -->|files at one commit| G[GitHub]
    subgraph AWS[Customer's AWS account]
        S[("Private bucket<br/>source, plans, state")] --> C[CodeBuild] --> E[ECR]
        E --> T["ECS Fargate"]
        N["CloudFront<br/>HTTPS"] --> T
        T --> P[("RDS")]
        X[Secrets Manager] --> T
    end
    W -->|presigned upload| S
    W -->|health check| N
    R -->|temporary role| AWS
```

- The worker talks to GitHub and to the finished application and holds no AWS credentials. The runner assumes the customer's role for one job and can reach only AWS.
- Design decisions and their alternatives: [decision records](project_context/12-decisions-adr.md). Everything else about the system: [project_context](project_context/README.md).
- Where CloudPilot itself runs is in a repository of its own, `cloudpilot-infrastructure`; this one ends with the images of a release ([ADR-089](project_context/12-decisions-adr.md)).
- Generated reference: [API endpoints](project_context/generated/api-endpoints.md), [database schema](project_context/generated/database-schema.md).

## Repository structure

```text
.
├── ai/                      # cloudpilot_ai: analysis, architecture, Dockerfiles, pricing, LLM gateway, tools
├── backend/                 # FastAPI API, worker, deploy runner, Alembic migrations
├── frontend/                # Next.js application, unit and end-to-end tests
├── go/                      # The cloudpilot command and the agent for customers' servers
├── infrastructure/opentofu/ # The stack CloudPilot deploys and the modules it is made of
├── docker/                  # Helper images: the runner's way out, development tools
├── e2e/, examples/          # End-to-end helpers and a reference application
├── project_context/         # Design documents, decisions, roadmap, batch reports
├── scripts/                 # Development, prices, checks
└── docker-compose*.yml      # Environments (docs/environments.md)
```

## Prerequisites

| Tool | Version | Used for |
|---|---|---|
| Python | 3.12 ([`backend/.python-version`](backend/.python-version)) | Backend, AI projects |
| Node.js | 24 LTS in CI ([`frontend/.nvmrc`](frontend/.nvmrc)); Next.js 16 needs ≥ 20.9 | Frontend |
| pnpm | 12.29.0 (pinned by `packageManager` in `frontend/package.json`) | Frontend |
| Docker with Compose | Compose v2.24+ | Compose environments; local PostgreSQL (`backend/db.yml`) |
| A GitHub OAuth App | — | Sign-in (see the backend README) |

## Local development

**Everything in Docker** (no local Python or Node needed), see [docs/environments.md](docs/environments.md):

```bash
cp .env.example .env
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build   # http://localhost:3000
```

**Or run the components directly** (full instructions in the component READMEs):

```bash
# Backend (from backend/)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                    # runtime + dev tools
cp .env.example .env                                   # then fill in the placeholders
docker compose -f db.yml up -d                         # PostgreSQL 16 on localhost:5432
alembic upgrade head && python -m app.db.seed
uvicorn app.main:app --reload                          # http://localhost:8000/docs

# Frontend (from frontend/, in another terminal)
npm install -g pnpm                                    # then switches to the pinned version itself
pnpm install
cp .env.example .env.local
pnpm dev                                               # http://localhost:3000
```

### Environment variables

| File | Copy to | Contents |
|---|---|---|
| [`backend/.env.example`](backend/.env.example) | `backend/.env` | `DATABASE_URL`, `ENVIRONMENT`, GitHub OAuth client ID/secret/redirect URI, `FRONTEND_URL` |
| [`frontend/.env.example`](frontend/.env.example) | `frontend/.env.local` | `NEXT_PUBLIC_API_URL` |

Real `.env` files are ignored by Git. Never commit them, paste them into issues, or put secrets in `NEXT_PUBLIC_*` variables (those are shipped to the browser).

## Quality checks

| When | Command |
|---|---|
| While working | `scripts/dev/quick-check.sh` (only what changed) |
| Before a pull request | `scripts/dev/gate.sh` (every suite, one table) |
| After changing the API or a model | `scripts/dev/api-types.sh` (types and reference pages) |

Commands per component, and the security and workflow checks, are in [CONTRIBUTING.md](CONTRIBUTING.md#reproduce-ci-locally).

## Continuous integration

Workflows run on pull requests to `dev`, `testing` and `main`, with read-only permissions.

| Workflow | What it checks |
|---|---|
| [Backend](.github/workflows/backend.yml) | Ruff, mypy, pytest on PostgreSQL 16 (at least 90% branch coverage), migrations up and down |
| [AI](.github/workflows/ai.yml) | Ruff, mypy, offline tests |
| [Frontend](.github/workflows/frontend.yml) | ESLint, TypeScript, unit tests, build, API types up to date |
| [E2E](.github/workflows/e2e.yml) | The whole application in a browser, with accessibility checks |
| [Go](.github/workflows/go.yml) | Format, vet, tests with race detection and real Docker, known vulnerabilities, reproducible builds |
| [Infrastructure](.github/workflows/infrastructure.yml) | OpenTofu validation and tests, TFLint, Hadolint, Trivy |
| [Dockerfile bench](.github/workflows/dockerfile-bench.yml) | Builds and starts the generated image for a fixed set of public repositories |
| [Security](.github/workflows/security.yml) | Secret scan, dependency audit |
| [Images](.github/workflows/images.yml) | On `dev` and on tags `v*`: builds the five images of a release and publishes them |
| [Repository](.github/workflows/repository.yml) | Links, file syntax, workflow audit |

Actions are pinned to commit SHAs and containers to digests. **Branch flow:** feature branches → `dev` → `testing` → `main`.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. In short: branch from `dev`, keep changes focused, run the relevant checks, fill in the [pull request template](.github/PULL_REQUEST_TEMPLATE.md) (testing evidence, security and migration impact), and get every CI check green. CodeRabbit reviews pull requests using [`.coderabbit.yaml`](.coderabbit.yaml).

## Security

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md), never in a public issue. Never commit credentials, `.env` files, Terraform state, or real account identifiers; the Secret scan check blocks commits that look like credentials, but rotating an exposed secret is always required, because removing it from a later commit does not remove it from Git history.

## Limits

- At most one database and one cache for each environment. Other parts of a design are drawn and priced, and say that they are not automated.
- Git LFS files and private submodules are not part of a build.
- An application runs on up to five of your own servers; its database stays on one of them.
- AWS allows five VPCs per region by default and each environment uses one.
- Prices are list prices of a dated table for the supported regions, without taxes, discounts or traffic.

## License

[MIT](LICENSE).
