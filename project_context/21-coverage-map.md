# Coverage map: what exists, from the first page to the last

> End of batch 4. **Built** = code with tests on `feat/batch-4`. **Partial** = works with a stated limit. **Designed** = a document, no code. **Missing** = no design.

## User journey

| # | Stage | Built | Partial | Designed | Missing |
|---|---|---|---|---|---|
| 0 | Public site | Landing page that names only what works, guide with search, prices with a calculator, status page, link previews, sitemap; all of it and sign-in in Arabic too ([ADR-086](12-decisions-adr.md)) | Terms and privacy policy as drafts; nine of 18 guide pages in Arabic | Comparison pages; the signed-in product in Arabic ([18](18-uiux-frontend-guide.md)) | |
| 1 | Connect | Teams, projects, a repository by address at GitHub or GitLab ([ADR-083](12-decisions-adr.md)), webhooks, AWS account by CloudFormation with automatic checking, a server by one command | One-click AWS connection needs the template published; GitLab not yet tried against the real one | | Bitbucket |
| 2 | Understand | Analysis with evidence, questions with choices, several services, public submodules, warnings for LFS and committed secrets | | Requirements without a repository | |
| 3 | Design | A site, several services, workers, PostgreSQL or MySQL, a cache; priced, editable, with the reason for each part and scored options | Other parts are drawn and priced, not deployed | Buckets, queues, schedules ([20](20-scale-rag-iac-tools.md)) | |
| 4 | Build | Dockerfile generator with a bench, CodeBuild in the customer's account or on their server, images from elsewhere, cancelling | No build cache between accounts | Repair by a model, Bun, PHP, .NET, Rust ([19](19-docker-generator-design.md)) | |
| 5 | Approve | Plan hash, policy checks, monthly cost, resource list, export, approval in advance within limits, two people | | Envelopes for agents ([14](14-onprem-host-agent.md)) | |
| 6a | Deploy to AWS | Environments, variables and secrets, HTTPS, domains, private access, migrations, releases that undo themselves, promote, rollback, on push after CI, copies for pull requests, deploying from GitHub Actions or GitLab CI without a key, working hours, destroy with proof | Not yet run on a real account since the rewrite | Stages that follow each other, freeze windows ([22](22-environments-and-cd-pipelines.md)) | |
| 6b | Deploy to own server | Agent, signed orders, releases next to each other, HTTPS, database, cache, backups and restore ([14](14-onprem-host-agent.md)), copies that follow the load, up to five servers for one application ([ADR-084](12-decisions-adr.md)) | Not yet installed on a real VPS | A second copy of the database, servers that come and go ([26](26-host-scaling-and-ha.md)) | Windows Server |
| 7 | Operate | Overview of what waits and what is wrong, logs and metrics from where the application runs, alerts, a check from outside, messages by e-mail, Slack and webhook, an assistant that answers from all of it and suggests plans, advice about sizes from a week of numbers | Alarms of AWS not yet seen from a real account; the assistant not yet tried with a real model; the advice only with made-up numbers | | Incidents |
| 8 | Billing | Prices with versions, days of use, invoices, credit, Paymob's page, bank transfers, refunds by two people, budgets, real costs from AWS, detaching, the end of a team | Not yet tried with Paymob or a real Cost Explorer; off until the company exists | | Electronic invoices, stored cards |
| 9 | Administration | Roles, exceptions, invitations, tokens, audit view, command line; apps of others over MCP that look and suggest ([ADR-078](12-decisions-adr.md)); operations console for staff, support that looks with an owner's consent, announcements ([31](31-admin-consoles.md)); clients of an agency kept apart, with a monthly report and a handover sheet ([ADR-088](12-decisions-adr.md)); turns between teams | | | SSO and SCIM for large customers, moving a project to another team, a list of designs that agencies share |

## Platform

| Layer | Built | Designed | Missing |
|---|---|---|---|
| Frontend | Next.js 16, types from the API, unit, accessibility and end-to-end tests, one set of components for both applications ([34](34-frontend-design.md)), "Go to" by keyboard, sessions that keep work, only scripts with a nonce, usable on a phone, two languages without a library ([ADR-086](12-decisions-adr.md)) | The signed-in product in Arabic | |
| API | Modular monolith, queue in PostgreSQL, rate limits, generated reference, tokens | Live events | |
| AI | Rules first, Claude first among providers, budgets, metering, six read-only tools, knowledge store | Reviewer, prompt caching ([20](20-scale-rag-iac-tools.md)) | An embedding model |
| Infrastructure code | One stack with optional parts, tested with `tofu test`; Compose for servers by fixed rules | Catalogue of blocks | |
| Security | Untrusted repositories, split identities, boundary, approval by hash, sealed secrets, signed orders, sealed activity logs, a second lock between teams in the database, keys in KMS that can be changed, signed releases of the agent, a second factor as an option, one client of a team kept from the other, threat model ([32](32-threat-model.md)) | Passkeys for approvals | Outside review, penetration test, licences for personal data |
| Own operations | One host with Compose; Fargate as code with dashboards, alarms and approved releases ([ADR-060](12-decisions-adr.md)) | A status page that does not live on our platform | A first run, a practised restore, on-call |
