# Batch 3, first report: one design for every page, sessions that keep work, alerts

Base `caeed86` (end of batch 2) → head: the commit that adds this file · Branch `feat/frontend-redesign` (contains `feat/batch-3`) · Written 2026-12-23

The rest of batch 3 (assistant, previews, billing, open items of the threat model) gets a report of its own.

## 1. Summary

The product owner agreed to eight questions of design, and every page of both applications now follows them: the public site, sign-in, all signed-in pages, the guide, and the operations console. Before that, what was wrong was repaired: a loop at the sign-in, work that was lost when a session ended, ids where names belong, and a plan that did not say when it replaces a database. The first page answers "what waits for me, what is wrong, how is each environment". Applications can be watched, and a team hears of it by e-mail, Slack or webhook.

**Gates:** all checks pass except the dependency audit (`orjson`, waits for the owner since batch 1).

## 2. Before → after

| Area | Before | Now | Why it matters |
|---|---|---|---|
| Look | Two typefaces for headings and text everywhere, gradients, pills, pure black | One face for the interface, one for code, the brand's face on public pages; two radii; dark grey; colour only for state | People compare commits and prices here; letters must not look alike |
| Components | Four kinds of tables, three ways to ask "are you sure", four ways to say "saved", two badges of the same name | One of each, for customers and for staff; the replaced ones are deleted | A change is made once |
| First page | A list of projects | Plans that wait and whether *you* may decide, what needs a look, every environment with health, release, price | The question people open the page with |
| A plan | A table in the order of the tool; a replacement counted as one added and one removed | What is removed or replaced first, with what that means in words; four numbers; the decision beside it; a second tick when data is deleted; a reason for every rejection | The approval is the product. It has to be read |
| Broken rule | "The plan breaks a rule" | Which rule, with the names the plan uses | |
| Production | A word | Filled badge everywhere, a band on every page that changes it | Mistakes happen in the wrong window |
| After an analysis | The log of the agents, the result below it | The question or the next step first, the result, then how it was found | |
| Sessions | A signed text for 24 hours that nobody could end; a loop when it ended; typed text lost | A row that ends after an hour without activity or twelve in any case, "Sign out everywhere", a dialog that asks again on the page and then does what was asked | [ADR-065](../12-decisions-adr.md) |
| Scripts | Any script in a page ran | Only those with a nonce that is new for each answer; a planted one is part of the browser tests | Threat model R4 and R6 are done |
| Saving settings | The form began anew after each change, and dropped what was typed elsewhere in it | It stays, names what is not saved, and says "Saved" | Found while testing this change |
| Watching applications | Nothing | A check from outside, alarms of AWS and of the agent, open and past alerts, messages; all off until asked for | [ADR-064](../12-decisions-adr.md) |
| Messages of errors | "tofu apply failed (exit 1). 1 resource(s) exist in AWS" | "AWS refused one of the changes, so the release stopped halfway. The environment now has 1 resource…" | |

## 3. Current state

| | End of batch 2 | Now |
|---|---|---|
| Backend | 518 tests, 95.4% | **597 tests, 95.4%** |
| AI | 444 tests, 87% | 444 tests, 87% |
| Frontend | 88 unit, 28 browser tests | **139 unit, 47 browser tests** |
| Infrastructure | 19 `tofu test` runs | 21 runs |
| Script of the start page, compressed | 241 KB | **161 KB** |
| Script of overview / plan / environment / design | 273 / 282 / 298 / 287 KB | 254 / 274 / 289 / 289 KB |
| AWS cost of the tests | $0 | $0 |

**Looked at:** 30 signed-in pages and tabs in three sizes and two themes (180 visits, with axe: WCAG 2.2 A and AA and best practices), 11 pages of the console in two sizes and two themes, the public pages before that. Data came from the real services running against a stand-in for AWS. What was found is repaired; what is left is the answer 503 of logs and metrics, because that machine has no AWS account.

**The journey on a server** ran in the browser with the real agent and a real Docker: install command, analysis, design, plan, approval, release, logs, metrics, destroying, proof.

| Gate | Result |
|---|---|
| No page keeps the old look; replaced components are deleted | **PASS** |
| No page grew by more than 10 KB of script (rule of [34](../34-frontend-design.md)) | **PASS** (largest: +2 KB) |
| Accessibility: no serious finding | **PASS** by axe and keyboard tests; **OPEN** with a screen reader and with people |
| Alerts end to end | **PASS** in tests with signed messages of a stand-in; **OPEN** with a real AWS account, Slack workspace and mail server |
| Contract and authorization unchanged by the design | **PASS**: approval by hash, two people and tenant filters keep their tests |

## 4. Decisions

### D3.2 An alert is a state somebody can stop hearing about (ADR-064)
- **+** Nothing is watched or paid for unasked; one message when it begins and one when it ends; what comes and goes is not repeated. **−** The check from outside depends on our workers; alarms at AWS need a release first.
- **Alternatives:** our own store of metrics; a canary in the customer's account ($12 a month); e-mail to any address; PagerDuty at once.
- **Market:** Railway watches processor, memory, disk and traffic on its Pro plan and sends e-mail and webhooks [1]; its webhooks carry no signature [2]. Render tells by e-mail or Slack when a service becomes unhealthy or a disk is over 80% full [3]. Ours are signed, and the same on AWS and on a customer's server. **Reversible:** easy. **[J]** Neutral: expected of everybody, missing here until now.

### D3.3 A session is a row that can be ended (ADR-065)
- **+** Can be taken back at once; the work on the page survives. **−** One read per request; no page is prepared in advance, because prepared scripts have no nonce.
- **Alternatives:** short tokens with a refresh token; a longer time; hashes of scripts. **Reversible:** easy. **[J]** Neutral, required for a product that changes production.

### D3.4 Pages say who did something, and what a plan replaces (ADR-066)
- **+** A token and a standing rule no longer look like a person; a replacement names the settings that force it. **−** Older entries have no name of the token.
- **Market:** HCP Terraform shows the approver and their comment for a run of a stack [4], and lets one confirm or discard a plan [5]. It shows the plan by component; we put what is lost first and say what it means. **Reversible:** easy. **[J]** Differentiator, together with approval by hash.

### D3.5 A control room for watching, an engineering document for deciding ([34](../34-frontend-design.md))
- **+** The kind of page follows from what a person does there; plans can be printed and talked about by number. **−** Two layouts to keep; the document needs more height.
- **Alternatives:** a map of services as the main page (as Railway); chat first; one dashboard for all. **Reversible:** costly in work, not in data. **[J]** Differentiator if people notice it; not tested with customers yet.

### D3.6 IBM Plex for the interface, the brand's face for the brand
- **+** `I`, `l`, `1` differ, digits have one width, an Arabic face of the same family. **−** About 15 KB more for letters on signed-in pages, and 60 KB on the start page, which has both faces. **Alternatives:** Geist (smaller, no Arabic); Rajdhani everywhere. **Reversible:** easy. **[J]** Neutral.

### D3.7 Stay on Radix, write the few parts that are missing
- **+** No second foundation; tables, differences and charts are ours and small. **−** Ours to maintain. **Alternatives:** Base UI, React Aria, a bought template, TanStack Table, Monaco, Recharts. Reasons and sizes in [34 §3](../34-frontend-design.md#3-libraries). **Reversible:** per component. **[J]** Neutral.

### D3.8 The question and the result before the work of the agents
- **+** Somebody who comes back sees what they have to do. **−** Those who like to watch scroll. While it runs, the work is on top. **Reversible:** easy. **[J]** Small advantage.

## 5. Strengths

- **A plan people can judge.** Danger first, in words, with the price, the rules and the decision beside it, on a phone too.
- **Health is never assumed.** Without a check from outside a page says "Not watched", never "Healthy".
- **Staff and customers see the same parts**, and nothing internal crosses over: the console is still another program with its own rights.
- **The guide says what the buttons say.** It has a page about alerts, and its search is measured.

## 6. Weaknesses and debt

1. **Nobody outside the project has used it.** Clear to the author is not clear. Five people with a real task would show more than another round of checks.
2. **Not checked:** screen readers, Safari, Firefox, a plan with 200 changes, 50 environments.
3. **Alarms, Slack and e-mail were never seen in reality**: they need an AWS account, a Slack app and a mail server of ours.
4. Texts are still in the code. The rule to take them out page by page is agreed; none was taken out in this change, because every text was being rewritten. It comes with Arabic.
5. Accounts connected with an older template have to update it before alarms can be turned on; the page says so.
6. `style-src` allows inline styles.
7. `orjson` and seven findings in old commits still wait for the owner.

## 7. Decisions to revisit

| Decision | When | What to compare |
|---|---|---|
| Light as the default | With the first customers | What they choose |
| Pages drawn for each visit | If the start page has to be faster in search | A nonce for signed-in pages only, hashes for public ones |
| The check from outside runs in our workers | From some hundred watched applications | A process of its own in two regions |

## 8. Market comparison

| Capability | CloudPilot now | Railway | Render | HCP Terraform |
|---|---|---|---|---|
| Watches processor and memory | Yes, off by default, on AWS and own servers | Yes, Pro plan [1] | Disk over 80%, unhealthy services [3] | – |
| Messages | E-mail, Slack, signed webhook, per project and topic | E-mail, in the product, unsigned webhook [1][2] | E-mail, Slack [3] | – |
| Reads a plan before it happens | Yes: losses first, in words, with price and rules | No plan | No plan | Yes: resources to create, update, destroy [4] |
| Reason for a decision | Required for a rejection | – | – | A comment with an approval is possible [4] |

Sources, read on 23 December 2026: [1] [Railway, observability](https://docs.railway.com/observability) and [alerts](https://docs.railway.com/guides/alerts-crashes-failed-deploys) · [2] [Hookdeck about Railway's webhooks](https://hookdeck.com/webhooks/railway), a third party · [3] [Render, notifications](https://render.com/docs/notifications) · [4] [HCP Terraform, review deployment runs](https://developer.hashicorp.com/terraform/cloud-docs/stacks/deploy/runs) · [5] [HCP Terraform, UI-driven runs](https://developer.hashicorp.com/terraform/cloud-docs/run/ui)

## 9. Open questions for the owner

1. Merge order: [101](https://github.com/cloudcopolit/ai-cloud-deployment-platform/pull/101), [102](https://github.com/cloudcopolit/ai-cloud-deployment-platform/pull/102), then this.
2. A mail server and a Slack app for messages, and `CHANNEL_KEY` for the installation.
3. Google sign-in works in the API and has no button: offer it, or take it out?
4. Who are the first five people we watch using it?

## 10. Impact on the next steps

The assistant answers from the overview, alerts and logs that exist now, and proposes a plan that people read on the same page as every other. Billing, previews and schedules get their pages from the same components.
