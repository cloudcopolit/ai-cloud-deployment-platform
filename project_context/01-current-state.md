# 01 · Current State

> What the code does at the end of batch 4 (branch `feat/batch-4`). When this page and the code disagree, the code is right: fix this page in the same change.
> Lists that change with every commit are generated: [endpoints](generated/api-endpoints.md), [tables](generated/database-schema.md). Coverage of the whole product: [21](21-coverage-map.md).

## 1. The parts

| Part | What it is |
|---|---|
| `backend/app/modules` | HTTP routes and their services: auth, teams, projects, repositories, analysis, architectures, environments, aws_accounts, servers, agent, delivery, deployments, observe, alerts, assistant, previews, hours, pipelines, advice, billing, support, status, overview, audit, tokens, guide, webhooks, code (accounts at GitLab), mcp, apps, clients |
| `backend/app/jobs` | The worker: analyses, following branches, fetching source, checking finished deployments, vectors, housekeeping, numbers about itself. Internet, no AWS identity |
| `backend/app/deploy` | The deploy runner: builds, plans, policy, apply, releases, destroy, and orders for servers. An AWS role per job, no internet beyond AWS |
| `backend/app/servers` | Plans, rules, sealed secrets and signed orders for customers' own servers |
| `backend/app/ops`, `frontend/ops` | The operations console for staff: a process, an application and a database role of its own |
| `backend/app/knowledge` | The guide for customers, and searching it |
| `ai/src/cloudpilot_ai` | Analysis, architecture, prices, reasons of a design, Dockerfile generator, model gateway, tool registry. No database, no HTTP routes |
| `go/` | Two programs for other people's machines: the `cloudpilot` command and the agent of a server |
| `infrastructure/opentofu` | The stack `web-app` for customers and its modules |
| `frontend/` | Next.js application: public pages, guide, dashboard, projects, servers, teams, account |
| repository `cloudpilot-infrastructure` | Where CloudPilot itself runs: one virtual machine now, Fargate for later. Not part of this repository ([ADR-089](12-decisions-adr.md)) |

## 2. What works, and how it was proven

| Capability | State | Evidence |
|---|---|---|
| Sign-in, teams, six roles with exceptions, restricted environments, two people, invitations, tokens, audit log | Works | API tests, end-to-end tests |
| Analysis with evidence, questions and answers | Works | Golden files, regression tests |
| Design: a site, several services, workers, PostgreSQL or MySQL, a cache; prices; what asked for each part; options compared with scores | Works | AI tests; run over 35 public repositories |
| Dockerfile generation (Python, Node, Java, Go, Ruby, static) | Works | Bench that builds and starts the images on GitHub Actions |
| Environments, sizes, variables, secrets, domains | Works | API tests on an in-memory AWS that enforces the real IAM policies |
| Build, plan, policy, approval, apply, release, rollout, promote, rollback, destroy on AWS | Works against the in-memory AWS; the stack passes `tofu test` | **Not yet run on a real AWS account** since the rewrite |
| Delivery on push: rules, waiting for CI, approval in advance, going back, GitHub deployment states | Works | API tests against a fake GitHub |
| GitLab: sign-in, connecting a project with a member's account, pushes, checks, merge requests, deployments on their page, GitLab CI without a key | Works against a stand-in | API and browser tests. **Never tried against the real GitLab** |
| Customers' own servers: join, facts, plan, signed orders, releases, HTTPS, database, backups, restore | Works | Go tests with real Docker, a browser journey with a real agent, both on GitHub Actions. **Not yet installed on a real VPS with systemd** |
| `cloudpilot` command | Works | Go tests against an outline of the API |
| Operations console | Works | API tests under its own database role, browser tests |
| Guide with search | Works by words; by meaning with an embedding model, which is not chosen yet | 45 questions with known answers |
| CloudPilot on one virtual machine, and on Fargate for later: both in `cloudpilot-infrastructure` | See there | |
| One application on up to five servers, joined by the agent's bridge; copies that follow the load | Works | Go tests with two Docker daemons and with the race detector, API tests. **Never tried between two real servers** |
| Logs and metrics read where they are; alerts by e-mail, Slack and signed webhooks | Works against stand-ins | API tests; a browser journey with a real agent for servers. **Never seen with real alarms of AWS, Slack or a mail server** |
| Assistant: questions about an application, suggestions that become plans | Works with a scripted model | API and browser tests. **The quality of its answers with a real model is unknown** |
| Copies for pull requests, pipelines without a stored key, working hours | Works against stand-ins | API tests, `tofu test` |
| Billing: versions of prices, use noted every day, invoices, Paymob, refunds, limits; detaching, the end of a team | Works; **off by default** (`BILLING_ENABLED`) | API tests with a clock that is moved, a paid invoice in a browser through a stand-in. **Never tried with Paymob or Cost Explorer** |
| Seals of the activity logs, support with an owner's consent, status page, public prices, advice about sizes | Works | API and browser tests. The bucket of the seals was never made |
| MCP server: assistants of other makers look and suggest plans, with sign-in by OAuth | Works; **off by default** for each team | API tests, the official clients in TypeScript (browser suite) and Python. Not yet tried from Claude or Cursor on a public address |
| Arabic, right to left: public pages, status, sign-in, invitations, nine pages of the guide | Works | Unit tests of the texts and addresses, a browser walk that looks for English left over, accessibility. Not yet read by a second person who speaks Arabic |
| Clients of an agency: projects, places and people kept apart, a report for each month in English or Arabic, a handover sheet | Works | API tests, among them a walk through every route with the ids of another client; a browser walk |
| Closing an account, retention, threat model, drafts of terms and privacy policy | Works; the texts wait for a lawyer | API tests, browser tests |

## 3. Not built

Bitbucket · a second copy of the database on another server · servers that come and go with the load · schedules, queues and buckets for customers' applications · the signed-in product in Arabic · stored cards · taxes on invoices · a status page outside of our own platform · scaling a database by replicas · moving a project to another team · SSO and SCIM. The order is in [27](27-implementation-roadmap-2027.md), the whole list in [21](21-coverage-map.md).

## 4. Known problems

| Problem | Effect | Plan |
|---|---|---|
| `orjson` 3.13.0 has four published advisories and no fixed release. It arrives with LangGraph; our code reaches neither | The dependency audit fails | The owner decides: a reviewed exception until a fix, or removing LangGraph (ADR-014) |
| Semgrep wants every key in KMS to renew itself. AWS offers that only for keys that encrypt; the two that sign are changed by naming the next one (ADR-079) | The static analysis fails with this one finding | The owner allows the exception, one comment in `bootstrap/keys.tf` |
| Seven false positives of the secret scanner in the history of the branch (test values) | The scan of commits fails; the scan of the files passes | The owner allows an exception for those three commits |
| Five VPCs per region by default, one per environment | The sixth environment in a region needs a larger quota | CloudPilot checks the quota before the plan and says so |
| The onboarding template needs a public HTTPS address to offer one-click connection | Without `ONBOARDING_TEMPLATE_URL` the customer runs one command | A bucket in CloudPilot's account |
| Git LFS files are not part of a build | A warning names them | Building in the customer's CI is the way around |
| What is left of the threat model | See [32](32-threat-model.md), section 6 | A restore, a passkey for approvals, a test by outsiders |
