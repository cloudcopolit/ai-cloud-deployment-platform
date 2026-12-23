# 03 · Backend Architecture

> Style: **modular monolith** (one FastAPI app, one PostgreSQL, feature modules with strict layering).
> ✅ = in the code today · 📋 = planned · 💡 = proposed here.

## 1. The layering rule (from the backend README)

> **Routers handle HTTP only · services hold business logic · models describe tables · schemas define API input/output.**

```mermaid
flowchart LR
    C[HTTP client] --> R[router.py<br/>HTTP only]
    R -- validated schema --> S[service.py<br/>business logic + transactions]
    S --> M[(models + Session)]
    S --> I[integrations/<br/>GitHub · AWS · LLM clients]
    R -. Depends .-> D[dependencies<br/>CurrentUser · DbSession · TeamRole]
```

| Layer | May import | Must not |
|---|---|---|
| `router.py` | its `schemas`, `service`, `core.dependencies`, auth `CurrentUser` | touch `Session` directly, call `integrations` directly, hold rules |
| `service.py` | `models`, `integrations`, other modules' **services** | import FastAPI, `Request`, `Response`, `HTTPException`* |
| `schemas.py` | pydantic only | import models |
| `models/` | `db.base`, mixins | import services |
| `integrations/` | `core.config`, httpx | import models/services (pure clients; return dataclasses/DTOs) |

\* 💡 services raise **domain exceptions** (`NotFound`, `Forbidden`, `Conflict`, `QuotaExceeded`); one handler in `core/errors.py` maps them to HTTP. Today `auth` still raises `HTTPException` inside the router, which is fine because the router owns HTTP, but services should not.

## 2. Folder structure

```
backend/app/
├── main.py              # application, middleware, error handlers
├── api/router.py        # every feature router
├── core/                # settings, security, errors, logging, rate limits, audit, middleware
├── db/                  # engine, base, seed
├── integrations/        # GitHub sign-in, GitHub App, model providers
├── models/              # one file per domain
├── modules/<feature>/   # router · service · schemas (HTTP only in the router)
├── jobs/                # the worker: analyses, source of a deployment, health checks
├── deploy/              # the runner: build, plan, policy, release, destroy, and the AWS calls
├── openapi.py           # writes the OpenAPI document for the frontend's types
└── reference_docs.py    # writes project_context/generated
```

`cloudpilot_ai` (`ai/`) is a sibling package imported in-process: the backend owns jobs and persistence, the AI layer owns reasoning and never touches the database (ADR-009).

## 3. Module design (what each module owns)

Every module has the same four files: `router.py`, `schemas.py`, `service.py`, `__init__.py` (+ `dependencies.py` if needed). All routes require auth except the ones marked public.

| Module | Tables | Core responsibilities | Depends on |
|---|---|---|---|
| **auth** ✅ | `users` | GitHub OAuth, sessions, `/auth/me`, **create personal team on first login** 📋 | integrations.github |
| **teams** ✅ | `teams`, `team_members` | list/rename team, invite/remove members, change role, protect "last OWNER" | auth, billing |
| **billing** ✅ | `price_versions`, `usage_days`, `invoices`, `payments`, … | prices, days of use, invoices, payments, budgets ([ADR-071](12-decisions-adr.md), [ADR-072](12-decisions-adr.md)) | teams |
| **projects** ✅ | `projects` | CRUD, **archive** (not delete), quota enforcement | teams, billing |
| **repositories** ✅ | `repositories`, `branches`, `commits` | GitHub App install, connect repo, choose deployment branch (exactly one), webhook → commit records | projects, integrations.github_app |
| **analysis** ✅ | `repository_analyses`, `services`, `agent_runs`, `agent_tasks` | create analysis job (202), job status, results, re-run | repositories, jobs, AI layer |
| **architectures** ✅ | `architectures`, `architecture_versions`, `cost_estimates` | generate via agent, user edit → new version, validate, estimate cost | analysis, AI layer |
| **aws_accounts** ✅ | `aws_accounts` | generate External ID, show CloudFormation/Terraform role snippet, verify via STS | teams, integrations.aws |
| **deployments** ✅ | `deployments`, `deployment_steps`, `infrastructure_resources`, `approvals` | create, approve, run steps, cancel, retry, history | architectures, aws_accounts, repositories |
| **environments** ✅ | `environments`, `environment_variables`, `environment_domains` | sizes, settings, variables, secrets, domains, prices | projects, aws_accounts |
| **monitoring** 📋 | `monitoring_configs`, `alerts` | configure, ingest alerts | deployments |
| **incidents** 📋 | `incidents`, `healing_actions`, `approvals` | open/diagnose/mitigate/resolve, propose & gate healing | monitoring, AI layer |
| **costs** 📋 | `cost_records` (+ `cost_estimates`) | import actual cost, compare to estimate | aws_accounts |
| **audit** 💡 | `audit_logs` | append-only trail of sensitive actions | all |

### 3.1 Cross-module rules
- Modules call each other **only through services** (never import another module's router or touch its tables directly except via its service).
- Writes to **history tables** (`commits`, `deployment_steps`, `agent_*`, `audit_logs`) are append-only in application code.
- Team scoping is mandatory: every query on a team-owned entity joins up to `team_id` and is filtered by the caller's membership.

## 4. Authentication & authorization

```mermaid
flowchart TD
    req[Request] --> tok{token in<br/>Bearer or cookie?}
    tok -- no --> e401[401]
    tok -- yes --> dec[find the session by its hash<br/>not idle, not over, not ended]
    dec -- invalid --> e401
    dec --> role["require(permission)<br/>role and exceptions from the DB"]
    role -- insufficient --> e403[403]
    role --> ok[handler]
```

Services ask for a permission, never for a role (`core/permissions.py`, ADR-052):

| Permission | Viewer | Billing | Approver | Developer | Admin | Owner |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `view`: projects, designs, plans, prices, states | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| `team`: members, servers, accounts and clients of the team | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| `details`: logs, names of variables, resource addresses | ✔ | – | ✔ | ✔ | ✔ | ✔ |
| `develop`: analyze, design | – | – | – | ✔ | ✔ | ✔ |
| `deploy`: ask for a plan, promote, go back | – | – | – | ✔ | ✔ | ✔ |
| `variables` | – | – | – | ✔ | ✔ | ✔ |
| `approve`: let a plan change the account | – | – | ✔ | – | ✔ | ✔ |
| `environments`, `connections`, `members`, `audit` | – | – | – | – | ✔ | ✔ |
| `billing` | – | ✔ | – | – | – | ✔ |
| `own`: owners, lifting a protection or the two-person rule | – | – | – | – | – | ✔ |

A person can have another role in one project or environment. Somebody who was invited to one client has their role in that client's projects, never `team`, and of the team as a whole only `view`: its name (ADR-088). A restricted environment shows only `view` to everyone else. An API token has at most the rights of its scopes and of its owner.

The key says who somebody is and nothing else. Roles are read with each request, so a change counts at once.

## 5. Persistence conventions

| Topic | Convention |
|---|---|
| Session | one `Session` per request via `get_db`; services call `commit()` at the end of a use case (one transaction per use case) |
| IDs | UUID v4 generated in Python |
| Time | `TIMESTAMPTZ`, UTC; `now()` server defaults for `created_at` |
| Status | `VARCHAR` + `CHECK` (never native enum) |
| Flexible data | `JSONB` (`analysis_data`, `architecture_data`, `limits`, `metadata`…) validated by Pydantic **before** write |
| Deletes | `ON DELETE RESTRICT`; archive with `status` |
| Migrations | Alembic, **one migration per phase/domain**; CI test `command.check` forbids model drift; every revision auto-formatted by Ruff hooks |
| Naming | constraint names via `naming_convention` (`pk_`, `fk_`, `uq_`, `ix_`, `ck_`) |
| Secrets | never in PG; OAuth tokens not stored |
| Seeds | idempotent `get_or_create` |

## 6. Shared behaviour

| Topic | Where |
|---|---|
| Errors: services raise domain exceptions, one handler writes one JSON shape and never repeats refused input | `core/errors.py` |
| Correlation id on every request, log line and error | `core/logging.py` |
| Origin check and security headers | `core/middleware.py` |
| Rate limits per address and per team | `core/ratelimit.py` |
| Audit trail, chained by hash and append-only | `core/audit.py` |

## 7. Background jobs

Analysis, architecture generation and deployments are long-running. MVP design (no new infrastructure):

```mermaid
sequenceDiagram
    participant API
    participant DB
    participant W as Worker loop
    participant O as Orchestrator
    API->>DB: INSERT repository_analyses (QUEUED)
    API-->>Client: 202 {job_id}
    loop every ~1s
        W->>DB: SELECT … WHERE status='QUEUED' ORDER BY created_at<br/>FOR UPDATE SKIP LOCKED LIMIT 1
    end
    W->>DB: status=RUNNING, started_at=now()
    W->>O: run(job)
    O-->>W: result | ErrorInfo
    W->>DB: SUCCESS / BLOCKED / FAILED / TIMED_OUT + analysis_data
```

- **Heartbeat + stale recovery**: a sweeper marks `RUNNING` jobs with no progress for *N* minutes as `TIMED_OUT` (or re-queues if retryable).
- Same pattern serves `deployments` (QUEUED → RUNNING) and healing actions.
- Swap-out path: replace the claim loop with Celery/Arq/SQS without changing the API or tables.

## 8. Quality gates (✅ already enforced)

`ruff check` + `ruff format --check` · `mypy` (strict-ish, pydantic plugin) · `pytest --cov` (≥ 90 %) · `pip-audit` · Docker `test` stage · migrations single-head and in-sync checks. New modules must keep these green.