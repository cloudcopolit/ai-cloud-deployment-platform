# Admin consoles: Customer Admin and Ops Console (design v0.1, Dec 22, 2026)

Status: **A1 to A4 are built** (batches 2 and 3, 2026-12-23): [ADR-052, 053, 057, 071 and 075](12-decisions-adr.md) say how, and count where they differ from this page. A5 is designed. Two separate products:

- **Customer Admin**: a customer manages their own team, access, environments, money and audit. Lives in the main app under Settings.
- **Ops Console**: the CloudPilot team runs the platform and the business. A separate app on its own host, for staff only.

They never share a session, a role table or a deployable.

## 1. What exists in the code (read Dec 22 on `feat/fix-gaps`)

| Piece | Today | Gap |
|---|---|---|
| Roles | `team_members.role` = OWNER / ADMIN / MEMBER; `core/permissions.py` compares **ranks** (`ROLE_RANKS`), non-members get 404 | A rank ladder cannot express Billing or Approver (a billing person must not deploy; an approver must not edit). Needs named permissions |
| Approvals | `approvals` holds one `approved_by` per plan hash | "N approvers" needs one row per vote |
| Audit | `audit_logs`: append-only trigger, hash chain per team, IP, plan hash | No UI, no export; `team_id` is mandatory, so staff actions that touch no team have nowhere to go |
| Plans | `plans` (limits JSONB), `subscriptions` (price snapshot, provider id) | Only `max_projects` is enforced; no fee tiers, no invoices, no versions |
| Rate limits | `rate_limit_buckets` | Not visible or adjustable per team |
| Staff access | none: no staff role, no `/admin`, no `/ops` | Everything needs direct database access |
| Settings UI | no settings, members, billing or audit page | All of section 3 |

## 2. What the market does, and what we take

| Source | Observed | We take |
|---|---|---|
| Vercel | Roles split into team level and project level; a Billing role that reads projects read-only | Named roles, optional per-project role, Billing role |
| Railway | Admin / Member / Deployer; restricted environments hide variables, logs and metrics from non-admins (Enterprise only); audit log with actor type | Per-environment restriction, offered on every paid plan because prod safety is our promise |
| Railway users' feedback | Ask for "edit in dev, read-only in prod" | Role can differ per environment |
| Render | Viewer cannot see logs or sensitive fields; Billing role sees billing settings only | Viewer never sees secret names or logs of restricted environments |
| Impersonation write-ups (Ory, Pigment, PropelAuth, AppMaster) | Off by default, read-only enforced in the backend, reason + case id, expiry, visible audit | Section 5 |
| Aikido | Do not build the admin panel into the customer app; require 2FA and an action log | Separate app and API surface |

Competitors' internal consoles are not public. The Ops Console below is designed from our own needs, not copied from anyone.

## 3. Customer Admin (Settings)

### 3.1 Roles and permissions

Replace rank checks with a permission set per role, in code (`core/permissions.py`), tested as a table.

| Permission | Owner | Admin | Developer | Approver | Billing | Viewer |
|---|---|---|---|---|---|---|
| View projects, plans, costs | yes | yes | yes | yes | yes | yes |
| Analyze, edit architecture, request a deploy | yes | yes | yes | no | no | no |
| Approve a plan or envelope | yes | yes | by env policy | yes | no | no |
| Edit variables and secrets | yes | yes | non-restricted envs | no | no | no |
| Environment settings, guard rails | yes | yes | no | no | no | no |
| Connections (AWS, GitHub, servers) | yes | yes | no | no | no | no |
| Members and roles | yes | yes, not Owners | no | no | no | no |
| Billing and invoices | yes | view | no | no | yes | no |
| Audit log and export | yes | yes | no | no | no | no |
| Delete team, transfer ownership, allow support access | yes | no | no | no | no | no |

- Migration: MEMBER becomes Developer. A team always keeps at least one Owner.
- A role can be overridden per project and per environment. An environment marked **restricted** hides its variables, logs and metrics from anyone without an explicit grant.
- Four-eyes option per environment: the requester cannot approve their own plan.

### 3.2 Pages

| Page | Content |
|---|---|
| General | name, logo, default region, language, delete team |
| Members | invite by email or GitHub, role, project/environment overrides, pending invites, last active |
| Connections | GitHub, AWS accounts, servers, Slack: status, permissions, who connected, disconnect (`19`) |
| Environments | per environment: approval policy, restriction, auto-deploy, scheduled stop, autoscaling limits, autonomy level, budget (`17`, `05`) |
| Budgets and cost | managed AWS spend per environment, budget, alerts, savings |
| Billing | plan, platform fee, management fee with its calculation, usage, invoices, payment method (hosted by Paymob) |
| Audit log | filter by actor, action, project, environment, date; export CSV/JSON; chain verification result |
| API tokens | for CLI and CI: scoped, expiring, shown once, stored hashed |
| Security | sessions, require MFA through the identity provider, support access switch and history |
| Clients (agencies) | client list, account per client, statements, handover pack (`25`) |

### 3.3 Client control rule in the UI

Anything that can be critical is **off by default** and shown the same way everywhere: a switch, one sentence on what will happen, who can change it, when it last changed. Turning on a risky one asks for confirmation. Applies to scheduled stop, prod auto-deploy, full autonomy, acting cost guards, secret reveal, support access.

One typed settings object per environment; UI, API and CLI use the same endpoint: `GET/PATCH /environments/{id}/settings`. Every change writes an audit entry with old and new values (never secret values).

## 4. Ops Console (internal)

### 4.1 Staff roles

| Role | Can |
|---|---|
| Support | view customers, jobs, errors; retry or cancel a job; start a consented view session |
| Billing | subscriptions, credits, invoices, refunds up to a limit |
| Engineer | platform health, queues, catalogs, flags; no billing |
| Superadmin | staff accounts, pricing publish, suspend a team |

Two-person rule: publishing prices, refunds above the limit, suspending a paying team, and granting Superadmin each need a second staff member.

### 4.2 Pages

| Page | Content | Actions |
|---|---|---|
| Overview | sign-ups, activation funnel, active teams, managed spend, revenue, failed deploys, open incidents | — |
| Customers | team, plan, usage, payment state, connections health, recent errors | credit, trial extension, limit override (with expiry), suspend |
| Jobs and deploys | queue depth by type, running, failed, stuck; error category | retry, cancel, release a stuck lease |
| Agents and runners | host agents online/offline, versions; runner capacity | ask agent to update |
| AI operations | cost per team, model and feature; provider errors; proposals accepted/edited/rejected; benchmark trend | switch provider priority, set budget |
| Pricing | plans, fees, tiers, caps, FX for EGP | draft → review → publish a **new version** |
| Billing | invoices, failed payments, webhook log, reconciliation | resend, credit, refund |
| Catalogs | IaC blocks, base images, runtime versions, rules, knowledge sources | publish, deprecate, roll back |
| Feature flags | per team, per plan, percentage | on/off with reason |
| Abuse and limits | rate limits, public demo usage, blocked teams | adjust, block |
| Announcements | status banner, maintenance notice | publish |
| Staff and audit | staff accounts, roles, all staff actions | manage |

### 4.3 What the Ops Console can never do

- Show secret values (CloudPilot does not store AWS ones), repository source, or customer application logs.
- Approve a customer's plan, start a deploy, or change a customer's environment settings.
- Assume a customer's AWS role from a staff request. Only jobs approved by the customer do that.
- Edit or delete audit entries.
- Run free SQL. New needs become a typed action.

## 5. Support view ("view as customer")

> Built as [ADR-075](12-decisions-adr.md): a visit is a row with a hashed key, not a token that carries a mode, so ending the consent ends it. It has no separate ticket field: the reason holds the number.

- Off by default. The customer's Owner allows it for a fixed window (1, 24 or 72 hours) and can end it at any time.
- Read-only, enforced by the API: the session token carries `mode=support_view`, and middleware refuses every non-GET request. A test walks all routes to prove it.
- Staff must give a reason and a ticket id. The session expires after 30 minutes and has no refresh.
- The staff member sees a permanent banner; secrets, variables values and restricted environments stay hidden.
- Start and end are written to **both** the staff audit and the customer's own audit log, and the Owner is notified.

## 6. Architecture

```
app.<domain>   Next.js customer app ──► /api/v1/*   customer API  (user session)
ops.<domain>   Next.js ops app      ──► /ops/v1/*   ops API       (staff session, separate process)
                                             │
                       same domain services and Postgres, different routers, auth and DB role
```

- **Separate deployables:** `frontend/` and a new `ops/` app sharing the UI package; the ops API is a second entry point of the backend, so ops routes do not exist in the customer API process.
- **Separate identity:** `staff_users` with company SSO + MFA (passkey preferred). Being a customer user never grants staff access.
- **Exposure:** ops host behind an identity-aware proxy or VPN; not indexed; strict CSP, because an XSS there runs with staff rights.
- **Database role** for the ops API with only the grants it needs.
- **Every ops mutation is a typed command:** permission, reason, idempotency key, before/after, audit entry in the same transaction.
- **Build, not buy:** a low-code tool (Retool, Appsmith) would be quicker to start but puts customer and billing data behind another vendor and bypasses our services and audit. Metabase on a read replica is fine for charts.

## 7. Data model (proposal, needs an ADR)

| Table | Purpose |
|---|---|
| `role_bindings` | team_id, user_id, role, project_id?, environment_id? (overrides; `team_members.role` stays the default) |
| `invitations` | email, role, token hash, expires_at, accepted_at |
| `environment_settings` | environment_id, typed columns + `version` for safe concurrent edits |
| `approval_votes` | approval_id, user_id, decision, plan_hash, at |
| `api_tokens` | team_id, name, scopes, token hash, expires_at, last_used_at |
| `support_grants` | team_id, granted_by, expires_at, revoked_at |
| `support_sessions` | grant_id, staff_id, reason, ticket, started_at, ended_at |
| `staff_users`, `staff_audit_logs` | staff identity; append-only, hash-chained like the team audit |
| `ops_change_requests` | two-person actions: payload, requested_by, approved_by, status |
| `price_versions` | plan, platform fee, tiers, caps, currency, valid_from, status |
| `invoices`, `invoice_lines`, `payment_events` | billing (`26`); webhook events stored idempotently |
| `usage_events` | team, project, kind, quantity, cost |
| `feature_flags`, `flag_rules` | flag, target, rule, reason |

A subscription points to the `price_versions` row it bought, so a new price never changes an existing customer silently.

## 8. Phases and acceptance

| Phase | Batch | Scope | Done when |
|---|---|---|---|
| A1 | 2 | permission sets, invitations, Members, Connections, Environments settings, Audit log view + export | role × permission table fully tested; a Developer cannot change prod settings by UI, API or CLI |
| A2 | 2 | Ops Console core: staff SSO + MFA, Customers, Jobs, AI operations, Flags, staff audit | on-call can diagnose and retry a failed deploy without database access |
| A3 ✅ | 3 | Billing pages, price versions, Paymob events, credits, two-person actions | an invoice can be reproduced line by line from stored usage |
| A4 ✅ | 3 | support view, API tokens, budgets | route walk proves every write is refused in support view |
| A5, in part ✅ | 4 | agency clients ([ADR-088](12-decisions-adr.md)). Not built: catalogs publishing, SSO/SCIM for enterprise customers. Against abuse there are the pause of a team, the switches, limits per hour and turns between teams ([ADR-087](12-decisions-adr.md)) | an agency manages several clients from one workspace |

The permission-set change (A1) comes first: every later page depends on it, and changing it after launch would mean migrating real customers.

## 9. Risks

| Risk | Mitigation |
|---|---|
| Ops Console is the most valuable target | separate host and identity, MFA, narrow DB role, typed commands, two-person rule |
| Too many roles confuse small teams | invite screen shows three (Admin, Developer, Viewer); the rest under "more roles" |
| Settings sprawl | one settings object per environment, presets, "changed from default" marker |
| Staff act without the customer knowing | anything touching a team is mirrored into that team's own audit log |

## 10. Decisions (owner, Dec 22, 2026)

1. Staff identity: GitHub organization SSO, with MFA required by the organization.
2. Refunds above $100 need a second staff member.
3. Restricted environments are available on every paid plan.
