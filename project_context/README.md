# CloudPilot — Project Context

> Single source of planning truth for the CloudPilot backend, database and AI orchestration layer.
> Written for **humans and AI coding assistants**: read this index, [`AGENTS.md`](AGENTS.md) and `01-current-state.md` before changing any code.

## What CloudPilot is (one paragraph)

CloudPilot connects to a GitHub repository, analyzes the application, proposes an AWS architecture with its price, and after a person approves the exact plan builds and runs it in the **customer's own AWS account** with OpenTofu. Every commit, architecture version, approval and deployment is recorded. It is built for small development teams and startups.

## Reading order

| # | File | Read it when you need… |
|---|---|---|
| – | [`AGENTS.md`](AGENTS.md) | **rules and workflow for AI coding assistants** (start here if you are one) |
| 00 | [`00-project-overview.md`](00-project-overview.md) | the vision, user journey, scope, glossary |
| 01 | [`01-current-state.md`](01-current-state.md) | **what actually exists today**, gaps, known issues, next steps |
| 02 | [`02-system-architecture.md`](02-system-architecture.md) | the big picture: components, boundaries, data flow, topology |
| 03 | [`03-backend-architecture.md`](03-backend-architecture.md) | backend layers, folder structure, module-by-module design, conventions |
| 04 | [`04-database-design.md`](04-database-design.md) | DB principles, domains, rules, migration plan, ERD gaps & proposals |
| 05 | [`05-api-specification.md`](05-api-specification.md) | implemented + planned REST endpoints |
| 06 | [`06-ai-orchestration.md`](06-ai-orchestration.md) | Orchestrator, Analysis Agent, Architecture Agent, Comm. Module, LangGraph |
| 07 | [`07-workflows-and-sequences.md`](07-workflows-and-sequences.md) | sequence & state diagrams for every major flow |
| 08 | [`08-security.md`](08-security.md) | auth, RBAC, AWS access model, untrusted-repo rules, threat list |
| 09 | [`09-devops-and-deployment.md`](09-devops-and-deployment.md) | local env, Docker, CI, environments, how CloudPilot itself ships |
| 10 | [`10-testing-strategy.md`](10-testing-strategy.md) | test pyramid, what exists, what to add per module |
| 11 | [`11-implementation-roadmap.md`](11-implementation-roadmap.md) | the first roadmap; replaced by 27 |
| 12 | [`12-decisions-adr.md`](12-decisions-adr.md) | architectural decisions: accepted vs proposed |
| 13 | [`13-open-questions-and-risks.md`](13-open-questions-and-risks.md) | what the team must still decide; risk register |
| 14 | [`14-onprem-host-agent.md`](14-onprem-host-agent.md) | the agent on a customer's own server (design) |
| 15, 19 | [`15`](15-dockerfile-and-composable-stacks.md), [`19`](19-docker-generator-design.md) | Dockerfile generator and stacks |
| 18 | [`18-uiux-frontend-guide.md`](18-uiux-frontend-guide.md) | interface rules |
| 20 | [`20-scale-rag-iac-tools.md`](20-scale-rag-iac-tools.md) | knowledge, blocks and tools for agents (design) |
| 21 | [`21-coverage-map.md`](21-coverage-map.md) | **what is built, partial, designed or missing** |
| 22, 23, 24 | [`22`](22-environments-and-cd-pipelines.md), [`23`](23-secrets-management.md), [`24`](24-one-click-integrations.md) | environments and pipelines, secrets, connections |
| 25, 26 | [`25`](25-scaling-platform-and-apps.md), [`26`](26-host-scaling-and-ha.md) | scaling the platform (T1 written as code), applications and hosts |
| 27, 28 | [`27`](27-implementation-roadmap-2027.md), [`28`](28-fast-delivery-engineering.md) | **the order of work and its gates**, how we work |
| 30, 31 | [`30`](30-pricing-model.md), [`31`](31-admin-consoles.md) | prices, admin consoles (A1 and A2 are built) |
| 32 | [`32-threat-model.md`](32-threat-model.md) | who could attack, what stops them, **what is left** |
| 34 | [`34-frontend-design.md`](34-frontend-design.md) | **proposed** design: direction, typefaces, libraries, component contracts, prototype |
| – | [`batch-reports/`](batch-reports/README.md) | what each batch changed and why |

Supporting material:

| Path | Contents |
|---|---|
| [`generated/api-endpoints.md`](generated/api-endpoints.md), [`generated/database-schema.md`](generated/database-schema.md) | **Written from the code**, checked in CI: every endpoint, every table |
| [`database/erd.md`](database/erd.md) | Mermaid ERD: overview + one diagram per domain (generated from the `.drawio`) |
| [`database/data-dictionary.md`](database/data-dictionary.md) | Original target design: tables and columns, including domains that are not built |
| [`database/schema-full.sql`](database/schema-full.sql) | Original draft of the whole target schema |
| [`diagrams/CloudPilot_ERD.drawio`](diagrams/CloudPilot_ERD.drawio) | Original editable ERD (open in draw.io) |
| [`contracts/ai-contracts.md`](contracts/ai-contracts.md) | AnalysisReport / ArchitecturePlan / error formats explained |
| [`contracts/ai_contracts.py`](contracts/ai_contracts.py) | The same contracts as Pydantic v2 code (draft) |

## Status legend (used everywhere)

| Mark | Meaning |
|---|---|
| ✅ **Implemented** | exists in the backend code today and is covered by tests where noted |
| 📋 **Planned** | stated in the backend README, the ERD or the AI brief, but not built |
| 💡 **Proposed** | a recommendation made while writing this folder; **not yet agreed by the team** |

Anything marked 💡 is a suggestion to review, not a decision. Decisions live in [`12-decisions-adr.md`](12-decisions-adr.md).

## Source-of-truth hierarchy (when documents disagree)

1. **The code and the Alembic migrations** — what is really deployed.
2. **The backend README** — team intent and conventions.
3. **The ERD** — target data model (already differs from the code in places; see `01-current-state.md` §5).
4. **The AI brief** — target AI workflow.
5. **This folder** — a synthesis. If it conflicts with 1–4, this folder is wrong; fix it.

## Keeping this folder alive

Update the matching file **in the same pull request** as the change:

| You changed… | Update |
|---|---|
| a model / migration | run `scripts/dev/api-types.sh`; `04-database-design.md` when a rule changes |
| an endpoint | run `scripts/dev/api-types.sh`; `05-api-specification.md` when a rule changes |
| an agent contract | `contracts/*`, `06-ai-orchestration.md` |
| an architectural choice | add an ADR in `12-decisions-adr.md` |
| what works | `01-current-state.md`, `21-coverage-map.md` |
