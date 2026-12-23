# Coverage map: what exists, from the first page to the last

> End of batch 1. **Built** = code with tests on `feat/fix-gaps`. **Partial** = works with a stated limit. **Designed** = a document, no code. **Missing** = no design.

## User journey

| # | Stage | Built | Partial | Designed | Missing |
|---|---|---|---|---|---|
| 0 | Public site | Landing page that names only what works, guide with search, link previews, sitemap | Terms and privacy policy as drafts | Arabic, comparison pages ([18](18-uiux-frontend-guide.md)) | Price page |
| 1 | Connect | Teams, projects, a repository by URL, webhook, AWS account by CloudFormation with automatic checking, a server by one command | One-click AWS connection needs the template published | GitLab ([22](22-environments-and-cd-pipelines.md)) | Bitbucket |
| 2 | Understand | Analysis with evidence, questions with choices, several services, public submodules, warnings for LFS and committed secrets | | Requirements without a repository | |
| 3 | Design | A site, several services, workers, PostgreSQL or MySQL, a cache; priced, editable, with the reason for each part and scored options | Other parts are drawn and priced, not deployed | Buckets, queues, schedules ([20](20-scale-rag-iac-tools.md)) | |
| 4 | Build | Dockerfile generator with a bench, CodeBuild in the customer's account or on their server, images from elsewhere, cancelling | No build cache between accounts | Repair by a model, Bun, PHP, .NET, Rust ([19](19-docker-generator-design.md)) | |
| 5 | Approve | Plan hash, policy checks, monthly cost, resource list, export, approval in advance within limits, two people | | Envelopes for agents ([14](14-onprem-host-agent.md)) | |
| 6a | Deploy to AWS | Environments, variables and secrets, HTTPS, domains, private access, migrations, releases that undo themselves, promote, rollback, on push after CI, destroy with proof | Not yet run on a real account since the rewrite | Pipelines, previews, OIDC from CI ([22](22-environments-and-cd-pipelines.md)) | |
| 6b | Deploy to own server | Agent, signed orders, releases next to each other, HTTPS, database, cache, backups and restore ([14](14-onprem-host-agent.md)) | Not yet installed on a real VPS | Several servers ([26](26-host-scaling-and-ha.md)) | Windows Server |
| 7 | Operate | | Logs of a failed release | Scaling advice ([25](25-scaling-platform-and-apps.md)) | Log and metric views, alerts, chat, incidents |
| 8 | Billing | Counting the use of models | Plans and subscriptions tables, limits | Price model ([30](30-pricing-model.md)) | Paymob, invoices |
| 9 | Administration | Roles, exceptions, invitations, tokens, audit view, command line; operations console for staff ([31](31-admin-consoles.md)) | | Support view, budgets | |

## Platform

| Layer | Built | Designed | Missing |
|---|---|---|---|
| Frontend | Next.js 16, types from the API, unit, accessibility and end-to-end tests, security headers, usable on a phone | Tables with filters, command menu | Script policy with nonces on the customers' site |
| API | Modular monolith, queue in PostgreSQL, rate limits, generated reference, tokens | Live events | |
| AI | Rules first, Claude first among providers, budgets, metering, six read-only tools, knowledge store | Reviewer, prompt caching ([20](20-scale-rag-iac-tools.md)) | An embedding model |
| Infrastructure code | One stack with optional parts, tested with `tofu test`; Compose for servers by fixed rules | Catalogue of blocks | |
| Security | Untrusted repositories, split identities, boundary, approval by hash, sealed secrets, signed orders, threat model ([32](32-threat-model.md)) | Row-level security, a key in KMS | Outside review, penetration test, licences for personal data |
| Own operations | One host with Compose; Fargate as code with dashboards, alarms and approved releases ([ADR-060](12-decisions-adr.md)) | | A first run, a practised restore, on-call, status page |
