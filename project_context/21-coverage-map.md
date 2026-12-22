# Coverage map: full architecture and process, UI to the end (Dec 22, 2026)

Status words: **Built** = code on `dev`, tested (deployed live once, environment destroyed Dec 10) · **Partial** = code exists but limited · **Designed** = design doc only, no code · **Missing** = not designed yet.
Design references: skill files `05`, `06`, `10`–`15` and repo `project_context/14`–`20`.

## User journey

| # | Stage | Built | Partial | Designed (no code) | Missing |
|---|---|---|---|---|---|
| 0 | Public site, signup | GitHub sign-in, landing page | SEO basics | SSR marketing site, Metadata/sitemap/OG/JSON-LD, ar/en (`12`) | Content (docs, pricing page copy, comparison pages), onboarding emails, terms/privacy |
| 1 | Connect | Teams, projects, connect GitHub repo, push webhook (records only) | | Greenfield path: requirements only (`14`) | Bitbucket, monorepo service picker UI (GitLab designed in `17`) |
| 2 | Understand | Deterministic-first analysis, evidence, BLOCKED questions, GroundingGate | Detection gaps (Neon/Drizzle, duplicate RDS) | Workbench tabs, status chips, question cards (`12`), requirements/constraints with provenance (`14`), scan-then-pick services | |
| 3 | Design | Architecture versions + edit, recommender (compute options), cost from plan | Single archetype `container-postgres`; 1 of 8 repos deployable | Composable blocks + catalog + manifests (`06`, `15`), alternatives with scores, unified rule registry, cross-provider reviewer (`14`), architecture canvas | |
| 4 | Build | | `generate_hardened_dockerfile` stub (not wired) | Docker generator: providers, BuildPlan, resolver (endoflife.date, digests, DHI), validation L1–L6, repair loop, MCP (`13`); CodeBuild path (`11` WS3); eject bundle (`14`) | |
| 5 | Approve | Plan hash approval, 7 policy checks, plan cost | | Envelope approvals for agent autonomy (`05`), approval UI with "why disabled" | |
| 6a | Deploy to AWS | Onboarding role (CFN, External ID, boundary), OpenTofu runner behind egress proxy, health check, promote, rollback, destroy | HTTP only, no secrets, no build | HTTPS via CloudFront/ACM, Secrets Manager, modular stacks (`11` WS4–WS6), deploy timeline + live logs (SSE); environments, releases (build once, promote), CD pipeline with CI gate, redeploy modes, preview envs, GitHub Deployments feedback, OIDC from CI (`17`) | — (multi-env, releases, CD pipeline, previews, auto-deploy, GitLab now designed in `17`) |
| 6b | Deploy to own server | | | Host agent H0–H5, typed steps + shell envelope, sealed secrets, Compose + Caddy blocks (`05`) | Windows Server |
| 7 | Operate (day-2) | | `vector_rag` (guardrails only) | High level only: chatbot, investigate-and-fix as plans, alerts, cost tips; tenant knowledge + operational memory (`15`) | **Detailed design**: log/metric pipeline per target, alert channels (email/Slack/WhatsApp), chatbot architecture and tools, incident flow, cost-saving engine |
| 8 | Billing | Seed plans (FREE, STANDARD $29) | | Pricing hypothesis (project doc), AI metering + allowance (`14`) | Paymob integration design (subscriptions, webhooks, invoices, EGP tax), usage → invoice |
| 9 | Admin | Team roles OWNER/ADMIN/MEMBER (rank check), hash-chained audit log, plans and subscriptions tables | Only `max_projects` limit enforced; no settings or audit UI | Customer Admin + Ops Console, permission sets, support view (`27`) | — |

## Platform layers

| Layer | Built | Designed | Missing |
|---|---|---|---|
| Frontend | Next.js 16, 16 routes, shadcn, 53 tests, Playwright + axe | TanStack Query/Table, openapi types, cmdk, themes, CWV budgets (`12`) | — |
| API/backend | FastAPI modular monolith, Postgres queue, 217 tests (90.8%) | Tool registry + envelope (`15`), SSE | API rate limiting, public API keys |
| AI | `cloudpilot_ai` LangGraph, LLM gateway (Claude first), per-job token cap, 263 tests | Reviewer, metering, prompt caching, Jocks (`10`) | Verify Anthropic params (temperature/tool_choice) — WS0 |
| Knowledge/RAG | Chroma + BM25 hybrid, ~26 in-code policy docs | pgvector store, ingestion pipeline, scopes, evals (`15`) | — |
| IaC | One hand-written OpenTofu stack; legacy tf/cfn generators | Block catalog T1–T3, one IR → OpenTofu / Compose (`15`) | — |
| Agent tools | `tofu.py` fixed-argv runner | Typed tools, risk tiers, `shell.run` scopes, CLI, MCP (`15`) | — |
| Security | Untrusted-repo rules, egress proxy, plan hash, External ID | Sealed secrets, signed host plans, deny list, transcripts (`05`) | Formal threat model doc, pen test, data retention policy, Egyptian data-protection compliance, DPA for customers |
| CloudPilot's own ops | 9 CI workflows (Security + Deploy failing) | | Production hosting of CloudPilot (destroyed Dec 10), OIDC role, observability (OTel, SLOs, dashboards), backups/DR of the platform, on-call/support process |

## Totals (by stage, 0–8)

Built end to end for one shape: stages 1, 2, 5, 6a (container-postgres only). Designed but not built: 3 (blocks), 4, 6b, parts of 2/5/6a. Still needs a detailed design: 7 (day-2) and 8 (billing), plus CloudPilot's own production operations and the security/compliance program.
