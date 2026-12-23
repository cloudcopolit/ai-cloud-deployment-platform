# Batch 3 report: what happens after a deployment, and everything a company needs to charge for it

Base: end of the redesign (`b149e6c`) → head: the commit that adds this file · Branch `feat/batch-3-part-2` · Written 2026-12-23

The first half of batch 3 (logs, metrics, alerts, sessions, one design for every page) has its own report: [batch-3-redesign.md](batch-3-redesign.md). This one covers 3.3 to 3.6.

## 1. Summary

After batch 2 CloudPilot could put an application somewhere and then had nothing more to say. Now a person can ask why something is slow and get an answer made from what was really looked at, with a suggestion that becomes a plan. Pull requests get their own copy of an environment, a pipeline can deploy without a stored key, and an environment can sleep at night. CloudPilot can count what is used, write invoices, take payments through Paymob, and let a customer leave with everything running. Before launch, the activity logs are sealed, support looks at a customer's pages only with an owner's consent, everybody can read the prices and the status, and a week of numbers turns into advice about sizes.

**Gates:** all checks pass except the audit of dependencies (`orjson`, waits for the owner since batch 1). **None of this has met a real AWS account, a real Paymob account or a real language model yet.** Section 3 says for each part what stood in for them.

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| "Why is it slow?" | Read logs and charts yourself | Ask in words, on every page of a project. The answer shows what was looked at, and a suggestion is a plan with a price that waits for approval | Our customers have nobody for operations |
| What a model may do | Design an infrastructure | Ask to look. The person's own page looks, with that person's rights; the worker still has no way to AWS | [ADR-067](../12-decisions-adr.md) |
| Pull requests | – | A copy of one environment, off by default, approved in advance within a budget and a number of copies; also on a customer's own server | Every competitor has it |
| Pipelines | A token stored in the repository | GitHub signs who is calling; CloudPilot answers with a token for one environment and one hour | A stored key is what leaks |
| Nights and weekends | Everything runs always | Working hours for each environment, off by default, with the saving in dollars beside the switch | The largest saving there is |
| Prices | A document | Versions in the database; changing one needs two people, and never changes an open month | |
| Use | Not counted | Noted every day: projects, environments, servers, the share of AWS spend read from the customer's Cost Explorer | |
| Invoices | – | Made from those notes; every line says how it was counted; a wrong one is taken back and written again, never edited | A dispute is settled by opening the invoice |
| Payment | – | Paymob, believed only when signed; bank transfers entered by staff; refunds, above $100 with a second person | |
| A late payment | – | 14 days, then new deployments wait. Applications go on running | Owner's rule |
| Costs that run away | A monthly budget for the plan | Also a limit for all of a team, measured against what AWS says | |
| Leaving | Destroying, or a dead end | Detach an environment and keep it; close a team; its content is deleted after 30 days, invoices stay | |
| Activity logs | A chain that shows changes in the middle | Also sealed once a day in a bucket nobody can change | An administrator could cut the end (risk R5) |
| Our staff and a customer's pages | Not possible | Possible for half an hour, while an owner allows it, without a way to change anything; the owner sees who, when and why | |
| Prices and status in public | – | `/prices` with a calculator that uses the code of the invoices; `/status` made from signs of life of our processes | |
| Sizes | Whatever was chosen on the first day | "Does the size fit?": larger, smaller, or asleep, from a week of numbers, with a button that makes the plan | |

## 3. Current state

| | After the redesign | Now |
|---|---|---|
| Backend | 597 tests, 95.4% | **769 tests, 96.2%**, 289 files type-checked |
| AI | 444 tests | **459 tests** |
| Frontend | 139 unit, 47 browser tests | **156 unit, 52 browser tests**, with accessibility checks |
| Infrastructure | 21 `tofu test` runs | 23 runs |
| Decisions written down | ADR-066 | **ADR-077** |
| Change | – | 333 files, +27,700 lines, about a third of them tests and generated types |
| AWS cost of the tests | $0 | $0 |

What was real in the tests, and what was not:

| Part | Tried with | Not tried |
|---|---|---|
| Assistant | Every path of the conversation, limits, the change of a suggestion into a plan, in a real browser, with a scripted model | **A real model.** Whether its answers are good is unknown. The keys that were pasted in the chat are not used |
| Copies for pull requests | A stand-in for GitHub; copies on a real Docker host | A real repository with the GitHub App; copies on AWS |
| Pipelines | Tokens signed like GitHub's, with wrong issuers, repositories, branches and times | A real workflow |
| Working hours | `tofu` plans, the runner's steps against a fake AWS | Real start and stop times of ECS and RDS |
| Billing | Months counted day by day with a clock that is moved; the whole path of an unpaid invoice in a browser, with a program that signs like Paymob's documents say | **Paymob itself. Cost Explorer itself** |
| Seals | `tofu test`; writing, checking and forging against a fake bucket | The bucket |
| Support | A test that walks every route of the API as a visitor; the whole visit in two real browsers | – |
| Advice | Rules with made-up weeks, and the way to a plan | The numbers of a real application |

| Gate from the roadmap | Result |
|---|---|
| Preview per pull request, made and removed by itself, within a limit | **PASS** on a server, **OPEN** on AWS |
| An assistant answers from logs and metrics and proposes a plan | **PASS** as a machine, **OPEN** in quality |
| A paid subscription changes what a team may do | **PASS** with the stand-in, **OPEN** with Paymob |
| The items of the threat model for batch 3 (R1, R4, R5, R6) | **PASS** |
| All checks green | **FAIL**: `orjson` |

## 4. Decisions

The full text of each is its ADR in [12](../12-decisions-adr.md). Numbers in brackets are the sources in section 8; **[J]** marks a judgement.

### D3.9 The model asks to look, the person's own page looks (ADR-067)
- **+** The process with the model still has no way into anybody's cloud, and nobody sees through the assistant what they may not see themselves. **−** The page has to stay open while it looks; nothing is watched in the background.
- **Alternatives:** an agent with tools in the worker; a chat that acts. **Market:** Railway's agent reads logs and metrics and stages changes for a person to review [1]. Render gives the same to the customer's own coding agent over MCP [2]. **Reversible:** easy. **[J]** Parity in what it does, ahead in what it cannot do. An MCP server is missing here and comes in batch 4.

### D3.10 Copies for pull requests, from one environment (ADR-068)
- **+** Found by comparing, so a lost message leaves nothing behind that costs money. Off by default, with a budget. **−** On AWS each copy has its own database, which takes minutes and costs more than a shared one.
- **Market:** Railway makes a full copy, or only the services that changed [3]; Ravion charges a quarter of its price for copies [4]; Porter includes them [5]. Ours are included while they have an end. **Reversible:** easy. **[J]** Parity; on a customer's own server ahead.

### D3.11 Pipelines say who they are and store no key (ADR-069)
- **+** Nothing to steal from a repository. **−** GitHub only, until batch 4. **[J]** The way the clouds do it. Not checked for each competitor.

### D3.12 Working hours, kept by the runner (ADR-070)
- **+** The saving stands beside the switch; one place that starts and stops. **−** When our runner is down in the morning, the environment stays asleep, and the page says so. **Alternatives:** schedules in the customer's account; scaling to zero.
- **Market:** Qovery has it, and promises 60 to 70% less for environments that are not production [6]. **Correction:** the decisions log called this a differentiator before Qovery was looked at. **[J]** Parity.

### D3.13 Use is noted every day, a month is paid afterwards (ADR-071)
- **+** Each line of an invoice can be explained from rows that do not change. **−** The first money comes a month later than with prepayment. **Alternatives:** prepayment; Stripe Billing (not offered to companies in Egypt).
- **Market:** Ravion takes $5 or $30 for each module and environment, without a fee for the platform [4]; Porter $13 for each vCPU and $6 for each GB [5]. For one project with a service and a database in two environments and $100 at AWS that is about $55, about $50 (2 vCPU, 4 GB) and $39 here **[J, own calculation]**. **Reversible:** costly once people pay.

### D3.14 Only a signed message pays an invoice (ADR-072)
- **+** Whoever comes back from the payment page with "paid" in the address has paid nothing. **−** One provider; cards are not stored, so each month is paid by hand. **[J]** Enough for the first customers, too little after that.

### D3.15 Detach an environment, end a team (ADR-073)
- **+** The strongest answer to "what if you disappear?". **−** After detaching, the customer needs somebody who knows AWS. **[J]** Differentiator for the first conversation with a company.

### D3.16 Activity logs are sealed once a day (ADR-074)
- **+** Even the administrator of our own account cannot rewrite history unseen. **−** The last day is not covered; the bucket cannot be emptied for 400 days. **[J]** Differentiator for customers who are audited.

### D3.17 Support looks only with an owner's consent (ADR-075)
- **+** One rule in one place, proved for every route. **−** We cannot help somebody whose owner is on holiday. **[J]** Good for trust. How others do it was not checked product by product.

### D3.18 The status page is made from what processes say (ADR-076)
- **+** Nobody has to turn it red. **−** It lives on our own platform: when all of it is down, so is the page. **[J]** Enough for friendly users. A second page outside is needed before customers pay.

### D3.19 Advice from rules and a week of numbers (ADR-077)
- **+** The same numbers give the same advice, and one press makes the plan. **−** It cannot know that the busy week is the last one of the month. **Alternatives:** AWS Compute Optimizer, which recommends and leaves the change to the customer [7]; a model.
- **Market:** Qovery gives a report with savings and risks [6]. **[J]** Parity in the advice, ahead in the way from advice to an approved plan.

### D3.20 No onboarding e-mails
- We write only what somebody turned on, and about invoices. **−** People who stop in the middle are not reminded. **Open for the owner**; changing it changes the privacy policy.

## 5. Strengths

- **The whole path is there:** repository, design, plan, approval, release, logs, alerts, question, advice, invoice, leaving. Until this batch it broke off after the release.
- **Rules that can be said in one sentence each** now hold for the assistant, the pipelines, support and payments as well.
- **Money is counted by one piece of code:** the calculator in public, the estimate in the product and the invoice.
- **Found by using it:** two attempts to pay the same invoice at once, a project that could be archived while it still cost money, twelve small projects whose tenth came to $10.08 because of rounding, a form that forgot what was typed in one half when the other was saved.

## 6. Weaknesses and debt

1. **Nothing has run in reality.** After three batches this is by far the largest risk. The next step that lowers it costs less than $3.
2. **The quality of the assistant is unknown.** Forty questions about the guide are measured; answers about a broken application are not.
3. **Nobody outside the project has used the product.**
4. One payment provider, no stored cards, no taxes on invoices until an accountant has said how.
5. Pull requests 101 to 103 and this one wait on top of each other. Reviewing them gets harder with every batch.
6. The seals and the status page protect less than they could: see their decisions.
7. Lawyer, licences for personal data, and the list in section 9 are still open.

## 7. Decisions to revisit

| Decision | When | What to compare |
|---|---|---|
| Price per project | After the first ten customers | Per module (Ravion), per vCPU and GB (Porter), per project (now). **[J]** Per project is the easiest to understand and does not punish a second service |
| 10% of AWS spend | With the first customer above $1,000 a month | Neither Ravion nor Porter takes a share of the bill [4][5]. It will be the first question in a negotiation |
| A database for each copy | When copies on AWS are used | One shared server with a database for each copy |
| Paying each month by hand | With the first customers who pay | Stored cards at Paymob |
| Status page on our platform | Before customers pay | A bought page; a file in a bucket of another provider |

## 8. Market comparison

**What changed in the market:** Flightcontrol, our closest competitor until now, has been succeeded by Ravion, made by the same people [8][9]. It is built on Terraform modules in the customer's AWS account, for people and their agents, and has gates for plan, apply and destroy on every tier [4]. "Shows a plan and waits for approval" is therefore no longer ours alone on AWS.

| Capability | CloudPilot now | Ravion | Porter | Qovery | Railway |
|---|---|---|---|---|---|
| Runs in the customer's AWS account | Yes | Yes [4] | Yes, with Kubernetes [10] | Yes, with Kubernetes [11] | No |
| Runs on the customer's own server | **Yes, no open port** | On-premises for enterprises [4] | On-premises for enterprises [5] | On-premises Kubernetes [11] | No |
| Approval of a plan | Exact plan by its hash, with price and rules, two people | Gates for plan, apply, destroy [4] | Not found | Not found | Reviews staged changes [1] |
| Designs the infrastructure from the code | **Yes, with a reason for each part** | Not found | Not found | Not found | Detects services |
| Copies for pull requests | Yes | Yes [4] | Yes [5] | Yes [11] | Yes [3] |
| Answers questions from logs and metrics | Yes, not tried with a real model | Through the customer's agent [4] | Not found | Agents [11] | Yes, in early access [1] |
| MCP server | **No** | Yes [4] | Yes [10] | Yes, reading by default [12] | Yes [13] |
| Working hours | Yes | Not found | Not found | Yes [6] | No |
| Price of the platform | $29 a project and 10% of AWS | $5 or $30 a module [4] | $13 a vCPU, $6 a GB [5] | Not compared | Part of the hosting |

"Not found" means that the pages read for this report do not mention it.

**Reading it [J]:** in breadth there is no large gap left except the MCP server. What stays ours: a design that explains itself, the same product for a server in the office, approval bound to the exact plan with its price, and a price for small teams. Ravion is the one to watch.

Sources, read 23 December 2026: [1] railway.com/changelog/2026-02-13-chat-with-your-canvas · [2] render.com/docs/mcp-server · [3] docs.railway.com/guides/preview-deployments-with-pr-environments · [4] ravion.com/pricing · [5] porter.run/pricing · [6] qovery.com/product/optimize · [7] qovery.com/blog/track-optimize-cloud-costs-multi-account-after-migration (a competitor about AWS) · [8] ycombinator.com/launches, Ravion · [9] startupik.com, about Flightcontrol's documentation (third party) · [10] qovery.com/alternatives/porter (a competitor about Porter) · [11] qovery.com/docs · [12] qovery.com/docs/copilot/mcp-server · [13] railway.com/agents.md

## 9. For the owner

**Decide**
1. Merge 101, then 102, then 103, then this one.
2. One real deployment in account 333888905249 and one test server. Below $3, destroyed afterwards.
3. Two prices that are proposals: a limit of **$300** for our share of one environment's AWS costs in a month, and **$0.50** for each analysis above those included.
4. Paying after the month, by day. The alternative is paying in advance.
5. Onboarding e-mails: none, or a few that can be turned off.
6. `orjson`, and the exception for seven invented values in old commits (`5dec85d`, `eb2571c`, `f9769e7`).

**Do**
7. A key for a language model that was never in a chat, to try the assistant. Rotate the three that were.
8. A company account at Paymob, and an accountant: VAT, Egyptian e-invoices, how long invoices are kept. `BILLING_ENABLED` stays off until then.
9. The GitHub App: Contents, Checks, Commit statuses and Pull requests to read, Deployments to write; events Push and Pull request.
10. A mail server, a Slack app, a domain, the bucket for the onboarding template, signing keys for programs, the GitHub organization for our staff.
11. A lawyer for the terms and the privacy policy, and the licences of the Personal Data Protection Center.
12. The bucket of the seals keeps everything for 400 days, whoever asks. For a stage that is thrown away choose `seal_mode=GOVERNANCE`.
13. Five people with a real task, watched while they use it.

## 10. Impact on batch 4

- The **MCP server** moves to the front: all four competitors above have one.
- GitLab, a second server for one environment, Arabic, and what is left of the threat model (R2, R3, R7, R8, R12) follow as planned.
- Nothing in batch 4 lowers the risk of section 6, point 1. The real deployment should not wait for it.
