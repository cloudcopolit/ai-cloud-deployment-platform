# Implementation roadmap to a sellable platform (v0.1, Dec 22, 2026)

Assumption: 6 people at about 20 h/week each, with Claude assistance; all gap work on `feat/fix-gaps` (short branches merged into it), one PR to `dev` per batch. Dates are targets; re-plan at the end of each batch with measured velocity.

## Milestones

| Date (target) | Milestone | Who can use it | Exit criteria |
|---|---|---|---|
| end Feb 2027 | **Private alpha** | team + 3–5 friendly users, their own AWS | ≥6/8 real repos build and run with a generated Dockerfile; ≥5/8 pass the deploy guard; one-click AWS connect; HTTPS; secrets; autoscaling presets; one real E2E deploy then destroy |
| end Apr 2027 | **Closed beta** | 10–20 teams (AWS and VPS) | environments + releases + CD (manual + auto with CI gate); host agent single server with DB + backups; CloudPilot itself hosted on AWS (T1) with monitoring; ToS/privacy published |
| end Jun 2027 | **v1.0 paid launch** (also graduation demo) | public, Egypt first | Day-2 (logs, metrics, alerts, chatbot, investigate-and-fix as plans); Paymob billing with plans and AI metering; preview environments; GitHub Action with OIDC; security checklist passed |
| Sep 2027 | **v1.1** | wider market | GitLab; host replicas/fleet; MCP server; pen test; T2 hardening; AWS Partner application |
| Q4 2027+ | Enterprise | banks/government | K3s cluster mode, self-hosted control plane, CODA, Jocks research |


## Execution model (owner clarification, Dec 22, 17:20): Claude implements

Claude writes the code for all batches on `feat/fix-gaps` (commits pushed as it goes, one PR to `dev` per batch with the full pipeline). The team reviews, tests, decides and handles what only humans can do. Estimated pace with Claude implementing (working sessions, not calendar promises; quality gates decide, not dates):

| Batch | Claude working time (estimate) | Gate before next |
|---|---|---|
| Phase 0 + Batch 1 | ~1–2 weeks | tests green, dockerfile-bench ≥6/8, deploy guard ≥5/8, one real E2E on the owner's sandbox account (owner approves cost) |
| Batch 2 | ~2 weeks | CD + host agent on a real VPS (owner provides a test VPS) |
| Batch 3 | ~2 weeks | Day-2 + billing in Paymob test mode (needs a Paymob merchant/test account) |
| Batch 4 | ~2 weeks | GitLab, fleet, MCP |

Possible result: feature-complete v1.0 in about 2 months of sessions (around Feb–Mar 2027), launch date then set by the human-only items below.

Needs humans (cannot be done by Claude): approvals for AWS spend, merges to `dev`, rotating/adding keys in GitHub Secrets, company registration + Paymob merchant onboarding, domain + email, a test VPS, real user testing, external pen test, AWS Partner application, legal texts review.
Claude's limits: no Docker daemon in its sandbox (container builds run in GitHub Actions/CodeBuild), work happens in sessions (the plugin keeps continuity), never stores secrets, never deploys or merges without approval.

## Phase 0: kickoff (Dec 22 – Jan 4)

Update batch 1 plan with today's designs; WS0 (Next.js ≥16.4.5, orjson, self-hosted font, Deploy workflow skips cleanly, Anthropic params check, `/projects` N+1); `cloudpilot-sandbox` budget; team onboarding on the plugin; assign workstreams. **Start company registration now** (commercial register, tax card, bank account): Paymob onboarding depends on it and is on the critical path for v1.0.

## Batch 1: build and deploy core (Jan 5 – Feb 28, ~8 weeks)

WS1 Docker generator G1 + determinism kit · WS2 dockerfile-bench (8 repos) · WS3 CodeBuild + one-click AWS connect (quick-create callback, Connections page) · WS4 block catalog T1 (none/postgres/mysql, autoscaling, presets, RDS storage autoscaling, Multi-AZ prod) + readiness checks · WS5 HTTPS (CloudFront/ACM) · WS6 secrets (Secrets Manager per env, apply = restart) · WS7 blockers as choices (question cards) · WS8 UI foundation (TanStack Query, generated API types, chips, Files tab, deploy timeline, SEO basics) · tool registry v1 · k6 baseline. Weeks 1–2 foundations, 3–6 build, 7 bench + fixes, 8 E2E + PR to `dev`.

## Batch 2: environments and servers (Mar 1 – Apr 30, ~8 weeks)

Environments + releases + CD E1–E2 (manual and auto deploy, wait-for-CI, verify + rollback, GitHub Deployments statuses) · host agent H0–H2 (register, facts, single app, DB, backups, sealed secrets) · `cloudpilot` CLI (deploy/promote/rollback/connect) · pgvector knowledge store + ingestion · requirements/constraints with provenance + alternatives with scores · architecture canvas (lazy) · platform T1 on AWS (Fargate API, worker pools, ephemeral tofu tasks, RDS Multi-AZ, RDS Proxy) + observability (OTel, dashboards, SLO alerts) · threat model, ToS, privacy policy.

## Batch 3: day-2 and billing (May 1 – Jun 30, ~8 weeks)

Logs/metrics pipeline per target (CloudWatch, agent) · alerts (email, Slack) · project-aware chatbot (tools: logs/metrics/knowledge, read-only) · investigate-and-fix producing approval plans (envelopes) · Paymob subscriptions + webhooks + invoices + AI metering/allowance · preview environments E3 · GitHub Action with OIDC · right-sizing advisor v1 · Day-2 and billing detailed designs written in the first week · launch prep: docs, pricing page, onboarding emails, status page.

## Batch 4: scale and reach (Jul – Sep)

GitLab (E4) · host H3–H4 (replicas, local autoscaler, fleet, elastic hosts) · MCP server (read/compute/propose) · per-tenant fairness and quotas (T2) · external pen test · AWS Partner Network application (unlocks CODA) · Arabic/RTL UI.

## Critical path and risks

| Risk | Mitigation |
|---|---|
| Docker generator quality decides everything after it | bench from week 2, fix by failure category, repair loop rules |
| Company registration / Paymob onboarding slower than code | start in Phase 0, in parallel |
| Team capacity (exams, university deadlines) | re-plan each batch; cut scope, not quality; keep alpha date fixed |
| AWS test costs | `cloudpilot-sandbox` budget + tags, destroy after tests, nightly sandbox only when needed |
| LLM cost per analysis | metering, caching, cheaper model for extraction, deterministic-first |
| Security incident before launch | threat model in batch 2, pen test before scale, least-privilege roles, no stored AWS credentials |

## Definition of "platform ready" (v1.0)

A paying customer can: sign up → connect GitHub and AWS (or a VPS) with no keys → get an analysis with evidence and questions → choose an alternative with cost → get a generated Dockerfile and plan → approve → deploy with HTTPS, secrets and autoscaling to dev/staging/prod → promote and roll back → see logs, metrics, alerts and ask the chatbot → receive fix proposals as plans → pay monthly in EGP. Everything audited, nothing executed without approval or an approved envelope.
