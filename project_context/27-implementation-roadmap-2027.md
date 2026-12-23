# Implementation roadmap to a sellable platform (v0.2, Dec 22, 2026)

**No timelines (owner decision, Dec 22, 17:22).** Do not give dates, durations or time estimates. Order and exit gates only. When the owner says "start", Claude implements everything in order, without stopping between batches, and reports when done. Gates below are quality checks, not dates.

## Milestones

| Order | Milestone | Who can use it | Exit criteria |
|---|---|---|---|
| 1 | **Private alpha** | team + 3–5 friendly users, their own AWS | ≥6/8 real repos build and run with a generated Dockerfile; ≥5/8 pass the deploy guard; one-click AWS connect; HTTPS; secrets; autoscaling presets; one real E2E deploy then destroy |
| 2 | **Closed beta** | 10–20 teams (AWS and VPS) | environments + releases + CD (manual + auto with CI gate); host agent single server with DB + backups; CloudPilot itself hosted on AWS (T1) with monitoring; ToS/privacy published |
| 3 | **v1.0 paid launch**  | public, Egypt first | Day-2 (logs, metrics, alerts, chatbot, investigate-and-fix as plans); Paymob billing with plans and AI metering; preview environments; GitHub Action with OIDC; security checklist passed |
| 4 | **v1.1** | wider market | GitLab; host replicas/fleet; MCP server; pen test; T2 hardening; AWS Partner application |
| 5 | Enterprise | banks/government | K3s cluster mode, self-hosted control plane, CODA, Jocks research |


## Execution model (owner decisions, Dec 22)

Claude implements all batches on `feat/fix-gaps`, continuously, in the order below, without stopping between batches, and reports when everything is done. Commits are pushed as work progresses; each batch still ends with a PR to `dev` and the full pipeline. No timelines are given.
Pause points only where the rules require a human: spending money on AWS (approve the plan once, then Claude runs it), merging to `dev`, adding or rotating keys in GitHub Secrets, and items only humans can do (company registration, Paymob merchant account, domain, a test VPS, real user testing, external pen test, AWS Partner application, legal review). When blocked on one of these, Claude prepares everything, notes it in the report, and continues with the next independent work instead of stopping.
Claude's limits: no Docker daemon in its sandbox (builds run in GitHub Actions/CodeBuild); work spans sessions (the plugin keeps continuity); never stores secrets; never deploys or merges without approval.

## Phase 0: kickoff

Update batch 1 plan with today's designs; WS0 (Next.js ≥16.4.5, orjson, self-hosted font, Deploy workflow skips cleanly, Anthropic params check, `/projects` N+1); `cloudpilot-sandbox` budget; team onboarding on the plugin; assign workstreams. **Start company registration now** (commercial register, tax card, bank account): Paymob onboarding depends on it and is on the critical path for v1.0.

## Batch 1: build and deploy core

WS1 Docker generator G1 + determinism kit · WS2 dockerfile-bench (8 repos) · WS3 CodeBuild + one-click AWS connect (quick-create callback, Connections page) · WS4 block catalog T1 (none/postgres/mysql, autoscaling, presets, RDS storage autoscaling, Multi-AZ prod) + readiness checks · WS5 HTTPS (CloudFront/ACM) · WS6 secrets (Secrets Manager per env, apply = restart) · WS7 blockers as choices (question cards) · WS8 UI foundation (TanStack Query, generated API types, chips, Files tab, deploy timeline, SEO basics) · tool registry v1 · k6 baseline. Order: foundations → build → bench + fixes → E2E → PR to `dev`.

## Batch 2: environments and servers

Environments + releases + CD E1–E2 (manual and auto deploy, wait-for-CI, verify + rollback, GitHub Deployments statuses) · host agent H0–H2 (register, facts, single app, DB, backups, sealed secrets) · `cloudpilot` CLI (deploy/promote/rollback/connect) · pgvector knowledge store + ingestion · requirements/constraints with provenance + alternatives with scores · architecture canvas (lazy) · platform T1 on AWS (Fargate API, worker pools, ephemeral tofu tasks, RDS Multi-AZ, RDS Proxy) + observability (OTel, dashboards, SLO alerts) · threat model, ToS, privacy policy.

Admin (`27`): A1 permission sets, members, environment settings, audit view · A2 Ops Console core.

## Batch 3: day-2 and billing

Logs/metrics pipeline per target (CloudWatch, agent) · alerts (email, Slack) · project-aware chatbot (tools: logs/metrics/knowledge, read-only) · investigate-and-fix producing approval plans (envelopes) · Paymob subscriptions + webhooks + invoices + AI metering/allowance · preview environments E3 · GitHub Action with OIDC · right-sizing advisor v1 · Day-2 and billing detailed designs written first · launch prep: docs, pricing page, onboarding emails, status page.

Admin (`27`): A3 billing pages and price versions · A4 support view, API tokens, budgets. A5 (agency clients, catalog publishing) follows in batch 4.

## Batch 4: scale and reach

GitLab (E4) · host H3–H4 (replicas, local autoscaler, fleet, elastic hosts) · MCP server (read/compute/propose) · per-tenant fairness and quotas (T2) · external pen test · AWS Partner Network application (unlocks CODA) · Arabic/RTL UI.

Done in code, except elastic hosts and catalogue publishing; the pen test and the partner application need the owner: [report](batch-reports/batch-4.md).

## Critical path and risks

| Risk | Mitigation |
|---|---|
| Docker generator quality decides everything after it | bench early in batch 1, fix by failure category, repair loop rules |
| Company registration / Paymob onboarding slower than code | start now, in parallel (owner) |
| Human-only items block a gate | prepare everything, report, continue with independent work |
| AWS test costs | `cloudpilot-sandbox` budget + tags, destroy after tests, nightly sandbox only when needed |
| LLM cost per analysis | metering, caching, cheaper model for extraction, deterministic-first |
| Security incident before launch | threat model in batch 2, pen test before scale, least-privilege roles, no stored AWS credentials |

## Definition of "platform ready" (v1.0)

A paying customer can: sign up → connect GitHub and AWS (or a VPS) with no keys → get an analysis with evidence and questions → choose an alternative with cost → get a generated Dockerfile and plan → approve → deploy with HTTPS, secrets and autoscaling to dev/staging/prod → promote and roll back → see logs, metrics, alerts and ask the chatbot → receive fix proposals as plans → pay monthly in EGP. Everything audited, nothing executed without approval or an approved envelope.
