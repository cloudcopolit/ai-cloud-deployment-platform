# Batch 1 report: any web service, built and running in the customer's own account

Base `e92ad2e` → head: the commit that adds this file · Branch `feat/fix-gaps` · [Pull request 101](https://github.com/cloudcopolit/ai-cloud-deployment-platform/pull/101) · Written 2026-12-22

## 1. Summary

Before this batch CloudPilot could deploy one shape of application, from an image the customer had already built, over plain HTTP, and every deployment made a new database. Now it takes a repository, writes the Dockerfile when there is none, builds in the customer's account, and keeps one environment alive through many releases, with HTTPS, secrets, custom domains, migrations and rollback.

**Gates:** every check that runs without Docker and without AWS passes, except the dependency audit (one library, no fixed version exists; §6). **The gate "one real deployment, then destroy" is open**: it costs money in the owner's account and waits for an approval.

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| Repositories that can be deployed | 1 of 8 in the first test set | **21 of 35** without a question, **25 of 35** after one click on an answer (`dockerfile_bench.py plan`) | The product works for strangers' code, not only for our example |
| Dockerfile | A stub that was not connected | Six ecosystems; the image of **33 of 35** public repositories builds, starts and answers (workflow run 51146125697) | Most repositories have no Dockerfile |
| Where images are built | The customer's CI, or not at all | CodeBuild in the customer's account | Untrusted code never runs on our servers |
| Life of a deployment | A new network, load balancer and database each time | One environment, many releases (ADR-036) | The second release keeps its data and does not double the bill |
| Address | `http://` on a load balancer | `https://` from the first deployment; own domain by one DNS record | Sign-in cookies and browsers need HTTPS |
| Database | PostgreSQL always | None, PostgreSQL or MySQL | A static API no longer pays for a database |
| Secrets | Only the database password | Any variable; secret values only in the customer's Secrets Manager, pinned per release (ADR-038) | Real applications have keys |
| Release | Start new tasks and hope | Migrations once, rolling update, automatic return to the old version, promote, rollback | A bad release does not take the site down |
| Sizes | Fixed | Three starting sizes, each value adjustable and priced before saving | The customer decides what it costs |
| Policy tests | Hand-written plans | Real plans produced by OpenTofu, on an in-memory AWS that enforces the onboarding policies | A missing permission fails a test, not a customer |
| API types and reference pages | Written by hand, and wrong | Generated, checked in CI | The API page still promised a 503 that was gone |
| API under a crowd | One process fell from 100 to 23 requests/s at 40 visits/s and answered some after 30 s | 116 requests/s, no failures; the limit is now the processor | A standstill in production looks like an outage |
| Landing page | Advertised monitoring and self-healing | Names only what runs | Honest, and safer legally |

## 3. Current state

| | |
|---|---|
| Backend | 335 tests, 93.6% coverage, 153 files type-checked |
| AI | 415 tests, 2 skipped, 180 files type-checked |
| Frontend | 67 unit tests, 18 of 18 end-to-end tests on a local stack |
| Infrastructure | 6 of 6 `tofu test` runs |
| Load | 25 visits/s on one process: 95% of answers under 11 ms ([25](../25-scaling-platform-and-apps.md)) |
| Cost of test runs on AWS | $0: nothing was created |

| Gate from the roadmap | Result |
|---|---|
| At least 6 of 8 real repositories build and run | **PASS**, 33 of 35 |
| At least 5 of 8 pass the deployment check | **PASS**, 21 of 35 (60%) alone, 25 (71%) after an answer |
| HTTPS, secrets, sizes with scaling | **PASS** in tests |
| One-click AWS connection | **PARTIAL**: built, needs the template at a public address (an S3 bucket). Until then the customer runs one command |
| One real deployment, then destroy | **OPEN**: waits for the owner |
| Dependency audit | **FAIL**: `orjson`, see §6 |

## 4. Decisions

The full text of each is its ADR in [12](../12-decisions-adr.md). Here: strengths, weaknesses and how others do it. **[J]** marks a judgement.

### D1.1 The environment owns the infrastructure (ADR-036)
- **+** Data survives; a repeat deployment costs nothing extra; promotion becomes possible. **−** One network each, and AWS allows five per region by default.
- **Market:** the normal model: Flightcontrol, Render and Railway all have projects with environments [1][3].
- **Reversible:** costly once customers have data. **[J]** Neutral: expected, and its absence was a defect.

### D1.2 Builds in the customer's account with CodeBuild (ADR-040)
- **+** Untrusted code never meets our credentials; the customer pays only for minutes used; nothing for us to operate. **−** A cold first build, no shared cache, and a build that has started cannot be stopped yet.
- **Alternatives:** our own build machines; the customer's GitHub Actions; a builder we run in ECS.
- **Market:** Flightcontrol also builds in the customer's account [2]. Railway and Render build on their own machines.
- **Reversible:** easy, the build is one step behind one interface. **[J]** Differentiator against hosted platforms, equal to Flightcontrol.

### D1.3 Dockerfiles by rules, proven by running them (ADR-045)
- **+** The same input always gives the same file; the customer can read it and keep it; every change is measured on 35 repositories. **−** Six ecosystems, where Railway's builder has eleven [4].
- **Alternatives:** Railpack or Buildpacks; a model that writes the file.
- **Market:** Railway replaced Nixpacks with Railpack, which builds through BuildKit directly instead of giving the user a Dockerfile [5].
- **Reversible:** easy. **[J]** Differentiator: refusing with a reason, a published success rate, and a file the customer owns.

### D1.4 CloudFront and an internal load balancer (ADR-039)
- **+** HTTPS without a domain; no address in the network accepts the internet; free for small traffic. **−** The first deployment takes minutes longer; CloudFront's limits on request time and size apply.
- **Alternatives:** a public ALB with a mandatory domain; API Gateway; App Runner, which is closed to new customers since April 30, 2026 [6].
- **Market:** Flightcontrol offers CloudFront as well [1]; Render and Railway give a subdomain with HTTPS from their own edge.
- **Reversible:** costly, the address changes. **[J]** Differentiator in security, neutral in convenience.

### D1.5 Secrets only in the customer's account (ADR-038)
- **+** A breach of our database reveals names, never values; each release knows its version. **−** $0.40 a month for each environment; we cannot show a value back.
- **Alternatives:** encrypted in our database; SSM Parameter Store; synchronising `.env` files.
- **Reversible:** easy. **[J]** Differentiator for customers with an auditor.

### D1.6 Migrations first, then a rolling update that undoes itself (ADR-041)
- **+** A failed migration stops before new code serves anyone; an unhealthy release goes back by itself. **−** Old and new code run together for a moment, so a migration must suit both.
- **Alternatives:** CodeDeploy blue/green; letting OpenTofu wait for the service.
- **Market:** Render does the same: a pre-deploy command, then health checks, then traffic, and a return to the old version when a check fails [7].
- **Reversible:** easy. **[J]** Neutral: necessary.

### D1.7 A person approves the exact plan, with its monthly cost (unchanged, ADR-029)
- **+** Nothing changes in AWS that a person did not see; the cost is known before, not on the invoice. **−** One more click than push-to-deploy.
- **Market:** hosted platforms deploy on push and offer checks around it, for example waiting for CI [7]. **[J]** The strongest differentiator we have, and a weakness for a small team that wants speed. Batch 2 adds rules the customer sets, for example "deploy without asking when only the image changes".

### D1.8 Split identities: a worker without AWS, a runner without internet (ADR-040)
- **+** Stealing one process is not enough. **−** Two processes to run, and hand-overs through the queue.
- **Reversible:** easy. **[J]** Invisible to customers, decisive in a security review.

### D1.9 Base images from ECR Public (part of ADR-040)
- **+** No limit for builds that sign in from AWS [8]; Docker Hub limits anonymous pulls. **−** ECR Public refused our own CI twice, because GitHub's machines share addresses.
- **Reversible:** easy, one setting in the catalogue.

### D1.10 Claude first among model providers (ADR-035)
- **+** One default we test against, and it accepts the longer prompts Groq refused; others remain as a fallback. **−** Costs more per question than Groq. Measured use is small, because rules decide first.

### D1.11 Generated types and reference pages (ADR-043)
- **+** The interface cannot drift from the API without failing to compile. **−** One command to run after a change of the API.

### D1.12 A registry of tools before any agent uses them (ADR-042)
- **+** One place that says what a model may do, tested before it is connected. **−** No visible feature yet.

### D1.13 No TanStack Query and no Monaco editor yet
- The plan named both. Server components with one polling hook were enough for the pages we have, and Monaco is several megabytes for a read-only view. To be reconsidered with live events and file editing. **Reversible:** easy.

### D1.14 A process admits only as many requests as it has database connections
- **+** Found by the first load test, fixed in one file. **−** Slow calls to AWS or GitHub inside a request still hold a connection; moving them out is on the list.

### D1.15 Sizes are starting values (ADR-037)
- **+** A beginner picks a size; an expert changes every value; the price is shown before saving. **−** More combinations to test and to support.
- **Alternatives:** fixed plans; raw OpenTofu variables.
- **Market:** hosted platforms sell fixed machine sizes. **Reversible:** easy. **[J]** Differentiator.

### D1.16 The exported OpenTofu is the one that deploys (ADR-044)
- **+** Leaving is possible at any time, and what customers read is what runs. **−** The modules must stay readable by others.
- **Alternatives:** a simplified generator only for export, which drifts from reality. **Reversible:** easy. **[J]** Differentiator.

## 5. Strengths

1. The customer owns everything: the account, the image, the Dockerfile, the OpenTofu. Leaving is a download.
2. Claims are measured: a public set of repositories, real plans in tests, a load test, prices from a dated table.
3. When CloudPilot cannot do something it says what and why before anything is created.

## 6. Weaknesses and debt

| Item | Detail |
|---|---|
| Never run on a real AWS account since the rewrite | The in-memory AWS enforces our policies, but only AWS proves them. The most important open item |
| `orjson` 3.13.0 | Four advisories, no fixed release. LangGraph installs it for its HTTP client and tracing, which we do not use: 0 calls while the orchestrator's tests run. The Security workflow stays red until the owner accepts an exception or we remove LangGraph |
| Static sites | 5 of the 10 repositories we still cannot deploy. They need a bucket, not a server |
| Several services | Voting app, monorepo and full-stack template: found and drawn, not deployed |
| VPC quota | The sixth environment in a region fails during apply instead of before the plan |
| Cancel | Not possible while a build or a plan runs |
| Submodules and LFS files | Warned about, not fetched. It is why `angular-bun` fails |
| Customers of the first onboarding stack | Must update it once; the page says so |
| Script policy | The application sends no Content-Security-Policy for scripts yet |

## 7. Decisions to revisit

| Question | Options | For | Against |
|---|---|---|---|
| LangGraph | Keep with an exception · remove (two graphs, about 480 lines around them) | Keep: agreed in ADR-014, needed if agents get long conversations | Keep: about ten packages and this advisory. Remove: rewriting tested code |
| Approval on every deployment | Always · rules per environment | Rules: speed for `dev` | Rules must be set by a person and stay narrow |
| One network per environment | Keep · share one per account | Share: no quota problem, one less load balancer | Share: weaker isolation, harder to destroy cleanly |

## 8. Market comparison for this batch

| Capability | CloudPilot now | Flightcontrol | Render | Railway |
|---|---|---|---|---|
| Runs in the customer's AWS account | Yes | Yes [1] | No | No |
| No Dockerfile needed | 6 ecosystems | Yes [2] | Yes | 11 languages [4] |
| Plan, price and policy before a change | Yes, bound to an approval | Shows cost by project and environment [1] | Fixed prices | Usage prices |
| Migrations before release, automatic return | Yes | Rollback [1] | Yes [7] | Not checked |
| Preview environments, deploy on push | **No** | Yes [1] | Yes [7] | Yes |
| Several services, workers, schedules | **No** | Yes [1] | Yes [7] | Yes |
| Monitoring and alerts | **No** | Yes [1] | Yes | Yes |
| Export and leave | Download the OpenTofu | It is your AWS account | Rebuild elsewhere | Rebuild elsewhere |

**Reading it [J]:** the core is on a level with the closest competitor in safety and clearer about cost, and behind in breadth. Deploy on push, workers and monitoring are what a team notices missing on its first day; they are the core of batch 2.

Cells without a number come from general knowledge of these products and were not checked for this report.

Sources, read 2026-12-22: [1] flightcontrol.dev and its AWS Marketplace page · [2] makerstack.co review of Flightcontrol (third party) · [3] render.com/docs · [4] docs.railway.com/builds/railpack · [5] blog.railway.com/p/introducing-railpack and the Railpack repository · [6] docs.aws.amazon.com, App Runner release notes · [7] render.com/docs/deploys and its article on zero-downtime deployments · [8] docs.aws.amazon.com, ECR Public quotas, and the ECR pricing page.

## 9. For the owner

1. **Approve one real deployment** in account 333888905249, then destroy it. Expected cost below $3.
2. **Approve merging** the pull request into `dev`.
3. `orjson`: an exception until a fix is published (recommended, with the evidence above), or removing LangGraph.
4. A bucket for the onboarding template, to turn on the one-click connection.
5. Replace the keys that were pasted in the chat (Groq, Anthropic, the GitHub client secret).
6. The AWS connection of the assistant uses the root user; a limited role is safer.
7. Two machines named `pbx-a` and `pbx-b` are running in the account and cost money. They are not CloudPilot's.

## 10. What it changes for batch 2

- **Static sites first**: 5 of 35 repositories, at almost no cost for the customer.
- Then several services in one environment, with workers and Redis, because three more repositories wait for it.
- Checking quotas and cancelling a build move into batch 2.
- Fetching public submodules is small and removes one of the two failures of the bench.
