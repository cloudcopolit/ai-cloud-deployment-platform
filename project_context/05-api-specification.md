# 05 · API Specification

> Interactive documentation: `http://localhost:8000/docs`.

## 1. Conventions

| Topic | Rule |
|---|---|
| Base URL | `http://localhost:8000` (dev). Production: `api.<domain>` sharing a parent domain with the frontend (cookie must not be third-party) |
| Auth | `access_token` **HttpOnly cookie** (browser) or `Authorization: Bearer <key>` (Swagger/tools: a session `cpu_…` or an API token `cpt_…`). Frontend must use `credentials: "include"`. `401` ⇒ not logged in |
| Content type | JSON (`application/json`) |
| IDs | UUID strings |
| Timestamps | ISO‑8601 UTC |
| Pagination | `?limit=20&offset=0` (max 100) → `{ "items": [...], "total": n, "limit": 20, "offset": 0 }` |
| Errors | one envelope (below). Validation errors `422` |
| Long-running work | `POST` returns **`202 Accepted`** + `{ "id": "…", "status": "QUEUED" }` and `Location` header; client **polls** `GET …/{id}`. (SSE/WebSocket can be added later; polling matches the AI brief: "Request job status → Read persisted results".) |
| Authorization | every team-scoped route checks the caller's `team_members.role` from the DB (see `03` §4) |
| Idempotency | state-changing `POST`s that create jobs accept optional `Idempotency-Key` header |
| CSRF | state-changing requests with an unexpected `Origin` are rejected |

### Error envelope (mirrors `contracts/ai_contracts.py → ErrorInfo`)

```json
{
  "error": {
    "code": "REPOSITORY_NOT_FOUND",
    "message": "The repository is not accessible to the CloudPilot GitHub App.",
    "correlation_id": "6f0f0b1e-3d41-4f6c-a0a7-2c4f1a2f9a10",
    "details": {}
  }
}
```

| HTTP | Typical `code` |
|---|---|
| 400 | `VALIDATION_ERROR` |
| 401 | `UNAUTHENTICATED` |
| 403 | `FORBIDDEN`, `PLAN_LIMIT_REACHED` |
| 404 | `NOT_FOUND` |
| 409 | `CONFLICT` (e.g. deployment already running) |
| 422 | `VALIDATION_ERROR` (FastAPI/Pydantic) |
| 429 | `RATE_LIMITED` |
| 502/504 | `UPSTREAM_ERROR`, `STAGE_TIMEOUT` |

## 2. Endpoints

The complete list with bodies is generated from the code: [generated/api-endpoints.md](generated/api-endpoints.md). This section keeps only what a list cannot say.

**Access.** What each role may do is the table in [`03` §4](03-backend-architecture.md). Teams, projects, environments and deployments carry `permissions`: what the caller may do there. Another team's object is a 404; a missing permission is a 403.

| Topic | Rule |
|---|---|
| Analyses | `POST` returns 202 and `Location`; the same `Idempotency-Key` returns the same job. A `BLOCKED` analysis takes answers, which start a new analysis of the same commit |
| Environments | `PATCH` sends only what changes; the result is validated as a whole. `GET /projects/{id}/environment-sizes` and `POST /environments/{id}/estimate` give prices before anything is saved. An environment with infrastructure cannot be archived: destroy it first |
| Variables | `PUT` sends changes; `null` removes one. A secret's value goes to the customer's Secrets Manager and is never returned. Saving changes nothing that runs until the next deployment. `generate: true` instead of a value makes up a secret. A plain value may name a fact of the stack, `{{DB_HOST}}`. The answer lists `missing`, `optional` (the code has a default) and `suggested` ([ADR-091](12-decisions-adr.md)) |
| Members | `POST /teams/{id}/invitations` answers with a link that is shown once and works for one person. `POST /teams/{id}/exceptions` gives one person another role in a project or an environment. A team keeps at least one owner |
| Clients | `GET` and `POST /teams/{id}/clients`, `PATCH` and `DELETE /clients/{id}`. `client_id` on a project, an AWS account or a server says whom it belongs to; 409 when the things of two clients would mix. An invitation with `client_id` is for that client's projects only; such a member gets 404 for everything of another client and 403 for lists of the whole team (permission `team`). `GET /clients/{id}/report?month=`, `GET /projects/{id}/handover` ([ADR-088](12-decisions-adr.md)) |
| API tokens | `Authorization: Bearer cpt_…`. Scopes: `read`, `deploy`, `variables`, `approve`. A token cannot manage members, tokens, connections or environments |
| Guide and search | `GET /guide`, `GET /guide/{page}` for everybody, with `?language=ar` for Arabic (each page says which language its text is in); `GET /knowledge/search?q=` for people who are signed in |
| Reasons of a design | `GET /architectures/{id}/versions/{n}/reasons`: requirements with their origin, options with scores, what was left out |
| Agent updates | `GET /agent/v1/program`: the version that is published and its folder. The agent believes the signature of the release, not this answer ([ADR-079](12-decisions-adr.md)) |
| Servers | `POST /teams/{id}/servers` answers with the install command, shown once. `/agent/v1/*` is for the agent: signed requests, no user. An environment has `aws_account_id` or `server_id`, never both. `PATCH /environments/{id}` with `other_server_ids`: servers that run copies as well, from the next deployment on; `PATCH /servers/{id}` with `inner_address`: where they reach it ([ADR-084](12-decisions-adr.md)) |
| Logs and metrics | `POST /environments/{id}/logs` and `/metrics` read from where the application runs. On AWS the answer is there at once; for a server it is `WAITING` with an `id`, and `GET /readings/{id}` gives it once. Permission `details` ([ADR-063](12-decisions-adr.md)) |
| Overview | `GET /overview?project_id=` answers the first page: plans that wait with `your_decision` (`allowed`, `second_person`, `not_allowed`), what needs a look, every environment with its health, release and price, and the last changes ([ADR-066](12-decisions-adr.md)) |
| Alerts | `GET /environments/{id}/alerts`: open and past ones and the last look from outside. What is watched is part of the environment's settings (`alerts`). `POST /webhooks/aws-alarms` takes alarms that Amazon signed ([ADR-064](12-decisions-adr.md)) |
| Channels | `GET` and `POST /teams/{id}/channels`, `PATCH` and `DELETE /channels/{id}`, `POST /channels/{id}/test`, `POST /teams/{id}/slack`. Own e-mail: every member; Slack and webhooks: permission `connections`. An address is never shown again; the signing key of a webhook once |
| Assistant | `POST /assistant/questions` about an environment, a deployment or a team. `GET /assistant/questions/{id}` until `DONE` or `FAILED`; while it is `LOOKING`, `POST …/go-on` lets it look with the rights of the person who asked. `POST …/plan` turns a suggestion into a deployment that waits for approval. `GET` and `DELETE …/thread` for the conversation. Off until `PATCH /teams/{id}` sets `assistant`; log lines only with `assistant_logs` of the environment ([ADR-067](12-decisions-adr.md)) |
| Copies for pull requests | `GET` and `PUT /environments/{id}/previews`: the rule and what exists. `GET /projects/{id}/previews`: all of a project. `POST /environments/{copy}/keep` and `/end`. A copy is an environment with `preview`; its settings and variables answer 409 ([ADR-068](12-decisions-adr.md)) |
| Working hours | `GET` and `PUT /environments/{id}/hours`, `POST …/hours/estimate` for what a rule would save, `POST` and `DELETE …/awake` for somebody who works late ([ADR-070](12-decisions-adr.md)) |
| Pipelines | `GET` and `POST /environments/{id}/pipelines`, `DELETE …/pipelines/{trust}`. `POST /pipelines/sign-in` takes a token that GitHub or GitLab signed for this address and answers with a key for one environment and one hour ([ADR-069](12-decisions-adr.md)) |
| GitLab | `GET /teams/{id}/gitlab`: whether it is set up here, your account, and for people who manage members those of the others. `POST` answers the address where GitLab asks (`writes`: more than reading), `GET …/gitlab/projects?search=` lists what you could connect, `DELETE …/gitlab/{connection}`. `POST /webhooks/gitlab` takes pushes with the secret of that repository ([ADR-083](12-decisions-adr.md)) |
| Ways to sign in | `GET /auth/ways`: GitHub, GitLab, Google, as far as they are set up here |
| Billing | `GET /teams/{id}/billing` answers the whole page: plan and prices, this month line by line, spending at AWS, invoices. `PUT /teams/{id}/plan` takes the version of the prices that was shown (409 when it is no longer sold, or when more runs than the plan holds), `PUT …/billing/details`, `PUT …/billing/limits`. Reading: permission `billing`, or an admin; changing: `billing` ([ADR-071](12-decisions-adr.md)) |
| Invoices | `GET /invoices/{id}`, `POST /invoices/{id}/pay` answers the address of the payment page. `POST /webhooks/payments/{provider}` and `GET /payments/{provider}/back` take messages with the provider's signature only ([ADR-072](12-decisions-adr.md)) |
| Real costs | `PUT /aws-accounts/{id}/costs`: whether CloudPilot reads once a day what its resources cost there |
| For everybody | `GET /plans` and `GET /plans/estimate?projects=&environments=&aws_usd=&servers=`: the prices, and what a month would cost, counted by the code of the invoices. `GET /status`: each part (`ok`, `paused`, `silent`), and what was announced ([ADR-076](12-decisions-adr.md)) |
| Advice about sizes | `POST /environments/{id}/advice` reads a week of numbers (like `/metrics`: a server answers later, under `reading_id`), `POST …/advice/use` saves the settings and makes a plan ([ADR-077](12-decisions-adr.md)) |
| Support | `GET`, `PUT` and `DELETE /teams/{id}/support`: an owner allows CloudPilot's staff to look, for 1, 24 or 72 hours. `POST /support/enter` takes the key of a visit from the console once, `POST /support/leave` ends it. While a visit goes on, `GET /auth/me` has `support`, and everything but `GET` answers 403 ([ADR-075](12-decisions-adr.md)) |
| Connected apps | `POST /mcp`: the Model Context Protocol, revisions 2025-03-26 to 2026-07-28, with a key that `/oauth/token` gave or an API token. `GET /.well-known/oauth-protected-resource` and `…/oauth-authorization-server` say how to sign in, `/oauth/register`, `/oauth/token` and `/oauth/revoke` are for the app, `POST /oauth/wish` and `/oauth/allow` for the page that asks the person. `GET /teams/{id}/apps`, `DELETE …/apps/{app}`; off until `PATCH /teams/{id}` sets `apps` ([ADR-078](12-decisions-adr.md)) |
| Leaving | `POST /environments/{id}/detach` with its name, `…/attach`, `GET /projects/{id}/detached`; `GET /teams/{id}/closing` says what has to go first, `POST /teams/{id}/close` with its name ends it, or answers with the last invoice ([ADR-073](12-decisions-adr.md)) |
| Operations console | `/ops/v1/*` of another process (`app.ops.main`), for staff only; not part of this API |
| Audit log | `GET /teams/{id}/audit` is read in pages with `before`; `/export` answers with CSV or JSON lines; `/verification` recomputes the chain of hashes |
| Domains | `POST` returns the DNS records to create; repeat `GET` until the certificate is issued; the next deployment starts using it |
| Create a deployment | `{environment_id, architecture_version_id, source}` where `source` is `{kind: "repository", …}` or an image pinned by digest. Everything that would stop it is reported at once in `details.findings`. One deployment in progress per environment (409) |
| Approve | The body repeats the `plan_hash` that was shown; another plan is a 409. An approval lasts 24 hours and is used once |
| Promote, roll back | A new deployment from an earlier successful one: same image, no build |
| Destroy | The body repeats the environment's name |
| Rate limits | 429 with `Retry-After`: per address on every change, per team on expensive actions |

## 3. Not built

Members and invitations, billing, monitoring and incidents, budgets, tokens for the public API. Their paths are designed with the feature, not in advance.

## 4. Frontend integration notes ✅ (from the README)

```ts
const API = process.env.NEXT_PUBLIC_API_URL; // http://localhost:8000
export const login = () => { window.location.href = `${API}/auth/github/login`; };   // full navigation
export async function getMe() {
  const res = await fetch(`${API}/auth/me`, { credentials: "include" });
  return res.status === 401 ? null : res.json();
}
```
- Use `localhost` consistently (never mix with `127.0.0.1` — cookies are host-bound).
- `FRONTEND_URL` must equal the frontend origin exactly (no trailing slash) or CORS fails.
- Server components must forward the `access_token` cookie manually.
- Poll long jobs every 1–2 s with back-off; stop on terminal states `SUCCESS | BLOCKED | FAILED | TIMED_OUT | CANCELLED`.
- 📋 Provide an OpenAPI-generated TypeScript client so frontend types come from the backend schemas.