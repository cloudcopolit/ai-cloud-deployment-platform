# 01 · Current State

> What the code does at the end of batch 2 (branch `feat/batch-2`). When this page and the code disagree, the code is right: fix this page in the same change.
> Lists that change with every commit are generated: [endpoints](generated/api-endpoints.md), [tables](generated/database-schema.md). Coverage of the whole product: [21](21-coverage-map.md).

## 1. The parts

| Part | What it is |
|---|---|
| `backend/app/modules` | HTTP routes and their services: auth, teams, projects, repositories, analysis, architectures, environments, aws_accounts, servers, agent, delivery, deployments, tokens, guide, webhooks, llm |
| `backend/app/jobs` | The worker: analyses, following branches, fetching source, checking finished deployments, vectors, housekeeping, numbers about itself. Internet, no AWS identity |
| `backend/app/deploy` | The deploy runner: builds, plans, policy, apply, releases, destroy, and orders for servers. An AWS role per job, no internet beyond AWS |
| `backend/app/servers` | Plans, rules, sealed secrets and signed orders for customers' own servers |
| `backend/app/ops`, `frontend/ops` | The operations console for staff: a process, an application and a database role of its own |
| `backend/app/knowledge` | The guide for customers, and searching it |
| `ai/src/cloudpilot_ai` | Analysis, architecture, prices, reasons of a design, Dockerfile generator, model gateway, tool registry. No database, no HTTP routes |
| `go/` | Two programs for other people's machines: the `cloudpilot` command and the agent of a server |
| `infrastructure/opentofu` | The stack `web-app` for customers and its modules |
| `infrastructure/platform` | CloudPilot itself on AWS, as code |
| `frontend/` | Next.js application: public pages, guide, dashboard, projects, servers, teams, account |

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
| Customers' own servers: join, facts, plan, signed orders, releases, HTTPS, database, backups, restore | Works | Go tests with real Docker, a browser journey with a real agent, both on GitHub Actions. **Not yet installed on a real VPS with systemd** |
| `cloudpilot` command | Works | Go tests against an outline of the API |
| Operations console | Works | API tests under its own database role, browser tests |
| Guide with search | Works by words; by meaning with an embedding model, which is not chosen yet | 45 questions with known answers |
| CloudPilot on Fargate: network, services, scaling, alarms, releases | Written and tested offline | **Not applied** |
| Closing an account, retention, threat model, drafts of terms and privacy policy | Works; the texts wait for a lawyer | API tests, browser tests |

## 3. Not built

Logs, metrics and alerts of customers' applications · chat · repair proposed as a plan · preview environments · billing · schedules, queues, buckets · several servers for one environment · GitLab and Bitbucket · an Arabic interface.

## 4. Known problems

| Problem | Effect | Plan |
|---|---|---|
| `orjson` 3.13.0 has four published advisories and no fixed release. It arrives with LangGraph; our code reaches neither | The dependency audit fails | The owner decides: a reviewed exception until a fix, or removing LangGraph (ADR-014) |
| Seven false positives of the secret scanner in the history of the branch (test values) | The scan of commits fails; the scan of the files passes | The owner allows an exception for those three commits |
| Five VPCs per region by default, one per environment | The sixth environment in a region needs a larger quota | CloudPilot checks the quota before the plan and says so |
| The onboarding template needs a public HTTPS address to offer one-click connection | Without `ONBOARDING_TEMPLATE_URL` the customer runs one command | A bucket in CloudPilot's account |
| Git LFS files are not part of a build | A warning names them | Building in the customer's CI is the way around |
| What is left of the threat model | See [32](32-threat-model.md), section 6 | Batches 3 and 4 |
