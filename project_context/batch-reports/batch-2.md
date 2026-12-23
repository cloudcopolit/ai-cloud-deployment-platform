# Batch 2 report: whole applications, on push, on AWS or on the customer's own server

Base `9c17270` (end of batch 1) → head: the commit that adds this file · Branch `feat/batch-2` · [Pull request 102](https://github.com/cloudcopolit/ai-cloud-deployment-platform/pull/102) · Written 2026-12-23

## 1. Summary

Batch 1 could run one web service in the customer's AWS account, started by hand. Now CloudPilot runs a site, several services, workers, a database and a cache together; follows a branch and waits for the customer's CI; runs the same plan on the customer's own server through an agent that opens no port; lets a team decide who may do what; explains why each part of a design is there; and has a console for our own staff. CloudPilot's own hosting on AWS is written as code, with alarms, and so are a threat model, retention of personal data, and drafts of the terms and the privacy policy.

**Gates:** every check passes except two that wait for the owner: the dependency audit (`orjson`) and the scan of old commits (seven false positives). **Three gates stay open because they need the owner:** one real deployment on AWS, one real VPS, and applying the platform.

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| Repositories CloudPilot can deploy | 21 of 35 without a question, 25 after an answer | **26 of 35** without a question, **31** after an answer (`dockerfile_bench.py plan`) | Real projects are more than one service |
| Parts of an application | One service and a database | Site, services, workers, PostgreSQL or MySQL, Valkey; released together, and back together | |
| Price of a static site | A server for $25 to $30 a month | Files behind CloudFront, cents | The first thing many people try |
| New code | A button | A rule per environment: branch, checks of the CI, approval in advance within limits, going back by itself | What every competitor has; ours is off by default |
| Where it runs | AWS | AWS **or** a VPS or a machine in the building | Our first market has many of those |
| Who may do what | 3 ranks | 6 roles made of 12 permissions, exceptions per project and environment, restricted environments, two people | Agencies and companies ask for it first |
| Access without a browser | None | Tokens with scopes, the `cloudpilot` command for Linux, macOS and Windows | Pipelines |
| Why is this in my design? | A sentence for each part | Every part names the file, answer or rule that asked for it; options with scores the reader can weigh | Trust |
| Help | None | A guide of 13 pages, searchable; every error leads to its explanation | Support cost |
| Our own staff | A database client | A console with its own process, role, sign-in, log and second person | The most valuable target we have |
| Running CloudPilot | One host | Also: Fargate in two zones as code, scaling by open jobs, 22 alarms, a dashboard, a budget, approved releases | Nobody would have noticed a stopped worker |
| People's data | Kept for ever | One table of times; an account closes with a button | The law of Egypt and the EU |
| On a phone | No way to servers, AWS accounts or sign out | A menu | |

## 3. Current state

| | Batch 1 | Batch 2 |
|---|---|---|
| Backend | 335 tests, 93.6% | **518 tests, 95.4%** coverage, 240 files type-checked |
| AI | 415 tests | **444 tests**, 87% |
| Frontend | 67 unit, 18 browser | **88 unit, 28 browser tests**, with accessibility checks |
| Go | – | Unit tests with race detection, 4 long scenes with real Docker |
| Infrastructure | 6 `tofu test` runs | **19 runs**, and the release script against a stand-in for AWS |
| Search in the guide | – | 30 of 40 first, 39 of 40 among three, by words alone |
| Code | – | 544 files, +47,000 lines, a quarter of them tests, a fifth generated files and test data |
| AWS cost of the tests | $0 | $0 |

| Gate from the roadmap | Result |
|---|---|
| Environments, releases, deployment by hand and on push with a CI gate | **PASS** in tests, **OPEN** on real AWS |
| Agent on one server with database and backups | **PASS** with real Docker and a browser journey on GitHub's machines; **OPEN** on a real VPS with systemd |
| CloudPilot on AWS with monitoring | **PARTIAL**: written, tested offline, not applied |
| Terms and privacy published | **PARTIAL**: published as drafts; a lawyer and the licences are missing |
| All checks green | **FAIL**: `orjson`; history of three commits. Both need a decision |

## 4. Decisions

The full text of each is its ADR in [12](../12-decisions-adr.md). Here: strengths, weaknesses and how others do it. **[J]** marks a judgement; numbers in brackets are the sources in section 8.

### D2.1 One stack whose parts are optional (ADR-046)
- **+** One plan and one approval for a whole application; a part that is not asked for costs nothing. **−** Services released together cannot be released alone.
- **Alternatives:** a stack per kind of application; a stack per service; Kubernetes; a subdomain per service.
- **Market:** Flightcontrol deploys servers, workers, sites, databases and caches as separate services of a project [1]. **Reversible:** costly. **[J]** Neutral; its absence was a defect.

### D2.2 Static sites are files behind CloudFront (ADR-047)
- **+** Cents a month; going back changes one value. **−** Old folders are not cleaned while the environment lives.
- **Alternatives:** Nginx in a task; S3 website hosting; Amplify. **Market:** the usual way; Flightcontrol does it too [1]. **Reversible:** easy. **[J]** Neutral.

### D2.3 Workers are services without an address (ADR-048)
- **+** A crash is visible, a size of its own, never a build behind the site. **−** One more task to pay for. **Alternatives:** several processes in one container; Lambda. **[J]** Neutral.

### D2.4 The cache is Valkey (ADR-049)
- **+** Nodes 20% cheaper than Redis OSS at AWS, same clients. **−** No encryption on the way to it unless the client can. **Alternatives:** Redis OSS; serverless; Redis in a task. **[J]** Small advantage in price.

### D2.5 New code follows a rule a person set (ADR-050)
- **+** Off by default; the approval in advance is checked against the plan itself, and ends with the person who gave it. **−** More to understand than a switch. Without our GitHub App a branch is looked at every five minutes only.
- **Alternatives:** on push by default; a pipeline file; GitHub's own approvals (Enterprise only on private repositories).
- **Market:** Render and Railway deploy on push by default and can wait for CI [2][3]. None of the three we compare binds an approval to a plan. **Reversible:** easy. **[J]** Differentiator.

### D2.6 Submodules are fetched as strangers (ADR-051)
- **+** Nobody can use our App to read somebody else's private code. **−** Private submodules do not work. **[J]** Neutral, necessary.

### D2.7 Roles are sets of permissions, with exceptions (ADR-052)
- **+** "May deploy to dev, only look at production" is possible; two people for production. **−** Exceptions are harder to read than ranks, so the page shows them in one list.
- **Alternatives:** roles made by the customer; Cedar or OpenFGA; row-level security. **Reversible:** easy to extend. **[J]** Differentiator at this price: on every paid plan.

### D2.8 Invitations and tokens are random values, stored as hashes (ADR-053)
- **+** Nothing to steal from the database; a token ends with its person. **−** No e-mail is sent yet; no tokens without a person. **Alternatives:** service accounts; OIDC (planned for pipelines); JWTs. **[J]** Neutral.

### D2.9 Go and nothing else for programs on other people's machines (ADR-054)
- **+** One file, no dependencies next to a credential, reproducible. **−** A third language. **Alternatives:** Python, Node, Rust. **[J]** Neutral, and right for the agent.

### D2.10 A server asks for work and gets signed descriptions, never commands (ADR-055)
- **+** No open port, no SSH key of customers with us; whoever takes over our API cannot order a server; a release that fails is never seen by visitors. **−** The signing key cannot be exchanged without joining again; one server per environment; the agent is root because Docker is.
- **Alternatives:** SSH; Ansible; k3s; Swarm; building on Coolify, Dokku or CapRover; mTLS.
- **Market:** Coolify drives Docker over SSH [4], and Coolify Cloud and Dokploy Cloud reach the servers over SSH [5]; Kamal deploys over SSH from a laptop [6]. **Reversible:** costly. **[J]** **The strongest differentiator of the batch**, with the same approval as on AWS.

### D2.11 Secrets for a server are sealed with its key (ADR-056)
- **+** We hold nothing we can read. **−** Cannot be shown again or moved. **Alternatives:** sealing in the browser; a key of ours. **[J]** Differentiator for careful customers.

### D2.12 The operations console is another program (ADR-057)
- **+** A hole in the customers' site does not lead to it; it cannot approve anything. **−** Two more processes. **Alternatives:** admin pages in the product; Retool; a database client. **[J]** Neutral for sales, important for survival.

### D2.13 A design names what asked for each part (ADR-058)
- **+** Rules, so two readers get the same answer. **−** Scores are ours; the weights are visible for that reason. **Alternatives:** a model writes it; React Flow for the drawing. **[J]** Differentiator.

### D2.14 The guide is the knowledge, in PostgreSQL (ADR-059)
- **+** One text for people and for the coming assistant; no new system. **−** The questions that measure it were written by its author; Arabic needs a model that is not chosen. **Alternatives:** OpenSearch, a vector database, a hosted help centre. **[J]** Neutral.

### D2.15 CloudPilot on Fargate, each process with only what it needs (ADR-060)
- **+** The runner has no way out but AWS; no keys anywhere; a person approves the exact plan of our own releases too. **−** From $260 a month; one NAT gateway; never run yet.
- **Differs from the roadmap:** waiting single-use runners instead of a task per job, one worker service instead of pools, no RDS Proxy (the plan refuses more connections than the database has). Reasons in the ADR.
- **Alternatives:** the one host (recommended until customers pay); EKS; App Runner. **Reversible:** easy, the host still works. **[J]** Neutral.

### D2.16 Metrics as log lines, silence as an alarm (ADR-061)
- **+** No library, no agent, no credentials. **−** No traces, no grouped errors. **Differs from the roadmap:** no OpenTelemetry yet; a request ends in one process here. **Alternatives:** OpenTelemetry, Prometheus, Datadog, Container Insights. **Reversible:** easy. **[J]** Neutral.

### D2.17 People can disappear, what was done stays (ADR-062)
- **+** Keeps the proof and drops the person. **−** Projects of a closed team stay until billing brings their removal. **Alternatives:** deleting rows; by hand only. **[J]** Neutral, required.

## 5. Strengths of this batch

- **One product for AWS and for a server in the office**, with the same plan, approval and log. None of the products compared here offers both.
- **Safety that can be explained in one sentence each:** the worker has no AWS, the runner has no internet, the API cannot order a server, staff cannot deploy, a model cannot do anything.
- **Bugs found by running things for real:** GitHub's machines moved to Ubuntu 26.04 and the plan refused them; a proxy that has just started does not listen yet; Docker forgets the exit code of a container that is up again; AWS refuses a session longer than an hour when one role takes another, which would have cut a first deployment short in the middle. All fixed, with tests.

## 6. Weaknesses and debt

1. **Nothing of this has run on a real AWS account or a real VPS.** This is the largest risk of the project now.
2. **No logs, metrics or alerts for customers' applications**, no previews, no billing: batch 3.
3. The servers' signing key cannot be rotated (threat model R2).
4. No second lock behind the tenant filter (R3); no script policy on the customers' site (R4); sessions cannot be ended from outside (R6).
5. Arabic questions find nothing until an embedding model is chosen.
6. Nothing sends e-mail: invitations are links to pass on, alarms are the only mail.
7. The first customer in Egypt needs licences for personal data: the grace period of law 151/2020 ended on 31 October 2026 [7][8].
8. The pull request is large (544 files). It can be reviewed commit by commit: 30 commits, each with one topic.

## 7. Decisions to revisit

| Decision | When | What to compare |
|---|---|---|
| Host or Fargate for CloudPilot itself | Now | Host: the price of one small machine, one zone, a person repairs it. Fargate: from $260, repairs itself. **[J]** Host for friendly users, Fargate from the first paying customer |
| Embedding model | With the assistant (batch 3) | A hosted model with Arabic, or one of our own on a small machine; `app.knowledge.evaluate` measures both |
| One worker service | When the wait per queue differs | Pools per queue |
| LangGraph | When the owner decides about `orjson` | A reviewed exception, or a small orchestrator of our own |

## 8. Market comparison for this batch

| Capability | CloudPilot now | Flightcontrol | Render | Railway | Coolify |
|---|---|---|---|---|---|
| Runs in the customer's AWS account | Yes | Yes [1] | No | No | On a machine there |
| Runs on the customer's own server | **Yes, no open port** | No | No | No | Yes, over SSH [4] |
| Sites, services, workers, databases, caches | Yes | Yes [1] | Yes | Yes | Yes |
| On push after CI | Yes | Yes | Yes [3] | Yes [2] | On push |
| Approval bound to an exact plan with price | **Yes** | No | No | No | No |
| Two people for production | **Yes** | Not checked | Not checked | Not checked | No |
| Preview environments | **No** | Yes [1] | Yes | Yes [2] | Yes |
| Schedules | **No** | Yes [1] | Yes | Yes | Yes |
| Logs, metrics, alerts | **No** | Yes | Yes | Yes | Yes |

**Reading it [J]:** in breadth of what can be deployed we have caught up; in control we lead; in what happens after a deployment we have nothing to show yet. That is batch 3, and without it nobody stays.

Cells without a number come from general knowledge of these products and were not checked for this report.

Sources, read 2026-12-23: [1] flightcontrol.dev, its AWS Marketplace page (prodview-mzbl46w2s23ga) · [2] docs.railway.com/deployments/github-autodeploys and /guides/ship-on-merge-pr-canaries · [3] render.com/docs/deploys and the changelog of May 12, 2025 · [4] bluehost.com, "Coolify vs Dokploy", August 2026 (third party) · [5] coolify.io/compare/coolify-vs-dokploy · [6] dev.to/ameistad, comparison of self-hosted tools (third party) · [7] aoshearman.com, "Egypt: grace period ends", November 1, 2026 · [8] bakermckenzie.com, "Egypt: Personal Data Protection Law update" · Prices of AWS: Price List API, December 2026

## 9. For the owner

**Decide**
1. Merge pull request 101, then 102.
2. One real deployment in account 333888905249, then destroy it (below $3), and one test VPS for the agent.
3. `orjson`: an exception until a fix exists, or doing without LangGraph.
4. An exception of the secret scan for the commits `5dec85d`, `eb2571c` and `f9769e7`: seven invented values in tests.
5. Host or Fargate for the first users (section 7).

**Do**
6. Rotate the keys that were pasted in the chat: Groq, Anthropic, the GitHub client secret.
7. A lawyer for `/terms` and `/privacy`, and the licences of the Personal Data Protection Center (Q-15).
8. The GitHub App: Checks and Commit statuses to read, Deployments to write, the push webhook.
9. A GitHub organization with required two-factor sign-in and an OAuth app for the console; the first two superadmins.
10. A pair of signing keys for production, a first `programs` release, a domain, a bucket for the onboarding template.
11. A limited role for the assistant's AWS connection instead of the root user; `pbx-a` and `pbx-b` are still running and cost money.

## 10. What it changes for batch 3

- **What happens after a deployment comes first:** logs, metrics and alerts from both places, then the assistant that answers from them and from the guide.
- Schedules and preview environments close the rest of the gap in the table above.
- Billing can use the counted model calls and the monthly price of every environment; it also brings the end of a team and its data.
- From the threat model: a script policy, "sign out everywhere", and the daily hash of the logs in a bucket nobody can change.
