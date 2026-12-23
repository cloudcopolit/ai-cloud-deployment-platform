# 08 · Security

> CloudPilot touches **source code** and **customers' AWS accounts**. A security mistake here is the product's biggest risk.
> ✅ = implemented · 📋 = stated in README / AI brief · 💡 = proposed here (review before adopting).

## 1. Security principles

1. **Least privilege.** Planning is read-only; deploying uses a *separate*, scoped, short-lived role.
2. **Human gate.** No LLM ever authorizes an AWS action (`AI brief §5`). Every apply has a recorded `approvals` row.
3. **Never trust the repository.** Its contents are untrusted *data*: parsed, never executed, never obeyed as instructions.
4. **Never store what you can't protect.** No source code, no AWS keys, no GitHub OAuth tokens, no Terraform state in PostgreSQL.
5. **Defense in depth.** Every important rule is enforced twice (DB constraint **and** app check; Pydantic **and** prompt).
6. **Everything sensitive is auditable** (`audit_logs` 💡, `approvals`, `deployment_steps`, `agent_runs`).

## 2. Authentication ✅

| Item | Implementation |
|---|---|
| Identity | GitHub OAuth, scope `read:user user:email` **only** |
| CSRF on OAuth | random `state` → HttpOnly cookie `oauth_state` (10 min) → `compare_digest` |
| OAuth token | used once to fetch the profile, **not stored** |
| Session | JWT in HttpOnly cookie `access_token` (or `Authorization: Bearer`); 30 min; claims `sub`/`iat`/`exp` only |
| JWT hardening | algorithm pinned (no `alg:none`), `exp` and `sub` required, signature verified, tests for tampering/expiry |
| Cookie flags | `HttpOnly`, `SameSite=Lax`, `Secure` outside `ENVIRONMENT=development` |
| `dev-login` | exists only when `ENVIRONMENT=development` (404 otherwise, test-covered) |


## 3. Authorization ✅

- `require(db, user, team_id, permission, …)` reads the role and its exceptions **from the DB on every request** (they can change while a session is valid). ADR-052.
- Which role has which permission: `03` §4. Default deny: an endpoint without an explicit permission is a bug; a test walks through every route with a read-only token.
- **Restricted environments** hide variables, logs and resource addresses from everyone without a role in them. **Two people**: whoever asked for a deployment cannot approve it, also not through a standing approval. Both are options per environment; the second one and the protection from being destroyed can only be lifted by an owner.
- **Invitations and API tokens** (ADR-053) are 256 random bits, stored as a hash, shown once, and end by themselves. The key of an invitation stands behind the `#` of its link and reaches no log.
- **Tenant isolation:** every query on a team-owned entity must be scoped by the caller's team membership. Use one helper (`get_project_for_user(db, user, project_id, permission)`) so no router builds its own query. Return **404, not 403**, for objects of other teams (no existence leak).
- 💡 Test: for each endpoint, a user from team B gets 404 on team A's resource (parametrized "IDOR" test).
- Plan limits (`plans.limits`) are enforced in services, not routers.

## 3a. Customers' own servers ✅

| Question | Answer |
|---|---|
| Who can write an order for a server? | Only the deploy runner: it has the only copy of `AGENT_SIGNING_KEY`, and signs after it checked the approval. The API passes orders on |
| What can an order ask for? | Containers of images built on that server or pinned by digest, with limits. There is no field for a command of the server, a mount, a port of a service or a privilege, and the agent validates every name again |
| Can an order be repeated or sent elsewhere? | It names one server, ends after an hour, and the agent notes its id before it starts |
| How does a server prove itself? | Ed25519 signature over method, address, time and body, five minutes of clock difference; the private key never leaves the server |
| What if a server is taken over? | It can lie about itself and its own deployment. It cannot read other servers' work, secrets or source. Removing it in CloudPilot ends its access at once |
| Where are secrets? | Sealed with the server's key (ADR-056); in clear text only in memory of the API while they arrive and in files of root on the server |
| Can a customer's address lead CloudPilot into its own network? | Health checks of servers resolve the name once, refuse everything that is not a public address, and connect to that address |

## 3b. CloudPilot's staff ✅

| Question | Answer |
|---|---|
| Who is staff? | An active member of our GitHub organization with two-factor authentication who is also on our own list, with a role |
| What can staff never do? | Read a secret, a customer's source, report or build output; approve a plan; change an environment; use a customer's AWS account. The database role of the console has no right to |
| What can they do? | See teams and their work, stop what has not changed anything, have it planned again (the customer approves), pause a team, turn a part of CloudPilot off, change a limit for a while |
| Who sees that? | Everybody of the staff with the right to, and the customer, in the customer's own audit log |
| What if somebody leaves? | Removing them from either list is enough; from ours it ends their session at once |

## 4. GitHub access model

| Stage | Mechanism | Scope |
|---|---|---|
| Sign in | OAuth App ✅ | identity only; **no repo access** |
| Repo access | **GitHub App installation** 📋 | `Contents: read`, `Metadata: read`, (`Webhooks`/push event). No write permissions in MVP |
| Runtime | installation access tokens (≈1 h, minted on demand) 📋 | resolved **inside the Communication Module**; never reach agent prompts or logs |
| Webhooks | `POST /webhooks/github` | verify `X-Hub-Signature-256` HMAC with constant-time compare; reject if missing; idempotent on `delivery id` + `(repository_id, sha)` |

The GitHub App private key lives in a secret manager / env, never in the repo or DB.

## 5. AWS access model (customer accounts) 📋💡

```mermaid
sequenceDiagram
    participant CP as CloudPilot backend
    participant STS as AWS STS
    participant R as Customer IAM role
    CP->>STS: AssumeRole(RoleArn, ExternalId, DurationSeconds=900..3600)
    STS->>R: check trust policy (principal + ExternalId condition)
    STS-->>CP: temporary credentials (kept in memory only)
    CP->>R: API calls with those credentials
```

| Rule | Why |
|---|---|
| **No access keys, ever.** No IAM users for people or for CloudPilot. | nothing long-lived to leak |
| **External ID** per `aws_accounts` row (random, ≥ 32 chars, unique, generated by CloudPilot, **not** chosen by the customer) | prevents the *confused-deputy* attack: another CloudPilot customer cannot make us assume *your* role |
| **Two roles** (ADR-010): `cloudpilot-readonly` (planning/discovery) and `cloudpilot-deploy` (apply) | planning can never mutate; deploy role is only assumed by the deployment worker after an approval |
| Short sessions (15–60 min), re-assume per job | limits blast radius |
| Deploy role scoped: allowed services/regions, **permissions boundary**, resources tagged `ManagedBy=CloudPilot`, no `iam:*` on arbitrary roles | a stolen session cannot take over the account |
| Verify on connect (`AssumeRole` + `sts:GetCallerIdentity`) and re-verify periodically | detect broken/removed roles |
| Disconnecting sets `status=DISCONNECTED`, the row stays | audit |

The template a customer sees is [`backend/app/deploy/onboarding.py`](../backend/app/deploy/onboarding.py) rendered as CloudFormation. What it creates:

| Resource | Limit |
|---|---|
| Deploy role | Trusts only CloudPilot's principal with this account's External ID. Creates only resources tagged as CloudPilot's; changing or deleting an untagged one is denied. Cannot write anything under `/cloudpilot-onboarding/`, so it cannot widen itself |
| Permission boundary | Required on every role the deploy role creates |
| Build role | Reads one prefix of the bucket, pushes to one ECR repository, writes its own log group |
| Bucket | Private, versioned, encrypted, TLS only; holds source archives, plan files and state |

One role is used for planning and applying. A separate read-only role (ADR-010) is not built; the policy on apply is that the runner accepts only the plan file whose hash a person approved.

## 6. Untrusted repository & prompt-injection rules (AI layer)

| Threat | Control |
|---|---|
| Malicious code in the repo | **never** run install scripts, tests, builds, `import`, `eval`; parse text only. No network or shell tools for agents |
| Zip-bomb / huge repos / path tricks | limits on files, bytes per file, total bytes, wall-clock; use the GitHub Trees/Contents API (no `git clone` + checkout hooks); reject symlinks and `..` paths |
| Prompt injection inside files/README/comments | system prompt: repo text is *data*; LLM has **no tools** except "return JSON"; output must validate against the Pydantic schema; excerpts are length-capped; deterministic detectors run first so the LLM cannot override facts it did not need |
| Secrets committed in the repo | detect by pattern, report **path + kind only**, redact before prompt; never include source excerpts in reports, API responses, persistence, or logs; add `SECRET_COMMITTED` finding |
| Model output trusted blindly | treat as untrusted: Pydantic validation, one repair attempt, then fail |
| Cost abuse (token flooding) | max prompt size, per-team rate limit, `agent_runs.usage` accounting |
| LLM provider data exposure | send only redacted excerpts transiently; do not persist or return excerpts; document provider and retention (Q-2) |

## 7. Secrets & data handling

| Data | Rule |
|---|---|
| `JWT_SECRET_KEY`, GitHub client secret, GitHub App key, LLM key | env/secret manager only; startup fails if missing ✅; 💡 JWT secret ≥ 32 chars |
| AWS temporary credentials | memory only, never logged, never persisted |
| OpenTofu state | the customer's own S3 bucket with its lock file (ADR-027), never PostgreSQL |
| Customer secrets | the customer's Secrets Manager; PostgreSQL has names, the ARN and the version (ADR-038) |
| Terraform plan output | store a **summary**; scrub sensitive values (`sensitive = true`) |
| Logs | JSON; **never** log `Authorization`, cookies, tokens, repo content, env values, full prompts. Use an allow-list logger for `agent_runs` |
| PII | only GitHub id, name, email, avatar. Provide deletion/anonymization path for `users` 💡 |
| Backups | encrypted at rest; restore tested (09) |

## 8. Web/API hardening

| Control | Status |
|---|---|
| CORS exact origin + `allow_credentials` | ✅ |
| Security headers on the API and the application, including no framing by other sites and HSTS | ✅ |
| A full Content-Security-Policy for scripts | 💡 needs a nonce per request, which prerendered pages do not have |
| `Origin` check on state-changing requests (CSRF) | ✅ |
| Rate limits per address and per team, in PostgreSQL (ADR-031) | ✅ |
| Page size at most 100 | ✅ |
| Largest request body | 💡 set at the reverse proxy |
| Idempotency-Key on job-creating POSTs | 💡 |
| Dependency audit (`pip-audit`) in CI | ✅ |
| Container runs as non-root, read-only FS where possible | 💡 verify Dockerfile |
| Error messages never leak stack traces, SQL or refused input | ✅ |

## 9. Isolation of builds and deployments

| Process | Internet | AWS | Runs customer code |
|---|---|---|---|
| API | Yes | Only `AssumeRole` for verification, secrets and certificates, with a session policy cut down to that call | No |
| Worker | Yes | **None.** Uploads the source through a presigned address | No |
| Deploy runner | **AWS only**, through an allow-list proxy | The customer's role for one job, in memory | No |
| CodeBuild in the customer's account | Yes | The build role | Yes: this is the only place, and it is not ours |

Only modules from this repository run in OpenTofu, with a provider baked into the image and no provisioners. The plan is checked by code before a person sees it, and the approved file is the one applied (ADR-029).

## 10. Threat list (STRIDE-style)

| # | Threat | Likelihood | Impact | Mitigation | Status |
|---|---|:-:|:-:|---|:-:|
| T1 | Stolen JWT / XSS reads token | L | H | HttpOnly cookie, short expiry, CSP on frontend | ✅/💡 |
| T2 | CSRF state-changing request | M | M | SameSite=Lax + Origin check | ✅ |
| T3 | IDOR: user reads other team's project | M | H | central scoped getters + tests | ✅ |
| T4 | Privilege escalation (developer approves a deployment) | M | H | permission checked in the service, role read from the DB, two-person option | ✅ |
| T5 | Confused deputy on AssumeRole | M | **Critical** | unique server-generated External ID | ✅ |
| T6 | Leaked GitHub App key | L | H | secret manager, rotation, minimal perms | 💡 |
| T7 | Forged webhook | M | M | HMAC verify, replay guard | ✅ |
| T8 | Prompt injection steers analysis | H | M | data-only prompts, schema validation, no tools | ✅ |
| T9 | Malicious repo executes code on our servers | L | **Critical** | never execute; text parsing only; isolated worker | ✅ |
| T10 | LLM proposes destructive AWS change | M | **Critical** | `requires_human_approval: Literal[True]`, approvals, deploy role only after approval | ✅ |
| T11 | Secrets leak via logs/prompts | M | H | redaction at Comm. Module, log allow-list | ✅ |
| T12 | Concurrent deployments corrupt state | M | H | partial unique index per project, remote state lock | ✅ |
| T13 | Terraform `local-exec` abuse | L | H | generated-only TF, static check, sandbox | ✅ |
| T14 | Cost abuse / DoS via analyses | M | M | quotas, rate limit, size limits | ✅ |
| T15 | Supply-chain (deps, base image) | M | M | pip-audit, pinned deps, image scan | ✅/💡 |
| T16 | Audit tampering | L | M | append-only tables, no UPDATE grants for app role on audit | ✅ |

## 11. Before the first customer's AWS account

- [x] Roles and tenant isolation tested on every team-scoped endpoint
- [x] Origin check, security headers, rate limits
- [x] External ID unique, and verified to be required
- [x] The deploy role has a boundary and cannot widen itself
- [x] Apply needs an approval of that exact plan
- [x] Refused input is never repeated in an error, so a secret typed in the wrong field does not leak
- [ ] The onboarding template reviewed by someone outside the team
- [ ] One full deployment and destroy on a real account with onboarding v2
- [ ] A restore of CloudPilot's own database, practised
- [ ] The advisories of `orjson` decided
