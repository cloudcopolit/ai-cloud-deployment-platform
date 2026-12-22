# Coverage map: what exists, from the first page to the last

> End of batch 1. **Built** = code with tests on `feat/fix-gaps`. **Partial** = works with a stated limit. **Designed** = a document, no code. **Missing** = no design.

## User journey

| # | Stage | Built | Partial | Designed | Missing |
|---|---|---|---|---|---|
| 0 | Public site | Landing page that names only what works, link previews, sitemap | | Arabic, documentation, comparison pages ([18](18-uiux-frontend-guide.md)) | Terms, privacy |
| 1 | Connect | Teams, projects, a repository by URL, webhook, AWS account by CloudFormation with automatic checking | One-click connection needs the template published | GitLab ([22](22-environments-and-cd-pipelines.md)), CLI login ([24](24-one-click-integrations.md)) | Bitbucket |
| 2 | Understand | Analysis with evidence, questions with choices, warnings for submodules, LFS and committed secrets | Several services are found, one can be deployed | Requirements without a repository | |
| 3 | Design | One service, optional PostgreSQL or MySQL, priced, editable | Everything else is drawn and priced, not deployed | Workers, caches, buckets, static sites ([20](20-scale-rag-iac-tools.md)) | |
| 4 | Build | Dockerfile generator with a bench, CodeBuild in the customer's account, images from elsewhere | No build cache between accounts; a running build cannot be cancelled | Repair by a model, Bun, PHP, .NET, Rust ([19](19-docker-generator-design.md)) | |
| 5 | Approve | Plan hash, policy checks, monthly cost, resource list, export | | Envelopes for agents ([14](14-onprem-host-agent.md)) | |
| 6a | Deploy to AWS | Environments, variables and secrets, HTTPS, custom domains, private access, migrations, rolling release that undoes itself, promote, rollback, destroy with proof | Not yet run on a real account since the rewrite | Pipelines, deployment on push, previews, OIDC from CI ([22](22-environments-and-cd-pipelines.md)) | |
| 6b | Deploy to own server | | | Host agent ([14](14-onprem-host-agent.md), [26](26-host-scaling-and-ha.md)) | Windows Server |
| 7 | Operate | | Logs of a failed release | Scaling rules ([25](25-scaling-platform-and-apps.md)) | Log and metric views, alerts, chat, incidents |
| 8 | Billing | | Plans and subscriptions tables, project limit | Price model ([30](30-pricing-model.md)) | Paymob, invoices |
| 9 | Administration | Team roles, audit log | Audit of a deployment through the API only | Admin and operations consoles ([31](31-admin-consoles.md)) | |

## Platform

| Layer | Built | Designed | Missing |
|---|---|---|---|
| Frontend | Next.js 16, types from the API, unit, accessibility and end-to-end tests, security headers | Tables with filters, command menu | Script policy with nonces |
| API | Modular monolith, queue in PostgreSQL, rate limits, generated reference | Live events, tokens for a public API | |
| AI | Rules first, Claude first among providers, budgets, six read-only tools | Reviewer, metering, prompt caching ([20](20-scale-rag-iac-tools.md)) | |
| Infrastructure code | One stack of four modules, tested with `tofu test` | Catalogue of blocks, output for Compose | |
| Security | Untrusted repositories, split identities, boundary, approval by hash, secrets kept out of our database | Signed plans for hosts | Outside review, penetration test, data-protection documents |
| Own operations | Compose behind Caddy, OIDC deployment | Monitoring, backups, more hosts | On-call, status page |
