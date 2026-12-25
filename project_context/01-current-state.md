# 01 · Current State

> What the code does after batch 4 and two runs on a real AWS account ([small applications](batch-reports/real-aws-1.md), [large ones](batch-reports/real-aws-2.md)), with the [new interface](batch-reports/ui-upgrade.md). When this page and the code disagree, the code is right: fix this page in the same change.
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
| Design: a site, several services, workers, PostgreSQL or MySQL, a cache; prices; what asked for each part; options compared with scores | Works | AI tests; run over 50 public repositories |
| Large applications: up to sixty containers from Compose or Kubernetes manifests, private names, several databases, buckets, folders, brokers in containers | Works | **Four on a real AWS account** ([report](batch-reports/real-aws-2.md)) |
| Terraform of each design and deployment, to read and download | Works with OpenTofu | CI plans it and the stack and compares every resource. **HashiCorp's Terraform was not tried** |
| Changes that make the code ready, as a patch or a pull request | The patch works; pull requests wait for the rights of our GitHub App | Tests of each rule and of the API |
| Dockerfile generation (Python, Node, Java, Go, Ruby, PHP, .NET, Rust, static) | Works | Bench that builds and starts the images on GitHub Actions |
| Environments, sizes, variables, secrets, domains | Works | API tests on an in-memory AWS that enforces the real IAM policies |
| Build, plan, policy, approval, apply, release, rollout, rollback, destroy on AWS | Works | **Ten public repositories on a real AWS account** ([report](batch-reports/real-aws-1.md)): nine work, one cannot by its own code. Promotion has only run against the in-memory AWS |
| Delivery on push: rules, waiting for CI, approval in advance, going back, GitHub deployment states | Works | API tests against a fake GitHub; **a real push to a private repository was live 99 seconds later** |
| GitLab: sign-in, connecting a project with a member's account, pushes, checks, merge requests, deployments on their page, GitLab CI without a key | Works against a stand-in | API and browser tests. **Never tried against the real GitLab** |
| Customers' own servers: join, facts, plan, signed orders, releases, HTTPS, database, backups, restore | Works | Go tests with real Docker, a browser journey with a real agent, both on GitHub Actions. **Not yet installed on a real VPS with systemd** |
| `cloudpilot` command | Works | Go tests against an outline of the API |
| Operations console | Works | API tests under its own database role, browser tests |
| Guide with search | Works by words; by meaning with an embedding model, which is not chosen yet | 45 questions with known answers |
| CloudPilot on one virtual machine, and on Fargate for later: both in `cloudpilot-infrastructure` | See there | |
| One application on up to five servers, joined by the agent's bridge; copies that follow the load | Works | Go tests with two Docker daemons and with the race detector, API tests. **Never tried between two real servers** |
| Logs and metrics read where they are; alerts by e-mail, Slack and signed webhooks | Works | Logs and metrics with real applications on AWS. **Alerts never seen with real alarms of AWS, Slack or a mail server** |
| Assistant: questions about an application, suggestions that become plans | Works | API and browser tests; four questions with Claude about real applications, and the answers fit what we had measured; one found the cause of a failure that every check had missed |
| Copies for pull requests, pipelines without a stored key, working hours | Works against stand-ins | API tests, `tofu test` |
| Billing: versions of prices, use noted every day, invoices, Paymob, refunds, limits; detaching, the end of a team | Works; **off by default** (`BILLING_ENABLED`) | API tests with a clock that is moved, a paid invoice in a browser through a stand-in. **Never tried with Paymob or Cost Explorer** |
| Seals of the activity logs, support with an owner's consent, status page, public prices, advice about sizes | Works | API and browser tests. The bucket of the seals was never made |
| MCP server: assistants of other makers look and suggest plans, with sign-in by OAuth | Works; **off by default** for each team | API tests, the official clients in TypeScript (browser suite) and Python. Not yet tried from Claude or Cursor on a public address |
| Arabic, right to left: public pages, status, sign-in, invitations, nine pages of the guide; signed in the overview and a deployment with its plan ([ADR-112](12-decisions-adr.md)) | Works | Unit tests of the texts and addresses, a browser walk that looks for English left over, accessibility. Not yet read by a second person who speaks Arabic |
| Drawing of a design and of a deployment while it goes on; costs by month; pages that look again by themselves | Works | Unit tests, browser tests, visits of every page in both themes at three widths. **The live drawing has only seen recorded and invented deployments, none on AWS yet** |
| Clients of an agency: projects, places and people kept apart, a report for each month in English or Arabic, a handover sheet | Works | API tests, among them a walk through every route with the ids of another client; a browser walk |
| Closing an account, retention, threat model, drafts of terms and privacy policy | Works; the texts wait for a lawyer | API tests, browser tests |

## 3. Not built

Bitbucket · a second copy of the database on another server · servers that come and go with the load · schedules and managed queues for customers' applications · the rest of the signed-in product in Arabic · stored cards · taxes on invoices · a status page outside of our own platform · scaling a database by replicas · moving a project to another team · SSO and SCIM. The order is in [27](27-implementation-roadmap-2027.md), the whole list in [21](21-coverage-map.md).

## 4. Known problems

| Problem | Effect | Plan |
|---|---|---|
| Five VPCs per region by default, one per environment, and one of them is AWS's own | The fifth environment in a region needs a larger quota | CloudPilot says so before the approval. Small development environments share a network ([ADR-092](12-decisions-adr.md)); large ones do not |
| A first deployment takes 17 minutes, and removing 13 to 15 | Thirteen of the 17 are AWS making a load balancer and CloudFront's way into the network | The second environment in a shared network does not wait for them ([ADR-092](12-decisions-adr.md)) |
| Green checks do not prove that a page has data | The first page is looked at as a browser does ([ADR-102](12-decisions-adr.md)); a page without its data is not noticed | A page with data that a person names |
| A program that needs what Fargate does not allow (privileges, another processor, more than 1,048,576 open files) | It does not start | The reason is quoted from its log |
| Names of Docker Compose (`db`, `redis`) in the code of an application | It starts and cannot reach its data; the page of the plan says so | A patch or a pull request with the change ([ADR-097](12-decisions-adr.md)) |
| The onboarding template needs a public HTTPS address to offer one-click connection | Without `ONBOARDING_TEMPLATE_URL` the customer runs one command | A bucket in CloudPilot's account |
| Git LFS files are not part of a build | A warning names them | Building in the customer's CI is the way around |
| What is left of the threat model | See [32](32-threat-model.md), section 6 | A restore, a passkey for approvals, a test by outsiders |
